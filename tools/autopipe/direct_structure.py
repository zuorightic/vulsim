"""Frozen direct structural responses for arithmetic, reductions and register banks."""
from bisect import bisect_left
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import hashlib
import json
import math
import re

import numpy as np

from . import mul_compression_area, reduction_timing
from . import prospective_cell_cover, transition_incidence_features_v10 as reductions
from . import workload_diagnostic as diagnostic
from .nangate45_pipeline import ASAP7_COVER


FAMILIES = dict(add='Add/ADC', adc='Add/ADC', sub='Sub/SBB', sbb='Sub/SBB',
                mul='Mul', ult='Compare', ule='Compare', eq='Compare', mux='Mux')
G_CONSUMERS = frozenset(('add', 'adc', 'sub', 'mul', 'not', 'shl', 'reduction', 'mux'))
G_PORT_ROLES = {
    'sub': ('minuend', 'subtrahend'), 'adc': ('lhs', 'rhs', 'carry'),
    'mux': ('select', 'true_data', 'false_data'), 'shl': ('data', 'amount'),
    'shr': ('data', 'amount'),
}
CONSUMER_PIN = re.compile(r'c([0-9]+)_([0-9]+)')
METRICS = ('delay_ps', 'area_um2')
BANKS = ('input_service', 'external_state')


def check_period(t):
    if type(t) not in (int, float) or not math.isfinite(t) or t <= 0:
        raise ValueError('positive numerical T required')


def operator_features(local):
    spec = local['producer']
    diagnostic.arithmetic.validate(spec)
    if diagnostic.arithmetic.aliases(spec) is not None:
        return None
    # Existing feature extraction exposes clock columns too. Only structural
    # fields are consumed below. No calibrated price is queried at this period.
    f = diagnostic.base_features(spec, 1500., local)
    bits = f['dynamic_result_bits']
    if not bits:
        return None
    op = spec['operation']
    w = max(spec['lhs_width'], spec['rhs_width'])
    depth, work = f['alu_depth'], f['alu_work']
    terms = 0
    if op == 'mul':
        live = [[i for i in range(spec[side + '_width'])
                 if diagnostic.arithmetic.bit_values(spec, side, i) != (0,)] for side in ('lhs', 'rhs')]
        high = spec['result_lo'] + spec['value_width']
        terms = sum(bisect_left(live[1], high - i) for i in live[0])
        depth = np.log2(2 + min(spec['lhs_width'], spec['rhs_width'])) + np.log2(2 + high)
        work = terms
    cells = 0
    if op in ('add', 'adc', 'mux'):
        circuit, outputs = diagnostic.circuits.operator_circuit(spec)
        cells = prospective_cell_cover.cover(circuit, outputs, areas=ASAP7_COVER)['cells']
    cap, uses = f['capture_bits'], f['consumer_operand_pin_uses']
    carry = float(spec['carry'] == 'dynamic')
    area = dict(one=1., gates=work, result_bits=bits, operand_bits=f['live_input_sum'],
                xor=f['alu_xor'], covered_cells=cells, retained_terms=terms, capture=cap, consumer_pins=uses)
    delay = dict(one=1., depth=depth, log_span=np.log1p(w), sqrt_work=np.sqrt(work),
                 carry=carry, log_cap=np.log1p(cap), log_uses=np.log1p(uses))
    known = sum((int(spec[n + '_zero_hex'], 16) | int(spec[n + '_one_hex'], 16)).bit_count()
                for n in ('lhs', 'rhs'))
    x = dict(log_work=np.log1p(work), log_width=np.log1p(w), log_depth=np.log1p(depth),
             log_cap=np.log1p(cap), log_uses=np.log1p(uses),
             asymmetry=1-min(spec['lhs_width'], spec['rhs_width'])/w,
             demand=spec['value_width']/max(1, spec['arithmetic_width']),
             low_cut=spec['result_lo']/max(1, spec['arithmetic_width']),
             known=known/(spec['lhs_width'] + spec['rhs_width']), dynamic=carry,
             status=float(spec['status'] != 'none'), eq=float(op == 'eq'), le=float(op == 'ule'),
             log_banks=np.log1p(f['capture_banks']), load_depth=np.log1p(uses)*np.log1p(depth))
    return FAMILIES[op], {'delay_ps': (delay, x), 'area_um2': (area, x)}


