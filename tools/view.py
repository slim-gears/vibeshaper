"""Viewport capture tools for vision-capable models.

Allows the model to render and inspect 2D screenshots of the open Fusion 360 viewport from standard
camera orientations (isometric, front, back, top, bottom, left, right, or the user's current view)
as well as optional CT-like section cut views along X, Y, or Z axes at arbitrary or auto-spaced
offsets, restoring the user's original camera and section analysis state afterward.
"""
import base64
import math
import pathlib
import re
import tempfile

from .base import BaseToolkit, ToolError

DEFAULT_WIDTH = 800
DEFAULT_HEIGHT = 600
MIN_SIZE = 200
MAX_SIZE = 1920
MAX_TOTAL_SHOTS = 8
CM = 10.0  # Fusion internal length unit is cm (1 cm = 10 mm)

# World-coordinate (Z-up, mm) eye direction vectors (from target toward camera eye) and up vectors.
# Matches VibeShaper's coordinate frame: XY ground (+Z up), XZ front (-Y front, +Y back), YZ right (+X right).
VIEW_DIRS = {
    'iso':              ((1.0, -1.0, 0.8),  (0.0, 0.0, 1.0)),
    'iso_top_right':    ((1.0, -1.0, 0.8),  (0.0, 0.0, 1.0)),
    'iso_top_left':     ((-1.0, -1.0, 0.8), (0.0, 0.0, 1.0)),
    'iso_bottom_right': ((1.0, 1.0, -0.8),  (0.0, 0.0, 1.0)),
    'iso_bottom_left':  ((-1.0, 1.0, -0.8), (0.0, 0.0, 1.0)),
    'front':            ((0.0, -1.0, 0.0),  (0.0, 0.0, 1.0)),
    'back':             ((0.0, 1.0, 0.0),   (0.0, 0.0, 1.0)),
    'top':              ((0.0, 0.0, 1.0),   (0.0, 1.0, 0.0)),
    'bottom':           ((0.0, 0.0, -1.0),  (0.0, 1.0, 0.0)),
    'right':            ((1.0, 0.0, 0.0),   (0.0, 0.0, 1.0)),
    'left':             ((-1.0, 0.0, 0.0),  (0.0, 0.0, 1.0)),
}
VIEWS = ('current', *VIEW_DIRS.keys())
SECTION_AXES = ('x', 'y', 'z')
_DEFAULT_SECTION_VIEW = {
    ('x', False): 'right', ('x', True): 'left',
    ('y', False): 'back',  ('y', True): 'front',
    ('z', False): 'top',   ('z', True): 'bottom',
}

_ROTATE_SCHEMA = {
    'description': (
        'Optional fixed-angle rotations around world axes (degrees), applied in order: '
        'either [{"axis": "x"|"y"|"z", "angle": degrees}, ...] or {"x": deg, "y": deg, "z": deg}.'
    ),
    'oneOf': [
        {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'axis': {'type': 'string', 'enum': list(SECTION_AXES)},
                    'angle': {'oneOf': [{'type': 'number'}, {'type': 'string'}]},
                },
                'required': ['axis', 'angle'],
            },
        },
        {
            'type': 'object',
            'properties': {
                'x': {'oneOf': [{'type': 'number'}, {'type': 'string'}]},
                'y': {'oneOf': [{'type': 'number'}, {'type': 'string'}]},
                'z': {'oneOf': [{'type': 'number'}, {'type': 'string'}]},
            },
        },
    ],
}

TOOL_SPECS = [
    {
        'name': 'capture_viewport',
        'description': (
            'Capture one or more rendered screenshots of the 3D viewport from specified camera orientations '
            '(including custom fixed-angle rotations around X, Y, or Z axes) and/or CT-like cross-section slices '
            'along X, Y, or Z axes so you can visually inspect external geometry, internal bores, wall thicknesses, '
            'and thread clearances. Each view is fitted to frame the model before capturing, and the user\'s camera '
            'and section analyses are automatically restored afterward.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'views': {
                    'type': 'array',
                    'items': {
                        'oneOf': [
                            {'type': 'string', 'enum': list(VIEWS)},
                            {
                                'type': 'object',
                                'properties': {
                                    'view': {
                                        'type': 'string',
                                        'enum': list(VIEWS),
                                        'description': 'Base camera orientation (default "iso"; alias "base").',
                                    },
                                    'base': {
                                        'type': 'string',
                                        'enum': list(VIEWS),
                                        'description': 'Alias for "view" (base camera orientation, default "iso").',
                                    },
                                    'rotate': _ROTATE_SCHEMA,
                                },
                            },
                        ],
                    },
                    'description': (
                        'Camera views to capture (1 to 4 views; optional if sections is provided). '
                        'Each item is a view name (e.g. "iso", "front", "right", "top", "current") or an object '
                        '{"view": "front", "rotate": [{"axis": "z", "angle": 35}, {"axis": "x", "angle": -20}]} '
                        'to rotate a base view by fixed angles around world axes. Default: ["iso"] when sections is omitted.'
                    ),
                },
                'rotate': _ROTATE_SCHEMA,
                'sections': {
                    'type': 'array',
                    'description': (
                        'Optional CT-like section cuts to capture (up to 8 total images across views + sections). '
                        'Each entry cuts perpendicular to axis ("x", "y", or "z") at a single offset (mm or "center"), '
                        'a list of offsets (mm), or N auto-spaced slices across the model bounding box.'
                    ),
                    'items': {
                        'type': 'object',
                        'properties': {
                            'axis': {
                                'type': 'string',
                                'enum': list(SECTION_AXES),
                                'description': 'Normal axis of the cutting plane: "x" (YZ plane), "y" (XZ plane), or "z" (XY plane).',
                            },
                            'offset': {
                                'oneOf': [{'type': 'number'}, {'type': 'string', 'enum': ['center']}],
                                'description': 'Cut plane offset along axis in mm (default 0), or "center" for model midpoint.',
                            },
                            'offsets': {
                                'type': 'array',
                                'items': {'type': 'number'},
                                'description': 'List of cut plane offsets in mm for multi-slice CT sweep along this axis.',
                            },
                            'slices': {
                                'type': 'integer',
                                'description': 'Number of evenly spaced CT slices (2..8) across the model bounding box along this axis.',
                            },
                            'view': {
                                'type': 'string',
                                'enum': list(VIEWS),
                                'description': 'Camera view for this slice (default looks straight into the cut face, or use "iso" for a 3D cutaway).',
                            },
                            'rotate': _ROTATE_SCHEMA,
                            'flip': {
                                'type': 'boolean',
                                'description': 'Flip which half of the model is cut away (default false).',
                            },
                            'hatch': {
                                'type': 'boolean',
                                'description': 'Show section cross-hatching on cut solid faces (default true).',
                            },
                        },
                        'required': ['axis'],
                    },
                },
                'fit': {
                    'type': 'boolean',
                    'description': (
                        'Automatically frame the visible model (or `focus` target) to fit cleanly inside the '
                        'output `width`x`height` image with ~15% padding before taking each snapshot (default true).'
                    ),
                },
                'focus': {
                    'description': (
                        'Optional close-up target to frame instead of the whole assembly: a component/occurrence/body '
                        'name (or list of names) to zoom tightly onto, or a 3D region in mm: '
                        '{"center": [x, y, z], "radius": r_mm} or {"min": [x0, y0, z0], "max": [x1, y1, z1]}.'
                    ),
                    'oneOf': [
                        {'type': 'string'},
                        {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1},
                        {
                            'type': 'object',
                            'properties': {
                                'center': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3},
                                'radius': {'type': 'number'},
                                'min': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3},
                                'max': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3},
                            },
                        },
                    ],
                },
                'width': {
                    'type': 'integer',
                    'description': f'Image width in pixels (default {DEFAULT_WIDTH}, max {MAX_SIZE}).',
                },
                'height': {
                    'type': 'integer',
                    'description': f'Image height in pixels (default {DEFAULT_HEIGHT}, max {MAX_SIZE}).',
                },
            },
        },
    },
]
TOOL_NAMES = [t['name'] for t in TOOL_SPECS]


