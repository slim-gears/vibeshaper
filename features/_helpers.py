"""Shared geometry selectors, validation checks, and sketch point-placement helpers."""
from .base import AXES, JS_AXIS, JS_LEN, PLANES

EDGE_SELECTORS = ('vertical', 'top', 'bottom', 'circular', 'all')
FACE_SELECTORS = ('top', 'bottom', 'none', 'all')
FACE_SURFACE_FILTERS = ('plane', 'cylinder', 'cone', 'sphere', 'torus', 'nurbs', 'non_planar', 'flanks')
FACE_NORMALS = ('+x', '-x', '+y', '-y', '+z', '-z')
FEATURE_FACE_SETS = {'all': 'faces', 'side': 'sideFaces', 'start': 'startFaces', 'end': 'endFaces'}
EDGE_SELECTOR_KEYS = ('feature', 'faces', 'exclude', 'type', 'at', 'direction', 'on')
FACE_SELECTOR_KEYS = ('feature', 'faces', 'exclude', 'surface', 'normal', 'at')

JS_EDGES = {'anyOf': [
    {'enum': list(EDGE_SELECTORS)},
    {'type': 'object', 'properties': {
        'feature': {'type': 'string'},
        'faces': {'enum': list(FEATURE_FACE_SETS)},
        'exclude': {'type': ['string', 'array'], 'items': {'type': 'string'}},
        'type': {'enum': ['circle', 'line']},
        'at': {'enum': ['top', 'bottom']},
        'direction': JS_AXIS,
        'on': {'type': 'string'},
    }},
]}

JS_FACES = {'anyOf': [
    {'enum': list(FACE_SELECTORS)},
    {'type': 'object', 'properties': {
        'feature': {'type': 'string'},
        'faces': {'enum': list(FEATURE_FACE_SETS)},
        'exclude': {'type': ['string', 'array'], 'items': {'type': 'string'}},
        'surface': {'enum': list(FACE_SURFACE_FILTERS)},
        'normal': {'enum': list(FACE_NORMALS)},
        'at': {'enum': ['top', 'bottom']},
    }},
]}

JS_PLANE_OR_FACE = {'anyOf': [
    {'enum': list(PLANES) + [s for s in FACE_SELECTORS if s not in ('none', 'all')]},
    JS_FACES['anyOf'][1],
]}

PROFILE_SHORTCUTS = ('all', 'largest', 'smallest')
PROFILE_SELECTOR_KEYS = ('include', 'within', 'exclude', 'at')

JS_PROFILES = {'anyOf': [
    {'type': 'string'},
    {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1},
    {'type': 'object', 'properties': {
        'include': {'type': ['string', 'array'], 'items': {'type': 'string'}},
        'within': {'type': ['string', 'array'], 'items': {'type': 'string'}},
        'exclude': {'type': ['string', 'array'], 'items': {'type': 'string'}},
        'at': {'anyOf': [
            {'type': 'array', 'items': JS_LEN, 'minItems': 2, 'maxItems': 2},
            {'type': 'array', 'items': {'type': 'array', 'items': JS_LEN, 'minItems': 2, 'maxItems': 2}, 'minItems': 1},
        ]},
    }},
]}

EPS = 1e-7  # cm


def need(obj, where, *keys):
    if not isinstance(obj, dict):
        raise ValueError(f'{where}: must be an object')
    missing = [k for k in keys if k not in obj]
    if missing:
        raise ValueError(f'{where}: missing {", ".join(missing)}')


def xy(v, where):
    if not (isinstance(v, list) and len(v) == 2 and all(isinstance(x, (str, int, float)) and not isinstance(x, bool) for x in v)):
        raise ValueError(f'{where}: point must be [x, y]')


def pt2or3(v, where):
    if not (isinstance(v, list) and len(v) in (2, 3) and all(isinstance(x, (str, int, float)) and not isinstance(x, bool) for x in v)):
        raise ValueError(f'{where}: point must be [x, y] or [x, y, z]')


def coord_pt(ctx, p):
    """Convert a 2D [a, b] or 3D [x, y, z] DSL point into a sketch Point3D."""
    return ctx.pt(*(ctx.cm(c) for c in p))


def same_pt(ctx, a, b):
    if len(a) != len(b):
        return False
    return all(abs(ctx.cm(x) - ctx.cm(y)) < EPS for x, y in zip(a, b))


