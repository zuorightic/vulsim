import unittest
from types import SimpleNamespace

from tools.autopipe.transaction_budget import service_dependencies, stage_reservations
from tools.autopipe.workload_equivalent import timing_problem


class TransactionBudgetTests(unittest.TestCase):
    def test_many_exclusive_arms_plus_unconditional_call(self):
        graph = dict(ports=[dict(name='v', nodes=[0])],
                     nodes=[dict(constant=True, known_one_hex='1')])
        for arms in (13, 14, 64):
            for ratio in (0.05, 0.10):
                calls = [dict(valid_port='v', stage=1, reserve_ratio=ratio,
                              branches=[-j for j in range(1, i)] + ([i] if i < arms else []))
                         for i in range(1, arms + 1)]
                calls.append(dict(valid_port='v', stage=1, reserve_ratio=0.15))
                self.assertAlmostEqual(stage_reservations(graph, calls, 1, 1000)[0],
                                       (ratio + 0.15) * 1000)

    def test_large_boolean_fallback_keeps_nested_and_independent_branches(self):
        # Two separate if/else trees, 14 different valid signals, one nested
        # choice. Only one arm of each tree can be active.
        paths = [[1, 2], [1, -2], [-1], [3], [-3]] + [[]] * 9
        ratios = [.20, .30, .10, .12, .25] + [.01] * 9
        graph = dict(ports=[dict(name=i, nodes=[i]) for i in range(len(paths))],
                     nodes=[dict(operation='input', operands=[], constant=False) for _ in paths])
        calls = [dict(valid_port=i, stage=1, reserve_ratio=ratios[i], branches=path)
                 for i, path in enumerate(paths)]
        self.assertAlmostEqual(stage_reservations(graph, calls, 1, 1000)[0], 640)

    def test_handshake_and_multiple_arguments(self):
        ports = [dict(name=name, nodes=[i], input=i >= 3)
                 for i, name in enumerate(['valid', 'x', 'y', 'result', 'ready'])]
        call = dict(stage=2, valid_port='valid', argument_ports=['x', 'y'],
                    response_ports=['result', 'ready'])
        self.assertEqual(service_dependencies(ports, [call, call], [1] * 5),
                         {3: {0, 1, 2}, 4: {0, 1, 2}})
        with self.assertRaisesRegex(ValueError, 'stage'):
            service_dependencies(ports, [call], [1, 1, 0, 1, 1])

    def test_only_serial_delays_share_a_window(self):
        # Owner 0 drives ARG 1. Input 2 is the same-cycle response.
        # Owner 3 consumes either the response or an unrelated signal.
        for serial, critical in [(True, 150), (False, 90)]:
            graph = SimpleNamespace(nodes=[dict(operands=[dict(node=n)] if n is not None else [])
                                           for n in (None, 0, None, 2 if serial else None, 3)])
            view = dict(placement=[0] * 5)
            state = dict(internal_stages=0, slots=[
                dict(origin=i, stage=1, name=str(i), valid=False, variable_bits=1) for i in (1, 4)])
            owners = dict(G_regions=[], target_ps=200, service_dependencies={2: {1}},
                          transaction_reserve_ps=[30])
            baseline = dict(owners=[dict(node=i, kind='operator', delay_ps=d, area_um2=1)
                                    for i, d in [(0, 60), (3, 90)]],
                            S=dict(reserve_ps=0), stages=[dict(stage=0, comb_delay_ps=critical)])
            bundle = dict(inter_owner_wire_ps=0, S=dict(data_boundary_ps={'native_state->external_state': 10}))
            dag = timing_problem(graph, view, state, owners, baseline, bundle)
            allocated = dag.allocate({0: 1, 3: 1})['budgets_ps']
            self.assertAlmostEqual(sum(allocated.values()), 160 if serial else 320, places=5)

    def test_register_cuts_the_pre_service_path(self):
        graph = SimpleNamespace(nodes=[dict(operands=[]), dict(operands=[dict(node=0)]),
                                       dict(operands=[]), dict(operands=[dict(node=2)])])
        view = dict(placement=[0, 1, 1, 1])
        state = dict(internal_stages=1, slots=[
            dict(origin=i, stage=s, name=str(i), valid=False, variable_bits=1)
            for i, s in [(0, 1), (1, 2), (3, 2)]])
        owners = dict(G_regions=[], target_ps=200, service_dependencies={2: {1}},
                      transaction_reserve_ps=[0, 30])
        baseline = dict(owners=[dict(node=i, kind='operator', delay_ps=90, area_um2=1) for i in [0, 3]],
                        S=dict(reserve_ps=0), stages=[dict(stage=i, comb_delay_ps=90) for i in [0, 1]])
        bundle = dict(inter_owner_wire_ps=0, S=dict(data_boundary_ps={
            'input_service->native_state': 10, 'native_state->external_state': 10}))
        dag = timing_problem(graph, view, state, owners, baseline, bundle)
        self.assertEqual(dag.paid_pairs(), [])
