"""Physical material and color/appearance resolution for VibeShaper.

Resolves human-friendly material names (e.g. "Brass", "Aluminum 6061", "Stainless Steel",
"PETG", "PLA", "ABS", "TPU", "Wood") against Autodesk Fusion 360's built-in Material Libraries
and resolves colors (hex "#ff6600", RGB [255, 102, 0], or named colors like "orange", "matte black",
"clear") into reusable Fusion Appearances.

Pure stdlib (imports `adsk` lazily only when applying inside Fusion) so it can be unit-tested
without Fusion 360.
"""
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Common named colors -> (R, G, B, A) in 0..255
NAMED_COLORS: Dict[str, Tuple[int, int, int, int]] = {
    'white': (242, 242, 242, 255),
    'off_white': (235, 232, 224, 255),
    'ivory': (245, 240, 225, 255),
    'cream': (240, 232, 210, 255),
    'black': (32, 34, 38, 255),
    'charcoal': (54, 58, 64, 255),
    'gray': (138, 142, 148, 255),
    'grey': (138, 142, 148, 255),
    'dark_gray': (74, 78, 84, 255),
    'dark_grey': (74, 78, 84, 255),
    'light_gray': (196, 200, 206, 255),
    'light_grey': (196, 200, 206, 255),
    'silver': (198, 202, 208, 255),
    'red': (204, 42, 42, 255),
    'dark_red': (142, 24, 28, 255),
    'crimson': (184, 28, 46, 255),
    'orange': (232, 112, 28, 255),
    'amber': (228, 160, 24, 255),
    'yellow': (236, 200, 36, 255),
    'gold': (212, 175, 55, 255),
    'brass': (196, 166, 78, 255),
    'bronze': (168, 116, 62, 255),
    'copper': (198, 118, 78, 255),
    'green': (46, 154, 74, 255),
    'dark_green': (26, 98, 48, 255),
    'lime': (132, 204, 42, 255),
    'olive': (112, 122, 54, 255),
    'teal': (24, 148, 148, 255),
    'cyan': (38, 184, 212, 255),
    'blue': (42, 110, 212, 255),
    'light_blue': (104, 168, 232, 255),
    'sky_blue': (104, 168, 232, 255),
    'dark_blue': (28, 62, 134, 255),
    'navy': (26, 46, 98, 255),
    'indigo': (68, 56, 164, 255),
    'purple': (128, 64, 186, 255),
    'violet': (138, 72, 198, 255),
    'magenta': (198, 46, 138, 255),
    'pink': (232, 118, 164, 255),
    'brown': (132, 84, 48, 255),
    'tan': (202, 174, 136, 255),
    'beige': (218, 204, 178, 255),
    'clear': (235, 242, 248, 80),
    'transparent': (235, 242, 248, 80),
    'translucent': (235, 242, 248, 140),
}

