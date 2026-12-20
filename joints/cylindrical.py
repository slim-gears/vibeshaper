"""Cylindrical As-Built Joint plugin (rotation + linear slide on the same axis)."""
import math
from typing import Any, Dict, Optional

from .base import JS_AXIS, JS_LEN, JS_LIMIT, BaseJoint, JointContext, JointSyncContext, pairwise_parts


class CylindricalJoint(BaseJoint):
    type = 'cylindrical'
    name = 'Cylindrical'
    order = 50
    fusion_motion_kind = 'CylindricalJointMotion'
    expr_keys = ('origin', 'rotation_limits', 'slide_limits', 'rotation', 'slide')
    limit_keys = ('rotation_limits', 'slide_limits')
    value_keys = ('rotation', 'slide')
    prompt = '"cylindrical": rotation + slide along "axis" at "origin"; optional "rotation_limits", "slide_limits", "rotation", "slide".'
    schema = {
        'part1': {'type': 'string'}, 'part2': {'type': 'string'},
        'origin': {'type': 'array', 'items': JS_LEN, 'minItems': 3, 'maxItems': 3},
        'axis': JS_AXIS,
        'rotation_limits': JS_LIMIT, 'slide_limits': JS_LIMIT,
        'rotation': JS_LEN, 'slide': JS_LEN,
    }

    def execute(self, spec: Dict[str, Any], ctx: JointContext) -> None:
        p1, p2 = pairwise_parts(spec)
        occ1, occ2 = ctx.resolve_occ(p1), ctx.resolve_occ(p2)
        geom = ctx.get_origin_geom(spec.get('origin', [0, 0, 0]))
        inp = ctx.parent_comp.asBuiltJoints.createInput(occ1, occ2, geom)
        ax = str(spec.get('axis', 'z')).lower()
        inp.setAsCylindricalJointMotion(ctx.axis_dir[ax])
        joint = ctx.parent_comp.asBuiltJoints.add(inp)
        ctx.set_name(joint, spec)
        self.apply_limits_and_motion(spec, joint, ctx.cm, ctx.rad, ctx.apply_limits)

    def apply_limits_and_motion(self, spec: Dict[str, Any], live: Any, cm, rad, apply_limits) -> bool:
        motion = getattr(live, 'jointMotion', None)
        if motion is None:
            return False
        apply_limits(motion.rotationLimits, spec.get('rotation_limits'), rad)
        apply_limits(motion.slideLimits, spec.get('slide_limits'), cm)
        self.apply_motion(spec, live, cm, rad)
        return True

    def apply_motion(self, spec: Dict[str, Any], live: Any, cm, rad) -> None:
        motion = getattr(live, 'jointMotion', None)
        if motion is None:
            return
        if 'rotation' in spec:
            motion.rotationValue = rad(spec['rotation'])
        if 'slide' in spec:
            motion.slideValue = cm(spec['slide'])

    def sync(self, spec: Dict[str, Any], live: Any, ctx: JointSyncContext) -> bool:
        motion = ctx.get(live, 'jointMotion')
        if motion is None:
            return False
        changed = False
        changed |= ctx.sync_limit(spec, 'rotation_limits', ctx.get(motion, 'rotationLimits'), 'deg')
        changed |= ctx.sync_limit(spec, 'slide_limits', ctx.get(motion, 'slideLimits'), 'mm')
        changed |= ctx.sync_val(spec, 'rotation', ctx.get(motion, 'rotationValue'), 'deg')
        changed |= ctx.sync_val(spec, 'slide', ctx.get(motion, 'slideValue'), 'mm')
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
        rlim = ctx.read_limits(ctx.get(motion, 'rotationLimits'), 'deg')
        if rlim:
            entry['rotation_limits'] = rlim
        slim = ctx.read_limits(ctx.get(motion, 'slideLimits'), 'mm')
        if slim:
            entry['slide_limits'] = slim
        rv = ctx.get(motion, 'rotationValue')
        if rv is not None and abs(math.degrees(float(rv))) > ctx.tol_mm:
            entry['rotation'] = ctx.fmt_deg(rv)
        sv = ctx.get(motion, 'slideValue')
        if sv is not None and abs(float(sv) * ctx.cm_scale) > ctx.tol_mm:
            entry['slide'] = ctx.fmt_mm(float(sv) * ctx.cm_scale)
        return entry