@lru_cache(maxsize=512)
def reduction_geometry(width, encoded_terms):
    query = dict(output_bits=width, terms=json.loads(encoded_terms), target_ps=1500.)
    return reductions.reduction_features(query)['intensive']


def reduction_load_statistics(local):
    """Count each logical operand pin once, retaining its G bit and port."""
    w = local['output_bits']
    loads = local['loads']
    if [load['op'] for load in loads] != local['consumers']:
        raise ValueError('G consumer list differs from compiled loads')
    pins, uses, consumers = Counter(), Counter(), []
    for index, load in enumerate(loads):
        op = load['op']
        if not op or op in ('unsupported', 'unsupported_binary'):
            raise ValueError(f'G consumer {index}: unresolved operation {op!r}')
        ports = []
        for port, arg in enumerate(load['args']):
            runs = []
            for position, token in enumerate(arg):
                if token in ('0', '1'):
                    continue
                # External dynamic atoms and outputs of neighbouring consumers
                # are legitimate operands, but do not directly load this G.
                if isinstance(token, str) and token.startswith('i') and token[1:].isdecimal():
                    if 'input_bits' not in local or int(token[1:]) < local['input_bits']:
                        continue
                match = CONSUMER_PIN.fullmatch(token) if isinstance(token, str) else None
                if match and int(match[1]) < len(loads):
                    # Width on older shells is the demanded result prefix. A
                    # neighbouring operand may reference higher declared bits.
                    declared = loads[int(match[1])].get('declared_width')
                    if declared is None or int(match[2]) < declared:
                        continue
                if not (isinstance(token, str) and token.startswith('p') and token[1:].isdecimal()
                        and int(token[1:]) < w):
                    raise ValueError(f'G consumer {index} ({op}) port {port} bit {position}: invalid origin {token!r}')
                bit = int(token[1:])
                pins[bit] += 1
                uses[op] += 1
                # Consecutive positions mapped to consecutive G bits share a run.
                if runs and position == runs[-1]['operand_lo'] + runs[-1]['count'] and bit == runs[-1]['g_lo'] + runs[-1]['count']:
                    runs[-1]['count'] += 1
                else:
                    runs.append(dict(operand_lo=position, g_lo=bit, count=1))
            if runs:
                roles = G_PORT_ROLES.get(op, ())
                role = roles[port] if port < len(roles) else f'operand_{port}'
                ports.append(dict(port=port, role=role, pin_count=sum(r['count'] for r in runs), bit_runs=runs))
        consumers.append(dict(operation=op, pricing='registered' if op in G_CONSUMERS else 'generic_wiring',
                              ports=ports))
    captures = local['direct_captures']
    for bank, group in enumerate(captures):
        for pin, bit in enumerate(group):
            if type(bit) is not int or not 0 <= bit < w:
                raise ValueError(f'G capture {bank} pin {pin}: invalid output bit {bit!r}')
    return dict(consumers=consumers, pin_uses_by_operation=dict(uses), driven_bits=len(pins),
                operand_pin_count=sum(pins.values()), peak_operand_fanout=max(pins.values(), default=0),
                direct_capture_pin_count=sum(map(len, captures)), direct_captures=captures,
                direct_gate_input_count=None, generic_operations=sorted(set(local['consumers']) - G_CONSUMERS))