def check_edges(edges, where, features, sketches=()):
    if isinstance(edges, str):
        if edges not in EDGE_SELECTORS:
            raise ValueError(f'{where}: edge selector must be one of {EDGE_SELECTORS} or an object')
        return
    if not isinstance(edges, dict):
        raise ValueError(f'{where}: edges must be a string or an object')
    extra = [k for k in edges if k not in EDGE_SELECTOR_KEYS]
    if extra:
        raise ValueError(f'{where}: unknown edge selector keys {extra}; allowed: {EDGE_SELECTOR_KEYS}')
    excl = edges.get('exclude', [])
    refs = ([edges['feature']] if 'feature' in edges else []) + ([excl] if isinstance(excl, str) else list(excl))
    for fid in refs:
        if fid not in features:
            raise ValueError(f'{where}: edges refer to feature {fid!r}, which is not defined earlier')
    if 'on' in edges and edges['on'] not in sketches:
        raise ValueError(f'{where}: edges.on refers to sketch {edges["on"]!r}, which is not defined earlier')
    if edges.get('faces', 'all') not in FEATURE_FACE_SETS:
        raise ValueError(f'{where}: edges.faces must be one of {tuple(FEATURE_FACE_SETS)}')
    if 'faces' in edges and 'feature' not in edges:
        raise ValueError(f'{where}: edges.faces needs edges.feature')
    if edges.get('type', 'circle') not in ('circle', 'line'):
        raise ValueError(f'{where}: edges.type must be "circle" or "line"')
    if edges.get('at', 'top') not in ('top', 'bottom'):
        raise ValueError(f'{where}: edges.at must be "top" or "bottom"')
    if edges.get('direction', 'z') not in AXES:
        raise ValueError(f'{where}: edges.direction must be one of {AXES}')


def check_faces(faces, where, features, allow_none=False):
    allowed_str = FACE_SELECTORS if allow_none else tuple(s for s in FACE_SELECTORS if s != 'none')
    if isinstance(faces, str):
        if faces not in allowed_str:
            raise ValueError(f'{where}: face selector must be one of {allowed_str} or an object')
        return
    if not isinstance(faces, dict):
        raise ValueError(f'{where}: faces must be a string or an object')
    extra = [k for k in faces if k not in FACE_SELECTOR_KEYS]
    if extra:
        raise ValueError(f'{where}: unknown face selector keys {extra}; allowed: {FACE_SELECTOR_KEYS}')
    excl = faces.get('exclude', [])
    refs = ([faces['feature']] if 'feature' in faces else []) + ([excl] if isinstance(excl, str) else list(excl))
    for fid in refs:
        if fid not in features:
            raise ValueError(f'{where}: faces refer to feature {fid!r}, which is not defined earlier')
    if faces.get('faces', 'all') not in FEATURE_FACE_SETS:
        raise ValueError(f'{where}: faces.faces must be one of {tuple(FEATURE_FACE_SETS)}')
    if 'faces' in faces and 'feature' not in faces:
        raise ValueError(f'{where}: faces.faces needs faces.feature')
    if 'surface' in faces and faces['surface'] not in FACE_SURFACE_FILTERS:
        raise ValueError(f'{where}: faces.surface must be one of {FACE_SURFACE_FILTERS}')
    if 'normal' in faces and str(faces['normal']).lower() not in FACE_NORMALS:
        raise ValueError(f'{where}: faces.normal must be one of {FACE_NORMALS}')
    if 'at' in faces and faces['at'] not in ('top', 'bottom'):
        raise ValueError(f'{where}: faces.at must be "top" or "bottom"')


def check_plane_or_face(spec, where, features, field='plane'):
    """Validate a base plane ("xy"|"xz"|"yz") or single-target face selector."""
    if isinstance(spec, str) and spec.lower() in PLANES:
        return
    if spec == 'all':
        raise ValueError(f'{where}: {field} cannot be "all"; specify a base plane or single face selector')
    check_faces(spec, f'{where}.{field}', features, allow_none=False)


def check_profiles(sel, where, ent_ids):
    """Validate a sketch profile selector (`profiles`) against the entity IDs defined in the sketch."""
    if sel is None or sel in PROFILE_SHORTCUTS:
        return
    if isinstance(sel, str):
        if sel not in ent_ids:
            raise ValueError(
                f'{where}: profiles refers to unknown sketch entity {sel!r}; '
                f'give the sketch entity an "id" or use one of {PROFILE_SHORTCUTS}'
            )
        return
    if isinstance(sel, list):
        if not sel:
            raise ValueError(f'{where}: profiles list must not be empty')
        for item in sel:
            if not isinstance(item, str) or item not in ent_ids:
                raise ValueError(f'{where}: profiles refers to unknown sketch entity {item!r}')
        return
    if isinstance(sel, dict):
        extra = [k for k in sel if k not in PROFILE_SELECTOR_KEYS]
        if extra:
            raise ValueError(f'{where}: unknown profiles keys {extra}; allowed: {PROFILE_SELECTOR_KEYS}')
        if not any(k in sel for k in ('include', 'within', 'at')):
            raise ValueError(f'{where}: profiles object needs at least one of "include", "within", or "at"')
        for key in ('include', 'within', 'exclude'):
            if key in sel:
                vals = [sel[key]] if isinstance(sel[key], str) else sel[key]
                if not isinstance(vals, list) or not vals:
                    raise ValueError(f'{where}: profiles.{key} must be an entity id or non-empty list of ids')
                for eid in vals:
                    if not isinstance(eid, str) or eid not in ent_ids:
                        raise ValueError(f'{where}: profiles.{key} refers to unknown sketch entity {eid!r}')
        if 'at' in sel:
            at = sel['at']
            if isinstance(at, list) and len(at) == 2 and all(isinstance(x, (str, int, float)) and not isinstance(x, bool) for x in at):
                pass
            elif isinstance(at, list) and at and all(isinstance(p, list) for p in at):
                for j, p in enumerate(at):
                    xy(p, f'{where}.profiles.at[{j}]')
            else:
                raise ValueError(f'{where}: profiles.at must be [x, y] or [[x, y], ...]')
        return
    raise ValueError(f'{where}: profiles must be "all", "largest", "smallest", an entity id, a list of ids, or an object')


