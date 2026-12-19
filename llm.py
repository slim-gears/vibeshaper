"""VibeShaper LLM orchestration: prompt -> validated DSL dict.
Generation goes through whichever provider plugin (providers/) the caller names; nothing here
knows any particular provider.
"""
import datetime
import json
import pathlib
import sys
from typing import Any, Callable, Dict, List, Optional

try:
    from . import dsl, features, providers, shapes, userdata
except ImportError:  # run as a plain script
    import dsl, features, providers, shapes, userdata

LOG_FILE = userdata.path('vibeshaper.log')
LAST_RESPONSE_FILE = userdata.path('last_response.txt')

_SYSTEM_HEAD = """You are a CAD engineer. Convert the user's request into a parametric design written in this JSON DSL.
Output ONLY the JSON object.

FORMAT
{"name": optional_name, "material": optional_material, "color": optional_color, "parameters": {name: expression, ...}, "timeline": [step, ...]}
(a design of several parts adds "components" and "instances"; see ASSEMBLIES)

PARAMETERS
- snake_case names; values like "60 mm" or expressions over other parameters ("width - 2 * wall").
- Put every meaningful dimension in a parameter and reference it everywhere (sketches, offsets, distances),
  so the user can edit the design later. Lengths are mm. Expressions may use + - * / and parentheses.
- Prefix parameter names with the part or component name where helpful (e.g. "elbow_od", "flange_dia", "boss_len")
  rather than generic names ("dia", "length"), so multiple parts can coexist cleanly in one document.

COORDINATES (world, Z is up)
- plane "xy": the ground. Sketch point [a, b] = world (X=a, Y=b). Positive extrude distance goes up (+Z).
- plane "xz": front. Sketch point [a, b] = world (X=a, Z=b). Positive extrude distance goes toward +Y.
- plane "yz": side.  Sketch point [a, b] = world (Y=a, Z=b). Positive extrude distance goes toward +X.
- "offset" moves the sketch plane along its normal: plane "xy" with offset "h" sketches at Z = h.
- To center an extrusion of length "w" across the origin (e.g. over a centered base spanning -w/2 to +w/2),
  set the sketch "offset": "-w / 2" and extrude "distance": "w" (never "offset": "w / 2" with positive "w", which extrudes from +w/2 to +3w/2 off the side!).
- To cut through a plate extruded from 0 to +t: if the cut sketch is on the top face ("offset": "t"), extrude "distance": "-t" (negative!); if at offset 0, extrude "distance": "t" (positive!).

OPERATIONS (Each timeline step must contain ONLY its required keys!):
"""

_SYSTEM_ASSEMBLIES = """
ASSEMBLIES (separate parts, nested sub-assemblies, and motion joints)
{"parameters": {...}, "timeline": [],
 "components": [{"id": name, "name": "Readable part name", "material": optional_material, "color": optional_color,
                 "timeline": [step, ...] (optional when nested "components" or "include" is present),
                 "include": "./path/to/sub.json", "parameters": {child_param: expr} (optional modular file include),
                 "components": [...], "instances": [...], "joints": [...] (optional nested sub-assembly)}, ...],
 "instances": [{"component": component_id, "id": name (optional), "color": optional_color, "grounded": true|false (optional),
                "position": [x, y, z] (optional, default [0, 0, 0]),
                "rotate": [{"axis": "x"|"y"|"z", "angle": angle}, ...] (optional)}, ...],
 "joints": [{"id": name (optional), "name": text (optional), "type": joint_type, ...}, ...]}
- Each component is its own part with its own timeline (its own sketch and feature ids). Parameters are shared across all levels.
- Nested sub-assemblies: any component may contain its own "components", "instances", and "joints" (up to 8 levels deep);
  placing a sub-assembly multiple times shares its geometry and internal joints and multiplies BOM quantities automatically.
- Identical parts are ONE component placed by several instances (four equal legs: one component, four instances).
  Model it once around its own origin; each instance turns it about world axes in order, then moves it to "position".
- A component without instances is placed once, exactly where its timeline modeled it.
- Set "grounded": true on the fixed base instance. Joint occurrence refs ("part1"/"part2"/"parts") accept an instance id,
  a single-instance component id, or a nested path like "sub_inst/child_inst".
- Parts that differ in any size are separate components. An instance can't be a mirror image: turn the part instead,
  or make a separate component.
- The top-level "timeline" may stay empty when everything is in components.

JOINT TYPES (for "joints" at root or inside any sub-assembly)
"""

