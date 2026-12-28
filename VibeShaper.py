"""VibeShaper add-in for Autodesk Fusion 360.
Builds parametric design history from natural language prompts using pluggable AI providers.

UI: a docked HTML palette (palette/) with a chat per part. Each chat owns one timeline group;
a new version replaces the previous one inside a single command, so a failed rebuild is rolled
back by Fusion and the previous version stays.

Threads: Fusion's API is main-thread only. The model call runs on a worker thread and reports
back through custom events; builds run inside a hidden command (a transaction).
"""
import importlib
import itertools
import json
import os
import pathlib
import subprocess
import sys
import threading
import time
import traceback

import adsk.core
import adsk.fusion

from . import bom, chat, dsl, features, joints, llm, materials, providers, services, shapes, userdata
from . import tools as toolbox

def _reload_plugins(package):
    """Reload a plugin package's interface (base), helpers, subpackages, plugins, then registry."""
    prefix = package.__name__ + '.'
    subpkgs, mods = [], []
    for n in list(sys.modules):
        if not n.startswith(prefix):
            continue
        tail = n[len(prefix):]
        if '.' in tail:
            continue
        mod = sys.modules[n]
        if hasattr(mod, '__path__'):
            subpkgs.append(mod)
        else:
            mods.append(n)
    for sub in sorted(subpkgs, key=lambda m: m.__name__):
        _reload_plugins(sub)
    mods.sort(key=lambda n: (n != prefix + 'base', not n[len(prefix):].startswith('_')))
    for name in mods:
        importlib.reload(sys.modules[name])
    importlib.reload(package)


def _reload_providers():
    _reload_plugins(providers)


importlib.reload(materials)
_reload_plugins(features)  # before dsl, which reads the features when it loads
_reload_plugins(shapes)  # before dsl, which reads the shapes when it loads
importlib.reload(dsl)  # pick up edits on add-in Stop/Run without restarting Fusion
importlib.reload(bom)
importlib.reload(userdata)
_reload_providers()
_reload_plugins(services)
_reload_plugins(toolbox)
importlib.reload(llm)
importlib.reload(chat)

CMD_ID = 'VibeShaper_Generate'
INSERT_ID = 'VibeShaper_Insert'
CONTEXT_IMPORT_ID = 'VibeShaper_ContextImport'
BUILD_ID = 'VibeShaper_Build'
PALETTE_ID = 'VibeShaper_Palette'
EVENT_ID = 'VibeShaper_Result'
PROGRESS_EVENT_ID = 'VibeShaper_Progress'
MODELS_EVENT_ID = 'VibeShaper_Models'
SAVE_EVENT_ID = 'VibeShaper_Save'
TOOL_EVENT_ID = 'VibeShaper_Tool'  # the worker asks the main thread to run a tool
TOOL_TIMEOUT = 30
PANEL_ID = 'SolidCreatePanel'
INSERT_PANEL_ID = 'InsertPanel'
DSL_FILE_FILTER = 'VibeShaper Designs (*.vshaper;*.vibeshaper;*.json);;JSON files (*.json);;All files (*.*)'
# auto_fix: automatic fixes after a failed build; default_mode: where new chats build
GENERAL_DEFAULTS = {'theme': 'system', 'auto_fix': 2, 'default_mode': 'component'}
THEMES = ('system', 'light', 'dark')
BUILD_MODES = ('component', 'new_body')
MAX_AUTO_FIX = 5
ATTR_GROUP, ATTR_NAME = 'VibeShaper', 'chats'
HERE = pathlib.Path(__file__).parent
SETTINGS = userdata.path('settings.json')  # outside the add-in folder: see userdata.py
SETTINGS_VERSION = 1  # layout of settings.json; bump (and upgrade old files) when it changes
PALETTE_HTML = HERE / 'palette' / 'index.html'
BOM_PALETTE_ID = 'VibeShaper_BOM'
BOM_HTML = HERE / 'palette' / 'bom.html'

_handlers = []  # Fusion needs handler references kept alive
_job = {}  # the one generation/build in flight (see _new_job)
_job_ids = itertools.count(1)
_ctx = {'store': None}  # chats of the active design
_bom_target = {'chat_id': None, 'version_n': None}  # active BOM window target
_context_target = {'entity': None, 'chat_id': None}  # entity right-clicked in Fusion's context menu
_models_cache = {}  # provider id -> last fetched models: [{id, label, images, thinking, tools}]
_tool_waits = {}  # tool request key -> {'event', 'result'}: worker threads waiting on the main thread
_tool_keys = itertools.count(1)


def _app():
    return adsk.core.Application.get()


def _log(msg):
    _app().log(msg)


# ---------------------------------------------------------------- settings

# settings.json layout (version 1):
#   {"version": 1, "general": {...}, "selection": {"provider": id},
#    "providers": {id: {"values": {...}, "model": str, "model_options": {model: {"think": bool}}}}}
# "values" belong to the provider and are all it ever sees; the rest is VibeShaper's own record.

def _provider_entry(prov, saved=None):
    saved = saved if isinstance(saved, dict) else {}
    opts = saved.get('model_options') if isinstance(saved.get('model_options'), dict) else {}
    return {
        'values': providers.clean_values(prov.get_settings_schema(), saved.get('values') or {}),
        'model': str(saved.get('model') or ''),
        'model_options': {str(m): {'think': bool((o or {}).get('think'))} for m, o in opts.items() if isinstance(o, dict)},
    }


def _service_entry(svc, saved=None):
    saved = saved if isinstance(saved, dict) else {}
    return {'values': services.clean_values(svc.get_settings_schema(), saved.get('values') or {})}


def _load_settings():
    all_provs = providers.get_all_providers()
    all_svcs = services.get_all_services()
    s = {
        'version': SETTINGS_VERSION,
        'general': dict(GENERAL_DEFAULTS),
        'selection': {'provider': all_provs[0].id if all_provs else None},
        'providers': {p.id: _provider_entry(p) for p in all_provs},
        'services': {sv.id: _service_entry(sv) for sv in all_svcs},
    }
    try:
        saved = json.loads(SETTINGS.read_text(encoding='utf-8'))
    except Exception:
        return s
    if not isinstance(saved, dict) or saved.get('version') != SETTINGS_VERSION:
        return s  # a layout this version doesn't know: start from defaults (the file is left alone until a save)
    if isinstance(saved.get('general'), dict):
        s['general'].update(_clean_general(saved['general'], s['general']))
    for pid, entry in (saved.get('providers') or {}).items():
        prov = providers.get_provider(pid)
        # keep entries of providers that aren't installed right now, untouched
        s['providers'][pid] = _provider_entry(prov, entry) if prov else entry
    for sid, entry in (saved.get('services') or {}).items():
        svc = services.get_service(sid)
        s['services'][sid] = _service_entry(svc, entry) if svc else entry
    sel = (saved.get('selection') or {}).get('provider')
    if (sel in s['providers'] and providers.get_provider(sel)) if sel else False:
        s['selection']['provider'] = sel
    return s


def _clean_general(values, current):
    """Keep only known general settings with valid values."""
    out = {}
    if values.get('theme') in THEMES:
        out['theme'] = values['theme']
    if values.get('default_mode') in BUILD_MODES:
        out['default_mode'] = values['default_mode']
    try:
        out['auto_fix'] = max(0, min(MAX_AUTO_FIX, int(values['auto_fix'])))
    except (KeyError, TypeError, ValueError):
        pass
    return {k: out.get(k, current.get(k, GENERAL_DEFAULTS[k])) for k in GENERAL_DEFAULTS}


def _general():
    return {**GENERAL_DEFAULTS, **(_load_settings().get('general') or {})}


def _save_settings(s):
    try:
        SETTINGS.write_text(json.dumps(s, indent=1), encoding='utf-8')
    except Exception:
        pass


def _keep(handler, event):
    event.add(handler)
    _handlers.append(handler)


def _copy_to_clipboard(text):
    try:
        if sys.platform == 'darwin':
            subprocess.run(['pbcopy'], input=text.encode('utf-8'), check=True)
        else:
            flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
            subprocess.run(['clip'], input=text.encode('utf-16'), check=True, creationflags=flags)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- palette I/O

def _palette():
    try:
        return _app().userInterface.palettes.itemById(PALETTE_ID)
    except Exception:
        return None


def _bom_palette():
    try:
        return _app().userInterface.palettes.itemById(BOM_PALETTE_ID)
    except Exception:
        return None


def _emit(ev):
    pal = _palette()
    if not pal:
        return
    try:
        pal.sendInfoToHTML('event', json.dumps(ev))
    except Exception as e:
        _log(f'VibeShaper: could not update panel: {e}')


def _emit_bom(ev):
    pal = _bom_palette()
    if not pal:
        return
    try:
        pal.sendInfoToHTML('event', json.dumps(ev))
    except Exception as e:
        _log(f'VibeShaper: could not update BOM panel: {e}')


def _resolve_bom_target(chat_id=None, version_n=None):
    store = _store()
    c = (store.get(chat_id) if store and chat_id else None) or (store.active() if store else None)
    v = None
    if c:
        v = c.version(version_n) if version_n is not None else c.current_version()
        if v is None:
            v = c.current_version()
    return c, v


def _bom_payload(c=None, version_n=None):
    if c is None and version_n is None:
        c, v = _resolve_bom_target(_bom_target.get('chat_id'), _bom_target.get('version_n'))
    else:
        v = (c.version(version_n) if version_n is not None else c.current_version()) if c else None
        if c and v is None:
            v = c.current_version()
    theme = _general().get('theme', 'system')
    if not c or not v:
        return {
            'type': 'bom', 'theme': theme, 'empty': True,
            'title': c.title if c else '', 'version': None, 'is_current': False,
            'rows': [], 'csv': '', 'buy_count': 0, 'make_count': 0,
        }
    try:
        rows = bom.collect(v['dsl'])
    except Exception as e:
        return {
            'type': 'bom', 'theme': theme, 'empty': True, 'error': str(e),
            'title': c.title, 'version': v['n'], 'is_current': False,
            'rows': [], 'csv': '', 'buy_count': 0, 'make_count': 0,
        }
    make_count = sum(1 for r in rows if r['Category'] == bom.MADE)
    cur = c.current_version()
    return {
        'type': 'bom',
        'theme': theme,
        'empty': False,
        'title': c.title,
        'version': v['n'],
        'is_current': bool(cur and cur['n'] == v['n']),
        'rows': [{
            'category': r['Category'],
            'item': r['Item'],
            'qty': bom._fmt_qty(r['Qty']),
            'unit': r['Unit'],
            'note': r['Note'],
            'link': r['Link'],
            'made': r['Category'] == bom.MADE,
        } for r in rows],
        'csv': bom.to_csv(rows),
        'buy_count': len(rows) - make_count,
        'make_count': make_count,
    }


def _refresh_bom(force=False):
    pal = _bom_palette()
    if not pal or (not force and getattr(pal, 'isVisible', False) is not True):
        return
    _emit_bom(_bom_payload())


def _toast(text):
    _emit({'type': 'toast', 'text': text})


def _instance_ids(s, prov):
    """All saved instance ids for a provider: its primary id first, then any 'id:N' extras in order."""
    ids = [prov.id]
    if getattr(prov, 'multiple', False):
        prefix = prov.id + ':'
        extras = [k for k in s['providers'] if k.startswith(prefix)]
        extras.sort(key=lambda k: (0, int(k[len(prefix):])) if k[len(prefix):].isdigit() else (1, k))
        ids.extend(extras)
    return ids


def _providers_view():
    s = _load_settings()
    out = []
    for p in providers.get_all_providers():
        schema = [f.to_view() for f in p.get_settings_schema()]
        for idx, pid in enumerate(_instance_ids(s, p)):
            entry = s['providers'].get(pid) or _provider_entry(p)
            name, short_name = p.instance_names(entry['values'], idx)
            out.append({
                'id': pid, 'parent_id': p.id if idx > 0 else None,
                'default_name': p.name if idx == 0 else f'{p.name} {idx + 1}',
                'multiple': bool(getattr(p, 'multiple', False)) if idx == 0 else False,
                'name': name, 'short_name': short_name,
                'schema': schema,
                'values': entry['values'],
                'model': entry['model'],
                'model_options': entry['model_options'],
                'models': _models_cache.get(pid, []),
                'configured': bool(p.is_configured(entry['values'])),
            })
    return out, s['selection']['provider']


