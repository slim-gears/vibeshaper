"""JSON DSL -> Fusion 360 parametric timeline.

validate() is pure stdlib (testable outside Fusion); execute() needs Fusion's adsk modules.
All lengths default to mm. Any length may be a number, a literal ("20 mm") or an
expression over user parameters ("box_width - 2 * wall_thick").
"""
import heapq
import json
import pathlib
import re

try:
    from . import features, joints, materials, shapes
    from .features._helpers import need as _need
except ImportError:  # run as a plain script (tests)
    import features
    import joints
    import materials
    import shapes
    from features._helpers import need as _need

PLANES = features.PLANES
AXES = features.AXES
MODES = features.MODES
NAME_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')

# JSON schema of the DSL, for providers that can constrain their reply to a schema.
# validate() below is still the authority.
_JS_LEN = {'type': ['string', 'number']}
_BASE_STEP_PROPERTIES = {
    'op': {'enum': []},
    'id': {'type': 'string'},
}

JSON_SCHEMA = {
    'type': 'object',
    'properties': {
        'name': {'type': 'string'},
        'material': {'type': 'string'},
        'color': materials.JS_COLOR,
        'parameters': {
            'type': 'object',
            'additionalProperties': _JS_LEN
        },
        'timeline': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': dict(_BASE_STEP_PROPERTIES),
                'required': ['op']
            }
        }
    },
    'required': ['parameters', 'timeline'],
}


def refresh_schema():
    """Rebuild the timeline step op enum and properties in place from feature + shape plugins."""
    step = JSON_SCHEMA['properties']['timeline']['items']
    props = step['properties']
    props.clear()
    props.update(_BASE_STEP_PROPERTIES)
    ops_enum = []
    props['op'] = {'enum': ops_enum}
    for feat in features.get_all_features():
        if feat.op not in ops_enum:
            ops_enum.append(feat.op)
        for key, spec in feat.get_schema().items():
            props.setdefault(key, spec)
    for shape in shapes.get_all_shapes():
        if shape.op not in ops_enum:
            ops_enum.append(shape.op)
        for key, spec in shape.schema.items():
            props.setdefault(key, spec)


refresh_schema()
features.on_change(refresh_schema)
shapes.on_change(refresh_schema)

BOM_UNITS_LENGTH = {'mm': 1.0, 'cm': 10.0, 'm': 1000.0}
BOM_KEYS = ('category', 'item', 'qty', 'unit', 'length', 'stock', 'round', 'whole', 'note', 'link')
MAX_ASSEMBLY_DEPTH = 8
_BASE_JOINT_PROPERTIES = {
    'id': {'type': 'string'},
    'name': {'type': 'string'},
    'type': {'enum': []},
}
_JS_BOM = {'type': 'array', 'items': {'type': 'object', 'properties': {
    'category': {'type': 'string'}, 'item': {'type': 'string'}, 'qty': _JS_LEN, 'unit': {'type': 'string'},
    'length': _JS_LEN, 'stock': {'type': 'array', 'items': {'type': 'number'}}, 'round': {'type': 'number'},
    'whole': {'type': 'boolean'}, 'note': {'type': 'string'}, 'link': {'type': 'string'},
}, 'required': ['category', 'item']}}
_JS_JOINTS = {
    'type': 'array',
    'items': {'type': 'object', 'properties': dict(_BASE_JOINT_PROPERTIES), 'required': ['type']},
}
_JS_INSTANCES = {
    'type': 'array',
    'items': {'type': 'object', 'properties': {
        'component': {'type': 'string'},
        'id': {'type': 'string'},
        'color': materials.JS_COLOR,
        'grounded': {'type': 'boolean'},
        'position': {'type': 'array', 'items': _JS_LEN, 'minItems': 3, 'maxItems': 3},
        'rotate': {'type': 'array', 'items': {'type': 'object', 'properties': {
            'axis': {'enum': list(AXES)}, 'angle': _JS_LEN}, 'required': ['axis', 'angle']}},
    }, 'required': ['component']},
}
_JS_COMPONENT = {'type': 'object', 'properties': {
    'id': {'type': 'string'},
    'name': {'type': 'string'},
    'material': {'type': 'string'},
    'color': materials.JS_COLOR,
    'bom': _JS_BOM,
    'include': {'type': 'string'},
    'parameters': {'type': 'object', 'additionalProperties': _JS_LEN},
    'timeline': JSON_SCHEMA['properties']['timeline'],
    'components': {'type': 'array'},
    'instances': _JS_INSTANCES,
    'joints': _JS_JOINTS,
}, 'required': ['id']}
JSON_SCHEMA['properties']['bom'] = _JS_BOM
JSON_SCHEMA['properties']['components'] = {'type': 'array', 'items': _JS_COMPONENT}
JSON_SCHEMA['properties']['instances'] = _JS_INSTANCES
JSON_SCHEMA['properties']['joints'] = _JS_JOINTS


def refresh_joints_schema():
    """Rebuild the joint type enum and properties in place from registered joint plugins."""
    props = _JS_JOINTS['items']['properties']
    props.clear()
    props.update(_BASE_JOINT_PROPERTIES)
    types_enum = []
    props['type'] = {'enum': types_enum}
    for jp in joints.get_all_joints():
        if jp.type not in types_enum:
            types_enum.append(jp.type)
        for key, spec in jp.get_schema().items():
            props.setdefault(key, spec)


refresh_joints_schema()
joints.on_change(refresh_joints_schema)


def joints_prompt():
    """Documentation of every registered joint plugin, for the system prompt."""
    return joints.prompt()


def check_bom(items, where):
    """Structural check of bill-of-materials items (a design's, a component's or a shape's)."""
    if not isinstance(items, list):
        raise ValueError(f'{where}: must be a list of items')
    for k, it in enumerate(items):
        w = f'{where}[{k}]'
        _need(it, w, 'category', 'item')
        extra = [key for key in it if key not in BOM_KEYS]
        if extra:
            raise ValueError(f'{w}: unknown keys {extra}; allowed: {BOM_KEYS}')
        for key in ('category', 'item'):
            if not isinstance(it[key], str) or not it[key].strip():
                raise ValueError(f'{w}: {key} must be a non-empty string')
        for key in ('unit', 'note', 'link'):
            if key in it and not isinstance(it[key], str):
                raise ValueError(f'{w}: {key} must be a string')
        for key in ('qty', 'length'):
            if key in it and (isinstance(it[key], bool) or not isinstance(it[key], (str, int, float))):
                raise ValueError(f'{w}: {key} must be a number or an expression')
        if '{length' in it['item'] and 'length' not in it:
            raise ValueError(f'{w}: item uses {{length}} but has no length')
        stock = it.get('stock', [])
        if not (isinstance(stock, list) and all(isinstance(s, (int, float)) and not isinstance(s, bool) and s > 0
                                                for s in stock)):
            raise ValueError(f'{w}: stock must be a list of lengths in mm')
        if stock and 'length' not in it:
            raise ValueError(f'{w}: stock needs a length')
        if 'round' in it and (isinstance(it['round'], bool) or not isinstance(it['round'], (int, float))
                              or it['round'] <= 0):
            raise ValueError(f'{w}: round must be a positive number')
        if 'whole' in it and not isinstance(it['whole'], bool):
            raise ValueError(f'{w}: whole must be true or false')


def features_prompt():
    """What the feature plugins tell the model about their step syntax."""
    return features.prompt()


def feature_rules_prompt():
    """Feature-specific CAD rules contributed by feature plugins."""
    return features.rules_prompt()


def shapes_prompt():
    """What the shape plugins tell the model about themselves ('' when there are none)."""
    return shapes.prompt()


SPEC_BEGIN = '<!-- BEGIN AUTO-GENERATED PLUGINS -->'
SPEC_END = '<!-- END AUTO-GENERATED PLUGINS -->'


def plugin_spec_markdown():
    """Render the Sketch Entities, Timeline Operations, and Shapes reference from registered plugins."""
    ents = features.entities.get_all_entities()
    feats = features.get_all_features()
    shps = shapes.get_all_shapes()
    out = [
        SPEC_BEGIN,
        '<!-- Auto-generated from features/, features/entities/, and shapes/ plugins via dsl.sync_spec(). -->',
        '',
        '## 4. Sketch Entities',
        '',
        'A sketch step contains a non-empty `entities` array. Every entity may include an optional `"id"` to be referenced by sketch constraints.',
    ]
    for i, e in enumerate(ents, 1):
        req = set(getattr(e, 'required', ()))
        keys = [f'`{k}` *(required)*' if k in req else f'`{k}` *(optional)*' for k in e.schema]
        out.extend([
            '',
            f'### 4.{i}. {e.name} (`{e.type}`)',
            '```text',
            e.prompt.strip(),
            '```',
            '* **Keys**: `type` *(required)*' + (', ' + ', '.join(keys) if keys else '') + ', `id` *(optional)*',
        ])
    out.extend([
        '',
        '---',
        '',
        '## 5. Timeline Operations',
        '',
        f'The `timeline` is an ordered array of step objects. Each step specifies `"op"` from the {len(feats)} core operations below or the shape plugins in Section 5.{len(feats) + 1}.',
    ])
    for i, f in enumerate(feats, 1):
        keys = [f'`{k}`' for k in f.get_schema()]
        out.extend([
            '',
            f'### 5.{i}. `{f.op}` ({f.name})',
            '```text',
            f.prompt.strip(),
            '```',
            '* **Step keys**: `op`, `id` *(optional unless required above)*' + (', ' + ', '.join(keys) if keys else ''),
        ])
        if getattr(f, 'rules', ''):
            out.append(f.rules.strip())
    out.extend([
        '',
        f'### 5.{len(feats) + 1}. Shapes (plugin steps)',
        'Ready-made parametric parts and features in `shapes/`. Each expands into ordinary parameters and timeline steps before validation and build, prefixed by its required `"id"` (`<id>_...`). Every preset dimension can be overridden.',
    ])
    for s in shps:
        keys = [f'`{k}`' for k in s.schema if k != 'id']
        out.extend([
            '',
            f'#### `{s.op}` — {s.name}',
            '```text',
            s.prompt.strip(),
            '```',
            '* **Step keys**: `op`, `id` *(required)*' + (', ' + ', '.join(keys) if keys else ''),
        ])
    out.append(SPEC_END)
    return '\n'.join(out)


def sync_spec(path=None):
    """Update the auto-generated plugin reference block inside DSL_SPEC.md if it changed."""
    p = pathlib.Path(path) if path else pathlib.Path(__file__).parent / 'DSL_SPEC.md'
    text = p.read_text(encoding='utf-8')
    if SPEC_BEGIN not in text or SPEC_END not in text:
        raise ValueError(f'{p.name} is missing {SPEC_BEGIN} ... {SPEC_END} markers')
    before, rest = text.split(SPEC_BEGIN, 1)
    _, after = rest.split(SPEC_END, 1)
    updated = before + plugin_spec_markdown() + after
    if updated != text:
        p.write_text(updated, encoding='utf-8', newline='\n')
    return updated


def expand_shapes(d):
    """Replace each shape step (an op a shape plugin adds) with the parameters and plain steps
    that build it, recursing into nested sub-assemblies. Returns d itself when there are none."""
    def has_shape_tl(tl):
        return isinstance(tl, list) and any(isinstance(s, dict) and shapes.get_shape(s.get('op')) for s in tl)

    def has_shape_node(node):
        if not isinstance(node, dict):
            return False
        if has_shape_tl(node.get('timeline')):
            return True
        comps = node.get('components')
        return isinstance(comps, list) and any(has_shape_node(c) for c in comps)

    if not has_shape_node(d):
        return d
    params = dict(d.get('parameters') or {})

    def expand(tl, label):
        cur = tl
        for _ in range(8):
            if not has_shape_tl(cur):
                return cur
            steps = []
            for i, s in enumerate(cur):
                shape = shapes.get_shape(s.get('op')) if isinstance(s, dict) else None
                if not shape:
                    steps.append(s)
                    continue
                where = f'{label}[{i}] ({s["op"]})'
                shape.validate(s, where)
                new_params, new_steps = shape.expand(s)
                clash = [k for k in new_params if k in params]
                if clash:
                    raise ValueError(f'{where}: parameters {clash} already exist; give this step another id')
                params.update(new_params)
                steps.extend(new_steps)
            cur = steps
        raise ValueError(f'{label}: nested shapes exceed maximum depth')

    def expand_node(node, prefix):
        out = dict(node)
        if 'timeline' in node:
            out['timeline'] = expand(node['timeline'], f'{prefix}timeline')
        if 'components' in node and isinstance(node['components'], list):
            out['components'] = [
                expand_node(c, f'{prefix}components[{k}].') if isinstance(c, dict) else c
                for k, c in enumerate(node['components'])
            ]
        return out

    out = expand_node(d, '')
    out['parameters'] = params
    return out


def order_parameters(params):
    """Return `params` topologically ordered so every dependency appears before its users.

    Preserves original key order whenever dependencies allow it (important when a caller
    or JSON serializer sorts keys alphabetically). Raises ValueError on circular dependencies.
    """
    if not params:
        return {}
    keys = list(params)
    idx = {k: i for i, k in enumerate(keys)}
    deps = {}
    dependents = {k: [] for k in keys}
    for k in keys:
        refs = {r for r in re.findall(r'[A-Za-z_]\w*', str(params[k])) if r in idx}
        if k in refs:
            raise ValueError(f'parameters.{k}: depends on itself')
        deps[k] = refs
        for r in refs:
            dependents[r].append(k)
    in_deg = {k: len(deps[k]) for k in keys}
    ready = [idx[k] for k in keys if in_deg[k] == 0]
    heapq.heapify(ready)
    ordered = {}
    while ready:
        k = keys[heapq.heappop(ready)]
        ordered[k] = params[k]
        for dep in dependents[k]:
            in_deg[dep] -= 1
            if in_deg[dep] == 0:
                heapq.heappush(ready, idx[dep])
    if len(ordered) != len(keys):
        cycle = [k for k in keys if k not in ordered]
        raise ValueError(f'parameters: circular dependency involving {", ".join(cycle)}')
    return ordered


def _collect_schema_keys(node, plain_str, non_plain):
    """Separate keys whose schema is strictly plain strings/enums from keys that can hold expressions or nested objects."""
    if not isinstance(node, dict):
        return
    props = node.get('properties')
    if isinstance(props, dict):
        for k, spec in props.items():
            if not isinstance(spec, dict):
                continue
            t = spec.get('type')
            if t == 'string' or 'enum' in spec or (t == 'array' and spec.get('items') == {'type': 'string'}):
                plain_str.add(k)
            else:
                non_plain.add(k)
            _collect_schema_keys(spec, plain_str, non_plain)
    for sub in ('items', 'oneOf', 'anyOf'):
        val = node.get(sub)
        if isinstance(val, dict):
            _collect_schema_keys(val, plain_str, non_plain)
        elif isinstance(val, list):
            for it in val:
                _collect_schema_keys(it, plain_str, non_plain)


def _non_expr_keys():
    plain_str, non_plain = {'color'}, set()
    _collect_schema_keys(JSON_SCHEMA, plain_str, non_plain)
    return plain_str - non_plain


def _remap_parameters(d, param_map):
    """Rewrite all parameter expression references in `d` according to `param_map` (old -> new)."""
    if not param_map:
        return d
    skip_keys = _non_expr_keys()
    keys_by_len = sorted(param_map.keys(), key=len, reverse=True)
    pattern = re.compile(r'\b(' + '|'.join(re.escape(k) for k in keys_by_len) + r')\b')

    def remap_val(v):
        if isinstance(v, str):
            return pattern.sub(lambda m: param_map[m.group(0)], v)
        if isinstance(v, list):
            return [remap_val(item) for item in v]
        if isinstance(v, dict):
            return {k: (item if k in skip_keys else remap_val(item)) for k, item in v.items()}
        return v

    def remap_bom(items):
        if not isinstance(items, list):
            return items
        return [
            dict(it, **{k: remap_val(it[k]) for k in ('qty', 'length') if k in it})
            if isinstance(it, dict) else it
            for it in items
        ]

    def remap_node(node):
        res = dict(node)
        if 'timeline' in node and isinstance(node['timeline'], list):
            res['timeline'] = [remap_val(step) for step in node['timeline']]
        if 'components' in node and isinstance(node['components'], list):
            res['components'] = [remap_node(c) for c in node['components']]
        if 'instances' in node and isinstance(node['instances'], list):
            res['instances'] = [
                dict(inst, **{k: remap_val(inst[k]) for k in ('position', 'rotate') if k in inst})
                if isinstance(inst, dict) else inst
                for inst in node['instances']
            ]
        if 'joints' in node and isinstance(node['joints'], list):
            j_keys = joints.joint_expr_keys()
            res['joints'] = [
                dict(j, **{k: remap_val(j[k]) for k in j_keys if k in j})
                if isinstance(j, dict) else j
                for j in node['joints']
            ]
        if 'bom' in node:
            res['bom'] = remap_bom(node['bom'])
        return res

    out = remap_node(d)
    if 'parameters' in d and isinstance(d['parameters'], dict):
        out['parameters'] = {param_map.get(k, k): remap_val(v) for k, v in d['parameters'].items()}
    return out


