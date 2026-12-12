"""Reserve the greatest total service time on a provable stage path."""
from functools import lru_cache
import math


def service_dependencies(ports, calls, placement):
    """Connect each combinational service's request side to its response side.

    The kernel graph has no service body. Conservatively allow any ARG or
    valid to affect any RESP or ready on that physical port. The stage
    reservation already charges the service time, so these edges cost zero.
    """
    by_name = {p['name']: p for p in ports}
    dependencies = {}
    for call in calls:
        def nodes(name, is_input):
            port = by_name[name]
            if port['input'] != is_input or any(placement[i] != call['stage'] - 1 for i in port['nodes']):
                raise ValueError(f"invalid direction or stage for transaction port {name}")
            return port['nodes']

        if 'argument_ports' not in call or 'response_ports' not in call:
            raise ValueError('transaction port mapping missing; regenerate the source request with vulrtlgen')
        sources = set(nodes(call['valid_port'], False))
        for name in call['argument_ports']:
            sources.update(nodes(name, False))
        for name in call['response_ports']:
            for i in nodes(name, True):
                dependencies.setdefault(i, set()).update(sources)
    return dependencies


def _reserve(path):
    return math.fsum(call['reserve_ratio'] for call in path)


def _branch_maximum(rows):
    # Branch ids are nested in source order. At each scope, sum unconditional
    # calls and the larger arm of each independent if/else. Keep a witness
    # for overbooking diagnostics, even for trees too deep for enumeration.
    scopes = [([], {})]
    for call in rows:
        scope = scopes[0]
        for branch in call.get('branches', ()):
            arms = scope[1].setdefault(abs(branch), {})
            if branch not in arms:
                arms[branch] = ([], {})
                scopes.append(arms[branch])
            scope = arms[branch]
        scope[0].append(call)
    for path, choices in reversed(scopes):
        for arms in choices.values():
            path.extend(max((arm[0] for arm in arms.values()), key=_reserve))
    return scopes[0][0]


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
        roots = [predicate(ports[call['valid_port']]['nodes'][0]) for call in rows]
        variables = sorted(set().union(*map(leaves, roots)))
        if len(variables) > 12:
            # Bound Boolean analysis, never discard structural exclusivity.
            return _branch_maximum(call for call, root in zip(rows, roots, strict=True) if root is not False)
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
        paths = (_branch_maximum(call for active, call in live if active & (1 << row))
                 for row in range(truth_rows))
        return max(paths, key=_reserve)

    reserves = []
    for stage in range(1, latency + 1):
        path = maximum([call for call in calls if call['stage'] == stage])
        ratio = _reserve(path)
        if ratio >= 1:
            locations = ', '.join(f"{call['port']} at {call['location']}" for call in path)
            if ratio > 1:
                detail = f'overbooked by {(ratio - 1) * period_ps:.6g} ps'
            else:
                detail = 'internal budget is 0 ps with a required register boundary'
            raise ValueError(f'transaction stage {stage} {detail}: {locations}')
        reserves.append(ratio * period_ps)
    return reserves
