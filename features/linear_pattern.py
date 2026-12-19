"""Linear (rectangular) pattern timeline feature."""
import re

from .base import AXES, BaseFeature, JS_AXIS, JS_LEN
from . import _helpers as h


class LinearPatternFeature(BaseFeature):
    op = 'linear_pattern'
    name = 'Linear pattern'
    order = 80
    fusion_kind = 'RectangularPattern'
    schema = {
        'feature': {'type': 'string'},
        'direction': JS_AXIS,
        'distance': JS_LEN,
        'quantity': JS_LEN,
        'direction2': JS_AXIS,
        'distance2': JS_LEN,
        'quantity2': JS_LEN,
    }
    prompt = (
        'Linear Pattern:\n'
        '   {"op": "linear_pattern", "feature": feature_id (optional), "direction": "x"|"y"|"z", '
        '"distance": spacing, "quantity": count,\n'
        '    "direction2": another axis, "distance2": spacing, "quantity2": count (optional, all three for a grid)}'
    )

    def validate(self, step, where, ctx):
        dist = step.get('distance') or step.get('spacing')
        if not dist:
            raise ValueError(f'{where}: missing distance')
        qty = step.get('quantity') or step.get('count') or step.get('num')
        if not qty:
            for pname in ctx.params:
                if any(w in pname.lower() for w in ('qty', 'count', 'num')):
                    qty = pname
                    step['quantity'] = pname
                    break
        if not qty:
            raise ValueError(f'{where}: missing quantity')
        if step.get('direction', 'x').lower() not in AXES:
            raise ValueError(f'{where}: direction must be one of {AXES}')
        if 'direction2' in step:
            h.need(step, where, 'quantity2', 'distance2')
            if str(step['direction2']).lower() not in AXES or step['direction2'] == step.get('direction', 'x'):
                raise ValueError(f'{where}: direction2 must be another one of {AXES}')
        if 'feature' in step and step['feature'] not in ctx.features:
            raise ValueError(f'{where}: feature {step["feature"]!r} not found in previous features')
        if 'id' in step:
            ctx.features.add(step['id'])

    def execute(self, step, ctx):
        import adsk.core
        import adsk.fusion

        target_feat = ctx.features.get(step['feature']) if 'feature' in step else ctx.last_feature
        if not target_feat:
            raise ValueError('no target feature found for linear_pattern')
        input_entities = adsk.core.ObjectCollection.create()
        input_entities.add(target_feat)
        rect_patterns = ctx.root.features.rectangularPatternFeatures
        axis = ctx.axes_map[step.get('direction', 'x').lower()]
        qty_clean = re.sub(r'\s*(mm|cm|in|deg)\b', '', str(step['quantity']).strip()).strip()
        qty_val = adsk.core.ValueInput.createByString(qty_clean)
        dist_val = adsk.core.ValueInput.createByString(ctx.ex(step['distance']))
        inp = rect_patterns.createInput(
            input_entities, axis, qty_val, dist_val,
            adsk.fusion.PatternDistanceType.SpacingPatternDistanceType,
        )
        if 'direction2' in step:
            qty2 = re.sub(r'\s*(mm|cm|in|deg)\b', '', str(step['quantity2']).strip()).strip()
            inp.setDirectionTwo(
                ctx.axes_map[step['direction2'].lower()],
                adsk.core.ValueInput.createByString(qty2),
                adsk.core.ValueInput.createByString(ctx.ex(step['distance2'])),
            )
        feat = rect_patterns.add(inp)
        ctx.add_feature(step, feat, default_id=f'_lin_pat_{ctx.index}')

    def pattern_copies(self, step, fid, ev):
        if step.get('feature') != fid:
            return 1
        n = round(ev(step.get('quantity', 1)))
        if 'quantity2' in step:
            n *= round(ev(step['quantity2']))
        return max(n, 1)

    def update_step(self, old_step, new_step, entity, ctx):
        scalar_keys = ('quantity', 'distance', 'quantity2', 'distance2')
        if ({k: v for k, v in old_step.items() if k not in scalar_keys}
                != {k: v for k, v in new_step.items() if k not in scalar_keys}):
            return False
        if ('direction2' in old_step) != ('direction2' in new_step):
            return False
        qty1 = re.sub(r'\s*(mm|cm|in|deg)\b', '', str(new_step['quantity']).strip()).strip()
        ok = (ctx.set_param(entity, (('quantityOne',), ('quantity',)), qty1, unit='')
              and ctx.set_param(entity, (('distanceOne',), ('distance',)), ctx.ex(new_step['distance']), unit='mm'))
        if 'direction2' in new_step:
            qty2 = re.sub(r'\s*(mm|cm|in|deg)\b', '', str(new_step['quantity2']).strip()).strip()
            ok = ok and (
                ctx.set_param(entity, (('quantityTwo',),), qty2, unit='')
                and ctx.set_param(entity, (('distanceTwo',),), ctx.ex(new_step['distance2']), unit='mm')
            )
        return ok

    def sync_step(self, step, entity, ctx):
        changed = False
        q1 = ctx.first_param_expr(entity, (('quantityOne',), ('quantity',)))
        d1 = ctx.first_param_expr(entity, (('distanceOne',), ('distance',)))
        q2 = ctx.first_param_expr(entity, (('quantityTwo',),))
        d2 = ctx.first_param_expr(entity, (('distanceTwo',),))
        if not q1 and not d1 and ctx.mparams:
            unitless = [p for p in ctx.mparams if str(ctx.get(p, 'unit') or '') == '']
            lengths = [p for p in ctx.mparams if str(ctx.get(p, 'unit') or '') in ('mm', 'cm', 'in', 'm')]
            if unitless:
                q1 = ctx.get(unitless[0], 'expression')
                if len(unitless) > 1:
                    q2 = ctx.get(unitless[1], 'expression')
            if lengths:
                d1 = ctx.get(lengths[0], 'expression')
                if len(lengths) > 1:
                    d2 = ctx.get(lengths[1], 'expression')
        if q1 and not ctx.same_expr(step.get('quantity'), ctx.unmap(q1), ''):
            step['quantity'] = ctx.clean_expr(ctx.unmap(q1), '')
            changed = True
        if d1 and not ctx.same_expr(step.get('distance'), ctx.unmap(d1), 'mm'):
            step['distance'] = ctx.clean_expr(ctx.unmap(d1), 'mm')
            changed = True
        if q2 and 'quantity2' in step and not ctx.same_expr(step.get('quantity2'), ctx.unmap(q2), ''):
            step['quantity2'] = ctx.clean_expr(ctx.unmap(q2), '')
            changed = True
        if d2 and 'distance2' in step and not ctx.same_expr(step.get('distance2'), ctx.unmap(d2), 'mm'):
            step['distance2'] = ctx.clean_expr(ctx.unmap(d2), 'mm')
            changed = True
        return changed

    def extract_step(self, entity, ctx):
        q1 = ctx.first_param_expr(entity, (('quantityOne',), ('quantity',)), unit='') or '2'
        d1 = ctx.first_param_expr(entity, (('distanceOne',), ('distance',)), unit='mm') or '10 mm'
        dir1 = ctx.infer_axis(ctx.get(entity, 'directionOneEntity') or ctx.get(entity, 'direction'), 'x')
        step_lp = {
            'op': self.op,
            'direction': dir1,
            'distance': ctx.clean_expr(ctx.unmap(d1), 'mm'),
            'quantity': ctx.clean_expr(ctx.unmap(q1), ''),
        }
        in_ents = ctx.items(ctx.get(entity, 'inputEntities'))
        if in_ents:
            ref = ctx.lookup_feature_id(in_ents[0])
            if ref:
                step_lp['feature'] = ref
        fid = ctx.slug_id(ctx.get(entity, 'name') or 'lin_pattern', 'lin_pattern', False)
        ctx.register_id(entity, fid, False)
        return [step_lp]
