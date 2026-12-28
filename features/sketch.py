"""Sketch timeline feature."""
import sys

from .base import BaseFeature, JS_LEN, SKETCH_PLANES
from . import _helpers as h
from . import entities

CONSTRAINT_TYPES = (
    'perpendicular', 'parallel', 'concentric', 'tangent', 'equal', 'coincident', 'midpoint', 'symmetry'
)


class SketchFeature(BaseFeature):
    op = 'sketch'
    name = 'Sketch'
    order = 10
    target_key = None
    fusion_kind = 'Sketch'
    is_sketch = True
    prompt = (
        'Sketch:\n'
        '   {"op": "sketch", "id": unique_name, "plane": "xy"|"xz"|"yz"|"3d"|"top"|"bottom"|face_object, '
        '"offset": length (optional, 2D planes/faces only), "target": body_or_feature_id (optional, for face planes), '
        '"entities": [entity, ...], "constraints": [{"type": "perpendicular"|"parallel"|"concentric"|"tangent"|"equal"|"coincident", '
        '"entities": [id1, id2]}, {"type": "midpoint", "point": pt_id, "entity": line_id}, '
        '{"type": "symmetry", "entities": [id1, id2], "symmetry_line": line_id}, ...] (optional)}\n'
        '   (With `"plane": "3d"`, open/closed 3D curves use world coordinates `[x, y, z]` for 3D sweep paths or loft guide rails.\n'
        '    With a planar face selector in `"plane"` e.g. `"top"` or `{"feature": "base", "faces": "end"}`, the sketch sits directly on that face.)'
    )

    def __init__(self):
        entities.on_change(self._on_entity_change)

    @staticmethod
    def _on_entity_change():
        pkg = sys.modules.get(__package__)
        if pkg is not None:
            pkg.notify_change()

    def get_schema(self):
        return {
            'plane': {'anyOf': [
                {'enum': list(SKETCH_PLANES) + [s for s in h.FACE_SELECTORS if s not in ('none', 'all')]},
                h.JS_FACES['anyOf'][1],
            ]},
            'offset': JS_LEN,
            'target': {'type': 'string'},
            'entities': entities.schema(),
            'constraints': {
                'type': 'array',
                'items': {
                    'type': 'object',
                    'properties': {
                        'type': {'enum': list(CONSTRAINT_TYPES)},
                        'entities': {'type': 'array', 'items': {'type': 'string'}},
                        'point': {'type': 'string'},
                        'entity': {'type': 'string'},
                        'symmetry_line': {'type': 'string'},
                    },
                    'required': ['type'],
                },
            },
        }

    def extra_prompt(self):
        ent_prompt = entities.prompt()
        if not ent_prompt:
            return ''
        return (
            'SKETCH ENTITIES (entities can have optional "id": "name" to be referenced by constraints)\n'
            + ent_prompt
        )

    def validate(self, step, where, ctx):
        h.need(step, where, 'id', 'plane', 'entities')
        plane_spec = step['plane']
        is_3d = plane_spec == '3d'
        if not is_3d:
            h.check_plane_or_face(plane_spec, where, ctx.features, field='plane')
        if is_3d and step.get('offset') not in (None, 0, '0', '0 mm'):
            raise ValueError(f'{where}: 3d sketches do not take an offset')
        if is_3d and 'target' in step:
            raise ValueError(f'{where}: 3d sketches do not take a target')
        if step['id'] in ctx.sketches:
            raise ValueError(f'{where}: duplicate sketch id {step["id"]!r}')
        if not isinstance(step['entities'], list) or not step['entities']:
            raise ValueError(f'{where}: entities must be a non-empty list')
        ent_ids = set()
        for j, e in enumerate(step['entities']):
            entities.validate_entity(e, f'{where}.entities[{j}]', ent_ids, dim=3 if is_3d else 2, val_ctx=ctx)

        if 'constraints' in step:
            if not isinstance(step['constraints'], list):
                raise ValueError(f'{where}: constraints must be a list')
            for c_idx, c in enumerate(step['constraints']):
                cw = f'{where}.constraints[{c_idx}]'
                h.need(c, cw, 'type')
                ctype = c['type']
                if ctype not in CONSTRAINT_TYPES:
                    raise ValueError(f'{cw}: unknown constraint type {ctype!r}')
                targets = c.get('entities') or []
                if not isinstance(targets, list):
                    raise ValueError(f'{cw}: entities must be a list')
                for t_name in targets:
                    base_id = t_name.split('.')[0]
                    if base_id not in ent_ids:
                        raise ValueError(f'{cw}: target entity {t_name!r} not found in sketch entities')
        ctx.sketches.add(step['id'])
        ctx.sketch_entities[step['id']] = set(ent_ids)

    def execute(self, step, ctx):
        import adsk.core

        P = adsk.core.Point3D.create
        plane_spec = step['plane']
        is_3d = plane_spec == '3d'
        if is_3d:
            plane = ctx.base_planes['xy']
            axis_plane = None
        elif isinstance(plane_spec, str) and plane_spec.lower() in ctx.base_planes:
            axis_plane = plane_spec.lower()
            plane = ctx.base_planes[axis_plane]
        else:
            face = h.resolve_plane_or_face(
                plane_spec, ctx, target=step.get('target'), planar_only=True, field='plane',
            )
            plane = face
            axis_plane = h.axis_plane_from_normal(h.face_normal(face))
        off = step.get('offset')
        if not is_3d and off not in (None, 0, '0', '0 mm'):
            plane = h.offset_plane(ctx.root, plane, ctx.ex(off))
        sk = ctx.root.sketches.add(plane)
        sk.name = str(step['id'])
        if hasattr(sk, 'is3D') and is_3d:
            try:
                sk.is3D = True
            except Exception:
                pass
        if is_3d:
            def pt(x, y, z=0, sk=sk):
                return sk.modelToSketchSpace(P(x, y, z))
        elif axis_plane is not None:
            to_world = ctx.world[axis_plane]

            def pt(a, b, sk=sk, to_world=to_world):
                p = sk.modelToSketchSpace(P(*to_world(a, b)))
                p.z = 0
                return p
        else:
            def pt(a, b):
                return P(a, b, 0)

        ent_map = {}
        for e in step['entities']:
            entities.draw(sk, e, ctx.ex, ctx.cm, pt, ent_map, build_ctx=ctx)

        # Process explicit sketch constraints
        for c in step.get('constraints', []):
            ctype = c.get('type')
            ents = c.get('entities', [])
            try:
                if ctype == 'perpendicular' and len(ents) >= 2:
                    sk.geometricConstraints.addPerpendicular(ent_map[ents[0]], ent_map[ents[1]])
                elif ctype == 'parallel' and len(ents) >= 2:
                    sk.geometricConstraints.addParallel(ent_map[ents[0]], ent_map[ents[1]])
                elif ctype == 'concentric' and len(ents) >= 2:
                    sk.geometricConstraints.addConcentric(ent_map[ents[0]], ent_map[ents[1]])
                elif ctype == 'tangent' and len(ents) >= 2:
                    sk.geometricConstraints.addTangent(ent_map[ents[0]], ent_map[ents[1]])
                elif ctype == 'equal' and len(ents) >= 2:
                    sk.geometricConstraints.addEqual(ent_map[ents[0]], ent_map[ents[1]])
                elif ctype == 'coincident':
                    e1 = ent_map.get(c.get('entity1') or (ents[0] if ents else None))
                    e2 = ent_map.get(c.get('entity2') or (ents[1] if len(ents) > 1 else None))
                    if e1 and e2:
                        sk.geometricConstraints.addCoincident(e1, e2)
                elif ctype == 'midpoint':
                    pt_ent = ent_map.get(c.get('point') or (ents[0] if ents else None))
                    crv_ent = ent_map.get(c.get('entity') or (ents[1] if len(ents) > 1 else None))
                    if pt_ent and crv_ent:
                        sk.geometricConstraints.addMidPoint(pt_ent, crv_ent)
                elif ctype == 'symmetry' and len(ents) >= 2:
                    sym_line = ent_map.get(c.get('symmetry_line'))
                    if sym_line:
                        sk.geometricConstraints.addSymmetry(ent_map[ents[0]], ent_map[ents[1]], sym_line)
            except Exception:
                pass

        # Never fix geometry: fixed curves ignore later parameter changes.
        h.hide(sk)
        ctx.sketches[step['id']] = sk
        if hasattr(ctx, 'sketch_entities') and isinstance(ctx.sketch_entities, dict):
            ctx.sketch_entities[step['id']] = ent_map
        if hasattr(ctx, 'sketch_pt_fns') and isinstance(ctx.sketch_pt_fns, dict):
            ctx.sketch_pt_fns[step['id']] = pt

    def rebuild_refs(self, step):
        return step.get('entities') if step.get('plane') == '3d' else None

    def required_live_sketches(self, step):
        out = set()
        for e in (step.get('entities') or ()):
            if isinstance(e, dict):
                out.update(entities.required_live_sketches(e))
        return out

    def sync_step(self, step, entity, ctx):
        return ctx.sync_sketch(step, entity)

    def extract_step(self, entity, ctx):
        sk_step = ctx.extract_sketch(entity)
        return [sk_step] if sk_step is not None else []
