"""Scoring facts follow declared RTL widths and the compiled arithmetic requests."""
import gzip
import json
from pathlib import Path
import unittest

from tools.autopipe.operator_known_bits import KnownBits, bind_operator_known_bits
from tools.autopipe.resources import runtime
from tools.autopipe.workload_demand import Graph


def node(index, width, operation, *args):
    return dict(id=index, width=width, operation=operation, operands=args, constant=False,
                known_zero_hex='0', known_one_hex='0')


def operand(width, index=None, literal=None):
    return dict(width=width, node=index, literal_hex=None if literal is None else hex(literal), signed=False)


class OperatorKnownBitsTests(unittest.TestCase):
    def test_deep_scoring_dependency_chain(self):
        depth = 2048
        nodes = [node(i, 8, 'wire', operand(8, i + 1)) for i in range(depth)]
        nodes.append(node(depth, 8, 'add', operand(8, literal=0xef), operand(8, literal=1)))
        graph = Graph(dict(version='prospective-workload-graph-v1', nodes=nodes, ports=[]))
        facts = KnownBits(graph)
        self.assertEqual(facts.result(0), (0x0f, 0xf0))
        self.assertEqual(facts.result(1), (0x0f, 0xf0))

    def test_product_high_word_is_dynamic(self):
        nodes = [
            node(0, 32, 'input'), node(1, 32, 'input'),
            node(2, 64, 'mul', operand(32, 0), operand(32, 1)),
            dict(node(3, 32, 'slice', operand(64, 2)), lo=32),
            node(4, 32, 'mul', operand(32, 0), operand(32, 1)),
            node(5, 64, 'wire', operand(32, 4)),
        ]
        graph = Graph(dict(version='prospective-workload-graph-v1', nodes=nodes,
                           ports=[dict(input=True, name='a', width=32, nodes=[0]),
                                  dict(input=True, name='b', width=32, nodes=[1])]))
        facts = KnownBits(graph)
        self.assertEqual(facts.result(2), (0, 0))
        self.assertEqual(facts.result(3), (0, 0))
        self.assertEqual(facts.result(5), (0xffffffff00000000, 0))
        self.assertEqual(graph.evaluate(dict(a=0xffffffff, b=0xffffffff))[3], 0xfffffffe)

    def test_constant_comparison_selects_true_operand(self):
        nodes = [
            node(0, 5, 'input'),
            node(1, 1, 'ult', operand(5, 0), operand(6, literal=32)),
            node(2, 8, 'mux', operand(1, 1), operand(8, literal=0x55), operand(4, literal=10)),
            node(3, 1, 'eq', operand(5, 0), operand(6, literal=32)),
            node(4, 1, 'ult', operand(5, 0), operand(4, literal=8)),
        ]
        graph = Graph(dict(version='prospective-workload-graph-v1', nodes=nodes,
                           ports=[dict(input=True, name='x', width=5, nodes=[0])]))
        facts = KnownBits(graph)
        self.assertEqual(facts.result(1), (0, 1))
        self.assertEqual(facts.result(2), (0xaa, 0x55))
        self.assertEqual(facts.result(3), (1, 0))
        self.assertEqual(facts.result(4), (0, 0))
        self.assertEqual([graph.evaluate(dict(x=x))[4] for x in (7, 8)], [1, 0])

    def test_fixed_ntt_request_and_price_cache(self):
        path = Path(__file__).with_name('frozen_predictions.json.gz')
        with gzip.open(path, 'rt') as stream:
            fixtures = json.load(stream)['fixtures']
        case = next(f for f in fixtures if f['id'] == 'asap7-ntt8x64-L16-T800-D')
        graph = Graph(case['graph'])
        owners = case['owners']
        self.addCleanup(Graph.origins.cache_clear)
        bound = bind_operator_known_bits(graph, owners)
        before, after = ({r['node']: r['query'] for r in bundle['operators']}
                         for bundle in (owners, bound))
        for i in (299, 302, 308):
            spec = after[i]['local_context']['producer']
            self.assertEqual(spec['lhs_width'], 128)
            self.assertEqual(int(spec['lhs_zero_hex'], 16), 0xffff0000000000000000ffffffffffff)
            self.assertEqual(before[i]['local_context']['captures'], after[i]['local_context']['captures'])
        prices = runtime('asap7').prices
        old = prices.operator_price(before[299])
        corrected = prices.operator_price(after[299])
        self.assertAlmostEqual(old['area_um2'], 963.92, places=2)
        self.assertAlmostEqual(corrected['area_um2'], 443.70, places=2)
        self.assertEqual(prices.operator_price(before[299]), old)
        self.assertEqual(prices.operator_price(after[299]), corrected)
