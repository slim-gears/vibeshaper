"""Shell timeline feature."""
from .base import BaseFeature, JS_LEN
from . import _helpers as h


class ShellFeature(BaseFeature):
    op = 'shell'
    name = 'Shell'
    order = 60
    fusion_kind = 'Shell'
    schema = {
        'thickness': JS_LEN,
        'remove_faces': {'enum': ['top', 'bottom', 'none']},
        'target': {'type': 'string'},
    }
    prompt = (
        'Shell (ONLY uses thickness and remove_faces! NEVER put radius or edges here!):\n'
        '   {"op": "shell", "thickness": length, "remove_faces": "top"|"bottom"|"none"}'
    )
    rules = (
        '- For hollow boxes or open containers, prefer `shell` with `remove_faces: "top"` over manual pocket cuts!\n'
        '- When making an open box with rounded corners: FIRST `extrude`, NEXT `fillet` the vertical corners, '
        'THEN `shell` the top face (or shell first, then fillet). They are two distinct steps!'
    )

    def validate(self, step, where, ctx):
        h.need(step, where, 'thickness')
        faces = step.get('remove_faces', 'top')
        if isinstance(faces, str) and faces not in h.FACE_SELECTORS:
            raise ValueError(f'{where}: remove_faces selector must be one of {h.FACE_SELECTORS} or an object')
        if 'id' in step:
            ctx.features.add(step['id'])

    def execute(self, step, ctx):
        import adsk.core

        body = h.get_body(ctx.root, step.get('target'), ctx.features)
        faces = h.select_faces(body, step.get('remove_faces', 'top'))
        col = adsk.core.ObjectCollection.create()
        for f in faces:
            col.add(f)
        if col.count == 0:
            col.add(body)
        shells = ctx.root.features.shellFeatures
        inp = shells.createInput(col, False)
        inp.insideThickness = adsk.core.ValueInput.createByString(ctx.ex(step['thickness']))
        feat = shells.add(inp)
        ctx.add_feature(step, feat)

    def update_step(self, old_step, new_step, entity, ctx):
        if ({k: v for k, v in old_step.items() if k != 'thickness'}
                != {k: v for k, v in new_step.items() if k != 'thickness'}):
            return False
        return ctx.set_param(entity, (('insideThickness',), ('thickness',)), ctx.ex(new_step['thickness']), unit='mm')

    def sync_step(self, step, entity, ctx):
        expr = ctx.first_param_expr(
            entity, (('insideThickness',), ('thickness',)), unit='mm',
        ) or ctx.first_param_expr(entity, ())
        if expr:
            u_expr = ctx.unmap(expr)
            if not ctx.same_expr(step.get('thickness'), u_expr, 'mm'):
                step['thickness'] = ctx.clean_expr(u_expr, 'mm')
                return True
        return False

    def extract_step(self, entity, ctx):
        expr = ctx.first_param_expr(
            entity, (('insideThickness',), ('thickness',)), unit='mm',
        ) or ctx.first_param_expr(entity, ())
        if not expr:
            return []
        fid = ctx.slug_id(ctx.get(entity, 'name') or 'shell', 'shell', False)
        ctx.register_id(entity, fid, False)
        ents = ctx.items(ctx.get(entity, 'inputEntities'))
        if any(ctx.kind_name(e) == 'BRepBody' for e in ents):
            rem = 'none'
        else:
            rem = ctx.infer_face_normal_selector(ents, 'top')
        return [{
            'op': self.op,
            'thickness': ctx.clean_expr(ctx.unmap(expr), 'mm'),
            'remove_faces': rem,
        }]