def _model_info(prov_id, model):
    """What the model can do, if its provider has listed it this session (else None)."""
    return next((m for m in _models_cache.get(prov_id, []) if m.get('id') == model), None)


def _busy():
    return bool(_job.get('active'))


def _services_view():
    s = _load_settings()
    out = []
    for sv in services.get_all_services():
        entry = (s.get('services') or {}).get(sv.id) or _service_entry(sv)
        st = sv.status(entry['values'])
        out.append({
            'id': sv.id, 'name': sv.name,
            'schema': [f.to_view() for f in sv.get_settings_schema()],
            'values': entry['values'],
            'status': st,
        })
    return out


def _emit_state():
    store = _store()
    c = store.ensure_active() if store else None
    provs, active = _providers_view()
    _emit({'type': 'state', 'chats': store.summaries() if store else [],
           'chat': c.to_view() if c else None, 'providers': provs,
           'services': _services_view(),
           'active_provider': active, 'general': _general(), 'busy': _busy(),
           'has_design': store is not None, 'components': _components_allowed()})


def _components_allowed():
    """Part Design documents hold one component, so "New component" isn't available there."""
    try:
        d = _active_design()
        return dsl.supports_components(d) if d else True
    except Exception:
        return True


def _emit_chat(c):
    store = _store()
    _emit({'type': 'chat', 'chat': c.to_view(), 'chats': store.summaries() if store else [], 'busy': _busy()})


# ---------------------------------------------------------------- chats stored in the design

def _active_design():
    prod = _app().activeProduct
    return prod if isinstance(prod, adsk.fusion.Design) else None


def _design():
    d = _active_design()
    if not d:
        raise ValueError('Open a Fusion 360 design first.')
    return d


def _read_store_attrs(design):
    """Read VibeShaper's chat store JSON from Fusion document attributes (plain, compressed, or chunked).

    Returns `(json_text, needs_compact)` where `needs_compact` is True if any raw attribute
    exceeds `chat.ATTR_CHUNK_MAX` (e.g. a legacy uncompressed >256 KiB attribute near Fusion's
    2 MiB `SegmentSaver` limit).
    """
    attrs = design.attributes
    head_attr = attrs.itemByName(ATTR_GROUP, ATTR_NAME)
    if not head_attr or not head_attr.value:
        return '', False
    head = head_attr.value
    needs_compact = len(head.encode('utf-8')) > chat.ATTR_CHUNK_MAX
    chunks = [head]
    if head.startswith(chat._CHUNK_PREFIX):
        try:
            n = int(head[len(chat._CHUNK_PREFIX):].split(':', 1)[0])
        except Exception:
            n = 1
        for idx in range(1, n):
            part = attrs.itemByName(ATTR_GROUP, f'{ATTR_NAME}.{idx}')
            if part is None:
                return '', False
            val = part.value or ''
            if len(val.encode('utf-8')) > chat.ATTR_CHUNK_MAX:
                needs_compact = True
            chunks.append(val)
    return chat.decode_storage(chunks), needs_compact


def _write_store_attrs(design, payload, has_chats):
    """Write `payload` into Fusion document attributes, compressing & chunking <= 256 KiB each."""
    attrs = design.attributes
    chunks = chat.encode_storage(payload) if (has_chats or attrs.itemByName(ATTR_GROUP, ATTR_NAME)) else []
    if not chunks:
        return
    for idx, chunk in enumerate(chunks):
        name = ATTR_NAME if idx == 0 else f'{ATTR_NAME}.{idx}'
        attr = attrs.itemByName(ATTR_GROUP, name)
        if attr:
            if attr.value != chunk:
                attr.value = chunk
        else:
            attrs.add(ATTR_GROUP, name, chunk)
    # Remove any leftover higher-index chunks from an earlier larger save
    idx = len(chunks)
    while True:
        stale = attrs.itemByName(ATTR_GROUP, f'{ATTR_NAME}.{idx}')
        if stale is None:
            break
        try:
            stale.deleteMe()
        except Exception:
            try:
                stale.value = ''
            except Exception:
                pass
            break
        idx += 1


def _store(reload=False):
    if _ctx['store'] is not None and not reload:
        return _ctx['store']
    design = _active_design()
    if not design:
        _ctx['store'] = None
        return None
    text, needs_compact = '', False
    try:
        text, needs_compact = _read_store_attrs(design)
    except Exception as e:
        _log(f'VibeShaper: could not read saved chats: {e}')
    _ctx['store'] = chat.ChatStore.from_json(text)
    if needs_compact:
        _save_store_later()
    return _ctx['store']


_in_build = False
_deferred_save = False


def _defer_autosave():
    """Temporarily push out Fusion's background recovery/auto-versioning timers during a build.

    Fusion's 5-minute crash-recovery AutoSave can otherwise interrupt long (>5 min) builds via
    `adsk.doEvents()` and corrupt in-flight B-Rep segments (`Ns::SegmentSaver::save`).
    Returns saved preference values to pass back to `_restore_autosave()` in `finally:`.
    """
    saved = {}
    try:
        gp = getattr(getattr(_app(), 'preferences', None), 'generalPreferences', None)
        if gp is None:
            return saved
        if hasattr(gp, 'automaticRecoveryBackupInterval'):
            try:
                prev_iv = gp.automaticRecoveryBackupInterval
                if isinstance(prev_iv, int) and prev_iv < 120:
                    gp.automaticRecoveryBackupInterval = 120
                    saved['interval'] = prev_iv
            except Exception:
                pass
        if hasattr(gp, 'isAutomaticVersioningEnabled'):
            try:
                prev_av = gp.isAutomaticVersioningEnabled
                if prev_av is True:
                    gp.isAutomaticVersioningEnabled = False
                    saved['auto_ver'] = prev_av
            except Exception:
                pass
    except Exception:
        pass
    return saved


def _restore_autosave(saved):
    if not saved:
        return
    try:
        gp = getattr(getattr(_app(), 'preferences', None), 'generalPreferences', None)
        if gp is None:
            return
        if 'interval' in saved:
            try:
                gp.automaticRecoveryBackupInterval = saved['interval']
            except Exception:
                pass
        if 'auto_ver' in saved:
            try:
                gp.isAutomaticVersioningEnabled = saved['auto_ver']
            except Exception:
                pass
    except Exception:
        pass


def _save_store_later():
    """Save after the current command finishes, so a rolled-back build can't undo the save."""
    global _deferred_save
    if _in_build:
        _deferred_save = True
        return
    try:
        _app().fireCustomEvent(SAVE_EVENT_ID, '')
    except Exception:
        _save_store()


class _SaveLater(adsk.core.CustomEventHandler):
    def notify(self, args):
        global _deferred_save
        if _in_build:
            _deferred_save = True
            return
        _save_store()


def _live_version(c, design):
    """Newest version whose timeline group is still in the design.

    Usually the chat's current version; after an Undo in Fusion it can be an older one.
    """
    for v in reversed(c.versions):
        if v.get('group_name') and dsl.find_group(design, v['group_name']):
            return v
    return None


def _save_store():
    store, design = _ctx['store'], _active_design()
    if not store or not design:
        return
    try:
        payload = store.to_json()
        _write_store_attrs(design, payload, bool(store.chats))
    except Exception as e:
        _log(f'VibeShaper: could not save chats in the design: {e}')


# ---------------------------------------------------------------- jobs

def _new_job(c, turn, **fields):
    _job.clear()
    _job.update(id=next(_job_ids), active=True, chat_id=c.id, turn_id=turn['id'], builds=0, **fields)
    return _job


def _job_target():
    """(chat, turn) for the running job, or (None, None) if it no longer applies."""
    store = _ctx['store']
    if not _job.get('active') or not store:
        return None, None
    c = store.get(_job['chat_id'])
    t = c.turn(_job['turn_id']) if c else None
    return c, t


_progress_dlg = None


def _panel_visible():
    pal = _palette()
    return bool(pal is not None and getattr(pal, 'isVisible', False) is True)


def _hide_progress_dialog():
    global _progress_dlg
    dlg = _progress_dlg
    _progress_dlg = None
    if dlg is None:
        return
    try:
        dlg.hide()
    except Exception:
        pass


def _finish_job(service_result=None):
    _job['active'] = False
    _hide_progress_dialog()
    slot = _job.pop('service_slot', None)
    if slot is not None:
        slot['result'] = service_result or {'ok': False, 'error': 'Build did not complete.'}
        slot['event'].set()


def _fail_turn(c, t, err):
    t['status'] = 'error'
    t['error'] = err
    if t.get('kind') == 'model':
        c.rollback_model_request(t)
    _finish_job({'ok': False, 'error': err})
    _save_store_later()
    _emit_chat(c)


def _stop_worker():
    se = _job.get('stop_event')
    if se:
        se.set()
    resp = _job.get('active_resp')
    if resp:
        try:
            resp.close()
        except Exception:
            pass


def _start_worker():
    """Run llm.generate off the main thread; the result comes back via EVENT_ID."""
    prov_id = _job['provider_id']
    values = _job['values']
    model = _job['model']
    job_id = _job.get('id')
    stop_event = threading.Event()
    _job['stop_event'] = stop_event
    _job['active_resp'] = None


    lock = threading.Lock()
    buf = {'thought': [], 'chars': 0, 'last': 0.0, 'writing': False}

    def flush(force=False):
        with lock:
            now = time.time()
            if not force and now - buf['last'] < 0.12:
                return
            buf['last'] = now
            thought = ''.join(buf['thought'])
            buf['thought'].clear()
            payload = {'job': job_id, 'thought': thought, 'chars': buf['chars'], 'writing': buf['writing']}
        _app().fireCustomEvent(PROGRESS_EVENT_ID, json.dumps(payload))

    def on_chunk(kind, text):
        if stop_event.is_set():
            return
        with lock:
            if kind == 'thought':
                buf['thought'].append(text)
            else:
                buf['chars'] += len(text)
                buf['writing'] = True
        flush()

    def work():
        try:
            d = llm.generate(prov_id, values, model, _job['messages'], think=_job.get('think', False),
                             tools=toolbox.specs(_job_toolkits()) or None,
                             run_tool=lambda name, args: _call_tool(job_id, name, args, stop_event),
                             on_chunk=on_chunk,
                             stop_event=stop_event,
                             on_open=lambda resp: _job.update(active_resp=resp),
                             log=_log)
            flush(force=True)
            payload = {'dsl': d}
        except InterruptedError:
            payload = {'stopped': True}
        except Exception as e:
            payload = {'stopped': True} if stop_event.is_set() else {'error': f'{type(e).__name__}: {e}'}
        payload['job'] = job_id
        _app().fireCustomEvent(EVENT_ID, json.dumps(payload))

    threading.Thread(target=work, daemon=True).start()


def _call_tool(job_id, name, args, stop_event):
    """Worker thread: run main_thread=False tools directly here; bounce Fusion API tools to the main thread."""
    targs = dict(args or {})
    kit = toolbox.owner(name, _job_toolkits())
    pre_result = None
    if kit is not None and not getattr(kit, 'main_thread', True):
        if stop_event.is_set():
            raise InterruptedError('Generation cancelled by user')
        pre_result = toolbox.run(kit, name, targs, toolbox.ToolContext(None, None, {}))
        if stop_event.is_set():
            raise InterruptedError('Generation cancelled by user')
    key = next(_tool_keys)
    slot = {'event': threading.Event(), 'result': None}
    _tool_waits[key] = slot
    req = {'key': key, 'job': job_id, 'name': name, 'args': targs}
    if pre_result is not None:
        req['pre_result'] = pre_result
    _app().fireCustomEvent(TOOL_EVENT_ID, json.dumps(req))
    end = time.time() + TOOL_TIMEOUT
    while not slot['event'].wait(0.05):
        if stop_event.is_set():
            _tool_waits.pop(key, None)
            raise InterruptedError('Generation cancelled by user')
        if time.time() > end:
            _tool_waits.pop(key, None)
            return pre_result if pre_result is not None else {'error': 'Fusion did not answer in time.'}
    return slot['result']


def _capabilities(info):
    """What a model can do, as names ('images', 'tools', ...) from its entry in the model list.
    When the provider's model list hasn't been fetched yet this session (info is None), assume tools work."""
    return {'tools'} if info is None else {k for k, v in info.items() if v is True}