# Material name aliases -> ordered Fusion 360 Material Library search candidates
MATERIAL_ALIASES: Dict[str, Tuple[str, ...]] = {
    'aluminum': ('Aluminum 6061', 'Aluminum', 'Aluminum 6061-T6'),
    'aluminium': ('Aluminum 6061', 'Aluminum', 'Aluminum 6061-T6'),
    'al': ('Aluminum 6061', 'Aluminum'),
    'al6061': ('Aluminum 6061', 'Aluminum'),
    '6061': ('Aluminum 6061', 'Aluminum'),
    'al7075': ('Aluminum 7075', 'Aluminum 6061', 'Aluminum'),
    '7075': ('Aluminum 7075', 'Aluminum 6061', 'Aluminum'),
    'anodized_aluminum': ('Aluminum 6061', 'Aluminum'),
    'anodized_aluminium': ('Aluminum 6061', 'Aluminum'),
    'steel': ('Steel', 'Steel, Mild'),
    'mild_steel': ('Steel, Mild', 'Steel'),
    'carbon_steel': ('Steel, Carbon', 'Steel'),
    'stainless_steel': ('Steel, Stainless', 'Stainless Steel', 'Steel, Stainless 304', 'Steel, Stainless 316'),
    'stainless': ('Steel, Stainless', 'Stainless Steel'),
    'ss304': ('Steel, Stainless 304', 'Steel, Stainless', 'Stainless Steel'),
    'ss316': ('Steel, Stainless 316', 'Steel, Stainless', 'Stainless Steel'),
    '304': ('Steel, Stainless 304', 'Steel, Stainless'),
    '316': ('Steel, Stainless 316', 'Steel, Stainless'),
    'brass': ('Brass', 'Brass, Soft Yellow'),
    'bronze': ('Bronze', 'Bronze, Commercial'),
    'copper': ('Copper',),
    'titanium': ('Titanium', 'Titanium 6Al-4V'),
    'cast_iron': ('Iron, Cast', 'Cast Iron', 'Iron'),
    'iron': ('Iron, Cast', 'Iron', 'Steel'),
    'chrome': ('Chromium', 'Chrome', 'Steel, Stainless'),
    'zinc': ('Zinc',),
    'gold': ('Gold',),
    'silver': ('Silver',),
    'petg': ('PETG', 'PET Plastic', 'PET', 'ABS Plastic', 'Plastic'),
    'pet': ('PET Plastic', 'PET', 'ABS Plastic'),
    'pla': ('PLA', 'ABS Plastic', 'Plastic'),
    'abs': ('ABS Plastic', 'ABS', 'Plastic'),
    'asa': ('ASA', 'ABS Plastic', 'Plastic'),
    'nylon': ('Nylon 6', 'Nylon 6/6', 'Nylon', 'PA 12'),
    'pa12': ('PA 12', 'Nylon 12', 'Nylon 6', 'Nylon'),
    'pa6': ('Nylon 6', 'Nylon'),
    'tpu': ('TPU', 'Silicone', 'Rubber, Soft', 'Rubber'),
    'tpe': ('Rubber, Soft', 'Silicone', 'Rubber'),
    'rubber': ('Rubber, Soft', 'Rubber', 'Silicone'),
    'silicone': ('Silicone', 'Rubber, Soft'),
    'acrylic': ('Acrylic (Clear)', 'Acrylic', 'PMMA'),
    'pmma': ('Acrylic (Clear)', 'Acrylic'),
    'polycarbonate': ('Polycarbonate, Clear', 'Polycarbonate'),
    'pc': ('Polycarbonate, Clear', 'Polycarbonate'),
    'pom': ('Acetal Resin, White', 'Acetal', 'Delrin', 'ABS Plastic'),
    'delrin': ('Acetal Resin, White', 'Acetal', 'ABS Plastic'),
    'acetal': ('Acetal Resin, White', 'Acetal', 'ABS Plastic'),
    'polypropylene': ('Polypropylene',),
    'pp': ('Polypropylene',),
    'hdpe': ('Polyethylene, High Density', 'Polyethylene'),
    'peek': ('PEEK', 'Polyetheretherketone', 'ABS Plastic'),
    'resin': ('ABS Plastic', 'Acrylic (Clear)', 'Plastic'),
    'plastic': ('ABS Plastic', 'Plastic'),
    'carbon_fiber': ('Carbon Fiber Reinforced Polymer', 'Carbon Fiber'),
    'cfrp': ('Carbon Fiber Reinforced Polymer', 'Carbon Fiber'),
    'fiberglass': ('Glass Fiber Reinforced Polymer', 'Fiberglass'),
    'fr4': ('Glass Fiber Reinforced Polymer', 'Fiberglass'),
    'glass': ('Glass',),
    'wood': ('Wood', 'Oak', 'Pine', 'Walnut', 'Birch'),
    'plywood': ('Plywood', 'Wood'),
    'mdf': ('MDF', 'Wood'),
    'oak': ('Oak', 'Wood'),
    'walnut': ('Walnut', 'Wood'),
    'pine': ('Pine', 'Wood'),
    'bamboo': ('Bamboo', 'Wood'),
    'ceramic': ('Ceramic', 'Porcelain'),
}

