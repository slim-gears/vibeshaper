"""Extrude timeline feature."""
import re

from .base import BaseFeature, JS_LEN, JS_MODE, MODES
from . import _helpers as h


class ExtrudeFeature(BaseFeature):
    op = 'extrude'
    name = 'Extrude'
    order = 20
    target_key = 'sketch'
    fusion_kind = 'Extrude'
    schema = {
        'sketch': {'type': 'string'},
        'distance': JS_LEN,
        'mode': JS_MODE,
    }
    prompt = (
        'Extrude:\n'
        '   {"op": "extrude", "id": optional_name, "sketch": sketch_id, "distance": length, '
        '"mode": "new_body"|"join"|"cut"|"intersect"}'
    )
    rules = (
        '- An extrude or revolve uses EVERY closed region of its sketch. '
        'Never draw a shape inside another shape in the same sketch.'
    )

    def validate(self, step, where, ctx):
        h.need(step, where, 'sketch', 'distance')
        if step['sketch'] not in ctx.sketches:
            raise ValueError(f'{where}: unknown sketch {step["sketch"]!r} (must be defined earlier)')
        if step.get('mode', 'new_body') not in MODES:
            raise ValueError(f'{where}: mode must be one of {MODES}')
        ctx.features.add(step.get('id', step['sketch']))  # execute() names an id-less extrude after its sketch

    def execute(self, step, ctx):
        import adsk.core

        sk = ctx.sketches[step['sketch']]
        if sk.profiles.count == 0:
            raise ValueError(f'sketch {step["sketch"]!r} has no closed profiles')
        profs = adsk.core.ObjectCollection.create()
        for k in range(sk.profiles.count):
            profs.add(sk.profiles.item(k))
        feats = ctx.root.features.extrudeFeatures
        mode = step.get('mode', 'new_body')
        inp = h.own_bodies(feats.createInput(profs, ctx.ops[mode]), ctx.root, mode)
        inp.setDistanceExtent(False, adsk.core.ValueInput.createByString(ctx.ex(step['distance'])))
        feat = feats.add(inp)
        ctx.add_feature(step, feat, default_id=step['sketch'])

    def default_step_id(self, step):
        return step.get('id') or step.get('sketch')

    def update_step(self, old_step, new_step, entity, ctx):
        # Only in-place update when strictly `distance` changed (same sketch, mode, and sign).
        if ({k: v for k, v in old_step.items() if k != 'distance'}
                != {k: v for k, v in new_step.items() if k != 'distance'}):
            return False
        old_cm, new_cm = ctx.cm(old_step['distance']), ctx.cm(new_step['distance'])
        if (old_cm < 0) != (new_cm < 0) or new_cm == 0:
            return False
        return ctx.set_param(
            entity,
            (('extentOne', 'distance'), ('extentDefinition', 'distance'), ('distance',)),
            ctx.ex(new_step['distance']),
            role='AlongDistance', unit='mm',
        )

    def sync_step(self, step, entity, ctx):
        changed = ctx.sync_mode(step, entity, 'new_body')
        expr = ctx.first_param_expr(
            entity,
            (('extentOne', 'distance'), ('extentDefinition', 'distance'), ('distance',)),
            role='AlongDistance', unit='mm',
        ) or ctx.first_param_expr(entity, ())
        if expr:
            u_expr = ctx.clean_expr(ctx.unmap(expr), 'mm')
            ext1 = ctx.get(entity, 'extentOne')
            if ctx.get(ext1, 'direction') == 1 and not str(u_expr).startswith('-'):
                u_expr = (f'-({u_expr})'
                          if ' ' in str(u_expr) and not re.fullmatch(r'\d+(?:\.\d+)?\s*mm', str(u_expr))
                          else f'-{u_expr}')
            if not ctx.same_expr(step.get('distance'), str(u_expr), 'mm'):
                step['distance'] = u_expr
                changed = True
        return changed

    def extract_step(self, entity, ctx):
        out = []
        sk = ctx.sketch_from_profiles(entity)
        sid = ctx.ensure_sketch_id(sk, out)
        if not sid:
            return []
        expr = ctx.first_param_expr(
            entity,
            (('extentOne', 'distance'), ('extentDefinition', 'distance'), ('distance',)),
            role='AlongDistance', unit='mm',
        ) or ctx.first_param_expr(entity, ()) or '10 mm'
        dist_expr = ctx.clean_expr(ctx.unmap(expr), 'mm')
        ext1 = ctx.get(entity, 'extentOne')
        if ctx.get(ext1, 'direction') == 1 and not str(dist_expr).startswith('-'):
            dist_expr = (f'-({dist_expr})'
                         if ' ' in str(dist_expr) and not re.fullmatch(r'\d+(?:\.\d+)?\s*mm', str(dist_expr))
                         else f'-{dist_expr}')
        mode = ctx.read_mode(entity, 'new_body')
        fid = ctx.slug_id(ctx.get(entity, 'name') or f'{sid}_ext', 'extrude', False)
        ctx.register_id(entity, fid, False)
        out.append({'op': self.op, 'id': fid, 'sketch': sid, 'distance': dist_expr, 'mode': mode})
        return out