def profile_needs_live_sketch(sel):
    """True when `profiles` selector requires live sketch entity/coord maps (entity IDs, within/exclude, or at)."""
    if sel is None:
        return False
    return not (isinstance(sel, str) and sel in PROFILE_SHORTCUTS)


def get_body(root, target, features):
    if target:
        for k in range(root.bRepBodies.count):
            b = root.bRepBodies.item(k)
            if b.name == target:
                return b
        if target in features:
            f = features[target]
            if hasattr(f, 'bodies') and f.bodies.count > 0:
                return f.bodies.item(0)
        raise ValueError(f"target body/feature {target!r} not found")
    if root.bRepBodies.count == 0:
        raise ValueError("no solid bodies found in design")
    return root.bRepBodies.item(root.bRepBodies.count - 1)


def own_bodies(inp, comp, mode):
    """Let a join, cut or intersect change only the bodies of the component whose timeline it is in.
    Fusion otherwise applies it to every body it touches, including other components' parts placed
    against this one (a carriage's channel cut would cut its rail)."""
    if mode in ('join', 'cut', 'intersect'):
        bodies = [comp.bRepBodies.item(k) for k in range(comp.bRepBodies.count)]
        if bodies:
            inp.participantBodies = bodies
    return inp


def feature_faces(features, fid, which='all'):
    """Faces a named step produced, as they are now (later steps may have split them)."""
    if not features or fid not in features:
        raise ValueError(f'edge selector: unknown feature {fid!r}')
    coll = getattr(features[fid], FEATURE_FACE_SETS[which], None)
    if coll is None:
        raise ValueError(f'edge selector: feature {fid!r} has no {which} faces')
    return [coll.item(k) for k in range(coll.count)]


def feature_edges(features, sel):
    """Edges of the faces made by sel['feature'], minus those touching sel['exclude'] faces."""
    edges = []
    for face in feature_faces(features, sel['feature'], sel.get('faces', 'all')):
        for k in range(face.edges.count):
            e = face.edges.item(k)
            if not any(e == x for x in edges):  # Fusion objects compare by entity, not identity
                edges.append(e)
    excl = sel.get('exclude') or []
    for fid in [excl] if isinstance(excl, str) else excl:
        bad = feature_faces(features, fid)
        edges = [e for e in edges
                 if not any(f == b for f in (e.faces.item(k) for k in range(e.faces.count)) for b in bad)]
    return edges


def edge_on_sketch_plane(edge, sk, tol=1e-4):
    """True when the edge lies in the sketch's plane (checked at its ends, a middle point and,
    for arcs and circles, the center)."""
    o, xd, yd = sk.origin, sk.xDirection, sk.yDirection
    n = (xd.y * yd.z - xd.z * yd.y, xd.z * yd.x - xd.x * yd.z, xd.x * yd.y - xd.y * yd.x)
    pts = [edge.pointOnEdge]
    for v in ('startVertex', 'endVertex'):
        vert = getattr(edge, v, None)
        if vert is not None:
            pts.append(vert.geometry)
    if hasattr(edge.geometry, 'center'):
        pts.append(edge.geometry.center)
    return all(abs((p.x - o.x) * n[0] + (p.y - o.y) * n[1] + (p.z - o.z) * n[2]) < tol for p in pts)


