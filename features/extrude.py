"""Extrude timeline feature."""
import re

from .base import BaseFeature, JS_LEN, JS_MODE, MODES
from . import _helpers as h

EXTRUDE_DIRECTIONS = ('positive', 'negative', 'both')

JS_EXTRUDE_TO = {'anyOf': [
    {'enum': ['all']},
    h.JS_PLANE_OR_FACE,
]}


def _resolve_to_direction(sk, to_ent, explicit_dir, dirs):
    """Choose PositiveExtentDirection or NegativeExtentDirection for a To-Entity extrude."""
    if explicit_dir:
        return dirs.NegativeExtentDirection if str(explicit_dir).lower() == 'negative' else dirs.PositiveExtentDirection
    try:
        xd, yd, orig = sk.xDirection, sk.yDirection, sk.origin
        nx = xd.y * yd.z - xd.z * yd.y
        ny = xd.z * yd.x - xd.x * yd.z
        nz = xd.x * yd.y - xd.y * yd.x
        pt = getattr(to_ent, 'pointOnFace', None) or getattr(getattr(to_ent, 'geometry', None), 'origin', None)
        if pt is not None:
            dot = (pt.x - orig.x) * nx + (pt.y - orig.y) * ny + (pt.z - orig.z) * nz
            if dot < -1e-5:
                return dirs.NegativeExtentDirection
    except Exception:
        pass
    return dirs.PositiveExtentDirection


def _kind_name(obj):
    if obj is None:
        return ''
    ot = getattr(obj, 'objectType', None)
    if isinstance(ot, str) and ot:
        return ot.split('::')[-1]
    return type(obj).__name__