_METALLIC_HINTS = (
    'alumin', 'steel', 'brass', 'bronze', 'copper', 'titanium', 'iron',
    'chrome', 'chromium', 'gold', 'silver', 'nickel', 'zinc', 'metal', 'anodized', 'metallic',
)
_GLOSSY_HINTS = ('gloss', 'glossy', 'polished', 'shiny', 'petg', 'acrylic', 'glass', 'enamel')
_MATTE_HINTS = ('matte', 'satin', 'rough', 'pla', 'wood', 'rubber', 'tpu', 'nylon', 'ceramic', 'cf', 'carbon')

_HEX_RE = re.compile(r'^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$')

JS_COLOR = {
    'anyOf': [
        {'type': 'string'},
        {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 4},
    ]
}


def _norm(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '_', str(text or '').strip().lower()).strip('_')


def parse_color(spec: Any) -> Optional[Tuple[int, int, int, int, Optional[float], Optional[bool]]]:
    """Parse a color spec into `(r, g, b, a, roughness_hint, metallic_hint)`, or None if it is
    an arbitrary Fusion Appearance Library name.

    Supported formats:
    - Hex strings: `"#ff6600"`, `"#f60"`, `"#ff660080"` (RRGGBBAA)
    - Named colors (with optional finish modifiers like `"matte black"`, `"glossy red"`, `"metallic blue"`,
      `"translucent green"`): `"orange"`, `"dark gray"`, `"silver"`, `"clear"`, etc.
    - RGB/RGBA arrays: `[255, 102, 0]` or `[255, 102, 0, 180]` (0..255)
    """
    if isinstance(spec, list):
        if len(spec) not in (3, 4):
            return None
        vals = []
        for x in spec:
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                return None
            vals.append(max(0, min(255, int(round(x)))))
        if len(vals) == 3:
            vals.append(255)
        return (vals[0], vals[1], vals[2], vals[3], None, None)

    if not isinstance(spec, str):
        return None
    s = spec.strip()
    if not s:
        return None

    m = _HEX_RE.match(s)
    if m:
        h = m.group(1)
        if len(h) == 3:
            r, g, b, a = int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16), 255
        elif len(h) == 6:
            r, g, b, a = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255
        else:
            r, g, b, a = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16)
        return (r, g, b, a, None, None)

    key = _norm(s)
    if key in NAMED_COLORS:
        r, g, b, a = NAMED_COLORS[key]
        is_metal = key in ('silver', 'gold', 'brass', 'bronze', 'copper')
        return (r, g, b, a, 0.25 if is_metal else None, True if is_metal else None)

    # Strip finish modifiers like "matte black", "glossy orange", "anodized blue", "translucent red"
    tokens = key.split('_')
    rough_hint: Optional[float] = None
    metal_hint: Optional[bool] = None
    alpha_override: Optional[int] = None
    kept = []
    for tok in tokens:
        if tok in ('matte', 'flat'):
            rough_hint = 0.72
        elif tok in ('satin', 'semi'):
            rough_hint = 0.48
        elif tok in ('gloss', 'glossy', 'shiny', 'polished'):
            rough_hint = 0.18
        elif tok in ('metallic', 'metal', 'anodized', 'brushed'):
            metal_hint = True
            if tok == 'brushed':
                rough_hint = 0.35
        elif tok in ('translucent', 'transparent', 'clear') and len(tokens) > 1:
            alpha_override = 110 if tok == 'translucent' else 80
        else:
            kept.append(tok)

    rem_key = '_'.join(kept)
    if rem_key in NAMED_COLORS:
        r, g, b, a = NAMED_COLORS[rem_key]
        if alpha_override is not None:
            a = alpha_override
        if metal_hint is None and rem_key in ('silver', 'gold', 'brass', 'bronze', 'copper'):
            metal_hint = True
        return (r, g, b, a, rough_hint, metal_hint)

    return None


