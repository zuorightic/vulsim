"""Load versioned inference resources without training or a physical backend."""
from contextlib import contextmanager, nullcontext
import hashlib
import json
import math
from pathlib import Path
from statistics import median

from .workload_final_prices import CachedPrices
from . import workload_diagnostic
from .operator_known_bits import bind_operator_known_bits

ROOT = Path(__file__).resolve().parents[2]
MODELS = ROOT / 'vullib/models/autopipe'
EXAMPLES = ROOT / 'example/autopipe'


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_models():
    manifest = read(MODELS / 'manifest.json')
    if manifest['schema'] != 'autopipe-direct-structure-rc-v1':
        raise ValueError('unsupported model manifest')
    for relative, expected in manifest['files_sha256'].items():
        path = (MODELS / relative).resolve()
        if not path.is_relative_to(MODELS.resolve()) or sha(path) != expected:
            raise ValueError('frozen model resource changed: ' + relative)
    return manifest


def asap7_characterization():
    contract = read(MODELS / 'asap7/characterization.json')
    families = contract['families']
    # The diagnostic Sub/Compare shell uses the pooled train-source median.
    # Each source contributes once, even if present in multiple families.
    source_boundaries = {}
    for family in families.values():
        for source, boundary in family['source_medians_ps'].items():
            source_boundaries.setdefault(source, []).append(boundary)
    pooled = median(median(boundaries) for boundaries in source_boundaries.values())
    for family in ('Sub', 'Compare'):
        families[family] = dict(H_char_ps=pooled, alpha=contract['direct_capture_alpha'],
                                sources=len(source_boundaries), qualified=False,
                                boundary_role='train-source-pooled cross-family extrapolation; no family-specific shell observations')
    return contract


class Asap7Runtime:
    def __init__(self):
        self.prices = CachedPrices(read(MODELS / 'asap7/response.json'))
        self.contract = asap7_characterization()

    def evaluate(self, graph, view, state, owners, **kwargs):
        return workload_diagnostic.evaluate(graph, view, state, owners, self.prices, **kwargs)

    def optimize(self, graph, view, state, owners, **kwargs):
        from .workload_tight_equivalent import optimize
        return optimize(graph, view, state, owners, self.prices, self.contract, **kwargs)


class DirectRuntime:
    """Score compiled owners with frozen direct prices and the existing budget search."""
    def __init__(self, platform, engine, payload, *, propagate_known_bits):
        from .direct_structure import DirectPrices
        self.engine = engine
        self.contract = engine.contract
        self.prices = DirectPrices(platform, engine.prices.bundle, payload)
        data_boundary = payload.get('effective_data_boundary_ps')
        if data_boundary is not None:
            bank = self.prices.bundle['S']
            reserve = bank['joint_reserve_ps']
            if (platform != 'nangate45' or set(data_boundary) != set(bank['data_boundary_ps'])
                    or not all(math.isfinite(value) and value > reserve for value in data_boundary.values())):
                raise ValueError('invalid data-path boundary')
            self.prices.bundle['data_path_boundary_ps'] = {key:value-reserve for key,value in data_boundary.items()}
        self.propagate_known_bits = propagate_known_bits
        # Nangate45 uses its own cells for ordinary Boolean logic.
        self.context = getattr(engine.prices, 'context', nullcontext)

    @contextmanager
    def bound(self, graph, view, state, owners):
        from .reduction_loads import bind_reduction_loads
        if hasattr(self.engine, 'check'):
            self.engine.check(owners)
        if owners['profile_sha256'] != self.prices.profile_sha256:
            raise ValueError('owner platform profile mismatch')
        compiled = bind_reduction_loads(graph, view, state, owners)
        if self.propagate_known_bits:
            compiled = bind_operator_known_bits(graph, compiled)
        with self.prices.compiled_regions(compiled) as bound, self.context():
            yield bound

    def evaluate(self, graph, view, state, owners, **kwargs):
        with self.bound(graph, view, state, owners) as bound:
            queries = kwargs.get('owner_queries')
            if queries is not None:
                from .workload_equivalent import request_at
                overrides = dict(queries)
                for old, new in zip(owners['operators'], bound['operators'], strict=True):
                    node = old['node']
                    if node in overrides and old['query'] != new['query']:
                        query = overrides[node]
                        period = query['flow_context']['target_period_ps']
                        # Archives may supply the exported query plus a local period.
                        if query == request_at(old['query'], period):
                            overrides[node] = request_at(new['query'], period)
                for region in bound['G_regions']:
                    root = region['root']
                    if root in overrides and 'compiled_load' not in overrides[root]:
                        overrides[root] = dict(overrides[root], compiled_load=region['query']['compiled_load'])
                kwargs['owner_queries'] = overrides
            prediction = workload_diagnostic.evaluate(graph, view, state, bound, self.prices, **kwargs)
            prediction['G_load_estimates'] = bound['G_load_estimates']
            return prediction

    def optimize(self, graph, view, state, owners, **kwargs):
        from .workload_tight_equivalent import optimize
        with self.bound(graph, view, state, owners) as bound:
            result = optimize(graph, view, state, bound, self.prices, self.contract, **kwargs)
            result['model_response_refitted'] = True
            # Each candidate retains its physical pin mapping once, independently
            # of how many local-period proposals were tried for the same wiring.
            if result['prediction'] is None:
                result['G_load_estimates'] = bound['G_load_estimates']
            else:
                result['prediction'] = dict(result['prediction'], G_load_estimates=bound['G_load_estimates'])
            return result


def runtime(platform, *, propagate_known_bits=True):
    verify_models()
    if platform == 'asap7':
        engine = Asap7Runtime()
    elif platform == 'nangate45':
        from .nangate45_pipeline_runtime import load_package
        engine = load_package(MODELS / 'nangate45/package.json')
    else:
        raise ValueError('supported models: asap7, nangate45')
    return DirectRuntime(platform, engine, read(MODELS / platform / 'direct-structure.json'),
                         propagate_known_bits=propagate_known_bits)
