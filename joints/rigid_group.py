"""Fusion Rigid Group plugin (locks 2+ occurrences together in one feature)."""
from typing import Any, Callable, Dict, List, Optional

from .base import BaseJoint, JointContext, JointSyncContext


class RigidGroupJoint(BaseJoint):
    type = 'rigid_group'
    name = 'Rigid group'
    order = 20
    fusion_collection = 'rigidGroups'
    fusion_motion_kind = None
    uses_origin = False
    uses_axis = False
    prompt = '"rigid_group": locks all listed "parts" ([occ_ref, ...]) together in one Rigid Group; optional "include_children": true|false (default false).'
    schema = {
        'parts': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1},
        'include_children': {'type': 'boolean'},
    }

    def validate(self, spec: Dict[str, Any], ref_tree: Dict[str, Any], where: str,
                 check_ref: Callable, check_limit: Callable) -> None:
        if 'include_children' in spec and not isinstance(spec['include_children'], bool):
            raise ValueError(f'{where}: include_children must be true or false')
        include_children = bool(spec.get('include_children', False))
        parts = spec.get('parts')
        if not isinstance(parts, list) or not parts:
            raise ValueError(f'{where}: rigid_group requires a non-empty "parts" list')
        seen_parts = set()
        sub_trees = []
        for k, pref in enumerate(parts):
            sub_trees.append(check_ref(pref, ref_tree, where, f'parts[{k}]'))
            norm_p = '/'.join(s.strip() for s in pref.split('/'))
            if norm_p in seen_parts:
                raise ValueError(f'{where}: duplicate part {pref!r} in rigid_group')
            seen_parts.add(norm_p)
        if len(parts) < 2 and not (include_children and sub_trees[0]):
            raise ValueError(f'{where}: rigid_group needs at least 2 parts (or 1 sub-assembly with include_children: true)')

    def execute(self, spec: Dict[str, Any], ctx: JointContext) -> None:
        import adsk.core
        occ_coll = adsk.core.ObjectCollection.create()
        for pref in spec['parts']:
            occ_coll.add(ctx.resolve_occ(pref))
        rg = ctx.parent_comp.rigidGroups.add(occ_coll, bool(spec.get('include_children', False)))
        ctx.set_name(rg, spec)

    def extract(self, live: Any, ctx: JointSyncContext) -> Optional[Dict[str, Any]]:
        parts: List[str] = []
        for o in ctx.items(ctx.get(live, 'occurrences')):
            ref = ctx.ref_for_occ(o)
            if ref and ref not in parts:
                parts.append(ref)
        if len(parts) < 2:
            return None
        return {'type': self.type, 'parts': parts}
