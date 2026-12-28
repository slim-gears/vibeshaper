"""The timeline feature plugin interface.

A feature plugin owns one timeline step type ("op"): its JSON schema properties, prompt docs,
structural validation, and Fusion 360 execution. Feature plugins never import each other; they
communicate indirectly through the shared ValidationContext and BuildContext.
"""
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

PLANES = ('xy', 'xz', 'yz')
SKETCH_PLANES = ('xy', 'xz', 'yz', '3d')
AXES = ('x', 'y', 'z')
MODES = ('new_body', 'join', 'cut', 'intersect')

JS_LEN = {'type': ['string', 'number']}
JS_POINT = {'type': 'array', 'items': JS_LEN, 'minItems': 2, 'maxItems': 3}
JS_CENTER = {'type': 'array', 'items': JS_LEN, 'minItems': 2, 'maxItems': 3}
JS_AXIS = {'enum': list(AXES)}
JS_PLANE = {'enum': list(SKETCH_PLANES)}
JS_MODE = {'enum': list(MODES)}


@dataclass
class ValidationContext:
    """State accumulated while validating one timeline."""
    params: Dict[str, Any] = field(default_factory=dict)
    sketches: Set[str] = field(default_factory=set)
    features: Set[str] = field(default_factory=set)
    sketch_entities: Dict[str, Set[str]] = field(default_factory=dict)


@dataclass
class BuildContext:
    """Shared state and unit/expression helpers for executing one timeline in Fusion."""
    root: Any
    index: int
    params: Dict[str, Any]
    um: Any
    sketches: Dict[str, Any]
    features: Dict[str, Any]
    last_feature: Any
    base_planes: Dict[str, Any]
    axes_map: Dict[str, Any]
    ops: Dict[str, Any]
    world: Dict[str, Callable]
    ex: Callable
    cm: Callable
    angle_ex: Callable
    eval_count: Callable
    design: Any = None
    styled_bodies: List[Any] = field(default_factory=list)
    sketch_entities: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    sketch_pt_fns: Dict[str, Callable] = field(default_factory=dict)

    def add_feature(self, step: Dict[str, Any], feat: Any, default_id: Optional[str] = None) -> None:
        fid = step.get('id', default_id or f'_{step["op"]}_{self.index}')
        self.features[fid] = feat
        self.last_feature = feat


@dataclass
class UpdateContext:
    """Shared helpers passed to a feature plugin's `update_step(old_step, new_step, entity, ctx)`."""
    design: Any
    ex: Callable[[Any], str]
    angle_ex: Callable[[Any], str]
    cm: Callable[[Any], float]
    set_param: Callable[..., bool]
    get: Callable
    items: Callable


@dataclass
class SyncContext:
    """Shared pure-stdlib helpers passed to a feature plugin's `sync_step` and `extract_step`."""
    design: Any
    params: Dict[str, Any]
    ev: Any
    unmap: Callable[[Any], str]
    mparams: List[Any]
    get: Callable
    items: Callable
    token: Callable[[Any], Optional[str]]
    kind_name: Callable[[Any], str]
    first_param_expr: Callable
    clean_expr: Callable
    same_expr: Callable
    sync_mode: Callable[[Dict[str, Any], Any, str], bool]
    read_mode: Callable[[Any, str], str]
    infer_axis: Callable[[Any, str], str]
    infer_edge_selector: Callable[[Any], str]
    infer_face_normal_selector: Callable[[Any, str], str]
    sketch_from_profiles: Callable[[Any], Optional[Any]]
    ensure_sketch_id: Callable[[Any, List[Dict[str, Any]]], Optional[str]]
    slug_id: Callable[[str, str, bool], str]
    register_id: Callable[[Any, str, bool], None]
    lookup_feature_id: Callable[[Any], Optional[str]]
    consume_next_if: Callable[[str], Optional[Any]]
    sync_sketch: Callable[[Dict[str, Any], Any], bool]
    extract_sketch: Callable[[Any], Optional[Dict[str, Any]]]


class BaseFeature:
    op = ''                      # unique timeline step "op" name
    name = ''                    # human-readable name (logs, docs)
    order = 100                  # lower order comes first in prompts and schemas
    target_key: Optional[str] = 'feature'  # fallback key for progress labels when "id" is omitted
    fusion_kind: Optional[str] = None      # Fusion timeline entity kind (e.g. 'Extrude', 'Fillet', 'Sketch')
    sync_consume_kinds: Tuple[str, ...] = ()  # override when one step creates multiple Fusion timeline entities
    is_sketch: bool = False                # True for sketch ops (populates sketch id maps during sync)
    prompt = ''                  # syntax & usage line for the system prompt
    rules = ''                   # optional lines for RULES & BEST PRACTICES
    schema: Dict[str, Any] = {}  # JSON schema properties contributed by this op

    def get_schema(self) -> Dict[str, Any]:
        return dict(self.schema)

    def get_prompt(self) -> str:
        return self.prompt

    def extra_prompt(self) -> str:
        return ''

    def label(self, step: Dict[str, Any]) -> str:
        what = step.get('id') or (step.get(self.target_key) if self.target_key else '') or ''
        return f'{self.op} {what}'.strip() if what else self.op

    def default_step_id(self, step: Dict[str, Any]) -> Optional[str]:
        """Feature/sketch id registered for this step when syncing (default: step['id'])."""
        return step.get('id')

    def validate(self, step: Dict[str, Any], where: str, ctx: ValidationContext) -> None:
        """Raise ValueError (mentioning `where`) when the step is invalid."""

    def execute(self, step: Dict[str, Any], ctx: BuildContext) -> None:
        """Build the feature in Fusion using `ctx`."""
        raise NotImplementedError

    def sync_step(self, step: Dict[str, Any], entity: Any, ctx: SyncContext) -> bool:
        """Sync live Fusion edits from `entity` back into `step` in-place. Returns True if changed."""
        return False

    def update_step(self, old_step: Dict[str, Any], new_step: Dict[str, Any],
                    entity: Any, ctx: UpdateContext) -> bool:
        """Update `entity` in-place when only scalar properties changed between `old_step` and `new_step`.
        Returns True if fully updated in-place; False to trigger a suffix rebuild from this step."""
        return False

    def extract_step(self, entity: Any, ctx: SyncContext) -> List[Dict[str, Any]]:
        """Convert a newly discovered Fusion timeline `entity` into DSL step(s) for sync/import."""
        return []

    def pattern_copies(self, step: Dict[str, Any], fid: str, ev: Callable[[Any], float]) -> int:
        """How many copies this step makes of feature `fid` for BOM counting (1 when none)."""
        return 1

    def rebuild_refs(self, step: Dict[str, Any]):
        """Values in `step` whose parameters require a rebuild when changed (e.g. 3D sketch coords)."""
        return None

    def required_live_sketches(self, step: Dict[str, Any]):
        """Sketch IDs whose live entity maps must be rebuilt if this step runs in a delta suffix."""
        return set()