def _job_toolkits():
    """The toolkits offered to the current job's model."""
    return [k for k in (toolbox.get_toolkit(i) for i in _job.get('toolkits') or ()) if k]


def _tool_context(toolkit, design, store, progress=None):
    """A toolkit's view: the app, the design, its saved state for this document, and optional progress."""
    state = store.tool_state.setdefault(toolkit.id, {}) if store is not None else {}
    return toolbox.ToolContext(_app(), design, state, progress=progress)


def _dialog_progress(heading='VibeShaper', slot=None, force_dialog=False, check_job=None, on_step=None):
    """Create a `progress(done, total, label)` callback backed by Fusion's dedicated ProgressDialog.

    The dialog is created lazily on the first `progress(...)` call (so fast tools that never report
    progress never flash a window) and closed by calling `progress.close()` in a `finally:` block.
    When `force_dialog=False`, the dialog is suppressed while the VibeShaper side-panel is visible.
    """
    dlg_state = {'dlg': None, 'max': None}

    def _update_dialog(done, total, text):
        global _progress_dlg
        if not force_dialog and _panel_visible():
            if dlg_state['dlg'] is not None:
                dlg_state['dlg'] = None
                _hide_progress_dialog()
            return False
        try:
            ui = _app().userInterface
            create_dlg = getattr(ui, 'createProgressDialog', None)
            if create_dlg is None:
                return False
            t_max = max(1, int(total or 1))
            d_val = max(0, min(int(done or 0), t_max))
            pct = int(round(100.0 * d_val / t_max))
            msg = f'Step {d_val} of {t_max} ({pct}%)\n{text}' if total and int(total) > 1 else text
            dlg = dlg_state['dlg']
            if dlg is None:
                dlg = create_dlg()
                try:
                    dlg.isBackgroundTranslucent = False
                except Exception:
                    pass
                try:
                    dlg.isCancelButtonShown = True
                    dlg.cancelButtonText = 'Stop'
                except Exception:
                    pass
                dlg.show(heading, msg, 0, t_max, 0)
                dlg_state['dlg'] = dlg
                dlg_state['max'] = t_max
                _progress_dlg = dlg
            else:
                if dlg_state['max'] != t_max:
                    try:
                        dlg.maximumValue = t_max
                    except Exception:
                        pass
                    dlg_state['max'] = t_max
                dlg.message = msg
            dlg.progressValue = d_val
            return bool(getattr(dlg, 'wasCancelled', False))
        except Exception:
            return False

    def progress(done, total, label):
        if check_job is not None and _job.get('id') != check_job:
            raise InterruptedError('Build stopped')
        text = str(label)
        cancelled = _update_dialog(done, total, text)
        if on_step is not None:
            on_step(done, total, text)
        eff_slot = slot if slot is not None else (_job.get('service_slot') if check_job is not None else None)
        if eff_slot is not None:
            eff_slot['last_activity'] = time.time()
            cb = eff_slot.get('on_progress')
            if cb is not None:
                try:
                    cb(done, total, text)
                except Exception:
                    pass
        try:
            for _ in range(3):
                if check_job is not None and _job.get('id') != check_job:
                    break
                adsk.doEvents()
        except Exception:
            pass
        dlg = dlg_state['dlg']
        if cancelled or (dlg is not None and bool(getattr(dlg, 'wasCancelled', False))):
            raise InterruptedError('Stopped by user')
        if check_job is not None and _job.get('id') != check_job:
            raise InterruptedError('Build stopped')

    def close():
        if dlg_state['dlg'] is not None:
            dlg_state['dlg'] = None
            _hide_progress_dialog()

    progress.close = close
    return progress


def _service_main_call(op, payload=None, timeout=TOOL_TIMEOUT, on_progress=None):
    """Marshal a service request from a background thread onto Fusion's main thread and wait for the result."""
    key = next(_tool_keys)
    slot = {'event': threading.Event(), 'result': None, 'on_progress': on_progress, 'last_activity': time.time()}
    _tool_waits[key] = slot
    req = {'key': key, 'service_op': op, 'payload': dict(payload or {})}
    _app().fireCustomEvent(TOOL_EVENT_ID, json.dumps(req))
    while not slot['event'].wait(0.05):
        if time.time() - slot['last_activity'] > timeout:
            _tool_waits.pop(key, None)
            return {'error': 'Fusion 360 did not answer in time.'}
    return slot['result']


def _sync_active_version(design, store, chat_id=None):
    """Deterministically sync manual Fusion 360 edits into the active (or specified) chat's current version in-place."""
    if _busy():
        return {'ok': False, 'error': 'Wait for the current build to finish.'}
    if not design or not store:
        return {'ok': False, 'error': 'No Fusion 360 design is open.'}
    if chat_id:
        c = store.get(chat_id)
        if c is None:
            return {'ok': False, 'code': 'chat_not_found',
                    'error': f'Chat "{chat_id}" does not exist in the active document.',
                    **_doc_meta(design)}
        store.switch(c.id)
    else:
        c = store.active()
    v = (_live_version(c, design) or c.current_version()) if c else None
    if not c or not v:
        return {'ok': False, 'error': 'There is no built design to sync yet.'}
    other_params = {
        p for ch in store.chats if ch.id != c.id
        for vr in ch.versions for p in (vr.get('param_map') or {}).values()
    }
    try:
        res = dsl.sync_version(design, v, occ_token=c.target.get('occ'), other_fusion_params=other_params)
    except Exception as e:
        return {'ok': False, 'error': f'Could not sync manual changes: {e}'}
    if res.get('changed'):
        c.note_manual_design(v['dsl'])
        for t in reversed(c.turns):
            if t.get('role') == 'assistant' and t.get('version') == v['n']:
                t['synced'] = res['summary']
                break
        _save_store()
        _emit_chat(c)
        if _bom_target.get('chat_id') in (None, c.id):
            _refresh_bom()
    return {**res, 'chat_id': c.id, **_doc_meta(design)}


def _first_selected_entity():
    try:
        sels = _app().userInterface.activeSelections
        if sels and sels.count > 0:
            return sels.item(0).entity
    except Exception:
        pass
    return None


def _chat_for_occ_token(store, occ_token):
    if not store or not occ_token:
        return None
    for ch in store.chats:
        if ch.target.get('occ') == occ_token:
            return ch
        for vr in ch.versions:
            if occ_token in (vr.get('occurrences') or ()):
                return ch
    return None


def _import_into_chat(design, store, target_entity=None, new_chat=False):
    """Deterministically import a Fusion 360 component or timeline into a VibeShaper chat in-place."""
    if _busy():
        return {'ok': False, 'error': 'Wait for the current build to finish.'}
    if not design or not store:
        return {'ok': False, 'error': 'No Fusion 360 design is open.'}
    ent = target_entity if target_entity is not None else _first_selected_entity()
    other_params = {
        p for ch in store.chats
        for vr in ch.versions for p in (vr.get('param_map') or {}).values()
    }
    other_occs = {
        tok for ch in store.chats
        for tok in ([ch.target.get('occ')] + [t for vr in ch.versions for t in (vr.get('occurrences') or ())])
        if tok
    }
    try:
        res = dsl.import_design(design, target_entity=ent, other_fusion_params=other_params, other_occ_tokens=other_occs)
    except Exception as e:
        return {'ok': False, 'error': str(e)}

    c = store.new_chat() if new_chat else store.ensure_active()
    if c.turns:
        c = store.new_chat()
    c.title = chat.make_title(res.get('title') or res['dsl'].get('name') or 'Imported part')
    c.target['mode'] = res['placement']['mode']
    c.target['occ'] = res.get('occ_token')
    c.add_user_turn(f'Import “{res["title"]}” from Fusion 360')
    t = c.add_assistant_turn('import', status='done', version=1)
    v = c.add_version(
        res['dsl'], 'import', group_name=c.group_name(1), param_map=res['param_map'],
        feature_count=res['feature_count'], placement=res['placement'], occurrences=res['occurrences'],
    )
    if res.get('synced_tokens'):
        v['synced_tokens'] = list(res['synced_tokens'])
    c.note_manual_design(res['dsl'])
    _save_store()
    _emit_state()
    if _bom_target.get('chat_id') in (None, c.id):
        _refresh_bom()
    return {**res, 'chat_id': c.id, 'version': v['n'], **_doc_meta(design)}


def _doc_of(design):
    doc = getattr(design, 'parentDocument', None) if design is not None else None
    if doc is not None:
        return doc
    try:
        return getattr(_app(), 'activeDocument', None)
    except Exception:
        return None


def _document_id(doc):
    if doc is None:
        return None
    try:
        df = getattr(doc, 'dataFile', None)
        df_id = getattr(df, 'id', None) if df is not None else None
        if df_id:
            return str(df_id)
    except Exception:
        pass
    try:
        cid = getattr(doc, 'creationId', None)
        if cid:
            return str(cid)
    except Exception:
        pass
    try:
        name = getattr(doc, 'name', None)
        if name:
            return f'doc:{name}'
    except Exception:
        pass
    return f'doc:{id(doc)}'


def _doc_meta(design):
    doc = _doc_of(design)
    if doc is None:
        return {}
    out = {}
    name = getattr(doc, 'name', None)
    if name:
        out['document'] = str(name)
    did = _document_id(doc)
    if did:
        out['document_id'] = did
    return out


def _open_documents(design=None):
    docs = []
    try:
        coll = getattr(_app(), 'documents', None)
        if coll is not None and hasattr(coll, 'count'):
            docs = [coll.item(i) for i in range(coll.count)]
    except Exception:
        docs = []
    if not docs:
        cur = _doc_of(design)
        if cur is not None:
            docs = [cur]
    return docs


def _doc_matches(doc, wanted_id):
    if doc is None or not wanted_id:
        return False
    w = str(wanted_id).strip()
    if _document_id(doc) == w:
        return True
    try:
        cid = getattr(doc, 'creationId', None)
        if cid and str(cid) == w:
            return True
    except Exception:
        pass
    return False


def _find_open_doc(wanted_id, design=None):
    if not wanted_id:
        return None
    w = str(wanted_id).strip()
    docs = _open_documents(design)
    for d in docs:
        if _document_id(d) == w:
            return d
    for d in docs:
        if _doc_matches(d, w):
            return d
    return None


def _same_doc(a, b):
    """Compare two Fusion Document wrappers safely (SWIG returns distinct Python wrappers per access)."""
    if a is None or b is None:
        return False
    if a is b:
        return True
    try:
        if a == b:
            return True
    except Exception:
        pass
    da, db = _document_id(a), _document_id(b)
    return bool(da and db and da == db)


def _doc_chats_summary(doc, active_doc, active_store):
    st = None
    if _same_doc(doc, active_doc):
        st = active_store
    else:
        try:
            prods = getattr(doc, 'products', None)
            des = None
            if prods is not None and hasattr(prods, 'itemByProductType'):
                des = prods.itemByProductType('DesignProductType')
            elif prods is not None and hasattr(prods, 'count'):
                for i in range(prods.count):
                    p = prods.item(i)
                    if isinstance(p, adsk.fusion.Design):
                        des = p
                        break
            if des is not None:
                raw_text, _ = _read_store_attrs(des)
                if raw_text:
                    st = chat.ChatStore.from_json(raw_text)
        except Exception:
            st = None
    if not st:
        return []
    out = []
    for ch in st.chats:
        cv = ch.current_version()
        out.append({
            'chat_id': ch.id,
            'title': ch.title,
            'version': cv['n'] if cv else None,
            'active': ch.id == st.active_id,
        })
    return out


def _list_documents(design, store):
    active_doc = _doc_of(design)
    active_id = _document_id(active_doc)
    active_name = str(getattr(active_doc, 'name', '') or '') if active_doc is not None else ''
    items = []
    for d in _open_documents(design):
        did = _document_id(d)
        is_act = _same_doc(d, active_doc) or bool(getattr(d, 'isActive', False))
        item = {
            'document_id': did,
            'name': str(getattr(d, 'name', '') or ''),
            'active': is_act,
        }
        for attr_name, key in (('isSaved', 'is_saved'), ('isModified', 'is_modified')):
            val = getattr(d, attr_name, None)
            if isinstance(val, bool):
                item[key] = val
        chats_info = _doc_chats_summary(d, active_doc, store)
        if chats_info:
            item['chats'] = chats_info
        items.append(item)
    return {
        'active_document': active_name,
        'active_document_id': active_id,
        'documents': items,
    }


