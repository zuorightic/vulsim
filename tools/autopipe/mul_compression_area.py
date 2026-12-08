"""Structure features for the unsigned multiplier area response."""
from bisect import bisect_left
from functools import lru_cache

from .flow_structure_features import CUTS, weighted
from .prospective_logic import Circuit


FEATURE_KEYS = ('half_area', 'full_area', 'other_area')
OTHER_CELLS = {key: value for key, value in CUTS.items() if key.startswith('unpaired_')}
OPERANDS = ('lhs', 'rhs')


def copied_partial_products(spec):
    high = spec['result_lo'] + spec['value_width']
    dynamic, known_one = {}, {}
    for side in OPERANDS:
        one = int(spec[side + '_one_hex'], 16)
        known = one | int(spec[side + '_zero_hex'], 16)
        indices = range(spec[side + '_width'])
        dynamic[side] = [i for i in indices if not (known >> i & 1)]
        known_one[side] = [i for i in indices if one >> i & 1]
    return (sum(bisect_left(known_one['rhs'], high - i) for i in dynamic['lhs'])
            + sum(bisect_left(dynamic['rhs'], high - i) for i in known_one['lhs']))


def layout(spec, side):
    width = spec[side + '_width']
    zero = int(spec[side + '_zero_hex'], 16)
    one = int(spec[side + '_one_hex'], 16)
    live = ((1 << width) - 1) & ~zero
    low = (live & -live).bit_length() - 1 if live else 0
    return live.bit_length() - low, zero >> low, one >> low, low


@lru_cache(maxsize=256)
def _compression_counts(operands, low, bits):
    shift = sum(item[3] for item in operands)
    prefix = min(low + bits - shift, sum(item[0] for item in operands))
    if prefix <= 0 or any(not item[0] for item in operands):
        return dict.fromkeys(CUTS, 0)
    graph = Circuit()

    def make_operand(item, side):
        width, zero, one, origin = item
        return [0 if zero >> i & 1 else 1 if one >> i & 1 else graph.leaf((side, origin + i))
                for i in range(width)]

    left, right = (make_operand(item, side) for item, side in zip(operands, OPERANDS, strict=True))
    shifts = range(len(right) - 1, -1, -1)
    # This recipe takes later-created partial-product rows first. Keep zero
    # slots during row selection and fold their values in the Boolean graph.
    columns = [[graph.gate('and', left[column - offset], right[offset])
                if 0 <= column - offset < len(left) else 0
                for offset in shifts] for column in range(prefix)]
    native, _ = graph.compress(columns)
    outputs = [native[i - shift] if 0 <= i - shift < len(native) else 0 for i in range(low, low + bits)]
    return graph.work(outputs)


def area_work(spec, cell_areas=None):
    operands = tuple(sorted((layout(spec, side) for side in OPERANDS), reverse=True))
    work = _compression_counts(operands, spec['result_lo'], spec['value_width'])
    if cell_areas is None:
        return (work['half_cuts'] * CUTS['half_cuts'], work['full_cuts'] * CUTS['full_cuts'],
                weighted(work, OTHER_CELLS))
    other = sum(work[key] * cell_areas[key] for key in OTHER_CELLS)
    return work['half_cuts'] * cell_areas['half_cuts'], work['full_cuts'] * cell_areas['full_cuts'], other
