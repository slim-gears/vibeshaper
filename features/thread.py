"""Thread timeline feature."""
import re

from .base import BaseFeature, JS_LEN
from . import _helpers as h

# Standard ISO 228-1 / BSPP parallel pipe thread major diameters (mm) for face-size matching.
_BSP_MAJOR_MM = {
    '1/16': 7.723, '1/8': 9.728, '1/4': 13.157, '3/8': 16.662,
    '1/2': 20.955, '5/8': 22.911, '3/4': 26.441, '7/8': 30.201,
    '1': 33.249, '1 1/8': 37.897, '1 1/4': 41.910, '1 3/8': 44.323,
    '1 1/2': 47.803, '1 3/4': 53.746, '2': 59.614, '2 1/4': 65.710,
    '2 1/2': 75.184, '2 3/4': 81.534, '3': 87.884, '3 1/2': 100.330,
    '4': 113.030, '5': 138.430, '6': 163.830,
}

# Common aliases users/LLMs write for Fusion's threadType strings.
_THREAD_TYPE_ALIASES = (
    (('bsp', 'bspp', 'g pipe', 'whitworth pipe', 'iso 228'), ('BSP Pipe Threads', 'ISO Pipe Threads')),
    (('iso pipe', 'din pipe', 'jis pipe'), ('ISO Pipe Threads', 'BSP Pipe Threads', 'DIN Pipe Threads')),
    (('unc', 'unf', 'unef', 'uns', 'unm', 'unified', 'ansi unified'), ('ANSI Unified Screw Threads',)),
    (('trapezoid', 'trapezoidal', 'tr'), ('ISO Metric Trapezoidal Threads',)),
    (('acme',), ('ACME Screw Threads',)),
    (('ansi metric',), ('ANSI Metric M Profile', 'ISO Metric profile')),
    (('iso metric', 'metric'), ('ISO Metric profile', 'ANSI Metric M Profile')),
)


def _norm_key(s):
    return re.sub(r'[\s_\-]+', '', str(s or '').strip().lower())


def _norm_space(s):
    return re.sub(r'\s+', ' ', str(s or '').strip().lower())


def _parse_fraction_str(s):
    """Parse '1/2' or '1 1/4' or '1-1/4' into float inches, or None."""
    s = str(s or '').strip().replace('-', ' ')
    m = re.fullmatch(r'(\d+)\s+(\d+)\s*/\s*(\d+)', s)
    if m and int(m.group(3)):
        return int(m.group(1)) + int(m.group(2)) / int(m.group(3))
    m = re.fullmatch(r'(\d+)\s*/\s*(\d+)', s)
    if m and int(m.group(2)):
        return int(m.group(1)) / int(m.group(2))
    try:
        return float(s)
    except ValueError:
        return None


def _bsp_size_key(desig):
    """Extract canonical BSP nominal size key like '1/2' or '1 1/4' from 'G 1/2', 'G1/2-14', '1/2\" BSP', etc."""
    s = str(desig or '').strip()
    m = re.fullmatch(r'G\s*(\d+(?:\s+\d+\s*/\s*\d+|\s*/\s*\d+)?)(?:\s*-\s*\d+)?(?:\s*BSPP?|\s*[AB])?', s, re.IGNORECASE)
    if not m:
        m = re.fullmatch(r'(\d+(?:\s+\d+\s*/\s*\d+|\s*/\s*\d+)?)\s*(?:"|in)?\s*(?:-\s*\d+\s*)?BSPP?(?:\s*[AB])?', s, re.IGNORECASE)
    if not m:
        return None
    return re.sub(r'\s*/\s*', '/', re.sub(r'\s+', ' ', m.group(1).strip()))