def _has_includes(node):
    if not isinstance(node, dict):
        return False
    for c in node.get('components') or ():
        if isinstance(c, dict) and ('include' in c or _has_includes(c)):
            return True
    return False


def _prefix_shape_ids(node, prefix):
    """Prefix shape step IDs (and same-timeline references to them) inside an included node
    so multiple includes of the same file or shape ID never collide during `expand_shapes()`."""
    if not isinstance(node, dict) or not prefix:
        return node
    out = dict(node)
    tl = node.get('timeline')
    if isinstance(tl, list) and any(isinstance(s, dict) and shapes.get_shape(s.get('op')) is not None and s.get('id') for s in tl):
        id_map = {}
        new_tl = []
        for s in tl:
            if not isinstance(s, dict):
                new_tl.append(s)
                continue
            s2 = dict(s)
            if shapes.get_shape(s2.get('op')) is not None and isinstance(s2.get('id'), str) and s2['id']:
                old_id = s2['id']
                new_id = f'{prefix}_{old_id}'
                id_map[old_id] = new_id
                s2['id'] = new_id
            elif id_map:
                for k, v in list(s2.items()):
                    if k in ('op', 'id'):
                        continue
                    if isinstance(v, str) and v in id_map:
                        s2[k] = id_map[v]
                    elif isinstance(v, list):
                        s2[k] = [id_map.get(x, x) if isinstance(x, str) else x for x in v]
            new_tl.append(s2)
        out['timeline'] = new_tl
    comps = node.get('components')
    if isinstance(comps, list):
        out['components'] = [_prefix_shape_ids(c, prefix) if isinstance(c, dict) else c for c in comps]
    return out


def resolve_includes(d, base_dir=None, _stack=(), _depth=0):
    """Resolve all `"include": "path/to/sub.json"` component entries into a self-contained DSL dict.

    Included files are standalone VibeShaper JSON files. Their `"parameters"` are automatically
    namespaced with `<component_id>_` (reusing the same collision-free renaming across timelines,
    instances, joints, and BOM), and an optional `"parameters"` dict on the include entry overrides
    child parameters using literals or expressions in the parent's parameter scope.
    """
    if not isinstance(d, dict) or not _has_includes(d):
        return d

    base_path = pathlib.Path(base_dir).resolve() if base_dir is not None else None
    merged_params = dict(d.get('parameters') or {})
    used_params = set(merged_params)

    def unique_prefix(comp_id, child_keys):
        if not child_keys:
            return comp_id
        prefix = comp_id
        idx = 2
        while any(f'{prefix}_{k}' in used_params for k in child_keys):
            prefix = f'{comp_id}{idx}'
            idx += 1
        return prefix

    def resolve_container(container, where_prefix, depth):
        if depth > MAX_ASSEMBLY_DEPTH:
            raise ValueError(f'{where_prefix}components: nested includes exceed maximum depth ({MAX_ASSEMBLY_DEPTH})')
        comps = container.get('components')
        if not isinstance(comps, list):
            return container
        out_comps = []
        for k, c in enumerate(comps):
            where = f'{where_prefix}components[{k}]'
            if not isinstance(c, dict):
                out_comps.append(c)
                continue
            if 'include' not in c:
                out_comps.append(resolve_container(c, f'{where}.', depth + 1) if 'components' in c else c)
                continue

            _need(c, where, 'id')
            cid = c['id']
            if not isinstance(cid, str) or not NAME_RE.match(cid):
                raise ValueError(f'{where}: id must be a snake_case name')
            inc_raw = c['include']
            if not isinstance(inc_raw, str) or not inc_raw.strip():
                raise ValueError(f'{where}: include must be a non-empty file path string')
            for forbidden in ('timeline', 'components', 'instances', 'joints'):
                if forbidden in c:
                    raise ValueError(f'{where}: cannot combine "include" with inline "{forbidden}"')

            raw_p = pathlib.Path(inc_raw.strip())
            if raw_p.is_absolute():
                inc_path = raw_p.resolve()
            else:
                if base_path is None:
                    raise ValueError(
                        f'{where}: relative include {inc_raw!r} requires base_dir or loading from a file path'
                    )
                inc_path = (base_path / raw_p).resolve()

            if inc_path in _stack:
                chain = ' -> '.join(p.name for p in (*_stack, inc_path))
                raise ValueError(f'{where}: circular include detected ({chain})')
            if not inc_path.is_file():
                raise ValueError(f'{where}: included file not found: {inc_path}')
            try:
                child_raw = json.loads(inc_path.read_text(encoding='utf-8-sig'))
            except Exception as e:
                raise ValueError(f'{where}: failed to read {inc_path.name}: {e}') from e
            if not isinstance(child_raw, dict):
                raise ValueError(f'{where}: included file {inc_path.name} must be a JSON object')

            child = resolve_includes(child_raw, base_dir=inc_path.parent, _stack=(*_stack, inc_path), _depth=depth + 1)

            child_params = child.get('parameters') or {}
            if not isinstance(child_params, dict):
                raise ValueError(f'{where}: parameters in {inc_path.name} must be an object')
            overrides = c.get('parameters')
            if overrides is not None:
                if not isinstance(overrides, dict):
                    raise ValueError(f'{where}.parameters: must be an object')
                for ov_k, ov_v in overrides.items():
                    if ov_k not in child_params:
                        raise ValueError(
                            f'{where}.parameters: unknown parameter {ov_k!r} in {inc_path.name}; '
                            f'known: {sorted(child_params)}'
                        )
                    if isinstance(ov_v, bool) or not isinstance(ov_v, (str, int, float)):
                        raise ValueError(f'{where}.parameters.{ov_k}: must be a numeric expression or number')

            prefix = unique_prefix(cid, child_params)
            param_map = {pk: f'{prefix}_{pk}' for pk in child_params}
            child_mapped = _remap_parameters(child, param_map) if param_map else child
            child_mapped = _prefix_shape_ids(child_mapped, prefix)

            namespaced = dict(child_mapped.get('parameters') or {})
            if overrides:
                for ov_k, ov_v in overrides.items():
                    namespaced[param_map[ov_k]] = ov_v
            for pk, pv in namespaced.items():
                merged_params[pk] = pv
                used_params.add(pk)

            comp_out = {'id': cid}
            comp_name = c.get('name') if 'name' in c else child_mapped.get('name')
            if comp_name is not None:
                comp_out['name'] = comp_name
            mat = c.get('material') if 'material' in c else child_mapped.get('material')
            if mat is not None:
                comp_out['material'] = mat
            col = c.get('color') if 'color' in c else child_mapped.get('color')
            if col is not None:
                comp_out['color'] = col
            comb_bom = list(child_mapped.get('bom') or []) + list(c.get('bom') or [])
            if comb_bom:
                comp_out['bom'] = comb_bom
            if 'components' in child_mapped:
                comp_out['components'] = child_mapped['components']
                if 'instances' in child_mapped:
                    comp_out['instances'] = child_mapped['instances']
                if 'joints' in child_mapped:
                    comp_out['joints'] = child_mapped['joints']
                if child_mapped.get('timeline'):
                    comp_out['timeline'] = child_mapped['timeline']
            else:
                comp_out['timeline'] = child_mapped.get('timeline', [])
            out_comps.append(comp_out)

        res = dict(container)
        res['components'] = out_comps
        return res

    out = resolve_container(d, '', _depth)
    out['parameters'] = order_parameters(merged_params) if merged_params else {}
    return out


def load(path):
    """Load a VibeShaper JSON design from `path`, resolving any `"include"` sub-components."""
    p = pathlib.Path(path).resolve()
    if not p.is_file():
        raise ValueError(f'DSL file not found: {p}')
    raw = json.loads(p.read_text(encoding='utf-8-sig'))
    return resolve_includes(raw, base_dir=p.parent, _stack=(p,))


def validate(d, base_dir=None):
    """Structural check of untrusted (LLM) output. Raises ValueError with a path to the problem."""
    if not isinstance(d, dict):
        raise ValueError('DSL must be a JSON object')
    d = resolve_includes(d, base_dir=base_dir)
    d = expand_shapes(d)
    params = d.get('parameters', {})
    if not isinstance(params, dict):
        raise ValueError('parameters must be an object')
    for k, v in params.items():
        if not NAME_RE.match(k):
            raise ValueError(f'parameters: bad name {k!r}')
        if isinstance(v, bool) or not isinstance(v, (str, int, float)):
            raise ValueError(f'parameters.{k}: must be a numeric expression or number')
    # Dependencies can arrive in any key order (e.g. JSON serializers that sort keys alphabetically);
    # verify there are no cycles here and sort topologically when creating Fusion user parameters.
    order_parameters(params)
    try:
        from . import bom as _bom
    except ImportError:
        import bom as _bom
    ev = _bom.Evaluator(params)
    for k in params:
        try:
            ev(k)
        except ValueError as e:
            raise ValueError(f'parameters.{k}: {e} (parameters hold numeric/length/angle expressions only, not text labels)') from None
    if 'material' in d and (not isinstance(d['material'], str) or not d['material'].strip()):
        raise ValueError('material must be a non-empty string')
    if 'color' in d:
        materials.check_color(d['color'], 'color')
    if 'bom' in d:
        check_bom(d['bom'], 'bom')
    tl = d.get('timeline', [])
    if 'components' in d:
        _validate_assembly(d, params)
        if not isinstance(tl, list):
            raise ValueError('timeline must be a list')
    elif not isinstance(tl, list) or not tl:
        raise ValueError('timeline must be a non-empty list')
    elif 'instances' in d:
        raise ValueError('instances need components: place copies of a component listed in "components"')
    elif 'joints' in d:
        raise ValueError('joints need components: connect occurrences placed from "components"')
    if tl:
        _validate_steps(tl, 'timeline', params)


def _check_joint_limit(lim, where):
    if not isinstance(lim, dict) or not lim:
        raise ValueError(f'{where}: must be an object with at least one of "min", "max", "rest"')
    bad = [k for k in lim if k not in ('min', 'max', 'rest')]
    if bad:
        raise ValueError(f'{where}: unknown limit keys {bad}; allowed: ("min", "max", "rest")')
    for k, v in lim.items():
        if isinstance(v, bool) or not isinstance(v, (str, int, float)):
            raise ValueError(f'{where}.{k}: must be a numeric expression or number')


def _check_joint_ref(ref, ref_tree, where, field):
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError(f'{where}: {field} must be an instance or component id')
    parts = [p.strip() for p in ref.split('/')]
    if any(not p for p in parts):
        raise ValueError(f'{where}: invalid {field} path {ref!r}')
    cur = ref_tree
    for depth, seg in enumerate(parts):
        if seg not in cur:
            known = sorted(cur)
            if depth == 0:
                raise ValueError(f'{where}: {field} {ref!r} not found (use an instance id or single-instance component id; known: {known})')
            raise ValueError(f'{where}: {field} path {ref!r} failed at {seg!r}; known children: {known}')
        cur = cur[seg]
    return cur


def _validate_joints(joints_list, ref_tree, where_prefix):
    if not isinstance(joints_list, list):
        raise ValueError(f'{where_prefix}joints must be a list')
    joint_ids = set()
    known_types = joints.joint_types()
    for i, j in enumerate(joints_list):
        where = f'{where_prefix}joints[{i}]'
        if not isinstance(j, dict):
            raise ValueError(f'{where}: must be an object')
        _need(j, where, 'type')
        jtype = str(j['type']).strip().lower()
        jp = joints.get_joint(jtype)
        if jp is None:
            raise ValueError(f'{where}: type must be one of {known_types}')
        if 'id' in j:
            if not isinstance(j['id'], str) or not NAME_RE.match(j['id']):
                raise ValueError(f'{where}: id must be a snake_case name')
            if j['id'] in joint_ids:
                raise ValueError(f'{where}: duplicate joint id {j["id"]!r}')
            joint_ids.add(j['id'])
        if 'name' in j and (not isinstance(j['name'], str) or not j['name'].strip()):
            raise ValueError(f'{where}: name must be a non-empty string')
        jp.validate(j, ref_tree, where, _check_joint_ref, _check_joint_limit)


def _validate_assembly(d, params, where_prefix='', depth=0):
    """Validate `components` (recursively supporting nested sub-assemblies), `instances`, and `joints`.

    Returns a ref_tree mapping addressable occurrence names at this level to their child ref_trees.
    """
    if depth > MAX_ASSEMBLY_DEPTH:
        raise ValueError(f'{where_prefix}components: nested sub-assemblies exceed maximum depth ({MAX_ASSEMBLY_DEPTH})')
    comps = d['components']
    if not isinstance(comps, list) or not comps:
        raise ValueError(f'{where_prefix}components must be a non-empty list')
    ids = set()
    child_trees = {}
    for k, c in enumerate(comps):
        where = f'{where_prefix}components[{k}]'
        if not isinstance(c, dict):
            raise ValueError(f'{where}: must be an object')
        _need(c, where, 'id')
        if not isinstance(c['id'], str) or not NAME_RE.match(c['id']):
            raise ValueError(f'{where}: id must be a snake_case name')
        if c['id'] in ids:
            raise ValueError(f'{where}: duplicate component id {c["id"]!r}')
        ids.add(c['id'])
        if 'name' in c and (not isinstance(c['name'], str) or not c['name'].strip()):
            raise ValueError(f'{where}: name must be a non-empty string')
        if 'material' in c and (not isinstance(c['material'], str) or not c['material'].strip()):
            raise ValueError(f'{where}: material must be a non-empty string')
        if 'color' in c:
            materials.check_color(c['color'], where)
        if 'bom' in c:
            check_bom(c['bom'], f'{where}.bom')
        has_sub = 'components' in c
        tl = c.get('timeline', [])
        if has_sub:
            if 'timeline' in c and not isinstance(tl, list):
                raise ValueError(f'{where}: timeline must be a list')
            child_trees[c['id']] = _validate_assembly(c, params, where_prefix=f'{where}.', depth=depth + 1)
        else:
            if 'instances' in c:
                raise ValueError(f'{where}: instances need components inside this sub-assembly')
            if 'joints' in c:
                raise ValueError(f'{where}: joints need components inside this sub-assembly')
            if 'timeline' not in c:
                raise ValueError(f'{where}: missing timeline')
            if not isinstance(tl, list) or not tl:
                raise ValueError(f'{where}: timeline must be a non-empty list')
            child_trees[c['id']] = {}
        if tl:
            _validate_steps(tl, f'{where}.timeline', params)

    insts = d.get('instances', [])
    if not isinstance(insts, list):
        raise ValueError(f'{where_prefix}instances must be a list')
    inst_ids = set()
    inst_counts = {}
    ref_tree = {}
    for j, inst in enumerate(insts):
        where = f'{where_prefix}instances[{j}]'
        if not isinstance(inst, dict):
            raise ValueError(f'{where}: must be an object')
        _need(inst, where, 'component')
        cid = inst['component']
        if cid not in ids:
            raise ValueError(f'{where}: component {cid!r} is not in components; '
                             f'known: {sorted(ids)}')
        inst_counts[cid] = inst_counts.get(cid, 0) + 1
        if 'id' in inst:
            if not isinstance(inst['id'], str) or not NAME_RE.match(inst['id']):
                raise ValueError(f'{where}: id must be a snake_case name')
            if inst['id'] in inst_ids:
                raise ValueError(f'{where}: duplicate instance id {inst["id"]!r}')
            inst_ids.add(inst['id'])
            ref_tree[inst['id']] = child_trees[cid]
        if 'color' in inst:
            materials.check_color(inst['color'], where)
        if 'grounded' in inst and not isinstance(inst['grounded'], bool):
            raise ValueError(f'{where}: grounded must be true or false')
        pos = inst.get('position', [0, 0, 0])
        if not (isinstance(pos, list) and len(pos) == 3 and all(isinstance(v, (str, int, float)) for v in pos)):
            raise ValueError(f'{where}: position must be [x, y, z]')
        rot = inst.get('rotate', [])
        if not isinstance(rot, list):
            raise ValueError(f'{where}: rotate must be a list of {{"axis": "x"|"y"|"z", "angle": angle}}')
        for r in rot:
            if not (isinstance(r, dict) and r.get('axis') in AXES and isinstance(r.get('angle'), (str, int, float))):
                raise ValueError(f'{where}: rotate must be a list of {{"axis": "x"|"y"|"z", "angle": angle}}')
    # Every component with 0 explicit instances (implicitly placed once) or 1 explicit instance is also
    # directly addressable by its component id unless shadowed by an explicit instance id.
    for cid in ids:
        if inst_counts.get(cid, 0) <= 1 and cid not in ref_tree:
            ref_tree[cid] = child_trees[cid]
    if 'joints' in d:
        _validate_joints(d['joints'], ref_tree, where_prefix)
    return ref_tree


