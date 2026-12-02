import unittest

from tools.autopipe.reduction_loads import bind_reduction_loads
from tools.autopipe.workload_demand import Graph


class LiveReductionLoadTests(unittest.TestCase):
    def test_current_slice_and_capture_replace_stale_load(self):
        def node(i, op, width, *args, **fields):
            return dict(id=i, operation=op, width=width, constant=False,
                        known_zero_hex='0', known_one_hex='0',
                        operands=[dict(node=n, width=w, signed=False) for n, w in args], **fields)

        # Three inputs feed an 8-bit reduction. A NOT consumes a 3-bit slice
        # of its output. That slice also has its own external capture register.
        nodes = [node(i, 'input', 8) for i in range(3)] + [
            node(3, 'add', 8, (0, 8), (1, 8)),
            node(4, 'add', 8, (3, 8), (2, 8)),
            node(5, 'slice', 3, (4, 8), lo=2),
            node(6, 'not', 3, (5, 3))]
        ports = [dict(nodes=[i], input=False, width=3) for i in (5, 6)]
        state = dict(slots=[dict(origin=5, declared_width=3, stage=1, valid=False, variable_bits=3)])
        members = [3, 4]
        terms = [[[i, j, j] for j in range(8)] for i in range(3)]
        owners = dict(G_regions=[dict(root=4, stage=0, output_bits=8, members=members, terms=terms,
                                      query=dict(capture_banks=1, consumer_count=1, compiled_load='obsolete'))])
        for lo in (2, 5):
            nodes[5]['lo'] = lo
            graph = Graph(dict(version='prospective-workload-graph-v1', nodes=nodes, ports=ports))
            bound = bind_reduction_loads(graph, dict(placement=[0]*len(nodes)), state, owners)
            local = bound['G_regions'][0]['query']['compiled_load']
            selected = list(range(lo, lo+3))
            self.assertEqual(local['terms'], terms)
            self.assertEqual(local['consumers'], ['not'])
            self.assertEqual(local['loads'][0]['args'], [[f'p{i}' for i in selected]])
            self.assertEqual(local['direct_captures'], [selected])
            self.assertEqual(owners['G_regions'][0]['query']['compiled_load'], 'obsolete')
            graph.origins.cache_clear()