def _nominal_dia_cm_from_desig(desig):
    """Best-effort nominal major diameter in cm from a thread designation string, or None."""
    s = str(desig or '').strip()
    if not s:
        return None
    # BSP pipe: G 1/2, G 1/2-14, 1/2 BSP
    bsp = _bsp_size_key(s)
    if bsp and bsp in _BSP_MAJOR_MM:
        return _BSP_MAJOR_MM[bsp] / 10.0
    # ISO Pipe metric-named: G20.955x1.814
    m = re.match(r'^G\s*(\d+(?:\.\d+)?)\s*[xX]', s, re.IGNORECASE)
    if m:
        return float(m.group(1)) / 10.0
    # Metric / Trapezoidal: M20x2.5, M6, TR10x2
    m = re.match(r'^(?:M|TR)\s*(\d+(?:\.\d+)?)', s, re.IGNORECASE)
    if m:
        return float(m.group(1)) / 10.0
    # ANSI Unified fractional: 1/4-20 UNC, 1/2-13, 1 1/4-7 UNC
    m = re.match(r'^(\d+(?:\s+\d+/\d+|/\d+))\s*-\s*\d+', s)
    if m:
        inches = _parse_fraction_str(m.group(1))
        if inches:
            return inches * 2.54
    # ANSI Unified numbered screw (#0..#12): major_in = 0.060 + 0.013 * N
    m = re.match(r'^#?(\d{1,2})\s*-\s*\d+\s*(?:UNC|UNF|UNEF|UNS|UN)\b', s, re.IGNORECASE)
    if m:
        num = int(m.group(1))
        if 0 <= num <= 12:
            return (0.060 + 0.013 * num) * 2.54
    return None


def _all_thread_types(tdq, fallback):
    try:
        raw = getattr(tdq, 'allThreadTypes', None)
        if callable(raw):
            raw = raw()
        if raw:
            return [str(t) for t in raw]
    except Exception:
        pass
    return [fallback]


def _match_thread_type(req_type, all_types):
    """Resolve user/LLM `thread_type` (exact, case-insensitive, alias, or substring) against `all_types`."""
    if not req_type:
        return None
    req = str(req_type).strip()
    if req in all_types:
        return req
    req_low = req.lower()
    for t in all_types:
        if t.lower() == req_low:
            return t
    req_norm = _norm_key(req)
    for t in all_types:
        if _norm_key(t) == req_norm:
            return t
    for keys, targets in _THREAD_TYPE_ALIASES:
        if any(req_low == k or req_norm == _norm_key(k) or k in req_low for k in keys):
            for tgt in targets:
                for t in all_types:
                    if t.lower() == tgt.lower():
                        return t
    for t in all_types:
        if req_low in t.lower():
            return t
    return req


def _candidate_thread_types(desig, all_types, def_type):
    """Order Fusion thread types most likely to match `desig`, followed by the rest."""
    s = str(desig or '').strip()
    preferred = []
    if _bsp_size_key(s):
        preferred = ['BSP Pipe Threads', 'ISO Pipe Threads', 'DIN Pipe Threads', 'JIS Pipe Threads']
    elif re.match(r'^G\s*\d+(?:\.\d+)?\s*[xX]', s, re.IGNORECASE):
        preferred = ['ISO Pipe Threads', 'DIN Pipe Threads', 'JIS Pipe Threads', 'BSP Pipe Threads']
    elif re.match(r'^TR\s*\d+', s, re.IGNORECASE):
        preferred = ['ISO Metric Trapezoidal Threads']
    elif re.search(r'\b(?:UNC|UNF|UNEF|UNS|UNM|UN)\b', s, re.IGNORECASE) or re.match(r'^(?:#?\d+|\d+/\d+)\s*-\s*\d+', s):
        preferred = ['ANSI Unified Screw Threads']
    elif 'acme' in s.lower():
        preferred = ['ACME Screw Threads']
    elif re.match(r'^M\s*\d+', s, re.IGNORECASE):
        preferred = [def_type, 'ISO Metric profile', 'ANSI Metric M Profile']
    else:
        preferred = [def_type]

    by_low = {t.lower(): t for t in all_types}
    ordered = []
    seen = set()
    for name in preferred:
        actual = by_low.get(name.lower())
        if actual and actual not in seen:
            ordered.append(actual)
            seen.add(actual)
    for t in all_types:
        if t not in seen:
            ordered.append(t)
            seen.add(t)
    return ordered or [def_type]