def _validate_steps(tl, label, params):
    """Check one timeline. Sketch and feature ids are its own (each component has its own)."""
    ctx = features.ValidationContext(params=params)

    for i, s in enumerate(tl):
        where = f'{label}[{i}]'
        _need(s, where, 'op')
        op = s['op']
        feat = features.get_feature(op)
        if feat is None:
            known = tuple(f.op for f in features.get_all_features()) + tuple(sh.op for sh in shapes.get_all_shapes())
            raise ValueError(f'{where}: unknown op {op!r}; known: {known}')
        feat.validate(s, where, ctx)


def disambiguate_parameters(d, existing_names):
    """If any parameter in d already exists in existing_names, prefix d's parameters to avoid collision."""
    params = d.get('parameters', {})
    if not params or not existing_names:
        return d

    colliding = set(params.keys()) & set(existing_names)
    if not colliding:
        return d

    raw_base = re.sub(r'[^A-Za-z0-9_]+', '_', str(d.get('name') or 'part')).strip('_')
    base = raw_base if raw_base and (raw_base[0].isalpha() or raw_base[0] == '_') else (f'p_{raw_base}' if raw_base else 'part')
    idx = 2
    while True:
        prefix = f'{base}{idx}'
        candidates = {f'{prefix}_{k}' for k in params}
        if not (candidates & set(existing_names)):
            break
        idx += 1

    param_map = {k: f'{prefix}_{k}' for k in params}
    return _remap_parameters(d, param_map)


def _is_angle_param(name, expr, valid_as_length):
    """An angle parameter: it mentions deg/rad and isn't a length ("pitch_r * cos(20 deg)" is a
    length), or its name says so and it isn't clearly a length ("draft_angle": "5" is an angle;
    a rack angle's "angle_t": "2 mm" or "angle_face + angle_t" are lengths)."""
    low = expr.lower()
    if re.search(r'\d\s*(mm|cm|m|in)\b', low):
        return False
    if 'angle' in name.lower():
        try:
            float(low)
            return True  # a bare number
        except ValueError:
            return not valid_as_length
    mentions = re.search(r'\b(deg|rad)\b', low) is not None
    return mentions and not valid_as_length


def _eval_count(v, um=None, params=None, default=5.0):
    """Evaluate a unitless number, parameter name, or expression into a float count."""
    if v is None:
        return default
    s = str(v).strip()
    try:
        return float(s)
    except ValueError:
        pass
    if um is not None:
        try:
            return float(um.evaluateExpression(s, ''))
        except Exception:
            pass
    if params and s in params:
        raw = params[s]
        try:
            return float(re.sub(r'[^\d.]', '', str(raw)).strip() or default)
        except Exception:
            pass
    clean = re.sub(r'[^\d.]', '', s).strip()
    return float(clean) if clean else default


def _timeline_index(obj, default=-1):
    """Timeline slot index of `obj`, or `default` when Fusion refuses (expanded group or collapsed child)."""
    try:
        return obj.index
    except (AttributeError, RuntimeError):
        return default


def _group_end_index(g):
    idx = _timeline_index(g)
    try:
        count = g.count
    except Exception:
        count = 0
    for i in range(count):
        try:
            it = g.item(i)
        except Exception:
            continue
        idx = max(idx, _timeline_index(it))
    return idx


def find_groups(design, group_name):
    """All timeline groups belonging to `group_name` (itself or `group_name / ...`), in timeline order."""
    if not group_name:
        return []
    prefix = f'{group_name} / '
    tl = design.timeline
    found = []
    for k in range(tl.timelineGroups.count):
        g = tl.timelineGroups.item(k)
        try:
            gname = g.name
        except Exception:
            continue
        if gname == group_name or str(gname).startswith(prefix):
            pos = _group_end_index(g)
            found.append((pos if pos >= 0 else k, k, g))
    found.sort(key=lambda x: (x[0], x[1]))
    return [g for _, _, g in found]


def find_group(design, group_name):
    """The first timeline group belonging to `group_name`, or None."""
    gs = find_groups(design, group_name)
    return gs[0] if gs else None


_find_group = find_group


def user_features_after(design, group_name, synced_tokens=()):
    """Count timeline items after `group_name` that VibeShaper didn't make (they may depend on it).

    Returns 0 when the group is missing or the timeline can't be inspected.
    """
    try:
        gs = find_groups(design, group_name)
        last_index = max((_group_end_index(g) for g in gs), default=-1)
        if last_index < 0:
            return 0
        synced = set(synced_tokens or ())
        tl = design.timeline
        n = 0
        for k in range(tl.count):
            obj = tl.item(k)
            idx = _timeline_index(obj)
            if getattr(obj, 'isGroup', False) or idx <= last_index:
                continue
            try:
                parent = obj.parentGroup
                pname = str(parent.name) if parent else ''
            except Exception:
                pname = ''
            if pname.startswith('VibeShaper'):
                continue
            try:
                tok = getattr(getattr(obj, 'entity', None), 'entityToken', None)
            except Exception:
                tok = None
            if tok and tok in synced:
                continue
            n += 1
        return n
    except Exception:
        return 0


def _find_entity(design, token):
    """The still-valid entity for a saved token, or None."""
    if not token:
        return None
    try:
        for e in design.findEntityByToken(token):
            if e is not None and getattr(e, 'isValid', True):
                return e
    except Exception:
        pass
    return None


class ComponentsNotAllowed(RuntimeError):
    """This document can't hold another component (a Part Design document)."""


def supports_components(design):
    """False for Part Design documents, which hold a single component."""
    try:
        import adsk.fusion
        part = adsk.fusion.DesignIntentTypes.PartDesignIntentType
    except Exception:
        return True  # Fusion versions without design intents allow components
    try:
        return design.designIntent != part
    except Exception:
        return True


def ensure_component(design, occ_token, name, prev_name=None):
    """The chat's own component occurrence: the saved one if it still exists, else a new one.

    Created outside the version's timeline group, so replacing a version keeps the
    component (and its position, joints and appearance). When `prev_name` is supplied and the
    existing component still bears that previous auto-assigned name, it is renamed to `name`
    (manual user renames are preserved).
    Raises ComponentsNotAllowed when the document can't hold another component.
    """
    occ = _find_entity(design, occ_token)
    if occ is not None:
        if name and prev_name and name != prev_name:
            try:
                if occ.component.name == prev_name:
                    occ.component.name = name
            except Exception:
                pass
        return occ
    import adsk.core
    try:
        occ = design.rootComponent.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    except RuntimeError as e:
        if 'only contain one component' in str(e):
            raise ComponentsNotAllowed(str(e)) from e
        raise
    try:
        occ.component.name = name
    except Exception:
        pass
    return occ


def count_steps(d):
    """Total build steps across top-level timeline, nested sub-assemblies, and joints."""
    if not isinstance(d, dict):
        return 0
    total = len(d.get('timeline') or []) + len(d.get('joints') or [])
    for c in d.get('components') or []:
        total += count_steps(c)
    return total


def placement_parameters(d):
    """Parameters that an instance's position/turn, a joint's origin/limits/values, or a 3D
    sketch's coordinates depend on, directly or through other parameters. Fusion doesn't update
    them automatically when a user parameter changes, so the design is rebuilt."""
    params = d.get('parameters') or {}
    names = set(params)

    def refs(v):
        return {w for w in re.findall(r'[A-Za-z_][A-Za-z0-9_]*', json.dumps(v)) if w in names}

    steps = []
    expr_items = []

    def walk(node):
        steps.extend(node.get('timeline') or [])
        for inst in node.get('instances') or []:
            expr_items.append([inst.get('position'), inst.get('rotate')])
        for j in node.get('joints') or []:
            expr_items.append([j.get(k) for k in joints.joint_expr_keys() if k in j])
        for c in node.get('components') or []:
            walk(c)

    walk(d)
    step_refs = [feat.rebuild_refs(s) for s in steps if isinstance(s, dict) and (feat := features.get_feature(s.get('op')))]
    todo = refs(expr_items + [r for r in step_refs if r])
    found = set()
    while todo:
        n = todo.pop()
        if n not in found:
            found.add(n)
            todo |= refs(params[n])
    return found


def _placement(inst, length, angle):
    """An instance's turns [(axis, radians)] and its position (x, y, z), evaluated with
    length(expr) and angle(expr). Turns are about the world axes through the component's own
    origin, in order; then the component is moved to the position."""
    turns = [(r['axis'], angle(r['angle'])) for r in inst.get('rotate', [])]
    return turns, tuple(length(v) for v in inst.get('position', [0, 0, 0]))


def _placement_matrix(inst, length, angle):
    import adsk.core
    turns, (x, y, z) = _placement(inst, length, angle)
    m = adsk.core.Matrix3D.create()
    origin = adsk.core.Point3D.create(0, 0, 0)
    vec = {'x': (1, 0, 0), 'y': (0, 1, 0), 'z': (0, 0, 1)}
    for axis, a in turns:
        r = adsk.core.Matrix3D.create()
        r.setToRotation(a, adsk.core.Vector3D.create(*vec[axis]), origin)
        m.transformBy(r)  # applied after the turns so far
    m.translation = adsk.core.Vector3D.create(x, y, z)
    return m


def _capture_snapshot(design):
    """Commit any pending occurrence position change so Fusion doesn't leave a Capture Position prompt."""
    if design is None:
        return
    try:
        snaps = getattr(design, 'snapshots', None)
        if snaps is not None and getattr(snaps, 'hasPendingSnapshot', False):
            snaps.add()
    except Exception:
        pass


def _set_occ_transform(occ, mat):
    try:
        occ.transform2 = mat
    except Exception:
        occ.transform = mat


def _matrix_differs(a, b, tol=1e-5):
    try:
        aa, bb = a.asArray(), b.asArray()
        if len(aa) == 16 and len(bb) == 16:
            return any(abs(x - y) > tol for x, y in zip(aa, bb))
    except Exception:
        pass
    return False


def _add_occurrences(parent, components, instances, placement, design=None):
    """One occurrence per instance in `parent` (a component with no instances gets one where it
    was modeled). Copies share their component, so editing it changes them all.
    Returns ([(component spec, Component)] in the order of `components`, [occurrences])."""
    made, occs = [], []
    corrected = False
    for c in components:
        insts = [x for x in instances if x['component'] == c['id']] or [{}]
        comp = None
        for inst in insts:
            m = placement(inst)
            if comp is None:
                occ = parent.occurrences.addNewComponent(m)
                comp = occ.component
                try:
                    comp.name = c.get('name') or c['id']
                except Exception:
                    pass
            else:
                occ = parent.occurrences.addExistingComponent(comp, m)
                try:
                    actual = getattr(occ, 'transform2', None) or getattr(occ, 'transform', None)
                    if actual is not None and _matrix_differs(actual, m):
                        _set_occ_transform(occ, m)
                        corrected = True
                except Exception:
                    pass
            occs.append(occ)
            if inst.get('id'):
                try:
                    occ.name = inst['id']
                except Exception:
                    pass  # some Fusion versions name occurrences themselves ("post:2")
            if inst.get('grounded'):
                try:
                    occ.isGrounded = True
                except Exception:
                    pass
        made.append((c, comp))
    if corrected:
        _capture_snapshot(design)
    return made, occs


def _place_component_start(parent, comp_spec, instances, placement, cm, rad, design=None):
    """Create occurrence(s) for `comp_spec`.

    For sub-assemblies (`'components' in comp_spec`) whose first instance is rotated/translated or
    that have multiple instances, create only the first occurrence at Identity first so all nested
    children and `addExistingComponent` calls build in an unrotated parent frame (avoiding Fusion
    360's `(I - R_p) * p1` CopyPaste shift inside rotated sub-assemblies). Call
    `_place_component_finish` right after populating the sub-assembly.
    """
    c_insts = [x for x in instances if x['component'] == comp_spec['id']] or [{}]
    defer = False
    has_xform0 = False
    if 'components' in comp_spec:
        turns, pos = _placement(c_insts[0], cm, rad)
        has_xform0 = bool(turns) or any(abs(v) > 1e-9 for v in pos)
        defer = has_xform0 or len(c_insts) > 1
    if not defer:
        made_one, new_occs = _add_occurrences(parent, [comp_spec], instances, placement, design=design)
        return made_one[0][1], new_occs, None
    import adsk.core
    first_occ = parent.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    comp_k = first_occ.component
    try:
        comp_k.name = comp_spec.get('name') or comp_spec['id']
    except Exception:
        pass
    if c_insts[0].get('id'):
        try:
            first_occ.name = c_insts[0]['id']
        except Exception:
            pass
    return comp_k, [first_occ], (c_insts, has_xform0)


def _place_component_finish(design, parent, comp_k, occs_so_far, placement, deferred):
    """Complete deferred sub-assembly placement (extra instances, first-occurrence transform, snapshot)."""
    if not deferred:
        return occs_so_far
    c_insts, has_xform0 = deferred
    first_occ = occs_so_far[0]
    all_occs = [first_occ]
    corrected = False
    # Create additional instances while first_occ is still at Identity (p1 = 0, R1 = I)
    for inst in c_insts[1:]:
        m = placement(inst)
        occ = parent.occurrences.addExistingComponent(comp_k, m)
        try:
            actual = getattr(occ, 'transform2', None) or getattr(occ, 'transform', None)
            if actual is not None and _matrix_differs(actual, m):
                _set_occ_transform(occ, m)
                corrected = True
        except Exception:
            pass
        if inst.get('id'):
            try:
                occ.name = inst['id']
            except Exception:
                pass
        if inst.get('grounded'):
            try:
                occ.isGrounded = True
            except Exception:
                pass
        all_occs.append(occ)
    if has_xform0:
        _set_occ_transform(first_occ, placement(c_insts[0]))
        corrected = True
    if c_insts[0].get('grounded'):
        try:
            first_occ.isGrounded = True
        except Exception:
            pass
    if corrected:
        _capture_snapshot(design)
    return all_occs


def _resolve_joint_occ(ref, occ_map):
    """Resolve an occurrence reference ('inst_id', 'comp_id', or nested 'sub/child') in the
    current assembly level's context, creating assembly-context proxies for nested paths."""
    parts = [p.strip() for p in str(ref).split('/')]
    cur_map = occ_map
    ctx_occ = None
    for idx, seg in enumerate(parts):
        if seg not in cur_map:
            raise ValueError(f'unknown occurrence {ref!r}; known here: {sorted(cur_map)}')
        occ, child_map = cur_map[seg]
        if idx == 0:
            ctx_occ = occ
        else:
            proxy = occ.createForAssemblyContext(ctx_occ)
            if proxy is None:
                raise ValueError(f'failed to resolve nested occurrence {ref!r} in assembly context')
            ctx_occ = proxy
        cur_map = child_map
    return ctx_occ


def _apply_joint_limits(limits_obj, spec, eval_fn):
    """Apply optional {min, max, rest} to a Fusion JointLimits object (disabling omitted limits on update)."""
    if limits_obj is None:
        return
    spec = spec or {}
    for key, en_attr, val_attr in (
        ('min', 'isMinimumValueEnabled', 'minimumValue'),
        ('max', 'isMaximumValueEnabled', 'maximumValue'),
        ('rest', 'isRestValueEnabled', 'restValue'),
    ):
        if key in spec:
            setattr(limits_obj, en_attr, True)
            setattr(limits_obj, val_attr, eval_fn(spec[key]))
        else:
            try:
                if getattr(limits_obj, en_attr, False):
                    setattr(limits_obj, en_attr, False)
            except Exception:
                pass