class ExtrudeFeature(BaseFeature):
    op = 'extrude'
    name = 'Extrude'
    order = 20
    target_key = 'sketch'
    fusion_kind = 'Extrude'
    schema = {
        'sketch': {'type': 'string'},
        'profiles': h.JS_PROFILES,
        'distance': JS_LEN,
        'to': JS_EXTRUDE_TO,
        'to_offset': JS_LEN,
        'offset': JS_LEN,
        'direction': {'enum': list(EXTRUDE_DIRECTIONS)},
        'symmetric': {'type': 'boolean'},
        'from': h.JS_PLANE_OR_FACE,
        'from_offset': JS_LEN,
        'target': {'type': 'string'},
        'mode': JS_MODE,
    }
    prompt = (
        'Extrude:\n'
        '   {"op": "extrude", "id": optional_name, "sketch": sketch_id, "profiles": "all"|"largest"|"smallest"|entity_id|[id1,...]|{"within": id, "exclude": [...]}|{"at": [x,y]} (optional, default "all"), '
        '"distance": length, "symmetric": true|false (optional, total length centered on sketch), '
        '"mode": "new_body"|"join"|"cut"|"intersect"}\n'
        '   Through-all or up-to-object extents (use "to" instead of "distance"):\n'
        '   {"op": "extrude", "sketch": sketch_id, "to": "all", "direction": "positive"|"negative"|"both" (optional), "mode": "cut"}\n'
        '   {"op": "extrude", "sketch": sketch_id, "to": "xy"|"xz"|"yz"|"top"|"bottom"|face_object, '
        '"to_offset": length (optional), "direction": "positive"|"negative" (optional), "target": body_or_feature_id (optional), "mode": ...}\n'
        '   Optional start offset/face on any extrude: "from": "xy"|"xz"|"yz"|"top"|"bottom"|face_object, "from_offset": length'
    )
    rules = (
        '- Multiple features on the same plane can share ONE master `sketch`: give each closed sketch entity an `"id"`, '
        'then select specific closed regions per `extrude`/`revolve`/`sweep` via `"profiles"` '
        '(e.g. `"profiles": "outer"`, `["h1", "h2"]`, `{"within": "outer", "exclude": ["h1"]}`, or `{"at": [x, y]}`). '
        'Combine shared master sketches with `"from"`/`"from_offset"` and `"to"`/`"to_offset"` instead of creating a new offset plane & sketch for every feature! '
        'Omitting `"profiles"` extrudes `"all"` closed regions of the sketch.\n'
        '- Prefer `"to": "all"` for through-holes/through-cuts and `"to": face_object` (with optional `"to_offset"`) '
        'when extruding up to an existing face or plane, so cuts never leave stray thin walls.'
    )

    def validate(self, step, where, ctx):
        h.need(step, where, 'sketch')
        if step['sketch'] not in ctx.sketches:
            raise ValueError(f'{where}: unknown sketch {step["sketch"]!r} (must be defined earlier)')
        if 'profiles' in step:
            h.check_profiles(step['profiles'], where, ctx.sketch_entities.get(step['sketch'], set()))
        if step.get('mode', 'new_body') not in MODES:
            raise ValueError(f'{where}: mode must be one of {MODES}')
        has_dist = 'distance' in step
        has_to = 'to' in step
        if has_dist == has_to:
            raise ValueError(f'{where}: specify either "distance" or "to" (not both)')
        if 'symmetric' in step:
            if not isinstance(step['symmetric'], bool):
                raise ValueError(f'{where}: symmetric must be true or false')
            if has_to:
                raise ValueError(f'{where}: symmetric cannot be combined with "to" (use direction: "both" with to: "all")')
        if 'to_offset' in step and 'offset' in step:
            raise ValueError(f'{where}: use either "to_offset" or "offset", not both')
        to_off = step.get('to_offset') if 'to_offset' in step else step.get('offset')
        if to_off is not None:
            if isinstance(to_off, bool):
                raise ValueError(f'{where}: to_offset must be a length')
            if not has_to or step['to'] == 'all':
                raise ValueError(f'{where}: to_offset requires "to" with a plane or face selector')
        if 'direction' in step:
            d = str(step['direction']).lower()
            if d not in EXTRUDE_DIRECTIONS:
                raise ValueError(f'{where}: direction must be one of {EXTRUDE_DIRECTIONS}')
            if has_dist:
                raise ValueError(f'{where}: direction is only used with "to" (use a negative distance instead)')
            if d == 'both' and step['to'] != 'all':
                raise ValueError(f'{where}: direction "both" is only valid with to: "all"')
        if has_to and step['to'] != 'all':
            h.check_plane_or_face(step['to'], where, ctx.features, field='to')
        if 'from' in step:
            h.check_plane_or_face(step['from'], where, ctx.features, field='from')
        if 'from_offset' in step and isinstance(step['from_offset'], bool):
            raise ValueError(f'{where}: from_offset must be a length')
        ctx.features.add(step.get('id', step['sketch']))  # execute() names an id-less extrude after its sketch

    def execute(self, step, ctx):
        import adsk.core
        import adsk.fusion

        sk = ctx.sketches[step['sketch']]
        profs = h.select_profiles(sk, step.get('profiles', 'all'), step['sketch'], ctx)
        feats = ctx.root.features.extrudeFeatures
        mode = step.get('mode', 'new_body')
        inp = h.own_bodies(feats.createInput(profs, ctx.ops[mode]), ctx.root, mode)

        # Optional start condition (from object / offset plane)
        if 'from' in step:
            from_ent = h.resolve_plane_or_face(
                step['from'], ctx, target=step.get('target'), planar_only=False, field='from',
            )
            f_off_val = step.get('from_offset', 0)
            f_off_expr = ctx.ex(f_off_val) if f_off_val not in (None, 0, '0', '0 mm') else '0 mm'
            inp.startExtent = adsk.fusion.FromEntityStartDefinition.create(
                from_ent, adsk.core.ValueInput.createByString(f_off_expr),
            )
        elif step.get('from_offset') not in (None, 0, '0', '0 mm'):
            inp.startExtent = adsk.fusion.OffsetStartDefinition.create(
                adsk.core.ValueInput.createByString(ctx.ex(step['from_offset'])),
            )

        # Main extent
        if 'to' in step:
            dirs = adsk.fusion.ExtentDirections
            if step['to'] == 'all':
                d = str(step.get('direction', 'positive')).lower()
                if d == 'both':
                    inp.setTwoSidesExtent(
                        adsk.fusion.ThroughAllExtentDefinition.create(),
                        adsk.fusion.ThroughAllExtentDefinition.create(),
                    )
                else:
                    ext_dir = dirs.NegativeExtentDirection if d == 'negative' else dirs.PositiveExtentDirection
                    inp.setOneSideExtent(adsk.fusion.ThroughAllExtentDefinition.create(), ext_dir)
            else:
                to_ent = h.resolve_plane_or_face(
                    step['to'], ctx, target=step.get('target'), planar_only=False, field='to',
                )
                to_off_val = step.get('to_offset') if 'to_offset' in step else step.get('offset')
                if to_off_val not in (None, 0, '0', '0 mm'):
                    to_ext = adsk.fusion.ToEntityExtentDefinition.create(
                        to_ent, False, adsk.core.ValueInput.createByString(ctx.ex(to_off_val)),
                    )
                else:
                    to_ext = adsk.fusion.ToEntityExtentDefinition.create(to_ent, False)
                ext_dir = _resolve_to_direction(sk, to_ent, step.get('direction'), dirs)
                inp.setOneSideExtent(to_ext, ext_dir)
        elif step.get('symmetric'):
            inp.setSymmetricExtent(adsk.core.ValueInput.createByString(ctx.ex(step['distance'])), True)
        else:
            inp.setDistanceExtent(False, adsk.core.ValueInput.createByString(ctx.ex(step['distance'])))

        feat = feats.add(inp)
        h.hide(sk)
        ctx.add_feature(step, feat, default_id=step['sketch'])

    def default_step_id(self, step):
        return step.get('id') or step.get('sketch')

    def required_live_sketches(self, step):
        return (step['sketch'],) if step.get('profiles') not in (None, 'all', 'largest', 'smallest') else ()

    def update_step(self, old_step, new_step, entity, ctx):
        scalar_keys = ('distance', 'to_offset', 'offset', 'from_offset')
        if ({k: v for k, v in old_step.items() if k not in scalar_keys}
                != {k: v for k, v in new_step.items() if k not in scalar_keys}):
            return False
        if ('distance' in old_step) != ('distance' in new_step):
            return False
        ok = True
        if 'distance' in new_step and old_step.get('distance') != new_step.get('distance'):
            old_cm, new_cm = ctx.cm(old_step['distance']), ctx.cm(new_step['distance'])
            if new_step.get('symmetric'):
                if new_cm <= 0:
                    return False
                ok = ok and ctx.set_param(
                    entity,
                    (('symmetricExtent', 'distance'), ('extentOne', 'distance'), ('extentDefinition', 'distance'), ('distance',)),
                    ctx.ex(new_step['distance']),
                    role='AlongDistance', unit='mm',
                )
            else:
                if (old_cm < 0) != (new_cm < 0) or new_cm == 0:
                    return False
                ok = ok and ctx.set_param(
                    entity,
                    (('extentOne', 'distance'), ('extentDefinition', 'distance'), ('distance',)),
                    ctx.ex(new_step['distance']),
                    role='AlongDistance', unit='mm',
                )
        old_to_off = old_step.get('to_offset') if 'to_offset' in old_step else old_step.get('offset')
        new_to_off = new_step.get('to_offset') if 'to_offset' in new_step else new_step.get('offset')
        if old_to_off != new_to_off:
            if old_to_off is None or new_to_off is None:
                return False
            ok = ok and ctx.set_param(
                entity,
                (('extentOne', 'offset'), ('extentDefinition', 'offset')),
                ctx.ex(new_to_off),
                unit='mm',
            )
        if old_step.get('from_offset') != new_step.get('from_offset'):
            if 'from' not in new_step and (old_step.get('from_offset') in (None, 0, '0', '0 mm')
                                           or new_step.get('from_offset') in (None, 0, '0', '0 mm')):
                return False
            f_val = new_step.get('from_offset', 0)
            f_expr = ctx.ex(f_val) if f_val not in (None, 0, '0', '0 mm') else '0 mm'
            ok = ok and ctx.set_param(entity, (('startExtent', 'offset'),), f_expr, unit='mm')
        return ok

    def sync_step(self, step, entity, ctx):
        changed = ctx.sync_mode(step, entity, 'new_body')
        # Sync start offset if present
        start_ext = ctx.get(entity, 'startExtent')
        if 'from_offset' in step and start_ext is not None:
            s_expr = ctx.first_param_expr(entity, (('startExtent', 'offset'),), unit='mm')
            if s_expr:
                u_s = ctx.clean_expr(ctx.unmap(s_expr), 'mm')
                if not ctx.same_expr(step.get('from_offset'), str(u_s), 'mm'):
                    step['from_offset'] = u_s
                    changed = True

        ext1 = ctx.get(entity, 'extentOne')
        ext1_kind = _kind_name(ext1)
        if 'to' in step:
            if step['to'] != 'all' and ('to_offset' in step or 'offset' in step):
                o_key = 'to_offset' if 'to_offset' in step else 'offset'
                o_expr = ctx.first_param_expr(entity, (('extentOne', 'offset'), ('extentDefinition', 'offset')), unit='mm')
                if o_expr:
                    u_o = ctx.clean_expr(ctx.unmap(o_expr), 'mm')
                    if not ctx.same_expr(step.get(o_key), str(u_o), 'mm'):
                        step[o_key] = u_o
                        changed = True
            return changed

        if 'ThroughAll' in ext1_kind or 'ToEntity' in ext1_kind:
            return changed

        expr = ctx.first_param_expr(
            entity,
            (('symmetricExtent', 'distance'), ('extentOne', 'distance'), ('extentDefinition', 'distance'), ('distance',)),
            role='AlongDistance', unit='mm',
        ) or ctx.first_param_expr(entity, ())
        if expr:
            u_expr = ctx.clean_expr(ctx.unmap(expr), 'mm')
            if not step.get('symmetric') and ctx.get(ext1, 'direction') == 1 and not str(u_expr).startswith('-'):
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
        mode = ctx.read_mode(entity, 'new_body')
        fid = ctx.slug_id(ctx.get(entity, 'name') or f'{sid}_ext', 'extrude', False)
        ctx.register_id(entity, fid, False)

        ext1 = ctx.get(entity, 'extentOne')
        ext1_kind = _kind_name(ext1)
        sym_ext = ctx.get(entity, 'symmetricExtent')
        step_d = {'op': self.op, 'id': fid, 'sketch': sid, 'mode': mode}

        if 'ThroughAll' in ext1_kind:
            step_d['to'] = 'all'
            if ctx.get(entity, 'hasTwoExtents'):
                step_d['direction'] = 'both'
            elif ctx.get(ext1, 'isPositiveDirection') is False:
                step_d['direction'] = 'negative'
        elif sym_ext is not None and _kind_name(sym_ext) == 'SymmetricExtentDefinition':
            expr = ctx.first_param_expr(entity, (('symmetricExtent', 'distance'),), role='AlongDistance', unit='mm') or '10 mm'
            step_d['distance'] = ctx.clean_expr(ctx.unmap(expr), 'mm')
            step_d['symmetric'] = True
        else:
            expr = ctx.first_param_expr(
                entity,
                (('extentOne', 'distance'), ('extentDefinition', 'distance'), ('distance',)),
                role='AlongDistance', unit='mm',
            ) or ctx.first_param_expr(entity, ()) or '10 mm'
            dist_expr = ctx.clean_expr(ctx.unmap(expr), 'mm')
            if ctx.get(ext1, 'direction') == 1 and not str(dist_expr).startswith('-'):
                dist_expr = (f'-({dist_expr})'
                             if ' ' in str(dist_expr) and not re.fullmatch(r'\d+(?:\.\d+)?\s*mm', str(dist_expr))
                             else f'-{dist_expr}')
            step_d['distance'] = dist_expr

        start_ext = ctx.get(entity, 'startExtent')
        if start_ext is not None and 'OffsetStart' in _kind_name(start_ext):
            s_expr = ctx.first_param_expr(entity, (('startExtent', 'offset'),), unit='mm')
            if s_expr:
                step_d['from_offset'] = ctx.clean_expr(ctx.unmap(s_expr), 'mm')

        out.append(step_d)
        return out

    def required_live_sketches(self, step):
        return {step['sketch']} if step.get('sketch') and h.profile_needs_live_sketch(step.get('profiles')) else set()
