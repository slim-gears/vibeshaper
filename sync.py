"""Deterministic CAD-to-DSL synchronization for VibeShaper.

Inspects the live Autodesk Fusion 360 design (user parameters, model parameters, sketches,
timeline features, and component occurrences) and updates the current version's VibeShaper
JSON DSL in-place without calling an LLM or rebuilding geometry.

Pure stdlib (never imports `adsk` at top level) so it can be unit-tested with lightweight fakes.
"""
import copy
import math
import re
from typing import Any, Dict, List, Optional, Tuple

try:
    from . import bom as _bom
    from . import dsl as _dsl
    from . import features as _features
    from . import joints as _joints
    from . import materials as _materials
    from . import shapes as _shapes
except ImportError:
    import bom as _bom
    import dsl as _dsl
    import features as _features
    import joints as _joints
    import materials as _materials
    import shapes as _shapes

CM = 10.0  # Fusion internal length unit is cm (1 cm = 10 mm)
TOL_MM = 1e-3
OPERATION_MODES = {0: 'join', 1: 'cut', 2: 'intersect', 3: 'new_body', 4: 'new_body'}


def _get(obj: Any, name: str, default: Any = None) -> Any:
    try:
        return getattr(obj, name)
    except Exception:
        return default


def _items(coll: Any) -> List[Any]:
    if coll is None:
        return []
    try:
        return [coll.item(i) for i in range(coll.count)]
    except Exception:
        try:
            return list(coll)
        except Exception:
            d = _get(coll, 'd')
            return list(d.values()) if isinstance(d, dict) else []


def _token(e: Any) -> Optional[str]:
    tok = _get(e, 'entityToken')
    return str(tok) if tok else None


def _kind_name(e: Any) -> str:
    if e is None:
        return ''
    t = str(_get(e, 'objectType', '') or type(e).__name__)
    t = t.split('::')[-1]
    for suffix in ('Feature', 'Proxy'):
        if t.endswith(suffix) and t != suffix:
            t = t[:-len(suffix)]
    return t


def _fmt_num(val: float, digits: int = 4) -> float | int:
    r = round(float(val), digits)
    if abs(r) < 1e-9:
        return 0
    return int(r) if r == int(r) else r


def _fmt_mm(val_mm: float) -> str:
    return f'{_fmt_num(val_mm)} mm'


def _clean_expr(expr: Any, default_unit: str = '') -> Any:
    """Normalize a Fusion parameter expression for DSL storage."""
    if expr is None:
        return None
    s = str(expr).strip()
    if not s:
        return s
    # Strip trailing .000 before unit if Fusion formatted a literal like "40.00 mm"
    m = re.fullmatch(r'(-?\d+(?:\.\d+)?)\s*(mm|cm|m|in|deg|rad)?', s)
    if m:
        num = _fmt_num(float(m.group(1)))
        unit = m.group(2) or default_unit
        return f'{num} {unit}'.strip() if unit else num
    return s


def _same_expr_or_val(old_val: Any, live_expr: str, ev: _bom.Evaluator, unit: str = 'mm') -> bool:
    """True when `live_expr` represents the same expression or value as `old_val`."""
    if old_val is None:
        return False
    old_s = str(old_val).strip()
    live_s = str(live_expr).strip()
    if old_s == live_s:
        return True
    if _clean_expr(old_s, unit) == _clean_expr(live_s, unit):
        return True
    # If old_val is a bare number (e.g. 20) and live_s is "20 mm" (or "20"), they match!
    try:
        old_num = float(old_s)
        m = re.fullmatch(r'(-?\d+(?:\.\d+)?)\s*(mm|deg)?', live_s)
        if m and abs(old_num - float(m.group(1))) <= TOL_MM:
            return True
    except ValueError:
        pass
    return False


def _make_unmapper(param_map: Dict[str, str]):
    """Return a function that maps disambiguated Fusion parameter names back to DSL parameter names."""
    rev = {v: k for k, v in (param_map or {}).items() if k and v and k != v}
    if not rev:
        return lambda s: str(s).strip() if s is not None else ''
    keys = sorted(rev.keys(), key=len, reverse=True)
    pat = re.compile(r'\b(' + '|'.join(re.escape(k) for k in keys) + r')\b')
    return lambda s: pat.sub(lambda m: rev[m.group(0)], str(s).strip()) if s is not None else ''


