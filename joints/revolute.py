"""Revolute As-Built Joint plugin (1 rotational DOF)."""
import math
from typing import Any, Dict, Optional

from .base import JS_AXIS, JS_LEN, JS_LIMIT, BaseJoint, JointContext, JointSyncContext, pairwise_parts


class RevoluteJoint(BaseJoint):
    type = 'revolute'
    name = 'Revolute'
    order = 30
    fusion_motion_kind = 'RevoluteJointMotion'
    expr_keys = ('origin', 'limits', 'rotation_limits', 'value', 'rotation')
    limit_keys = ('limits', 'rotation_limits')
    value_keys = ('value', 'rotation')
    prompt = '"revolute": hinge rotation about "axis" ("x"|"y"|"z", default "z") at "origin"; optional "limits" ({"min","max","rest"} deg), "value" (deg).'
    schema = {
        'part1': {'type': 'string'}, 'part2': {'type': 'string'},
        'origin': {'type': 'array', 'items': JS_LEN, 'minItems': 3, 'maxItems': 3},
        'axis': JS_AXIS,
        'limits': JS_LIMIT, 'rotation_limits': JS_LIMIT,
        'value': JS_LEN, 'rotation': JS_LEN,
    }

    def execute(self, spec: Dict[str, Any], ctx: JointContext) -> None:
        p1, p2 = pairwise_parts(spec)
        occ1, occ2 = ctx.resolve_occ(p1), ctx.resolve_occ(p2)
        geom = ctx.get_origin_geom(spec.get('origin', [0, 0, 0]))
        inp = ctx.parent_comp.asBuiltJoints.createInput(occ1, occ2, geom)
        ax = str(spec.get('axis', 'z')).lower()
        inp.setAsRevoluteJointMotion(ctx.axis_dir[ax])
        joint = ctx.parent_comp.asBuiltJoints.add(inp)
        ctx.set_name(joint, spec)
        self.apply_limits_and_motion(spec, joint, ctx.cm, ctx.rad, ctx.apply_limits)

    def apply_limits_and_motion(self, spec: Dict[str, Any], live: Any, cm, rad, apply_limits) -> bool:
        motion = getattr(live, 'jointMotion', None)
        if motion is None:
            return False
        apply_limits(motion.rotationLimits, spec.get('rotation_limits') or spec.get('limits'), rad)
        self.apply_motion(spec, live, cm, rad)
        return True

    def apply_motion(self, spec: Dict[str, Any], live: Any, cm, rad) -> None:
        motion = getattr(live, 'jointMotion', None)
        if motion is None:
            return
        if 'rotation' in spec:
            motion.rotationValue = rad(spec['rotation'])
        elif 'value' in spec:
            motion.rotationValue = rad(spec['value'])

    def sync(self, spec: Dict[str, Any], live: Any, ctx: JointSyncContext) -> bool:
        motion = ctx.get(live, 'jointMotion')
        if motion is None:
            return False
        lkey = 'rotation_limits' if 'rotation_limits' in spec else 'limits'
        vkey = 'rotation' if 'rotation' in spec else 'value'
        changed = False
        changed |= ctx.sync_limit(spec, lkey, ctx.get(motion, 'rotationLimits'), 'deg')
        changed |= ctx.sync_val(spec, vkey, ctx.get(motion, 'rotationValue'), 'deg')
        return changed

    def extract(self, live: Any, ctx: JointSyncContext) -> Optional[Dict[str, Any]]:
        p1 = ctx.ref_for_occ(ctx.get(live, 'occurrenceOne'))
        p2 = ctx.ref_for_occ(ctx.get(live, 'occurrenceTwo'))
        if not p1 or not p2 or p1 == p2:
            return None
        motion = ctx.get(live, 'jointMotion')
        entry: Dict[str, Any] = {'type': self.type, 'part1': p1, 'part2': p2}
        org = ctx.extract_origin(live)
        if org:
            entry['origin'] = org
        entry['axis'] = ctx.dir_to_axis(motion, 'rotationAxis', 'customRotationAxisEntity', 'z')
        lim = ctx.read_limits(ctx.get(motion, 'rotationLimits'), 'deg')
        if lim:
            entry['limits'] = lim
        v = ctx.get(motion, 'rotationValue')
        if v is not None and abs(math.degrees(float(v))) > ctx.tol_mm:
            entry['value'] = ctx.fmt_deg(v)
        return entry
