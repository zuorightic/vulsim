"""Frozen v10 runtime functions; extracted without numerical edits from workload_dot16_latency.py."""
def active_stages(raw, placement, weights):
    return sorted({placement[n['id']] for n in raw['nodes'] if weights.get(n['id'], 0.) > 0})


def depth_schedule(raw, units, L, weights):
    """Spread a path of indivisible live arithmetic units over the real L.

    Zero-cost wiring does not create arithmetic depth. The native compiler
    independently validates grouping, dependency and fixed-port legality.
    """
    nodes = raw['nodes']; membership = {n:k for k,u in enumerate(units) for n in u['members']}
    anchored = any('fixed_stage' in unit for unit in units)
    depths = []; dependencies = []; live = []
    for k, unit in enumerate(units):
        deps = sorted({membership[a['node']] for n in unit['members'] for a in nodes[n]['operands']
                       if a['node'] is not None and membership[a['node']] != k})
        if any(d >= k for d in deps):
            raise ValueError('scheduling units are not dependency ordered')
        positive = any(weights.get(n, 0.) > 0 for n in unit['members'])
        dependencies.append(deps); live.append(positive)
        depths.append(max((depths[d] for d in deps), default=0) + int(positive))
    span = max((d for d,p in zip(depths, live) if p), default=0)
    if span == 0 or (not anchored and span < L):
        raise ValueError('atomic arithmetic depth cannot fill the requested stages')
    latest = [unit.get('fixed_stage', L - 1) for unit in units]
    if anchored:
        for position in range(len(units) - 1, -1, -1):
            for dependency in dependencies[position]:
                latest[dependency] = min(latest[dependency], latest[position])
    stages = []; placement = [0] * len(nodes)
    for k, unit in enumerate(units):
        earliest = max((stages[d] for d in dependencies[k]), default=0)
        s = max(earliest, min(latest[k], max(0, (depths[k]-1) * L // span)))
        if unit['fixed']:
            default = 0 if all(nodes[n]['operation'] == 'input' for n in unit['members']) else L-1
            s = unit.get('fixed_stage', default)
        elif unit['constant']:
            s = 0
        if anchored and (s > latest[k] or (not unit['constant'] and s < earliest)):
            raise ValueError('depth placement violates fixed transaction stages')
        stages.append(s)
        for n in unit['members']:
            placement[n] = s
    if not anchored and active_stages(raw, placement, weights) != list(range(L)):
        raise ValueError('depth schedule still contains an arithmetic-empty stage')
    return placement