def _clamp_dim(val, default):
    try:
        n = int(val or default)
    except (TypeError, ValueError):
        n = default
    return max(MIN_SIZE, min(MAX_SIZE, n))


def _assign_vec(obj, attr, coords, cls):
    if cls is not None and hasattr(cls, 'create'):
        setattr(obj, attr, cls.create(*coords))
    else:
        cur = getattr(obj, attr, None)
        if cur is not None:
            cur.x, cur.y, cur.z = coords
            setattr(obj, attr, cur)


def _pump_ui(cycles=2):
    try:
        import adsk
        for _ in range(cycles):
            adsk.doEvents()
    except Exception:
        pass


def _camera_type_enum():
    try:
        import adsk.core
        ct = getattr(adsk.core, 'CameraTypes', None)
        if ct is not None:
            return (
                getattr(ct, 'OrthographicCameraType', 0),
                getattr(ct, 'PerspectiveCameraType', 1),
                getattr(ct, 'PerspectiveWithOrthoFacesCameraType', 2),
            )
    except Exception:
        pass
    return (0, 1, 2)


def _cam_type_from_label(text):
    s = str(text or '').strip().lower()
    if not s:
        return None
    ortho_t, persp_t, persp_ortho_t = _camera_type_enum()
    compact = re.sub(r'[\s_\-]+', '', s)
    if 'perspectivewithortho' in compact or ('ortho' in s and 'face' in s):
        return persp_ortho_t
    if 'orthographic' in s or compact in ('ortho', 'cameraorthographic', 'orthographiccamera'):
        return ortho_t
    if 'perspective' in s:
        return persp_t
    return None


def _inspect_control_def_camera_type(ctrl_def, fallback_label=''):
    if ctrl_def is None:
        return None
    # ListControlDefinition (e.g. Display Settings -> Camera dropdown)
    last_sel = getattr(ctrl_def, 'lastSelected', None)
    if last_sel is not None:
        hit = _cam_type_from_label(getattr(last_sel, 'name', ''))
        if hit is not None:
            return hit
    list_items = getattr(ctrl_def, 'listItems', None)
    n_items = getattr(list_items, 'count', 0) if list_items is not None else 0
    if isinstance(n_items, int):
        for i in range(n_items):
            try:
                it = list_items.item(i)
                if getattr(it, 'isSelected', False):
                    hit = _cam_type_from_label(getattr(it, 'name', ''))
                    if hit is not None:
                        return hit
            except Exception:
                pass
    # CheckBoxControlDefinition (individual radio/checkable camera menu items)
    if getattr(ctrl_def, 'isChecked', False) is True:
        hit = _cam_type_from_label(f'{getattr(ctrl_def, "name", "")} {fallback_label}')
        if hit is not None:
            return hit
    return None


def _detect_ui_camera_type(app):
    """Read the true active Camera display mode from Fusion's UI controls.

    Workaround for a Fusion API quirk where `viewport.camera.cameraType` reports
    `PerspectiveCameraType` (or `OrthographicCameraType`) even when Display Settings -> Camera
    is set to `PerspectiveWithOrthoFacesCameraType`.
    """
    ui = getattr(app, 'userInterface', None) if app is not None else None
    if ui is None:
        return None
    cmd_defs = getattr(ui, 'commandDefinitions', None)
    if cmd_defs is not None and hasattr(cmd_defs, 'itemById'):
        for cid in (
            'ViewCameraCommand',
            'PerspectiveWithOrthoFacesCommand',
            'PerspectiveWithOrthoFacesCameraCommand',
            'CameraPerspectiveWithOrthoFaces',
            'PerspectiveCameraCommand',
            'CameraPerspective',
            'OrthographicCameraCommand',
            'CameraOrthographic',
        ):
            try:
                cd = cmd_defs.itemById(cid)
            except Exception:
                cd = None
            if cd is not None:
                hit = _inspect_control_def_camera_type(
                    getattr(cd, 'controlDefinition', None),
                    f'{getattr(cd, "id", "")} {getattr(cd, "name", "")}',
                )
                if hit is not None:
                    return hit

    toolbars = getattr(ui, 'toolbars', None)
    if toolbars is not None and hasattr(toolbars, 'itemById'):
        try:
            nav = toolbars.itemById('NavToolbar')
        except Exception:
            nav = None
        if nav is not None:
            def _walk(ctrls, depth=0):
                if ctrls is None or depth > 4:
                    return None
                n_ctrls = getattr(ctrls, 'count', 0)
                if not isinstance(n_ctrls, int):
                    return None
                for i in range(n_ctrls):
                    try:
                        c = ctrls.item(i)
                    except Exception:
                        continue
                    cid = str(getattr(c, 'id', '') or '')
                    cname = str(getattr(c, 'name', '') or '')
                    low = f'{cid} {cname}'.lower()
                    sub = getattr(c, 'controls', None)
                    if sub is not None:
                        hit = _walk(sub, depth + 1)
                        if hit is not None:
                            return hit
                    else:
                        cd = getattr(c, 'commandDefinition', None)
                        if cd is not None:
                            lbl = f'{cid} {cname} {getattr(cd, "id", "")} {getattr(cd, "name", "")}'
                            if any(k in lbl.lower() for k in ('camera', 'ortho', 'persp')):
                                hit = _inspect_control_def_camera_type(
                                    getattr(cd, 'controlDefinition', None), lbl,
                                )
                                if hit is not None:
                                    return hit
                return None

            hit = _walk(getattr(nav, 'controls', None))
            if hit is not None:
                return hit
    return None


