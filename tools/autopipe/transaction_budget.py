"""Reserve the greatest total service time on a provable stage path."""
from functools import lru_cache
import math


def stage_reservations(graph, calls, latency, period_ps):
    ports = {port['name']: port for port in graph['ports']}
    nodes = graph['nodes']

    @lru_cache(None)
    def predicate(node_id):
        node = nodes[node_id]
        if node['constant']:
            return bool(int(node['known_one_hex'], 16))
        op = node['operation']
        args = node['operands']
        if op == 'wire' and args[0]['width'] == 1:
            return operand(args[0])
        if op in ('lnot', 'not', 'land', 'and', 'lor', 'or', 'xor', 'mux') and all(
                arg['width'] == 1 for arg in args):
            return (op, *(operand(arg) for arg in args))
        # Uninterpreted leaves are independent. Any infeasibility established
        # under that assumption also holds for the actual datapath.
        return ('input', node_id)

    def operand(arg):
        return (predicate(arg['node']) if arg['node'] is not None
                else bool(int(arg['literal_hex'], 16)))

    def leaves(expr):
        if isinstance(expr, tuple):
            if expr[0] == 'input':
                return {expr[1]}
            return set().union(*(leaves(arg) for arg in expr[1:]))
        return set()

    def maximum(rows):
        def enabled(call):
            result = predicate(ports[call['valid_port']]['nodes'][0])
            for branch in call.get('branches', ()):
                condition = ('input', -abs(branch))
                result = ('and', result, condition if branch > 0 else ('not', condition))
            return result

        roots = [enabled(call) for call in rows]
        variables = sorted(set().union(*map(leaves, roots)))
        if len(variables) > 12:
            return rows
        truth_rows = 1 << len(variables)
        full = (1 << truth_rows) - 1
        masks = {var: sum(1 << row for row in range(truth_rows) if row & (1 << bit))
                 for bit, var in enumerate(variables)}

        @lru_cache(None)
        def mask(expr):
            if type(expr) is bool:
                return full if expr else 0
            op, *args = expr
            if op == 'input':
                return masks[args[0]]
            values = tuple(map(mask, args))
            if op in ('lnot', 'not'):
                return full ^ values[0]
            if op in ('land', 'and'):
                return values[0] & values[1]
            if op in ('lor', 'or'):
                return values[0] | values[1]
            if op == 'xor':
                return values[0] ^ values[1]
            condition, yes, no = values
            return (condition & yes) | ((full ^ condition) & no)

        live = tuple(zip(map(mask, roots), rows, strict=True))
        paths = ([call for active, call in live if active & (1 << row)]
                 for row in range(truth_rows))
        return max(paths, key=lambda path: math.fsum(call['reserve_ratio'] for call in path))

    reserves = []
    for stage in range(1, latency + 1):
        path = maximum([call for call in calls if call['stage'] == stage])
        ratio = math.fsum(call['reserve_ratio'] for call in path)
        if ratio >= 1:
            locations = ', '.join(f"{call['port']} at {call['location']}" for call in path)
            if ratio > 1:
                detail = f'overbooked by {(ratio - 1) * period_ps:.6g} ps'
            else:
                detail = 'internal budget is 0 ps with a required register boundary'
            raise ValueError(f'transaction stage {stage} {detail}: {locations}')
        reserves.append(ratio * period_ps)
    return reserves
