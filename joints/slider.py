"""Slider As-Built Joint plugin (1 linear DOF)."""
from typing import Any, Dict, Optional

from .base import JS_AXIS, JS_LEN, JS_LIMIT, BaseJoint, JointContext, JointSyncContext, pairwise_parts


class SliderJoint(BaseJoint):
    type = 'slider'
    name = 'Slider'
    order = 40
    fusion_motion_kind = 'SliderJointMotion'
    expr_keys = ('origin', 'limits', 'slide_limits', 'value', 'slide')
    limit_keys = ('limits', 'slide_limits')
    value_keys = ('value', 'slide')
    prompt = '"slider": linear slide along "axis" ("x"|"y"|"z", default "z") at "origin"; optional "limits" ({"min","max","rest"} mm), "value" (mm).'
    schema = {
        'part1': {'type': 'string'}, 'part2': {'type': 'string'},
        'origin': {'type': 'array', 'items': JS_LEN, 'minItems': 3, 'maxItems': 3},
        'axis': JS_AXIS,
        'limits': JS_LIMIT, 'slide_limits': JS_LIMIT,
        'value': JS_LEN, 'slide': JS_LEN,
    }

    def execute(self, spec: Dict[str, Any], ctx: JointContext) -> None:
        p1, p2 = pairwise_parts(spec)
        occ1, occ2 = ctx.resolve_occ(p1), ctx.resolve_occ(p2)
        geom = ctx.get_origin_geom(spec.get('origin', [0, 0, 0]))
        inp = ctx.parent_comp.asBuiltJoints.createInput(occ1, occ2, geom)
        ax = str(spec.get('axis', 'z')).lower()
        inp.setAsSliderJointMotion(ctx.axis_dir[ax])
        joint = ctx.parent_comp.asBuiltJoints.add(inp)
        ctx.set_name(joint, spec)
        self.apply_limits_and_motion(spec, joint, ctx.cm, ctx.rad, ctx.apply_limits)

    def apply_limits_and_motion(self, spec: Dict[str, Any], live: Any, cm, rad, apply_limits) -> bool:
        motion = getattr(live, 'jointMotion', None)
        if motion is None:
            return False
        apply_limits(motion.slideLimits, spec.get('slide_limits') or spec.get('limits'), cm)
        self.apply_motion(spec, live, cm, rad)
        return True

    def apply_motion(self, spec: Dict[str, Any], live: Any, cm, rad) -> None:
        motion = getattr(live, 'jointMotion', None)
        if motion is None:
            return
        if 'slide' in spec:
            motion.slideValue = cm(spec['slide'])
        elif 'value' in spec:
            motion.slideValue = cm(spec['value'])

    def sync(self, spec: Dict[str, Any], live: Any, ctx: JointSyncContext) -> bool:
        motion = ctx.get(live, 'jointMotion')
        if motion is None:
            return False
        lkey = 'slide_limits' if 'slide_limits' in spec else 'limits'
        vkey = 'slide' if 'slide' in spec else 'value'
        changed = False
        changed |= ctx.sync_limit(spec, lkey, ctx.get(motion, 'slideLimits'), 'mm')
        changed |= ctx.sync_val(spec, vkey, ctx.get(motion, 'slideValue'), 'mm')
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
        entry['axis'] = ctx.dir_to_axis(motion, 'slideDirection', 'customSlideDirectionEntity', 'x')
        lim = ctx.read_limits(ctx.get(motion, 'slideLimits'), 'mm')
        if lim:
            entry['limits'] = lim
        v = ctx.get(motion, 'slideValue')
        if v is not None and abs(float(v) * ctx.cm_scale) > ctx.tol_mm:
            entry['value'] = ctx.fmt_mm(float(v) * ctx.cm_scale)
        return entry