_SYSTEM_BOM = """
BILL OF MATERIALS (optional: for designs meant to be built, ordered and assembled)
- Bought parts made by ready-made steps (motors, rails, extrusions...) and screws given on bolt holes are counted
  automatically, once per instance of their component and per pattern copy.
- List anything else under "bom", at the top level or on a component (then once per instance):
  [{"category": "Electronics", "item": "24 V 6 A power supply", "qty": 1, "note": text (optional), "link": url (optional)}]
  Cables: "unit": "m" and "qty" a length expression, e.g. {"category": "Wiring", "item": "4-core 22 AWG cable",
  "unit": "m", "qty": "x_travel + 400 mm", "round": 0.5} (rounded up to 0.5 m).
- A component (or single-part design) that isn't a bought part is listed as a part to make; give it "material" (e.g. "PETG", "PLA", "Aluminum 6061", "Brass", "Stainless Steel") and optionally "color" (e.g. "#ff6600", "matte black", "orange", "clear", [255, 102, 0]). VibeShaper applies the physical material and color in Fusion 360 as well as recording "material" in the BOM.

RULES & BEST PRACTICES
- NEVER combine two operations into one step! Each operation MUST be its own separate entry in the `timeline` array."""

_SYSTEM_RULES_TAIL = """- The first 3D operation must be "new_body". "cut"/"join" must overlap existing material.
- An extrude or revolve uses EVERY closed region of its sketch. Never draw a shape inside another shape in the same sketch.
- A sketch must be defined before the operation that uses it.
- Prefer centering features at [0, 0].
"""