def _detect_camera_type(app, cam):
    """Return the user's true cameraType (preferring UI display state over Fusion's buggy camera getter)."""
    ui_type = _detect_ui_camera_type(app)
    if ui_type is not None:
        return ui_type
    return getattr(cam, 'cameraType', None) if cam is not None else None


def _apply_camera_type(cam, cam_type):
    if cam is not None and cam_type is not None and hasattr(cam, 'cameraType'):
        try:
            cam.cameraType = cam_type
        except Exception:
            pass


def _fit_viewport(viewport, cam_type=None):
    """Fallback fit when no model bounding box is available (uses instant isFitView without animation race)."""
    cam = getattr(viewport, 'camera', None)
    if cam is not None and hasattr(cam, 'isFitView'):
        _apply_camera_type(cam, cam_type)
        if hasattr(cam, 'isSmoothTransition'):
            cam.isSmoothTransition = False
        cam.isFitView = True
        try:
            viewport.camera = cam
        except Exception:
            pass
    elif hasattr(viewport, 'fit'):
        try:
            viewport.fit()
        except Exception:
            pass
    if hasattr(viewport, 'refresh'):
        try:
            viewport.refresh()
        except Exception:
            pass
    _pump_ui(2)


_ORTHO_FACE_VIEWS = frozenset(('front', 'back', 'top', 'bottom', 'left', 'right'))
_DEFAULT_FOV_RAD = math.radians(35.0)
_MIN_SAFE_FOV_RAD = math.radians(20.0)
_MAX_SAFE_FOV_RAD = math.radians(70.0)


def _clean_fov_rad(fov_y):
    """Return a sane perspective vertical FOV in radians (guards against Fusion's ortho-face tiny angles)."""
    try:
        v = float(fov_y)
    except (TypeError, ValueError):
        return _DEFAULT_FOV_RAD
    if _MIN_SAFE_FOV_RAD <= v <= _MAX_SAFE_FOV_RAD:
        return v
    return _DEFAULT_FOV_RAD


def _new_camera(viewport):
    """Create a fresh Fusion Camera with zero stale state from prior shots, returning `(cam, is_fresh)`."""
    try:
        import adsk.core
        cam_cls = getattr(adsk.core, 'Camera', None)
        if cam_cls is not None and hasattr(cam_cls, 'create'):
            cam = cam_cls.create()
            if cam is not None:
                return cam, True
    except Exception:
        pass
    return viewport.camera, False


def _compute_framed_camera(eye_dir, up_vec, bounds_cm, img_w, img_h, fov_y=None, pad=1.15, ortho=False):
    """Compute exact `(target_cm, eye_cm, up_unit, ext_w_cm, ext_h_cm)` framing `bounds_cm` in `(img_w, img_h)`.

    Projects all 8 corners of `bounds_cm` into the camera's orthonormal `(right, up, view)` basis so
    perspective foreshortening on front corners and output image aspect ratio are both respected without
    clipping wide or tall parts.
    """
    (x0, y0, z0), (x1, y1, z1) = bounds_cm
    cx, cy, cz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
    e = _normalize(eye_dir)
    dot = up_vec[0] * e[0] + up_vec[1] * e[1] + up_vec[2] * e[2]
    u_raw = (up_vec[0] - dot * e[0], up_vec[1] - dot * e[1], up_vec[2] - dot * e[2])
    u = _normalize(u_raw) if (u_raw[0] * u_raw[0] + u_raw[1] * u_raw[1] + u_raw[2] * u_raw[2]) > 1e-12 else _normalize(up_vec)
    r = (u[1] * e[2] - u[2] * e[1], u[2] * e[0] - u[0] * e[2], u[0] * e[1] - u[1] * e[0])

    img_aspect = max(float(img_w) / max(float(img_h), 1.0), 0.1)
    fov_rad = _clean_fov_rad(fov_y)
    tan_half = max(math.tan(fov_rad * 0.5), 0.05)

    half_w = 0.05
    half_h = 0.05
    half_d = 0.0
    dist_persp = 0.0
    for px in (x0, x1):
        for py in (y0, y1):
            for pz in (z0, z1):
                vx, vy, vz = px - cx, py - cy, pz - cz
                cx_k = vx * r[0] + vy * r[1] + vz * r[2]
                cy_k = vx * u[0] + vy * u[1] + vz * u[2]
                cz_k = vx * e[0] + vy * e[1] + vz * e[2]
                half_w = max(half_w, abs(cx_k))
                half_h = max(half_h, abs(cy_k))
                half_d = max(half_d, abs(cz_k))
                need_h = max(abs(cy_k), abs(cx_k) / img_aspect, 0.05)
                dist_persp = max(dist_persp, cz_k + (pad * need_h) / tan_half)

    req_half_h = max(pad * half_h, (pad * half_w) / img_aspect)
    req_half_w = req_half_h * img_aspect
    if ortho:
        dist = max(dist_persp, half_d * 2.5 + 10.0, 20.0)
    else:
        dist = max(dist_persp, half_d * 1.25 + 0.5, 1.0)
    eye = (cx + e[0] * dist, cy + e[1] * dist, cz + e[2] * dist)
    return (cx, cy, cz), eye, u, 2.0 * req_half_w, 2.0 * req_half_h


def _parse_angle_deg(val, where):
    if isinstance(val, bool):
        raise ToolError(f'{where}: angle must be a number of degrees (e.g. 45 or "45 deg").')
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        s = val.strip()
        m = re.fullmatch(r'([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(deg|rad)?', s, re.IGNORECASE)
        if m:
            num = float(m.group(1))
            return math.degrees(num) if (m.group(2) or '').lower() == 'rad' else num
    raise ToolError(f'{where}: invalid angle {val!r}; expected degrees (e.g. 45 or "45 deg").')


def _parse_rotations(raw, where='rotate'):
    """Normalize `rotate` into a list of `(axis, angle_deg)` tuples."""
    if raw is None:
        return []
    turns = []
    if isinstance(raw, dict):
        if 'axis' in raw or 'angle' in raw:
            axis = str(raw.get('axis') or '').strip().lower()
            if axis not in SECTION_AXES:
                raise ToolError(f'{where}.axis must be one of "x", "y", "z".')
            if 'angle' not in raw:
                raise ToolError(f'{where}: missing "angle".')
            turns.append((axis, _parse_angle_deg(raw['angle'], f'{where}.angle')))
        else:
            for k, v in raw.items():
                axis = str(k).strip().lower()
                if axis not in SECTION_AXES:
                    raise ToolError(f'{where}: unknown axis {k!r}; expected "x", "y", or "z".')
                turns.append((axis, _parse_angle_deg(v, f'{where}.{axis}')))
    elif isinstance(raw, list):
        for i, item in enumerate(raw):
            if not isinstance(item, dict):
                raise ToolError(f'{where}[{i}] must be an object like {{"axis": "z", "angle": 45}}.')
            axis = str(item.get('axis') or '').strip().lower()
            if axis not in SECTION_AXES:
                raise ToolError(f'{where}[{i}].axis must be one of "x", "y", "z".')
            if 'angle' not in item:
                raise ToolError(f'{where}[{i}]: missing "angle".')
            turns.append((axis, _parse_angle_deg(item['angle'], f'{where}[{i}].angle')))
    else:
        raise ToolError(f'{where} must be a list of {{"axis", "angle"}} objects or a {{"x": deg, "y": deg, "z": deg}} map.')
    return turns


