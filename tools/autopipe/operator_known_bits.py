"""Propagate unsigned bit facts into the compiled small-operator scoring requests."""
from collections import defaultdict

from .wide_arithmetic import known_result
from .workload_demand import ARITHMETIC, WIRE

KNOWN_BIT_RULES = 'compiled-operator-known-bits-v1'
COMPARE = {'ult', 'ule', 'eq', 'ugt', 'uge', 'ne'}
BITWISE = {'and', 'or', 'xor', 'not'}
SHIFT = {'shl', 'shr'}


def mask(width):
    return (1 << width) - 1


def data_operands(node):
    args = node['operands']
    # BEIR Ite is [selector, true, false]. The wide query is cin ? rhs : lhs.
    return (args[2], args[1]) if node['operation'] == 'mux' else args[:2]


class KnownBits:
    def __init__(self, graph):
        self.nodes = graph.nodes
        self.cache = {}

    def operand(self, operand):
        width = operand['width']
        limit = mask(width)
        source = operand['node']
        if source is None:
            ones = int(operand['literal_hex'], 16) & limit
            return limit ^ ones, ones
        zeros, ones = self.result(source)
        if width > self.nodes[source]['width']:
            zeros |= limit ^ mask(self.nodes[source]['width'])
        return zeros & limit, ones & limit

    def control(self, operand):
        zeros, ones = self.operand(operand)
        return 'zero' if zeros & 1 else 'one' if ones & 1 else 'dynamic'

    def result(self, index):
        if index in self.cache:
            return self.cache[index]
        pending = [(index, self._evaluate(index))]
        visiting = {index}
        while pending:
            current, evaluation = pending[-1]
            for source in evaluation:
                if source is None or source in self.cache:
                    continue
                if source in visiting:
                    raise ValueError(f'cyclic scoring dependency at node {source}')
                pending.append((source, self._evaluate(source)))
                visiting.add(source)
                break
            else:
                pending.pop()
                visiting.remove(current)
        return self.cache[index]

    def _evaluate(self, index):
        """Request missing dependencies before applying the node's transfer rule."""
        node = self.nodes[index]
        zeros, ones = (int(node[f'known_{bit}_hex'], 16) for bit in ('zero', 'one'))
        limit = mask(node['width'])
        op, args = node['operation'], node['operands']
        if not node['constant'] and not any(arg['signed'] for arg in args):
            if op in SHIFT:
                data, amount = args
                yield amount['node']
                if self._shift_amount(amount) is not None:
                    yield data['node']
            elif op in WIRE | BITWISE | ARITHMETIC | COMPARE:
                yield from (arg['node'] for arg in args)
            new_zeros, new_ones = self.infer(node)
            zeros |= new_zeros
            ones |= new_ones
        if zeros & ones & limit:
            raise ValueError(f'conflicting scoring facts at node {index}')
        self.cache[index] = zeros & limit, ones & limit

    def _shift_amount(self, operand):
        zeros, ones = self.operand(operand)
        return ones if (zeros | ones) == mask(operand['width']) else None

    def infer(self, node):
        op, width, args = node['operation'], node['width'], node['operands']
        limit = mask(width)
        if op in WIRE - {'concat'}:
            arg = args[0]
            offset = node['lo'] if op == 'slice' else node['bit'] if op == 'bitselect' else 0
            zeros, ones = self.operand(arg)
            zeros |= ~mask(arg['width'])
            return (zeros >> offset) & limit, (ones >> offset) & limit
        if op == 'concat':
            zeros = ones = 0
            for arg in args:
                az, ao = self.operand(arg)
                zeros = (zeros << arg['width']) | az
                ones = (ones << arg['width']) | ao
            return zeros, ones
        if op in SHIFT:
            data, amount = args
            shift = self._shift_amount(amount)
            if shift is None:
                return 0, 0
            zeros, ones = self.operand(data)
            zeros |= ~mask(data['width'])
            if op == 'shr':
                shift = min(shift, data['width'])
                return (zeros >> shift) & limit, ones >> shift
            shift = min(shift, width)
            return ((zeros << shift) | mask(shift)) & limit, ones << shift
        if op in BITWISE:
            az, ao = self.operand(args[0])
            az |= limit & ~mask(args[0]['width'])
            if op == 'not':
                return ao, az
            bz, bo = self.operand(args[1])
            bz |= limit & ~mask(args[1]['width'])
            if op == 'and':
                return az | bz, ao & bo
            if op == 'or':
                return az & bz, ao | bo
            return (az & bz) | (ao & bo), (az & bo) | (ao & bz)
        if op not in ARITHMETIC | COMPARE:
            return 0, 0

        lhs, rhs = data_operands(node)
        if op in ('ugt', 'uge'):
            lhs, rhs = rhs, lhs
        operation = {'ugt': 'ult', 'uge': 'ule', 'ne': 'eq'}.get(op, op)
        control = 'zero'
        if op in ('adc', 'mux'):
            control = self.control(args[2] if op == 'adc' else args[0])
        # Full declared producer precision, including a limb's outgoing carry.
        # The billed width of any individual consumer is irrelevant here.
        value_width = 1 if op in COMPARE else width
        precision = max(lhs['width'], rhs['width']) if op in COMPARE else width
        spec = dict(operation=operation, arithmetic_width=precision, value_width=value_width,
                    result_lo=0, result_width=value_width, status='none', carry=control, capture_banks=1)
        for side, arg in (('lhs', lhs), ('rhs', rhs)):
            zeros, ones = self.operand(arg)
            operand_width = precision if op in COMPARE else arg['width']
            zeros |= mask(operand_width) & ~mask(arg['width'])
            spec.update({f'{side}_width': operand_width,
                         f'{side}_zero_hex': hex(zeros), f'{side}_one_hex': hex(ones)})
        zeros, ones = known_result(spec)
        if op == 'ne':
            zeros, ones = ones, zeros
        return zeros | (limit & ~mask(value_width)), ones

    def refine_spec(self, node, spec):
        new = dict(spec)
        for side, operand in zip(('lhs', 'rhs'), data_operands(node), strict=True):
            zeros, ones = self.operand(operand)
            limit = mask(spec[f'{side}_width'])
            for bit, inferred in (('zero', zeros), ('one', ones)):
                key = f'{side}_{bit}_hex'
                original = int(spec[key], 16)
                merged = original | (inferred & limit)
                if merged != original:
                    new[key] = hex(merged)
            if int(new[f'{side}_zero_hex'], 16) & int(new[f'{side}_one_hex'], 16):
                raise ValueError(f"conflicting scoring operand facts at node {node['id']}")
        op, args = node['operation'], node['operands']
        if op in ('adc', 'mux') and spec['carry'] == 'dynamic':
            new['carry'] = self.control(args[2] if op == 'adc' else args[0])
            if op == 'adc' and new['carry'] == 'zero':
                new['operation'] = 'add'
        return new


