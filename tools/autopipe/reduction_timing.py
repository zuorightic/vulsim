"""Timing features for unsigned reductions with a separate final addition."""
from math import log1p

from .prospective_logic import Circuit
from .transition_incidence_features_v10 import path_load_work


def final_adder_features(local, descriptor, *, bound_unsigned_sum=False):
    width = local['output_bits']
    terms = local['terms']
    widths = [max(column for _, _, column in term) + 1 for term in terms]
    prefix_width = widths[0]
    for operand_width in widths[1:-1]:
        prefix_width = min(width, max(prefix_width, operand_width) + 1)
    # The left-associated sum reaches alumacc after width reduction. In the
    # calibrated flow a widened reference to the prefix can prevent fusion.
    limit = widths[-1]
    if bound_unsigned_sum:
        bound = sum(1 << column for term in terms for _, _, column in term)
        limit = min(width, bound.bit_length())
    if prefix_width >= limit:
        return descriptor

    observed = {bit for bank in local['direct_captures'] for bit in bank}
    observed.update(int(token[1:]) for load in local['loads'] for arg in load['args']
                    for token in arg if token.startswith('p'))
    circuit = Circuit()
    columns = [[] for _ in range(width)]
    for term in terms[:-1]:
        for source, bit, column in term:
            columns[column].append(circuit.leaf((source, bit)))
    last = [0] * width
    for source, bit, column in terms[-1]:
        last[column] = circuit.leaf((source, bit))

    fused, _ = circuit.compress([col + [atom] if atom else col
                                 for col, atom in zip(columns, last, strict=True)])
    prefix, _ = circuit.compress(columns[:prefix_width])
    separated, _ = circuit.prefix(prefix + [0] * (width - prefix_width), last)
    fused_bits = [fused[bit] for bit in sorted(observed)]
    separated_bits = [separated[bit] for bit in sorted(observed)]
    fused_work = circuit.work(fused_bits)
    separated_work = circuit.work(separated_bits)
    depth_delta = separated_work['depth'] - fused_work['depth']
    carry_delta = separated_work['carry_depth'] - fused_work['carry_depth']
    path_delta = (path_load_work(circuit, separated_bits)['log2_path_load_work']
                  - path_load_work(circuit, fused_bits)['log2_path_load_work'])
    work, shape = descriptor
    depth = max(1., work['depth'] + depth_delta)
    path = max(0., work['load_path'] + path_delta)
    log_depth = log1p(depth)
    return (
        dict(work, depth=depth, load_path=path, carry=max(0., work['carry'] + carry_delta),
             serial_gap=max(0., work['serial_gap'] - path_delta)),
        dict(shape, log_depth=log_depth, path=path,
             load_depth=(shape['mux'] + shape['add']) * log_depth),
    )
