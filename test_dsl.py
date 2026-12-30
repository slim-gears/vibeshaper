"""Run outside Fusion: python test_dsl.py"""
import json
import os
import pathlib
import tempfile

# Settings and logs go to a throwaway folder, never the user's real ones
os.environ['VIBESHAPER_HOME'] = tempfile.mkdtemp(prefix='vibeshaper-test-')

from dsl import sync_spec, validate
import features as _spec_feats
import shapes as _spec_shapes

here = pathlib.Path(__file__).parent
_spec_md = sync_spec(here / 'DSL_SPEC.md')
assert 'see `shapes/`' not in _spec_md
for _e in _spec_feats.entities.get_all_entities():
    assert f'(`{_e.type}`)' in _spec_md and all(f'`{k}`' in _spec_md for k in _e.schema), _e.type
for _f in _spec_feats.get_all_features():
    assert f'### 5.' in _spec_md and f'`{_f.op}` ({_f.name})' in _spec_md, _f.op
for _s in _spec_shapes.get_all_shapes():
    assert f'#### `{_s.op}` — {_s.name}' in _spec_md and _s.prompt.strip() in _spec_md, _s.op

validate(json.loads((here / 'sample.json').read_text()))
for ex_file in (here / 'examples').glob('*.json'):
    validate(json.loads(ex_file.read_text()))

advanced_sample = {
    "parameters": {
        "width": "60 mm",
        "length": "80 mm",
        "height": "40 mm",
        "wall": "3 mm",
        "corner_r": "5 mm",
        "bolt_dia": "6 mm",
        "bolt_qty": "4"
    },
    "timeline": [
        {"op": "sketch", "id": "base", "plane": "xy",
         "entities": [{"type": "center_rectangle", "center": [0, 0], "width": "width", "height": "length"}]},
        {"op": "extrude", "id": "body", "sketch": "base", "distance": "height", "mode": "new_body"},
        {"op": "fillet", "edges": "vertical", "radius": "corner_r"},
        {"op": "shell", "remove_faces": "top", "thickness": "wall"},
        {"op": "sketch", "id": "hole", "plane": "xy",
         "entities": [{"type": "circle", "center": [15, 0], "diameter": "bolt_dia"}]},
        {"op": "extrude", "id": "hole_cut", "sketch": "hole", "distance": "wall", "mode": "cut"},
        {"op": "circular_pattern", "feature": "hole_cut", "axis": "z", "quantity": "bolt_qty"},
        {"op": "linear_pattern", "feature": "hole_cut", "direction": "x", "distance": "10 mm", "quantity": 2},
        {"op": "thread", "feature": "hole_cut", "target": "internal", "modeled": True}
    ]
}
validate(advanced_sample)

revolve_sample = {
    "parameters": {"radius": "20 mm", "height": "50 mm"},
    "timeline": [
        {"op": "sketch", "id": "rev_prof", "plane": "xz",
         "entities": [{"type": "polygon", "points": [[0, 0], [20, 0], [15, 50], [0, 50]]}]},
        {"op": "revolve", "sketch": "rev_prof", "axis": "z", "angle": "360 deg", "mode": "new_body"},
        {"op": "chamfer", "edges": "circular", "distance": "2 mm"}
    ]
}
validate(revolve_sample)

bolt_sample = {
    "parameters": {"head_dia": "16 mm", "head_h": "8 mm", "shank_dia": "10 mm", "shank_len": "40 mm"},
    "timeline": [
        {"op": "sketch", "id": "head_sk", "plane": "xy",
         "entities": [{"type": "circle", "center": [0, 0], "diameter": "head_dia"}]},
        {"op": "extrude", "id": "head", "sketch": "head_sk", "distance": "head_h", "mode": "new_body"},
        {"op": "sketch", "id": "shank_sk", "plane": "xy", "offset": "head_h",
         "entities": [{"type": "circle", "center": [0, 0], "diameter": "shank_dia"}]},
        {"op": "extrude", "id": "shank", "sketch": "shank_sk", "distance": "shank_len", "mode": "join"},
        {"op": "thread", "feature": "shank", "target": "external", "modeled": True, "designation": "M10x1.5"}
    ]
}
validate(bolt_sample)

sweep_mirror_combine_sample = {
    "parameters": {"pipe_dia": "10 mm", "sweep_h": "50 mm"},
    "timeline": [
        {"op": "sketch", "id": "prof", "plane": "xy",
         "entities": [{"type": "circle", "center": [0, 0], "diameter": "pipe_dia"}]},
        {"op": "sketch", "id": "path_sk", "plane": "xz",
         "entities": [{"type": "polyline", "points": [[0, 0], [0, 30], [20, "sweep_h"]]}]},
        {"op": "sweep", "id": "pipe_body", "sketch": "prof", "path": "path_sk", "mode": "new_body"},
        {"op": "mirror", "id": "mirrored_pipe", "feature": "pipe_body", "plane": "xz"},
        {"op": "sketch", "id": "cutter_sk", "plane": "xy",
         "entities": [{"type": "center_rectangle", "center": [0, 0], "width": "5 mm", "height": "5 mm"}]},
        {"op": "extrude", "id": "cutter_tool", "sketch": "cutter_sk", "distance": "20 mm", "mode": "new_body"},
        {"op": "combine", "target": "pipe_body", "tools": ["cutter_tool"], "mode": "cut"}
    ]
}
validate(sweep_mirror_combine_sample)

bad = [
    ({}, 'timeline'),
    ({'timeline': [{'op': 'extrude', 'sketch': 'nope', 'distance': 1}]}, 'unknown sketch'),
    ({'timeline': [{'op': 'revolve', 'sketch': 'nope'}]}, 'unknown sketch'),
    ({'timeline': [{'op': 'fillet'}]}, 'missing radius'),
    ({'timeline': [{'op': 'chamfer'}]}, 'missing distance'),
    ({'timeline': [{'op': 'shell'}]}, 'missing thickness'),
    ({'timeline': [{'op': 'circular_pattern'}]}, 'missing quantity'),
    ({'timeline': [{'op': 'linear_pattern'}]}, 'missing distance'),
    ({'timeline': [{'op': 'fillet', 'edges': 'sideways', 'radius': '2 mm'}]}, 'edge selector'),
    ({'timeline': [{'op': 'circular_pattern', 'axis': 'w', 'quantity': 4}]}, 'axis'),
    ({'timeline': [{'op': 'thread', 'target': 'diagonal'}]}, 'target must be one of'),
    ({'timeline': [{'op': 'thread', 'feature': 'missing_feat'}]}, 'feature'),
    ({'timeline': [{'op': 'sweep', 'sketch': 'nope', 'path': 'nope'}]}, 'unknown profile sketch'),
    ({'timeline': [{'op': 'combine'}]}, 'missing tools'),
    ({'timeline': [{'op': 'mirror', 'feature': 'missing_feat'}]}, 'feature'),
    ({'timeline': [{'op': 'coil'}]}, 'missing diameter'),
    ({'timeline': [{'op': 'coil', 'diameter': '20 mm'}]}, 'missing section_size'),
    ({'timeline': [{'op': 'coil', 'diameter': '20 mm', 'section_size': '2 mm', 'axis': 'w'}]}, 'axis must be one of'),
    ({'parameters': {'a': 'b + 1 mm', 'b': 'a + 1 mm'}, 'timeline': []}, 'circular dependency'),
    ({'parameters': {'x': 'x + 1 mm'}, 'timeline': []}, 'depends on itself'),
]
for d, msg in bad:
    try:
        validate(d)
    except ValueError as e:
        assert msg in str(e), (msg, str(e))
    else:
        raise AssertionError(f'expected failure: {msg}')

# Test chamfer fallback from parameters
chamfer_fallback_sample = {
    'parameters': {'chamfer_dist': '2 mm'},
    'timeline': [{'op': 'chamfer', 'edges': 'circular'}]
}
validate(chamfer_fallback_sample)
assert chamfer_fallback_sample['timeline'][0]['distance'] == 'chamfer_dist'

# Test coil validation and fallback
spring_sample = {
    "parameters": {
        "spring_dia": "20 mm",
        "wire_dia": "2 mm",
        "spring_pitch": "6 mm",
        "turns": "8"
    },
    "timeline": [
        {
            "op": "coil",
            "id": "spring",
            "diameter": "spring_dia",
            "section_size": "wire_dia",
            "pitch": "spring_pitch",
            "revolutions": "turns",
            "axis": "z",
            "mode": "new_body"
        }
    ]
}
validate(spring_sample)

coil_fallback_sample = {
    "parameters": {
        "coil_dia": "25 mm",
        "wire_thickness": "3 mm"
    },
    "timeline": [
        {"op": "coil"}
    ]
}
validate(coil_fallback_sample)
assert coil_fallback_sample['timeline'][0]['diameter'] == 'coil_dia'
assert coil_fallback_sample['timeline'][0]['section_size'] == 'wire_thickness'

# Test _eval_count for turns/revolutions evaluation
from dsl import _eval_count
assert _eval_count(8) == 8.0
assert _eval_count("8") == 8.0
assert _eval_count("8.5") == 8.5
assert _eval_count("coil_turns", params={"coil_turns": "12"}) == 12.0
assert _eval_count("turns", params={"turns": 7}) == 7.0
assert _eval_count("unknown_param", default=5.0) == 5.0

class MockUnitsManager:
    def evaluateExpression(self, expr, unit):
        if expr == "turns * 2":
            return 16.0
        raise ValueError()

mock_um = MockUnitsManager()
assert _eval_count("turns * 2", um=mock_um) == 16.0

import dsl as dsl_mod
# ----- Provider plugins and the provider-neutral core -----
import io
import os
import re as _re
import threading
import unittest.mock
import urllib.error
import llm
import providers
from providers.base import SettingDef, ModelInfo, GenerateOptions, clean_values

# Discovery: every plugin module is found the same way, ordered by its own `order`, then name
all_provs = providers.get_all_providers()
assert all_provs and all(p.id and p.name for p in all_provs)
assert [(p.order, p.name) for p in all_provs] == sorted((p.order, p.name) for p in all_provs)

# The core knows no provider: no provider id or provider-specific setting key appears in core files
_HERE = pathlib.Path(__file__).parent
_core_py = ('VibeShaper.py', 'llm.py', 'chat.py', 'dsl.py', 'providers/__init__.py', 'providers/base.py',
            'tools/__init__.py', 'tools/base.py', 'services/__init__.py', 'services/base.py',
            'features/__init__.py', 'features/base.py',
            'features/entities/__init__.py', 'features/entities/base.py',
            'palette/app.js', 'palette/index.html', 'palette/bom.html')
_core_src = {f: (_HERE / f).read_text(encoding='utf-8') for f in _core_py}
for core_file, src in _core_src.items():
    for p in all_provs:
        for word in {p.id, p.name, p.short_name}:
            assert not _re.search(rf'\b{_re.escape(word)}\b', src, _re.I), f'{core_file} mentions provider {word!r}'
    for key in ('api_key', 'values.think', "values['think']", 'GEMINI', 'OLLAMA'):
        assert key not in src, f'{core_file} knows the provider setting {key!r}'

# The version isn't written by hand: the build works it out from git tags and writes it into the manifest
assert json.loads((_HERE / 'VibeShaper.manifest').read_text(encoding='utf-8'))['version'] == '0.0.0-dev'

# Settings values are cleaned against the provider's own field list
_schema = [SettingDef('url', 'URL', 'string', 'http://x', required=True, refreshes_models=True),
           SettingDef('key', 'Key', 'secret', ''),
           SettingDef('fast', 'Fast', 'boolean', False),
           SettingDef('temp', 'Temperature', 'number', 0.2, minimum=0, maximum=1),
           SettingDef('size', 'Size', 'select', 'm', options=(('s', 'Small'), ('m', 'Medium')))]
assert clean_values(_schema, {}) == {'url': 'http://x', 'key': '', 'fast': False, 'temp': 0.2, 'size': 'm'}
assert clean_values(_schema, {'url': ' http://h ', 'fast': 1, 'temp': '7', 'size': 'xl', 'junk': 1}) == \
    {'url': 'http://h', 'key': '', 'fast': True, 'temp': 1, 'size': 'm'}
assert clean_values(_schema, {'temp': 'warm', 'size': 's'})['temp'] == 0.2
assert clean_values(_schema, {'size': 's'})['size'] == 's'
_view = SettingDef('size', 'Size', 'select', 'm', options=(('s', 'Small'),)).to_view()
assert _view['options'] == [{'value': 's', 'label': 'Small'}] and 'default' not in _view


class _ReqProvider(providers.BaseProvider):
    id, name = 'req_test', 'Req Test'

    def get_settings_schema(self):
        return _schema


assert _ReqProvider().is_configured(clean_values(_schema, {}))
assert not _ReqProvider().is_configured(clean_values(_schema, {'url': '  '}))
assert _ReqProvider().short_name == 'Req Test'  # defaults to the name
assert ModelInfo('m1').to_view() == {'id': 'm1', 'label': 'm1', 'images': False, 'thinking': False, 'tools': False}

assert llm.clean_json('{"a": 1}') == '{"a": 1}'
assert llm.clean_json('```json\n{"a": 1}\n```') == '{"a": 1}'
assert llm.clean_json('```\n{"a": 1}\n```') == '{"a": 1}'

# llm.generate hands the provider its values, the model and the options; the DSL schema comes from the core
_seen = {}
_DISC = {'parameters': {}, 'timeline': [{'op': 'sketch', 'id': 's', 'plane': 'xy',
                                          'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 10}]}]}


class _LlmFake(providers.BaseProvider):
    id, name = 'llm_fake', 'LLM Fake'

    def generate(self, model, messages, values, options=None, on_chunk=None, stop_event=None, on_open=None, log=print):
        _seen.update(model=model, values=dict(values), options=options)
        return json.dumps(_DISC)


providers.register_provider(_LlmFake())
assert llm.generate('llm_fake', {'k': 1}, 'm', llm.new_conversation('x'), think=True, log=lambda *_: None) == _DISC
assert _seen['values'] == {'k': 1} and _seen['model'] == 'm'
assert _seen['options'].think is True and _seen['options'].response_schema is dsl_mod.JSON_SCHEMA
try:
    llm.generate('no_such_provider', {}, 'm', llm.new_conversation('x'))
    raise AssertionError('expected unknown provider error')
except ValueError as e:
    assert 'no_such_provider' in str(e)


# --- helpers for plugin tests: fake HTTP
class _Resp:
    def __init__(self, lines=None, body=None):
        self.lines, self.body = lines or [], body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def __iter__(self):
        return iter(self.lines)

    def read(self):
        return json.dumps(self.body).encode('utf-8')

    def close(self):
        pass


def _http_error(url, code, body):
    return urllib.error.HTTPError(url, code, 'err', {}, io.BytesIO(json.dumps(body).encode('utf-8')))


# --- Ollama plugin
ollama = providers.get_provider('ollama')
_tags = {'models': [{'name': 'qwen3:8b'}, {'name': 'coder:7b'}, {'name': 'embed:1'}]}
_caps = {'qwen3:8b': ['completion', 'thinking', 'vision'], 'coder:7b': ['completion', 'tools'], 'embed:1': ['embedding']}


def _ollama_http(req, timeout=None):
    if req.full_url.endswith('/api/tags'):
        return _Resp(body=_tags)
    if req.full_url.endswith('/api/show'):
        return _Resp(body={'capabilities': _caps[json.loads(req.data)['model']]})
    raise AssertionError(req.full_url)


with unittest.mock.patch('urllib.request.urlopen', side_effect=_ollama_http):
    models = ollama.list_models({'url': 'http://mock'})
assert [m.to_view() for m in models] == [
    {'id': 'coder:7b', 'label': 'coder:7b', 'images': False, 'thinking': False, 'tools': True},
    {'id': 'qwen3:8b', 'label': 'qwen3:8b', 'images': True, 'thinking': True, 'tools': False}], models
with unittest.mock.patch('urllib.request.urlopen', side_effect=urllib.error.URLError('refused')):
    try:
        ollama.list_models({'url': 'http://mock'})
        raise AssertionError('expected a connection error')
    except RuntimeError as e:
        assert 'refused' in str(e)

_stream = [json.dumps(x).encode('utf-8') for x in [
    {'message': {'thinking': 'Thinking 1...'}}, {'message': {'content': '{"parameters": {}, "timeline": []}'}}, {'done': True}]]
_sent = []


def _ollama_chat(req, timeout=None):
    _sent.append(json.loads(req.data))
    return _Resp(lines=_stream)


thoughts = []
with unittest.mock.patch('urllib.request.urlopen', side_effect=_ollama_chat):
    res = ollama.generate('qwen3:8b', [{'role': 'user', 'content': 'hi'}], {'url': 'http://mock'},
                          GenerateOptions(think=True, response_schema={'type': 'object'}),
                          on_chunk=lambda k, c: thoughts.append(c) if k == 'thought' else None, log=lambda *_: None)
assert res == '{"parameters": {}, "timeline": []}' and thoughts == ['Thinking 1...']
assert _sent[-1]['think'] is True and _sent[-1]['format'] == 'json'
with unittest.mock.patch('urllib.request.urlopen', side_effect=_ollama_chat):
    ollama.generate('m', [], {'url': 'http://mock'}, None, log=lambda *_: None)
assert _sent[-1]['think'] is False and 'format' not in _sent[-1]

stop_ev = threading.Event()
stop_ev.set()
try:
    with unittest.mock.patch('urllib.request.urlopen', side_effect=_ollama_chat):
        ollama.generate('m', [], {'url': 'http://mock'}, GenerateOptions(), stop_event=stop_ev, log=lambda *_: None)
    raise AssertionError('expected InterruptedError')
except InterruptedError:
    pass

# --- Gemini plugin
gemini = providers.get_provider('gemini')
_env_keys = {k: os.environ.pop(k) for k in ('GEMINI_API_KEY', 'GOOGLE_API_KEY') if k in os.environ}
assert not gemini.is_configured({'api_key': ''})
os.environ['GEMINI_API_KEY'] = 'from-env'
assert gemini.is_configured({'api_key': ''})
del os.environ['GEMINI_API_KEY']
try:
    gemini.list_models({'api_key': ''})
    raise AssertionError('expected a missing key error')
except ValueError:
    pass

_gm = {'models': [
    {'name': 'models/gemini-x', 'displayName': 'Gemini X', 'supportedGenerationMethods': ['generateContent'], 'thinking': True},
    {'name': 'models/text-embedding-4', 'supportedGenerationMethods': ['embedContent']},
    {'name': 'models/gemini-old', 'displayName': 'Gemini Old', 'supportedGenerationMethods': ['generateContent']}]}
with unittest.mock.patch('urllib.request.urlopen', return_value=_Resp(body=_gm)):
    gm = [m.to_view() for m in gemini.list_models({'api_key': 'k'})]
assert gm == [{'id': 'gemini-old', 'label': 'Gemini Old', 'images': True, 'thinking': False, 'tools': True},
              {'id': 'gemini-x', 'label': 'Gemini X', 'images': True, 'thinking': True, 'tools': True}], gm
with unittest.mock.patch('urllib.request.urlopen',
                         side_effect=_http_error('u', 400, {'error': {'message': 'API key not valid'}})):
    try:
        gemini.list_models({'api_key': 'bad'})
        raise AssertionError('expected an API error')
    except RuntimeError as e:
        assert 'API key not valid' in str(e)

_gsent = []
_sse = [b'data: ' + json.dumps({'candidates': [{'content': {'parts': [
    {'thought': True, 'text': 'hmm'}, {'text': '{"parameters": {}, "timeline": []}'}]}}]}).encode('utf-8')]


def _gemini_chat(req, timeout=None):
    _gsent.append(json.loads(req.data))
    return _Resp(lines=_sse)


thoughts = []
with unittest.mock.patch('urllib.request.urlopen', side_effect=_gemini_chat):
    res = gemini.generate('gemini-x', [{'role': 'system', 'content': 'sys'}, {'role': 'user', 'content': 'hi'}],
                          {'api_key': 'k'}, GenerateOptions(think=True),
                          on_chunk=lambda k, c: thoughts.append(c) if k == 'thought' else None, log=lambda *_: None)
assert res == '{"parameters": {}, "timeline": []}' and thoughts == ['hmm']
assert _gsent[-1]['generationConfig']['thinkingConfig'] == {'includeThoughts': True}
assert _gsent[-1]['systemInstruction'] == {'parts': [{'text': 'sys'}]}
with unittest.mock.patch('urllib.request.urlopen', side_effect=_gemini_chat):
    gemini.generate('gemini-x', [], {'api_key': 'k'}, GenerateOptions(think=False), log=lambda *_: None)
assert _gsent[-1]['generationConfig']['thinkingConfig'] == {'thinkingBudget': 0}
os.environ.update(_env_keys)

# --- OpenAI plugin (with optional base_url and multiple instances)
openai_prov = providers.get_provider('openai')
assert openai_prov.multiple is True
assert providers.get_provider('openai:2') is openai_prov
assert openai_prov.instance_names({'name': '', 'base_url': 'https://api.openai.com/v1'}, 0) == ('OpenAI', 'OpenAI')
assert openai_prov.instance_names({'name': '', 'base_url': 'https://api.openai.com/v1'}, 1) == ('OpenAI 2', 'OpenAI 2')
assert openai_prov.instance_names({'name': '', 'base_url': 'https://openrouter.ai/api/v1'}, 1) == ('openrouter.ai', 'openrouter.ai')
assert openai_prov.instance_names({'name': 'OpenRouter', 'base_url': 'https://openrouter.ai/api/v1'}, 1) == ('OpenRouter', 'OpenRouter')
_oai_env = {k: os.environ.pop(k) for k in ('OPENAI_API_KEY',) if k in os.environ}
assert not openai_prov.is_configured({'api_key': '', 'base_url': 'https://api.openai.com/v1'})
assert openai_prov.is_configured({'api_key': '', 'base_url': 'http://localhost:1234/v1'})  # local server needs no key
assert openai_prov.is_configured({'api_key': 'sk-test'})

_oai_models = {'data': [{'id': 'gpt-4o'}, {'id': 'o3-mini'}, {'id': 'text-embedding-3-small'}, {'id': 'dall-e-3'}]}
with unittest.mock.patch('urllib.request.urlopen', return_value=_Resp(body=_oai_models)):
    om = [m.to_view() for m in openai_prov.list_models({'api_key': 'sk-1', 'base_url': 'https://custom.example/v1'})]
assert om == [
    {'id': 'gpt-4o', 'label': 'gpt-4o', 'images': True, 'thinking': False, 'tools': True},
    {'id': 'o3-mini', 'label': 'o3-mini', 'images': False, 'thinking': True, 'tools': True},
], om

_osent = []
_oai_sse = [
    b'data: ' + json.dumps({'choices': [{'delta': {'reasoning_content': 'step 1'}}]}).encode('utf-8'),
    b'data: ' + json.dumps({'choices': [{'delta': {'content': '{"parameters": {}, "timeline": []}'}}]}).encode('utf-8'),
    b'data: [DONE]',
]
thoughts = []
with unittest.mock.patch('urllib.request.urlopen', side_effect=lambda req, timeout=None: (_osent.append((req.full_url, json.loads(req.data))), _Resp(lines=_oai_sse))[1]):
    res = openai_prov.generate('o3-mini', [{'role': 'system', 'content': 'sys'}, {'role': 'user', 'content': 'hi'}],
                               {'api_key': 'sk-1', 'base_url': 'https://custom.example/v1'},
                               GenerateOptions(think=True),
                               on_chunk=lambda k, c: thoughts.append(c) if k == 'thought' else None, log=lambda *_: None)
assert res == '{"parameters": {}, "timeline": []}' and thoughts == ['step 1']
assert _osent[-1][0] == 'https://custom.example/v1/chat/completions'
assert _osent[-1][1]['reasoning_effort'] == 'medium' and _osent[-1][1]['response_format'] == {'type': 'json_object'}

# Streamed tool call delta chunks + multimodal tool image forwarding in OpenAI format
_oai_tc_sse = [
    b'data: ' + json.dumps({'choices': [{'delta': {'tool_calls': [{'index': 0, 'id': 'call_9', 'function': {'name': 'get_', 'arguments': '{"id":'}}]}}]}).encode('utf-8'),
    b'data: ' + json.dumps({'choices': [{'delta': {'tool_calls': [{'index': 0, 'function': {'name': 'body', 'arguments': '"b1"}'}}]}}]}).encode('utf-8'),
    b'data: [DONE]',
]
with unittest.mock.patch('urllib.request.urlopen', side_effect=lambda req, timeout=None: (_osent.append(json.loads(req.data)), _Resp(lines=_oai_tc_sse))[1]):
    r_oai = openai_prov.generate('gpt-4o', [
        {'role': 'user', 'content': 'check'},
        {'role': 'assistant', 'content': '', 'tool_calls': [{'id': 'call_1', 'name': 'capture_viewport', 'arguments': {}}]},
        {'role': 'tool', 'tool_call_id': 'call_1', 'name': 'capture_viewport', 'content': '{"count": 1}',
         'images': [{'mime_type': 'image/png', 'data': 'QUJD'}]},
    ], {'api_key': 'sk-1'}, GenerateOptions(tools=[providers.ToolDef('get_body', 'desc', {'type': 'object', 'properties': {'id': {'type': 'string'}}})]), log=lambda *_: None)
assert isinstance(r_oai, providers.Reply) and r_oai.tool_calls[0].name == 'get_body' and r_oai.tool_calls[0].arguments == {'id': 'b1'}
assert _osent[-1]['messages'][-1]['role'] == 'user' and _osent[-1]['messages'][-1]['content'][1]['image_url']['url'].startswith('data:image/png;base64,QUJD')
os.environ.update(_oai_env)

# Hosted presets: opening the model menu must not use an ambient key without opt-in.
assert all_provs[0] is ollama
for _pid, _env, _base, _model in (
        ('cheaperinference', 'CHEAPER_INFERENCE_API_KEY', 'https://api.cheaperinference.com/v1', 'deepseek-v4.1-flash'),
        ('freeai', 'FREEAI_API_KEY', 'https://www.freeai.com/api/v1', 'auto/coding:free')):
    _preset = providers.get_provider(_pid)
    assert _preset and not _preset.multiple
    assert _preset.instance_names({}) == (_preset.name, _preset.short_name)
    _fields = _preset.get_settings_schema()
    assert [(f.key, f.type) for f in _fields] == [('api_key', 'secret'), ('key_fallback', 'select')]
    _values = clean_values(_fields, {'base_url': 'https://other.example/v1'})
    assert _values == {'api_key': '', 'key_fallback': 'none'}
    with unittest.mock.patch.dict(os.environ, {'OPENAI_API_KEY': 'other', 'FREEAI_API_KEY': 'freeai',
                                               'CHEAPER_INFERENCE_API_KEY': 'cheaperinference'}):
        assert not _preset.is_configured(_values)
        assert not _preset.is_configured(clean_values(_fields, {'key_fallback': 'false'}))
        _values = clean_values(_fields, {'key_fallback': 'env'})
        with unittest.mock.patch.dict(os.environ, {_env: '   '}), unittest.mock.patch('urllib.request.urlopen') as _http:
            assert not _preset.is_configured(_values)
            for _run in (lambda: _preset.list_models(_values), lambda: _preset.generate(_model, [], _values)):
                try:
                    _run()
                    raise AssertionError('expected missing provider key')
                except ValueError as e:
                    assert _preset.name in str(e)
            _http.assert_not_called()

        _values['base_url'] = 'https://other.example/v1'
        _catalog = {'data': [{'id': 'unrelated'}, {'id': _model}]}
        with unittest.mock.patch('urllib.request.urlopen', return_value=_Resp(body=_catalog)) as _http:
            assert _preset.list_models(_values) == [ModelInfo(_model, tools=True)]
            _req = _http.call_args.args[0]
            assert _req.full_url == _base + '/models'
            assert _req.unredirected_hdrs['Authorization'] == 'Bearer ' + _pid
        with unittest.mock.patch('urllib.request.urlopen', return_value=_Resp(body={'data': []})):
            try:
                _preset.list_models(_values)
                raise AssertionError('expected unavailable model')
            except RuntimeError as e:
                assert _model in str(e)

        _values['api_key'] = '  saved  '
        with unittest.mock.patch('urllib.request.urlopen', return_value=_Resp(lines=_oai_tc_sse)) as _http:
            _msgs = [{'role': 'user', 'content': 'check'}]
            _opts = GenerateOptions(tools=[providers.ToolDef('get_body', 'inspect')])
            _reply = _preset.generate(_model, _msgs, _values, _opts, log=lambda *_: None)
            assert _reply.tool_calls[0].arguments == {'id': 'b1'}
            _req = _http.call_args.args[0]
            assert _req.full_url == _base + '/chat/completions'
            assert _req.unredirected_hdrs['Authorization'] == 'Bearer saved'
            _body = json.loads(_req.data)
            assert _body['model'] == _model and _body['messages'] == _msgs and _body['stream'] is True
            assert _body['tools'][0]['function']['name'] == 'get_body'
        _delta = {'choices': [{'delta': {'content': json.dumps(_DISC)}}]}
        _answer = _Resp(lines=[b'data: ' + json.dumps(_delta).encode(), b'data: [DONE]'])
        with unittest.mock.patch('urllib.request.urlopen', return_value=_answer) as _http:
            assert llm.generate(_pid, _values, _model, llm.new_conversation('A disc'), log=lambda *_: None) == _DISC
            assert json.loads(_http.call_args.args[0].data)['response_format'] == {'type': 'json_object'}
        with unittest.mock.patch('urllib.request.urlopen') as _http:
            for _mid, _messages in [('unknown', []), (_model, [{'role': 'user', 'images': [{'data': 'abc'}]}])]:
                try:
                    _preset.generate(_mid, _messages, _values)
                    raise AssertionError('expected unsupported input')
                except ValueError as e:
                    assert _preset.name in str(e)
            _http.assert_not_called()

# --- Anthropic plugin
anthropic_prov = providers.get_provider('anthropic')
_ant_env = {k: os.environ.pop(k) for k in ('ANTHROPIC_API_KEY',) if k in os.environ}
assert not anthropic_prov.is_configured({'api_key': ''})
assert anthropic_prov.is_configured({'api_key': 'sk-ant-1'})

_ant_models = {'data': [{'id': 'claude-sonnet-4-5', 'display_name': 'Claude Sonnet 4.5'}, {'id': 'claude-3-5-haiku-latest', 'display_name': 'Claude 3.5 Haiku'}]}
with unittest.mock.patch('urllib.request.urlopen', return_value=_Resp(body=_ant_models)):
    am = [m.to_view() for m in anthropic_prov.list_models({'api_key': 'sk-ant-1'})]
assert am == [
    {'id': 'claude-3-5-haiku-latest', 'label': 'Claude 3.5 Haiku', 'images': True, 'thinking': False, 'tools': True},
    {'id': 'claude-sonnet-4-5', 'label': 'Claude Sonnet 4.5', 'images': True, 'thinking': True, 'tools': True},
], am

_asent = []
_ant_sse = [
    b'data: ' + json.dumps({'type': 'content_block_start', 'index': 0, 'content_block': {'type': 'thinking'}}).encode('utf-8'),
    b'data: ' + json.dumps({'type': 'content_block_delta', 'index': 0, 'delta': {'type': 'thinking_delta', 'thinking': 'deep thought'}}).encode('utf-8'),
    b'data: ' + json.dumps({'type': 'content_block_delta', 'index': 0, 'delta': {'type': 'signature_delta', 'signature': 'sig123'}}).encode('utf-8'),
    b'data: ' + json.dumps({'type': 'content_block_start', 'index': 1, 'content_block': {'type': 'tool_use', 'id': 'toolu_1', 'name': 'get_body'}}).encode('utf-8'),
    b'data: ' + json.dumps({'type': 'content_block_delta', 'index': 1, 'delta': {'type': 'input_json_delta', 'partial_json': '{"id": "b1"}'}}).encode('utf-8'),
]
thoughts = []
with unittest.mock.patch('urllib.request.urlopen', side_effect=lambda req, timeout=None: (_asent.append(json.loads(req.data)), _Resp(lines=_ant_sse))[1]):
    r_ant = anthropic_prov.generate('claude-sonnet-4-5', [
        {'role': 'system', 'content': 'sys'},
        {'role': 'user', 'content': 'hi'},
        {'role': 'assistant', 'content': '', 'tool_calls': [{'id': 'toolu_0', 'name': 'capture_viewport', 'arguments': {}, 'extra': {'thinking': 'prev', 'signature': 'sig0'}}]},
        {'role': 'tool', 'tool_call_id': 'toolu_0', 'name': 'capture_viewport', 'content': '{"count": 1}',
         'images': [{'mime_type': 'image/png', 'data': 'QUJD'}]},
    ], {'api_key': 'sk-ant-1'}, GenerateOptions(think=True, tools=[providers.ToolDef('get_body', 'desc', {'type': 'object', 'properties': {'id': {'type': 'string'}}})]),
    on_chunk=lambda k, c: thoughts.append(c) if k == 'thought' else None, log=lambda *_: None)
assert isinstance(r_ant, providers.Reply) and thoughts == ['deep thought']
assert r_ant.tool_calls[0].name == 'get_body' and r_ant.tool_calls[0].arguments == {'id': 'b1'}
assert r_ant.tool_calls[0].extra == {'thinking': 'deep thought', 'signature': 'sig123'}
assert _asent[-1]['thinking'] == {'type': 'enabled', 'budget_tokens': 8192}
assert _asent[-1]['messages'][1]['content'][0] == {'type': 'thinking', 'thinking': 'prev', 'signature': 'sig0'}
assert _asent[-1]['messages'][2]['content'][0]['content'][1]['source']['data'] == 'QUJD'
os.environ.update(_ant_env)

# ----- Tool plugins: discovered like providers; the core knows none of them -----
import tools as toolbox
from tools import design as dt
from types import SimpleNamespace as _NS

_kits = toolbox.get_all_toolkits()
assert _kits and all(k.id for k in _kits)
assert [(k.order, k.id) for k in _kits] == sorted((k.order, k.id) for k in _kits)
assert not (_HERE / 'design_tools.py').exists()
for core_file, src in _core_src.items():
    for k in _kits:
        for word in [k.id] + [t['name'] for t in k.tools()]:
            for quoted in (f"'{word}'", f'"{word}"'):
                assert quoted not in src, f'{core_file} mentions tool {quoted}'
    assert 'design_tools' not in src and 'from .tools.' not in src, f'{core_file} imports a tool plugin'


class _ShotKit(toolbox.BaseToolkit):  # a made-up plugin: needs images, clashes on one name
    id, order, needs, prompt = 'zz_shots', 99, ('images',), 'SHOTS: take pictures.'

    def tools(self):
        return [{'name': 'snap', 'description': 'A picture.', 'parameters': {'type': 'object', 'properties': {}}},
                {'name': 'get_overview', 'description': 'clash', 'parameters': {'type': 'object', 'properties': {}}}]

    def run(self, name, args, ctx):
        if args.get('boom'):
            raise RuntimeError('lens cap')
        if args.get('bad'):
            raise toolbox.ToolError('bad angle')
        ctx.state['shots'] = ctx.state.get('shots', 0) + 1
        return {'shots': ctx.state['shots']}


toolbox.register_toolkit(_ShotKit())
assert 'zz_shots' not in [k.id for k in toolbox.usable(set())]
assert 'zz_shots' in [k.id for k in toolbox.usable({'images', 'tools'})]
_all_names = [t['name'] for t in toolbox.specs(toolbox.get_all_toolkits())]
assert _all_names.count('get_overview') == 1 and 'snap' in _all_names  # a taken name is left out
_shots = toolbox.get_toolkit('zz_shots')
assert toolbox.owner('get_overview', toolbox.get_all_toolkits()).id == 'design'
assert toolbox.owner('snap', toolbox.get_all_toolkits()) is _shots and toolbox.owner('nope', _kits) is None
assert 'SHOTS' in toolbox.prompt(toolbox.get_all_toolkits()) and 'get_overview' in toolbox.prompt(_kits)
_st = {}
assert toolbox.run(_shots, 'snap', {}, toolbox.ToolContext(None, None, _st)) == {'shots': 1} and _st == {'shots': 1}
assert toolbox.run(_shots, 'snap', {'bad': 1}, toolbox.ToolContext(None, None)) == {'error': 'bad angle'}
assert 'lens cap' in toolbox.run(_shots, 'snap', {'boom': 1}, toolbox.ToolContext(None, None))['error']
assert toolbox.label(_shots, 'snap', {}, {'error': 'x'}) == 'Called snap (failed: x)'
assert toolbox.summary(_shots, toolbox.ToolContext(None, None)) == ''
toolbox.unregister_toolkit('zz_shots')

# ----- Design tools: read-only views of the user's design, on a fake Fusion design -----


class _Coll(list):
    @property
    def count(self):
        return len(self)

    def item(self, i):
        return self[i]


class _P:  # Point3D / Vector3D in cm
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z

    def asArray(self):
        return [self.x, self.y, self.z]


class _Ent:
    def __init__(self, reg, token, objectType, **kw):
        self.entityToken, self.objectType = token, objectType
        self.__dict__.update(kw)
        reg[token] = self


class _FakeFusion:
    """Root 'Assy' with body Base (40x20x10 mm, a 6 mm hole) and Sketch1; occurrence Bracket:1 at x=50 mm
    holding body Plate; timeline Sketch1, Extrude1, Bracket:1, Extrude2 (failing)."""

    def __init__(self):
        reg = self.reg = {}
        self.timeline_items = _Coll()

        def face_plane(area, normal, point):
            return _NS(geometry=_NS(surfaceType=0), area=area, pointOnFace=_P(*point),
                       evaluator=_NS(getNormalAtPoint=lambda p, n=normal: (True, _P(*n))))

        hole = _NS(geometry=_NS(surfaceType=1, radius=0.3, axis=_P(0, 0, 1), origin=_P(1, 1, 0)),
                   area=1.9, pointOnFace=_P(1.3, 1, 0.5),
                   evaluator=_NS(getNormalAtPoint=lambda p: (True, _P(-1, 0, 0))))  # faces the axis: a hole
        base = _Ent(reg, 'tok-base', 'adsk::fusion::BRepBody', name='Base', isSolid=True, isVisible=True,
                    boundingBox=_NS(minPoint=_P(0, 0, 0), maxPoint=_P(4, 2, 1)), volume=7.9, area=30.0,
                    material=_NS(name='Steel'), edges=_Coll([1] * 15),
                    faces=_Coll([face_plane(8, (0, 0, 1), (2, 1, 1)), face_plane(8, (0, 0, -1), (2, 1, 0)),
                                 face_plane(2, (1, 0, 0), (4, 1, 0.5)), hole]))
        line = _NS(startSketchPoint=_NS(geometry=_P(0, 0, 0)), endSketchPoint=_NS(geometry=_P(4, 0, 0)), isConstruction=False)
        circ = _NS(centerSketchPoint=_NS(geometry=_P(1, 1, 0)), radius=0.3, isConstruction=False)
        curves = _Coll([line, circ])
        curves.sketchLines, curves.sketchCircles, curves.sketchArcs = _Coll([line]), _Coll([circ]), _Coll()
        d1 = _NS(name='d1', expression='6 mm', role='Diameter')
        sketch = _Ent(reg, 'tok-sk1', 'adsk::fusion::Sketch', name='Sketch1', isVisible=True,
                      referencePlane=_NS(objectType='adsk::fusion::ConstructionPlane', name='XY'),
                      profiles=_Coll([1, 2]), sketchCurves=curves, sketchDimensions=_Coll([_NS(parameter=d1)]),
                      geometricConstraints=_Coll([1, 2, 3]), isFullyConstrained=False)
        root = _Ent(reg, 'tok-root', 'adsk::fusion::Component', name='Assy', bRepBodies=_Coll([base]),
                    sketches=_Coll([sketch]), constructionPlanes=_Coll([_NS(name='Mid plane')]))
        sketch.parentComponent = root
        plate_native = _NS(name='Plate', entityToken='tok-plate-native')
        bracket = _Ent(reg, 'tok-bracket-comp', 'adsk::fusion::Component', name='Bracket',
                       bRepBodies=_Coll([plate_native]), sketches=_Coll(), constructionPlanes=_Coll())
        occ = _Ent(reg, 'tok-occ1', 'adsk::fusion::Occurrence', name='Bracket:1', component=bracket,
                   isLightBulbOn=True, isVisible=True, childOccurrences=_Coll(),
                   transform2=_NS(translation=_P(5, 0, 0)))
        plate = _Ent(reg, 'tok-plate@occ1', 'adsk::fusion::BRepBody', name='Plate', isSolid=True, isVisible=True,
                     boundingBox=_NS(minPoint=_P(5, 0, 0), maxPoint=_P(7, 2, 0.5)), volume=2.0, material=None,
                     faces=_Coll(), edges=_Coll())
        plate_native.createForAssemblyContext = lambda o: plate
        root.occurrences = root.allOccurrences = _Coll([occ])
        profile = _NS(parentSketch=sketch)
        extrude1 = _Ent(reg, 'tok-ext1', 'adsk::fusion::ExtrudeFeature', name='Extrude1', parentComponent=root,
                        operation=3, bodies=_Coll([base]), profile=profile)
        extrude2 = _Ent(reg, 'tok-ext2', 'adsk::fusion::ExtrudeFeature', name='Extrude2', parentComponent=bracket,
                        operation=0, bodies=_Coll(), profile=None)
        for i, (e, health, msg) in enumerate([(sketch, 0, ''), (extrude1, 0, ''), (occ, 0, ''),
                                              (extrude2, 2, 'Profile is no longer valid')]):
            item = _NS(index=i, name=e.name, entity=e, isGroup=False, healthState=health, errorOrWarningMessage=msg,
                       isSuppressed=False, isRolledBack=False, parentGroup=None)
            e.timelineObject = item
            self.timeline_items.append(item)
        width = _NS(name='width', expression='40 mm', unit='mm', comment='overall', createdBy=None)
        d2 = _NS(name='d2', expression='10 mm', unit='mm', role='AlongDistance', createdBy=extrude1)
        d1.createdBy = sketch
        self.design = _NS(rootComponent=root, timeline=self.timeline_items, userParameters=_Coll([width]),
                          allParameters=_Coll([width, d1, d2]), designIntent=1,
                          unitsManager=_NS(defaultLengthUnits='mm'), parentDocument=_NS(name='Fixture v3'),
                          findEntityByToken=lambda tok: _Coll([reg[tok]] if tok in reg else []))
        self.base, self.plate, self.occ, self.sketch = base, plate, occ, sketch


FF = _FakeFusion()
KIT = toolbox.get_toolkit('design')
_app_fake = _NS(userInterface=_NS(activeSelections=_Coll([_NS(entity=FF.base)])),
                measureManager=_NS(measureMinimumDistance=lambda a, b: _NS(value=1.0)))
STATE = {}
tctx = toolbox.ToolContext(_app_fake, FF.design, STATE)
ctx = dt.Context.from_tool_context(tctx)
refs = ctx.refs
R = lambda name, **a: toolbox.run(KIT, name, a, tctx)

ov = R('get_overview')
assert ov['document'] == 'Fixture v3' and ov['type'] == 'Assembly' and ov['units'] == 'mm'
assert ov['counts'] == {'occurrences': 1, 'bodies': 2, 'sketches': 1, 'timeline': 4, 'user_parameters': 1}, ov['counts']
assert ov['selection'][0]['kind'] == 'body' and ov['selection'][0]['name'] == 'Base'
base_id = ov['selection'][0]['id']

comps = R('list_components')
assert comps['total'] == 1
occ_id = comps['items'][0]['id']
assert occ_id.startswith('o') and comps['items'][0]['position'] == [50.0, 0.0, 0.0]
assert comps['items'][0]['component'] == 'Bracket'

bodies = R('list_bodies')
assert bodies['items'][0]['id'] == base_id  # the same thing keeps its id
assert bodies['items'][0]['bbox']['size'] == [40.0, 20.0, 10.0] and bodies['items'][0]['volume'] == 7900.0
plate_list = R('list_bodies', component=occ_id)  # bodies of an occurrence: world coordinates
assert plate_list['items'][0]['name'] == 'Plate' and plate_list['items'][0]['bbox']['min'] == [50.0, 0.0, 0.0]

body = R('get_body', id=base_id)
assert body['faces'] == {'total': 4, 'by_type': {'plane': 3, 'cylinder': 1}}
assert body['largest_flat_faces'][0]['normal'] == [0.0, 0.0, 1.0] and body['largest_flat_faces'][0]['area'] == 800.0
assert body['round_features'] == [{'kind': 'hole', 'diameter': 6.0, 'axis': [0.0, 0.0, 1.0],
                                   'axis_point': [10.0, 10.0, 0.0], 'area': 190.0}], body['round_features']

comp = R('get_component', id='root')
assert comp['name'] == 'Assy' and comp['timeline_features'] == 2 and comp['construction_planes'] == ['Mid plane']
assert R('get_component', id=occ_id)['timeline_features'] == 1

sk_id = R('list_sketches')['items'][0]['id']
sk = R('get_sketch', id=sk_id)
assert sk['on'] == 'XY' and sk['profiles'] == 2 and sk['constraints'] == 3 and sk['fully_constrained'] is False
assert sk['curves']['items'] == [{'type': 'line', 'start': [0.0, 0.0, 0.0], 'end': [40.0, 0.0, 0.0]},
                                 {'type': 'circle', 'center': [10.0, 10.0, 0.0], 'diameter': 6.0}]
assert sk['dimensions'] == [{'name': 'd1', 'expression': '6 mm'}]
FF.sketch.sketchCurves.sketchFittedSplines = _Coll([
    _NS(fitPoints=_Coll([_NS(geometry=_P(0, 0, 0)), _NS(geometry=_P(2, 1, 0))]), isClosed=True, isConstruction=False),
    _NS(fitPoints=_Coll([_NS(geometry=_P(1, 0, 0)), _NS(geometry=_P(3, 2, 0))]), isClosed=False, isConstruction=True),
])
assert R('get_sketch', id=sk_id)['curves']['items'][2:] == [
    {'type': 'spline', 'points': [[0.0, 0.0, 0.0], [20.0, 10.0, 0.0]], 'closed': True},
    {'type': 'spline', 'points': [[10.0, 0.0, 0.0], [30.0, 20.0, 0.0]], 'construction': True},
]
FF.sketch.sketchCurves.sketchFittedSplines = _Coll()

tl = R('get_timeline')
assert [i['type'] for i in tl['items']] == ['Sketch', 'Extrude', 'Occurrence', 'Extrude'], tl
assert tl['items'][3]['health'] == 'error' and tl['items'][3]['message'] == 'Profile is no longer valid'
assert tl['items'][0]['id'] == sk_id and tl['items'][2]['id'] == occ_id
assert [i['name'] for i in R('get_timeline', component=occ_id)['items']] == ['Extrude2']
page = R('get_timeline', limit=2)
assert len(page['items']) == 2 and page['more'] == 2 and page['next_offset'] == 2
assert R('get_timeline', offset=2, limit=2)['items'][0]['name'] == 'Bracket:1'

feat = R('get_feature', id=tl['items'][1]['id'])
assert feat['type'] == 'Extrude' and feat['operation'] == 'new body' and feat['component'] == 'Assy'
assert feat['bodies'] == [{'id': base_id, 'name': 'Base'}] and feat['sketch'] == {'id': sk_id, 'name': 'Sketch1'}
assert feat['dimensions'] == [{'name': 'd2', 'expression': '10 mm', 'role': 'AlongDistance'}]

assert R('list_parameters')['items'] == [{'name': 'width', 'expression': '40 mm', 'unit': 'mm', 'comment': 'overall'}]
assert [p['name'] for p in R('list_parameters', kind='model')['items']] == ['d1', 'd2']

assert [h['name'] for h in R('find', text='PLATE')['items']] == ['Plate']
assert {h['kind'] for h in R('find', text='e')['items']} >= {'body', 'sketch', 'feature'}
assert R('find', text='bracket', kind='component')['items'][0]['id'] == occ_id
assert R('get_selection')['items'][0]['id'] == base_id
assert R('measure', a=base_id, b=occ_id) == {'a': base_id, 'b': occ_id, 'distance': 10.0}

# Problems come back as messages for the model, never as exceptions
assert 'Unknown id' in R('get_body', id='b99')['error']
assert 'is a sketch' in R('get_body', id=sk_id)['error']
assert 'Unknown tool' in R('delete_everything')['error']
assert 'kind must be' in R('list_parameters', kind='nope')['error']
FF.design.findEntityByToken = lambda tok: _Coll()
assert 'no longer exists' in R('get_body', id=base_id)['error']
FF.design.findEntityByToken = lambda tok: _Coll([FF.reg[tok]] if tok in FF.reg else [])
assert 'failed' in toolbox.run(KIT, 'get_body', {'id': base_id}, toolbox.ToolContext(_app_fake, _NS(findEntityByToken=None), STATE))['error']

# Ids live in the toolkit's own saved state, and survive a save and load
assert STATE['refs']['ids'][base_id] == 'tok-base'
refs2 = dt.Refs(json.loads(json.dumps(STATE))['refs'])
assert refs2.token(base_id) == 'tok-base' and refs2.id_for('body', 'tok-base') == base_id
assert refs2.id_for('body', 'tok-new') not in refs.ids

# Every tool has a spec the model sees, and a label for the panel
assert set(dt.TOOL_NAMES) == set(dt._TOOLS)
for spec in dt.TOOL_SPECS:
    assert spec['parameters']['type'] == 'object' and spec['description']
assert [t['name'] for t in KIT.tools()] == dt.TOOL_NAMES
assert toolbox.label(KIT, 'get_body', {'id': base_id}, body) == f'Inspected body {base_id} · Base'
assert dt.label('get_timeline', {}, tl) == 'Read the timeline · 4'
assert dt.label('get_body', {'id': 'b99'}, {'error': 'Unknown id'}).endswith('(failed: Unknown id)')

text = toolbox.summary(KIT, tctx)
assert 'Fixture v3' in text and 'Bracket:1' in text and 'width = 40 mm' in text and 'Extrude2 (Extrude)' in text, text
assert 'Selected: body Base' in text
_empty_root = _NS(bRepBodies=_Coll(), allOccurrences=_Coll())
assert toolbox.summary(KIT, toolbox.ToolContext(_app_fake, _NS(rootComponent=_empty_root, timeline=_Coll()))) == ''

# ----- Web tools: zero-config search (DuckDuckGo Lite + Wikipedia fallback) and page reading -----
from tools import web as wt

WKIT = toolbox.get_toolkit('web')
assert WKIT is not None and WKIT.main_thread is False
assert set(wt.TOOL_NAMES) == set(wt._TOOLS) == {'web_search', 'fetch_web_page'}
for spec in wt.TOOL_SPECS:
    assert spec['parameters']['type'] == 'object' and spec['description']
assert [t['name'] for t in WKIT.tools()] == wt.TOOL_NAMES

_ddg_html = '''
<table>
  <tr><td><a class="result-link" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Frpi5">Raspberry Pi 5 Spec</a></td></tr>
  <tr><td class="result-snippet">Board size is <b>85 mm</b> x <b>56 mm</b> with M2.7 mounting holes.</td></tr>
  <tr><td><a class="result-link" href="https://duckduckgo.com/y.js?ad=1">Sponsored</a></td></tr>
  <tr><td class="result-snippet">Ignore ad</td></tr>
</table>
'''
_wiki_search_json = {
    'query': {'search': [
        {'title': 'Raspberry Pi', 'snippet': 'Single-board <span class="searchmatch">computer</span> family.'},
    ]}
}
_wiki_extract_json = {
    'query': {'pages': {'123': {'title': 'Raspberry Pi', 'extract': 'The Raspberry Pi 5 measures 85 mm by 56 mm.'}}}
}
_page_html = '''
<html><head><title>RPi5 Mechanical</title><style>body{color:red}</style><script>var x=1;</script></head>
<body><h1>Dimensions</h1><table><tr><th>Part</th><th>Size</th></tr><tr><td>Board</td><td>85 x 56 mm</td></tr></table>
<ul><li>Hole pitch: 58 x 49 mm</li></ul></body></html>
'''


class _RawResp:
    def __init__(self, raw, ctype='text/html; charset=utf-8'):
        self._raw = raw.encode('utf-8') if isinstance(raw, str) else raw
        self.headers = {'Content-Type': ctype}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def read(self, n=-1):
        return self._raw[:n] if n > 0 else self._raw


def _mock_web_open(req, timeout=None):
    u = req.full_url
    if 'lite.duckduckgo.com' in u:
        return _RawResp(_ddg_html)
    if 'en.wikipedia.org/w/api.php' in u and 'list=search' in u:
        return _RawResp(json.dumps(_wiki_search_json), 'application/json')
    if 'en.wikipedia.org/w/api.php' in u and 'prop=extracts' in u:
        return _RawResp(json.dumps(_wiki_extract_json), 'application/json')
    if u == 'https://example.com/rpi5':
        return _RawResp(_page_html)
    if u == 'https://example.com/drawing.pdf':
        return _RawResp('%PDF-1.5', 'application/pdf')
    raise urllib.error.URLError('no mock route')


with unittest.mock.patch('urllib.request.urlopen', side_effect=_mock_web_open):
    _ws_res = toolbox.run(WKIT, 'web_search', {'query': 'Raspberry Pi 5 dimensions', 'max_results': 3}, tctx)
    assert _ws_res['total'] == 2
    assert _ws_res['results'][0] == {
        'title': 'Raspberry Pi 5 Spec',
        'url': 'https://example.com/rpi5',
        'snippet': 'Board size is 85 mm x 56 mm with M2.7 mounting holes.',
    }
    assert _ws_res['results'][1] == {
        'title': 'Raspberry Pi (Wikipedia)',
        'url': 'https://en.wikipedia.org/wiki/Raspberry_Pi',
        'snippet': 'Single-board computer family.',
    }
    assert toolbox.label(WKIT, 'web_search', {'query': 'Raspberry Pi 5 dimensions'}, _ws_res) == \
        'Searched the web for “Raspberry Pi 5 dimensions” · 2'

    _wp_res = toolbox.run(WKIT, 'fetch_web_page', {'url': 'https://example.com/rpi5'}, tctx)
    assert _wp_res['title'] == 'RPi5 Mechanical' and _wp_res['truncated'] is False
    assert 'Board | 85 x 56 mm' in _wp_res['content'] and '- Hole pitch: 58 x 49 mm' in _wp_res['content']
    assert 'var x=1' not in _wp_res['content'] and 'color:red' not in _wp_res['content']
    assert toolbox.label(WKIT, 'fetch_web_page', {'url': 'https://example.com/rpi5'}, _wp_res) == \
        'Read example.com · RPi5 Mechanical'

    _wk_res = toolbox.run(WKIT, 'fetch_web_page', {'url': 'https://en.wikipedia.org/wiki/Raspberry_Pi'}, tctx)
    assert _wk_res['title'] == 'Raspberry Pi' and '85 mm by 56 mm' in _wk_res['content']

    _pdf_err = toolbox.run(WKIT, 'fetch_web_page', {'url': 'https://example.com/drawing.pdf'}, tctx)
    assert 'PDF' in _pdf_err['error']

assert 'query is required' in toolbox.run(WKIT, 'web_search', {'query': '  '}, tctx)['error']
assert 'valid http' in toolbox.run(WKIT, 'fetch_web_page', {'url': 'ftp://bad'}, tctx)['error']

# ----- View tools: viewport screenshot capture for vision-capable models (needs=('images',)) -----
from tools import view as vt

VKIT = toolbox.get_toolkit('view')
assert VKIT is not None and VKIT.needs == ('images',) and VKIT.main_thread is True
assert 'view' not in [k.id for k in toolbox.usable({'tools'})]
assert 'view' in [k.id for k in toolbox.usable({'tools', 'images'})]
assert set(vt.TOOL_NAMES) == set(vt._TOOLS) == {'capture_viewport'}
for spec in vt.TOOL_SPECS:
    assert spec['parameters']['type'] == 'object' and spec['description']


class _FakeCamera:
    def __init__(self, eye=(5.0, -5.0, 5.0), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0)):
        self.eye = _P(*eye)
        self.target = _P(*target)
        self.upVector = _P(*up)
        self.isSmoothTransition = True
        self.isFitView = False


class _FakeViewport:
    def __init__(self):
        self.camera = _FakeCamera()
        self.saved = []
        self.fits = 0
        self.refreshes = 0

    def fit(self):
        self.fits += 1
        return True

    def refresh(self):
        self.refreshes += 1
        return True

    def saveAsImageFile(self, filename, width, height):
        e, t = self.camera.eye, self.camera.target
        self.saved.append((filename, width, height, (round(e.x - t.x, 3), round(e.y - t.y, 3), round(e.z - t.z, 3))))
        pathlib.Path(filename).write_bytes(b'\x89PNG\r\n\x1a\nFAKEPNG')
        return True


_fake_vp = _FakeViewport()
_app_with_vp = _NS(activeViewport=_fake_vp)
_vctx = toolbox.ToolContext(_app_with_vp, FF.design, {})
_vres = toolbox.run(VKIT, 'capture_viewport', {'views': ['front', 'top'], 'width': 640, 'height': 480}, _vctx)
assert _vres['views'] == ['front', 'top'] and _vres['count'] == 2 and _vres['width'] == 640 and _vres['height'] == 480
assert len(_vres['images']) == 2 and all(img['mime_type'] == 'image/png' and img['data'] for img in _vres['images'])
assert len(_fake_vp.saved) == 2
# Front view looks from -Y toward model center, top view from +Z
assert _fake_vp.saved[0][3][0] == 0.0 and _fake_vp.saved[0][3][1] < 0 and _fake_vp.saved[0][3][2] == 0.0
assert _fake_vp.saved[1][3][0] == 0.0 and _fake_vp.saved[1][3][1] == 0.0 and _fake_vp.saved[1][3][2] > 0
# Original camera position is restored after capturing
assert (round(_fake_vp.camera.eye.x, 3), round(_fake_vp.camera.eye.y, 3), round(_fake_vp.camera.eye.z, 3)) == (5.0, -5.0, 5.0)
assert toolbox.label(VKIT, 'capture_viewport', {'views': ['front', 'top']}, _vres) == 'Captured viewport (front, top)'
assert 'Unknown view' in toolbox.run(VKIT, 'capture_viewport', {'views': ['diagonal']}, _vctx)['error']
assert 'between 1 and 4' in toolbox.run(VKIT, 'capture_viewport', {'views': ['iso', 'front', 'top', 'right', 'left']}, _vctx)['error']
assert 'No active 3D viewport' in toolbox.run(VKIT, 'capture_viewport', {}, tctx)['error']
_rev_snap = toolbox.review(VKIT, _vctx)
assert _rev_snap['label'] == 'Captured viewport (iso, front, right, top)' and len(_rev_snap['images']) == 4
assert toolbox.review(KIT, _vctx) is None

# ----- Service plugins: auto-discovered background services (e.g. MCP Server); core knows none of them -----
import socket
import dsl
import services as svc_reg
from services import mcp as mcp_mod

_all_svcs = svc_reg.get_all_services()
assert _all_svcs and all(s.id and s.name for s in _all_svcs)
assert [(s.order, s.name) for s in _all_svcs] == sorted((s.order, s.name) for s in _all_svcs)
for core_file, src in _core_src.items():
    for s in _all_svcs:
        for word in {s.id, s.name}:
            assert not _re.search(rf'\b{_re.escape(word)}\b', src, _re.I), f'{core_file} mentions service {word!r}'

_mcp_svc = svc_reg.get_service('mcp')
assert _mcp_svc is not None and _mcp_svc.name == 'MCP Server'

_mcp_built = []
_mcp_params = {'width': '40 mm'}
_mcp_cur_dsl = {'name': 'test_clip', 'parameters': {'width': '40 mm'}, 'timeline': [
    {'op': 'sketch', 'id': 's1', 'plane': 'xy',
     'entities': [{'type': 'center_rectangle', 'center': [0, 0], 'width': 'width', 'height': 20}]},
    {'op': 'extrude', 'sketch': 's1', 'distance': 10, 'mode': 'new_body'},
]}


def _fake_mcp_run_tool(name, args):
    kit = toolbox.owner(name, toolbox.get_all_toolkits())
    if kit is None:
        return {'error': f'Unknown tool: {name}'}
    return toolbox.run(kit, name, args or {}, _vctx)


def _fake_mcp_validate(raw):
    try:
        d = json.loads(raw) if isinstance(raw, str) else raw
        dsl.validate(d)
        return {'valid': True, 'name': d.get('name', ''), 'parameters': len(d.get('parameters') or {})}
    except Exception as e:
        return {'valid': False, 'error': str(e)}


def _fake_mcp_build(raw, new_chat=False, mode=None):
    d = json.loads(raw) if isinstance(raw, str) else raw
    dsl.validate(d)
    _mcp_built.append((d, new_chat, mode))
    return {'ok': True, 'version': len(_mcp_built), 'title': d.get('name', 'part')}


_fake_host = svc_reg.ServiceHost(
    tools=lambda: toolbox.specs(toolbox.get_all_toolkits()),
    run_tool=_fake_mcp_run_tool,
    dsl_spec=lambda: llm.SYSTEM,
    validate_dsl=_fake_mcp_validate,
    build_dsl=_fake_mcp_build,
    get_current_dsl=lambda: {'chat_id': 'c1', 'title': 'Clip', 'version': 1, 'dsl': _mcp_cur_dsl},
    set_parameter=lambda n, e: (_mcp_params.update({n: e}) or {'ok': True, 'name': n, 'expression': e})
    if n in _mcp_params else {'ok': False, 'error': f'Unknown parameter: {n}'},
    get_bom=lambda: {'title': 'Clip', 'rows': [{'part': 'Clip', 'qty': 1}], 'csv': 'Part,Qty\nClip,1'},
    log=lambda *_: None,
)

# Direct JSON-RPC handler checks
assert mcp_mod.handle_rpc({'jsonrpc': '2.0', 'method': 'notifications/initialized'}, _fake_host) is None
_init_r = mcp_mod.handle_rpc({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-03-26'}}, _fake_host)
assert _init_r['result']['protocolVersion'] == '2025-03-26' and _init_r['result']['serverInfo']['name'] == 'vibeshaper-fusion360'
_tlist_r = mcp_mod.handle_rpc({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}, _fake_host)
_mcp_tool_names = [t['name'] for t in _tlist_r['result']['tools']]
for _expected_t in ('get_dsl_spec', 'validate_dsl', 'build_dsl', 'get_current_dsl', 'set_parameter', 'get_bom',
                    'get_overview', 'get_body', 'capture_viewport', 'web_search'):
    assert _expected_t in _mcp_tool_names, f'missing MCP tool {_expected_t}'
assert all(isinstance(t['inputSchema'].get('type'), str) for t in _tlist_r['result']['tools'])

# Live HTTP server check on an ephemeral localhost port
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as _s:
    _s.bind(('127.0.0.1', 0))
    _free_port = _s.getsockname()[1]

_test_mcp = mcp_mod.MCPService()
assert _test_mcp.status({'enabled': False, 'port': _free_port})['running'] is False
_test_mcp.apply({'enabled': True, 'port': _free_port}, _fake_host)
try:
    _st_mcp = _test_mcp.status({'enabled': True, 'port': _free_port})
    assert _st_mcp['running'] is True and _st_mcp['info'] == f'http://127.0.0.1:{_free_port}/mcp'

    def _mcp_post(payload):
        req = urllib.request.Request(
            f'http://127.0.0.1:{_free_port}/mcp',
            data=json.dumps(payload).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode('utf-8')
            return resp.status, (json.loads(raw) if raw else None)

    with urllib.request.urlopen(f'http://127.0.0.1:{_free_port}/health', timeout=5) as _hresp:
        assert json.loads(_hresp.read().decode('utf-8'))['status'] == 'ok'

    # Notification returns 202 with empty body
    _code_n, _body_n = _mcp_post({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
    assert _code_n == 202 and _body_n is None

    # Design overview via MCP HTTP
    _, _ov_rpc = _mcp_post({'jsonrpc': '2.0', 'id': 10, 'method': 'tools/call',
                            'params': {'name': 'get_overview', 'arguments': {}}})
    assert _ov_rpc['result']['isError'] is False
    assert json.loads(_ov_rpc['result']['content'][0]['text'])['document'] == 'Fixture v3'

    # Viewport screenshot returns MCP image content block
    _, _vp_rpc = _mcp_post({'jsonrpc': '2.0', 'id': 11, 'method': 'tools/call',
                            'params': {'name': 'capture_viewport', 'arguments': {'views': ['iso']}}})
    assert _vp_rpc['result']['isError'] is False
    assert _vp_rpc['result']['content'][1]['type'] == 'image' and _vp_rpc['result']['content'][1]['mimeType'] == 'image/png'

    # Validate & Build DSL via MCP HTTP
    _, _val_bad = _mcp_post({'jsonrpc': '2.0', 'id': 12, 'method': 'tools/call',
                             'params': {'name': 'validate_dsl', 'arguments': {'dsl': {'parameters': {}, 'timeline': []}}}})
    assert _val_bad['result']['isError'] is True
    _, _bld_ok = _mcp_post({'jsonrpc': '2.0', 'id': 13, 'method': 'tools/call',
                            'params': {'name': 'build_dsl', 'arguments': {'dsl': _mcp_cur_dsl, 'new_chat': True, 'mode': 'component'}}})
    assert _bld_ok['result']['isError'] is False and len(_mcp_built) == 1 and _mcp_built[0][1] is True

    # Parameter update, current DSL, BOM, and resources/read
    _, _prm_ok = _mcp_post({'jsonrpc': '2.0', 'id': 14, 'method': 'tools/call',
                            'params': {'name': 'set_parameter', 'arguments': {'name': 'width', 'expression': '55 mm'}}})
    assert _prm_ok['result']['isError'] is False and _mcp_params['width'] == '55 mm'
    _, _res_read = _mcp_post({'jsonrpc': '2.0', 'id': 15, 'method': 'resources/read',
                              'params': {'uri': 'vibeshaper://design/current'}})
    assert json.loads(_res_read['result']['contents'][0]['text'])['title'] == 'Clip'
finally:
    _test_mcp.stop()
assert _test_mcp.status({'enabled': True, 'port': _free_port})['running'] is False

# Offline host fallback for the stdio bridge when Fusion 360 is not running yet
_off_host = mcp_mod._make_offline_host('http://127.0.0.1:9/mcp')
_off_tools = mcp_mod.handle_rpc({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, _off_host)['result']['tools']
assert len(_off_tools) == len(_mcp_tool_names)
_off_val = mcp_mod.handle_rpc({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                               'params': {'name': 'validate_dsl', 'arguments': {'dsl': _mcp_cur_dsl}}}, _off_host)
assert _off_val['result']['isError'] is False and json.loads(_off_val['result']['content'][0]['text'])['valid'] is True
_off_bld = mcp_mod.handle_rpc({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                               'params': {'name': 'build_dsl', 'arguments': {'dsl': _mcp_cur_dsl}}}, _off_host)
assert _off_bld['result']['isError'] is True and 'Fusion 360' in _off_bld['result']['content'][0]['text']

# ----- The tool loop in llm.generate -----
_tool_runs = []


class _ToolUser(providers.BaseProvider):
    id, name = 'tool_user', 'Tool User'
    script = []
    seen = []

    def generate(self, model, messages, values, options=None, on_chunk=None, stop_event=None, on_open=None, log=print):
        self.seen.append(([dict(m) for m in messages], options))
        step = self.script.pop(0)
        return step if isinstance(step, providers.Reply) else json.dumps(step)


providers.register_provider(_ToolUser())
TU = _ToolUser
_call = lambda i, name, **a: providers.ToolCall(i, name, a, {'sig': 'x' + i})
TU.script = [providers.Reply('Let me look.', [_call('c1', 'get_overview'), _call('c2', 'list_bodies', component='root')]),
             providers.Reply('', [_call('c3', 'get_body', id='b1')]),
             _DISC]
TU.seen = []
msgs = llm.new_conversation('a lid for the base')
out = llm.generate('tool_user', {}, 'm', msgs, tools=dt.TOOL_SPECS, log=lambda *_: None,
                   run_tool=lambda n, a: _tool_runs.append((n, a)) or {'ok': n})
assert out == _DISC
assert _tool_runs == [('get_overview', {}), ('list_bodies', {'component': 'root'}), ('get_body', {'id': 'b1'})]
assert [m['role'] for m in msgs] == ['system', 'user', 'assistant', 'tool', 'tool', 'assistant', 'tool', 'assistant']
assert msgs[2]['tool_calls'][0] == {'id': 'c1', 'name': 'get_overview', 'arguments': {}, 'extra': {'sig': 'xc1'}}
assert msgs[3] == {'role': 'tool', 'tool_call_id': 'c1', 'name': 'get_overview', 'content': '{"ok": "get_overview"}'}
assert [t.name for t in TU.seen[0][1].tools] == dt.TOOL_NAMES

# A model that keeps calling tools is cut off: after the limit it must answer
TU.script = [providers.Reply('', [_call(f'k{i}', 'get_overview')]) for i in range(3)] + [_DISC]
TU.seen = []
_tool_runs.clear()
assert llm.generate('tool_user', {}, 'm', llm.new_conversation('x'), tools=dt.TOOL_SPECS, max_tool_calls=2,
                    run_tool=lambda n, a: _tool_runs.append(n) or {}, log=lambda *_: None) == _DISC
assert len(_tool_runs) == 2 and TU.seen[-1][1].tools is None
# Without run_tool, no tools are offered
TU.script, TU.seen = [_DISC], []
llm.generate('tool_user', {}, 'm', llm.new_conversation('x'), tools=dt.TOOL_SPECS, log=lambda *_: None)
assert TU.seen[0][1].tools is None
# Prose around the JSON (models often explain after using tools) is tolerated
assert json.loads(llm.clean_json('Here it is:\n{"a": {"b": 1}}\nDone.')) == {'a': {'b': 1}}
assert 'get_overview' not in llm.system_prompt(tools=True)  # the core prompt names no tool
assert 'TOOLS' in llm.system_prompt(tools=True) and 'TOOLS' not in llm.system_prompt(notes='x')
assert llm.system_prompt(tools=True, notes=dt.PROMPT).endswith(dt.PROMPT)
assert llm.with_design_context('hi', '') == 'hi' and llm.with_design_context('hi', 'S').endswith('S')

# ----- Plugins: tools in each API's own format -----
_tools = [providers.ToolDef(s['name'], s['description'], s['parameters']) for s in dt.TOOL_SPECS[:2]]
_hist = [{'role': 'system', 'content': 'sys'}, {'role': 'user', 'content': 'hi'},
         {'role': 'assistant', 'content': 'Looking', 'tool_calls': [
             {'id': 'c1', 'name': 'get_overview', 'arguments': {}, 'extra': {'thoughtSignature': 'SIG'}},
             {'id': 'c2', 'name': 'list_components', 'arguments': {'depth': 2}, 'extra': {}}]},
         {'role': 'tool', 'tool_call_id': 'c1', 'name': 'get_overview', 'content': '{"document": "D"}'},
         {'role': 'tool', 'tool_call_id': 'c2', 'name': 'list_components', 'content': '{"total": 0}',
          'images': [{'mime_type': 'image/png', 'data': 'QUJD'}]}]

_sent.clear()
_stream_tc = [json.dumps(x).encode('utf-8') for x in [
    {'message': {'content': '', 'tool_calls': [{'function': {'name': 'get_body', 'arguments': {'id': 'b1'}}}]}},
    {'done': True}]]
with unittest.mock.patch('urllib.request.urlopen', side_effect=lambda req, timeout=None: _sent.append(json.loads(req.data)) or _Resp(lines=_stream_tc)):
    r = ollama.generate('m', _hist, {'url': 'http://mock'}, GenerateOptions(response_schema={'x': 1}, tools=_tools),
                        log=lambda *_: None)
assert isinstance(r, providers.Reply) and r.tool_calls[0].name == 'get_body' and r.tool_calls[0].arguments == {'id': 'b1'}
body = _sent[-1]
assert 'format' not in body and body['tools'][0]['function']['name'] == 'get_overview'
assert body['messages'][2] == {'role': 'assistant', 'content': 'Looking', 'tool_calls': [
    {'function': {'name': 'get_overview', 'arguments': {}}}, {'function': {'name': 'list_components', 'arguments': {'depth': 2}}}]}
assert body['messages'][3] == {'role': 'tool', 'content': '{"document": "D"}', 'tool_name': 'get_overview'}
assert body['messages'][4] == {'role': 'tool', 'content': '{"total": 0}', 'tool_name': 'list_components', 'images': ['QUJD']}

_gsent.clear()
_sse_tc = [b'data: ' + json.dumps({'candidates': [{'content': {'parts': [
    {'functionCall': {'name': 'get_body', 'args': {'id': 'b1'}}, 'thoughtSignature': 'SIG2'}]}}]}).encode('utf-8')]
with unittest.mock.patch('urllib.request.urlopen', side_effect=lambda req, timeout=None: _gsent.append(json.loads(req.data)) or _Resp(lines=_sse_tc)):
    r = gemini.generate('gemini-x', _hist, {'api_key': 'k'}, GenerateOptions(tools=_tools), log=lambda *_: None)
assert isinstance(r, providers.Reply) and r.tool_calls[0].arguments == {'id': 'b1'}
assert r.tool_calls[0].extra == {'thoughtSignature': 'SIG2'}  # sent back with the call next time
g = _gsent[-1]
assert 'responseMimeType' not in g['generationConfig']
decls = g['tools'][0]['functionDeclarations']
assert decls[0] == {'name': 'get_overview', 'description': dt.TOOL_SPECS[0]['description']}  # no empty parameters
assert decls[1]['parameters']['properties']['depth']['type'] == 'integer'
assert g['systemInstruction'] == {'parts': [{'text': 'sys'}]}
assert g['contents'][1] == {'role': 'model', 'parts': [
    {'text': 'Looking'}, {'functionCall': {'name': 'get_overview', 'args': {}}, 'thoughtSignature': 'SIG'},
    {'functionCall': {'name': 'list_components', 'args': {'depth': 2}}}]}
assert g['contents'][2] == {'role': 'user', 'parts': [  # both results of the round in one turn, plus inlineData images
    {'functionResponse': {'name': 'get_overview', 'response': {'result': {'document': 'D'}}}},
    {'functionResponse': {'name': 'list_components', 'response': {'result': {'total': 0}}}},
    {'inlineData': {'mimeType': 'image/png', 'data': 'QUJD'}}]}

# Test log_transcript
test_log_txt = '{"parameters": {}, "timeline": []}'
llm.log_transcript('TestProvider', 'test-model', 'test prompt', test_log_txt, 'some thoughts', error='test error', attempt=1)
assert llm.LOG_FILE.exists()
assert 'TestProvider' in llm.LOG_FILE.read_text(encoding='utf-8')
assert llm.LAST_RESPONSE_FILE.read_text(encoding='utf-8') == test_log_txt

# Test parameter disambiguation
from dsl import disambiguate_parameters

test_d = {
    'parameters': {'width': '50 mm', 'height': 'width * 2', 'wall': '3 mm'},
    'timeline': [
        {'op': 'sketch', 'plane': 'xy', 'entities': [{'type': 'center_rectangle', 'center': [0, 0], 'width': 'width', 'height': 'height'}]},
        {'op': 'extrude', 'distance': 'height - wall'}
    ]
}

# No collision
assert disambiguate_parameters(test_d, {'foo', 'bar'}) == test_d

# Collision on width
renamed = disambiguate_parameters(test_d, {'width', 'other'})
assert 'part2_width' in renamed['parameters']
assert renamed['parameters']['part2_height'] == 'part2_width * 2'
assert renamed['timeline'][0]['entities'][0]['width'] == 'part2_width'
assert renamed['timeline'][1]['distance'] == 'part2_height - part2_wall'

# Collision on part2 as well -> part3
renamed3 = disambiguate_parameters(test_d, {'width', 'part2_width'})
assert 'part3_width' in renamed3['parameters']
assert renamed3['parameters']['part3_height'] == 'part3_width * 2'

# Test _select_edges Line3D direction logic (Fusion 360 API compatibility)
class MockVector3D:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z
    def normalize(self):
        mag = (self.x**2 + self.y**2 + self.z**2)**0.5 or 1.0
        self.x, self.y, self.z = self.x / mag, self.y / mag, self.z / mag

class MockPoint3D:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z
    @staticmethod
    def create(x, y, z):
        return MockPoint3D(x, y, z)
    def vectorTo(self, other):
        return MockVector3D(other.x - self.x, other.y - self.y, other.z - self.z)

class MockInfiniteLine3D:
    def __init__(self, dir_vec):
        self.direction = dir_vec

class MockLine3D:
    # No .direction attribute, matching Fusion 360 Line3D!
    def __init__(self, start, end):
        self.startPoint = start
        self.endPoint = end
        self.curveType = 1

    def asInfiniteLine(self):
        v = self.startPoint.vectorTo(self.endPoint)
        v.normalize()
        return MockInfiniteLine3D(v)

class MockEdge:
    def __init__(self, geo):
        self.geometry = geo
        self.pointOnEdge = geo.startPoint

class MockEdgeCollection:
    def __init__(self, edges):
        self.edges = edges
        self.count = len(edges)
    def item(self, k):
        return self.edges[k]

class MockBody:
    def __init__(self, edges):
        self.edges = MockEdgeCollection(edges)
        class BB:
            class Pt:
                def __init__(self, z): self.z = z
            maxPoint = Pt(10)
            minPoint = Pt(0)
        self.boundingBox = BB()

import sys, types
mock_adsk = types.ModuleType('adsk')
mock_core = types.ModuleType('adsk.core')
class Curve3DTypes:
    Line3DCurveType = 1
    Circle3DCurveType = 2
mock_core.Curve3DTypes = Curve3DTypes
mock_adsk.core = mock_core
sys.modules['adsk'] = mock_adsk
sys.modules['adsk.core'] = mock_core

from features._helpers import select_edges as _select_edges
vert_line = MockLine3D(MockPoint3D(0, 0, 0), MockPoint3D(0, 0, 10))
horiz_line = MockLine3D(MockPoint3D(0, 0, 0), MockPoint3D(10, 0, 0))
test_body = MockBody([MockEdge(vert_line), MockEdge(horiz_line)])
matched = _select_edges(test_body, 'vertical')
assert len(matched) == 1
assert matched[0].geometry is vert_line

# Test shell input collection when remove_faces is 'none' (hollow body without removed faces)
class MockObjectCollection:
    def __init__(self):
        self.items = []
    @classmethod
    def create(cls):
        return cls()
    def add(self, item):
        self.items.append(item)
    def item(self, k):
        return self.items[k]
    @property
    def count(self):
        return len(self.items)

class MockShellFeatures:
    def createInput(self, input_entities, is_tangent_chain):
        if not isinstance(input_entities, MockObjectCollection):
            raise TypeError("Wrong number or type of arguments for overloaded function 'ShellFeatures_createInput'")
        return "mock_shell_input"

mock_body_obj = "mock_body_instance"
faces_empty = []
shell_col = MockObjectCollection()
for f in faces_empty:
    shell_col.add(f)
if shell_col.count == 0:
    shell_col.add(mock_body_obj)

assert shell_col.count == 1
assert shell_col.items[0] == mock_body_obj
mock_shells = MockShellFeatures()
inp = mock_shells.createInput(shell_col, False)
assert inp == "mock_shell_input"

# Test sketch constraint logic
from features.entities import draw as _draw

class MockSKPt:
    def __init__(self, x=0, y=0, z=0):
        self.geometry = MockPoint3D(x, y, z)
        self.isFullyConstrained = False
        self.isFixed = False

class MockSKLine:
    def __init__(self, p1, p2):
        self.startSketchPoint = p1 if isinstance(p1, MockSKPt) else MockSKPt(p1.x, p1.y, getattr(p1, 'z', 0))
        self.endSketchPoint = p2 if isinstance(p2, MockSKPt) else MockSKPt(p2.x, p2.y, getattr(p2, 'z', 0))
        self.isFullyConstrained = False
        self.isFixed = False
        self.isConstruction = False

class MockSKCircle:
    def __init__(self, center, r):
        self.centerSketchPoint = MockSKPt(center.x, center.y)
        self.radius = r
        self.isFullyConstrained = False
        self.isFixed = False

class MockParam:
    def __init__(self):
        self.expression = ''

class MockDim:
    def __init__(self):
        self.parameter = MockParam()

class MockSKDims:
    def __init__(self):
        self.dims = []
    def addDiameterDimension(self, circle, pt):
        d = MockDim()
        self.dims.append(('diameter', d))
        return d
    def addDistanceDimension(self, p1, p2, orientation, pt):
        d = MockDim()
        self.dims.append(('distance', d, orientation))
        return d

class MockGeoConstraints:
    def __init__(self):
        self.constraints = []
    def addCoincident(self, p1, p2):
        self.constraints.append(('coincident', p1, p2))
    def addHorizontal(self, line):
        self.constraints.append(('horizontal', line))
    def addVertical(self, line):
        self.constraints.append(('vertical', line))
    def addHorizontalPoints(self, p1, p2):
        self.constraints.append(('horizontal_points', p1, p2))
    def addVerticalPoints(self, p1, p2):
        self.constraints.append(('vertical_points', p1, p2))
    def addMidPoint(self, p, line):
        self.constraints.append(('midpoint', p, line))
    def addPerpendicular(self, l1, l2):
        self.constraints.append(('perpendicular', l1, l2))
    def addParallel(self, l1, l2):
        self.constraints.append(('parallel', l1, l2))
    def addConcentric(self, c1, c2):
        self.constraints.append(('concentric', c1, c2))
    def addTangent(self, e1, e2):
        self.constraints.append(('tangent', e1, e2))
    def addEqual(self, e1, e2):
        self.constraints.append(('equal', e1, e2))
    def addSymmetry(self, e1, e2, sym):
        self.constraints.append(('symmetry', e1, e2, sym))

class MockSKLinesList:
    def __init__(self, lines):
        self._lines = lines
        self.count = len(lines)
    def item(self, k):
        return self._lines[k]

class MockFitPts:
    def __init__(self, pts):
        self._pts = pts
        self.count = len(pts)
    def item(self, k):
        return self._pts[k]

class MockSKFittedSpline:
    def __init__(self, coll):
        pts = [p if isinstance(p, MockSKPt) else MockSKPt(p.x, p.y, getattr(p, 'z', 0)) for p in coll.items]
        self._pts = pts
        self.fitPoints = MockFitPts(pts)
        self.startSketchPoint = pts[0]
        self.endSketchPoint = pts[-1]
        self.isClosed = False
        self.isFixed = False
        self.isConstruction = False

class MockSKCurves:
    def __init__(self):
        self.lines_list = []
        self.circles_list = []
        self.splines_list = []
        class LinesHelper:
            def __init__(self, outer): self.outer = outer
            def addByTwoPoints(self, p1, p2):
                l = MockSKLine(p1, p2)
                self.outer.lines_list.append(l)
                return l
            def addCenterPointRectangle(self, c, corner):
                dx = abs(corner.x - c.x)
                dy = abs(corner.y - c.y)
                p1 = MockSKPt(c.x - dx, c.y - dy)
                p2 = MockSKPt(c.x + dx, c.y - dy)
                p3 = MockSKPt(c.x + dx, c.y + dy)
                p4 = MockSKPt(c.x - dx, c.y + dy)
                rect_lines = [
                    MockSKLine(p1, p2),
                    MockSKLine(p2, p3),
                    MockSKLine(p3, p4),
                    MockSKLine(p4, p1)
                ]
                self.outer.lines_list.extend(rect_lines)
                return MockSKLinesList(rect_lines)
        class CirclesHelper:
            def __init__(self, outer): self.outer = outer
            def addByCenterRadius(self, c, r):
                circ = MockSKCircle(c, r)
                self.outer.circles_list.append(circ)
                return circ
        class SplinesHelper:
            def __init__(self, outer): self.outer = outer
            def add(self, coll):
                sp = MockSKFittedSpline(coll)
                self.outer.splines_list.append(sp)
                return sp
        self.sketchLines = LinesHelper(self)
        self.sketchCircles = CirclesHelper(self)
        self.sketchFittedSplines = SplinesHelper(self)

    @property
    def count(self):
        return len(self.lines_list) + len(self.circles_list) + len(getattr(self, 'arcs_list', [])) + len(self.splines_list)
    def item(self, k):
        all_curves = self.lines_list + self.circles_list + getattr(self, 'arcs_list', []) + self.splines_list
        return all_curves[k]

class MockSKPoints:
    def __init__(self):
        self._pts = []
    def add(self, pt):
        p = MockSKPt(pt.x, pt.y)
        self._pts.append(p)
        return p
    @property
    def count(self):
        return len(self._pts)
    def item(self, k):
        return self._pts[k]

class MockSketchObj:
    def __init__(self):
        self.originPoint = MockSKPt(0, 0)
        self.originPoint.isFullyConstrained = True
        self.sketchCurves = MockSKCurves()
        self.sketchDimensions = MockSKDims()
        self.geometricConstraints = MockGeoConstraints()
        self.sketchPoints = MockSKPoints()
        self.isFullyConstrained = False

# Setup adsk.fusion DimensionOrientations
mock_fusion = types.ModuleType('adsk.fusion')
class MockDimOrientations:
    HorizontalDimensionOrientation = 0
    VerticalDimensionOrientation = 1
    AlignedDimensionOrientation = 2
mock_fusion.DimensionOrientations = MockDimOrientations
mock_adsk.fusion = mock_fusion
sys.modules['adsk.fusion'] = mock_fusion
mock_core.Point3D = MockPoint3D
mock_core.ObjectCollection = MockObjectCollection

def dummy_cm(v):
    if isinstance(v, (int, float)): return float(v) / 10.0
    import re
    m = re.match(r'([\d.]+)', str(v))
    return float(m.group(1)) / 10.0 if m else 1.0

def dummy_ex(v):
    return str(v)

def dummy_pt(a, b, c=0):
    return MockPoint3D(a, b, c)

# Test 1: Polyline sweep path with [0,0] corner
sk1 = MockSketchObj()
sweep_poly = {
    "type": "polyline",
    "points": [[0, "80 mm"], [0, 0], ["80 mm", 0]],
    "closed": False
}
_draw(sk1, sweep_poly, dummy_ex, dummy_cm, dummy_pt)
# Check coincident to origin
coincident_types = [c[0] for c in sk1.geometricConstraints.constraints if c[0] == 'coincident']
assert 'coincident' in coincident_types
# Check horizontal and vertical constraints applied to segments
h_or_v = [c[0] for c in sk1.geometricConstraints.constraints if c[0] in ('horizontal', 'vertical')]
assert 'vertical' in h_or_v
assert 'horizontal' in h_or_v
# Check dimensions applied
assert len(sk1.sketchDimensions.dims) >= 2

# Test 2: Center rectangle
sk2 = MockSketchObj()
rect_ent = {"type": "center_rectangle", "center": [0, 0], "width": "50 mm", "height": "30 mm"}
_draw(sk2, rect_ent, dummy_ex, dummy_cm, dummy_pt)
rect_h_or_v = [c[0] for c in sk2.geometricConstraints.constraints if c[0] in ('horizontal', 'vertical')]
assert 'horizontal' in rect_h_or_v
assert 'vertical' in rect_h_or_v

# Test 3: Circle with offset center
sk3 = MockSketchObj()
circ_ent = {"type": "circle", "center": ["30 mm", 0], "diameter": "8 mm"}
_draw(sk3, circ_ent, dummy_ex, dummy_cm, dummy_pt)
assert len(sk3.sketchDimensions.dims) >= 1
assert any(c[0] == 'horizontal_points' for c in sk3.geometricConstraints.constraints)

# Test 4: Sketches never fix geometry; a rectangle gets what Fusion's own tool gives it
def _kinds(sk, kind):
    return [c for c in sk.geometricConstraints.constraints if c[0] == kind]

def _dim_exprs(sk):
    return [d[1].parameter.expression for d in sk.sketchDimensions.dims]

def _all_free(sk):
    curves = [sk.sketchCurves.item(k) for k in range(sk.sketchCurves.count)]
    points = [sk.sketchPoints.item(k) for k in range(sk.sketchPoints.count)]
    ends = [p for c in curves for p in (getattr(c, 'startSketchPoint', None), getattr(c, 'endSketchPoint', None)) if p]
    return not any(o.isFixed for o in curves + points + ends)

assert len(_kinds(sk2, 'horizontal')) == 2 and len(_kinds(sk2, 'vertical')) == 2
assert _kinds(sk2, 'midpoint') and _kinds(sk2, 'coincident')  # center on the diagonal, at the origin
assert sorted(_dim_exprs(sk2)) == ['30 mm', '50 mm']
assert not _kinds(sk2, 'perpendicular')  # H + V already make the corners square
for _sk in (sk1, sk2, sk3):
    assert _all_free(_sk)

# Off-origin center: placed by one dimension per axis from the origin
sk4 = MockSketchObj()
_draw(sk4, {"type": "center_rectangle", "center": [20, 10], "width": 40, "height": 30}, dummy_ex, dummy_cm, dummy_pt)
assert sorted(_dim_exprs(sk4)) == ['10 mm', '20 mm', '30', '40']
assert _all_free(sk4)

# On a plane whose first coordinate runs along the sketch's vertical axis, width goes vertical
sk4s = MockSketchObj()
_draw(sk4s, {"type": "center_rectangle", "center": [0, 0], "width": "50 mm", "height": "30 mm"},
      dummy_ex, dummy_cm, lambda a, b: MockPoint3D(b, a, 0))
by_orient = {d[2]: d[1].parameter.expression for d in sk4s.sketchDimensions.dims}
assert by_orient[MockDimOrientations.VerticalDimensionOrientation] == '50 mm'
assert by_orient[MockDimOrientations.HorizontalDimensionOrientation] == '30 mm'

# Test 5: Orthogonal polylines get H/V and one length per segment, no redundant perpendicular
sk5 = MockSketchObj()
_draw(sk5, {"type": "polyline", "points": [[0, 50], [0, 0], [50, 0]], "closed": False},
      dummy_ex, dummy_cm, dummy_pt)
assert not _kinds(sk5, 'perpendicular')
assert len(_kinds(sk5, 'horizontal')) == 1 and len(_kinds(sk5, 'vertical')) == 1
assert len(_kinds(sk5, 'coincident')) == 1
assert sorted(_dim_exprs(sk5)) == ['50 mm', '50 mm']
assert _all_free(sk5)

# A closed rectangle away from the origin: 2 side lengths + 2 distances from the origin, nothing doubled
sk5b = MockSketchObj()
_draw(sk5b, {"type": "polygon", "points": [[10, 10], [40, 10], [40, 30], [10, 30]]}, dummy_ex, dummy_cm, dummy_pt)
assert len(_kinds(sk5b, 'horizontal')) == 2 and len(_kinds(sk5b, 'vertical')) == 2
exprs5b = _dim_exprs(sk5b)
assert len(exprs5b) == 4, exprs5b
assert '(40 mm) - (10 mm)' in exprs5b and '(30 mm) - (10 mm)' in exprs5b
assert exprs5b.count('10 mm') == 2

# Distances are magnitudes: a negative coordinate is dimensioned as its negation
from features._helpers import span_ex as _span_ex
assert _span_ex(dummy_ex, 0, 0.0, 'a', -1.0) == '-(a)'
assert _span_ex(dummy_ex, 'a', 2.0, 'b', 1.0) == '(a) - (b)'

# Regular polygon: construction circle, vertices on it, equal sides, one flat side, a diameter
sk5c = MockSketchObj()
_draw(sk5c, {"type": "regular_polygon", "id": "hex", "center": [0, 0], "sides": 6, "across_flats": "nut_af"},
      dummy_ex, dummy_cm, dummy_pt, {})
assert len(sk5c.sketchCurves.lines_list) == 6
assert sk5c.sketchCurves.circles_list[0].isConstruction
assert len(_kinds(sk5c, 'equal')) == 5
assert len([c for c in _kinds(sk5c, 'coincident') if c[2] is sk5c.sketchCurves.circles_list[0]]) == 6
assert len(_kinds(sk5c, 'horizontal')) == 1
assert _dim_exprs(sk5c) == ['(nut_af) / cos(180 deg / 6)']
assert _all_free(sk5c)

# Test 5d: Edges picked by the step that made them, minus edges touching another step's faces
class _FEdge:
    def __init__(self, geo):
        self.geometry, self.pointOnEdge, self.faces = geo, geo.startPoint, MockEdgeCollection([])

class _FFace:
    def __init__(self, edges):
        self.edges = MockEdgeCollection(edges)
        for e in edges:
            e.faces = MockEdgeCollection(e.faces.edges + [self])

class _Feat:
    def __init__(self, faces, side=None):
        self.faces = MockEdgeCollection(faces)
        self.sideFaces = MockEdgeCollection(side if side is not None else faces)

rim_out = _FEdge(MockLine3D(MockPoint3D(0, 0, 5), MockPoint3D(0, 0, 5)))
rim_out.geometry.curveType = 2
rim_in = _FEdge(MockLine3D(MockPoint3D(0, 0, 5), MockPoint3D(0, 0, 5)))
rim_in.geometry.curveType = 2
seam = _FEdge(MockLine3D(MockPoint3D(0, 0, 0), MockPoint3D(0, 0, 10)))
bore = _FFace([rim_out, rim_in, seam])
pocket_wall = _FFace([rim_in])
feats = {'screw_cut': _Feat([bore]), 'pocket_cut': _Feat([pocket_wall])}
any_body = MockBody([])
assert _select_edges(any_body, {'feature': 'screw_cut'}, feats) == [rim_out, rim_in, seam]
assert _select_edges(any_body, {'feature': 'screw_cut', 'type': 'circle', 'exclude': 'pocket_cut'}, feats) == [rim_out]
try:
    _select_edges(any_body, {'feature': 'nope'}, feats)
    assert False, 'unknown feature should fail'
except ValueError as err:
    assert 'nope' in str(err)

def _fails(d, words):
    try:
        validate(d)
    except ValueError as err:
        assert words in str(err), str(err)
        return
    assert False, f'expected failure: {words}'

_sk = {"op": "sketch", "id": "s", "plane": "xy", "entities": [{"type": "circle", "center": [0, 0], "diameter": 10}]}
validate({"parameters": {}, "timeline": [_sk, {"op": "extrude", "sketch": "s", "distance": 5},
          {"op": "chamfer", "distance": 1, "edges": {"feature": "s", "faces": "side", "type": "circle"}}]})
_fails({"parameters": {}, "timeline": [_sk, {"op": "extrude", "id": "e", "sketch": "s", "distance": 5},
        {"op": "chamfer", "distance": 1, "edges": {"feature": "e", "exclude": "ghost"}}]}, "'ghost'")
_fails({"parameters": {}, "timeline": [_sk, {"op": "extrude", "id": "e", "sketch": "s", "distance": 5},
        {"op": "fillet", "radius": 1, "edges": {"feature": "e", "colour": "red"}}]}, 'unknown edge selector keys')
_fails({"parameters": {"device": "Flipper Zero"}, "timeline": [_sk]}, 'parameters.device')
_fails({"parameters": {"w": "missing_param + 2 mm"}, "timeline": [_sk]}, 'parameters.w')
_fails({"parameters": {"flag": True}, "timeline": [_sk]}, 'parameters.flag')
_poly = lambda **kw: {"parameters": {}, "timeline": [{"op": "sketch", "id": "p", "plane": "xy", "entities": [
    dict({"type": "regular_polygon", "center": [0, 0]}, **kw)]}]}
validate(_poly(sides=6, across_flats="8 mm"))
_fails(_poly(sides=2, diameter=10), 'sides')
_fails(_poly(sides=6, diameter=10, across_flats=8), 'either diameter')

# Test 5e: A circular pattern around an off-origin center gets a parametric axis
from features.circular_pattern import _axis_through

class _AxisRoot:
    def __init__(self):
        self.sketch_list, self.axis_inputs = [], []
        root = self
        class Planes:
            def createInput(self):
                return types.SimpleNamespace(setByOffset=lambda plane, v: None)
            def add(self, inp):
                return types.SimpleNamespace(isLightBulbOn=True)
        class Sketches:
            def add(self, plane):
                sk = MockSketchObj()
                sk.modelToSketchSpace = lambda p: MockPoint3D(p.x, p.y, p.z)
                root.sketch_list.append(sk)
                return sk
        class Axes:
            def createInput(self):
                inp = types.SimpleNamespace()
                inp.setByTwoPoints = lambda a, b: setattr(inp, 'points', (a, b))
                root.axis_inputs.append(inp)
                return inp
            def add(self, inp):
                return types.SimpleNamespace(points=inp.points, isLightBulbOn=True)
        self.constructionPlanes, self.sketches, self.constructionAxes = Planes(), Sketches(), Axes()

mock_core.ValueInput = types.SimpleNamespace(createByString=lambda v: v)
_ar = _AxisRoot()
_axis = _axis_through(_ar, 'XY', lambda a, b: (a, b, 0), ['center_dist', 0], 'gear2_axis', dummy_ex, lambda v: 4.0 if v == 'center_dist' else dummy_cm(v))
assert len(_ar.sketch_list) == 2 and not _axis.isLightBulbOn
for _sk, _p in zip(_ar.sketch_list, _axis.points):
    assert _p in _sk.sketchPoints._pts and not _sk.isVisible
    assert _dim_exprs(_sk) == ['center_dist']                       # x driven by the parameter
    assert _kinds(_sk, 'horizontal_points')                         # y = 0: aligned with the origin
    assert not _p.isFixed

_pat = lambda **kw: {"parameters": {}, "timeline": [_sk_c, {"op": "extrude", "id": "t", "sketch": "s", "distance": 5},
    dict({"op": "circular_pattern", "feature": "t", "quantity": 4}, **kw)]}
_sk_c = {"op": "sketch", "id": "s", "plane": "xy", "entities": [{"type": "circle", "center": [40, 0], "diameter": 10}]}
validate(_pat(center=["center_dist", 0]))
_fails(_pat(center=[1, 2, 3]), 'center')

# Test 5f: profile = lines and three-point arcs sharing corners, every point placed, nothing fixed
class MockSKArc:
    def __init__(self, a, b, mid=None):  # Fusion may start an arc at either end; start at b to test matching
        self.startSketchPoint, self.endSketchPoint = MockSKPt(b.x, b.y), MockSKPt(a.x, a.y)
        self.isFixed = False
        self.geometry = types.SimpleNamespace(evaluator=types.SimpleNamespace(
            getParameterExtents=lambda: (True, 0.0, 1.0), getPointAtParameter=lambda t: (True, mid)))

def _add_arc(curves, a, mid, b):
    arc = MockSKArc(a, b, mid)
    curves.arcs_list.append(arc)
    return arc

MockSKCurves.sketchArcs = property(
    lambda self: types.SimpleNamespace(addByThreePoints=lambda a, m, b: _add_arc(self, a, m, b)))

sk5f = MockSketchObj()
sk5f.sketchCurves.arcs_list = []
_slot = {"type": "profile", "id": "slot", "start": [0, 0], "segments": [
    {"to": [40, 0]}, {"to": [40, 20], "through": [50, 10]}, {"to": [0, 20]}, {"to": [0, 0], "through": [-10, 10]}]}
_ents = {}
_draw(sk5f, _slot, dummy_ex, dummy_cm, dummy_pt, _ents)
_arcs = sk5f.sketchCurves.arcs_list
assert len(_arcs) == 2 and len(sk5f.sketchCurves.lines_list) == 2 and len(_ents['slot']) == 4
_l1, _l2 = sk5f.sketchCurves.lines_list
_co = [(c[1], c[2]) for c in _kinds(sk5f, 'coincident')]
assert (_arcs[0].endSketchPoint, _l1.endSketchPoint) in _co or (_arcs[0].startSketchPoint, _l1.endSketchPoint) in _co
assert _l2.startSketchPoint in (_arcs[0].startSketchPoint, _arcs[0].endSketchPoint)  # next line starts at the arc's end
assert any(b is _l1.startSketchPoint for _, b in _co)            # the closing arc meets the first corner
assert sum(1 for a, b in _co if b in _arcs) == 2                  # each arc's middle point is on it
assert len(_kinds(sk5f, 'horizontal')) == 2                       # both straight sides
assert all(not o.isFixed for o in sk5f.sketchCurves.lines_list + _arcs + sk5f.sketchPoints._pts)
validate({"parameters": {}, "timeline": [{"op": "sketch", "id": "s", "plane": "xy", "entities": [_slot]}]})
_fails({"parameters": {}, "timeline": [{"op": "sketch", "id": "s", "plane": "xy", "entities": [
    {"type": "profile", "start": [0, 0], "segments": [{"through": [1, 1]}]}]}]}, 'missing to')

# Test 5f2: spline entity, profile spline segments, and 3D mirror offset/target validation
from dsl import JSON_SCHEMA
_ent_enum = JSON_SCHEMA['properties']['timeline']['items']['properties']['entities']['items']['properties']['type']['enum']
assert 'spline' in _ent_enum and 'mirror' not in _ent_enum

sk5s = MockSketchObj()
_ents = {}
_draw(sk5s, {"type": "spline", "id": "sp1", "points": [[0, 0], [10, 15], [30, 5], [40, 0]], "closed": False},
      dummy_ex, dummy_cm, dummy_pt, _ents)
assert len(sk5s.sketchCurves.splines_list) == 1
_sp = sk5s.sketchCurves.splines_list[0]
assert _sp.isClosed is False and not _sp.isFixed
assert _sp.fitPoints.count == 4
assert _ents['sp1'] is _sp and _ents['sp1.start'] is _sp.startSketchPoint and _ents['sp1.end'] is _sp.endSketchPoint
assert len([d for d in sk5s.sketchDimensions.dims if d[0] == 'distance']) == 5  # origin coincident, end aligned y=0 -> 5 distance dims
assert _kinds(sk5s, 'horizontal_points') and _kinds(sk5s, 'coincident')

sk5c = MockSketchObj()
_ents = {}
_draw(sk5c, {"type": "spline", "id": "sp2", "points": [[0, 10], [20, 0], [0, -10], [-20, 0], [0, 10]], "closed": True},
      dummy_ex, dummy_cm, dummy_pt, _ents)
assert len(sk5c.sketchCurves.splines_list) == 1
_spc = sk5c.sketchCurves.splines_list[0]
assert _spc.isClosed is True and _spc.fitPoints.count == 4  # duplicate closing point dropped
assert _ents['sp2'] is _spc and 'sp2.start' not in _ents

_sv = lambda **kw: {"parameters": {}, "timeline": [{"op": "sketch", "id": "s", "plane": "xy",
                                                   "entities": [dict({"type": "spline"}, **kw)]}]}
validate(_sv(points=[[0, 0], [10, 10]]))
validate(_sv(points=[[0, 0], [10, 10], [20, 0]], closed=True))
_fails(_sv(points=[[0, 0]]), 'at least 2 points')
_fails(_sv(points=[[0, 0], [10, 10]], closed=True), 'at least 3 points')
_fails(_sv(points=[[0, 0], [10, 10]], closed='yes'), 'true or false')

# Profile mixing line, arc, and spline segments
sk5p = MockSketchObj()
sk5p.sketchCurves.arcs_list = []
_ents = {}
_foil = {"type": "profile", "id": "foil", "start": [0, 0], "segments": [
    {"to": [50, 0]},
    {"to": [40, 15], "through": [48, 8]},
    {"to": [0, 0], "spline": [[25, 18], [10, 10]]},
]}
_draw(sk5p, _foil, dummy_ex, dummy_cm, dummy_pt, _ents)
assert len(sk5p.sketchCurves.lines_list) == 1 and len(sk5p.sketchCurves.arcs_list) == 1 and len(sk5p.sketchCurves.splines_list) == 1
_fsp = sk5p.sketchCurves.splines_list[0]
assert _fsp.fitPoints.count == 4
assert _fsp.startSketchPoint in (sk5p.sketchCurves.arcs_list[0].startSketchPoint, sk5p.sketchCurves.arcs_list[0].endSketchPoint)
assert _fsp.endSketchPoint is sk5p.sketchCurves.lines_list[0].startSketchPoint
assert len([d for d in sk5p.sketchDimensions.dims if d[0] == 'distance']) == 9  # [50,0] x (1) + [40,15] (2) + [48,8] (2) + 2 spline pts (4)
validate({"parameters": {}, "timeline": [{"op": "sketch", "id": "s", "plane": "xy", "entities": [_foil]}]})
_fails({"parameters": {}, "timeline": [{"op": "sketch", "id": "s", "plane": "xy", "entities": [
    {"type": "profile", "start": [0, 0], "segments": [{"to": [10, 0], "spline": []}]}]}]}, 'non-empty list')
_fails({"parameters": {}, "timeline": [{"op": "sketch", "id": "s", "plane": "xy", "entities": [
    {"type": "profile", "start": [0, 0], "segments": [{"to": [10, 0], "through": [5, 5], "spline": [[3, 2]]}]}]}]},
       'both through and spline')

# 3D mirror with offset and target validation
validate({"parameters": {"off": "20 mm"}, "timeline": [
    {"op": "sketch", "id": "s", "plane": "xy", "entities": [{"type": "center_rectangle", "center": ["off", 0], "width": 10, "height": 10}]},
    {"op": "extrude", "id": "b", "sketch": "s", "distance": 10},
    {"op": "mirror", "target": "b", "plane": "yz", "offset": "off", "combine": True},
]})
validate({"parameters": {}, "timeline": [
    {"op": "sketch", "id": "s", "plane": "xy", "entities": [{"type": "circle", "center": [0, 0], "diameter": 10}]},
    {"op": "extrude", "id": "b", "sketch": "s", "distance": 10},
    {"op": "mirror", "plane": "top", "offset": 5},
]})
_fails({"parameters": {}, "timeline": [
    {"op": "sketch", "id": "s", "plane": "xy", "entities": [{"type": "circle", "center": [0, 0], "diameter": 10}]},
    {"op": "extrude", "id": "b", "sketch": "s", "distance": 10},
    {"op": "mirror", "plane": "all", "offset": 5},
]}, 'cannot be "all"')
_fails({"parameters": {}, "timeline": [
    {"op": "sketch", "id": "s", "plane": "xy", "entities": [{"type": "circle", "center": [0, 0], "diameter": 10}]},
    {"op": "extrude", "id": "b", "sketch": "s", "distance": 10},
    {"op": "mirror", "feature": "b", "target": "b", "plane": "yz"},
]}, 'either feature or target')

# 3D sketches ("plane": "3d") and loft feature
sk3d = MockSketchObj()
_ents3d = {}
_draw(sk3d, {"type": "spline", "id": "rail3d", "points": [[20, 0, 0], [18, 5, 25], [15, 0, 50]]},
      dummy_ex, dummy_cm, dummy_pt, _ents3d)
assert len(sk3d.sketchCurves.splines_list) == 1
assert round(sk3d.sketchCurves.splines_list[0].fitPoints.item(1).geometry.z, 3) == 2.5
assert len(sk3d.sketchDimensions.dims) == 0  # 3D coordinates are placed in 3D space without 2D plane dimensions

sk3d_poly = MockSketchObj()
_draw(sk3d_poly, {"type": "polyline", "id": "wire3d", "points": [[0, 0, 0], [10, 0, 20], [10, 30, 40]]},
      dummy_ex, dummy_cm, dummy_pt, {})
assert len(sk3d_poly.sketchCurves.lines_list) == 2
assert round(sk3d_poly.sketchCurves.lines_list[1].endSketchPoint.geometry.z, 3) == 4.0

_loft_dsl = {
    "parameters": {"base_w": "40 mm", "top_d": "20 mm", "loft_h": "50 mm", "mid_x": "16 mm"},
    "timeline": [
        {"op": "sketch", "id": "sec_bot", "plane": "xy", "entities": [
            {"type": "center_rectangle", "center": [0, 0], "width": "base_w", "height": "base_w"}]},
        {"op": "sketch", "id": "sec_top", "plane": "xy", "offset": "loft_h", "entities": [
            {"type": "circle", "center": [0, 0], "diameter": "top_d"}]},
        {"op": "sketch", "id": "guide_r", "plane": "3d", "entities": [
            {"type": "spline", "points": [["base_w / 2", 0, 0], ["mid_x", 0, "loft_h / 2"], ["top_d / 2", 0, "loft_h"]]}]},
        {"op": "loft", "id": "nozzle", "sketches": ["sec_bot", "sec_top"], "rails": ["guide_r"], "mode": "new_body"},
    ],
}
validate(_loft_dsl)
assert dsl_mod.placement_parameters(_loft_dsl) == {'base_w', 'mid_x', 'loft_h', 'top_d'}
_fails({"parameters": {}, "timeline": [
    {"op": "sketch", "id": "s3", "plane": "3d", "offset": "5 mm", "entities": [{"type": "line", "start": [0, 0, 0], "end": [1, 2, 3]}]},
]}, 'do not take an offset')
_fails({"parameters": {}, "timeline": [
    {"op": "sketch", "id": "s3", "plane": "3d", "entities": [{"type": "line", "start": [0, 0], "end": [1, 2]}]},
]}, '3D points [x, y, z]')
_fails({"parameters": {}, "timeline": [
    {"op": "sketch", "id": "s2", "plane": "xy", "entities": [{"type": "line", "start": [0, 0, 0], "end": [1, 2, 3]}]},
]}, 'require "plane": "3d"')
_fails({"parameters": {}, "timeline": [
    {"op": "sketch", "id": "s1", "plane": "xy", "entities": [{"type": "circle", "center": [0, 0], "diameter": 10}]},
    {"op": "loft", "sketches": ["s1"]},
]}, 'at least 2 sketch ids')
_fails({"parameters": {}, "timeline": [
    {"op": "sketch", "id": "s1", "plane": "xy", "entities": [{"type": "circle", "center": [0, 0], "diameter": 10}]},
    {"op": "sketch", "id": "s2", "plane": "xy", "offset": 20, "entities": [{"type": "circle", "center": [0, 0], "diameter": 5}]},
    {"op": "loft", "sketches": ["s1", "s2"], "rails": ["s1"], "centerline": "s2"},
]}, 'both rails and centerline')
_fails({"parameters": {}, "timeline": [
    {"op": "sketch", "id": "s1", "plane": "xy", "entities": [{"type": "circle", "center": [0, 0], "diameter": 10}]},
    {"op": "sketch", "id": "s2", "plane": "xy", "offset": 20, "entities": [{"type": "circle", "center": [0, 0], "diameter": 5}]},
    {"op": "loft", "sketches": ["s1", "ghost"]},
]}, "unknown section sketch 'ghost'")

# Test 5f3: assemblies. Components have their own timelines (own sketch ids); instances place copies
import copy as _copy
_part = lambda size: [
    {"op": "sketch", "id": "base_sk", "plane": "xy",
     "entities": [{"type": "center_rectangle", "center": [0, 0], "width": size, "height": size}]},
    {"op": "extrude", "id": "base", "sketch": "base_sk", "distance": size, "mode": "new_body"}]
_asm = {"parameters": {"leg": "40 mm", "top": "300 mm", "half": "top / 2 - leg", "turn": "90 deg"},
        "timeline": [],
        "components": [{"id": "leg", "name": "Leg", "timeline": _part("leg")},
                       {"id": "top", "timeline": _part("top")}],   # same sketch id in both: fine
        "instances": [{"component": "leg", "id": "leg_a", "position": ["half", "half", 0]},
                      {"component": "leg", "position": ["-half", 0, 0], "rotate": [{"axis": "z", "angle": "turn"}]}]}
validate(_copy.deepcopy(_asm))
_bad = lambda **kw: dict(_copy.deepcopy(_asm), **kw)
_fails(_bad(components=[]), 'components must be a non-empty list')
_fails(_bad(components=[{"id": "leg", "timeline": _part("leg")}, {"id": "leg", "timeline": _part("leg")}]),
       'duplicate component id')
_fails(_bad(components=[{"id": "leg", "timeline": []}]), 'components[0]: timeline must be a non-empty list')
_fails(_bad(components=[{"id": "leg", "timeline": [{"op": "extrude", "sketch": "nope", "distance": 1}]}]),
       'components[0].timeline[0]')
_fails(_bad(instances=[{"component": "shelf"}]), "component 'shelf' is not in components")
_fails(_bad(instances=[{"component": "leg", "position": [0, 0]}]), 'position must be [x, y, z]')
_fails(_bad(instances=[{"component": "leg", "rotate": [{"axis": "w", "angle": 90}]}]), 'rotate must be a list')
_fails(_bad(instances=[{"component": "leg", "id": "a"}, {"component": "leg", "id": "a"}]), 'duplicate instance id')
_fails({"parameters": {}, "timeline": _part(10), "instances": [{"component": "leg"}]}, 'instances need components')
_fails({"parameters": {}, "timeline": []}, 'timeline must be a non-empty list')
_js = JSON_SCHEMA['properties']
assert _js['components']['items']['properties']['timeline'] is _js['timeline'] and 'rotate' in _js['instances']['items']['properties']
assert 'ASSEMBLIES' in llm.SYSTEM and '"instances"' in llm.SYSTEM

# Shapes expand inside components too; their parameters are shared, so two shape ids can't clash
_rail = {"op": "tslot_profile", "id": "rail", "series": "2020", "length": 100}
_x = dsl_mod.expand_shapes({"parameters": {}, "timeline": [], "components": [{"id": "r", "timeline": [_rail]}]})
assert 'rail_slot' in _x['parameters'] and all(s['op'] != 'tslot_profile' for s in _x['components'][0]['timeline'])
validate({"parameters": {}, "timeline": [], "components": [{"id": "r", "timeline": [_rail]}]})
_fails({"parameters": {}, "timeline": [], "components": [{"id": "a", "timeline": [_rail]}, {"id": "b", "timeline": [_rail]}]},
       'components[1].timeline[0] (tslot_profile): parameters')

# Renamed parameters (they already exist in the design) are renamed in components and positions too
_r = dsl_mod.disambiguate_parameters(_copy.deepcopy(_asm), {'leg'})
assert _r['components'][0]['timeline'][0]['entities'][0]['width'].startswith('part2_leg')
assert _r['instances'][0]['position'][0] == 'part2_half' and _r['instances'][1]['rotate'][0]['angle'] == 'part2_turn'
assert _r['instances'][0]['component'] == 'leg' and _r['components'][0]['id'] == 'leg'

# The parameters that move copies, directly or through other parameters
assert dsl_mod.placement_parameters(_asm) == {'half', 'top', 'leg', 'turn'}
assert dsl_mod.placement_parameters(dict(_asm, instances=[{"component": "top"}])) == set()

# Placement: turns about the world axes in order, then the position
_turns, _pos = dsl_mod._placement(_asm['instances'][1], lambda v: f'L({v})', lambda a: f'A({a})')
assert _turns == [('z', 'A(turn)')] and _pos == ('L(-half)', 'L(0)', 'L(0)')
assert dsl_mod._placement({"component": "x"}, str, str) == ([], ('0', '0', '0'))

# Occurrences: the first instance makes the component, the others are copies of it
class _Occs:
    def __init__(self):
        self.made = []

    def addNewComponent(self, m):
        o = SimpleNamespace(component=SimpleNamespace(name=None), name=None, entityToken=f'occ{len(self.made)}', m=m)
        self.made.append(('new', o))
        return o

    def addExistingComponent(self, comp, m):
        o = SimpleNamespace(component=comp, name=None, entityToken=f'occ{len(self.made)}', m=m)
        self.made.append(('copy', o))
        return o

from types import SimpleNamespace
_parent = SimpleNamespace(occurrences=_Occs())
_made, _occs = dsl_mod._add_occurrences(_parent, _asm['components'], _asm['instances'],
                                         lambda inst: inst.get('position'))
assert [k for k, _ in _parent.occurrences.made] == ['new', 'copy', 'new']
_legs = [o for _, o in _parent.occurrences.made[:2]]
assert _legs[0].component is _legs[1].component and _legs[0].component.name == 'Leg' and _legs[0].name == 'leg_a'
assert _legs[1].m == ['-half', 0, 0] and _parent.occurrences.made[2][1].m is None   # no instances: where modeled
assert _made[1][1].name == 'top' and [c['id'] for c, _ in _made] == ['leg', 'top'] and len(_occs) == 3

# Angle parameters: by name, or deg/rad in something that isn't a length
from dsl import _is_angle_param
assert _is_angle_param('draft_angle', '5', False)
assert _is_angle_param('tilt', '5 deg', False)
assert not _is_angle_param('gear_base_r', 'gear_pitch_r * cos(20 deg)', True)
assert not _is_angle_param('gear_radius', '10 mm', True)
assert not _is_angle_param('angle_t', '2 mm', True)                    # a rack angle's thickness
assert not _is_angle_param('angle_back', 'angle_face + angle_t', True)  # works out as a length
assert _is_angle_param('tilt_angle', 'base_angle * 2', False)           # doesn't: an angle
assert _is_angle_param('cone_angle', '30 deg', False)

# Test 5g: Shape plugins. The core names none of them; a shape step expands into plain DSL
import math
import shapes as shape_registry
_ops = [s.op for s in shape_registry.get_all_shapes()]
assert 'spur_gear' in _ops
for _f in ('dsl.py', 'llm.py', 'VibeShaper.py', 'bom.py', 'shapes/__init__.py', 'shapes/base.py', 'shapes/_json.py',
           'features/__init__.py', 'features/base.py', 'features/entities/__init__.py', 'features/entities/base.py'):
    _src = (_HERE / _f).read_text(encoding='utf-8')
    for _op in _ops:
        assert not _re.search(rf'\b{_re.escape(_op)}\b', _src), f'{_f} mentions the shape {_op!r}'
_step_props = dsl_mod.JSON_SCHEMA['properties']['timeline']['items']['properties']
assert set(_ops) <= set(_step_props['op']['enum']) and 'teeth' in _step_props
assert 'spur_gear' in llm.SYSTEM

_gears = {"parameters": {"gear_module": "2 mm", "gear1_teeth": "15", "gear2_teeth": "26", "gear_thick": "8 mm"},
          "timeline": [
              {"op": "spur_gear", "id": "gear1", "module": "gear_module", "teeth": "gear1_teeth",
               "thickness": "gear_thick", "bore": "8 mm"},
              {"op": "spur_gear", "id": "gear2", "module": "gear_module", "teeth": "gear2_teeth",
               "thickness": "gear_thick", "center": ["gear_module * (gear1_teeth + gear2_teeth) / 2", 0],
               "rotate": "180 deg / gear2_teeth"},
              {"op": "fillet", "radius": "0.5 mm", "edges": {"feature": "gear2", "at": "top"}}]}
validate(_gears)
_x = dsl_mod.expand_shapes(_gears)
assert _gears['timeline'][0]['op'] == 'spur_gear'                 # the original is left as written
assert dsl_mod.expand_shapes(_x) is _x                            # nothing left to expand
_by_id = {s.get('id'): s for s in _x['timeline']}
assert _by_id['gear2']['op'] == 'circular_pattern' and _by_id['gear2']['quantity'] == 'gear2_teeth'
assert _by_id['gear2']['center'] == ["gear_module * (gear1_teeth + gear2_teeth) / 2", 0]
assert _by_id['gear1_bore']['mode'] == 'cut' and 'gear2_bore' not in _by_id
assert _by_id['gear2_tooth']['mode'] == 'join' and _x['timeline'][-1]['op'] == 'fillet'


def _eval_params(params):
    """Evaluate the generated formulas in plain Python (radians, mm)."""
    vals, env = {}, {'cos': math.cos, 'sin': math.sin, 'tan': math.tan, 'acos': math.acos, 'abs': abs,
                       'floor': math.floor, 'sqrt': math.sqrt}

    def ev(x):
        x = _re.sub(r'(\d+(?:\.\d+)?)\s*deg', r'(\1*%r)' % (math.pi / 180), str(x))
        x = _re.sub(r'(\d+(?:\.\d+)?)\s*(mm|rad)\b', r'\1', x)
        return eval(x, env, vals)
    for k, v in params.items():
        vals[k] = ev(v)
    return vals, ev


# The tooth's points really lie on the involute
_vals, _ev = _eval_params(_x['parameters'])
for _gid, _z in (('gear1', 15), ('gear2', 26)):
    _m, _pa = 2.0, math.radians(20)
    _rb = _m * _z / 2 * math.cos(_pa)
    _inv = lambda a: math.tan(a) - a
    _true = lambda r: math.pi / (2 * _z) + _inv(_pa) - _inv(math.acos(_rb / r))
    assert abs(_vals[f'{_gid}_tip_angle'] - _true(_m * _z / 2 + _m)) < 1e-9
    assert abs(_vals[f'{_gid}_flank_angle'] - _true(max(_rb, _m * _z / 2 - 1.25 * _m) + 0.001)) < 1e-6
    _prof = _by_id[f'{_gid}_tooth_sk']['entities'][0]
    _cx = _ev(_prof['start'][0])
    _rot = _vals[f'{_gid}_rotate_angle']
    _px, _py = (_ev(c) for c in _prof['segments'][1]['through'])  # flank point on the pitch circle
    assert abs(math.hypot(_px - _cx, _py) - _m * _z / 2) < 1e-9
    assert abs(abs(math.atan2(_py, _px - _cx) - _rot) * _m * _z / 2 - math.pi * _m / 4) < 1e-9  # half a tooth
assert abs(_vals['gear2_rotate_angle'] - math.pi / 26) < 1e-12

_g = lambda **kw: {"parameters": {}, "timeline": [dict({"op": "spur_gear", "id": "g", "module": 2, "teeth": 20,
                                                        "thickness": 5}, **kw)]}
validate(_g())
_fails(_g(teeth=6), 'teeth')
_fails(_g(id='my gear'), 'snake_case')
_fails(_g(mode='cut'), 'mode')
_fails({"parameters": {"g_pitch_r": "1 mm"}, "timeline": _g()['timeline']}, 'already exist')
_fails({"parameters": {}, "timeline": [{"op": "spur_gear", "id": "g", "module": 2, "thickness": 5}]}, 'missing teeth')

# Helical & herringbone gear expansion, meshing pitch-arc parity, and validation
_hel = _g(helix_angle='25 deg', thickness='12 mm', offset='4 mm', bore='8 mm')
validate(_hel)
_hel_x = dsl_mod.expand_shapes(_hel)
_hel_by = {s.get('id'): s for s in _hel_x['timeline']}
assert _hel_by['g_tooth']['op'] == 'loft' and len(_hel_by['g_tooth']['sketches']) == 5
assert _hel_by['g']['op'] == 'circular_pattern' and _hel_by['g']['feature'] == 'g_tooth'
assert '4 mm' in _hel_by['g_tooth_sk_2']['offset'] and '0.5' in _hel_by['g_tooth_sk_2']['offset']
_hel_vals, _ = _eval_params(_hel_x['parameters'])
_expected_twist = 12.0 * math.tan(math.radians(25.0)) / 20.0
assert abs(_hel_vals['g_twist_angle'] - _expected_twist) < 1e-9

_hb_pair = {
    'parameters': {'gm': '2 mm', 'z1': '15', 'z2': '26', 'gt': '14 mm', 'ha': '25 deg'},
    'timeline': [
        {'op': 'spur_gear', 'id': 'hb1', 'module': 'gm', 'teeth': 'z1', 'thickness': 'gt',
         'helix_angle': 'ha', 'herringbone': True, 'bore': '6 mm'},
        {'op': 'spur_gear', 'id': 'hb2', 'module': 'gm', 'teeth': 'z2', 'thickness': 'gt',
         'helix_angle': '-ha', 'herringbone': True, 'center': ['gm * (z1 + z2) / 2', 0],
         'rotate': '180 deg / z2', 'bore': '8 mm'},
    ],
}
validate(_hb_pair)
_hb_x = dsl_mod.expand_shapes(_hb_pair)
_hb_by = {s.get('id'): s for s in _hb_x['timeline']}
assert _hb_by['hb1_tooth_lo']['op'] == 'loft' and _hb_by['hb1_tooth_lo']['sketches'] == ['hb1_tooth_sk_0', 'hb1_tooth_sk_1', 'hb1_tooth_sk_2']
assert _hb_by['hb1_tooth_hi']['op'] == 'loft' and _hb_by['hb1_tooth_hi']['sketches'] == ['hb1_tooth_sk_2', 'hb1_tooth_sk_3', 'hb1_tooth_sk_4']
assert _hb_by['hb1']['op'] == 'circular_pattern' and _hb_by['hb1']['features'] == ['hb1_tooth_lo', 'hb1_tooth_hi']
_hb_vals, _ = _eval_params(_hb_x['parameters'])
# Meshing conjugate check: equal pitch-circle arc shift at midplane (opposite twist signs)
_arc1 = _hb_vals['hb1_pitch_r'] * (0.5 * _hb_vals['hb1_twist_angle'])
_arc2 = _hb_vals['hb2_pitch_r'] * (0.5 * _hb_vals['hb2_twist_angle'])
assert abs(_arc1 + _arc2) < 1e-9 and abs(_arc1 - 7.0 * math.tan(math.radians(25.0))) < 1e-9
# Top slice of herringbone returns to exact 0 twist (matching bottom slice)
assert _hb_by['hb1_tooth_sk_0']['entities'][0]['segments'][2]['through'] == _hb_by['hb1_tooth_sk_4']['entities'][0]['segments'][2]['through']

_fails(_g(herringbone=True), 'non-zero helix_angle')
_fails(_g(herringbone=True, helix_angle='0 deg'), 'non-zero helix_angle')
_fails(_g(helix_angle='55 deg'), 'within')
_fails(_g(herringbone='yes', helix_angle='20 deg'), 'true or false')

_sk1 = {"op": "sketch", "id": "s", "plane": "xy", "entities": [{"type": "circle", "center": [0, 0], "diameter": 10}]}

# Edges lying in a sketch's plane ("on"): the rim where a hole meets the face it was sketched on
class _V:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z

class _OnEdge:
    def __init__(self, z, circle=True):
        self.pointOnEdge = _V(1, 0, z)
        self.startVertex = types.SimpleNamespace(geometry=_V(1, 0, z))
        self.endVertex = self.startVertex
        self.geometry = types.SimpleNamespace(curveType=2 if circle else 1, center=_V(0, 0, z))
        self.faces = MockEdgeCollection([])

from features._helpers import edge_on_sketch_plane as _edge_on_sketch_plane
_top_sk = types.SimpleNamespace(origin=_V(0, 0, 0.5), xDirection=_V(1, 0, 0), yDirection=_V(0, 1, 0))
_rim_top, _rim_bottom = _OnEdge(0.5), _OnEdge(0.0)
assert _edge_on_sketch_plane(_rim_top, _top_sk) and not _edge_on_sketch_plane(_rim_bottom, _top_sk)
_side_sk = types.SimpleNamespace(origin=_V(1, 0, 0), xDirection=_V(0, 1, 0), yDirection=_V(0, 0, 1))  # the x = 1 plane
assert _edge_on_sketch_plane(_rim_top, _side_sk) is False  # its center is off that plane
_hole_face = _FFace([_rim_top, _rim_bottom])
assert _select_edges(any_body, {'feature': 'h', 'on': 'top_sk'}, {'h': _Feat([_hole_face])},
                     {'top_sk': _top_sk}) == [_rim_top]
_fails({"parameters": {}, "timeline": [_sk1, {"op": "extrude", "id": "e", "sketch": "s", "distance": 5},
                                       {"op": "chamfer", "distance": 1, "edges": {"feature": "e", "on": "nope"}}]},
       'edges.on')

# linear_pattern in two directions
_lp = lambda **kw: {"parameters": {}, "timeline": [_sk1, {"op": "extrude", "id": "e", "sketch": "s", "distance": 5},
                                                   dict({"op": "linear_pattern", "feature": "e", "direction": "x",
                                                         "distance": 10, "quantity": 3}, **kw)]}
validate(_lp(direction2="y", quantity2=2, distance2=8))
_fails(_lp(direction2="x", quantity2=2, distance2=8), 'direction2')
_fails(_lp(direction2="y"), 'missing quantity2')
assert 'direction2' in _step_props and 'on' in _step_props['edges']['anyOf'][1]['properties']


def _shape(op, **kw):
    return {"parameters": {}, "timeline": [dict({"op": op}, **kw)]}


def _expand(op, **kw):
    d = _shape(op, **kw)
    validate(d)
    x = dsl_mod.expand_shapes(d)
    return x, {s.get('id'): s for s in x['timeline']}, _eval_params(x['parameters'])


for _op in ('bolt_hole', 'vent_grid', 'tslot_profile'):
    assert _op in _ops and _op in llm.SYSTEM

# Bolt holes: ISO sizes, pockets from the entry face in the hole's direction
_corners = [["-hole_off", "-hole_off"], ["hole_off", "hole_off"]]
_x, _by, (_v, _ev) = _expand('bolt_hole', id='b', size='M5', plane='xy', offset='9 mm', depth='-9 mm',
                             head='nut_trap', points=[[-17.5, -17.5], [17.5, 17.5]])
assert _x['parameters']['b_hole_d'] == '5.5 mm'
assert abs(_v['b_nut_af'] - 8.6) < 1e-9 and abs(_v['b_nut_depth'] - 5.0) < 1e-9  # 8 + 2 x 0.3, 4.7 + 0.3
assert _by['b']['mode'] == 'cut' and _by['b']['distance'] == 'b_depth'
assert abs(_ev(_by['b_nut']['distance']) + 5.0) < 1e-9                 # same way as the hole: down
assert len(_by['b_sk']['entities']) == 2 and _by['b_nut_sk']['entities'][0]['sides'] == 6
assert _by['b_sk']['offset'] == '9 mm'
_x, _by, (_v, _ev) = _expand('bolt_hole', id='c', size='M3', depth=6, head='counterbore', fit='close',
                             tolerance=0.2, center=[0, 0])
assert _x['parameters']['c_hole_d'] == '3.2 mm' and abs(_v['c_head_d'] - 5.9) < 1e-9
assert abs(_ev(_by['c_head']['distance']) - 3.2) < 1e-9                 # 3 + 0.2, up like the hole
_x, _by, (_v, _ev) = _expand('bolt_hole', id='k', size='M4', depth=-5, head='countersink')
_ch = _by['k_head']
assert _ch['op'] == 'chamfer' and _ch['edges'] == {'feature': 'k', 'type': 'circle', 'on': 'k_sk'}
assert abs(_ev(_ch['distance']) - (8.96 + 0.6 - 4.5) / 2) < 1e-9  # a 90 degree cone out to the head
_x, _by, _ = _expand('bolt_hole', id='p', size='M6', depth=-5)
assert set(_by) == {'p_sk', 'p'}
_fails(_shape('bolt_hole', id='b', size='M7', depth=5), 'size must be')
_fails(_shape('bolt_hole', id='b', size='M5', depth=5, head='cap'), 'head must be')
_fails(_shape('bolt_hole', id='b', size='M5', depth=0), 'depth')
_fails(_shape('bolt_hole', id='b', size='M5', depth=5, points=[]), 'points')

# Vent grids: the counts are formulas, the patterns start in the corner and fill the area
_x, _by, (_v, _ev) = _expand('vent_grid', id='v', width=60, height=40, size=5, wall=1, layout='grid', depth=-2)
assert _v['v_count_a'] == 10 and _v['v_count_b'] == 6       # floor((60 - 5) / 6) + 1, floor((40 - 5) / 6) + 1
_pat = _by['v']
assert _pat['op'] == 'linear_pattern' and _pat['feature'] == 'v_hole'
assert (_pat['direction'], _pat['direction2']) == ('x', 'y') and _pat['quantity'] == 'v_count_a'
_c = [_ev(c) for c in _by['v_hole_sk']['entities'][0]['center']]
assert abs(_c[0] - -27) < 1e-9 and abs(_c[1] - -15) < 1e-9  # centered: -(10 - 1) * 6 / 2, -(6 - 1) * 6 / 2
assert _by['v_hole']['distance'] == -2
_x, _by, (_v, _ev) = _expand('vent_grid', id='h', plane='xz', center=[10, 5], width=50, height=30,
                             hole='hexagon', size=5, wall=1.5, depth=3)
assert _by['h_hole_sk']['entities'][0]['type'] == 'regular_polygon' and _by['h']['feature'] == 'h_hole2'
assert (_by['h']['direction'], _by['h']['direction2']) == ('x', 'z')
assert _ev(_by['h']['quantity']) == _v['h_count_a'] - 1 and _ev(_by['h']['quantity2']) == _v['h_count_b'] - 1
_a1 = [_ev(c) for c in _by['h_hole_sk']['entities'][0]['center']]
_b1 = [_ev(c) for c in _by['h_hole2_sk']['entities'][0]['center']]
assert abs(math.hypot(_b1[0] - _a1[0], _b1[1] - _a1[1]) - 6.5) < 1e-9  # honeycomb: every neighbor 5 + 1.5 away
_last = [_a1[0] + (_v['h_count_a'] - 1) * _v['h_pitch_a'], _a1[1] + (_v['h_count_b'] - 1) * _v['h_pitch_b']]
assert abs((_a1[0] + _last[0]) / 2 - 10) < 1e-9 and abs((_a1[1] + _last[1]) / 2 - 5) < 1e-9
assert _last[0] + _v['h_ext_a'] / 2 <= 10 + 25 and _last[1] + 2.5 <= 5 + 15  # the holes stay inside the area
_x, _by, (_v, _ev) = _expand('vent_grid', id='s', width=80, height=30, hole='slot', size=4, length=20, depth=-2,
                             columns=6)
_slot = _by['s_hole_sk']['entities'][0]
assert _slot['type'] == 'profile' and sum('through' in g for g in _slot['segments']) == 2
assert _v['s_count_a'] == 6 and _v['s_count_b'] == 1
_ys = [_ev(p[1]) for p in [_slot['start']] + [g['to'] for g in _slot['segments']]]
assert abs(max(_ys) - min(_ys) - 16) < 1e-9                   # straight part: 20 - 4
_fails(_shape('vent_grid', id='v', width=5, height=40, size=5, depth=-2), 'at least 2 x 2')
_fails(_shape('vent_grid', id='v', width=60, height=40, size=5, depth=-2, hole='slot'), 'length')
_fails(_shape('vent_grid', id='v', width=60, height=40, size=5, length=4, depth=-2, hole='slot'), 'more than its width')
_fails(_shape('vent_grid', id='v', width=60, height=40, size=5, depth=-2, rows=0), 'rows')


# A join, cut or intersect changes only its own component's bodies, never a part placed against it
import features._helpers as _feat_helpers
_own = lambda bodies, mode: _feat_helpers.own_bodies(SimpleNamespace(), SimpleNamespace(bRepBodies=_FakeBodies(bodies)),
                                                     mode)
class _FakeBodies:
    def __init__(self, items):
        self.items, self.count = items, len(items)
    def item(self, k):
        return self.items[k]
assert _own(['rail_bar'], 'cut').participantBodies == ['rail_bar']
assert _own(['a', 'b'], 'join').participantBodies == ['a', 'b'] and _own(['a'], 'intersect').participantBodies == ['a']
assert not hasattr(_own(['a'], 'new_body'), 'participantBodies')
assert not hasattr(_own([], 'cut'), 'participantBodies')            # nothing of its own yet: leave Fusion's default
_feat_src = '\n'.join(
    p.read_text(encoding='utf-8') for p in (_HERE / 'features').glob('*.py')
    if p.name != 'base.py' and not p.name.startswith('_')
)
for _call in ('feats.createInput', 'revolves.createInput', 'sweeps.createInput(prof_arg', 'sweeps.createInput(prof,', 'lofts.createInput'):
    assert f'h.own_bodies({_call}' in _feat_src, _call                 # every feature that can cut is limited

# Bill of materials: expressions are evaluated without Fusion
import bom as bom_mod
_bev = bom_mod.Evaluator({'a': '10 mm', 'b': 'a * 2 + 1 cm', 'n': '4', 'ang': '90 deg', 'loop': 'loop + 1'})
assert _bev('b') == 30 and _bev('2 m') == 2000 and _bev('1 in') == 25.4 and _bev(7) == 7
assert _bev('n ^ 2') == 16 and _bev('floor(a / 3 mm)') == 3 and abs(_bev('sin(ang)') - 1) < 1e-12
assert _bev('max(a, 12 mm) + abs(-1)') == 13 and _bev('-a') == -10
for _bad, _words in (('nope + 1', "'nope'"), ('loop', 'depends on itself'), ('__import__("os")', 'cannot evaluate'),
                     ('a +', 'cannot read')):
    try:
        _bev(_bad)
        assert False, _bad
    except ValueError as err:
        assert _words in str(err), str(err)


def _bom(d):
    return {(r['Category'], r['Item']): r for r in bom_mod.collect(d)}


_plate = lambda **kw: dict({"id": "plate", "name": "Plate", "material": "PETG", "timeline": [
    {"op": "sketch", "id": "s", "plane": "xy", "entities": [{"type": "center_rectangle", "center": [0, 0],
                                                             "width": 60, "height": 40}]},
    {"op": "extrude", "id": "e", "sketch": "s", "distance": "t", "mode": "new_body"},
    {"op": "bolt_hole", "id": "h", "size": "M5", "offset": "t", "depth": "-t", "points": [[-20, 0], [20, 0]],
     "screw": {"length": "t + 5.5 mm", "nut": "t_nut_20", "washer": True}},
    {"op": "linear_pattern", "feature": "h", "direction": "x", "distance": 5, "quantity": 2,
     "direction2": "y", "quantity2": 3, "distance2": 5}]}, **kw)
_asm = {"parameters": {"t": "6 mm", "post_h": "200 mm", "travel": "200 mm"}, "timeline": [],
        "components": [_plate(),
                       {"id": "post", "name": "Post", "timeline": [
                           {"op": "tslot_profile", "id": "p", "series": "2040", "length": "-post_h"}]},
                       {"id": "beam", "name": "Beam", "timeline": [
                           {"op": "tslot_profile", "id": "bp", "series": "2040", "length": "post_h"}],
                        "bom": [{"category": "Fasteners", "item": "M5 T-nut for 20-series slot (6 mm)", "qty": 2}]}],
        "instances": [{"component": "plate"}, {"component": "plate"}, {"component": "post"}],
        "bom": [{"category": "Wiring", "item": "4-core cable", "qty": "travel + 400 mm", "unit": "m", "round": 0.5},
                {"category": "Wiring", "item": "Heat-shrink", "qty": 1.5, "unit": "m", "note": "3 mm"},
                {"category": "Electronics", "item": "24 V supply", "link": "https://example.com/psu"}]}
_b = _bom(_asm)
# 2 holes x 6 pattern copies x 2 plates; 6 + 5.5 = 11.5 mm rounds up to the 12 mm stock screw
assert _b[('Fasteners', 'M5x12 socket head cap screw (ISO 4762)')]['Qty'] == 24
assert _b[('Fasteners', 'M5 washer (ISO 7089)')]['Qty'] == 24
assert _b[('Fasteners', 'M5 T-nut for 20-series slot (6 mm)')]['Qty'] == 26  # a component's own item adds to it
_ext = _b[('Frame', '2040 aluminium T-slot extrusion, cut to 200 mm')]
assert _ext['Qty'] == 2 and _ext['Unit'] == 'pcs'                     # post (signed length) + beam: one line
assert _b[('Wiring', '4-core cable')]['Qty'] == 1.0 and _b[('Wiring', '4-core cable')]['Unit'] == 'm'  # 0.6 -> 1
assert _b[('Wiring', 'Heat-shrink')]['Qty'] == 1.5                    # a plain number is in the item's unit
assert _b[('Electronics', '24 V supply')]['Link'] == 'https://example.com/psu'
assert _b[('Made', 'Plate')]['Qty'] == 2 and _b[('Made', 'Plate')]['Note'] == 'PETG'
assert ('Made', 'Post') not in _b and ('Made', 'Beam') not in _b      # a bought extrusion isn't made
_rows = bom_mod.collect(_asm)
assert [r['Category'] for r in _rows][-1] == 'Made' and _rows[0]['Category'] == 'Electronics'
_csv = bom_mod.to_csv(_rows)
assert _csv.splitlines()[0] == 'Category,Item,Qty,Unit,Note,Link' and ',24,pcs,' in _csv
_single = {"name": "Bracket", "parameters": {"t": "6 mm"}, "timeline": _plate()['timeline']}
assert _bom(_single)[('Made', 'Bracket')]['Qty'] == 1
assert _bom(_single)[('Fasteners', 'M5x12 socket head cap screw (ISO 4762)')]['Qty'] == 12
_bom_dir = pathlib.Path(tempfile.mkdtemp())
(_bom_dir / 'd.json').write_text(json.dumps(_asm))
assert bom_mod.main(['bom.py', str(_bom_dir / 'd.json'), str(_bom_dir / 'd.csv')]) == 0
assert (_bom_dir / 'd.csv').read_text(encoding='utf-8-sig') == _csv
try:
    bom_mod.collect(dict(_asm, bom=[{"category": "X", "item": "Rod {length}", "length": "5 m", "stock": [1000]}]))
    assert False
except ValueError as err:
    assert 'longer than any stock length' in str(err), str(err)

# The bom keys are checked like the rest of the design
_bad_bom = lambda items: dict(_asm, bom=items)
_fails(_bad_bom([{"item": "x"}]), 'missing category')
_fails(_bad_bom([{"category": "X", "item": "x", "price": 3}]), 'unknown keys')
_fails(_bad_bom([{"category": "X", "item": "Rod {length}"}]), 'no length')
_fails(_bad_bom([{"category": "X", "item": "x", "length": 5, "stock": [0]}]), 'stock')
_fails(_bad_bom([{"category": "X", "item": "x", "stock": [100]}]), 'stock needs a length')
_fails(_bad_bom([{"category": "X", "item": "x", "whole": "yes"}]), 'whole')
_fails(_bad_bom([{"category": "X", "item": "x", "round": 0}]), 'round')
_fails(_bad_bom({"category": "X"}), 'must be a list')
_fails(dict(_asm, components=[_plate(material="")]), 'material')
_fails(dict(_asm, components=[_plate(bom=[{"category": "X"}])]), 'components[0].bom[0]: missing item')
assert 'bom' in dsl_mod.JSON_SCHEMA['properties'] and 'bom' in \
    dsl_mod.JSON_SCHEMA['properties']['components']['items']['properties']

# Bolt hole screws: defaults follow the hole's head; bad screws are refused
_sb = lambda **kw: shape_registry.get_shape('bolt_hole').bom(dict({"id": "b", "size": "M3", "depth": 5}, **kw))
assert _sb() == []
assert [i['item'] for i in _sb(head='countersink', screw={"length": 10})] == \
    ['M3x{length_mm} countersunk screw (ISO 10642)']
assert [i['item'] for i in _sb(head='nut_trap', screw={"length": 10}, points=[[0, 0], [5, 0], [9, 0]])] == \
    ['M3x{length_mm} socket head cap screw (ISO 4762)', 'M3 hex nut (ISO 4032)']
assert _sb(head='nut_trap', screw={"length": 10, "nut": "none"})[0]['qty'] == 1 and \
    len(_sb(head='nut_trap', screw={"length": 10, "nut": "none"})) == 1
_fails(_shape('bolt_hole', id='b', size='M5', depth=5, screw={}), 'screw must be an object with a length')
_fails(_shape('bolt_hole', id='b', size='M5', depth=5, screw={"length": 8, "head": "hex"}), 'screw head')
_fails(_shape('bolt_hole', id='b', size='M5', depth=5, screw={"length": 8, "nut": "wing"}), 'screw nut')
_fails(_shape('bolt_hole', id='b', size='M5', depth=5, screw={"length": 8, "thread": 1}), 'unknown screw keys')

# Bought parts: each is its own whole bill-of-materials item, and expands into plain steps
_PARTS = {'nema_motor': dict(size='17', length=40), 'linear_rail': dict(series='MGN12', length=300),
          'rail_carriage': dict(series='MGN12'), 'lead_screw': dict(length=290), 'lead_nut': {},
          'pillow_block': {}, 'shaft_coupler': {}, 'spindle': {}}
for _op, _kw in _PARTS.items():
    assert _op in _ops and _op in llm.SYSTEM, _op
    _sh = shape_registry.get_shape(_op)
    _items = _sh.bom(dict(_kw, id='q', note='from seller A'))
    dsl_mod.check_bom(_items, _op)
    assert len(_items) == 1 and _items[0]['whole'] is True and _items[0]['note'] == 'from seller A', _op
    _x, _by, _ = _expand(_op, id='q', **_kw)
    assert _x['timeline'][-1]['id'] == 'q' and _x['timeline'][1]['mode'] == 'new_body', _op
    assert not any(shape_registry.get_shape(s['op']) for s in _x['timeline']), _op
    assert all(k.startswith('q_') for k in _x['parameters']), _op
    _fails(_shape(_op, id='bad id', **_kw), 'snake_case')
    _fails(_shape(_op, id='q', note=3, **_kw), 'note')

_m = _shape('nema_motor', id='m', size=17, length='motor_len')  # a number size works too
_m['parameters'] = {'motor_len': '48 mm'}
validate(_m)
assert dsl_mod.expand_shapes(_m)['parameters']['m_length'] == '(motor_len)'
_x, _by, (_v, _ev) = _expand('nema_motor', id='m', size='17', length=40)
assert _v['m_pitch'] == 31.0
assert _by['m_corners']['edges'] == 'vertical' and _by['m_corners']['distance'] == 'm_corner'
assert _by['m_socket_sk']['plane'] == 'xz' and _ev(_by['m_socket']['distance']) < _v['m_plug_out']
_plug_y = _ev(_by['m_plug_sk']['entities'][0]['center'][1])
assert abs(_plug_y + _ev(_by['m_plug_sk']['entities'][0]['height']) / 2 - (-42.3 / 2 + 1)) < 1e-9  # 1 mm into the body
assert {(_ev(c['center'][0]), _ev(c['center'][1])) for c in _by['m_hole_sk']['entities']} == \
    {(15.5, 15.5), (15.5, -15.5), (-15.5, 15.5), (-15.5, -15.5)}
_fails(_shape('nema_motor', id='m', size='19', length=40), 'size must be')
_fails(_shape('nema_motor', id='m', size='17', length=-40), 'length must be more than 0')
_x, _by, (_v, _ev) = _expand('linear_rail', id='r', series='MGN12', length=300)
assert _v['r_count'] == 12 and _v['r_start'] == 12.5                # holes centered: (300 - 11 x 25) / 2
assert _by['r']['op'] == 'linear_pattern' and _by['r']['quantity'] == 'r_count'
assert _by['r_sk']['plane'] == 'yz' and _by['r_bar']['distance'] == 'r_length'
assert _by['r_top_edge']['edges'] == {'feature': 'r_bar', 'type': 'line', 'direction': 'x', 'at': 'top'}
assert [_ev(e['center'][0]) for e in _by['r_groove_sk']['entities']] == [6, -6] and _by['r_grooves']['mode'] == 'cut'
_fails(_shape('linear_rail', id='r', series='MGN12', length=40), 'two hole pitches')
_fails(_shape('linear_rail', id='r', series='MGN20', length=300), 'series must be')
_x, _by, (_v, _ev) = _expand('rail_carriage', id='c', series='MGN12', block='C')
assert _v['c_length'] == 34.7 and _v['c_hole_c'] == 15 and _v['c_hole_depth'] == 4.0
assert _ev(_by['c_channel']['distance']) < _v['c_height'] - _v['c_gap']   # the channel leaves a top
assert _ev(_by['c_holes']['distance']) + _v['c_height'] - _v['c_rail_h'] > 0  # the holes stop above the rail
assert abs(_v['c_length'] - 2 * _v['c_cap'] - 21.7) < 1e-9          # MGN12C steel block: 21.7 mm
_nz = _ev(_by['c_nipple_sk']['entities'][0]['center'][1])
assert _v['c_rail_h'] + 0.2 < _nz - 1.5 and _nz + 1.5 < _v['c_height'] - 0.6  # the nipple sits on the end cap
assert shape_registry.get_shape('rail_carriage').bom({"id": "c", "series": "MGN9", "block": "C"})[0]['item'] == \
    'MGN9C carriage'
_scr = _bom({"parameters": {}, "timeline": [{"op": "lead_screw", "id": "s", "length": 290, "lead": 8}]})
assert ('Motion', 'T8 lead screw, lead 8 mm, 300 mm') in _scr        # rounded up to the stock length
assert ('Made', 'Main part') not in _scr
_fails(_shape('lead_screw', id='s', length=100, lead='fast'), 'lead must be')
_x, _by, (_v, _ev) = _expand('lead_nut', id='n', anti_backlash=False)
assert _v['n_length'] == 15 and _ev(_by['n_body_ext']['distance']) == -11.5
assert _by['n_end_edge']['edges']['feature'] == 'n_body_ext' and 'n_neck_ext' not in _by
_x, _by, (_v, _ev) = _expand('lead_nut', id='n')                    # anti-backlash: body, spring neck, second half
assert _ev(_by['n_half_sk']['offset']) + _ev(_by['n_end_ext']['distance']) == _v['n_flange_t'] - _v['n_length']
assert _v['n_neck'] < _v['n_body'] and _by['n_end_edge']['edges']['feature'] == 'n_end_ext'
_fails(_shape('lead_nut', id='n', anti_backlash='yes'), 'anti_backlash')
_x, _by, (_v, _ev) = _expand('pillow_block', id='k')
assert _by['k_housing_sk']['plane'] == 'xz' and _ev(_by['k_housing_sk']['offset']) == -6.5
assert _v['k_center_h'] + _v['k_housing'] / 2 == 29                  # KP08: 29 mm tall
assert _by['k_seal']['mode'] == 'cut' and _by['k_inner2']['mode'] == 'join' and _v['k_bore'] < _v['k_inner'] < _v['k_seal']
_fails(_shape('pillow_block', id='k', model='KP10'), 'model must be')
_x, _by, (_v, _ev) = _expand('shaft_coupler', id='cp', bore1=6.35, bore2=8)
assert _v['cp_bore1'] == 6.35 and _ev(_by['cp_bore2_cut']['distance']) == -12.5
for _k, _sign in ((0, 1), (1, -1), (2, 1)):                         # slots from alternating sides
    _sl = _by[f'cp_slot{_k}_sk']['entities'][0]
    _cx, _w = _ev(_sl['center'][0]), _ev(_sl['width'])
    _near = _cx - _sign * _w / 2                                     # the slot's end inside the coupler
    assert abs(_sign * _near - (2.5 - 19 / 2)) < 1e-9                # leaves a 2.5 mm bridge
assert _by['cp']['mode'] == 'cut' and len(_by['cp_screw_sk']['entities']) == 2
_fails(_shape('shaft_coupler', id='cp', bore2=20), 'smaller than the diameter')
_fails(_shape('shaft_coupler', id='cp', bore1='d'), 'bore1 must be')
_x, _by, (_v, _ev) = _expand('spindle', id='sp', diameter=65, collet='ER16')
assert _v['sp_diameter'] == 65 and _ev(_by['sp']['distance']) == 3
assert _ev(_by['sp_nut_sk']['offset']) + _ev(_by['sp_nut']['distance']) == -_v['sp_nose_len']  # the nose ends there
assert shape_registry.get_shape('spindle').bom({"id": "sp", "diameter": 65, "collet": "ER16"})[0]['item'] == \
    'ER16 DC spindle, 65 mm body'
_fails(_shape('spindle', id='sp', collet='ER32'), 'collet must be')


def _crosses(p, q, r, s):
    d = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return d(p, q, r) * d(p, q, s) < -1e-12 and d(r, s, p) * d(r, s, q) < -1e-12


def _sketch_loops(entities, ev):
    """What a sketch draws, numerically: its curves chained into closed loops. Arcs and splines
    become chords through their fit/middle points; circles 64-gons."""
    def P(q):
        return (ev(q[0]), ev(q[1]))
    curves = []
    for e in entities:
        t = e['type']
        if t == 'profile':
            cur, out = P(e['start']), []
            for sg in e['segments']:
                b = P(sg['to'])
                if 'through' in sg:
                    out.append([cur, P(sg['through']), b])
                elif 'spline' in sg:
                    out.append([cur] + [P(p) for p in sg['spline']] + [b])
                else:
                    out.append([cur, b])
                cur = b
            if e.get('closed', True) and math.dist(cur, P(e['start'])) > 1e-9:
                out.append([cur, P(e['start'])])
        elif t == 'spline':
            pts = [P(p) for p in e['points']]
            if e.get('closed') and len(pts) > 3 and math.dist(pts[-1], pts[0]) < 1e-9:
                pts.pop()
            out = [[pts[k], pts[(k + 1) % len(pts)]] for k in range(len(pts) if e.get('closed') else len(pts) - 1)]
        elif t == 'circle':
            out = [('circle', P(e['center']), ev(e['diameter']) / 2)]
        elif t == 'center_rectangle':
            (cx, cy), w, h = P(e['center']), ev(e['width']) / 2, ev(e['height']) / 2
            c = [(cx - w, cy - h), (cx + w, cy - h), (cx + w, cy + h), (cx - w, cy + h)]
            out = [[c[i], c[(i + 1) % 4]] for i in range(4)]
        else:
            continue
        curves += out
    loops, chains = [], []
    for c in curves:
        if c[0] == 'circle':
            loops.append([(c[1][0] + c[2] * math.cos(a * math.pi / 32), c[1][1] + c[2] * math.sin(a * math.pi / 32))
                          for a in range(64)])
        else:
            chains.append(c)

    def key(p):
        return round(p[0], 6), round(p[1], 6)
    ends = {}
    for i, c in enumerate(chains):
        for p in (c[0], c[-1]):
            ends.setdefault(key(p), []).append(i)
    assert all(len(v) == 2 for v in ends.values()), 'every point joins exactly two curves'
    used = set()
    for i in range(len(chains)):
        if i in used:
            continue
        used.add(i)
        pts = list(chains[i])
        while key(pts[-1]) != key(pts[0]):
            j = next(j for j in ends[key(pts[-1])] if j not in used)
            used.add(j)
            c = chains[j] if key(chains[j][0]) == key(pts[-1]) else chains[j][::-1]
            pts += c[1:]
        loops.append(pts[:-1])
    return loops


def _simple(pts):
    segs = list(zip(pts, pts[1:] + pts[:1]))
    return not any(_crosses(*segs[i], *segs[j]) for i in range(len(segs)) for j in range(i + 2, len(segs)))


def _inside(pt, pts):
    x, y, c = pt[0], pt[1], False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            c = not c
    return c


def _has(pts, x, y):
    return any(abs(p[0] - x) < 1e-6 and abs(p[1] - y) < 1e-6 for p in pts)


# T-slot profiles: the sketch draws the bottom-right quadrant closed along the center lines, cuts
# quadrant holes, and mirrors across both symmetry planes in 3D.
for _series, (_w, _h, _corner) in {'2020': (20, 20, 0), '2040': (20, 40, 0), '2060': (20, 60, 0),
                                   '3030': (30, 30, 4), '4040': (40, 40, 4), '4080': (40, 80, 4)}.items():
    _x, _by, (_v, _ev) = _expand('tslot_profile', id='t', series=_series, length=100)
    _ents = _by['t_sk']['entities']
    assert [e['type'] for e in _ents] == ['profile'] and _ents[0]['closed'] is True
    _drawn = [_ev(c) for sg in _ents[0]['segments'] for c in sg['to']]
    assert all(x > -1e-9 for x in _drawn[0::2])                       # only right of the vertical center line
    assert all(y < 1e-9 for y in _drawn[1::2])                        # and below the horizontal center line
    _outs = _sketch_loops(_ents, _ev)
    assert len(_outs) == 1
    _out = _outs[0]
    assert _simple(_out)
    assert abs(max(p[0] for p in _out) * 2 - _w) < 1e-9 and abs(-min(p[1] for p in _out) * 2 - _h) < 1e-9
    assert abs(min(p[0] for p in _out)) < 1e-9 and abs(max(p[1] for p in _out)) < 1e-9
    _segs = list(zip(_out, _out[1:] + _out[:1]))
    assert 0 < abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in _segs)) / 2 < (_w * _h) / 4
    _cells = _h // _w
    _holes = _sketch_loops(_by['t_hole_sk']['entities'], _ev)
    assert len(_holes) == ((_cells + 1) // 2) + (_corner // 4) + (_cells // 2)  # quadrant bores, corner hole, hollows
    for _hp in _holes:
        assert _simple(_hp)
    assert [_by['t_half']['op'], _by['t']['op']] == ['mirror', 'mirror']
    assert _by['t_half']['plane'] == 'yz' and _by['t']['plane'] == 'xz'
    assert _by['t_half']['target'] == 't_qtr' and _by['t']['target'] == 't_qtr'

# The 2020 slot: 6.2 opening, 11 wide under the 1.8 lips, down to the 7.8 square core; 7.2 x 0.5 recess
_x, _by, (_v, _ev) = _expand('tslot_profile', id='t', series='2020', length=100)
_out = _sketch_loops(_by['t_sk']['entities'], _ev)[0]
assert _has(_out, 3.6, -10) and _has(_out, 3.6, -9.5) and _has(_out, 3.1, -9.5)
assert _has(_out, 3.1, -8.2) and _has(_out, 5.5, -8.2)
assert _has(_out, 3.9 - 1.5 * math.sqrt(0.5), -3.9)              # where the bottom spar meets the core
assert _has(_out, 10, -8.5) and _has(_out, 8.5, -10)
# The 4040's round core: the slot's floor runs over the core's edge, 12 mm in
_x, _by, (_v, _ev) = _expand('tslot_profile', id='t', series='4040', length=100)
_out = _sketch_loops(_by['t_sk']['entities'], _ev)[0]
assert _has(_out, 0, -8) and _has(_out, 8, 0) and _has(_out, 0, 0)
_arcs = [sg for sg in _by['t_sk']['entities'][0]['segments'] if 'through' in sg]
for _sg in _arcs[:1]:                                                  # the floor's arc point is on the core
    assert abs(math.hypot(*[_ev(c) for c in _sg['through']]) - 8) < 1e-9
assert _by['t_hole_sk']['entities'][1]['type'] == 'center_rectangle'
# Overrides: no bore, no recess, square corners, moved (offset mirrors follow non-zero center)
_x, _by, (_v, _ev) = _expand('tslot_profile', id='t', series='2020', length=50, center=[100, 0], bore=0,
                             slot=6.5, recess_width=0, fillet=0)
assert 't_hole_sk' not in _by and _x['parameters']['t_slot'] == '6.5 mm'
assert 't_recess_width' not in _x['parameters'] and 't_fillet' not in _x['parameters']
_out = _sketch_loops(_by['t_sk']['entities'], _ev)[0]
assert _has(_out, 110, -10) and _has(_out, 100, 0) and not any('through' in s for s in _by['t_sk']['entities'][0]['segments'])
assert _by['t_half'].get('offset') == '100 mm' and 'offset' not in _by['t']
_fails(_shape('tslot_profile', id='t', series='2020', length=50, mode='join'), 'mode')
_fails(_shape('tslot_profile', id='t', series='2030', length=50), 'series')
_fails(_shape('tslot_profile', id='t', series='2020', length=50, slot=12), 'slot < chamber')
_fails(_shape('tslot_profile', id='t', series='2020', length=50, lip=4), 'lip + 0.71 * spar')
_fails(_shape('tslot_profile', id='t', series='2020', length=50, core=1), '1.41 * spar < core')
_fails(_shape('tslot_profile', id='t', series='2020', length=50, bore=9), 'bore < core')
_fails(_shape('tslot_profile', id='t', series='2020', length=50, recess_depth=2), 'recess_depth < lip')
_fails(_shape('tslot_profile', id='t', series='2020', length=50, core_shape='oval'), 'core_shape')

# Compound assembly exercising splines, profile spline segments, 3D offset mirrors, shapes & BOM
_gr = json.loads((here / 'examples' / 'gantry_router_head.json').read_text(encoding='utf-8'))
_gr_exp = dsl_mod.expand_shapes(_gr)
validate(_gr_exp)
_gr_steps = [s for c in _gr_exp['components'] for s in c['timeline']]
assert not any(shape_registry.get_shape(s['op']) for s in _gr_steps)
assert any(s['op'] == 'mirror' and 'offset' in s and 'feature' in s for s in _gr_steps)
assert any(s['op'] == 'mirror' and 'offset' in s and 'feature' not in s for s in _gr_steps)
_gr_ents = [e for s in _gr_steps if s['op'] == 'sketch' for e in s['entities']]
assert any(e['type'] == 'spline' and not e.get('closed') for e in _gr_ents)
assert any(e['type'] == 'spline' and e.get('closed') for e in _gr_ents)
assert any(e['type'] == 'profile' and any('spline' in sg for sg in e['segments']) for e in _gr_ents)
_gr_ev = bom_mod.Evaluator(_gr_exp['parameters'])
for _s in _gr_steps:
    if _s['op'] == 'sketch' and all(e['type'] != 'spline' or e.get('closed') for e in _s['entities']):
        for _lp in _sketch_loops(_s['entities'], _gr_ev):
            assert _simple(_lp), f"self-intersecting loop in {_s['id']}"
for _e in _gr_ents:
    if _e['type'] in ('spline', 'profile'):
        _gsk = MockSketchObj()
        _gsk.sketchCurves.arcs_list = []
        _draw(_gsk, _e, dummy_ex, lambda v: _gr_ev(v) / 10.0, dummy_pt)
_gr_bom = {(r['Category'], r['Item']): r for r in bom_mod.collect(_gr)}
assert _gr_bom[('Made', 'Spline-Contoured Gantry Cheek')]['Qty'] == 2
assert _gr_bom[('Made', 'Spline-Contoured Gantry Cheek')]['Note'] == '6061-T6 Aluminium'
assert _gr_bom[('Made', 'Offset-Mirrored Spline Cable Arch')]['Note'] == 'Carbon-Fiber PETG'
assert _gr_bom[('Motion', 'T8 lead screw, lead 8 mm, 350 mm')]['Qty'] == 1
assert _gr_bom[('Fasteners', 'M3x8 button head screw (ISO 7380)')]['Qty'] == 5
assert _gr_bom[('Fasteners', 'M3 heat-set insert')]['Qty'] == 5
assert _gr_bom[('Frame', '2020 aluminium T-slot extrusion, cut to 170 mm')]['Qty'] == 2
assert _gr_bom[('Frame', '2060 aluminium T-slot extrusion, cut to 300 mm')]['Qty'] == 1
assert _gr_bom[('Wiring', '4-core 18 AWG shielded drag-chain cable')]['Qty'] == 1.5

# Test 6: Layer 2 Explicit constraints validation
dsl_with_constraints = {
    "parameters": {"len": "50 mm", "dia": "20 mm"},
    "timeline": [
        {
            "op": "sketch",
            "id": "sk_test",
            "plane": "xy",
            "entities": [
                {"type": "line", "id": "l1", "start": [0, 0], "end": ["len", 0]},
                {"type": "line", "id": "l2", "start": [0, 0], "end": [0, "len"]},
                {"type": "circle", "id": "c1", "center": [0, 0], "diameter": "dia"},
                {"type": "circle", "id": "c2", "center": [0, 0], "diameter": "dia / 2"}
            ],
            "constraints": [
                {"type": "perpendicular", "entities": ["l1", "l2"]},
                {"type": "concentric", "entities": ["c1", "c2"]},
                {"type": "equal", "entities": ["l1", "l2"]}
            ]
        }
    ]
}
validate(dsl_with_constraints)

# Test 7: Argument order tolerance in dsl.execute
class MockDesignForExec:
    class MockDT:
        ParametricDesignType = 1
    designType = 1
    userParameters = None
    unitsManager = None
    rootComponent = None

mock_fusion.DesignTypes = MockDesignForExec.MockDT

mock_des = MockDesignForExec()
mock_d = {'parameters': {}, 'timeline': []}
try:
    dsl.execute(mock_des, mock_d)
except Exception as e:
    # It passes validate(d) and proceeds to userParameters or designType without "DSL must be a JSON object"
    assert 'DSL must be a JSON object' not in str(e)

try:
    dsl.execute(mock_d, mock_des)
except Exception as e:
    assert 'DSL must be a JSON object' not in str(e)

# Test the add-in's worker thread hands provider + settings to llm.generate correctly.
# Loads VibeShaper.py as a package with a stub Fusion API and a fake provider.
import importlib
import tempfile


def _load_addin_with_stub_fusion(pkg_name='vibeshaper_addin', app_factory=None):
    fired = []
    fired_event = threading.Event()

    class _Stub:
        """Accepts any attribute access or call; also usable as a base class."""
        def __init__(self, *a, **k):
            pass

        def __getattr__(self, name):
            return _Stub()

        def __call__(self, *a, **k):
            return _Stub()

    class _FakeApp(_Stub):
        def fireCustomEvent(self, event_id, info=''):
            fired.append((event_id, info))
            fired_event.set()

        def log(self, msg):
            pass

    fake_app = app_factory(_Stub) if app_factory else _FakeApp()
    stub_adsk = types.ModuleType('adsk')
    stub_core = types.ModuleType('adsk.core')
    stub_fusion = types.ModuleType('adsk.fusion')
    stub_core.__getattr__ = lambda name: _Stub
    stub_fusion.__getattr__ = lambda name: _Stub
    stub_core.Application = type('Application', (), {'get': staticmethod(lambda: fake_app)})
    stub_core.HTMLEventArgs = types.SimpleNamespace(cast=lambda a: a)
    stub_adsk.core, stub_adsk.fusion = stub_core, stub_fusion
    stub_adsk.doEvents = lambda: None

    saved = {k: sys.modules.get(k) for k in ('adsk', 'adsk.core', 'adsk.fusion')}
    sys.modules.update({'adsk': stub_adsk, 'adsk.core': stub_core, 'adsk.fusion': stub_fusion})
    try:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(here)]
        sys.modules[pkg_name] = pkg
        addin = importlib.import_module(pkg_name + '.VibeShaper')
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    return addin, fired, fired_event, fake_app


addin, fired, fired_event, _ = _load_addin_with_stub_fusion()
tmp_log_dir = pathlib.Path(tempfile.mkdtemp())
addin.llm.LOG_FILE = tmp_log_dir / 'vibeshaper.log'
addin.llm.LAST_RESPONSE_FILE = tmp_log_dir / 'last_response.txt'

seen_by_provider = {}


class _WorkerFakeProvider(addin.providers.BaseProvider):
    id = 'worker_fake'
    name = 'Worker Fake'

    def generate(self, model, messages, values, options=None, on_chunk=None, stop_event=None, on_open=None, log=print):
        seen_by_provider.update(model=model, values=dict(values), think=options.think,
                                schema=options.response_schema is addin.dsl.JSON_SCHEMA)
        return json.dumps({'parameters': {}, 'timeline': [
            {'op': 'sketch', 'id': 's', 'plane': 'xy',
             'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 10}]}]})


addin.providers.register_provider(_WorkerFakeProvider())
addin._job.clear()
addin._job.update(provider_id='worker_fake', values={'token': 'k'}, model='m1', think=True,
                  messages=addin.llm.new_conversation('a disc'), builds=0, running=True)
addin._start_worker()
assert fired_event.wait(5), 'worker never fired a result event'
result_payloads = [json.loads(info) for eid, info in fired if eid == addin.EVENT_ID]
assert result_payloads, f'no result event fired: {fired}'
assert 'error' not in result_payloads[0], f'worker failed: {result_payloads[0]["error"]}'
assert result_payloads[0]['dsl']['timeline'][0]['op'] == 'sketch'
# The provider gets only its own values; think and the response format travel as options
assert seen_by_provider == {'model': 'm1', 'values': {'token': 'k'}, 'think': True, 'schema': True}, seen_by_provider

# ----- Settings file: the core owns the layout; providers only ever see their own values -----
SD = addin.providers.SettingDef


class _CfgA(addin.providers.BaseProvider):
    id, name, order = 'cfg_a', 'Cfg A', -20

    def get_settings_schema(self):
        return [SD('url', 'URL', 'string', 'http://a', required=True, refreshes_models=True),
                SD('retries', 'Retries', 'number', 1, minimum=0, maximum=5)]


class _CfgB(addin.providers.BaseProvider):
    id, name, short_name, order = 'cfg_b', 'Cfg B Cloud', 'Cfg B', -10

    def get_settings_schema(self):
        return [SD('token', 'Token', 'secret', '', required=True)]


addin.providers.register_provider(_CfgA())
addin.providers.register_provider(_CfgB())
addin.SETTINGS = tmp_log_dir / 'settings.json'
s = addin._load_settings()
assert s['version'] == addin.SETTINGS_VERSION == 1
assert s['general'] == {'theme': 'system', 'auto_fix': 2, 'default_mode': 'component'}, s['general']
assert s['selection'] == {'provider': 'cfg_a'}  # first provider by its own order
assert s['providers']['cfg_a'] == {'values': {'url': 'http://a', 'retries': 1}, 'model': '', 'model_options': {}}

# Picking a model from the main view sets the selected provider and its model, nothing else
addin._act_select_model({'provider': 'cfg_b', 'model': 'b-x'})
s = addin._load_settings()
assert s['selection'] == {'provider': 'cfg_b'} and s['providers']['cfg_b']['model'] == 'b-x'
addin._act_select_model({'provider': 'nope', 'model': 'm'})
assert addin._load_settings()['selection'] == {'provider': 'cfg_b'}

# Provider settings save the provider's declared values only (cleaned): never the model or the selection
addin._act_save_provider({'provider': 'cfg_a', 'values': {'url': 'http://h:1', 'retries': '9', 'model': 'evil', 'junk': 1}})
s = addin._load_settings()
assert s['providers']['cfg_a']['values'] == {'url': 'http://h:1', 'retries': 5}
assert s['providers']['cfg_a']['model'] == '' and s['selection'] == {'provider': 'cfg_b'}

# Think is a per-model choice the core keeps
addin._act_set_model_option({'provider': 'cfg_b', 'model': 'b-x', 'think': True})
assert addin._load_settings()['providers']['cfg_b']['model_options'] == {'b-x': {'think': True}}
addin._act_set_model_option({'provider': 'cfg_b', 'model': '', 'think': True})  # no model: ignored
assert addin._load_settings()['providers']['cfg_b']['model_options'] == {'b-x': {'think': True}}

# On disk: versioned, provider values kept apart from the core's own data
on_disk = json.loads(addin.SETTINGS.read_text())
assert on_disk['version'] == 1 and on_disk['providers']['cfg_b'] == \
    {'values': {'token': ''}, 'model': 'b-x', 'model_options': {'b-x': {'think': True}}}, on_disk

# General settings are validated
addin._act_save_general({'values': {'theme': 'dark', 'auto_fix': 9, 'bogus': 1, 'default_mode': 'new_body'}})
assert addin._load_settings()['general'] == {'theme': 'dark', 'auto_fix': 5, 'default_mode': 'new_body'}
addin._act_save_general({'values': {'theme': 'purple', 'auto_fix': -2, 'default_mode': 'join'}})  # unknown mode: ignored
assert addin._load_settings()['general'] == {'theme': 'dark', 'auto_fix': 0, 'default_mode': 'new_body'}

# A provider that isn't installed right now keeps its saved entry
on_disk['providers']['uninstalled'] = {'values': {'x': 1}, 'model': 'u', 'model_options': {}}
addin.SETTINGS.write_text(json.dumps(on_disk))
addin._act_save_general({'values': {'theme': 'light'}})
assert json.loads(addin.SETTINGS.read_text())['providers']['uninstalled']['model'] == 'u'

# A file in another layout version is not read (and not overwritten until something is saved)
addin.SETTINGS.write_text(json.dumps({'version': 99, 'selection': {'provider': 'cfg_b'}}))
assert addin._load_settings()['selection'] == {'provider': 'cfg_a'}
addin.SETTINGS.write_text(json.dumps({'active_provider': 'cfg_b', 'providers': {'cfg_b': {'model': 'z'}}}))
assert addin._load_settings()['providers']['cfg_b']['model'] == ''
assert json.loads(addin.SETTINGS.read_text())['active_provider'] == 'cfg_b'

# The panel gets each provider's form, values, readiness and the core's per-model choices
addin.SETTINGS.unlink()
addin._act_set_model_option({'provider': 'cfg_b', 'model': 'b-x', 'think': True})
addin._models_cache['cfg_b'] = [{'id': 'b-x', 'label': 'B X', 'images': True, 'thinking': True, 'tools': False}]
view = {p['id']: p for p in addin._providers_view()[0]}
assert view['cfg_a']['configured'] is True and view['cfg_b']['configured'] is False
assert view['cfg_b']['short_name'] == 'Cfg B' and view['cfg_a']['short_name'] == 'Cfg A'
assert view['cfg_a']['schema'][0] == {'key': 'url', 'label': 'URL', 'type': 'string', 'tooltip': '',
                                      'required': True, 'refreshes_models': True}
assert view['cfg_a']['schema'][1]['minimum'] == 0 and view['cfg_a']['schema'][1]['maximum'] == 5
assert view['cfg_b']['values'] == {'token': ''} and view['cfg_b']['model_options'] == {'b-x': {'think': True}}
assert view['cfg_b']['models'][0]['thinking'] is True

# Multi-instance provider support in settings (add_provider / remove_provider)
_CfgB.multiple = True
addin._act_add_provider({'provider': 'cfg_b'})
addin._act_save_provider({'provider': 'cfg_b:2', 'values': {'token': 'tok-2'}})
addin._act_select_model({'provider': 'cfg_b:2', 'model': 'm-2'})
view_multi = {p['id']: p for p in addin._providers_view()[0]}
assert 'cfg_b:2' in view_multi and view_multi['cfg_b:2']['parent_id'] == 'cfg_b'
assert view_multi['cfg_b:2']['configured'] is True and view_multi['cfg_b:2']['name'] == 'Cfg B Cloud 2'
assert addin._load_settings()['selection']['provider'] == 'cfg_b:2'
addin._act_remove_provider({'provider': 'cfg_b:2'})
assert 'cfg_b:2' not in {p['id'] for p in addin._providers_view()[0]}
assert addin._load_settings()['selection']['provider'] == 'cfg_b'

for pid in ('cfg_a', 'cfg_b'):
    addin.providers.unregister_provider(pid)
addin._models_cache.clear()

# Stop/Run reloads every provider module, not just the package: no stale plugin code survives
_plugin_mods = [n for n in sys.modules if n.startswith(addin.providers.__name__ + '.') and not n.endswith('.base')]
assert _plugin_mods, 'expected plugin modules to be loaded'
for _n in _plugin_mods:
    for _cls in vars(sys.modules[_n]).values():
        if isinstance(_cls, type) and issubclass(_cls, addin.providers.BaseProvider):
            _cls.short_name = 'STALE'
assert any(p.short_name == 'STALE' for p in addin.providers.get_all_providers())
addin._reload_providers()
assert not any(p.short_name == 'STALE' for p in addin.providers.get_all_providers())
assert addin.providers.get_all_providers()[0].__class__.__mro__[1] is addin.providers.BaseProvider
for _pid in ('cheaperinference', 'freeai'):
    assert isinstance(addin.providers.get_provider(_pid), addin.providers.BaseProvider)
# ...and the same for tool plugins
for _k in addin.toolbox.get_all_toolkits():
    type(_k).prompt = 'STALE'
addin._reload_plugins(addin.toolbox)
assert addin.toolbox.get_all_toolkits() and not any(k.prompt == 'STALE' for k in addin.toolbox.get_all_toolkits())

# ----- User files live outside the add-in folder -----
import userdata
_home = pathlib.Path(os.environ['VIBESHAPER_HOME'])
assert addin.userdata.folder() == _home != here and llm.LOG_FILE.parent == _home
with unittest.mock.patch.dict(os.environ, {'VIBESHAPER_HOME': '', 'APPDATA': r'C:\U\AppData\Roaming'}), \
        unittest.mock.patch.object(userdata.sys, 'platform', 'win32'):
    assert userdata.folder() == pathlib.Path(r'C:\U\AppData\Roaming') / 'VibeShaper'
with unittest.mock.patch.dict(os.environ, {'VIBESHAPER_HOME': ''}), unittest.mock.patch.object(userdata.sys, 'platform', 'darwin'):
    assert userdata.folder() == pathlib.Path.home() / 'Library' / 'Application Support' / 'VibeShaper'
with unittest.mock.patch.dict(os.environ, {'VIBESHAPER_HOME': '', 'XDG_CONFIG_HOME': '/x'}),         unittest.mock.patch.object(userdata.sys, 'platform', 'linux'):
    assert userdata.folder() == pathlib.Path('/x') / 'vibeshaper'

# ----- Chat sessions -----
import chat as chat_mod

store = chat_mod.ChatStore()
c = store.ensure_active()
assert store.new_chat() is c  # an empty chat is reused, not duplicated

# First request: title comes from the prompt; history is user + final design only
u = c.add_user_turn('A 40 mm cube with a 10 mm hole through the middle and some extra words here')
assert c.title.startswith('A 40 mm cube') and len(c.title) <= chat_mod.TITLE_LEN
a = c.add_assistant_turn('model')
c.begin_model_request(u['text'], a)
assert c.model_messages('SYS')[0] == {'role': 'system', 'content': 'SYS'}
# Simulate a failed validation + self-heal inside the turn
c.messages.append({'role': 'assistant', 'content': 'bad'})
c.messages.append({'role': 'user', 'content': 'fix it'})
design_v1 = {'parameters': {'cube': '40 mm'}, 'timeline': [{'op': 'sketch'}]}
c.commit_model_success(a, design_v1)
assert [m['role'] for m in c.messages] == ['user', 'assistant']
assert json.loads(c.messages[-1]['content']) == design_v1
v1 = c.add_version(design_v1, 'model', group_name=c.group_name(1), param_map={'cube': 'cube'}, feature_count=2)
assert v1['n'] == 1 and c.current == 1

# Parameter edit is queued and folded into the next request, not sent on its own
c.set_param_in_current('cube', '50 mm')
assert c.current_dsl()['parameters']['cube'] == '50 mm'
assert c.pending_manual['parameters']['cube'] == '50 mm'
try:
    c.set_param_in_current('nope', '1 mm')
    assert False
except ValueError:
    pass
u2 = c.add_user_turn('make the hole bigger')
a2 = c.add_assistant_turn('model')
c.begin_model_request(u2['text'], a2)
assert c.pending_manual is None
assert c.messages[-1]['role'] == 'user'
assert '50 mm' in c.messages[-1]['content'] and c.messages[-1]['content'].endswith('make the hole bigger')

# A failed request is rolled back completely, restoring the queued manual change
c.rollback_model_request(a2)
assert [m['role'] for m in c.messages] == ['user', 'assistant']
assert c.pending_manual['parameters']['cube'] == '50 mm'

# Restore = new version built from an old design
v2 = c.add_version(design_v1, 'restore', group_name=c.group_name(2))
assert v2['n'] == 2 and c.current == 2 and v2['dsl'] == design_v1
# Parameter edits update the version they were made on (same build, new value)
assert c.version(1)['dsl']['parameters']['cube'] == '50 mm'

# Persistence round-trip; a turn left mid-flight comes back as stopped and rolled back
u3 = c.add_user_turn('add a chamfer')
a3 = c.add_assistant_turn('model')
c.begin_model_request(u3['text'], a3)
c2 = store.new_chat()
assert c2 is not c and store.active_id == c2.id
saved = store.to_json()
assert [x['id'] for x in json.loads(saved)['chats']] == [c.id]  # empty chats are not saved
loaded = chat_mod.ChatStore.from_json(saved)
lc = loaded.get(c.id)
assert lc and lc.current == 2 and len(lc.versions) == 2
assert lc.turn(a3['id'])['status'] == 'stopped'
assert [m['role'] for m in lc.messages] == ['user', 'assistant']
assert lc.pending_manual['parameters']['cube'] == '50 mm'
assert loaded.active() is lc  # active chat was empty, falls back to last saved chat
view = lc.to_view()
assert 'messages' not in view and not any(k.startswith('_') for t in view['turns'] for k in t)
assert chat_mod.ChatStore.from_json('not json').chats == []
assert chat_mod.make_title('{"name": "bottle_cap", "timeline": []}') == 'bottle cap'

# Deleting a chat removes it from the saved data; the newest remaining chat becomes active
ds = chat_mod.ChatStore.from_json(saved)
keep = ds.new_chat()
keep.add_user_turn('keep me')
ds.switch(c.id)
ds.delete(c.id)
assert ds.get(c.id) is None and ds.active() is keep and c.id not in ds.to_json()
other = ds.new_chat()
other.add_user_turn('other')
ds.switch(keep.id)
ds.delete(other.id)  # deleting another chat leaves the active one alone
assert ds.active() is keep
ds.delete(keep.id)
assert ds.active() is None and json.loads(ds.to_json())['chats'] == []
try:
    ds.delete('nope')
    raise AssertionError('deleting an unknown chat should fail')
except ValueError:
    pass
assert c.group_name(3).endswith(f'v3 [{c.id}]')

# Build mode ("target") is remembered per chat; None means "use the default from Settings"
nc = chat_mod.Chat()
assert nc.target == {'mode': None, 'occ': None}
nc.add_user_turn('x')
nc.target.update(mode='component', occ='occ-token')
rt = chat_mod.Chat.from_dict(json.loads(json.dumps(nc.to_dict())))
assert rt.target == nc.target and rt.to_view()['target'] == nc.target
# Chats saved before build modes existed were built as new bodies in the root: keep doing that
legacy = c.to_dict()
legacy.pop('target')
assert chat_mod.Chat.from_dict(legacy).target['mode'] == 'new_body'
legacy_empty = chat_mod.Chat().to_dict()
legacy_empty.pop('target')
assert chat_mod.Chat.from_dict(legacy_empty).target['mode'] is None
v = nc.add_version({'parameters': {}, 'timeline': []}, 'json', placement={'mode': 'component', 'label': 'Bracket'})
assert v['placement'] == {'mode': 'component', 'label': 'Bracket'}

# ----- Replacing a previous version (timeline group + parameters) -----
import dsl
from types import SimpleNamespace


class _TLItem:
    def __init__(self, index, parent=None, is_group=False, timeline=None):
        self.index, self.parentGroup, self.isGroup = index, parent, is_group
        self._tl = timeline
        self.entity = SimpleNamespace(deleteMe=self._delete_entity)
        self.refuse = False

    def _delete_entity(self):
        if self.refuse:
            raise RuntimeError('3 : could not delete')
        self._tl.items.remove(self)
        if self.parentGroup:
            self.parentGroup._items.remove(self)
        return True


class _TLGroup:
    def __init__(self, name, items, timeline):
        self.name, self._items, self._tl = name, items, timeline
        self.isGroup, self.parentGroup = True, None
        for it in items:
            it.parentGroup = self

    count = property(lambda self: len(self._items))

    def item(self, k):
        return self._items[k]

    isSuppressed = False
    refuse_delete = False  # real Fusion sometimes fails: "2 : InternalValidationError : res"

    def deleteMe(self, with_contents=True):
        if with_contents and self.refuse_delete:
            raise RuntimeError('2 : InternalValidationError : res')
        self._tl.groups.remove(self)
        if with_contents:
            for it in list(self._items):
                self._tl.items.remove(it)
        else:
            for it in self._items:
                it.parentGroup = None
        return True


class _Coll:
    def __init__(self, items):
        self._items = items

    count = property(lambda self: len(self._items))

    def item(self, k):
        return self._items[k]


class _Timeline:
    def __init__(self):
        self.items, self.groups = [], []
        self.moved_to_end = False

    def moveToEnd(self):
        self.moved_to_end = True

    count = property(lambda self: len(self.items))

    def item(self, k):
        return self.items[k]

    timelineGroups = property(lambda self: _Coll(self.groups))

    def add_group(self, name, n):
        start = len(self.items)
        its = [_TLItem(start + i, timeline=self) for i in range(n)]
        self.items.extend(its)
        g = _TLGroup(name, its, self)
        self.groups.append(g)
        return g

    def add_loose(self, n=1):
        for _ in range(n):
            self.items.append(_TLItem(len(self.items), timeline=self))


class _Param:
    def __init__(self, params, name, in_use=False):
        self._params, self.name, self.in_use = params, name, in_use

    def deleteMe(self):
        if self.in_use:
            return False
        del self._params[self.name]
        return True


class _Params:
    def __init__(self):
        self.d = {}

    def itemByName(self, name):
        return self.d.get(name)


class _Design:
    def __init__(self):
        self.timeline, self.userParameters = _Timeline(), _Params()


des = _Design()
des.timeline.add_group('VibeShaper · Cube · v1 [abc]', 3)
des.timeline.add_group('VibeShaper · Other part · v1 [zzz]', 2)
assert dsl.user_features_after(des, 'VibeShaper · Cube · v1 [abc]') == 0  # other VibeShaper parts don't count
des.timeline.add_loose(2)  # user's own features after it
assert dsl.user_features_after(des, 'VibeShaper · Cube · v1 [abc]') == 2
assert dsl.user_features_after(des, 'missing') == 0

for name, used in (('cube', False), ('hole', True)):
    des.userParameters.d[name] = _Param(des.userParameters.d, name, in_use=used)
assert dsl.delete_version(des, 'VibeShaper · Cube · v1 [abc]', ['cube', 'hole', 'gone']) == 'deleted'
assert [g.name for g in des.timeline.groups] == ['VibeShaper · Other part · v1 [zzz]']
assert des.timeline.count == 4
assert list(des.userParameters.d) == ['hole']  # in-use parameter is left alone
assert dsl.delete_version(des, 'VibeShaper · Cube · v1 [abc]', []) is False  # already gone: build fresh

# Fusion refuses to delete the whole group: delete its features one by one, newest first
des = _Design()
g = des.timeline.add_group('VibeShaper · Spring · v1 [s]', 3)
other = des.timeline.add_group('VibeShaper · Other · v1 [o]', 1)
g.refuse_delete = True
assert dsl.delete_version(des, 'VibeShaper · Spring · v1 [s]', []) == 'deleted'
assert des.timeline.moved_to_end
assert [x.name for x in des.timeline.groups] == ['VibeShaper · Other · v1 [o]'] and des.timeline.count == 1

# Nothing can be deleted: suppress the old version instead, so the new one can still be built
des = _Design()
g = des.timeline.add_group('VibeShaper · Spring · v1 [s]', 2)
g.refuse_delete = True
for it in g._items:
    it.refuse = True
assert dsl.delete_version(des, 'VibeShaper · Spring · v1 [s]', []) == 'suppressed'
assert g.isSuppressed is True

# Component copies a version placed are deleted by their tokens, if deleting its group left them
des = _Design()
des.timeline.add_group('VibeShaper · Rack · v1 [r]', 2)
_left = SimpleNamespace(isValid=True, gone=False)
_left.deleteMe = lambda: setattr(_left, 'gone', True) or True
des.findEntityByToken = lambda tok: [_left] if tok == 'occ1' else []
assert dsl.delete_version(des, 'VibeShaper · Rack · v1 [r]', [], ['occ1', 'occ_gone']) == 'deleted'
assert _left.gone

# ----- Where a build goes: the chat's own component -----
class _FComp:
    def __init__(self, design, name):
        self.design, self.name, self.occs = design, name, []
        self.occurrences = SimpleNamespace(addNewComponent=self.add_occ)

    def add_occ(self, matrix):
        comp = _FComp(self.design, f'Component{len(self.occs) + 1}')
        occ = SimpleNamespace(component=comp, isValid=True, objectType='adsk::fusion::Occurrence',
                              entityToken=f'tok{len(self.design.reg)}')
        self.design.reg[occ.entityToken] = occ
        self.occs.append(occ)
        return occ


class _FDesign(_Design):
    def __init__(self):
        super().__init__()
        self.reg = {}
        self.rootComponent = _FComp(self, 'root')

    def findEntityByToken(self, token):
        e = self.reg.get(token)
        return [e] if e is not None else []


sys.modules['adsk.core'].Matrix3D = SimpleNamespace(create=lambda: 'identity')
sys.modules['adsk.fusion'].DesignIntentTypes = SimpleNamespace(
    PartDesignIntentType=0, AssemblyDesignIntentType=1, HybridDesignIntentType=2)
fd = _FDesign()
fd.designIntent = 0  # Part Design document: one component only
assert dsl.supports_components(fd) is False
for intent in (1, 2):
    fd.designIntent = intent
    assert dsl.supports_components(fd) is True
del fd.designIntent  # older Fusion without design intents
assert dsl.supports_components(fd) is True
occ = dsl.ensure_component(fd, None, 'compression spring')
assert occ.component.name == 'compression spring' and len(fd.rootComponent.occs) == 1
assert dsl.ensure_component(fd, occ.entityToken, 'renamed') is occ  # reused, never renamed
occ.isValid = False  # the user deleted it: make a fresh one
occ2 = dsl.ensure_component(fd, occ.entityToken, 'spring')
assert occ2 is not occ and len(fd.rootComponent.occs) == 2


def _refuse(matrix):
    raise RuntimeError('3 : Failed to create component: Part Design documents can only contain one component, '
                       'please add this Part to an Assembly to add multiple components.')


fd.rootComponent.occurrences = SimpleNamespace(addNewComponent=_refuse)
try:
    dsl.ensure_component(fd, None, 'x')
    raise AssertionError('expected ComponentsNotAllowed')
except dsl.ComponentsNotAllowed:
    pass


# ----- End to end: the add-in's panel actions against a simulated Fusion -----
# Simulates: the design (timeline, parameters, attributes), the hidden build command with
# Fusion's roll-back-on-failure, custom events delivered on the "main thread", and the palette.
import queue
from types import SimpleNamespace


class _FParam:
    def __init__(self, params, name, expr):
        self._params, self.name, self.expression, self.unit = params, name, expr, 'mm'

    def deleteMe(self):
        del self._params[self.name]
        return True


class _Attrs:
    def __init__(self):
        self.d = {}

    def itemByName(self, group, name):
        return self.d.get((group, name))

    def add(self, group, name, value):
        self.d[(group, name)] = SimpleNamespace(
            value=value,
            deleteMe=lambda g=group, n=name: self.d.pop((g, n), None) is not None,
        )


class _Harness:
    def __init__(self):
        self.events = queue.Queue()
        self.panel = []  # events sent to the palette
        self.bom_panel = []  # events sent to the BOM palette
        self.palettes = {}
        self.save_dialog = SimpleNamespace(result=None, filename='')
        self.builds = 0
        self.steps_executed = 0
        self._build_triggers = []  # [[at_step, action, data], ...]
        self.progress_bar = []  # Fusion's status-bar progress: covers the docked panel, so never used
        self.addin = None
        self.design = None

    def make_app(self, Stub):
        h = self

        class Design(Stub):
            def __init__(self):
                self.timeline, self.userParameters = _Timeline(), _Params()
                self.attributes = _Attrs()
                self.unitsManager = SimpleNamespace(isValidExpression=lambda e, u: any(ch.isdigit() for ch in e))
                self.reg = {}
                self.rootComponent = _FComp(self, 'root')

            findEntityByToken = _FDesign.findEntityByToken

        class Palette(Stub):
            def __init__(self, pid):
                self.pid = pid
                self.isVisible = True
                self.dockingState = None
                self.loaded = False
                self.handlers = []
                self.incomingFromHTML = SimpleNamespace(add=self.handlers.append)

            def sendInfoToHTML(self, action, data):
                if not self.loaded:
                    return  # drops pushes before WebView loads & registers fusionJavaScriptHandler
                target = h.bom_panel if self.pid == 'VibeShaper_BOM' else h.panel
                target.append(json.loads(data))

            def from_html(self, action, data):
                if (self.pid == 'VibeShaper_Palette' and action == 'ready') or (
                        self.pid == 'VibeShaper_BOM' and action == 'bom_ready'):
                    self.loaded = True
                assert self.handlers, f'{self.pid}: no incomingFromHTML handler registered'
                args = SimpleNamespace(action=action, data=json.dumps(data), returnData='')
                for fn in self.handlers:
                    fn.notify(args)

            def deleteMe(self):
                h.palettes.pop(self.pid, None)

        def _pal_item(pid):
            return h.palettes.get(pid)

        def _pal_add(pid, *a):
            p = Palette(pid)
            h.palettes[pid] = p
            return p

        def _file_dialog():
            dlg = SimpleNamespace(title='', filter='', initialFilename='', filename=h.save_dialog.filename)
            dlg.showSave = lambda: (setattr(dlg, 'filename', h.save_dialog.filename), h.save_dialog.result)[1]
            return dlg

        class CmdDef(Stub):
            def __init__(self, cid):
                self.cid = cid

            def execute(self):
                h.run_build()

        class _ProgressDialog(Stub):
            def __init__(self):
                self._message = ''
                self._value = 0
                self._max = 0
                self.isBackgroundTranslucent = False
                self.isCancelButtonShown = False
                self.cancelButtonText = 'Cancel'
                self.wasCancelled = False

            def show(self, title, message, lo, hi, delay=0):
                self._message = message
                self._value = lo
                self._max = hi
                h.progress_dialog.append(('show', title, message, lo, hi, delay))

            @property
            def maximumValue(self):
                return self._max

            @maximumValue.setter
            def maximumValue(self, val):
                self._max = val
                h.progress_dialog.append(('max', val))

            @property
            def message(self):
                return self._message

            @message.setter
            def message(self, val):
                self._message = val
                h.progress_dialog.append(('msg', val))

            @property
            def progressValue(self):
                return self._value

            @progressValue.setter
            def progressValue(self, val):
                self._value = val
                h.progress_dialog.append(('val', val))
                if h.cancel_on_step is not None and val >= h.cancel_on_step:
                    self.wasCancelled = True

            def hide(self):
                h.progress_dialog.append(('hide',))

        h.progress_dialog = []
        h.cancel_on_step = None

        class UI(Stub):
            palettes = SimpleNamespace(itemById=_pal_item, add=_pal_add)
            progressBar = SimpleNamespace(showBusy=lambda *a: h.progress_bar.append(a), hide=lambda: None)
            createProgressDialog = staticmethod(lambda: _ProgressDialog())
            commandDefinitions = SimpleNamespace(itemById=lambda cid: CmdDef(cid))
            createFileDialog = staticmethod(_file_dialog)

        class App(Stub):
            userInterface = UI()

            def fireCustomEvent(self, eid, info=''):
                h.events.put((eid, info))

            def log(self, msg):
                pass

        self.Design = Design
        app = App()
        app.activeProduct = None
        return app

    def run_build(self):
        """The hidden build command: a transaction Fusion rolls back if execute fails."""
        self.builds += 1
        self.steps_executed = 0
        tl, params = self.design.timeline, self.design.userParameters
        root, attrs = self.design.rootComponent, self.design.attributes
        snap = (list(tl.items), list(tl.groups), dict(params.d), list(root.occs),
                dict(self.design.reg), {k: v.value for k, v in attrs.d.items()})
        args = SimpleNamespace(executeFailed=False, executeFailedMessage='')
        self.addin._BuildExecute().notify(args)
        if args.executeFailed:
            tl.items[:], tl.groups[:] = snap[0], snap[1]
            params.d.clear()
            params.d.update(snap[2])
            root.occs[:] = snap[3]
            self.design.reg.clear()
            self.design.reg.update(snap[4])
            attrs.d = {k: SimpleNamespace(value=v) for k, v in snap[5].items()}
            self.addin._BuildFailed().notify(args)

    def pump(self, until, timeout=5):
        """Deliver custom events on this (main) thread until `until()` is true."""
        a = self.addin
        handlers = {a.EVENT_ID: a._Result, a.PROGRESS_EVENT_ID: a._Progress,
                    a.SAVE_EVENT_ID: a._SaveLater, a.MODELS_EVENT_ID: a._ModelsReady,
                    a.TOOL_EVENT_ID: a._ToolRequest}
        end = time.time() + timeout
        while time.time() < end:
            try:
                eid, info = self.events.get(timeout=0.05)
                handlers[eid]().notify(SimpleNamespace(additionalInfo=info))
            except queue.Empty:
                pass
            if until():
                # drain whatever is already queued (e.g. deferred saves)
                while not self.events.empty():
                    eid, info = self.events.get()
                    handlers[eid]().notify(SimpleNamespace(additionalInfo=info))
                return
        raise AssertionError('timed out waiting for the add-in')

    def during_build(self, action, at_step=1, **data):
        self._build_triggers.append([at_step, action, data])

    def do_events(self):
        while self._build_triggers and self._build_triggers[0][0] <= self.steps_executed:
            _, action, data = self._build_triggers.pop(0)
            self.act(action, **data)

    def act(self, action, **data):
        pid = 'VibeShaper_BOM' if action in ('bom_ready', 'export_bom') and 'VibeShaper_BOM' in self.palettes else 'VibeShaper_Palette'
        self.palettes[pid].from_html(action, data)

    def chat_view(self):
        views = [e for e in self.panel if e.get('type') in ('chat', 'state') and e.get('chat')]
        return views[-1]['chat']

    def last_ai(self):
        return [t for t in self.chat_view()['turns'] if t['role'] == 'assistant'][-1]

    def idle(self):
        return not self.addin._busy()


import time
H = _Harness()
e2e, _, _, e2e_app = _load_addin_with_stub_fusion('vibeshaper_e2e', H.make_app)
H.addin = e2e
H.design = H.Design()
e2e_app.activeProduct = H.design
e2e.adsk.doEvents = H.do_events
e2e.importlib = SimpleNamespace(reload=lambda m: m)  # keep the fake dsl.execute below
e2e.llm.LOG_FILE = tmp_log_dir / 'e2e.log'
e2e.llm.LAST_RESPONSE_FILE = tmp_log_dir / 'e2e_last.txt'
E2E_GENERAL = {'auto_fix': 2}
E2E_OPTS = {}  # per-model choices (think) for the scripted provider's model
e2e._load_settings = lambda: {'version': 1, 'selection': {'provider': 'scripted'}, 'general': dict(E2E_GENERAL),
                              'providers': {'scripted': {'values': {}, 'model': 'm', 'model_options': dict(E2E_OPTS)}}}
e2e._save_settings = lambda s: None


BUILT_INTO = []  # component name (None = root) per execute


def _fake_execute(design, d, group_name='VibeShaper', comp=None, progress=None):
    BUILT_INTO.append(comp.name if comp else None)
    H.steps_executed = 0
    steps = list(d.get('timeline') or []) + [s for c in d.get('components') or [] for s in c['timeline']]
    total = len(steps)
    if progress:
        progress(0, total, 'Creating parameters')
    for k, v in d['parameters'].items():
        assert k not in design.userParameters.d, f'parameter {k} still exists: old version not deleted first'
        design.userParameters.d[k] = _FParam(design.userParameters.d, k, v)
    grp = design.timeline.add_group(group_name, total)
    for i, s in enumerate(steps):
        if progress:
            progress(i, total, s.get('op', 'step'))
        if d.get('name') == 'bad':
            raise ValueError('timeline[1] (extrude): sketch has no closed profiles')
        H.steps_executed += 1
    if d.get('name') == 'bad':
        raise ValueError('timeline[1] (extrude): sketch has no closed profiles')
    if progress:
        progress(total, total, 'Done')
    return {'group_name': grp.name, 'param_map': {k: k for k in d['parameters']},
            'feature_count': total}


e2e.dsl.execute = _fake_execute


def _design_dsl(size, name='cube'):
    return {'name': name, 'parameters': {'cube_w': f'{size} mm'}, 'timeline': [
        {'op': 'sketch', 'id': 's', 'plane': 'xy',
         'entities': [{'type': 'center_rectangle', 'center': [0, 0], 'width': 'cube_w', 'height': 'cube_w'}]},
        {'op': 'extrude', 'sketch': 's', 'distance': 'cube_w', 'mode': 'new_body'}]}


class _ScriptedProvider(e2e.providers.BaseProvider):
    id = 'scripted'
    name = 'Scripted'
    replies = []
    seen = []
    opts = []

    def generate(self, model, messages, values, options=None, on_chunk=None, stop_event=None, on_open=None, log=print):
        self.seen.append([dict(m) for m in messages])
        self.opts.append(options)
        reply = self.replies.pop(0)
        if isinstance(reply, e2e.providers.Reply):
            return reply
        if reply == 'BLOCK':
            stop_event.wait(5)
            raise InterruptedError('stopped')
        if on_chunk:
            on_chunk('thought', 'pondering ')
            on_chunk('text', '{')
        return json.dumps(reply)


e2e.providers.register_provider(_ScriptedProvider())
SP = _ScriptedProvider
groups = lambda: [g.name for g in H.design.timeline.groups]

e2e._show_palette()
assert H.palettes['VibeShaper_Palette'].loaded is False
e2e._emit_state()
assert H.panel == []  # pre-ready pushes are dropped until the panel says ready
H.act('ready')
assert H.palettes['VibeShaper_Palette'].loaded is True
assert H.panel[-1]['type'] == 'state' and H.panel[-1]['chat']['turns'] == []

# 1. First prompt builds v1 in its own timeline group
SP.replies = [_design_dsl(40)]
H.act('send', text='a 40 mm cube')
H.pump(H.idle)
t = H.last_ai()
assert t['status'] == 'done' and t['version'] == 1 and t['replaced'] is None, t
assert 'pondering' in t['thought']
assert len(groups()) == 1 and groups()[0].startswith('VibeShaper · a 40 mm cube · v1')
assert H.design.userParameters.d['cube_w'].expression == '40 mm'
assert SP.seen[-1][0]['role'] == 'system' and SP.seen[-1][-1]['content'] == 'a 40 mm cube'
_prog = [e['progress'] for e in H.panel if e.get('type') == 'stream' and 'progress' in e and e['turn_id'] == t['id']]
assert _prog and _prog[-1] == {'done': 2, 'total': 2, 'label': 'Done'}  # the build's progress reached the panel

# 2. A follow-up replaces v1 (one group, old parameters deleted first) and the model sees the history
SP.replies = [_design_dsl(60)]
H.act('send', text='make it 60 mm')
H.pump(H.idle)
t = H.last_ai()
assert t['status'] == 'done' and t['version'] == 2 and t['replaced'] == 1, t
assert len(groups()) == 1 and ' v2 ' in groups()[0], groups()
assert H.design.userParameters.d['cube_w'].expression == '60 mm'
assert [m['role'] for m in SP.seen[-1]] == ['system', 'user', 'assistant', 'user']
assert json.loads(SP.seen[-1][2]['content'])['parameters']['cube_w'] == '40 mm'

# 3. A rebuild that keeps failing self-heals twice, then gives up; Fusion's rollback keeps v2
builds_before = H.builds
SP.replies = [_design_dsl(1, name='bad')] * 3
H.act('send', text='break it')
H.pump(H.idle)
t = H.last_ai()
assert t['status'] == 'error' and len(t['attempts']) == 2, t
assert 'no closed profiles' in t['error'].splitlines()[0]
assert H.builds - builds_before == 3  # default: 2 automatic fixes
assert len(groups()) == 1 and ' v2 ' in groups()[0], groups()
assert H.design.userParameters.d['cube_w'].expression == '60 mm'
store = e2e._store()
assert [m['role'] for m in store.active().messages] == ['user', 'assistant', 'user', 'assistant']  # failed turn rolled back

# 4. Retry the failed turn after the model behaves
SP.replies = [_design_dsl(70)]
H.act('retry', turn_id=t['id'])
H.pump(H.idle)
t = H.last_ai()
assert t['status'] == 'done' and t['version'] == 3 and t['replaced'] == 2 and t['attempts'] == [], t

# 5. User features after our group: ask first; "replace" keeps their features
H.design.timeline.add_loose(2)
SP.replies = [_design_dsl(80)]
H.act('send', text='80 mm please')
H.pump(lambda: H.last_ai()['status'] == 'confirm')
assert H.last_ai()['confirm'] == {'count': 2}
assert e2e._busy()
H.act('confirm_replace', turn_id=H.last_ai()['id'], choice='replace')
H.pump(H.idle)
t = H.last_ai()
assert t['status'] == 'done' and t['version'] == 4 and t['replaced'] == 3
assert len(groups()) == 1 and H.design.timeline.count == 2 + 2  # their 2 features + our 2

# 6. Parameter edit goes straight to Fusion, and the model hears about it on the next message
H.act('set_param', name='cube_w', expr='85 mm')
assert H.panel[-1] == {**H.panel[-1], 'type': 'param', 'name': 'cube_w', 'ok': True}
assert H.design.userParameters.d['cube_w'].expression == '85 mm'
H.act('set_param', name='cube_w', expr='lots')
assert H.panel[-1]['ok'] is False and 'valid' in H.panel[-1]['error']
assert H.design.userParameters.d['cube_w'].expression == '85 mm'

# 7. Undo in Fusion removed v4 and brought back v3: the next build replaces v3, not "nothing"
H.design.timeline.groups[0].name = H.design.timeline.groups[0].name.replace(' v4 ', ' v3 ')
SP.replies = [_design_dsl(90)]
H.act('send', text='90 mm')
H.pump(lambda: H.last_ai()['status'] in ('confirm', 'done', 'error'))
if H.last_ai()['status'] == 'confirm':
    H.act('confirm_replace', turn_id=H.last_ai()['id'], choice='replace')
    H.pump(H.idle)
t = H.last_ai()
assert t['status'] == 'done' and t['replaced'] == 3 and len(groups()) == 1, (t, groups())
assert 'I changed the design manually' in SP.seen[-1][-1]['content'] and '85 mm' in SP.seen[-1][-1]['content']

# 8. Restore an old version and apply edited JSON: both replace, no model call
calls = len(SP.seen)
H.act('restore_version', n=1)
H.pump(H.idle)
t = H.last_ai()
assert t['kind'] == 'restore' and t['restored_from'] == 1 and t['status'] == 'done'
assert H.design.userParameters.d['cube_w'].expression == '40 mm' and len(groups()) == 1
H.act('apply_json', text=json.dumps(_design_dsl(33)))
H.pump(H.idle)
assert H.last_ai()['kind'] == 'json' and H.design.userParameters.d['cube_w'].expression == '33 mm'
assert len(SP.seen) == calls and len(groups()) == 1
H.act('apply_json', text='{"timeline": []}')
assert H.panel[-1]['type'] == 'toast' and 'non-empty' in H.panel[-1]['text']

# 9. Stop while the model is thinking: turn marked stopped, request removed from history
msgs_before = len(e2e._store().active().messages)
SP.replies = ['BLOCK']
H.act('send', text='something slow')
assert e2e._busy()
H.act('stop')
assert not e2e._busy() and H.last_ai()['status'] == 'stopped'
assert len(e2e._store().active().messages) == msgs_before
H.pump(lambda: H.events.empty(), timeout=2)  # the worker's late "stopped" result is ignored
assert H.last_ai()['status'] == 'stopped'

# 10. Chats are saved in the design and come back after reopening it
H.pump(lambda: True)
saved_json = H.design.attributes.itemByName('VibeShaper', 'chats').value
reloaded = chat_mod.ChatStore.from_json(saved_json)
assert reloaded.active().title == 'a 40 mm cube' and len(reloaded.active().versions) == 7
assert 'api_key' not in saved_json
H.act('new_chat')
assert H.chat_view()['turns'] == []
H.act('ready')
st = H.panel[-1]
assert st['type'] == 'state' and len(st['chats']) == 1 and st['chats'][0]['versions'] == 7
H.act('switch_chat', id=st['chats'][0]['id'])
assert H.chat_view()['title'] == 'a 40 mm cube'

# 11. With automatic fixes turned off in Settings, the first failed build is final
E2E_GENERAL['auto_fix'] = 0
builds_before = H.builds
SP.replies = [_design_dsl(1, name='bad')]
H.act('send', text='break it again')
H.pump(H.idle)
t = H.last_ai()
assert t['status'] == 'error' and t['attempts'] == [] and H.builds - builds_before == 1, t
E2E_GENERAL['auto_fix'] = 2

# 12b. Removing the previous version fails for a reason the model can't fix: no self-healing
_real_delete = e2e.dsl.delete_version


def _broken_delete(design, group_name, param_names=(), occurrences=()):
    raise RuntimeError('2 : InternalValidationError : res')


e2e.dsl.delete_version = _broken_delete
calls_before = len(SP.seen)
builds_before = H.builds
SP.replies = [_design_dsl(90)]
H.act('send', text='make it 90 mm')
H.pump(H.idle)
t = H.last_ai()
assert t['status'] == 'error' and t['attempts'] == [], t
assert len(SP.seen) - calls_before == 1 and H.builds - builds_before == 1  # model asked once, built once
assert 'previous version' in t['error'].splitlines()[0], t['error']
e2e.dsl.delete_version = _real_delete

# 13. Build modes. New chats default to their own component, reused by every version.
def _ring(size):
    d = _design_dsl(size, name='spacer_ring')
    d['parameters'] = {'ring_w': f'{size} mm'}
    return d


H.act('new_chat')
BUILT_INTO.clear()
occs_before = len(H.design.rootComponent.occs)
SP.replies = [_ring(10), _ring(12)]
H.act('send', text='a spacer ring')
H.pump(H.idle)
assert H.last_ai()['status'] == 'done', H.last_ai()
H.act('send', text='a bit bigger')
H.pump(H.idle)
assert H.last_ai()['status'] == 'done' and H.last_ai()['replaced'] is not None, H.last_ai()
assert BUILT_INTO == ['spacer ring', 'spacer ring'], BUILT_INTO
occs = H.design.rootComponent.occs
assert len(occs) == occs_before + 1 and H.chat_view()['target']['occ'] == occs[-1].entityToken
v = H.chat_view()['versions'][-1]
assert v['placement'] == {'mode': 'component', 'label': 'spacer ring'}, v

# New body: built in the root component
H.act('set_target', mode='new_body')
assert H.chat_view()['target']['mode'] == 'new_body'
SP.replies = [_ring(14)]
H.act('send', text='bigger again')
H.pump(H.idle)
assert BUILT_INTO[-1] is None and H.chat_view()['versions'][-1]['placement']['mode'] == 'new_body'

# Back to component mode: the chat's existing component is reused, not a new one
H.act('set_target', mode='component')
SP.replies = [_ring(16)]
H.act('send', text='back into its component')
H.pump(H.idle)
assert H.last_ai()['status'] == 'done', H.last_ai()
assert BUILT_INTO[-1] == 'spacer ring' and len(H.design.rootComponent.occs) == occs_before + 1
H.act('set_target', mode='join')  # unknown modes are ignored
assert H.chat_view()['target']['mode'] == 'component'

# Part Design documents hold one component: build as new bodies, tell the panel the option is unavailable
H.design.designIntent = 0
H.act('ready')
assert [e for e in H.panel if e['type'] == 'state'][-1]['components'] is False
occs_now = len(H.design.rootComponent.occs)
SP.replies = [_ring(20)]
H.act('send', text='in a part document')
H.pump(H.idle)
assert H.last_ai()['status'] == 'done', H.last_ai()
assert BUILT_INTO[-1] is None and len(H.design.rootComponent.occs) == occs_now
assert H.chat_view()['versions'][-1]['placement']['mode'] == 'new_body'
assert H.chat_view()['target']['mode'] == 'component'  # the chat's choice is kept for assembly documents
del H.design.designIntent

# Progress is shown in the panel only; Fusion's own progress bar would sit on top of it
assert H.progress_bar == [], H.progress_bar

# 12. Saving a provider's settings tells the panel whether it is ready to use
_e2e_saved = {}
e2e._save_settings = lambda s: _e2e_saved.update(s)
H.act('save_provider', provider='scripted', values={})
assert H.panel[-1] == {'type': 'provider_status', 'provider': 'scripted', 'configured': True}, H.panel[-1]
st = [e for e in H.panel if e['type'] == 'state'][-1]
assert st['general'] == {'theme': 'system', 'auto_fix': 2, 'default_mode': 'component'}
assert {p['id']: p['configured'] for p in st['providers']}['scripted'] is True

# 14. Think is sent only to models that report they can think; unknown models get the user's choice
E2E_OPTS['m'] = {'think': True}
H.act('new_chat')
_think_dsl = {'parameters': {'think_w': '12 mm'}, 'timeline': [{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'think_w'}]}]}
for caps, expect in (({'thinking': False}, False), ({'thinking': True}, True), (None, True)):
    if caps is None:
        e2e._models_cache.pop('scripted', None)
    else:
        e2e._models_cache['scripted'] = [dict({'id': 'm', 'label': 'm', 'images': False, 'tools': False}, **caps)]
    SP.replies = [_think_dsl]
    H.act('send', text='again')
    H.pump(H.idle)
    assert H.last_ai()['status'] == 'done', H.last_ai()
    assert SP.opts[-1].think is expect, (caps, SP.opts[-1])
assert SP.opts[-1].tools is not None and 'web_search' in [x.name for x in SP.opts[-1].tools]  # unknown model (caps=None) still gets tools
E2E_OPTS.clear()
e2e._models_cache.clear()

# 15. A model that can use tools looks at the design first; the panel shows what it looked at,
#     and the saved chat keeps only the request and the final design
_caps = lambda tools: [{'id': 'm', 'label': 'm', 'images': False, 'thinking': False, 'tools': tools}]
e2e._models_cache['scripted'] = _caps(True)
H.act('new_chat')
_lid = {'parameters': {'lid_w': '30 mm'}, 'timeline': [{'op': 'sketch', 'id': 's', 'plane': 'xy',
        'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'lid_w'}]}]}
SP.replies = [e2e.providers.Reply('Checking what you selected.', [e2e.providers.ToolCall('t1', 'get_selection', {})]), _lid]
SP.seen.clear()
SP.opts.clear()
H.act('send', text='a lid for the selected box')
H.pump(H.idle)
t = H.last_ai()
assert t['status'] == 'done', t
assert t['tools'] == [{'name': 'get_selection', 'label': 'Checked your selection'}], t.get('tools')
assert any(e.get('tool') for e in H.panel if e.get('type') == 'stream')
assert SP.opts[0].tools is not None and 'get_overview' in [x.name for x in SP.opts[0].tools]
assert 'get_overview' in SP.seen[0][0]['content']  # the toolkit's note is in the system prompt
assert SP.seen[1][-1]['role'] == 'tool' and json.loads(SP.seen[1][-1]['content'])['total'] == 0
_c = e2e._store().active()
assert [m['role'] for m in _c.messages] == ['user', 'assistant'] and 'tool_calls' not in _c.messages[-1]
assert 'design' in e2e._store().tool_state  # each toolkit's state is kept with the document
assert 'tool_state' in json.loads(e2e._store().to_json())

# 15a. Off-main-thread tools (WebToolkit, main_thread=False) run on the worker thread and still report to the panel
_worker_threads = []
with unittest.mock.patch('urllib.request.urlopen',
                         side_effect=lambda req, timeout=None: (_worker_threads.append(threading.current_thread()),
                                                                _mock_web_open(req, timeout))[1]):
    SP.replies = [e2e.providers.Reply('Searching specs.', [
        e2e.providers.ToolCall('w1', 'web_search', {'query': 'Raspberry Pi 5 dimensions'})]), _lid]
    SP.seen.clear()
    H.act('send', text='a Raspberry Pi 5 tray')
    H.pump(H.idle)
t_web = H.last_ai()
assert t_web['status'] == 'done', t_web
assert t_web['tools'] == [{'name': 'web_search', 'label': 'Searched the web for “Raspberry Pi 5 dimensions” · 2'}]
assert _worker_threads and all(th is not threading.main_thread() for th in _worker_threads)
assert '85 mm x 56 mm' in SP.seen[1][-1]['content']
_e2e_log_txt = e2e.llm.LOG_FILE.read_text(encoding='utf-8')
assert 'TOOL CALL (scripted/m): web_search(' in _e2e_log_txt and '--- TOOLS ---' in _e2e_log_txt

# 15b. A toolkit that needs images is offered only to models that can see them
class _NeedsEyes(e2e.toolbox.BaseToolkit):
    id, needs = 'zz_eyes', ('images',)

    def tools(self):
        return [{'name': 'zz_look', 'description': 'Look.', 'parameters': {'type': 'object', 'properties': {}}}]


e2e.toolbox.register_toolkit(_NeedsEyes())
for _imgs in (False, True):
    e2e._models_cache['scripted'] = [dict(_caps(True)[0], images=_imgs)]
    SP.replies = [dict(_lid, parameters={'lid_w': f'{31 + _imgs} mm'})]
    SP.opts.clear()
    H.act('send', text='again')
    H.pump(H.idle)
    assert ('zz_look' in [x.name for x in SP.opts[0].tools]) == _imgs
e2e.toolbox.unregister_toolkit('zz_eyes')
e2e._models_cache['scripted'] = _caps(True)

# 16. A model without tools gets a picture of the design with its request (only for that request)
e2e._models_cache['scripted'] = _caps(False)
_real_summary = e2e._design_summary
e2e._design_summary = lambda kits: 'SUMMARY-OF-DESIGN' if any(k.id == 'design' for k in kits) else ''
SP.replies = [dict(_lid, parameters={'lid_w': '32 mm'})]
SP.seen.clear()
SP.opts.clear()
H.act('send', text='a bit wider')
H.pump(H.idle)
assert H.last_ai()['status'] == 'done', H.last_ai()
assert SP.opts[0].tools is None and 'get_overview' not in SP.seen[0][0]['content']
assert SP.seen[0][-1]['content'].startswith('a bit wider') and SP.seen[0][-1]['content'].endswith('SUMMARY-OF-DESIGN')
assert _c.messages[-2] == {'role': 'user', 'content': 'a bit wider'}  # not saved into the chat
e2e._design_summary = _real_summary
assert e2e._design_summary(e2e.toolbox.get_all_toolkits()) == ''  # nothing to tell about the stub design
e2e._models_cache.clear()


# 17. Deleting a chat removes the conversation from the design but leaves its geometry alone
_deleted_versions = []
_real_delete_version = e2e.dsl.delete_version
e2e.dsl.delete_version = lambda *a, **k: _deleted_versions.append(a)
H.act('ready')
_chats = H.panel[-1]['chats']
assert len(_chats) >= 2
_gone, _shown = _chats[0]['id'], H.chat_view()['id']
e2e._job['active'] = True  # not while something is running
H.act('delete_chat', id=_gone)
e2e._job['active'] = False
assert H.panel[-1]['type'] == 'toast' and e2e._store().get(_gone)
H.act('delete_chat', id=_gone)
H.pump(lambda: True)
assert e2e._store().get(_gone) is None and _deleted_versions == []
_last_chat = [e for e in H.panel if e.get('type') == 'chat'][-1]
assert _gone not in [x['id'] for x in _last_chat['chats']]
assert {'type': 'toast', 'text': 'Chat deleted'} in H.panel[-3:]
assert _gone not in H.design.attributes.itemByName('VibeShaper', 'chats').value
assert H.chat_view()['id'] == (_shown if _shown != _gone else e2e._store().active().id)
H.act('delete_chat', id='no-such-chat')  # nothing happens
e2e.dsl.delete_version = _real_delete_version

# 18. Assemblies: a parameter that moves copies rebuilds the design (Fusion wouldn't move them);
# any other parameter goes straight to Fusion as before
H.act('new_chat')
_asm = {'name': 'table', 'parameters': {'tbl_leg': '40 mm', 'tbl_x': '100 mm'}, 'timeline': [], 'components': [
    {'id': 'leg', 'timeline': [
        {'op': 'sketch', 'id': 's', 'plane': 'xy',
         'entities': [{'type': 'center_rectangle', 'center': [0, 0], 'width': 'tbl_leg', 'height': 'tbl_leg'}]},
        {'op': 'extrude', 'sketch': 's', 'distance': 'tbl_leg', 'mode': 'new_body'}]}],
    'instances': [{'component': 'leg', 'position': ['tbl_x', 0, 0]}, {'component': 'leg', 'position': ['-tbl_x', 0, 0]}]}
H.act('send', text=json.dumps(_asm))
H.pump(H.idle)
_c = e2e._store().active()
assert H.last_ai()['status'] == 'done' and _c.current_version()['n'] == 1, H.last_ai()
H.act('set_param', name='tbl_leg', expr='45 mm')
H.pump(H.idle)
assert H.panel[-1]['ok'] is True and _c.current_version()['n'] == 1     # only the leg's size: no rebuild
_v1_group = _c.current_version()['group_name']
H.act('set_param', name='tbl_x', expr='120 mm')
H.pump(H.idle)
assert _c.current_version()['n'] == 2 and H.last_ai()['status'] == 'done', H.last_ai()
assert _c.current_version()['dsl']['parameters'] == {'tbl_leg': '45 mm', 'tbl_x': '120 mm'}
assert H.design.userParameters.d['tbl_x'].expression == '120 mm'
assert _v1_group not in [g.name for g in H.design.timeline.groups]  # v1 replaced

# 19. Feature & sketch entity plugins: core stays plugin-neutral and dynamic registration updates
# JSON_SCHEMA (preserving object identity) and llm.SYSTEM / llm.system_prompt() live.
import features as _feat_reg
import features.entities as _ent_reg

_all_feats = _feat_reg.get_all_features()
_feat_ops = [f.op for f in _all_feats]
assert len(_feat_ops) == 16
assert [(f.order, f.op) for f in _all_feats] == sorted((f.order, f.op) for f in _all_feats)

_all_ents = _ent_reg.get_all_entities()
_ent_types = [e.type for e in _all_ents]
assert len(_ent_types) == 9
assert [(e.order, e.type) for e in _all_ents] == sorted((e.order, e.type) for e in _all_ents)

for _f in ('dsl.py', 'VibeShaper.py', 'bom.py', 'chat.py', 'userdata.py',
           'features/__init__.py', 'features/base.py', 'features/entities/__init__.py',
           'features/entities/base.py', 'shapes/__init__.py', 'shapes/base.py', 'shapes/_json.py'):
    _src = (_HERE / _f).read_text(encoding='utf-8')
    for _op in _feat_ops:
        assert f"'{_op}'" not in _src and f'"{_op}"' not in _src, f'{_f} hardcodes feature op {_op!r}'
for _f in ('dsl.py', 'VibeShaper.py', 'bom.py', 'chat.py', 'userdata.py',
           'features/__init__.py', 'features/base.py', 'features/sketch.py',
           'features/entities/__init__.py', 'features/entities/base.py',
           'shapes/__init__.py', 'shapes/base.py', 'shapes/_json.py'):
    _src = (_HERE / _f).read_text(encoding='utf-8')
    for _et in _ent_types:
        assert f"'{_et}'" not in _src and f'"{_et}"' not in _src, f'{_f} hardcodes entity type {_et!r}'

_orig_schema_id = id(dsl_mod.JSON_SCHEMA)
_orig_tl_id = id(dsl_mod.JSON_SCHEMA['properties']['timeline'])

class _DummyFeature(_feat_reg.BaseFeature):
    op = 'zz_loft'
    name = 'ZZ Loft'
    order = 999
    prompt = 'ZZ Loft: {"op": "zz_loft", "zz_rail": "rail_id"}'
    rules = '- Prefer zz_loft for smooth custom lofts.'
    schema = {'zz_rail': {'type': 'string'}}

    def pattern_copies(self, step, fid, ev):
        return 3 if step.get('feature') == fid else 1

_feat_reg.register_feature(_DummyFeature())
try:
    assert id(dsl_mod.JSON_SCHEMA) == _orig_schema_id
    assert id(dsl_mod.JSON_SCHEMA['properties']['timeline']) == _orig_tl_id
    assert dsl_mod.JSON_SCHEMA['properties']['components']['items']['properties']['timeline'] is dsl_mod.JSON_SCHEMA['properties']['timeline']
    _tl_props = dsl_mod.JSON_SCHEMA['properties']['timeline']['items']['properties']
    assert 'zz_loft' in _tl_props['op']['enum'] and 'zz_rail' in _tl_props
    assert 'zz_loft' in llm.SYSTEM and 'Prefer zz_loft' in llm.SYSTEM
    assert 'zz_loft' in llm.system_prompt()
    validate({'parameters': {}, 'timeline': [{'op': 'zz_loft', 'zz_rail': 'r1'}]})
    _custom_bom = bom_mod.collect({'parameters': {}, 'timeline': [
        {'op': 'nema_motor', 'id': 'mot1', 'size': 17, 'length': 40},
        {'op': 'zz_loft', 'feature': 'mot1'},
    ]})
    assert [r for r in _custom_bom if 'NEMA' in r['Item']][0]['Qty'] == 3
finally:
    _feat_reg.unregister_feature('zz_loft')

_tl_props_after = dsl_mod.JSON_SCHEMA['properties']['timeline']['items']['properties']
assert 'zz_loft' not in _tl_props_after['op']['enum'] and 'zz_rail' not in _tl_props_after
assert 'zz_loft' not in llm.SYSTEM

_drawn_custom = []
class _DummyEntity(_ent_reg.BaseEntity):
    type = 'zz_oval'
    name = 'ZZ Oval'
    order = 999
    required = ('zz_major',)
    prompt = '{"type": "zz_oval", "zz_major": d}'
    schema = {'zz_major': {'type': ['string', 'number']}}

    def draw(self, sk, entity, ctx):
        _drawn_custom.append(entity['zz_major'])
        ctx.register(entity, ['oval'])

_ent_reg.register_entity(_DummyEntity())
try:
    assert id(dsl_mod.JSON_SCHEMA) == _orig_schema_id
    _ent_props = dsl_mod.JSON_SCHEMA['properties']['timeline']['items']['properties']['entities']['items']['properties']
    assert 'zz_oval' in _ent_props['type']['enum'] and 'zz_major' in _ent_props
    assert 'zz_oval' in llm.SYSTEM and 'zz_oval' in llm.system_prompt()
    validate({'parameters': {}, 'timeline': [{'op': 'sketch', 'id': 's', 'plane': 'xy',
                                              'entities': [{'type': 'zz_oval', 'zz_major': 12}]}]})
    _ent_map = {}
    _ent_reg.draw(MockSketchObj(), {'type': 'zz_oval', 'id': 'ov', 'zz_major': '10 mm'},
                  dummy_ex, dummy_cm, dummy_pt, _ent_map)
    assert _drawn_custom == ['10 mm'] and _ent_map['ov'] == ['oval']
finally:
    _ent_reg.unregister_entity('zz_oval')

_ent_props_after = dsl_mod.JSON_SCHEMA['properties']['timeline']['items']['properties']['entities']['items']['properties']
assert 'zz_oval' not in _ent_props_after['type']['enum'] and 'zz_major' not in _ent_props_after
assert 'zz_oval' not in llm.SYSTEM

# ----- Declarative .json shape macros + reload -----
for _jop in ('nema_motor', 'pillow_block', 'spindle', 'lead_screw'):
    assert isinstance(shape_registry.get_shape(_jop), shape_registry.JsonShape), _jop
assert isinstance(shape_registry.get_shape('lead_nut'), shape_registry.BaseShape)
assert not isinstance(shape_registry.get_shape('lead_nut'), shape_registry.JsonShape)

# A plain single-part design JSON becomes a parametric shape by adding "op" and "prompt",
# with auto-prefixed parameters/IDs, preserved sketch-local entity IDs, caller overrides, and nested shapes.
_macro_design = {
    'op': 'zz_bracket',
    'name': 'ZZ Bracket',
    'order': 999,
    'prompt': ['{"op": "zz_bracket", "id": name}  A bracket with curved cam cutout and nested bolt holes.'],
    'parameters': {'inner_w': '20 mm', 'wall': '4 mm', 'outer_w': 'inner_w + 2 * wall', 'holes_n': 2},
    'timeline': [
        {'op': 'sketch', 'id': 'sk', 'plane': 'xy', 'entities': [
            {'type': 'center_rectangle', 'center': [0, 0], 'width': 'outer_w', 'height': 'wall * 5'},
            {'type': 'circle', 'id': 'tab_hole_r', 'center': ['outer_w / 2 - wall', 0], 'diameter': '3 mm'},
            {'type': 'spline', 'id': 'cam_loop', 'points': [[0, 'wall'], ['wall', 0], [0, '-wall'], ['-wall', 0]], 'closed': True},
        ]},
        {'op': 'extrude', 'id': 'pad', 'sketch': 'sk', 'distance': 'wall', 'mode': 'new_body'},
        {'op': 'bolt_hole', 'id': 'bh', 'size': 'M5', 'depth': 'wall', 'center': ['-inner_w / 4', 0],
         'screw': {'length': 12}},
        {'op': 'linear_pattern', 'id': 'fin', 'feature': 'bh', 'axis': 'x', 'quantity': 'holes_n', 'distance': '10 mm'},
    ],
}
with tempfile.TemporaryDirectory() as _jdir:
    _jpath = pathlib.Path(_jdir) / 'zz_bracket.json'
    _jpath.write_text(json.dumps(_macro_design), encoding='utf-8')
    _jshape = shape_registry.load_json_shape(_jpath)
shape_registry.register_shape(_jshape)
try:
    _jprops = dsl_mod.JSON_SCHEMA['properties']['timeline']['items']['properties']
    assert 'zz_bracket' in _jprops['op']['enum'] and 'inner_w' in _jprops and 'holes_n' in _jprops
    assert 'zz_bracket' in llm.SYSTEM
    _jd = {'parameters': {'custom_w': '30 mm'}, 'timeline': [
        {'op': 'zz_bracket', 'id': 'b1', 'inner_w': 'custom_w'},
        {'op': 'linear_pattern', 'feature': 'b1', 'axis': 'y', 'quantity': 3, 'distance': '40 mm'},
    ]}
    validate(_jd)
    _jx = dsl_mod.expand_shapes(_jd)
    assert not any(shape_registry.get_shape(s['op']) for s in _jx['timeline'])
    assert _jx['parameters']['b1_inner_w'] == '(custom_w)'
    assert _jx['parameters']['b1_outer_w'] == 'b1_inner_w + 2 * b1_wall'
    assert _jx['parameters']['b1_holes_n'] == 2
    _jby = {s.get('id'): s for s in _jx['timeline']}
    assert _jby['b1_sk']['entities'][1]['id'] == 'tab_hole_r'
    assert _jby['b1_sk']['entities'][2]['points'] == [[0, 'b1_wall'], ['b1_wall', 0], [0, '-b1_wall'], ['-b1_wall', 0]]
    _jv, _jev = _eval_params(_jx['parameters'])
    assert len(_sketch_loops(_jby['b1_sk']['entities'], _jev)) == 3  # rectangle + circle + closed spline loop
    assert abs(_jv['b1_outer_w'] - 38.0) < 1e-9  # 30 + 2 * 4
    assert _jby['b1_pad']['id'] == 'b1_pad' and _jby['b1']['op'] == 'linear_pattern'
    assert _jby['b1_bh']['mode'] == 'cut' and 'b1_bh_sk' in _jby
    _jbom = _bom(_jd)
    assert ('Made', 'Main part') in _jbom
    assert _jbom[('Fasteners', 'M5x12 socket head cap screw (ISO 4762)')]['Qty'] == 6  # 2 internal x 3 outer copies
finally:
    shape_registry.unregister_shape('zz_bracket')
assert 'zz_bracket' not in dsl_mod.JSON_SCHEMA['properties']['timeline']['items']['properties']['op']['enum']
assert 'zz_bracket' not in llm.SYSTEM

# Cyclic .json shapes are rejected rather than looping indefinitely
_cyc_a = shape_registry.JsonShape({'op': 'zz_cyc_a', 'timeline': [{'op': 'zz_cyc_b', 'id': 'x'}]})
_cyc_b = shape_registry.JsonShape({'op': 'zz_cyc_b', 'timeline': [{'op': 'zz_cyc_a', 'id': 'y'}]})
shape_registry.register_shape(_cyc_a)
shape_registry.register_shape(_cyc_b)
try:
    _fails({'parameters': {}, 'timeline': [{'op': 'zz_cyc_a', 'id': 'top'}]}, 'maximum depth')
finally:
    shape_registry.unregister_shape('zz_cyc_a')
    shape_registry.unregister_shape('zz_cyc_b')

_before_ops = [s.op for s in shape_registry.get_all_shapes()]
shape_registry = importlib.reload(shape_registry)
assert [s.op for s in shape_registry.get_all_shapes()] == _before_ops

# ----- Per-component sibling timeline groups + reverse-order collapsing -----
class _SlotItem:
    def __init__(self, tag, timeline):
        self.tag, self._tl = tag, timeline
        self.isGroup, self.parentGroup = False, None
        self._index = -1
        self.refuse = False
        self.entity = SimpleNamespace(deleteMe=self._delete_entity)

    @property
    def index(self):
        if self._index < 0:
            raise RuntimeError('2 : InternalValidationError : res >= 0')
        return self._index

    @index.setter
    def index(self, val):
        self._index = val

    def _delete_entity(self):
        if self.refuse:
            raise RuntimeError('3 : could not delete')
        if self in self._tl.slots:
            self._tl.slots.remove(self)
        if self.parentGroup and self in self.parentGroup._items:
            self.parentGroup._items.remove(self)
        self._tl._reindex()
        return True


class _SlotGroup:
    def __init__(self, name, items, timeline):
        self.name, self._items, self._tl = name, list(items), timeline
        self.isGroup, self.parentGroup = True, None
        self.isCollapsed, self.isSuppressed, self.refuse_delete = False, False, False
        self._index = -1
        for it in self._items:
            it.parentGroup = self
            it.index = -1

    @property
    def index(self):
        if self._index < 0:
            raise RuntimeError('2 : InternalValidationError : res >= 0')
        return self._index

    @index.setter
    def index(self, val):
        self._index = val

    count = property(lambda self: len(self._items))

    def item(self, k):
        return self._items[k]

    def deleteMe(self, with_contents=True):
        if with_contents and self.refuse_delete:
            raise RuntimeError('2 : InternalValidationError : res')
        self._tl.deleted_order.append(self.name)
        if self in self._tl.groups:
            self._tl.groups.remove(self)
        if self in self._tl.slots:
            self._tl.slots.remove(self)
        if with_contents:
            self._items.clear()
        else:
            for it in self._items:
                it.parentGroup = None
        self._tl._reindex()
        return True


class _SlotGroupsColl:
    def __init__(self, tl):
        self._tl = tl

    count = property(lambda self: len(self._tl.groups))

    def item(self, k):
        return self._tl.groups[k]

    def add(self, start_idx, end_idx):
        slots = self._tl.slots
        # Real Fusion rejects invalid ranges, single items (sometimes), and nested groups
        if start_idx < 0 or end_idx >= len(slots) or start_idx >= end_idx:
            raise RuntimeError(f'bad group range {start_idx}..{end_idx}')
        span = slots[start_idx:end_idx + 1]
        if any(it.isGroup for it in span):
            raise RuntimeError('nested timeline group')
        g = _SlotGroup('', span, self._tl)
        slots[start_idx:end_idx + 1] = [g]
        self._tl.groups.append(g)
        self._tl._reindex()
        return g


class _SlotTimeline:
    def __init__(self):
        self.slots, self.groups, self.deleted_order = [], [], []
        self.moved_to_end = False

    count = property(lambda self: len(self.slots))
    markerPosition = property(lambda self: len(self.slots))
    timelineGroups = property(lambda self: _SlotGroupsColl(self))

    def item(self, k):
        return self.slots[k]

    def moveToEnd(self):
        self.moved_to_end = True

    def _reindex(self):
        for i, s in enumerate(self.slots):
            s.index = i

    def append_item(self, tag):
        it = _SlotItem(tag, self)
        self.slots.append(it)
        self._reindex()
        return it


class _SlotParams:
    def __init__(self):
        self.d = {}

    count = property(lambda self: len(self.d))

    def item(self, k):
        return list(self.d.values())[k]

    def itemByName(self, name):
        return self.d.get(name)

    def add(self, name, val, unit, comment):
        p = SimpleNamespace(name=name, expression=val, unit=unit)
        p.deleteMe = lambda: (self.d.pop(name, None) is not None)
        self.d[name] = p
        return p


class _SlotComp:
    xYConstructionPlane = 'xy'
    xZConstructionPlane = 'xz'
    yZConstructionPlane = 'yz'
    xConstructionAxis = 'x'
    yConstructionAxis = 'y'
    zConstructionAxis = 'z'

    def __init__(self, design, name):
        self._design, self.name = design, name
        self.occurrences = SimpleNamespace(
            addNewComponent=self._add_new,
            addExistingComponent=self._add_existing,
        )

    def _add_new(self, m):
        comp = _SlotComp(self._design, f'Comp{len(self._design._reg) + 1}')
        tok = f'occ_tok_{len(self._design._reg)}'
        occ = SimpleNamespace(component=comp, isValid=True, entityToken=tok, name='')
        self._design._reg[tok] = occ
        self._design.timeline.append_item(('occ', tok))
        return occ

    def _add_existing(self, comp, m):
        tok = f'occ_tok_{len(self._design._reg)}'
        occ = SimpleNamespace(component=comp, isValid=True, entityToken=tok, name='')
        self._design._reg[tok] = occ
        self._design.timeline.append_item(('occ', tok))
        return occ


class _SlotDesign:
    def __init__(self):
        self.designType = mock_fusion.DesignTypes.ParametricDesignType
        self.timeline = _SlotTimeline()
        self.userParameters = _SlotParams()
        self.unitsManager = SimpleNamespace(
            isValidExpression=lambda s, u: True,
            evaluateExpression=lambda s, u: 1.0,
        )
        self._reg = {}
        self.rootComponent = _SlotComp(self, 'root')

    def findEntityByToken(self, tok):
        e = self._reg.get(tok)
        return [e] if e is not None else []


class _FakeMatrix:
    @staticmethod
    def create():
        return _FakeMatrix()

    def setToRotation(self, a, v, o):
        pass

    def transformBy(self, r):
        pass

    translation = None


class _SlotStepFeature(_feat_reg.BaseFeature):
    op = 'zz_step'
    name = 'ZZ Step'
    order = 999

    def execute(self, step, ctx):
        ctx.root._design.timeline.append_item(('step', ctx.root.name, step.get('id')))


_saved_adsk = {
    'Matrix3D': getattr(mock_core, 'Matrix3D', None),
    'ValueInput': getattr(mock_core, 'ValueInput', None),
    'Vector3D': getattr(mock_core, 'Vector3D', None),
    'Point3D_create': getattr(mock_core.Point3D, 'create', None),
    'FeatureOperations': getattr(mock_fusion, 'FeatureOperations', None),
}
mock_core.Matrix3D = _FakeMatrix
mock_core.ValueInput = SimpleNamespace(createByString=lambda s: s)
mock_core.Vector3D = SimpleNamespace(create=lambda x, y, z: (x, y, z))
mock_core.Point3D.create = staticmethod(lambda x, y, z: (x, y, z))
mock_fusion.FeatureOperations = SimpleNamespace(
    NewBodyFeatureOperation=0, JoinFeatureOperation=1,
    CutFeatureOperation=2, IntersectFeatureOperation=3,
)
_feat_reg.register_feature(_SlotStepFeature())
try:
    # 1. Single-part build still produces one group named exactly `group_name`
    _sdes = _SlotDesign()
    _sinfo = dsl.execute(_sdes, {'parameters': {}, 'timeline': [
        {'op': 'zz_step', 'id': 'a'}, {'op': 'zz_step', 'id': 'b'}]}, group_name='VibeShaper · Solo · v1 [s1]')
    assert _sinfo['group_name'] == 'VibeShaper · Solo · v1 [s1]'
    assert _sinfo['feature_count'] == 2
    assert [g.name for g in dsl.find_groups(_sdes, 'VibeShaper · Solo · v1 [s1]')] == ['VibeShaper · Solo · v1 [s1]']

    # 2. Multi-component assembly creates collapsed sibling groups in reverse index order
    _mdes = _SlotDesign()
    _mdsl = {
        'parameters': {'w': '10 mm'},
        'timeline': [{'op': 'zz_step', 'id': 'r1'}, {'op': 'zz_step', 'id': 'r2'}],
        'components': [
            {'id': 'left_b', 'name': 'Bracket', 'timeline': [{'op': 'zz_step', 'id': 'b1'}]},
            {'id': 'right_b', 'name': 'Bracket', 'timeline': [{'op': 'zz_step', 'id': 'b2'}]},
            {'id': 'cap', 'name': 'Cap', 'timeline': [{'op': 'zz_step', 'id': 'c1'}, {'op': 'zz_step', 'id': 'c2'}]},
        ],
        'instances': [
            {'component': 'left_b', 'position': ['w', 0, 0]},
            {'component': 'left_b', 'position': ['-w', 0, 0]},
            {'component': 'right_b', 'position': [0, 'w', 0]},
            {'component': 'cap', 'position': [0, 0, 'w']},
        ],
    }
    _minfo = dsl.execute(_mdes, _mdsl, group_name='VibeShaper · Asm · v1 [a1]')
    _expected_groups = [
        'VibeShaper · Asm · v1 [a1] / Root',
        'VibeShaper · Asm · v1 [a1] / Bracket (left_b)',
        'VibeShaper · Asm · v1 [a1] / Bracket (right_b)',
        'VibeShaper · Asm · v1 [a1] / Cap',
    ]
    _found = dsl.find_groups(_mdes, 'VibeShaper · Asm · v1 [a1]')
    assert _minfo['group_name'] == 'VibeShaper · Asm · v1 [a1]'
    assert _minfo['feature_count'] == 10  # 2 root steps + (2 occs + 1 step) + (1 occ + 1 step) + (1 occ + 2 steps)
    assert [g.name for g in _found] == _expected_groups
    assert all(g.isCollapsed for g in _found)
    assert dsl.find_group(_mdes, 'VibeShaper · Asm · v1 [a1]') is _found[0]
    assert dsl.find_groups(_mdes, 'VibeShaper') == []  # prefix separator avoids cross-chat matches
    assert [it.tag for it in _found[0]._items] == [('step', 'root', 'r1'), ('step', 'root', 'r2')]
    assert [it.tag[0] for it in _found[1]._items] == ['occ', 'occ', 'step']
    assert [it.tag[0] for it in _found[3]._items] == ['occ', 'step', 'step']

    # user_features_after ignores later VibeShaper groups and counts only user features after all siblings
    _mdes.timeline.append_item(('other', 1))
    _mdes.timeline.append_item(('other', 2))
    _og = _mdes.timeline.timelineGroups.add(_mdes.timeline.count - 2, _mdes.timeline.count - 1)
    _og.name = 'VibeShaper · Other · v1 [o1]'
    assert dsl.user_features_after(_mdes, 'VibeShaper · Asm · v1 [a1]') == 0
    _mdes.timeline.append_item(('user', 1))
    _mdes.timeline.append_item(('user', 2))
    assert dsl.user_features_after(_mdes, 'VibeShaper · Asm · v1 [a1]') == 2

    # delete_version removes every sibling group in reverse order, leaving other groups and user items intact
    assert dsl.delete_version(_mdes, 'VibeShaper · Asm · v1 [a1]', ['w'], _minfo['occurrences']) == 'deleted'
    assert _mdes.timeline.deleted_order == list(reversed(_expected_groups))
    assert [g.name for g in _mdes.timeline.groups] == ['VibeShaper · Other · v1 [o1]']
    assert _mdes.timeline.count == 3  # _og slot + 2 loose user items
    assert 'w' not in _mdes.userParameters.d

    # Fallback suppression applies across all un-deletable sibling groups
    _fdes = _SlotDesign()
    dsl.execute(_fdes, _mdsl, group_name='VibeShaper · Lock · v1 [l1]')
    for _g in dsl.find_groups(_fdes, 'VibeShaper · Lock · v1 [l1]'):
        _g.refuse_delete = True
        for _it in _g._items:
            _it.refuse = True
    assert dsl.delete_version(_fdes, 'VibeShaper · Lock · v1 [l1]', []) == 'suppressed'
    assert all(_g.isSuppressed for _g in dsl.find_groups(_fdes, 'VibeShaper · Lock · v1 [l1]'))

    # Fusion raises RuntimeError ("InternalValidationError : res >= 0") on .index for expanded
    # groups, collapsed children, or unreadable items; lookup and user_features_after stay safe.
    _edes = _SlotDesign()
    dsl.execute(_edes, {'parameters': {}, 'timeline': [
        {'op': 'zz_step', 'id': 'a'}, {'op': 'zz_step', 'id': 'b'}]}, group_name='VibeShaper · Exp · v1 [e1]')
    _eg = dsl.find_group(_edes, 'VibeShaper · Exp · v1 [e1]')
    _edes.timeline.slots[:1] = list(_eg._items)
    _edes.timeline._reindex()
    _eg._index = -1
    _bad_item = _edes.timeline.append_item(('unreadable', 0))
    _edes.timeline.append_item(('user', 1))
    _bad_item._index = -1
    assert dsl.find_groups(_edes, 'VibeShaper · Exp · v1 [e1]') == [_eg]
    assert dsl.find_group(_edes, 'VibeShaper · Exp · v1 [e1]') is _eg
    assert dsl.user_features_after(_edes, 'VibeShaper · Exp · v1 [e1]') == 1

    for _it in _eg._items:
        _it._index = -1
    assert dsl.find_groups(_edes, 'VibeShaper · Exp · v1 [e1]') == [_eg]
    assert dsl.user_features_after(_edes, 'VibeShaper · Exp · v1 [e1]') == 0
finally:
    _feat_reg.unregister_feature('zz_step')
    mock_core.Matrix3D = _saved_adsk['Matrix3D']
    mock_core.ValueInput = _saved_adsk['ValueInput']
    mock_core.Vector3D = _saved_adsk['Vector3D']
    if _saved_adsk['Point3D_create'] is None:
        delattr(mock_core.Point3D, 'create')
    else:
        mock_core.Point3D.create = _saved_adsk['Point3D_create']
    mock_fusion.FeatureOperations = _saved_adsk['FeatureOperations']

# 20. Pre-build failures in _prepare_build clear _busy() and fail the turn without hanging on "Building..."
def _pre_dsl(size):
    return {'name': 'pre_box', 'parameters': {'pre_w': f'{size} mm'}, 'timeline': [
        {'op': 'sketch', 'id': 's', 'plane': 'xy',
         'entities': [{'type': 'center_rectangle', 'center': [0, 0], 'width': 'pre_w', 'height': 'pre_w'}]},
        {'op': 'extrude', 'sketch': 's', 'distance': 'pre_w', 'mode': 'new_body'}]}


H.act('new_chat')
H.act('send', text=json.dumps(_pre_dsl(40)))
H.pump(H.idle)
assert H.last_ai()['status'] == 'done' and H.last_ai()['version'] == 1, H.last_ai()

_real_find_group = e2e.dsl.find_group
try:
    def _boom_find_group(design, name):
        raise RuntimeError('2 : InternalValidationError : res >= 0')

    e2e.dsl.find_group = _boom_find_group
    H.act('send', text=json.dumps(_pre_dsl(50)))
    assert not e2e._busy()
    _tj = H.last_ai()
    assert _tj['status'] == 'error'
    assert 'Could not prepare the build' in _tj['error'] and 'InternalValidationError' in _tj['error']
    assert H.panel[-1].get('type') != 'toast'

    SP.replies = [_pre_dsl(55)]
    H.act('send', text='make it 55 mm')
    H.pump(H.idle)
    assert not e2e._busy()
    _tm = H.last_ai()
    assert _tm['status'] == 'error' and _tm['attempts'] == []
    assert 'Could not prepare the build' in _tm['error'] and 'InternalValidationError' in _tm['error']
finally:
    e2e.dsl.find_group = _real_find_group

H.act('send', text=json.dumps(_pre_dsl(60)))
H.pump(H.idle)
assert not e2e._busy() and H.last_ai()['status'] == 'done' and H.last_ai()['replaced'] == 1, H.last_ai()

# 21. Floating BOM palette opens from a version, live-syncs on parameter/theme changes, exports CSV, and cleans up on stop
_bom_dsl = {
    'name': 'bom_bracket',
    'parameters': {'qty_n': '4'},
    'material': '6061 Aluminum',
    'bom': [{'category': 'Fasteners', 'item': 'M4 screw', 'qty': 'qty_n', 'unit': 'pcs', 'note': 'Stainless', 'link': 'https://example.com/m4'}],
    'timeline': [
        {'op': 'sketch', 'id': 's', 'plane': 'xy',
         'entities': [{'type': 'center_rectangle', 'center': [0, 0], 'width': '40 mm', 'height': '20 mm'}]},
        {'op': 'extrude', 'sketch': 's', 'distance': '5 mm', 'mode': 'new_body'},
    ],
}
H.act('new_chat')
H.act('send', text=json.dumps(_bom_dsl))
H.pump(H.idle)
assert H.last_ai()['status'] == 'done' and H.last_ai()['version'] == 1
H.bom_panel.clear()
H.act('open_bom', n=1)
assert 'VibeShaper_BOM' in H.palettes
assert H.palettes['VibeShaper_BOM'].loaded is False
assert H.bom_panel == []  # initial push before bom.html loads is dropped
H.act('bom_ready')
assert H.palettes['VibeShaper_BOM'].loaded is True
assert H.bom_panel and H.bom_panel[-1]['type'] == 'bom'
_bev = H.bom_panel[-1]
assert _bev['version'] == 1 and _bev['is_current'] is True
assert _bev['buy_count'] == 1 and _bev['make_count'] == 1
assert any(r['item'] == 'M4 screw' and r['qty'] == '4' and not r['made'] for r in _bev['rows'])
assert 'M4 screw,4,pcs' in _bev['csv']

# Closing (hiding) and reopening BOM finds the palette already loaded and pushes immediately
H.palettes['VibeShaper_BOM'].isVisible = False
H.bom_panel.clear()
H.act('open_bom', n=1)
assert H.palettes['VibeShaper_BOM'].isVisible is True
assert H.bom_panel and H.bom_panel[-1]['type'] == 'bom'

H.act('set_param', name='qty_n', expr='8')
assert any(r['item'] == 'M4 screw' and r['qty'] == '8' for r in H.bom_panel[-1]['rows'])

_orig_theme = E2E_GENERAL.get('theme')
try:
    E2E_GENERAL['theme'] = 'dark'
    H.act('save_general', values={'theme': 'dark'})
    assert H.bom_panel[-1]['theme'] == 'dark'
finally:
    if _orig_theme is None:
        E2E_GENERAL.pop('theme', None)
    else:
        E2E_GENERAL['theme'] = _orig_theme

_saved_dr = getattr(e2e.adsk.core, 'DialogResults', None)
try:
    e2e.adsk.core.DialogResults = SimpleNamespace(DialogOK=1)
    with tempfile.TemporaryDirectory() as _td:
        _csv_out = pathlib.Path(_td) / 'out-bom.csv'
        H.save_dialog.result = 1
        H.save_dialog.filename = str(_csv_out)
        H.act('export_bom', n=1)
        assert _csv_out.exists()
        _csv_txt = _csv_out.read_text(encoding='utf-8-sig')
        assert 'M4 screw,8,pcs' in _csv_txt
        assert {'type': 'toast', 'text': 'Saved out-bom.csv'} in H.panel[-2:]

        # Save DSL as .vshaper and re-insert via _insert_dsl_file (Insert > Insert VibeShaper Design…)
        _vshaper_out = pathlib.Path(_td) / 'tray_part.vshaper'
        _ins_dsl = {'name': 'inserted_part', 'parameters': {'ins_w': '20 mm'}, 'timeline': _bom_dsl['timeline']}
        H.save_dialog.result = 1
        H.save_dialog.filename = str(_vshaper_out)
        H.act('save_json', text=json.dumps(_ins_dsl), n=1)
        assert _vshaper_out.exists()
        assert json.loads(_vshaper_out.read_text(encoding='utf-8'))['name'] == 'inserted_part'
        _prev_chat_id = e2e._store().active().id
        e2e._insert_dsl_file(_vshaper_out)
        H.pump(H.idle)
        assert H.last_ai()['status'] == 'done' and H.last_ai()['version'] == 1
        H.act('switch_chat', id=_prev_chat_id)
finally:
    if _saved_dr is None:
        delattr(e2e.adsk.core, 'DialogResults')
    else:
        e2e.adsk.core.DialogResults = _saved_dr

H.bom_panel.clear()
H.act('bom_ready')
assert H.bom_panel and H.bom_panel[-1]['type'] == 'bom'

_bad_c = e2e._store().active()
_bad_v = _bad_c.current_version()
_orig_bom = _bad_v['dsl'].get('bom')
try:
    _bad_v['dsl']['bom'] = [{'category': 'Fasteners', 'item': 'Bad bolt', 'qty': 'missing_param'}]
    _err_bom = e2e._bom_payload(_bad_c, _bad_v['n'])
    assert _err_bom['empty'] is True and 'missing_param' in _err_bom['error'], _err_bom
finally:
    if _orig_bom is None:
        _bad_v['dsl'].pop('bom', None)
    else:
        _bad_v['dsl']['bom'] = _orig_bom

import shutil as _shutil, subprocess as _subprocess, re as _re
_node_bin = _shutil.which('node')
if _node_bin:
    _bom_html = (_HERE / 'palette' / 'bom.html').read_text(encoding='utf-8')
    _bom_js = _re.search(r'<script>([\s\S]*?)</script>', _bom_html).group(1)
    _js_probe = '''
const mk = (tag = 'div', filter = null) => ({
  tag, attrs: {}, children: [], style: {}, dataset: filter ? { filter } : {}, textContent: '',
  append(...kids) { this.children.push(...kids); },
  setAttribute(k, v) { this.attrs[k] = v; },
  removeAttribute(k) { delete this.attrs[k]; },
  addEventListener() {},
  querySelectorAll: () => [],
});
const seg = mk('div');
const segBtns = ['all', 'buy', 'make'].map((f) => mk('button', f));
seg.querySelectorAll = () => segBtns;
const els = new Map([['bom-seg', seg]]);
global.window = global;
global.location = { search: '' };
global.document = {
  documentElement: mk('html'),
  createElement: (t) => mk(t),
  getElementById: (id) => (els.has(id) ? els.get(id) : els.set(id, mk('div')).get(id)),
};
const sent = [];
setTimeout(() => {
  window.adsk = {
    fusionSendData(action, data) {
      sent.push([action, data]);
      if (action === 'bom_ready') {
        window.fusionJavaScriptHandler.handle('event', JSON.stringify({
          type: 'bom', theme: 'dark', empty: false, title: 'Gantry', version: 2, is_current: true,
          buy_count: 1, make_count: 0,
          rows: [{ category: 'Motion', item: 'NEMA17', qty: '1', unit: 'pcs', note: '', link: '', made: false }],
          csv: 'Category,Item\\nMotion,NEMA17\\n',
        }));
        setImmediate(() => {
          const sub = document.getElementById('bom-sub').textContent;
          const ok = sent.length === 1 && sent[0][0] === 'bom_ready'
            && sub.startsWith('Gantry · v2')
            && document.documentElement.attrs['data-theme'] === 'dark';
          process.exit(ok ? 0 : 1);
        });
      }
      return '';
    },
  };
}, 60);
''' + _bom_js
    _res = _subprocess.run([_node_bin, '-'], input=_js_probe, encoding='utf-8', capture_output=True, text=True, timeout=10)
    assert _res.returncode == 0, (_res.stdout, _res.stderr)

    # Also test palette/app.js in Node: delayed adsk handshake, tool labels in renderTools, streaming, and stop/send
    _app_js = (_HERE / 'palette' / 'app.js').read_text(encoding='utf-8')
    _app_probe = '''
class FakeNode {
  constructor(tag = 'div', text = '') {
    this.tag = tag;
    this.className = '';
    this.id = '';
    this.value = '';
    this.hidden = false;
    this.disabled = false;
    this.open = false;
    this.title = '';
    this.placeholder = '';
    this.scrollTop = 0;
    this.scrollHeight = 100;
    this.clientHeight = 100;
    this.offsetWidth = 200;
    this.offsetHeight = 100;
    this.attrs = {};
    this.dataset = {};
    this.style = {};
    this.children = [];
    this.listeners = {};
    this._text = text;
    this.classList = {
      toggle: (c, on) => {
        const s = new Set(this.className.split(/\\s+/).filter(Boolean));
        if (on === undefined ? !s.has(c) : on) s.add(c); else s.delete(c);
        this.className = [...s].join(' ');
      },
    };
  }
  get textContent() {
    return this.children.length ? this.children.map((c) => c.textContent).join('') : this._text;
  }
  set textContent(v) {
    this.children = [];
    this._text = String(v ?? '');
  }
  append(...kids) {
    for (const k of kids) {
      if (k == null || k === false) continue;
      const n = k instanceof FakeNode ? k : new FakeNode('#text', String(k));
      n.parent = this;
      this.children.push(n);
    }
  }
  replaceChildren(...kids) {
    this.children = [];
    this.append(...kids);
  }
  replaceWith(n) {
    if (!this.parent) return;
    const i = this.parent.children.indexOf(this);
    if (i >= 0) { n.parent = this.parent; this.parent.children[i] = n; }
  }
  remove() {
    if (!this.parent) return;
    this.parent.children = this.parent.children.filter((c) => c !== this);
  }
  setAttribute(k, v) {
    this.attrs[k] = String(v);
    if (k === 'id') this.id = String(v);
    if (k.startsWith('data-')) this.dataset[k.slice(5)] = String(v);
  }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); }
  trigger(ev, e = {}) { for (const fn of this.listeners[ev] || []) fn(e); }
  focus() {}
  blur() {}
  contains() { return false; }
  getBoundingClientRect() { return { top: 0, bottom: 20, left: 0, right: 100 }; }
  matches(sel) {
    if (sel === '[data-turn="t1"]') return this.attrs['data-turn'] === 't1';
    if (sel === '.thinking summary .count') return this.className === 'count' && this.parent && this.parent.tag === 'summary';
    if (sel.startsWith('.')) return this.className.split(/\\s+/).includes(sel.slice(1));
    return this.tag === sel;
  }
  querySelectorAll(sel) {
    const out = [];
    const walk = (n) => {
      for (const c of n.children || []) {
        if (c.matches && c.matches(sel)) out.push(c);
        walk(c);
      }
    };
    walk(this);
    return out;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
global.Node = FakeNode;
global.window = global;
global.window.addEventListener = () => {};
global.innerWidth = 640;
global.innerHeight = 800;
global.location = { search: '' };
global.requestAnimationFrame = (fn) => fn();
global.CSS = { escape: (s) => s };
const byId = new Map();
const getEl = (id) => {
  if (!byId.has(id)) { const n = new FakeNode('div'); n.id = id; byId.set(id, n); }
  return byId.get(id);
};
global.document = {
  documentElement: new FakeNode('html'),
  activeElement: null,
  createElement: (t) => new FakeNode(t),
  createElementNS: (_ns, t) => new FakeNode(t),
  createTextNode: (txt) => new FakeNode('#text', txt),
  getElementById: getEl,
  addEventListener: () => {},
  querySelector: (sel) => getEl('threadInner').querySelector(sel),
};
const sent = [];
setTimeout(() => {
  window.adsk = {
    fusionSendData(action, data) {
      sent.push([action, JSON.parse(data || '{}')]);
      if (action === 'ready') {
        window.fusionJavaScriptHandler.handle('event', JSON.stringify({
          type: 'state', active_provider: 'p1', busy: true, components: true,
          general: { theme: 'dark', auto_fix: 2, default_mode: 'component' },
          providers: [
            { id: 'p1', name: 'Local', short_name: 'Loc', schema: [], values: {}, model: 'm1', model_options: {}, models: [{ id: 'm1', label: 'Model One' }], configured: true },
            { id: 'p2', name: 'Cloud', default_name: 'Cloud', short_name: 'Cld', multiple: true, schema: [], values: {}, model: 'm2', model_options: {}, models: [{ id: 'm2', label: 'Model Two' }], configured: true },
            { id: 'p2:2', parent_id: 'p2', name: 'Custom Cloud', default_name: 'Cloud 2', short_name: 'Custom', multiple: false, schema: [], values: {}, model: 'm3', model_options: {}, models: [{ id: 'm3', label: 'Model Three' }], configured: true },
          ],
          services: [
            { id: 's1', name: 'Local Bridge', short_name: 'Bridge', schema: [{ key: 'enabled', label: 'Enable bridge', type: 'boolean' }], values: { enabled: true }, status: { running: true, text: 'Running', info: 'http://127.0.0.1:18765/mcp', error: '' } },
          ],
          chats: [{ id: 'c1', title: 'Pi Tray', versions: 0 }],
          chat: {
            id: 'c1', title: 'Pi Tray', current: null, versions: [], target: { mode: 'component', occ: null },
            turns: [
              { id: 'u1', role: 'user', text: 'make a tray', is_json: false },
              { id: 't1', role: 'assistant', kind: 'model', status: 'thinking', thought: 'let me check', tools: [] },
            ],
          },
        }));
        window.fusionJavaScriptHandler.handle('event', JSON.stringify({
          type: 'stream', chat_id: 'c1', turn_id: 't1',
          tool: { name: 'web_search', label: 'Searched the web for “Pi 5” · 3' },
        }));
        window.fusionJavaScriptHandler.handle('event', JSON.stringify({
          type: 'stream', chat_id: 'c1', turn_id: 't1',
          tool: { name: 'fetch_web_page', label: 'Read wikipedia.org · Raspberry Pi' },
        }));
        window.fusionJavaScriptHandler.handle('event', JSON.stringify({
          type: 'stream', chat_id: 'c1', turn_id: 't1', status: 'building',
          progress: { done: 2, total: 4, label: 'extrude base' },
        }));
        setImmediate(() => {
          const turn = getEl('threadInner').querySelector('[data-turn="t1"]');
          const toolsBox = turn && turn.querySelector('.tools');
          const progBox = turn && turn.querySelector('.build-progress');
          getEl('send').trigger('click');
          getEl('modelChip').trigger('click');
          const menuBefore = getEl('modelMenu').textContent;
          const g2 = getEl('modelMenu').querySelectorAll('.picker-toggle')[1];
          if (g2) g2.trigger('click');
          const menuAfter = getEl('modelMenu').textContent;
          getEl('openSettings').trigger('click');
          const navItems = getEl('settingsBody').querySelectorAll('.nav-item');
          const p2Nav = navItems[2];
          if (p2Nav) p2Nav.trigger('click');
          const p2PageText = getEl('settingsBody').textContent;
          const addBtn = getEl('settingsBody').querySelector('.add-provider-btn');
          if (addBtn) addBtn.trigger('click');
          const svcNav = getEl('settingsBody').querySelectorAll('.nav-item')[3];
          if (svcNav) svcNav.trigger('click');
          const svcPageText = getEl('settingsBody').textContent;
          const ok = sent.length >= 3
            && sent[0][0] === 'ready'
            && sent[1][0] === 'stop'
            && sent.some((s) => s[0] === 'add_provider' && s[1].provider === 'p2')
            && document.documentElement.dataset.theme === 'dark'
            && toolsBox && toolsBox.textContent.includes('Read wikipedia.org · Raspberry Pi · 2 steps')
            && toolsBox.textContent.includes('Searched the web for “Pi 5” · 3')
            && progBox && progBox.textContent.includes('extrude base') && progBox.textContent.includes('2 / 4')
            && menuBefore.includes('Model One') && !menuBefore.includes('Model Two') && !menuBefore.includes('Model Three')
            && menuAfter.includes('Model One') && menuAfter.includes('Model Two') && !menuAfter.includes('Model Three')
            && p2PageText.includes('Custom Cloud')
            && svcPageText.includes('Local Bridge')
            && svcPageText.includes('http://127.0.0.1:18765/mcp');
          if (!ok) console.error('FAIL', { sent, tools: toolsBox && toolsBox.textContent, prog: progBox && progBox.textContent, menuBefore, menuAfter, svcPageText });
          process.exit(ok ? 0 : 1);
        });
      }
      return '';
    },
  };
}, 60);
''' + _app_js
    _res_app = _subprocess.run([_node_bin, '-'], input=_app_probe, encoding='utf-8', capture_output=True, text=True, timeout=10)
    assert _res_app.returncode == 0, (_res_app.stdout, _res_app.stderr)

assert e2e._bom_palette() is not None
e2e._bom_palette().deleteMe()
assert 'VibeShaper_BOM' not in H.palettes

# 22. Stopping mid-build aborts remaining steps and rolls back the Fusion transaction
def _stop_dsl(size):
    return {'name': 'stop_box', 'parameters': {'stop_w': f'{size} mm'}, 'timeline': [
        {'op': 'sketch', 'id': 's', 'plane': 'xy',
         'entities': [{'type': 'center_rectangle', 'center': [0, 0], 'width': 'stop_w', 'height': 'stop_w'}]},
        {'op': 'extrude', 'sketch': 's', 'distance': 'stop_w', 'mode': 'new_body'},
        {'op': 'fillet', 'radius': '1 mm'}]}


H.act('new_chat')
H.act('send', text=json.dumps(_stop_dsl(40)))
H.pump(H.idle)
_c_stop = e2e._store().active()
assert H.last_ai()['status'] == 'done' and [v['n'] for v in _c_stop.versions] == [1] and H.steps_executed == 3
assert H.design.userParameters.d['stop_w'].expression == '40 mm'

# JSON turn replacing v1: aborts at step 1 (skipping step 2) and rolls back deleted v1 + attributes
H.during_build('stop', at_step=1)
H.act('send', text=json.dumps(_stop_dsl(80)))
assert H.steps_executed == 1
assert not e2e._busy() and H.last_ai()['status'] == 'stopped'
assert [v['n'] for v in _c_stop.versions] == [1] and _c_stop.versions[0]['dsl']['parameters']['stop_w'] == '40 mm'
assert H.design.userParameters.d['stop_w'].expression == '40 mm'
assert H.design.timeline.groups[-1].name == _c_stop.group_name(1)
_rolled_back_chat = chat_mod.ChatStore.from_json(H.design.attributes.itemByName('VibeShaper', 'chats').value).get(_c_stop.id)
assert len(_rolled_back_chat.turns) == 2 and _rolled_back_chat.turns[-1]['status'] == 'done'
assert e2e.SAVE_EVENT_ID in [eid for eid, _ in list(H.events.queue)]
H.pump(lambda: H.events.empty())
_saved_stop = chat_mod.ChatStore.from_json(H.design.attributes.itemByName('VibeShaper', 'chats').value).get(_c_stop.id)
assert len(_saved_stop.turns) == 4 and _saved_stop.turns[-1]['status'] == 'stopped'

# Model turn with auto_fix enabled: aborts cleanly without triggering self-healing retry
_msgs_before_stop = len(_c_stop.messages)
H.during_build('stop', at_step=1)
SP.replies = [_stop_dsl(90)]
H.act('send', text='make it 90 mm')
H.pump(H.idle)
assert H.steps_executed == 1
assert not e2e._busy()
assert H.last_ai()['status'] == 'stopped' and H.last_ai()['attempts'] == []
assert len(_c_stop.messages) == _msgs_before_stop
assert H.design.userParameters.d['stop_w'].expression == '40 mm'

# 23. Service host bridge: background service thread calls Fusion main-thread operations via TOOL_EVENT_ID
_svc_host = e2e._service_host()
assert 'parameters' in _svc_host.dsl_spec() and 'timeline' in _svc_host.dsl_spec()
assert _svc_host.validate_dsl(_stop_dsl(50))['valid'] is True
assert _svc_host.validate_dsl({'parameters': {}, 'timeline': []})['valid'] is False


def _call_on_bg(fn):
    box = {}
    t = threading.Thread(target=lambda: box.update(res=fn()), daemon=True)
    t.start()
    H.pump(lambda: not t.is_alive())
    t.join(1)
    return box['res']


_cur_res = _call_on_bg(_svc_host.get_current_dsl)
assert _cur_res['version'] == 1 and _cur_res['dsl']['parameters']['stop_w'] == '40 mm'
_prm_res = _call_on_bg(lambda: _svc_host.set_parameter('stop_w', '55 mm'))
assert _prm_res['ok'] is True and _prm_res['name'] == 'stop_w' and _prm_res['expression'] == '55 mm' and _prm_res['version'] == 1 and _prm_res.get('chat_id')
assert H.design.userParameters.d['stop_w'].expression == '55 mm'
_bom_res = _call_on_bg(_svc_host.get_bom)
assert 'rows' in _bom_res
_bld_res = _call_on_bg(lambda: _svc_host.build_dsl(_stop_dsl(65), False, None))
assert _bld_res['ok'] is True and _bld_res['version'] == 2
assert H.design.userParameters.d['stop_w'].expression == '65 mm'

# 24. Deterministic CAD-to-DSL Sync (parameters, edited sketches/features, moved components, new features)
import sync as sync_mod

# 24a. E2E in-place parameter sync via UI 'sync' action and MCP 'sync_dsl' service bridge (no rebuild)
_builds_before_sync = H.builds
H.design.userParameters.d['stop_w'].expression = '72 mm'
H.act('sync')
assert H.builds == _builds_before_sync  # updated in-place without rebuilding geometry in Fusion
assert _c_stop.current_version()['n'] == 2
assert _c_stop.current_version()['dsl']['parameters']['stop_w'] == '72 mm'
assert _c_stop.pending_manual is not None and _c_stop.pending_manual['parameters']['stop_w'] == '72 mm'
assert H.panel[-1]['type'] == 'toast' and '1 parameter' in H.panel[-1]['text']

H.design.userParameters.d['stop_w'].expression = '78 mm'
_mcp_sync = _call_on_bg(_svc_host.sync_dsl)
assert _mcp_sync['ok'] is True and _mcp_sync['changed'] is True and _mcp_sync['parameters'] == ['stop_w']
assert _c_stop.current_version()['dsl']['parameters']['stop_w'] == '78 mm'
assert H.builds == _builds_before_sync

# 24b. Comprehensive unit test of sync.sync_version on a simulated Fusion design with:
# - modified & newly added user parameters
# - edited sketch circle diameter + extra circle added in existing sketch
# - edited extrude distance & fillet radius on existing features
# - newly added manual timeline features (top-face sketch + extrude cut + vertical fillet + shell)
# - moved component instance
_sync_reg = {}


def _mk_ent(tok, otype, **kw):
    e = _NS(entityToken=tok, objectType=otype, isValid=True, deleted=False, **kw)
    e.deleteMe = lambda: setattr(e, 'deleted', True) or True
    _sync_reg[tok] = e
    return e


_up_w = _NS(name='part2_w', expression='55 mm', unit='mm')
_up_h = _NS(name='part2_h', expression='part2_w / 2', unit='mm')
_up_new = _NS(name='boss_d', expression='12 mm', unit='mm')
_up_other = _NS(name='other_chat_p', expression='99 mm', unit='mm')

# Sketch 's_base': originally had 1 circle of diameter '10 mm' at [0, 0];
# user resized it to '14 mm' and drew a second circle of radius 0.3 cm (6 mm) at [1.5, -0.5] cm ([15, -5] mm)
_c_orig = _mk_ent('tok-c1', 'adsk::fusion::SketchCircle',
                  centerSketchPoint=_NS(geometry=_P(0, 0, 0)), radius=0.7, isConstruction=False)
_c_added = _mk_ent('tok-c2', 'adsk::fusion::SketchCircle',
                   centerSketchPoint=_NS(geometry=_P(1.5, -0.5, 0)), radius=0.3, isConstruction=False)
_dim_c1 = _NS(entity=_c_orig, objectType='adsk::fusion::SketchDiameterDimension',
              parameter=_NS(name='d1', expression='14 mm'))
_sk_base_curves = _NS(sketchCircles=_Coll([_c_orig, _c_added]), sketchLines=_Coll([]),
                      sketchArcs=_Coll([]), sketchFittedSplines=_Coll([]))
_sk_base = _mk_ent('tok-sk-base', 'adsk::fusion::Sketch', name='s_base', is3D=False,
                   referencePlane=_NS(name='XY'), origin=_P(0, 0, 0),
                   sketchCurves=_sk_base_curves, sketchDimensions=_Coll([_dim_c1]))

# Existing Extrude 'ext_base': originally distance '10 mm', user changed extentOne.distance to '20 mm'
_ext_base = _mk_ent('tok-ext-base', 'adsk::fusion::ExtrudeFeature', name='Extrude1',
                    operation=3, profile=_NS(parentSketch=_sk_base),
                    extentOne=_NS(distance=_NS(expression='20 mm'), direction=0))

# Manual new Sketch 'Sketch_top' on top face at Z = 2.0 cm (20 mm) with a boss_d circle
_c_top = _mk_ent('tok-c-top', 'adsk::fusion::SketchCircle',
                 centerSketchPoint=_NS(geometry=_P(0, 0, 0)), radius=0.6, isConstruction=False)
_dim_top = _NS(entity=_c_top, objectType='adsk::fusion::SketchDiameterDimension',
               parameter=_NS(name='d_top', expression='boss_d'))
_sk_top_curves = _NS(sketchCircles=_Coll([_c_top]), sketchLines=_Coll([]),
                     sketchArcs=_Coll([]), sketchFittedSplines=_Coll([]))
_sk_top = _mk_ent('tok-sk-top', 'adsk::fusion::Sketch', name='Sketch_top', is3D=False,
                  referencePlane=_NS(name='Face1', objectType='adsk::fusion::BRepFace', pointOnFace=_P(0, 0, 2.0)),
                  origin=_P(0, 0, 2.0), sketchCurves=_sk_top_curves, sketchDimensions=_Coll([_dim_top]))

# Manual new Extrude cut 'Extrude_cut' using Sketch_top, negative direction (-5 mm)
_ext_cut = _mk_ent('tok-ext-cut', 'adsk::fusion::ExtrudeFeature', name='Extrude_cut',
                   operation=1, profile=_NS(parentSketch=_sk_top),
                   extentOne=_NS(distance=_NS(expression='5 mm'), direction=1))

# Manual new Fillet on vertical edges with radius '2 mm'
_v_edge = _NS(geometry=_NS(curveType=1, startPoint=_P(1, 1, 0), endPoint=_P(1, 1, 2)))
_fillet_new = _mk_ent('tok-fil-new', 'adsk::fusion::FilletFeature', name='Fillet1',
                      edgeSets=_Coll([_NS(radius=_NS(expression='2 mm'), edges=_Coll([_v_edge]))]))

_g_name = 'VibeShaper · SyncTest · v1 [st1]'
_grp_obj = _NS(name=_g_name, isValid=True)
_tl_items = _Coll([
    _NS(index=0, isGroup=False, isSuppressed=False, isRolledBack=False, entity=_sk_base, parentGroup=_grp_obj),
    _NS(index=1, isGroup=False, isSuppressed=False, isRolledBack=False, entity=_ext_base, parentGroup=_grp_obj),
    _NS(index=2, isGroup=False, isSuppressed=False, isRolledBack=False, entity=_sk_top, parentGroup=None),
    _NS(index=3, isGroup=False, isSuppressed=False, isRolledBack=False, entity=_ext_cut, parentGroup=None),
    _NS(index=4, isGroup=False, isSuppressed=False, isRolledBack=False, entity=_fillet_new, parentGroup=None),
])
_grp_obj.count = 2
_grp_obj.item = lambda i: _tl_items.item(i)
_grp_obj.index = 0

_sync_root = _NS(name='Root', entityToken='tok-sync-root', sketches=_Coll([_sk_base, _sk_top]), occurrences=_Coll([]))
for _e in (_sk_base, _ext_base, _sk_top, _ext_cut, _fillet_new):
    _e.parentComponent = _sync_root

_sync_design = _NS(
    rootComponent=_sync_root,
    userParameters=_Coll([_up_w, _up_h, _up_new, _up_other]),
    allParameters=_Coll([_up_w, _up_h, _up_new, _up_other]),
    timeline=_NS(count=_tl_items.count, item=lambda i: _tl_items.item(i),
                 timelineGroups=_Coll([_grp_obj])),
    findEntityByToken=lambda tok: [_sync_reg[tok]] if tok in _sync_reg else [],
)

_ver_to_sync = {
    'n': 1,
    'group_name': _g_name,
    'param_map': {'w': 'part2_w', 'h': 'part2_h'},
    'dsl': {
        'name': 'sync_part',
        'parameters': {'w': '40 mm', 'h': 'w / 2'},
        'timeline': [
            {'op': 'sketch', 'id': 's_base', 'plane': 'xy',
             'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': '10 mm'}]},
            {'op': 'extrude', 'id': 'ext_base', 'sketch': 's_base', 'distance': '10 mm', 'mode': 'new_body'},
        ],
    },
}

# Before sync: 3 loose user timeline items after the group
assert dsl.user_features_after(_sync_design, _g_name) == 3

_sres = dsl.sync_version(_sync_design, _ver_to_sync, other_fusion_params={'other_chat_p'})
assert _sres['ok'] is True and _sres['changed'] is True
assert set(_sres['parameters']) == {'w', 'boss_d'}  # 'h' stayed 'w / 2' after unmapping 'part2_w / 2'!
assert _sres['edited_steps'] == 2  # s_base (resized circle + added circle) and ext_base (distance 10->20 mm)
assert _sres['added_steps'] == 3   # sketch_top, extrude_cut, fillet

_sd = _ver_to_sync['dsl']
assert _sd['parameters'] == {'w': '55 mm', 'h': 'w / 2', 'boss_d': '12 mm'}
assert _ver_to_sync['param_map']['boss_d'] == 'boss_d'
assert _sd['timeline'][0]['entities'] == [
    {'type': 'circle', 'center': [0, 0], 'diameter': '14 mm'},
    {'type': 'circle', 'center': [15, -5], 'diameter': 6},
]
assert _sd['timeline'][1]['distance'] == '20 mm'
assert _sd['timeline'][2] == {
    'op': 'sketch', 'id': 'sketch_top', 'plane': 'xy', 'offset': '20 mm',
    'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'boss_d'}],
}
assert _sd['timeline'][3] == {
    'op': 'extrude', 'id': 'extrude_cut', 'sketch': 'sketch_top', 'distance': '-5 mm', 'mode': 'cut',
}
assert _sd['timeline'][4] == {'op': 'fillet', 'radius': '2 mm', 'edges': 'vertical'}

# Once synced, those 3 loose timeline items are tracked in synced_tokens and no longer trigger the unsynced warning
assert len(_ver_to_sync['synced_tokens']) == 3
assert dsl.user_features_after(_sync_design, _g_name, _ver_to_sync['synced_tokens']) == 0

# Re-running sync with no further changes is a clean no-op
_sres2 = dsl.sync_version(_sync_design, _ver_to_sync, other_fusion_params={'other_chat_p'})
assert _sres2['changed'] is False

# Deleting the version also cleans up the synced loose entities so a future v2 doesn't duplicate them
_grp_obj.deleteMe = lambda *_: True
dsl.delete_version(_sync_design, _g_name, (), (), _ver_to_sync['synced_tokens'])
assert _sk_top.deleted and _ext_cut.deleted and _fillet_new.deleted

# 25. Import existing timeline or component into DSL + Right-click component context menu
_bkt_comp = _NS(name='Bracket', entityToken='tok-comp-bkt', sketches=_Coll([]))
_bkt_occ = _mk_ent('tok-occ-bkt', 'adsk::fusion::Occurrence', name='Bracket:1', component=_bkt_comp,
                   transform2=_NS(translation=_P(3.0, 0.0, 0.0)))
_bkt_c = _mk_ent('tok-bkt-c', 'adsk::fusion::SketchCircle',
                 centerSketchPoint=_NS(geometry=_P(0, 0, 0)), radius=1.25, isConstruction=False)
_bkt_dim = _NS(entity=_bkt_c, objectType='adsk::fusion::SketchDiameterDimension',
               parameter=_NS(name='d_bkt', expression='bkt_dia'))
_bkt_sk = _mk_ent('tok-bkt-sk', 'adsk::fusion::Sketch', name='s_bkt', is3D=False,
                  referencePlane=_NS(name='XY'), origin=_P(0, 0, 0), parentComponent=_bkt_comp,
                  sketchCurves=_NS(sketchCircles=_Coll([_bkt_c]), sketchLines=_Coll([]),
                                   sketchArcs=_Coll([]), sketchFittedSplines=_Coll([])),
                  sketchDimensions=_Coll([_bkt_dim]))
_bkt_ext = _mk_ent('tok-bkt-ext', 'adsk::fusion::ExtrudeFeature', name='Extrude_bkt',
                   operation=3, profile=_NS(parentSketch=_bkt_sk), parentComponent=_bkt_comp,
                   extentOne=_NS(distance=_NS(expression='bkt_thick'), direction=0))
_bkt_comp.sketches = _Coll([_bkt_sk])

# Attach Bracket component & its timeline items to H.design
H.design.userParameters.d['bkt_dia'] = _FParam(H.design.userParameters.d, 'bkt_dia', '25 mm')
H.design.userParameters.d['bkt_thick'] = _FParam(H.design.userParameters.d, 'bkt_thick', '8 mm')
H.design.reg['tok-occ-bkt'] = _bkt_occ
H.design.reg['tok-bkt-sk'] = _bkt_sk
H.design.reg['tok-bkt-ext'] = _bkt_ext
H.design.rootComponent.occs.append(_bkt_occ)
H.design.rootComponent.allOccurrences = _Coll(H.design.rootComponent.occs)
for _ent_bkt in (_bkt_sk, _bkt_ext):
    _tl_it = _TLItem(len(H.design.timeline.items), timeline=H.design.timeline)
    _tl_it.entity = _ent_bkt
    _tl_it.isGroup = False
    _tl_it.isSuppressed = False
    _tl_it.isRolledBack = False
    _tl_it.parentGroup = None
    H.design.timeline.items.append(_tl_it)

# 25a. Direct dsl.import_design check on the Bracket occurrence
_imp_direct = dsl.import_design(H.design, target_entity=_bkt_occ, other_fusion_params={'stop_w', 'cube_w', 'ring_w'})
assert _imp_direct['ok'] is True and _imp_direct['title'] == 'Bracket'
assert _imp_direct['occ_token'] == 'tok-occ-bkt'
assert _imp_direct['placement'] == {'mode': 'component', 'label': 'Bracket'}
assert _imp_direct['dsl']['parameters'] == {'bkt_dia': '25 mm', 'bkt_thick': '8 mm'}
assert _imp_direct['dsl']['timeline'] == [
    {'op': 'sketch', 'id': 's_bkt', 'plane': 'xy',
     'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'bkt_dia'}]},
    {'op': 'extrude', 'id': 'extrude_bkt', 'sketch': 's_bkt', 'distance': 'bkt_thick', 'mode': 'new_body'},
]

# 25b. Right-click context menu on unmanaged component shows "Import “Bracket” into VibeShaper"
_menu_added = []
_fake_menu_ctrls = _NS(
    itemById=lambda cid: next((c for c in _menu_added if getattr(c, 'cid', None) == cid), None),
    addCommand=lambda cdef: _menu_added.append(cdef) or cdef,
)
_ctx_cmd_defs = {}


def _get_cmd_def(cid):
    if cid not in _ctx_cmd_defs:
        c = _NS(cid=cid, name='', execute=lambda: H.run_build() if cid == e2e.BUILD_ID else None)
        _ctx_cmd_defs[cid] = c
    return _ctx_cmd_defs[cid]


e2e_app.userInterface.commandDefinitions.itemById = _get_cmd_def

e2e._MarkingMenuDisplaying().notify(_NS(
    selectedEntities=_Coll([_bkt_occ]),
    linearMarkingMenu=_NS(controls=_fake_menu_ctrls),
))
assert len(_menu_added) == 1 and _menu_added[0].cid == e2e.CONTEXT_IMPORT_ID
assert _menu_added[0].name == 'Import “Bracket” into VibeShaper'

# Executing the right-click context command imports Bracket into a new chat as v1 in-place (no rebuild)
_builds_before_imp = H.builds
e2e._ContextImportExecute().notify(_NS())
assert H.builds == _builds_before_imp
_c_bkt = e2e._store().active()
assert _c_bkt.title == 'Bracket'
assert _c_bkt.target == {'mode': 'component', 'occ': 'tok-occ-bkt'}
assert _c_bkt.current == 1 and _c_bkt.current_version()['source'] == 'import'
assert _c_bkt.current_version()['dsl']['parameters']['bkt_dia'] == '25 mm'

# 25c. Right-clicking the now-managed Bracket component offers "Sync “Bracket” to VibeShaper"
_menu_added.clear()
H.design.userParameters.d['bkt_dia'].expression = '30 mm'
e2e._MarkingMenuDisplaying().notify(_NS(
    selectedEntities=_Coll([_bkt_occ]),
    linearMarkingMenu=_NS(controls=_fake_menu_ctrls),
))
assert len(_menu_added) == 1 and _menu_added[0].name == 'Sync “Bracket” to VibeShaper'
e2e._ContextImportExecute().notify(_NS())
assert _c_bkt.current_version()['dsl']['parameters']['bkt_dia'] == '30 mm'

# 25d. Importing via MCP 'import_dsl' tool
_mcp_imp = _call_on_bg(lambda: _svc_host.import_dsl('Bracket', True))
assert _mcp_imp['ok'] is True and _mcp_imp['version'] == 1 and _mcp_imp['dsl']['parameters']['bkt_dia'] == '30 mm'

# 26. offset_face feature plugin + thread clearance/tolerance parameter + sync
_of_dsl = {
    'name': 'threaded_bolt',
    'parameters': {'dia': '10 mm', 'len': '20 mm', 'clr': '0.15 mm'},
    'timeline': [
        {'op': 'sketch', 'id': 's1', 'plane': 'xy',
         'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'dia'}]},
        {'op': 'extrude', 'id': 'shaft', 'sketch': 's1', 'distance': 'len', 'mode': 'new_body'},
        {'op': 'thread', 'id': 'th1', 'feature': 'shaft', 'target': 'external', 'designation': 'M10x1.5', 'clearance': 'clr'},
        {'op': 'offset_face', 'id': 'of1', 'faces': {'feature': 'th1', 'surface': 'flanks'}, 'distance': '-0.1 mm'},
    ],
}
dsl.validate(_of_dsl)

# 'tolerance' alias on thread also validates cleanly
_of_tol = json.loads(json.dumps(_of_dsl))
_of_tol['timeline'][2].pop('clearance')
_of_tol['timeline'][2]['tolerance'] = '0.2 mm'
dsl.validate(_of_tol)

# Validation errors: modeled: false + clearance; unknown feature in offset_face; missing distance
for _bad_step, _msg in [
    ({'op': 'thread', 'feature': 'shaft', 'modeled': False, 'clearance': '0.15 mm'}, 'modeled: true'),
    ({'op': 'offset_face', 'faces': {'feature': 'missing_f'}, 'distance': '-0.1 mm'}, 'not defined earlier'),
    ({'op': 'offset_face', 'faces': 'top'}, 'missing distance'),
    ({'op': 'offset_face', 'faces': 'none', 'distance': '-0.1 mm'}, 'face selector'),
]:
    _bad_d = {'parameters': {'dia': '10 mm'}, 'timeline': [
        {'op': 'sketch', 'id': 's1', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'dia'}]},
        {'op': 'extrude', 'id': 'shaft', 'sketch': 's1', 'distance': '10 mm', 'mode': 'new_body'},
        _bad_step,
    ]}
    try:
        dsl.validate(_bad_d)
        raise AssertionError(f'expected ValueError ({_msg}) for {_bad_step}')
    except ValueError as _ve:
        assert _msg in str(_ve), f'expected {_msg!r} in {_ve!r}'

# Execution tests for offset_face and thread clearance (verifying list[BRepFace] and fallback to flanks)
_of_calls = []
_f_plane = _NS(name='cap', geometry=_NS(surfaceType=0, normal=_P(0, 0, 1)), area=1.0,
               boundingBox=_NS(minPoint=_P(0, 0, 2), maxPoint=_P(1, 1, 2)))
_f_cyl = _NS(name='crest', geometry=_NS(surfaceType=1, radius=0.5, origin=_P(0, 0, 0), axis=_P(0, 0, 1)),
             pointOnFace=_P(0.5, 0, 1), area=2.0,
             evaluator=_NS(getNormalAtPoint=lambda p: (True, _P(1, 0, 0))))
_f_flank1 = _NS(name='flank1', geometry=_NS(surfaceType=7), area=3.0)
_f_flank2 = _NS(name='flank2', geometry=_NS(surfaceType=7), area=3.0)


class _MockOffsetFeats:
    def __init__(self, fail_if_cyl=False):
        self.fail_if_cyl = fail_if_cyl

    def createInput(self, faces, dist):
        assert isinstance(faces, list), f'offsetFacesFeatures.createInput requires list[BRepFace], got {type(faces)}'
        return _NS(faces=faces, distance=dist)

    def add(self, inp):
        if self.fail_if_cyl and any(f.geometry.surfaceType == 1 for f in inp.faces):
            raise RuntimeError('ASM_FAIL: root/crest self-intersection')
        _of_calls.append(([f.name for f in inp.faces], inp.distance))
        return _NS(faces=_Coll(inp.faces), distance=_NS(expression=inp.distance))


_mock_val_in = SimpleNamespace(createByString=lambda s: s)
_saved_vi = getattr(sys.modules['adsk.core'], 'ValueInput', None)
_saved_st = getattr(sys.modules['adsk.core'], 'SurfaceTypes', None)
sys.modules['adsk.core'].ValueInput = _mock_val_in
sys.modules['adsk.core'].SurfaceTypes = SimpleNamespace(
    PlaneSurfaceType=0, CylinderSurfaceType=1, ConeSurfaceType=2,
    SphereSurfaceType=3, TorusSurfaceType=4, NurbsSurfaceType=7,
)
try:
    _mock_th_feat = _NS(faces=_Coll([_f_plane, _f_cyl, _f_flank1, _f_flank2]))
    _of_root = _NS(
        bRepBodies=_Coll([_NS(faces=_Coll([_f_plane, _f_cyl, _f_flank1, _f_flank2]))]),
        features=_NS(offsetFacesFeatures=_MockOffsetFeats(fail_if_cyl=False)),
    )
    _of_ctx = _feat_reg.BuildContext(
        root=_of_root, index=3, params={'clr': '0.15 mm'}, um=None,
        sketches={}, features={'th1': _mock_th_feat}, last_feature=_mock_th_feat,
        base_planes={}, axes_map={}, ops={}, world={},
        ex=lambda v, u='mm': str(v).strip(),
        cm=lambda v: float(str(v).replace('mm', '').strip()) / 10.0 if str(v).strip() != 'clr' else 0.015,
        angle_ex=str, eval_count=float,
    )
    _feat_reg.get_feature('offset_face').execute(
        {'op': 'offset_face', 'id': 'of1', 'faces': {'feature': 'th1', 'surface': 'flanks'}, 'distance': '-0.1 mm'},
        _of_ctx,
    )
    assert _of_calls[-1] == (['flank1', 'flank2'], '-0.1 mm'), _of_calls[-1]
    assert 'of1' in _of_ctx.features

    # Thread clearance helper: tries non_planar first, falls back to flanks if ASM rejects crest/root cylinder
    from features import thread as _th_mod
    assert _th_mod._neg_len_expr('0.15 mm', _of_ctx) == '-0.15 mm'
    assert _th_mod._neg_len_expr('-0.12 mm', _of_ctx) == '-0.12 mm'
    assert _th_mod._neg_len_expr('clr', _of_ctx) == '-clr'
    assert _th_mod._neg_len_expr('0 mm', _of_ctx) is None

    _of_calls.clear()
    _th_mod._apply_thread_clearance(_of_root, _mock_th_feat, '-0.15 mm')
    assert _of_calls[-1] == (['crest', 'flank1', 'flank2'], '-0.15 mm')

    _of_calls.clear()
    _of_root.features.offsetFacesFeatures = _MockOffsetFeats(fail_if_cyl=True)
    _th_mod._apply_thread_clearance(_of_root, _mock_th_feat, '-0.15 mm')
    assert _of_calls[-1] == (['flank1', 'flank2'], '-0.15 mm')
finally:
    if _saved_vi is not None:
        sys.modules['adsk.core'].ValueInput = _saved_vi
    if _saved_st is not None:
        sys.modules['adsk.core'].SurfaceTypes = _saved_st

# Sync support: editing thread clearance OffsetFaces & manual OffsetFaces feature
_sync_of_th = _mk_ent('tok-s-th', 'adsk::fusion::ThreadFeature', name='Thread1',
                      isModeled=True, threadInfo=_NS(threadDesignation='M10x1.5', isInternal=False))
_sync_of_clr = _mk_ent('tok-s-th-of', 'adsk::fusion::OffsetFacesFeature', name='OffsetFaces1',
                       distance=_NS(expression='-0.22 mm'), faces=_Coll([_f_flank1]))
_sync_of_manual = _mk_ent('tok-s-man-of', 'adsk::fusion::OffsetFacesFeature', name='OffsetFaces2',
                          distance=_NS(expression='-0.25 mm'), faces=_Coll([_f_plane]))
_sync_of_root = _NS(name='Root', entityToken='tok-sof-root', sketches=_Coll([]), occurrences=_Coll([]))
for _e in (_sync_of_th, _sync_of_clr, _sync_of_manual):
    _e.parentComponent = _sync_of_root
_sof_g = _NS(name='VibeShaper · Bolt · v1 [b1]', isValid=True)
_sof_items = _Coll([
    _NS(index=0, isGroup=False, isSuppressed=False, isRolledBack=False, entity=_sync_of_th, parentGroup=_sof_g),
    _NS(index=1, isGroup=False, isSuppressed=False, isRolledBack=False, entity=_sync_of_clr, parentGroup=_sof_g),
    _NS(index=2, isGroup=False, isSuppressed=False, isRolledBack=False, entity=_sync_of_manual, parentGroup=None),
])
_sof_g.count = 2
_sof_g.item = lambda i: _sof_items.item(i)
_sof_g.index = 0
_sof_design = _NS(
    rootComponent=_sync_of_root, userParameters=_Coll([]), allParameters=_Coll([]),
    timeline=_NS(count=_sof_items.count, item=lambda i: _sof_items.item(i), timelineGroups=_Coll([_sof_g])),
    findEntityByToken=lambda tok: [_sync_reg[tok]] if tok in _sync_reg else [],
)
_sof_ver = {
    'n': 1, 'group_name': _sof_g.name, 'param_map': {},
    'dsl': {'name': 'bolt', 'parameters': {}, 'timeline': [
        {'op': 'thread', 'id': 'th1', 'target': 'external', 'designation': 'M10x1.5', 'clearance': '0.15 mm'},
    ]},
}
_sof_res = dsl.sync_version(_sof_design, _sof_ver)
assert _sof_res['changed'] is True and _sof_res['edited_steps'] == 1 and _sof_res['added_steps'] == 1
assert _sof_ver['dsl']['timeline'][0]['clearance'] == '0.22 mm'
assert _sof_ver['dsl']['timeline'][1] == {'op': 'offset_face', 'faces': 'top', 'distance': '-0.25 mm'}

# 27. Materials & colors on single-part designs, components, instances, and per-body 'appearance' steps
import materials as mat_mod

assert mat_mod.parse_color('#f60')[:4] == (255, 102, 0, 255)
assert mat_mod.parse_color('#ff660080')[:4] == (255, 102, 0, 128)
assert mat_mod.parse_color([10, 20, 30])[:4] == (10, 20, 30, 255)
assert mat_mod.parse_color('orange')[:4] == (232, 112, 28, 255)
assert mat_mod.parse_color('matte black') == (32, 34, 38, 255, 0.72, None)
assert mat_mod.parse_color('anodized blue') == (42, 110, 212, 255, None, True)
assert mat_mod.parse_color('clear')[3] < 255
assert mat_mod.parse_color('Paint - Enamel Glossy (Red)') is None

_mat_dsl = {
    'name': 'styled_part',
    'material': 'PETG',
    'color': '#ff6600',
    'parameters': {'w': '40 mm'},
    'timeline': [
        {'op': 'sketch', 'id': 's1', 'plane': 'xy',
         'entities': [{'type': 'center_rectangle', 'center': [0, 0], 'width': 'w', 'height': 'w'}]},
        {'op': 'extrude', 'id': 'b1', 'sketch': 's1', 'distance': '10 mm', 'mode': 'new_body'},
        {'op': 'appearance', 'target': 'b1', 'material': 'Brass', 'color': 'gold', 'roughness': 0.2},
    ],
}
dsl.validate(_mat_dsl)
import bom as _bom_mod
assert _bom_mod.collect(_mat_dsl)[0]['Note'] == 'PETG'

_mat_asm = {
    'parameters': {'w': '20 mm'},
    'timeline': [],
    'components': [
        {'id': 'shaft', 'name': 'Shaft', 'material': 'Brass', 'timeline': [
            {'op': 'sketch', 'id': 's1', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'w'}]},
            {'op': 'extrude', 'sketch': 's1', 'distance': 'w', 'mode': 'new_body'},
        ]},
        {'id': 'cap', 'name': 'Cap', 'material': 'PETG', 'color': 'matte black', 'timeline': [
            {'op': 'sketch', 'id': 's1', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'w'}]},
            {'op': 'extrude', 'sketch': 's1', 'distance': '5 mm', 'mode': 'new_body'},
        ]},
    ],
    'instances': [
        {'component': 'shaft', 'position': [0, 0, 0]},
        {'component': 'cap', 'id': 'cap_red', 'color': '#cc2222', 'position': [0, 0, 'w']},
    ],
}
dsl.validate(_mat_asm)

for _bad_mat_d, _msg in [
    ({**_mat_dsl, 'material': '   '}, 'material must be'),
    ({**_mat_dsl, 'color': '#12345'}, 'hex color'),
    ({**_mat_dsl, 'color': [300, 0, 0]}, '0..255'),
    ({'parameters': {'w': '10 mm'}, 'timeline': [
        {'op': 'sketch', 'id': 's1', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'w'}]},
        {'op': 'extrude', 'sketch': 's1', 'distance': 'w', 'mode': 'new_body'},
        {'op': 'appearance', 'roughness': 0.5},
    ]}, 'at least one of material or color'),
]:
    try:
        dsl.validate(_bad_mat_d)
        raise AssertionError(f'expected ValueError ({_msg})')
    except ValueError as _ve:
        assert _msg in str(_ve), f'expected {_msg!r} in {_ve!r}'


# Mock Fusion material libraries + design.appearances.add + per-body appearance step + sync
class _FakeMatColl(list):
    count = property(lambda self: len(self))
    def item(self, i): return self[i]
    def itemByName(self, n): return next((x for x in self if x.name == n), None)


class _FakeAppearances(_FakeMatColl):
    def add(self, name, surface_type=0):
        ap = _NS(name=name, surfaceType=surface_type, color=None, roughness=None)
        self.append(ap)
        return ap


_lib_brass = _NS(name='Brass')
_lib_al = _NS(name='Aluminum 6061')
_lib_pet = _NS(name='PET Plastic')
_lib_enamel = _NS(name='Paint - Enamel Glossy (Red)', color=_NS(red=204, green=32, blue=32, opacity=255))
_fake_mat_lib = _NS(
    name='Fusion Material Library',
    materials=_FakeMatColl([_lib_brass, _lib_al, _lib_pet]),
    appearances=_FakeMatColl([_lib_enamel]),
)
_fake_mat_app = _NS(materialLibraries=_FakeMatColl([_fake_mat_lib]))
_fake_mat_design = _NS(materials=_FakeMatColl([]), appearances=_FakeAppearances([]), _app=_fake_mat_app)

_saved_color = getattr(sys.modules['adsk.core'], 'Color', None)
_saved_ast = getattr(sys.modules['adsk.core'], 'AppearanceSurfaceTypes', None)
sys.modules['adsk.core'].Color = SimpleNamespace(create=lambda r, g, b, a: _NS(red=r, green=g, blue=b, opacity=a))
sys.modules['adsk.core'].AppearanceSurfaceTypes = SimpleNamespace(
    OpaqueAppearanceSurface=0, MetallicAppearanceSurface=1, TransparentAppearanceSurface=2,
)
try:
    assert mat_mod.find_material(_fake_mat_design, 'brass', app=_fake_mat_app) is _lib_brass
    assert mat_mod.find_material(_fake_mat_design, 'aluminium', app=_fake_mat_app) is _lib_al
    assert mat_mod.find_material(_fake_mat_design, 'PETG', app=_fake_mat_app) is _lib_pet

    _fb1 = _NS(name='Body1', material=None, appearance=None, appearanceSourceType=0)
    _fcomp1 = _NS(name='Part1', material=None, bRepBodies=_Coll([_fb1]))
    _res_fin = mat_mod.apply_finish(_fake_mat_design, comp=_fcomp1, material='PETG', color='#ff6600', app=_fake_mat_app)
    assert _res_fin['material'] == 'PET Plastic' and _fcomp1.material is _lib_pet and _fb1.material is _lib_pet
    assert _fb1.appearance is not None and _fb1.appearance.color.red == 255 and _fb1.appearance.color.green == 102
    assert len(_fake_mat_design.appearances) == 1

    # Re-applying the same color reuses the existing appearance instead of duplicating it
    _focc1 = _NS(name='Part1:1', appearance=None)
    mat_mod.apply_finish(_fake_mat_design, bodies=[], occurrence=_focc1, color='#ff6600', material=None, app=_fake_mat_app)
    assert _focc1.appearance is not None

    # Appearance library name lookup works when color isn't hex/RGB/named
    _fb2 = _NS(name='Body2', material=None, appearance=None)
    mat_mod.apply_finish(_fake_mat_design, bodies=[_fb2], color='Paint - Enamel Glossy (Red)', app=_fake_mat_app)
    assert _fb2.appearance is _lib_enamel

    # Metallic color on aluminum creates a metallic surface appearance
    _fb3 = _NS(name='Body3', material=None, appearance=None)
    mat_mod.apply_finish(_fake_mat_design, bodies=[_fb3], material='Aluminum', color='blue', app=_fake_mat_app)
    assert _fb3.material is _lib_al and _fb3.appearance.surfaceType == 1

    # Per-body 'appearance' feature plugin execution
    _fb4 = _NS(name='Body4', material=None, appearance=None)
    _ap_ctx = _feat_reg.BuildContext(
        root=_NS(bRepBodies=_Coll([_fb4]), parentDesign=_fake_mat_design), index=2, params={}, um=None,
        sketches={}, features={}, last_feature=None, base_planes={}, axes_map={}, ops={}, world={},
        ex=str, cm=float, angle_ex=str, eval_count=float, design=_fake_mat_design,
    )
    _feat_reg.get_feature('appearance').execute(
        {'op': 'appearance', 'material': 'Brass', 'color': 'gold', 'roughness': 0.2}, _ap_ctx,
    )
    assert _fb4.material is _lib_brass and _fb4.appearance.color.red == 212 and _fb4.appearance.roughness == 0.2

    # Sync reads back material & color changes (ignoring alias matches like PETG -> PET Plastic)
    _fb1.appearanceSourceType = 2
    assert mat_mod.format_appearance_color(_fb1.appearance) == '#ff6600'
    _sync_target = {'material': 'PETG', 'color': '#ff6600'}
    assert sync_mod._sync_finish(_sync_target, _fcomp1) is False  # alias PETG == PET Plastic, same color -> no-op
    _fcomp1.material = _lib_brass
    _fb1.appearance.color = _NS(red=0, green=128, blue=255, opacity=255)
    assert sync_mod._sync_finish(_sync_target, _fcomp1) is True
    assert _sync_target == {'material': 'Brass', 'color': '#0080ff'}
finally:
    if _saved_color is not None:
        sys.modules['adsk.core'].Color = _saved_color
    if _saved_ast is not None:
        sys.modules['adsk.core'].AppearanceSurfaceTypes = _saved_ast

# ---------------------------------------------------------------------------
# 28. Thread types (BSP/UNC/Trapezoidal), parameter toposort, collapsed timeline groups,
#     loft/sweep guide sketch hiding, and component name sync
# ---------------------------------------------------------------------------

# 28a. Parameter topological sorting (e.g. alphabetically sorted MCP payloads)
_alpha_params = {
    'barb_crest_dia': 'hose_id + 1.5 mm',
    'barb_root_dia': 'hose_id - 0.5 mm',
    'hose_id': '12 mm',
    'z_top': 'z_mid + 10 mm',
    'z_mid': 'hose_id * 2',
}
_ordered_p = dsl.order_parameters(_alpha_params)
assert list(_ordered_p) == ['hose_id', 'barb_crest_dia', 'barb_root_dia', 'z_mid', 'z_top'], list(_ordered_p)
validate({
    'name': 'alpha_sorted_mcp_design',
    'parameters': _alpha_params,
    'timeline': [
        {'op': 'sketch', 'id': 's1', 'plane': 'xy',
         'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'barb_crest_dia'}]},
        {'op': 'extrude', 'id': 'e1', 'sketch': 's1', 'distance': 'z_top', 'mode': 'new_body'},
    ],
})
# Already valid order stays untouched
assert list(dsl.order_parameters({'w': '40 mm', 'h': '20 mm', 'd': 'w + h'})) == ['w', 'h', 'd']

# 28b. Thread feature: thread_type schema, validation, and pipe/imperial/metric resolution
import features
from features import thread as _th_mod2
_th_feat_cls = features.get_feature('thread')
assert 'thread_type' in _th_feat_cls.schema
validate({
    'name': 'bsp_adapter',
    'parameters': {'od': '20.955 mm', 'len': '15 mm'},
    'timeline': [
        {'op': 'sketch', 'id': 's1', 'plane': 'xy',
         'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'od'}]},
        {'op': 'extrude', 'id': 'boss', 'sketch': 's1', 'distance': 'len', 'mode': 'new_body'},
        {'op': 'thread', 'id': 'th1', 'feature': 'boss', 'target': 'external',
         'thread_type': 'BSP Pipe Threads', 'designation': 'G 1/2', 'thread_class': 'A', 'clearance': '0.15 mm'},
    ],
})
for _bad_th, _emsg in [
    ({'op': 'thread', 'thread_type': ''}, 'thread_type'),
    ({'op': 'thread', 'designation': ''}, 'designation'),
    ({'op': 'thread', 'thread_class': 123}, 'thread_class'),
]:
    try:
        validate({'timeline': [_bad_th]})
    except ValueError as _e:
        assert _emsg in str(_e), (_emsg, str(_e))
    else:
        raise AssertionError(f'expected thread validation failure: {_emsg}')


class _FakeTDQ:
    defaultMetricThreadType = 'ISO Metric profile'
    _TABLES = {
        'ISO Metric profile': {
            '6.0': ['M6x1', 'M6x0.75'],
            '20.0': ['M20x2.5', 'M20x1.5'],
        },
        'BSP Pipe Threads': {
            '1/4': ['G 1/4-19'],
            '1/2': ['G 1/2-14'],
            '3/4': ['G 3/4-14'],
        },
        'ISO Pipe Threads': {
            '13.157': ['G13.157x1.337'],
            '20.955': ['G20.955x1.814'],
        },
        'ANSI Unified Screw Threads': {
            '0.25': ['1/4-20 UNC', '1/4-28 UNF'],
            '0.5': ['1/2-13 UNC', '1/2-20 UNF'],
        },
        'ISO Metric Trapezoidal Threads': {
            '10.0': ['TR10x2', 'TR10x3'],
        },
    }
    _CLASSES = {
        'ISO Metric profile': {True: ['6H'], False: ['6g']},
        'BSP Pipe Threads': {True: ['A'], False: ['A', 'B']},
        'ISO Pipe Threads': {True: ['A'], False: ['A', 'B']},
        'ANSI Unified Screw Threads': {True: ['2B', '3B'], False: ['2A', '3A']},
        'ISO Metric Trapezoidal Threads': {True: ['7H'], False: ['7e']},
    }

    @property
    def allThreadTypes(self):
        return tuple(self._TABLES.keys())

    def allSizes(self, ttype):
        return tuple(self._TABLES.get(ttype, {}).keys())

    def allDesignations(self, ttype, size):
        return tuple(self._TABLES.get(ttype, {}).get(size, ()))

    def allClasses(self, is_int, ttype, desig):
        return tuple(self._CLASSES.get(ttype, {}).get(is_int, ()))

    def recommendThreadData(self, dia_cm, is_int, ttype):
        if ttype == 'BSP Pipe Threads' and abs(dia_cm - 2.0955) < 0.2:
            return (True, 'G 1/2-14', 'A')
        if ttype == 'ISO Metric profile' and abs(dia_cm - 2.0) < 0.2:
            return (True, 'M20x2.5', '6H' if is_int else '6g')
        return (False, '', '')


_tdq = _FakeTDQ()
# Auto-detect BSP Pipe Threads from "G 1/2", "G1/2", "1/2 BSP", "G 1/2-14"
for _g in ('G 1/2', 'G1/2', '1/2 BSP', '1/2" BSPP', 'G 1/2-14'):
    _rt, _rd, _ = _th_mod2._resolve_thread_spec(_tdq, None, _g, 2.0955, False, 'ISO Metric profile')
    assert (_rt, _rd) == ('BSP Pipe Threads', 'G 1/2-14'), (_g, _rt, _rd)
assert _th_mod2._resolve_thread_class(_tdq, False, 'BSP Pipe Threads', 'G 1/2-14', None) == 'A'
assert _th_mod2._resolve_thread_class(_tdq, False, 'BSP Pipe Threads', 'G 1/2-14', 'b') == 'B'

# Explicit thread_type = "ISO Pipe Threads" with "G 1/2" resolves to G20.955x1.814
assert _th_mod2._resolve_thread_spec(_tdq, 'ISO Pipe Threads', 'G 1/2', 2.0955, False, 'ISO Metric profile')[:2] == (
    'ISO Pipe Threads', 'G20.955x1.814'
)
# Alias thread_type = "BSP" with omitted designation recommends G 1/2-14 from diameter
assert _th_mod2._resolve_thread_spec(_tdq, 'BSP', '', 2.0955, False, 'ISO Metric profile') == (
    'BSP Pipe Threads', 'G 1/2-14', 'A'
)
# ANSI Unified, Trapezoidal, and pitch-omitted Metric
assert _th_mod2._resolve_thread_spec(_tdq, None, '1/4-20 UNC', 0.635, False, 'ISO Metric profile')[:2] == (
    'ANSI Unified Screw Threads', '1/4-20 UNC'
)
assert _th_mod2._resolve_thread_spec(_tdq, None, '1/4-20', 0.635, False, 'ISO Metric profile')[:2] == (
    'ANSI Unified Screw Threads', '1/4-20 UNC'
)
assert _th_mod2._resolve_thread_spec(_tdq, None, 'Tr10x2', 1.0, False, 'ISO Metric profile')[:2] == (
    'ISO Metric Trapezoidal Threads', 'TR10x2'
)
assert _th_mod2._resolve_thread_spec(_tdq, None, 'M6', 0.6, False, 'ISO Metric profile')[:2] == (
    'ISO Metric profile', 'M6x1'
)
# Nominal diameter inference works across standards
assert abs(_th_mod2._nominal_dia_cm_from_desig('G 1/2') - 2.0955) < 1e-4
assert abs(_th_mod2._nominal_dia_cm_from_desig('1/4-20 UNC') - 0.635) < 1e-4
assert abs(_th_mod2._nominal_dia_cm_from_desig('TR10x2') - 1.0) < 1e-4
# Unknown designation (e.g. tapered NPT not in Fusion tables) raises helpful error
try:
    _th_mod2._resolve_thread_spec(_tdq, None, '1/2 NPT', 2.13, False, 'ISO Metric profile')
except ValueError as _e:
    assert 'not found' in str(_e) and 'BSP Pipe Threads' in str(_e), str(_e)
else:
    raise AssertionError('expected error for missing NPT table')

# Sync & import preserve non-metric thread_type + thread_class
_bsp_th_ent = _mk_ent('tok-bsp-th', 'adsk::fusion::ThreadFeature', name='Thread1', isModeled=True,
                      threadInfo=_NS(threadType='BSP Pipe Threads', threadDesignation='G 1/2-14',
                                     threadClass='A', isInternal=False))
_bsp_tl_it = _NS(isGroup=False, isSuppressed=False, isRolledBack=False, entity=_bsp_th_ent, index=0, parentGroup=None)
_bsp_grp = _NS(name='VibeShaper — bsp v1', count=1, item=lambda i: _bsp_tl_it)
_bsp_design = _NS(
    userParameters=_Coll([]),
    allParameters=_Coll([]),
    rootComponent=_NS(name='Root', entityToken='tok-root', bRepBodies=_Coll([]), sketches=_Coll([]), occurrences=_Coll([])),
    timeline=_NS(count=1, item=lambda i: _bsp_tl_it, timelineGroups=_NS(count=1, item=lambda i: _bsp_grp)),
)
_bsp_ver = {
    'n': 1, 'group_name': 'VibeShaper — bsp v1', 'param_map': {},
    'dsl': {'name': 'bsp', 'parameters': {}, 'timeline': [
        {'op': 'thread', 'id': 'th1', 'target': 'external', 'designation': 'M20x2.5'},
    ]},
}
_bsp_sres = dsl.sync_version(_bsp_design, _bsp_ver)
assert _bsp_sres['changed'] and _bsp_ver['dsl']['timeline'][0]['thread_type'] == 'BSP Pipe Threads'
assert _bsp_ver['dsl']['timeline'][0]['designation'] == 'G 1/2-14'

# 28c. Collapsed & expanded TimelineGroup expansion in tools/design.py
_tg_reg = {}
_tg_root = _Ent(_tg_reg, 'tok-tg-root', 'adsk::fusion::Component', name='Assy',
                bRepBodies=_Coll([]), sketches=_Coll([]), constructionPlanes=_Coll([]), occurrences=_Coll([]), allOccurrences=_Coll([]))
_tg_comp = _Ent(_tg_reg, 'tok-tg-comp', 'adsk::fusion::Component', name='Adapter',
                bRepBodies=_Coll([]), sketches=_Coll([]), constructionPlanes=_Coll([]), occurrences=_Coll([]))
_tg_occ = _Ent(_tg_reg, 'tok-tg-occ', 'adsk::fusion::Occurrence', name='Adapter:1',
               component=_tg_comp, isVisible=True, childOccurrences=_Coll([]), transform=_NS(translation=_P(0, 0, 0)))
_tg_root.occurrences = _Coll([_tg_occ])
_tg_root.allOccurrences = _Coll([_tg_occ])
_tg_sk = _Ent(_tg_reg, 'tok-tg-sk', 'adsk::fusion::Sketch', name='Sketch1', parentComponent=_tg_comp,
              isVisible=True, profiles=_Coll([]), sketchCurves=_Coll([]))
_tg_ex = _Ent(_tg_reg, 'tok-tg-ex', 'adsk::fusion::ExtrudeFeature', name='Extrude1', parentComponent=_tg_comp)
_tg_th = _Ent(_tg_reg, 'tok-tg-th', 'adsk::fusion::ThreadFeature', name='Thread1', parentComponent=_tg_comp)
_tg_comp.sketches = _Coll([_tg_sk])
_tg_c_sk = _NS(index=1, name='Sketch1', entity=_tg_sk, isGroup=False, healthState=0, parentGroup=None)
_tg_c_ex = _NS(index=2, name='Extrude1', entity=_tg_ex, isGroup=False, healthState=0, parentGroup=None)
_tg_c_th = _NS(index=3, name='Thread1', entity=_tg_th, isGroup=False, healthState=0, parentGroup=None)
_tg_grp = _NS(index=1, name='VibeShaper — adapter v1', isGroup=True, entity=None,
              count=3, item=lambda i, _cs=(_tg_c_sk, _tg_c_ex, _tg_c_th): _cs[i])
_tg_o_it = _NS(index=0, name='Adapter:1', entity=_tg_occ, isGroup=False, healthState=0, parentGroup=None)
# Collapsed group (only occurrence + group in timeline) AND expanded duplicate item check
_tg_design = _NS(
    rootComponent=_tg_root, designIntent=1, parentDocument=_NS(name='Doc'),
    unitsManager=_NS(defaultLengthUnits='mm'), userParameters=_Coll([]), allParameters=_Coll([]),
    timeline=_Coll([_tg_o_it, _tg_grp, _tg_c_th]),  # includes duplicate _tg_c_th to verify dedupe
    findEntityByToken=lambda tok: _Coll([_tg_reg[tok]] if tok in _tg_reg else []),
)
_tg_ctx = dt.Context(_tg_design, dt.Refs())
_tg_occ_id = dt.list_components(_tg_ctx, {})['items'][0]['id']
assert dt.get_overview(_tg_ctx, {})['counts']['timeline'] == 4  # occ + 3 grouped features, deduped
assert dt.get_component(_tg_ctx, {'id': _tg_occ_id})['timeline_features'] == 3
_tg_tl_all = dt.get_timeline(_tg_ctx, {})['items']
assert [x['name'] for x in _tg_tl_all] == ['Adapter:1', 'Sketch1', 'Extrude1', 'Thread1'], _tg_tl_all
assert all(x.get('group') == 'VibeShaper — adapter v1' for x in _tg_tl_all[1:])
_tg_tl_comp = dt.get_timeline(_tg_ctx, {'component': _tg_occ_id})['items']
assert [x['name'] for x in _tg_tl_comp] == ['Sketch1', 'Extrude1', 'Thread1'], _tg_tl_comp
_tg_find = dt.find(_tg_ctx, {'text': 'thread', 'kind': 'feature'})['items']
assert len(_tg_find) == 1 and _tg_find[0]['name'] == 'Thread1' and _tg_find[0]['group'] == 'VibeShaper — adapter v1'

# 28d. Loft rail/centerline & sweep path sketches are hidden after execution
_sk_prof = _NS(profiles=_Coll([_NS()]), sketchCurves=_Coll([_NS()]), isLightBulbOn=True, isVisible=True)
_sk_rail = _NS(profiles=_Coll([]), sketchCurves=_Coll([_NS()]), isLightBulbOn=True, isVisible=True)
_sk_path = _NS(profiles=_Coll([]), sketchCurves=_Coll([_NS()]), isLightBulbOn=True, isVisible=True)
_mock_loft_root = _NS(features=_NS(
    createPath=lambda c, chain: _NS(),
    loftFeatures=_NS(
        createInput=lambda op: _NS(loftSections=_NS(add=lambda x: None),
                                   centerLineOrRails=_NS(addRail=lambda x: None, addCenterLine=lambda x: None)),
        add=lambda inp: _NS(name='Loft1'),
    ),
    sweepFeatures=_NS(
        createInput=lambda p, path, op: _NS(),
        add=lambda inp: _NS(name='Sweep1'),
    ),
))
_hide_ctx = features.BuildContext(
    root=_mock_loft_root, index=0, params={}, um=None,
    sketches={'p1': _sk_prof, 'p2': _sk_prof, 'r1': _sk_rail, 'path1': _sk_path},
    features={}, last_feature=None, base_planes={}, axes_map={},
    ops={'new_body': 3}, world={}, ex=str, cm=float, angle_ex=str, eval_count=int,
)
_saved_adsk_28 = sys.modules.get('adsk'), sys.modules.get('adsk.core'), sys.modules.get('adsk.fusion')
try:
    _m_core = types.ModuleType('adsk.core')
    _m_core.ObjectCollection = types.SimpleNamespace(create=lambda: _NS(add=lambda x: None))
    _m_fus = types.ModuleType('adsk.fusion')
    _m_fus.FeatureOperations = types.SimpleNamespace(NewBodyFeatureOperation=3)
    _m_adsk = types.ModuleType('adsk')
    _m_adsk.core = _m_core
    _m_adsk.fusion = _m_fus
    sys.modules['adsk'] = _m_adsk
    sys.modules['adsk.core'] = _m_core
    sys.modules['adsk.fusion'] = _m_fus
    features.get_feature('loft').execute({'op': 'loft', 'sketches': ['p1', 'p2'], 'rails': ['r1'], 'mode': 'new_body'}, _hide_ctx)
    assert _sk_rail.isLightBulbOn is False and _sk_rail.isVisible is False
    features.get_feature('sweep').execute({'op': 'sweep', 'sketch': 'p1', 'path': 'path1', 'mode': 'new_body'}, _hide_ctx)
    assert _sk_path.isLightBulbOn is False and _sk_path.isVisible is False
finally:
    for _k, _v in zip(('adsk', 'adsk.core', 'adsk.fusion'), _saved_adsk_28):
        if _v is None:
            sys.modules.pop(_k, None)
        else:
            sys.modules[_k] = _v

# 28e. ensure_component renames when component still has previous auto-assigned name, preserves manual renames
_ec_comp = _NS(name='test thread')
_ec_occ = _NS(component=_ec_comp, isValid=True)
_ec_design = _NS(findEntityByToken=lambda tok: [_ec_occ] if tok == 'tok-ec' else [])
assert dsl.ensure_component(_ec_design, 'tok-ec', 'adapter g12', prev_name='test thread') is _ec_occ
assert _ec_comp.name == 'adapter g12'
# Manual rename by user must NOT be clobbered
_ec_comp.name = 'My Custom Part'
assert dsl.ensure_component(_ec_design, 'tok-ec', 'adapter v2', prev_name='adapter g12') is _ec_occ
assert _ec_comp.name == 'My Custom Part'

# ---------------------------------------------------------------------------
# 29. Asymmetric chamfer: two-distance (distance + distance2), distance+angle, flip, sync & import
# ---------------------------------------------------------------------------
_ch_base_tl = [
    {'op': 'sketch', 'id': 's1', 'plane': 'xy',
     'entities': [{'type': 'center_rectangle', 'center': [0, 0], 'width': '40 mm', 'height': '40 mm'}]},
    {'op': 'extrude', 'id': 'e1', 'sketch': 's1', 'distance': '20 mm', 'mode': 'new_body'},
]
validate({'name': 'asym_chamfer', 'parameters': {'c1': '3 mm', 'c2': '1.5 mm'},
          'timeline': _ch_base_tl + [{'op': 'chamfer', 'distance': 'c1', 'distance2': 'c2', 'flip': True, 'edges': 'top'}]})
validate({'name': 'ang_chamfer', 'parameters': {'c1': '3 mm', 'ang': '30 deg'},
          'timeline': _ch_base_tl + [{'op': 'chamfer', 'distance': 'c1', 'angle': 'ang', 'flip': False, 'edges': 'top'}]})
for _bad_ch, _cmsg in [
    ({'op': 'chamfer', 'distance': '2 mm', 'distance2': '1 mm', 'angle': '30 deg', 'edges': 'top'}, 'cannot specify both'),
    ({'op': 'chamfer', 'distance': '2 mm', 'distance2': True, 'edges': 'top'}, 'distance2 must be a length'),
    ({'op': 'chamfer', 'distance': '2 mm', 'angle': False, 'edges': 'top'}, 'angle must be an angle'),
    ({'op': 'chamfer', 'distance': '2 mm', 'distance2': '1 mm', 'flip': 'yes', 'edges': 'top'}, 'flip must be true or false'),
]:
    try:
        validate({'timeline': _ch_base_tl + [_bad_ch]})
    except ValueError as _e:
        assert _cmsg in str(_e), (_cmsg, str(_e))
    else:
        raise AssertionError(f'expected chamfer validation error: {_cmsg}')

# Execution tests (createInput2 and legacy createInput)
_ch_calls = []
_ch_edge = _NS(
    startVertex=_NS(geometry=_P(0, 0, 2)), endVertex=_NS(geometry=_P(4, 0, 2)),
    geometry=_NS(curveType=0),
)
_ch_body = _NS(
    edges=_Coll([_ch_edge]),
    boundingBox=_NS(minPoint=_P(0, 0, 0), maxPoint=_P(4, 4, 2)),
)


class _MockChamferEdgeSets:
    def addEqualDistanceChamferEdgeSet(self, col, d, tc):
        _ch_calls.append(('eq', d, tc))

    def addTwoDistancesChamferEdgeSet(self, col, d1, d2, flip, tc):
        _ch_calls.append(('two', d1, d2, flip, tc))

    def addDistanceAndAngleChamferEdgeSet(self, col, d, ang, flip, tc):
        _ch_calls.append(('ang', d, ang, flip, tc))


_ch_root2 = _NS(
    bRepBodies=_Coll([_ch_body]),
    features=_NS(chamferFeatures=_NS(
        createInput2=lambda: _NS(chamferEdgeSets=_MockChamferEdgeSets()),
        add=lambda inp: _NS(name='Chamfer1'),
    )),
)
_ch_ctx = features.BuildContext(
    root=_ch_root2, index=0, params={}, um=None, sketches={}, features={}, last_feature=None,
    base_planes={}, axes_map={}, ops={}, world={},
    ex=lambda v: str(v), cm=float, angle_ex=lambda v: str(v), eval_count=int,
)
_saved_adsk_29 = sys.modules.get('adsk'), sys.modules.get('adsk.core')
try:
    _m_core29 = types.ModuleType('adsk.core')
    _m_core29.ObjectCollection = types.SimpleNamespace(create=lambda: _NS(add=lambda x: None))
    _m_core29.ValueInput = types.SimpleNamespace(createByString=lambda s: s)
    _m_adsk29 = types.ModuleType('adsk')
    _m_adsk29.core = _m_core29
    sys.modules['adsk'] = _m_adsk29
    sys.modules['adsk.core'] = _m_core29

    _ch_feat = features.get_feature('chamfer')
    _ch_feat.execute({'op': 'chamfer', 'distance': '2 mm', 'edges': 'all'}, _ch_ctx)
    assert _ch_calls[-1] == ('eq', '2 mm', True)
    _ch_feat.execute({'op': 'chamfer', 'distance': '3 mm', 'distance2': '1.5 mm', 'flip': True, 'edges': 'all'}, _ch_ctx)
    assert _ch_calls[-1] == ('two', '3 mm', '1.5 mm', True, True)
    _ch_feat.execute({'op': 'chamfer', 'distance': '4 mm', 'angle': '30 deg', 'flip': False, 'edges': 'all'}, _ch_ctx)
    assert _ch_calls[-1] == ('ang', '4 mm', '30 deg', False, True)

    # Legacy createInput fallback
    _ch_root_old = _NS(
        bRepBodies=_Coll([_ch_body]),
        features=_NS(chamferFeatures=_NS(
            createInput=lambda col, tc: _NS(
                setToTwoDistances=lambda a, b: _ch_calls.append(('old_two', a, b)),
                setToDistanceAndAngle=lambda a, b: _ch_calls.append(('old_ang', a, b)),
            ),
            add=lambda inp: _NS(name='ChamferOld'),
        )),
    )
    _ch_ctx_old = features.BuildContext(
        root=_ch_root_old, index=0, params={}, um=None, sketches={}, features={}, last_feature=None,
        base_planes={}, axes_map={}, ops={}, world={},
        ex=lambda v: str(v), cm=float, angle_ex=lambda v: str(v), eval_count=int,
    )
    _ch_feat.execute({'op': 'chamfer', 'distance': '3 mm', 'distance2': '1 mm', 'flip': True, 'edges': 'all'}, _ch_ctx_old)
    assert _ch_calls[-1] == ('old_two', '1 mm', '3 mm')
    _ch_feat.execute({'op': 'chamfer', 'distance': '3 mm', 'angle': '25 deg', 'edges': 'all'}, _ch_ctx_old)
    assert _ch_calls[-1] == ('old_ang', '3 mm', '25 deg')
finally:
    for _k, _v in zip(('adsk', 'adsk.core'), _saved_adsk_29):
        if _v is None:
            sys.modules.pop(_k, None)
        else:
            sys.modules[_k] = _v

# Sync & import for two-distance chamfer
_ch_two_es = _NS(
    distanceOne=_NS(expression='3.5 mm'),
    distanceTwo=_NS(expression='1.2 mm'),
    isFlipped=True,
    edges=_Coll([]),
)
_ch_sync_ent = _mk_ent('tok-ch-two', 'adsk::fusion::ChamferFeature', name='Chamfer1', edgeSets=_Coll([_ch_two_es]))
_ch_sync_tl = _NS(isGroup=False, isSuppressed=False, isRolledBack=False, entity=_ch_sync_ent, index=0, parentGroup=None)
_ch_sync_grp = _NS(name='VibeShaper — ch v1', count=1, item=lambda i: _ch_sync_tl)
_ch_sync_design = _NS(
    userParameters=_Coll([]),
    allParameters=_Coll([]),
    rootComponent=_NS(name='Root', entityToken='tok-ch-root', bRepBodies=_Coll([]), sketches=_Coll([]), occurrences=_Coll([])),
    timeline=_NS(count=1, item=lambda i: _ch_sync_tl, timelineGroups=_NS(count=1, item=lambda i: _ch_sync_grp)),
)
_ch_sync_ver = {
    'n': 1, 'group_name': 'VibeShaper — ch v1', 'param_map': {},
    'dsl': {'name': 'ch', 'parameters': {}, 'timeline': [
        {'op': 'chamfer', 'distance': '2 mm', 'edges': 'top'},
    ]},
}
_ch_sres = dsl.sync_version(_ch_sync_design, _ch_sync_ver)
assert _ch_sres['changed']
assert _ch_sync_ver['dsl']['timeline'][0]['distance'] == '3.5 mm'
assert _ch_sync_ver['dsl']['timeline'][0]['distance2'] == '1.2 mm'
assert _ch_sync_ver['dsl']['timeline'][0]['flip'] is True

_ch_imp_design = _NS(
    userParameters=_Coll([]),
    allParameters=_Coll([]),
    rootComponent=_NS(name='Part', entityToken='tok-imp-ch-root', bRepBodies=_Coll([]), sketches=_Coll([]), occurrences=_Coll([])),
    timeline=_NS(count=1, item=lambda i: _ch_sync_tl, timelineGroups=_NS(count=0, item=lambda i: None)),
)
_ch_imp_res = dsl.import_design(_ch_imp_design)
assert _ch_imp_res['dsl']['timeline'][0]['distance'] == '3.5 mm'
assert _ch_imp_res['dsl']['timeline'][0]['distance2'] == '1.2 mm'
assert _ch_imp_res['dsl']['timeline'][0]['flip'] is True

# ---------------------------------------------------------------------------
# 30. MCP target document guard (document_id, chat_id, list_documents, activate_document)
# ---------------------------------------------------------------------------
# 30a. MCP tool schemas include list_documents, activate_document, and required document_id on write tools
_doc_tools = {t['name']: t for t in mcp_mod.BUILTIN_TOOLS}
assert 'list_documents' in _doc_tools and 'activate_document' in _doc_tools
assert _doc_tools['activate_document']['inputSchema']['required'] == ['document_id']
for _wtool in ('build_dsl', 'set_parameter', 'sync_dsl', 'import_dsl'):
    assert 'document_id' in _doc_tools[_wtool]['inputSchema']['properties'], _wtool
    assert 'document_id' in _doc_tools[_wtool]['inputSchema'].get('required', []), _wtool

# 30b. get_overview exposes document_id (prefers dataFile.id, falls back to creationId)
_ov_reg = {}
_ov_root = _Ent(_ov_reg, 'tok-ov-r', 'adsk::fusion::Component', name='Root',
                bRepBodies=_Coll([]), sketches=_Coll([]), constructionPlanes=_Coll([]),
                occurrences=_Coll([]), allOccurrences=_Coll([]))
_ov_des1 = _NS(rootComponent=_ov_root, designIntent=0,
               parentDocument=_NS(name='Adapter', creationId='cid-1', dataFile=_NS(id='df-1')),
               unitsManager=_NS(defaultLengthUnits='mm'), userParameters=_Coll([]), timeline=_Coll([]))
assert dt.get_overview(dt.Context(_ov_des1, dt.Refs()), {})['document_id'] == 'df-1'
_ov_des2 = _NS(rootComponent=_ov_root, designIntent=0,
               parentDocument=_NS(name='Untitled', creationId='cid-unsaved', dataFile=None),
               unitsManager=_NS(defaultLengthUnits='mm'), userParameters=_Coll([]), timeline=_Coll([]))
assert dt.get_overview(dt.Context(_ov_des2, dt.Refs()), {})['document_id'] == 'cid-unsaved'

# 30c. Multi-document guard, chat_id guard, Save-As copy disambiguation, and activate_document via MCP RPC
_h_app = e2e._app()
_doc_a_des = H.Design()
_doc_b_des = H.Design()


class _FakeOpenDoc:
    def __init__(self, name, creation_id, data_file_id, des, active_ref):
        self.name = name
        self.creationId = creation_id
        self.dataFile = _NS(id=data_file_id) if data_file_id else None
        self.isSaved = bool(data_file_id)
        self.isModified = False
        self._des = des
        self._active_ref = active_ref
        self.products = _NS(itemByProductType=lambda pt: self._des if pt == 'DesignProductType' else None)
        self._des.parentDocument = self

    @property
    def isActive(self):
        return self._active_ref[0] is self

    def activate(self):
        self._active_ref[0] = self
        H.design = self._des
        _h_app.activeProduct = self._des
        _h_app.activeDocument = self
        return True


_active_doc_ref = [None]
_doc_a = _FakeOpenDoc('Adapter_G12', 'cid-a', 'df-a', _doc_a_des, _active_doc_ref)
_doc_b = _FakeOpenDoc('Enclosure_v3', 'cid-b', 'df-b', _doc_b_des, _active_doc_ref)
_doc_a_copy = _FakeOpenDoc('Adapter_G12_Copy', 'cid-a', 'df-a-copy', H.Design(), _active_doc_ref)

_saved_h_design = H.design
_saved_app_prod = _h_app.activeProduct
_saved_app_docs = getattr(_h_app, 'documents', None)
_saved_app_adoc = getattr(_h_app, 'activeDocument', None)
try:
    _h_app.documents = _NS(
        count=3,
        item=lambda i, _ds=(_doc_a, _doc_b, _doc_a_copy): _NS(
            name=_ds[i].name, creationId=_ds[i].creationId, dataFile=_ds[i].dataFile,
            isSaved=_ds[i].isSaved, isModified=_ds[i].isModified, isActive=_ds[i].isActive,
            products=_ds[i].products, activate=_ds[i].activate,
        ),  # fresh wrapper per item(i), matching Fusion's SWIG C++/Python proxy behavior
    )
    _doc_a.activate()
    e2e._store(reload=True)

    # list_documents returns all 3 open tabs with Adapter_G12 active
    _ld_rpc = _call_on_bg(lambda: mcp_mod.handle_rpc(
        {'jsonrpc': '2.0', 'id': 300, 'method': 'tools/call', 'params': {'name': 'list_documents', 'arguments': {}}},
        _svc_host,
    ))
    _ld_data = json.loads(_ld_rpc['result']['content'][0]['text'])
    assert _ld_data['active_document_id'] == 'df-a' and _ld_data['active_document'] == 'Adapter_G12'
    assert [d['document_id'] for d in _ld_data['documents']] == ['df-a', 'df-b', 'df-a-copy']
    assert _ld_data['documents'][0]['active'] is True and _ld_data['documents'][1]['active'] is False

    # Missing document_id on MCP build_dsl is REFUSED with active_document_id hint
    _builds_30 = H.builds
    _no_id_rpc = _call_on_bg(lambda: mcp_mod.handle_rpc(
        {'jsonrpc': '2.0', 'id': 301, 'method': 'tools/call',
         'params': {'name': 'build_dsl', 'arguments': {'dsl': _stop_dsl(42)}}},
        _svc_host,
    ))
    assert _no_id_rpc['result']['isError'] is True
    _no_id_body = json.loads(_no_id_rpc['result']['content'][0]['text'])
    assert _no_id_body['code'] == 'document_id_required' and _no_id_body['active_document_id'] == 'df-a'
    assert H.builds == _builds_30

    # Valid document_id builds cleanly on Doc A and returns document_id + chat_id
    _ok_bld_rpc = _call_on_bg(lambda: mcp_mod.handle_rpc(
        {'jsonrpc': '2.0', 'id': 302, 'method': 'tools/call',
         'params': {'name': 'build_dsl', 'arguments': {'dsl': _stop_dsl(42), 'document_id': 'df-a'}}},
        _svc_host,
    ))
    assert _ok_bld_rpc['result']['isError'] is False
    _ok_bld_body = json.loads(_ok_bld_rpc['result']['content'][0]['text'])
    assert _ok_bld_body['ok'] is True and _ok_bld_body['document_id'] == 'df-a'
    _doc_a_chat = _ok_bld_body['chat_id']
    assert _doc_a_des.userParameters.d['stop_w'].expression == '42 mm'

    # Unsaved-to-saved continuity: passing Doc A's creationId ('cid-a') still matches Doc A
    _cid_prm_rpc = _call_on_bg(lambda: mcp_mod.handle_rpc(
        {'jsonrpc': '2.0', 'id': 303, 'method': 'tools/call',
         'params': {'name': 'set_parameter', 'arguments': {
             'name': 'stop_w', 'expression': '44 mm', 'document_id': 'cid-a', 'chat_id': _doc_a_chat,
         }}},
        _svc_host,
    ))
    assert _cid_prm_rpc['result']['isError'] is False, _cid_prm_rpc
    assert _doc_a_des.userParameters.d['stop_w'].expression == '44 mm'

    # Wrong chat_id in active Doc A is REFUSED
    _bad_chat_rpc = _call_on_bg(lambda: mcp_mod.handle_rpc(
        {'jsonrpc': '2.0', 'id': 304, 'method': 'tools/call',
         'params': {'name': 'build_dsl', 'arguments': {
             'dsl': _stop_dsl(99), 'document_id': 'df-a', 'chat_id': 'nonexistent_chat',
         }}},
        _svc_host,
    ))
    assert _bad_chat_rpc['result']['isError'] is True
    assert json.loads(_bad_chat_rpc['result']['content'][0]['text'])['code'] == 'chat_not_found'

    # User switches Fusion 360 to Doc B (Enclosure_v3)!
    _doc_b.activate()
    e2e._store(reload=True)
    _builds_before_b = H.builds

    # Every mutating MCP tool targeting Doc A MUST BE REFUSED while Doc B is active
    for _rid, _tname, _targs in (
        (305, 'build_dsl', {'dsl': _stop_dsl(88), 'document_id': 'df-a', 'chat_id': _doc_a_chat}),
        (306, 'set_parameter', {'name': 'stop_w', 'expression': '88 mm', 'document_id': 'df-a'}),
        (307, 'sync_dsl', {'document_id': 'df-a'}),
        (308, 'import_dsl', {'document_id': 'df-a'}),
    ):
        _mis_rpc = _call_on_bg(lambda _id=_rid, _n=_tname, _a=_targs: mcp_mod.handle_rpc(
            {'jsonrpc': '2.0', 'id': _id, 'method': 'tools/call', 'params': {'name': _n, 'arguments': _a}},
            _svc_host,
        ))
        assert _mis_rpc['result']['isError'] is True, _tname
        _mis_body = json.loads(_mis_rpc['result']['content'][0]['text'])
        assert _mis_body['code'] == 'document_mismatch', (_tname, _mis_body)
        assert _mis_body['active_document'] == 'Enclosure_v3' and _mis_body['active_document_id'] == 'df-b'
        assert _mis_body['target_document'] == 'Adapter_G12' and _mis_body['target_is_open'] is True
    # Doc B must remain 100% untouched!
    assert H.builds == _builds_before_b and not _doc_b_des.userParameters.d

    # Save-As copy disambiguation: Doc A Copy shares creationId='cid-a' but has dataFile.id='df-a-copy'
    _doc_a_copy.activate()
    e2e._store(reload=True)
    _copy_rpc = _call_on_bg(lambda: mcp_mod.handle_rpc(
        {'jsonrpc': '2.0', 'id': 309, 'method': 'tools/call',
         'params': {'name': 'build_dsl', 'arguments': {'dsl': _stop_dsl(77), 'document_id': 'df-a'}}},
        _svc_host,
    ))
    assert _copy_rpc['result']['isError'] is True
    assert json.loads(_copy_rpc['result']['content'][0]['text'])['code'] == 'document_mismatch'

    # Explicit activate_document switches back to Doc A, then build succeeds
    _act_rpc = _call_on_bg(lambda: mcp_mod.handle_rpc(
        {'jsonrpc': '2.0', 'id': 310, 'method': 'tools/call',
         'params': {'name': 'activate_document', 'arguments': {'document_id': 'df-a'}}},
        _svc_host,
    ))
    assert _act_rpc['result']['isError'] is False
    _act_body = json.loads(_act_rpc['result']['content'][0]['text'])
    assert _act_body['ok'] is True and _act_body['document_id'] == 'df-a' and _doc_a.isActive
    _resumed_rpc = _call_on_bg(lambda: mcp_mod.handle_rpc(
        {'jsonrpc': '2.0', 'id': 311, 'method': 'tools/call',
         'params': {'name': 'build_dsl', 'arguments': {
             'dsl': _stop_dsl(60), 'document_id': 'df-a', 'chat_id': _doc_a_chat,
         }}},
        _svc_host,
    ))
    assert _resumed_rpc['result']['isError'] is False
    assert _doc_a_des.userParameters.d['stop_w'].expression == '60 mm'
    # Fusion-prefixed parameter name in set_parameter maps back to DSL key cleanly
    _c_a = e2e._store().get(_doc_a_chat)
    _v_a = _c_a.current_version()
    _doc_a_des.userParameters.d['prefixed_stop_w'] = _doc_a_des.userParameters.d.pop('stop_w')
    _doc_a_des.userParameters.d['prefixed_stop_w'].name = 'prefixed_stop_w'
    _v_a['param_map'] = {'stop_w': 'prefixed_stop_w'}
    _pref_rpc = _call_on_bg(lambda: mcp_mod.handle_rpc(
        {'jsonrpc': '2.0', 'id': 312, 'method': 'tools/call',
         'params': {'name': 'set_parameter', 'arguments': {
             'name': 'prefixed_stop_w', 'expression': '52 mm', 'document_id': 'df-a', 'chat_id': _doc_a_chat,
         }}},
        _svc_host,
    ))
    assert _pref_rpc['result']['isError'] is False, _pref_rpc
    assert _doc_a_des.userParameters.d['prefixed_stop_w'].expression == '52 mm'
    assert _v_a['dsl']['parameters']['stop_w'] == '52 mm'
finally:
    H.design = _saved_h_design
    _h_app.activeProduct = _saved_app_prod
    _h_app.documents = _saved_app_docs
    _h_app.activeDocument = _saved_app_adoc
    e2e._store(reload=True)

# 30d. delete_version deletes chained user parameters in reverse dependency order
_dep_params = {'base_len': '15 mm', 'z_mid': 'base_len + 10 mm', 'z_top': 'z_mid + 5 mm'}


class _DepParam:
    def __init__(self, name):
        self.name = name

    def deleteMe(self):
        # Simulate Fusion refusing deletion while another parameter expression still references `self.name`
        for other_k, other_expr in _dep_params.items():
            if other_k != self.name and _re.search(rf'\b{_re.escape(self.name)}\b', other_expr):
                return False
        _dep_params.pop(self.name, None)
        return True


_dep_design = _NS(
    timeline=_NS(timelineGroups=_Coll([]), moveToEnd=lambda: None),
    userParameters=_NS(itemByName=lambda n: _DepParam(n) if n in _dep_params else None),
    findEntityByToken=lambda tok: [],
)
dsl.delete_version(_dep_design, None, param_names=['base_len', 'z_mid', 'z_top'])
assert _dep_params == {}, _dep_params

# ---------------------------------------------------------------------------
# 31. Build progress visibility: Fusion ProgressDialog (when panel closed) + Stop cancel + MCP SSE progress
# ---------------------------------------------------------------------------
H.progress_dialog.clear()
H.progress_bar.clear()
_prog_events = []
_pal_31 = H.palettes.get('VibeShaper_Palette')
_saved_vis_31 = getattr(_pal_31, 'isVisible', True)
try:
    # Panel hidden (typical MCP usage): dedicated Fusion ProgressDialog shows overall step progress and hides
    if _pal_31 is not None:
        _pal_31.isVisible = False
    _prog_dsl = lambda w: {
        'name': 'prog_part', 'parameters': {'prog_w': f'{w} mm'},
        'timeline': [
            {'op': 'sketch', 'id': 'ps1', 'plane': 'xy',
             'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'prog_w'}]},
            {'op': 'extrude', 'id': 'pe1', 'sketch': 'ps1', 'distance': '10 mm', 'mode': 'new_body'},
        ],
    }
    _prog_res = _call_on_bg(lambda: _svc_host.build_dsl(
        _prog_dsl(58), True, None,
        on_progress=lambda done, total, label: _prog_events.append((done, total, label)),
    ))
    assert _prog_res['ok'] is True, _prog_res
    assert any(ev[0] == 'show' and 'prog part' in ev[1] and ev[3] == 0 and ev[4] >= 2 for ev in H.progress_dialog), H.progress_dialog
    assert any(ev[0] == 'val' and ev[1] >= 1 for ev in H.progress_dialog), H.progress_dialog
    assert H.progress_dialog[-1] == ('hide',), H.progress_dialog
    assert H.progress_bar == []  # never touches Fusion's singleton compute status bar
    assert len(_prog_events) >= 3 and _prog_events[-1][0] == _prog_events[-1][1] and _prog_events[-1][2] == 'Done', _prog_events

    # Clicking Stop in ProgressDialog cancels & rolls back the MCP build cleanly
    H.progress_dialog.clear()
    H.cancel_on_step = 1
    _cancel_res = _call_on_bg(lambda: _svc_host.build_dsl(_prog_dsl(62), False, None))
    H.cancel_on_step = None
    assert _cancel_res['ok'] is False and 'stopped' in _cancel_res['error'].lower(), _cancel_res
    assert H.progress_dialog[-1] == ('hide',), H.progress_dialog
    assert H.design.userParameters.d['prog_w'].expression == '58 mm'  # rolled back cleanly!

    # Panel visible: progress goes to panel only (no floating ProgressDialog)
    H.progress_dialog.clear()
    if _pal_31 is not None:
        _pal_31.isVisible = True
    _prog_res2 = _call_on_bg(lambda: _svc_host.build_dsl(_prog_dsl(59), False, None))
    assert _prog_res2['ok'] is True, _prog_res2
    assert H.progress_dialog == [] and H.progress_bar == [], (H.progress_dialog, H.progress_bar)
finally:
    H.cancel_on_step = None
    if _pal_31 is not None:
        _pal_31.isVisible = _saved_vis_31

# MCP Streamable HTTP SSE progress streaming when client passes _meta.progressToken + Accept: text/event-stream
import socket as _sock31
with _sock31.socket() as _s31:
    _s31.bind(('127.0.0.1', 0))
    _sse_port = _s31.getsockname()[1]

_sse_svc = mcp_mod.MCPService()


def _sse_fake_build(raw, new_chat=False, mode=None, document_id=None, chat_id=None,
                    require_document_id=False, on_progress=None):
    if on_progress:
        on_progress(0, 2, 'Creating parameters')
        on_progress(1, 2, 'extrude body')
        on_progress(2, 2, 'Done')
    return {'ok': True, 'version': 1, 'document_id': document_id}


_sse_host = svc_reg.ServiceHost(
    tools=lambda: [], run_tool=lambda n, a: {}, dsl_spec=lambda: '', validate_dsl=lambda d: {'valid': True},
    build_dsl=_sse_fake_build, get_current_dsl=lambda: {}, set_parameter=lambda n, e, **k: {'ok': True},
    get_bom=lambda: {}, log=lambda *_: None,
)
_sse_svc.apply({'enabled': True, 'port': _sse_port}, _sse_host)
try:
    _sse_payload = json.dumps({
        'jsonrpc': '2.0', 'id': 77, 'method': 'tools/call',
        'params': {
            'name': 'build_dsl',
            'arguments': {'dsl': _stop_dsl(58), 'document_id': 'doc-sse'},
            '_meta': {'progressToken': 'tok-42'},
        },
    }).encode('utf-8')
    _sse_req = urllib.request.Request(
        f'http://127.0.0.1:{_sse_port}/mcp',
        data=_sse_payload,
        headers={'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'},
        method='POST',
    )
    with urllib.request.urlopen(_sse_req, timeout=5) as _sse_resp:
        assert 'text/event-stream' in (_sse_resp.headers.get('Content-Type') or '').lower()
        _raw_sse = _sse_resp.read().decode('utf-8')
    _frames = [json.loads(ln[5:].strip()) for ln in _raw_sse.splitlines() if ln.startswith('data:')]
    _notifs = [f for f in _frames if f.get('method') == 'notifications/progress']
    _final = [f for f in _frames if f.get('id') == 77]
    assert len(_notifs) == 3, _frames
    assert [n['params'] for n in _notifs] == [
        {'progressToken': 'tok-42', 'progress': 0, 'total': 2, 'message': 'Creating parameters'},
        {'progressToken': 'tok-42', 'progress': 1, 'total': 2, 'message': 'extrude body'},
        {'progressToken': 'tok-42', 'progress': 2, 'total': 2, 'message': 'Done'},
    ], _notifs
    assert len(_final) == 1 and _final[0]['result']['isError'] is False
finally:
    _sse_svc.stop()

# ---------------------------------------------------------------------------
# 32. Viewport capture: guaranteed fit before snapshot, CT-like section views, and Inspect ProgressDialog
# ---------------------------------------------------------------------------
_v32_events = []
_v32_created_secs = []
_v32_deleted_secs = []


class _FakeCam32:
    def __init__(self):
        self.eye = _P(10, -10, 8)
        self.target = _P(0, 0, 0)
        self.upVector = _P(0, 0, 1)
        self.viewExtents = 12.5
        self.isSmoothTransition = True
        self.isFitView = False


class _FakeVP32:
    def __init__(self):
        self._cam = _FakeCam32()

    @property
    def camera(self):
        return self._cam

    @camera.setter
    def camera(self, c):
        self._cam = c
        _v32_events.append(('cam', round(c.eye.x, 2), round(c.eye.y, 2), round(c.eye.z, 2), c.isFitView, c.isSmoothTransition))

    def fit(self):
        _v32_events.append(('fit',))

    def refresh(self):
        _v32_events.append(('refresh',))

    def saveAsImageFile(self, path, w, h):
        _v32_events.append(('save', w, h))
        pathlib.Path(path).write_bytes(b'\x89PNG\r\n\x1a\nfake')
        return True


class _FakeSecObj32:
    def __init__(self, plane_name, dist_cm, flipped, hatch):
        self.plane_name = plane_name
        self.dist_cm = dist_cm
        self.flipped = flipped
        self.isHatchShown = hatch
        self.isLightBulbOn = True

    def deleteMe(self):
        _v32_deleted_secs.append((self.plane_name, round(self.dist_cm, 4), self.flipped))
        return True


class _FakeSecAnalyses32:
    def __init__(self, existing):
        self._existing = list(existing)

    @property
    def count(self):
        return len(self._existing)

    def item(self, i):
        return self._existing[i]

    def createInput(self, plane, dist_cm):
        inp = _NS(plane=plane, dist_cm=dist_cm, flipped=False, isHatchShown=True)
        inp.flip = lambda: setattr(inp, 'flipped', not inp.flipped)
        return inp

    def add(self, inp):
        s = _FakeSecObj32(inp.plane.name, inp.dist_cm, inp.flipped, inp.isHatchShown)
        _v32_created_secs.append((inp.plane.name, round(inp.dist_cm, 4), inp.flipped, inp.isHatchShown))
        return s


_existing_sec32 = _NS(isLightBulbOn=True)
_analyses32 = _NS(isLightBulbOn=False, sectionAnalyses=_FakeSecAnalyses32([_existing_sec32]))
_body32 = _NS(isVisible=True, boundingBox=_NS(minPoint=_P(0, -1, 0), maxPoint=_P(2, 1, 5)))  # 0..20, -10..10, 0..50 mm
_root32 = _NS(
    bRepBodies=_Coll([_body32]),
    allOccurrences=_Coll([]),
    yZConstructionPlane=_NS(name='YZ', geometry=_NS(normal=_P(1, 0, 0))),
    xZConstructionPlane=_NS(name='XZ', geometry=_NS(normal=_P(0, -1, 0))),  # Fusion's XZ plane normal is -Y
    xYConstructionPlane=_NS(name='XY', geometry=_NS(normal=_P(0, 0, 1))),
)
_des32 = _NS(rootComponent=_root32, analyses=_analyses32)
_vp32 = _FakeVP32()
_app32 = _NS(activeViewport=_vp32)
_p32_ticks = []
_ctx32 = toolbox.ToolContext(_app32, _des32, {}, progress=lambda d, t, lbl: _p32_ticks.append((d, t, lbl)))

# 32a. Autofit frames the model bbox even on "current" view (centering target before save), and viewExtents is restored
_cur_t32 = []
_orig_save32 = _vp32.saveAsImageFile
def _spy_save32(path, w, h):
    _cur_t32.append((round(_vp32.camera.target.x, 3), round(_vp32.camera.target.y, 3), round(_vp32.camera.target.z, 3)))
    return _orig_save32(path, w, h)
_vp32.saveAsImageFile = _spy_save32
_r32_cur = vt.capture_viewport(_ctx32, {'views': ['current']})
_vp32.saveAsImageFile = _orig_save32
assert _r32_cur['views'] == ['current'] and _cur_t32 == [(1.0, 0.0, 2.5)], _cur_t32
assert _vp32.camera.viewExtents == 12.5

# 32b. CT-like sections: single offset (with -Y normal sign inversion), explicit offsets, and auto-spaced slices
_v32_events.clear()
_v32_created_secs.clear()
_v32_deleted_secs.clear()
_p32_ticks.clear()
_r32_ct = vt.capture_viewport(_ctx32, {
    'sections': [
        {'axis': 'y', 'offset': 5, 'view': 'iso'},          # XZ normal=-Y -> dist_cm = -0.5
        {'axis': 'x', 'offset': 'center', 'flip': True},    # midpoint of 0..20 = 10 mm -> dist_cm = 1.0, default view 'left'
        {'axis': 'z', 'slices': 3, 'hatch': False},         # 0..50 mm with 10% pad -> 5, 25, 45 mm
    ],
})
assert _r32_ct['views'] == [] and _r32_ct['count'] == 5
assert [(s['axis'], s['offset_mm'], s['view'], s['flip']) for s in _r32_ct['sections']] == [
    ('y', 5.0, 'iso', False),
    ('x', 10.0, 'left', True),
    ('z', 5.0, 'top', False),
    ('z', 25.0, 'top', False),
    ('z', 45.0, 'top', False),
], _r32_ct['sections']
assert _v32_created_secs == [
    ('XZ', -0.5, False, True),
    ('YZ', 1.0, True, True),
    ('XY', 0.5, False, False),
    ('XY', 2.5, False, False),
    ('XY', 4.5, False, False),
], _v32_created_secs
assert len(_v32_deleted_secs) == 5  # every temporary section cleaned up!
assert _existing_sec32.isLightBulbOn is True and _analyses32.isLightBulbOn is False  # restored!
assert _p32_ticks[-1] == (5, 5, 'Done') and len(_p32_ticks) == 6
assert vt.label('capture_viewport', {}, _r32_ct) == 'Captured viewport (5 sections)'

# Validation checks for sections
for _bad_sec, _smsg in [
    ({'sections': [{'axis': 'w'}]}, 'axis must be'),
    ({'sections': [{'axis': 'z', 'offset': 5, 'slices': 3}]}, 'at most one'),
    ({'sections': [{'axis': 'z', 'slices': 1}]}, 'between 2 and'),
    ({'views': ['iso', 'front', 'right', 'top'], 'sections': [{'axis': 'z', 'slices': 5}]}, 'At most 8'),
]:
    try:
        vt.capture_viewport(_ctx32, _bad_sec)
    except toolbox.ToolError as _e:
        assert _smsg in str(_e), (_smsg, str(_e))
    else:
        raise AssertionError(f'expected section validation error: {_smsg}')

# 32c. E2E MCP inspect: capture_viewport shows ProgressDialog (even if panel is visible), get_overview does not
_h_app32 = e2e._app()
_saved_vp32 = getattr(_h_app32, 'activeViewport', None)
try:
    _h_app32.activeViewport = _FakeVP32()
    H.progress_dialog.clear()
    _ov32 = _call_on_bg(lambda: _svc_host.run_tool('get_selection', {}))
    assert 'items' in _ov32 and H.progress_dialog == [], (_ov32, H.progress_dialog)  # fast inspection does not flash dialog

    H.progress_dialog.clear()
    _cap32_ticks = []
    _cap32 = _call_on_bg(lambda: _svc_host.run_tool(
        'capture_viewport', {'views': ['iso', 'front']},
        on_progress=lambda d, t, lbl: _cap32_ticks.append((d, t, lbl)),
    ))
    assert _cap32['count'] == 2 and _cap32['views'] == ['iso', 'front'], _cap32
    assert any(ev[0] == 'show' and 'Inspecting' in ev[1] and ev[4] == 2 for ev in H.progress_dialog), H.progress_dialog
    assert H.progress_dialog[-1] == ('hide',), H.progress_dialog
    assert _cap32_ticks[-1] == (2, 2, 'Done'), _cap32_ticks
finally:
    _h_app32.activeViewport = _saved_vp32

# 32d. Fixed-angle camera rotations around world axes (views + sections + non-compounding current)
_e_r, _u_r = vt._apply_rotations((0, -1, 0), (0, 0, 1), [('z', 90.0)])
assert tuple(round(v, 6) for v in _e_r) == (1.0, 0.0, 0.0) and tuple(round(v, 6) for v in _u_r) == (0.0, 0.0, 1.0)
_e_t, _u_t = vt._apply_rotations((0, -1, 0), (0, 0, 1), [('x', -90.0)])
assert tuple(round(v, 6) for v in _e_t) == (0.0, 0.0, 1.0) and tuple(round(v, 6) for v in _u_t) == (0.0, 1.0, 0.0)

_rot_eyes = []


class _RotVP32(_FakeVP32):
    def saveAsImageFile(self, path, w, h):
        _rot_eyes.append((round(self.camera.eye.x, 2), round(self.camera.eye.y, 2), round(self.camera.eye.z, 2),
                          round(self.camera.upVector.x, 2), round(self.camera.upVector.y, 2), round(self.camera.upVector.z, 2)))
        return super().saveAsImageFile(path, w, h)


_rvp32 = _RotVP32()
_rvp32.camera.eye = _P(0, -10, 0)  # start looking from front (-Y)
_rvp32.camera.target = _P(0, 0, 0)
_rvp32.camera.upVector = _P(0, 0, 1)
_rctx32 = toolbox.ToolContext(_NS(activeViewport=_rvp32), _des32, {})
_r32_rot = vt.capture_viewport(_rctx32, {
    'fit': False,
    'views': [
        {'view': 'front', 'rotate': [{'axis': 'z', 'angle': '90 deg'}]},
        {'base': 'current', 'rotate': {'z': 90}},
        {'base': 'current', 'rotate': {'z': 180}},  # relative to original (-Y), NOT compounded!
    ],
    'sections': [
        {'axis': 'y', 'offset': 0, 'view': 'front', 'rotate': {'z': 30, 'x': -15}},
    ],
})
assert _r32_rot['views'] == ['front[z+90°]', 'current[z+90°]', 'current[z+180°]'], _r32_rot['views']
assert _r32_rot['sections'][0]['rotate'] == [{'axis': 'z', 'angle': 30.0}, {'axis': 'x', 'angle': -15.0}]
# View 0 & 1 both rotated +90 deg around Z from -Y -> +X (10, 0, 0); View 2 rotated +180 deg -> +Y (0, 10, 0)
assert _rot_eyes[0][:3] == (10.0, 0.0, 0.0) and _rot_eyes[1][:3] == (10.0, 0.0, 0.0), _rot_eyes
assert _rot_eyes[2][:3] == (0.0, 10.0, 0.0), _rot_eyes
# Original camera restored to (0, -10, 0)
assert (round(_rvp32.camera.eye.x, 2), round(_rvp32.camera.eye.y, 2), round(_rvp32.camera.eye.z, 2)) == (0.0, -10.0, 0.0)
for _bad_rot, _rmsg in [
    ({'views': [{'view': 'front', 'rotate': [{'axis': 'w', 'angle': 30}]}]}, 'axis must be'),
    ({'views': [{'view': 'front', 'rotate': {'z': 'fast'}}]}, 'invalid angle'),
]:
    try:
        vt.capture_viewport(_rctx32, _bad_rot)
    except toolbox.ToolError as _e:
        assert _rmsg in str(_e), (_rmsg, str(_e))
    else:
        raise AssertionError(f'expected rotation validation error: {_rmsg}')

# 32e. Regression: multi-slice sections stay active when Fusion auto-disables analyses.isLightBulbOn on delete/hide
_ms_bulb_at_save = []
_ms_live_secs = []


class _FusionLikeSec:
    def __init__(self, analyses_obj):
        self._a = analyses_obj
        self._bulb = True

    @property
    def isLightBulbOn(self):
        return self._bulb

    @isLightBulbOn.setter
    def isLightBulbOn(self, v):
        self._bulb = bool(v)
        if not any(s._bulb for s in _ms_live_secs):
            self._a.isLightBulbOn = False  # Fusion turns Analysis folder off when no analysis is visible

    def deleteMe(self):
        if self in _ms_live_secs:
            _ms_live_secs.remove(self)
        if not _ms_live_secs:
            self._a.isLightBulbOn = False  # Fusion turns Analysis folder off when last section is deleted
        return True


_ms_analyses = _NS(isLightBulbOn=False)


class _FusionLikeSecColl:
    count = 0

    def item(self, i):
        return _ms_live_secs[i]

    def createInput(self, plane, dist_cm):
        inp = _NS(plane=plane, dist_cm=dist_cm, flipped=False, isHatchShown=True)
        inp.flip = lambda: setattr(inp, 'flipped', not inp.flipped)
        return inp

    def add(self, inp):
        s = _FusionLikeSec(_ms_analyses)
        _ms_live_secs.append(s)
        return s


_ms_analyses.sectionAnalyses = _FusionLikeSecColl()
_ms_des = _NS(rootComponent=_root32, analyses=_ms_analyses)


class _MsVP(_FakeVP32):
    def saveAsImageFile(self, path, w, h):
        active_cnt = sum(1 for s in _ms_live_secs if s.isLightBulbOn)
        _ms_bulb_at_save.append((_ms_analyses.isLightBulbOn, active_cnt))
        return super().saveAsImageFile(path, w, h)


_ms_res = vt.capture_viewport(
    toolbox.ToolContext(_NS(activeViewport=_MsVP()), _ms_des, {}),
    {'sections': [{'axis': 'y', 'offsets': [0, -18, -30]}, {'axis': 'y', 'offset': 0, 'flip': True}]},
)
assert _ms_res['count'] == 4
# Default camera for axis='y' is 'back' (flip=False) and 'front' (flip=True)
assert [s['view'] for s in _ms_res['sections']] == ['back', 'back', 'back', 'front'], _ms_res['sections']
# On EVERY slice (not just slice 0!), analyses.isLightBulbOn is True and exactly 1 temp section is visible!
assert _ms_bulb_at_save == [(True, 1), (True, 1), (True, 1), (True, 1)], _ms_bulb_at_save
# All temporary sections deleted and Analysis folder restored afterward
assert _ms_live_secs == [] and _ms_analyses.isLightBulbOn is False

# ---------------------------------------------------------------------------
# 33. Nested sub-assemblies, grounded instances, and all 7 Fusion motion joints
# ---------------------------------------------------------------------------
_box_tl33 = [
    {'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [
        {'type': 'center_rectangle', 'center': [0, 0], 'width': 'w', 'height': 'w'}]},
    {'op': 'extrude', 'sketch': 's', 'distance': 'h', 'mode': 'new_body'},
]

# 33a. Validation of nested sub-assemblies (3 levels) + all 7 motion joint types
_asm33 = {
    'name': 'mech_rig',
    'parameters': {
        'w': '20 mm', 'h': '10 mm', 'arm_x': '50 mm', 'stroke': '30 mm',
        'swing_max': '45 deg', 'init_rot': '15 deg', 'offset_z': 'h + 5 mm',
    },
    'timeline': [],
    'components': [
        {'id': 'base', 'name': 'Base', 'material': 'Aluminum 6061', 'timeline': list(_box_tl33)},
        {'id': 'slider_blk', 'name': 'Slider', 'timeline': list(_box_tl33)},
        {'id': 'cyl_rod', 'name': 'Rod', 'timeline': list(_box_tl33)},
        {'id': 'pin_arm', 'name': 'Pin Arm', 'timeline': list(_box_tl33)},
        {'id': 'plate', 'name': 'Planar Plate', 'timeline': list(_box_tl33)},
        {'id': 'gimbal', 'name': 'Gimbal', 'timeline': list(_box_tl33)},
        {
            'id': 'arm_sub', 'name': 'Arm Sub-Assembly',
            'components': [
                {'id': 'link', 'name': 'Link', 'timeline': list(_box_tl33)},
                {
                    'id': 'tip_sub', 'name': 'Tip Sub',
                    'components': [
                        {'id': 'roller', 'name': 'Roller', 'timeline': list(_box_tl33)},
                    ],
                    'instances': [{'id': 'roller_1', 'component': 'roller'}],
                },
            ],
            'instances': [
                {'id': 'link_1', 'component': 'link'},
                {'id': 'tip_1', 'component': 'tip_sub', 'position': ['arm_x', 0, 0]},
            ],
            'joints': [
                {'id': 'tip_spin', 'type': 'revolute', 'part1': 'tip_1/roller_1', 'part2': 'link_1',
                 'origin': ['arm_x', 0, 0], 'axis': 'z',
                 'limits': {'min': '-swing_max', 'max': 'swing_max', 'rest': '0 deg'}, 'value': 'init_rot'},
            ],
        },
    ],
    'instances': [
        {'id': 'base_1', 'component': 'base', 'grounded': True},
        {'id': 'arm_l', 'component': 'arm_sub', 'position': [0, 0, 'offset_z']},
        {'id': 'arm_r', 'component': 'arm_sub', 'position': [0, 'arm_x', 'offset_z']},
        {'id': 'slider_1', 'component': 'slider_blk', 'position': ['arm_x', 0, 0]},
        {'id': 'rod_1', 'component': 'cyl_rod', 'position': [0, 'arm_x', 0]},
        {'id': 'pin_1', 'component': 'pin_arm', 'position': ['arm_x', 'arm_x', 0]},
        {'id': 'plate_1', 'component': 'plate', 'position': [0, 0, 'h']},
        {'id': 'gimbal_1', 'component': 'gimbal', 'position': [0, 0, 'offset_z']},
    ],
    'joints': [
        {'id': 'j_rigid', 'type': 'rigid', 'part1': 'arm_r', 'part2': 'base_1'},
        {'id': 'j_rg', 'name': 'Rigid Lock', 'type': 'rigid_group',
         'parts': ['base_1', 'arm_r', 'arm_l/link_1'], 'include_children': False},
        {'id': 'j_rg_sub', 'type': 'rigid_group', 'parts': ['arm_r'], 'include_children': True},
        {'id': 'j_rev', 'type': 'revolute', 'part1': 'arm_l/link_1', 'part2': 'base_1',
         'origin': [0, 0, 'offset_z'], 'axis': 'y',
         'limits': {'min': '-30 deg', 'max': 'swing_max', 'rest': '0 deg'}, 'value': '10 deg'},
        {'id': 'j_slide', 'type': 'slider', 'part1': 'slider_1', 'part2': 'base_1',
         'origin': ['arm_x', 0, 0], 'axis': 'x',
         'limits': {'min': '0 mm', 'max': 'stroke', 'rest': '5 mm'}, 'value': '10 mm'},
        {'id': 'j_cyl', 'type': 'cylindrical', 'part1': 'rod_1', 'part2': 'base_1',
         'origin': [0, 'arm_x', 0], 'axis': 'z',
         'rotation_limits': {'min': '-90 deg', 'max': '90 deg'},
         'slide_limits': {'min': '0 mm', 'max': 'stroke'}, 'rotation': '20 deg', 'slide': '5 mm'},
        {'id': 'j_pin', 'type': 'pin_slot', 'part1': 'pin_1', 'part2': 'base_1',
         'origin': ['arm_x', 'arm_x', 0], 'axis': 'z', 'slide_axis': 'x',
         'rotation_limits': {'min': '-45 deg', 'max': '45 deg'},
         'slide_limits': {'min': '-10 mm', 'max': '10 mm'}, 'rotation': '5 deg', 'slide': '2 mm'},
        {'id': 'j_planar', 'type': 'planar', 'part1': 'plate_1', 'part2': 'base_1',
         'origin': [0, 0, 'h'], 'axis': 'z', 'slide_axis': 'y',
         'rotation_limits': {'min': '-180 deg', 'max': '180 deg'},
         'slide_limits': {'min': '-20 mm', 'max': '20 mm'},
         'slide_limits2': {'min': '-15 mm', 'max': '15 mm'},
         'rotation': '15 deg', 'slide': '3 mm', 'slide2': '-4 mm'},
        {'id': 'j_ball', 'type': 'ball', 'part1': 'gimbal_1', 'part2': 'base_1',
         'origin': [0, 0, 'offset_z'], 'pitch_axis': 'y', 'yaw_axis': 'z',
         'pitch_limits': {'min': '-25 deg', 'max': '25 deg'},
         'yaw_limits': {'min': '-35 deg', 'max': '35 deg'},
         'roll_limits': {'min': '-10 deg', 'max': '10 deg'},
         'pitch': '5 deg', 'yaw': '-5 deg', 'roll': '2 deg'},
    ],
}
validate(_asm33)

# Validation errors for invalid joints / nested sub-assemblies
for _bad33, _err33 in [
    ({'parameters': {}, 'timeline': _box_tl33, 'joints': [{'type': 'rigid', 'part1': 'a', 'part2': 'b'}]},
     'joints need components'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33, 'instances': [{'component': 'a'}]}]},
     'instances need components'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33, 'joints': [{'type': 'rigid', 'part1': 'a', 'part2': 'b'}]}]},
     'joints need components'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'joints': [{'type': 'hinge', 'part1': 'a', 'part2': 'b'}]},
     'type must be one of'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'joints': [{'type': 'rigid', 'part1': 'a', 'part2': 'a'}]},
     'must be different'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'joints': [{'type': 'rigid', 'part1': 'a', 'part2': 'missing'}]},
     'not found'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'instances': [{'id': 'a1', 'component': 'a'}, {'id': 'a2', 'component': 'a'}],
      'joints': [{'type': 'rigid', 'part1': 'a', 'part2': 'b'}]},
     'not found'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'joints': [{'type': 'pin_slot', 'part1': 'a', 'part2': 'b', 'axis': 'z', 'slide_axis': 'z'}]},
     'must be perpendicular'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'joints': [{'type': 'planar', 'part1': 'a', 'part2': 'b', 'axis': 'x', 'slide_axis': 'x'}]},
     'must be perpendicular'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'joints': [{'type': 'ball', 'part1': 'a', 'part2': 'b', 'pitch_axis': 'y', 'yaw_axis': 'y'}]},
     'must be different'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}],
      'instances': [{'component': 'a', 'grounded': 'yes'}]},
     'grounded must be true or false'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'joints': [{'type': 'revolute', 'part1': 'a', 'part2': 'b', 'limits': {}}]},
     'at least one of "min"'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'joints': [{'type': 'rigid_group', 'parts': []}]},
     'non-empty "parts"'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'joints': [{'type': 'rigid_group', 'parts': ['a', 'a']}]},
     'duplicate part'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'joints': [{'type': 'rigid_group', 'parts': ['a'], 'include_children': True}]},
     'at least 2 parts'),
    ({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [],
      'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
      'joints': [{'type': 'rigid_group', 'parts': ['a', 'b'], 'include_children': 'yes'}]},
     'include_children must be true or false'),
]:
    try:
        validate(_bad33)
    except ValueError as _e:
        assert _err33 in str(_e), (_err33, str(_e))
    else:
        raise AssertionError(f'expected validation error: {_err33}')

# Excessive nesting depth rejected
_deep33 = {'id': 'leaf', 'timeline': _box_tl33}
for _lvl in range(dsl_mod.MAX_ASSEMBLY_DEPTH + 2):
    _deep33 = {'id': f'lvl_{_lvl}', 'components': [_deep33]}
try:
    validate({'parameters': {'w': '10 mm', 'h': '5 mm'}, 'timeline': [], 'components': [_deep33]})
except ValueError as _e:
    assert 'maximum depth' in str(_e), str(_e)
else:
    raise AssertionError('expected max assembly depth error')

# 33b. count_steps, disambiguate_parameters, placement_parameters, expand_shapes across nested sub-assemblies & joints
assert dsl_mod.count_steps(_asm33) == 8 * 2 + 1 + 9  # 8 leaf timelines (2 steps each) + 1 nested joint + 9 top joints/rigid_groups
_dis33 = dsl_mod.disambiguate_parameters(_asm33, {'w', 'arm_x'})
assert 'mech_rig2_w' in _dis33['parameters'] and 'mech_rig2_swing_max' in _dis33['parameters']
# Nested joint expressions remapped, part refs untouched
_nested_j33 = _dis33['components'][6]['joints'][0]
assert _nested_j33['part1'] == 'tip_1/roller_1' and _nested_j33['origin'] == ['mech_rig2_arm_x', 0, 0]
assert _nested_j33['limits']['max'] == 'mech_rig2_swing_max' and _nested_j33['value'] == 'mech_rig2_init_rot'
validate(_dis33)

_pp33 = dsl_mod.placement_parameters(_asm33)
assert {'arm_x', 'offset_z', 'h', 'stroke', 'swing_max', 'init_rot'}.issubset(_pp33), _pp33

# expand_shapes inside nested sub-assembly
_sh_sub33 = {
    'parameters': {'w': '30 mm', 't': '6 mm'},
    'timeline': [],
    'components': [{
        'id': 'sub',
        'components': [{
            'id': 'plate',
            'timeline': [
                {'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [
                    {'type': 'center_rectangle', 'center': [0, 0], 'width': 'w', 'height': 'w'}]},
                {'op': 'extrude', 'sketch': 's', 'distance': 't', 'mode': 'new_body'},
                {'op': 'bolt_hole', 'id': 'bh', 'size': 'M3', 'plane': 'xy', 'offset': 't',
                 'depth': '-t', 'center': [0, 0]},
            ],
        }],
    }],
}
_exp_sub33 = dsl_mod.expand_shapes(_sh_sub33)
assert all(s['op'] != 'bolt_hole' for s in _exp_sub33['components'][0]['components'][0]['timeline'])
validate(_exp_sub33)

# 33c. Recursive BOM multiplication across nested sub-assemblies
_bom_nested33 = {
    'parameters': {'w': '20 mm', 'h': '10 mm'},
    'timeline': [],
    'components': [
        {'id': 'chassis', 'name': 'Chassis', 'material': 'Aluminum', 'timeline': list(_box_tl33)},
        {
            'id': 'wheel_assy', 'name': 'Wheel Assembly',
            'components': [
                {'id': 'hub', 'name': 'Wheel Hub', 'material': 'PETG', 'timeline': list(_box_tl33)},
                {'id': 'bearing', 'name': '608 Bearing', 'timeline': list(_box_tl33),
                 'bom': [{'category': 'Bearings', 'item': '608-2RS', 'whole': True}]},
            ],
            'instances': [
                {'id': 'hub_1', 'component': 'hub'},
                {'id': 'brg_in', 'component': 'bearing', 'position': [0, 0, 0]},
                {'id': 'brg_out', 'component': 'bearing', 'position': [0, 0, 'h']},
            ],
            'joints': [
                {'type': 'revolute', 'part1': 'brg_in', 'part2': 'hub_1', 'axis': 'z'},
            ],
        },
        {
            'id': 'bought_act', 'name': 'Linear Actuator',
            'bom': [{'category': 'Actuators', 'item': 'Actuator 100mm', 'whole': True}],
            'components': [
                {'id': 'act_body', 'name': 'Act Body', 'timeline': list(_box_tl33)},
                {'id': 'act_rod', 'name': 'Act Rod', 'timeline': list(_box_tl33)},
            ],
        },
    ],
    'instances': [
        {'id': 'ch_1', 'component': 'chassis', 'grounded': True},
        {'id': 'w_fl', 'component': 'wheel_assy', 'position': [100, 50, 0]},
        {'id': 'w_fr', 'component': 'wheel_assy', 'position': [100, -50, 0]},
        {'id': 'w_rl', 'component': 'wheel_assy', 'position': [-100, 50, 0]},
        {'id': 'w_rr', 'component': 'wheel_assy', 'position': [-100, -50, 0]},
        {'id': 'act_1', 'component': 'bought_act', 'position': [0, 0, 20]},
    ],
}
_rows33 = {r['Item']: (r['Category'], r['Qty']) for r in bom_mod.collect(_bom_nested33)}
assert _rows33 == {
    '608-2RS': ('Bearings', 8.0),           # 4 wheels x 2 bearings
    'Actuator 100mm': ('Actuators', 1.0),   # whole: true suppresses child Made rows
    'Chassis': ('Made', 1.0),
    'Wheel Hub': ('Made', 4.0),             # 4 wheels x 1 hub (and no bogus 'Wheel Assembly' Made row!)
}, _rows33

# 33d. Mock Fusion execute() verifying nested occurrences, linked reuse, grounded, proxies, and all 7 joints
_j33_recorded = []
_rg33_recorded = []
_j33_groups = []
_j33_tok = [0]


def _next_tok33(prefix='t'):
    _j33_tok[0] += 1
    return f'{prefix}_{_j33_tok[0]}'


class _FakeLimits33:
    def __init__(self):
        self.isMinimumValueEnabled = False
        self.minimumValue = 0.0
        self.isMaximumValueEnabled = False
        self.maximumValue = 0.0
        self.isRestValueEnabled = False
        self.restValue = 0.0


class _FakeMotion33:
    def __init__(self, kind, args):
        self.kind = kind
        self.args = args
        self.rotationLimits = _FakeLimits33()
        self.slideLimits = _FakeLimits33()
        self.primarySlideLimits = _FakeLimits33()
        self.secondarySlideLimits = _FakeLimits33()
        self.pitchLimits = _FakeLimits33()
        self.yawLimits = _FakeLimits33()
        self.rollLimits = _FakeLimits33()
        self.rotationValue = None
        self.slideValue = None
        self.primarySlideValue = None
        self.secondarySlideValue = None
        self.pitchValue = None
        self.yawValue = None
        self.rollValue = None


class _FakeABJInput33:
    def __init__(self, occ1, occ2, geom):
        self.occ1 = occ1
        self.occ2 = occ2
        self.geom = geom
        self.motion = None

    def setAsRigidJointMotion(self):
        self.motion = _FakeMotion33('rigid', ())
        return True

    def setAsRevoluteJointMotion(self, *args):
        self.motion = _FakeMotion33('revolute', args)
        return True

    def setAsSliderJointMotion(self, *args):
        self.motion = _FakeMotion33('slider', args)
        return True

    def setAsCylindricalJointMotion(self, *args):
        self.motion = _FakeMotion33('cylindrical', args)
        return True

    def setAsPinSlotJointMotion(self, *args):
        self.motion = _FakeMotion33('pin_slot', args)
        return True

    def setAsPlanarJointMotion(self, *args):
        self.motion = _FakeMotion33('planar', args)
        return True

    def setAsBallJointMotion(self, *args):
        self.motion = _FakeMotion33('ball', args)
        return True


class _FakeABJColl33:
    def __init__(self, owner_comp, tl):
        self._owner = owner_comp
        self._tl = tl
        self._items = []

    @property
    def count(self):
        return len(self._items)

    def item(self, i):
        return self._items[i]

    def createInput(self, occ1, occ2, geom):
        return _FakeABJInput33(occ1, occ2, geom)

    def add(self, inp):
        j = _NS(
            name='',
            occurrenceOne=inp.occ1,
            occurrenceTwo=inp.occ2,
            geometry=inp.geom,
            jointMotion=inp.motion,
            owner=self._owner,
        )
        self._items.append(j)
        _j33_recorded.append(j)
        self._tl.markerPosition += 1
        return j


class _FakeSkPts33:
    def __init__(self):
        self.pts = []

    def add(self, pt):
        sp = _NS(geometry=pt)
        self.pts.append(sp)
        return sp


class _FakeSketches33:
    def __init__(self, tl):
        self._tl = tl
        self._items = []

    @property
    def count(self):
        return len(self._items)

    def item(self, i):
        return self._items[i]

    def add(self, plane):
        sk = _NS(
            name='',
            sketchPoints=_FakeSkPts33(),
            originPoint=_NS(geometry=_P(0, 0, 0)),
            isLightBulbOn=True,
            isVisible=True,
            modelToSketchSpace=lambda p: p,
            sketchCurves=_NS(
                sketchLines=_NS(
                    addCenterPointRectangle=lambda c, p: _Coll([
                        _NS(isConstruction=False, startSketchPoint=_NS(geometry=_P(0, 0, 0)), endSketchPoint=_NS(geometry=_P(1, 0, 0))),
                        _NS(isConstruction=False, startSketchPoint=_NS(geometry=_P(1, 0, 0)), endSketchPoint=_NS(geometry=_P(1, 1, 0))),
                    ]),
                    addByTwoPoints=lambda a, b: _NS(isConstruction=False),
                ),
            ),
            sketchDimensions=_NS(addDistanceDimension=lambda *a: _NS(parameter=_NS(expression=''))),
            geometricConstraints=_NS(
                addHorizontal=lambda *a: None, addVertical=lambda *a: None,
                addMidPoint=lambda *a: None, addCoincident=lambda *a: None,
                addVerticalPoints=lambda *a: None, addHorizontalPoints=lambda *a: None,
            ),
            profiles=_NS(count=1, item=lambda i: _NS()),
        )
        self._items.append(sk)
        self._tl.markerPosition += 1
        return sk


class _FakeOcc33:
    def __init__(self, comp, matrix, parent_ctx=None):
        self.component = comp
        self.transform2 = matrix
        self.name = comp.name
        self.isGrounded = False
        self.entityToken = _next_tok33('occ')
        self.assemblyContext = parent_ctx
        self.nativeObject = None if parent_ctx is None else self

    def createForAssemblyContext(self, ctx_occ):
        p = _FakeOcc33(self.component, self.transform2, parent_ctx=ctx_occ)
        p.name = self.name
        p.nativeObject = self
        return p


class _FakeOccColl33:
    def __init__(self, tl):
        self._tl = tl
        self._items = []

    @property
    def count(self):
        return len(self._items)

    def item(self, i):
        return self._items[i]

    def addNewComponent(self, mat):
        c = _FakeComp33(f'comp_{len(self._items)}', self._tl)
        o = _FakeOcc33(c, mat)
        self._items.append(o)
        self._tl.markerPosition += 1
        return o

    def addExistingComponent(self, comp, mat):
        o = _FakeOcc33(comp, mat)
        self._items.append(o)
        self._tl.markerPosition += 1
        return o


class _FakeRGColl33:
    def __init__(self, owner_comp, tl):
        self._owner = owner_comp
        self._tl = tl
        self._items = []

    @property
    def count(self):
        return len(self._items)

    def item(self, i):
        return self._items[i]

    def add(self, occ_coll, include_children):
        rg = _NS(
            name='',
            occurrences=_Coll(list(occ_coll._l)),
            include_children=include_children,
            isSuppressed=False,
            owner=self._owner,
        )
        self._items.append(rg)
        _rg33_recorded.append(rg)
        self._tl.markerPosition += 1
        return rg


class _FakeComp33:
    def __init__(self, name, tl):
        self.name = name
        self.entityToken = _next_tok33('comp')
        self.occurrences = _FakeOccColl33(tl)
        self.sketches = _FakeSketches33(tl)
        self.asBuiltJoints = _FakeABJColl33(self, tl)
        self.rigidGroups = _FakeRGColl33(self, tl)
        self.bRepBodies = _Coll([])
        self.xYConstructionPlane = _NS(name='XY')
        self.xZConstructionPlane = _NS(name='XZ')
        self.yZConstructionPlane = _NS(name='YZ')
        self.xConstructionAxis = _NS(name='X Axis')
        self.yConstructionAxis = _NS(name='Y Axis')
        self.zConstructionAxis = _NS(name='Z Axis')
        self.features = _NS(
            extrudeFeatures=_NS(
                createInput=lambda p, op: _NS(setDistanceExtent=lambda sym, dist: None),
                add=lambda inp: (setattr(tl, 'markerPosition', tl.markerPosition + 1) or _NS(faces=_Coll([]), bodies=_Coll([]))),
            )
        )


class _FakeMat33:
    def __init__(self):
        self.translation = _P(0, 0, 0)
        self.rotations = []

    @classmethod
    def create(cls):
        return cls()

    def setToRotation(self, a, vec, org):
        self.rotations.append((a, vec))

    def transformBy(self, other):
        self.rotations.extend(other.rotations)


class _FakeUM33:
    def __init__(self, params):
        self._params = params

    def isValidExpression(self, s, u):
        return bool(str(s).strip())

    def evaluateExpression(self, s, u):
        ev = bom_mod.Evaluator(self._params)
        val = ev(s)
        if u == 'mm':
            return val / 10.0  # Fusion cm
        if u == 'deg':
            return val  # bom.Evaluator already converts 'deg' to radians!
        return val


class _FakeTLGroups33:
    def add(self, a, b):
        g = _NS(start=a, end=b, name='', isCollapsed=False)
        _j33_groups.append(g)
        return g


_tl33 = _NS(markerPosition=0, timelineGroups=_FakeTLGroups33())
_root33 = _FakeComp33('root', _tl33)
_up33 = {}


class _FakeUPColl33:
    @property
    def count(self):
        return len(_up33)

    def item(self, i):
        return list(_up33.values())[i]

    def itemByName(self, n):
        return _up33.get(n)

    def add(self, n, val, u, cmt):
        p = _NS(name=n, expression=val, unit=u)
        _up33[n] = p
        return p


_des33 = _NS(
    designType=0,
    rootComponent=_root33,
    timeline=_tl33,
    unitsManager=_FakeUM33(_asm33['parameters']),
    userParameters=_FakeUPColl33(),
)

_saved_adsk33 = {k: sys.modules.get(k) for k in ('adsk', 'adsk.core', 'adsk.fusion')}
try:
    _m_core33 = types.ModuleType('adsk.core')
    _m_core33.Point3D = _NS(create=lambda x, y, z: _P(x, y, z))
    _m_core33.Vector3D = _NS(create=lambda x, y, z: _P(x, y, z))
    _m_core33.Matrix3D = _FakeMat33
    _m_core33.ValueInput = _NS(createByString=lambda s: s)
    def _make_obj_coll33():
        c = _NS(_l=[])
        c.add = lambda x: c._l.append(x)
        return c

    _m_core33.ObjectCollection = _NS(create=_make_obj_coll33)

    _m_fusion33 = types.ModuleType('adsk.fusion')
    _m_fusion33.DesignTypes = _NS(ParametricDesignType=0)
    _m_fusion33.FeatureOperations = _NS(
        NewBodyFeatureOperation=0, JoinFeatureOperation=1, CutFeatureOperation=2, IntersectFeatureOperation=3,
    )
    _m_fusion33.JointDirections = _NS(
        XAxisJointDirection=0, YAxisJointDirection=1, ZAxisJointDirection=2, CustomJointDirection=3,
    )
    _m_fusion33.DimensionOrientations = _NS(
        AlignedDimensionOrientation=0, HorizontalDimensionOrientation=1, VerticalDimensionOrientation=2,
    )
    _m_fusion33.JointGeometry = _NS(createByPoint=lambda sk_pt: _NS(origin=sk_pt.geometry, point=sk_pt))

    _m_adsk33 = types.ModuleType('adsk')
    _m_adsk33.core = _m_core33
    _m_adsk33.fusion = _m_fusion33
    sys.modules['adsk'] = _m_adsk33
    sys.modules['adsk.core'] = _m_core33
    sys.modules['adsk.fusion'] = _m_fusion33

    _saved_mat_apply33 = dsl_mod.materials.apply_finish
    dsl_mod.materials.apply_finish = lambda *a, **k: None
    try:
        _exec_res33 = dsl_mod.execute(_des33, _asm33, group_name='VibeShaper')
    finally:
        dsl_mod.materials.apply_finish = _saved_mat_apply33
finally:
    for _k, _v in _saved_adsk33.items():
        if _v is None:
            sys.modules.pop(_k, None)
        else:
            sys.modules[_k] = _v

# Verify grounded, linked sub-assembly reuse, hidden joint sketch, timeline groups, and all 7 joint types
_root_occs33 = {o.name: o for o in _root33.occurrences._items}
assert _root_occs33['base_1'].isGrounded is True
assert _root_occs33['arm_l'].isGrounded is False
assert _root_occs33['arm_l'].component is _root_occs33['arm_r'].component  # linked sub-assembly built once!
assert len(_root_occs33['arm_l'].component.occurrences._items) == 2       # link_1 + tip_1 inside arm_sub
assert len(_j33_recorded) == 8  # 1 nested (tip_spin) + 7 top-level joints
_j_by_name33 = {j.name: j for j in _j33_recorded}

# Nested 2-hop proxy inside arm_sub: tip_1/roller_1
assert _j_by_name33['tip_spin'].occurrenceOne.name == 'roller_1'
assert _j_by_name33['tip_spin'].occurrenceOne.assemblyContext.name == 'tip_1'
assert _j_by_name33['tip_spin'].jointMotion.kind == 'revolute'
assert abs(_j_by_name33['tip_spin'].jointMotion.rotationValue - math.radians(15.0)) < 1e-6
assert abs(_j_by_name33['tip_spin'].jointMotion.rotationLimits.maximumValue - math.radians(45.0)) < 1e-6
assert _j_by_name33['tip_spin'].jointMotion.rotationLimits.isRestValueEnabled is True

# Top-level 7 motion types
assert _j_by_name33['j_rigid'].geometry is None and _j_by_name33['j_rigid'].jointMotion.kind == 'rigid'
assert _j_by_name33['j_rev'].occurrenceOne.name == 'link_1'
assert _j_by_name33['j_rev'].occurrenceOne.assemblyContext.name == 'arm_l'  # proxy in arm_l context!
assert _j_by_name33['j_rev'].jointMotion.kind == 'revolute' and _j_by_name33['j_rev'].jointMotion.args == (1,)  # Y axis
assert abs(_j_by_name33['j_rev'].geometry.origin.z - 1.5) < 1e-6  # offset_z = 15 mm = 1.5 cm
assert _j_by_name33['j_slide'].jointMotion.kind == 'slider' and _j_by_name33['j_slide'].jointMotion.args == (0,)  # X axis
assert abs(_j_by_name33['j_slide'].jointMotion.slideLimits.maximumValue - 3.0) < 1e-6  # 30 mm = 3.0 cm
assert abs(_j_by_name33['j_slide'].jointMotion.slideValue - 1.0) < 1e-6                # 10 mm = 1.0 cm
assert _j_by_name33['j_cyl'].jointMotion.kind == 'cylindrical'
assert abs(_j_by_name33['j_cyl'].jointMotion.rotationValue - math.radians(20.0)) < 1e-6
assert abs(_j_by_name33['j_cyl'].jointMotion.slideValue - 0.5) < 1e-6
assert _j_by_name33['j_pin'].jointMotion.kind == 'pin_slot' and _j_by_name33['j_pin'].jointMotion.args == (2, 0)
assert _j_by_name33['j_planar'].jointMotion.kind == 'planar'
assert _j_by_name33['j_planar'].jointMotion.args[0] == 2 and _j_by_name33['j_planar'].jointMotion.args[2].name == 'Y Axis'
assert abs(_j_by_name33['j_planar'].jointMotion.secondarySlideValue - (-0.4)) < 1e-6
assert _j_by_name33['j_ball'].jointMotion.kind == 'ball'
assert _j_by_name33['j_ball'].jointMotion.args[0] == 3 and _j_by_name33['j_ball'].jointMotion.args[2].name == 'Y Axis'
assert _j_by_name33['j_ball'].jointMotion.args[1] == 3 and _j_by_name33['j_ball'].jointMotion.args[3].name == 'Z Axis'
assert abs(_j_by_name33['j_ball'].jointMotion.pitchValue - math.radians(5.0)) < 1e-6
assert abs(_j_by_name33['j_ball'].jointMotion.yawValue - math.radians(-5.0)) < 1e-6
assert abs(_j_by_name33['j_ball'].jointMotion.rollValue - math.radians(2.0)) < 1e-6

# Hidden helper sketch created once per level with non-rigid joints, rigid groups created, and Joints timeline group created
assert len(_rg33_recorded) == 2
assert _rg33_recorded[0].name == 'Rigid Lock' and _rg33_recorded[0].include_children is False
assert [o.name for o in _rg33_recorded[0].occurrences._items] == ['base_1', 'arm_r', 'link_1']
assert _rg33_recorded[0].occurrences._items[2].assemblyContext.name == 'arm_l'
assert _rg33_recorded[1].name == 'j_rg_sub' and _rg33_recorded[1].include_children is True
assert [o.name for o in _rg33_recorded[1].occurrences._items] == ['arm_r']
_root_joint_sk33 = [sk for sk in _root33.sketches._items if sk.name == '_vibe_joints']
assert len(_root_joint_sk33) == 1 and _root_joint_sk33[0].isLightBulbOn is False and _root_joint_sk33[0].isVisible is False
assert any(g.name == 'VibeShaper / Joints' for g in _j33_groups), [g.name for g in _j33_groups]

# 33e. Deterministic sync_version & import_design for nested sub-assemblies, grounded, and asBuiltJoints
_s33_lim_rot = _NS(isMinimumValueEnabled=True, minimumValue=math.radians(-60.0),
                   isMaximumValueEnabled=True, maximumValue=math.radians(60.0),
                   isRestValueEnabled=False, restValue=0.0)
_s33_motion_rev = _NS(
    objectType='adsk::fusion::RevoluteJointMotion',
    rotationAxis=1, rotationLimits=_s33_lim_rot, rotationValue=math.radians(25.0),
)
_s33_motion_rigid = _NS(objectType='adsk::fusion::RigidJointMotion')

_s33_base_comp = _NS(name='Base', entityToken='c_base', occurrences=_Coll([]), sketches=_Coll([]), asBuiltJoints=_Coll([]), bRepBodies=_Coll([]))
_s33_link_comp = _NS(name='Link', entityToken='c_link', occurrences=_Coll([]), sketches=_Coll([]), asBuiltJoints=_Coll([]), bRepBodies=_Coll([]))
_s33_link_occ = _NS(name='link_1', entityToken='o_link', component=_s33_link_comp, isGrounded=False,
                    transform2=_NS(translation=_P(1.5, 0, 0)), objectType='adsk::fusion::Occurrence')
_s33_sub_comp = _NS(name='Arm Sub', entityToken='c_sub', occurrences=_Coll([_s33_link_occ]), sketches=_Coll([]), asBuiltJoints=_Coll([]), bRepBodies=_Coll([]))

_s33_base_occ = _NS(name='base_1', entityToken='o_base', component=_s33_base_comp, isGrounded=True,
                    transform2=_NS(translation=_P(0, 0, 0)), objectType='adsk::fusion::Occurrence')
_s33_sub_occ = _NS(name='arm_1', entityToken='o_sub', component=_s33_sub_comp, isGrounded=False,
                   transform2=_NS(translation=_P(0, 0, 2.0)), objectType='adsk::fusion::Occurrence')
_s33_link_proxy = _NS(name='link_1', entityToken='o_link_proxy', component=_s33_link_comp,
                      assemblyContext=_s33_sub_occ, nativeObject=_s33_link_occ, objectType='adsk::fusion::Occurrence')
_s33_joint_rev = _NS(
    name='arm_hinge', isSuppressed=False,
    occurrenceOne=_s33_link_proxy, occurrenceTwo=_s33_base_occ,
    geometry=_NS(origin=_P(0, 0, 2.0)), jointMotion=_s33_motion_rev,
)
_s33_joint_sk_helper = _NS(name='_vibe_joints', entityToken='sk_vibe_j', objectType='adsk::fusion::Sketch', parentComponent=_s33_base_comp)
_s33_rg = _NS(
    name='Frame Lock', isSuppressed=False,
    occurrences=_Coll([_s33_base_occ, _s33_sub_occ]),
)
_s33_root_comp = _NS(
    name='root', entityToken='c_root',
    occurrences=_Coll([_s33_base_occ, _s33_sub_occ]),
    sketches=_Coll([_s33_joint_sk_helper]),
    asBuiltJoints=_Coll([_s33_joint_rev]),
    rigidGroups=_Coll([_s33_rg]),
    bRepBodies=_Coll([]),
)
_s33_tl_helper = _NS(isGroup=False, isSuppressed=False, isRolledBack=False, parentGroup=None, entity=_s33_joint_sk_helper, index=0)
_s33_des = _NS(
    rootComponent=_s33_root_comp,
    userParameters=_Coll([]),
    timeline=_NS(count=1, item=lambda i: _s33_tl_helper, timelineGroups=_Coll([])),
    findEntityByToken=lambda tok: {'o_base': _s33_base_occ, 'o_sub': _s33_sub_occ}.get(tok) and [{'o_base': _s33_base_occ, 'o_sub': _s33_sub_occ}[tok]] or [],
)

_s33_ver = {
    'group_name': '',
    'occurrences': ['o_base', 'o_sub'],
    'dsl': {
        'name': 'sync_assy',
        'parameters': {'w': '20 mm', 'h': '10 mm'},
        'timeline': [],
        'components': [
            {'id': 'base', 'name': 'Base', 'timeline': list(_box_tl33)},
            {'id': 'arm_sub', 'name': 'Arm Sub', 'components': [
                {'id': 'link', 'name': 'Link', 'timeline': list(_box_tl33)},
            ], 'instances': [{'id': 'link_1', 'component': 'link', 'position': [0, 0, 0]}]},
        ],
        'instances': [
            {'id': 'base_1', 'component': 'base', 'position': [0, 0, 0]},  # grounded toggled in Fusion!
            {'id': 'arm_1', 'component': 'arm_sub', 'position': [0, 0, '20 mm']},
        ],
        'joints': [
            {'id': 'arm_hinge', 'type': 'revolute', 'part1': 'arm_1/link_1', 'part2': 'base_1',
             'origin': [0, 0, '20 mm'], 'axis': 'y', 'limits': {'min': '-30 deg', 'max': '30 deg'}, 'value': '0 deg'},
        ],
    },
}
_s33_res = dsl_mod.sync_version(_s33_des, _s33_ver)
assert _s33_res['changed'] is True
assert _s33_ver['dsl']['instances'][0].get('grounded') is True                # grounded synced!
assert _s33_ver['dsl']['components'][1]['instances'][0]['position'] == ['15 mm', 0, 0]  # nested move synced!
assert _s33_ver['dsl']['joints'][0]['limits'] == {'min': '-60 deg', 'max': '60 deg'}    # joint limits synced!
assert _s33_ver['dsl']['joints'][0]['value'] == '25 deg'                                # joint value synced!
assert len(_s33_ver['dsl']['components'][0]['timeline']) == 2                           # _vibe_joints helper ignored!

# import_design with nested sub-assembly, grounded instance, and proxy asBuiltJoint
_imp33_sk_base = _NS(
    name='b_sk', entityToken='imp_sk_b', objectType='adsk::fusion::Sketch', parentComponent=_s33_base_comp,
    is3D=False, referencePlane=_NS(name='XY'),
    sketchCurves=_NS(sketchCircles=_Coll([_NS(centerSketchPoint=_NS(geometry=_P(0, 0, 0)), radius=1.0)])),
    sketchDimensions=_Coll([]),
)
_imp33_ext_base = _NS(
    name='b_ext', entityToken='imp_ext_b', objectType='adsk::fusion::ExtrudeFeature', parentComponent=_s33_base_comp,
    operation=3, extentOne=_NS(distance=_NS(expression='10 mm', value=1.0)),
    profileOrFace=_NS(parentSketch=_imp33_sk_base),
)
_imp33_sk_link = _NS(
    name='l_sk', entityToken='imp_sk_l', objectType='adsk::fusion::Sketch', parentComponent=_s33_link_comp,
    is3D=False, referencePlane=_NS(name='XY'),
    sketchCurves=_NS(sketchCircles=_Coll([_NS(centerSketchPoint=_NS(geometry=_P(0, 0, 0)), radius=0.5)])),
    sketchDimensions=_Coll([]),
)
_imp33_ext_link = _NS(
    name='l_ext', entityToken='imp_ext_l', objectType='adsk::fusion::ExtrudeFeature', parentComponent=_s33_link_comp,
    operation=3, extentOne=_NS(distance=_NS(expression='25 mm', value=2.5)),
    profileOrFace=_NS(parentSketch=_imp33_sk_link),
)
_imp33_tl_items = [
    _NS(isGroup=False, isSuppressed=False, isRolledBack=False, parentGroup=None, entity=e, index=i)
    for i, e in enumerate([_imp33_sk_base, _imp33_ext_base, _imp33_sk_link, _imp33_ext_link, _s33_joint_sk_helper])
]
_imp33_des = _NS(
    parentDocument=_NS(name='Imported Mech'),
    rootComponent=_s33_root_comp,
    userParameters=_Coll([]),
    timeline=_Coll(_imp33_tl_items),
)
_imp33_res = dsl_mod.import_design(_imp33_des)
_imp33_d = _imp33_res['dsl']
validate(_imp33_d)
assert len(_imp33_d['components']) == 2
assert _imp33_d['components'][1]['components'][0]['id'] == 'link'
assert _imp33_d['instances'][0].get('grounded') is True
assert len(_imp33_d['joints']) == 2
assert _imp33_d['joints'][0]['type'] == 'revolute'
assert _imp33_d['joints'][0]['part1'] == 'arm_1/link_1' and _imp33_d['joints'][0]['part2'] == 'base_1'
assert _imp33_d['joints'][0]['axis'] == 'y'
assert _imp33_d['joints'][0]['limits'] == {'min': '-60 deg', 'max': '60 deg'}
assert _imp33_d['joints'][0]['value'] == '25 deg'
assert _imp33_d['joints'][1] == {
    'type': 'rigid_group', 'parts': ['base_1', 'arm_1'], 'id': 'frame_lock', 'name': 'Frame Lock',
}, _imp33_d['joints'][1]

# 33f. Open/Closed plugin-neutrality guard: core files know no concrete feature ops or joint types
import joints as _joints_mod

assert len(_joints_mod.get_all_joints()) == 8
assert all(j.type in dsl_mod.JSON_SCHEMA['properties']['joints']['items']['properties']['type']['enum']
           for j in _joints_mod.get_all_joints())
assert all(f'"{j.type}"' in dsl_mod.joints_prompt() for j in _joints_mod.get_all_joints())

_oc_files = {name: (here / name).read_text(encoding='utf-8')
             for name in ('dsl.py', 'sync.py', 'VibeShaper.py', 'bom.py')}
for _cf, _csrc in _oc_files.items():
    for _jp in _joints_mod.get_all_joints():
        assert not _re.search(rf"""['"]{_re.escape(_jp.type)}['"]""", _csrc), (
            f'{_cf} hardcodes joint plugin type {_jp.type!r}'
        )
    for _fp in _spec_feats.get_all_features():
        if _fp.op in ('sketch', 'appearance'):
            # 'sketch' appears in generic sketch-plane helpers; 'appearance' is Fusion's BRepBody.appearance property
            continue
        assert not _re.search(rf"""['"]{_re.escape(_fp.op)}['"]""", _csrc), (
            f'{_cf} hardcodes feature plugin op {_fp.op!r}'
        )

# Custom joint plugin dynamically extends schema, validation, and prompt without editing core
class _DummyJoint33(_joints_mod.BaseJoint):
    type = 'zz_custom_joint'
    name = 'Custom Joint'
    order = 999
    expr_keys = ('origin', 'custom_span')
    prompt = '"zz_custom_joint": test plugin.'
    schema = {'custom_span': _joints_mod.JS_LEN}

    def execute(self, spec, ctx):
        pass


_joints_mod.register_joint(_DummyJoint33())
try:
    assert 'zz_custom_joint' in dsl_mod.JSON_SCHEMA['properties']['joints']['items']['properties']['type']['enum']
    assert 'custom_span' in dsl_mod.JSON_SCHEMA['properties']['joints']['items']['properties']
    assert '"zz_custom_joint"' in dsl_mod.joints_prompt()
    validate({
        'parameters': {'w': '10 mm', 'h': '5 mm', 'sp': '12 mm'},
        'timeline': [],
        'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
        'joints': [{'type': 'zz_custom_joint', 'part1': 'a', 'part2': 'b', 'custom_span': 'sp'}],
    })
    assert 'sp' in dsl_mod.placement_parameters({
        'parameters': {'w': '10 mm', 'h': '5 mm', 'sp': '12 mm'},
        'timeline': [],
        'components': [{'id': 'a', 'timeline': _box_tl33}, {'id': 'b', 'timeline': _box_tl33}],
        'joints': [{'type': 'zz_custom_joint', 'part1': 'a', 'part2': 'b', 'custom_span': 'sp'}],
    })
finally:
    _joints_mod.unregister_joint('zz_custom_joint')
assert 'zz_custom_joint' not in dsl_mod.JSON_SCHEMA['properties']['joints']['items']['properties']['type']['enum']

# ---------------------------------------------------------------------------
# 34. Modular file "include" sub-components (nested, parameter overrides, BOM, MCP path/base_dir)
# ---------------------------------------------------------------------------
with tempfile.TemporaryDirectory(prefix='vibeshaper-inc-') as _inc_tmp:
    _inc_root = pathlib.Path(_inc_tmp)
    (_inc_root / 'parts').mkdir()
    (_inc_root / 'sub').mkdir()

    # Leaf part: bearing.json (uses generic param names 'od', 'id_dia', 'w')
    _brg_path = _inc_root / 'parts' / 'bearing.json'
    _brg_path.write_text(json.dumps({
        'name': '608 Bearing',
        'parameters': {'od': '22 mm', 'id_dia': '8 mm', 'w': '7 mm'},
        'bom': [{'category': 'Bearings', 'item': '608-2RS', 'whole': True}],
        'timeline': [
            {'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [
                {'type': 'circle', 'center': [0, 0], 'diameter': 'od'}]},
            {'op': 'extrude', 'sketch': 's', 'distance': 'w', 'mode': 'new_body'},
        ],
    }), encoding='utf-8')

    # Nested sub-assembly: sub/wheel.json includes ../parts/bearing.json twice via instances + revolute joint
    _whl_path = _inc_root / 'sub' / 'wheel.json'
    _whl_path.write_text(json.dumps({
        'name': 'Wheel Assembly',
        'parameters': {'tire_od': '60 mm', 'bore_dia': '8 mm', 'bore_r': 'bore_dia / 2', 'hub_w': '20 mm'},
        'timeline': [],
        'components': [
            {
                'id': 'hub', 'name': 'Wheel Hub', 'material': 'PETG',
                'timeline': [
                    {'op': 'sketch', 'id': 'h_sk', 'plane': 'xy', 'entities': [
                        {'type': 'circle', 'center': [0, 0], 'diameter': 'tire_od'}]},
                    {'op': 'extrude', 'sketch': 'h_sk', 'distance': 'hub_w', 'mode': 'new_body'},
                ],
            },
            {
                'id': 'brg', 'include': '../parts/bearing.json',
                'parameters': {'id_dia': 'bore_dia'},
            },
        ],
        'instances': [
            {'id': 'hub_1', 'component': 'hub'},
            {'id': 'brg_in', 'component': 'brg', 'position': [0, 0, 0]},
            {'id': 'brg_out', 'component': 'brg', 'position': [0, 0, 'hub_w - brg_w']},
        ],
        'joints': [
            {'id': 'spin_in', 'type': 'revolute', 'part1': 'brg_in', 'part2': 'hub_1', 'axis': 'z'},
        ],
    }), encoding='utf-8')

    # Root assembly: main.json includes sub/wheel.json TWICE under different ids with different overrides!
    _main_path = _inc_root / 'main.json'
    _main_raw = {
        'name': 'rover',
        'parameters': {'axle_dia': '10 mm', 'track_w': '200 mm'},
        'timeline': [],
        'components': [
            {
                'id': 'chassis', 'name': 'Chassis', 'material': 'Aluminum',
                'timeline': [
                    {'op': 'sketch', 'id': 'c_sk', 'plane': 'xy', 'entities': [
                        {'type': 'center_rectangle', 'center': [0, 0], 'width': 'track_w', 'height': '100 mm'}]},
                    {'op': 'extrude', 'sketch': 'c_sk', 'distance': '10 mm', 'mode': 'new_body'},
                ],
            },
            {
                'id': 'front_wheel', 'include': './sub/wheel.json',
                'parameters': {'tire_od': '70 mm', 'bore_dia': 'axle_dia'},
                'color': 'matte black',
                'bom': [{'category': 'Hardware', 'item': 'M10 Axle Nut', 'qty': 1}],
            },
            {
                'id': 'rear_wheel', 'include': './sub/wheel.json',
                'parameters': {'tire_od': '95 mm', 'bore_dia': 'axle_dia'},
                'name': 'Rear Drive Wheel',
            },
        ],
        'instances': [
            {'id': 'chassis_1', 'component': 'chassis', 'grounded': True},
            {'id': 'fw_l', 'component': 'front_wheel', 'position': ['track_w / 2', 40, 0]},
            {'id': 'fw_r', 'component': 'front_wheel', 'position': ['-track_w / 2', 40, 0]},
            {'id': 'rw_l', 'component': 'rear_wheel', 'position': ['track_w / 2', -40, 0]},
            {'id': 'rw_r', 'component': 'rear_wheel', 'position': ['-track_w / 2', -40, 0]},
        ],
        'joints': [
            {'id': 'j_fw_l', 'type': 'revolute', 'part1': 'fw_l/hub_1', 'part2': 'chassis_1',
             'origin': ['track_w / 2', 40, 0], 'axis': 'x'},
        ],
    }
    _main_path.write_text(json.dumps(_main_raw), encoding='utf-8')

    # 34a/b. dsl.load resolves nested includes, namespaces params without collisions, applies parent overrides
    _resolved34 = dsl_mod.load(_main_path)
    validate(_resolved34)
    _p34 = _resolved34['parameters']
    assert _p34['axle_dia'] == '10 mm'
    assert _p34['front_wheel_tire_od'] == '70 mm' and _p34['rear_wheel_tire_od'] == '95 mm'
    assert _p34['front_wheel_bore_dia'] == 'axle_dia' and _p34['rear_wheel_bore_dia'] == 'axle_dia'
    assert _p34['front_wheel_bore_r'] == 'front_wheel_bore_dia / 2'
    assert _p34['front_wheel_brg_id_dia'] == 'front_wheel_bore_dia'
    # Topological ordering: axle_dia precedes front_wheel_bore_dia which precedes front_wheel_bore_r
    _pkeys34 = list(_p34.keys())
    assert _pkeys34.index('axle_dia') < _pkeys34.index('front_wheel_bore_dia') < _pkeys34.index('front_wheel_bore_r')
    # Evaluator computes exact overridden values
    _ev34 = bom_mod.Evaluator(_p34)
    assert abs(_ev34('front_wheel_bore_r') - 5.0) < 1e-6
    assert abs(_ev34('front_wheel_brg_id_dia') - 10.0) < 1e-6
    # Metadata overrides preserved
    assert _resolved34['components'][1]['color'] == 'matte black'
    assert _resolved34['components'][2]['name'] == 'Rear Drive Wheel'
    # Step ids inside included timelines were NOT corrupted by parameter remapping
    assert _resolved34['components'][1]['components'][0]['timeline'][0]['id'] == 'h_sk'

    # 34c. Recursive BOM multiplication across nested includes + bom.main CLI
    _bom34 = {r['Item']: (r['Category'], r['Qty']) for r in bom_mod.collect(_main_raw, base_dir=_inc_root)}
    assert _bom34 == {
        '608-2RS': ('Bearings', 8.0),         # (2 front + 2 rear) x 2 bearings each
        'M10 Axle Nut': ('Hardware', 2.0),    # 2 front wheels x 1 nut
        'Chassis': ('Made', 1.0),
        'Wheel Hub': ('Made', 4.0),           # 2 front + 2 rear hubs
    }, _bom34
    _csv34 = _inc_root / 'bom.csv'
    assert bom_mod.main(['bom.py', str(_main_path), str(_csv34)]) == 0
    assert '608-2RS' in _csv34.read_text(encoding='utf-8')

    # 34d. Include error cases
    _cyc_a = _inc_root / 'cyc_a.json'
    _cyc_b = _inc_root / 'cyc_b.json'
    _cyc_a.write_text(json.dumps({'parameters': {}, 'timeline': [], 'components': [{'id': 'b', 'include': 'cyc_b.json'}]}), encoding='utf-8')
    _cyc_b.write_text(json.dumps({'parameters': {}, 'timeline': [], 'components': [{'id': 'a', 'include': 'cyc_a.json'}]}), encoding='utf-8')
    for _bad_fn34, _bmsg34 in [
        (lambda: dsl_mod.load(_cyc_a), 'circular include'),
        (lambda: dsl_mod.validate(_main_raw), 'requires base_dir'),
        (lambda: dsl_mod.validate({'parameters': {}, 'timeline': [], 'components': [{'id': 'x', 'include': 'nope.json'}]}, base_dir=_inc_root), 'not found'),
        (lambda: dsl_mod.validate({'parameters': {}, 'timeline': [], 'components': [{'id': 'x', 'include': './parts/bearing.json', 'parameters': {'bogus': '1 mm'}}]}, base_dir=_inc_root), 'unknown parameter'),
        (lambda: dsl_mod.validate({'parameters': {}, 'timeline': [], 'components': [{'id': 'x', 'include': './parts/bearing.json', 'timeline': _box_tl33}]}, base_dir=_inc_root), 'cannot combine "include"'),
    ]:
        try:
            _bad_fn34()
        except ValueError as _e:
            assert _bmsg34 in str(_e), (_bmsg34, str(_e))
        else:
            raise AssertionError(f'expected include error: {_bmsg34}')

    # 34e. MCP validate_dsl(path=...) / validate_dsl(dsl=..., base_dir=...) / build_dsl(path=...)
    _v_path34 = _svc_host.validate_dsl(path=str(_main_path))
    assert _v_path34['valid'] is True and _v_path34['steps'] == dsl_mod.count_steps(_resolved34), _v_path34
    _v_dir34 = _svc_host.validate_dsl(_main_raw, base_dir=str(_inc_root))
    assert _v_dir34['valid'] is True and _v_dir34['parameters'] == len(_p34), _v_dir34

    # Offline MCP stdio fallback host also supports path + base_dir
    _off_host34 = mcp_mod._make_offline_host('http://127.0.0.1:0/mcp')
    _ov34 = _off_host34.validate_dsl(path=str(_main_path))
    assert _ov34['valid'] is True and _ov34['bom_rows'] == 4, _ov34

    # Live service host build_dsl(path=...) and Insert VibeShaper Design (_insert_dsl_file) resolve relative includes
    _b34_res = _call_on_bg(lambda: _svc_host.build_dsl(path=str(_brg_path), new_chat=True))
    assert _b34_res.get('ok') is True, _b34_res
    _ins34_before = len(e2e._store().chats)
    e2e._insert_dsl_file(str(_main_path))
    assert len(e2e._store().chats) == _ins34_before + 1
    _ins34_chat = e2e._store().active()
    assert _ins34_chat.turns and json.loads(_ins34_chat.turns[0]['text'])['parameters']['front_wheel_tire_od'] == '70 mm'

    # Disambiguating parameters when design name has spaces/hyphens/leading digits produces valid Fusion param names
    _sp_dis34 = dsl_mod.disambiguate_parameters(
        {'name': '123 Kinematic Test-Rig', 'parameters': {'base_w': '10 mm'}, 'timeline': _box_tl33},
        {'base_w'},
    )
    assert all(dsl_mod.NAME_RE.match(k) for k in _sp_dis34['parameters']), _sp_dis34['parameters']

    # Regression: sync_version on nested sub-assembly with shared group pool does NOT leak sibling features
    # and preserves symbolic parameter names on unchanged joint limits!
    _reg_c1 = _NS(name='Link', entityToken='rc_1', occurrences=_Coll([]), sketches=_Coll([]), asBuiltJoints=_Coll([]), bRepBodies=_Coll([]))
    _reg_c2 = _NS(name='Wheel', entityToken='rc_2', occurrences=_Coll([]), sketches=_Coll([]), asBuiltJoints=_Coll([]), bRepBodies=_Coll([]))
    _reg_o1 = _NS(name='link_1', entityToken='ro_1', component=_reg_c1, isGrounded=False, transform2=_NS(translation=_P(0, 0, 0)), objectType='adsk::fusion::Occurrence')
    _reg_o2 = _NS(name='wheel_1', entityToken='ro_2', component=_reg_c2, isGrounded=False, transform2=_NS(translation=_P(0, 0, 0)), objectType='adsk::fusion::Occurrence')
    _reg_sub = _NS(name='Arm Sub', entityToken='rc_sub', occurrences=_Coll([_reg_o1, _reg_o2]), sketches=_Coll([]), asBuiltJoints=_Coll([]), bRepBodies=_Coll([]))
    _reg_sub_o = _NS(name='arm_1', entityToken='ro_sub', component=_reg_sub, isGrounded=False, transform2=_NS(translation=_P(0, 0, 0)), objectType='adsk::fusion::Occurrence')
    _reg_base = _NS(name='Base', entityToken='rc_base', occurrences=_Coll([]), sketches=_Coll([]), asBuiltJoints=_Coll([]), bRepBodies=_Coll([]))
    _reg_base_o = _NS(name='base_1', entityToken='ro_base', component=_reg_base, isGrounded=True, transform2=_NS(translation=_P(0, 0, 0)), objectType='adsk::fusion::Occurrence')
    _reg_sk2 = _NS(name='w_sk', entityToken='rsk_2', objectType='adsk::fusion::Sketch', parentComponent=_reg_c2,
                   is3D=False, referencePlane=_NS(name='XY'),
                   sketchCurves=_NS(sketchCircles=_Coll([_NS(centerSketchPoint=_NS(geometry=_P(0, 0, 0)), radius=1.0)])),
                   sketchDimensions=_Coll([]))
    _reg_ext2 = _NS(name='w_ext', entityToken='rext_2', objectType='adsk::fusion::ExtrudeFeature', parentComponent=_reg_c2,
                    operation=3, extentOne=_NS(distance=_NS(expression='10 mm', value=1.0)),
                    profileOrFace=_NS(parentSketch=_reg_sk2))
    _reg_lim = _NS(isMinimumValueEnabled=True, minimumValue=0.0, isMaximumValueEnabled=True, maximumValue=6.0, isRestValueEnabled=False, restValue=0.0)
    _reg_slide = _NS(name='s1', isSuppressed=False, occurrenceOne=_reg_sub_o, occurrenceTwo=_reg_base_o,
                     jointMotion=_NS(objectType='adsk::fusion::SliderJointMotion', slideDirection=0, slideLimits=_reg_lim, slideValue=0.0))
    _reg_root = _NS(name='root', entityToken='rc_root', occurrences=_Coll([_reg_base_o, _reg_sub_o]),
                    sketches=_Coll([]), asBuiltJoints=_Coll([_reg_slide]), bRepBodies=_Coll([]))
    _reg_grp_items = [
        _NS(isGroup=False, isSuppressed=False, isRolledBack=False, parentGroup=_NS(name='VS / Arm Sub'), entity=_reg_sk2, index=0),
        _NS(isGroup=False, isSuppressed=False, isRolledBack=False, parentGroup=_NS(name='VS / Arm Sub'), entity=_reg_ext2, index=1),
    ]
    _reg_grp = _NS(name='VS / Arm Sub', count=2, item=lambda i: _reg_grp_items[i], index=1)
    _reg_des = _NS(rootComponent=_reg_root, userParameters=_Coll([]),
                   timeline=_NS(count=2, item=lambda i: _reg_grp_items[i], timelineGroups=_Coll([_reg_grp])),
                   findEntityByToken=lambda tok: {'ro_base': [_reg_base_o], 'ro_sub': [_reg_sub_o]}.get(tok, []))
    _reg_ver = {
        'group_name': 'VS', 'occurrences': ['ro_base', 'ro_sub'],
        'dsl': {
            'name': 'reg_sync', 'parameters': {'w': '20 mm', 'h': '10 mm', 'stroke': '60 mm'}, 'timeline': [],
            'components': [
                {'id': 'base', 'name': 'Base', 'timeline': list(_box_tl33)},
                {'id': 'arm_sub', 'name': 'Arm Sub', 'components': [
                    {'id': 'link', 'name': 'Link', 'timeline': list(_box_tl33)},
                    {'id': 'wheel', 'name': 'Wheel', 'timeline': [
                        {'op': 'sketch', 'id': 'w_sk', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'w'}]},
                        {'op': 'extrude', 'sketch': 'w_sk', 'distance': 'h', 'mode': 'new_body'},
                    ]},
                ], 'instances': [{'id': 'link_1', 'component': 'link'}, {'id': 'wheel_1', 'component': 'wheel'}]},
            ],
            'instances': [{'id': 'base_1', 'component': 'base', 'grounded': True}, {'id': 'arm_1', 'component': 'arm_sub'}],
            'joints': [{'id': 's1', 'type': 'slider', 'part1': 'arm_1', 'part2': 'base_1', 'axis': 'x',
                        'limits': {'min': '0 mm', 'max': 'stroke'}}],
        },
    }
    _reg_sres = dsl_mod.sync_version(_reg_des, _reg_ver)
    assert _reg_sres['added_steps'] == 0, _reg_sres                                 # Wheel's steps did NOT leak into Link!
    assert _reg_ver['dsl']['joints'][0]['limits']['max'] == 'stroke', _reg_ver      # Symbolic parameter name preserved!

    # 34g. Repeated "include" of the same file containing shape steps must not collide on shape parameter IDs
    with tempfile.TemporaryDirectory() as _inc_td:
        _sub_rail = {
            'name': 'Guide Sub',
            'parameters': {'rail_len': '150 mm'},
            'timeline': [],
            'components': [
                {'id': 'rail', 'name': 'Linear Rail', 'timeline': [
                    {'op': 'linear_rail', 'id': 'rail_geo', 'series': 'MGN7', 'length': 'rail_len'},
                ]},
            ],
            'instances': [{'id': 'rail_1', 'component': 'rail'}],
        }
        pathlib.Path(_inc_td, 'guide.json').write_text(json.dumps(_sub_rail), encoding='utf-8')
        _top_inc_shapes = {
            'name': 'Dual Guides',
            'parameters': {'len_a': '200 mm', 'len_b': '100 mm'},
            'timeline': [],
            'components': [
                {'id': 'guide_a', 'include': './guide.json', 'parameters': {'rail_len': 'len_a'}},
                {'id': 'guide_b', 'include': './guide.json', 'parameters': {'rail_len': 'len_b'}},
            ],
            'instances': [
                {'id': 'ga', 'component': 'guide_a'},
                {'id': 'gb', 'component': 'guide_b', 'position': ['50 mm', 0, 0]},
            ],
        }
        _res_sh = dsl_mod.resolve_includes(_top_inc_shapes, base_dir=_inc_td)
        assert _res_sh['components'][0]['components'][0]['timeline'][0]['id'] == 'guide_a_rail_geo'
        assert _res_sh['components'][1]['components'][0]['timeline'][0]['id'] == 'guide_b_rail_geo'
        _exp_sh = dsl_mod.expand_shapes(_res_sh)
        dsl_mod.validate(_exp_sh)
        _bom_sh = bom_mod.collect(_top_inc_shapes, base_dir=_inc_td)
        assert any('MGN7' in r['Item'] for r in _bom_sh), _bom_sh

# ---------------------------------------------------------------------------
# 35. 4-Tier Incremental Delta Builder (Open/Closed feature update_step + per-component + suffix + fallback)
# ---------------------------------------------------------------------------
import copy
_d35_log = {'creates': [], 'deletes': [], 'finishes': [], 'param_edits': []}
_d35_tok_seq = [0]
_d35_ent_reg = {}


def _d35_tok(kind):
    _d35_tok_seq[0] += 1
    return f'd35_{kind}_{_d35_tok_seq[0]}'


class _D35Param:
    def __init__(self, name, expr, unit='mm'):
        self.name = name
        self._expr = expr
        self.unit = unit
        self.deleted = False

    @property
    def expression(self):
        return self._expr

    @expression.setter
    def expression(self, v):
        self._expr = v
        _d35_log['param_edits'].append((self.name, v))

    def deleteMe(self):
        self.deleted = True
        return True


class _D35Ent:
    def __init__(self, kind, owner, **kw):
        self.kind = kind
        self.owner = owner
        self.entityToken = _d35_tok(kind)
        self.isValid = True
        self.name = kw.pop('name', kind)
        for k, v in kw.items():
            setattr(self, k, v)
        _d35_ent_reg[self.entityToken] = self
        _d35_log['creates'].append((owner, kind, self.entityToken))

    def deleteMe(self):
        self.isValid = False
        _d35_ent_reg.pop(self.entityToken, None)
        _d35_log['deletes'].append((self.owner, self.kind, self.entityToken))
        return True


class _D35TLGroup:
    def __init__(self, tl, items, name=''):
        self._tl = tl
        self._items = list(items)
        self.name = name
        self.isCollapsed = False
        self.isValid = True

    @property
    def count(self):
        return len(self._items)

    def item(self, i):
        return self._items[i]

    def deleteMe(self, delete_contents=False):
        if delete_contents:
            for it in reversed(self._items):
                if getattr(it, 'entity', None) is not None and it.entity.isValid:
                    it.entity.deleteMe()
        self.isCollapsed = False
        self.isValid = False
        if self in self._tl._groups:
            self._tl._groups.remove(self)
        self._tl._reindex()
        return True


class _D35TLGroups:
    def __init__(self, tl):
        self._tl = tl

    @property
    def count(self):
        return len(self._tl._groups)

    def item(self, i):
        return self._tl._groups[i]

    def add(self, a, b):
        if a < 0 or b < a or b >= len(self._tl._items):
            raise RuntimeError('invalid group range')
        items = self._tl._items[a:b + 1]
        for g0 in self._tl._groups:
            if any(it in g0._items for it in items):
                raise RuntimeError('cannot nest timeline groups')
        g = _D35TLGroup(self._tl, items)
        self._tl._groups.append(g)
        self._tl._reindex()
        return g


class _D35Timeline:
    def __init__(self):
        self._items = []
        self._groups = []
        self._marker = 0
        self.timelineGroups = _D35TLGroups(self)

    def _reindex(self):
        collapsed_items = {id(it) for g in self._groups if getattr(g, 'isCollapsed', False) for it in g._items}
        for idx, it in enumerate(self._items):
            it.index = -1 if id(it) in collapsed_items else idx

    @property
    def count(self):
        return len(self._items)

    @property
    def markerPosition(self):
        return self._marker

    @markerPosition.setter
    def markerPosition(self, pos):
        self._marker = max(0, min(int(pos), len(self._items)))

    def item(self, i):
        return self._items[i]

    def append(self, ent):
        pos = min(self._marker, len(self._items))
        self._items.insert(pos, _NS(entity=ent, index=pos, isGroup=False))
        self._marker = pos + 1
        self._reindex()

    def moveToEnd(self):
        self._marker = len(self._items)


class _D35Occ(_D35Ent):
    def __init__(self, owner, comp, matrix):
        super().__init__('Occurrence', owner, component=comp, transform2=matrix, isGrounded=False, name=comp.name)
        self.assemblyContext = None
        self.nativeObject = None

    def createForAssemblyContext(self, ctx_occ):
        p = _NS(component=self.component, transform2=self.transform2, name=self.name,
                entityToken=self.entityToken, assemblyContext=ctx_occ, nativeObject=self)
        return p


class _D35Comp(_D35Ent):
    def __init__(self, name, tl):
        super().__init__('Component', name, name=name)
        self._tl = tl
        self._sks = []
        self._occs = []
        self._abjs = []
        self._rgs = []
        self._bodies = []
        self.bRepBodies = _NS(count=0, item=lambda i: self._bodies[i])
        self.xYConstructionPlane = _NS(name='XY')
        self.xZConstructionPlane = _NS(name='XZ')
        self.yZConstructionPlane = _NS(name='YZ')
        self.xConstructionAxis = _NS(name='X Axis')
        self.yConstructionAxis = _NS(name='Y Axis')
        self.zConstructionAxis = _NS(name='Z Axis')
        self.sketches = _NS(count=0, add=self._add_sketch, item=lambda i: self._sks[i])
        self.occurrences = _NS(
            count=0, item=lambda i: self._occs[i],
            addNewComponent=self._add_new_occ, addExistingComponent=self._add_existing_occ,
        )
        self.asBuiltJoints = _NS(
            count=0, item=lambda i: self._abjs[i],
            createInput=lambda o1, o2, g: _FakeABJInput33(o1, o2, g),
            add=self._add_abj,
        )
        self.rigidGroups = _NS(count=0, item=lambda i: self._rgs[i], add=self._add_rg)
        self.features = _NS(
            extrudeFeatures=_NS(
                createInput=lambda p, op: _NS(dist='10 mm', setDistanceExtent=lambda sym, d: setattr(p, '_d', d) or None),
                add=self._add_extrude,
            ),
            filletFeatures=_NS(
                createInput=lambda: _NS(_rad='2 mm', addConstantRadiusEdgeSet=lambda c, r, t: None),
                add=self._add_fillet,
            ),
            chamferFeatures=_NS(
                createInput2=lambda: _NS(chamferEdgeSets=_NS(
                    addEqualDistanceChamferEdgeSet=lambda c, d, t: None,
                    addTwoDistancesChamferEdgeSet=lambda c, d1, d2, f, t: None,
                    addDistanceAndAngleChamferEdgeSet=lambda c, d, a, f, t: None,
                )),
                add=self._add_chamfer,
            ),
        )

    def _refresh_counts(self):
        self.bRepBodies.count = len(self._bodies)
        self.sketches.count = len(self._sks)
        self.occurrences.count = len(self._occs)
        self.asBuiltJoints.count = len(self._abjs)
        self.rigidGroups.count = len(self._rgs)

    def _add_sketch(self, plane):
        sk = _D35Ent(
            'Sketch', self.name,
            sketchPoints=_FakeSkPts33(),
            originPoint=_NS(geometry=_P(0, 0, 0)),
            isLightBulbOn=True, isVisible=True,
            modelToSketchSpace=lambda p: p,
            sketchCurves=_NS(
                sketchLines=_NS(
                    addCenterPointRectangle=lambda c, p: _Coll([
                        _NS(isConstruction=False, startSketchPoint=_NS(geometry=_P(0, 0, 0)), endSketchPoint=_NS(geometry=_P(1, 0, 0))),
                        _NS(isConstruction=False, startSketchPoint=_NS(geometry=_P(1, 0, 0)), endSketchPoint=_NS(geometry=_P(1, 1, 0))),
                    ]),
                    addByTwoPoints=lambda a, b: _NS(isConstruction=False),
                ),
            ),
            sketchDimensions=_NS(addDistanceDimension=lambda *a: _NS(parameter=_NS(expression=''))),
            geometricConstraints=_NS(
                addHorizontal=lambda *a: None, addVertical=lambda *a: None,
                addMidPoint=lambda *a: None, addCoincident=lambda *a: None,
                addVerticalPoints=lambda *a: None, addHorizontalPoints=lambda *a: None,
            ),
            profiles=_NS(count=1, item=lambda i: _NS()),
        )
        self._sks.append(sk)
        self._tl.append(sk)
        self._refresh_counts()
        return sk

    def _make_body(self):
        sp = _NS(x=0, y=0, z=0, vectorTo=lambda ep: _NS(x=ep.x, y=ep.y, z=ep.z, normalize=lambda: None))
        e1 = _NS(geometry=_NS(curveType=1, startPoint=sp, endPoint=_P(0, 0, 1)), body=None)
        b = _NS(edges=_Coll([e1]), faces=_Coll([]), boundingBox=_NS(minPoint=_P(0, 0, 0), maxPoint=_P(2, 2, 1)))
        e1.body = b
        return b

    def _add_extrude(self, inp):
        b = self._make_body()
        if not self._bodies:
            self._bodies.append(b)
        feat = _D35Ent(
            'Extrude', self.name,
            extentOne=_NS(distance=_D35Param(f'{self.name}.ext_d', '10 mm')),
            faces=_Coll([]), bodies=_Coll(self._bodies),
        )
        self._tl.append(feat)
        self._refresh_counts()
        return feat

    def _add_fillet(self, inp):
        es = _NS(radius=_D35Param(f'{self.name}.fil_r', '2 mm'))
        feat = _D35Ent('Fillet', self.name, edgeSets=_Coll([es]), faces=_Coll([]), bodies=_Coll(self._bodies))
        self._tl.append(feat)
        self._refresh_counts()
        return feat

    def _add_chamfer(self, inp):
        es = _NS(distance=_D35Param(f'{self.name}.ch_d', '1 mm'))
        feat = _D35Ent('Chamfer', self.name, edgeSets=_Coll([es]), faces=_Coll([]), bodies=_Coll(self._bodies))
        self._tl.append(feat)
        self._refresh_counts()
        return feat

    def _add_new_occ(self, mat):
        c = _D35Comp(f'comp_{len(self._occs)}', self._tl)
        o = _D35Occ(self.name, c, mat)
        self._occs.append(o)
        self._tl.append(o)
        self._refresh_counts()
        return o

    def _add_existing_occ(self, comp, mat):
        o = _D35Occ(self.name, comp, mat)
        self._occs.append(o)
        self._tl.append(o)
        self._refresh_counts()
        return o

    def _add_abj(self, inp):
        j = _D35Ent('AsBuiltJoint', self.name, occurrenceOne=inp.occ1, occurrenceTwo=inp.occ2,
                    geometry=inp.geom, jointMotion=inp.motion)
        self._abjs.append(j)
        self._tl.append(j)
        self._refresh_counts()
        return j

    def _add_rg(self, occ_coll, include_children):
        rg = _D35Ent('RigidGroup', self.name, occurrences=_Coll(list(occ_coll._l)), include_children=include_children)
        self._rgs.append(rg)
        self._tl.append(rg)
        self._refresh_counts()
        return rg


def _make_d35_design(params_ref):
    _d35_ent_reg.clear()
    tl = _D35Timeline()
    root = _D35Comp('root', tl)
    up = {}

    class _UPColl:
        @property
        def count(self):
            return len(up)

        def item(self, i):
            return list(up.values())[i]

        def itemByName(self, n):
            p = up.get(n)
            return None if (p is None or p.deleted) else p

        def add(self, n, val, u, cmt):
            p = _D35Param(n, val, u)
            up[n] = p
            params_ref[n] = val
            return p

    class _LiveUM35(_FakeUM33):
        def evaluateExpression(self, expr, unit=''):
            live_p = dict(params_ref)
            for k, p in up.items():
                if not p.deleted:
                    live_p[k] = p.expression
            self._params = live_p
            return super().evaluateExpression(expr, unit)

    return _NS(
        designType=0,
        rootComponent=root,
        timeline=tl,
        unitsManager=_LiveUM35(params_ref),
        userParameters=_UPColl(),
        allParameters=_Coll([]),
        findEntityByToken=lambda tok: ([_d35_ent_reg[tok]] if tok in _d35_ent_reg and _d35_ent_reg[tok].isValid else []),
    ), up


_saved_adsk35 = {k: sys.modules.get(k) for k in ('adsk', 'adsk.core', 'adsk.fusion')}
_saved_mat35 = dsl_mod.materials.apply_finish
try:
    _m_core35 = types.ModuleType('adsk.core')
    _m_core35.Point3D = _NS(create=lambda x, y, z: _P(x, y, z))
    _m_core35.Vector3D = _NS(create=lambda x, y, z: _P(x, y, z))
    _m_core35.Matrix3D = _FakeMat33
    _m_core35.ValueInput = _NS(createByString=lambda s: s)
    _m_core35.Curve3DTypes = _NS(Line3DCurveType=1, Circle3DCurveType=2)

    def _oc35():
        c = _NS(_l=[])
        c.add = lambda x: c._l.append(x)
        return c

    _m_core35.ObjectCollection = _NS(create=_oc35)

    _m_fusion35 = types.ModuleType('adsk.fusion')
    _m_fusion35.DesignTypes = _NS(ParametricDesignType=0)
    _m_fusion35.FeatureOperations = _NS(
        NewBodyFeatureOperation=0, JoinFeatureOperation=1, CutFeatureOperation=2, IntersectFeatureOperation=3,
    )
    _m_fusion35.JointDirections = _NS(
        XAxisJointDirection=0, YAxisJointDirection=1, ZAxisJointDirection=2, CustomJointDirection=3,
    )
    _m_fusion35.DimensionOrientations = _NS(
        AlignedDimensionOrientation=0, HorizontalDimensionOrientation=1, VerticalDimensionOrientation=2,
    )
    _m_fusion35.JointGeometry = _NS(createByPoint=lambda sk_pt: _NS(origin=sk_pt.geometry, point=sk_pt))

    _m_adsk35 = types.ModuleType('adsk')
    _m_adsk35.core = _m_core35
    _m_adsk35.fusion = _m_fusion35
    sys.modules['adsk'] = _m_adsk35
    sys.modules['adsk.core'] = _m_core35
    sys.modules['adsk.fusion'] = _m_fusion35
    dsl_mod.materials.apply_finish = lambda *a, **k: _d35_log['finishes'].append((k.get('material'), k.get('color')))

    # --- 35a/b/c: Single-part Tier 1 (param/finish), Tier 3 (in-place scalar), Tier 3 (suffix rebuild) ---
    _p35_live = {'w': '40 mm', 'h': '10 mm', 'r': '2 mm'}
    _des35, _up35 = _make_d35_design(_p35_live)
    _part35_v1 = {
        'name': 'block',
        'parameters': dict(_p35_live),
        'color': 'blue',
        'timeline': [
            {'op': 'sketch', 'id': 's1', 'plane': 'xy', 'entities': [
                {'type': 'center_rectangle', 'center': [0, 0], 'width': 'w', 'height': 'w'}]},
            {'op': 'extrude', 'id': 'e1', 'sketch': 's1', 'distance': 'h', 'mode': 'new_body'},
            {'op': 'fillet', 'id': 'f1', 'edges': 'vertical', 'radius': 'r'},
        ],
    }
    _res35_v1 = dsl_mod.execute(_des35, _part35_v1, group_name='VS v1')
    assert len(_res35_v1['manifest']['root_steps']) == 3
    assert _des35.rootComponent._sks[0].isLightBulbOn is False and _des35.rootComponent._sks[0].isVisible is False
    _ver35 = {'n': 1, 'dsl': _part35_v1, **_res35_v1}

    # 35a. Tier 1: Parameter-only + color change -> 0 creates, 0 deletes!
    for _k in _d35_log:
        _d35_log[_k].clear()
    _part35_v2 = copy.deepcopy(_part35_v1)
    _part35_v2['parameters']['w'] = '55 mm'
    _part35_v2['color'] = 'red'
    _p35_live['w'] = '55 mm'
    _res35_v2 = dsl_mod.apply_delta(_des35, _ver35, _part35_v2, group_name='VS v2')
    assert _res35_v2['delta']['tier'] == 1
    assert _d35_log['creates'] == [] and _d35_log['deletes'] == []
    assert _up35['w'].expression == '55 mm' and len(_d35_log['finishes']) == 1
    assert _des35.timeline._groups[0].name == 'VS v2'
    _ver35 = {'n': 2, 'dsl': _part35_v2, **_res35_v2}

    # 35b. Tier 3: Mid-timeline scalar edit (extrude.distance & fillet.radius) -> in-place, 0 creates, 0 deletes!
    for _k in _d35_log:
        _d35_log[_k].clear()
    _part35_v3 = copy.deepcopy(_part35_v2)
    _part35_v3['timeline'][1]['distance'] = 'h + 5 mm'
    _part35_v3['timeline'][2]['radius'] = '3 mm'
    _res35_v3 = dsl_mod.apply_delta(_des35, _ver35, _part35_v3, group_name='VS v3')
    assert _res35_v3['delta']['tier'] == 3 and _res35_v3['delta']['in_place_steps'] == 2
    assert _res35_v3['delta']['deleted_steps'] == 0 and _res35_v3['delta']['built_steps'] == 0
    assert _d35_log['creates'] == [] and _d35_log['deletes'] == []
    assert ('root.ext_d', 'h + 5 mm') in _d35_log['param_edits']
    assert ('root.fil_r', '3 mm') in _d35_log['param_edits']
    _ver35 = {'n': 3, 'dsl': _part35_v3, **_res35_v3}

    # 35c. Tier 3: Suffix rebuild (replace fillet with chamfer + add second chamfer) -> prefix s1, e1 untouched!
    for _k in _d35_log:
        _d35_log[_k].clear()
    _part35_v4 = copy.deepcopy(_part35_v3)
    _part35_v4['timeline'][2] = {'op': 'chamfer', 'id': 'c1', 'edges': 'vertical', 'distance': '1.5 mm'}
    _part35_v4['timeline'].append({'op': 'chamfer', 'id': 'c2', 'edges': 'all', 'distance': '0.5 mm'})
    _res35_v4 = dsl_mod.apply_delta(_des35, _ver35, _part35_v4, group_name='VS v4')
    assert _res35_v4['delta']['deleted_steps'] == 1 and _res35_v4['delta']['built_steps'] == 2
    assert [x[1] for x in _d35_log['deletes']] == ['Fillet']          # ONLY old fillet deleted!
    assert [x[1] for x in _d35_log['creates']] == ['Chamfer', 'Chamfer']  # ONLY 2 new chamfers built!
    assert len(_res35_v4['manifest']['root_steps']) == 4
    _ver35 = {'n': 4, 'dsl': _part35_v4, **_res35_v4}

    # 35e. Tier 4 fallback: manually deleted tracked entity raises DeltaFallback before mutating
    _missing_tok = _ver35['manifest']['root_steps'][0]['primary_token']
    _d35_ent_reg[_missing_tok].isValid = False
    try:
        dsl_mod.apply_delta(_des35, _ver35, _part35_v4, group_name='VS v5')
    except dsl_mod.DeltaFallback:
        pass
    else:
        raise AssertionError('expected DeltaFallback when tracked entity is deleted')

    # Real DSL validation error raises ValueError (NOT DeltaFallback)
    _d35_ent_reg[_missing_tok].isValid = True
    try:
        dsl_mod.apply_delta(_des35, _ver35, {'parameters': {}, 'timeline': []}, group_name='VS v5')
    except ValueError as _ve:
        assert not isinstance(_ve, dsl_mod.DeltaFallback)
    else:
        raise AssertionError('expected ValueError on invalid DSL')

    # --- 35d. Tier 2: Per-component assembly delta (untouched components, placement-only, joints-only) ---
    _ap35 = {'w': '20 mm', 'h': '10 mm', 'dx': '30 mm'}
    _ades35, _aup35 = _make_d35_design(_ap35)
    _asm35_v1 = {
        'name': 'rig',
        'parameters': dict(_ap35),
        'timeline': [],
        'components': [
            {'id': 'a', 'name': 'Part A', 'timeline': list(_box_tl33)},
            {'id': 'b', 'name': 'Part B', 'material': 'PETG', 'color': '#2E8B57', 'timeline': list(_box_tl33)},
            {'id': 'c', 'name': 'Part C', 'timeline': list(_box_tl33)},
        ],
        'instances': [
            {'id': 'a1', 'component': 'a', 'grounded': True},
            {'id': 'b1', 'component': 'b', 'position': ['dx', 0, 0]},
            {'id': 'c1', 'component': 'c', 'position': [0, 'dx', 0]},
        ],
        'joints': [
            {'id': 'j_ab', 'type': 'rigid', 'part1': 'b1', 'part2': 'a1'},
        ],
    }
    _finish_calls35 = []
    dsl_mod.materials.apply_finish = lambda *a, **kw: (_finish_calls35.append(kw) or {'material': kw.get('material'), 'appearance': kw.get('color')})
    _ares_v1 = dsl_mod.execute(_ades35, _asm35_v1, group_name='ASM v1')
    _aver = {'n': 1, 'dsl': _asm35_v1, **_ares_v1}

    # Edit ONLY Part B (append a chamfer) -> Part A, Part C, and Joints untouched, Part B stays grouped BEFORE Part C & Joints, AND color re-applied after material!
    for _k in _d35_log:
        _d35_log[_k].clear()
    _finish_calls35.clear()
    _asm35_v2 = copy.deepcopy(_asm35_v1)
    _asm35_v2['components'][1]['timeline'].append({'op': 'chamfer', 'edges': 'all', 'distance': '1 mm'})
    _ares_v2 = dsl_mod.apply_delta(_ades35, _aver, _asm35_v2, group_name='ASM v2')
    assert _ares_v2['delta']['untouched_components'] == 2
    assert _ares_v2['delta']['rebuilt_components'] == 1
    assert _ares_v2['delta']['rebuilt_joints'] is False
    assert _d35_log['deletes'] == [] and [x[1] for x in _d35_log['creates']] == ['Chamfer']
    _grp_b2 = next((g for g in _ades35.timeline._groups if g.name == 'ASM v2 / Part B'), None)
    assert _grp_b2 is not None and _grp_b2.count == 4, f'expected Part B re-grouped with 4 items, got {_grp_b2}'
    assert [it.entity.kind for it in _grp_b2._items] == ['Occurrence', 'Sketch', 'Extrude', 'Chamfer']
    assert any(fc.get('color') == '#2E8B57' and fc.get('occurrence') is not None for fc in _finish_calls35), 'component color must be re-applied after material finish'
    _aver = {'n': 2, 'dsl': _asm35_v2, **_ares_v2}

    # Edit ONLY joints (add rigid_group) -> all 3 components untouched, ONLY Joints rebuilt!
    for _k in _d35_log:
        _d35_log[_k].clear()
    _asm35_v3 = copy.deepcopy(_asm35_v2)
    _asm35_v3['joints'].append({'id': 'rg_all', 'type': 'rigid_group', 'parts': ['a1', 'b1', 'c1']})
    _ares_v3 = dsl_mod.apply_delta(_ades35, _aver, _asm35_v3, group_name='ASM v3')
    assert _ares_v3['delta']['untouched_components'] == 3 and _ares_v3['delta']['rebuilt_joints'] is True
    assert [x[1] for x in _d35_log['deletes']] == ['AsBuiltJoint']
    assert [x[1] for x in _d35_log['creates']] == ['AsBuiltJoint', 'RigidGroup']
    _aver = {'n': 3, 'dsl': _asm35_v3, **_ares_v3}

    # Edit ONLY instance placement & grounded -> 0 part geometry deletes/creates, occurrences updated in-place!
    for _k in _d35_log:
        _d35_log[_k].clear()
    _asm35_v4 = copy.deepcopy(_asm35_v3)
    _asm35_v4['instances'][1]['position'] = ['50 mm', 0, 0]
    _asm35_v4['instances'][2]['grounded'] = True
    _ares_v4 = dsl_mod.apply_delta(_ades35, _aver, _asm35_v4, group_name='ASM v4')
    assert _ares_v4['delta']['untouched_components'] == 3
    assert all(x[1] in ('AsBuiltJoint', 'RigidGroup') for x in _d35_log['creates'])
    _occ_b1 = _d35_ent_reg[_ares_v4['manifest']['components']['b']['occ_tokens'][0]]
    _occ_c1 = _d35_ent_reg[_ares_v4['manifest']['components']['c']['occ_tokens'][0]]
    assert abs(_occ_b1.transform2.translation.x - 5.0) < 1e-6 and _occ_c1.isGrounded is True

    # --- 35f. Rotated multi-instance sub-assembly must build children while parent is at Identity ---
    _rot_p35 = {'w': '20 mm', 'h': '10 mm', 'off': '29.75 mm'}
    _rot_des, _ = _make_d35_design(_rot_p35)
    _snap_calls35 = []
    _rot_des.snapshots = _NS(hasPendingSnapshot=True, add=lambda: _snap_calls35.append(1))
    _parent_xform_during_child_paste = []
    _orig_add_ex35 = _D35Comp._add_existing_occ

    def _spy_add_existing(self, comp, mat):
        # Find any occurrence pointing to `self` in root to verify parent is still at Identity during child paste
        for po in _rot_des.rootComponent._occs:
            if po.component is self:
                t = po.transform2.translation
                _parent_xform_during_child_paste.append((self.name, t.x, t.y, t.z, len(getattr(po.transform2, '_rotations', []))))
        return _orig_add_ex35(self, comp, mat)

    _D35Comp._add_existing_occ = _spy_add_existing
    try:
        _rot_asm = {
            'name': 'rot_sub_test',
            'parameters': dict(_rot_p35),
            'timeline': [],
            'components': [
                {
                    'id': 'xy_guide', 'name': 'XY Guide',
                    'components': [
                        {'id': 'block', 'name': 'Carriage', 'timeline': list(_box_tl33)},
                    ],
                    'instances': [
                        {'id': 'b1', 'component': 'block', 'position': ['-off', 0, 0]},
                        {'id': 'b2', 'component': 'block', 'position': ['off', 0, 0]},
                    ],
                },
            ],
            'instances': [
                {'id': 'g1', 'component': 'xy_guide', 'position': ['-45 mm', 0, 0], 'rotate': [{'axis': 'z', 'angle': '90 deg'}]},
                {'id': 'g2', 'component': 'xy_guide', 'position': [0, '45 mm', '32 mm'], 'rotate': [{'axis': 'x', 'angle': '180 deg'}]},
            ],
        }
        _rres = dsl_mod.execute(_rot_des, _rot_asm, group_name='ROT v1')
        assert len(_parent_xform_during_child_paste) == 1, _parent_xform_during_child_paste
        _, _px, _py, _pz, _nrot = _parent_xform_during_child_paste[0]
        assert (_px, _py, _pz, _nrot) == (0, 0, 0, 0), f'parent sub-assembly was not at Identity during child addExistingComponent: {_parent_xform_during_child_paste}'
        assert len(_snap_calls35) >= 1, 'expected snapshot capture after deferred sub-assembly placement'
        _g1_occ, _g2_occ = _rot_des.rootComponent._occs[0], _rot_des.rootComponent._occs[1]
        assert abs(_g1_occ.transform2.translation.x - (-4.5)) < 1e-6
        assert abs(_g2_occ.transform2.translation.y - 4.5) < 1e-6 and abs(_g2_occ.transform2.translation.z - 3.2) < 1e-6
        _b1_occ, _b2_occ = _g1_occ.component._occs[0], _g1_occ.component._occs[1]
        assert abs(_b1_occ.transform2.translation.x - (-2.975)) < 1e-6
        assert abs(_b2_occ.transform2.translation.x - 2.975) < 1e-6
    finally:
        _D35Comp._add_existing_occ = _orig_add_ex35

    # --- 35g. Bulk parameter restructure falls back cleanly before mutating; parameter loops report progress ---
    _bulk_old_p = {f'old_p_{i}': f'{i + 1} mm' for i in range(45)}
    _bulk_old_p.update({'w': '20 mm', 'h': '10 mm'})
    _bulk_new_p = {f'new_p_{i}': f'{i + 1} mm' for i in range(45)}
    _bulk_new_p.update({'w': '20 mm', 'h': '10 mm'})
    _bdes35, _ = _make_d35_design(_bulk_old_p)
    _bprog = []
    _bv1_dsl = {'name': 'bulk_p', 'parameters': dict(_bulk_old_p), 'timeline': list(_box_tl33)}
    _bv1_res = dsl_mod.execute(_bdes35, _bv1_dsl, group_name='BP v1', progress=lambda d, t, lbl: _bprog.append(lbl))
    assert any('Creating parameters (' in lbl for lbl in _bprog), _bprog
    _bv1 = {'n': 1, 'dsl': _bv1_dsl, **_bv1_res}
    _bv2_dsl = {'name': 'bulk_p', 'parameters': dict(_bulk_new_p), 'timeline': list(_box_tl33)}
    _d35_log['param_edits'].clear()
    try:
        dsl_mod.apply_delta(_bdes35, _bv1, _bv2_dsl, group_name='BP v2')
    except dsl_mod.DeltaFallback as _bdf:
        assert 'bulk parameter restructure' in str(_bdf)
        assert _d35_log['param_edits'] == [], 'bulk fallback must happen before mutating parameters'
    else:
        raise AssertionError('expected DeltaFallback on bulk parameter restructure')

    # --- 35h. Recursive nested sub-assembly delta + in-place joint limit updates (MiniCNC-Z-Axis scenario) ---
    _z_p35 = {'w': '20 mm', 'h': '10 mm', 'slide_min': '-25 mm', 'slide_max': '25 mm'}
    _zdes35, _ = _make_d35_design(_z_p35)
    _z_asm_v1 = {
        'name': 'z_axis_rig',
        'parameters': dict(_z_p35),
        'timeline': [],
        'components': [
            {
                'id': 'z_guide', 'name': 'Z Guide',
                'components': [
                    {'id': 'rail', 'name': 'Rail', 'timeline': list(_box_tl33)},
                    {'id': 'blk', 'name': 'Block', 'timeline': list(_box_tl33)},
                ],
                'instances': [
                    {'id': 'rail_1', 'component': 'rail'},
                    {'id': 'blk_1', 'component': 'blk'},
                ],
                'joints': [
                    {'id': 'g_slide', 'name': 'Guide Slider', 'type': 'slider', 'part1': 'blk_1', 'part2': 'rail_1',
                     'axis': 'x', 'limits': {'min': 'slide_min', 'max': '25 mm', 'rest': '0 mm'}, 'value': '0 mm'},
                ],
            },
            {
                'id': 'z_drive', 'name': 'Z Drive',
                'components': [
                    {'id': 'stepper', 'name': 'Stepper', 'timeline': list(_box_tl33)},
                    {'id': 'nut', 'name': 'Nut', 'timeline': list(_box_tl33)},
                ],
                'instances': [
                    {'id': 'stepper_1', 'component': 'stepper'},
                    {'id': 'nut_1', 'component': 'nut'},
                ],
                'joints': [
                    {'id': 'n_slide', 'name': 'Nut Slider', 'type': 'slider', 'part1': 'nut_1', 'part2': 'stepper_1',
                     'axis': 'z', 'limits': {'min': '-25 mm', 'max': 'slide_max', 'rest': '0 mm'}, 'value': '0 mm'},
                ],
            },
            {
                'id': 'z_dock', 'name': 'Z Dock',
                'components': [
                    {'id': 'carriage', 'name': 'Carriage', 'timeline': list(_box_tl33)},
                    {'id': 'pogo', 'name': 'Pogo', 'timeline': list(_box_tl33)},
                ],
                'instances': [
                    {'id': 'car_1', 'component': 'carriage'},
                    {'id': 'pogo_1', 'component': 'pogo'},
                ],
                'joints': [
                    {'id': 'dock_lock', 'name': 'Dock Lock', 'type': 'rigid_group', 'parts': ['car_1', 'pogo_1']},
                ],
            },
        ],
        'instances': [
            {'id': 'zg', 'component': 'z_guide'},
            {'id': 'zd', 'component': 'z_drive'},
            {'id': 'zk', 'component': 'z_dock'},
        ],
        'joints': [
            {'id': 'top_lock', 'name': 'Top Lock', 'type': 'rigid_group', 'parts': ['zk/car_1', 'zg/blk_1', 'zd/nut_1']},
        ],
    }
    _zres_v1 = dsl_mod.execute(_zdes35, _z_asm_v1, group_name='Z v1')
    assert 'sub_manifest' in _zres_v1['manifest']['components']['z_dock']
    _zver = {'n': 1, 'dsl': _z_asm_v1, **_zres_v1}

    # Edit: update slide_min & slide_max (only joint limits!) + append 1 chamfer ONLY to carriage inside z_dock
    for _k in _d35_log:
        _d35_log[_k].clear()
    _z_asm_v2 = copy.deepcopy(_z_asm_v1)
    _z_asm_v2['parameters']['slide_min'] = '-22 mm'
    _z_asm_v2['parameters']['slide_max'] = '22 mm'
    _z_asm_v2['components'][2]['components'][0]['timeline'].append({'op': 'chamfer', 'edges': 'all', 'distance': '1 mm'})
    _zres_v2 = dsl_mod.apply_delta(_zdes35, _zver, _z_asm_v2, group_name='Z v2')
    assert _zres_v2['delta']['untouched_components'] == 2, _zres_v2['delta']
    assert _zres_v2['delta']['rebuilt_components'] == 1, _zres_v2['delta']
    assert _zres_v2['delta']['rebuilt_joints'] is False, _zres_v2['delta']
    assert _zres_v2['delta']['in_place_steps'] == 2, _zres_v2['delta']
    assert _d35_log['deletes'] == [], f'expected 0 deletes, got {_d35_log["deletes"]}'
    assert [(x[0], x[1]) for x in _d35_log['creates']] == [('Carriage', 'Chamfer')], _d35_log['creates']
    # Verify live joint limits updated in-place on z_guide and z_drive
    _zg_comp = _d35_ent_reg[_zres_v2['manifest']['components']['z_guide']['comp_token']]
    _zd_comp = _d35_ent_reg[_zres_v2['manifest']['components']['z_drive']['comp_token']]
    assert abs(_zg_comp._abjs[0].jointMotion.slideLimits.minimumValue - (-2.2)) < 1e-6
    assert abs(_zd_comp._abjs[0].jointMotion.slideLimits.maximumValue - 2.2) < 1e-6
    # Verify Z Dock top-level timeline group stayed intact with the new Chamfer inside it
    _z_dock_grp = next((g for g in _zdes35.timeline._groups if g.name == 'Z v2 / Z Dock'), None)
    assert _z_dock_grp is not None and any(it.entity.kind == 'Chamfer' for it in _z_dock_grp._items)

    # Tier 1 fast-path with ONLY slide_min change -> 0 deletes, 0 builds, live joint limit updated in-place!
    _zver = {'n': 2, 'dsl': _z_asm_v2, **_zres_v2}
    for _k in _d35_log:
        _d35_log[_k].clear()
    _z_asm_v3 = copy.deepcopy(_z_asm_v2)
    _z_asm_v3['parameters']['slide_min'] = '-18 mm'
    _zres_v3 = dsl_mod.apply_delta(_zdes35, _zver, _z_asm_v3, group_name='Z v3')
    assert _zres_v3['delta']['tier'] == 1 and _zres_v3['delta']['untouched_components'] == 3
    assert _zres_v3['delta']['in_place_steps'] == 1
    assert _d35_log['deletes'] == [] and _d35_log['creates'] == []
    assert abs(_zg_comp._abjs[0].jointMotion.slideLimits.minimumValue - (-1.8)) < 1e-6
finally:
    dsl_mod.materials.apply_finish = _saved_mat35
    for _k, _v in _saved_adsk35.items():
        if _v is None:
            sys.modules.pop(_k, None)
        else:
            sys.modules[_k] = _v

# ── 36. Extrude/Revolve extents & unified plane/face selectors (extrude, revolve, sketch, mirror, shell) ──
# 36a. Validation positive & negative checks
_ext36_valid = {
    'name': 'extents_valid',
    'parameters': {'w': '20 mm', 'h': '10 mm', 'off': '2 mm'},
    'timeline': [
        {'op': 'sketch', 'id': 'base_sk', 'plane': 'xy', 'entities': [{'type': 'center_rectangle', 'center': [0, 0], 'width': 'w', 'height': 'w'}]},
        {'op': 'extrude', 'id': 'base', 'sketch': 'base_sk', 'distance': 'h', 'symmetric': True, 'mode': 'new_body'},
        {'op': 'sketch', 'id': 'top_sk', 'plane': {'feature': 'base', 'faces': 'end'}, 'offset': 'off',
         'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': '6 mm'}]},
        {'op': 'extrude', 'id': 'thru_cut', 'sketch': 'top_sk', 'to': 'all', 'direction': 'both', 'mode': 'cut'},
        {'op': 'sketch', 'id': 'boss_sk', 'plane': 'top', 'entities': [{'type': 'circle', 'center': [5, 0], 'diameter': '4 mm'}]},
        {'op': 'extrude', 'id': 'to_face_ext', 'sketch': 'boss_sk', 'from': 'xy', 'from_offset': '1 mm',
         'to': {'feature': 'base', 'faces': 'end'}, 'to_offset': '-1 mm', 'mode': 'join'},
        {'op': 'sketch', 'id': 'rev_sk', 'plane': 'xz', 'entities': [{'type': 'center_rectangle', 'center': [12, 0], 'width': '3 mm', 'height': '4 mm'}]},
        {'op': 'revolve', 'id': 'rev_sym', 'sketch': 'rev_sk', 'axis': 'z', 'angle': '90 deg', 'symmetric': True, 'mode': 'new_body'},
        {'op': 'revolve', 'id': 'rev_to1', 'sketch': 'rev_sk', 'axis': 'z', 'to': 'yz', 'mode': 'new_body'},
        {'op': 'revolve', 'id': 'rev_to2', 'sketch': 'rev_sk', 'axis': 'z', 'to': ['xz', {'feature': 'base', 'faces': 'side', 'normal': '+x'}], 'mode': 'new_body'},
        {'op': 'mirror', 'feature': 'to_face_ext', 'plane': {'feature': 'base', 'faces': 'side', 'normal': '+x'}, 'offset': '5 mm'},
        {'op': 'shell', 'thickness': '1.5 mm', 'remove_faces': {'feature': 'base', 'faces': 'end'}},
    ],
}
dsl_mod.validate(_ext36_valid)

# Invalid combinations must fail cleanly
for _bad_tl, _err_sub in [
    ([{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': '5 mm'}]},
      {'op': 'extrude', 'sketch': 's', 'distance': '5 mm', 'to': 'all', 'mode': 'new_body'}], 'either "distance" or "to"'),
    ([{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': '5 mm'}]},
      {'op': 'extrude', 'sketch': 's', 'mode': 'new_body'}], 'either "distance" or "to"'),
    ([{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': '5 mm'}]},
      {'op': 'extrude', 'sketch': 's', 'to': 'all', 'symmetric': True, 'mode': 'cut'}], 'symmetric'),
    ([{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': '5 mm'}]},
      {'op': 'extrude', 'sketch': 's', 'to': 'all', 'to_offset': '1 mm', 'mode': 'cut'}], 'to_offset'),
    ([{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': '5 mm'}]},
      {'op': 'extrude', 'sketch': 's', 'to': 'xy', 'direction': 'both', 'mode': 'cut'}], 'both'),
    ([{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': '5 mm'}]},
      {'op': 'extrude', 'sketch': 's', 'distance': '5 mm', 'direction': 'negative', 'mode': 'cut'}], 'direction'),
    ([{'op': 'sketch', 'id': 's', 'plane': 'xz', 'entities': [{'type': 'center_rectangle', 'center': [10, 0], 'width': '2 mm', 'height': '2 mm'}]},
      {'op': 'revolve', 'sketch': 's', 'axis': 'z', 'to': 'yz', 'angle': '90 deg', 'mode': 'new_body'}], 'cannot be combined'),
    ([{'op': 'sketch', 'id': 's', 'plane': 'xz', 'entities': [{'type': 'center_rectangle', 'center': [10, 0], 'width': '2 mm', 'height': '2 mm'}]},
      {'op': 'revolve', 'sketch': 's', 'axis': 'z', 'to': ['xy'], 'mode': 'new_body'}], 'exactly 2'),
    ([{'op': 'sketch', 'id': 's', 'plane': '3d', 'target': 'b', 'entities': [{'type': 'polyline', 'points': [[0, 0, 0], [1, 0, 0]]}]}], 'target'),
]:
    try:
        dsl_mod.validate({'parameters': {}, 'timeline': _bad_tl})
    except ValueError as _e:
        assert _err_sub in str(_e), f'expected {_err_sub!r} in {_e}'
    else:
        raise AssertionError(f'expected ValueError containing {_err_sub!r}')

# 36b. Mock Fusion execution of all new extent & face-selector code paths
_saved_adsk36 = {k: sys.modules.get(k) for k in ('adsk', 'adsk.core', 'adsk.fusion')}
try:
    _log36 = []

    class _P36:
        def __init__(self, x=0.0, y=0.0, z=0.0):
            self.x, self.y, self.z = float(x), float(y), float(z)
        @staticmethod
        def create(x=0.0, y=0.0, z=0.0):
            return _P36(x, y, z)

    class _Col36:
        def __init__(self, items=()):
            self._items = list(items)
        @staticmethod
        def create():
            return _Col36()
        def add(self, x):
            self._items.append(x)
        @property
        def count(self):
            return len(self._items)
        def item(self, i):
            return self._items[i]

    class _Face36:
        def __init__(self, name, normal, pt, area=1.0, surf=0):
            self.name = name
            self.area = area
            self.pointOnFace = _P36(*pt)
            self.geometry = _NS(surfaceType=surf, normal=_P36(*normal), origin=_P36(*pt))
            self.evaluator = _NS(getNormalAtPoint=lambda p: (True, _P36(*normal)))
            self.boundingBox = _NS(minPoint=_P36(*pt), maxPoint=_P36(*pt))

    class _ExtInp36:
        def __init__(self, profs, op):
            self.profs, self.op = profs, op
            self.startExtent = None
            self.calls = []
        def setDistanceExtent(self, sym, dist):
            self.calls.append(('distance', sym, dist))
        def setSymmetricExtent(self, dist, full):
            self.calls.append(('symmetric', dist, full))
        def setOneSideExtent(self, ext, direction):
            self.calls.append(('one_side', ext, direction))
        def setTwoSidesExtent(self, ext1, ext2):
            self.calls.append(('two_sides', ext1, ext2))

    class _RevInp36:
        def __init__(self, profs, axis, op):
            self.profs, self.axis, self.op = profs, axis, op
            self.calls = []
        def setAngleExtent(self, sym, angle):
            self.calls.append(('angle', sym, angle))
        def setOneSideToExtent(self, ent):
            self.calls.append(('to_one', ent))
        def setTwoSideToExtent(self, e1, e2):
            self.calls.append(('to_two', e1, e2))

    _core36 = types.ModuleType('adsk.core')
    _core36.Point3D = _P36
    _core36.ObjectCollection = _Col36
    _core36.ValueInput = _NS(createByString=lambda s: ('val', s))
    _core36.SurfaceTypes = _NS(PlaneSurfaceType=0, CylinderSurfaceType=1, ConeSurfaceType=2,
                               SphereSurfaceType=3, TorusSurfaceType=4, NurbsSurfaceType=7)

    _fusion36 = types.ModuleType('adsk.fusion')
    _fusion36.ExtentDirections = _NS(PositiveExtentDirection=0, NegativeExtentDirection=1, SymmetricExtentDirection=2)
    _fusion36.ThroughAllExtentDefinition = _NS(create=lambda: ('ThroughAll',))
    _fusion36.ToEntityExtentDefinition = _NS(create=lambda *a: ('ToEntity',) + a)
    _fusion36.FromEntityStartDefinition = _NS(create=lambda ent, off: ('FromEntity', ent, off))
    _fusion36.OffsetStartDefinition = _NS(create=lambda off: ('OffsetStart', off))
    _fusion36.FeatureOperations = _NS(NewBodyFeatureOperation=0, JoinFeatureOperation=1,
                                      CutFeatureOperation=2, IntersectFeatureOperation=3)
    _fusion36.DimensionOrientations = _NS(HorizontalDimensionOrientation=0, VerticalDimensionOrientation=1)

    _adsk36 = types.ModuleType('adsk')
    _adsk36.core, _adsk36.fusion = _core36, _fusion36
    sys.modules['adsk'], sys.modules['adsk.core'], sys.modules['adsk.fusion'] = _adsk36, _core36, _fusion36

    _f_top_a = _Face36('top_a', (0, 0, 1), (0, 0, 1.0), area=2.0)
    _f_top_b = _Face36('top_b', (0, 0, 1), (1, 0, 1.0), area=5.0)  # coplanar split piece, larger area
    _f_bot = _Face36('bot', (0, 0, -1), (0, 0, -1.0), area=4.0)
    _f_side_x = _Face36('side_x', (1, 0, 0), (1.0, 0, 0), area=3.0)
    _f_tilt = _Face36('tilt', (0.7071, 0, 0.7071), (0, 0, 1.0), area=2.0)
    _body36 = _NS(name='Body1', faces=_Col36([_f_top_a, _f_top_b, _f_bot, _f_side_x]))
    _base_feat36 = _NS(
        name='base',
        faces=_Col36([_f_top_a, _f_top_b, _f_bot, _f_side_x]),
        endFaces=_Col36([_f_top_a, _f_top_b]),
        sideFaces=_Col36([_f_side_x]),
        startFaces=_Col36([_f_bot]),
        bodies=_Col36([_body36]),
    )
    _tilt_feat36 = _NS(name='tilt', faces=_Col36([_f_tilt]), endFaces=_Col36([_f_tilt]))

    _created_planes36 = []
    def _add_plane36(pi):
        cp = _NS(kind='OffsetPlane', base=pi.base, offset=pi.off, isLightBulbOn=True, isVisible=True)
        _created_planes36.append(cp)
        return cp
    def _plane_inp36():
        pi = _NS(base=None, off=None)
        pi.setByOffset = lambda b, o: (setattr(pi, 'base', b), setattr(pi, 'off', o))
        return pi

    _sk_pts36 = []
    def _add_sk36(pl):
        sk = _NS(
            name='', ref_plane=pl, isLightBulbOn=True, isVisible=True,
            origin=_P36(0, 0, 0), xDirection=_P36(1, 0, 0), yDirection=_P36(0, 1, 0),
            profiles=_Col36([_NS()]),
            modelToSketchSpace=lambda p: _P36(p.x, p.y, p.z),
            sketchCurves=_NS(
                sketchCircles=_NS(addByCenterRadius=lambda p, r: (_sk_pts36.append((sk.name, p.x, p.y, p.z)), _NS(centerSketchPoint=_NS(geometry=p)))[1]),
                sketchLines=_NS(),
            ),
            sketchDimensions=_NS(addDiameterDimension=lambda *a: _NS(parameter=_NS(expression=''))),
            geometricConstraints=_NS(addCoincident=lambda *a: None, addHorizontalPoints=lambda *a: None, addVerticalPoints=lambda *a: None),
            originPoint=_NS(geometry=_P36(0, 0, 0)),
        )
        return sk

    _root36 = _NS(
        bRepBodies=_Col36([_body36]),
        constructionPlanes=_NS(createInput=_plane_inp36, add=_add_plane36),
        sketches=_NS(add=_add_sk36),
        features=_NS(
            extrudeFeatures=_NS(createInput=_ExtInp36, add=lambda inp: (_log36.append(('extrude', inp)), _NS(name='ext'))[1]),
            revolveFeatures=_NS(createInput=_RevInp36, add=lambda inp: (_log36.append(('revolve', inp)), _NS(name='rev'))[1]),
            mirrorFeatures=_NS(createInput=lambda ents, pl: _NS(ents=ents, plane=pl, isCombine=True),
                               add=lambda inp: (_log36.append(('mirror', inp)), _NS(name='mir'))[1]),
            shellFeatures=_NS(createInput=lambda col, t: _NS(col=col, insideThickness=None),
                              add=lambda inp: (_log36.append(('shell', inp)), _NS(name='sh'))[1]),
        ),
    )

    _sk_origin_z2 = _NS(
        profiles=_Col36([_NS()]), isLightBulbOn=True, isVisible=True,
        origin=_P36(0, 0, 2.0), xDirection=_P36(1, 0, 0), yDirection=_P36(0, 1, 0),
    )
    _base_planes36 = {'xy': _NS(name='XY', geometry=_NS(origin=_P36(0, 0, 0))),
                      'xz': _NS(name='XZ', geometry=_NS(origin=_P36(0, 0, 0))),
                      'yz': _NS(name='YZ', geometry=_NS(origin=_P36(0, 0, 0)))}
    _ctx36 = _NS(
        root=_root36,
        sketches={'s0': _sk_origin_z2},
        features={'base': _base_feat36, 'tilt': _tilt_feat36},
        base_planes=_base_planes36,
        axes_map={'x': _NS(name='X'), 'y': _NS(name='Y'), 'z': _NS(name='Z')},
        ops={'new_body': 0, 'join': 1, 'cut': 2, 'intersect': 3},
        world={'xy': lambda a, b: (a, b, 0.0), 'xz': lambda a, b: (a, 0.0, b), 'yz': lambda a, b: (0.0, a, b)},
        ex=lambda v: str(v) if isinstance(v, str) else f'{v} mm',
        cm=lambda v: float(str(v).replace('mm', '').strip()) / 10.0,
        angle_ex=lambda v: str(v),
        add_feature=lambda step, feat, default_id=None: _ctx36.features.__setitem__(step.get('id') or default_id or 'f', feat),
    )

    _ext_feat = dsl_mod.features.get_feature('extrude')
    _rev_feat = dsl_mod.features.get_feature('revolve')
    _sk_feat = dsl_mod.features.get_feature('sketch')
    _mir_feat = dsl_mod.features.get_feature('mirror')
    _sh_feat = dsl_mod.features.get_feature('shell')

    # Extrude: symmetric distance + from_offset
    _ext_feat.execute({'op': 'extrude', 'id': 'e_sym', 'sketch': 's0', 'distance': '10 mm', 'symmetric': True, 'from_offset': '3 mm', 'mode': 'new_body'}, _ctx36)
    assert _log36[-1][1].startExtent == ('OffsetStart', ('val', '3 mm'))
    assert _log36[-1][1].calls == [('symmetric', ('val', '10 mm'), True)]

    # Extrude: to='all' direction='both' + from face selector (coplanar split picks largest _f_top_b!)
    _ext_feat.execute({'op': 'extrude', 'id': 'e_all', 'sketch': 's0', 'from': {'feature': 'base', 'faces': 'end'}, 'from_offset': '2 mm',
                       'to': 'all', 'direction': 'both', 'mode': 'cut'}, _ctx36)
    assert _log36[-1][1].startExtent == ('FromEntity', _f_top_b, ('val', '2 mm'))
    assert _log36[-1][1].calls == [('two_sides', ('ThroughAll',), ('ThroughAll',))]

    # Extrude: to face below sketch (s0 is at z=2.0, bot is at z=-1.0) -> auto NegativeExtentDirection + to_offset
    _ext_feat.execute({'op': 'extrude', 'id': 'e_to', 'sketch': 's0', 'to': {'feature': 'base', 'faces': 'start'}, 'to_offset': '-1 mm', 'mode': 'cut'}, _ctx36)
    assert _log36[-1][1].calls == [('one_side', ('ToEntity', _f_bot, False, ('val', '-1 mm')), 1)]

    # Non-coplanar multi-face selector must raise clear error
    try:
        dsl_mod.features._helpers.resolve_plane_or_face({'feature': 'base', 'faces': 'all'}, _ctx36, field='to')
    except ValueError as _me:
        assert 'distinct faces' in str(_me)
    else:
        raise AssertionError('expected ValueError for multiple non-coplanar faces')

    # Revolve: symmetric angle (passes half-angle to Fusion), to one entity, to two entities
    _rev_feat.execute({'op': 'revolve', 'id': 'r_sym', 'sketch': 's0', 'axis': 'z', 'angle': '90 deg', 'symmetric': True, 'mode': 'new_body'}, _ctx36)
    assert _log36[-1][1].calls == [('angle', True, ('val', '(90 deg) / 2'))]
    _rev_feat.execute({'op': 'revolve', 'id': 'r_to1', 'sketch': 's0', 'axis': 'z', 'to': 'yz', 'mode': 'new_body'}, _ctx36)
    assert _log36[-1][1].calls == [('to_one', _base_planes36['yz'])]
    _rev_feat.execute({'op': 'revolve', 'id': 'r_to2', 'sketch': 's0', 'axis': 'z', 'to': ['xy', {'feature': 'base', 'faces': 'side', 'normal': '+x'}], 'mode': 'new_body'}, _ctx36)
    assert _log36[-1][1].calls == [('to_two', _base_planes36['xy'], _f_side_x)]

    # Sketch on axis-aligned face with offset + sketch on tilted face
    _sk_feat.execute({'op': 'sketch', 'id': 'sk_face', 'plane': {'feature': 'base', 'faces': 'end'}, 'offset': '2 mm',
                      'entities': [{'type': 'circle', 'center': [3, 4], 'diameter': '2 mm'}]}, _ctx36)
    assert _created_planes36[-1].base is _f_top_b and _created_planes36[-1].isLightBulbOn is False and _created_planes36[-1].isVisible is False
    assert _ctx36.sketches['sk_face'].isLightBulbOn is False and _ctx36.sketches['sk_face'].isVisible is False
    _sk_feat.execute({'op': 'sketch', 'id': 'sk_tilt', 'plane': {'feature': 'tilt', 'faces': 'end'},
                      'entities': [{'type': 'circle', 'center': [1, 2], 'diameter': '2 mm'}]}, _ctx36)
    assert _ctx36.sketches['sk_tilt'].ref_plane is _f_tilt

    # Mirror across face_object with offset (and offset plane hidden!)
    _mir_feat.execute({'op': 'mirror', 'feature': 'e_sym', 'plane': {'feature': 'base', 'faces': 'side', 'normal': '+x'}, 'offset': '5 mm'}, _ctx36)
    assert _created_planes36[-1].base is _f_side_x and _created_planes36[-1].offset == ('val', '5 mm') and _created_planes36[-1].isVisible is False
    assert _log36[-1][0] == 'mirror' and _log36[-1][1].plane is _created_planes36[-1]

    # Shell with feature face_object selector
    _sh_feat.execute({'op': 'shell', 'thickness': '1.5 mm', 'remove_faces': {'feature': 'base', 'faces': 'end'}}, _ctx36)
    assert _log36[-1][0] == 'shell' and _log36[-1][1].col.count == 2

    # 36c. update_step / sync_step / extract_step for extents & face-plane sketches
    _p_dist = _NS(expression='10 mm')
    _p_toff = _NS(expression='-1 mm')
    _p_foff = _NS(expression='2 mm')
    _ent_sym = _NS(symmetricExtent=_NS(objectType='adsk::fusion::SymmetricExtentDefinition', distance=_p_dist),
                   extentOne=_NS(objectType='adsk::fusion::SymmetricExtentDefinition', distance=_p_dist),
                   startExtent=_NS(objectType='adsk::fusion::OffsetStartDefinition', offset=_p_foff),
                   operation=0, name='sym_ext')
    _u_calls36 = []
    _uctx36 = _NS(
        cm=lambda v: float(str(v).replace('mm', '').strip()) / 10.0,
        ex=lambda v: str(v),
        angle_ex=lambda v: str(v),
        set_param=lambda ent, paths, expr, **kw: (_u_calls36.append((paths[0], expr)), True)[1],
    )
    assert _ext_feat.update_step(
        {'op': 'extrude', 'sketch': 's0', 'distance': '10 mm', 'symmetric': True, 'from_offset': '2 mm'},
        {'op': 'extrude', 'sketch': 's0', 'distance': '14 mm', 'symmetric': True, 'from_offset': '3 mm'},
        _ent_sym, _uctx36,
    ) is True
    assert (('symmetricExtent', 'distance'), '14 mm') in _u_calls36 and (('startExtent', 'offset'), '3 mm') in _u_calls36

    _u_calls36.clear()
    assert _ext_feat.update_step(
        {'op': 'extrude', 'sketch': 's0', 'to': 'top', 'to_offset': '-1 mm'},
        {'op': 'extrude', 'sketch': 's0', 'to': 'top', 'to_offset': '-2 mm'},
        _NS(extentOne=_NS(offset=_p_toff)), _uctx36,
    ) is True
    assert _u_calls36 == [(('extentOne', 'offset'), '-2 mm')]

    _u_calls36.clear()
    assert _rev_feat.update_step(
        {'op': 'revolve', 'sketch': 's0', 'angle': '90 deg', 'symmetric': True},
        {'op': 'revolve', 'sketch': 's0', 'angle': '120 deg', 'symmetric': True},
        _NS(), _uctx36,
    ) is True
    assert _u_calls36 == [(('extentDefinition', 'angle'), '(120 deg) / 2')]

    # sync_sketch on a face-plane sketch preserves face selector without crashing
    _fsk_step = {'op': 'sketch', 'id': 'fsk', 'plane': {'feature': 'base', 'faces': 'end'},
                 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': '4 mm'}]}
    _fsk_live = _NS(
        is3D=False, referencePlane=_NS(name='Face'), origin=_P36(0, 0, 1.0),
        xDirection=_P36(1, 0, 0), yDirection=_P36(0, 1, 0),
        sketchToModelSpace=lambda p: _P36(p.x, p.y, 1.0),
        sketchCurves=_NS(
            sketchCircles=_Col36([_NS(isConstruction=False, centerSketchPoint=_NS(geometry=_P36(0, 0, 0)), radius=0.2)]),
            sketchLines=_Col36([]), sketchArcs=_Col36([]), sketchFittedSplines=_Col36([]),
        ),
    )
    import sync as _sync36
    _sync36._sync_sketch_step(_fsk_step, _fsk_live, _NS(allParameters=_Col36([])), {}, lambda s: s)
    assert _fsk_step['plane'] == {'feature': 'base', 'faces': 'end'} and 'offset' not in _fsk_step
finally:
    for _k, _v in _saved_adsk36.items():
        if _v is None:
            sys.modules.pop(_k, None)
        else:
            sys.modules[_k] = _v

# ── 37. Viewport capture preserves Perspective with Ortho Faces & camera extents/angle ──
class _BuggyFusionCam37:
    """Simulates Fusion's API quirk: reading viewport.camera returns cameraType=1 even when UI is mode 2."""
    def __init__(self, cam_type=1, persp_angle=0.52, ortho_ext=None):
        self.eye = _P(5.0, -5.0, 5.0)
        self.target = _P(0.0, 0.0, 0.0)
        self.upVector = _P(0.0, 0.0, 1.0)
        self.cameraType = cam_type
        self.perspectiveAngle = persp_angle
        self._viewExtents = 10.0
        self.viewExtents_writes = 0
        self._ortho_ext = ortho_ext
        self.setExtents_calls = []
        self.isFitView = False
        self.isSmoothTransition = False

    @property
    def viewExtents(self):
        return self._viewExtents

    @viewExtents.setter
    def viewExtents(self, v):
        self.viewExtents_writes += 1
        self._viewExtents = v

    def getExtents(self):
        if self._ortho_ext is not None:
            return (True, self._ortho_ext[0], self._ortho_ext[1])
        return (False, 0.0, 0.0)

    def setExtents(self, w, h):
        self.setExtents_calls.append((w, h))
        self._ortho_ext = (w, h)
        return True


class _TrackedVP37:
    def __init__(self, cam):
        self._cam = cam
        self.assigned_types = []

    @property
    def camera(self):
        return self._cam

    @camera.setter
    def camera(self, c):
        self.assigned_types.append(c.cameraType)
        self._cam = c

    def fit(self):
        return True

    def refresh(self):
        return True

    def saveAsImageFile(self, path, w, h):
        pathlib.Path(path).write_bytes(b'\x89PNG\r\n\x1a\nFAKEPNG')
        return True


# 37a. UI ListControlDefinition reports Perspective with Ortho Faces while camera.cameraType lies (=1)
_cam37a = _BuggyFusionCam37(cam_type=1, persp_angle=0.61)
_vp37a = _TrackedVP37(_cam37a)
_list_items37 = _NS(
    count=3,
    item=lambda i: [
        _NS(name='Orthographic', isSelected=False),
        _NS(name='Perspective', isSelected=False),
        _NS(name='Perspective with Ortho Faces', isSelected=True),
    ][i],
)
_ui37a = _NS(
    commandDefinitions=_NS(
        itemById=lambda cid: _NS(id=cid, name='Camera', controlDefinition=_NS(listItems=_list_items37))
        if cid == 'ViewCameraCommand' else None
    ),
)
vt.capture_viewport(toolbox.ToolContext(_NS(activeViewport=_vp37a, userInterface=_ui37a), FF.design, {}),
                    {'views': ['iso', 'front']})
# During capture: pure Perspective (1) for iso, pure Orthographic (0) for flat front, then restored to mode 2!
assert _vp37a.assigned_types == [1, 0, 2], _vp37a.assigned_types
assert _cam37a.cameraType == 2 and abs(_cam37a.perspectiveAngle - 0.61) < 1e-9
assert _cam37a.viewExtents_writes == 0, 'must not write retired viewExtents on perspective camera'

# 37b. NavToolbar nested CheckBoxControlDefinition detection
_cam37b = _BuggyFusionCam37(cam_type=1, persp_angle=0.55)
_vp37b = _TrackedVP37(_cam37b)
_chk_ctrl37 = _NS(
    id='CameraPerspectiveWithOrthoFaces', name='Perspective with Ortho Faces',
    commandDefinition=_NS(id='CameraPerspectiveWithOrthoFaces', name='Perspective with Ortho Faces',
                          controlDefinition=_NS(isChecked=True, name='Perspective with Ortho Faces')),
)
_cam_dd37 = _NS(id='CameraDropDown', name='Camera', controls=_NS(count=1, item=lambda i: _chk_ctrl37))
_disp_dd37 = _NS(id='DisplaySettingsDropDown', name='Display Settings', controls=_NS(count=1, item=lambda i: _cam_dd37))
_nav37 = _NS(controls=_NS(count=1, item=lambda i: _disp_dd37))
_ui37b = _NS(commandDefinitions=_NS(itemById=lambda cid: None),
             toolbars=_NS(itemById=lambda tid: _nav37 if tid == 'NavToolbar' else None))
vt.capture_viewport(toolbox.ToolContext(_NS(activeViewport=_vp37b, userInterface=_ui37b), FF.design, {}),
                    {'views': ['top']})
assert _vp37b.assigned_types == [0, 2], _vp37b.assigned_types

# 37c. Orthographic camera preserves cameraType=0 and restores extents via setExtents()
_cam37c = _BuggyFusionCam37(cam_type=0, ortho_ext=(12.5, 9.0))
_vp37c = _TrackedVP37(_cam37c)
vt.capture_viewport(toolbox.ToolContext(_NS(activeViewport=_vp37c), FF.design, {}), {'views': ['iso']})
assert _vp37c.assigned_types and all(t == 0 for t in _vp37c.assigned_types), _vp37c.assigned_types
assert _cam37c.setExtents_calls[-1] == (12.5, 9.0) and len(_cam37c.setExtents_calls) == 2, _cam37c.setExtents_calls

# 37d. Corrupted tiny perspectiveAngle (Fusion ortho-face artifact) cannot explode eye distance to 100x
_cam37d = _BuggyFusionCam37(cam_type=1, persp_angle=0.06)  # ~3.4 deg artifact
_vp37d = _TrackedVP37(_cam37d)
vt.capture_viewport(toolbox.ToolContext(_NS(activeViewport=_vp37d), FF.design, {}), {'views': ['iso']})
assert abs(_cam37d.perspectiveAngle - math.radians(35.0)) < 1e-6, _cam37d.perspectiveAngle

# 37e. Fresh Camera.create() + Fusion mode-switch quirk: setExtents ignored on first Persp->Ortho assignment,
# honored on second assignment; untouched orig_cam restored on exit without creating a bare Camera.create()!
_orig_cam37e = _BuggyFusionCam37(cam_type=1, persp_angle=0.58)
_orig_cam37e.eye = _P(3.0, -4.0, 5.0)
class _ModeSwitchVP37:
    def __init__(self, cam):
        self._cam = cam
        self.live_extents = (1.0, 1.0)
        self.saved_extents = []
        self.restored_cam = None
    @property
    def camera(self):
        return self._cam
    @camera.setter
    def camera(self, c):
        prev_t = self._cam.cameraType
        self._cam = c
        # Simulate Fusion ignoring setExtents on the very first Persp->Ortho transition!
        if c.cameraType == 0 and prev_t == 0 and c._ortho_ext is not None:
            self.live_extents = c._ortho_ext
        elif c.cameraType == 0 and prev_t != 0:
            self.live_extents = (1.0, 1.0)  # ignored on transition!
        self.restored_cam = c
    def fit(self): return True
    def refresh(self): return True
    def saveAsImageFile(self, path, w, h):
        self.saved_extents.append((self._cam.cameraType, self.live_extents))
        pathlib.Path(path).write_bytes(b'\x89PNG\r\n\x1a\nFAKEPNG')
        return True

_vp37e = _ModeSwitchVP37(_orig_cam37e)
_saved_new_cam37 = vt._new_camera
vt._new_camera = lambda vp: (_BuggyFusionCam37(cam_type=1, persp_angle=0.52), True)
try:
    vt.capture_viewport(
        toolbox.ToolContext(_NS(activeViewport=_vp37e, userInterface=_ui37a), FF.design, {}),
        {'views': ['iso', 'back', 'right']},
    )
finally:
    vt._new_camera = _saved_new_cam37
# Shot 0 (iso): Perspective (1); Shot 1 (back): Orthographic (0) with REAL extents (NOT 1.0, 1.0!); Shot 2 (right): Ortho (0)
assert _vp37e.saved_extents[0][0] == 1
assert _vp37e.saved_extents[1][0] == 0 and _vp37e.saved_extents[1][1] != (1.0, 1.0), _vp37e.saved_extents
assert _vp37e.saved_extents[2][0] == 0 and _vp37e.saved_extents[2][1] != (1.0, 1.0), _vp37e.saved_extents
# Restored exact untouched orig_cam object with cameraType=2 and original eye (3, -4, 5)
assert _vp37e.restored_cam is _orig_cam37e and _orig_cam37e.cameraType == 2
assert (_orig_cam37e.eye.x, _orig_cam37e.eye.y, _orig_cam37e.eye.z) == (3.0, -4.0, 5.0)

# ── 38. Stale user parameter cleanup across dependency chains (RuntimeError & isDeletable retry) ──
class _DepParam38:
    def __init__(self, store, name, deps=(), locked=False, use_is_deletable=False):
        self._store = store
        self.name = name
        self._deps = set(deps)  # names of parameters that reference `self`
        self._locked = locked
        self._use_is_deletable = use_is_deletable

    def _has_live_dependents(self):
        return self._locked or any(d in self._store for d in self._deps)

    @property
    def isDeletable(self):
        if self._use_is_deletable:
            return not self._has_live_dependents()
        return True  # simulate Fusion where isDeletable isn't checked and deleteMe() raises RuntimeError

    def deleteMe(self):
        if self._has_live_dependents():
            raise RuntimeError(f'3 : parameter {self.name} is referenced by another parameter')
        self._store.pop(self.name, None)
        return True


_pstore38 = {}
_pstore38['a'] = _DepParam38(_pstore38, 'a', deps=('b',))
_pstore38['b'] = _DepParam38(_pstore38, 'b', deps=('c',), use_is_deletable=True)
_pstore38['c'] = _DepParam38(_pstore38, 'c', deps=())
_pstore38['manual_ref'] = _DepParam38(_pstore38, 'manual_ref', locked=True)
_pstore38['keep_me'] = _DepParam38(_pstore38, 'keep_me')
_des38 = _NS(userParameters=_NS(itemByName=lambda n: _pstore38.get(n)))

# Pass in worst-case order ['c', 'b', 'a', 'manual_ref'] so reversed() hits 'a' before 'b' before 'c'!
_del_n38 = dsl_mod.delete_user_params(_des38, ['c', 'b', 'a', 'manual_ref'])
assert _del_n38 == 3, _del_n38
assert set(_pstore38.keys()) == {'manual_ref', 'keep_me'}, set(_pstore38.keys())

# 38b. apply_delta cleans up both removed DSL params and orphaned prev['param_map'] entries
_pstore38b = {}
_pstore38b['kept'] = _DepParam38(_pstore38b, 'kept')
_pstore38b['old_base'] = _DepParam38(_pstore38b, 'old_base', deps=('old_derived',))
_pstore38b['old_derived'] = _DepParam38(_pstore38b, 'old_derived', deps=())
_pstore38b['orphan_v1'] = _DepParam38(_pstore38b, 'orphan_v1')
for _p38b in _pstore38b.values():
    _p38b.expression = '10 mm'
    _p38b.unit = 'mm'
_sk38b = _NS(entityToken='tok_sk38b', isValid=True, healthState=0)
_tl38b = _NS(count=1, markerPosition=1, item=lambda i: _NS(isGroup=False, entity=_sk38b),
             timelineGroups=_NS(count=0, item=lambda i: None), moveToEnd=lambda: None)
_des38b = _NS(
    designType=0,
    rootComponent=_NS(bRepBodies=_Coll([])),
    timeline=_tl38b,
    userParameters=_NS(count=len(_pstore38b), itemByName=lambda n: _pstore38b.get(n)),
    unitsManager=_NS(evaluateExpression=lambda e, u='mm': 1.0, isValidExpression=lambda e, u='mm': True),
    findEntityByToken=lambda tok: [_sk38b] if tok == 'tok_sk38b' else [],
)
_step38b = [{'op': 'sketch', 'id': 's1', 'plane': 'xy', 'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'kept'}]}]
_old38b = {'name': 'p38', 'parameters': {'kept': '10 mm', 'old_base': '5 mm', 'old_derived': 'old_base * 2'}, 'timeline': list(_step38b)}
_new38b = {'name': 'p38', 'parameters': {'kept': '12 mm'}, 'timeline': list(_step38b)}
_prev38b = {
    'n': 2, 'dsl': _old38b, 'group_name': None,
    'param_map': {'kept': 'kept', 'old_base': 'old_base', 'old_derived': 'old_derived', 'ghost': 'orphan_v1'},
    'manifest': {
        'root_steps': [{'tokens': ['tok_sk38b'], 'primary_token': 'tok_sk38b', 'step_id': 's1', 'is_sketch': True}],
        'components': {}, 'joints_group': None, 'joint_tokens': [],
    },
}
_saved_adsk38b = {k: sys.modules.get(k) for k in ('adsk', 'adsk.core', 'adsk.fusion')}
try:
    _m_c38b = types.ModuleType('adsk.core')
    _m_f38b = types.ModuleType('adsk.fusion')
    _m_f38b.DesignTypes = _NS(ParametricDesignType=0)
    _m_f38b.FeatureOperations = _NS(NewBodyFeatureOperation=0, JoinFeatureOperation=1, CutFeatureOperation=2, IntersectFeatureOperation=3)
    _m_f38b.FeatureHealthStates = _NS(HealthyFeatureHealthState=0, WarningFeatureHealthState=1, ErrorFeatureHealthState=2)
    _m_a38b = types.ModuleType('adsk')
    _m_a38b.core, _m_a38b.fusion = _m_c38b, _m_f38b
    sys.modules['adsk'], sys.modules['adsk.core'], sys.modules['adsk.fusion'] = _m_a38b, _m_c38b, _m_f38b
    _res38b = dsl_mod.apply_delta(_des38b, _prev38b, _new38b, group_name=None)
    assert set(_pstore38b.keys()) == {'kept'} and _pstore38b['kept'].expression == '12 mm', set(_pstore38b.keys())
    assert _res38b['param_map'] == {'kept': 'kept'}
finally:
    for _k, _v in _saved_adsk38b.items():
        if _v is None:
            sys.modules.pop(_k, None)
        else:
            sys.modules[_k] = _v

# ── 39. Aspect-aware automatic bbox autofit & optional focus framing ──
# 39a. Off-origin tall part (like MiniCNC-Laser: X=-4..4, Y=-4..4, Z=-3..11 cm) across iso/front/right/top
_laser_b39 = _NS(name='LaserBody', isVisible=True, boundingBox=_NS(minPoint=_P(-4, -4, -3), maxPoint=_P(4, 4, 11)))
_sw_occ39 = _NS(
    name='z_endstop_h:1', fullPathName='z_endstop_h:1', isVisible=True,
    component=_NS(name='Sub-Mini Microswitch'),
    boundingBox=_NS(minPoint=_P(-2.3, -4.2, 19.3), maxPoint=_P(-1.1, -3.6, 20.6)),
)
_frame_occ39 = _NS(
    name='FrameColumn:1', fullPathName='FrameColumn:1', isVisible=True,
    component=_NS(name='FrameColumn'),
    boundingBox=_NS(minPoint=_P(-6, -12, 0), maxPoint=_P(6, 5, 30.1)),
)
_des39_laser = _NS(rootComponent=_NS(bRepBodies=_Coll([_laser_b39]), allOccurrences=_Coll([])))
_des39_asm = _NS(rootComponent=_NS(bRepBodies=_Coll([]), allOccurrences=_Coll([_frame_occ39, _sw_occ39])))

_snaps39 = []
class _CapVP39(_TrackedVP37):
    def saveAsImageFile(self, path, w, h):
        c = self.camera
        _snaps39.append((
            (c.target.x, c.target.y, c.target.z),
            (c.eye.x, c.eye.y, c.eye.z),
            (c.upVector.x, c.upVector.y, c.upVector.z),
            w, h,
        ))
        return super().saveAsImageFile(path, w, h)

_cam39 = _BuggyFusionCam37(cam_type=2, persp_angle=math.radians(35.0))
_vp39 = _CapVP39(_cam39)
vt.capture_viewport(
    toolbox.ToolContext(_NS(activeViewport=_vp39), _des39_laser, {}),
    {'views': ['iso', 'front', 'right', 'top'], 'width': 800, 'height': 600},
)
assert len(_snaps39) == 4
for _tgt39, _eye39, _up39, _w39, _h39 in _snaps39:
    # Target centered on laser bbox center (0, 0, 4.0) — NOT stuck at (0, 0, 0)!
    assert tuple(round(v, 3) for v in _tgt39) == (0.0, 0.0, 4.0), _tgt39
    # Every corner of the 3D box must project strictly inside the 800x600 frustum (|ndc_x| < 1, |ndc_y| < 1)
    _ex, _ey, _ez = _eye39[0] - _tgt39[0], _eye39[1] - _tgt39[1], _eye39[2] - _tgt39[2]
    _dist39 = math.sqrt(_ex * _ex + _ey * _ey + _ez * _ez)
    _e39 = (_ex / _dist39, _ey / _dist39, _ez / _dist39)
    _u39 = _up39
    _r39 = (_u39[1] * _e39[2] - _u39[2] * _e39[1], _u39[2] * _e39[0] - _u39[0] * _e39[2], _u39[0] * _e39[1] - _u39[1] * _e39[0])
    _tan39 = math.tan(math.radians(35.0) / 2.0)
    _asp39 = _w39 / _h39
    for _px in (-4.0, 4.0):
        for _py in (-4.0, 4.0):
            for _pz in (-3.0, 11.0):
                _vx, _vy, _vz = _px - _tgt39[0], _py - _tgt39[1], _pz - _tgt39[2]
                _cx_k = _vx * _r39[0] + _vy * _r39[1] + _vz * _r39[2]
                _cy_k = _vx * _u39[0] + _vy * _u39[1] + _vz * _u39[2]
                _cz_k = _vx * _e39[0] + _vy * _e39[1] + _vz * _e39[2]
                _depth = _dist39 - _cz_k
                assert _depth > 0.5, f'camera too close or inside part: depth={_depth}'
                assert abs(_cy_k) / (_depth * _tan39) < 0.92, 'vertical corner clipped'
                assert abs(_cx_k) / (_depth * _tan39 * _asp39) < 0.92, 'horizontal corner clipped'
# Top view eye sits well above Z=11 cm top face!
assert _snaps39[3][1][2] > 20.0, _snaps39[3][1]

# 39b. Wide part in narrow 4:3 image (orthographic mode) sets extents covering full width with padding
_wide_b39 = _NS(name='WideStage', isVisible=True, boundingBox=_NS(minPoint=_P(-15, -2, 0), maxPoint=_P(15, 2, 3)))  # 30cm wide x 3cm tall
_des39_wide = _NS(rootComponent=_NS(bRepBodies=_Coll([_wide_b39]), allOccurrences=_Coll([])))
_cam39_o = _BuggyFusionCam37(cam_type=0, ortho_ext=(10.0, 10.0))
_vp39_o = _CapVP39(_cam39_o)
vt.capture_viewport(toolbox.ToolContext(_NS(activeViewport=_vp39_o), _des39_wide, {}), {'views': ['front'], 'width': 800, 'height': 600})
assert _cam39_o.setExtents_calls[0][0] >= 30.0 * 1.14, _cam39_o.setExtents_calls  # full 30 cm width + ~15% pad!

# 39c. Optional focus zooms tightly onto a small sub-component on a 301 mm assembly
_snaps39.clear()
_cam39_f = _BuggyFusionCam37(cam_type=2, persp_angle=math.radians(35.0))
_vp39_f = _CapVP39(_cam39_f)
_fres39 = vt.capture_viewport(
    toolbox.ToolContext(_NS(activeViewport=_vp39_f), _des39_asm, {}),
    {'views': ['back'], 'focus': 'z_endstop_h'},
)
assert _fres39['focus'] == 'z_endstop_h'
_ftgt39, _feye39 = _snaps39[0][0], _snaps39[0][1]
assert abs(_ftgt39[0] - (-1.7)) < 1e-6 and abs(_ftgt39[2] - 19.95) < 1e-6, _ftgt39
# Tight ortho extents (<2 cm tall for 1.3 cm switch vs >34 cm for full 30.1 cm frame!)
assert _cam39_f.setExtents_calls and _cam39_f.setExtents_calls[0][1] < 2.0, _cam39_f.setExtents_calls

# 39d. Explicit mm region focus & unknown focus error
_snaps39.clear()
vt.capture_viewport(
    toolbox.ToolContext(_NS(activeViewport=_vp39_f), _des39_asm, {}),
    {'views': ['iso'], 'focus': {'center': [-17, -40, 200], 'radius': 15}},
)
assert tuple(round(v, 3) for v in _snaps39[0][0]) == (-1.7, -4.0, 20.0), _snaps39[0][0]
try:
    vt.capture_viewport(toolbox.ToolContext(_NS(activeViewport=_vp39_f), _des39_asm, {}), {'views': ['iso'], 'focus': 'nonexistent_part'})
except toolbox.ToolError as _fe39:
    assert 'did not match' in str(_fe39)
else:
    raise AssertionError('expected ToolError for nonexistent focus target')

# ── 40. Save-stability in apply_delta: parent joints deleted BEFORE occurrences + healthState guard ──
_saved_adsk40 = {k: sys.modules.get(k) for k in ('adsk', 'adsk.core', 'adsk.fusion')}
try:
    _core40 = types.ModuleType('adsk.core')
    _fusion40 = types.ModuleType('adsk.fusion')
    _fusion40.FeatureHealthStates = _NS(HealthyFeatureHealthState=0, WarningFeatureHealthState=1, ErrorFeatureHealthState=2)
    _fusion40.DesignTypes = _NS(ParametricDesignType=0)
    _fusion40.FeatureOperations = _NS(NewBodyFeatureOperation=0, JoinFeatureOperation=1, CutFeatureOperation=2, IntersectFeatureOperation=3)
    _fusion40.ExtentDirections = _NS(PositiveExtentDirection=0, NegativeExtentDirection=1)
    _adsk40 = types.ModuleType('adsk')
    _adsk40.core, _adsk40.fusion = _core40, _fusion40
    sys.modules['adsk'], sys.modules['adsk.core'], sys.modules['adsk.fusion'] = _adsk40, _core40, _fusion40

    # Verify _has_structural_occ_change triggers pre-deletion of parent joints before component removal
    _del_order40 = []
    class _TrackedEnt40:
        def __init__(self, tok, kind, health=0):
            self.entityToken = tok
            self.kind = kind
            self.name = tok
            self.healthState = health
            self.isValid = True
        def deleteMe(self, *a):
            _del_order40.append((self.kind, self.entityToken))
            self.isValid = False
            return True

    _ent_map40 = {}
    def _reg40(tok, kind, health=0):
        e = _TrackedEnt40(tok, kind, health)
        _ent_map40[tok] = e
        return e

    _e_occ_a = _reg40('occ_a', 'Occurrence')
    _e_occ_b = _reg40('occ_b', 'Occurrence')
    _e_comp_a = _reg40('comp_a', 'Component')
    _e_comp_b = _reg40('comp_b', 'Component')
    _e_occ_a.component = _e_comp_a
    _e_occ_b.component = _e_comp_b
    _e_comp_a.bRepBodies = _Coll([])
    _e_comp_b.bRepBodies = _Coll([])
    _e_rg = _reg40('rg_1', 'RigidGroup')
    _e_sk_a = _reg40('sk_a', 'Sketch')
    _e_ext_a = _reg40('ext_a', 'Extrude')
    _tl_items40 = [_NS(isGroup=False, entity=e) for e in (_e_occ_a, _e_sk_a, _e_ext_a, _e_occ_b, _e_rg)]
    _tl40 = _NS(
        count=len(_tl_items40), markerPosition=len(_tl_items40),
        item=lambda i: _tl_items40[i],
        timelineGroups=_NS(count=0, item=lambda i: None, add=lambda a, b: _NS(name='')),
        moveToEnd=lambda: None,
    )
    _root40 = _NS(
        xYConstructionPlane=_NS(name='XY'), xZConstructionPlane=_NS(name='XZ'), yZConstructionPlane=_NS(name='YZ'),
        xConstructionAxis=_NS(name='X'), yConstructionAxis=_NS(name='Y'), zConstructionAxis=_NS(name='Z'),
        bRepBodies=_Coll([]), occurrences=_Coll([_e_occ_a, _e_occ_b]),
        rigidGroups=_NS(createInput=lambda *a: _NS(), add=lambda *a: _reg40('rg_new', 'RigidGroup')),
    )
    _des40 = _NS(
        designType=0, rootComponent=_root40, timeline=_tl40,
        userParameters=_NS(count=0, itemByName=lambda n: None),
        unitsManager=_NS(evaluateExpression=lambda e, u='mm': 1.0, isValidExpression=lambda e, u='mm': True),
        findEntityByToken=lambda tok: [_ent_map40[tok]] if tok in _ent_map40 and _ent_map40[tok].isValid else [],
    )
    _box40 = [
        {'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'center_rectangle', 'center': [0, 0], 'width': '10 mm', 'height': '10 mm'}]},
        {'op': 'extrude', 'id': 'e', 'sketch': 's', 'distance': '10 mm', 'mode': 'new_body'},
    ]
    _old40 = {
        'name': 'asm40', 'parameters': {}, 'timeline': [],
        'components': [
            {'id': 'a', 'name': 'A', 'timeline': list(_box40)},
            {'id': 'b', 'name': 'B', 'timeline': list(_box40)},
        ],
        'instances': [{'id': 'a1', 'component': 'a'}, {'id': 'b1', 'component': 'b'}],
        'joints': [{'id': 'rg', 'type': 'rigid_group', 'parts': ['a1', 'b1']}],
    }
    _new40 = {
        'name': 'asm40', 'parameters': {}, 'timeline': [],
        'components': [{'id': 'a', 'name': 'A', 'timeline': list(_box40)}],
        'instances': [{'id': 'a1', 'component': 'a'}],
        'joints': [],
    }
    _prev40 = {
        'n': 1, 'dsl': _old40, 'group_name': 'VS v1', 'param_map': {},
        'manifest': {
            'root_steps': [],
            'components': {
                'a': {'comp_token': 'comp_a', 'group_name': None, 'occ_tokens': ['occ_a'], 'occ_count': 1,
                      'steps': [{'tokens': ['sk_a'], 'primary_token': 'sk_a', 'step_id': 's', 'is_sketch': True},
                                {'tokens': ['ext_a'], 'primary_token': 'ext_a', 'step_id': 'e', 'is_sketch': False}],
                      'has_sub': False, 'sub_occ_tree': {}},
                'b': {'comp_token': 'comp_b', 'group_name': None, 'occ_tokens': ['occ_b'], 'occ_count': 1,
                      'steps': [], 'has_sub': False, 'sub_occ_tree': {}},
            },
            'joints_group': None, 'joint_tokens': ['rg_1'],
        },
    }
    dsl_mod.apply_delta(_des40, _prev40, _new40, group_name='VS v2')
    # RigidGroup MUST be deleted BEFORE removed component Occurrence!
    assert _del_order40 == [('RigidGroup', 'rg_1'), ('Occurrence', 'occ_b')], _del_order40

    # Post-delta health check must raise DeltaFallback if any timeline entity is in ErrorFeatureHealthState (2)
    _e_ext_a.healthState = 2
    _e_occ_b.isValid = True
    _e_rg.isValid = True
    try:
        dsl_mod.apply_delta(_des40, _prev40, _new40, group_name='VS v3')
    except dsl_mod.DeltaFallback as _hf:
        assert 'error state' in str(_hf)
    else:
        raise AssertionError('expected DeltaFallback on ErrorFeatureHealthState')

    # 40b. Nested sub-assembly grandchild removal deletes TOP-LEVEL RigidGroup BEFORE deleting grandchild!
    _del_order40.clear()
    _e_ext_a.healthState = 0
    _e_sub_occ = _reg40('sub_occ', 'Occurrence')
    _e_sub_comp = _reg40('sub_comp', 'Component')
    _e_sub_occ.component = _e_sub_comp
    _e_gc1 = _reg40('gc1_occ', 'Occurrence')
    _e_gc1_c = _reg40('gc1_comp', 'Component')
    _e_gc1.component = _e_gc1_c
    _e_gc1_c.bRepBodies = _Coll([])
    _e_gc2 = _reg40('gc2_occ', 'Occurrence')
    _e_gc2_c = _reg40('gc2_comp', 'Component')
    _e_gc2.component = _e_gc2_c
    _e_gc2_c.bRepBodies = _Coll([])
    _e_sub_comp.bRepBodies = _Coll([])
    _e_sub_comp.occurrences = _Coll([_e_gc1, _e_gc2])
    _e_top_rg = _reg40('top_rg', 'RigidGroup')
    _e_sub_sk = _reg40('gc1_sk', 'Sketch')
    _e_sub_ex = _reg40('gc1_ex', 'Extrude')
    _tl_items40b = [_NS(isGroup=False, entity=e) for e in (_e_sub_occ, _e_gc1, _e_sub_sk, _e_sub_ex, _e_gc2, _e_top_rg)]
    _tl40b = _NS(
        count=len(_tl_items40b), markerPosition=len(_tl_items40b),
        item=lambda i: _tl_items40b[i],
        timelineGroups=_NS(count=0, item=lambda i: None, add=lambda a, b: _NS(name='')),
        moveToEnd=lambda: None,
    )
    _des40b = _NS(
        designType=0,
        rootComponent=_NS(
            xYConstructionPlane=_NS(name='XY'), xZConstructionPlane=_NS(name='XZ'), yZConstructionPlane=_NS(name='YZ'),
            xConstructionAxis=_NS(name='X'), yConstructionAxis=_NS(name='Y'), zConstructionAxis=_NS(name='Z'),
            bRepBodies=_Coll([]), occurrences=_Coll([_e_sub_occ]),
            rigidGroups=_NS(createInput=lambda *a: _NS(), add=lambda *a: _reg40('top_rg_new', 'RigidGroup')),
        ),
        timeline=_tl40b,
        userParameters=_NS(count=0, itemByName=lambda n: None),
        unitsManager=_NS(evaluateExpression=lambda e, u='mm': 1.0, isValidExpression=lambda e, u='mm': True),
        findEntityByToken=lambda tok: [_ent_map40[tok]] if tok in _ent_map40 and _ent_map40[tok].isValid else [],
    )
    _old40b = {
        'name': 'nested40', 'parameters': {}, 'timeline': [],
        'components': [{
            'id': 'sub', 'name': 'Sub',
            'components': [
                {'id': 'gc1', 'name': 'GC1', 'timeline': list(_box40)},
                {'id': 'gc2', 'name': 'GC2', 'timeline': list(_box40)},
            ],
            'instances': [{'id': 'g1', 'component': 'gc1'}, {'id': 'g2', 'component': 'gc2'}],
        }],
        'instances': [{'id': 's1', 'component': 'sub'}],
        'joints': [{'id': 'top_lock', 'type': 'rigid_group', 'parts': ['s1/g1', 's1/g2']}],
    }
    _new40b = {
        'name': 'nested40', 'parameters': {}, 'timeline': [],
        'components': [{
            'id': 'sub', 'name': 'Sub',
            'components': [{'id': 'gc1', 'name': 'GC1', 'timeline': list(_box40)}],
            'instances': [{'id': 'g1', 'component': 'gc1'}],
        }],
        'instances': [{'id': 's1', 'component': 'sub'}],
        'joints': [],
    }
    _prev40b = {
        'n': 1, 'dsl': _old40b, 'group_name': 'VS v1', 'param_map': {},
        'manifest': {
            'root_steps': [],
            'components': {
                'sub': {
                    'comp_token': 'sub_comp', 'group_name': None, 'occ_tokens': ['sub_occ'], 'occ_count': 1,
                    'steps': [], 'has_sub': True, 'sub_occ_tree': {'g1': ('gc1_occ', {}), 'g2': ('gc2_occ', {})},
                    'sub_manifest': {
                        'components': {
                            'gc1': {'comp_token': 'gc1_comp', 'group_name': None, 'occ_tokens': ['gc1_occ'], 'occ_count': 1,
                                    'steps': [{'tokens': ['gc1_sk'], 'primary_token': 'gc1_sk', 'step_id': 's', 'is_sketch': True},
                                              {'tokens': ['gc1_ex'], 'primary_token': 'gc1_ex', 'step_id': 'e', 'is_sketch': False}],
                                    'has_sub': False, 'sub_occ_tree': {}},
                            'gc2': {'comp_token': 'gc2_comp', 'group_name': None, 'occ_tokens': ['gc2_occ'], 'occ_count': 1,
                                    'steps': [], 'has_sub': False, 'sub_occ_tree': {}},
                        },
                        'joint_tokens': [],
                    },
                },
            },
            'joints_group': None, 'joint_tokens': ['top_rg'],
        },
    }
    dsl_mod.apply_delta(_des40b, _prev40b, _new40b, group_name='VS v2')
    assert _del_order40 == [('RigidGroup', 'top_rg'), ('Occurrence', 'gc2_occ')], _del_order40

    # 40c. _delta_timeline rolls markerPosition to max(tail_idxs)+1 BEFORE deleting tail_tokens
    _marker_at_del40 = []
    class _RollTL40:
        def __init__(self, items):
            self._items = list(items)
            self.markerPosition = len(items)
            self.timelineGroups = _NS(count=0, item=lambda i: None, add=lambda a, b: _NS(name=''))
        @property
        def count(self): return len(self._items)
        def item(self, i): return self._items[i]
        def moveToEnd(self): self.markerPosition = len(self._items)

    _r_sk = _reg40('r_sk', 'Sketch')
    _r_ex1 = _reg40('r_ex1', 'Extrude')
    _r_down = _reg40('r_down', 'RigidGroup')
    _rtl40 = _RollTL40([_NS(isGroup=False, entity=e) for e in (_r_sk, _r_ex1, _r_down)])
    _orig_del40 = _r_ex1.deleteMe
    def _spy_del_ex1(*a):
        _marker_at_del40.append(_rtl40.markerPosition)
        return _orig_del40(*a)
    _r_ex1.deleteMe = _spy_del_ex1
    _rdes40 = _NS(
        designType=0,
        rootComponent=_NS(
            xYConstructionPlane=_NS(name='XY'), xZConstructionPlane=_NS(name='XZ'), yZConstructionPlane=_NS(name='YZ'),
            xConstructionAxis=_NS(name='X'), yConstructionAxis=_NS(name='Y'), zConstructionAxis=_NS(name='Z'),
            bRepBodies=_Coll([]),
        ),
        timeline=_rtl40,
        userParameters=_NS(count=0, itemByName=lambda n: None),
        unitsManager=_NS(evaluateExpression=lambda e, u='mm': 1.0, isValidExpression=lambda e, u='mm': True),
        findEntityByToken=lambda tok: [_ent_map40[tok]] if tok in _ent_map40 and _ent_map40[tok].isValid else [],
    )
    _old40c = {'name': 'roll40', 'parameters': {}, 'timeline': list(_box40)}
    _new40c = {'name': 'roll40', 'parameters': {}, 'timeline': [_box40[0]]}
    _prev40c = {
        'n': 1, 'dsl': _old40c, 'group_name': None, 'param_map': {},
        'manifest': {
            'root_steps': [
                {'tokens': ['r_sk'], 'primary_token': 'r_sk', 'step_id': 's', 'is_sketch': True},
                {'tokens': ['r_ex1'], 'primary_token': 'r_ex1', 'step_id': 'e', 'is_sketch': False},
            ],
            'components': {}, 'joints_group': None, 'joint_tokens': [],
        },
    }
    dsl_mod.apply_delta(_rdes40, _prev40c, _new40c, group_name=None)
    # Marker was rolled back to index 2 (just past r_ex1 at idx 1, BEFORE downstream r_down at idx 2) during delete!
    assert _marker_at_del40 == [2], _marker_at_del40
    assert _rtl40.markerPosition == 3

    # 40d. Plugin-boundary required_live_sketches(): core backs up k without hardcoding 'profiles'/'project'
    assert features.get_feature('extrude').required_live_sketches({'op': 'extrude', 'sketch': 'm', 'profiles': 'boss'}) == {'m'}
    assert features.get_feature('extrude').required_live_sketches({'op': 'extrude', 'sketch': 'm', 'profiles': 'all'}) == set()
    assert features.get_feature('revolve').required_live_sketches({'op': 'revolve', 'sketch': 'm', 'profiles': ['a', 'b']}) == {'m'}
    assert features.get_feature('loft').required_live_sketches({'op': 'loft', 'sketches': ['m1', 'm2'], 'profiles': ['all', 'p2']}) == {'m2'}
    assert features.get_feature('sketch').required_live_sketches({
        'op': 'sketch', 'id': 's2', 'plane': 'xy',
        'entities': [{'type': 'project', 'sketch': 'm', 'entity': 'h1'}],
    }) == {'m'}
    assert features.get_feature('sketch').required_live_sketches({
        'op': 'sketch', 'id': 's2', 'plane': 'xy',
        'entities': [{'type': 'project', 'sketch': 'm'}],
    }) == set()
finally:
    for _k, _v in _saved_adsk40.items():
        if _v is None:
            sys.modules.pop(_k, None)
        else:
            sys.modules[_k] = _v

# ── 41 & 42. Multi-profile master sketches (`profiles`) & `project` sketch entity ──
_mp_valid41 = {
    'name': 'master_sk_and_project',
    'parameters': {'w': '80 mm', 'h': '50 mm', 't': '6 mm', 'boss_h': '8 mm'},
    'timeline': [
        {
            'op': 'sketch', 'id': 'master', 'plane': 'xy',
            'entities': [
                {'type': 'center_rectangle', 'id': 'outer', 'center': [0, 0], 'width': 'w', 'height': 'h'},
                {'type': 'center_rectangle', 'id': 'boss', 'center': [0, 0], 'width': '24 mm', 'height': '16 mm'},
                {'type': 'circle', 'id': 'h1', 'center': [-30, 0], 'diameter': '5 mm'},
                {'type': 'circle', 'id': 'h2', 'center': [30, 0], 'diameter': '5 mm'},
            ],
        },
        {'op': 'extrude', 'id': 'plate', 'sketch': 'master', 'profiles': {'within': 'outer', 'exclude': ['h1', 'h2']}, 'distance': 't', 'mode': 'new_body'},
        {'op': 'extrude', 'id': 'boss_ext', 'sketch': 'master', 'profiles': 'boss', 'from_offset': 't', 'distance': 'boss_h', 'mode': 'join'},
        {'op': 'extrude', 'id': 'cbore', 'sketch': 'master', 'profiles': ['h1', 'h2'], 'from_offset': 't - 2 mm', 'distance': '2 mm', 'mode': 'cut'},
        {'op': 'extrude', 'id': 'at_test', 'sketch': 'master', 'profiles': {'at': [0, 0]}, 'distance': '1 mm', 'mode': 'join'},
        {
            'op': 'sketch', 'id': 'proj_sk', 'plane': {'feature': 'boss_ext', 'faces': 'end'},
            'entities': [
                {'type': 'project', 'id': 'p_face', 'faces': {'feature': 'boss_ext', 'faces': 'end'}},
                {'type': 'project', 'id': 'p_holes', 'sketch': 'master', 'entity': 'h1', 'construction': True},
                {'type': 'project', 'id': 'p_sil', 'body': True, 'construction': True, 'linked': False},
                {'type': 'project', 'id': 'p_cut', 'cut_edges': True, 'construction': True},
                {'type': 'circle', 'id': 'c_new', 'center': [0, 0], 'diameter': '6 mm'},
            ],
        },
        {'op': 'extrude', 'id': 'lip', 'sketch': 'proj_sk', 'profiles': 'p_face', 'distance': '2 mm', 'mode': 'join'},
    ],
}
dsl_mod.validate(_mp_valid41)

# Invalid profile & project specs must fail cleanly
for _bad41, _msg41 in [
    ([{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'circle', 'id': 'c1', 'center': [0, 0], 'diameter': '5 mm'}]},
      {'op': 'extrude', 'sketch': 's', 'profiles': 'missing_id', 'distance': '5 mm', 'mode': 'new_body'}], 'unknown sketch entity'),
    ([{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'circle', 'id': 'c1', 'center': [0, 0], 'diameter': '5 mm'}]},
      {'op': 'extrude', 'sketch': 's', 'profiles': {'exclude': 'c1'}, 'distance': '5 mm', 'mode': 'new_body'}], 'at least one of'),
    ([{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'project', 'faces': 'top', 'edges': 'top'}]}], 'exactly one'),
    ([{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'project', 'faces': 'top', 'entity': 'x'}]}], 'only valid with project.sketch'),
    ([{'op': 'sketch', 'id': 's', 'plane': 'xy', 'entities': [{'type': 'project', 'sketch': 'no_such_sk'}]}], 'unknown sketch'),
]:
    try:
        dsl_mod.validate({'parameters': {}, 'timeline': _bad41})
    except ValueError as _e41:
        assert _msg41 in str(_e41), f'expected {_msg41!r} in {_e41}'
    else:
        raise AssertionError(f'expected ValueError containing {_msg41!r}')

# Mock Fusion execution of multi-profile selection + project2 / projectCutEdges
_saved_adsk41 = {k: sys.modules.get(k) for k in ('adsk', 'adsk.core', 'adsk.fusion')}
try:
    class _Col41:
        def __init__(self, items=()):
            self._items = list(items)
        @staticmethod
        def create(): return _Col41()
        def add(self, x): self._items.append(x)
        @property
        def count(self): return len(self._items)
        def item(self, i): return self._items[i]

    _core41 = types.ModuleType('adsk.core')
    _core41.ObjectCollection = _Col41
    _core41.Point3D = _NS(create=lambda x=0, y=0, z=0: _P(x, y, z))
    _core41.SurfaceTypes = _NS(PlaneSurfaceType=0, CylinderSurfaceType=1, ConeSurfaceType=2, SphereSurfaceType=3, TorusSurfaceType=4, NurbsSurfaceType=7)
    _fusion41 = types.ModuleType('adsk.fusion')
    _adsk41 = types.ModuleType('adsk')
    _adsk41.core, _adsk41.fusion = _core41, _fusion41
    sys.modules['adsk'], sys.modules['adsk.core'], sys.modules['adsk.fusion'] = _adsk41, _core41, _fusion41

    def _mk_prof41(name, outer_curves, bb_xy, area):
        lp = _NS(isOuter=True, profileCurves=_Col41([_NS(sketchEntity=c) for c in outer_curves]))
        return _NS(
            name=name, entityToken=f'tok_{name}',
            profileLoops=_Col41([lp]),
            boundingBox=_NS(minPoint=_P(bb_xy[0], bb_xy[1], 0), maxPoint=_P(bb_xy[2], bb_xy[3], 0)),
            areaProperties=lambda: _NS(area=area),
        )

    _c_outer = [_NS(entityToken='co1'), _NS(entityToken='co2')]
    _c_boss = [_NS(entityToken='cb1'), _NS(entityToken='cb2')]
    _c_h1 = _NS(entityToken='ch1')
    _c_h2 = _NS(entityToken='ch2')
    _p_outer = _mk_prof41('outer', _c_outer, (-4, -2.5, 4, 2.5), 35.0)
    _p_boss = _mk_prof41('boss', _c_boss, (-1.2, -0.8, 1.2, 0.8), 3.84)
    _p_h1 = _mk_prof41('h1', [_c_h1], (-3.25, -0.25, -2.75, 0.25), 0.2)
    _p_h2 = _mk_prof41('h2', [_c_h2], (2.75, -0.25, 3.25, 0.25), 0.2)
    _sk41 = _NS(profiles=_Col41([_p_outer, _p_boss, _p_h1, _p_h2]))
    _ctx41 = _NS(
        sketch_entities={'master': {'outer': _c_outer, 'boss': _c_boss, 'h1': _c_h1, 'h2': _c_h2}},
        sketch_pt_fns={'master': lambda a, b: _P(a, b, 0)},
        cm=lambda v: float(str(v).replace('mm', '').strip()) / 10.0,
    )
    _sel_names = lambda sel: [p.name for p in dsl_mod.features._helpers.select_profiles(_sk41, sel, 'master', _ctx41)._items]
    assert _sel_names('all') == ['outer', 'boss', 'h1', 'h2']
    assert _sel_names('boss') == ['boss']
    assert _sel_names(['h1', 'h2']) == ['h1', 'h2']
    assert _sel_names({'within': 'outer', 'exclude': ['h1', 'h2']}) == ['outer', 'boss']
    assert _sel_names({'at': [0, 0]}) == ['boss']  # tightest containing profile at origin!
    assert _sel_names('largest') == ['outer']
    assert _sel_names('smallest') == ['h1']

    # Project entity execution: project2 (linked + construction) & projectCutEdges
    _proj_calls41 = []
    _proj_sk41 = _NS(
        project2=lambda ents, linked: (_proj_calls41.append(('project2', len(ents), linked)), [_NS(isConstruction=False, entityToken='pc1'), _NS(isConstruction=False, entityToken='pc2')])[1],
        projectCutEdges=lambda b: (_proj_calls41.append(('cut_edges', b.name)), [_NS(isConstruction=False, entityToken='pce1')])[1],
    )
    _b41 = _NS(name='MainBody', faces=_Col41([_NS(geometry=_NS(surfaceType=0, normal=_P(0, 0, 1)), pointOnFace=_P(0, 0, 1), boundingBox=_NS(minPoint=_P(-1, -1, 1), maxPoint=_P(1, 1, 1)))]))
    _bctx41 = _NS(root=_NS(bRepBodies=_Col41([_b41])), sketches={'master': _sk41}, features={}, sketch_entities=_ctx41.sketch_entities)
    _emap41 = {}
    dsl_mod.features.entities.draw(_proj_sk41, {'type': 'project', 'id': 'p_top', 'faces': 'top', 'construction': True}, lambda x: str(x), _ctx41.cm, lambda a, b: _P(a, b, 0), _emap41, build_ctx=_bctx41)
    assert _proj_calls41[-1] == ('project2', 1, True)
    assert len(_emap41['p_top']) == 2 and all(c.isConstruction is True for c in _emap41['p_top'])
    dsl_mod.features.entities.draw(_proj_sk41, {'type': 'project', 'id': 'p_sk', 'sketch': 'master', 'entity': 'h1', 'linked': False}, lambda x: str(x), _ctx41.cm, lambda a, b: _P(a, b, 0), _emap41, build_ctx=_bctx41)
    assert _proj_calls41[-1] == ('project2', 1, False)
    dsl_mod.features.entities.draw(_proj_sk41, {'type': 'project', 'id': 'p_ce', 'cut_edges': True}, lambda x: str(x), _ctx41.cm, lambda a, b: _P(a, b, 0), _emap41, build_ctx=_bctx41)
    assert _proj_calls41[-1] == ('cut_edges', 'MainBody') and 'p_ce' in _emap41
finally:
    for _k, _v in _saved_adsk41.items():
        if _v is None:
            sys.modules.pop(_k, None)
        else:
            sys.modules[_k] = _v

# ── 43. Build AutoSave deferral, re-entrant tool/save safety, and stale manifest trimming ──
# 43a. _BuildExecute defers Fusion AutoSave/RecoveryBackup + cancels documentSaving mid-build,
#      and restores exact user preferences on both success and failure.
_gp43 = _NS(automaticRecoveryBackupInterval=5, isAutomaticVersioningEnabled=True)
_saved_prefs43 = getattr(e2e_app, 'preferences', None)
_saved_exec43 = e2e.dsl.execute
_saved_pal43 = H.palettes.get('VibeShaper_Palette')
_mid43 = {}
try:
    e2e_app.preferences = _NS(generalPreferences=_gp43)
    if _saved_pal43 is not None:
        _saved_pal43.isVisible = False  # force ProgressDialog ownership during build
    H.progress_dialog.clear()
    _doc_des43 = H.Design()
    _saved_h_des43 = H.design
    _saved_ap43 = e2e_app.activeProduct
    H.design = _doc_des43
    e2e_app.activeProduct = _doc_des43
    e2e._store(reload=True)
    _c43 = e2e._store().ensure_active()
    _t43 = _c43.add_assistant_turn('json')
    _d43 = {
        'name': 'autosave_guard',
        'parameters': {'w': '20 mm'},
        'timeline': [
            {'op': 'sketch', 'id': 's1', 'plane': 'xy',
             'entities': [{'type': 'circle', 'center': [0, 0], 'diameter': 'w'}]},
            {'op': 'extrude', 'id': 'e1', 'sketch': 's1', 'distance': '10 mm', 'mode': 'new_body'},
        ],
    }

    def _spy_exec43(design, d, group_name='VibeShaper', comp=None, progress=None, base_dir=None):
        if progress:
            progress(1, 2, 'extrude e1')
        _mid43['interval'] = _gp43.automaticRecoveryBackupInterval
        _mid43['auto_ver'] = _gp43.isAutomaticVersioningEnabled
        # Simulate Fusion's documentSaving event firing mid-build
        _sa = _NS(isOperationCancelled=False, cancelReason='')
        e2e._DocumentSaving().notify(_sa)
        _mid43['save_cancelled'] = _sa.isOperationCancelled
        _mid43['save_reason'] = _sa.cancelReason
        # 43b. Re-entrant read-only MCP tool + _SaveLater during adsk.doEvents() mid-build
        _hides_before = sum(1 for ev in H.progress_dialog if ev == ('hide',))
        _attr_before = _doc_des43.attributes.itemByName(e2e.ATTR_GROUP, e2e.ATTR_NAME)
        _attr_val_before = _attr_before.value if _attr_before else None
        _re_slot = {'event': threading.Event(), 'result': None, 'on_progress': None, 'last_activity': time.time()}
        e2e._handle_service_op('tool', {'name': 'get_overview', 'args': {}}, _re_slot)
        e2e._SaveLater().notify(_NS())
        _hides_after = sum(1 for ev in H.progress_dialog if ev == ('hide',))
        _attr_after = _doc_des43.attributes.itemByName(e2e.ATTR_GROUP, e2e.ATTR_NAME)
        _attr_val_after = _attr_after.value if _attr_after else None
        _mid43['clobbered_dialog'] = (_hides_after > _hides_before)
        _mid43['wrote_attr_mid_build'] = (_attr_val_after != _attr_val_before)
        return _saved_exec43(design, d, group_name=group_name, comp=comp, progress=progress)

    e2e.dsl.execute = _spy_exec43
    e2e._new_job(_c43, _t43, provider_id='-', model='', messages=None, dsl=_d43, replace=False)
    H.run_build()

    assert _mid43['interval'] == 120, f"expected recovery interval deferred to 120 during build, got {_mid43['interval']}"
    assert _mid43['auto_ver'] is False, 'expected automatic versioning disabled during build'
    assert _mid43['save_cancelled'] is True and _mid43['save_reason'], 'expected documentSaving canceled mid-build'
    assert _mid43['clobbered_dialog'] is False, 're-entrant tool must not close active build ProgressDialog'
    assert _mid43['wrote_attr_mid_build'] is False, 're-entrant _SaveLater must not write design.attributes mid-build'
    # Restored after build finishes, and deferred save drains cleanly onto design.attributes!
    assert _gp43.automaticRecoveryBackupInterval == 5, _gp43.automaticRecoveryBackupInterval
    assert _gp43.isAutomaticVersioningEnabled is True
    _sa_after = _NS(isOperationCancelled=False, cancelReason='')
    e2e._DocumentSaving().notify(_sa_after)
    assert _sa_after.isOperationCancelled is False
    H.pump(lambda: _doc_des43.attributes.itemByName(e2e.ATTR_GROUP, e2e.ATTR_NAME) is not None)
    assert _doc_des43.attributes.itemByName(e2e.ATTR_GROUP, e2e.ATTR_NAME) is not None

    # Preferences & save guard must ALSO restore cleanly when a build raises an exception
    def _fail_exec43(*a, **kw):
        assert _gp43.automaticRecoveryBackupInterval == 120
        assert _gp43.isAutomaticVersioningEnabled is False
        raise RuntimeError('simulated build failure')

    e2e.dsl.execute = _fail_exec43
    _t43f = _c43.add_assistant_turn('json')
    e2e._new_job(_c43, _t43f, provider_id='-', model='', messages=None, dsl=_d43, replace=False)
    H.run_build()
    assert _gp43.automaticRecoveryBackupInterval == 5
    assert _gp43.isAutomaticVersioningEnabled is True
    _sa_after_fail = _NS(isOperationCancelled=False, cancelReason='')
    e2e._DocumentSaving().notify(_sa_after_fail)
    assert _sa_after_fail.isOperationCancelled is False
finally:
    e2e.dsl.execute = _saved_exec43
    H.design = _saved_h_des43
    e2e_app.activeProduct = _saved_ap43
    if _saved_prefs43 is None:
        if hasattr(e2e_app, 'preferences'):
            delattr(e2e_app, 'preferences')
    else:
        e2e_app.preferences = _saved_prefs43
    if _saved_pal43 is not None:
        _saved_pal43.isVisible = True
    e2e._store(reload=True)

# 43c. Chat.add_version() strips stale manifest blobs from non-current versions to keep design.attributes lean
_c43m = chat_mod.Chat(title='ManifestTrim')
_c43m.add_version({'parameters': {}, 'timeline': []}, 'json', manifest={'root_steps': [{'tokens': ['t1']}]})
assert 'manifest' in _c43m.versions[0]
_c43m.add_version({'parameters': {}, 'timeline': []}, 'json', manifest={'root_steps': [{'tokens': ['t2']}]})
assert 'manifest' not in _c43m.versions[0], 'older version should drop stale manifest blob'
assert _c43m.versions[1]['manifest'] == {'root_steps': [{'tokens': ['t2']}]}
# Loading legacy store data with manifests on older versions also strips them on serialize
_c43_leg = chat_mod.Chat.from_dict({
    'id': 'leg1', 'title': 'Legacy', 'current': 2,
    'versions': [
        {'n': 1, 'dsl': {'parameters': {}, 'timeline': []}, 'manifest': {'root_steps': [{'tokens': ['old']}]}},
        {'n': 2, 'dsl': {'parameters': {}, 'timeline': []}, 'manifest': {'root_steps': [{'tokens': ['cur']}]}},
    ],
})
assert 'manifest' not in _c43_leg.to_dict()['versions'][0]
assert 'manifest' in _c43_leg.to_dict()['versions'][1]

# ── 44. Fusion 2 MiB Attribute limit: compress+chunk storage, compact JSON turns, and Refs pruning ──
# 44a. Multi-MB store (reproducing MIniCNC-Frame > 2,097,152 B SegmentSaver crash) never exceeds 256 KiB/attr
_saved_h_des44 = H.design
_saved_ap44 = e2e_app.activeProduct
try:
    _des44 = H.Design()
    H.design = _des44
    e2e_app.activeProduct = _des44
    # Create >2.2 MiB store including high-entropy opaque tokens so even zlib output requires chunking
    _rng44 = __import__('random').Random(44)
    _toks44 = {f'f{i}': ''.join(_rng44.choices('0123456789abcdefABCDEF+/', k=320)) for i in range(1400)}
    _big_st44 = chat_mod.ChatStore()
    _big_st44.tool_state['design'] = {'refs': {'ids': _toks44, 'next': {'f': 1401}}}
    _c44 = _big_st44.new_chat()
    _c44.add_user_turn('frame assembly')
    _c44.add_assistant_turn('json', status='done', version=1)
    for _vi in range(1, 9):
        _c44.add_version(
            {'name': '01 - PCB Mill Frame', 'parameters': {f'p{_k}': f'{_k} mm' for _k in range(120)},
             'timeline': [{'op': 'sketch', 'id': f's{_k}', 'plane': 'xy',
                           'entities': [{'type': 'circle', 'center': [_k, 0], 'diameter': '10 mm'}]}
                          for _k in range(80)]},
            'json', group_name=f'VS v{_vi}',
            manifest={'root_steps': [{'tokens': [f'tok_{_vi}_{_k}' * 8]} for _k in range(80)]},
        )
    assert len(_big_st44.to_json().encode('utf-8')) > 500_000  # large store
    e2e._ctx['store'] = _big_st44
    e2e._save_store()

    # Every single Fusion attribute MUST stay <= 256 KiB (well below Fusion's 2 MiB SegmentSaver limit!)
    _vs_attrs44 = {n: a.value for (g, n), a in _des44.attributes.d.items() if g == e2e.ATTR_GROUP}
    assert _vs_attrs44 and all(len(v.encode('utf-8')) <= 256 * 1024 for v in _vs_attrs44.values()), (
        {k: len(v.encode('utf-8')) for k, v in _vs_attrs44.items()}
    )
    assert len(_vs_attrs44) >= 2, 'high-entropy payload should span multiple <=256 KiB chunks'

    # Lossless round-trip reload via _store(reload=True)
    _reloaded44 = e2e._store(reload=True)
    assert _reloaded44.active().id == _c44.id and len(_reloaded44.active().versions) == 8
    assert _reloaded44.tool_state['design']['refs']['ids']['f99'] == _toks44['f99']

    # Shrinking store cleans up stale higher chunk attributes (chats.1, chats.2, ...)
    _reloaded44.tool_state['design'] = {'refs': {'ids': {}, 'next': {}}}
    _reloaded44.active().versions = _reloaded44.active().versions[-1:]
    e2e._save_store()
    _shrunk_attrs44 = [n for (g, n) in _des44.attributes.d if g == e2e.ATTR_GROUP]
    assert _shrunk_attrs44 == [e2e.ATTR_NAME], _shrunk_attrs44

    # Self-healing legacy oversized (>256 KiB) uncompressed attribute on document open/reload
    _des44_leg = H.Design()
    _legacy_raw44 = _big_st44.to_json()
    _des44_leg.attributes.add(e2e.ATTR_GROUP, e2e.ATTR_NAME, _legacy_raw44)
    H.design = _des44_leg
    e2e_app.activeProduct = _des44_leg
    _healed44 = e2e._store(reload=True)
    assert _healed44.active().id == _c44.id
    H.pump(lambda: True)
    _healed_attrs44 = {n: a.value for (g, n), a in _des44_leg.attributes.d.items() if g == e2e.ATTR_GROUP}
    assert all(len(v.encode('utf-8')) <= 256 * 1024 for v in _healed_attrs44.values()), (
        {k: len(v.encode('utf-8')) for k, v in _healed_attrs44.items()}
    )
finally:
    H.design = _saved_h_des44
    e2e_app.activeProduct = _saved_ap44
    e2e._store(reload=True)

# 44b. Compact JSON user turns: don't duplicate 90 KB raw JSON into turn['text']
_big_asm44 = {
    'name': '01 - PCB Mill Frame & Electronics',
    'parameters': {f'p{i}': f'{i} mm' for i in range(50)},
    'timeline': [],
    'components': [{
        'id': 'sub', 'name': 'Sub',
        'timeline': [{'op': 'sketch', 'id': f's{i}', 'plane': 'xy',
                      'entities': [{'type': 'circle', 'center': [i, 0], 'diameter': '4 mm'}]}
                     for i in range(60)],
    }],
    'instances': [{'id': 'sub1', 'component': 'sub'}],
}
_big_raw44 = json.dumps(_big_asm44)
assert len(_big_raw44) > 5000
_c44b = chat_mod.Chat()
_u44b = _c44b.add_user_turn(_big_raw44)
assert _u44b['is_json'] is True and len(_u44b['text']) < 300, len(_u44b['text'])
_u44b_meta = json.loads(_u44b['text'])
assert _u44b_meta['name'] == '01 - PCB Mill Frame & Electronics' and _u44b_meta['steps'] == 60, _u44b_meta
# Legacy chat with raw 90 KB JSON user turn compacts on to_dict()
_c44b_leg = chat_mod.Chat.from_dict({
    'id': 'leg44', 'title': 'Leg', 'turns': [{'id': 't1', 'role': 'user', 'text': _big_raw44, 'is_json': True}],
})
assert len(_c44b_leg.to_dict()['turns'][0]['text']) < 300

# 44c. tools/design.py Refs.prune(design) drops dead entity tokens while keeping live IDs & monotonic counters
_reg44c = {}
_root44c = _Ent(_reg44c, 'tok-r44', 'adsk::fusion::Component', name='Root',
                bRepBodies=_Coll([]), sketches=_Coll([]), constructionPlanes=_Coll([]),
                occurrences=_Coll([]), allOccurrences=_Coll([]))
_b44c = _Ent(_reg44c, 'tok-b44-live', 'adsk::fusion::BRepBody', name='LiveBody', isSolid=True, isVisible=True,
             boundingBox=_NS(minPoint=_P(0, 0, 0), maxPoint=_P(1, 1, 1)), area=6.0, volume=1.0,
             faces=_Coll([]), edges=_Coll([]))
_root44c.bRepBodies = _Coll([_b44c])
_des44c = _NS(
    rootComponent=_root44c, designIntent=0, parentDocument=_NS(name='Doc44', creationId='c44', dataFile=None),
    unitsManager=_NS(defaultLengthUnits='mm'), userParameters=_Coll([]), timeline=_Coll([]),
    findEntityByToken=lambda tok: _Coll([_reg44c[tok]] if tok in _reg44c else []),
)
_refs44c_data = {
    'ids': {'b1': 'tok-b44-live', **{f'f{i}': f'tok-dead-{i}' for i in range(1, 251)}},
    'next': {'b': 2, 'f': 251},
}
_refs44c = dt.Refs(_refs44c_data)
dt.get_overview(dt.Context(_des44c, _refs44c), {})
assert _refs44c.ids == {'b1': 'tok-b44-live'}, len(_refs44c.ids)
assert _refs44c.next['f'] == 251  # monotonic counter preserved

print('ok')