def _format_view_label(base, turns):
    if not turns:
        return base
    parts = [f'{ax}{ang:+g}°' for ax, ang in turns]
    return f'{base}[{", ".join(parts)}]'


def _rotate_vec(v, axis, deg):
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    x, y, z = v
    if axis == 'x':
        return (x, y * c - z * s, y * s + z * c)
    if axis == 'y':
        return (x * c + z * s, y, -x * s + z * c)
    return (x * c - y * s, x * s + y * c, z)


def _normalize(v):
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / n, v[1] / n, v[2] / n) if n > 1e-12 else (0.0, 0.0, 1.0)


def _apply_rotations(eye_dir, up_vec, turns):
    """Rotate `(eye_dir, up_vec)` by `(axis, deg)` turns in order around world axes."""
    e = _normalize(eye_dir)
    # Orthogonalize up against eye_dir before rotating so up stays strictly perpendicular
    dot = up_vec[0] * e[0] + up_vec[1] * e[1] + up_vec[2] * e[2]
    u = (up_vec[0] - dot * e[0], up_vec[1] - dot * e[1], up_vec[2] - dot * e[2])
    u = _normalize(u) if (u[0] * u[0] + u[1] * u[1] + u[2] * u[2]) > 1e-12 else _normalize(up_vec)
    for ax, deg in turns:
        e = _rotate_vec(e, ax, deg)
        u = _rotate_vec(u, ax, deg)
    return _normalize(e), _normalize(u)


def _parse_view_spec(item, idx, default_turns=()):
    """Parse one entry in `views` (string or {"view"/"base", "rotate"}) into a normalized view dict."""
    if isinstance(item, str):
        base = item.strip().lower()
        if base not in VIEWS:
            raise ToolError(f'Unknown view "{base}". Choose from: {", ".join(VIEWS)}.')
        turns = list(default_turns)
    elif isinstance(item, dict):
        raw_base = item.get('view') if item.get('view') is not None else item.get('base', 'iso')
        base = str(raw_base).strip().lower()
        if base not in VIEWS:
            raise ToolError(f'views[{idx}]: unknown view "{base}". Choose from: {", ".join(VIEWS)}.')
        if 'rotate' in item:
            turns = _parse_rotations(item['rotate'], f'views[{idx}].rotate')
        elif 'axis' in item or 'angle' in item:
            turns = _parse_rotations({'axis': item.get('axis'), 'angle': item.get('angle')}, f'views[{idx}]')
        else:
            turns = list(default_turns)
    else:
        raise ToolError(f'views[{idx}] must be a view name or an object with "view"/"base" and "rotate".')
    return {'base': base, 'rotate': turns, 'label': _format_view_label(base, turns)}


def _set_camera_view(viewport, view_name, fit=True, turns=(), orig_dirs=None, cam_type=None,
                     bounds_cm=None, img_w=DEFAULT_WIDTH, img_h=DEFAULT_HEIGHT, fov_y=None):
    """Orient `viewport` to `view_name` (optionally rotated by `turns` around world axes) and fit."""
    if view_name == 'current' and not turns and not (fit and bounds_cm is not None):
        if fit:
            _fit_viewport(viewport, cam_type=cam_type)
        elif hasattr(viewport, 'refresh'):
            viewport.refresh()
        return
    if view_name == 'current':
        if orig_dirs is not None:
            eye_dir, up_vec = orig_dirs
        else:
            cam0 = viewport.camera
            t0, e0, u0 = getattr(cam0, 'target', None), getattr(cam0, 'eye', None), getattr(cam0, 'upVector', None)
            eye_dir = ((e0.x - t0.x, e0.y - t0.y, e0.z - t0.z) if (e0 is not None and t0 is not None) else (1.0, -1.0, 0.8))
            up_vec = ((u0.x, u0.y, u0.z) if u0 is not None else (0.0, 0.0, 1.0))
    else:
        dirs = VIEW_DIRS.get(view_name)
        if not dirs:
            raise ToolError(f'Unknown view "{view_name}". Valid views: {", ".join(VIEWS)}.')
        eye_dir, up_vec = dirs

    if turns:
        (dx, dy, dz), (ux, uy, uz) = _apply_rotations(eye_dir, up_vec, turns)
    else:
        (dx, dy, dz), (ux, uy, uz) = eye_dir, up_vec

    try:
        import adsk.core
        pt_cls = getattr(adsk.core, 'Point3D', None)
        vec_cls = getattr(adsk.core, 'Vector3D', None)
    except ImportError:
        pt_cls, vec_cls = None, None

    if fit and bounds_cm is not None:
        # Use a fresh Camera with a pure Orthographic or Perspective type per shot (avoiding Fusion's
        # PerspectiveWithOrthoFaces cross-shot state corruption).
        ortho_t, persp_t, _ = _camera_type_enum()
        use_ortho = (cam_type == ortho_t) or (view_name in _ORTHO_FACE_VIEWS and not turns)
        shot_type = ortho_t if use_ortho else persp_t
        fov_rad = _clean_fov_rad(fov_y)
        tgt_c, eye_c, up_c, ext_w, ext_h = _compute_framed_camera(
            (dx, dy, dz), (ux, uy, uz), bounds_cm, img_w, img_h, fov_y=fov_rad, ortho=use_ortho,
        )
        prev_vp_type = getattr(getattr(viewport, 'camera', None), 'cameraType', None)
        cam, is_fresh = _new_camera(viewport)

        def _configure_and_apply(c):
            _apply_camera_type(c, shot_type if cam_type is not None else None)
            _assign_vec(c, 'target', tgt_c, pt_cls)
            _assign_vec(c, 'eye', eye_c, pt_cls)
            _assign_vec(c, 'upVector', up_c, vec_cls)
            if use_ortho:
                if hasattr(c, 'setExtents'):
                    try:
                        c.setExtents(ext_w, ext_h)
                    except Exception:
                        pass
            elif hasattr(c, 'perspectiveAngle'):
                try:
                    c.perspectiveAngle = fov_rad
                except Exception:
                    pass
            if hasattr(c, 'isSmoothTransition'):
                c.isSmoothTransition = False
            if hasattr(c, 'isFitView'):
                c.isFitView = False
            viewport.camera = c

        _configure_and_apply(cam)
        # Fusion ignores setExtents / perspectiveAngle on the very first assignment that switches
        # cameraType (e.g. Perspective -> Orthographic on `iso` -> `back`). Re-apply once the viewport
        # is already in `shot_type` so extents/FOV always take effect cleanly.
        if is_fresh and cam_type is not None and prev_vp_type != shot_type:
            _pump_ui(1)
            cam2 = getattr(viewport, 'camera', None) or cam
            _configure_and_apply(cam2)
        if hasattr(viewport, 'refresh'):
            viewport.refresh()
        _pump_ui(2)
        return is_fresh

    cam = viewport.camera
    _apply_camera_type(cam, cam_type)
    tgt = getattr(cam, 'target', None)
    eye = getattr(cam, 'eye', None)
    dist = 10.0
    if tgt is not None and eye is not None:
        dist = math.sqrt((eye.x - tgt.x) ** 2 + (eye.y - tgt.y) ** 2 + (eye.z - tgt.z) ** 2) or 10.0
    norm = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
    scale = dist / norm
    tx, ty, tz = getattr(tgt, 'x', 0.0), getattr(tgt, 'y', 0.0), getattr(tgt, 'z', 0.0)
    _assign_vec(cam, 'eye', (tx + dx * scale, ty + dy * scale, tz + dz * scale), pt_cls)
    _assign_vec(cam, 'upVector', (ux, uy, uz), vec_cls)
    if hasattr(cam, 'isSmoothTransition'):
        cam.isSmoothTransition = False
    if hasattr(cam, 'isFitView'):
        cam.isFitView = bool(fit)
    viewport.camera = cam
    if fit:
        _fit_viewport(viewport, cam_type=cam_type)
    else:
        if hasattr(viewport, 'refresh'):
            viewport.refresh()
        _pump_ui(1)
    return False


