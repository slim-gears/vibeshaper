"""Rigid As-Built Joint plugin (0 DOF)."""
from typing import Any, Dict, Optional

from .base import BaseJoint, JointContext, JointSyncContext, pairwise_parts


class RigidJoint(BaseJoint):
    type = 'rigid'
    name = 'Rigid'
    order = 10
    fusion_motion_kind = 'RigidJointMotion'
    uses_origin = False
    uses_axis = False
    prompt = '"rigid": locks "part1" and "part2" with 0 DOF (no "origin" needed).'
    schema = {'part1': {'type': 'string'}, 'part2': {'type': 'string'}}

    def execute(self, spec: Dict[str, Any], ctx: JointContext) -> None:
        p1, p2 = pairwise_parts(spec)
        occ1, occ2 = ctx.resolve_occ(p1), ctx.resolve_occ(p2)
        inp = ctx.parent_comp.asBuiltJoints.createInput(occ1, occ2, None)
        inp.setAsRigidJointMotion()
        ctx.set_name(ctx.parent_comp.asBuiltJoints.add(inp), spec)

    def extract(self, live: Any, ctx: JointSyncContext) -> Optional[Dict[str, Any]]:
        p1 = ctx.ref_for_occ(ctx.get(live, 'occurrenceOne'))
        p2 = ctx.ref_for_occ(ctx.get(live, 'occurrenceTwo'))
        if not p1 or not p2 or p1 == p2:
            return None
        return {'type': self.type, 'part1': p1, 'part2': p2}