def select_edges(body, sel, features=None, sketches=None):
    import adsk.core
    if isinstance(sel, str):
        if sel == 'vertical':
            sel = {'direction': 'z'}
        elif sel == 'top':
            sel = {'at': 'top'}
        elif sel == 'bottom':
            sel = {'at': 'bottom'}
        elif sel == 'circular':
            sel = {'type': 'circle'}
        elif sel == 'all':
            sel = {}
        else:
            raise ValueError(f"unknown edge selector '{sel}'")
    elif not isinstance(sel, dict):
        raise ValueError("edge selector must be a string or object")

    matched = []
    bb = body.boundingBox
    z_max, z_min = bb.maxPoint.z, bb.minPoint.z
    tol = 0.05  # 0.5 mm in cm

    if 'feature' in sel:
        candidates = feature_edges(features, sel)
    else:
        candidates = [body.edges.item(k) for k in range(body.edges.count)]
    if 'on' in sel:
        if not sketches or sel['on'] not in sketches:
            raise ValueError(f"edge selector: unknown sketch {sel['on']!r}")
        candidates = [e for e in candidates if edge_on_sketch_plane(e, sketches[sel['on']])]

    for edge in candidates:
        geo = edge.geometry

        if sel.get('type') == 'circle':
            if geo.curveType != adsk.core.Curve3DTypes.Circle3DCurveType:
                continue
        elif sel.get('type') == 'line':
            if geo.curveType != adsk.core.Curve3DTypes.Line3DCurveType:
                continue

        if 'direction' in sel:
            if geo.curveType != adsk.core.Curve3DTypes.Line3DCurveType:
                continue
            if hasattr(geo, 'asInfiniteLine'):
                dir_vec = geo.asInfiniteLine().direction
            elif hasattr(geo, 'startPoint') and hasattr(geo, 'endPoint'):
                dir_vec = geo.startPoint.vectorTo(geo.endPoint)
                dir_vec.normalize()
            else:
                dir_vec = getattr(geo, 'direction', None)
            if not dir_vec:
                continue
            val = abs(getattr(dir_vec, sel['direction'].lower(), 0))
            if val < 0.9:
                continue

        if 'at' in sel:
            at = sel['at'].lower()
            target_z = z_max if at == 'top' else z_min
            if hasattr(geo, 'startPoint') and hasattr(geo, 'endPoint'):
                if abs(geo.startPoint.z - target_z) > tol or abs(geo.endPoint.z - target_z) > tol:
                    continue
            else:
                z_val = geo.center.z if hasattr(geo, 'center') else edge.pointOnEdge.z
                if abs(z_val - target_z) > tol:
                    continue

        matched.append(edge)
    return matched


def _surface_type_code(face):
    geo = getattr(face, 'geometry', None)
    return getattr(geo, 'surfaceType', None)


def _surface_constants():
    try:
        import adsk.core
        st = adsk.core.SurfaceTypes
        return {
            'plane': getattr(st, 'PlaneSurfaceType', 0),
            'cylinder': getattr(st, 'CylinderSurfaceType', 1),
            'cone': getattr(st, 'ConeSurfaceType', 2),
            'sphere': getattr(st, 'SphereSurfaceType', 3),
            'torus': getattr(st, 'TorusSurfaceType', 4),
            'nurbs': getattr(st, 'NurbsSurfaceType', 7),
        }
    except Exception:
        return {'plane': 0, 'cylinder': 1, 'cone': 2, 'sphere': 3, 'torus': 4, 'nurbs': 7}


def _match_surface(face, surface_filter, st_map):
    code = _surface_type_code(face)
    if surface_filter == 'non_planar':
        return code != st_map['plane']
    if surface_filter == 'flanks':
        return code not in (st_map['plane'], st_map['cylinder'])
    return code == st_map.get(surface_filter)


def select_faces(body, sel, features=None):
    if isinstance(sel, str):
        if sel == 'top':
            sel = {'normal': '+z'}
        elif sel == 'bottom':
            sel = {'normal': '-z'}
        elif sel == 'none':
            return []
        elif sel == 'all':
            return [body.faces.item(k) for k in range(body.faces.count)]
        else:
            raise ValueError(f"unknown face selector '{sel}'")
    elif not isinstance(sel, dict):
        raise ValueError("face selector must be a string or object")

    if 'feature' in sel:
        candidates = feature_faces(features, sel['feature'], sel.get('faces', 'all'))
    else:
        candidates = [body.faces.item(k) for k in range(body.faces.count)]

    excl = sel.get('exclude') or []
    for fid in [excl] if isinstance(excl, str) else excl:
        bad = feature_faces(features, fid)
        candidates = [f for f in candidates if not any(f == b for b in bad)]

    st_map = _surface_constants()
    surf = sel.get('surface')
    if surf:
        candidates = [f for f in candidates if _match_surface(f, surf, st_map)]

    norm_spec = str(sel.get('normal') or '').lower()
    if norm_spec:
        matched = []
        for face in candidates:
            if _surface_type_code(face) != st_map['plane']:
                continue
            try:
                _, normal = face.evaluator.getNormalAtPoint(face.pointOnFace)
            except Exception:
                normal = face.geometry.normal

            match = (
                (norm_spec == '+z' and normal.z > 0.8)
                or (norm_spec == '-z' and normal.z < -0.8)
                or (norm_spec == '+x' and normal.x > 0.8)
                or (norm_spec == '-x' and normal.x < -0.8)
                or (norm_spec == '+y' and normal.y > 0.8)
                or (norm_spec == '-y' and normal.y < -0.8)
            )
            if match:
                matched.append(face)
    else:
        matched = list(candidates)

    at = sel.get('at')
    if norm_spec == '+z' and len(matched) > 1 and (at or 'top') == 'top':
        max_z = max(f.boundingBox.maxPoint.z for f in matched)
        matched = [f for f in matched if abs(f.boundingBox.maxPoint.z - max_z) < 0.05]
    elif norm_spec == '-z' and len(matched) > 1 and (at or 'bottom') == 'bottom':
        min_z = min(f.boundingBox.minPoint.z for f in matched)
        matched = [f for f in matched if abs(f.boundingBox.minPoint.z - min_z) < 0.05]
    elif not norm_spec and at in ('top', 'bottom') and len(matched) > 1:
        if at == 'top':
            max_z = max(f.boundingBox.maxPoint.z for f in matched)
            matched = [f for f in matched if abs(f.boundingBox.maxPoint.z - max_z) < 0.05]
        else:
            min_z = min(f.boundingBox.minPoint.z for f in matched)
            matched = [f for f in matched if abs(f.boundingBox.minPoint.z - min_z) < 0.05]

    return matched


