"""Chat sessions for VibeShaper: conversation history, design versions, and persistence.

Pure stdlib so it can be tested outside Fusion. A design document holds a ChatStore;
each Chat owns one timeline group (its current version) and the model conversation.
"""
import base64
import copy
import json
import time
import uuid
import zlib

STORE_VERSION = 1
TITLE_LEN = 48
ATTR_CHUNK_MAX = 256 * 1024  # 256 KiB per Fusion attribute (8x below Fusion's 2 MiB SegmentSaver limit)
_ZLIB_PREFIX = 'VSZ1:'
_CHUNK_PREFIX = 'VSZ1C:'
_JSON_TURN_COMPACT_THRESHOLD = 4096


def _new_id():
    return uuid.uuid4().hex[:8]


def looks_like_json(text):
    return text.lstrip().startswith('{')


def _count_dsl_steps(d):
    if not isinstance(d, dict):
        return 0
    total = len(d.get('timeline') or [])
    for c in (d.get('components') or ()):
        total += _count_dsl_steps(c)
    return total


def _compact_json_turn_text(text):
    """Replace large raw DSL JSON strings in user turns with a compact pill summary.

    The full DSL is already persisted in `versions[i]['dsl']`; duplicating 80+ KB of
    escaped JSON inside every user turn bloats Fusion's document attributes.
    """
    if not isinstance(text, str) or len(text) <= _JSON_TURN_COMPACT_THRESHOLD or not looks_like_json(text):
        return text
    try:
        d = json.loads(text)
    except Exception:
        return text
    if not isinstance(d, dict):
        return text
    summary = {'steps': _count_dsl_steps(d)}
    if d.get('name'):
        summary['name'] = str(d['name'])
    return json.dumps(summary)


def encode_storage(payload, chunk_size=ATTR_CHUNK_MAX):
    """Encode `payload` into one or more Fusion attribute strings, each <= `chunk_size` bytes.

    Small payloads (<= `chunk_size` UTF-8 bytes) stay plain JSON for backward compatibility.
    Larger payloads are zlib+base64 compressed (`VSZ1:`), and split into `VSZ1C:<n>:<part0>`,
    `<part1>`, ... chunks whenever needed so no single Fusion attribute ever approaches
    Fusion's 2 MiB `SegmentSaver` limit.
    """
    raw = payload.encode('utf-8')
    if len(raw) <= chunk_size:
        return [payload]
    b64 = base64.b64encode(zlib.compress(raw, 6)).decode('ascii')
    single = _ZLIB_PREFIX + b64
    if len(single) <= chunk_size:
        return [single]
    # Reserve room for the worst-case header 'VSZ1C:<n>:' on chunk 0
    hdr_reserve = len(_CHUNK_PREFIX) + 12
    step = max(64, chunk_size - hdr_reserve)
    parts = [b64[i:i + step] for i in range(0, len(b64), step)]
    parts[0] = f'{_CHUNK_PREFIX}{len(parts)}:{parts[0]}'
    return parts


def decode_storage(chunks):
    """Decode attribute string(s) produced by `encode_storage` (or legacy plain JSON)."""
    if not chunks:
        return ''
    head = chunks[0] or ''
    if head.startswith(_ZLIB_PREFIX):
        try:
            return zlib.decompress(base64.b64decode(head[len(_ZLIB_PREFIX):])).decode('utf-8')
        except Exception:
            return ''
    if head.startswith(_CHUNK_PREFIX):
        try:
            rest = head[len(_CHUNK_PREFIX):]
            n_str, p0 = rest.split(':', 1)
            n = int(n_str)
            if len(chunks) < n:
                return ''
            b64 = p0 + ''.join(chunks[1:n])
            return zlib.decompress(base64.b64decode(b64)).decode('utf-8')
        except Exception:
            return ''
    return head


def make_title(text):
    t = ' '.join(str(text).split())
    if looks_like_json(t):
        try:
            name = json.loads(text).get('name')
            if name:
                t = str(name).replace('_', ' ')
            else:
                t = 'Imported design'
        except Exception:
            t = 'Imported design'
    return t if len(t) <= TITLE_LEN else t[:TITLE_LEN - 1].rstrip() + '…'


def manual_change_note(d):
    return ('I changed the design manually. The current design is:\n'
            + json.dumps(d) + '\n\nApply my next request on top of this design.')


