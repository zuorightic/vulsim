#!/usr/bin/env python3
"""Check generated coroutine execution against the fixed-stage reference."""
from pathlib import Path
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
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
        'for (int i = 0; i < 2; ++i) { AT_STAGE(3, 0.2, req2(b)); }':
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
    assert split_report['fixed_port_stages'] == transaction_report(first_asap7)['fixed_port_stages']
    print('PASS AutoPipe: backend and service exchange, including a forced split core', flush=True)

    # The original VUL request can also drive the independent Python CLI.
    first_report = transaction_report(first_asap7)
    selected_by_vul = Path(first_report['selection'])
    direct = base / 'autopipe-python'
    run([sys.executable, '-B', '-m', 'tools.autopipe', 'generate', '--source-request',
         selected_by_vul.parents[1] / 'source-request.json', '--platform', 'asap7',
         '--period-ps', '1000', '--latency', '3', '--method', 'D',
         '--mul-block-widths', '0,8', '--add-limb-widths', '0', '--out', direct])
    integrated = json.loads(selected_by_vul.read_text())
    standalone = json.loads((direct / 'selection.json').read_text())
    assert standalone['prediction'] == integrated['prediction']
    assert standalone['selected_candidate']['placement'] == integrated['selected_candidate']['placement']
    assert standalone['rtl_sha256'] == integrated['rtl_sha256']
    print('PASS AutoPipe: VUL and Python source-request parity', flush=True)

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