def face_normal(face):
    """Return unit normal (nx, ny, nz) of a face, or None if unavailable."""
    normal = None
    try:
        ev = getattr(face, 'evaluator', None)
        pt = getattr(face, 'pointOnFace', None)
        if ev is not None and pt is not None:
            _, normal = ev.getNormalAtPoint(pt)
    except Exception:
        normal = None
    if normal is None:
        normal = getattr(getattr(face, 'geometry', None), 'normal', None)
    if normal is None:
        return None
    nx, ny, nz = float(normal.x), float(normal.y), float(normal.z)
    mag = (nx * nx + ny * ny + nz * nz) ** 0.5
    if mag < 1e-9:
        return None
    return (nx / mag, ny / mag, nz / mag)


def _face_plane_sig(face, st_map):
    """Return canonical (nx, ny, nz, d) for a planar face (sign-normalized), or None."""
    if _surface_type_code(face) != st_map['plane']:
        return None
    n = face_normal(face)
    if n is None:
        return None
    pt = getattr(face, 'pointOnFace', None) or getattr(getattr(face, 'geometry', None), 'origin', None)
    if pt is None:
        return None
    nx, ny, nz = n
    d = nx * float(pt.x) + ny * float(pt.y) + nz * float(pt.z)
    # Canonicalize sign so opposing normals of coplanar faces still compare equal
    for c in (nx, ny, nz):
        if abs(c) > 1e-6:
            if c < 0:
                nx, ny, nz, d = -nx, -ny, -nz, -d
            break
    return (nx, ny, nz, d)


def axis_plane_from_normal(n):
    """Map an axis-aligned normal (nx, ny, nz) to 'xy'|'xz'|'yz', or None if tilted."""
    if n is None:
        return None
    nx, ny, nz = abs(n[0]), abs(n[1]), abs(n[2])
    if nz > 0.99:
        return 'xy'
    if ny > 0.99:
        return 'xz'
    if nx > 0.99:
        return 'yz'
    return None


def resolve_plane_or_face(spec, ctx, target=None, planar_only=False, field='to'):
    """Resolve a base plane ('xy'|'xz'|'yz') or face selector into a single Fusion plane/face entity."""
    if isinstance(spec, str) and spec.lower() in ctx.base_planes:
        return ctx.base_planes[spec.lower()]
    need_body = not (isinstance(spec, dict) and 'feature' in spec)
    body = get_body(ctx.root, target, ctx.features) if (need_body or target) else None
    faces = select_faces(body, spec, ctx.features)
    st_map = _surface_constants()
    if planar_only:
        faces = [f for f in faces if _surface_type_code(f) == st_map['plane']]
    if not faces:
        kind = 'planar face' if planar_only else 'face'
        raise ValueError(f'{field}: no {kind} matched selector {spec!r}')
    if len(faces) == 1:
        return faces[0]
    # Allow split coplanar planar faces (e.g. a top face split by a groove) by picking the largest piece.
    sigs = [_face_plane_sig(f, st_map) for f in faces]
    if all(s is not None for s in sigs):
        s0 = sigs[0]
        if all(
            abs(s[0] - s0[0]) < 1e-3 and abs(s[1] - s0[1]) < 1e-3
            and abs(s[2] - s0[2]) < 1e-3 and abs(s[3] - s0[3]) < 1e-3
            for s in sigs[1:]
        ):
            return max(faces, key=lambda f: float(getattr(f, 'area', 0) or 0))
    raise ValueError(
        f'{field}: selector {spec!r} matched {len(faces)} distinct faces; '
        f'narrow it with feature/faces/normal/at'
    )