class Chat:
    """One conversation about one part.

    messages: model history without the system prompt (added at send time).
    turns:    what the panel shows (user and assistant cards).
    versions: every design built; `current` is the version now in the timeline.
    pending_manual: a design changed by hand (JSON edit, restore, parameter edit)
                    that the model has not been told about yet.
    """

    def __init__(self, chat_id=None, title='New chat'):
        self.id = chat_id or _new_id()
        self.title = title
        self.created = time.time()
        self.messages = []
        self.turns = []
        self.versions = []
        self.current = None
        self.pending_manual = None
        # Where builds go. mode: 'component' | 'new_body' | None (= default from Settings).
        # occ: entity token of the chat's own component.
        self.target = {'mode': None, 'occ': None}

    # ----- versions -----------------------------------------------------
    def version(self, n):
        for v in self.versions:
            if v['n'] == n:
                return v
        return None

    def current_version(self):
        return self.version(self.current) if self.current is not None else None

    def current_dsl(self):
        v = self.current_version()
        return copy.deepcopy(v['dsl']) if v else None

    def group_name(self, n):
        return f'VibeShaper · {self.title} · v{n} [{self.id}]'

    def add_version(self, d, source, group_name=None, param_map=None, feature_count=0, placement=None,
                    occurrences=None, manifest=None):
        n = (self.versions[-1]['n'] + 1) if self.versions else 1
        v = {
            'n': n,
            'dsl': copy.deepcopy(d),
            'source': source,  # 'model' | 'json' | 'restore'
            'group_name': group_name,
            'param_map': dict(param_map or {}),
            'feature_count': feature_count,
            'placement': placement,  # {'mode', 'label'}: where it was built
            'occurrences': list(occurrences or []),  # entity tokens of the components it placed
            'created': time.time(),
        }
        if manifest is not None:
            v['manifest'] = copy.deepcopy(manifest)
        # Only the active version uses manifest for incremental delta builds; drop stale ones.
        for prev_v in self.versions:
            prev_v.pop('manifest', None)
        self.versions.append(v)
        self.current = n
        return v

    # ----- turns --------------------------------------------------------
    def _turn(self, **fields):
        t = {'id': _new_id(), 'ts': time.time()}
        t.update(fields)
        self.turns.append(t)
        return t

    def turn(self, turn_id):
        for t in self.turns:
            if t['id'] == turn_id:
                return t
        return None

    def add_user_turn(self, text):
        if not self.turns and self.title == 'New chat':
            self.title = make_title(text)
        is_js = looks_like_json(text)
        stored = _compact_json_turn_text(text) if is_js else text
        return self._turn(role='user', text=stored, is_json=is_js)

    def add_assistant_turn(self, kind, **fields):
        """kind: 'model' (asked the model), 'json' (built pasted/edited JSON), 'restore'."""
        base = dict(role='assistant', kind=kind, status='thinking' if kind == 'model' else 'building',
                    thought='', version=None, replaced=None, attempts=[], error=None)
        base.update(fields)
        return self._turn(**base)

    # ----- model conversation -------------------------------------------
    def begin_model_request(self, text, turn):
        """Append the user's message (with any pending manual change folded in).

        Records where this request starts so failed attempts can be trimmed later.
        """
        content = text
        if self.pending_manual is not None:
            content = manual_change_note(self.pending_manual) + '\n\n' + text
        turn['_mark'] = len(self.messages)
        turn['_pending_before'] = self.pending_manual
        turn['request'] = text
        self.messages.append({'role': 'user', 'content': content})
        self.pending_manual = None

    def model_messages(self, system):
        return [{'role': 'system', 'content': system}] + self.messages

    def commit_model_success(self, turn, d):
        """Keep only the request and the final good design in the model history."""
        mark = turn.get('_mark', len(self.messages) - 1)
        del self.messages[mark + 1:]
        self.messages.append({'role': 'assistant', 'content': json.dumps(d)})
        turn.pop('_mark', None)
        turn.pop('_pending_before', None)

    def rollback_model_request(self, turn):
        """Undo the request entirely (failed or stopped), so the user can retry or rephrase."""
        mark = turn.get('_mark')
        if mark is not None:
            del self.messages[mark:]
            self.pending_manual = turn.get('_pending_before')
        turn.pop('_mark', None)
        turn.pop('_pending_before', None)

    # ----- manual changes -----------------------------------------------
    def note_manual_design(self, d):
        self.pending_manual = copy.deepcopy(d)

    def set_param_in_current(self, name, expr):
        """Record a parameter edit made directly in Fusion. Returns the updated design."""
        v = self.current_version()
        if not v:
            raise ValueError('no design to edit yet')
        if name not in v['dsl'].get('parameters', {}):
            raise ValueError(f'unknown parameter {name!r}')
        v['dsl']['parameters'][name] = expr
        self.note_manual_design(v['dsl'])
        return v['dsl']

    # ----- persistence --------------------------------------------------
    def to_dict(self):
        versions = [
            ({k: val for k, val in v.items() if k != 'manifest'} if v.get('n') != self.current else v)
            for v in self.versions
        ]
        turns = [
            ({**t, 'text': _compact_json_turn_text(t['text'])}
             if t.get('is_json') and isinstance(t.get('text'), str) and len(t['text']) > _JSON_TURN_COMPACT_THRESHOLD
             else t)
            for t in self.turns
        ]
        return {
            'id': self.id, 'title': self.title, 'created': self.created,
            'messages': self.messages, 'turns': turns, 'versions': versions,
            'current': self.current, 'pending_manual': self.pending_manual,
            'target': dict(self.target),
        }

    def to_view(self):
        """What the panel needs (no model history)."""
        d = self.to_dict()
        d.pop('messages')
        d['turns'] = [{k: val for k, val in t.items() if not k.startswith('_')} for t in d['turns']]
        return d

    @classmethod
    def from_dict(cls, data):
        c = cls(data.get('id'), data.get('title', 'New chat'))
        c.created = data.get('created', time.time())
        c.messages = list(data.get('messages', []))
        c.turns = list(data.get('turns', []))
        c.versions = list(data.get('versions', []))
        c.current = data.get('current')
        c.pending_manual = data.get('pending_manual')
        if isinstance(data.get('target'), dict):
            c.target.update({k: data['target'].get(k) for k in c.target})
        elif c.versions:
            c.target['mode'] = 'new_body'  # saved before build modes existed: built in the root
        # A turn that was mid-flight when the document was saved can't resume.
        for t in c.turns:
            if t.get('role') == 'assistant' and t.get('status') not in ('done', 'error', 'stopped'):
                t['status'] = 'stopped'
                c.rollback_model_request(t)
        return c


