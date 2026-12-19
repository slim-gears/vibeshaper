"""Appearance / physical material timeline feature for individual bodies."""
from .base import BaseFeature
from . import _helpers as h

try:
    from .. import materials as _mat
except ImportError:
    import materials as _mat


class AppearanceFeature(BaseFeature):
    op = 'appearance'
    name = 'Appearance / Material'
    order = 140
    target_key = 'target'
    schema = {
        'target': {'type': 'string'},
        'material': {'type': 'string'},
        'color': _mat.JS_COLOR,
        'roughness': {'type': 'number'},
    }
    prompt = (
        'Appearance / Material (set physical material and/or color on a body; prefer top-level or component "material"/"color" when styling a whole part):\n'
        '   {"op": "appearance", "target": body_or_feature_id (optional, default last body), '
        '"material": "Brass"|"Aluminum 6061"|"Stainless Steel"|"PETG"|"PLA" (optional), '
        '"color": "#ff6600"|"orange"|"matte black"|[r,g,b] (optional), "roughness": 0.0..1.0 (optional)}'
    )
    rules = (
        '- Set `"material"` (e.g. `"Brass"`, `"Aluminum 6061"`, `"Steel"`, `"PETG"`, `"PLA"`) and/or `"color"` '
        '(e.g. `"#ff6600"`, `"matte black"`, `"clear"`, `[255, 102, 0]`) directly on the top-level design or on each '
        'entry in `"components"` (and `"color"` on `"instances"` for per-copy colors). Use the `appearance` step only '
        'when individual bodies inside the same component need different materials or colors.'
    )

    def label(self, step):
        what = step.get('material') or step.get('color') or step.get('target') or ''
        return f'appearance {what}'.strip() if what else 'appearance'

    def validate(self, step, where, ctx):
        has_mat = 'material' in step
        has_col = 'color' in step
        if not has_mat and not has_col:
            raise ValueError(f'{where}: specify at least one of material or color')
        if has_mat and (not isinstance(step['material'], str) or not step['material'].strip()):
            raise ValueError(f'{where}: material must be a non-empty string')
        if has_col:
            _mat.check_color(step['color'], where)
        if 'roughness' in step:
            r = step['roughness']
            if isinstance(r, bool) or not isinstance(r, (int, float)) or not (0.0 <= r <= 1.0):
                raise ValueError(f'{where}: roughness must be a number between 0 and 1')
        if 'id' in step:
            ctx.features.add(step['id'])

    def execute(self, step, ctx):
        body = h.get_body(ctx.root, step.get('target'), ctx.features)
        design = ctx.design or getattr(ctx.root, 'parentDesign', None)
        _mat.apply_finish(
            design,
            bodies=[body],
            material=step.get('material'),
            color=step.get('color'),
            roughness=step.get('roughness'),
        )
        if not any(body == b for b in ctx.styled_bodies):
            ctx.styled_bodies.append(body)