def _merge_bb(bb, mins, maxs):
    if bb is None:
        return False
    p0, p1 = getattr(bb, 'minPoint', None), getattr(bb, 'maxPoint', None)
    if p0 is None or p1 is None:
        return False
    for k, (lo, hi) in enumerate(((p0.x, p1.x), (p0.y, p1.y), (p0.z, p1.z))):
        mins[k] = min(mins[k], min(lo, hi))
        maxs[k] = max(maxs[k], max(lo, hi))
    return True


def _bounds_cm(design):
    """Compute world-space (min_xyz, max_xyz) in cm across all visible bodies in `design`, or None."""
    root = getattr(design, 'rootComponent', None) if design is not None else None
    if root is None:
        return None
    mins = [float('inf'), float('inf'), float('inf')]
    maxs = [float('-inf'), float('-inf'), float('-inf')]
    found = False

    def _add_bodies(bodies):
        nonlocal found
        if bodies is None:
            return
        count = getattr(bodies, 'count', 0)
        if not isinstance(count, int):
            return
        for i in range(count):
            b = bodies.item(i)
            if getattr(b, 'isVisible', True) is False or getattr(b, 'isLightBulbOn', True) is False:
                continue
            if _merge_bb(getattr(b, 'boundingBox', None), mins, maxs):
                found = True

    _add_bodies(getattr(root, 'bRepBodies', None))
    occs = getattr(root, 'allOccurrences', None) or getattr(root, 'occurrences', None)
    n_occs = getattr(occs, 'count', 0) if occs is not None else 0
    if isinstance(n_occs, int):
        for i in range(n_occs):
            o = occs.item(i)
            if getattr(o, 'isVisible', True) is False or getattr(o, 'isLightBulbOn', True) is False:
                continue
            if _merge_bb(getattr(o, 'boundingBox', None), mins, maxs):
                found = True
                continue
            comp = getattr(o, 'component', None)
            if comp is not None:
                _add_bodies(getattr(comp, 'bRepBodies', None))
    return (tuple(mins), tuple(maxs)) if found else None


def _parse_focus_bounds_cm(focus, design):
    """Resolve optional `focus` (name(s) or mm box/sphere) into world-space `(min_xyz, max_xyz)` in cm."""
    if focus is None:
        return None
    if isinstance(focus, dict):
        if 'center' in focus:
            c = focus['center']
            if not (isinstance(c, list) and len(c) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in c)):
                raise ToolError('focus.center must be [x, y, z] in mm.')
            rad = focus.get('radius', 25.0)
            if isinstance(rad, bool) or not isinstance(rad, (int, float)) or float(rad) <= 0:
                raise ToolError('focus.radius must be a positive number in mm.')
            r_cm = float(rad) / CM
            c_cm = tuple(float(v) / CM for v in c)
            return (tuple(v - r_cm for v in c_cm), tuple(v + r_cm for v in c_cm))
        if 'min' in focus and 'max' in focus:
            p0, p1 = focus['min'], focus['max']
            for lbl, pt in (('focus.min', p0), ('focus.max', p1)):
                if not (isinstance(pt, list) and len(pt) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in pt)):
                    raise ToolError(f'{lbl} must be [x, y, z] in mm.')
            lo = tuple(min(float(a), float(b)) / CM for a, b in zip(p0, p1))
            hi = tuple(max(float(a), float(b)) / CM for a, b in zip(p0, p1))
            return (lo, hi)
        raise ToolError('focus object must specify either {"center": [x, y, z], "radius": mm} or {"min": [...], "max": [...]}.')

    if isinstance(focus, str):
        queries = [focus.strip()] if focus.strip() else []
    elif isinstance(focus, list):
        if not focus or not all(isinstance(q, str) and q.strip() for q in focus):
            raise ToolError('focus list must contain non-empty component/occurrence/body names.')
        queries = [q.strip() for q in focus]
    else:
        raise ToolError('focus must be a name, a list of names, or a {"center", "radius"} / {"min", "max"} object.')
    if not queries:
        raise ToolError('focus must be a non-empty name or region.')

    root = getattr(design, 'rootComponent', None) if design is not None else None
    if root is None:
        raise ToolError('No active Fusion design to resolve focus target.')

    candidates = []  # (labels_lower_tuple, bb)
    bodies = getattr(root, 'bRepBodies', None)
    n_b = getattr(bodies, 'count', 0) if bodies is not None else 0
    if isinstance(n_b, int):
        for i in range(n_b):
            b = bodies.item(i)
            if getattr(b, 'isVisible', True) is False or getattr(b, 'isLightBulbOn', True) is False:
                continue
            bb = getattr(b, 'boundingBox', None)
            if bb is not None:
                labels = tuple(s.lower() for s in (getattr(b, 'name', ''), getattr(b, 'entityToken', '')) if s)
                candidates.append((labels, bb))
    occs = getattr(root, 'allOccurrences', None) or getattr(root, 'occurrences', None)
    n_o = getattr(occs, 'count', 0) if occs is not None else 0
    if isinstance(n_o, int):
        for i in range(n_o):
            o = occs.item(i)
            if getattr(o, 'isVisible', True) is False or getattr(o, 'isLightBulbOn', True) is False:
                continue
            bb = getattr(o, 'boundingBox', None)
            if bb is not None:
                comp = getattr(o, 'component', None)
                labels = tuple(s.lower() for s in (
                    getattr(o, 'name', ''),
                    getattr(o, 'fullPathName', ''),
                    getattr(comp, 'name', '') if comp is not None else '',
                    getattr(o, 'entityToken', ''),
                ) if s)
                candidates.append((labels, bb))

    mins = [float('inf'), float('inf'), float('inf')]
    maxs = [float('-inf'), float('-inf'), float('-inf')]
    found = False
    for q in queries:
        ql = q.lower()
        exact = [bb for labels, bb in candidates if any(lb == ql or lb.split(':')[0] == ql for lb in labels)]
        hits = exact if exact else [bb for labels, bb in candidates if any(ql in lb for lb in labels)]
        if not hits:
            raise ToolError(f'focus target "{q}" did not match any visible component, occurrence, or body.')
        for bb in hits:
            if _merge_bb(bb, mins, maxs):
                found = True
    if not found:
        raise ToolError('focus target had no valid bounding box.')
    return (tuple(mins), tuple(maxs))