def _activate_document(wanted_id, design):
    if _busy():
        return {'ok': False, 'error': 'Wait for the current build to finish before switching documents.'}
    w = str(wanted_id or '').strip()
    if not w:
        return {'ok': False, 'error': 'document_id is required.'}
    target = _find_open_doc(w, design)
    if target is None:
        open_desc = ', '.join(
            f'"{getattr(d, "name", "")}" ({_document_id(d)})' for d in _open_documents(design)
        ) or 'none'
        return {
            'ok': False,
            'code': 'document_not_found',
            'error': f'No open Fusion 360 document matches document_id="{w}". Open documents: {open_desc}.',
        }
    active_doc = _doc_of(design)
    if _same_doc(target, active_doc):
        return {
            'ok': True,
            'already_active': True,
            'document': str(getattr(target, 'name', '') or ''),
            'document_id': _document_id(target),
        }
    try:
        ok = target.activate()
    except Exception as e:
        return {'ok': False, 'error': f'Failed to activate document "{getattr(target, "name", w)}": {e}'}
    if ok is False:
        return {'ok': False, 'error': f'Fusion 360 refused to activate document "{getattr(target, "name", w)}".'}
    _store(reload=True)
    _emit_state()
    _bom_target['chat_id'] = None
    _bom_target['version_n'] = None
    _refresh_bom()
    return {
        'ok': True,
        'document': str(getattr(target, 'name', '') or ''),
        'document_id': _document_id(target),
    }


def _check_target_doc(design, requested_doc_id, require_doc_id=False):
    """Verify `requested_doc_id` matches the active Fusion document; return an error dict on mismatch or None."""
    active_doc = _doc_of(design)
    active_id = _document_id(active_doc)
    active_name = str(getattr(active_doc, 'name', '') or '') if active_doc is not None else ''
    req = str(requested_doc_id or '').strip()
    if not req:
        if require_doc_id:
            return {
                'ok': False,
                'code': 'document_id_required',
                'error': (
                    f'document_id is required to prevent writing to the wrong Fusion 360 document. '
                    f'Active document is "{active_name}" (document_id="{active_id}"). '
                    f'Call list_documents or get_overview first and pass document_id.'
                ),
                'active_document': active_name,
                'active_document_id': active_id,
            }
        return None
    if active_id and active_id == req:
        return None
    # Unsaved-to-saved continuity: allow creationId match unless a different open doc has exact id == req
    exact_other = next(
        (d for d in _open_documents(design) if not _same_doc(d, active_doc) and _document_id(d) == req),
        None,
    )
    if exact_other is None and _doc_matches(active_doc, req):
        return None
    other_doc = exact_other or _find_open_doc(req, design)
    if _same_doc(other_doc, active_doc):
        other_doc = None
    target_name = str(getattr(other_doc, 'name', '') or '') if other_doc is not None else ''
    target_desc = f' "{target_name}"' if target_name else ''
    hint = (
        f'That document is still open in Fusion 360 — call activate_document(document_id="{req}") '
        f'or ask the user to switch tabs before retrying.'
        if other_doc is not None else
        'That document is not currently open in Fusion 360; ask the user to open or switch to it before retrying.'
    )
    return {
        'ok': False,
        'code': 'document_mismatch',
        'error': (
            f'Active Fusion 360 document is "{active_name}" (document_id="{active_id}"), '
            f'not target document{target_desc} (document_id="{req}"). {hint}'
        ),
        'active_document': active_name,
        'active_document_id': active_id,
        'requested_document_id': req,
        'target_document': target_name or None,
        'target_is_open': other_doc is not None,
    }


def _handle_service_op(op, payload, slot):
    """Main thread: execute a service host operation. Return (result, defer_slot_signal)."""
    design, store = _active_design(), _store()
    if op == 'list_documents':
        return _list_documents(design, store), False
    if op == 'activate_document':
        return _activate_document(payload.get('document_id'), design), False
    if op == 'tool':
        if not design:
            return {'error': 'No Fusion 360 design is open.'}, False
        name = str(payload.get('name') or '')
        targs = payload.get('args') if isinstance(payload.get('args'), dict) else {}
        local_kits = [k for k in toolbox.get_all_toolkits() if getattr(k, 'main_thread', True)]
        kit = toolbox.owner(name, local_kits)
        if not kit:
            return {'error': f'There is no tool called "{name}".'}, False
        if _in_build:
            res = toolbox.run(kit, name, targs, _tool_context(kit, design, store, progress=None))
            return res, False
        prog = _dialog_progress(heading='VibeShaper — Inspecting', slot=slot, force_dialog=True)
        try:
            res = toolbox.run(kit, name, targs, _tool_context(kit, design, store, progress=prog))
        finally:
            prog.close()
        _save_store_later()
        return res, False
    if op == 'get_current_dsl':
        if not design or not store:
            return {'error': 'No Fusion 360 design is open.'}, False
        c = store.active()
        v = c.current_version() if c else None
        if not c or not v:
            return {'error': 'There is no built VibeShaper design in the active chat yet.', **_doc_meta(design)}, False
        return {
            'ok': True, **_doc_meta(design), 'chat_id': c.id, 'title': c.title,
            'version': v['n'], 'placement': v.get('placement'),
            'feature_count': v.get('feature_count', 0),
            'parameters': v['dsl'].get('parameters', {}),
            'dsl': v['dsl'],
        }, False
    if op == 'set_parameter':
        if _busy():
            return {'error': 'Wait for the current build to finish.'}, False
        if not design or not store:
            return {'error': 'No Fusion 360 design is open.'}, False
        err = _check_target_doc(design, payload.get('document_id'), bool(payload.get('require_document_id')))
        if err:
            return err, False
        chat_id = str(payload.get('chat_id') or '').strip()
        if chat_id:
            c = store.get(chat_id)
            if c is None:
                return {'ok': False, 'code': 'chat_not_found',
                        'error': f'Chat "{chat_id}" does not exist in the active document.',
                        **_doc_meta(design)}, False
            store.switch(c.id)
        else:
            c = store.active()
        v = c.current_version() if c else None
        if not c or not v:
            return {'error': 'There is no built design yet.', **_doc_meta(design)}, False
        name, expr = str(payload.get('name') or ''), str(payload.get('expression') or '').strip()
        pmap = v.get('param_map') or {}
        if name not in (v.get('dsl') or {}).get('parameters', {}):
            rev_pmap = {fn: dn for dn, fn in pmap.items()}
            if name in rev_pmap:
                name = rev_pmap[name]
        fusion_name = pmap.get(name, name)
        p = design.userParameters.itemByName(fusion_name)
        if not p:
            return {'error': f'Parameter "{fusion_name}" is not in the design.'}, False
        if not design.unitsManager.isValidExpression(expr, p.unit):
            return {'error': f'"{expr}" is not a valid {p.unit or "number"} expression.'}, False
        if name not in (v.get('dsl') or {}).get('parameters', {}):
            return {'error': f'Parameter "{name}" is not in the current DSL.'}, False
        p.expression = expr
        d = c.set_param_in_current(name, expr)
        _save_store()
        _emit_chat(c)
        if name in dsl.placement_parameters(v['dsl']):
            t = c.add_assistant_turn('json')
            _new_job(c, t, provider_id='-', model='', messages=None, dsl=json.loads(json.dumps(d)),
                     replace=True, service_slot=slot)
            _emit_chat(c)
            _prepare_build(c, t, confirmed=True)
            return None, True
        return {'ok': True, 'name': name, 'expression': expr, 'version': v['n'],
                'chat_id': c.id, **_doc_meta(design)}, False
    if op == 'get_bom':
        if not design or not store:
            return {'error': 'No Fusion 360 design is open.'}, False
        return {**_bom_payload(), **_doc_meta(design)}, False
    if op == 'sync_dsl':
        if not design or not store:
            return {'ok': False, 'error': 'No Fusion 360 design is open.'}, False
        err = _check_target_doc(design, payload.get('document_id'), bool(payload.get('require_document_id')))
        if err:
            return err, False
        return _sync_active_version(design, store, chat_id=str(payload.get('chat_id') or '').strip() or None), False
    if op == 'import_dsl':
        if not design or not store:
            return {'ok': False, 'error': 'No Fusion 360 design is open.'}, False
        err = _check_target_doc(design, payload.get('document_id'), bool(payload.get('require_document_id')))
        if err:
            return err, False
        target_ent = None
        comp_name = str(payload.get('component') or '').strip()
        if comp_name and design:
            root = getattr(design, 'rootComponent', None)
            if root is not None:
                if getattr(root, 'name', '') == comp_name:
                    target_ent = root
                else:
                    occs = getattr(root, 'allOccurrences', None) or getattr(root, 'occurrences', None)
                    for i in range(getattr(occs, 'count', 0)):
                        o = occs.item(i)
                        if getattr(o, 'name', '') == comp_name or getattr(getattr(o, 'component', None), 'name', '') == comp_name:
                            target_ent = o
                            break
        return _import_into_chat(design, store, target_entity=target_ent, new_chat=bool(payload.get('new_chat', False))), False
    if op == 'build_dsl':
        if _busy():
            return {'ok': False, 'error': 'VibeShaper is currently busy with another build.'}, False
        if not design or not store:
            return {'ok': False, 'error': 'Open a Fusion 360 design first.'}, False
        err = _check_target_doc(design, payload.get('document_id'), bool(payload.get('require_document_id')))
        if err:
            return err, False
        raw = payload.get('dsl')
        src_path = str(payload.get('path') or '').strip()
        base_dir = payload.get('base_dir')
        try:
            if src_path:
                d = dsl.load(src_path)
                dsl.validate(json.loads(json.dumps(d)))
            elif raw is not None:
                text = raw if isinstance(raw, str) else json.dumps(raw)
                d = _parse_dsl(text, base_dir=base_dir)
            else:
                raise ValueError('provide either "dsl" or "path"')
        except Exception as e:
            return {'ok': False, 'error': f'DSL validation failed: {e}'}, False
        chat_id = str(payload.get('chat_id') or '').strip()
        if payload.get('new_chat'):
            c = store.new_chat()
        elif chat_id:
            c = store.get(chat_id)
            if c is None:
                return {'ok': False, 'code': 'chat_not_found',
                        'error': f'Chat "{chat_id}" does not exist in the active document.',
                        **_doc_meta(design)}, False
            store.switch(c.id)
        else:
            c = store.ensure_active()
        if payload.get('mode') in BUILD_MODES:
            c.target['mode'] = payload['mode']
        c.add_user_turn(json.dumps(d))
        t = c.add_assistant_turn('json')
        _new_job(c, t, provider_id='-', model='', messages=None, dsl=d, replace=True,
                 force_rebuild=bool(payload.get('force_rebuild', False)), service_slot=slot)
        if payload.get('new_chat') or chat_id:
            _emit_state()
        else:
            _emit_chat(c)
        _prepare_build(c, t, confirmed=True)
        return None, True
    return {'error': f'Unknown service operation "{op}".'}, False


def _validate_dsl_any(raw=None, path=None, base_dir=None):
    try:
        src_path = str(path or '').strip()
        if src_path:
            d = dsl.load(src_path)
        elif raw is not None:
            d = json.loads(raw) if isinstance(raw, str) else json.loads(json.dumps(raw))
            d = dsl.resolve_includes(d, base_dir=base_dir)
        else:
            raise ValueError('provide either "dsl" or "path"')
        dsl.validate(json.loads(json.dumps(d)))
        steps = dsl.count_steps(d)
        return {'valid': True, 'steps': steps, 'parameters': len(d.get('parameters') or {})}
    except Exception as e:
        return {'valid': False, 'error': str(e)}