def _iter_type_designations(tdq, thread_type):
    """Yield (size_str, designation_str) across all sizes of `thread_type`."""
    try:
        sizes = tdq.allSizes(thread_type) or ()
    except Exception:
        return
    for sz in sizes:
        try:
            desigs = tdq.allDesignations(thread_type, sz) or ()
        except Exception:
            continue
        for d in desigs:
            yield str(sz), str(d)


def _match_designation_in_type(tdq, thread_type, desig_req):
    """Match a user/LLM designation string against a specific Fusion `thread_type` table.

    Handles exact strings ('M10x1.5', 'G 1/2-14', '1/4-20 UNC'), case/spacing variants
    ('G1/2-14', 'Tr10x2', 'M6 x 1', '1/4-20UNC'), and omitted pitch/series
    ('G 1/2' / '1/2 BSP' -> 'G 1/2-14', 'M6' -> 'M6x1', '1/4-20' -> '1/4-20 UNC').
    """
    req = str(desig_req or '').strip()
    if not req:
        return None
    entries = list(_iter_type_designations(tdq, thread_type))
    if not entries:
        return None

    # 1. Exact match
    for _, d in entries:
        if d == req:
            return d
    # 2. Case-insensitive / whitespace-insensitive match
    req_sp = _norm_space(req)
    req_nk = _norm_key(req)
    for _, d in entries:
        if _norm_space(d) == req_sp or _norm_key(d) == req_nk:
            return d
    # 3. BSP shorthand: "G 1/2", "G1/2", "1/2 BSP", "1/2\" BSPP" -> size "1/2" / "G 1/2-14"
    bsp = _bsp_size_key(req)
    if bsp:
        bsp_prefix = f'g {bsp.lower()}-'
        for sz, d in entries:
            if d.lower().startswith(bsp_prefix) or _norm_space(sz) == bsp.lower():
                return d
        # ISO Pipe Threads use metric-named designations like G20.955x1.814
        bsp_mm = _BSP_MAJOR_MM.get(bsp)
        if bsp_mm is not None:
            for sz, d in entries:
                try:
                    if abs(float(sz) - bsp_mm) < 0.05:
                        return d
                except ValueError:
                    pass
    # 4. Metric shorthand without pitch: "M6" -> first coarse designation "M6x1"
    m = re.fullmatch(r'(M|TR)\s*(\d+(?:\.\d+)?)', req, re.IGNORECASE)
    if m:
        pref = f'{m.group(1).lower()}{m.group(2)}x'
        for _, d in entries:
            if d.lower().startswith(pref):
                return d
    # 5. ANSI shorthand without UNC/UNF suffix: "1/4-20" or "#10-24" -> "1/4-20 UNC" / "10-24 UNC"
    m = re.fullmatch(r'#?(\d+(?:\s+\d+/\d+|/\d+)?\s*-\s*\d+)', req)
    if m:
        stem = _norm_space(m.group(1)).replace(' - ', '-')
        matches = [d for _, d in entries if _norm_space(d).startswith(stem + ' ') or _norm_space(d) == stem]
        if matches:
            for d in matches:
                if 'unc' in d.lower() or 'unf' in d.lower():
                    return d
            return matches[0]
    return None


