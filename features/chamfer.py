"""Chamfer timeline feature."""
from .base import BaseFeature, JS_LEN
from . import _helpers as h


def _is_len(v):
    return not isinstance(v, bool) and isinstance(v, (str, int, float)) and (not isinstance(v, str) or bool(v.strip()))


class ChamferFeature(BaseFeature):
    op = 'chamfer'
    name = 'Chamfer'
    order = 50
    fusion_kind = 'Chamfer'
    schema = {
        'distance': JS_LEN,
        'distance2': JS_LEN,
        'angle': JS_LEN,
        'flip': {'type': 'boolean'},
        'edges': h.JS_EDGES,
        'target': {'type': 'string'},
    }
    prompt = (
        'Chamfer:\n'
        '   {"op": "chamfer", "distance": length, "distance2": length (optional, two-distance asymmetric chamfer), '
        '"angle": angle (optional, distance-and-angle chamfer; mutually exclusive with distance2), '
        '"flip": false (optional, swaps adjacent faces for two-distance or distance-and-angle), '
        '"edges": "vertical"|"top"|"bottom"|"circular"|"all"|edge_object}\n'
        '   edge_object picks edges made by an earlier step: {"feature": step_id, "faces": "all"|"side"|"start"|"end" (optional), '
        '"exclude": step_id or [ids] (optional, drops edges touching those steps\' faces), "on": sketch_id (optional, only edges in that sketch\'s plane), '
        '"type": "circle"|"line" (optional), "at": "top"|"bottom" (optional, highest/lowest Z), "direction": "x"|"y"|"z" (optional, line edge axis)}.\n'
        '   Prefer it over the broad words when only some edges should change, e.g. {"feature": "screw_cut", "type": "circle", "exclude": "pocket_cut"}.'
    )

    def validate(self, step, where, ctx):
        dist = step.get('distance')
        if dist is None:
            dist = step.get('distance1')
        if dist is None:
            dist = step.get('radius')
        if dist is None or (isinstance(dist, str) and not dist.strip()):
            for pname in ctx.params:
                if any(w in pname.lower() for w in ('chamfer', 'bevel')):
                    dist = pname
                    step['distance'] = pname
                    break
        if dist is None or (isinstance(dist, str) and not dist.strip()):
            raise ValueError(f'{where}: missing distance')
        if not _is_len(dist):
            raise ValueError(f'{where}: distance must be a length')
        has_d2 = 'distance2' in step and step['distance2'] is not None
        has_ang = 'angle' in step and step['angle'] is not None
        if has_d2 and has_ang:
            raise ValueError(f'{where}: cannot specify both distance2 and angle')
        if has_d2 and not _is_len(step['distance2']):
            raise ValueError(f'{where}: distance2 must be a length')
        if has_ang and not _is_len(step['angle']):
            raise ValueError(f'{where}: angle must be an angle')
        if 'flip' in step and not isinstance(step['flip'], bool):
            raise ValueError(f'{where}: flip must be true or false')
        h.check_edges(step.get('edges', 'all'), where, ctx.features, ctx.sketches)
        if 'id' in step:
            ctx.features.add(step['id'])

    def execute(self, step, ctx):
        import adsk.core

        body = h.get_body(ctx.root, step.get('target'), ctx.features)
        edges = h.select_edges(body, step.get('edges', 'all'), ctx.features, ctx.sketches)
        if not edges:
            raise ValueError(f"no edges matched selector {step.get('edges')!r}")
        col = adsk.core.ObjectCollection.create()
        for e in edges:
            col.add(e)
        dist = step.get('distance')
        if dist is None:
            dist = step.get('distance1')
        if dist is None:
            dist = step.get('radius')
        dist2 = step.get('distance2')
        angle = step.get('angle')
        is_flipped = bool(step.get('flip', False))
        d1_val = adsk.core.ValueInput.createByString(ctx.ex(dist))
        chamfers = ctx.root.features.chamferFeatures
        if hasattr(chamfers, 'createInput2'):
            inp = chamfers.createInput2()
            if dist2 is not None:
                d2_val = adsk.core.ValueInput.createByString(ctx.ex(dist2))
                inp.chamferEdgeSets.addTwoDistancesChamferEdgeSet(col, d1_val, d2_val, is_flipped, True)
            elif angle is not None:
                ang_val = adsk.core.ValueInput.createByString(ctx.angle_ex(angle))
                inp.chamferEdgeSets.addDistanceAndAngleChamferEdgeSet(col, d1_val, ang_val, is_flipped, True)
            else:
                inp.chamferEdgeSets.addEqualDistanceChamferEdgeSet(col, d1_val, True)
        else:
            inp = chamfers.createInput(col, True)
            if dist2 is not None:
                d2_val = adsk.core.ValueInput.createByString(ctx.ex(dist2))
                inp.setToTwoDistances(d2_val if is_flipped else d1_val, d1_val if is_flipped else d2_val)
            elif angle is not None:
                ang_val = adsk.core.ValueInput.createByString(ctx.angle_ex(angle))
                inp.setToDistanceAndAngle(d1_val, ang_val)
            else:
                inp.setToEqualDistance(d1_val)
        feat = chamfers.add(inp)
        ctx.add_feature(step, feat)

    def update_step(self, old_step, new_step, entity, ctx):
        scalar_keys = ('distance', 'distance1', 'radius', 'distance2', 'angle')
        if ({k: v for k, v in old_step.items() if k not in scalar_keys}
                != {k: v for k, v in new_step.items() if k not in scalar_keys}):
            return False
        old_mode = 'two' if old_step.get('distance2') is not None else ('ang' if old_step.get('angle') is not None else 'eq')
        new_mode = 'two' if new_step.get('distance2') is not None else ('ang' if new_step.get('angle') is not None else 'eq')
        if old_mode != new_mode:
            return False
        d1 = new_step.get('distance') if new_step.get('distance') is not None else (
            new_step.get('distance1') if new_step.get('distance1') is not None else new_step.get('radius')
        )
        edge_sets = ctx.items(ctx.get(entity, 'edgeSets'))
        es0 = edge_sets[0] if edge_sets else None
        if new_mode == 'two':
            if es0 is None:
                return False
            return (ctx.set_param(es0, (('distanceOne',),), ctx.ex(d1))
                    and ctx.set_param(es0, (('distanceTwo',),), ctx.ex(new_step['distance2'])))
        if new_mode == 'ang':
            if es0 is None:
                return False
            return (ctx.set_param(es0, (('distance',),), ctx.ex(d1))
                    and ctx.set_param(es0, (('angle',),), ctx.angle_ex(new_step['angle'])))
        if es0 is not None and ctx.set_param(es0, (('distance',),), ctx.ex(d1)):
            return True
        return ctx.set_param(entity, (('distance',),), ctx.ex(d1), unit='mm')

    def sync_step(self, step, entity, ctx):
        changed = False
        edge_sets = ctx.items(ctx.get(entity, 'edgeSets'))
        es0 = edge_sets[0] if edge_sets else None
        d1_expr = ctx.get(ctx.get(es0, 'distanceOne'), 'expression') if es0 is not None else None
        d2_expr = ctx.get(ctx.get(es0, 'distanceTwo'), 'expression') if es0 is not None else None
        ang_expr = ctx.get(ctx.get(es0, 'angle'), 'expression') if es0 is not None else None
        eq_expr = ctx.get(ctx.get(es0, 'distance'), 'expression') if es0 is not None else None
        is_flipped = ctx.get(es0, 'isFlipped') if es0 is not None else None
        key = 'distance' if 'distance' in step or 'radius' not in step else 'radius'
        if d1_expr and d2_expr:
            u1, u2 = ctx.unmap(d1_expr), ctx.unmap(d2_expr)
            if not ctx.same_expr(step.get(key), u1, 'mm'):
                step[key] = ctx.clean_expr(u1, 'mm')
                changed = True
            if not ctx.same_expr(step.get('distance2'), u2, 'mm'):
                step['distance2'] = ctx.clean_expr(u2, 'mm')
                changed = True
            if 'angle' in step:
                step.pop('angle', None)
                changed = True
            if isinstance(is_flipped, bool) and is_flipped != bool(step.get('flip', False)):
                if is_flipped:
                    step['flip'] = True
                else:
                    step.pop('flip', None)
                changed = True
        elif eq_expr and ang_expr:
            u1, ua = ctx.unmap(eq_expr), ctx.unmap(ang_expr)
            if not ctx.same_expr(step.get(key), u1, 'mm'):
                step[key] = ctx.clean_expr(u1, 'mm')
                changed = True
            if not ctx.same_expr(step.get('angle'), ua, 'deg'):
                step['angle'] = ctx.clean_expr(ua, 'deg')
                changed = True
            if 'distance2' in step:
                step.pop('distance2', None)
                changed = True
            if isinstance(is_flipped, bool) and is_flipped != bool(step.get('flip', False)):
                if is_flipped:
                    step['flip'] = True
                else:
                    step.pop('flip', None)
                changed = True
        else:
            expr = eq_expr or ctx.first_param_expr(
                entity, (('distance',),), unit='mm',
            ) or ctx.first_param_expr(entity, ())
            if expr:
                u_expr = ctx.unmap(expr)
                if not ctx.same_expr(step.get(key), u_expr, 'mm'):
                    step[key] = ctx.clean_expr(u_expr, 'mm')
                    changed = True
            if es0 is not None and not d2_expr and not ang_expr:
                for k_old in ('distance2', 'angle', 'flip'):
                    if k_old in step:
                        step.pop(k_old, None)
                        changed = True
        return changed

    def extract_step(self, entity, ctx):
        edge_sets = ctx.items(ctx.get(entity, 'edgeSets'))
        es0 = edge_sets[0] if edge_sets else None
        d1_expr = ctx.get(ctx.get(es0, 'distanceOne'), 'expression') if es0 is not None else None
        d2_expr = ctx.get(ctx.get(es0, 'distanceTwo'), 'expression') if es0 is not None else None
        ang_expr = ctx.get(ctx.get(es0, 'angle'), 'expression') if es0 is not None else None
        eq_expr = ctx.get(ctx.get(es0, 'distance'), 'expression') if es0 is not None else None
        is_flipped = ctx.get(es0, 'isFlipped') if es0 is not None else None
        step_ch = {'op': self.op}
        if d1_expr and d2_expr:
            step_ch['distance'] = ctx.clean_expr(ctx.unmap(d1_expr), 'mm')
            step_ch['distance2'] = ctx.clean_expr(ctx.unmap(d2_expr), 'mm')
            if is_flipped:
                step_ch['flip'] = True
        elif eq_expr and ang_expr:
            step_ch['distance'] = ctx.clean_expr(ctx.unmap(eq_expr), 'mm')
            step_ch['angle'] = ctx.clean_expr(ctx.unmap(ang_expr), 'deg')
            if is_flipped:
                step_ch['flip'] = True
        else:
            expr = eq_expr or ctx.first_param_expr(
                entity, (('distance',),), unit='mm',
            ) or ctx.first_param_expr(entity, ())
            if not expr:
                return []
            step_ch['distance'] = ctx.clean_expr(ctx.unmap(expr), 'mm')
        step_ch['edges'] = ctx.infer_edge_selector(entity)
        fid = ctx.slug_id(ctx.get(entity, 'name') or 'chamfer', 'chamfer', False)
        ctx.register_id(entity, fid, False)
        return [step_ch]