def check_color(spec: Any, where: str) -> None:
    """Validate a DSL `color` value (string or [r, g, b] / [r, g, b, a])."""
    if isinstance(spec, str):
        if not spec.strip():
            raise ValueError(f'{where}: color must be a non-empty string or [r, g, b]')
        if spec.strip().startswith('#') and not _HEX_RE.match(spec.strip()):
            raise ValueError(f'{where}: hex color {spec!r} must be #RGB, #RRGGBB, or #RRGGBBAA')
        return
    if isinstance(spec, list):
        if len(spec) not in (3, 4) or any(
            isinstance(x, bool) or not isinstance(x, (int, float)) or not (0 <= x <= 255)
            for x in spec
        ):
            raise ValueError(f'{where}: color array must be [r, g, b] or [r, g, b, a] with values 0..255')
        return
    raise ValueError(f'{where}: color must be a hex string, color name, or [r, g, b]')


def _coll_items(coll: Any) -> List[Any]:
    if coll is None:
        return []
    try:
        return [coll.item(i) for i in range(coll.count)]
    except Exception:
        try:
            return list(coll)
        except Exception:
            return []


def _get_app(design: Any) -> Any:
    try:
        import adsk.core
        app = adsk.core.Application.get()
        if app is not None:
            return app
    except Exception:
        pass
    return getattr(design, '_app', None)


def _find_in_collection(coll: Any, candidates: Iterable[str], allow_substring: bool = True) -> Any:
    """Find a Material or Appearance in `coll` matching `candidates` (exact -> case-insensitive -> substring)."""
    if coll is None:
        return None
    cand_list = [str(c).strip() for c in candidates if c and str(c).strip()]
    if not cand_list:
        return None

    # 1. Fast exact lookup via itemByName
    if hasattr(coll, 'itemByName'):
        for c in cand_list:
            try:
                hit = coll.itemByName(c)
                if hit is not None:
                    return hit
            except Exception:
                pass

    items = _coll_items(coll)
    if not items:
        return None

    by_low = {}
    for it in items:
        n = str(getattr(it, 'name', '') or '').strip()
        if n:
            by_low.setdefault(n.lower(), it)

    # 2. Case-insensitive exact match
    for c in cand_list:
        hit = by_low.get(c.lower())
        if hit is not None:
            return hit

    if not allow_substring:
        return None

    # 3. Substring match (prefer shortest name containing the candidate, e.g. "Brass" over "Brass, Aged Dark")
    for c in cand_list:
        cl = c.lower()
        hits = [it for low, it in by_low.items() if cl in low]
        if hits:
            hits.sort(key=lambda it: len(str(getattr(it, 'name', ''))))
            return hits[0]
    return None


def find_material(design: Any, material_name: str, app: Any = None) -> Any:
    """Resolve a human-friendly material name to a Fusion `Material` from `design.materials` or `app.materialLibraries`."""
    raw = str(material_name or '').strip()
    if not raw:
        return None
    key = _norm(raw)
    candidates: List[str] = [raw]
    if key in MATERIAL_ALIASES:
        candidates.extend(MATERIAL_ALIASES[key])
    else:
        # Check if any alias keyword appears as a token (e.g. "black petg" -> petg, "6061 aluminum" -> aluminum)
        for alias_k, alias_vals in MATERIAL_ALIASES.items():
            if len(alias_k) >= 3 and re.search(rf'(?:^|_){re.escape(alias_k)}(?:$|_)', key):
                candidates.extend(alias_vals)

    # Deduplicate preserving order
    seen = set()
    uniq = [c for c in candidates if not (c.lower() in seen or seen.add(c.lower()))]

    # 1. Check materials already in this design
    hit = _find_in_collection(getattr(design, 'materials', None), uniq, allow_substring=True)
    if hit is not None:
        return hit

    # 2. Search Fusion Material Libraries (preferring exact/alias match across all libs before substring)
    app = app or _get_app(design)
    libs = _coll_items(getattr(app, 'materialLibraries', None))
    # Put libraries containing "material" first so physical materials are found before appearance-only libs
    libs.sort(key=lambda lib: 0 if 'material' in str(getattr(lib, 'name', '')).lower() else 1)

    for allow_sub in (False, True):
        for lib in libs:
            hit = _find_in_collection(getattr(lib, 'materials', None), uniq, allow_substring=allow_sub)
            if hit is not None:
                return hit
    return None