def _build_joints(parent_comp, joints_list, occ_map, label_prefix, done, total, report,
                  cm, rad, title_prefix=None):
    """Build all registered joint plugins in `parent_comp`."""
    import adsk.core
    import adsk.fusion

    JD = adsk.fusion.JointDirections
    axis_dir = {
        'x': JD.XAxisJointDirection,
        'y': JD.YAxisJointDirection,
        'z': JD.ZAxisJointDirection,
    }
    axis_ent = {
        'x': parent_comp.xConstructionAxis,
        'y': parent_comp.yConstructionAxis,
        'z': parent_comp.zConstructionAxis,
    }
    origin_sketch = None

    def get_origin_geom(origin_xyz):
        nonlocal origin_sketch
        if origin_sketch is None:
            origin_sketch = parent_comp.sketches.add(parent_comp.xYConstructionPlane)
            try:
                origin_sketch.name = '_vibe_joints'
            except Exception:
                pass
            try:
                origin_sketch.isLightBulbOn = False
                origin_sketch.isVisible = False
            except Exception:
                pass
        pt = adsk.core.Point3D.create(cm(origin_xyz[0]), cm(origin_xyz[1]), cm(origin_xyz[2]))
        sk_pt = origin_sketch.sketchPoints.add(pt)
        return adsk.fusion.JointGeometry.createByPoint(sk_pt)

    ctx = joints.JointContext(
        parent_comp=parent_comp,
        occ_map=occ_map,
        resolve_occ=lambda ref: _resolve_joint_occ(ref, occ_map),
        get_origin_geom=get_origin_geom,
        axis_dir=axis_dir,
        axis_ent=axis_ent,
        joint_directions=JD,
        cm=cm,
        rad=rad,
        apply_limits=_apply_joint_limits,
    )

    for idx, j in enumerate(joints_list):
        jtype = str(j['type']).lower()
        jlabel = j.get('name') or j.get('id') or f'{jtype} joint'
        what = f'{title_prefix}: {jlabel}' if title_prefix else f'Joint: {jlabel}'
        report(done + idx, total, what)
        where = f'{label_prefix}joints[{idx}] ({jtype})'
        try:
            jp = joints.get_joint(jtype)
            if jp is None:
                raise ValueError(f'unknown joint type {jtype!r}; known: {joints.joint_types()}')
            jp.execute(j, ctx)
        except Exception as e:
            raise ValueError(f'{where}: {e}') from e

    return done + len(joints_list)


class ReplaceError(RuntimeError):
    """The previous version couldn't be removed. Not the design's fault, so not for the model to fix."""


def _delete_group_contents(design, g):
    """Delete a timeline group and everything in it. Returns False if Fusion refuses."""
    try:
        if g.deleteMe(True):
            return True
    except Exception:
        pass  # Fusion sometimes fails here ("InternalValidationError : res"); go item by item
    try:
        items = [g.item(k) for k in range(g.count)]
        for it in reversed(items):  # newest first, so nothing still depends on what we delete
            ent = it.entity
            if ent is None or not ent.deleteMe():
                return False
    except Exception:
        return False
    try:
        tgs = design.timeline.timelineGroups
        if any(tgs.item(k) == g or tgs.item(k).name == g.name for k in range(tgs.count)):
            g.deleteMe(False)  # drop the now-empty group if Fusion kept it
    except Exception:
        pass
    return True


def delete_version(design, group_name, param_names=(), occurrences=(), synced_tokens=(), progress=None):
    """Remove a previous build: its timeline groups (with contents), the component occurrences it
    placed (by entity token; deleting the group usually removes them already) and its user parameters.

    Call inside the same command as the rebuild so a failed rebuild rolls this back too.
    Returns 'deleted', 'suppressed' (Fusion wouldn't delete it, so it is switched off
    instead) or False when the group no longer exists. Raises ReplaceError if neither works.
    """
    report = progress or (lambda done, total, label: None)
    for token in reversed(list(synced_tokens or ())):
        ent = _find_entity(design, token)
        try:
            if ent is not None:
                ent.deleteMe()
        except Exception:
            pass
    found = False
    groups = find_groups(design, group_name) if group_name else []
    if groups:
        try:
            design.timeline.moveToEnd()  # deleting with the marker rolled back can fail
        except Exception:
            pass
        found = 'deleted'
        n_grp = len(groups)
        for gi, g in enumerate(reversed(groups)):
            try:
                if not getattr(g, 'isValid', True):
                    continue
                g_name = g.name
            except Exception:
                continue
            report(gi, max(1, n_grp), f'Removing {g_name} ({gi + 1}/{n_grp})')
            if not _delete_group_contents(design, g):
                still = next((x for x in find_groups(design, group_name)
                              if getattr(x, 'name', None) == g_name), None)
                if still:
                    try:
                        still.isSuppressed = True
                    except Exception as e:
                        raise ReplaceError(f'could not remove the previous version {group_name!r}: {e}')
                    found = 'suppressed'
    for token in occurrences:
        occ = _find_entity(design, token)
        try:
            if occ is not None:
                occ.deleteMe()
        except Exception:
            pass
    # Delete dependents before the parameters they reference (Fusion refuses deleteMe while referenced).
    _delete_user_params(design, param_names, progress=progress)
    return found


class DeltaFallback(RuntimeError):
    """Incremental delta update cannot be applied safely; caller should perform a full rebuild."""


def delete_user_params(design, param_names, progress=None):
    """Delete Fusion user parameters across multiple passes until no more can be deleted.

    Fusion raises RuntimeError (or returns False) when a parameter is still referenced by another
    parameter or model dimension, so un-deletable entries are kept for the next pass once their
    dependents have been removed.
    """
    report = progress or (lambda done, total, label: None)
    seen = set()
    pending = []
    for name in reversed(list(param_names or ())):
        if name and name not in seen:
            seen.add(name)
            pending.append(name)
    total_p = len(pending)
    deleted_p = 0
    for _ in range(max(1, len(pending))):
        still = []
        removed_any = False
        for pi, name in enumerate(pending):
            if total_p > 10 and (pi == 0 or pi % 15 == 0):
                report(deleted_p, max(1, total_p), f'Removing parameters ({deleted_p}/{total_p})')
            try:
                p = design.userParameters.itemByName(name)
            except Exception:
                continue
            if not p:
                continue
            try:
                if getattr(p, 'isDeletable', True) is False:
                    still.append(name)
                    continue
                if p.deleteMe():
                    removed_any = True
                    deleted_p += 1
                else:
                    still.append(name)
            except Exception:
                still.append(name)
        if not still or not removed_any:
            break
        pending = still
    return deleted_p


_delete_user_params = delete_user_params


def _timeline_tokens_in_range(tl, start_idx, end_idx):
    """Collect entityTokens of timeline items created in [start_idx, end_idx)."""
    out = []
    if not hasattr(tl, 'item'):
        return out
    cnt = getattr(tl, 'count', end_idx)
    hi = min(end_idx, cnt)
    for idx in range(max(0, start_idx), hi):
        try:
            ent = tl.item(idx).entity
            tok = getattr(ent, 'entityToken', None)
            if tok:
                out.append(tok)
        except Exception:
            pass
    return out


def _upsert_user_param(design, name, expr, ex, angle_ex, um):
    """Create or update one Fusion user parameter, inferring its unit."""
    import adsk.core
    try:
        s_expr = str(expr).strip()
        is_count = any(w in name.lower() for w in ('qty', 'count', 'num', 'instances', 'copies', 'repeat'))
        is_angle = _is_angle_param(name, s_expr, um.isValidExpression(s_expr, 'mm'))

        if is_angle:
            u = 'deg'
            val_expr = angle_ex(s_expr)
        elif is_count:
            u = ''
            val_expr = re.sub(r'\s*(mm|cm|in|deg)\b', '', s_expr).strip()
        elif any(s_expr.lower().endswith(un) for un in ('mm', 'cm', 'm', 'in')):
            u = 'mm'
            val_expr = ex(s_expr, 'mm')
        else:
            if um.isValidExpression(s_expr, 'deg') and not um.isValidExpression(s_expr, 'mm'):
                u = 'deg'
                val_expr = ex(s_expr, 'deg')
            elif is_count or (um.isValidExpression(s_expr, '') and not any(c.isalpha() for c in s_expr)):
                u = ''
                val_expr = s_expr
            else:
                u = 'mm'
                val_expr = ex(s_expr, 'mm')

        p = design.userParameters.itemByName(name)
        if p and p.unit != u:
            p.deleteMe()
            p = None
        if p:
            p.expression = val_expr
        else:
            design.userParameters.add(name, adsk.core.ValueInput.createByString(val_expr), u, '')
    except Exception as e:
        raise ValueError(f'parameters.{name}: {e}') from e


def _make_exec_helpers(design, d):
    """Build expression/unit evaluation helpers and Fusion operation maps for `execute` and `apply_delta`."""
    import adsk.fusion

    um = design.unitsManager

    def ex(v, unit='mm'):
        s = str(v).strip()
        for u in (unit, 'deg', '', 'mm'):
            if um.isValidExpression(s, u):
                return s
        raise ValueError(f'invalid expression {s!r}')

    def cm(v):
        return um.evaluateExpression(ex(v), 'mm')

    def angle_ex(v):
        s = str(v).strip()
        if s.replace('.', '', 1).lstrip('-').isdigit():
            s = f'{s} deg'
        return ex(s, 'deg')

    def rad(v):
        return um.evaluateExpression(angle_ex(v), 'deg')

    def eval_count(v, default=5.0):
        return _eval_count(v, um=um, params=d.get('parameters', {}), default=default)

    ops = {
        'new_body': adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
        'join': adsk.fusion.FeatureOperations.JoinFeatureOperation,
        'cut': adsk.fusion.FeatureOperations.CutFeatureOperation,
        'intersect': adsk.fusion.FeatureOperations.IntersectFeatureOperation,
    }
    world = {'xy': lambda a, b: (a, b, 0), 'xz': lambda a, b: (a, 0, b), 'yz': lambda a, b: (0, a, b)}
    return um, ex, cm, angle_ex, rad, eval_count, ops, world


def _comp_bodies(c_obj):
    bs = getattr(c_obj, 'bRepBodies', None)
    return [bs.item(k) for k in range(bs.count)] if bs is not None and hasattr(bs, 'count') else []


def _safe_token(ent):
    """Safely read `ent.entityToken`, returning None when Fusion refuses (e.g. non-root Occurrence)."""
    if ent is None:
        return None
    try:
        return getattr(ent, 'entityToken', None)
    except Exception:
        return None


def _comp_occurrences(parent_comp, comp_k):
    """Return live occurrences of `comp_k` directly inside `parent_comp`."""
    out = []
    if parent_comp is None or comp_k is None:
        return out
    ctok = _safe_token(comp_k)
    occs = getattr(parent_comp, 'occurrences', None)
    if occs is None:
        return out
    for i in range(getattr(occs, 'count', 0)):
        try:
            o = occs.item(i)
            oc = getattr(o, 'component', None)
            if oc == comp_k or (ctok and _safe_token(oc) == ctok):
                out.append(o)
        except Exception:
            pass
    return out


def _resolve_live_occs(design, parent_comp, comp_k, occ_tokens):
    """Resolve live occurrences for a component (by entityToken when available, else via `parent_comp.occurrences`)."""
    toks = list(occ_tokens or ())
    if toks and all(t for t in toks):
        found = [_find_entity(design, t) for t in toks]
        return found
    return _comp_occurrences(parent_comp, comp_k)


def _occ_tree_to_tokens(occ_map):
    """Convert runtime `{name: (occ, child_occ_map)}` into JSON-serializable `{name: [token, occ_name, comp_tok, child_tree]}`."""
    out = {}
    for k, (occ, child_map) in (occ_map or {}).items():
        tok = _safe_token(occ)
        oname = ''
        try:
            oname = str(getattr(occ, 'name', '') or '')
        except Exception:
            pass
        ctok = _safe_token(getattr(occ, 'component', None))
        out[k] = [tok, oname, ctok, _occ_tree_to_tokens(child_map)]
    return out


def _tokens_to_occ_tree(design, parent_comp, tok_tree):
    """Rehydrate `{name: [token, occ_name, comp_tok, child_tree]}` back into `{name: (occ, child_occ_map)}`."""
    out = {}
    parent_occs = None
    for k, entry in (tok_tree or {}).items():
        if not isinstance(entry, (list, tuple)) or len(entry) < 2:
            continue
        if len(entry) == 2:
            tok, child_tree = entry
            oname, ctok = '', None
        else:
            tok, oname, ctok, child_tree = entry[0], entry[1], entry[2], entry[3]
        occ = _find_entity(design, tok) if tok else None
        if occ is None and parent_comp is not None:
            if parent_occs is None:
                oc = getattr(parent_comp, 'occurrences', None)
                parent_occs = [oc.item(i) for i in range(getattr(oc, 'count', 0))] if oc is not None else []
            # Match by name + component token first, then by component token alone
            for cand in parent_occs:
                try:
                    if oname and getattr(cand, 'name', '') == oname:
                        if not ctok or _safe_token(getattr(cand, 'component', None)) == ctok:
                            occ = cand
                            break
                except Exception:
                    pass
            if occ is None and ctok:
                for cand in parent_occs:
                    if _safe_token(getattr(cand, 'component', None)) == ctok:
                        occ = cand
                        break
        if occ is None:
            raise DeltaFallback(f'tracked occurrence {k!r} is no longer valid')
        child_comp = getattr(occ, 'component', None)
        out[k] = (occ, _tokens_to_occ_tree(design, child_comp, child_tree))
    return out


def _run_timeline_unit(design, tl, unit_root, label, steps_list, done, total, report, params,
                       um, ex, cm, angle_ex, eval_count, ops, world,
                       prefix=None, init_sk=None, init_feat=None, init_last=None, start_index=0):
    """Execute `steps_list` in `unit_root`, returning `(done, styled_bodies, step_records)`."""
    base = {'xy': unit_root.xYConstructionPlane, 'xz': unit_root.xZConstructionPlane,
            'yz': unit_root.yZConstructionPlane}
    axes_map = {'x': unit_root.xConstructionAxis, 'y': unit_root.yConstructionAxis,
                'z': unit_root.zConstructionAxis}
    sk_map = dict(init_sk or {})
    feat_map = dict(init_feat or {})
    sk_ent_map = {}
    sk_pt_map = {}
    styled_bodies = []
    last_feature = init_last
    records = []
    for offset, s in enumerate(steps_list):
        i = start_index + offset
        op = s['op']
        feat = features.get_feature(op)
        what = feat.label(s) if feat is not None else f"{op} {s.get('id') or ''}".strip()
        report(done + offset, total, f'{prefix}: {what}' if prefix else what)
        try:
            if feat is None:
                known = tuple(f.op for f in features.get_all_features())
                raise ValueError(f'unknown op {op!r}; known: {known}')
            b_idx = tl.markerPosition
            ctx = features.BuildContext(
                root=unit_root, index=i, params=params, um=um,
                sketches=sk_map, features=feat_map, last_feature=last_feature,
                base_planes=base, axes_map=axes_map, ops=ops, world=world,
                ex=ex, cm=cm, angle_ex=angle_ex, eval_count=eval_count, design=design,
                styled_bodies=styled_bodies,
                sketch_entities=sk_ent_map, sketch_pt_fns=sk_pt_map,
            )
            feat.execute(s, ctx)
            last_feature = ctx.last_feature
            a_idx = tl.markerPosition
            step_toks = _timeline_tokens_in_range(tl, b_idx, a_idx)
            step_id = feat.default_step_id(s)
            primary_ent = sk_map.get(step_id) if feat.is_sketch else (feat_map.get(step_id) or last_feature)
            primary_tok = _safe_token(primary_ent) or (step_toks[-1] if step_toks else None)
            records.append({
                'tokens': step_toks,
                'primary_token': primary_tok,
                'step_id': step_id,
                'is_sketch': bool(feat.is_sketch),
            })
        except Exception as e:
            raise ValueError(f'{label}[{i}] ({s["op"]}): {e}') from e
    return done + len(steps_list), styled_bodies, records


def _add_timeline_group(tl, u_start, u_end, g_title):
    if u_end < u_start:
        return False
    try:
        grp = tl.timelineGroups.add(u_start, u_end)
        if grp is not None:
            grp.name = g_title
            try:
                grp.isCollapsed = True
            except Exception:
                pass
            return True
    except Exception:
        pass
    return False