def bind_operator_known_bits(graph, owners):
    """Update price and sampling-consumer specs while retaining compiled owners and wiring."""
    facts = KnownBits(graph)
    rows = {row['node']: row for row in owners['operators']}
    if any(not rows.keys().isdisjoint(region['members']) for region in owners['G_regions']):
        raise ValueError('overlapping G member ownership')
    original = {i: row['query']['local_context']['producer'] for i, row in rows.items()}
    refined = {i: facts.refine_spec(graph.nodes[i], spec) for i, spec in original.items()}
    changed = {i for i in original if original[i] != refined[i]}
    if not changed:
        return owners

    # Exported arithmetic consumer groups are ordered by sink node ID. Recover
    # that order from the original graph and the billed pin/result prefixes.
    users = defaultdict(list)
    for sink in sorted(rows):
        node, spec = graph.nodes[sink], original[sink]
        op, args = node['operation'], node['operands']
        pins = [(arg, spec[f'{side}_width'])
                for side, arg in zip(('lhs', 'rhs'), data_operands(node), strict=True)]
        if op not in COMPARE | {'mux'}:
            pins = [(arg, min(width, spec['result_width'])) for arg, width in pins]
        if op in ('adc', 'mux'):
            control = args[2] if op == 'adc' else args[0]
            pins.append((control, control['width']))
        sources = set()
        for operand, width in pins:
            for bit in graph.operand(operand)[:min(width, operand['width'])]:
                if isinstance(bit, tuple):
                    source, index = bit
                    if (source in rows and index < original[source]['result_width']
                            and rows[source]['stage'] == rows[sink]['stage']):
                        sources.add(source)
        for source in sources:
            users[source].append(sink)

    bound = []
    for i, row in rows.items():
        query = row['query']
        local = query['local_context']
        consumers = local['consumers']
        if changed.intersection(users[i]):
            sinks = iter(users[i])
            consumers = []
            for consumer in local['consumers']:
                if consumer.get('spec') is not None:
                    sink = next(sinks, None)
                    if sink is None or consumer['spec'] != original[sink]:
                        raise ValueError(f'arithmetic consumer identity differs at node {i}')
                    consumer = dict(consumer, spec=refined[sink])
                consumers.append(consumer)
            if next(sinks, None) is not None:
                raise ValueError(f'missing arithmetic consumer at node {i}')
        if i in changed or consumers != local['consumers']:
            row = dict(row, query=dict(query, local_context=dict(local, producer=refined[i],
                                                                consumers=consumers)))
        bound.append(row)
    return dict(owners, operators=bound)
