#!/usr/bin/env python3
"""Check generated coroutine execution against the fixed-stage reference."""
from pathlib import Path
import gzip
import json
import os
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

    invalid = {
        'AT_STAGE(0, 0.2, req2(b));': 'must be between 1 and 3',
        'AT_STAGE(4, 0.2, req2(b));': 'must be between 1 and 3',
        'AT_STAGE(3, 1.1, req2(b));': 'reserve ratio must be a number between 0 and 1',
        'AT_STAGE(3, nan, req2(b));': 'reserve ratio must be a number between 0 and 1',
        'AT_STAGE(3, 0.2, unknown(b));': 'does not name a declared REQUEST',
        'AT_STAGE(3, 0.2, req2());': "Wrong number of arguments to REQUEST 'req2'",
        'auto invalid = AT_STAGE(3, 0.2, req2(b));': 'must annotate a standalone statement',
        'AT_STAGE(3, 0.2, AT_STAGE(3, 0.2, req2(b)));': 'annotation cannot be nested',
        'AT_STAGE(1, 0.2, req1(input_value, a));': 'Repeated call',
        'AT_STAGE(3, 0.2, req1(input_value, a));': 'Repeated call',
    }
    for call, error in invalid.items():
        coroutine.write_text(annotated.replace(SECOND_REQUEST, call))
        for tool in ('vulsimgen', 'vulrtlgen'):
            diagnostic = generate(tool, case, base / 'invalid', error)
            assert 'Coroutine.vul' in diagnostic, diagnostic
    coroutine.write_text(annotated.replace('AT_STAGE(1, 0.2,', 'AT_STAGE(3, 0.2,').replace(
        SECOND_REQUEST, 'AT_STAGE(1, 0.2, req2(b));'))
    for tool in ('vulsimgen', 'vulrtlgen'):
        generate(tool, case, base / 'invalid', "REQUEST 'req2' at stage 1 follows 'req1' at stage 3")
    print(f'PASS {len(invalid) + 1} shared annotation and connectivity diagnostics', flush=True)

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

    top.write_text(top_source)
    main.write_text(original_main)
    first = 'AT_STAGE(1, 0.2,\n             req1(input_value, a));'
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