def _service_host():
    local_kits = [k for k in toolbox.get_all_toolkits() if getattr(k, 'main_thread', True)]
    return services.ServiceHost(
        tools=lambda: toolbox.specs(local_kits),
        run_tool=lambda name, args, on_progress=None: _service_main_call(
            'tool', {'name': name, 'args': args}, timeout=120, on_progress=on_progress,
        ),
        dsl_spec=lambda: llm.SYSTEM,
        validate_dsl=_validate_dsl_any,
        build_dsl=lambda raw=None, new_chat=False, mode=None, document_id=None, chat_id=None, require_document_id=False, on_progress=None, path=None, base_dir=None, force_rebuild=False: _service_main_call(
            'build_dsl',
            {'dsl': raw, 'path': path, 'base_dir': base_dir, 'new_chat': bool(new_chat), 'mode': mode,
             'force_rebuild': bool(force_rebuild),
             'document_id': document_id, 'chat_id': chat_id, 'require_document_id': bool(require_document_id)},
            timeout=120, on_progress=on_progress,
        ),
        get_current_dsl=lambda: _service_main_call('get_current_dsl'),
        set_parameter=lambda name, expr, document_id=None, chat_id=None, require_document_id=False: _service_main_call(
            'set_parameter',
            {'name': name, 'expression': expr,
             'document_id': document_id, 'chat_id': chat_id, 'require_document_id': bool(require_document_id)},
        ),
        get_bom=lambda: _service_main_call('get_bom'),
        sync_dsl=lambda document_id=None, chat_id=None, require_document_id=False: _service_main_call(
            'sync_dsl',
            {'document_id': document_id, 'chat_id': chat_id, 'require_document_id': bool(require_document_id)},
        ),
        import_dsl=lambda component=None, new_chat=False, document_id=None, require_document_id=False: _service_main_call(
            'import_dsl',
            {'component': component, 'new_chat': bool(new_chat),
             'document_id': document_id, 'require_document_id': bool(require_document_id)},
        ),
        list_documents=lambda: _service_main_call('list_documents'),
        activate_document=lambda document_id: _service_main_call('activate_document', {'document_id': document_id}),
        log=_log,
    )


def _start_services():
    s = _load_settings()
    host = _service_host()
    for sv in services.get_all_services():
        entry = (s.get('services') or {}).get(sv.id) or _service_entry(sv)
        try:
            sv.apply(entry['values'], host)
        except Exception as e:
            _log(f'VibeShaper: service {sv.id} apply error: {e}')


def _stop_services():
    for sv in services.get_all_services():
        try:
            sv.stop()
        except Exception:
            pass


class _ToolRequest(adsk.core.CustomEventHandler):
    """Main thread: run a tool for the worker or a service plugin and record it on the turn."""

    def notify(self, args):
        result = {'error': 'The tool could not run.'}
        slot = None
        defer = False
        try:
            r = json.loads(args.additionalInfo)
            slot = _tool_waits.pop(r.get('key'), None)
            if slot is None:
                return  # the worker gave up (stopped or timed out)
            if 'service_op' in r:
                result, defer = _handle_service_op(r['service_op'], r.get('payload') or {}, slot)
                return
            name, targs = r.get('name', ''), r.get('args') or {}
            design, store = _active_design(), _store()
            if r.get('job') != _job.get('id'):
                result = {'error': 'This request was cancelled.'}
            elif not design:
                result = {'error': 'No design is open.'}
            elif not (kit := toolbox.owner(name, _job_toolkits())):
                result = {'error': f'There is no tool called "{name}".'}
            else:
                result = r['pre_result'] if 'pre_result' in r else toolbox.run(kit, name, targs, _tool_context(kit, design, store))
                c, t = _job_target()
                if t:
                    entry = {'name': name, 'label': toolbox.label(kit, name, targs, result)}
                    t.setdefault('tools', []).append(entry)
                    _emit({'type': 'stream', 'chat_id': c.id, 'turn_id': t['id'], 'tool': entry})
                    _save_store_later()
        except Exception:
            _log('VibeShaper: tool error\n' + traceback.format_exc())
        finally:
            if slot is not None and not defer:
                slot['result'] = result
                slot['event'].set()


class _Progress(adsk.core.CustomEventHandler):
    def notify(self, args):
        try:
            r = json.loads(args.additionalInfo)
            if r.get('job') != _job.get('id'):
                return
            c, t = _job_target()
            if not t:
                return
            ev = {'type': 'stream', 'chat_id': c.id, 'turn_id': t['id']}
            if r.get('thought'):
                t['thought'] = (t.get('thought') or '') + r['thought']
                ev['thought_append'] = r['thought']
            if r.get('writing') and t.get('status') == 'thinking':
                t['status'] = ev['status'] = 'writing'
            if r.get('writing'):
                t['chars'] = ev['chars'] = r.get('chars', 0)
            _emit(ev)
        except Exception:
            _log('VibeShaper: progress error\n' + traceback.format_exc())


class _Result(adsk.core.CustomEventHandler):
    """Model reply arrived (main thread)."""

    def notify(self, args):
        try:
            r = json.loads(args.additionalInfo)
            if r.get('job') is not None and r.get('job') != _job.get('id'):
                return  # a stopped/replaced job finishing late
            c, t = _job_target()
            if not t:
                _finish_job()
                return
            if r.get('stopped'):
                t['status'] = 'stopped'
                c.rollback_model_request(t)
                _finish_job()
                _save_store()
                _emit_chat(c)
                return
            if 'error' in r:
                _fail_turn(c, t, r['error'])
                return
            cur = c.current_version()
            if t.get('review') and cur and cur.get('dsl') == r['dsl']:
                c.commit_model_success(t, r['dsl'])
                t.update(status='done', version=cur['n'], unchanged=True)
                _log(f'VibeShaper: reviewed v{cur["n"]} (no changes needed)')
                _log_transcript(r['dsl'], None)
                _finish_job()
                _save_store_later()
                _emit_chat(c)
                return
            _job['dsl'] = r['dsl']
            _log('VibeShaper DSL:\n' + json.dumps(r['dsl']))
            _prepare_build(c, t)
        except Exception:
            c, t = _job_target()
            if t:
                _fail_turn(c, t, traceback.format_exc())


class _ModelsReady(adsk.core.CustomEventHandler):
    def notify(self, args):
        try:
            r = json.loads(args.additionalInfo)
            if r.get('models'):
                _models_cache[r['provider']] = r['models']
            _emit({'type': 'models', **r})
        except Exception:
            pass


# ---------------------------------------------------------------- building

def _prepare_build(c, t, confirmed=False):
    """Decide whether the new design replaces the chat's current version, then build."""
    try:
        design = _design()
        prev = _live_version(c, design)
        if prev and not confirmed:
            n_after = dsl.user_features_after(design, prev['group_name'], prev.get('synced_tokens', ()))
            if n_after:
                t['status'] = 'confirm'
                t['confirm'] = {'count': n_after}
                _save_store()
                _emit_chat(c)
                return
        if _job.get('replace') is None:
            _job['replace'] = prev is not None
        t['status'] = 'building'
        t.pop('confirm', None)
        _emit({'type': 'stream', 'chat_id': c.id, 'turn_id': t['id'], 'status': 'building'})
    except Exception:
        _handle_build_failure(traceback.format_exc(), heal=False, title='Could not prepare the build')
        return
    try:
        cmd_def = _app().userInterface.commandDefinitions.itemById(BUILD_ID)
        if not cmd_def:
            raise RuntimeError(f"Command definition '{BUILD_ID}' not found")
        cmd_def.execute()
    except Exception:
        _handle_build_failure(traceback.format_exc(), heal=False)


