#!/usr/bin/env python3
"""Check generated coroutine execution against the fixed-stage reference."""
from pathlib import Path
import gzip
import json
import os
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / 'regression/transaction_pipeline_reference'
SECOND_REQUEST = 'AT_STAGE(1 + 2, 0.2, req2(b));'
BACKENDS = [('sim', 'vulsimgen', []), ('native', 'vulrtlgen', [])]
if os.environ.get('VUL_REGRESSION_CIRCT', '1') != '0':
    BACKENDS.append(('circt', 'vulrtlgen', ['--circt']))
AUTO = ['--auto-pipeline', '--target-backend', 'nangate45', '--target-period-ps', '1000',
        '--mul-block-widths', '0,8', '--add-limb-widths', '0']


def run(command, error=None):
    result = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=900)
    if error is not None:
        assert result.returncode != 0 and error in result.stdout, (command, result.stdout)
    else:
        assert result.returncode == 0, (command, result.stdout)
    return result.stdout


def trace(log):
    return [line for line in log.splitlines() if line.startswith('TRACE ')]


def generate(tool, case, out, error=None, flags=()):
    return run([ROOT / 'build' / tool, '-m', case / 'Main.utb', '-f', '-o', out, *flags], error)


def transaction_report(output):
    path, = (p for p in output.rglob('result.json') if p.parent.name.endswith('pipeline_staged.cpp.autopipe'))
    return json.loads(path.read_text())


def transaction_core(output):
    path, = output.rglob('*.pipeline_staged.cpp.autopipe/selected-core.sv')
    # Source locations in the generated comments depend on the output path.
    return re.sub(r'(?m)[ \t]*//[^\n]*', '', path.read_text())


def transaction_activity(rows):
    fields = (0, 1, 3, 4, 7, 9, 10, 11, 13)
    return [tuple(row[index] for index in fields) for row in map(lambda row: row.split(','), rows[1:])]