def _make_update_ctx(design, ex, angle_ex, cm):
    """Build `features.UpdateContext` for in-place scalar edits (Tier 3)."""
    def _get(obj, attr, default=None):
        try:
            return getattr(obj, attr)
        except Exception:
            return default

    def _items(coll):
        if coll is None:
            return []
        try:
            return [coll.item(i) for i in range(coll.count)]
        except Exception:
            try:
                return list(coll)
            except Exception:
                return []

    def _set_param(entity, attr_paths, expr, role=None, unit=None):
        for chain in attr_paths or ():
            cur = entity
            for attr in chain:
                cur = _get(cur, attr)
                if cur is None:
                    break
            if cur is not None and hasattr(cur, 'expression'):
                try:
                    cur.expression = expr
                    return True
                except Exception:
                    pass
        # Fallback: match model parameters owned by `entity`
        all_p = _items(_get(design, 'allParameters'))
        etok = _get(entity, 'entityToken')
        owned = []
        for p in all_p:
            cb = _get(p, 'createdBy')
            if cb is None:
                continue
            if cb == entity or (etok and _get(cb, 'entityToken') == etok):
                owned.append(p)
        if role:
            for p in owned:
                if str(_get(p, 'role') or '').lower() == role.lower():
                    try:
                        p.expression = expr
                        return True
                    except Exception:
                        pass
        if unit is not None:
            for p in owned:
                if str(_get(p, 'unit') or '') == unit:
                    try:
                        p.expression = expr
                        return True
                    except Exception:
                        pass
        return False

    return features.UpdateContext(
        design=design, ex=ex, angle_ex=angle_ex, cm=cm,
        set_param=_set_param, get=_get, items=_items,
    )


def execute(design, d, group_name='VibeShaper', comp=None, progress=None, base_dir=None):
    """Build parameters + timeline in `design`, grouped per component for assemblies.

    comp: component to build in (default: the root component).
    progress: optional progress(done, total, label), called before each step and once at the end
    (done == total). It may raise to stop the build.
    base_dir: optional base directory for resolving relative `"include"` paths.

    Returns {'group_name', 'param_map' (DSL name -> Fusion name), 'feature_count', 'occurrences', 'manifest'}.
    """
    import adsk.fusion

    if isinstance(design, dict):
        d, design = design, d

    d = resolve_includes(d, base_dir=base_dir)
    d = expand_shapes(d)
    validate(d)
    if d.get('parameters'):
        d = dict(d, parameters=order_parameters(d['parameters']))
    if design.designType != adsk.fusion.DesignTypes.ParametricDesignType:
        raise ValueError('Design must be parametric (Capture Design History on)')

    try:
        user_params = design.userParameters
        existing_names = {user_params.item(k).name for k in range(user_params.count)}
    except Exception:
        existing_names = set()
    orig_param_names = list(d.get('parameters', {}))
    d = disambiguate_parameters(d, existing_names)
    param_map = dict(zip(orig_param_names, d.get('parameters', {})))

    um, ex, cm, angle_ex, rad, eval_count, ops, world = _make_exec_helpers(design, d)
    target_comp = comp or design.rootComponent

    tl = design.timeline
    start = tl.markerPosition
    total = count_steps(d)
    report = progress or (lambda done, total, label: None)
    param_items = list(d.get('parameters', {}).items())
    if param_items:
        for p_i, (name, expr) in enumerate(param_items):
            if p_i == 0 or p_i % 5 == 0 or p_i == len(param_items) - 1:
                report(0, total, f'Creating parameters ({p_i + 1}/{len(param_items)})')
            _upsert_user_param(design, name, expr, ex, angle_ex, um)
    else:
        report(0, total, 'Creating parameters')

    has_components = 'components' in d
    occs = []
    ranges = []
    done = 0
    manifest = {'root_steps': [], 'components': {}, 'joints_group': None, 'joint_tokens': []}

    top_steps = d.get('timeline') or []
    if top_steps:
        u_start = tl.markerPosition
        before_bodies = _comp_bodies(target_comp) if comp is None else []
        done, styled, root_recs = _run_timeline_unit(
            design, tl, target_comp, 'timeline', top_steps, done, total, report,
            d.get('parameters', {}), um, ex, cm, angle_ex, eval_count, ops, world,
        )
        manifest['root_steps'] = root_recs
        if d.get('material') or d.get('color') is not None:
            after_bodies = _comp_bodies(target_comp)
            new_bodies = [b for b in after_bodies if not any(b == old for old in before_bodies)] if before_bodies else after_bodies
            unstyled = [b for b in new_bodies if not any(b == sb for sb in styled)]
            materials.apply_finish(
                design, comp=comp, bodies=unstyled,
                material=d.get('material'), color=d.get('color'),
            )
        ranges.append((u_start, tl.markerPosition - 1, f'{group_name} / Root' if has_components else group_name))

    if has_components:
        def placement(inst):
            return _placement_matrix(inst, cm, rad)

        def _build_assembly(parent_comp, container, label_prefix, cur_done, is_top=True, title_prefix=None):
            comps = container['components']
            raw_titles = [c.get('name') or c['id'] for c in comps]
            comp_titles = [f"{t} ({c['id']})" if raw_titles.count(t) > 1 else t
                           for t, c in zip(raw_titles, comps)]
            insts = container.get('instances', [])
            occ_map = {}
            level_manifest = {'components': {}, 'joint_tokens': []}
            for k, (c, title) in enumerate(zip(comps, comp_titles)):
                full_title = f'{title_prefix} / {title}' if title_prefix else title
                report(cur_done, total, f'Placing {full_title}')
                u_start = tl.markerPosition
                try:
                    comp_k, new_occs, deferred_place = _place_component_start(
                        parent_comp, c, insts, placement, cm, rad, design=design,
                    )
                except RuntimeError as e:
                    if 'only contain one component' in str(e):
                        raise ComponentsNotAllowed(str(e)) from e
                    raise
                c_tl = c.get('timeline') or []
                styled, c_recs = [], []
                if c_tl:
                    cur_done, styled, c_recs = _run_timeline_unit(
                        design, tl, comp_k, f'{label_prefix}components[{k}].timeline', c_tl,
                        cur_done, total, report, d.get('parameters', {}),
                        um, ex, cm, angle_ex, eval_count, ops, world, prefix=full_title,
                    )
                if c.get('material'):
                    unstyled = [b for b in _comp_bodies(comp_k) if not any(b == sb for sb in styled)]
                    materials.apply_finish(design, comp=comp_k, bodies=unstyled, material=c.get('material'))
                if 'components' in c:
                    sub_occ_map, cur_done, child_sub_manifest = _build_assembly(
                        comp_k, c, f'{label_prefix}components[{k}].', cur_done,
                        is_top=False, title_prefix=full_title,
                    )
                else:
                    sub_occ_map, child_sub_manifest = {}, None
                new_occs = _place_component_finish(
                    design, parent_comp, comp_k, new_occs, placement, deferred_place,
                )
                if is_top:
                    occs.extend(new_occs)
                c_insts = [x for x in insts if x['component'] == c['id']] or [{}]
                for inst_spec, occ_obj in zip(c_insts, new_occs):
                    eff_color = inst_spec.get('color') if inst_spec.get('color') is not None else c.get('color')
                    if eff_color is not None:
                        materials.apply_finish(
                            design, bodies=[], occurrence=occ_obj, color=eff_color,
                            material_hint=c.get('material'),
                        )
                    if inst_spec.get('id'):
                        occ_map[inst_spec['id']] = (occ_obj, sub_occ_map)
                if len(c_insts) == 1 and c['id'] not in occ_map:
                    occ_map[c['id']] = (new_occs[0], sub_occ_map)
                g_title = f'{group_name} / {title}' if is_top else None
                if is_top:
                    ranges.append((u_start, tl.markerPosition - 1, g_title))
                c_entry = {
                    'comp_token': _safe_token(comp_k),
                    'group_name': g_title,
                    'occ_tokens': [_safe_token(o) for o in new_occs],
                    'occ_count': len(new_occs),
                    'steps': c_recs,
                    'has_sub': 'components' in c,
                    'sub_occ_tree': _occ_tree_to_tokens(sub_occ_map),
                }
                if child_sub_manifest is not None:
                    c_entry['sub_manifest'] = child_sub_manifest
                level_manifest['components'][c['id']] = c_entry

            j_list = container.get('joints') or []
            if j_list:
                j_start = tl.markerPosition
                cur_done = _build_joints(
                    parent_comp, j_list, occ_map, label_prefix, cur_done, total, report,
                    cm, rad, title_prefix=title_prefix,
                )
                j_toks = _timeline_tokens_in_range(tl, j_start, tl.markerPosition)
                level_manifest['joint_tokens'] = j_toks
                if is_top:
                    jg_title = f'{group_name} / Joints'
                    ranges.append((j_start, tl.markerPosition - 1, jg_title))
                    manifest['joints_group'] = jg_title
                    manifest['joint_tokens'] = j_toks
            return occ_map, cur_done, level_manifest

        _, done, top_sub_m = _build_assembly(target_comp, d, '', done, is_top=True)
        manifest['components'] = top_sub_m['components']

    report(total, total, 'Done')
    feature_count = max(0, tl.markerPosition - start)
    made_group = None
    for u_start, u_end, g_title in reversed(ranges):
        if _add_timeline_group(tl, u_start, u_end, g_title):
            made_group = group_name
    tokens = []
    for o in occs:
        try:
            tokens.append(o.entityToken)
        except Exception:
            pass
    return {
        'group_name': made_group,
        'param_map': param_map,
        'feature_count': feature_count,
        'occurrences': tokens,
        'manifest': manifest,
    }


def _step_refs_changed(step, changed_params):
    """True when `step`'s `rebuild_refs` depend on any parameter in `changed_params`."""
    if not changed_params or not isinstance(step, dict):
        return False
    feat = features.get_feature(step.get('op'))
    if feat is None:
        return False
    r = feat.rebuild_refs(step)
    if not r:
        return False
    words = set(re.findall(r'[A-Za-z_][A-Za-z0-9_]*', json.dumps(r)))
    return bool(words & changed_params)


def _joint_expr_dirty(j, dirty_params):
    """Return `(live_dirty, struct_dirty)` for joint spec `j` against `dirty_params`."""
    if not dirty_params or not isinstance(j, dict):
        return False, False
    jp = joints.get_joint(j.get('type'))
    if jp is None:
        return False, False
    live_keys = set(jp.limit_keys) | set(jp.value_keys)
    struct_keys = [k for k in jp.expr_keys if k not in live_keys]
    live_d = False
    if live_keys:
        lblob = json.dumps([j.get(k) for k in live_keys if k in j])
        live_d = bool(set(re.findall(r'[A-Za-z_][A-Za-z0-9_]*', lblob)) & dirty_params)
    struct_d = False
    if struct_keys:
        sblob = json.dumps([j.get(k) for k in struct_keys if k in j])
        struct_d = bool(set(re.findall(r'[A-Za-z_][A-Za-z0-9_]*', sblob)) & dirty_params)
    return live_d, struct_d


def _node_non_joint_refs_changed(node, changed_params):
    """True when any timeline rebuild_refs or instance position/rotate in `node` (recursively) uses `changed_params`."""
    if not changed_params or not isinstance(node, dict):
        return False
    for s in node.get('timeline') or ():
        if _step_refs_changed(s, changed_params):
            return True
    for inst in node.get('instances') or ():
        blob = json.dumps([inst.get('position'), inst.get('rotate')])
        if set(re.findall(r'[A-Za-z_][A-Za-z0-9_]*', blob)) & changed_params:
            return True
    for c in node.get('components') or ():
        if _node_non_joint_refs_changed(c, changed_params):
            return True
    return False


def _node_joint_dirty_flags(node, dirty_params):
    """Return `(any_live_dirty, any_struct_dirty)` across all joints in `node` and nested sub-assemblies."""
    if not dirty_params or not isinstance(node, dict):
        return False, False
    live_any, struct_any = False, False
    for j in node.get('joints') or ():
        ld, sd = _joint_expr_dirty(j, dirty_params)
        live_any |= ld
        struct_any |= sd
    for c in node.get('components') or ():
        ld, sd = _node_joint_dirty_flags(c, dirty_params)
        live_any |= ld
        struct_any |= sd
    return live_any, struct_any


def _node_refs_changed(node, changed_params):
    """True when any nested instance, joint, or step rebuild_refs inside `node` mentions a changed param."""
    if _node_non_joint_refs_changed(node, changed_params):
        return True
    ld, sd = _node_joint_dirty_flags(node, changed_params)
    return ld or sd


def _try_update_joints_in_place(parent_comp, old_joints, new_joints, dirty_params, cm, rad):
    """Update live `AsBuiltJoint` limits/motion values in-place when no structural joint change occurred.

    Returns `(True, updated_count)` on success, or `(False, 0)` if a rebuild is required.
    """
    if len(old_joints) != len(new_joints):
        return False, 0
    abjs = getattr(parent_comp, 'asBuiltJoints', None)
    live_list = [abjs.item(i) for i in range(getattr(abjs, 'count', 0))] if abjs is not None else []
    by_name = {getattr(j, 'name', ''): j for j in live_list}
    plan = []
    for oj, nj in zip(old_joints, new_joints):
        live_d, struct_d = _joint_expr_dirty(nj, dirty_params)
        if struct_d:
            return False, 0
        if oj == nj and not live_d:
            continue
        if oj.get('type') != nj.get('type'):
            return False, 0
        jp = joints.get_joint(nj.get('type'))
        if jp is None or not jp.can_update_live(oj, nj, dirty_params):
            return False, 0
        old_name = oj.get('name') or oj.get('id')
        live_j = by_name.get(old_name)
        if live_j is None:
            return False, 0
        plan.append((jp, nj, live_j))
    for jp, nj, live_j in plan:
        if not jp.apply_limits_and_motion(nj, live_j, cm, rad, _apply_joint_limits):
            return False, 0
        new_name = nj.get('name') or nj.get('id')
        if new_name and getattr(live_j, 'name', None) != new_name:
            try:
                live_j.name = new_name
            except Exception:
                pass
    return True, len(plan)


def _node_only_live_joints_changed(old_node, new_node, dirty_params):
    """True when `old_node` -> `new_node` differs ONLY in live-updatable joint limits/values (recursively)."""
    if not isinstance(old_node, dict) or not isinstance(new_node, dict):
        return False
    if _node_non_joint_refs_changed(new_node, dirty_params):
        return False
    for k in set(old_node) | set(new_node):
        if k in ('joints', 'components'):
            continue
        if old_node.get(k) != new_node.get(k):
            return False
    old_j, new_j = list(old_node.get('joints') or ()), list(new_node.get('joints') or ())
    if len(old_j) != len(new_j):
        return False
    for oj, nj in zip(old_j, new_j):
        live_d, struct_d = _joint_expr_dirty(nj, dirty_params)
        if struct_d:
            return False
        if oj != nj or live_d:
            if oj.get('type') != nj.get('type'):
                return False
            jp = joints.get_joint(nj.get('type'))
            if jp is None or not jp.can_update_live(oj, nj, dirty_params):
                return False
    old_cs, new_cs = list(old_node.get('components') or ()), list(new_node.get('components') or ())
    if len(old_cs) != len(new_cs):
        return False
    for oc, nc in zip(old_cs, new_cs):
        if not _node_only_live_joints_changed(oc, nc, dirty_params):
            return False
    return True


def _rename_group(design, old_gname, new_gname):
    if not old_gname or not new_gname or old_gname == new_gname:
        return
    try:
        tgs = design.timeline.timelineGroups
        for i in range(tgs.count):
            g = tgs.item(i)
            if getattr(g, 'name', None) == old_gname:
                g.name = new_gname
                return
    except Exception:
        pass


def _find_group_exact(design, gname):
    if not gname:
        return None
    try:
        tgs = design.timeline.timelineGroups
        for i in range(tgs.count):
            g = tgs.item(i)
            if getattr(g, 'name', None) == gname:
                return g
    except Exception:
        pass
    return None


def _delete_tokens_checked(design, tokens):
    """Delete entity tokens newest-first; raise DeltaFallback if a live entity refuses deleteMe()."""
    for tok in reversed(list(tokens or ())):
        if not tok:
            continue
        ent = _find_entity(design, tok)
        if ent is None:
            continue
        try:
            ok = ent.deleteMe()
        except Exception as e:
            raise DeltaFallback(f'could not delete entity {tok!r}: {e}') from e
        if ok is False:
            raise DeltaFallback(f'Fusion refused to delete entity {tok!r}')