def reduction_features(local, statistics=None):
    w = local['output_bits']
    geo = reduction_geometry(w, diagnostic.key(local['terms']))
    stats = reduction_load_statistics(local) if statistics is None else statistics
    uses = Counter(stats['pin_uses_by_operation'])
    area = {name: geo['ks_fused_'+name] for name in
            ('full_cuts', 'half_cuts', 'unpaired_xor', 'unpaired_and', 'unpaired_or', 'unpaired_not')}
    area.update(mux_loaded_bits=uses['mux'], add_loaded_bits=uses['add'])
    depth = geo['ks_fused_depth']
    path = geo['path_fused_log2_path_load_work']
    delay = dict(one=1., depth=depth, load_path=path, log_width=np.log1p(w),
                 carry=geo['ks_fused_carry_depth'], serial_gap=max(0, geo['path_serial_work_gap']),
                 mux_load=np.log1p(uses['mux']), add_load=np.log1p(uses['add']))
    x = dict(log_width=np.log1p(w), log_depth=np.log1p(depth), log_terms=np.log1p(len(local['terms'])),
             path=path, fanout=geo['ks_fused_log2_max_fanout'], overlap=geo['word_overlap_fraction'],
             half=geo['ks_fused_half_fraction'], unpaired=geo['ks_fused_unpaired_fraction'],
             mux=uses['mux']/w, add=uses['add']/w, load_depth=(uses['mux'] + uses['add'])/w*np.log1p(depth),
             load_peak=np.log1p(stats['peak_operand_fanout']), fraction_driven=stats['driven_bits']/w,
             capture_bit_ratio=stats['direct_capture_pin_count']/w, log_consumer_count=np.log1p(len(local['loads'])))
    x.update({'load_'+op: np.log1p(uses[op]/w) for op in G_CONSUMERS})
    return {'delay_ps': (delay, x), 'area_um2': (area, x)}


def state_features(projection, bank):
    counts = projection['owners'][bank]
    bits, signals, domains = (counts[key] for key in ('data_bits', 'data_signals', 'enable_domains'))
    widths = projection['input_widths']
    x = dict(log_bits=np.log1p(bits), log_signals=np.log1p(signals), log_valid=np.log1p(counts['valid_bits']),
             log_domains=np.log1p(domains), reset_fraction=counts['reset_one_bits']/max(1, bits),
             bits_per_domain=np.log1p(bits/max(1, domains)), bits_per_word=np.log1p(bits/max(1, signals)),
             log_depth=np.log1p(projection['L']-1), log_FF=np.log1p(projection['total_FF_bits']),
             log_ports=np.log1p(len(widths)), log_input=np.log1p(sum(widths)))
    return counts, x


def parameters(model, descriptor):
    # Match the calibrated float64 reduction order. Differences of one ULP
    # can change which nearly tied budget proposal becomes the next parent.
    work, shape = descriptor
    raw = np.asarray([shape[n] for n in model['x_names']], dtype=float)
    z = np.r_[1., np.clip((raw - model['x_mean'])/model['x_scale'], -4., 4.)]
    amounts = np.asarray([work[n] for n in model['a_names']], dtype=float) @ model['additive']
    levels = amounts * np.exp(np.clip(z @ model['correction'], -12., 12.))
    start, width = np.exp(np.clip(z @ model['timing'], -14., 16.))
    return float(start), float(start + width), float(levels[0]), float(levels[1])


def curve(period, params):
    low, high, tight, loose = params
    if tight == loose or period <= low:
        return tight
    if period >= high:
        return loose
    u = (period-low)/(high-low)
    h = u*u*(3.-2.*u)
    return math.exp((1.-h)*math.log(tight) + h*math.log(loose))


