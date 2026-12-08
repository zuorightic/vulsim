"""Compiled fixture graphs and independent release-candidate predictions for both processes."""
import gzip
import json
import math
from pathlib import Path
import re
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tools.autopipe import resources
from tools.autopipe import workload_diagnostic
from tools.autopipe import transition_incidence_features_v10 as reduction_features
from tools.autopipe.resources import runtime
from tools.autopipe.workload_demand import Graph


class FrozenPredictionTests(unittest.TestCase):
    def test_nangate45_constant_mul_area_on_frozen_bit_patterns(self):
        prices = runtime('nangate45').prices
        flow = dict(target_platform='nangate45', profile_sha256=prices.profile_sha256,
                    evaluation_stage='grt', target_period_ps=2045, abc_target_ps=2045)
        for constant, expected in ((0x1000003fffff, 7590.723605570553),
                                   (0x155555555555, 9999.107375467705)):
            with self.subTest(constant=hex(constant)):
                producer = dict(operation='mul', lhs_width=88, rhs_width=45, arithmetic_width=133,
                                result_lo=88, result_width=45, value_width=45, status='none',
                                lhs_zero_hex='0x0', lhs_one_hex='0x0', rhs_one_hex=hex(constant),
                                rhs_zero_hex=hex(((1 << 45) - 1) ^ constant), carry='zero', capture_banks=1)
                captures = [dict(banks=1, declared_width=45, result_bit_map=list(range(45)))]
                query = dict(version='arithmetic-workload-query-v2', flow_context=flow,
                             local_context=dict(producer=producer, consumers=[], captures=captures))
                self.assertAlmostEqual(prices.operator_price(query)['area_um2'], expected, places=7)

    def test_asap7_diagnostic_sub_and_compare_boundary(self):
        contract = runtime('asap7').contract
        for name in ('Sub', 'Compare'):
            with self.subTest(family=name):
                shell = contract['families'][name]
                self.assertAlmostEqual(shell['H_char_ps'], 114.844695)
                self.assertEqual(shell['alpha'], 1.0)
                self.assertEqual(shell['sources'], 55)
                self.assertFalse(shell['qualified'])

    def test_state_projection_uses_valid_graph_node(self):
        graph = Graph(dict(version='prospective-workload-graph-v1', nodes=[
            dict(id=0, width=7), dict(id=1, width=1)], ports=[
            dict(name='vul_port_iv', input=True, width=7, nodes=[0]),
            dict(name='__vul_port_iv', input=True, width=1, nodes=[1])]))
        state = dict(valid_input_rtl_name='vul_port_iv', slots=[
            dict(valid=True, origin=1, variable_bits=1, external_capture=True)])
        projection = workload_diagnostic.state_projection(graph, state, 1, 1200)
        self.assertEqual(projection['input_widths'], [7])
        self.assertEqual(projection['total_FF_bits'], 9)

    def test_vul_workload_arithmetic_matches_bundled_source(self):
        for name in ('mul128', 'dot16', 'horner64', 'barrett64', 'karatsuba256', 'montgomery256', 'ntt8x64'):
            with self.subTest(workload=name):
                folder = resources.EXAMPLES / name
                source = (folder / 'source.cpp').read_text()
                vul = (folder / 'TopModule.vul').read_text()
                original = re.search(r'^void workload_top\(\) \{\n(.*?)^\}', source, re.M | re.S)
                wrapped = re.search(r'^PIPELINE\([\s\S]*?^\) \{\n(.*?)^\}', vul, re.M | re.S)
                self.assertIsNotNone(original)
                self.assertIsNotNone(wrapped)
                self.assertEqual(original[1], re.sub(r'^\s*//[^\n]*\n', '', wrapped[1], flags=re.M))

    def test_g_member_rejects_separate_billing(self):
        data = json.loads(gzip.decompress(Path(__file__).with_name('frozen_predictions.json.gz').read_bytes()))
        fixture = next(f for f in data['fixtures'] if f['platform']=='asap7' and f['owners']['G_regions'])
        model = runtime('asap7')
        owners = fixture['owners']
        group = owners['G_regions'][0]
        internal = next(i for i in group['members'] if i != group['root'])
        for kind in ('operators', 'functional_logic'):
            with self.subTest(kind=kind):
                duplicate = dict(owners['operators'][0], node=internal) if kind=='operators' else internal
                invalid = dict(owners, **{kind: owners[kind]+[duplicate]})
                with self.assertRaisesRegex(ValueError, 'overlapping G member'):
                    model.evaluate(Graph(fixture['graph']), fixture['view'], fixture['state'], invalid)

    def test_saved_complete_candidate_predictions(self):
        data = json.loads(gzip.decompress(Path(__file__).with_name('frozen_predictions.json.gz').read_bytes()))
        self.assertEqual(data['schema'], 'frozen-v10-prediction-regression-v1')
        self.assertEqual(len(data['fixtures']), 13)
        oracle = resources.read(Path(__file__).with_name('direct_predictions.json'))
        self.assertEqual(oracle['fixture_sha256'], resources.sha(Path(__file__).with_name('frozen_predictions.json.gz')))
        self.assertEqual(set(oracle['expected']), {f['id'] for f in data['fixtures']})
        for fixture in data['fixtures']:
            with self.subTest(candidate=fixture['id']):
                model = runtime(fixture['platform'], propagate_known_bits=False)
                graph = Graph(fixture['graph'])
                queries = fixture['owner_queries']
                kwargs = dict(owner_queries={int(k):v for k,v in queries.items()}) if queries else {}
                # Parameters and prospective graphs are already in memory.
                # No physical labels, external files or tools may supply a price.
                with patch('builtins.open', side_effect=AssertionError('online file read')), \
                     patch('io.open', side_effect=AssertionError('online pathlib read')), \
                     patch('subprocess.Popen', side_effect=AssertionError('online backend call')):
                    actual = model.evaluate(graph, fixture['view'], fixture['state'], fixture['owners'], **kwargs)
                self.compare(oracle['expected'][fixture['id']], actual)
                Graph.origins.cache_clear()
                Graph.roots.cache_clear()

    def compare(self, expected, actual):
        if isinstance(expected, dict):
            for key, value in expected.items():
                self.assertIn(key, actual)
                self.compare(value, actual[key])
        elif isinstance(expected, list):
            self.assertEqual(len(expected), len(actual))
            for a, b in zip(expected, actual):
                self.compare(a, b)
        elif isinstance(expected, (int, float)) and not isinstance(expected, bool):
            self.assertTrue(math.isclose(expected, actual, rel_tol=1e-12, abs_tol=1e-7), (expected, actual))
        else:
            self.assertEqual(expected, actual)

    def test_resource_drift_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / 'models'
            shutil.copytree(resources.MODELS, folder)
            with patch.object(resources, 'MODELS', folder):
                resources.verify_models()
                for name in ('asap7/response.json', 'asap7/direct-structure.json',
                             'nangate45/direct-structure.json'):
                    with self.subTest(file=name):
                        path = folder / name
                        original = path.read_bytes()
                        path.write_bytes(original + b' ')
                        with self.assertRaisesRegex(ValueError, 'frozen model resource changed'):
                            resources.verify_models()
                        path.write_bytes(original)

    def test_equivalent_period_on_nearly_tied_karatsuba_proposals(self):
        # Two proposals differ by one float64 ULP. Choosing the other branch
        # changes a real owner's equivalent period by more than 16 ps.
        case = json.loads(gzip.decompress(Path(__file__).with_name('karatsuba_budget.json.gz').read_bytes()))
        model = runtime('asap7', propagate_known_bits=False)
        result = model.optimize(Graph(case['graph']), dict(placement=case['placement']), case['state'], case['owners'])
        expected = case['response']
        self.assertEqual(result['best_variant_id'], expected['best'])
        phase, variant = map(int, result['best_variant_id'].split(':'))
        query = result['trace'][phase]['variants'][variant]['actual_queries'][expected['root']]
        self.assertAlmostEqual(query['flow_context']['target_period_ps'], expected['period_ps'], places=7)

    def test_reduction_geometry_reused_without_reusing_clock_features(self):
        query = dict(output_bits=12, terms=[
            [[source, bit, bit + offset] for bit in range(8)]
            for source, offset in enumerate((0, 2, 4))
        ], target_ps=1200)
        build_features = reduction_features.reduction_features
        prices = runtime('asap7').prices
        with patch.object(reduction_features, 'reduction_features', wraps=build_features) as builder:
            reference = build_features(query)['intensive']
            for period in (1200, 1., 965.321, 6000., 100000.):
                request = dict(query, target_ps=period)
                expected = build_features(request)['intensive']
                self.assertEqual(expected, reduction_features.intensive_features_at_period(reference, period))
                prices.reduction_price(request)
            with self.assertRaisesRegex(ValueError, 'positive numerical T'):
                prices.reduction_price(dict(query, target_ps=True))
            builder.assert_called_once()

    def test_nangate_platform_identity_is_required(self):
        data = json.loads(gzip.decompress(Path(__file__).with_name('frozen_predictions.json.gz').read_bytes()))
        fixture = next(r for r in data['fixtures'] if r['platform'] == 'nangate45')
        model = runtime('nangate45')
        fixture['owners']['profile_sha256'] = 'wrong-platform'
        with self.assertRaisesRegex(ValueError, 'profile mismatch'):
            model.evaluate(Graph(fixture['graph']), fixture['view'], fixture['state'], fixture['owners'])


if __name__ == '__main__':
    unittest.main()