class ChatStore:
    """All chats of one design document."""

    def __init__(self):
        self.chats = []
        self.active_id = None
        self.tool_state = {}  # toolkit id -> that toolkit's own saved data for the document

    def active(self):
        for c in self.chats:
            if c.id == self.active_id:
                return c
        return None

    def get(self, chat_id):
        for c in self.chats:
            if c.id == chat_id:
                return c
        return None

    def new_chat(self):
        """Start a chat, reusing the active one if it is still empty."""
        cur = self.active()
        if cur and not cur.turns:
            return cur
        c = Chat()
        self.chats.append(c)
        self.active_id = c.id
        return c

    def ensure_active(self):
        return self.active() or self.new_chat()

    def switch(self, chat_id):
        if not self.get(chat_id):
            raise ValueError(f'unknown chat {chat_id!r}')
        self.active_id = chat_id
        return self.get(chat_id)

    def delete(self, chat_id):
        """Remove a chat and everything it remembers. What it built stays in the design.
        If it was the active chat, the newest remaining one becomes active."""
        c = self.get(chat_id)
        if not c:
            raise ValueError(f'unknown chat {chat_id!r}')
        self.chats.remove(c)
        if self.active_id == chat_id:
            rest = [x for x in self.chats if x.turns]
            self.active_id = rest[-1].id if rest else None

    def summaries(self):
        return [{'id': c.id, 'title': c.title, 'versions': len(c.versions), 'created': c.created}
                for c in self.chats if c.turns]

    def to_json(self):
        return json.dumps({'v': STORE_VERSION, 'active': self.active_id, 'tool_state': self.tool_state,
                           'chats': [c.to_dict() for c in self.chats if c.turns]})

    @classmethod
    def from_json(cls, text):
        s = cls()
        if not text:
            return s
        if isinstance(text, str) and text.startswith(_ZLIB_PREFIX):
            text = decode_storage([text])
            if not text:
                return s
        try:
            data = json.loads(text)
        except ValueError:
            return s
        s.chats = [Chat.from_dict(c) for c in data.get('chats', [])]
        s.active_id = data.get('active')
        ts = data.get('tool_state')
        s.tool_state = {k: v for k, v in ts.items() if isinstance(v, dict)} if isinstance(ts, dict) else {}
        if not s.active() and s.chats:
            s.active_id = s.chats[-1].id
        return s
