"""Fillet timeline feature."""
from .base import BaseFeature, JS_LEN
from . import _helpers as h


class FilletFeature(BaseFeature):
    op = 'fillet'
    name = 'Fillet'
    order = 40
    fusion_kind = 'Fillet'
    schema = {
        'radius': JS_LEN,
        'edges': h.JS_EDGES,
        'target': {'type': 'string'},
    }
    prompt = (
        'Fillet (ONLY uses radius and edges! NEVER put thickness or remove_faces here!):\n'
        '   {"op": "fillet", "radius": length, "edges": "vertical"|"top"|"bottom"|"circular"|"all"|edge_object}'
    )
    rules = (
        '- For rounded corners or chamfered rims, use `fillet` or `chamfer` with edge selectors '
        '(`"vertical"`, `"top"`, `"circular"`).\n'
        '- Apply `"vertical"` corner fillets AFTER joining perimeter walls/lips (or use `shell` on a filleted block); '
        'never fillet a base plate\'s vertical corners and then join an unfilleted rectangle on top of it.\n'
        '- When filleting `"top"` or `"bottom"` edges of a thin wall of thickness `t`, keep `radius < t / 2` '
        '(e.g. `0.5 mm` on a `2 mm` wall) so the inner and outer edge fillets do not collide.'
    )

    def validate(self, step, where, ctx):
        # Ignore dummy defaults emitted by flat schemas
        if step.get('remove_faces') not in (None, 'none') and step.get('thickness') not in (None, 0, '0', '0 mm'):
            raise ValueError(f'{where}: cannot combine fillet and shell in one step; make shell a separate step')
        rad = step.get('radius') or step.get('distance')
        if not rad:
            for pname in ctx.params:
                if any(w in pname.lower() for w in ('radius', 'fillet', 'corner', 'round')):
                    rad = pname
                    step['radius'] = pname
                    break
        if not rad:
            raise ValueError(f'{where}: missing radius')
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
        fillets = ctx.root.features.filletFeatures
        rad = step.get('radius') or step.get('distance')
        inp = fillets.createInput()
        inp.addConstantRadiusEdgeSet(col, adsk.core.ValueInput.createByString(ctx.ex(rad)), True)
        feat = fillets.add(inp)
        ctx.add_feature(step, feat)

    def update_step(self, old_step, new_step, entity, ctx):
        if ({k: v for k, v in old_step.items() if k not in ('radius', 'distance')}
                != {k: v for k, v in new_step.items() if k not in ('radius', 'distance')}):
            return False
        rad = new_step.get('radius') if 'radius' in new_step else new_step.get('distance')
        if rad is None:
            return False
        edge_sets = ctx.items(ctx.get(entity, 'edgeSets'))
        if edge_sets and ctx.set_param(edge_sets[0], (('radius',),), ctx.ex(rad)):
            return True
        return ctx.set_param(entity, (('radius',),), ctx.ex(rad), unit='mm')

    def sync_step(self, step, entity, ctx):
        edge_sets = ctx.items(ctx.get(entity, 'edgeSets'))
        es0 = edge_sets[0] if edge_sets else None
        expr = (ctx.get(ctx.get(es0, 'radius'), 'expression') if es0 is not None else None) or ctx.first_param_expr(
            entity, (('radius',),), unit='mm',
        ) or ctx.first_param_expr(entity, ())
        if expr:
            u_expr = ctx.unmap(expr)
            key = 'radius' if 'radius' in step or 'distance' not in step else 'distance'
            if not ctx.same_expr(step.get(key), u_expr, 'mm'):
                step[key] = ctx.clean_expr(u_expr, 'mm')
                return True
        return False

    def extract_step(self, entity, ctx):
        edge_sets = ctx.items(ctx.get(entity, 'edgeSets'))
        es0 = edge_sets[0] if edge_sets else None
        expr = (ctx.get(ctx.get(es0, 'radius'), 'expression') if es0 is not None else None) or ctx.first_param_expr(
            entity, (('radius',),), unit='mm',
        ) or ctx.first_param_expr(entity, ())
        if not expr:
            return []
        fid = ctx.slug_id(ctx.get(entity, 'name') or 'fillet', 'fillet', False)
        ctx.register_id(entity, fid, False)
        return [{
            'op': self.op,
            'radius': ctx.clean_expr(ctx.unmap(expr), 'mm'),
            'edges': ctx.infer_edge_selector(entity),
        }]