def apply_delta(design, prev_version, d, group_name='VibeShaper', comp=None, progress=None, base_dir=None):
    """Incrementally update an existing live VibeShaper build in `design` from `prev_version` to `d`.

    Applies a 4-tier Open/Closed diff:
      - Tier 1: Parameter-only / finish-only / placement-only updates (0 geometry rebuilds).
      - Tier 2: Per-component assembly diff (untouched components are never deleted or rebuilt;
                joints-only changes rebuild only the Joints group).
      - Tier 3: Within a modified timeline, keeps the unchanged prefix, calls each feature plugin's
                `update_step()` for in-place scalar edits, and deletes/rebuilds only the suffix from
                the first structural change.
      - Tier 4: Raises `DeltaFallback` before/on unsafe states so the caller cleanly falls back to a
                full `delete_version` + `execute`. Real DSL validation/geometry errors raise `ValueError`.
    """
    import adsk.fusion

    d_res = resolve_includes(d, base_dir=base_dir)
    d_exp = expand_shapes(d_res)
    validate(d_exp)
    if design.designType != adsk.fusion.DesignTypes.ParametricDesignType:
        raise ValueError('Design must be parametric (Capture Design History on)')

    old_manifest = prev_version.get('manifest') if isinstance(prev_version, dict) else None
    if not isinstance(old_manifest, dict):
        raise DeltaFallback('previous version has no build manifest')
    old_dsl_raw = prev_version.get('dsl')
    if not isinstance(old_dsl_raw, dict):
        raise DeltaFallback('previous version has no DSL')

    old_exp = expand_shapes(old_dsl_raw)
    has_components = 'components' in d_exp
    if has_components != ('components' in old_exp):
        raise DeltaFallback('design switched between single-part and assembly')

    # Preserve existing Fusion parameter prefix so unchanged features keep valid parameter bindings.
    old_pmap = dict(prev_version.get('param_map') or {})
    old_prefix = ''
    for ok, ov in old_pmap.items():
        if ok != ov and ov.endswith('_' + ok):
            old_prefix = ov[:-len(ok) - 1]
            break

    try:
        user_params = design.userParameters
        existing_names = {user_params.item(k).name for k in range(user_params.count)}
    except Exception:
        existing_names = set()
    external_names = existing_names - set(old_pmap.values())

    new_orig_params = order_parameters(d_exp.get('parameters') or {}) if d_exp.get('parameters') else {}
    new_pmap = {}
    for k in new_orig_params:
        if k in old_pmap:
            new_pmap[k] = old_pmap[k]
        else:
            cand = f'{old_prefix}_{k}' if old_prefix else k
            if cand in external_names:
                raise DeltaFallback(f'new parameter {cand!r} collides with an external parameter')
            new_pmap[k] = cand

    d_ordered = dict(d_exp, parameters=new_orig_params) if new_orig_params else dict(d_exp)
    new_mapped = _remap_parameters(d_ordered, new_pmap)
    old_mapped = _remap_parameters(old_exp, old_pmap)

    old_params = old_mapped.get('parameters') or {}
    new_params = new_mapped.get('parameters') or {}
    changed_params = {k for k in set(old_params) | set(new_params) if old_params.get(k) != new_params.get(k)}
    new_fusion_names = set(new_pmap.values()) | set(new_params)
    removed_params = []
    _seen_rem = set()
    for k in list(old_params) + list(old_pmap.values()):
        if k not in new_fusion_names and k not in _seen_rem:
            _seen_rem.add(k)
            removed_params.append(k)

    # Expand changed_params to all downstream parameters that depend on them (for rebuild_refs / placement checks).
    def _dep_closure(seeds, pdict):
        dirty = set(seeds)
        growing = True
        while growing:
            growing = False
            for pk, pv in pdict.items():
                if pk not in dirty:
                    refs = set(re.findall(r'[A-Za-z_][A-Za-z0-9_]*', str(pv)))
                    if refs & dirty:
                        dirty.add(pk)
                        growing = True
        return dirty

    dirty_params = _dep_closure(changed_params, new_params) | _dep_closure(changed_params, old_params)
    place_params = placement_parameters(new_mapped) | placement_parameters(old_mapped)
    placement_dirty = bool(dirty_params & place_params)

    um, ex, cm, angle_ex, rad, eval_count, ops, world = _make_exec_helpers(design, new_mapped)
    uctx = _make_update_ctx(design, ex, angle_ex, cm)
    target_comp = comp or design.rootComponent
    tl = design.timeline
    old_group_name = prev_version.get('group_name') or ''
    report = progress or (lambda done, total, label: None)

    stats = {
        'tier': 1,
        'updated_params': len(changed_params),
        'deleted_steps': 0,
        'built_steps': 0,
        'in_place_steps': 0,
        'untouched_components': 0,
        'rebuilt_components': 0,
        'rebuilt_joints': False,
    }

    # Pre-check: verify tracked entities we intend to reuse still exist before mutating anything.
    old_tl = old_mapped.get('timeline') or []
    new_tl = new_mapped.get('timeline') or []
    old_root_recs = list(old_manifest.get('root_steps') or [])
    if old_tl and len(old_root_recs) != len(old_tl):
        raise DeltaFallback('root timeline manifest length mismatch')
    for rec in old_root_recs:
        ptok = rec.get('primary_token')
        if ptok and _find_entity(design, ptok) is None:
            raise DeltaFallback('tracked root entity was deleted manually')

    old_comps_map = {c['id']: c for c in old_mapped.get('components') or ()}
    new_comps_list = list(new_mapped.get('components') or ())
    old_comp_manifests = dict(old_manifest.get('components') or {})
    if has_components:
        for c in new_comps_list:
            cid = c['id']
            if cid in old_comps_map:
                cm_rec = old_comp_manifests.get(cid)
                if not cm_rec or not cm_rec.get('comp_token'):
                    raise DeltaFallback(f'missing manifest for component {cid!r}')
                if _find_entity(design, cm_rec['comp_token']) is None:
                    raise DeltaFallback(f'component {cid!r} was deleted manually')
                comp_chk = _find_entity(design, cm_rec['comp_token'])
                live_chk = _resolve_live_occs(design, target_comp, comp_chk, cm_rec.get('occ_tokens'))
                expected_cnt = cm_rec.get('occ_count', len(cm_rec.get('occ_tokens') or ()))
                if len(live_chk) < expected_cnt or any(o is None for o in live_chk):
                    raise DeltaFallback(f'occurrence of {cid!r} was deleted manually')
                for srec in cm_rec.get('steps') or ():
                    ptok = srec.get('primary_token')
                    if ptok and _find_entity(design, ptok) is None:
                        raise DeltaFallback(f'tracked feature in {cid!r} was deleted manually')

    # Bulk parameter restructure check: adding/replacing dozens of parameters on top of a huge live
    # timeline triggers per-parameter Fusion recomputes and is much slower than delete + clean rebuild.
    added_params = [k for k in new_params if k not in old_params]
    if len(added_params) > 40 and len(removed_params) > 40:
        raise DeltaFallback(
            f'bulk parameter restructure ({len(added_params)} added, {len(removed_params)} removed); '
            'full rebuild is faster'
        )

    # Phase 2: Upsert new / changed user parameters in-place (with live progress & Stop check)
    upsert_items = [(name, expr) for name, expr in new_params.items()
                    if name not in old_params or old_params[name] != expr]
    if upsert_items:
        n_up = len(upsert_items)
        for p_i, (name, expr) in enumerate(upsert_items):
            report(p_i, n_up, f'Updating parameters ({p_i + 1}/{n_up}): {name}')
            _upsert_user_param(design, name, expr, ex, angle_ex, um)

    # Phase 3: Tier 1 Fast Path (parameters, live joint limits/values, and/or top-level finish only)
    tier1_j_live_dirty, tier1_j_struct_dirty = _node_joint_dirty_flags(new_mapped, dirty_params)
    if (not placement_dirty
            and not tier1_j_struct_dirty
            and old_tl == new_tl
            and (old_mapped.get('components') or []) == new_comps_list
            and (old_mapped.get('instances') or []) == (new_mapped.get('instances') or [])
            and (old_mapped.get('joints') or []) == (new_mapped.get('joints') or [])):
        if (old_mapped.get('material') != new_mapped.get('material')
                or old_mapped.get('color') != new_mapped.get('color')):
            if new_mapped.get('material') or new_mapped.get('color') is not None:
                materials.apply_finish(
                    design, comp=comp, bodies=_comp_bodies(target_comp),
                    material=new_mapped.get('material'), color=new_mapped.get('color'),
                )
        if tier1_j_live_dirty and has_components:
            def _sync_tier1_joints(parent_c, container, cm_map):
                ok_j, n_j = _try_update_joints_in_place(
                    parent_c, list(container.get('joints') or ()), list(container.get('joints') or ()),
                    dirty_params, cm, rad,
                )
                if not ok_j:
                    return False
                stats['in_place_steps'] += n_j
                for c_sub in container.get('components') or ():
                    if 'components' not in c_sub:
                        continue
                    c_rec = (cm_map or {}).get(c_sub['id']) or {}
                    comp_s = _find_entity(design, c_rec.get('comp_token')) if c_rec.get('comp_token') else None
                    if comp_s is None:
                        continue
                    sub_m = c_rec.get('sub_manifest') or {}
                    if not _sync_tier1_joints(comp_s, c_sub, sub_m.get('components')):
                        return False
                return True
            if not _sync_tier1_joints(target_comp, new_mapped, old_comp_manifests):
                # Fall through to Phase 5 if any live joint couldn't be updated in-place
                tier1_j_struct_dirty = True
        if not tier1_j_struct_dirty:
            new_manifest = json.loads(json.dumps(old_manifest))
            if old_group_name and group_name and old_group_name != group_name:
                if not has_components:
                    _rename_group(design, old_group_name, group_name)
                else:
                    _rename_group(design, f'{old_group_name} / Root', f'{group_name} / Root')
                    for cid, cm_rec in new_manifest.get('components', {}).items():
                        old_g = cm_rec.get('group_name')
                        if old_g and old_g.startswith(f'{old_group_name} / '):
                            ng = group_name + old_g[len(old_group_name):]
                            _rename_group(design, old_g, ng)
                            cm_rec['group_name'] = ng
                    old_jg = new_manifest.get('joints_group')
                    if old_jg and old_jg.startswith(f'{old_group_name} / '):
                        njg = group_name + old_jg[len(old_group_name):]
                        _rename_group(design, old_jg, njg)
                        new_manifest['joints_group'] = njg
            _delete_user_params(design, removed_params)
            stats['untouched_components'] = len(new_comps_list)
            report(1, 1, 'Done')
            return {
                'group_name': group_name if old_group_name else None,
                'param_map': new_pmap,
                'feature_count': prev_version.get('feature_count', 0),
                'occurrences': list(prev_version.get('occurrences') or []),
                'manifest': new_manifest,
                'delta': stats,
            }

    # Helper for Tier 3 timeline delta (shared by root timeline and modified leaf components)
    any_tl_rolled = [False]

    def _delta_timeline(unit_root, label, old_steps, new_steps, old_recs, old_gname, new_gname,
                        prefix=None, slot_ctx=None):
        if len(old_recs) != len(old_steps):
            raise DeltaFallback(f'{label}: step manifest mismatch')
        sk_map, feat_map = {}, {}
        last_feat = None
        kept_recs = []
        k = 0
        while k < len(old_steps) and k < len(new_steps):
            os_k, ns_k, rec_k = old_steps[k], new_steps[k], old_recs[k]
            feat_k = features.get_feature(ns_k.get('op'))
            primary_ent = _find_entity(design, rec_k.get('primary_token')) if rec_k.get('primary_token') else None
            if os_k == ns_k and not _step_refs_changed(ns_k, dirty_params):
                if rec_k.get('primary_token') and primary_ent is None:
                    raise DeltaFallback(f'{label}[{k}]: tracked entity missing')
            elif (os_k.get('op') == ns_k.get('op')
                  and os_k.get('id') == ns_k.get('id')
                  and not _step_refs_changed(ns_k, dirty_params)
                  and feat_k is not None
                  and primary_ent is not None
                  and feat_k.update_step(os_k, ns_k, primary_ent, uctx)):
                stats['in_place_steps'] += 1
                stats['tier'] = max(stats['tier'], 3)
            else:
                break
            if primary_ent is not None:
                sid = rec_k.get('step_id')
                if rec_k.get('is_sketch'):
                    if sid:
                        sk_map[sid] = primary_ent
                else:
                    if sid:
                        feat_map[sid] = primary_ent
                    last_feat = primary_ent
            kept_recs.append(rec_k)
            k += 1

        if k == len(old_steps) == len(new_steps):
            _rename_group(design, old_gname, new_gname)
            return kept_recs, [], False

        # If any suffix step needs live entity-ID maps from a kept sketch (e.g. multi-profile
        # master sketch), back up `k` to include that sketch so its entity map is repopulated.
        needed_sks = set()
        for ns_tail in new_steps[k:]:
            ft = features.get_feature(ns_tail.get('op'))
            if ft is not None:
                needed_sks.update(ft.required_live_sketches(ns_tail))
        if needed_sks:
            back_k = k
            for idx_p in range(k):
                rec_p = kept_recs[idx_p]
                if rec_p.get('is_sketch') and rec_p.get('step_id') in needed_sks:
                    back_k = min(back_k, idx_p)
            if back_k < k:
                k = back_k
                kept_recs = kept_recs[:k]
                sk_map, feat_map, last_feat = {}, {}, None
                for rec_p in kept_recs:
                    pe = _find_entity(design, rec_p.get('primary_token')) if rec_p.get('primary_token') else None
                    if pe is not None:
                        sid_p = rec_p.get('step_id')
                        if rec_p.get('is_sketch'):
                            if sid_p:
                                sk_map[sid_p] = pe
                        else:
                            if sid_p:
                                feat_map[sid_p] = pe
                            last_feat = pe

        stats['tier'] = max(stats['tier'], 3)
        # Verify every prefix entity we're keeping is valid before deleting the suffix
        tail_tokens = [tok for rec in old_recs[k:] for tok in (rec.get('tokens') or ())]
        old_grp = _find_group_exact(design, old_gname)
        grp_items = []
        if old_grp is not None:
            try:
                grp_items = [old_grp.item(idx) for idx in range(old_grp.count)]
                old_grp.deleteMe(False)
            except Exception:
                pass
        # Compute ungrouped timeline bounds AFTER old_grp.deleteMe(False) (collapsed children have no .index)
        grp_idxs = [i for i in (_timeline_index(it) for it in grp_items) if i >= 0]
        g_start = min(grp_idxs) if grp_idxs else None
        g_end = max(grp_idxs) if grp_idxs else None

        def _ent_tl_idx(tok):
            if not tok or not hasattr(tl, 'item'):
                return -1
            for idx in range(getattr(tl, 'count', 0)):
                try:
                    it = tl.item(idx)
                    if getattr(it, 'isGroup', False):
                        continue
                    if _safe_token(getattr(it, 'entity', None)) == tok:
                        return idx
                except Exception:
                    pass
            return -1

        tail_idxs = [i for i in (_ent_tl_idx(t) for t in tail_tokens) if i >= 0]
        if tail_idxs:
            insert_pos = min(tail_idxs)
        elif g_end is not None:
            insert_pos = g_end + 1
        elif kept_recs:
            kept_idxs = [i for rec in kept_recs for i in (_ent_tl_idx(t) for t in (rec.get('tokens') or ())) if i >= 0]
            insert_pos = (max(kept_idxs) + 1) if kept_idxs else None
        else:
            insert_pos = None
        if insert_pos is None and slot_ctx is not None:
            insert_pos = max(0, getattr(tl, 'count', 0) - slot_ctx['after'])

        suffix_steps = new_steps[k:]
        b_start = tl.markerPosition
        rolled = False
        styled, suffix_recs = [], []
        try:
            # Roll timeline just past the last tail item BEFORE deleting so downstream components &
            # joints are rolled back and never see dangling mid-delete states.
            if tail_idxs:
                del_pos = max(tail_idxs) + 1
                if 0 < del_pos < getattr(tl, 'count', del_pos):
                    try:
                        tl.markerPosition = del_pos
                        rolled = True
                        any_tl_rolled[0] = True
                    except Exception:
                        pass
            _delete_tokens_checked(design, tail_tokens)
            stats['deleted_steps'] += len(old_steps) - k

            if insert_pos is not None and 0 <= insert_pos <= getattr(tl, 'count', insert_pos):
                try:
                    tl.markerPosition = insert_pos
                    b_start = tl.markerPosition
                    rolled = True
                    any_tl_rolled[0] = True
                except Exception:
                    pass
            if suffix_steps:
                _, styled, suffix_recs = _run_timeline_unit(
                    design, tl, unit_root, label, suffix_steps, 0, len(suffix_steps), report,
                    new_params, um, ex, cm, angle_ex, eval_count, ops, world,
                    prefix=prefix, init_sk=sk_map, init_feat=feat_map, init_last=last_feat, start_index=k,
                )
                stats['built_steps'] += len(suffix_steps)
            new_end = tl.markerPosition - 1
        finally:
            if rolled:
                try:
                    tl.moveToEnd()
                except Exception:
                    pass
        final_recs = kept_recs + suffix_recs
        u_start = g_start if g_start is not None else b_start
        if new_gname and u_start is not None and new_end >= u_start and (final_recs or g_start is not None):
            _add_timeline_group(tl, u_start, new_end, new_gname)
        return final_recs, styled, True

    new_manifest = {'root_steps': [], 'components': {}, 'joints_group': None, 'joint_tokens': []}

    # Phase 4: Top-level timeline delta (single-part or hybrid root)
    if old_tl or new_tl:
        old_rg = (f'{old_group_name} / Root' if has_components else old_group_name) if old_group_name else None
        new_rg = f'{group_name} / Root' if has_components else group_name
        root_recs, root_styled, root_changed = _delta_timeline(
            target_comp, 'timeline', old_tl, new_tl, old_root_recs, old_rg, new_rg,
        )
        new_manifest['root_steps'] = root_recs
        if (root_changed
                or old_mapped.get('material') != new_mapped.get('material')
                or old_mapped.get('color') != new_mapped.get('color')):
            if new_mapped.get('material') or new_mapped.get('color') is not None:
                unstyled = [b for b in _comp_bodies(target_comp) if not any(b == sb for sb in root_styled)]
                materials.apply_finish(
                    design, comp=comp, bodies=unstyled,
                    material=new_mapped.get('material'), color=new_mapped.get('color'),
                )

    # Phase 5: Recursive Tier 2 + Tier 3 Assembly Delta (per-component + nested sub-assemblies + instances + joints)
    final_occ_tokens = []
    if has_components:
        def placement(inst):
            return _placement_matrix(inst, cm, rad)

        def _build_sub_recursive(parent_comp, container, label_prefix, title_prefix):
            comps = container['components']
            raw_t = [c.get('name') or c['id'] for c in comps]
            c_titles = [f"{t} ({c['id']})" if raw_t.count(t) > 1 else t for t, c in zip(raw_t, comps)]
            insts = container.get('instances', [])
            omap = {}
            sub_m = {'components': {}, 'joint_tokens': []}
            for k, (c, title) in enumerate(zip(comps, c_titles)):
                full_title = f'{title_prefix} / {title}'
                comp_k, new_occs, deferred_place = _place_component_start(
                    parent_comp, c, insts, placement, cm, rad, design=design,
                )
                c_tl = c.get('timeline') or []
                styled, c_recs = [], []
                if c_tl:
                    _, styled, c_recs = _run_timeline_unit(
                        design, tl, comp_k, f'{label_prefix}components[{k}].timeline', c_tl,
                        0, len(c_tl), report, new_params, um, ex, cm, angle_ex, eval_count, ops, world,
                        prefix=full_title,
                    )
                    stats['built_steps'] += len(c_tl)
                if c.get('material'):
                    unstyled = [b for b in _comp_bodies(comp_k) if not any(b == sb for sb in styled)]
                    materials.apply_finish(design, comp=comp_k, bodies=unstyled, material=c.get('material'))
                if 'components' in c:
                    sub_omap, child_sub_m = _build_sub_recursive(comp_k, c, f'{label_prefix}components[{k}].', full_title)
                else:
                    sub_omap, child_sub_m = {}, None
                new_occs = _place_component_finish(
                    design, parent_comp, comp_k, new_occs, placement, deferred_place,
                )
                c_insts = [x for x in insts if x['component'] == c['id']] or [{}]
                for inst_spec, occ_obj in zip(c_insts, new_occs):
                    eff_color = inst_spec.get('color') if inst_spec.get('color') is not None else c.get('color')
                    if eff_color is not None:
                        materials.apply_finish(design, bodies=[], occurrence=occ_obj, color=eff_color,
                                               material_hint=c.get('material'))
                    if inst_spec.get('id'):
                        omap[inst_spec['id']] = (occ_obj, sub_omap)
                if len(c_insts) == 1 and c['id'] not in omap:
                    omap[c['id']] = (new_occs[0], sub_omap)
                c_entry = {
                    'comp_token': _safe_token(comp_k),
                    'group_name': None,
                    'occ_tokens': [_safe_token(o) for o in new_occs],
                    'occ_count': len(new_occs),
                    'steps': c_recs,
                    'has_sub': 'components' in c,
                    'sub_occ_tree': _occ_tree_to_tokens(sub_omap),
                }
                if child_sub_m is not None:
                    c_entry['sub_manifest'] = child_sub_m
                sub_m['components'][c['id']] = c_entry
            if container.get('joints'):
                j_start = tl.markerPosition
                _build_joints(
                    parent_comp, container['joints'], omap, label_prefix, 0, len(container['joints']),
                    report, cm, rad, title_prefix=title_prefix,
                )
                stats['built_steps'] += len(container['joints'])
                sub_m['joint_tokens'] = _timeline_tokens_in_range(tl, j_start, tl.markerPosition)
            return omap, sub_m

        def _delete_comp_rec(parent_c, cm_rec):
            """Delete a component (top-level grouped or nested ungrouped) and all its children."""
            cm_rec = cm_rec or {}
            g_old = _find_group_exact(design, cm_rec.get('group_name'))
            if g_old is not None:
                if not _delete_group_contents(design, g_old):
                    raise DeltaFallback(f'could not remove component group {cm_rec.get("group_name")!r}')
            else:
                sub_m = cm_rec.get('sub_manifest') or {}
                if sub_m.get('joint_tokens'):
                    _delete_tokens_checked(design, sub_m['joint_tokens'])
                comp_old = _find_entity(design, cm_rec.get('comp_token'))
                for sub_rec in reversed(list((sub_m.get('components') or {}).values())):
                    if comp_old is not None:
                        _delete_comp_rec(comp_old, sub_rec)
                step_toks = [tok for srec in (cm_rec.get('steps') or ()) for tok in (srec.get('tokens') or ())]
                if step_toks:
                    _delete_tokens_checked(design, step_toks)
            comp_old = _find_entity(design, cm_rec.get('comp_token'))
            for occ_rem in reversed(_resolve_live_occs(design, parent_c, comp_old, cm_rec.get('occ_tokens'))):
                if occ_rem is not None and getattr(occ_rem, 'isValid', True):
                    try:
                        occ_rem.deleteMe()
                    except Exception:
                        pass

        def _apply_live_joints_recursive(parent_c, old_node, new_node, omap):
            """Recursively apply in-place live joint limit/motion updates across an untouched sub-assembly."""
            ok_j, n_j = _try_update_joints_in_place(
                parent_c, list(old_node.get('joints') or ()), list(new_node.get('joints') or ()),
                dirty_params, cm, rad,
            )
            if not ok_j:
                return False, 0
            total_u = n_j
            old_c_map = {x['id']: x for x in old_node.get('components') or ()}
            for c_sub in new_node.get('components') or ():
                if 'components' not in c_sub:
                    continue
                cid_s = c_sub['id']
                old_cs = old_c_map.get(cid_s)
                if old_cs is None:
                    return False, 0
                entry = omap.get(cid_s)
                if entry is None:
                    for inst_s in new_node.get('instances') or ():
                        if inst_s.get('component') == cid_s and inst_s.get('id') in omap:
                            entry = omap[inst_s['id']]
                            break
                if entry is None:
                    return False, 0
                occ_s, child_omap = entry
                comp_s = getattr(occ_s, 'component', None)
                if comp_s is None:
                    return False, 0
                sub_ok, sub_n = _apply_live_joints_recursive(comp_s, old_cs, c_sub, child_omap)
                if not sub_ok:
                    return False, 0
                total_u += sub_n
            return True, total_u

        def _with_slot_marker(slot_ctx, fn):
            """Run `fn()` with `tl.markerPosition` rolled to the end of `slot_ctx`'s slice (if any)."""
            if slot_ctx is None:
                return fn()
            ins = max(0, getattr(tl, 'count', 0) - slot_ctx['after'])
            rolled = False
            try:
                tl.markerPosition = ins
                rolled = True
                any_tl_rolled[0] = True
            except Exception:
                rolled = False
            try:
                return fn()
            finally:
                if rolled:
                    try:
                        tl.moveToEnd()
                    except Exception:
                        pass

        def _has_structural_occ_change(old_node, new_node, lvl_m):
            """True when delta inside `new_node` will add, delete, move, or rebuild any occurrence."""
            ocm = {c['id']: c for c in old_node.get('components') or ()}
            nc_list = list(new_node.get('components') or ())
            if set(ocm) != {c['id'] for c in nc_list}:
                return True
            o_insts = list(old_node.get('instances') or ())
            n_insts = list(new_node.get('instances') or ())
            cm_sub = (lvl_m or {}).get('components') or {}
            for nc in nc_list:
                cid_x = nc['id']
                oc = ocm[cid_x]
                if ('components' in nc) != ('components' in oc):
                    return True
                oi = [x for x in o_insts if x['component'] == cid_x] or [{}]
                ni = [x for x in n_insts if x['component'] == cid_x] or [{}]
                if len(oi) != len(ni):
                    return True
                for a, b in zip(oi, ni):
                    pblob = json.dumps([b.get('position'), b.get('rotate')])
                    if (a.get('position') != b.get('position')
                            or a.get('rotate') != b.get('rotate')
                            or bool(set(re.findall(r'[A-Za-z_][A-Za-z0-9_]*', pblob)) & dirty_params)):
                        return True
                if 'components' in nc:
                    c_same = (oc == nc) and not _node_refs_changed(nc, dirty_params)
                    if not c_same:
                        rec_x = cm_sub.get(cid_x) or {}
                        if not isinstance(rec_x.get('sub_manifest'), dict):
                            return True  # Legacy Path D rebuilds occurrences
                        if _has_structural_occ_change(oc, nc, rec_x['sub_manifest']):
                            return True
            return False

        def _delta_assembly(parent_comp, old_container, new_container, old_level_m,
                            label_prefix='', title_prefix=None, is_top=True, slot_ctx=None):
            old_c_map = {c['id']: c for c in old_container.get('components') or ()}
            new_c_list = list(new_container.get('components') or ())
            old_cm_map = dict((old_level_m or {}).get('components') or {})
            new_level_m = {'components': {}, 'joint_tokens': []}
            new_ids = {c['id'] for c in new_c_list}
            joints_dirty = False
            struct_changed_for_parent = False

            old_joints = list(old_container.get('joints') or ())
            new_joints = list(new_container.get('joints') or ())
            old_jg_name = old_manifest.get('joints_group') if is_top else None
            old_j_toks = list((old_level_m or {}).get('joint_tokens') or ())
            joints_pre_deleted = False

            # Delete parent joints (RigidGroup / AsBuiltJoint) BEFORE deleting, rebuilding, or moving
            # any occurrence they reference, preventing dangling assembly pointers that corrupt Fusion saves.
            if (old_joints or old_j_toks) and _has_structural_occ_change(old_container, new_container, old_level_m):
                if is_top and old_jg_name:
                    g_j = _find_group_exact(design, old_jg_name)
                    if g_j is not None:
                        _delete_group_contents(design, g_j)
                _delete_tokens_checked(design, old_j_toks)
                stats['deleted_steps'] += len(old_joints)
                joints_pre_deleted = True
                joints_dirty = True

            # Delete removed components first
            for old_cid in old_c_map:
                if old_cid not in new_ids:
                    stats['tier'] = max(stats['tier'], 2)
                    _delete_comp_rec(parent_comp, old_cm_map.get(old_cid))
                    stats['deleted_steps'] += count_steps(old_c_map[old_cid])
                    joints_dirty = True
                    struct_changed_for_parent = True

            raw_titles = [c.get('name') or c['id'] for c in new_c_list]
            comp_titles = [f"{t} ({c['id']})" if raw_titles.count(t) > 1 else t
                           for t, c in zip(raw_titles, new_c_list)]
            old_insts_all = list(old_container.get('instances') or ())
            new_insts_all = list(new_container.get('instances') or ())
            occ_map = {}

            for k, (c, title) in enumerate(zip(new_c_list, comp_titles)):
                cid = c['id']
                full_title = f'{title_prefix} / {title}' if title_prefix else title
                new_gtitle = f'{group_name} / {title}' if is_top else None
                c_old_insts = [x for x in old_insts_all if x['component'] == cid] or ([{}] if cid in old_c_map else [])
                c_new_insts = [x for x in new_insts_all if x['component'] == cid] or [{}]

                def _build_fresh_comp(u_title):
                    u_start = tl.markerPosition
                    comp_k, new_occs, deferred_place = _place_component_start(
                        parent_comp, c, new_insts_all, placement, cm, rad, design=design,
                    )
                    c_tl = c.get('timeline') or []
                    styled, c_recs = [], []
                    if c_tl:
                        _, styled, c_recs = _run_timeline_unit(
                            design, tl, comp_k, f'{label_prefix}components[{k}].timeline', c_tl,
                            0, len(c_tl), report, new_params, um, ex, cm, angle_ex, eval_count, ops, world,
                            prefix=u_title,
                        )
                        stats['built_steps'] += len(c_tl)
                    if c.get('material'):
                        unstyled = [b for b in _comp_bodies(comp_k) if not any(b == sb for sb in styled)]
                        materials.apply_finish(design, comp=comp_k, bodies=unstyled, material=c.get('material'))
                    if 'components' in c:
                        sub_omap, child_sub_m = _build_sub_recursive(
                            comp_k, c, f'{label_prefix}components[{k}].', u_title,
                        )
                    else:
                        sub_omap, child_sub_m = {}, None
                    new_occs = _place_component_finish(
                        design, parent_comp, comp_k, new_occs, placement, deferred_place,
                    )
                    for inst_spec, occ_obj in zip(c_new_insts, new_occs):
                        eff_color = inst_spec.get('color') if inst_spec.get('color') is not None else c.get('color')
                        if eff_color is not None:
                            materials.apply_finish(design, bodies=[], occurrence=occ_obj, color=eff_color,
                                                   material_hint=c.get('material'))
                        if inst_spec.get('id'):
                            occ_map[inst_spec['id']] = (occ_obj, sub_omap)
                    if len(c_new_insts) == 1 and cid not in occ_map:
                        occ_map[cid] = (new_occs[0], sub_omap)
                    if is_top:
                        _add_timeline_group(tl, u_start, tl.markerPosition - 1, new_gtitle)
                    otoks = [_safe_token(o) for o in new_occs]
                    if is_top:
                        final_occ_tokens.extend(t for t in otoks if t)
                    c_entry = {
                        'comp_token': _safe_token(comp_k),
                        'group_name': new_gtitle,
                        'occ_tokens': otoks,
                        'occ_count': len(new_occs),
                        'steps': c_recs,
                        'has_sub': 'components' in c,
                        'sub_occ_tree': _occ_tree_to_tokens(sub_omap),
                    }
                    if child_sub_m is not None:
                        c_entry['sub_manifest'] = child_sub_m
                    new_level_m['components'][cid] = c_entry

                if cid not in old_c_map:
                    # Added component: build only this component!
                    stats['tier'] = max(stats['tier'], 2)
                    if is_top:
                        stats['rebuilt_components'] += 1
                    joints_dirty = True
                    struct_changed_for_parent = True
                    _with_slot_marker(slot_ctx, lambda: _build_fresh_comp(full_title))
                    continue

                old_c = old_c_map[cid]
                cm_rec = old_cm_map.get(cid)
                if not cm_rec or not cm_rec.get('comp_token'):
                    raise DeltaFallback(f'missing manifest for component {cid!r}')
                old_gtitle = cm_rec.get('group_name')
                c_has_sub = 'components' in c
                old_has_sub = 'components' in old_c
                c_geom_same = (old_c == c) and not _node_refs_changed(c, dirty_params)

                # Resolve surviving component & occurrences before deciding sub-assembly path
                comp_k = _find_entity(design, cm_rec['comp_token'])
                live_occs = _resolve_live_occs(design, parent_comp, comp_k, cm_rec.get('occ_tokens'))
                if comp_k is None or any(o is None for o in live_occs):
                    raise DeltaFallback(f'component {cid!r} entities no longer valid')

                # Sub-assembly switched to/from leaf, or modified sub-assembly without recursive sub_manifest
                sub_tree_tokens = cm_rec.get('sub_occ_tree') or {}
                child_sub_m_out = cm_rec.get('sub_manifest')
                c_recs = list(cm_rec.get('steps') or [])
                c_styled = []
                c_tl_changed = False
                sub_omap = None

                if c_has_sub != old_has_sub:
                    stats['tier'] = max(stats['tier'], 2)
                    if is_top:
                        stats['rebuilt_components'] += 1
                    joints_dirty = True
                    struct_changed_for_parent = True
                    _delete_comp_rec(parent_comp, cm_rec)
                    stats['deleted_steps'] += count_steps(old_c)
                    _with_slot_marker(slot_ctx, lambda: _build_fresh_comp(full_title))
                    continue

                if c_has_sub:
                    if c_geom_same:
                        if is_top:
                            stats['untouched_components'] += 1
                            _rename_group(design, old_gtitle, new_gtitle)
                        sub_omap = _tokens_to_occ_tree(design, comp_k, sub_tree_tokens) if sub_tree_tokens else {}
                    elif _node_only_live_joints_changed(old_c, c, dirty_params):
                        # Fast Path B: ONLY joint limits/values changed inside this sub-assembly (0 deletes, 0 rebuilds!)
                        sub_omap = _tokens_to_occ_tree(design, comp_k, sub_tree_tokens) if sub_tree_tokens else {}
                        ok_lj, n_lj = _apply_live_joints_recursive(comp_k, old_c, c, sub_omap)
                        if ok_lj:
                            stats['in_place_steps'] += n_lj
                            if is_top:
                                stats['untouched_components'] += 1
                                _rename_group(design, old_gtitle, new_gtitle)
                        else:
                            # Fallback to recursive or full sub-assembly rebuild below
                            sub_omap = None
                    if sub_omap is None:
                        if isinstance(cm_rec.get('sub_manifest'), dict):
                            # Recursive Path C: delta INSIDE this sub-assembly without deleting untouched children!
                            stats['tier'] = max(stats['tier'], 2)
                            if is_top:
                                stats['rebuilt_components'] += 1
                            child_slot = slot_ctx
                            ungrouped_top = False
                            if is_top and old_gtitle:
                                old_grp = _find_group_exact(design, old_gtitle)
                                if old_grp is not None:
                                    try:
                                        g_items = [old_grp.item(idx) for idx in range(old_grp.count)]
                                        old_grp.deleteMe(False)
                                        g_idxs = [i for i in (_timeline_index(it) for it in g_items) if i >= 0]
                                        if g_idxs:
                                            g_start_sub = min(g_idxs)
                                            g_end_sub = max(g_idxs)
                                            child_slot = {
                                                'start': g_start_sub,
                                                'after': max(0, getattr(tl, 'count', 0) - 1 - g_end_sub),
                                            }
                                            ungrouped_top = True
                                    except Exception:
                                        pass
                            if (old_c.get('timeline') or []) != (c.get('timeline') or []) or any(
                                    _step_refs_changed(s, dirty_params) for s in (c.get('timeline') or ())):
                                c_recs, c_styled, c_tl_changed = _delta_timeline(
                                    comp_k, f'{label_prefix}components[{k}].timeline',
                                    old_c.get('timeline') or [], c.get('timeline') or [],
                                    list(cm_rec.get('steps') or []), None, None, prefix=full_title, slot_ctx=child_slot,
                                )
                            if c.get('name') != old_c.get('name') and c.get('name'):
                                try:
                                    comp_k.name = c['name']
                                except Exception:
                                    pass
                            if c_tl_changed or c.get('material') != old_c.get('material'):
                                if c.get('material'):
                                    unstyled = [b for b in _comp_bodies(comp_k) if not any(b == sb for sb in c_styled)]
                                    materials.apply_finish(design, comp=comp_k, bodies=unstyled, material=c.get('material'))
                            sub_omap, child_sub_m_out, sub_struct_dirty = _delta_assembly(
                                comp_k, old_c, c, cm_rec['sub_manifest'],
                                label_prefix=f'{label_prefix}components[{k}].',
                                title_prefix=full_title, is_top=False, slot_ctx=child_slot,
                            )
                            sub_tree_tokens = _occ_tree_to_tokens(sub_omap)
                            if sub_struct_dirty:
                                joints_dirty = True
                                struct_changed_for_parent = True
                            if ungrouped_top and child_slot is not None:
                                new_end_sub = getattr(tl, 'count', 0) - 1 - child_slot['after']
                                if new_end_sub >= child_slot['start']:
                                    _add_timeline_group(tl, child_slot['start'], new_end_sub, new_gtitle)
                        else:
                            # Legacy Path D: no recursive sub_manifest yet -> rebuild ONLY this sub-assembly & record it
                            stats['tier'] = max(stats['tier'], 2)
                            if is_top:
                                stats['rebuilt_components'] += 1
                            joints_dirty = True
                            struct_changed_for_parent = True
                            _delete_comp_rec(parent_comp, cm_rec)
                            stats['deleted_steps'] += count_steps(old_c)
                            _with_slot_marker(slot_ctx, lambda: _build_fresh_comp(full_title))
                            continue
                else:
                    # Surviving leaf component (unchanged or Tier 3 timeline delta)
                    if c_geom_same:
                        if is_top:
                            stats['untouched_components'] += 1
                            _rename_group(design, old_gtitle, new_gtitle)
                    else:
                        stats['tier'] = max(stats['tier'], 2)
                        if is_top:
                            stats['rebuilt_components'] += 1
                        c_recs, c_styled, c_tl_changed = _delta_timeline(
                            comp_k, f'{label_prefix}components[{k}].timeline',
                            old_c.get('timeline') or [], c.get('timeline') or [],
                            list(cm_rec.get('steps') or []),
                            old_gtitle if is_top else None,
                            new_gtitle if is_top else None,
                            prefix=full_title, slot_ctx=slot_ctx,
                        )
                        if c.get('name') != old_c.get('name') and c.get('name'):
                            try:
                                comp_k.name = c['name']
                            except Exception:
                                pass
                        if c_tl_changed or c.get('material') != old_c.get('material'):
                            if c.get('material'):
                                unstyled = [b for b in _comp_bodies(comp_k) if not any(b == sb for sb in c_styled)]
                                materials.apply_finish(design, comp=comp_k, bodies=unstyled, material=c.get('material'))
                    sub_omap = {}

                # Sync instances (position / rotate / grounded / color / count) in-place!
                if len(c_new_insts) == len(live_occs):
                    cur_occs = live_occs
                elif len(c_new_insts) > len(live_occs):
                    stats['tier'] = max(stats['tier'], 2)
                    cur_occs = list(live_occs)

                    def _add_extra_occs():
                        for extra_inst in c_new_insts[len(live_occs):]:
                            m_ex = placement(extra_inst)
                            new_o = parent_comp.occurrences.addExistingComponent(comp_k, m_ex)
                            try:
                                actual_ex = getattr(new_o, 'transform2', None) or getattr(new_o, 'transform', None)
                                if actual_ex is not None and _matrix_differs(actual_ex, m_ex):
                                    _set_occ_transform(new_o, m_ex)
                                    _capture_snapshot(design)
                            except Exception:
                                pass
                            if extra_inst.get('id'):
                                try:
                                    new_o.name = extra_inst['id']
                                except Exception:
                                    pass
                            if extra_inst.get('grounded'):
                                try:
                                    new_o.isGrounded = True
                                except Exception:
                                    pass
                            cur_occs.append(new_o)

                    _with_slot_marker(slot_ctx, _add_extra_occs)
                    joints_dirty = True
                    struct_changed_for_parent = True
                else:
                    stats['tier'] = max(stats['tier'], 2)
                    cur_occs = live_occs[:len(c_new_insts)]
                    for o_del in reversed(live_occs[len(c_new_insts):]):
                        try:
                            if not o_del.deleteMe():
                                raise DeltaFallback('Fusion refused to delete extra occurrence')
                        except DeltaFallback:
                            raise
                        except Exception as e:
                            raise DeltaFallback(f'could not delete extra occurrence: {e}') from e
                    joints_dirty = True
                    struct_changed_for_parent = True

                for idx_i, (inst_spec, occ_obj) in enumerate(zip(c_new_insts, cur_occs)):
                    old_ispec = c_old_insts[idx_i] if idx_i < len(c_old_insts) else {}
                    pos_blob = json.dumps([inst_spec.get('position'), inst_spec.get('rotate')])
                    pos_param_dirty = bool(set(re.findall(r'[A-Za-z_][A-Za-z0-9_]*', pos_blob)) & dirty_params)
                    if (old_ispec.get('position') != inst_spec.get('position')
                            or old_ispec.get('rotate') != inst_spec.get('rotate')
                            or pos_param_dirty):
                        _set_occ_transform(occ_obj, placement(inst_spec))
                        _capture_snapshot(design)
                        joints_dirty = True
                        struct_changed_for_parent = True
                    if bool(old_ispec.get('grounded', False)) != bool(inst_spec.get('grounded', False)):
                        try:
                            occ_obj.isGrounded = bool(inst_spec.get('grounded', False))
                        except Exception:
                            pass
                    if inst_spec.get('id') and old_ispec.get('id') != inst_spec.get('id'):
                        try:
                            occ_obj.name = inst_spec['id']
                        except Exception:
                            pass
                    old_col = old_ispec.get('color') if old_ispec.get('color') is not None else old_c.get('color')
                    new_col = inst_spec.get('color') if inst_spec.get('color') is not None else c.get('color')
                    if new_col is not None and (c_tl_changed or c.get('material') != old_c.get('material') or new_col != old_col):
                        materials.apply_finish(design, bodies=[], occurrence=occ_obj, color=new_col,
                                               material_hint=c.get('material'))

                for inst_spec, occ_obj in zip(c_new_insts, cur_occs):
                    if inst_spec.get('id'):
                        occ_map[inst_spec['id']] = (occ_obj, sub_omap)
                if len(c_new_insts) == 1 and cid not in occ_map:
                    occ_map[cid] = (cur_occs[0], sub_omap)

                otoks = [_safe_token(o) for o in cur_occs]
                if is_top:
                    final_occ_tokens.extend(t for t in otoks if t)
                c_entry = {
                    'comp_token': cm_rec['comp_token'],
                    'group_name': new_gtitle,
                    'occ_tokens': otoks,
                    'occ_count': len(cur_occs),
                    'steps': c_recs,
                    'has_sub': c_has_sub,
                    'sub_occ_tree': sub_tree_tokens,
                }
                if child_sub_m_out is not None:
                    c_entry['sub_manifest'] = child_sub_m_out
                new_level_m['components'][cid] = c_entry

            # Joints delta at this assembly level (try in-place limits/motion update before rebuilding!)
            j_live_d, j_struct_d = False, False
            for nj in new_joints:
                ld, sd = _joint_expr_dirty(nj, dirty_params)
                j_live_d |= ld
                j_struct_d |= sd
            new_jg_name = (f'{group_name} / Joints' if new_joints else None) if is_top else None

            joints_changed = joints_dirty or (old_joints != new_joints) or j_live_d or j_struct_d
            updated_j_in_place = False
            if joints_changed and not joints_dirty and not j_struct_d and not joints_pre_deleted and old_joints:
                ok_jp, n_jp = _try_update_joints_in_place(parent_comp, old_joints, new_joints, dirty_params, cm, rad)
                if ok_jp:
                    stats['in_place_steps'] += n_jp
                    updated_j_in_place = True
                    if is_top and old_jg_name and new_jg_name:
                        _rename_group(design, old_jg_name, new_jg_name)
                        new_manifest['joints_group'] = new_jg_name
                        new_manifest['joint_tokens'] = old_j_toks
                    new_level_m['joint_tokens'] = old_j_toks

            if joints_changed and not updated_j_in_place:
                if old_joints or new_joints:
                    stats['tier'] = max(stats['tier'], 2)
                    if is_top:
                        stats['rebuilt_joints'] = True
                if not joints_pre_deleted:
                    if is_top and old_jg_name:
                        g_j = _find_group_exact(design, old_jg_name)
                        if g_j is not None:
                            _delete_group_contents(design, g_j)
                    _delete_tokens_checked(design, old_j_toks)
                    stats['deleted_steps'] += len(old_joints)
                if new_joints:
                    def _rebuild_level_joints():
                        j_start = tl.markerPosition
                        _build_joints(
                            parent_comp, new_joints, occ_map, label_prefix, 0, len(new_joints), report, cm, rad,
                            title_prefix=title_prefix,
                        )
                        stats['built_steps'] += len(new_joints)
                        j_toks = _timeline_tokens_in_range(tl, j_start, tl.markerPosition)
                        if is_top:
                            _add_timeline_group(tl, j_start, tl.markerPosition - 1, new_jg_name)
                            new_manifest['joints_group'] = new_jg_name
                            new_manifest['joint_tokens'] = j_toks
                        new_level_m['joint_tokens'] = j_toks
                    _with_slot_marker(slot_ctx if not is_top else None, _rebuild_level_joints)
            elif not joints_changed:
                new_level_m['joint_tokens'] = old_j_toks
                if is_top and old_jg_name and new_jg_name:
                    _rename_group(design, old_jg_name, new_jg_name)
                    new_manifest['joints_group'] = new_jg_name
                    new_manifest['joint_tokens'] = old_j_toks

            return occ_map, new_level_m, struct_changed_for_parent

        top_occ_map, top_level_m, _ = _delta_assembly(
            target_comp, old_mapped, new_mapped, old_manifest,
            label_prefix='', title_prefix=None, is_top=True, slot_ctx=None,
        )
        new_manifest['components'] = top_level_m['components']

        # Rolling the timeline marker backward before existing AsBuiltJoints resets their live motion
        # values to rest in Fusion 360; restore DSL motion values in-place via each joint plugin.
        if any_tl_rolled[0]:
            def _restore_motions(parent_c, container, omap):
                abjs = getattr(parent_c, 'asBuiltJoints', None)
                live_list = [abjs.item(i) for i in range(getattr(abjs, 'count', 0))] if abjs is not None else []
                by_name = {getattr(j, 'name', ''): j for j in live_list}
                for jspec in container.get('joints') or ():
                    jp = joints.get_joint(jspec.get('type'))
                    if jp is None or jp.fusion_collection != 'asBuiltJoints':
                        continue
                    jname = jspec.get('name') or jspec.get('id')
                    live_j = by_name.get(jname)
                    if live_j is not None:
                        try:
                            jp.apply_motion(jspec, live_j, cm, rad)
                        except Exception:
                            pass
                for c_sub in container.get('components') or ():
                    if 'components' not in c_sub:
                        continue
                    cid_s = c_sub['id']
                    entry = omap.get(cid_s)
                    if entry is None:
                        for inst_s in container.get('instances') or ():
                            if inst_s.get('component') == cid_s and inst_s.get('id') in omap:
                                entry = omap[inst_s['id']]
                                break
                    if entry is not None:
                        occ_s, child_omap = entry
                        comp_s = getattr(occ_s, 'component', None)
                        if comp_s is not None:
                            _restore_motions(comp_s, c_sub, child_omap)
            _restore_motions(target_comp, new_mapped, top_occ_map)

    _delete_user_params(design, removed_params)
    # Post-delta timeline health check: if rolling/patching left any timeline feature or joint in
    # ErrorFeatureHealthState (2), trigger a clean rebuild rather than leaving a corrupt state.
    if hasattr(tl, 'item'):
        err_state = getattr(getattr(adsk.fusion, 'FeatureHealthStates', None), 'ErrorFeatureHealthState', 2)
        for idx in range(getattr(tl, 'count', 0)):
            try:
                it = tl.item(idx)
                if getattr(it, 'isGroup', False):
                    continue
                ent = getattr(it, 'entity', None)
                if ent is not None and getattr(ent, 'healthState', 0) == err_state:
                    raise DeltaFallback(f'timeline feature {getattr(ent, "name", idx)!r} entered error state after delta')
            except DeltaFallback:
                raise
            except Exception:
                pass
    report(1, 1, 'Done')
    return {
        'group_name': group_name,
        'param_map': new_pmap,
        'feature_count': max(0, getattr(tl, 'count', tl.markerPosition)),
        'occurrences': final_occ_tokens,
        'manifest': new_manifest,
        'delta': stats,
    }


def sync_version(design, version, occ_token=None, other_fusion_params=None):
    """Deterministically sync manual Fusion 360 edits back into `version` in-place."""
    try:
        from . import sync as _sync
    except ImportError:
        import sync as _sync
    return _sync.sync_version(design, version, occ_token=occ_token, other_fusion_params=other_fusion_params)


def import_design(design, target_entity=None, other_fusion_params=None, other_occ_tokens=None):
    """Deterministically import an existing Fusion 360 component or timeline into a VibeShaper JSON DSL."""
    try:
        from . import sync as _sync
    except ImportError:
        import sync as _sync
    return _sync.import_design(
        design, target_entity=target_entity,
        other_fusion_params=other_fusion_params, other_occ_tokens=other_occ_tokens,
    )
