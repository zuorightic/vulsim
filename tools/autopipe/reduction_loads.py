"""Resolve the loads of each reduction from the graph, stage placement and state slots."""
from collections import defaultdict

from .workload_demand import Graph


G_LOAD_RULES = 'compiled-g-pin-loads-v2'


def _sinks(graph, roots):
    sinks = defaultdict(set)
    for node in graph.nodes:
        node_id = node['id']
        if (not graph.demand[node_id] or node['constant'] or node['operation'] == 'input'
                or graph.wire_equivalent(node_id)):
            continue
        for pin in range(len(node['operands'])):
            for bit in graph.load_operand(node_id, pin):
                if isinstance(bit, tuple) and bit[0] in roots and bit[0] != node_id:
                    sinks[bit[0]].add(node_id)
    return sinks


def _capture_groups(graph, region, slots):
    root = region['root']
    capture = []
    for slot in slots:
        if slot['valid'] or not slot['variable_bits'] or slot['stage'] != region['stage'] + 1:
            continue
        origin = slot['origin']
        bits = graph.origins(origin)[:slot['declared_width']]
        selected = [bit[1] for index, bit in enumerate(bits)
                    if index in graph.demand[origin] and isinstance(bit, tuple) and bit[0] == root]
        if selected:
            capture.append(selected)
    if len(capture) != region['query']['capture_banks']:
        raise ValueError(f"G {root}: register captures disagree with the exported state")
    return capture


def _local(graph, region, consumer_ids, regions, capture):
    root = region['root']
    names, inputs, terms = {}, {}, []
    for term in region['terms']:
        mapped = []
        for source, bit, column in term:
            if (source, bit) in inputs:
                raise ValueError(f"G {root}: repeated input atom")
            inputs[source, bit] = len(inputs)
            mapped.append([names.setdefault(source, len(names)), bit, column])
        terms.append(mapped)

    consumer_index = {node: i for i, node in enumerate(consumer_ids)}

    def token(bit):
        if isinstance(bit, str):
            return bit
        source, index = bit
        if source == root:
            return f'p{index}'
        if source in consumer_index:
            return f'c{consumer_index[source]}_{index}'
        return f'i{inputs.setdefault(bit, len(inputs))}'

    loads = []
    for node_id in consumer_ids:
        node = graph.nodes[node_id]
        origins = graph.origins(node_id)
        out = sorted(bit for bit in graph.demand[node_id] if origins[bit] == (node_id, bit))
        if not out:
            raise ValueError(f"G {root}: consumer {node_id} has no dynamic output")
        args = []
        if node_id in regions:
            downstream = regions[node_id]
            operation, width = 'reduction', downstream['output_bits']
            for term in downstream['terms']:
                bits = ['0'] * width
                for source, bit, column in term:
                    bits[column] = token(graph.origins(source)[bit])
                args.append(bits)
        else:
            operation, width = node['operation'], max(out) + 1
            for pin in range(len(node['operands'])):
                bits = graph.load_operand(node_id, pin)
                if operation in ('add', 'adc', 'mul', 'sub', 'not') or (operation == 'shl' and pin == 0):
                    bits = bits[:width]
                args.append([token(bit) for bit in bits])
        loads.append(dict(op=operation, width=width, declared_width=node['width'], args=args, out=out))

    # Geometry extraction uses a fixed coordinate. The pricing query carries
    # the actual (possibly local-equivalent) period independently of these pins.
    return dict(output_bits=region['output_bits'], terms=terms, loads=loads,
                consumers=[load['op'] for load in loads], direct_captures=capture,
                input_bits=len(inputs), target_ps=1500)


def bind_reduction_loads(graph, view, state, owners):
    """Bind live wiring once per candidate before evaluating its equivalent periods."""
    regions = {region['root']: region for region in owners['G_regions']}
    if not regions:
        return owners
    if not graph.reduction_loads:
        graph = Graph(graph.raw, reduction_loads=True)
    roots = {member: root for root, region in regions.items() for member in region['members']}
    sinks = _sinks(graph, regions)
    placement = view['placement']
    bound = []
    for root, region in regions.items():
        consumers = sorted({roots.get(node, node) for node in sinks[root]
                            if placement[node] == region['stage']})
        if len(consumers) != region['query']['consumer_count']:
            raise ValueError(f"G {root}: consumers disagree with the exported placement")
        capture = _capture_groups(graph, region, state['slots'])
        local = dict(_local(graph, region, consumers, regions, capture), load_rules=G_LOAD_RULES)
        bound.append(dict(region, consumer_nodes=consumers, query=dict(region['query'], compiled_load=local)))
    return dict(owners, G_regions=bound)
