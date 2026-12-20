"""The assembly joint plugin interface.

A joint plugin owns one joint `"type"` inside an assembly's `"joints"` list: its JSON schema
properties, prompt description, validation, Fusion 360 execution, reverse sync, and import
extraction. Joint plugins never import each other; they communicate through JointContext and
JointSyncContext.
"""
from dataclasses import dataclass, field
import json
import re
from typing import Any, Callable, Dict, Optional, Set, Tuple

AXES = ('x', 'y', 'z')
JS_LEN = {'type': ['string', 'number']}
JS_LIMIT = {'type': 'object', 'properties': {'min': JS_LEN, 'max': JS_LEN, 'rest': JS_LEN}}
JS_AXIS = {'enum': list(AXES)}


@dataclass
class JointContext:
    """Shared helpers passed to a joint plugin's `execute(spec, ctx)`."""
    parent_comp: Any
    occ_map: Dict[str, Any]
    resolve_occ: Callable[[str], Any]
    get_origin_geom: Callable[[Any], Any]
    axis_dir: Dict[str, Any]
    axis_ent: Dict[str, Any]
    joint_directions: Any
    cm: Callable[[Any], float]
    rad: Callable[[Any], float]
    apply_limits: Callable[[Any, Optional[Dict[str, Any]], Callable[[Any], float]], None]

    def set_name(self, obj: Any, spec: Dict[str, Any]) -> None:
        jname = spec.get('name') or spec.get('id')
        if jname and obj is not None:
            try:
                obj.name = jname
            except Exception:
                pass


@dataclass
class JointSyncContext:
    """Shared pure-stdlib helpers passed to a joint plugin's `sync` and `extract`."""
    get: Callable
    items: Callable
    ev: Any
    ref_for_occ: Callable[[Any], Optional[str]]
    dir_to_axis: Callable[[Any, str, Optional[str], str], str]
    read_limits: Callable[[Any, str], Optional[Dict[str, Any]]]
    sync_limit: Callable[[Dict[str, Any], str, Any, str], bool]
    sync_val: Callable[[Dict[str, Any], str, Any, str], bool]
    fmt_mm: Callable[[float], str]
    fmt_deg: Callable[[float], str]
    fmt_num: Callable[[float], Any]
    slug_id: Callable[[str, str], str]
    cm_scale: float = 10.0
    tol_mm: float = 1e-3

    def extract_origin(self, live: Any) -> Optional[list]:
        geom = self.get(live, 'geometry')
        org = self.get(geom, 'origin') if geom is not None else None
        if org is not None and hasattr(org, 'x'):
            vals = [
                self.fmt_num(org.x * self.cm_scale),
                self.fmt_num(org.y * self.cm_scale),
                self.fmt_num(org.z * self.cm_scale),
            ]
            if any(v != 0 for v in vals):
                return [self.fmt_mm(v) if v != 0 else 0 for v in vals]
        return None


def pairwise_parts(spec: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    return spec.get('part1') or spec.get('occurrence1'), spec.get('part2') or spec.get('occurrence2')


class BaseJoint:
    type: str = ''
    name: str = ''
    order: int = 100
    fusion_collection: str = 'asBuiltJoints'   # 'asBuiltJoints' or 'rigidGroups'
    fusion_motion_kind: Optional[str] = None   # e.g. 'RevoluteJointMotion'
    expr_keys: Tuple[str, ...] = ()
    prompt: str = ''
    schema: Dict[str, Any] = {}
    uses_origin: bool = True
    uses_axis: bool = True
    limit_keys: Tuple[str, ...] = ()
    value_keys: Tuple[str, ...] = ()

    def get_schema(self) -> Dict[str, Any]:
        return dict(self.schema)

    def get_prompt(self) -> str:
        return self.prompt

    def validate(self, spec: Dict[str, Any], ref_tree: Dict[str, Any], where: str,
                 check_ref: Callable, check_limit: Callable) -> None:
        """Default validation for pairwise As-Built joints (`part1`, `part2`, optional `origin`, `axis`, limits, values)."""
        p1, p2 = pairwise_parts(spec)
        if not p1 or not p2:
            raise ValueError(f'{where}: missing part1 and/or part2')
        check_ref(p1, ref_tree, where, 'part1')
        check_ref(p2, ref_tree, where, 'part2')
        if p1 == p2:
            raise ValueError(f'{where}: part1 and part2 must be different occurrences ({p1!r})')
        if self.uses_origin and 'origin' in spec:
            org = spec['origin']
            if not (isinstance(org, list) and len(org) == 3
                    and all(not isinstance(v, bool) and isinstance(v, (str, int, float)) for v in org)):
                raise ValueError(f'{where}: origin must be [x, y, z]')
        if self.uses_axis and 'axis' in spec and str(spec['axis']).lower() not in AXES:
            raise ValueError(f'{where}: axis must be one of {AXES}')
        for lk in self.limit_keys:
            if lk in spec:
                check_limit(spec[lk], f'{where}.{lk}')
        for vk in self.value_keys:
            if vk in spec and (isinstance(spec[vk], bool) or not isinstance(spec[vk], (str, int, float))):
                raise ValueError(f'{where}.{vk}: must be a numeric expression or number')

    def execute(self, spec: Dict[str, Any], ctx: JointContext) -> None:
        raise NotImplementedError

    def apply_motion(self, spec: Dict[str, Any], live: Any, cm: Callable, rad: Callable) -> None:
        """Apply (or restore) live motion values (rotation/slide/pitch/yaw/roll) onto an existing Fusion joint."""
        return None

    def can_update_live(self, old_spec: Dict[str, Any], new_spec: Dict[str, Any],
                        dirty_params: Optional[Set[str]] = None) -> bool:
        """True when only limits, motion values, or display name changed (no structural joint rebuild needed)."""
        if self.fusion_collection != 'asBuiltJoints':
            return False
        live_keys = set(self.limit_keys) | set(self.value_keys) | {'name'}
        if not (live_keys - {'name'}):
            return False
        old_struct = {k: v for k, v in old_spec.items() if k not in live_keys}
        new_struct = {k: v for k, v in new_spec.items() if k not in live_keys}
        if old_struct != new_struct:
            return False
        if dirty_params:
            struct_expr_keys = [k for k in self.expr_keys if k not in live_keys]
            if struct_expr_keys:
                blob = json.dumps([new_spec.get(k) for k in struct_expr_keys if k in new_spec])
                if set(re.findall(r'[A-Za-z_][A-Za-z0-9_]*', blob)) & dirty_params:
                    return False
        return True

    def apply_limits_and_motion(self, spec: Dict[str, Any], live: Any, cm: Callable, rad: Callable,
                                apply_limits: Callable) -> bool:
        """Update an existing live Fusion joint's limits and motion values in-place."""
        return False

    def sync(self, spec: Dict[str, Any], live: Any, ctx: JointSyncContext) -> bool:
        return False

    def extract(self, live: Any, ctx: JointSyncContext) -> Optional[Dict[str, Any]]:
        return None