def offset_plane(root, plane_or_face, offset_expr):
    """Create and hide a ConstructionPlane offset from `plane_or_face` by `offset_expr`."""
    import adsk.core

    pi = root.constructionPlanes.createInput()
    pi.setByOffset(plane_or_face, adsk.core.ValueInput.createByString(offset_expr))
    cp = root.constructionPlanes.add(pi)
    hide(cp)
    return cp


def _entity_curves(ent_map, eid):
    """Return list of sketch curve objects registered under `eid` in `ent_map`."""
    if not ent_map or eid not in ent_map:
        return []
    return as_list(ent_map[eid])


def _same_entity(a, b):
    if a is b:
        return True
    try:
        if a == b:
            return True
    except Exception:
        pass
    ta = getattr(a, 'entityToken', None)
    tb = getattr(b, 'entityToken', None)
    return bool(ta and tb and ta == tb)


def _profile_outer_entities(prof):
    """Return sketch entities forming a profile's outer loop."""
    loops = getattr(prof, 'profileLoops', None)
    if loops is None:
        return []
    out = []
    for k in range(getattr(loops, 'count', 0)):
        lp = loops.item(k)
        if getattr(lp, 'isOuter', True):
            curves = getattr(lp, 'profileCurves', None)
            for j in range(getattr(curves, 'count', 0)):
                se = getattr(curves.item(j), 'sketchEntity', None)
                if se is not None:
                    out.append(se)
    return out


def _profile_area(prof):
    try:
        ap = prof.areaProperties()
        if ap is not None and hasattr(ap, 'area'):
            return float(ap.area)
    except Exception:
        pass
    bb = getattr(prof, 'boundingBox', None)
    if bb is not None:
        p0, p1 = getattr(bb, 'minPoint', None), getattr(bb, 'maxPoint', None)
        if p0 is not None and p1 is not None:
            dx, dy, dz = abs(p1.x - p0.x), abs(p1.y - p0.y), abs(p1.z - p0.z)
            dims = sorted((dx, dy, dz), reverse=True)
            return dims[0] * dims[1]
    return 0.0


def _profile_bb_2d(prof, sk):
    """Return `(x0, y0, x1, y1)` of `prof` in sketch-space (cm), or None."""
    bb = getattr(prof, 'boundingBox', None)
    if bb is None:
        return None
    p0, p1 = getattr(bb, 'minPoint', None), getattr(bb, 'maxPoint', None)
    if p0 is None or p1 is None:
        return None
    # Fusion Profile.boundingBox is in sketch space; if a model-space box is ever returned, fall back cleanly.
    return (min(p0.x, p1.x), min(p0.y, p1.y), max(p0.x, p1.x), max(p0.y, p1.y))


def _bb_contains_pt(bb2, x, y, tol=1e-4):
    return bb2 is not None and (bb2[0] - tol <= x <= bb2[2] + tol) and (bb2[1] - tol <= y <= bb2[3] + tol)


def _bb_contains_bb(outer_bb, inner_bb, tol=1e-4):
    if outer_bb is None or inner_bb is None:
        return False
    return (
        outer_bb[0] - tol <= inner_bb[0]
        and outer_bb[1] - tol <= inner_bb[1]
        and inner_bb[2] <= outer_bb[2] + tol
        and inner_bb[3] <= outer_bb[3] + tol
    )


def _profile_contains_sketch_pt(prof, sk, pt_sk):
    """True when 2D sketch-space point `pt_sk` lies inside `prof`."""
    bb2 = _profile_bb_2d(prof, sk)
    if bb2 is not None and not _bb_contains_pt(bb2, pt_sk.x, pt_sk.y):
        return False
    face = getattr(prof, 'face', None)
    if face is not None and hasattr(face, 'evaluator'):
        try:
            # Project sketch point into model space if sketchToModelSpace exists
            wpt = sk.sketchToModelSpace(pt_sk) if hasattr(sk, 'sketchToModelSpace') else pt_sk
            ok, uv = face.evaluator.getParameterAtPoint(wpt)
            if ok and hasattr(face.evaluator, 'isParameterOnFace'):
                return bool(face.evaluator.isParameterOnFace(uv))
        except Exception:
            pass
    return bb2 is not None


