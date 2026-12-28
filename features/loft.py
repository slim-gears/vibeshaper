"""Loft timeline feature."""
from .base import BaseFeature, JS_MODE, MODES
from . import _helpers as h


def _guide_path(root, sk, name):
    import adsk.core

    curves = sk.sketchCurves
    if curves.count == 0:
        raise ValueError(f"guide sketch {name!r} has no curves")
    try:
        return root.features.createPath(curves.item(0), True)
    except Exception:
        coll = adsk.core.ObjectCollection.create()
        for k in range(curves.count):
            coll.add(curves.item(k))
        return root.features.createPath(coll, False)


class LoftFeature(BaseFeature):
    op = 'loft'
    name = 'Loft'
    order = 125
    target_key = None
    fusion_kind = 'Loft'
    schema = {
        'sketches': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 2},
        'profiles': {'type': 'array', 'items': h.JS_PROFILES},
        'rails': {'type': 'array', 'items': {'type': 'string'}},
        'centerline': {'type': 'string'},
        'closed': {'type': 'boolean'},
        'mode': JS_MODE,
    }
    prompt = (
        'Loft:\n'
        '   {"op": "loft", "sketches": [sketch_id_1, sketch_id_2, ...], "profiles": [sel_1, sel_2, ...] (optional), '
        '"rails": [rail_sketch_id, ...] (optional), "centerline": centerline_sketch_id (optional), "closed": false (optional), '
        '"mode": "new_body"|"join"|"cut"|"intersect"}'
    )
    rules = (
        '- For smooth transitions between different cross-sections (e.g. a round-to-rectangular nozzle, tapered '
        'wing, horn, or ergonomic handle), draw each cross-section in its own offset `sketch` and blend them with `loft`.\n'
        '- Every guide rail in `loft` `"rails"` MUST touch the perimeter of EVERY cross-section in `"sketches"` at the exact '
        'same coordinates (`ASM_GUIDE_NOT_INTERSECT` occurs if a rail misses any intermediate profile); if you want a rail to '
        'curve between start and end profiles without matching an intermediate profile, omit the intermediate profile or use `"centerline"` instead.'
    )

    def label(self, step):
        what = step.get('id') or ' -> '.join(str(x) for x in (step.get('sketches') or ())[:2])
        return f'loft {what}'.strip()

    def validate(self, step, where, ctx):
        h.need(step, where, 'sketches')
        sks = step['sketches']
        if not isinstance(sks, list) or len(sks) < 2:
            raise ValueError(f'{where}: sketches must be a list of at least 2 sketch ids')
        if len(set(sks)) != len(sks):
            raise ValueError(f'{where}: sketches must be distinct sketch ids')
        for sid in sks:
            if not isinstance(sid, str) or sid not in ctx.sketches:
                raise ValueError(f'{where}: unknown section sketch {sid!r}')
        if 'profiles' in step:
            psels = step['profiles']
            if not isinstance(psels, list) or len(psels) != len(sks):
                raise ValueError(f'{where}: profiles must be a list with one selector per sketch ({len(sks)})')
            for j, (sid, psel) in enumerate(zip(sks, psels)):
                h.check_profiles(psel, f'{where}.profiles[{j}]', ctx.sketch_entities.get(sid, set()))
        if 'rails' in step and 'centerline' in step:
            raise ValueError(f'{where}: loft cannot have both rails and centerline')
        if 'rails' in step:
            rails = step['rails']
            if not isinstance(rails, list) or not rails:
                raise ValueError(f'{where}: rails must be a non-empty list of sketch ids')
            for rid in rails:
                if not isinstance(rid, str) or rid not in ctx.sketches:
                    raise ValueError(f'{where}: unknown rail sketch {rid!r}')
        if 'centerline' in step:
            cid = step['centerline']
            if not isinstance(cid, str) or cid not in ctx.sketches:
                raise ValueError(f'{where}: unknown centerline sketch {cid!r}')
        if 'closed' in step and not isinstance(step['closed'], bool):
            raise ValueError(f'{where}: closed must be true or false')
        mode = step.get('mode', 'new_body').lower()
        if mode not in MODES:
            raise ValueError(f'{where}: mode must be one of {MODES}')
        if 'id' in step:
            ctx.features.add(step['id'])

    def execute(self, step, ctx):
        import adsk.core
        import adsk.fusion

        lofts = ctx.root.features.loftFeatures
        mode = step.get('mode', 'new_body').lower()
        op_mode = ctx.ops.get(mode, adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        inp = h.own_bodies(lofts.createInput(op_mode), ctx.root, mode)
        inp.isSolid = True
        if step.get('closed'):
            inp.isClosed = True

        sections = inp.loftSections
        psels = step.get('profiles') or [None] * len(step['sketches'])
        for sid, psel in zip(step['sketches'], psels):
            sk = ctx.sketches[sid]
            sections.add(h.select_profiles(sk, psel if psel is not None else 'all', sid, ctx, single_as_item=True))

        guide_sketches = []
        if 'centerline' in step:
            cid = step['centerline']
            c_sk = ctx.sketches[cid]
            inp.centerLineOrRails.addCenterLine(_guide_path(ctx.root, c_sk, cid))
            guide_sketches.append(c_sk)
        elif 'rails' in step:
            for rid in step['rails']:
                r_sk = ctx.sketches[rid]
                inp.centerLineOrRails.addRail(_guide_path(ctx.root, r_sk, rid))
                guide_sketches.append(r_sk)

        feat = lofts.add(inp)
        for sid in step['sketches']:
            h.hide(ctx.sketches[sid])
        for g_sk in guide_sketches:
            h.hide(g_sk)
        ctx.add_feature(step, feat)

    def sync_step(self, step, entity, ctx):
        return ctx.sync_mode(step, entity, 'new_body')

    def required_live_sketches(self, step):
        psels = step.get('profiles') or ()
        return tuple(
            sid for sid, ps in zip(step.get('sketches') or (), psels)
            if ps not in (None, 'all', 'largest', 'smallest')
        )

    def extract_step(self, entity, ctx):
        out = []
        sec_ids = []
        for sec in ctx.items(ctx.get(entity, 'loftSections')):
            ent = ctx.get(sec, 'entity')
            sk = ctx.get(ent, 'parentSketch')
            if sk is None:
                for p in ctx.items(ent):
                    sk = ctx.get(p, 'parentSketch')
                    if sk is not None:
                        break
            sid = ctx.ensure_sketch_id(sk, out)
            if sid and sid not in sec_ids:
                sec_ids.append(sid)
        if len(sec_ids) < 2:
            return []
        mode = ctx.read_mode(entity, 'new_body')
        fid = ctx.slug_id(ctx.get(entity, 'name') or 'loft', 'loft', False)
        ctx.register_id(entity, fid, False)
        out.append({'op': self.op, 'id': fid, 'sketches': sec_ids, 'mode': mode})
        return out

    def required_live_sketches(self, step):
        profs = step.get('profiles')
        if not isinstance(profs, list):
            return set()
        return {
            sid for sid, sel in zip(step.get('sketches') or (), profs)
            if sid and h.profile_needs_live_sketch(sel)
        }