def _model_bounds_mm(design):
    """Compute world-space (min_xyz, max_xyz) in mm across all visible bodies in `design`, or None."""
    b_cm = _bounds_cm(design)
    if b_cm is None:
        return None
    return (tuple(v * CM for v in b_cm[0]), tuple(v * CM for v in b_cm[1]))


def _expand_sections(raw_sections, design):
    """Validate and expand `sections` specs into concrete slice dicts."""
    if raw_sections is None:
        return []
    if not isinstance(raw_sections, list):
        raise ToolError('sections must be a list of section specifications.')
    bounds = None
    out = []
    for idx, spec in enumerate(raw_sections):
        if not isinstance(spec, dict):
            raise ToolError(f'sections[{idx}] must be an object.')
        axis = str(spec.get('axis') or '').strip().lower()
        if axis not in SECTION_AXES:
            raise ToolError(f'sections[{idx}].axis must be one of "x", "y", "z".')
        flip = bool(spec.get('flip', False))
        hatch = bool(spec.get('hatch', True))
        view = spec.get('view')
        if view is not None:
            view = str(view).strip().lower()
            if view not in VIEWS:
                raise ToolError(f'sections[{idx}].view "{view}" is invalid. Choose from: {", ".join(VIEWS)}.')
        else:
            view = _DEFAULT_SECTION_VIEW[(axis, flip)]
        sec_turns = _parse_rotations(spec.get('rotate'), f'sections[{idx}].rotate') if 'rotate' in spec else []

        has_off = 'offset' in spec and spec['offset'] is not None
        has_offs = 'offsets' in spec and spec['offsets'] is not None
        has_slices = 'slices' in spec and spec['slices'] is not None
        if sum((has_off, has_offs, has_slices)) > 1:
            raise ToolError(f'sections[{idx}]: specify at most one of "offset", "offsets", or "slices".')

        axis_i = {'x': 0, 'y': 1, 'z': 2}[axis]
        if has_offs:
            offs = spec['offsets']
            if not isinstance(offs, list) or not offs:
                raise ToolError(f'sections[{idx}].offsets must be a non-empty list of numbers (mm).')
            offset_list = []
            for v in offs:
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    raise ToolError(f'sections[{idx}].offsets entries must be numbers (mm).')
                offset_list.append(float(v))
        elif has_slices:
            n_sl = spec['slices']
            if isinstance(n_sl, bool) or not isinstance(n_sl, int) or n_sl < 2 or n_sl > MAX_TOTAL_SHOTS:
                raise ToolError(f'sections[{idx}].slices must be an integer between 2 and {MAX_TOTAL_SHOTS}.')
            if bounds is None:
                bounds = _model_bounds_mm(design)
            if bounds is None:
                raise ToolError(f'sections[{idx}].slices requires at least one visible body to compute bounds.')
            lo, hi = bounds[0][axis_i], bounds[1][axis_i]
            span = hi - lo
            if span <= 1e-6:
                offset_list = [round(lo, 3)]
            else:
                # 10% inset from both ends so every slice cuts cleanly through solid interior
                pad = span * 0.1
                start, stop = lo + pad, hi - pad
                step = (stop - start) / (n_sl - 1) if n_sl > 1 else 0.0
                offset_list = [round(start + k * step, 3) for k in range(n_sl)]
        elif has_off:
            ov = spec['offset']
            if isinstance(ov, str) and ov.strip().lower() == 'center':
                if bounds is None:
                    bounds = _model_bounds_mm(design)
                offset_list = [round((bounds[0][axis_i] + bounds[1][axis_i]) / 2.0, 3) if bounds else 0.0]
            elif not isinstance(ov, bool) and isinstance(ov, (int, float)):
                offset_list = [float(ov)]
            else:
                raise ToolError(f'sections[{idx}].offset must be a number (mm) or "center".')
        else:
            offset_list = [0.0]

        for off_mm in offset_list:
            entry = {
                'axis': axis,
                'offset_mm': round(off_mm, 3),
                'view': view,
                'flip': flip,
                'hatch': hatch,
            }
            if sec_turns:
                entry['rotate'] = sec_turns
            out.append(entry)
    return out


def _origin_plane_for_axis(design, axis):
    root = getattr(design, 'rootComponent', None) if design is not None else None
    if root is None:
        return None
    attr = {'x': 'yZConstructionPlane', 'y': 'xZConstructionPlane', 'z': 'xYConstructionPlane'}[axis]
    return getattr(root, attr, None)


def _plane_axis_sign(plane, axis):
    axis_i = {'x': 0, 'y': 1, 'z': 2}[axis]
    norm = getattr(getattr(plane, 'geometry', None), 'normal', None)
    if norm is not None:
        comp = (getattr(norm, 'x', 0.0), getattr(norm, 'y', 0.0), getattr(norm, 'z', 0.0))[axis_i]
        if comp < 0:
            return -1.0
    return 1.0


def _create_temp_section(design, sl):
    """Create a temporary Fusion SectionAnalysis for slice `sl`, returning the created SectionAnalysis."""
    analyses = getattr(design, 'analyses', None) if design is not None else None
    sec_analyses = getattr(analyses, 'sectionAnalyses', None) if analyses is not None else None
    if sec_analyses is None:
        raise ToolError('Section views are not supported by this Fusion 360 design.')
    plane = _origin_plane_for_axis(design, sl['axis'])
    if plane is None:
        raise ToolError(f'Could not find origin construction plane for section axis "{sl["axis"]}".')
    dist_cm = (sl['offset_mm'] / CM) * _plane_axis_sign(plane, sl['axis'])
    inp = sec_analyses.createInput(plane, dist_cm)
    if sl.get('flip') and hasattr(inp, 'flip'):
        inp.flip()
    if hasattr(inp, 'isHatchShown'):
        try:
            inp.isHatchShown = bool(sl.get('hatch', True))
        except Exception:
            pass
    sec = sec_analyses.add(inp)
    if sec is None:
        raise ToolError(f'Fusion could not create section analysis for {sl["axis"]}={sl["offset_mm"]} mm.')
    if hasattr(sec, 'isHatchShown'):
        try:
            sec.isHatchShown = bool(sl.get('hatch', True))
        except Exception:
            pass
    if hasattr(sec, 'isLightBulbOn'):
        try:
            sec.isLightBulbOn = True
        except Exception:
            pass
    return sec


