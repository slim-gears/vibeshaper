"""Project geometry sketch entity (projects faces, edges, earlier sketch curves, body silhouette, or cut edges)."""
from .. import _helpers as h
from .base import BaseEntity

_SOURCE_KEYS = ('faces', 'edges', 'sketch', 'body', 'cut_edges')


class ProjectEntity(BaseEntity):
    type = 'project'
    name = 'Project'
    order = 90
    required = ()
    schema = {
        'faces': h.JS_FACES,
        'edges': h.JS_EDGES,
        'sketch': {'type': 'string'},
        'entity': {'type': 'string'},
        'body': {'type': ['string', 'boolean']},
        'cut_edges': {'type': ['string', 'boolean']},
        'target': {'type': 'string'},
        'construction': {'type': 'boolean'},
        'linked': {'type': 'boolean'},
    }
    prompt = (
        '- {"type": "project", "id": optional_name, "faces": face_selector | "edges": edge_selector | '
        '"sketch": earlier_sketch_id (with optional "entity": entity_id) | "body": true|body_or_feature_id | '
        '"cut_edges": true|body_or_feature_id, "target": body_or_feature_id (optional), '
        '"construction": true|false (optional, default false), "linked": true|false (optional, default true)}'
    )

    def point_dims(self, entity):
        return set()

    def required_live_sketches(self, entity):
        return {entity['sketch']} if entity.get('sketch') and entity.get('entity') else set()

    def validate_with_ctx(self, entity, where, ent_ids, val_ctx=None):
        present = [k for k in _SOURCE_KEYS if k in entity]
        if len(present) != 1:
            raise ValueError(f'{where}: project requires exactly one of {_SOURCE_KEYS} (got {present})')
        src = present[0]
        feats = getattr(val_ctx, 'features', set()) if val_ctx is not None else set()
        sks = getattr(val_ctx, 'sketches', set()) if val_ctx is not None else set()
        sk_ents = getattr(val_ctx, 'sketch_entities', {}) if val_ctx is not None else {}

        if 'entity' in entity and src != 'sketch':
            raise ValueError(f'{where}: project.entity is only valid with project.sketch')
        if 'construction' in entity and not isinstance(entity['construction'], bool):
            raise ValueError(f'{where}: project.construction must be true or false')
        if 'linked' in entity and not isinstance(entity['linked'], bool):
            raise ValueError(f'{where}: project.linked must be true or false')

        if src == 'faces':
            h.check_faces(entity['faces'], f'{where}.faces', feats, allow_none=False)
        elif src == 'edges':
            h.check_edges(entity['edges'], f'{where}.edges', feats, sks)
        elif src == 'sketch':
            sid = entity['sketch']
            if not isinstance(sid, str) or (val_ctx is not None and sid not in sks):
                raise ValueError(f'{where}: project.sketch refers to unknown sketch {sid!r}')
            if 'entity' in entity:
                eid = entity['entity']
                if not isinstance(eid, str) or (val_ctx is not None and eid not in sk_ents.get(sid, set())):
                    raise ValueError(f'{where}: project.entity {eid!r} not found in sketch {sid!r}')
        elif src in ('body', 'cut_edges'):
            v = entity[src]
            if not (v is True or (isinstance(v, str) and v.strip())):
                raise ValueError(f'{where}: project.{src} must be true or a body/feature id')

    def draw(self, sk, entity, ctx):
        bctx = ctx.build_ctx
        if bctx is None:
            raise ValueError('project entity requires timeline build context')

        linked = bool(entity.get('linked', True))
        projected = []

        if 'cut_edges' in entity:
            tgt = None if entity['cut_edges'] is True else entity['cut_edges']
            body = h.get_body(bctx.root, tgt, bctx.features)
            projected = h.as_list(sk.projectCutEdges(body))
        else:
            sources = []
            if 'faces' in entity:
                sel = entity['faces']
                need_body = not (isinstance(sel, dict) and 'feature' in sel)
                body = h.get_body(bctx.root, entity.get('target'), bctx.features) if (need_body or entity.get('target')) else None
                sources = h.select_faces(body, sel, bctx.features)
            elif 'edges' in entity:
                sel = entity['edges']
                need_body = not (isinstance(sel, dict) and 'feature' in sel)
                body = h.get_body(bctx.root, entity.get('target'), bctx.features) if (need_body or entity.get('target')) else None
                sources = h.select_edges(body, sel, bctx.features, bctx.sketches)
            elif 'sketch' in entity:
                sid = entity['sketch']
                src_sk = bctx.sketches.get(sid)
                if src_sk is None:
                    raise ValueError(f'project: unknown sketch {sid!r}')
                if 'entity' in entity:
                    sources = h._entity_curves((bctx.sketch_entities or {}).get(sid), entity['entity'])
                else:
                    crvs = getattr(src_sk, 'sketchCurves', None)
                    sources = h.as_list(crvs) if crvs is not None else []
            elif 'body' in entity:
                tgt = None if entity['body'] is True else entity['body']
                sources = [h.get_body(bctx.root, tgt, bctx.features)]

            if not sources:
                raise ValueError(f'project: no source entities matched {entity!r}')

            if hasattr(sk, 'project2'):
                projected = h.as_list(sk.project2(list(sources), linked))
            else:
                import adsk.core
                col = adsk.core.ObjectCollection.create()
                for s in sources:
                    col.add(s)
                projected = h.as_list(sk.project(col))

        if entity.get('construction'):
            for c in projected:
                h.try_call(setattr, c, 'isConstruction', True)

        if len(projected) == 1:
            ctx.register(entity, projected[0])
        elif projected:
            ctx.register(entity, projected, index_curves=True)