def _toposort_parameters(params: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure every parameter appears after any parameter it references (required by dsl.validate)."""
    names = list(params.keys())
    name_set = set(names)
    deps = {
        k: [w for w in re.findall(r'[A-Za-z_]\w*', str(v)) if w in name_set and w != k]
        for k, v in params.items()
    }
    out: Dict[str, Any] = {}
    visiting = set()

    def visit(k: str):
        if k in out or k in visiting:
            return
        visiting.add(k)
        for d_name in deps.get(k, ()):
            visit(d_name)
        visiting.discard(k)
        out[k] = params[k]

    for k in names:
        visit(k)
    return out


def _live_user_parameters(design: Any, param_map: Dict[str, str], params: Dict[str, Any]) -> Dict[str, Any]:
    user_params = _get(design, 'userParameters')
    if user_params is None:
        return {}
    live_by_name: Dict[str, Any] = {}
    for p in _items(user_params):
        pname = _get(p, 'name')
        if pname:
            live_by_name[str(pname)] = p
    for dsl_name in list(params.keys()):
        fusion_name = param_map.get(dsl_name, dsl_name)
        if fusion_name not in live_by_name and hasattr(user_params, 'itemByName'):
            p = user_params.itemByName(fusion_name)
            if p is not None:
                live_by_name[fusion_name] = p
    return live_by_name


def _sync_existing_parameters(
    design: Any,
    d: Dict[str, Any],
    param_map: Dict[str, str],
) -> List[str]:
    """Sync modifications to existing DSL parameters from `design.userParameters`."""
    changed: List[str] = []
    params = d.setdefault('parameters', {})
    unmap = _make_unmapper(param_map)
    live_by_name = _live_user_parameters(design, param_map, params)
    if not live_by_name:
        return changed

    ev = _bom.Evaluator(params)
    for dsl_name, old_expr in list(params.items()):
        fusion_name = param_map.get(dsl_name, dsl_name)
        p = live_by_name.get(fusion_name)
        if p is None:
            continue
        raw_expr = _get(p, 'expression')
        if raw_expr is None:
            continue
        live_expr = unmap(raw_expr)
        unit = str(_get(p, 'unit') or '')
        if not _same_expr_or_val(old_expr, live_expr, ev, unit=unit):
            params[dsl_name] = live_expr
            changed.append(dsl_name)
    return changed


def _pull_referenced_user_parameters(
    design: Any,
    d: Dict[str, Any],
    param_map: Dict[str, str],
    other_fusion_params: set,
) -> List[str]:
    """Pull any new user parameters from `design.userParameters` that are referenced by `d`'s
    parameters, timeline, components, or instances."""
    added: List[str] = []
    params = d.setdefault('parameters', {})
    unmap = _make_unmapper(param_map)
    live_by_name = _live_user_parameters(design, param_map, params)
    if not live_by_name:
        return added

    mapped_fusion_names = set(param_map.values()) | set(params.keys())
    candidate_exprs: Dict[str, str] = {}
    for fusion_name, p in live_by_name.items():
        if fusion_name in mapped_fusion_names or fusion_name in other_fusion_params:
            continue
        if not _dsl.NAME_RE.match(fusion_name):
            continue
        raw_expr = _get(p, 'expression')
        if raw_expr is not None:
            candidate_exprs[fusion_name] = unmap(raw_expr)

    if not candidate_exprs:
        return added

    blob = (repr(params) + repr(d.get('timeline')) + repr(d.get('components'))
            + repr(d.get('instances')) + repr(d.get('joints')))
    referenced = {w for w in re.findall(r'[A-Za-z_]\w*', blob) if w in candidate_exprs}
    todo = list(referenced)
    while todo:
        cur = todo.pop()
        for dep in re.findall(r'[A-Za-z_]\w*', candidate_exprs.get(cur, '')):
            if dep in candidate_exprs and dep not in referenced:
                referenced.add(dep)
                todo.append(dep)

    for fusion_name in candidate_exprs:
        if fusion_name in referenced:
            params[fusion_name] = candidate_exprs[fusion_name]
            param_map[fusion_name] = fusion_name
            added.append(fusion_name)

    return added


# ---------------------------------------------------------------- sketch coordinate & dimension helpers

def _sketch_plane_and_offset(sk: Any, design: Any, unmap) -> Tuple[str, Optional[Any]]:
    """Determine DSL ("xy"|"xz"|"yz"|"3d", offset) for a Fusion Sketch."""
    if bool(_get(sk, 'is3D', False)):
        return '3d', None
    ref = _get(sk, 'referencePlane')
    plane = 'xy'
    offset: Optional[Any] = None

    # Check referencePlane name first
    ref_name = str(_get(ref, 'name') or '').strip().lower()
    if ref_name in ('xy', 'xz', 'yz'):
        plane = ref_name
    else:
        # Infer from sketch normal or reference plane normal
        nx, ny, nz = 0.0, 0.0, 1.0
        xd, yd = _get(sk, 'xDirection'), _get(sk, 'yDirection')
        if xd is not None and yd is not None and hasattr(xd, 'x') and hasattr(yd, 'x'):
            nx = xd.y * yd.z - xd.z * yd.y
            ny = xd.z * yd.x - xd.x * yd.z
            nz = xd.x * yd.y - xd.y * yd.x
        else:
            geo = _get(ref, 'geometry')
            norm = _get(geo, 'normal')
            if norm is not None and hasattr(norm, 'x'):
                nx, ny, nz = norm.x, norm.y, norm.z
        ax, ay, az = abs(nx), abs(ny), abs(nz)
        if az >= ax and az >= ay:
            plane = 'xy'
        elif ay >= ax and ay >= az:
            plane = 'xz'
        else:
            plane = 'yz'

    # Check if referencePlane is an offset ConstructionPlane with a driving parameter
    ref_tok = _token(ref)
    if ref is not None:
        defn = _get(ref, 'definition')
        dist_p = _get(defn, 'distance')
        if dist_p is not None and _get(dist_p, 'expression'):
            offset = _clean_expr(unmap(dist_p.expression), 'mm')
        elif ref_tok:
            for p in _items(_get(design, 'allParameters')):
                by = _get(p, 'createdBy')
                if by is not None and _token(by) == ref_tok and _get(p, 'expression'):
                    offset = _clean_expr(unmap(p.expression), 'mm')
                    break

    # If no construction plane parameter, check world origin coordinate along plane normal
    if offset is None:
        orig = _get(sk, 'origin') or _get(ref, 'pointOnFace') or _get(_get(ref, 'geometry'), 'origin')
        if orig is not None and hasattr(orig, 'x'):
            coord_cm = {'xy': orig.z, 'xz': orig.y, 'yz': orig.x}[plane]
            if abs(coord_cm * CM) > TOL_MM:
                offset = _fmt_mm(coord_cm * CM)

    if offset in (0, '0', '0 mm', '0.0 mm'):
        offset = None
    return plane, offset


def _sketch_pt_to_dsl(sk: Any, pt_geom: Any, plane: str) -> List[float | int]:
    """Convert a Fusion sketch-space Point3D (cm) into DSL 2D [a, b] or 3D [x, y, z] coordinates (mm)."""
    if pt_geom is None:
        return [0, 0]
    wpt = None
    if hasattr(sk, 'sketchToModelSpace'):
        try:
            C = pt_geom
            res = sk.sketchToModelSpace(C)
            if hasattr(res, 'x'):
                wpt = res
        except Exception:
            wpt = None
    if plane == '3d':
        p = wpt if wpt is not None else pt_geom
        return [_fmt_num(p.x * CM), _fmt_num(p.y * CM), _fmt_num(getattr(p, 'z', 0.0) * CM)]
    if wpt is not None:
        if plane == 'xy':
            return [_fmt_num(wpt.x * CM), _fmt_num(wpt.y * CM)]
        if plane == 'xz':
            return [_fmt_num(wpt.x * CM), _fmt_num(wpt.z * CM)]
        if plane == 'yz':
            return [_fmt_num(wpt.y * CM), _fmt_num(wpt.z * CM)]
    # Fallback when sketchToModelSpace is not available (e.g. unit test mocks):
    # Note that Fusion's built-in XZ plane has sketch Y pointing along -Z unless transformed.
    return [_fmt_num(pt_geom.x * CM), _fmt_num(pt_geom.y * CM)]


def _circle_dim_expr(sk: Any, circle: Any, unmap) -> Optional[str]:
    """Find a diameter or radial dimension expression attached to `circle`, if any."""
    ctok = _token(circle)
    for dim in _items(_get(sk, 'sketchDimensions')):
        ent = _get(dim, 'entity')
        if ent is not None and (ent is circle or (ctok and _token(ent) == ctok)):
            prm = _get(dim, 'parameter')
            expr = _get(prm, 'expression') if prm is not None else None
            if expr:
                kind = _kind_name(dim)
                u_expr = unmap(expr)
                if 'Radial' in kind or 'Radius' in kind:
                    return f'({u_expr}) * 2'
                return str(_clean_expr(u_expr, 'mm'))
    return None


def _line_span_dim_expr(sk: Any, pt_a: Any, pt_b: Any, unmap) -> Optional[str]:
    """Find a distance dimension expression directly measuring between `pt_a` and `pt_b`."""
    if pt_a is None or pt_b is None:
        return None
    ta, tb = _token(pt_a), _token(pt_b)
    for dim in _items(_get(sk, 'sketchDimensions')):
        p1, p2 = _get(dim, 'pointOne'), _get(dim, 'pointTwo')
        if p1 is None or p2 is None:
            continue
        match_direct = (p1 is pt_a and p2 is pt_b) or (p1 is pt_b and p2 is pt_a)
        match_tok = bool(ta and tb and {_token(p1), _token(p2)} == {ta, tb})
        if match_direct or match_tok:
            prm = _get(dim, 'parameter')
            expr = _get(prm, 'expression') if prm is not None else None
            if expr:
                return str(_clean_expr(unmap(expr), 'mm'))
    return None


def _arc_midpoint_dsl(sk: Any, arc: Any, plane: str) -> List[float | int]:
    """Compute a 3-point-arc interior midpoint `[mx, my]` in DSL coordinates (mm)."""
    s = _sketch_pt_to_dsl(sk, arc.startSketchPoint.geometry, plane)
    e = _sketch_pt_to_dsl(sk, arc.endSketchPoint.geometry, plane)
    c = _sketch_pt_to_dsl(sk, arc.centerSketchPoint.geometry, plane)
    r_mm = float(_get(arc, 'radius', 0.0)) * CM
    ang_s = math.atan2(s[1] - c[1], s[0] - c[0])
    ang_e = math.atan2(e[1] - c[1], e[0] - c[0])
    # Fusion sketch arcs sweep counter-clockwise from startSketchPoint to endSketchPoint in sketch space
    d_ang = (ang_e - ang_s) % (2 * math.pi)
    if d_ang < 1e-6:
        d_ang = math.pi
    ang_m = ang_s + d_ang / 2.0
    return [_fmt_num(c[0] + r_mm * math.cos(ang_m)), _fmt_num(c[1] + r_mm * math.sin(ang_m))]


def _try_make_rectangle(sk: Any, lines: List[Any], plane: str, unmap) -> Optional[Dict[str, Any]]:
    """If 4 lines form an axis-aligned closed rectangle, return a `center_rectangle` DSL entity."""
    if len(lines) != 4:
        return None
    pts = []
    horiz_lines = []
    vert_lines = []
    for ln in lines:
        p1 = _sketch_pt_to_dsl(sk, ln.startSketchPoint.geometry, plane)
        p2 = _sketch_pt_to_dsl(sk, ln.endSketchPoint.geometry, plane)
        pts.extend([p1, p2])
        if abs(p1[1] - p2[1]) <= TOL_MM and abs(p1[0] - p2[0]) > TOL_MM:
            horiz_lines.append(ln)
        elif abs(p1[0] - p2[0]) <= TOL_MM and abs(p1[1] - p2[1]) > TOL_MM:
            vert_lines.append(ln)
        else:
            return None
    if len(horiz_lines) != 2 or len(vert_lines) != 2:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    w_mm = _fmt_num(max_x - min_x)
    h_mm = _fmt_num(max_y - min_y)
    if w_mm <= TOL_MM or h_mm <= TOL_MM:
        return None
    # Verify all 8 endpoints lie on the 4 corners
    corners = {(round(min_x, 3), round(min_y, 3)), (round(max_x, 3), round(min_y, 3)),
               (round(max_x, 3), round(max_y, 3)), (round(min_x, 3), round(max_y, 3))}
    if { (round(p[0], 3), round(p[1], 3)) for p in pts } != corners:
        return None

    cx = _fmt_num((min_x + max_x) / 2.0)
    cy = _fmt_num((min_y + max_y) / 2.0)
    w_expr = (_line_span_dim_expr(sk, horiz_lines[0].startSketchPoint, horiz_lines[0].endSketchPoint, unmap)
              or _line_span_dim_expr(sk, horiz_lines[1].startSketchPoint, horiz_lines[1].endSketchPoint, unmap)
              or w_mm)
    h_expr = (_line_span_dim_expr(sk, vert_lines[0].startSketchPoint, vert_lines[0].endSketchPoint, unmap)
              or _line_span_dim_expr(sk, vert_lines[1].startSketchPoint, vert_lines[1].endSketchPoint, unmap)
              or h_mm)
    return {'type': 'center_rectangle', 'center': [cx, cy], 'width': w_expr, 'height': h_expr}


def _curves_to_entities(
    sk: Any,
    circles: List[Any],
    lines: List[Any],
    arcs: List[Any],
    splines: List[Any],
    plane: str,
    unmap,
) -> List[Dict[str, Any]]:
    """Convert raw Fusion sketch curves into clean VibeShaper DSL sketch entities."""
    out: List[Dict[str, Any]] = []

    # 1. Circles
    for c in circles:
        center = _sketch_pt_to_dsl(sk, c.centerSketchPoint.geometry, plane)
        dia_mm = _fmt_num(float(_get(c, 'radius', 0.0)) * 2.0 * CM)
        dia_expr = _circle_dim_expr(sk, c, unmap) or dia_mm
        out.append({'type': 'circle', 'center': center[:2], 'diameter': dia_expr})

    # 2. Lines and Arcs
    rem_lines = list(lines)
    rem_arcs = list(arcs)

    # Check if groups of 4 axis-aligned lines form rectangles when there are no arcs
    if not rem_arcs and len(rem_lines) == 4 and plane != '3d':
        rect = _try_make_rectangle(sk, rem_lines, plane, unmap)
        if rect is not None:
            out.append(rect)
            rem_lines = []

    # Chain remaining lines and arcs by shared endpoints
    segs = []
    for ln in rem_lines:
        p1 = _sketch_pt_to_dsl(sk, ln.startSketchPoint.geometry, plane)
        p2 = _sketch_pt_to_dsl(sk, ln.endSketchPoint.geometry, plane)
        segs.append({'kind': 'line', 'start': p1, 'end': p2, 'raw': ln})
    for ar in rem_arcs:
        p1 = _sketch_pt_to_dsl(sk, ar.startSketchPoint.geometry, plane)
        p2 = _sketch_pt_to_dsl(sk, ar.endSketchPoint.geometry, plane)
        mid = _arc_midpoint_dsl(sk, ar, plane)
        segs.append({'kind': 'arc', 'start': p1, 'end': p2, 'through': mid, 'raw': ar})

    def pt_eq(a: List[Any], b: List[Any]) -> bool:
        return len(a) == len(b) and all(abs(float(x) - float(y)) <= TOL_MM for x, y in zip(a, b))

    used = [False] * len(segs)
    for i in range(len(segs)):
        if used[i]:
            continue
        used[i] = True
        chain = [dict(segs[i])]
        # Grow forward
        progressed = True
        while progressed:
            progressed = False
            tail = chain[-1]['end']
            for j in range(len(segs)):
                if used[j]:
                    continue
                if pt_eq(segs[j]['start'], tail):
                    used[j] = True
                    chain.append(dict(segs[j]))
                    progressed = True
                    break
                if pt_eq(segs[j]['end'], tail):
                    used[j] = True
                    rev_seg = dict(segs[j], start=segs[j]['end'], end=segs[j]['start'])
                    chain.append(rev_seg)
                    progressed = True
                    break
        # Grow backward
        progressed = True
        while progressed:
            progressed = False
            head = chain[0]['start']
            for j in range(len(segs)):
                if used[j]:
                    continue
                if pt_eq(segs[j]['end'], head):
                    used[j] = True
                    chain.insert(0, dict(segs[j]))
                    progressed = True
                    break
                if pt_eq(segs[j]['start'], head):
                    used[j] = True
                    rev_seg = dict(segs[j], start=segs[j]['end'], end=segs[j]['start'])
                    chain.insert(0, rev_seg)
                    progressed = True
                    break

        is_closed = len(chain) >= 2 and pt_eq(chain[-1]['end'], chain[0]['start'])
        has_arcs = any(s['kind'] == 'arc' for s in chain)

        if not has_arcs:
            if len(chain) == 4 and is_closed and plane != '3d':
                rect = _try_make_rectangle(sk, [s['raw'] for s in chain], plane, unmap)
                if rect is not None:
                    out.append(rect)
                    continue
            if len(chain) == 1:
                out.append({'type': 'line', 'start': chain[0]['start'], 'end': chain[0]['end']})
            elif is_closed and len(chain) >= 3 and plane != '3d':
                pts = [s['start'] for s in chain]
                out.append({'type': 'polygon', 'points': pts, 'closed': True})
            else:
                pts = [s['start'] for s in chain] + ([] if is_closed else [chain[-1]['end']])
                out.append({'type': 'polyline', 'points': pts, 'closed': bool(is_closed)})
        else:
            prof_segs = []
            for s in chain:
                if s['kind'] == 'arc':
                    prof_segs.append({'to': s['end'], 'through': s['through']})
                else:
                    prof_segs.append({'to': s['end']})
            out.append({
                'type': 'profile',
                'start': chain[0]['start'],
                'segments': prof_segs,
                'closed': bool(is_closed),
            })

    # 3. Fitted Splines
    for sp in splines:
        fpts = [_sketch_pt_to_dsl(sk, fp.geometry, plane) for fp in _items(_get(sp, 'fitPoints'))]
        if len(fpts) >= 2:
            ent: Dict[str, Any] = {'type': 'spline', 'points': fpts}
            if _get(sp, 'isClosed'):
                ent['closed'] = True
            out.append(ent)

    return out


def _eval_num(expr: Any, ev: _bom.Evaluator) -> Optional[float]:
    try:
        return float(ev(expr))
    except Exception:
        try:
            s = re.sub(r'\s*(mm|cm|in|deg|rad)\b', '', str(expr).strip())
            return float(s)
        except Exception:
            return None


def _sync_point(old_pt: List[Any], live_pt: List[float | int], ev: _bom.Evaluator) -> Tuple[List[Any], bool]:
    """Update only the coordinates of `old_pt` whose live position in Fusion changed."""
    new_pt = list(old_pt)
    changed = False
    for k in range(min(len(old_pt), len(live_pt))):
        old_val = _eval_num(old_pt[k], ev)
        if old_val is None or abs(old_val - float(live_pt[k])) > TOL_MM:
            new_pt[k] = live_pt[k]
            changed = True
    return new_pt, changed


def _sync_sketch_step(
    step: Dict[str, Any],
    sk: Any,
    design: Any,
    params: Dict[str, Any],
    unmap,
) -> bool:
    """Inspect a live Fusion `Sketch` and sync any modified offset, dimensions, or curves into `step`."""
    changed = False
    ev = _bom.Evaluator(params)
    raw_plane = step.get('plane', 'xy')
    is_face_plane = not (isinstance(raw_plane, str) and raw_plane in ('xy', 'xz', 'yz', '3d'))

    # 1. Check sketch offset plane if applicable
    live_plane, live_offset = _sketch_plane_and_offset(sk, design, unmap)
    plane = live_plane if is_face_plane else raw_plane
    old_offset = step.get('offset')
    if not is_face_plane and live_offset is not None:
        if old_offset is None or not _same_expr_or_val(old_offset, str(live_offset), ev, 'mm'):
            # Also check numeric evaluation in case old_offset is a parameter whose value matches live_offset
            old_num = _eval_num(old_offset, ev) if old_offset is not None else 0.0
            live_num = _eval_num(live_offset, ev)
            if old_offset is None or (old_num is not None and live_num is not None and abs(old_num - live_num) > TOL_MM) or (
                not isinstance(live_offset, (int, float)) and not re.fullmatch(r'-?\d+(?:\.\d+)?\s*mm', str(live_offset))
                and str(live_offset) != str(old_offset)
            ):
                step['offset'] = live_offset
                changed = True

    # 2. Gather live curves in sketch
    sc = _get(sk, 'sketchCurves')
    if sc is None:
        return changed
    all_circles = _items(_get(sc, 'sketchCircles'))
    circles = [c for c in all_circles if not _get(c, 'isConstruction', False)]
    const_circles = [c for c in all_circles if _get(c, 'isConstruction', False)]
    lines = [l for l in _items(_get(sc, 'sketchLines')) if not _get(l, 'isConstruction', False)]
    arcs = [a for a in _items(_get(sc, 'sketchArcs')) if not _get(a, 'isConstruction', False)]
    splines = [s for s in _items(_get(sc, 'sketchFittedSplines')) if not _get(s, 'isConstruction', False)]

    if not circles and not lines and not arcs and not splines:
        return changed

    c_idx = 0
    cc_idx = 0
    l_idx = 0
    a_idx = 0
    s_idx = 0

    for ent in step.get('entities', []):
        etype = ent.get('type')
        if etype == 'circle' and c_idx < len(circles):
            c = circles[c_idx]
            c_idx += 1
            live_c = _sketch_pt_to_dsl(sk, c.centerSketchPoint.geometry, plane)
            new_c, c_chg = _sync_point(ent['center'], live_c[:2], ev)
            if c_chg:
                ent['center'] = new_c
                changed = True
            live_dia_mm = _fmt_num(float(_get(c, 'radius', 0.0)) * 2.0 * CM)
            dim_expr = _circle_dim_expr(sk, c, unmap)
            old_dia_num = _eval_num(ent['diameter'], ev)
            if dim_expr and not _same_expr_or_val(ent['diameter'], dim_expr, ev, 'mm'):
                ent['diameter'] = dim_expr
                changed = True
            elif old_dia_num is None or abs(old_dia_num - float(live_dia_mm)) > TOL_MM:
                ent['diameter'] = dim_expr or _fmt_mm(live_dia_mm)
                changed = True

        elif etype == 'center_rectangle' and l_idx + 4 <= len(lines):
            rect_lines = lines[l_idx:l_idx + 4]
            l_idx += 4
            pts = []
            horiz, vert = [], []
            for ln in rect_lines:
                p1 = _sketch_pt_to_dsl(sk, ln.startSketchPoint.geometry, plane)
                p2 = _sketch_pt_to_dsl(sk, ln.endSketchPoint.geometry, plane)
                pts.extend([p1, p2])
                if abs(p1[1] - p2[1]) <= abs(p1[0] - p2[0]):
                    horiz.append(ln)
                else:
                    vert.append(ln)
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            live_w = _fmt_num(max(xs) - min(xs))
            live_h = _fmt_num(max(ys) - min(ys))
            live_center = [_fmt_num((min(xs) + max(xs)) / 2.0), _fmt_num((min(ys) + max(ys)) / 2.0)]
            new_c, c_chg = _sync_point(ent['center'], live_center, ev)
            if c_chg:
                ent['center'] = new_c
                changed = True
            w_dim = (_line_span_dim_expr(sk, horiz[0].startSketchPoint, horiz[0].endSketchPoint, unmap)
                     if horiz else None)
            h_dim = (_line_span_dim_expr(sk, vert[0].startSketchPoint, vert[0].endSketchPoint, unmap)
                     if vert else None)
            old_w = _eval_num(ent['width'], ev)
            if w_dim and not _same_expr_or_val(ent['width'], w_dim, ev, 'mm'):
                ent['width'] = w_dim
                changed = True
            elif old_w is None or abs(old_w - float(live_w)) > TOL_MM:
                ent['width'] = w_dim or _fmt_mm(live_w)
                changed = True
            old_h = _eval_num(ent['height'], ev)
            if h_dim and not _same_expr_or_val(ent['height'], h_dim, ev, 'mm'):
                ent['height'] = h_dim
                changed = True
            elif old_h is None or abs(old_h - float(live_h)) > TOL_MM:
                ent['height'] = h_dim or _fmt_mm(live_h)
                changed = True

        elif etype == 'regular_polygon':
            sides = int(round(_eval_num(ent.get('sides', 6), ev) or 6))
            if l_idx + sides <= len(lines):
                l_idx += sides
            if cc_idx < len(const_circles):
                cc = const_circles[cc_idx]
                cc_idx += 1
                live_c = _sketch_pt_to_dsl(sk, cc.centerSketchPoint.geometry, plane)
                new_c, c_chg = _sync_point(ent['center'], live_c[:2], ev)
                if c_chg:
                    ent['center'] = new_c
                    changed = True
                live_dia_mm = _fmt_num(float(_get(cc, 'radius', 0.0)) * 2.0 * CM)
                if 'diameter' in ent:
                    old_d = _eval_num(ent['diameter'], ev)
                    if old_d is None or abs(old_d - float(live_dia_mm)) > TOL_MM:
                        ent['diameter'] = _fmt_mm(live_dia_mm)
                        changed = True
                elif 'across_flats' in ent:
                    live_af_mm = _fmt_num(float(live_dia_mm) * math.cos(math.pi / sides))
                    old_af = _eval_num(ent['across_flats'], ev)
                    if old_af is None or abs(old_af - float(live_af_mm)) > TOL_MM:
                        ent['across_flats'] = _fmt_mm(live_af_mm)
                        changed = True

        elif etype == 'line' and l_idx < len(lines):
            ln = lines[l_idx]
            l_idx += 1
            live_s = _sketch_pt_to_dsl(sk, ln.startSketchPoint.geometry, plane)
            live_e = _sketch_pt_to_dsl(sk, ln.endSketchPoint.geometry, plane)
            new_s, s_chg = _sync_point(ent['start'], live_s, ev)
            new_e, e_chg = _sync_point(ent['end'], live_e, ev)
            if s_chg:
                ent['start'] = new_s
                changed = True
            if e_chg:
                ent['end'] = new_e
                changed = True

        elif etype in ('polygon', 'polyline'):
            pts = ent.get('points', [])
            is_closed = ent.get('closed', etype == 'polygon')
            n_lines = len(pts) if is_closed else max(0, len(pts) - 1)
            if l_idx + n_lines <= len(lines) and n_lines > 0:
                seg_lines = lines[l_idx:l_idx + n_lines]
                l_idx += n_lines
                live_pts = [_sketch_pt_to_dsl(sk, seg_lines[0].startSketchPoint.geometry, plane)]
                for sl in seg_lines[:len(pts) - 1]:
                    live_pts.append(_sketch_pt_to_dsl(sk, sl.endSketchPoint.geometry, plane))
                for k, old_p in enumerate(pts):
                    if k < len(live_pts):
                        new_p, p_chg = _sync_point(old_p, live_pts[k], ev)
                        if p_chg:
                            pts[k] = new_p
                            changed = True

        elif etype == 'spline' and s_idx < len(splines):
            sp = splines[s_idx]
            s_idx += 1
            live_fpts = [_sketch_pt_to_dsl(sk, fp.geometry, plane) for fp in _items(_get(sp, 'fitPoints'))]
            old_pts = ent.get('points', [])
            if len(live_fpts) == len(old_pts):
                for k, old_p in enumerate(old_pts):
                    new_p, p_chg = _sync_point(old_p, live_fpts[k], ev)
                    if p_chg:
                        old_pts[k] = new_p
                        changed = True
            elif len(live_fpts) >= 2:
                ent['points'] = live_fpts
                changed = True

        elif etype == 'profile':
            segs = ent.get('segments', [])
            first_to = None
            for k, sg in enumerate(segs):
                if 'through' in sg and a_idx < len(arcs):
                    ar = arcs[a_idx]
                    a_idx += 1
                    live_s = _sketch_pt_to_dsl(sk, ar.startSketchPoint.geometry, plane)
                    live_e = _sketch_pt_to_dsl(sk, ar.endSketchPoint.geometry, plane)
                    if k == 0:
                        new_st, st_chg = _sync_point(ent['start'], live_s, ev)
                        if st_chg:
                            ent['start'] = new_st
                            changed = True
                    new_to, to_chg = _sync_point(sg['to'], live_e, ev)
                    if to_chg:
                        sg['to'] = new_to
                        changed = True
                    live_mid = _arc_midpoint_dsl(sk, ar, plane)
                    new_mid, mid_chg = _sync_point(sg['through'], live_mid, ev)
                    if mid_chg:
                        sg['through'] = new_mid
                        changed = True
                elif 'spline' in sg and s_idx < len(splines):
                    sp = splines[s_idx]
                    s_idx += 1
                    fpts = [_sketch_pt_to_dsl(sk, fp.geometry, plane) for fp in _items(_get(sp, 'fitPoints'))]
                    if len(fpts) >= 3:
                        if k == 0:
                            new_st, st_chg = _sync_point(ent['start'], fpts[0], ev)
                            if st_chg:
                                ent['start'] = new_st
                                changed = True
                        new_to, to_chg = _sync_point(sg['to'], fpts[-1], ev)
                        if to_chg:
                            sg['to'] = new_to
                            changed = True
                elif l_idx < len(lines):
                    ln = lines[l_idx]
                    l_idx += 1
                    live_s = _sketch_pt_to_dsl(sk, ln.startSketchPoint.geometry, plane)
                    live_e = _sketch_pt_to_dsl(sk, ln.endSketchPoint.geometry, plane)
                    if k == 0:
                        new_st, st_chg = _sync_point(ent['start'], live_s, ev)
                        if st_chg:
                            ent['start'] = new_st
                            changed = True
                    new_to, to_chg = _sync_point(sg['to'], live_e, ev)
                    if to_chg:
                        sg['to'] = new_to
                        changed = True
                first_to = sg.get('to')
            # Consume implicit closing line if present
            if ent.get('closed', True) and first_to is not None and l_idx < len(lines):
                s0 = [_eval_num(c, ev) or 0.0 for c in ent['start']]
                s1 = [_eval_num(c, ev) or 0.0 for c in segs[-1]['to']]
                if any(abs(a - b) > TOL_MM for a, b in zip(s0, s1)):
                    l_idx += 1

    # 3. Any extra curves added by the user inside this existing sketch become new entities!
    extra_entities = _curves_to_entities(
        sk, circles[c_idx:], lines[l_idx:], arcs[a_idx:], splines[s_idx:], plane, unmap
    )
    if extra_entities:
        step.setdefault('entities', []).extend(extra_entities)
        changed = True

    return changed


# ---------------------------------------------------------------- 3D feature inspection & sync

def _feature_model_params(design: Any, feat: Any) -> List[Any]:
    """Return all model parameters in `design.allParameters` created by `feat`."""
    ftok = _token(feat)
    out = []
    for p in _items(_get(design, 'allParameters')):
        by = _get(p, 'createdBy')
        if by is not None and (by is feat or (ftok and _token(by) == ftok)):
            out.append(p)
    return out


def _first_param_expr(
    feat: Any,
    mparams: List[Any],
    direct_paths: Tuple[Tuple[str, ...], ...],
    role: Optional[str] = None,
    unit: Optional[str] = None,
) -> Optional[str]:
    """Read a dimension expression from a feature's direct API properties or its model parameters."""
    for path in direct_paths:
        cur = feat
        for attr in path:
            cur = _get(cur, attr)
            if cur is None:
                break
        if cur is not None:
            if isinstance(cur, str) and cur.strip():
                return cur.strip()
            expr = _get(cur, 'expression')
            if isinstance(expr, str) and expr.strip():
                return expr.strip()

    # Check model parameters created by this feature
    for p in mparams:
        if role and str(_get(p, 'role') or '').lower() == role.lower():
            expr = _get(p, 'expression')
            if expr:
                return str(expr).strip()
    for p in mparams:
        if unit is not None and str(_get(p, 'unit') or '') == unit:
            expr = _get(p, 'expression')
            if expr:
                return str(expr).strip()
    if mparams and unit is None:
        expr = _get(mparams[0], 'expression')
        if expr:
            return str(expr).strip()
    return None


# ---------------------------------------------------------------- shared feature-agnostic sync helpers

def _slug_id(raw_name: str, default_prefix: str, taken: set) -> str:
    s = re.sub(r'[^A-Za-z0-9_]+', '_', str(raw_name or '').strip()).strip('_').lower()
    if not s or not _dsl.NAME_RE.match(s):
        s = default_prefix
    if s not in taken:
        taken.add(s)
        return s
    i = 2
    while f'{s}_{i}' in taken:
        i += 1
    res = f'{s}_{i}'
    taken.add(res)
    return res


def _infer_axis(axis_obj: Any, default: str = 'z') -> str:
    if axis_obj is None:
        return default
    name = str(_get(axis_obj, 'name') or '').strip().lower()
    if name in ('x', 'y', 'z'):
        return name
    geo = _get(axis_obj, 'geometry') or axis_obj
    d = _get(geo, 'direction') or _get(axis_obj, 'direction')
    if d is not None and hasattr(d, 'x'):
        ax, ay, az = abs(d.x), abs(d.y), abs(d.z)
        if ax >= ay and ax >= az:
            return 'x'
        if ay >= ax and ay >= az:
            return 'y'
        return 'z'
    return default


def _infer_edge_selector(feat: Any) -> str:
    """Infer a VibeShaper edge selector ('vertical', 'top', 'bottom', 'circular', 'all') from an edge feature."""
    edges = []
    for es in _items(_get(feat, 'edgeSets')):
        edges.extend(_items(_get(es, 'edges')))
    if not edges:
        edges = _items(_get(feat, 'edges'))
    if not edges:
        return 'all'

    all_circle = True
    all_vert = True
    zs = []
    body_bb = None
    for e in edges:
        if body_bb is None:
            b = _get(e, 'body')
            body_bb = _get(b, 'boundingBox') if b is not None else None
        geo = _get(e, 'geometry')
        ctype = _get(geo, 'curveType')
        # In Fusion: Line3DCurveType == 1, Circle3DCurveType == 2
        if ctype != 2 and not hasattr(geo, 'radius'):
            all_circle = False
        if ctype == 1 or (hasattr(geo, 'startPoint') and hasattr(geo, 'endPoint')):
            sp, ep = _get(geo, 'startPoint'), _get(geo, 'endPoint')
            if sp is not None and ep is not None:
                dx, dy, dz = abs(ep.x - sp.x), abs(ep.y - sp.y), abs(ep.z - sp.z)
                if dz <= max(dx, dy) * 3:
                    all_vert = False
                zs.extend([sp.z, ep.z])
            else:
                all_vert = False
        else:
            all_vert = False
            pt = _get(geo, 'center') or _get(e, 'pointOnEdge')
            if pt is not None and hasattr(pt, 'z'):
                zs.append(pt.z)

    if all_circle:
        return 'circular'
    if all_vert:
        return 'vertical'
    if zs and body_bb is not None:
        z_min, z_max = body_bb.minPoint.z, body_bb.maxPoint.z
        if all(abs(z - z_max) < 0.05 for z in zs):
            return 'top'
        if all(abs(z - z_min) < 0.05 for z in zs):
            return 'bottom'
    return 'all'


def _infer_face_normal_selector(faces: List[Any], default: str = 'all') -> str:
    """Infer 'top' or 'bottom' from face Z-normals, or `default`."""
    if not faces:
        return default
    normals_z = []
    for f in faces:
        try:
            ok, n = f.evaluator.getNormalAtPoint(f.pointOnFace)
            if ok:
                normals_z.append(n.z)
                continue
        except Exception:
            pass
        norm = _get(_get(f, 'geometry'), 'normal')
        if norm is not None and hasattr(norm, 'z'):
            normals_z.append(norm.z)
    if normals_z and len(normals_z) == len(faces):
        if all(nz > 0.8 for nz in normals_z):
            return 'top'
        if all(nz < -0.8 for nz in normals_z):
            return 'bottom'
    return default


def _sketch_from_profiles(feat: Any) -> Optional[Any]:
    prof = _get(feat, 'profile')
    if prof is None:
        return None
    if _get(prof, 'parentSketch') is not None:
        return prof.parentSketch
    for p in _items(prof):
        sk = _get(p, 'parentSketch')
        if sk is not None:
            return sk
    return None


def _extract_sketch_step(
    sk: Any,
    design: Any,
    taken_sketches: set,
    sketch_ids_by_tok: Dict[str, str],
    unmap,
) -> Optional[Dict[str, Any]]:
    tok = _token(sk)
    if tok and tok in sketch_ids_by_tok:
        return None
    plane, offset = _sketch_plane_and_offset(sk, design, unmap)
    sc = _get(sk, 'sketchCurves')
    if sc is None:
        return None
    circles = [c for c in _items(_get(sc, 'sketchCircles')) if not _get(c, 'isConstruction', False)]
    lines = [l for l in _items(_get(sc, 'sketchLines')) if not _get(l, 'isConstruction', False)]
    arcs = [a for a in _items(_get(sc, 'sketchArcs')) if not _get(a, 'isConstruction', False)]
    splines = [s for s in _items(_get(sc, 'sketchFittedSplines')) if not _get(s, 'isConstruction', False)]
    ents = _curves_to_entities(sk, circles, lines, arcs, splines, plane, unmap)
    if not ents:
        return None
    sid = _slug_id(_get(sk, 'name') or 'sketch', 'sketch', taken_sketches)
    if tok:
        sketch_ids_by_tok[tok] = sid
    sk_feat = _features.get_feature_by_fusion_kind('Sketch')
    step: Dict[str, Any] = {'op': sk_feat.op if sk_feat is not None else 'sketch', 'id': sid, 'plane': plane}
    if offset is not None:
        step['offset'] = offset
    step['entities'] = ents
    return step


# ---------------------------------------------------------------- matching & syncing a timeline unit

def _expanded_primitive_ops(step: Dict[str, Any], params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return the primitive timeline steps produced by a single DSL step (expanding shape macros)."""
    if not isinstance(step, dict):
        return []
    if _shapes.get_shape(step.get('op')) is None:
        return [step]
    try:
        expanded = _dsl.expand_shapes({'parameters': dict(params or {}), 'timeline': [copy.deepcopy(step)]})
        return list(expanded.get('timeline') or [])
    except Exception:
        return [step]


def _sync_unit_timeline(
    steps_list: List[Dict[str, Any]],
    unit_items: List[Any],
    extra_items: List[Any],
    unit_comp: Any,
    design: Any,
    params: Dict[str, Any],
    unmap,
) -> Tuple[int, int, List[str]]:
    """Sync one timeline list (`d['timeline']` or `c['timeline']`) by delegating to feature plugins.

    Returns `(edited_steps_count, added_steps_count, newly_synced_entity_tokens)`.
    """
    edited_count = 0
    added_count = 0
    new_tokens: List[str] = []

    comp_sketches = {str(_get(s, 'name') or ''): s for s in _items(_get(unit_comp, 'sketches')) if _get(s, 'name')}
    taken_sketches = set()
    taken_features = set()
    for s in steps_list:
        if not isinstance(s, dict):
            continue
        f_plug = _features.get_feature(s.get('op', ''))
        if f_plug is not None and f_plug.is_sketch:
            if s.get('id'):
                taken_sketches.add(s['id'])
        else:
            fid = f_plug.default_step_id(s) if f_plug is not None else s.get('id')
            if fid:
                taken_features.add(fid)

    sketch_ids_by_tok: Dict[str, str] = {}
    feat_ids_by_tok: Dict[str, str] = {}
    matched_tokens = set()

    # Build ordered list of non-group entities across the unit's group items and any loose items after it
    seen_ent_toks = set()
    entities_in_order = []
    for it in list(unit_items) + list(extra_items):
        if _get(it, 'isGroup', False):
            continue
        e = _get(it, 'entity')
        if e is not None:
            kname = _kind_name(e)
            if kname == 'Sketch' and str(_get(e, 'name') or '').startswith('_vibe_joints'):
                continue
            tok = _token(e)
            if tok and tok in seen_ent_toks:
                continue
            if tok:
                seen_ent_toks.add(tok)
            entities_in_order.append((it, e, kname))

    cursor = 0
    ev = _bom.Evaluator(params)

    def match_next_entity(expected_kind: str, step_id: Optional[str] = None, is_sketch: bool = False) -> Optional[Any]:
        nonlocal cursor
        if is_sketch and step_id:
            for idx in range(cursor, len(entities_in_order)):
                _it, e, k = entities_in_order[idx]
                if k == expected_kind and str(_get(e, 'name') or '') == step_id:
                    tok = _token(e)
                    if tok:
                        matched_tokens.add(tok)
                        sketch_ids_by_tok[tok] = step_id
                    cursor = idx + 1
                    return e
            if step_id in comp_sketches:
                e = comp_sketches[step_id]
                tok = _token(e)
                if tok:
                    matched_tokens.add(tok)
                    sketch_ids_by_tok[tok] = step_id
                return e
        for idx in range(cursor, len(entities_in_order)):
            _it, e, k = entities_in_order[idx]
            tok = _token(e)
            if tok and tok in matched_tokens:
                continue
            if k == expected_kind:
                if tok:
                    matched_tokens.add(tok)
                cursor = idx + 1
                return e
        return None

    def make_sync_ctx(entity: Any) -> _features.SyncContext:
        mparams = _feature_model_params(design, entity)

        def first_param(feat_obj, paths, role=None, unit=None):
            mp = mparams if feat_obj is entity else _feature_model_params(design, feat_obj)
            return _first_param_expr(feat_obj, mp, paths, role=role, unit=unit)

        def sync_mode(step_d, feat_obj, default_mode='new_body'):
            raw_op = _get(feat_obj, 'operation')
            if isinstance(raw_op, int) and raw_op in OPERATION_MODES:
                live_mode = OPERATION_MODES[raw_op]
                if live_mode != step_d.get('mode', default_mode):
                    step_d['mode'] = live_mode
                    return True
            return False

        def read_mode(feat_obj, default_mode='new_body'):
            raw_op = _get(feat_obj, 'operation')
            return OPERATION_MODES.get(raw_op, default_mode) if isinstance(raw_op, int) else default_mode

        def ensure_sketch_id(sk, out_steps):
            if sk is None:
                return None
            stok = _token(sk)
            if stok and stok in sketch_ids_by_tok:
                return sketch_ids_by_tok[stok]
            sname = str(_get(sk, 'name') or '')
            if sname in taken_sketches:
                if stok:
                    sketch_ids_by_tok[stok] = sname
                return sname
            sk_step = _extract_sketch_step(sk, design, taken_sketches, sketch_ids_by_tok, unmap)
            if sk_step is not None:
                out_steps.append(sk_step)
                return sk_step['id']
            return None

        def slug_id(raw, prefix, is_sk=False):
            return _slug_id(raw, prefix, taken_sketches if is_sk else taken_features)

        def register_id(ent_obj, fid, is_sk=False):
            t = _token(ent_obj)
            if t and fid:
                (sketch_ids_by_tok if is_sk else feat_ids_by_tok)[t] = fid

        def lookup_feature_id(ent_obj):
            t = _token(ent_obj)
            return feat_ids_by_tok.get(t) if t else None

        def consume_next_if(expected_kind):
            if cursor < len(entities_in_order) and entities_in_order[cursor][2] == expected_kind:
                return match_next_entity(expected_kind)
            return None

        return _features.SyncContext(
            design=design,
            params=params,
            ev=ev,
            unmap=unmap,
            mparams=mparams,
            get=_get,
            items=_items,
            token=_token,
            kind_name=_kind_name,
            first_param_expr=first_param,
            clean_expr=_clean_expr,
            same_expr=lambda old_v, live_e, u='mm': _same_expr_or_val(old_v, live_e, ev, u),
            sync_mode=sync_mode,
            read_mode=read_mode,
            infer_axis=_infer_axis,
            infer_edge_selector=_infer_edge_selector,
            infer_face_normal_selector=_infer_face_normal_selector,
            sketch_from_profiles=_sketch_from_profiles,
            ensure_sketch_id=ensure_sketch_id,
            slug_id=slug_id,
            register_id=register_id,
            lookup_feature_id=lookup_feature_id,
            consume_next_if=consume_next_if,
            sync_sketch=lambda st, sk: _sync_sketch_step(st, sk, design, params, unmap),
            extract_sketch=lambda sk: _extract_sketch_step(sk, design, taken_sketches, sketch_ids_by_tok, unmap),
        )

    # 1. Sync existing steps in `steps_list` via feature plugins
    for step in steps_list:
        if not isinstance(step, dict):
            continue
        op = step.get('op', '')
        if _shapes.get_shape(op) is not None:
            for prim in _expanded_primitive_ops(step, params):
                pf = _features.get_feature(prim.get('op', ''))
                if pf is None:
                    continue
                kinds = pf.sync_consume_kinds or ((pf.fusion_kind,) if pf.fusion_kind else ())
                for ki, k_name in enumerate(kinds):
                    match_next_entity(k_name, prim.get('id') if ki == len(kinds) - 1 else None, is_sketch=pf.is_sketch)
            continue

        f_plug = _features.get_feature(op)
        if f_plug is None:
            continue

        if f_plug.sync_consume_kinds:
            last_e = None
            for k_name in f_plug.sync_consume_kinds:
                last_e = match_next_entity(k_name)
            if last_e is not None:
                fid = f_plug.default_step_id(step)
                if _token(last_e) and fid:
                    feat_ids_by_tok[_token(last_e)] = fid
                if f_plug.sync_step(step, last_e, make_sync_ctx(last_e)):
                    edited_count += 1
            continue

        expected_kind = f_plug.fusion_kind
        if not expected_kind:
            continue

        e = match_next_entity(expected_kind, step.get('id'), is_sketch=f_plug.is_sketch)
        if e is None:
            continue

        tok = _token(e)
        fid = f_plug.default_step_id(step)
        if tok and fid:
            (sketch_ids_by_tok if f_plug.is_sketch else feat_ids_by_tok)[tok] = fid

        if f_plug.sync_step(step, e, make_sync_ctx(e)):
            edited_count += 1

    # 2. Extract any new manual timeline items added in or after the group for this component
    candidate_items = [it for it, _e, _k in entities_in_order[cursor:]]
    seen_item_tokens = set(matched_tokens)

    for it in candidate_items:
        if _get(it, 'isGroup', False) or _get(it, 'isSuppressed', False) or _get(it, 'isRolledBack', False):
            continue
        e = _get(it, 'entity')
        if e is None:
            continue
        tok = _token(e)
        if tok and tok in seen_item_tokens:
            continue
        if tok:
            seen_item_tokens.add(tok)
        f_plug = _features.get_feature_by_fusion_kind(_kind_name(e))
        if f_plug is None:
            continue
        new_steps = f_plug.extract_step(e, make_sync_ctx(e))
        if new_steps:
            steps_list.extend(new_steps)
            added_count += len(new_steps)
            if tok:
                new_tokens.append(tok)

    return edited_count, added_count, new_tokens


def _read_comp_finish(comp: Any) -> Tuple[Optional[str], Optional[str]]:
    """Read `(material_name, override_color_hex)` from a Fusion Component and its bodies."""
    if comp is None:
        return None, None
    mat_obj = _get(comp, 'material')
    bodies = _items(_get(comp, 'bRepBodies'))
    if mat_obj is None and bodies:
        mat_obj = _get(bodies[0], 'material')
    mat_name = str(_get(mat_obj, 'name') or '').strip() or None

    col_str = None
    for b in bodies:
        ap = _get(b, 'appearance')
        src_type = _get(b, 'appearanceSourceType')
        # OverrideAppearanceSource == 2 in Fusion 360; also accept VibeShaper-named appearances in mocks
        ap_name = str(_get(ap, 'name') or '')
        if ap is not None and (src_type == 2 or ap_name.startswith('VibeShaper ')):
            col_str = _materials.format_appearance_color(ap)
            if col_str:
                break
    return mat_name, col_str


def _sync_finish(target: Dict[str, Any], comp: Any) -> bool:
    """Sync live material/color changes from `comp` into `target` (top-level design or component spec)."""
    live_mat, live_col = _read_comp_finish(comp)
    changed = False
    if live_mat and live_mat.lower() != 'steel':
        old_mat = target.get('material')
        if not old_mat:
            target['material'] = live_mat
            changed = True
        elif old_mat.strip().lower() != live_mat.lower():
            # Don't overwrite a user's alias (e.g. "PETG" -> "PET Plastic" or "Aluminum" -> "Aluminum 6061")
            aliases = _materials.MATERIAL_ALIASES.get(_materials._norm(old_mat), ())
            if live_mat.lower() not in {a.lower() for a in aliases}:
                target['material'] = live_mat
                changed = True
    if live_col:
        old_col = target.get('color')
        if old_col is None:
            target['color'] = live_col
            changed = True
        else:
            p_old = _materials.parse_color(old_col)
            p_live = _materials.parse_color(live_col)
            if p_old is None or p_live is None or p_old[:4] != p_live[:4]:
                if str(old_col).strip().lower() != live_col.lower():
                    target['color'] = live_col
                    changed = True
    return changed


def _sync_instances(
    design: Any,
    d: Dict[str, Any],
    occ_tokens: List[str],
    target_comp: Any,
    params: Optional[Dict[str, Any]] = None,
) -> int:
    """Sync moved/grounded component occurrence state back into `d['instances']`."""
    insts = d.get('instances')
    comps = d.get('components')
    if not isinstance(insts, list) or not insts or not isinstance(comps, list):
        return 0
    ev = _bom.Evaluator(params if params is not None else (d.get('parameters') or {}))

    # Reconstruct the order in which _add_occurrences created occurrences
    ordered_insts: List[Optional[Dict[str, Any]]] = []
    for c in comps:
        cid = c.get('id')
        c_insts = [x for x in insts if x.get('component') == cid]
        ordered_insts.extend(c_insts if c_insts else [None])

    live_occs = []
    for tok in occ_tokens or ():
        e = _dsl._find_entity(design, tok)
        if e is not None:
            live_occs.append(e)
    if not live_occs and target_comp is not None:
        live_occs = _items(_get(target_comp, 'occurrences'))

    moved = 0
    for idx, inst in enumerate(ordered_insts):
        if inst is None or idx >= len(live_occs):
            break
        occ = live_occs[idx]
        changed_this = False
        tr = _get(occ, 'transform2') or _get(occ, 'transform')
        trans = _get(tr, 'translation') if tr is not None else None
        if trans is not None and hasattr(trans, 'x'):
            live_pos = [_fmt_num(trans.x * CM), _fmt_num(trans.y * CM), _fmt_num(trans.z * CM)]
            old_pos = list(inst.get('position', [0, 0, 0]))
            while len(old_pos) < 3:
                old_pos.append(0)
            pos_changed = False
            for k in range(3):
                old_v = _eval_num(old_pos[k], ev)
                if old_v is None or abs(old_v - float(live_pos[k])) > TOL_MM:
                    old_pos[k] = _fmt_mm(live_pos[k]) if live_pos[k] != 0 else 0
                    pos_changed = True
            if pos_changed:
                inst['position'] = old_pos
                changed_this = True
        live_grounded = _get(occ, 'isGrounded', None)
        if isinstance(live_grounded, bool) and live_grounded != bool(inst.get('grounded', False)):
            if live_grounded:
                inst['grounded'] = True
            else:
                inst.pop('grounded', None)
            changed_this = True
        if changed_this:
            moved += 1
    return moved


def _fmt_deg(val_rad: float) -> str:
    return f'{_fmt_num(math.degrees(float(val_rad)))} deg'


def _joint_dir_to_axis(motion: Any, dir_prop: str, custom_prop: Optional[str] = None, default: str = 'z') -> str:
    dval = _get(motion, dir_prop)
    if dval == 0:
        return 'x'
    if dval == 1:
        return 'y'
    if dval == 2:
        return 'z'
    if custom_prop:
        ent = _get(motion, custom_prop)
        ename = str(_get(ent, 'name') or '').strip().lower()
        if ename.startswith('x'):
            return 'x'
        if ename.startswith('y'):
            return 'y'
        if ename.startswith('z'):
            return 'z'
    return default


def _read_joint_limits(limits_obj: Any, unit: str) -> Optional[Dict[str, Any]]:
    if limits_obj is None:
        return None
    out: Dict[str, Any] = {}
    fmt = _fmt_deg if unit == 'deg' else (lambda v: _fmt_mm(float(v) * CM))
    if _get(limits_obj, 'isMinimumValueEnabled', False):
        v = _get(limits_obj, 'minimumValue')
        if v is not None:
            out['min'] = fmt(v)
    if _get(limits_obj, 'isMaximumValueEnabled', False):
        v = _get(limits_obj, 'maximumValue')
        if v is not None:
            out['max'] = fmt(v)
    if _get(limits_obj, 'isRestValueEnabled', False):
        v = _get(limits_obj, 'restValue')
        if v is not None:
            out['rest'] = fmt(v)
    return out or None


def _same_joint_val(old_val: Any, live_str: str, ev: _bom.Evaluator, unit: str) -> bool:
    """True when `old_val` (possibly a symbolic parameter expression like 'slider_stroke') matches `live_str`."""
    if _same_expr_or_val(old_val, live_str, ev, unit):
        return True
    try:
        old_s = str(old_val).strip()
        if unit == 'deg' and re.fullmatch(r'-?\d+(?:\.\d+)?', old_s):
            old_s = f'{old_s} deg'
        v_old = ev(old_s)
        v_live = ev(live_str)
        tol = 1e-4 if unit == 'deg' else TOL_MM
        return abs(v_old - v_live) <= tol
    except Exception:
        return False


def _sync_joint_limit_field(j_spec: Dict[str, Any], key: str, limits_obj: Any, unit: str, ev: _bom.Evaluator) -> bool:
    live = _read_joint_limits(limits_obj, unit)
    old = j_spec.get(key)
    if live is None:
        if old is not None:
            j_spec.pop(key, None)
            return True
        return False
    old_d = old if isinstance(old, dict) else {}
    updated = dict(old_d)
    changed = False
    for sub in ('min', 'max', 'rest'):
        if sub in live:
            if sub not in old_d or not _same_joint_val(old_d[sub], str(live[sub]), ev, unit):
                updated[sub] = live[sub]
                changed = True
        elif sub in old_d:
            updated.pop(sub, None)
            changed = True
    if changed:
        j_spec[key] = updated
    return changed


def _sync_joint_val_field(j_spec: Dict[str, Any], key: str, raw_val: Any, unit: str, ev: _bom.Evaluator) -> bool:
    if raw_val is None:
        return False
    live_num = math.degrees(float(raw_val)) if unit == 'deg' else float(raw_val) * CM
    live_str = _fmt_deg(raw_val) if unit == 'deg' else _fmt_mm(live_num)
    if key not in j_spec:
        if abs(live_num) > TOL_MM:
            j_spec[key] = live_str
            return True
        return False
    if not _same_joint_val(j_spec[key], live_str, ev, unit):
        j_spec[key] = live_str
        return True
    return False


def _make_joint_sync_ctx(ev: _bom.Evaluator, ref_for_occ, taken_ids: set) -> _joints.JointSyncContext:
    return _joints.JointSyncContext(
        get=_get,
        items=_items,
        ev=ev,
        ref_for_occ=ref_for_occ,
        dir_to_axis=_joint_dir_to_axis,
        read_limits=_read_joint_limits,
        sync_limit=lambda js, k, lo, u: _sync_joint_limit_field(js, k, lo, u, ev),
        sync_val=lambda js, k, rv, u: _sync_joint_val_field(js, k, rv, u, ev),
        fmt_mm=_fmt_mm,
        fmt_deg=_fmt_deg,
        fmt_num=_fmt_num,
        slug_id=lambda raw, pref: _slug_id(raw, pref, taken_ids),
        cm_scale=CM,
        tol_mm=TOL_MM,
    )


def _sync_joints(parent_comp: Any, container: Dict[str, Any], params: Dict[str, Any]) -> int:
    """Sync edited joint limits and values from `parent_comp` into `container['joints']` via joint plugins."""
    joints_dsl = container.get('joints')
    if not isinstance(joints_dsl, list) or not joints_dsl or parent_comp is None:
        return 0
    ev = _bom.Evaluator(params or {})
    jctx = _make_joint_sync_ctx(ev, lambda o: None, set())
    coll_cache: Dict[str, Tuple[List[Any], Dict[str, Any]]] = {}
    edited = 0
    for idx, j_spec in enumerate(joints_dsl):
        if not isinstance(j_spec, dict):
            continue
        jp = _joints.get_joint(str(j_spec.get('type') or '').lower())
        if jp is None:
            continue
        coll_name = jp.fusion_collection
        if coll_name not in coll_cache:
            lst = _items(_get(parent_comp, coll_name))
            coll_cache[coll_name] = (lst, {str(_get(x, 'name') or ''): x for x in lst if _get(x, 'name')})
        live_list, by_name = coll_cache[coll_name]
        live = by_name.get(j_spec.get('name') or '') or by_name.get(j_spec.get('id') or '')
        if live is None and idx < len(live_list):
            live = live_list[idx]
        if live is not None and jp.sync(j_spec, live, jctx):
            edited += 1
    return edited


def _extract_as_built_joints(parent_comp: Any, occ_ref_by_key: Dict[str, str]) -> List[Dict[str, Any]]:
    """Extract live joints from `parent_comp` into DSL `joints` dicts via registered joint plugins."""
    if parent_comp is None or not occ_ref_by_key:
        return []
    joints_out: List[Dict[str, Any]] = []
    taken_ids = set()

    def _ref_for_occ(o: Any) -> Optional[str]:
        if o is None:
            return None
        tok = _token(o)
        if tok and tok in occ_ref_by_key:
            return occ_ref_by_key[tok]
        ctx = _get(o, 'assemblyContext')
        nat = _get(o, 'nativeObject')
        if ctx is not None and nat is not None:
            parent_ref = _ref_for_occ(ctx)
            child_ref = _ref_for_occ(nat)
            if parent_ref and child_ref:
                return f'{parent_ref}/{child_ref}'
        name = str(_get(o, 'name') or '')
        if name and f'name:{name}' in occ_ref_by_key:
            return occ_ref_by_key[f'name:{name}']
        return None

    jctx = _make_joint_sync_ctx(_bom.Evaluator({}), _ref_for_occ, taken_ids)
    collections = []
    for jp in _joints.get_all_joints():
        if jp.fusion_collection not in collections:
            collections.append(jp.fusion_collection)

    for coll_name in collections:
        plugs = _joints.get_joints_for_collection(coll_name)
        for live in _items(_get(parent_comp, coll_name)):
            if _get(live, 'isSuppressed', False):
                continue
            motion = _get(live, 'jointMotion')
            if motion is not None:
                jp = _joints.get_joint_by_motion_kind(_kind_name(motion))
                candidates = [jp] if jp is not None else []
            else:
                candidates = [p for p in plugs if p.fusion_motion_kind is None]
            for jp in candidates:
                entry = jp.extract(live, jctx)
                if entry is not None:
                    jname = str(_get(live, 'name') or '').strip()
                    if jname:
                        entry.setdefault('id', _slug_id(jname, f'{jp.type}_joint', taken_ids))
                        entry.setdefault('name', jname)
                    joints_out.append(entry)
                    break
    return joints_out


def sync_version(
    design: Any,
    version: Dict[str, Any],
    occ_token: Optional[str] = None,
    other_fusion_params: Optional[set] = None,
) -> Dict[str, Any]:
    """Deterministically sync manual Fusion 360 changes back into `version` in-place.

    Inspects:
    1. User parameters changed or added in Fusion's "Change Parameters" dialog.
    2. Edited sketch entities/dimensions, offset construction planes, feature dimensions,
       operation modes, and moved component occurrences.
    3. New timeline sketches and 3D features added manually in Fusion's timeline.

    Updates `version['dsl']`, `version['param_map']`, and `version['synced_tokens']` in-place
    when the synced DSL passes validation, without rebuilding geometry in Fusion.

    Returns `{
        'ok': True,
        'changed': bool,
        'parameters': [changed_param_names],
        'edited_steps': int,
        'added_steps': int,
        'moved_instances': int,
        'summary': str,
        'dsl': updated_dsl,
    }`.
    """
    d = copy.deepcopy(version['dsl'])
    param_map = dict(version.get('param_map') or {k: k for k in d.get('parameters', {})})
    unmap = _make_unmapper(param_map)

    # 1. Sync existing user parameters
    other_set = set(other_fusion_params or ())
    changed_params = _sync_existing_parameters(design, d, param_map)
    unmap = _make_unmapper(param_map)

    # 2. Locate target component and version timeline groups
    target_occ = _dsl._find_entity(design, occ_token) if occ_token else None
    target_comp = _get(target_occ, 'component') if target_occ is not None else _get(design, 'rootComponent')
    group_name = version.get('group_name') or ''
    groups = _dsl.find_groups(design, group_name) if group_name and hasattr(design, 'timeline') else []

    # Collect timeline items inside our group(s) and loose user items after our group(s)
    tl = _get(design, 'timeline')
    all_tl_items = _items(tl)
    group_items_by_gname: Dict[str, List[Any]] = {}
    group_member_tokens = set()
    last_group_idx = -1

    for g in groups:
        gname = str(_get(g, 'name') or group_name)
        g_list = _items(g)
        group_items_by_gname.setdefault(gname, []).extend(g_list)
        last_group_idx = max(last_group_idx, _dsl._group_end_index(g))
        for it in g_list:
            tok = _token(_get(it, 'entity'))
            if tok:
                group_member_tokens.add(tok)

    # Also check items on timeline whose parentGroup belongs to `group_name`
    prefix = f'{group_name} / '
    for it in all_tl_items:
        if _get(it, 'isGroup', False):
            continue
        pgrp = _get(it, 'parentGroup')
        pname = str(_get(pgrp, 'name') or '') if pgrp is not None else ''
        if group_name and (pname == group_name or pname.startswith(prefix)):
            idx = _dsl._timeline_index(it)
            last_group_idx = max(last_group_idx, idx)
            tok = _token(_get(it, 'entity'))
            if tok and tok not in group_member_tokens:
                group_member_tokens.add(tok)
                group_items_by_gname.setdefault(pname, []).append(it)

    # Loose manual timeline items added after our group (not belonging to another VibeShaper chat)
    loose_after_items = []
    for it in all_tl_items:
        if _get(it, 'isGroup', False):
            continue
        e = _get(it, 'entity')
        tok = _token(e)
        if tok and tok in group_member_tokens:
            continue
        pgrp = _get(it, 'parentGroup')
        pname = str(_get(pgrp, 'name') or '') if pgrp is not None else ''
        if pname.startswith('VibeShaper') and pname != group_name and not pname.startswith(prefix):
            continue
        idx = _dsl._timeline_index(it)
        if last_group_idx < 0 or idx > last_group_idx or tok in set(version.get('synced_tokens') or ()):
            loose_after_items.append(it)

    edited_steps = 0
    added_steps = 0
    synced_tokens = list(version.get('synced_tokens') or [])

    def items_for_component(items_pool: List[Any], comp: Any, allow_unscoped: bool = False) -> List[Any]:
        ctok = _token(comp)
        cname = _get(comp, 'name')
        matched = []
        for it in items_pool:
            e = _get(it, 'entity')
            pc = _get(e, 'parentComponent')
            if pc is None:
                if allow_unscoped:
                    matched.append(it)
            elif (ctok and _token(pc) == ctok) or (cname and _get(pc, 'name') == cname):
                matched.append(it)
        return matched

    has_components = isinstance(d.get('components'), list) and bool(d['components'])

    # 3. Sync top-level `timeline`
    if isinstance(d.get('timeline'), list) and (d['timeline'] or not has_components):
        root_gname = f'{group_name} / Root' if has_components else group_name
        unit_in_group = group_items_by_gname.get(root_gname, [])
        if not unit_in_group and not has_components:
            for gitems in group_items_by_gname.values():
                unit_in_group.extend(gitems)
        if not unit_in_group and not groups:
            unit_in_group = items_for_component(all_tl_items, target_comp, allow_unscoped=True)
            extra = []
        else:
            extra = items_for_component(loose_after_items, target_comp, allow_unscoped=not has_components)

        ed, ad, ntoks = _sync_unit_timeline(
            d['timeline'], unit_in_group, extra, target_comp, design, d.get('parameters', {}), unmap
        )
        edited_steps += ed
        added_steps += ad
        for t in ntoks:
            if t not in synced_tokens:
                synced_tokens.append(t)
        if not has_components and _sync_finish(d, target_comp):
            edited_steps += 1

    # 4. Sync assembly `components`, `instances`, and `joints` (recursively for nested sub-assemblies)
    moved_instances = 0
    if has_components:
        def _sync_assembly(parent_comp: Any, container: Dict[str, Any], occ_tokens: List[str],
                           pool_items: Optional[List[Any]] = None, is_top: bool = True):
            nonlocal edited_steps, added_steps, moved_instances
            comps = container.get('components') or []
            raw_titles = [c.get('name') or c['id'] for c in comps]
            comp_titles = [f"{t} ({c['id']})" if raw_titles.count(t) > 1 else t for t, c in zip(raw_titles, comps)]
            occs_all = _items(_get(parent_comp, 'occurrences'))

            for c_spec, title in zip(comps, comp_titles):
                if is_top:
                    g_title = f'{group_name} / {title}'
                    c_pool = group_items_by_gname.get(g_title, [])
                else:
                    c_pool = list(pool_items or [])

                # Find the Fusion Component for this c_spec
                comp_obj = None
                want_name = c_spec.get('name') or c_spec['id']
                for o in occs_all:
                    oc = _get(o, 'component')
                    if oc is not None and _get(oc, 'name') in (want_name, title):
                        comp_obj = oc
                        break
                if comp_obj is None and is_top:
                    for it in c_pool:
                        e = _get(it, 'entity')
                        if _kind_name(e) == 'Occurrence' and _get(e, 'component') is not None:
                            comp_obj = e.component
                            break
                        pc = _get(e, 'parentComponent')
                        if pc is not None:
                            comp_obj = pc
                            break

                c_tl = c_spec.get('timeline')
                if isinstance(c_tl, list) and (c_tl or not c_spec.get('components')):
                    unit_in_group = (
                        items_for_component(c_pool, comp_obj, allow_unscoped=False)
                        if comp_obj is not None and (not is_top or c_spec.get('components'))
                        else c_pool
                    )
                    extra = items_for_component(loose_after_items, comp_obj, allow_unscoped=False) if comp_obj is not None else []
                    ed, ad, ntoks = _sync_unit_timeline(
                        c_tl, unit_in_group, extra, comp_obj, design, d.get('parameters', {}), unmap
                    )
                    edited_steps += ed
                    added_steps += ad
                    for t in ntoks:
                        if t not in synced_tokens:
                            synced_tokens.append(t)
                if comp_obj is not None and _sync_finish(c_spec, comp_obj):
                    edited_steps += 1
                if isinstance(c_spec.get('components'), list) and c_spec['components'] and comp_obj is not None:
                    _sync_assembly(comp_obj, c_spec, [], pool_items=c_pool, is_top=False)

            moved_instances += _sync_instances(design, container, occ_tokens, parent_comp, params=d.get('parameters', {}))
            edited_steps += _sync_joints(parent_comp, container, d.get('parameters', {}))

        _sync_assembly(target_comp, d, version.get('occurrences') or [], is_top=True)

    # 5. Pull any newly created user parameters referenced by the synced parameters, timeline, or instances
    added_params = _pull_referenced_user_parameters(design, d, param_map, other_set)
    for ap in added_params:
        if ap not in changed_params:
            changed_params.append(ap)
    if changed_params and d.get('parameters'):
        ordered = _toposort_parameters(d['parameters'])
        d['parameters'].clear()
        d['parameters'].update(ordered)

    changed = bool(changed_params or edited_steps or added_steps or moved_instances)
    if changed:
        _dsl.validate(copy.deepcopy(d))
        version['dsl'] = d
        version['param_map'] = param_map
        if synced_tokens:
            version['synced_tokens'] = synced_tokens

    parts = []
    if changed_params:
        parts.append(f"{len(changed_params)} parameter{'s' if len(changed_params) != 1 else ''}")
    if edited_steps:
        parts.append(f"{edited_steps} edited step{'s' if edited_steps != 1 else ''}")
    if added_steps:
        parts.append(f"{added_steps} new step{'s' if added_steps != 1 else ''}")
    if moved_instances:
        parts.append(f"{moved_instances} moved component{'s' if moved_instances != 1 else ''}")
    summary = ('Synced ' + ', '.join(parts)) if parts else 'DSL is already in sync with Fusion 360'

    return {
        'ok': True,
        'changed': changed,
        'parameters': changed_params,
        'edited_steps': edited_steps,
        'added_steps': added_steps,
        'moved_instances': moved_instances,
        'summary': summary,
        'dsl': version['dsl'],
    }


def _resolve_import_target(design: Any, target_entity: Any = None) -> Tuple[Any, Optional[Any]]:
    """Resolve `target_entity` (Occurrence, Component, BRepBody, Face, Sketch, Feature, or None)
    into `(target_component, target_occurrence_or_None)`."""
    root = _get(design, 'rootComponent')
    if target_entity is None or root is None:
        return root, None

    kind = _kind_name(target_entity)
    if kind == 'Occurrence':
        return _get(target_entity, 'component') or root, target_entity

    if kind == 'Component':
        if target_entity is root or (_token(target_entity) and _token(target_entity) == _token(root)):
            return root, None
        occs = _items(_get(root, 'allOccurrences')) or _items(_get(root, 'occurrences'))
        for o in occs:
            oc = _get(o, 'component')
            if oc is target_entity or (_token(oc) and _token(oc) == _token(target_entity)):
                return target_entity, o
        return target_entity, None

    # Body, Face, Edge, Sketch, or Feature: check assemblyContext first, then parentComponent
    asm_ctx = _get(target_entity, 'assemblyContext')
    if asm_ctx is not None and _kind_name(asm_ctx) == 'Occurrence':
        return _get(asm_ctx, 'component') or root, asm_ctx

    pc = _get(target_entity, 'parentComponent')
    if pc is None:
        body = _get(target_entity, 'body')
        if body is not None:
            asm_ctx = _get(body, 'assemblyContext')
            if asm_ctx is not None and _kind_name(asm_ctx) == 'Occurrence':
                return _get(asm_ctx, 'component') or root, asm_ctx
            pc = _get(body, 'parentComponent')

    if pc is not None and pc is not root and (_token(pc) != _token(root) or _get(pc, 'name') != _get(root, 'name')):
        return _resolve_import_target(design, pc)

    return root, None


def import_design(
    design: Any,
    target_entity: Any = None,
    other_fusion_params: Optional[set] = None,
    other_occ_tokens: Optional[set] = None,
) -> Dict[str, Any]:
    """Deterministically import an existing Fusion 360 component or timeline into a VibeShaper JSON DSL.

    Does not rebuild or duplicate geometry: returns the extracted DSL alongside the entity tokens
    (`synced_tokens`, `occurrences`, `occ_token`, `placement`, `param_map`) so a chat can adopt the
    live Fusion geometry in-place as `v1`.
    """
    if design is None:
        raise ValueError('No Fusion 360 design is open.')

    root = _get(design, 'rootComponent')
    target_comp, target_occ = _resolve_import_target(design, target_entity)
    if target_comp is None:
        raise ValueError('Could not find a component to import.')

    is_root = target_occ is None and (
        target_comp is root or (_token(target_comp) and _token(target_comp) == _token(root))
    )
    raw_title = (
        _get(target_comp, 'name')
        if not is_root
        else (_get(_get(design, 'parentDocument'), 'name') or _get(root, 'name') or 'imported_part')
    )
    part_name = _slug_id(raw_title or 'imported_part', 'imported_part', set())

    tl = _get(design, 'timeline')
    all_tl_items = _items(tl)
    unmap = lambda s: str(s).strip() if s is not None else ''

    def extract_for_comp(comp: Any, allow_unscoped: bool = False) -> Tuple[List[Dict[str, Any]], List[str]]:
        ctok = _token(comp)
        cname = _get(comp, 'name')
        comp_items = []
        for it in all_tl_items:
            if _get(it, 'isGroup', False) or _get(it, 'isSuppressed', False) or _get(it, 'isRolledBack', False):
                continue
            pgrp = _get(it, 'parentGroup')
            pname = str(_get(pgrp, 'name') or '') if pgrp is not None else ''
            if pname.startswith('VibeShaper'):
                continue
            e = _get(it, 'entity')
            if e is None:
                continue
            pc = _get(e, 'parentComponent')
            if pc is None:
                if allow_unscoped:
                    comp_items.append(it)
            elif (ctok and _token(pc) == ctok) or (cname and _get(pc, 'name') == cname):
                comp_items.append(it)

        steps: List[Dict[str, Any]] = []
        _ed, _ad, ntoks = _sync_unit_timeline(steps, [], comp_items, comp, design, {}, unmap)
        return steps, ntoks

    top_steps, synced_tokens = extract_for_comp(target_comp, allow_unscoped=is_root)

    # Recursively extract child occurrences, nested sub-assemblies, and as-built joints
    occ_tokens: List[str] = []
    skip_occs = set(other_occ_tokens or ())

    def extract_assembly(parent_comp: Any, depth: int = 0) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, str]]:
        if depth > _dsl.MAX_ASSEMBLY_DEPTH:
            return [], [], [], {}
        comps_out: List[Dict[str, Any]] = []
        insts_out: List[Dict[str, Any]] = []
        taken_comp_ids = set()
        taken_inst_ids = set()
        comp_id_by_key: Dict[str, str] = {}
        child_refs_by_ckey: Dict[str, Dict[str, str]] = {}
        occ_ref_by_key: Dict[str, str] = {}

        for o in _items(_get(parent_comp, 'occurrences')):
            otok = _token(o)
            if depth == 0 and otok and otok in skip_occs:
                continue
            oc = _get(o, 'component')
            if oc is None:
                continue
            ckey = _token(oc) or str(_get(oc, 'name') or id(oc))
            if ckey not in comp_id_by_key:
                c_steps, c_toks = extract_for_comp(oc, allow_unscoped=False)
                sub_comps, sub_insts, sub_joints, sub_ref_map = extract_assembly(oc, depth=depth + 1)
                if not c_steps and not sub_comps:
                    continue
                cid = _slug_id(_get(oc, 'name') or 'part', 'part', taken_comp_ids)
                comp_id_by_key[ckey] = cid
                child_refs_by_ckey[ckey] = sub_ref_map
                c_entry: Dict[str, Any] = {
                    'id': cid,
                    'name': str(_get(oc, 'name') or cid),
                }
                if c_steps:
                    c_entry['timeline'] = c_steps
                if sub_comps:
                    c_entry['components'] = sub_comps
                    if sub_insts:
                        c_entry['instances'] = sub_insts
                    if sub_joints:
                        c_entry['joints'] = sub_joints
                comps_out.append(c_entry)
                for t in c_toks:
                    if t not in synced_tokens:
                        synced_tokens.append(t)
            cid = comp_id_by_key[ckey]
            tr = _get(o, 'transform2') or _get(o, 'transform')
            trans = _get(tr, 'translation') if tr is not None else None
            pos: List[Any] = [0, 0, 0]
            if trans is not None and hasattr(trans, 'x'):
                vals = [_fmt_num(trans.x * CM), _fmt_num(trans.y * CM), _fmt_num(trans.z * CM)]
                pos = [_fmt_mm(v) if v != 0 else 0 for v in vals]
            iid = _slug_id(_get(o, 'name') or cid, cid, taken_inst_ids)
            inst_entry: Dict[str, Any] = {'id': iid, 'component': cid, 'position': pos}
            if bool(_get(o, 'isGrounded', False)):
                inst_entry['grounded'] = True
            insts_out.append(inst_entry)
            if otok:
                occ_ref_by_key[otok] = iid
                if depth == 0:
                    occ_tokens.append(otok)
            oname = str(_get(o, 'name') or '')
            if oname:
                occ_ref_by_key[f'name:{oname}'] = iid
            for sub_k, sub_ref in child_refs_by_ckey.get(ckey, {}).items():
                occ_ref_by_key.setdefault(sub_k, sub_ref)

        joints_out = _extract_as_built_joints(parent_comp, occ_ref_by_key) if comps_out else []
        return comps_out, insts_out, joints_out, occ_ref_by_key

    components_dsl, instances_dsl, joints_dsl, _top_refs = extract_assembly(target_comp, depth=0)

    if not top_steps and not components_dsl:
        target_label = _get(target_comp, 'name') or 'design'
        raise ValueError(f'No supported parametric timeline features found in "{target_label}" to import.')

    # Collect user parameters from design.userParameters
    user_params = _get(design, 'userParameters')
    all_user_params: Dict[str, str] = {}
    for p in _items(user_params):
        pname = _get(p, 'name')
        pexpr = _get(p, 'expression')
        if pname and pexpr is not None and _dsl.NAME_RE.match(str(pname)):
            all_user_params[str(pname)] = str(pexpr).strip()

    # Include any parameter referenced by the imported steps/instances/joints (plus transitive dependencies),
    # and any user parameter not owned by another VibeShaper chat.
    other_set = set(other_fusion_params or ())
    blob = repr(top_steps) + repr(components_dsl) + repr(instances_dsl) + repr(joints_dsl)
    referenced = {w for w in re.findall(r'[A-Za-z_]\w*', blob) if w in all_user_params}
    todo = list(referenced)
    while todo:
        cur = todo.pop()
        for dep in re.findall(r'[A-Za-z_]\w*', all_user_params.get(cur, '')):
            if dep in all_user_params and dep not in referenced:
                referenced.add(dep)
                todo.append(dep)

    selected_params = {
        k: v for k, v in all_user_params.items()
        if k in referenced or (is_root and k not in other_set)
    }
    selected_params = _toposort_parameters(selected_params)

    d: Dict[str, Any] = {'name': part_name, 'parameters': selected_params}
    if not components_dsl:
        imp_mat, imp_col = _read_comp_finish(target_comp)
        if imp_mat and imp_mat.lower() != 'steel':
            d['material'] = imp_mat
        if imp_col:
            d['color'] = imp_col
    if top_steps or not components_dsl:
        d['timeline'] = top_steps
    if components_dsl:
        d['components'] = components_dsl
        d['instances'] = instances_dsl
        if joints_dsl:
            d['joints'] = joints_dsl

    _dsl.validate(copy.deepcopy(d))

    occ_tok = _token(target_occ) if target_occ is not None else None
    comp_label = str(_get(target_comp, 'name') or part_name)
    placement = (
        {'mode': 'component', 'label': comp_label}
        if target_occ is not None
        else {'mode': 'new_body', 'label': None}
    )
    feature_count = _dsl.count_steps(d)

    return {
        'ok': True,
        'title': comp_label if not is_root else str(raw_title or part_name),
        'dsl': d,
        'param_map': {k: k for k in selected_params},
        'feature_count': feature_count,
        'placement': placement,
        'occ_token': occ_tok,
        'occurrences': occ_tokens,
        'synced_tokens': synced_tokens,
        'summary': f'Imported {feature_count} step{"s" if feature_count != 1 else ""} and {len(selected_params)} parameter{"s" if len(selected_params) != 1 else ""}',
    }