_SYSTEM_EXAMPLES = """
EXAMPLE 1 (hollow enclosure with rounded corners)
""" + json.dumps({
    'parameters': {'box_width': '80 mm', 'box_length': '120 mm', 'box_height': '40 mm',
                   'wall_thick': '3 mm', 'corner_r': '6 mm'},
    'timeline': [
        {'op': 'sketch', 'id': 'base', 'plane': 'xy', 'entities': [
            {'type': 'center_rectangle', 'center': [0, 0], 'width': 'box_width', 'height': 'box_length'}]},
        {'op': 'extrude', 'id': 'outer_body', 'sketch': 'base', 'distance': 'box_height', 'mode': 'new_body'},
        {'op': 'fillet', 'edges': 'vertical', 'radius': 'corner_r'},
        {'op': 'shell', 'remove_faces': 'top', 'thickness': 'wall_thick'},
    ]}) + """

EXAMPLE 2 (flanged hub with bolt pattern)
""" + json.dumps({
    'parameters': {'flange_dia': '80 mm', 'flange_thick': '8 mm', 'boss_dia': '40 mm', 'boss_h': '30 mm',
                   'bore_dia': '20 mm', 'bolt_dia': '6 mm', 'bolt_r': '30 mm', 'bolt_qty': '6'},
    'timeline': [
        {'op': 'sketch', 'id': 'flange_sk', 'plane': 'xy', 'entities': [
            {'type': 'circle', 'center': [0, 0], 'diameter': 'flange_dia'}]},
        {'op': 'extrude', 'sketch': 'flange_sk', 'distance': 'flange_thick', 'mode': 'new_body'},
        {'op': 'sketch', 'id': 'boss_sk', 'plane': 'xy', 'offset': 'flange_thick', 'entities': [
            {'type': 'circle', 'center': [0, 0], 'diameter': 'boss_dia'}]},
        {'op': 'extrude', 'sketch': 'boss_sk', 'distance': 'boss_h', 'mode': 'join'},
        {'op': 'sketch', 'id': 'bore_sk', 'plane': 'xy', 'entities': [
            {'type': 'circle', 'center': [0, 0], 'diameter': 'bore_dia'}]},
        {'op': 'extrude', 'sketch': 'bore_sk', 'distance': 'flange_thick + boss_h', 'mode': 'cut'},
        {'op': 'sketch', 'id': 'one_bolt', 'plane': 'xy', 'entities': [
            {'type': 'circle', 'center': ['bolt_r', 0], 'diameter': 'bolt_dia'}]},
        {'op': 'extrude', 'id': 'bolt_cut', 'sketch': 'one_bolt', 'distance': 'flange_thick', 'mode': 'cut'},
        {'op': 'circular_pattern', 'feature': 'bolt_cut', 'axis': 'z', 'quantity': 'bolt_qty'},
        {'op': 'chamfer', 'edges': 'circular', 'distance': '1 mm'}
    ]}) + """

EXAMPLE 3 (swept pipe elbow with through-bore, threaded outlet, and mirrored ribs)
""" + json.dumps({
    'parameters': {
        'pipe_od': '30 mm', 'pipe_id': '16 mm', 'pipe_len': '80 mm',
        'flange_dia': '80 mm', 'flange_thick': '10 mm',
        'boss_dia': '40 mm', 'boss_len': '25 mm', 'bore_dia': '20 mm',
        'gusset_thick': '4 mm'
    },
    'timeline': [
        {'op': 'sketch', 'id': 'path_sk', 'plane': 'xz', 'entities': [
            {'type': 'polyline', 'points': [[0, 'pipe_len'], [0, 0], ['pipe_len', 0]], 'closed': False}]},
        {'op': 'sketch', 'id': 'outer_sk', 'plane': 'xy', 'offset': 'pipe_len', 'entities': [
            {'type': 'circle', 'center': [0, 0], 'diameter': 'pipe_od'}]},
        {'op': 'sweep', 'id': 'pipe_body', 'sketch': 'outer_sk', 'path': 'path_sk', 'mode': 'new_body'},
        {'op': 'sketch', 'id': 'flange_sk', 'plane': 'xy', 'offset': 'pipe_len - flange_thick', 'entities': [
            {'type': 'circle', 'center': [0, 0], 'diameter': 'flange_dia'}]},
        {'op': 'extrude', 'sketch': 'flange_sk', 'distance': 'flange_thick', 'mode': 'join'},
        {'op': 'sketch', 'id': 'boss_sk', 'plane': 'yz', 'offset': 'pipe_len', 'entities': [
            {'type': 'circle', 'center': [0, 0], 'diameter': 'boss_dia'}]},
        {'op': 'extrude', 'sketch': 'boss_sk', 'distance': 'boss_len', 'mode': 'join'},
        {'op': 'sketch', 'id': 'inner_sk', 'plane': 'xy', 'offset': 'pipe_len', 'entities': [
            {'type': 'circle', 'center': [0, 0], 'diameter': 'pipe_id'}]},
        {'op': 'sketch', 'id': 'cut_path_sk', 'plane': 'xz', 'entities': [
            {'type': 'polyline', 'points': [[0, 'pipe_len + 2 mm'], [0, 0], ['pipe_len + boss_len + 2 mm', 0]], 'closed': False}]},
        {'op': 'sweep', 'id': 'bore_sweep', 'sketch': 'inner_sk', 'path': 'cut_path_sk', 'mode': 'cut'},
        {'op': 'sketch', 'id': 'port_sk', 'plane': 'yz', 'offset': 'pipe_len + boss_len', 'entities': [
            {'type': 'circle', 'center': [0, 0], 'diameter': 'bore_dia'}]},
        {'op': 'extrude', 'id': 'port_cut', 'sketch': 'port_sk', 'distance': '-boss_len', 'mode': 'cut'},
        {'op': 'thread', 'feature': 'port_cut', 'target': 'internal', 'designation': 'M20x2.5', 'modeled': True},
        {'op': 'sketch', 'id': 'gusset_sk', 'plane': 'xz', 'offset': 'pipe_od / 4', 'entities': [
            {'type': 'polygon', 'points': [[0, 'pipe_len - flange_thick - 5 mm'], [0, 0], ['pipe_len - 5 mm', 0]], 'closed': True}]},
        {'op': 'extrude', 'id': 'gusset', 'sketch': 'gusset_sk', 'distance': 'gusset_thick', 'mode': 'join'},
        {'op': 'mirror', 'feature': 'gusset', 'plane': 'xz', 'combine': True}
    ]})

