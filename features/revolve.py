"""Revolve timeline feature."""
from .base import AXES, BaseFeature, JS_AXIS, JS_LEN, JS_MODE, MODES
from . import _helpers as h

JS_REVOLVE_TO = {'anyOf': [
    h.JS_PLANE_OR_FACE,
    {'type': 'array', 'items': h.JS_PLANE_OR_FACE, 'minItems': 2, 'maxItems': 2},
]}


class RevolveFeature(BaseFeature):
    op = 'revolve'
    name = 'Revolve'
    order = 30
    target_key = 'sketch'
    fusion_kind = 'Revolve'
    schema = {
        'sketch': {'type': 'string'},
        'profiles': h.JS_PROFILES,
        'axis': JS_AXIS,
        'angle': JS_LEN,
        'symmetric': {'type': 'boolean'},
        'to': JS_REVOLVE_TO,
        'target': {'type': 'string'},
        'mode': JS_MODE,
    }
    prompt = (
        'Revolve:\n'
        '   {"op": "revolve", "id": optional_name, "sketch": sketch_id, "profiles": profile_selector (optional, default "all"), '
        '"axis": "x"|"y"|"z", "angle": "360 deg" (optional), "symmetric": true|false (optional, total sweep centered on sketch), '
        '"to": plane_or_face_selector or [side1_selector, side2_selector] (optional, replaces angle), '
        '"target": body_or_feature_id (optional), "mode": "new_body"|"join"|"cut"}'
    )

    def validate(self, step, where, ctx):
        h.need(step, where, 'sketch')
        if step['sketch'] not in ctx.sketches:
            raise ValueError(f'{where}: unknown sketch {step["sketch"]!r} (must be defined earlier)')
        if 'profiles' in step:
            h.check_profiles(step['profiles'], where, ctx.sketch_entities.get(step['sketch'], set()))
        if step.get('axis', 'z').lower() not in AXES:
            raise ValueError(f'{where}: axis must be one of {AXES}')
        if step.get('mode', 'new_body') not in MODES:
            raise ValueError(f'{where}: mode must be one of {MODES}')
        if 'symmetric' in step and not isinstance(step['symmetric'], bool):
            raise ValueError(f'{where}: symmetric must be true or false')
        if 'to' in step:
            if 'angle' in step or step.get('symmetric'):
                raise ValueError(f'{where}: "to" cannot be combined with "angle" or "symmetric"')
            to_spec = step['to']
            if isinstance(to_spec, list):
                if len(to_spec) != 2:
                    raise ValueError(f'{where}: "to" list must have exactly 2 plane/face selectors')
                h.check_plane_or_face(to_spec[0], where, ctx.features, field='to[0]')
                h.check_plane_or_face(to_spec[1], where, ctx.features, field='to[1]')
            else:
                h.check_plane_or_face(to_spec, where, ctx.features, field='to')
        ctx.features.add(step.get('id', step['sketch']))

    def execute(self, step, ctx):
        import adsk.core

        sk = ctx.sketches[step['sketch']]
        profs = h.select_profiles(sk, step.get('profiles', 'all'), step['sketch'], ctx)
        revolves = ctx.root.features.revolveFeatures
        axis = ctx.axes_map[step.get('axis', 'z').lower()]
        mode = step.get('mode', 'new_body')
        inp = h.own_bodies(revolves.createInput(profs, axis, ctx.ops[mode]), ctx.root, mode)
        if 'to' in step:
            to_spec = step['to']
            if isinstance(to_spec, list):
                e1 = h.resolve_plane_or_face(to_spec[0], ctx, target=step.get('target'), field='to[0]')
                e2 = h.resolve_plane_or_face(to_spec[1], ctx, target=step.get('target'), field='to[1]')
                inp.setTwoSideToExtent(e1, e2)
            else:
                ent = h.resolve_plane_or_face(to_spec, ctx, target=step.get('target'), field='to')
                inp.setOneSideToExtent(ent)
        else:
            angle_str = str(step.get('angle', '360 deg'))
            if step.get('symmetric'):
                half = f'({ctx.angle_ex(angle_str)}) / 2'
                inp.setAngleExtent(True, adsk.core.ValueInput.createByString(half))
            else:
                inp.setAngleExtent(False, adsk.core.ValueInput.createByString(ctx.angle_ex(angle_str)))
        feat = revolves.add(inp)
        h.hide(sk)
        ctx.add_feature(step, feat, default_id=step['sketch'])

    def default_step_id(self, step):
        return step.get('id') or step.get('sketch')

    def required_live_sketches(self, step):
        return (step['sketch'],) if step.get('profiles') not in (None, 'all', 'largest', 'smallest') else ()

    def update_step(self, old_step, new_step, entity, ctx):
        if 'to' in old_step or 'to' in new_step:
            return False
        if ({k: v for k, v in old_step.items() if k != 'angle'}
                != {k: v for k, v in new_step.items() if k != 'angle'}):
            return False
        angle_expr = ctx.angle_ex(str(new_step.get('angle', '360 deg')))
        if new_step.get('symmetric'):
            angle_expr = f'({angle_expr}) / 2'
        return ctx.set_param(
            entity,
            (('extentDefinition', 'angle'), ('angle',)),
            angle_expr,
            role='angle', unit='deg',
        )

    def sync_step(self, step, entity, ctx):
        changed = ctx.sync_mode(step, entity, 'new_body')
        if 'to' in step:
            return changed
        expr = ctx.first_param_expr(
            entity, (('extentDefinition', 'angle'), ('angle',)),
            role='angle', unit='deg',
        ) or ctx.first_param_expr(entity, ())
        if expr:
            u_expr = ctx.unmap(expr)
            if step.get('symmetric'):
                u_expr = f'({u_expr}) * 2'
            old_angle = step.get('angle', '360 deg')
            if not ctx.same_expr(old_angle, u_expr, 'deg'):
                step['angle'] = ctx.clean_expr(u_expr, 'deg')
                changed = True
        return changed

    def extract_step(self, entity, ctx):
        out = []
        sk = ctx.sketch_from_profiles(entity)
        sid = ctx.ensure_sketch_id(sk, out)
        if not sid:
            return []
        axis = ctx.infer_axis(ctx.get(entity, 'axis'), 'z')
        expr = ctx.first_param_expr(
            entity, (('extentDefinition', 'angle'), ('angle',)),
            role='angle', unit='deg',
        ) or ctx.first_param_expr(entity, ()) or '360 deg'
        mode = ctx.read_mode(entity, 'new_body')
        fid = ctx.slug_id(ctx.get(entity, 'name') or f'{sid}_rev', 'revolve', False)
        ctx.register_id(entity, fid, False)
        step_r = {
            'op': self.op, 'id': fid, 'sketch': sid, 'axis': axis,
            'angle': ctx.clean_expr(ctx.unmap(expr), 'deg'), 'mode': mode,
        }
        ext_def = ctx.get(entity, 'extentDefinition')
        if ctx.get(ext_def, 'isSymmetric') is True:
            step_r['symmetric'] = True
            step_r['angle'] = ctx.clean_expr(f'({ctx.unmap(expr)}) * 2', 'deg')
        out.append(step_r)
        return out

    def required_live_sketches(self, step):
        return {step['sketch']} if step.get('sketch') and h.profile_needs_live_sketch(step.get('profiles')) else set()
