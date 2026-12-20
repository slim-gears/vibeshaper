"""Ball As-Built Joint plugin (3 rotational DOFs: pitch, yaw, roll)."""
import math
from typing import Any, Callable, Dict, Optional

from .base import AXES, JS_AXIS, JS_LEN, JS_LIMIT, BaseJoint, JointContext, JointSyncContext, pairwise_parts


class BallJoint(BaseJoint):
    type = 'ball'
    name = 'Ball'
    order = 80
    fusion_motion_kind = 'BallJointMotion'
    uses_axis = False
    expr_keys = ('origin', 'pitch_limits', 'yaw_limits', 'roll_limits', 'pitch', 'yaw', 'roll')
    limit_keys = ('pitch_limits', 'yaw_limits', 'roll_limits')
    value_keys = ('pitch', 'yaw', 'roll')
    prompt = '"ball": 3-axis spherical gimbal at "origin" (optional "pitch_axis" default "z", "yaw_axis" default "x"); optional "pitch_limits", "yaw_limits", "roll_limits", "pitch", "yaw", "roll".'
    schema = {
        'part1': {'type': 'string'}, 'part2': {'type': 'string'},
        'origin': {'type': 'array', 'items': JS_LEN, 'minItems': 3, 'maxItems': 3},
        'pitch_axis': JS_AXIS, 'yaw_axis': JS_AXIS,
        'pitch_limits': JS_LIMIT, 'yaw_limits': JS_LIMIT, 'roll_limits': JS_LIMIT,
        'pitch': JS_LEN, 'yaw': JS_LEN, 'roll': JS_LEN,
    }

    def validate(self, spec: Dict[str, Any], ref_tree: Dict[str, Any], where: str,
                 check_ref: Callable, check_limit: Callable) -> None:
        super().validate(spec, ref_tree, where, check_ref, check_limit)
        for ak in ('pitch_axis', 'yaw_axis'):
            if ak in spec and str(spec[ak]).lower() not in AXES:
                raise ValueError(f'{where}: {ak} must be one of {AXES}')
        pa = str(spec.get('pitch_axis', 'z')).lower()
        ya = str(spec.get('yaw_axis', 'x')).lower()
        if pa == ya:
            raise ValueError(f'{where}: ball pitch_axis ({pa!r}) and yaw_axis ({ya!r}) must be different')

    def execute(self, spec: Dict[str, Any], ctx: JointContext) -> None:
        p1, p2 = pairwise_parts(spec)
        occ1, occ2 = ctx.resolve_occ(p1), ctx.resolve_occ(p2)
        geom = ctx.get_origin_geom(spec.get('origin', [0, 0, 0]))
        inp = ctx.parent_comp.asBuiltJoints.createInput(occ1, occ2, geom)
        JD = ctx.joint_directions
        pa = str(spec.get('pitch_axis', 'z')).lower()
        ya = str(spec.get('yaw_axis', 'x')).lower()
        if pa == 'z' and ya == 'x':
            inp.setAsBallJointMotion(JD.ZAxisJointDirection, JD.XAxisJointDirection)
        else:
            p_dir, p_ent = ((JD.ZAxisJointDirection, None) if pa == 'z'
                            else (JD.CustomJointDirection, ctx.axis_ent[pa]))
            y_dir, y_ent = ((JD.XAxisJointDirection, None) if ya == 'x'
                            else (JD.CustomJointDirection, ctx.axis_ent[ya]))
            inp.setAsBallJointMotion(p_dir, y_dir, p_ent, y_ent)
        joint = ctx.parent_comp.asBuiltJoints.add(inp)
        ctx.set_name(joint, spec)
        self.apply_limits_and_motion(spec, joint, ctx.cm, ctx.rad, ctx.apply_limits)

    def apply_limits_and_motion(self, spec: Dict[str, Any], live: Any, cm, rad, apply_limits) -> bool:
        motion = getattr(live, 'jointMotion', None)
        if motion is None:
            return False
        apply_limits(motion.pitchLimits, spec.get('pitch_limits'), rad)
        apply_limits(motion.yawLimits, spec.get('yaw_limits'), rad)
        apply_limits(motion.rollLimits, spec.get('roll_limits'), rad)
        self.apply_motion(spec, live, cm, rad)
        return True

    def apply_motion(self, spec: Dict[str, Any], live: Any, cm, rad) -> None:
        motion = getattr(live, 'jointMotion', None)
        if motion is None:
            return
        if 'pitch' in spec:
            motion.pitchValue = rad(spec['pitch'])
        if 'yaw' in spec:
            motion.yawValue = rad(spec['yaw'])
        if 'roll' in spec:
            motion.rollValue = rad(spec['roll'])

    def sync(self, spec: Dict[str, Any], live: Any, ctx: JointSyncContext) -> bool:
        motion = ctx.get(live, 'jointMotion')
        if motion is None:
            return False
        changed = False
        changed |= ctx.sync_limit(spec, 'pitch_limits', ctx.get(motion, 'pitchLimits'), 'deg')
        changed |= ctx.sync_limit(spec, 'yaw_limits', ctx.get(motion, 'yawLimits'), 'deg')
        changed |= ctx.sync_limit(spec, 'roll_limits', ctx.get(motion, 'rollLimits'), 'deg')
        changed |= ctx.sync_val(spec, 'pitch', ctx.get(motion, 'pitchValue'), 'deg')
        changed |= ctx.sync_val(spec, 'yaw', ctx.get(motion, 'yawValue'), 'deg')
        changed |= ctx.sync_val(spec, 'roll', ctx.get(motion, 'rollValue'), 'deg')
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
        pa = ctx.dir_to_axis(motion, 'pitchDirection', 'customPitchDirectionEntity', 'z')
        ya = ctx.dir_to_axis(motion, 'yawDirection', 'customYawDirectionEntity', 'x' if pa != 'x' else 'y')
        if ya == pa:
            ya = 'x' if pa != 'x' else 'y'
        if pa != 'z':
            entry['pitch_axis'] = pa
        if ya != 'x':
            entry['yaw_axis'] = ya
        for lk, prop in (('pitch_limits', 'pitchLimits'), ('yaw_limits', 'yawLimits'), ('roll_limits', 'rollLimits')):
            lim = ctx.read_limits(ctx.get(motion, prop), 'deg')
            if lim:
                entry[lk] = lim
        for vk, prop in (('pitch', 'pitchValue'), ('yaw', 'yawValue'), ('roll', 'rollValue')):
            v = ctx.get(motion, prop)
            if v is not None and abs(math.degrees(float(v))) > ctx.tol_mm:
                entry[vk] = ctx.fmt_deg(v)
        return entry