TOOLS_NOTE = """

TOOLS
- You can call tools before answering. Use them when they help; when you have what you need, reply with
  ONLY the JSON design.
"""

SHAPES_NOTE = """

READY-MADE SHAPES (one step each; use them instead of drawing these by hand)
"""


def _build_system():
    parts = [
        _SYSTEM_HEAD + dsl.features_prompt(),
        _SYSTEM_ASSEMBLIES + dsl.joints_prompt() + '\n' + _SYSTEM_BOM,
        dsl.feature_rules_prompt(),
        _SYSTEM_RULES_TAIL + _SYSTEM_EXAMPLES,
    ]
    text = '\n'.join(p for p in parts if p)
    sp = dsl.shapes_prompt()
    if sp:
        text += SHAPES_NOTE + sp
    return text


def _refresh_system():
    global SYSTEM
    SYSTEM = _build_system()


SYSTEM = _build_system()
features.on_change(_refresh_system)
shapes.on_change(_refresh_system)

CONTEXT_NOTE = """

THE USER'S CURRENT DESIGN (for reference; your design is built as new geometry next to it)
"""

MAX_TOOL_CALLS = 25


def system_prompt(tools=False, notes=''):
    """The system prompt; with tools, a general note plus what the offered toolkits say about theirs."""
    if not tools:
        return SYSTEM
    return SYSTEM + TOOLS_NOTE + (f'\n{notes.strip()}' if notes and notes.strip() else '')


def with_design_context(content, summary):
    """A user message with a picture of the current design, for models that can't call tools."""
    return f'{content}{CONTEXT_NOTE}{summary}' if summary else content


def clean_json(text):
    text = text.strip()
    if text.startswith('```'):
        lines = text.splitlines()
        if lines and lines[0].startswith('```'):
            lines = lines[1:]
        if lines and lines[-1].strip() == '```':
            lines = lines[:-1]
        text = '\n'.join(lines).strip()
    if text and not text.startswith('{') and '{' in text and '}' in text:
        text = text[text.index('{'):text.rindex('}') + 1]  # prose around the JSON
    return text


def get_provider(provider_id):
    prov = providers.get_provider(provider_id)
    if not prov:
        raise ValueError(f'Unknown model provider: {provider_id!r}')
    return prov


def log_transcript(provider, model, prompt_or_msg, response_text, thinking_text='', error=None, attempt=1,
                   tool_trace=None):
    """Append a full record of the LLM call to vibeshaper.log and overwrite last_response.txt."""
    now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    sep = '=' * 80
    prompt_str = prompt_or_msg if isinstance(prompt_or_msg, str) else json.dumps(prompt_or_msg, indent=2)
    entry = [
        sep,
        f'[{now}] Provider: {provider} | Model: {model} | Attempt: {attempt}',
        '--- USER / PROMPT ---',
        prompt_str.strip(),
    ]
    if tool_trace:
        entry.extend([
            '--- TOOLS ---',
            '\n'.join(str(t) for t in tool_trace),
        ])
    if thinking_text and thinking_text.strip():
        entry.extend([
            '--- THINKING ---',
            thinking_text.strip(),
        ])
    if response_text:
        entry.extend([
            '--- RAW RESPONSE ---',
            response_text.strip(),
        ])
    entry.extend([
        '--- STATUS ---',
        f'ERROR: {error}' if error else 'SUCCESS: Validated successfully',
        sep,
        ''
    ])
    block = '\n'.join(entry) + '\n'
    _append_log(block)

    if response_text:
        try:
            with open(LAST_RESPONSE_FILE, 'w', encoding='utf-8') as f:
                f.write(response_text)
        except Exception:
            pass