def _resolve_thread_spec(tdq, req_thread_type, desig_req, sample_dia, is_int, def_thread_type, um=None):
    """Resolve `(thread_type, designation, rec_class)` for Fusion's `createThreadInfo`."""
    all_types = _all_thread_types(tdq, def_thread_type)
    explicit_type = _match_thread_type(req_thread_type, all_types) if req_thread_type else None

    # Case A: Designation provided — find exact Fusion table entry across target/candidate thread types
    if desig_req:
        candidates = [explicit_type] if explicit_type else _candidate_thread_types(desig_req, all_types, def_thread_type)
        saw_any_table = False
        for ttype in candidates:
            entries_exist = False
            try:
                entries_exist = bool(tdq.allSizes(ttype))
            except Exception:
                pass
            if entries_exist:
                saw_any_table = True
                matched = _match_designation_in_type(tdq, ttype, desig_req)
                if matched:
                    return ttype, matched, None
        if saw_any_table:
            scope = f'thread type {explicit_type!r}' if explicit_type else f'Fusion thread tables ({", ".join(all_types[:8])})'
            raise ValueError(
                f'thread designation {desig_req!r} not found in {scope}; '
                f'for standard pipe threads use e.g. "G 1/2" or "G 1/2-14" with thread_type "BSP Pipe Threads"'
            )
        # Fallback when ThreadDataQuery has no allSizes data (e.g. minimal mock or custom table)
        return (explicit_type or candidates[0]), str(desig_req).strip(), None

    # Case B: No designation provided — let Fusion recommend from cylinder diameter + thread_type
    ttype = explicit_type or def_thread_type
    desig = None
    rec_class = None
    try:
        rec = tdq.recommendThreadData(sample_dia, is_int, ttype)
        if rec and rec[0]:
            desig = rec[1]
            rec_class = rec[2]
    except Exception:
        pass

    if not desig:
        try:
            sizes = tdq.allSizes(ttype) or ()
            numeric = []
            for sz in sizes:
                try:
                    val_mm = um.evaluateExpression(sz, 'mm') * 10.0 if um else float(sz)
                except Exception:
                    try:
                        val_mm = float(sz)
                    except ValueError:
                        continue
                numeric.append((abs(val_mm - sample_dia * 10.0), sz))
            if numeric:
                best_s = min(numeric, key=lambda x: x[0])[1]
                desigs = tdq.allDesignations(ttype, best_s)
                if desigs:
                    desig = desigs[0]
        except Exception:
            pass

    if not desig:
        nominal_mm = int(round(sample_dia * 10))
        desig = f'M{nominal_mm}x1' if nominal_mm < 10 else f'M{nominal_mm}x1.5'

    return ttype, desig, rec_class


def _resolve_thread_class(tdq, is_int, thread_type, desig, req_class, rec_class=None):
    """Resolve a valid thread class for `(is_int, thread_type, desig)`."""
    try:
        classes = list(tdq.allClasses(is_int, thread_type, desig) or ())
    except Exception:
        classes = []
    if req_class:
        rc = str(req_class).strip()
        if not classes or rc in classes:
            return rc
        for c in classes:
            if c.lower() == rc.lower():
                return c
        return rc
    if rec_class and (not classes or rec_class in classes):
        return rec_class
    if classes:
        return classes[0]
    return '6H' if is_int else '6g'


def _is_cylindrical_face_internal(face):
    """Return True if cylindrical face is an internal hole/bore, False if external shaft/boss."""
    geom = face.geometry
    pt = face.pointOnFace
    orig = geom.origin
    axis = geom.axis.copy()
    axis.normalize()
    v = orig.vectorTo(pt)
    proj = axis.copy()
    proj.scaleBy(v.dotProduct(axis))
    v.subtract(proj)
    try:
        _, normal = face.evaluator.getNormalAtPoint(pt)
    except Exception:
        normal = None
    if normal and v.length > 1e-6:
        return normal.dotProduct(v) < 0
    return True


def _select_cylindrical_faces(body_or_feat, target_type='all', dia_cm=None, tol=0.05):
    import adsk.core
    matched = []
    faces = getattr(body_or_feat, 'faces', None)
    if not faces:
        return []
    for k in range(faces.count):
        face = faces.item(k)
        if face.geometry.surfaceType != adsk.core.SurfaceTypes.CylinderSurfaceType:
            continue
        cyl = face.geometry
        face_dia_cm = cyl.radius * 2.0
        if dia_cm is not None and abs(face_dia_cm - dia_cm) > tol:
            continue
        is_int = _is_cylindrical_face_internal(face)
        if target_type == 'internal' and not is_int:
            continue
        if target_type == 'external' and is_int:
            continue
        matched.append((face, is_int, face_dia_cm))
    return matched