def capture_viewport(ctx, args):
    app = ctx.app
    viewport = getattr(app, 'activeViewport', None) if app is not None else None
    if viewport is None:
        raise ToolError('No active 3D viewport is available.')

    sections = _expand_sections(args.get('sections'), getattr(ctx, 'design', None))
    default_turns = _parse_rotations(args.get('rotate'), 'rotate') if 'rotate' in args else []
    raw_views = args.get('views')
    if raw_views is None:
        raw_list = [] if sections else ['iso']
    elif isinstance(raw_views, (str, dict)):
        raw_list = [raw_views]
    elif isinstance(raw_views, list):
        raw_list = [v for v in raw_views if not (isinstance(v, str) and not v.strip())]
    else:
        raise ToolError('views must be a list of view names or rotated view objects.')
    if not raw_list and not sections:
        raise ToolError('Provide at least one view or section to capture.')
    if len(raw_list) > 4:
        raise ToolError('views must contain between 1 and 4 view names.')
    views = [_parse_view_spec(v, i, default_turns) for i, v in enumerate(raw_list)]
    total_shots = len(views) + len(sections)
    if total_shots > MAX_TOTAL_SHOTS:
        raise ToolError(f'At most {MAX_TOTAL_SHOTS} total images (views + sections) can be captured per call (got {total_shots}).')

    fit = bool(args.get('fit', True))
    width = _clamp_dim(args.get('width'), DEFAULT_WIDTH)
    height = _clamp_dim(args.get('height'), DEFAULT_HEIGHT)
    report = getattr(ctx, 'progress', None)
    design = getattr(ctx, 'design', None)
    raw_focus = args.get('focus')
    frame_bounds_cm = _parse_focus_bounds_cm(raw_focus, design) if raw_focus is not None else (_bounds_cm(design) if fit else None)
    if raw_focus is not None:
        fit = True

    orig_cam = getattr(viewport, 'camera', None)
    saved_cam_type = _detect_camera_type(app, orig_cam)
    saved_eye = getattr(orig_cam, 'eye', None)
    saved_tgt = getattr(orig_cam, 'target', None)
    saved_up = getattr(orig_cam, 'upVector', None)
    saved_ext = getattr(orig_cam, 'viewExtents', None)
    saved_ortho_ext = None
    if orig_cam is not None and hasattr(orig_cam, 'getExtents'):
        try:
            ext_res = orig_cam.getExtents()
            if isinstance(ext_res, tuple) and len(ext_res) == 3 and ext_res[0]:
                saved_ortho_ext = (ext_res[1], ext_res[2])
        except Exception:
            pass
    saved_persp_angle = None
    if orig_cam is not None and hasattr(orig_cam, 'perspectiveAngle'):
        try:
            saved_persp_angle = orig_cam.perspectiveAngle
        except Exception:
            pass
    snap = (
        (getattr(saved_eye, 'x', 0.0), getattr(saved_eye, 'y', 0.0), getattr(saved_eye, 'z', 0.0)) if saved_eye else None,
        (getattr(saved_tgt, 'x', 0.0), getattr(saved_tgt, 'y', 0.0), getattr(saved_tgt, 'z', 0.0)) if saved_tgt else None,
        (getattr(saved_up, 'x', 0.0), getattr(saved_up, 'y', 0.0), getattr(saved_up, 'z', 1.0)) if saved_up else None,
        saved_ext,
    )
    orig_dirs = None
    if snap[0] and snap[1]:
        orig_dirs = (
            (snap[0][0] - snap[1][0], snap[0][1] - snap[1][1], snap[0][2] - snap[1][2]),
            snap[2] or (0.0, 0.0, 1.0),
        )

    # Save existing SectionAnalysis visibility if we will touch analyses
    analyses = getattr(design, 'analyses', None) if (sections and design is not None) else None
    sec_analyses = getattr(analyses, 'sectionAnalyses', None) if analyses is not None else None
    saved_analyses_bulb = None
    saved_sec_bulbs = []
    if sections and analyses is not None and sec_analyses is not None:
        saved_analyses_bulb = getattr(analyses, 'isLightBulbOn', None)
        for k in range(getattr(sec_analyses, 'count', 0)):
            s_obj = sec_analyses.item(k)
            saved_sec_bulbs.append((s_obj, getattr(s_obj, 'isLightBulbOn', None)))

    images = []
    captured_views = []
    captured_sections = []
    created_secs = []
    shot_idx = 0
    orig_cam_mutated = False
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            for vs in views:
                v_lbl = vs['label']
                if report is not None:
                    report(shot_idx, total_shots, f'Capturing {v_lbl} view')
                if not _set_camera_view(
                    viewport, vs['base'], fit=fit, turns=vs['rotate'], orig_dirs=orig_dirs,
                    cam_type=saved_cam_type, bounds_cm=frame_bounds_cm, img_w=width, img_h=height,
                    fov_y=saved_persp_angle,
                ):
                    orig_cam_mutated = True
                out_path = pathlib.Path(tmp_dir) / f'view_{shot_idx}.png'
                ok = viewport.saveAsImageFile(str(out_path), width, height)
                if not ok or not out_path.exists():
                    raise ToolError(f'Fusion could not render the "{v_lbl}" viewport image.')
                b64 = base64.b64encode(out_path.read_bytes()).decode('ascii')
                images.append({'mime_type': 'image/png', 'data': b64})
                captured_views.append(v_lbl)
                shot_idx += 1

            if sections:
                # Hide pre-existing section analyses while capturing temporary slices
                for s_obj, _ in saved_sec_bulbs:
                    if hasattr(s_obj, 'isLightBulbOn'):
                        try:
                            s_obj.isLightBulbOn = False
                        except Exception:
                            pass

                prev_sec = None
                for sl in sections:
                    s_turns = sl.get('rotate') or ()
                    v_disp = _format_view_label(sl['view'], s_turns)
                    sl_lbl = f'section {sl["axis"].upper()}={sl["offset_mm"]:g} mm ({v_disp})'
                    if report is not None:
                        report(shot_idx, total_shots, f'Capturing {sl_lbl}')
                    # Create the new slice BEFORE hiding the previous one (and delete all temp slices
                    # only in outer finally): deleting or hiding the last SectionAnalysis causes Fusion
                    # to auto-disable `design.analyses.isLightBulbOn`, making subsequent slices uncut.
                    sec = _create_temp_section(design, sl)
                    created_secs.append(sec)
                    if prev_sec is not None and hasattr(prev_sec, 'isLightBulbOn'):
                        try:
                            prev_sec.isLightBulbOn = False
                        except Exception:
                            pass
                    prev_sec = sec
                    if analyses is not None and hasattr(analyses, 'isLightBulbOn'):
                        try:
                            analyses.isLightBulbOn = True
                        except Exception:
                            pass
                    if hasattr(sec, 'isLightBulbOn'):
                        try:
                            sec.isLightBulbOn = True
                        except Exception:
                            pass
                    if not _set_camera_view(
                        viewport, sl['view'], fit=fit, turns=s_turns, orig_dirs=orig_dirs,
                        cam_type=saved_cam_type, bounds_cm=frame_bounds_cm, img_w=width, img_h=height,
                        fov_y=saved_persp_angle,
                    ):
                        orig_cam_mutated = True
                    out_path = pathlib.Path(tmp_dir) / f'section_{shot_idx}_{sl["axis"]}.png'
                    ok = viewport.saveAsImageFile(str(out_path), width, height)
                    if not ok or not out_path.exists():
                        raise ToolError(f'Fusion could not render {sl_lbl}.')
                    b64 = base64.b64encode(out_path.read_bytes()).decode('ascii')
                    images.append({'mime_type': 'image/png', 'data': b64})
                    meta = {k: v for k, v in sl.items() if k != 'rotate'}
                    if s_turns:
                        meta['rotate'] = [{'axis': ax, 'angle': ang} for ax, ang in s_turns]
                    captured_sections.append(meta)
                    shot_idx += 1

            if report is not None:
                report(total_shots, total_shots, 'Done')
    except InterruptedError:
        raise ToolError('Viewport capture stopped by user.')
    finally:
        # Delete all temporary sections now that capturing is done
        for sec in created_secs:
            try:
                sec.deleteMe()
            except Exception:
                pass
        # Restore pre-existing section analyses
        for s_obj, prev_bulb in saved_sec_bulbs:
            if prev_bulb is not None and hasattr(s_obj, 'isLightBulbOn'):
                try:
                    s_obj.isLightBulbOn = prev_bulb
                except Exception:
                    pass
        if analyses is not None and saved_analyses_bulb is not None and hasattr(analyses, 'isLightBulbOn'):
            try:
                analyses.isLightBulbOn = saved_analyses_bulb
            except Exception:
                pass
        # Restore user's original camera state
        if orig_cam is not None and (fit or any(v['base'] != 'current' or v['rotate'] for v in views) or sections):
            try:
                try:
                    import adsk.core
                    pt_cls = getattr(adsk.core, 'Point3D', None)
                    vec_cls = getattr(adsk.core, 'Vector3D', None)
                except ImportError:
                    pt_cls, vec_cls = None, None
                # Restore the original untouched `orig_cam` directly (never a bare Camera.create() whose
                # uninitialized extents would zoom the user's viewport into the model). Only rewrite the
                # vector fields when a mock fallback mutated `orig_cam` in place.
                _apply_camera_type(orig_cam, saved_cam_type)
                if orig_cam_mutated:
                    if snap[0]:
                        _assign_vec(orig_cam, 'eye', snap[0], pt_cls)
                    if snap[1]:
                        _assign_vec(orig_cam, 'target', snap[1], pt_cls)
                    if snap[2]:
                        _assign_vec(orig_cam, 'upVector', snap[2], vec_cls)
                    ortho_t, _, _ = _camera_type_enum()
                    if saved_cam_type == ortho_t:
                        if saved_ortho_ext is not None and hasattr(orig_cam, 'setExtents'):
                            try:
                                orig_cam.setExtents(saved_ortho_ext[0], saved_ortho_ext[1])
                            except Exception:
                                pass
                        elif snap[3] is not None and hasattr(orig_cam, 'viewExtents'):
                            try:
                                orig_cam.viewExtents = snap[3]
                            except Exception:
                                pass
                    elif saved_cam_type is not None:
                        if saved_persp_angle is not None and hasattr(orig_cam, 'perspectiveAngle'):
                            try:
                                orig_cam.perspectiveAngle = _clean_fov_rad(saved_persp_angle)
                            except Exception:
                                pass
                    elif snap[3] is not None and hasattr(orig_cam, 'viewExtents'):
                        try:
                            orig_cam.viewExtents = snap[3]
                        except Exception:
                            pass
                if hasattr(orig_cam, 'isSmoothTransition'):
                    orig_cam.isSmoothTransition = False
                if hasattr(orig_cam, 'isFitView'):
                    orig_cam.isFitView = False
                prev_end_type = getattr(getattr(viewport, 'camera', None), 'cameraType', None)
                viewport.camera = orig_cam
                if saved_cam_type is not None and prev_end_type != saved_cam_type:
                    _pump_ui(1)
                    _apply_camera_type(orig_cam, saved_cam_type)
                    viewport.camera = orig_cam
                if hasattr(viewport, 'refresh'):
                    viewport.refresh()
            except Exception:
                pass

    out = {
        'views': captured_views,
        'width': width,
        'height': height,
        'count': len(images),
        'images': images,
    }
    if captured_sections:
        out['sections'] = captured_sections
    if raw_focus is not None:
        out['focus'] = raw_focus
    return out