def _append_log(block):
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 5 * 1024 * 1024:
            old = LOG_FILE.with_suffix('.log.old')
            if old.exists():
                old.unlink()
            LOG_FILE.rename(old)
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(block)
    except Exception as e:
        sys.stderr.write(f"VibeShaper: failed to write log: {e}\n")


def log_tool_call(provider, model, name, arguments, result, thinking_text=''):
    """Append an immediate record of a tool call to vibeshaper.log so progress is visible mid-turn."""
    now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    clean_res = {k: f'[{len(v)} images]' if k == 'images' and isinstance(v, list) else v
                 for k, v in result.items()} if isinstance(result, dict) else result
    res_str = json.dumps(clean_res, default=str)
    if len(res_str) > 1500:
        res_str = res_str[:1500] + '... (truncated)'
    lines = [f'[{now}] TOOL CALL ({provider}/{model}): {name}({json.dumps(arguments, default=str)})']
    if thinking_text and thinking_text.strip():
        lines.append(f'  thought: {thinking_text.strip()[-400:]}')
    lines.append(f'  -> {res_str}\n')
    _append_log('\n'.join(lines))


def generate(provider_id, values, model, messages, think=False, tries=3, on_chunk=None, stop_event=None,
             on_open=None, log=print, tools=None, run_tool=None, max_tool_calls=MAX_TOOL_CALLS):
    """Ask until the reply parses and validates; errors are fed back to the model. Mutates `messages`.

    `values` are the provider's own settings; the reply is constrained to the DSL schema where the
    provider supports that. With `tools` (specs: name, description, parameters) and `run_tool(name, args)`,
    the model may call tools first; their results go back to it and don't count as attempts."""
    prov = get_provider(provider_id)
    tool_defs = [providers.ToolDef(t['name'], t['description'], t['parameters']) for t in tools] \
        if tools and run_tool else None
    used = 0
    stop_tools = False
    seen_calls = {
        (tc.get('name'), json.dumps(tc.get('arguments') or {}, sort_keys=True))
        for m in messages if m.get('role') == 'assistant'
        for tc in (m.get('tool_calls') or ())
    }
    tool_trace = []
    request = next((m.get('content', '') for m in reversed(messages) if m.get('role') == 'user'), '')
    err = None
    attempt = 0

    def stopped():
        return stop_event is not None and stop_event.is_set()

    while attempt < tries:
        if stopped():
            raise InterruptedError('Generation cancelled by user')
        thoughts = []

        def intercept_chunk(kind, chunk):
            if kind == 'thought':
                thoughts.append(chunk)
            if on_chunk:
                on_chunk(kind, chunk)

        offer = tool_defs if tool_defs and used < max_tool_calls and not stop_tools else None
        options = providers.GenerateOptions(think=bool(think), response_schema=dsl.JSON_SCHEMA, tools=offer)
        try:
            reply = prov.generate(model, messages, dict(values or {}), options, on_chunk=intercept_chunk,
                                  stop_event=stop_event, on_open=on_open, log=log)
        except InterruptedError:
            raise
        except Exception as e:
            if stopped():
                raise InterruptedError('Generation cancelled by user')
            log_transcript(provider_id, model, request, '', ''.join(thoughts), error=f"Network/API Error: {e}",
                           attempt=attempt + 1, tool_trace=tool_trace)
            raise

        if stopped():
            raise InterruptedError('Generation cancelled by user')

        text, calls = (reply.text or '', list(reply.tool_calls)) if isinstance(reply, providers.Reply) else (reply, [])
        if calls and offer:
            th_round = ''.join(thoughts)
            messages.append({'role': 'assistant', 'content': text, 'tool_calls': [c.to_message() for c in calls]})
            for idx, c in enumerate(calls):
                if stopped():
                    raise InterruptedError('Generation cancelled by user')
                used += 1
                call_key = (c.name, json.dumps(c.arguments or {}, sort_keys=True))
                if used > max_tool_calls:
                    result = {'error': 'No more tool calls for this request. Reply with the JSON design now.'}
                elif c.arguments and call_key in seen_calls:
                    stop_tools = True
                    result = {'error': 'Already called this tool with these exact arguments; use the earlier result and output the complete JSON design now.'}
                else:
                    seen_calls.add(call_key)
                    result = run_tool(c.name, c.arguments)
                imgs = result.get('images') if isinstance(result, dict) and isinstance(result.get('images'), list) else None
                body = {k: v for k, v in result.items() if k != 'images'} if imgs else result
                res_json = json.dumps(body, default=str)
                tool_trace.append(f'{c.name}({json.dumps(c.arguments, default=str)}) -> {res_json[:300]}')
                log_tool_call(provider_id, model, c.name, c.arguments, result,
                              thinking_text=th_round if idx == 0 else '')
                msg = {'role': 'tool', 'tool_call_id': c.id, 'name': c.name, 'content': res_json}
                if imgs:
                    msg['images'] = imgs
                messages.append(msg)
            log(f'VibeShaper: model called {", ".join(c.name for c in calls)} ({used} tool calls so far)')
            continue

        attempt += 1
        messages.append({'role': 'assistant', 'content': text})
        th_str = ''.join(thoughts)
        try:
            d = json.loads(clean_json(text))
            dsl.validate(d)
            log_transcript(provider_id, model, request, text, th_str, error=None, attempt=attempt,
                           tool_trace=tool_trace)
            return d
        except ValueError as e:  # JSONDecodeError is a ValueError
            err = str(e)
            log(f'VibeShaper: invalid DSL ({err}):\n{text}')
            log_transcript(provider_id, model, request, text, th_str, error=err, attempt=attempt,
                           tool_trace=tool_trace)
            messages.append({'role': 'user', 'content': fix_request(err)})
    raise ValueError(f'model gave invalid DSL {tries} times; last error: {err}')