def _neg_len_expr(clr_val, ctx):
    """Turn a positive (or already-negative) clearance into a negative Fusion length expression, or None if 0."""
    clr_cm = ctx.cm(clr_val)
    if abs(clr_cm) <= h.EPS:
        return None
    expr = ctx.ex(clr_val).strip()
    if clr_cm < 0:
        return expr
    if re.fullmatch(r'[A-Za-z_]\w*|\d+(?:\.\d+)?(?:\s*[A-Za-z]+)?', expr):
        return f'-{expr}'
    return f'-({expr})'


def _apply_thread_clearance(root, thread_feat, neg_expr):
    """Push modeled thread faces inward by `neg_expr` using Fusion's Offset Face feature."""
    import adsk.core

    faces_coll = getattr(thread_feat, 'faces', None)
    if not faces_coll or faces_coll.count == 0:
        return None
    all_faces = [faces_coll.item(k) for k in range(faces_coll.count)]
    st_map = h._surface_constants()
    non_planar = [f for f in all_faces if h._match_surface(f, 'non_planar', st_map)]
    flanks = [f for f in all_faces if h._match_surface(f, 'flanks', st_map)]
    top_flanks = sorted(flanks, key=lambda f: -(getattr(f, 'area', 0) or 0))[:2] if len(flanks) > 2 else []

    candidates = []
    seen_lens = set()
    for group in (non_planar, flanks, top_flanks, all_faces):
        if group and id(group) not in seen_lens:
            # Skip duplicate sets of identical face objects
            sig = tuple(id(f) for f in group)
            if sig not in seen_lens:
                seen_lens.add(sig)
                candidates.append(group)

    offset_feats = root.features.offsetFacesFeatures
    last_err = None
    for group in candidates:
        try:
            inp = offset_feats.createInput(list(group), adsk.core.ValueInput.createByString(neg_expr))
            return offset_feats.add(inp)
        except Exception as e:
            last_err = e
    if last_err is not None:
        raise ValueError(f'thread clearance offset failed: {last_err}') from last_err
    return None


