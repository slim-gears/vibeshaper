"""Offset face (Press/Pull) timeline feature."""
from .base import BaseFeature, JS_LEN
from . import _helpers as h


class OffsetFaceFeature(BaseFeature):
    op = 'offset_face'
    name = 'Offset face'
    order = 65
    target_key = None
    fusion_kind = 'OffsetFaces'
    schema = {
        'faces': h.JS_FACES,
        'distance': JS_LEN,
        'target': {'type': 'string'},
    }
    prompt = (
        'Offset Face (Press/Pull faces outward with positive distance or inward with negative distance for clearances):\n'
        '   {"op": "offset_face", "faces": "top"|"bottom"|"all"|face_object, "distance": length, "target": body_or_feature_id (optional)}\n'
        '   face_object: {"feature": step_id (optional), "faces": "all"|"side"|"start"|"end" (optional), '
        '"exclude": step_id or [ids] (optional), "surface": "plane"|"cylinder"|"cone"|"sphere"|"torus"|"nurbs"|"non_planar"|"flanks" (optional), '
        '"normal": "+x"|"-x"|"+y"|"-y"|"+z"|"-z" (optional), "at": "top"|"bottom" (optional)}'
    )
    rules = (
        '- To add 3D-printing clearance to arbitrary faces (or mating walls/grooves), use `offset_face` with a negative `distance` '
        '(e.g. `"-0.15 mm"` pushes faces inward into the solid). For threads, prefer the `"clearance"` parameter directly on `thread`.'
    )

    def label(self, step):
        faces = step.get('faces')
        what = step.get('id') or (faces.get('feature') if isinstance(faces, dict) else faces) or ''
        return f'offset_face {what}'.strip() if what else 'offset_face'

    def validate(self, step, where, ctx):
        h.need(step, where, 'faces')
        dist = step.get('distance') if 'distance' in step else step.get('offset')
        if dist is None or isinstance(dist, bool):
            raise ValueError(f'{where}: missing distance')
        h.check_faces(step['faces'], where, ctx.features, allow_none=False)
        if 'id' in step:
            ctx.features.add(step['id'])

    def execute(self, step, ctx):
        import adsk.core

        sel = step['faces']
        need_body = not (isinstance(sel, dict) and 'feature' in sel)
        body = h.get_body(ctx.root, step.get('target'), ctx.features) if (need_body or step.get('target')) else None
        faces = h.select_faces(body, sel, ctx.features)
        if not faces:
            raise ValueError(f'no faces matched selector {sel!r}')
        dist = step.get('distance') if 'distance' in step else step.get('offset')
        offset_feats = ctx.root.features.offsetFacesFeatures
        inp = offset_feats.createInput(list(faces), adsk.core.ValueInput.createByString(ctx.ex(dist)))
        feat = offset_feats.add(inp)
        ctx.add_feature(step, feat)

    def update_step(self, old_step, new_step, entity, ctx):
        if ({k: v for k, v in old_step.items() if k not in ('distance', 'offset')}
                != {k: v for k, v in new_step.items() if k not in ('distance', 'offset')}):
            return False
        dist = new_step.get('distance') if 'distance' in new_step else new_step.get('offset')
        if dist is None:
            return False
        return ctx.set_param(entity, (('distance',),), ctx.ex(dist), unit='mm')

    def sync_step(self, step, entity, ctx):
        expr = ctx.first_param_expr(entity, (('distance',),), unit='mm') or ctx.first_param_expr(entity, ())
        if expr:
            u_expr = ctx.unmap(expr)
            key = 'distance' if 'distance' in step or 'offset' not in step else 'offset'
            if not ctx.same_expr(step.get(key), u_expr, 'mm'):
                step[key] = ctx.clean_expr(u_expr, 'mm')
                return True
        return False

    def extract_step(self, entity, ctx):
        expr = ctx.first_param_expr(entity, (('distance',),), unit='mm') or ctx.first_param_expr(entity, ())
        if not expr:
            return []
        fid = ctx.slug_id(ctx.get(entity, 'name') or 'offset_face', 'offset_face', False)
        ctx.register_id(entity, fid, False)
        faces_sel = ctx.infer_face_normal_selector(ctx.items(ctx.get(entity, 'faces')), 'all')
        return [{
            'op': self.op,
            'faces': faces_sel,
            'distance': ctx.clean_expr(ctx.unmap(expr), 'mm'),
        }]