def fix_request(err):
    return (
        f'Your JSON failed validation: {err}\n'
        'Remember: each 3D operation (extrude, fillet, shell, etc.) must be its OWN SEPARATE step in the timeline.\n'
        'Fillet takes ONLY "radius" and "edges". Shell takes ONLY "thickness" and "remove_faces".\n'
        'Output the complete corrected JSON.'
    )


def new_conversation(prompt):
    return [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': prompt}]


def _main(argv):
    """python llm.py --provider ID --model NAME [--set key=value ...] [--think] prompt words"""
    import argparse
    ap = argparse.ArgumentParser(description='Generate a VibeShaper design from the command line.')
    ap.add_argument('--provider', required=True, choices=[p.id for p in providers.get_all_providers()])
    ap.add_argument('--model', required=True)
    ap.add_argument('--set', action='append', default=[], metavar='KEY=VALUE', help="a provider setting")
    ap.add_argument('--think', action='store_true')
    ap.add_argument('prompt', nargs='*')
    a = ap.parse_args(argv)
    prov = get_provider(a.provider)
    raw = dict(kv.split('=', 1) for kv in a.set if '=' in kv)
    values = providers.clean_values(prov.get_settings_schema(), raw)
    prompt = ' '.join(a.prompt) or 'a 40 mm cube with a 10 mm hole through the middle'
    print(json.dumps(generate(a.provider, values, a.model, new_conversation(prompt), think=a.think), indent=1))


if __name__ == '__main__':
    _main(sys.argv[1:])