class ThreadFeature(BaseFeature):
    op = 'thread'
    name = 'Thread'
    order = 90
    fusion_kind = 'Thread'
    schema = {
        'feature': {'type': 'string'},
        'target': {'type': 'string'},
        'modeled': {'type': 'boolean'},
        'thread_type': {'type': 'string'},
        'designation': {'type': 'string'},
        'thread_class': {'type': 'string'},
        'diameter': JS_LEN,
        'clearance': JS_LEN,
    }
    prompt = (
        'Thread:\n'
        '   {"op": "thread", "feature": feature_id (optional), "target": "internal"|"external"|"all" (optional), '
        '"modeled": true|false (optional, default true), "thread_type": "ISO Metric profile"|"BSP Pipe Threads"|"ANSI Unified Screw Threads"|... (optional; auto-detected from designation), '
        '"designation": "M6x1"|"G 1/2"|"G 1/2-14"|"1/4-20 UNC"|"TR10x2" (optional), "thread_class": "6g"|"A"|"2A" (optional), '
        '"clearance": length (optional, e.g. "0.15 mm" for 3D-printed threads; offsets thread faces inward)}'
    )
    rules = (
        '- To thread a hole, bore, pipe, or bolt, add a `thread` step specifying the feature: '
        '`{"op": "thread", "feature": "bore_cut", "target": "internal", "designation": "M20x2.5", "clearance": "0.15 mm"}`. '
        'Non-metric standards work natively: pass `"designation": "G 1/2"` (or `"G 1/2-14"`) with optional `"thread_type": "BSP Pipe Threads"`, '
        '`"1/4-20 UNC"` (`"ANSI Unified Screw Threads"`), or `"TR10x2"` (`"ISO Metric Trapezoidal Threads"`). '
        'Physical 3D threads are modeled by default (`modeled: true`); set `"clearance"` (e.g. `"0.1 mm"`–`"0.2 mm"`) '
        'on 3D-printed threads to offset the thread faces inward automatically.'
    )

    def validate(self, step, where, ctx):
        target = step.get('target', 'all')
        if target not in ('internal', 'external', 'all'):
            raise ValueError(f'{where}: target must be one of ("internal", "external", "all")')
        if 'feature' in step and step['feature'] not in ctx.features:
            raise ValueError(f'{where}: feature {step["feature"]!r} not found in previous features')
        for key in ('thread_type', 'designation', 'thread_class'):
            if key in step and (not isinstance(step[key], str) or not step[key].strip()):
                raise ValueError(f'{where}: {key} must be a non-empty string')
        clr = step.get('clearance') if 'clearance' in step else step.get('tolerance')
        if clr is not None:
            if isinstance(clr, bool) or not isinstance(clr, (str, int, float)):
                raise ValueError(f'{where}: clearance must be a length')
            if step.get('modeled', True) is False:
                raise ValueError(f'{where}: clearance requires modeled: true (cosmetic threads have no 3D faces to offset)')
        if 'id' in step:
            ctx.features.add(step['id'])

    def execute(self, step, ctx):
        import adsk.core
        import adsk.fusion

        target_type = step.get('target', 'all')
        target_obj = (ctx.features.get(step['feature']) if 'feature' in step
                      else h.get_body(ctx.root, step.get('target_body'), ctx.features))
        explicit_dia_cm = ctx.cm(step['diameter']) if 'diameter' in step else None
        desig_req = str(step.get('designation', '')).strip()
        inferred_dia_cm = _nominal_dia_cm_from_desig(desig_req) if (explicit_dia_cm is None and desig_req) else None
        target_dia_cm = explicit_dia_cm if explicit_dia_cm is not None else inferred_dia_cm

        matches = _select_cylindrical_faces(
            target_obj, target_type, target_dia_cm, tol=0.35 if target_dia_cm else 0.05
        )
        # If diameter was only inferred from designation and a specific feature was named,
        # fall back to all matching cylindrical faces on that feature (e.g. undersized printed blank).
        if not matches and explicit_dia_cm is None and inferred_dia_cm is not None and 'feature' in step:
            matches = _select_cylindrical_faces(target_obj, target_type, None, tol=0.05)
        if not matches:
            raise ValueError(f"no cylindrical faces matched for thread (target={target_type})")

        groups = {}
        for face, is_int, dia_cm in matches:
            key = (is_int, round(dia_cm, 3))
            groups.setdefault(key, []).append((face, dia_cm))

        thread_feats = ctx.root.features.threadFeatures
        try:
            tdq = adsk.fusion.ThreadDataQuery.create(False)
        except Exception:
            tdq = thread_feats.threadDataQuery

        def_thread_type = (tdq.defaultMetricThreadType if hasattr(tdq, 'defaultMetricThreadType')
                           else 'ISO Metric profile')
        req_thread_type = step.get('thread_type')
        is_modeled = step.get('modeled', True)
        clr = step.get('clearance') if 'clearance' in step else step.get('tolerance')
        neg_clr_expr = _neg_len_expr(clr, ctx) if (is_modeled and clr is not None) else None

        created_any = False
        for (is_int, _), face_list in groups.items():
            sample_dia = face_list[0][1]
            # If designation specifies a nominal size and no specific feature was targeted, skip mismatched cylinders
            if desig_req and explicit_dia_cm is None and 'feature' not in step and inferred_dia_cm is not None:
                if abs(sample_dia - inferred_dia_cm) > 0.35:
                    continue

            resolved_type, resolved_desig, rec_class = _resolve_thread_spec(
                tdq, req_thread_type, desig_req, sample_dia, is_int, def_thread_type, um=ctx.um,
            )
            t_class = _resolve_thread_class(
                tdq, is_int, resolved_type, resolved_desig, step.get('thread_class'), rec_class=rec_class,
            )

            thread_info = thread_feats.createThreadInfo(is_int, resolved_type, resolved_desig, t_class)
            faces_coll = adsk.core.ObjectCollection.create()
            for f, _ in face_list:
                faces_coll.add(f)

            inp = thread_feats.createInput(faces_coll, thread_info)
            inp.isFullLength = True
            inp.isModeled = bool(is_modeled)
            feat = thread_feats.add(inp)
            ctx.add_feature(step, feat)
            if neg_clr_expr:
                _apply_thread_clearance(ctx.root, feat, neg_clr_expr)
            created_any = True

        if not created_any:
            raise ValueError(f"no matching cylindrical faces found for thread designation {step.get('designation')!r}")

    def sync_step(self, step, entity, ctx):
        changed = False
        ti = ctx.get(entity, 'threadInfo')
        ttype = ctx.get(ti, 'threadType')
        if isinstance(ttype, str) and ttype.strip():
            ttype_s = ttype.strip()
            if ttype_s != step.get('thread_type') and (
                'thread_type' in step or ttype_s.lower() != 'iso metric profile'
            ):
                step['thread_type'] = ttype_s
                changed = True
        desig = ctx.get(ti, 'threadDesignation')
        if isinstance(desig, str) and desig.strip() and desig.strip() != step.get('designation'):
            step['designation'] = desig.strip()
            changed = True
        tcls = ctx.get(ti, 'threadClass')
        if isinstance(tcls, str) and tcls.strip() and 'thread_class' in step and tcls.strip() != step.get('thread_class'):
            step['thread_class'] = tcls.strip()
            changed = True
        is_mod = ctx.get(entity, 'isModeled')
        if isinstance(is_mod, bool) and is_mod != step.get('modeled', True):
            step['modeled'] = is_mod
            changed = True
        if 'clearance' in step or 'tolerance' in step:
            clr_key = 'clearance' if 'clearance' in step else 'tolerance'
            off_e = ctx.consume_next_if('OffsetFaces')
            if off_e is not None:
                off_expr = ctx.first_param_expr(off_e, (('distance',),), unit='mm')
                if off_expr:
                    u_off = ctx.unmap(off_expr).strip()
                    if u_off.startswith('-(') and u_off.endswith(')'):
                        u_off = u_off[2:-1].strip()
                    elif u_off.startswith('-'):
                        u_off = u_off[1:].strip()
                    if not ctx.same_expr(step.get(clr_key), u_off, 'mm'):
                        step[clr_key] = ctx.clean_expr(u_off, 'mm')
                        changed = True
        return changed

    def extract_step(self, entity, ctx):
        ti = ctx.get(entity, 'threadInfo')
        ttype = ctx.get(ti, 'threadType')
        desig = ctx.get(ti, 'threadDesignation')
        tcls = ctx.get(ti, 'threadClass')
        is_int = ctx.get(ti, 'isInternal', True)
        step_th = {
            'op': self.op,
            'target': 'internal' if is_int else 'external',
            'modeled': bool(ctx.get(entity, 'isModeled', True)),
        }
        if isinstance(ttype, str) and ttype.strip() and ttype.strip().lower() != 'iso metric profile':
            step_th['thread_type'] = ttype.strip()
        if isinstance(desig, str) and desig.strip():
            step_th['designation'] = desig.strip()
        if isinstance(tcls, str) and tcls.strip():
            step_th['thread_class'] = tcls.strip()
        fid = ctx.slug_id(ctx.get(entity, 'name') or 'thread', 'thread', False)
        ctx.register_id(entity, fid, False)
        return [step_th]
