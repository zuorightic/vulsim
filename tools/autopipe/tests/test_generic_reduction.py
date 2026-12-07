import copy
import math
import unittest

from tools.autopipe.direct_structure import curve, parameters, reduction_features, reduction_load_statistics
from tools.autopipe.resources import runtime


def mixed_load():
    return dict(
        output_bits=8,
        terms=[[[source, bit, bit] for bit in range(8)] for source in range(3)],
        consumers=['add', 'ult'],
        loads=[
            dict(op='add', width=4, args=[['p2', 'p3', 'p4', 'p5'], ['i0'] * 4], out=[0, 1, 2, 3]),
            dict(op='ult', width=1, args=[['p2', 'p2', 'p4'], ['c0_0', 'i0', '0']], out=[0]),
        ],
        input_bits=24,
        direct_captures=[[0, 1, 2], [2]],
    )


class GenericReductionTests(unittest.TestCase):
    def test_mixed_pins_share_coverage_and_keep_registered_features(self):
        local = mixed_load()
        for new_op in ('ult', 'xor'):
            with self.subTest(operation=new_op):
                local['loads'][1]['op'] = local['consumers'][1] = new_op
                stats = reduction_load_statistics(local)
                self.assertEqual((stats['driven_bits'], stats['operand_pin_count'], stats['peak_operand_fanout']),
                                 (4, 7, 3))
                self.assertEqual(stats['pin_uses_by_operation'], {'add': 4, new_op: 3})
                self.assertEqual(stats['direct_capture_pin_count'], 4)
                self.assertIsNone(stats['direct_gate_input_count'])
                port = stats['consumers'][1]['ports'][0]
                self.assertEqual(port['pin_count'], 3)
                self.assertEqual([r['g_lo'] for r in port['bit_runs']], [2, 2, 4])
                features = reduction_features(local)
                area, shape = features['area_um2']
                self.assertEqual(area['add_loaded_bits'], 4)
                for name, value in [('fraction_driven', .5), ('capture_bit_ratio', .5),
                                    ('load_peak', math.log1p(3)), ('load_add', math.log1p(.5))]:
                    self.assertAlmostEqual(shape[name], value)

                for platform in ('asap7', 'nangate45'):
                    prices = runtime(platform).prices
                    query = dict(target_ps=1200, compiled_load=local)
                    region = dict(root=17, stage=1, consumer_nodes=[18, 22], query=query)
                    direct = prices.reduction_price(query)
                    with prices.compiled_regions(dict(G_regions=[region])) as bound:
                        bound_price = prices.reduction_price(bound['G_regions'][0]['query'])
                        self.assertEqual(direct, bound_price)
                        self.assertGreater(direct['delay_ps'], 0)
                        self.assertGreater(direct['area_um2'], 0)
                        self.assertEqual(direct['generic_wiring_accuracy_pending'], [new_op])
                        report, = bound['G_load_estimates']
                        self.assertEqual((report['root'], report['stage']), (17, 1))
                        self.assertEqual([(c['node'], c['pricing']) for c in report['consumers']],
                                         [(18, 'registered'), (22, 'generic_wiring')])

    def test_invalid_mapping_identifies_region_port_and_pin(self):
        prices = runtime('asap7').prices
        for bad in ('p8', 'p-1', 'i24', 'c2_0', 'c0_9', 'unknown'):
            local = mixed_load()
            local['loads'][0]['declared_width'] = 8
            local['loads'][1]['args'][0][2] = bad
            region = dict(root=17, stage=1, consumer_nodes=[18, 22], query=dict(compiled_load=local))
            with self.subTest(bad=bad), self.assertRaisesRegex(
                    ValueError, r'G 17 at stage 1: G consumer 1 \(ult\) port 0 bit 2: invalid origin'):
                with prices.compiled_regions(dict(G_regions=[region])):
                    self.fail('unexpectedly accepted invalid wiring')

    def test_live_result_prefix_and_declared_consumer_width_differ(self):
        local = mixed_load()
        local['loads'][0]['declared_width'] = 8
        local['loads'][1]['args'][1][0] = 'c0_7'
        stats = reduction_load_statistics(local)
        self.assertEqual(stats['operand_pin_count'], 7)
        legacy = copy.deepcopy(local)
        del legacy['loads'][0]['declared_width']
        self.assertEqual(reduction_load_statistics(legacy), stats)

    def test_separate_final_adder_below_declared_width(self):
        terms = [[[source, bit, bit] for bit in range(width)]
                 for source, width in enumerate((17, 20, 24, 32))]
        for platform in ('asap7', 'nangate45'):
            prices = runtime(platform).prices
            for ordered, separate in ((terms, True), (terms[-1:] + terms[:-1], False)):
                with self.subTest(platform=platform, separate=separate):
                    local = dict(output_bits=64, terms=ordered, loads=[], consumers=[],
                                 direct_captures=[list(range(32))])
                    baseline = {key: curve(1200, parameters(prices.models['G'][key], desc))
                                for key, desc in reduction_features(local).items()}
                    result = prices.reduction_price(dict(target_ps=1200, compiled_load=local))
                    self.assertEqual(result['area_um2'], baseline['area_um2'])
                    if platform == 'asap7' and separate:
                        self.assertGreater(result['delay_ps'], baseline['delay_ps'])
                    else:
                        self.assertEqual(result['delay_ps'], baseline['delay_ps'])


if __name__ == '__main__':
    unittest.main()
