"""Mirror timeline feature."""
from .base import BaseFeature, JS_LEN, JS_PLANE, PLANES
from . import _helpers as h


class MirrorFeature(BaseFeature):
    op = 'mirror'
    name = 'Mirror'
    order = 100
    fusion_kind = 'Mirror'
    schema = {
        'feature': {'type': 'string'},
        'plane': JS_PLANE,
        'offset': JS_LEN,
        'combine': {'type': 'boolean'},
        'target': {'type': 'string'},
    }
    prompt = (
        'Mirror:\n'
        '   {"op": "mirror", "feature": feature_id (optional), "target": body_or_feature_id (optional), '
        '"plane": "xy"|"xz"|"yz"|"top"|"bottom", "offset": length (optional), '
        '"combine": true|false (optional, default true)}'
    )
    rules = (
        '- For symmetric designs, model ONE half and use `mirror` across "xz" or "yz" '
        'with `combine: true` to complete the full symmetric body!'
    )

    def validate(self, step, where, ctx):
        if 'feature' in step and 'target' in step:
            raise ValueError(f'{where}: specify either feature or target, not both')
        if 'feature' in step and step['feature'] not in ctx.features:
            raise ValueError(f'{where}: feature {step["feature"]!r} not found in previous features')
        plane = step.get('plane', 'xz')
        if isinstance(plane, str) and plane not in PLANES and plane not in h.FACE_SELECTORS:
            raise ValueError(f'{where}: plane must be one of {PLANES} or a face selector')
        if 'offset' in step:
            if not (isinstance(plane, str) and plane in PLANES):
                raise ValueError(f'{where}: offset requires a base plane {PLANES}')
            if isinstance(step['offset'], bool):
                raise ValueError(f'{where}: offset must be a length')
        if 'id' in step:
            ctx.features.add(step['id'])

    def execute(self, step, ctx):
        import adsk.core

        mirrors = ctx.root.features.mirrorFeatures
        input_entities = adsk.core.ObjectCollection.create()
        is_body = False
        if 'feature' in step:
            f = ctx.features.get(step['feature'])
            if not f:
                raise ValueError(f"feature {step['feature']!r} not found for mirror")
            input_entities.add(f)
        else:
            body = h.get_body(ctx.root, step.get('target') or step.get('target_body'), ctx.features)
            input_entities.add(body)
            is_body = True

        plane_spec = step.get('plane', 'xz')
        if isinstance(plane_spec, str) and plane_spec.lower() in ctx.base_planes:
            mirror_plane = ctx.base_planes[plane_spec.lower()]
            off = step.get('offset')
            if off not in (None, 0, '0', '0 mm'):
                pi = ctx.root.constructionPlanes.createInput()
                pi.setByOffset(mirror_plane, adsk.core.ValueInput.createByString(h.len_ex(ctx.ex, off)))
                mirror_plane = ctx.root.constructionPlanes.add(pi)
                h.try_call(setattr, mirror_plane, 'isLightBulbOn', False)
        else:
            ref_body = h.get_body(ctx.root, None, ctx.features)
            matched_faces = h.select_faces(ref_body, plane_spec)
            if not matched_faces:
                raise ValueError(f"no plane or face matched for mirror plane {plane_spec!r}")
            mirror_plane = matched_faces[0]

        inp = mirrors.createInput(input_entities, mirror_plane)
        if is_body:
            inp.isCombine = bool(step.get('combine', True))
        feat = mirrors.add(inp)
        ctx.add_feature(step, feat)

    def sync_step(self, step, entity, ctx):
        comb = ctx.get(entity, 'isCombine')
        if isinstance(comb, bool) and comb != step.get('combine', True):
            step['combine'] = comb
            return True
        return False

    def extract_step(self, entity, ctx):
        plane = 'xz'
        mp = ctx.get(entity, 'mirrorPlane')
        mp_name = str(ctx.get(mp, 'name') or '').strip().lower()
        if mp_name in ('xy', 'xz', 'yz'):
            plane = mp_name
        step_m = {'op': self.op, 'plane': plane}
        in_ents = ctx.items(ctx.get(entity, 'inputEntities'))
        if in_ents:
            ref = ctx.lookup_feature_id(in_ents[0])
            if ref:
                step_m['feature'] = ref
        comb = ctx.get(entity, 'isCombine')
        if isinstance(comb, bool):
            step_m['combine'] = comb
        fid = ctx.slug_id(ctx.get(entity, 'name') or 'mirror', 'mirror', False)
        ctx.register_id(entity, fid, False)
        return [step_m]