def _is_metallic(material_name: Optional[str], metal_hint: Optional[bool]) -> bool:
    if metal_hint is not None:
        return metal_hint
    low = str(material_name or '').lower()
    return any(w in low for w in _METALLIC_HINTS)


def _infer_roughness(material_name: Optional[str], rough_hint: Optional[float], metallic: bool) -> float:
    if rough_hint is not None:
        return max(0.0, min(1.0, float(rough_hint)))
    low = str(material_name or '').lower()
    if any(w in low for w in _GLOSSY_HINTS):
        return 0.28
    if any(w in low for w in _MATTE_HINTS):
        return 0.62
    return 0.25 if metallic else 0.42


def _set_appearance_color_props(appearance: Any, color_obj: Any, roughness: float) -> None:
    """Set color & roughness on a Fusion Appearance using modern properties with legacy ColorProperty fallback."""
    try:
        appearance.color = color_obj
        try:
            appearance.roughness = roughness
        except Exception:
            pass
        return
    except Exception:
        pass

    props = getattr(appearance, 'appearanceProperties', None)
    if props is None:
        return
    for pid in ('opaque_albedo', 'metal_f0', 'transparent_color', 'surface_albedo', 'plastic_color', 'generic_diffuse'):
        try:
            p = props.itemById(pid)
            if p is not None and hasattr(p, 'value'):
                p.value = color_obj
                return
        except Exception:
            pass
    for p in _coll_items(props):
        otype = str(getattr(p, 'objectType', '') or '')
        if 'ColorProperty' in otype and hasattr(p, 'value'):
            try:
                p.value = color_obj
                return
            except Exception:
                pass


def find_or_create_appearance(
    design: Any,
    color_spec: Any,
    material_name: Optional[str] = None,
    roughness: Optional[float] = None,
    app: Any = None,
) -> Any:
    """Resolve a DSL `color` (hex, RGB, named color, or Fusion Appearance Library name) into a Fusion `Appearance`."""
    if color_spec is None:
        return None
    design_apps = getattr(design, 'appearances', None)
    app = app or _get_app(design)
    parsed = parse_color(color_spec)

    if parsed is None:
        # Treat as an explicit Fusion Appearance Library name (e.g. "Anodized - Blue")
        cname = str(color_spec).strip()
        hit = _find_in_collection(design_apps, [cname], allow_substring=True)
        if hit is not None:
            return hit
        libs = _coll_items(getattr(app, 'materialLibraries', None))
        for allow_sub in (False, True):
            for lib in libs:
                hit = _find_in_collection(getattr(lib, 'appearances', None), [cname], allow_substring=allow_sub)
                if hit is not None:
                    return hit
        return None

    r, g, b, a, rough_hint, metal_hint = parsed
    metallic = _is_metallic(material_name, metal_hint)
    rough = _infer_roughness(material_name, roughness if roughness is not None else rough_hint, metallic)
    tag = 'metal' if metallic else ('clear' if a < 255 else 'opaque')
    hex_key = f'#{r:02x}{g:02x}{b:02x}' + (f'{a:02x}' if a < 255 else '')
    ap_name = f'VibeShaper {hex_key} ({tag} {int(round(rough * 100))})'

    # Reuse existing appearance in this design if already created
    if design_apps is not None and hasattr(design_apps, 'itemByName'):
        try:
            existing = design_apps.itemByName(ap_name)
            if existing is not None:
                return existing
        except Exception:
            pass

    if design_apps is None:
        return None

    try:
        import adsk.core
        color_obj = adsk.core.Color.create(r, g, b, a)
        surf_types = getattr(adsk.core, 'AppearanceSurfaceTypes', None)
    except Exception:
        color_obj = None
        surf_types = None

    new_ap = None
    # Preferred modern Fusion API: design.appearances.add(name, surfaceType)
    if hasattr(design_apps, 'add'):
        try:
            if surf_types is not None:
                if metallic and hasattr(surf_types, 'MetallicAppearanceSurface'):
                    st = surf_types.MetallicAppearanceSurface
                elif a < 255 and hasattr(surf_types, 'TransparentAppearanceSurface'):
                    st = surf_types.TransparentAppearanceSurface
                else:
                    st = getattr(surf_types, 'OpaqueAppearanceSurface', 0)
                new_ap = design_apps.add(ap_name, st)
            else:
                new_ap = design_apps.add(ap_name)
        except Exception:
            try:
                new_ap = design_apps.add(ap_name)
            except Exception:
                new_ap = None

    # Fallback for older Fusion builds: copy a base appearance from the library and tint it
    if new_ap is None and hasattr(design_apps, 'addByCopy'):
        base_candidates = (
            ('Aluminum - Satin', 'Steel - Satin', 'Brass - Satin')
            if metallic
            else ('Plastic - Matte (White)', 'Plastic - Glossy (White)', 'Paint - Enamel Glossy (White)')
        )
        base_ap = _find_in_collection(design_apps, base_candidates, allow_substring=True)
        if base_ap is None:
            for lib in _coll_items(getattr(app, 'materialLibraries', None)):
                base_ap = _find_in_collection(getattr(lib, 'appearances', None), base_candidates, allow_substring=True)
                if base_ap is not None:
                    break
        if base_ap is not None:
            try:
                new_ap = design_apps.addByCopy(base_ap, ap_name)
            except Exception:
                new_ap = None

    if new_ap is not None and color_obj is not None:
        _set_appearance_color_props(new_ap, color_obj, rough)
    return new_ap