def select_profiles(sk, sel, sketch_id, ctx, single_as_item=False):
    """Select one or more Fusion `Profile` objects from `sk` according to DSL `profiles` selector.

    Returns an `adsk.core.ObjectCollection` of matched profiles (or the single `Profile` when
    `single_as_item=True` and exactly one profile matched). Raises ValueError if none match.
    """
    import adsk.core

    n = sk.profiles.count
    if n == 0:
        raise ValueError(f'sketch {sketch_id!r} has no closed profiles')
    all_profs = [sk.profiles.item(k) for k in range(n)]

    if sel is None or sel == 'all':
        matched = all_profs
    elif sel == 'largest':
        matched = [max(all_profs, key=_profile_area)]
    elif sel == 'smallest':
        matched = [min(all_profs, key=_profile_area)]
    else:
        ent_map = (getattr(ctx, 'sketch_entities', None) or {}).get(sketch_id) or {}
        pt_fn = (getattr(ctx, 'sketch_pt_fns', None) or {}).get(sketch_id)

        def _match_by_ids(id_list):
            target_curves = []
            for eid in id_list:
                target_curves.extend(_entity_curves(ent_map, eid))
            if not target_curves:
                return []
            # 1. Exact outer-loop match: every curve of the profile's outer loop belongs to `target_curves`
            exact = []
            partial = []
            for p in all_profs:
                o_ents = _profile_outer_entities(p)
                if not o_ents:
                    continue
                hits = sum(1 for se in o_ents if any(_same_entity(se, tc) for tc in target_curves))
                if hits == len(o_ents):
                    exact.append(p)
                elif hits > 0:
                    partial.append(p)
            return exact if exact else partial

        matched = []
        if isinstance(sel, str):
            matched = _match_by_ids([sel])
        elif isinstance(sel, list):
            for eid in sel:
                for p in _match_by_ids([eid]):
                    if not any(_same_entity(p, m) for m in matched):
                        matched.append(p)
        elif isinstance(sel, dict):
            if 'include' in sel:
                inc = [sel['include']] if isinstance(sel['include'], str) else list(sel['include'])
                for eid in inc:
                    for p in _match_by_ids([eid]):
                        if not any(_same_entity(p, m) for m in matched):
                            matched.append(p)
            if 'within' in sel:
                w_ids = [sel['within']] if isinstance(sel['within'], str) else list(sel['within'])
                anchors = []
                for eid in w_ids:
                    anchors.extend(_match_by_ids([eid]))
                for anc in anchors:
                    abb = _profile_bb_2d(anc, sk)
                    for p in all_profs:
                        if _same_entity(p, anc) or _bb_contains_bb(abb, _profile_bb_2d(p, sk)):
                            if not any(_same_entity(p, m) for m in matched):
                                matched.append(p)
            if 'at' in sel:
                raw_at = sel['at']
                pts_dsl = [raw_at] if (isinstance(raw_at, list) and len(raw_at) == 2 and not isinstance(raw_at[0], list)) else list(raw_at)
                for p_dsl in pts_dsl:
                    ax, ay = ctx.cm(p_dsl[0]), ctx.cm(p_dsl[1])
                    sk_pt = pt_fn(ax, ay) if pt_fn is not None else adsk.core.Point3D.create(ax, ay, 0)
                    containing = [p for p in all_profs if _profile_contains_sketch_pt(p, sk, sk_pt)]
                    if containing:
                        # Pick the tightest (smallest-area) profile containing the point so inner holes win over outer ring
                        best = min(containing, key=_profile_area)
                        if not any(_same_entity(best, m) for m in matched):
                            matched.append(best)
            if 'exclude' in sel:
                exc_ids = [sel['exclude']] if isinstance(sel['exclude'], str) else list(sel['exclude'])
                excluded = []
                for eid in exc_ids:
                    excluded.extend(_match_by_ids([eid]))
                matched = [p for p in matched if not any(_same_entity(p, ex) for ex in excluded)]

    if not matched:
        raise ValueError(f'sketch {sketch_id!r}: no closed profiles matched selector {sel!r}')
    if single_as_item and len(matched) == 1:
        return matched[0]
    col = adsk.core.ObjectCollection.create()
    for p in matched:
        col.add(p)
    return col


def try_call(fn, *args):
    try:
        fn(*args)
        return True
    except Exception:
        return False


def hide(obj):
    """Hide a Fusion sketch or construction entity cleanly in the viewport."""
    try_call(setattr, obj, 'isLightBulbOn', False)
    try_call(setattr, obj, 'isVisible', False)


def as_list(got):
    """An entity's curves as a list (one curve, a list, or a Fusion collection)."""
    if isinstance(got, list):
        return got
    if hasattr(got, 'count') and hasattr(got, 'item'):
        return [got.item(k) for k in range(got.count)]
    return [got]


def len_ex(ex, v):
    """A length expression for a dimension; a bare number means mm."""
    if isinstance(v, (int, float)):
        return f'{v} mm'
    s = str(v).strip()
    try:
        float(s)
        return f'{s} mm'
    except ValueError:
        return ex(s)


def span_ex(ex, ea, va, eb, vb):
    """Expression for the distance |b - a| along one axis. Sketch distances are never negative."""
    if abs(va) < EPS:
        e, v = len_ex(ex, eb), vb
    elif abs(vb) < EPS:
        e, v = len_ex(ex, ea), va
    elif vb >= va:
        return f'({len_ex(ex, eb)}) - ({len_ex(ex, ea)})'
    else:
        return f'({len_ex(ex, ea)}) - ({len_ex(ex, eb)})'
    return e if v >= 0 else f'-({e})'


