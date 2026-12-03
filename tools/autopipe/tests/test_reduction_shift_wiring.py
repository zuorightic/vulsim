import unittest

from tools.autopipe.reduction_loads import bind_reduction_loads
from tools.autopipe.workload_demand import Graph


def operand(source, width):
    return dict(node=source, width=width, signed=False)


def literal(value, width):
    return dict(node=None, width=width, signed=False, literal_hex=hex(value))


def node(index, operation, width, *args, **fields):
    result = dict(id=index, operation=operation, width=width, operands=list(args),
                  constant=False, known_one_hex='0', known_zero_hex='0')
    result.update(fields)
    return result


def graph(nodes, outputs):
    ports = [dict(input=False, width=nodes[n]['width'], nodes=[n]) for n in outputs]
    return Graph(dict(version='prospective-workload-graph-v1', nodes=nodes, ports=ports), reduction_loads=True)


class ReductionShiftWiringTests(unittest.TestCase):
    def tearDown(self):
        Graph.origins.cache_clear()

    def test_constant_shift_crosses_slice_concat_then_capture_or_comparison(self):
        # Upper four source bits appear twice at distinct comparator pins.
        nodes = [node(i, 'input', 8) for i in range(3)] + [
            node(3, 'add', 8, operand(0, 8), operand(1, 8)),
            node(4, 'add', 8, operand(3, 8), operand(2, 8)),
            node(5, 'shr', 8, operand(4, 8), literal(3, 32)),
            node(6, 'slice', 4, operand(5, 8), lo=1),
            node(7, 'concat', 8, operand(6, 4), operand(6, 4)),
            node(8, 'ult', 1, operand(7, 8), operand(2, 8))]
        g = graph(nodes, [6, 8])
        self.assertEqual(g.demand[4], {4, 5, 6, 7})
        self.assertTrue(g.wire_equivalent(5))
        self.assertEqual(g.origins(5)[5:], ('0', '0', '0'))
        ordinary = Graph(g.raw)
        self.assertFalse(ordinary.wire_equivalent(5))
        slots = [dict(origin=6, declared_width=4, stage=1, valid=False, variable_bits=4)]
        region = dict(root=4, stage=0, members=[3, 4], output_bits=8,
                      terms=[[[i, b, b] for b in range(8)] for i in range(3)],
                      query=dict(capture_banks=1, consumer_count=1))
        result = bind_reduction_loads(ordinary, dict(placement=[0]*9), dict(slots=slots),
                                      dict(G_regions=[region]))['G_regions'][0]
        local = result['query']['compiled_load']
        self.assertEqual(result['consumer_nodes'], [8])
        self.assertEqual(local['consumers'], ['ult'])
        self.assertEqual(local['direct_captures'], [[4, 5, 6, 7]])
        self.assertEqual(local['loads'][0]['args'][0], ['p4', 'p5', 'p6', 'p7'] * 2)

    def test_constant_nodes_overshifts_and_dynamic_shift(self):
        for shift in (0, 3, 8, 1 << 96):
            with self.subTest(shift=shift):
                nodes = [node(0, 'input', 8),
                         node(1, 'wire', 97, literal(shift, 97),
                              constant=True, known_one_hex=hex(shift)),
                         node(2, 'shr', 8, operand(0, 8), operand(1, 97))]
                g = graph(nodes, [2])
                live = list(range(min(8, shift), 8))
                self.assertEqual(g.origins(2), tuple((0, b) for b in live) + ('0',)*(8-len(live)))
                self.assertEqual(g.demand[0], set(live))
                self.assertFalse(g.demand[1])

        nodes = [node(0, 'input', 8), node(1, 'input', 3),
                 node(2, 'shr', 8, operand(0, 8), operand(1, 3))]
        g = graph(nodes, [2])
        self.assertFalse(g.wire_equivalent(2))
        self.assertEqual(g.load_operand(2, 0), tuple((0, b) for b in range(8)))
        self.assertEqual(g.load_operand(2, 1), tuple((1, b) for b in range(3)))

    def test_bypassed_and_undemanded_boolean_lanes(self):
        nodes = [node(0, 'input', 4),
                 node(1, 'input', 4, known_zero_hex='1', known_one_hex='2'),
                 node(2, 'and', 4, operand(0, 4), operand(1, 4)),
                 node(3, 'slice', 3, operand(2, 4), lo=0)]
        g = graph(nodes, [3])
        self.assertEqual(g.origins(2), ('0', (0, 1), (2, 2), (2, 3)))
        self.assertEqual(g.load_operand(2, 0), ('0', '0', (0, 2), '0'))
        self.assertEqual(g.demand[0], {1, 2})
        self.assertEqual(g.demand[1], {2})

    def test_single_bit_after_two_boolean_consumers(self):
        nodes = [node(i, 'input', 4) for i in range(5)] + [
            node(5, 'add', 4, operand(0, 4), operand(1, 4)),
            node(6, 'add', 4, operand(5, 4), operand(2, 4)),
            node(7, 'and', 4, operand(6, 4), operand(3, 4)),
            node(8, 'xor', 4, operand(7, 4), operand(4, 4)),
            node(9, 'bitselect', 1, operand(8, 4), bit=0)]
        g = graph(nodes, [9])
        region = dict(root=6, stage=0, members=[5, 6], output_bits=4,
                      terms=[[[i, b, b] for b in range(4)] for i in range(3)],
                      query=dict(capture_banks=1, consumer_count=1))
        slots = [dict(origin=6, declared_width=4, stage=1, valid=False, variable_bits=4)]
        bound = bind_reduction_loads(g, dict(placement=[0]*10), dict(slots=slots),
                                     dict(G_regions=[region]))['G_regions'][0]
        local = bound['query']['compiled_load']
        self.assertEqual(g.demand[7], {0})
        self.assertEqual(g.demand[6], {0})
        self.assertEqual(local['consumers'], ['and'])
        self.assertEqual(local['loads'][0]['args'][0], ['p0', '0', '0', '0'])
        self.assertEqual(local['direct_captures'], [[0]])

    def test_subtract_does_not_load_high_half_when_only_low_outputs_used(self):
        nodes = [node(i, 'input', 4) for i in range(4)] + [
            node(4, 'add', 4, operand(0, 4), operand(1, 4)),
            node(5, 'add', 4, operand(4, 4), operand(2, 4)),
            node(6, 'concat', 8, operand(5, 4), operand(3, 4)),
            node(7, 'sub', 8, operand(6, 8), literal(1, 8)),
            node(8, 'slice', 4, operand(7, 8), lo=0)]
        g = graph(nodes, [5, 8])
        region = dict(root=5, stage=0, members=[4, 5], output_bits=4,
                      terms=[[[i, b, b] for b in range(4)] for i in range(3)],
                      query=dict(capture_banks=1, consumer_count=0))
        slots = [dict(origin=5, declared_width=4, stage=1, valid=False, variable_bits=4)]
        bound = bind_reduction_loads(g, dict(placement=[0]*9), dict(slots=slots),
                                     dict(G_regions=[region]))['G_regions'][0]
        local = bound['query']['compiled_load']
        self.assertEqual(local['consumers'], [])
        self.assertEqual(local['direct_captures'], [[0, 1, 2, 3]])
