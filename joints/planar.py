"""Planar As-Built Joint plugin (2D slide + in-plane rotation perpendicular to normal axis)."""
import math
from typing import Any, Callable, Dict, Optional

from .base import AXES, JS_AXIS, JS_LEN, JS_LIMIT, BaseJoint, JointContext, JointSyncContext, pairwise_parts


class PlanarJoint(BaseJoint):
    type = 'planar'
    name = 'Planar'
    order = 70
    fusion_motion_kind = 'PlanarJointMotion'
    expr_keys = (
        'origin', 'rotation_limits', 'slide_limits', 'slide_limits2',
        'primary_slide_limits', 'secondary_slide_limits',
        'rotation', 'slide', 'slide2', 'primary_slide', 'secondary_slide',
    )
    limit_keys = (
        'rotation_limits', 'slide_limits', 'slide_limits2',
        'primary_slide_limits', 'secondary_slide_limits',
    )
    value_keys = ('rotation', 'slide', 'slide2', 'primary_slide', 'secondary_slide')
    prompt = '"planar": 2D slide + rotation perpendicular to normal "axis" (optional "slide_axis"); optional "rotation_limits", "slide_limits", "slide_limits2", "rotation", "slide", "slide2".'
    schema = {
        'part1': {'type': 'string'}, 'part2': {'type': 'string'},
        'origin': {'type': 'array', 'items': JS_LEN, 'minItems': 3, 'maxItems': 3},
        'axis': JS_AXIS, 'slide_axis': JS_AXIS,
        'rotation_limits': JS_LIMIT, 'slide_limits': JS_LIMIT, 'slide_limits2': JS_LIMIT,
        'rotation': JS_LEN, 'slide': JS_LEN, 'slide2': JS_LEN,
    }

    def validate(self, spec: Dict[str, Any], ref_tree: Dict[str, Any], where: str,
                 check_ref: Callable, check_limit: Callable) -> None:
        super().validate(spec, ref_tree, where, check_ref, check_limit)
        if 'slide_axis' in spec:
            if str(spec['slide_axis']).lower() not in AXES:
                raise ValueError(f'{where}: slide_axis must be one of {AXES}')
            ax = str(spec.get('axis', 'z')).lower()
            sax = str(spec['slide_axis']).lower()
            if sax == ax:
                raise ValueError(f'{where}: planar slide_axis ({sax!r}) must be perpendicular to axis ({ax!r})')

    def execute(self, spec: Dict[str, Any], ctx: JointContext) -> None:
        p1, p2 = pairwise_parts(spec)
        occ1, occ2 = ctx.resolve_occ(p1), ctx.resolve_occ(p2)
        geom = ctx.get_origin_geom(spec.get('origin', [0, 0, 0]))
        inp = ctx.parent_comp.asBuiltJoints.createInput(occ1, occ2, geom)
        ax = str(spec.get('axis', 'z')).lower()
        if 'slide_axis' in spec:
            sax = str(spec['slide_axis']).lower()
            inp.setAsPlanarJointMotion(ctx.axis_dir[ax], None, ctx.axis_ent[sax])
        else:
            inp.setAsPlanarJointMotion(ctx.axis_dir[ax])
        joint = ctx.parent_comp.asBuiltJoints.add(inp)
        ctx.set_name(joint, spec)
        self.apply_limits_and_motion(spec, joint, ctx.cm, ctx.rad, ctx.apply_limits)

    def apply_limits_and_motion(self, spec: Dict[str, Any], live: Any, cm, rad, apply_limits) -> bool:
        motion = getattr(live, 'jointMotion', None)
        if motion is None:
            return False
        apply_limits(motion.rotationLimits, spec.get('rotation_limits'), rad)
        apply_limits(motion.primarySlideLimits, spec.get('primary_slide_limits') or spec.get('slide_limits'), cm)
        apply_limits(motion.secondarySlideLimits, spec.get('secondary_slide_limits') or spec.get('slide_limits2'), cm)
        self.apply_motion(spec, live, cm, rad)
        return True

    def apply_motion(self, spec: Dict[str, Any], live: Any, cm, rad) -> None:
        motion = getattr(live, 'jointMotion', None)
        if motion is None:
            return
        if 'rotation' in spec:
            motion.rotationValue = rad(spec['rotation'])
        if 'primary_slide' in spec:
            motion.primarySlideValue = cm(spec['primary_slide'])
        elif 'slide' in spec:
            motion.primarySlideValue = cm(spec['slide'])
        if 'secondary_slide' in spec:
            motion.secondarySlideValue = cm(spec['secondary_slide'])
        elif 'slide2' in spec:
            motion.secondarySlideValue = cm(spec['slide2'])

    def sync(self, spec: Dict[str, Any], live: Any, ctx: JointSyncContext) -> bool:
        motion = ctx.get(live, 'jointMotion')
        if motion is None:
            return False
        p_lkey = 'primary_slide_limits' if 'primary_slide_limits' in spec else 'slide_limits'
        s_lkey = 'secondary_slide_limits' if 'secondary_slide_limits' in spec else 'slide_limits2'
        p_vkey = 'primary_slide' if 'primary_slide' in spec else 'slide'
        s_vkey = 'secondary_slide' if 'secondary_slide' in spec else 'slide2'
        changed = False
        changed |= ctx.sync_limit(spec, 'rotation_limits', ctx.get(motion, 'rotationLimits'), 'deg')
        changed |= ctx.sync_limit(spec, p_lkey, ctx.get(motion, 'primarySlideLimits'), 'mm')
        changed |= ctx.sync_limit(spec, s_lkey, ctx.get(motion, 'secondarySlideLimits'), 'mm')
        changed |= ctx.sync_val(spec, 'rotation', ctx.get(motion, 'rotationValue'), 'deg')
        changed |= ctx.sync_val(spec, p_vkey, ctx.get(motion, 'primarySlideValue'), 'mm')
        changed |= ctx.sync_val(spec, s_vkey, ctx.get(motion, 'secondarySlideValue'), 'mm')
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
        entry['axis'] = ctx.dir_to_axis(motion, 'normalDirection', 'customNormalDirectionEntity', 'z')
        rlim = ctx.read_limits(ctx.get(motion, 'rotationLimits'), 'deg')
        if rlim:
            entry['rotation_limits'] = rlim
        slim1 = ctx.read_limits(ctx.get(motion, 'primarySlideLimits'), 'mm')
        if slim1:
            entry['slide_limits'] = slim1
        slim2 = ctx.read_limits(ctx.get(motion, 'secondarySlideLimits'), 'mm')
        if slim2:
            entry['slide_limits2'] = slim2
        rv = ctx.get(motion, 'rotationValue')
        if rv is not None and abs(math.degrees(float(rv))) > ctx.tol_mm:
            entry['rotation'] = ctx.fmt_deg(rv)
        sv1 = ctx.get(motion, 'primarySlideValue')
        if sv1 is not None and abs(float(sv1) * ctx.cm_scale) > ctx.tol_mm:
            entry['slide'] = ctx.fmt_mm(float(sv1) * ctx.cm_scale)
        sv2 = ctx.get(motion, 'secondarySlideValue')
        if sv2 is not None and abs(float(sv2) * ctx.cm_scale) > ctx.tol_mm:
            entry['slide2'] = ctx.fmt_mm(float(sv2) * ctx.cm_scale)
        return entry