class DirectPrices:
    """One model resource per instance; cached parameters depend only on the compiled structure."""
    def __init__(self, platform, bundle, payload):
        self.bundle = bundle
        self.platform = platform
        self.profile_sha256 = bundle['profile_sha256']
        if (payload['schema'] != 'autopipe-direct-structure-v1' or payload['platform'] != platform or
                payload['profile_sha256'] != self.profile_sha256):
            raise ValueError('direct structural model/profile mismatch')
        self.models = payload['models']
        g_delay_structure = payload.get('g_delay_structure')
        if g_delay_structure is not None and (platform != 'asap7' or
                                               g_delay_structure != 'unsigned-final-adder-v1'):
            raise ValueError('invalid G timing structure')
        self.g_separate_final_adder = g_delay_structure is not None
        tail = payload.get('g_bounded_tail_delay')
        self.g_tail_coefficients = None
        if tail is not None:
            coefficients = np.asarray(tail['coefficients'], dtype=float)
            if (platform != 'nangate45' or tail['version'] != 'unsigned-prefix-width-v1'
                    or coefficients.shape != (6,) or not np.all(np.isfinite(coefficients))
                    or np.any(coefficients < 0)):
                raise ValueError('invalid G bounded tail response')
            self.g_tail_coefficients = coefficients.reshape(2, 3)
        self.mul_compression_area = None
        self.mul_cell_areas = None
        compression = payload.get('mul_compression_area')
        if compression is not None:
            coefficients = np.asarray(compression['additive'], dtype=float)
            if (compression['features'] != list(mul_compression_area.FEATURE_KEYS)
                    or coefficients.shape != (3, 2) or not np.all(np.isfinite(coefficients))
                    or np.any(coefficients <= 0)):
                raise ValueError('invalid Mul compression area response')
            self.mul_compression_area = coefficients
            if platform == 'nangate45':
                cell_areas = compression.get('cell_areas', {})
                if (set(cell_areas) != set(mul_compression_area.CUTS)
                        or not all(math.isfinite(area) and area > 0 for area in cell_areas.values())):
                    raise ValueError('invalid Nangate45 Mul compression cell areas')
                self.mul_cell_areas = cell_areas
        expected = {**dict.fromkeys(set(FAMILIES.values()) | {'G'}, set(METRICS)), 'S': set(BANKS)}
        if {k: set(m) for k, m in self.models.items()} != expected:
            raise ValueError('incomplete direct structural response families')
        self._bound = ContextVar('bound_reduction_parameters', default={})
        self._op = lru_cache(maxsize=8192)(self._operator_parameters)
        self._g = lru_cache(maxsize=2048)(self._reduction_parameters)

    def _operator_parameters(self, encoded):
        local = json.loads(encoded)
        value = operator_features(local)
        if value is None:
            return None
        family, features = value
        model = self.models[family]
        response = [parameters(model[k], features[k]) for k in METRICS]
        if self.mul_compression_area is not None and family == 'Mul':
            response[1] = self._mul_area_parameters(local, features['area_um2'][0], response[1])
        return response

    def _mul_area_parameters(self, local, work, original):
        spec = local['producer']
        copied = mul_compression_area.copied_partial_products(spec)
        if not copied:
            return original
        levels = np.asarray(mul_compression_area.area_work(spec, self.mul_cell_areas)) @ self.mul_compression_area
        width = spec['value_width']
        direct_capture = dict(producer=spec, consumers=[], captures=[
            dict(banks=1, declared_width=width, result_bit_map=list(range(width)))])
        copy_fraction = copied / work['retained_terms']
        if direct_capture != local or copy_fraction != 1.:
            direct = original
            if direct_capture != local:
                descriptor = operator_features(direct_capture)[1]['area_um2']
                direct = parameters(self.models['Mul']['area_um2'], descriptor)
            levels = np.array(original[2:]) + copy_fraction * (levels - np.array(direct[2:]))
        tight, loose = map(float, levels)
        if min(tight, loose) <= 0:
            return original
        return original[0], original[1], tight, loose

    def _reduction_parameters(self, encoded):
        local = json.loads(encoded)
        stats = reduction_load_statistics(local)
        features = reduction_features(local, stats)
        if self.g_separate_final_adder:
            features['delay_ps'] = reduction_timing.final_adder_features(local, features['delay_ps'])
        response = [parameters(self.models['G'][k], features[k]) for k in METRICS]
        if self.g_tail_coefficients is not None:
            delay = features['delay_ps']
            revised = reduction_timing.final_adder_features(local, delay, bound_unsigned_sum=True)
            if revised is not delay:
                base = np.asarray(response[0])
                changed = np.asarray(parameters(self.models['G']['delay_ps'], revised))
                connections = sum(token.startswith('p') for load in local['loads']
                                  for arg in load['args'] for token in arg)
                density = connections / local['output_bits']
                direct, decay = self.g_tail_coefficients
                weight = direct / (1. + decay * density)
                begin = base[0] * (changed[0] / base[0]) ** weight[0]
                width = (base[1] - base[0]) * ((changed[1] - changed[0]) / (base[1] - base[0])) ** weight[0]
                response[0] = tuple(map(float, np.r_[begin, begin + width,
                                                   base[2:] * (changed[2:] / base[2:]) ** weight[1:]]))
        return response, stats

    @contextmanager
    def compiled_regions(self, owners):
        """Keep each wiring description once; budget traces contain its structural digest."""
        bound = {}
        rows, load_reports = [], []
        for row in owners['G_regions']:
            query = row['query']
            wiring = diagnostic.key(query['compiled_load'])
            identity = hashlib.sha256(wiring.encode()).hexdigest()
            try:
                params, stats = self._g(wiring)
            except ValueError as error:
                raise ValueError(f"G {row['root']} at stage {row['stage']}: {error}") from error
            bound[identity] = params, stats
            reports = [dict(consumer, node=node) for consumer, node in
                       zip(stats['consumers'], row['consumer_nodes'], strict=True)]
            load_reports.append(dict(stats, consumers=reports, root=row['root'], stage=row['stage']))
            rows.append(dict(row, query=dict(query, compiled_load=identity)))
        token = self._bound.set(bound)
        try:
            yield dict(owners, G_regions=rows, G_load_estimates=load_reports)
        finally:
            self._bound.reset(token)

    def operator_price(self, query):
        flow = query['flow_context']
        t = flow['target_period_ps']
        check_period(t)
        if (query['version'] != 'arithmetic-workload-query-v2' or flow['target_platform'] != self.platform or
                flow['profile_sha256'] != self.profile_sha256 or flow['evaluation_stage'] != 'grt' or flow['abc_target_ps'] != t):
            raise ValueError('operator query identity mismatch')
        params = self._op(diagnostic.key(query['local_context']))
        values = [0., 0.] if params is None else [curve(t, p) for p in params]
        return dict(zip(METRICS, values), source='direct structural operator', qualified=False, extrapolation=True,
                    full_D_ready=False, flags=['proven_zero_body'] if params is None else [])

    def reduction_price(self, query):
        t = query['target_ps']
        check_period(t)
        if (query.get('target_platform', self.platform) != self.platform or
                query.get('profile_sha256', self.profile_sha256) != self.profile_sha256):
            raise ValueError('G query platform/profile mismatch')
        local = query.get('compiled_load')
        if local is None:
            # A standalone terms-only query is the original full-width direct-capture shell.
            # Compiled regions provide explicit captures, including zero captures.
            if query.keys() - {'target_ps', 'output_bits', 'terms', 'target_platform', 'profile_sha256'}:
                raise ValueError('compiled G requires explicit load and capture mappings')
            w = query['output_bits']
            local = dict(output_bits=w, terms=query['terms'], loads=[], consumers=[], direct_captures=[list(range(w))])
        if isinstance(local, str):
            if local not in self._bound.get():
                raise ValueError('G load digest has no binding in the current design')
            params, stats = self._bound.get()[local]
        else:
            params, stats = self._g(diagnostic.key(local))
        price = dict(zip(METRICS, (curve(t, p) for p in params)), source='direct structural expanded G',
                     qualified=False, extrapolation=True)
        if stats['generic_operations']:
            price['generic_wiring_accuracy_pending'] = stats['generic_operations']
        return price

    def state_areas(self, projection):
        t = projection['target_ps']
        check_period(t)
        areas = {}
        for bank in BANKS:
            low, high, tight, loose = parameters(self.models['S'][bank], state_features(projection, bank))
            if tight == loose == 0.:
                areas[bank] = 0.
                continue
            u = np.clip((t-low)/(high-low), 0., 1.)
            h = u*u*(3.-2.*u)
            areas[bank] = float(np.exp((1.-h)*np.log(tight) + h*np.log(loose)))
        return areas