def apply_finish(
    design: Any,
    comp: Any = None,
    bodies: Optional[Iterable[Any]] = None,
    occurrence: Any = None,
    material: Optional[str] = None,
    color: Any = None,
    roughness: Optional[float] = None,
    material_hint: Optional[str] = None,
    app: Any = None,
) -> Dict[str, Any]:
    """Apply physical `material` and/or `color` appearance to a component, bodies, or occurrence.

    Safe no-op if neither is provided or if Fusion libraries aren't available in a mock.
    Always assigns `material` before `color` so a custom color overrides the material's default
    visual look while keeping the physical material's density/properties.
    """
    applied: Dict[str, Any] = {'material': None, 'appearance': None}
    if not material and color is None:
        return applied

    body_list = list(bodies) if bodies is not None else []
    if bodies is None and comp is not None and hasattr(comp, 'bRepBodies'):
        body_list = _coll_items(comp.bRepBodies)

    if material:
        mat = find_material(design, material, app=app)
        if mat is not None:
            applied['material'] = getattr(mat, 'name', material)
            if comp is not None:
                try:
                    comp.material = mat
                except Exception:
                    pass
            for b in body_list:
                try:
                    b.material = mat
                except Exception:
                    pass

    if color is not None:
        ap = find_or_create_appearance(
            design, color, material_name=material or material_hint, roughness=roughness, app=app,
        )
        if ap is not None:
            applied['appearance'] = getattr(ap, 'name', str(color))
            if occurrence is not None:
                try:
                    occurrence.appearance = ap
                except Exception:
                    pass
            for b in body_list:
                try:
                    b.appearance = ap
                except Exception:
                    pass

    return applied


def format_appearance_color(ap: Any) -> Optional[str]:
    """Read a Fusion Appearance's primary color back as `#rrggbb` (or `#rrggbbaa` if translucent)."""
    if ap is None:
        return None
    c = getattr(ap, 'color', None)
    if c is not None and all(hasattr(c, ch) for ch in ('red', 'green', 'blue')):
        r, g, b = int(c.red), int(c.green), int(c.blue)
        a = int(getattr(c, 'opacity', 255))
        return f'#{r:02x}{g:02x}{b:02x}' + (f'{a:02x}' if a < 255 else '')
    name = str(getattr(ap, 'name', '') or '').strip()
    m = re.search(r'#([0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?)', name)
    if m:
        return '#' + m.group(1).lower()
    return name or None