_TOOLS = {'capture_viewport': capture_viewport}


def label(name, args, result):
    a = args or {}
    err = isinstance(result, dict) and result.get('error')
    if name == 'capture_viewport':
        parts = []
        views = (isinstance(result, dict) and result.get('views')) or (a.get('views') if not a.get('sections') else [])
        if isinstance(views, str):
            views = [views]
        if views:
            parts.append(', '.join(str(v) for v in views))
        secs = (isinstance(result, dict) and result.get('sections')) or a.get('sections') or []
        if secs:
            parts.append(f'{len(secs)} section' + ('s' if len(secs) != 1 else ''))
        v_str = ' + '.join(parts) or 'iso'
        what = f'Captured viewport ({v_str})'
    else:
        what = f'Called {name}'
    return f'{what} (failed: {err})' if err else what


class ViewToolkit(BaseToolkit):
    """Viewport screenshot capture for vision-capable models."""
    id = 'view'
    name = 'Viewport capture'
    order = 15
    needs = ('images',)

    def tools(self):
        return [dict(t) for t in TOOL_SPECS]

    def run(self, name, args, ctx):
        fn = _TOOLS.get(name)
        if not fn:
            raise ToolError(f'Unknown tool "{name}".')
        return fn(ctx, args or {})

    def label(self, name, args, result):
        return label(name, args, result)

    def review(self, ctx):
        views = ['iso', 'front', 'right', 'top']
        res = capture_viewport(ctx, {'views': views})
        return {
            'name': 'capture_viewport',
            'label': label('capture_viewport', {'views': views}, res),
            'images': res.get('images') or [],
        }