with tempfile.TemporaryDirectory(prefix='vul-transaction-pipeline-') as tmp:
    base = Path(tmp)
    case = base / 'case'
    shutil.copytree(REFERENCE, case)
    reference_out = base / 'reference'
    generate('vulsimgen', case, reference_out)
    reference_log = run([reference_out / 'run.sh'])
    assert 'TRANSACTION REFERENCE PASS' in reference_log
    for name, tool, flags in BACKENDS[1:]:
        output = base / f'explicit-fsm-{name}'
        generate(tool, case, output, flags=flags)
        log = run([output / 'run.sh'])
        assert 'TRANSACTION REFERENCE PASS' in log
        assert trace(log) == trace(reference_log)
        print(f'PASS {name}: explicit stage state, transitions and outputs match the C++ reference', flush=True)

    top = case / 'Top.vul'
    top_source = top.read_text().replace('CHILD_INSTANCE(Manual, manual)', 'CHILD_INSTANCE(Coroutine, manual)')
    top.write_text(top_source)
    coroutine = case / 'Coroutine.vul'
    annotated = coroutine.read_text()
    for name, tool, flags in BACKENDS:
        output = base / name
        generate(tool, case, output, flags=flags)
        log = run([output / 'run.sh'])
        assert 'TRANSACTION REFERENCE PASS' in log
        assert trace(log) == trace(reference_log)
        print(f'PASS {name}: fixed stages, II=1, empty input and reset', flush=True)

    task_log = run(['env', 'VUL_PIPELINE_TASK_TRACE=1', base / 'sim/run.sh'])
    assert trace(task_log) == trace(reference_log)
    events = [line.split('.staged ', 1)[1] for line in task_log.splitlines()
              if line.startswith('PIPELINE_TASK ') and '.staged ' in line]
    assert 'start cycle=1 start=1 wake=1' in events
    assert 'suspend cycle=1 start=1 wake=3' in events
    assert 'resume cycle=3 start=1 wake=3' in events
    assert 'release cycle=3 start=1 wake=3' in events
    assert 'cancel cycle=10 start=9 wake=10' in events
    assert events.count('start cycle=1 start=1 wake=1') == 2
    print('PASS C++20 task lifecycle trace, including release and reset cancellation', flush=True)

    invalid = {
        'AT_STAGE(0, 0.2, req2(b));': 'must be between 1 and 3',
        'AT_STAGE(4, 0.2, req2(b));': 'must be between 1 and 3',
        'AT_STAGE(3, 1.1, req2(b));': 'reserve ratio must be a number between 0 and 1',
        'AT_STAGE(3, nan, req2(b));': 'reserve ratio must be a number between 0 and 1',
        'AT_STAGE(3, 0.2, unknown(b));': 'does not name a declared REQUEST',
        'AT_STAGE(3, 0.2, req2());': "Wrong number of arguments to REQUEST 'req2'",
        'req2(b);': "Transaction call 'req2' in PIPELINE 'staged' requires a fixed-stage REQUEST annotation",
        'AT_STAGE(3, 0.2, req2(req1(input_value, a)));':
            "Transaction call 'req1' in PIPELINE 'staged' requires a fixed-stage REQUEST annotation",
        'auto invalid = AT_STAGE(3, 0.2, req2(b));': 'must annotate a standalone statement',
        'AT_STAGE(3, 0.2, AT_STAGE(3, 0.2, req2(b)));': 'annotation cannot be nested',
        'AT_STAGE(1, 0.2, req1(input_value, a));': 'Repeated call',
        'AT_STAGE(3, 0.2, req1(input_value, a));': 'Repeated call',
        'for (int i = 0; i < 2; i += 1) { AT_STAGE(3, 0.2, req2(b)); }':
            "Fixed-stage REQUEST is unsupported inside 'for'",
    }
    for call, error in invalid.items():
        coroutine.write_text(annotated.replace(SECOND_REQUEST, call))
        for tool in ('vulsimgen', 'vulrtlgen'):
            diagnostic = generate(tool, case, base / 'invalid', error)
            assert 'Coroutine.vul' in diagnostic, diagnostic
            if error == 'Repeated call':
                assert "First call: PIPELINE 'staged' REQUEST 'req1' stage 1" in diagnostic, diagnostic
                assert "Conflicting call: PIPELINE 'staged' REQUEST 'req1' stage" in diagnostic, diagnostic
    coroutine.write_text(annotated.replace('AT_STAGE(1, 0.2,\n             req1(input_value, a));',
                                           'req1(input_value, a);').replace(SECOND_REQUEST, 'req2(b);'))
    for tool in ('vulsimgen', 'vulrtlgen'):
        generate(tool, case, base / 'invalid', 'requires a fixed-stage REQUEST annotation')
    for prefix in ('', 'if (input_value != 0u) '):
        coroutine.write_text(annotated.replace('AT_STAGE(1, 0.2,', 'AT_STAGE(3, 0.2,').replace(
            SECOND_REQUEST, prefix + 'AT_STAGE(1, 0.2, req2(b));'))
        for tool in ('vulsimgen', 'vulrtlgen'):
            diagnostic = generate(tool, case, base / 'invalid', 'Fixed-stage request order moves backwards')
            for port, stage in [('req1', 3), ('req2', 1)]:
                assert f"REQUEST '{port}' stage {stage} at " in diagnostic, diagnostic
    coroutine.write_text(annotated + '\nTICK_IMPL() { req2(0); }\n')
    for tool in ('vulsimgen', 'vulrtlgen'):
        diagnostic = generate(tool, case, base / 'invalid', 'Repeated call')
        assert "First call: PIPELINE 'staged' REQUEST 'req2' stage 3" in diagnostic, diagnostic
        assert "Conflicting call: call 'req2' at" in diagnostic, diagnostic

    coroutine.write_text(annotated)
    top.write_text(top_source.replace('CONNECT_CR_S(manual, req2, receive);', ''))
    for tool in ('vulsimgen', 'vulrtlgen'):
        diagnostic = generate(tool, case, base / 'invalid', "child request port 'manual.req2' is not connected")
        assert "PIPELINE 'staged' REQUEST 'req2' stage 3" in diagnostic, diagnostic
    top.write_text(top_source)
    print(f'PASS {len(invalid) + 5} shared annotation and connectivity diagnostics', flush=True)

    top.write_text(top_source.replace('PIPELINE(plain, 3,', 'PIPELINE(plain, 1,'))
    coroutine.write_text(annotated.replace('PIPELINE(staged, 3,', 'PIPELINE(staged, 1,').replace(
        SECOND_REQUEST, 'if (input_value != 22u) AT_STAGE(1, 0.2, req2(b));'))
    main = case / 'Main.utb'
    original_main = main.read_text()
    main.write_text(original_main.replace('at_offset(3)', 'at_offset(1)').replace(
        'got.plain.value != expected.plain.value ||',
        '((got.plain.valid || phase[0] == \'r\') && got.plain.value != expected.plain.value) ||').replace(
        '''            ++expected.req2_count;
            expected.req2_arg = 3u * req2.value + 11u;
            expected.plain.value = expected.req2_arg;
            expected.manual.value = expected.req2_arg;''',
        '''            const auto value = 3u * req2.value + 11u;
            if (req2.value != 22u) {
                ++expected.req2_count;
                expected.req2_arg = value;
            }
            expected.plain.value = value;
            expected.manual.value = value;'''))
    for name, tool, flags in BACKENDS:
        output = base / f'branch-{name}'
        generate(tool, case, output, flags=flags)
        assert 'TRANSACTION REFERENCE PASS' in run([output / 'run.sh'])
        print(f'PASS {name}: latency-1 same-cycle RESP ordering and conditional REQUEST', flush=True)

    # The input is consumed at stage 1 and again by the computation feeding the stage-3 request.
    top.write_text(top_source.replace('output = a + 10u;',
        'uint32_t c = (a ^ (input >> 1)) + 10u;\n    output = (c ^ (c << 2)) + input;'))
    main.write_text(original_main.replace('26u;', '113u;').replace(
        'expected.req2_arg = 3u * req2.value + 11u;',
        'const uint32_t c = ((3u * req2.value + 1u) ^ (req2.value >> 1)) + 10u;\n'
        '            expected.req2_arg = (c ^ (c << 2)) + req2.value;'))
    coroutine.write_text(annotated.replace('uint32_t b = a + 10u;',
        'uint32_t c = (a ^ (input_value >> 1)) + 10u;\n'
        '    uint32_t b = (c ^ (c << 2)) + input_value;'))
    for name, tool, flags in BACKENDS:
        output = base / f'cross-stage-{name}'
        generate(tool, case, output, flags=flags)
        assert 'TRANSACTION REFERENCE PASS' in run([output / 'run.sh'])
        if tool == 'vulrtlgen':
            report = (output / 'sim/top/manual.sv.dbg').read_text()
            for port, stage in [('req1', 1), ('req2', 3)]:
                assert f'transaction port=__vul_transaction_{port}_value__ stage={stage}' in report
                assert f'transaction call={port} stage={stage} reserve=0.2 at ' in report
            assert 'register_bits=' in report
            if name == 'native':
                input_registers = [signal for signal in re.split(r'(?m)^- #', report)
                                   if "read from S10 input port '__vul_port_input_value'" in signal
                                   and 'pipeline register for node' in signal]
                assert {int(stage) for signal in input_registers
                        for stage in re.findall(r'pipeline register for node \d+ at stage (\d+)', signal)} == {1, 2}
    print('PASS cross-stage input consumers and automatic computation placement', flush=True)

    # Reuse the independent stimulus and request checks with a 16-bit multiply.
    top.write_text(top_source.replace('output = a + 10u;',
        'output = uint32_t(uint16_t(a)) * uint32_t(uint16_t(input + 1u)) + 10u;'))
    main.write_text(original_main.replace('26u;', '106u;').replace('3u * req2.value + 11u',
        '(3u * req2.value + 1u) * (req2.value + 1u) + 10u'))
    multiplied = annotated.replace('uint32_t b = a + 10u;',
        'uint32_t b = uint32_t(uint16_t(a)) * uint32_t(uint16_t(input_value + 1u)) + 10u;')
    coroutine.write_text(multiplied)
    oracle = base / 'multiply-sim'
    generate('vulsimgen', case, oracle)
    multiply_trace = trace(run([oracle / 'run.sh']))
    original_top = top.read_text()
    multiply_main = main.read_text()
    queries = []
    for ratio, budget in [('0.2', 800), ('0.4', 600)]:
        coroutine.write_text(multiplied.replace('1 + 2, 0.2', f'1 + 2, {ratio}'))
        output = base / f'autopipe-{ratio}'
        generate('vulrtlgen', case, output, flags=AUTO)
        assert trace(run([output / 'run.sh'])) == multiply_trace
        report = transaction_report(output)
        assert [stage['internal_budget_ps'] for stage in report['prediction']['stages']] == [800, 1000, budget]
        assert {call['stage'] for call in report['transactions']} == {1, 3}
        search = Path(report['selection']).parent
        pool = json.loads((search / 'candidate-pool.json').read_text())['candidates']
        assert {tuple(row['grammar']) for row in pool} == {(0, 0), (8, 0)}
        traces = [json.loads(gzip.decompress(path.read_bytes())) for path in sorted((search / 'scores').glob('*.json.gz'))]
        queries.append([[(node, tuple(root['tau_ps'] for root in entry['roots']))
                         for node, entry in score['trace'][0]['conversions'].items()]
                        for score in traces if score['trace'] and 'conversions' in score['trace'][0]])
    assert all(queries) and queries[0] != queries[1]
    print('PASS AutoPipe: fixed stages, whole/split multiplication, local periods and identical trace', flush=True)

    # Change the service and its oracle while keeping the staged child source byte-identical.
    backend_flags = {backend: ['--auto-pipeline', '--target-backend', backend, *AUTO[3:]]
                     for backend in ('asap7', 'nangate45')}
    first_asap7 = base / 'autopipe-asap7-multiply-service'
    coroutine.write_text(multiplied)
    generate('vulrtlgen', case, first_asap7, flags=backend_flags['asap7'])
    assert trace(run([first_asap7 / 'run.sh'])) == multiply_trace

    top.write_text(original_top.replace('input * 3u + 1u', 'input ^ 85u')
                  .replace('value * 3u + 1u', 'value ^ 85u'))
    main.write_text(multiply_main.replace('106u;', '490u;')
                    .replace('3u * req1.value + 1u', 'req1.value ^ 85u')
                    .replace('3u * req2.value + 1u', 'req2.value ^ 85u'))
    xor_sim = base / 'multiply-xor-sim'
    generate('vulsimgen', case, xor_sim)
    xor_trace = trace(run([xor_sim / 'run.sh']))
    assert xor_trace != multiply_trace
    assert transaction_activity(xor_trace) == transaction_activity(multiply_trace)

    for backend, original in [('asap7', first_asap7), ('nangate45', base / 'autopipe-0.2')]:
        output = base / f'autopipe-{backend}-xor-service'
        generate('vulrtlgen', case, output, flags=backend_flags[backend])
        assert trace(run([output / 'run.sh'])) == xor_trace
        baseline_report = transaction_report(original)
        report = transaction_report(output)
        assert baseline_report['fixed_port_stages'] == report['fixed_port_stages']
        assert baseline_report['prediction'] == report['prediction']
        assert transaction_core(original) == transaction_core(output)

    split = base / 'autopipe-asap7-xor-service-split'
    generate('vulrtlgen', case, split, flags=backend_flags['asap7'][:-4] +
             ['--mul-block-widths', '8', '--add-limb-widths', '0'])
    assert trace(run([split / 'run.sh'])) == xor_trace
    split_report = transaction_report(split)
    selected = json.loads(Path(split_report['selection']).read_text())['selected_candidate']
    assert selected['grammar'] == [8, 0]
    first_report = transaction_report(first_asap7)
    assert split_report['fixed_port_stages'] == first_report['fixed_port_stages']
    print('PASS AutoPipe: backend and service exchange, including a forced split core', flush=True)

    top.write_text(top_source.replace('output = a + 10u;', 'output = a + (input << 23) + 10u;'))
    main.write_text(original_main.replace('26u;', '41943066u;').replace(
        '3u * req2.value + 11u', '3u * req2.value + (req2.value << 23) + 11u'))
    coroutine.write_text(annotated.replace('uint32_t b = a + 10u;',
        'uint32_t b = a + (input_value << 23) + 10u;'))
    add_sim = base / 'add-sim'
    add_rtl = base / 'add-segments'
    generate('vulsimgen', case, add_sim)
    generate('vulrtlgen', case, add_rtl, flags=['--auto-pipeline', '--target-backend', 'asap7',
             '--target-period-ps', '1500', '--mul-block-widths', '0', '--add-limb-widths', '8'])
    assert trace(run([add_rtl / 'run.sh'])) == trace(run([add_sim / 'run.sh']))
    add_report = transaction_report(add_rtl)
    add_selection = json.loads(Path(add_report['selection']).read_text())['selected_candidate']
    inventory = json.loads((Path(add_selection['folder']).parent / 'inventory.json').read_text())
    assert any(expansion['operation'] == 'add' and expansion['limb_width'] == 8
               and len(expansion['segments']) > 1 for expansion in inventory['expansions'])
    assert add_report['fixed_port_stages'] == first_report['fixed_port_stages']
    print('PASS AutoPipe: 8-bit adder segments and fixed-stage trace', flush=True)

    # Two calls share one physical port when they are opposite arms at the same stage.
    first = 'AT_STAGE(1, 0.2,\n             req1(input_value, a));'
    paired = annotated.replace(first,
        'if ((input_value & 1u) != 0u) AT_STAGE(1, 0.2, req1(input_value, a));\n'
        '    else AT_STAGE(1, 0.55, req1(input_value + 100u, a));')
    top.write_text(top_source.replace('input * 3u', '((input & 1u) ? input : input + 100u) * 3u'))
    main.write_text(original_main.replace('expected.req1_arg = req1.value;',
        'expected.req1_arg = (req1.value & 1u) ? req1.value : req1.value + 100u;').replace(
        '3u * req1.value + 1u', '3u * expected.req1_arg + 1u').replace(
        '3u * req2.value + 11u', '3u * ((req2.value & 1u) ? req2.value : req2.value + 100u) + 11u'))
    coroutine.write_text(paired)
    for name, tool, flags in [*BACKENDS, ('auto', 'vulrtlgen', backend_flags['asap7'])]:
        output = base / f'shared-port-{name}'
        generate(tool, case, output, flags=flags)
        assert 'TRANSACTION REFERENCE PASS' in run([output / 'run.sh'])
        if name == 'auto':
            report = transaction_report(output)
            assert abs(report['prediction']['stages'][0]['internal_budget_ps'] - 450) < 1e-9
    coroutine.write_text(paired.replace('else AT_STAGE(1, 0.55,', 'else AT_STAGE(2, 0.55,'))
    for tool in ('vulsimgen', 'vulrtlgen'):
        generate(tool, case, base / 'invalid', 'Repeated call')
    print('PASS same-stage shared-port branches and distinct-stage overlap rejection', flush=True)

    coroutine.write_text(annotated.replace(first,
        'if constexpr (0) AT_STAGE(2, 0.9, req1(0, a));\n    else ' + first))
    top.write_text(top_source)
    main.write_text(original_main)
    for name, tool, flags in BACKENDS:
        output = base / f'discarded-branch-{name}'
        generate(tool, case, output, flags=flags)
        assert trace(run([output / 'run.sh'])) == trace(reference_log)
    print('PASS inactive constexpr site with a different stage on the same port', flush=True)

    top.write_text(top_source)
    main.write_text(original_main)
    serial = annotated.replace(first, 'AT_STAGE(2, 0.2, req1(input_value, a));').replace(
        SECOND_REQUEST, 'AT_STAGE(2, 0.3, req2(b));')
    exclusive = serial.replace('AT_STAGE(2, 0.2, req1(input_value, a));\n    uint32_t b = a + 10u;\n    '
                               'AT_STAGE(2, 0.3, req2(b));',
        'if ((input_value & 1u) != 0u) AT_STAGE(2, 0.2, req1(input_value, a));\n'
        '    else AT_STAGE(2, 0.3, req2(a + 10u));\n    uint32_t b = a + 10u;')
    plain_auto = AUTO[:-4] + ['--mul-block-widths', '0', '--add-limb-widths', '0']
    for name, source, budget in [('serial', serial, 500), ('exclusive', exclusive, 700)]:
        coroutine.write_text(source)
        output = base / name
        generate('vulrtlgen', case, output, flags=plain_auto)
        assert transaction_report(output)['prediction']['stages'][1]['internal_budget_ps'] == budget
    for ratio, error in [('0.5', 'overbooked by 100 ps'), ('0.4', 'internal budget is 0 ps')]:
        coroutine.write_text(serial.replace('2, 0.2,', '2, 0.6,').replace('2, 0.3,', f'2, {ratio},'))
        generate('vulrtlgen', case, base / f'budget-error-{ratio}', error, plain_auto)
    print('PASS AutoPipe: serial sum, exclusive path maximum and two budget diagnostics', flush=True)

    # Thirteen decisions exceed the old truth-table cutoff. Exactly one
    # occurrence of the same physical request executes, even in the last arm.
    arms = ' else '.join(
        (f'if (input_value == {i}u) ' if i < 13 else '') +
        'AT_STAGE(1, 0.1, req1(input_value, a));' for i in range(14))
    coroutine.write_text(annotated.replace(first, arms))
    output = base / 'many-exclusive'
    generate('vulrtlgen', case, output, flags=plain_auto)
    assert transaction_report(output)['prediction']['stages'][0]['internal_budget_ps'] == 900
    assert trace(run([output / 'run.sh'])) == trace(reference_log)
    print('PASS AutoPipe: 14 mutually exclusive calls reserve one service', flush=True)

    # A single cycle spans both multipliers and a combinational service.
    # The same dependency must constrain allocation and final pricing.
    timing = base / 'timing'
    timing.mkdir()
    (timing / 'header.uh').write_text('')
    (timing / 'Top.vul').write_text('''
SERVICE(push, ARG(uint64_t) x, ARG(uint64_t) y);
QUERY(result, uint64_t);
CHILD_INSTANCE(Chain, pipe);
USE_CHILD_SERVICE(pipe, push, push_pipe, ARG(uint64_t) x, ARG(uint64_t) y);
USE_CHILD_QUERY(pipe, result, read_pipe, uint64_t);
CONNECT_CR_S(pipe, seed, respond);
SERVICE(respond, ARG(uint64_t) word, RESP(uint64_t) key) { key = word ^ 0xa531b4cb2e076d19ull; }
SERVICE(push, ARG(uint64_t) x, ARG(uint64_t) y) { push_pipe(x,y); }
QUERY(result, uint64_t) { return read_pipe(); }
''')
    (timing / 'Chain.vul').write_text('''
SERVICE(push, ARG(uint64_t) x, ARG(uint64_t) y);
QUERY(result, uint64_t);
REQUEST(seed, ARG(uint64_t) word, RESP(uint64_t) key);
PIPELINE(staged, 1, IREG(lhs, uint64_t), IREG(rhs, uint64_t), OREG(out, uint64_t)) {
    uint64_t key = 0;
    AT_STAGE(1, 0.1, seed(lhs * rhs, key));
    out = key * lhs;
}
SERVICE(push, ARG(uint64_t) x, ARG(uint64_t) y) { lhs.setnext(x); rhs.setnext(y); }
QUERY(result, uint64_t) { return out.get(); }
''')
    output = base / 'series'
    run([ROOT / 'build/vulrtlgen', '-t', timing / 'Top.vul', '-o', output,
         '--auto-pipeline', '--target-backend', 'asap7', '--target-period-ps', '1800',
         '--mul-block-widths', '0', '--add-limb-widths', '0'])
    report = transaction_report(output)
    assert report['selection_status'] == 'target_unmet'
    stage, = report['prediction']['stages']
    assert stage['internal_budget_ps'] == 1620
    multipliers = [o for o in report['prediction']['owners'] if o['kind'] == 'operator']
    assert len(multipliers) == 2
    assert abs(stage['comb_delay_ps'] - sum(o['delay_ps'] for o in multipliers)) < 1e-6
    search = Path(report['selection']).parent
    score, = (search / 'scores').glob('*.json.gz')
    allocation = json.loads(gzip.decompress(score.read_bytes()))['initial_allocation']
    deadline = max(e['deadline_ps'] for e in allocation['check']['endpoints'])
    assert abs(sum(allocation['budgets_ps'].values()) - deadline) < 1e-5
    print('PASS AutoPipe: same-cycle ARG to RESP connects both multiplication delays and budgets', flush=True)

    # Rejecting req1 leaves its response variable intact and enables req2 three cycles after launch.
    handshaken = annotated.replace('REQUEST(req1,', 'REQUEST(req1, handshake=1,').replace(
        'uint32_t a = 0;', 'uint32_t a = input_value + 40u;\n    bool accepted = false;').replace(
        first, 'AT_STAGE(1, 0.2, req1(input_value, a), accepted);').replace(
        'uint32_t b = a + 10u;', 'uint32_t b = a + (accepted ? 10u : 20u);').replace(
        SECOND_REQUEST, 'if (!accepted) ' + SECOND_REQUEST)
    coroutine.write_text(handshaken)
    top.write_text(top_source.replace('SERVICE(respond,', 'SERVICE(respond, ready=(value & 1u) != 0u,')
                  .replace('output = a + 10u;', 'output = (input & 1u) ? a + 10u : input + 60u;'))
    main.write_text(original_main.replace('if (req1.valid) {', 'if (req1.valid && (req1.value & 1u)) {')
                    .replace('''            ++expected.req2_count;
            expected.req2_arg = 3u * req2.value + 11u;
            expected.plain.value = expected.req2_arg;
            expected.manual.value = expected.req2_arg;''',
                             '''            const bool accepted = (req2.value & 1u) != 0u;
            const uint32_t result = accepted ? 3u * req2.value + 11u : req2.value + 60u;
            if (!accepted) {
                ++expected.req2_count;
                expected.req2_arg = result;
            }
            expected.plain.value = result;
            expected.manual.value = result;'''))
    handshake_trace = None
    handshake_auto = ['--auto-pipeline', '--target-backend', 'asap7', '--target-period-ps', '1000',
                      '--mul-block-widths', '0', '--add-limb-widths', '0']
    for name, tool, flags in [*BACKENDS, ('auto', 'vulrtlgen', handshake_auto)]:
        output = base / f'handshake-{name}'
        generate(tool, case, output, flags=flags)
        log = run([output / 'run.sh'])
        assert 'TRANSACTION REFERENCE PASS' in log
        if handshake_trace is None:
            handshake_trace = trace(log)
        assert trace(log) == handshake_trace
        if name == 'sim':
            code = next(output.rglob('manual.decl.hpp')).read_text()
            assert re.search(r'AT_STAGE\(1, [^)]+\) \*/ __vul_owner->req1\(', code)
            assert re.search(r'AT_STAGE\(3, [^)]+\) \*/ co_await .*__vul_owner->req2\(', code)
        if name == 'auto':
            report = transaction_report(output)
            assert report['fixed_port_stages']['__vul_transaction_req1__rdy__'] == 0
            assert '__vul_transaction_req1__rdy__' in report['transactions'][0]['response_ports']
            assert [stage['internal_budget_ps'] for stage in report['prediction']['stages']] == [800, 1000, 800]
    print('PASS handshake: same-cycle ready and response, rejection branch and fixed latency', flush=True)

    # A zero relative delay uses the same beat, including when the first request is rejected.
    coroutine.write_text(handshaken.replace('PIPELINE(staged, 3,', 'PIPELINE(staged, 1,').replace(
        SECOND_REQUEST, 'AFTER_CYCLES(0, 0.2, req2(b));'))
    top.write_text(top.read_text().replace('PIPELINE(plain, 3,', 'PIPELINE(plain, 1,'))
    main.write_text(main.read_text().replace('at_offset(3)', 'at_offset(1)').replace(
        'got.plain.value != expected.plain.value ||',
        "((got.plain.valid || phase[0] == 'r') && got.plain.value != expected.plain.value) ||"))
    for name, tool, flags in BACKENDS:
        output = base / f'handshake-same-cycle-{name}'
        generate(tool, case, output, flags=flags)
        assert 'TRANSACTION REFERENCE PASS' in run([output / 'run.sh'])
        if name == 'sim':
            code = next(output.rglob('manual.decl.hpp')).read_text()
            assert re.search(r'AT_STAGE\(1, [^)]+\) \*/ __vul_owner->req2\(', code)
            assert 'co_await vulstorage::PipelineRequest' not in code
    print('PASS handshake rejection and zero relative delay trigger the next request in the same cycle', flush=True)

    coroutine.write_text(annotated.replace(first, 'AT_STAGE(1, 0.2, req1(input_value, a), a);'))
    top.write_text(top_source)
    for tool in ('vulsimgen', 'vulrtlgen'):
        generate(tool, case, base / 'invalid', 'acceptance target requires a REQUEST with handshake=1')

    absolute_first = 'AT_STAGE(1, 0.2, req1(input_value, a));'
    relative_first = 'AFTER_CYCLES(1, 0.2, req1(input_value, a));'
    relative_second = 'AFTER_CYCLES(3, 0.2, req2(b));'
    relative = annotated.replace('PIPELINE(staged, 3,', 'PIPELINE(staged, 4,').replace(
        first, relative_first).replace(SECOND_REQUEST, relative_second)
    top.write_text(top_source.replace('PIPELINE(plain, 3,', 'PIPELINE(plain, 4,'))
    main.write_text(original_main.replace('at_offset(3)', 'at_offset(4)').replace(
        'const Input restart[] = {{66, true}, {}, {}, {}};',
        'const Input restart[] = {{66, true}, {}, {}, {}, {}};'))
    relative_trace = None
    for name, tool, flags in [*BACKENDS, ('auto', 'vulrtlgen', handshake_auto)]:
        coroutine.write_text(relative)
        output = base / f'relative-{name}'
        generate(tool, case, output, flags=flags)
        log = run([output / 'run.sh'])
        assert 'TRANSACTION REFERENCE PASS' in log
        if relative_trace is None:
            relative_trace = trace(log)
        assert trace(log) == relative_trace
        if name == 'auto':
            report = transaction_report(output)
            assert [(call['stage'], call['relative_cycles']) for call in report['transactions']] == [(1, 1), (4, 3)]
            assert [stage['internal_budget_ps'] for stage in report['prediction']['stages']] == [800, 1000, 1000, 800]

    # Both arms reach stage 1 before the relative request after their join.
    coroutine.write_text(relative.replace(relative_first,
        'if ((input_value & 1u) != 0u) ' + relative_first + '\n    else ' + absolute_first))
    for name, tool, flags in BACKENDS:
        output = base / f'relative-join-{name}'
        generate(tool, case, output, flags=flags)
        assert trace(run([output / 'run.sh'])) == relative_trace

    invalid_relative = [
        (relative.replace(relative_first, 'if (input_value != 22u) ' + absolute_first),
         'AFTER_CYCLES has a path-dependent arrival cycle'),
        (relative.replace('AFTER_CYCLES(3,', 'AFTER_CYCLES(4,'), 'AFTER_CYCLES resolves to stage 5'),
        (relative.replace('AFTER_CYCLES(1,', 'AFTER_CYCLES(0,'), 'AFTER_CYCLES resolves to stage 0'),
    ]
    for source, diagnostic in invalid_relative:
        coroutine.write_text(source)
        for tool in ('vulsimgen', 'vulrtlgen'):
            generate(tool, case, base / 'invalid', diagnostic)
    print('PASS relative delay: N+1/N+4, fixed and relative branch joins, and shared diagnostics', flush=True)

    # An early return ends the odd path at stage 2. Only the even path reaches the relative call.
    coroutine.write_text(annotated.replace(first + '\n    uint32_t b = a + 10u;\n    ' + SECOND_REQUEST,
        '''if ((input_value & 1u) != 0u) {
        AT_STAGE(2, 0.2, req1(input_value, a));
        output_value = a + 10u;
        return;
    }
    uint32_t b = input_value + 20u;
    AFTER_CYCLES(1, 0.2, req2(b));'''))
    top.write_text(top_source.replace('output = a + 10u;', 'output = (input & 1u) ? a + 10u : input + 20u;'))
    main.write_text(original_main.replace('const Input req1 = at_offset(1);', 'const Input req1 = at_offset(2);')
                    .replace('if (req1.valid) {', 'if (req1.valid && (req1.value & 1u)) {')
                    .replace('const Input req2 = at_offset(3);',
                             'const Input req2 = at_offset(1);\n        const Input out = at_offset(3);')
                    .replace('expected.plain.valid = req2.valid;', 'expected.plain.valid = out.valid;')
                    .replace('expected.manual.valid = req2.valid;', 'expected.manual.valid = out.valid;')
                    .replace('''        if (req2.valid) {
            ++expected.req2_count;
            expected.req2_arg = 3u * req2.value + 11u;
            expected.plain.value = expected.req2_arg;
            expected.manual.value = expected.req2_arg;
        }''', '''        if (req2.valid && !(req2.value & 1u)) {
            ++expected.req2_count;
            expected.req2_arg = req2.value + 20u;
        }
        if (out.valid) {
            const uint32_t value = (out.value & 1u) ? 3u * out.value + 11u : out.value + 20u;
            expected.plain.value = value;
            expected.manual.value = value;
        }'''))
    for name, tool, flags in [*BACKENDS, ('auto', 'vulrtlgen', handshake_auto)]:
        output = base / f'early-return-{name}'
        generate(tool, case, output, flags=flags)
        assert 'TRANSACTION REFERENCE PASS' in run([output / 'run.sh'])
    print('PASS early return ends one path while output is published at the declared latency', flush=True)

    top.write_text(top_source)
    main.write_text(original_main)
    helper_body = '''
HELPER() {
    uint32_t fetch_value(uint32_t value) {
        uint32_t response = 0;
        AT_STAGE(1, 0.2, req1(value, response));
        return response + 10u;
    }
    uint32_t compute_value(uint32_t value) {
        return fetch_value(value);
    }
}
'''
    nested = helper_body + annotated.replace(
        'uint32_t a = 0;\n    ' + first + '\n    uint32_t b = a + 10u;',
        'const uint32_t b = compute_value(input_value);').replace(
        SECOND_REQUEST, 'AFTER_CYCLES(2, 0.2, req2(b));')
    absolute = '''
HELPER() {
    uint32_t send_value(uint32_t value) {
        AT_STAGE(3, 0.2, req2(value));
        return value;
    }
}
''' + annotated.replace(SECOND_REQUEST + '\n    output_value = b;', 'output_value = send_value(b);')
    loop = 'CONFIG(ITERATIONS, 2);\n' + annotated.replace(first + '\n    uint32_t b = a + 10u;\n    ' + SECOND_REQUEST,
        '''uint32_t b = 0;
    for (int i = 0; i < ITERATIONS; ++i) {
        if constexpr (i == 0) {
            AT_STAGE(1 + 2 * i, 0.2, req1(input_value, a));
            b = a + 10u;
        } else {
            AT_STAGE(1 + 2 * i, 0.2, req2(b));
        }
    }''')
    relative_helper = absolute.replace('AT_STAGE(3, 0.2, req2(value));', 'AFTER_CYCLES(2, 0.2, req2(value));')
    shadow = 'CONFIG(BIAS, 10);\n' + nested.replace('return response + 10u;',
        'return response + uint32_t(Int<32>(BIAS).at<31, 0>());').replace(
        'const uint32_t b = compute_value(input_value);',
        'uint32_t BIAS = 20u;\n    const uint32_t b = compute_value(input_value + BIAS - 20u);')
    # Folding away the only timed operation must leave a plain helper and
    # preserve the reference's computed reset value (5 * 3 + 1 + 10).
    folded = '''
CONFIG(BIAS, 10);
HELPER() {
    uint32_t add_bias(uint32_t value) {
        if constexpr (0) SAMPLE_AT(1, calls1, value);
        return value + BIAS;
    }
}
''' + top_source.replace('output = a + 10u;', 'uint32_t BIAS = 20u;\n    output = add_bias(a);')
    for scenario, source in [('nested-helper', nested), ('absolute-helper', absolute),
                             ('shadowed-config', shadow),
                             ('relative-helper', relative_helper), ('counted-loop', loop),
                             ('loop-arithmetic', (REFERENCE / 'LoopArithmetic.vul').read_text())]:
        top.write_text(folded if scenario == 'shadowed-config' else top_source)
        coroutine.write_text(source)
        for name, tool, flags in [*BACKENDS, ('auto', 'vulrtlgen', handshake_auto)]:
            output = base / f'{scenario}-{name}'
            generate(tool, case, output, flags=flags)
            assert trace(run([output / 'run.sh'])) == trace(reference_log)
            if name == 'auto':
                calls = transaction_report(output)['transactions']
                assert [(call['port'], call['stage']) for call in calls] == [('req1', 1), ('req2', 3)]
                assert all('Coroutine.vul:' in call['location'] for call in calls)
        print(f'PASS {scenario}: matches original cycle trace on all generation paths', flush=True)

    same_cycle_loop = loop.replace('PIPELINE(staged, 3,', 'PIPELINE(staged, 1,').replace(
        '1 + 2 * i,', '1,')
    coroutine.write_text(same_cycle_loop)
    top.write_text(top_source.replace('PIPELINE(plain, 3,', 'PIPELINE(plain, 1,'))
    main.write_text(original_main.replace('at_offset(3)', 'at_offset(1)').replace(
        'got.plain.value != expected.plain.value ||',
        "((got.plain.valid || phase[0] == 'r') && got.plain.value != expected.plain.value) ||"))
    for name, tool, flags in BACKENDS:
        output = base / f'counted-loop-same-cycle-{name}'
        generate(tool, case, output, flags=flags)
        assert 'TRANSACTION REFERENCE PASS' in run([output / 'run.sh'])
    print('PASS counted loop preserves the same-cycle response dependency between iterations', flush=True)

    top.write_text(top_source)
    main.write_text(original_main)
    coroutine.write_text(annotated.replace(
        SECOND_REQUEST, 'for (int i = 0; i < 2; ++i) { AT_STAGE(2 + i, 0.2, req2(b)); }'))
    for tool in ('vulsimgen', 'vulrtlgen'):
        diagnostic = generate(tool, case, base / 'invalid', 'Repeated call')
        assert "REQUEST 'req2' stage 2" in diagnostic and "REQUEST 'req2' stage 3" in diagnostic
    print('PASS counted loop diagnoses a port conflict across overlapping pipeline instances', flush=True)

    invalid_control = [
        (nested.replace('return response + 10u;', 'return compute_value(response);'),
         "Recursive timed HELPER call to 'compute_value'"),
        (nested.replace('return response + 10u;', 'response += 10u;'),
         "Timed HELPER 'fetch_value' must return a value on every path"),
        (absolute.replace('AT_STAGE(3, 0.2, req2(value));', 'AT_STAGE(1, 0.2, req2(value));')
                 .replace(first, 'AT_STAGE(2, 0.2, req1(input_value, a));'),
         'Fixed-stage request order moves backwards'),
        (nested + '\nTICK_IMPL() { compute_value(0); }\n',
         'Timed HELPER may only be called from PIPELINE or another timed HELPER'),
        (loop.replace('int i = 0; i < ITERATIONS;', 'unsigned i = 0; i < -1;'),
         'Timed for loop bounds and its final increment must fit the index type'),
    ]
    for source, error in invalid_control:
        coroutine.write_text(source)
        for tool in ('vulsimgen', 'vulrtlgen'):
            generate(tool, case, base / 'invalid', error)
    print('PASS shared diagnostics for invalid cross-function control flow', flush=True)