class _BuildCreated(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        cmd = args.command
        _keep(_BuildExecute(), cmd.execute)
        _keep(_BuildFailed(), cmd.executeFailed)


def _build_progress(c, t, job_id=None, title=''):
    """progress(done, total, label) for dsl.execute: updates VibeShaper's dedicated Fusion
    ProgressDialog (when the VibeShaper panel is closed), the VibeShaper side panel (when open),
    and any waiting service progress callback."""
    expected = _job.get('id') if job_id is None else job_id
    heading = f'VibeShaper — {title}' if title else 'VibeShaper'
    return _dialog_progress(
        heading=heading,
        force_dialog=False,
        check_job=expected,
        on_step=lambda done, total, text: _emit({
            'type': 'stream', 'chat_id': c.id, 'turn_id': t['id'],
            'progress': {'done': done, 'total': total, 'label': text},
        }),
    )


class _BuildExecute(adsk.core.CommandEventHandler):
    def notify(self, args):
        importlib.reload(materials)
        _reload_plugins(features)  # live hot-load feature/entity plugin edits
        _reload_plugins(joints)  # live hot-load joint plugin edits
        _reload_plugins(shapes)  # live hot-load shape plugin edits
        importlib.reload(dsl)  # live hot-load dsl.py edits without restarting add-in
        job_id = _job.get('id')
        c, t = _job_target()
        d = _job.get('dsl')
        if not job_id or not t or not d:
            return
        _job['build_failed_handled'] = False
        stage = 'place'
        occ = None
        global _in_build, _deferred_save
        progress = _build_progress(c, t, job_id, title=_component_name(c, d))
        _in_build = True
        _autosave_saved = _defer_autosave()
        try:
            design = _design()
            prev = _live_version(c, design)
            replaced = None
            mode = _mode(c)
            comp = None
            placement = {'mode': 'new_body', 'label': None}
            if mode == 'component' and dsl.supports_components(design):
                try:
                    last_v = prev or c.current_version()
                    prev_label = (last_v.get('placement') or {}).get('label') if last_v else None
                    occ = dsl.ensure_component(design, c.target.get('occ'), _component_name(c, d), prev_name=prev_label)
                    comp = occ.component
                    placement = {'mode': mode, 'label': comp.name}
                except dsl.ComponentsNotAllowed:
                    _log('VibeShaper: this document holds one component; building as new bodies')
            n = (c.versions[-1]['n'] + 1) if c.versions else 1
            store = _store()
            other_chat_params = {
                p for ch in store.chats if ch.id != c.id
                for vr in ch.versions for p in (vr.get('param_map') or {}).values()
            }
            hist_chat_params = []
            _seen_hp = set()
            for vr in c.versions:
                for p in (vr.get('param_map') or {}).values():
                    if p not in other_chat_params and p not in _seen_hp:
                        _seen_hp.add(p)
                        hist_chat_params.append(p)
            if _job.get('replace'):
                prev_pvals = set((prev.get('param_map') or {}).values()) if prev else set()
                orphan_params = [p for p in hist_chat_params if p not in prev_pvals]
                if orphan_params:
                    dsl.delete_user_params(design, orphan_params)
            info = None
            can_delta = (
                _job.get('replace') and prev and not _job.get('force_rebuild')
                and bool(prev.get('manifest')) and not prev.get('synced_tokens')
                and ((prev.get('placement') or {}).get('mode') in (None, placement['mode']))
            )
            if can_delta:
                stage = 'build'
                try:
                    info = dsl.apply_delta(design, prev, d, group_name=c.group_name(n), comp=comp, progress=progress)
                    replaced = prev['n']
                except dsl.DeltaFallback as df:
                    _log(f'VibeShaper: incremental delta fallback ({df}); doing full rebuild')
                    info = None
            if info is None:
                stage = 'replace'
                if _job.get('replace') and prev:
                    progress(0, 1, f'Removing v{prev["n"]}')
                    del_params = list(prev.get('param_map', {}).values()) + [
                        p for p in hist_chat_params if p not in set((prev.get('param_map') or {}).values())
                    ]
                    removed = dsl.delete_version(design, prev['group_name'], del_params,
                                                 prev.get('occurrences', []), prev.get('synced_tokens', ()),
                                                 progress=progress)
                    if c.group_name(n) != prev['group_name']:
                        dsl.delete_version(design, c.group_name(n), (), (), ())
                    if removed:
                        replaced = prev['n']
                    if removed == 'suppressed':
                        _log(f'VibeShaper: Fusion would not delete v{prev["n"]}; suppressed it instead')
                stage = 'build'
                info = dsl.execute(design, d, group_name=c.group_name(n), comp=comp, progress=progress)
            if _job.get('replace') and hist_chat_params:
                active_pvals = set((info.get('param_map') or {}).values())
                stale_params = [p for p in hist_chat_params if p not in active_pvals]
                if stale_params:
                    dsl.delete_user_params(design, stale_params)
            if _job.get('id') != job_id:
                raise InterruptedError('Build stopped')
        except InterruptedError:
            _job['build_failed_handled'] = True
            args.executeFailed = True  # Fusion rolls back the whole command, including the delete
            t['status'] = 'stopped'
            _finish_job({'ok': False, 'error': 'Build stopped by user.'})
            _log('VibeShaper: build stopped by user')
            _save_store_later()
            _emit_chat(c)
            return
        except Exception:
            _job['build_failed_handled'] = True
            err = traceback.format_exc()
            args.executeFailed = True  # Fusion rolls back the whole command, including the delete
            # Not the design's fault: asking the model to "fix" these would only waste attempts.
            if isinstance(sys.exc_info()[1], dsl.ComponentsNotAllowed):
                _handle_build_failure(err, heal=False, title='This document holds one component (a Part Design), '
                                                             'so a design with components can’t be built here')
            elif stage == 'replace':
                _handle_build_failure(err, heal=False, title='Could not remove the previous version')
            elif stage == 'place':
                _handle_build_failure(err, heal=False, title='Could not place the design')
            else:
                _handle_build_failure(err)
            return
        finally:
            progress.close()
            _restore_autosave(_autosave_saved)
            _in_build = False
            if _deferred_save:
                _deferred_save = False
                _save_store_later()

        source = {'model': 'model', 'json': 'json', 'restore': 'restore'}.get(t.get('kind'), 'model')
        if occ is not None:
            c.target['occ'] = occ.entityToken
        v = c.add_version(d, source, group_name=info['group_name'], param_map=info['param_map'],
                          feature_count=info['feature_count'], placement=placement,
                          occurrences=info.get('occurrences'), manifest=info.get('manifest'))
        t.update(status='done', version=v['n'], replaced=replaced)
        if t.get('kind') == 'model':
            c.commit_model_success(t, d)
        else:
            c.note_manual_design(d)
        _log(f'VibeShaper: built v{v["n"]} (attempt {_job.get("builds", 0) + 1})')
        _log_transcript(d, None)
        res_payload = {
            'ok': True, **_doc_meta(design), 'chat_id': c.id, 'title': c.title, 'version': v['n'],
            'replaced': replaced, 'feature_count': v['feature_count'], 'placement': placement,
        }
        if info.get('delta'):
            res_payload['delta'] = info['delta']
        _finish_job(res_payload)
        _save_store_later()
        _emit_chat(c)
        if _bom_target.get('chat_id') in (None, c.id):
            _bom_target['chat_id'] = c.id
            _bom_target['version_n'] = v['n']
            _refresh_bom()


class _BuildFailed(adsk.core.CommandEventHandler):
    """Fusion rolled back the failed transaction."""

    def notify(self, args):
        if _job.get('build_failed_handled'):
            _job['build_failed_handled'] = False
            return
        _handle_build_failure(traceback.format_exc().strip() or 'Build failed')


def _log_transcript(d, err):
    try:
        msgs = _job.get('messages') or []
        prompt = next((m['content'] for m in reversed(msgs) if m['role'] == 'user'), '[JSON]')
        c, t = _job_target()
        llm.log_transcript(_job.get('provider_id', '-'), _job.get('model', ''), prompt, json.dumps(d or {}),
                           (t or {}).get('thought', ''), error=err, attempt=_job.get('builds', 0) + 1)
    except Exception as e:
        _log(f'VibeShaper: log_transcript error: {e}')


def _short_error(err):
    lines = [ln for ln in str(err).strip().splitlines() if ln.strip()]
    return lines[-1] if lines else 'Build failed'


def _handle_build_failure(err, heal=True, title='Build failed'):
    err = str(err).strip()
    c, t = _job_target()
    if not t:
        _finish_job()
        return
    _job['builds'] = _job.get('builds', 0) + 1
    attempt = _job['builds']
    _log(f'VibeShaper: build failed (attempt {attempt}):\n{err}')
    _log_transcript(_job.get('dsl'), err)

    can_heal = heal and t.get('kind') == 'model' and attempt <= int(_general()['auto_fix']) and _job.get('messages')
    if not can_heal:
        _fail_turn(c, t, f'{title}: {_short_error(err)}\n\n{err}')
        return

    # Self-healing: show the error to the model and ask for a corrected design.
    t.setdefault('attempts', []).append({'error': _short_error(err)})
    t['status'] = 'thinking'
    assistant_msg = {'role': 'assistant', 'content': json.dumps(_job.get('dsl', {}))}
    if _job['messages'] and _job['messages'][-1].get('role') == 'assistant':
        _job['messages'][-1] = assistant_msg
    else:
        _job['messages'].append(assistant_msg)
    _job['messages'].append({'role': 'user', 'content': (
        f'The design produced an error in Autodesk Fusion 360:\n{err}\n'
        'Fix the error and output the complete corrected JSON DSL.')})
    _job['dsl'] = None
    _save_store_later()
    _emit({'type': 'stream', 'chat_id': c.id, 'turn_id': t['id'], 'status': 'thinking',
           'attempt_error': _short_error(err)})
    _start_worker()


# ---------------------------------------------------------------- actions from the panel

def _mode(c):
    """The chat's build mode, or the default from Settings."""
    m = c.target.get('mode')
    return m if m in BUILD_MODES else _general().get('default_mode', 'component')


def _component_name(c, d):
    name = str(d.get('name') or '').replace('_', ' ').strip() or c.title
    return name[:40].strip() or 'VibeShaper part'


REVIEW_PROMPT = (
    'Attached are 4 rendered viewport views (isometric, front, right, top) and the built geometry summary of the current design. '
    'Carefully inspect both the images and the body bounding boxes against my request:\n'
    '1. Disconnected or floating bodies: a single part must be 1 connected solid body, not separate floating bodies '
    '(check that extrusions across a centered width w start at offset "-w / 2" with distance "w", not "+w / 2").\n'
    '2. Missing cuts or holes: check that cuts starting on a top/offset face use a negative distance ("-t") into the body '
    'rather than cutting into empty air, and that clips/clamps have a snap opening gap if needed.\n'
    '3. Proportions, orientation, and feature alignment.\n'
    'If anything is wrong, fix it and output the complete corrected JSON DSL; only output the current JSON DSL unchanged '
    'if both the images and bounding boxes match the request.'
)


def _start_model_turn(c, t, text, review=False):
    s = _load_settings()
    prov_id = s['selection']['provider']
    prov = providers.get_provider(prov_id) if prov_id else None
    if not prov:
        return _fail_turn(c, t, 'No model provider is selected. Pick a model from the menu at the top of the panel.')
    entry = s['providers'][prov_id]
    values, model = entry['values'], entry['model']
    if not prov.is_configured(values):
        return _fail_turn(c, t, f'{prov.name} is not set up yet. Open Settings (gear icon) → {prov.name}.')
    if not model:
        return _fail_turn(c, t, 'No model selected. Pick one from the model menu at the top of the panel.')

    think = entry['model_options'].get(model, {}).get('think', False)
    info = _model_info(prov_id, model)
    if info is not None and not info.get('thinking'):
        think = False  # the provider says this model can't
    caps = _capabilities(info)
    if review:
        if info is not None and not info.get('images'):
            return _fail_turn(c, t, f'{model} does not support image input. Pick a vision-capable model to review views.')
        caps = set(caps) | {'images'}
    kits = toolbox.usable(caps)
    review_images = []
    reviewed_kit_ids = set()
    if review:
        design, store = _active_design(), _store()
        if design:
            for k in kits:
                prog = _dialog_progress(heading='VibeShaper — Inspecting', force_dialog=True)
                try:
                    snap = toolbox.review(k, _tool_context(k, design, store, progress=prog))
                finally:
                    prog.close()
                if not snap:
                    continue
                reviewed_kit_ids.add(k.id)
                if snap.get('label'):
                    t.setdefault('tools', []).append({'name': snap.get('name', k.id), 'label': snap['label']})
                if isinstance(snap.get('images'), list):
                    review_images.extend(snap['images'])
    offer_kits = [k for k in kits if k.id not in reviewed_kit_ids]
    use_tools = 'tools' in caps and bool(toolbox.specs(offer_kits))
    c.begin_model_request(text, t)
    messages = c.model_messages(llm.system_prompt(tools=use_tools, notes=toolbox.prompt(offer_kits) if use_tools else ''))
    if not use_tools or review:
        messages[-1] = dict(messages[-1], content=llm.with_design_context(messages[-1]['content'], _design_summary(kits)))
    if review_images:
        messages[-1] = dict(messages[-1], images=review_images)
    _new_job(c, t, provider_id=prov_id, values=values, model=model, think=think,
             toolkits=[k.id for k in offer_kits] if use_tools else [], messages=messages, replace=None)
    _save_store()
    _emit_chat(c)
    _start_worker()


def _design_summary(toolkits):
    """For models that can't call tools: what the toolkits can tell about the open design ('' if nothing)."""
    design, store = _active_design(), _store()
    if not design:
        return ''
    parts = [toolbox.summary(k, _tool_context(k, design, store)) for k in toolkits]
    return '\n\n'.join(p for p in parts if p)


def _parse_dsl(text, base_dir=None):
    d = json.loads(text)
    d = dsl.resolve_includes(d, base_dir=base_dir)
    dsl.validate(json.loads(json.dumps(d)))  # validate a copy; validate() may fill in defaults
    return d


def _start_json_turn(c, t, d):
    _new_job(c, t, provider_id='-', model='', messages=None, dsl=d, replace=None)
    _emit_chat(c)
    _prepare_build(c, t)


def _act_send(data):
    text = str(data.get('text', '')).strip()
    if not text or _busy():
        return
    _design()
    store = _store()
    c = store.ensure_active()
    c.add_user_turn(text)
    if chat.looks_like_json(text):
        t = c.add_assistant_turn('json')
        try:
            d = _parse_dsl(text)
        except Exception as e:
            t.update(status='error', error=f'This JSON can’t be built: {e}')
            _save_store()
            _emit_chat(c)
            return
        _start_json_turn(c, t, d)
    else:
        t = c.add_assistant_turn('model')
        _start_model_turn(c, t, text)


def _act_retry(data):
    if _busy():
        return
    store = _store()
    c = store.active() if store else None
    t = c.turn(data.get('turn_id')) if c else None
    if not t or t.get('kind') != 'model' or not t.get('request'):
        return
    t.update(status='thinking', thought='', attempts=[], error=None, chars=0, tools=[])
    _start_model_turn(c, t, t['request'], review=bool(t.get('review')))


def _act_review(_data):
    if _busy():
        return
    design = _design()
    store = _store()
    c = store.active() if store else None
    if not c or not c.current_version() or not design:
        return _toast('Build a design first before reviewing')
    c.add_user_turn('Review the current design views and fix any visual or geometric issues.')
    t = c.add_assistant_turn('model', review=True)
    _start_model_turn(c, t, REVIEW_PROMPT, review=True)


def _act_sync(_data):
    if _busy():
        return
    res = _sync_active_version(_active_design(), _store())
    if not res.get('ok'):
        return _toast(res.get('error') or 'Could not sync manual changes')
    _toast(res.get('summary') or 'Synced manual changes')


def _act_import_design(_data):
    if _busy():
        return
    res = _import_into_chat(_active_design(), _store(), target_entity=None, new_chat=False)
    if not res.get('ok'):
        return _toast(res.get('error') or 'Could not import from Fusion 360')
    _toast(res.get('summary') or 'Imported into VibeShaper')


def _act_stop(_data):
    if not _busy():
        return
    _stop_worker()
    c, t = _job_target()
    _job['id'] = None  # ignore anything the worker still sends
    if t:
        t['status'] = 'stopped'
        if t.get('kind') == 'model':
            c.rollback_model_request(t)
    _finish_job()
    _save_store()
    if c:
        _emit_chat(c)


def _act_confirm_replace(data):
    c, t = _job_target()
    if not t or t.get('id') != data.get('turn_id') or t.get('status') != 'confirm':
        return
    choice = data.get('choice')
    if choice == 'cancel':
        return _act_stop({})
    _job['replace'] = choice == 'replace'
    _prepare_build(c, t, confirmed=True)


def _act_apply_json(data):
    if _busy():
        return
    text = str(data.get('text', ''))
    _design()
    store = _store()
    c = store.ensure_active()
    try:
        d = _parse_dsl(text)
    except Exception as e:
        _toast(f'Can’t build this JSON: {e}')
        return
    c.add_user_turn(json.dumps(d))
    t = c.add_assistant_turn('json')
    _start_json_turn(c, t, d)


def _act_open_json(_data):
    if _busy():
        return
    store = _store()
    if not store:
        return _toast('Open a design first')
    ui = _app().userInterface
    dlg = ui.createFileDialog()
    dlg.title = 'Open VibeShaper Design'
    dlg.filter = 'VibeShaper / JSON (*.json;*.vshaper);;JSON file (*.json);;VibeShaper Design (*.vshaper);;All files (*.*)'
    if dlg.showOpen() != adsk.core.DialogResults.DialogOK or not getattr(dlg, 'filename', ''):
        return
    src = pathlib.Path(dlg.filename)
    try:
        d = dsl.load(src)
        dsl.validate(json.loads(json.dumps(d)))
    except Exception as e:
        return _toast(f'Invalid JSON ({src.name}): {e}')
    c = store.ensure_active()
    c.add_user_turn(json.dumps(d))
    t = c.add_assistant_turn('json')
    _start_json_turn(c, t, d)


def _act_save_json(data):
    text = str(data.get('text', '')).strip()
    if not text:
        return
    try:
        d = json.loads(text)
        formatted = json.dumps(d, indent=2) + '\n'
    except Exception:
        d = {}
        formatted = text
    store = _store()
    c = store.active() if store else None
    raw_name = str(d.get('name') or (c.title if c else '') or 'part')
    slug = ''.join(ch if ch.isalnum() or ch in '-_' else '-' for ch in raw_name.lower()).strip('-') or 'part'
    ver = data.get('n') or (c.current if c else None)
    suffix = f'-v{ver}' if ver else ''
    ui = _app().userInterface
    dlg = ui.createFileDialog()
    dlg.title = 'Save VibeShaper Design'
    dlg.filter = 'VibeShaper Design (*.vshaper);;JSON file (*.json);;All files (*.*)'
    dlg.initialFilename = f'{slug}{suffix}.vshaper'
    if dlg.showSave() == adsk.core.DialogResults.DialogOK and getattr(dlg, 'filename', ''):
        out = pathlib.Path(dlg.filename)
        out.write_text(formatted, encoding='utf-8')
        _toast(f'Saved {out.name}')


def _insert_dsl_file(path):
    """Read, validate, and build a .vshaper / .json DSL file into a new chat in the active design."""
    if _busy():
        return _toast('Wait for the current build, or stop it first')
    p = pathlib.Path(path).resolve()
    d = dsl.load(p)
    dsl.validate(json.loads(json.dumps(d)))
    if not d.get('name') and p.stem:
        d['name'] = p.stem
    _design()
    _show_palette()
    store = _store()
    c = store.new_chat()
    c.add_user_turn(json.dumps(d))
    t = c.add_assistant_turn('json')
    _start_json_turn(c, t, d)


def _act_restore_version(data):
    if _busy():
        return
    _design()
    store = _store()
    c = store.active() if store else None
    v = c.version(int(data.get('n'))) if c else None
    if not v:
        return
    t = c.add_assistant_turn('restore', restored_from=v['n'])
    _start_json_turn(c, t, json.loads(json.dumps(v['dsl'])))


def _act_set_param(data):
    name, expr = str(data.get('name', '')), str(data.get('expr', '')).strip()

    def reply(ok, error=None, c=None):
        ev = {'type': 'param', 'name': name, 'ok': ok}
        if error:
            ev['error'] = error
        if c:
            ev['chat'] = c.to_view()
        _emit(ev)

    if _busy():
        return reply(False, 'Wait for the current build to finish.')
    design = _design()
    store = _store()
    c = store.active() if store else None
    v = c.current_version() if c else None
    if not v:
        return reply(False, 'There is no built design yet.')
    fusion_name = v.get('param_map', {}).get(name, name)
    p = design.userParameters.itemByName(fusion_name)
    if not p:
        return reply(False, f'Parameter {fusion_name} is no longer in the design.')
    if not design.unitsManager.isValidExpression(expr, p.unit):
        return reply(False, f'“{expr}” isn’t a valid {p.unit or "number"} expression.')
    try:
        p.expression = expr
    except Exception as e:
        return reply(False, f'Fusion rejected it: {e}')
    moves_parts = name in dsl.placement_parameters(v['dsl'])
    d = c.set_param_in_current(name, expr)
    _save_store()
    reply(True, c=c)
    if moves_parts:  # Fusion doesn't move a placed copy when a parameter changes; rebuild to move it
        _start_json_turn(c, c.add_assistant_turn('json'), json.loads(json.dumps(d)))
    elif _bom_target.get('chat_id') in (None, c.id):
        _refresh_bom()


def _act_validate_json(data):
    try:
        d = _parse_dsl(str(data.get('text', '')))
        _emit({'type': 'json_check', 'ok': True, 'steps': dsl.count_steps(d)})
    except Exception as e:
        _emit({'type': 'json_check', 'ok': False, 'error': str(e)})


def _act_new_chat(_data):
    if _busy():
        return
    store = _store()
    if not store:
        return _toast('Open a design first')
    c = store.new_chat()
    _save_store()
    _emit_chat(c)


def _act_switch_chat(data):
    if _busy():
        return _toast('Wait for the current build, or stop it first')
    store = _store()
    if not store:
        return
    c = store.switch(data.get('id'))
    _save_store()
    _emit_chat(c)
    _bom_target['chat_id'] = c.id if c else None
    _bom_target['version_n'] = None
    _refresh_bom()


def _act_delete_chat(data):
    if _busy():
        return _toast('Wait for the current build, or stop it first')
    store = _store()
    if not store or not store.get(data.get('id')):
        return
    store.delete(data['id'])
    c = store.ensure_active()
    _save_store()
    _emit_chat(c)
    _toast('Chat deleted')


def _provider_and_entry(prov_id):
    pid = str(prov_id or '').strip().lower()
    prov = providers.get_provider(pid) if pid else None
    if not prov:
        return None, None, None, None
    s = _load_settings()
    if ':' in pid and pid not in s['providers']:
        return None, None, None, None
    return pid, prov, s, s['providers'].setdefault(pid, _provider_entry(prov))


def _act_get_models(data):
    """List a provider's models: with the values typed on its Settings page (Test connection) or the saved ones."""
    pid, prov, _s, entry = _provider_and_entry(data.get('provider'))
    if not prov:
        return
    values = providers.clean_values(prov.get_settings_schema(), data['values']) if isinstance(data.get('values'), dict) \
        else entry['values']
    current = entry['model']

    def work():
        try:
            models = [m.to_view() for m in prov.list_models(values, timeout=5)]
            ids = [m['id'] for m in models]
            payload = {'provider': pid, 'models': models, 'selected': current or (ids[0] if ids else '')}
            if not models:
                payload['error'] = 'No models found. Check the connection settings.'
        except Exception as e:
            payload = {'provider': pid, 'models': [], 'error': str(e)}
        _app().fireCustomEvent(MODELS_EVENT_ID, json.dumps(payload))

    threading.Thread(target=work, daemon=True).start()


def _act_select_model(data):
    """Model menu in the main view: choose provider + model."""
    pid, prov, s, entry = _provider_and_entry(data.get('provider'))
    model = str(data.get('model') or '')
    if not prov or not model:
        return
    s['selection']['provider'] = pid
    entry['model'] = model
    _save_settings(s)


def _act_save_provider(data):
    """Settings page: the provider's own values. Never the model or the selection."""
    pid, prov, s, entry = _provider_and_entry(data.get('provider'))
    if not prov:
        return
    incoming = data.get('values') if isinstance(data.get('values'), dict) else {}
    entry['values'] = providers.clean_values(prov.get_settings_schema(), {**entry['values'], **incoming})
    _save_settings(s)
    ev = {'type': 'provider_status', 'provider': pid, 'configured': bool(prov.is_configured(entry['values']))}
    if getattr(prov, 'multiple', False):
        ids = _instance_ids(s, prov)
        idx = ids.index(pid) if pid in ids else 0
        ev['name'], ev['short_name'] = prov.instance_names(entry['values'], idx)
    _emit(ev)


def _emit_providers():
    pro, sel = _providers_view()
    _emit({'type': 'providers', 'providers': pro, 'active_provider': sel})


def _act_add_provider(data):
    """Settings page: add another connection instance for a provider that supports multiple."""
    base_id = str(data.get('provider') or '').strip().lower()
    prov = providers.get_provider(base_id) if base_id and ':' not in base_id else None
    if not prov or not getattr(prov, 'multiple', False):
        return
    s = _load_settings()
    prefix = prov.id + ':'
    used = {int(k[len(prefix):]) for k in s['providers'] if k.startswith(prefix) and k[len(prefix):].isdigit()}
    n = 2
    while n in used:
        n += 1
    s['providers'][f'{prov.id}:{n}'] = _provider_entry(prov)
    _save_settings(s)
    _emit_providers()


def _act_remove_provider(data):
    """Settings page: remove an added provider connection instance."""
    pid = str(data.get('provider') or '').strip().lower()
    if ':' not in pid:
        return
    s = _load_settings()
    if pid not in s['providers']:
        return
    del s['providers'][pid]
    _models_cache.pop(pid, None)
    if s['selection'].get('provider') == pid:
        s['selection']['provider'] = pid.split(':', 1)[0]
    _save_settings(s)
    _emit_providers()


def _act_set_model_option(data):
    """Per-model choices VibeShaper keeps (think on/off)."""
    _pid, prov, s, entry = _provider_and_entry(data.get('provider'))
    model = str(data.get('model') or '')
    if not prov or not model:
        return
    entry['model_options'][model] = {'think': bool(data.get('think'))}
    _save_settings(s)


def _act_save_service(data):
    """Settings page: a service plugin's own values, applied live."""
    sid = str(data.get('service') or '').strip().lower()
    svc = services.get_service(sid) if sid else None
    if not svc:
        return
    s = _load_settings()
    entry = s.setdefault('services', {}).setdefault(svc.id, _service_entry(svc))
    incoming = data.get('values') if isinstance(data.get('values'), dict) else {}
    entry['values'] = services.clean_values(svc.get_settings_schema(), {**entry['values'], **incoming})
    _save_settings(s)
    svc.apply(entry['values'], _service_host())
    _emit({'type': 'service_status', 'service': svc.id, 'status': svc.status(entry['values'])})


def _act_save_general(data):
    s = _load_settings()
    s['general'] = _clean_general(dict(data.get('values') or {}), s.get('general') or GENERAL_DEFAULTS)
    _save_settings(s)
    _refresh_bom()


def _act_copy(data):
    _toast('Copied to clipboard' if _copy_to_clipboard(str(data.get('text', ''))) else 'Could not copy')


def _act_open_bom(data):
    store = _store()
    c = store.active() if store else None
    _bom_target['chat_id'] = c.id if c else None
    _bom_target['version_n'] = data.get('n')
    _show_bom_palette()
    _refresh_bom(force=True)


def _act_bom_ready(_data):
    _refresh_bom(force=True)


def _act_export_bom(data):
    c, v = _resolve_bom_target(_bom_target.get('chat_id'), data.get('n') if 'n' in data else _bom_target.get('version_n'))
    if not c or not v:
        return _toast('There is no built design to export')
    csv_text = bom.to_csv(bom.collect(v['dsl']))
    slug = ''.join(ch if ch.isalnum() or ch in '-_' else '-' for ch in (c.title or 'bom').lower()).strip('-') or 'bom'
    ui = _app().userInterface
    dlg = ui.createFileDialog()
    dlg.title = 'Save Bill of Materials'
    dlg.filter = 'CSV files (*.csv);;All files (*.*)'
    dlg.initialFilename = f'{slug}-v{v["n"]}-bom.csv'
    if dlg.showSave() == adsk.core.DialogResults.DialogOK and getattr(dlg, 'filename', ''):
        out = pathlib.Path(dlg.filename)
        out.write_text(csv_text, encoding='utf-8-sig')
        _toast(f'Saved {out.name}')


def _act_ready(_data):
    _store(reload=not _busy())  # keep the in-memory chat if a build is running
    _emit_state()
    sel = _load_settings()['selection']['provider']
    prov = providers.get_provider(sel) if sel else None
    if prov and sel not in _models_cache and prov.is_configured(_load_settings()['providers'][sel]['values']):
        _act_get_models({'provider': sel})  # in the background; capabilities decide tools and Think


def _act_set_target(data):
    """Build menu: build into the chat's own component, or new bodies in the root."""
    if _busy():
        return _toast('Wait for the current build, or stop it first')
    store = _store()
    if not store:
        return _toast('Open a design first')
    c = store.ensure_active()
    if data.get('mode') in BUILD_MODES:
        c.target['mode'] = data['mode']
    _save_store()
    _emit_chat(c)


ACTIONS = {
    'set_target': _act_set_target,
    'ready': _act_ready, 'send': _act_send, 'retry': _act_retry, 'review': _act_review,
    'sync': _act_sync, 'import_design': _act_import_design, 'stop': _act_stop,
    'confirm_replace': _act_confirm_replace, 'apply_json': _act_apply_json, 'open_json': _act_open_json, 'save_json': _act_save_json,
    'restore_version': _act_restore_version, 'set_param': _act_set_param,
    'validate_json': _act_validate_json, 'new_chat': _act_new_chat, 'switch_chat': _act_switch_chat,
    'delete_chat': _act_delete_chat,
    'get_models': _act_get_models, 'select_model': _act_select_model,
    'save_provider': _act_save_provider, 'add_provider': _act_add_provider, 'remove_provider': _act_remove_provider,
    'set_model_option': _act_set_model_option, 'save_service': _act_save_service,
    'save_general': _act_save_general, 'copy': _act_copy,
    'open_bom': _act_open_bom, 'bom_ready': _act_bom_ready, 'export_bom': _act_export_bom,
}


class _PaletteHTML(adsk.core.HTMLEventHandler):
    def notify(self, args):
        html_args = adsk.core.HTMLEventArgs.cast(args)
        action = html_args.action
        fn = ACTIONS.get(action)
        if not fn:
            return  # Fusion's own internal messages
        try:
            fn(json.loads(html_args.data or '{}'))
        except ValueError as e:
            _toast(str(e))
        except Exception:
            err = traceback.format_exc()
            _log(f'VibeShaper: {action} failed\n{err}')
            _toast(f'Something went wrong ({action}). Details are in the Text Commands window.')
        try:
            html_args.returnData = 'OK'
        except Exception:
            pass


class _DocumentActivated(adsk.core.DocumentEventHandler):
    def notify(self, args):
        try:
            if _busy():
                _act_stop({})
            _store(reload=True)
            _emit_state()
            _bom_target['chat_id'] = None
            _bom_target['version_n'] = None
            _refresh_bom()
        except Exception:
            _log('VibeShaper: document switch error\n' + traceback.format_exc())


class _DocumentSaving(adsk.core.DocumentEventHandler):
    """Block background/manual saves from racing an open VibeShaper build transaction."""
    def notify(self, args):
        if _in_build:
            try:
                args.isOperationCancelled = True
                args.cancelReason = 'VibeShaper build in progress; wait for build to finish before saving.'
            except Exception:
                pass


def _show_palette():
    ui = _app().userInterface
    pal = _palette()
    if pal:
        pal.isVisible = True
        return pal
    url = str(PALETTE_HTML).replace('\\', '/')
    try:
        pal = ui.palettes.add(PALETTE_ID, 'VibeShaper', url, True, True, True, 380, 720, True)
    except Exception:
        pal = ui.palettes.add(PALETTE_ID, 'VibeShaper', url, True, True, True, 380, 720)
    try:
        pal.dockingState = adsk.core.PaletteDockingStates.PaletteDockStateRight
    except Exception:
        pass
    _keep(_PaletteHTML(), pal.incomingFromHTML)
    return pal


def _show_bom_palette():
    ui = _app().userInterface
    pal = _bom_palette()
    if pal:
        pal.isVisible = True
        return pal
    url = str(BOM_HTML).replace('\\', '/')
    try:
        pal = ui.palettes.add(BOM_PALETTE_ID, 'Bill of Materials', url, True, True, True, 780, 520, True)
    except Exception:
        pal = ui.palettes.add(BOM_PALETTE_ID, 'Bill of Materials', url, True, True, True, 780, 520)
    try:
        pal.dockingState = adsk.core.PaletteDockingStates.PaletteDockStateFloating
    except Exception:
        pass
    _keep(_PaletteHTML(), pal.incomingFromHTML)
    return pal


class _OpenPanelCreated(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        _keep(_OpenPanelExecute(), args.command.execute)


class _OpenPanelExecute(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            _show_palette()
        except Exception:
            _app().userInterface.messageBox('VibeShaper could not open its panel:\n' + traceback.format_exc())


class _InsertCreated(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        _keep(_InsertExecute(), args.command.execute)


class _InsertExecute(adsk.core.CommandEventHandler):
    def notify(self, args):
        ui = _app().userInterface
        try:
            if _busy():
                return _toast('Wait for the current build, or stop it first')
            dlg = ui.createFileDialog()
            dlg.title = 'Insert VibeShaper Design'
            dlg.filter = DSL_FILE_FILTER
            if dlg.showOpen() == adsk.core.DialogResults.DialogOK and getattr(dlg, 'filename', ''):
                _insert_dsl_file(dlg.filename)
        except Exception as e:
            ui.messageBox(f'Could not insert VibeShaper design:\n{e}')


class _ContextImportCreated(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        _keep(_ContextImportExecute(), args.command.execute)


class _ContextImportExecute(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            if _busy():
                return _toast('Wait for the current build, or stop it first')
            design, store = _active_design(), _store()
            if not design or not store:
                return
            _show_palette()
            cid = _context_target.get('chat_id')
            ent = _context_target.get('entity')
            _context_target.update(entity=None, chat_id=None)
            if cid and store.get(cid):
                store.switch(cid)
                res = _sync_active_version(design, store)
                _save_store()
                _emit_state()
                _toast(res.get('summary') if res.get('ok') else (res.get('error') or 'Opened in VibeShaper'))
                return
            res = _import_into_chat(design, store, target_entity=ent, new_chat=True)
            _toast(res.get('summary') if res.get('ok') else (res.get('error') or 'Could not import component'))
        except Exception:
            _log('VibeShaper: context import failed\n' + traceback.format_exc())


class _MarkingMenuDisplaying(adsk.core.MarkingMenuEventHandler):
    """Add 'Import into VibeShaper' / 'Sync to VibeShaper' when right-clicking a component or body."""
    def notify(self, args):
        try:
            design, store = _active_design(), _store()
            if not design:
                return
            sels = getattr(args, 'selectedEntities', None)
            items = [sels.item(i) for i in range(sels.count)] if hasattr(sels, 'count') else list(sels or ())
            if not items:
                return
            ent = items[0]
            try:
                from . import sync as _sync_mod
            except ImportError:
                import sync as _sync_mod
            target_comp, target_occ = _sync_mod._resolve_import_target(design, ent)
            if target_comp is None:
                return
            occ_tok = getattr(target_occ, 'entityToken', None) if target_occ is not None else None
            owner_chat = _chat_for_occ_token(store, occ_tok) if occ_tok else None
            _context_target.update(entity=ent, chat_id=owner_chat.id if owner_chat else None)

            ui = _app().userInterface
            cmd_def = ui.commandDefinitions.itemById(CONTEXT_IMPORT_ID)
            if not cmd_def:
                return
            label = getattr(target_comp, 'name', '') or 'Component'
            try:
                cmd_def.name = (
                    f'Sync “{owner_chat.title}” to VibeShaper'
                    if owner_chat is not None
                    else f'Import “{label}” into VibeShaper'
                )
            except Exception:
                pass
            menu = getattr(args, 'linearMarkingMenu', None)
            ctrls = getattr(menu, 'controls', None)
            if ctrls is not None and not ctrls.itemById(CONTEXT_IMPORT_ID):
                ctrls.addCommand(cmd_def)
        except Exception:
            pass


def run(context):
    app = _app()
    ui = app.userInterface
    try:
        defs = ui.commandDefinitions
        panel = ui.allToolbarPanels.itemById(PANEL_ID)
        insert_panel = ui.allToolbarPanels.itemById(INSERT_PANEL_ID)

        # Remove buttons left by older names of this add-in
        for legacy_id in ('PromptCAD_Generate', 'PromptCAD_Build', 'PromptCAD_Settings',
                          'OllamaCAD_Settings', 'OllamaCAD_Generate'):
            old_ctrl = panel.controls.itemById(legacy_id)
            if old_ctrl:
                old_ctrl.deleteMe()
            old_def = defs.itemById(legacy_id)
            if old_def:
                old_def.deleteMe()

        cmd_def = defs.itemById(CMD_ID) or defs.addButtonDefinition(
            CMD_ID, 'VibeShaper', 'Chat with an AI to build and refine a parametric design',
            str(HERE / 'resources' / 'panel'))
        _keep(_OpenPanelCreated(), cmd_def.commandCreated)
        insert_def = defs.itemById(INSERT_ID) or defs.addButtonDefinition(
            INSERT_ID, 'Insert VibeShaper Design…',
            'Insert a parametric VibeShaper DSL design (.vshaper, .json) into the active document',
            str(HERE / 'resources' / 'insert'))
        _keep(_InsertCreated(), insert_def.commandCreated)
        build_def = defs.itemById(BUILD_ID) or defs.addButtonDefinition(BUILD_ID, 'VibeShaper Build', '')
        _keep(_BuildCreated(), build_def.commandCreated)
        ctx_def = defs.itemById(CONTEXT_IMPORT_ID) or defs.addButtonDefinition(
            CONTEXT_IMPORT_ID, 'Import into VibeShaper',
            'Import this component or timeline into VibeShaper as a parametric JSON DSL',
            str(HERE / 'resources' / 'panel'))
        _keep(_ContextImportCreated(), ctx_def.commandCreated)
        if hasattr(ui, 'markingMenuDisplaying'):
            _keep(_MarkingMenuDisplaying(), ui.markingMenuDisplaying)

        for eid in (EVENT_ID, PROGRESS_EVENT_ID, MODELS_EVENT_ID, SAVE_EVENT_ID, TOOL_EVENT_ID):
            app.unregisterCustomEvent(eid)
        _keep(_Result(), app.registerCustomEvent(EVENT_ID))
        _keep(_ToolRequest(), app.registerCustomEvent(TOOL_EVENT_ID))
        _keep(_Progress(), app.registerCustomEvent(PROGRESS_EVENT_ID))
        _keep(_ModelsReady(), app.registerCustomEvent(MODELS_EVENT_ID))
        _keep(_SaveLater(), app.registerCustomEvent(SAVE_EVENT_ID))
        _keep(_DocumentActivated(), app.documentActivated)
        if hasattr(app, 'documentSaving'):
            _keep(_DocumentSaving(), app.documentSaving)

        ctrl = panel.controls.itemById(CMD_ID) or panel.controls.addCommand(cmd_def)
        ctrl.isPromoted = True
        if insert_panel:
            insert_panel.controls.itemById(INSERT_ID) or insert_panel.controls.addCommand(insert_def)
        _start_services()
        app.log('VibeShaper: loaded (Solid > Create, Insert)')
    except Exception:
        ui.messageBox(traceback.format_exc())


def stop(context):
    app = _app()
    ui = app.userInterface
    try:
        _stop_services()
        _stop_worker()
        _job.clear()
        for eid in (EVENT_ID, PROGRESS_EVENT_ID, MODELS_EVENT_ID, SAVE_EVENT_ID, TOOL_EVENT_ID):
            app.unregisterCustomEvent(eid)
        pal = _palette()
        if pal:
            pal.deleteMe()
        bom_pal = _bom_palette()
        if bom_pal:
            bom_pal.deleteMe()
        _bom_target['chat_id'] = None
        _bom_target['version_n'] = None
        panel = ui.allToolbarPanels.itemById(PANEL_ID)
        ctrl = panel.controls.itemById(CMD_ID) if panel else None
        if ctrl:
            ctrl.deleteMe()
        insert_panel = ui.allToolbarPanels.itemById(INSERT_PANEL_ID)
        insert_ctrl = insert_panel.controls.itemById(INSERT_ID) if insert_panel else None
        if insert_ctrl:
            insert_ctrl.deleteMe()
        defs = ui.commandDefinitions
        for cid in (CMD_ID, INSERT_ID, CONTEXT_IMPORT_ID, BUILD_ID):
            d = defs.itemById(cid)
            if d:
                d.deleteMe()
        _handlers.clear()
        _ctx['store'] = None
        app.log('VibeShaper: unloaded')
        # Purge modules so subsequent 'Run' loads fresh edits from disk
        for mod_name in list(sys.modules.keys()):
            if mod_name == 'VibeShaper' or mod_name.startswith('VibeShaper.'):
                sys.modules.pop(mod_name, None)
    except Exception:
        ui.messageBox(traceback.format_exc())