def axis_swap(pt):
    """True when the DSL's first coordinate runs along the sketch's vertical axis."""
    o, u = pt(0, 0), pt(1, 0)
    return abs(u.x - o.x) < abs(u.y - o.y)


def place_points(sk, pts, coords, links, ex, cm, pt):
    """Constrain sketch points the way a person would, without fixing anything.

    pts are sketch points, coords their DSL [a, b] expressions, links the (i, j, line)
    segments between them. Axis-aligned segments get horizontal/vertical constraints.
    On each sketch axis, points joined by such a segment share a coordinate and form a
    group; each group gets exactly one dimension: the length of a segment from a group
    that is already placed, or else its distance from the origin (alignment when 0).
    In 3D sketches (any coord has 3 components), points live in 3D space so 2D planar
    dimensions do not apply.
    """
    if any(len(c) > 2 for c in coords):
        return
    import adsk.core
    import adsk.fusion

    gc, dims = sk.geometricConstraints, sk.sketchDimensions
    O = adsk.fusion.DimensionOrientations
    P = adsk.core.Point3D.create
    origin = sk.originPoint
    n = len(pts)
    idx = (1, 0) if axis_swap(pt) else (0, 1)  # sketch axis k -> DSL coordinate index
    vals = [[cm(c[idx[k]]) for k in (0, 1)] for c in coords]
    exprs = [[c[idx[k]] for k in (0, 1)] for c in coords]

    par = [list(range(n)), list(range(n))]

    def find(k, i):
        while par[k][i] != i:
            par[k][i] = par[k][par[k][i]]
            i = par[k][i]
        return i

    spans = ([], [])  # spans[k]: segments that measure a length along sketch axis k
    for i, j, line in links:
        same = [abs(vals[i][k] - vals[j][k]) < EPS for k in (0, 1)]
        if all(same):
            continue
        if same[1]:  # same y: horizontal
            try_call(gc.addHorizontal, line)
            par[1][find(1, i)] = find(1, j)
            spans[0].append((i, j))
        elif same[0]:  # same x: vertical
            try_call(gc.addVertical, line)
            par[0][find(0, i)] = find(0, j)
            spans[1].append((i, j))

    placed = (set(), set())
    for i in range(n):
        if abs(vals[i][0]) < EPS and abs(vals[i][1]) < EPS and try_call(gc.addCoincident, pts[i], origin):
            placed[0].add(find(0, i))
            placed[1].add(find(1, i))

    def dim(k, a, b, expr):
        ga, gb = a.geometry, b.geometry
        tp = P((ga.x + gb.x) / 2 + (0.5 if k else 0), (ga.y + gb.y) / 2 + (0 if k else 0.5), 0)
        orient = O.VerticalDimensionOrientation if k else O.HorizontalDimensionOrientation
        try:
            d = dims.addDistanceDimension(a, b, orient, tp)
        except Exception:
            return False
        try_call(setattr, d.parameter, 'expression', expr)
        return True

    for k in (0, 1):
        align = gc.addHorizontalPoints if k else gc.addVerticalPoints
        for i in range(n):
            if find(k, i) not in placed[k] and abs(vals[i][k]) < EPS and try_call(align, pts[i], origin):
                placed[k].add(find(k, i))
        while True:
            progress = True
            while progress:
                progress = False
                for i, j in spans[k]:
                    gi, gj = find(k, i), find(k, j)
                    if (gi in placed[k]) == (gj in placed[k]):
                        continue
                    if dim(k, pts[i], pts[j], span_ex(ex, exprs[i][k], vals[i][k], exprs[j][k], vals[j][k])):
                        placed[k].update((gi, gj))
                        progress = True
            rest = [i for i in range(n) if find(k, i) not in placed[k]]
            if not rest:
                break
            i = rest[0]
            dim(k, pts[i], origin, span_ex(ex, 0, 0.0, exprs[i][k], vals[i][k]))
            placed[k].add(find(k, i))  # even if it failed, so the loop ends


def draw_chain(ctx, e, default_closed):
    """Draw a closed polygon or open/closed polyline of straight segments (2D or 3D)."""
    curves = ctx.sk.sketchCurves
    raw = e['points']
    pts = [coord_pt(ctx, p) for p in raw]
    is_closed = e.get('closed', default_closed)
    lines = [curves.sketchLines.addByTwoPoints(pts[0], pts[1])]
    for p in pts[2:]:
        lines.append(curves.sketchLines.addByTwoPoints(lines[-1].endSketchPoint, p))
    if is_closed:
        lines.append(curves.sketchLines.addByTwoPoints(lines[-1].endSketchPoint, lines[0].startSketchPoint))
    n = len(raw)
    vpts = [lines[0].startSketchPoint] + [l.endSketchPoint for l in lines[:n - 1]]
    links = [(k, (k + 1) % n, lines[k]) for k in range(len(lines))]
    ctx.place(vpts, raw, links)
    ctx.register(e, lines, index_curves=True)
