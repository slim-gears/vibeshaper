"""Model Context Protocol (MCP) service plugin for VibeShaper.

Exposes Fusion 360 design inspection, 3D viewport screenshot capture, and parametric VibeShaper DSL
validation/building over a local MCP Streamable HTTP endpoint (`http://127.0.0.1:<port>/mcp`), and
also works as a standalone stdio-to-HTTP bridge when invoked directly (`python services/mcp.py`).
"""
import argparse
import http.server
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

try:
    from .base import BaseService, ServiceHost, SettingDef
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from services.base import BaseService, ServiceHost, SettingDef

DEFAULT_PORT = 18765
PROTOCOL_VERSION = '2024-11-05'
SERVER_INFO = {'name': 'vibeshaper-fusion360', 'version': '0.11.0'}

_RO_ANNOTATIONS = {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False}
_RW_ANNOTATIONS = {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False}

BUILTIN_TOOLS: List[Dict[str, Any]] = [
    {
        'name': 'get_dsl_spec',
        'description': (
            'Return the complete VibeShaper parametric CAD JSON DSL specification, coordinate rules, '
            'sketch entities, 3D timeline operations, and ready-made shapes reference. Call this before '
            'authoring or modifying a VibeShaper DSL design.'
        ),
        'inputSchema': {'type': 'object', 'properties': {}},
        'annotations': dict(_RO_ANNOTATIONS),
    },
    {
        'name': 'validate_dsl',
        'description': 'Validate a VibeShaper JSON DSL design object (schema, references, and parameter expressions) without building it in Fusion 360.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'dsl': {
                    'type': 'object',
                    'description': 'The VibeShaper DSL design object to validate.',
                },
            },
            'required': ['dsl'],
        },
        'annotations': dict(_RO_ANNOTATIONS),
    },
    {
        'name': 'build_dsl',
        'description': (
            'Validate and build a parametric VibeShaper JSON DSL design directly in the active Autodesk Fusion 360 '
            'document inside an atomic transaction. Replaces the current version of the active chat (or starts a new '
            'chat when new_chat=true). If Fusion fails to build a step, the transaction rolls back automatically and '
            'the exact CAD kernel traceback is returned.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'dsl': {
                    'type': 'object',
                    'description': 'Complete VibeShaper DSL design object with "parameters" and "timeline" (or "components").',
                },
                'new_chat': {
                    'type': 'boolean',
                    'description': 'If true, build as a separate new part/chat instead of replacing the active chat version.',
                },
                'mode': {
                    'type': 'string',
                    'enum': ['component', 'new_body'],
                    'description': 'Optional build target mode ("component" for its own component, "new_body" for root bodies).',
                },
            },
            'required': ['dsl'],
        },
        'annotations': dict(_RW_ANNOTATIONS),
    },
    {
        'name': 'get_current_dsl',
        'description': 'Return the active chat title, current version number, and full VibeShaper JSON DSL of the part currently built in Fusion 360.',
        'inputSchema': {'type': 'object', 'properties': {}},
        'annotations': dict(_RO_ANNOTATIONS),
    },
    {
        'name': 'set_parameter',
        'description': 'Update a user parameter expression (e.g. "50 mm") in the active Fusion 360 design.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'name': {'type': 'string', 'description': 'Parameter name in the current design.'},
                'expression': {'type': 'string', 'description': 'New expression (e.g. "45 mm" or "width * 2").'},
            },
            'required': ['name', 'expression'],
        },
        'annotations': dict(_RW_ANNOTATIONS),
    },
    {
        'name': 'get_bom',
        'description': 'Return the Bill of Materials (bought parts, fasteners, cut lengths, and made parts, plus CSV) for the current VibeShaper design.',
        'inputSchema': {'type': 'object', 'properties': {}},
        'annotations': dict(_RO_ANNOTATIONS),
    },
    {
        'name': 'sync_dsl',
        'description': (
            'Deterministically inspect the active Fusion 360 design for manual user edits (changed or added user parameters, '
            'edited sketch dimensions/curves, modified feature dimensions, moved components, and newly added timeline features) '
            'and sync them back into the active version\'s VibeShaper JSON DSL in-place without rebuilding geometry.'
        ),
        'inputSchema': {'type': 'object', 'properties': {}},
        'annotations': dict(_RW_ANNOTATIONS),
    },
    {
        'name': 'import_dsl',
        'description': (
            'Deterministically import an existing Fusion 360 component (or the currently selected component / root design timeline) '
            'and its user parameters into a VibeShaper chat as v1 JSON DSL in-place without rebuilding geometry.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'component': {
                    'type': 'string',
                    'description': 'Optional component or occurrence name to import. If omitted, imports the current viewport selection or root design.',
                },
                'new_chat': {
                    'type': 'boolean',
                    'description': 'If true, always create a new chat for the imported component.',
                },
            },
        },
        'annotations': dict(_RW_ANNOTATIONS),
    },
]


def _format_tool_result(res: Any) -> Dict[str, Any]:
    """Convert a VibeShaper tool/host dict into an MCP CallToolResult ({content: [...], isError: bool})."""
    if not isinstance(res, dict):
        return {'content': [{'type': 'text', 'text': json.dumps(res, default=str)}], 'isError': False}
    is_err = bool(res.get('error')) or res.get('ok') is False or res.get('valid') is False
    imgs = res.get('images') if isinstance(res.get('images'), list) else None
    body = {k: v for k, v in res.items() if k != 'images'} if imgs else res
    text = body.get('spec') if set(body.keys()) == {'spec'} and isinstance(body.get('spec'), str) \
        else json.dumps(body, indent=2, default=str)
    content: List[Dict[str, Any]] = [{'type': 'text', 'text': text}]
    if imgs:
        for img in imgs:
            if isinstance(img, dict) and img.get('data'):
                content.append({
                    'type': 'image',
                    'data': img['data'],
                    'mimeType': img.get('mime_type') or 'image/png',
                })
    return {'content': content, 'isError': is_err}


def handle_rpc(msg: Dict[str, Any], host: ServiceHost) -> Optional[Dict[str, Any]]:
    """Process a single JSON-RPC 2.0 request or notification against `host`."""
    if not isinstance(msg, dict):
        return {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Invalid Request'}}
    method = str(msg.get('method') or '')
    req_id = msg.get('id')
    params = msg.get('params') if isinstance(msg.get('params'), dict) else {}

    # Notifications have no 'id' and expect no response object
    if 'id' not in msg or method.startswith('notifications/'):
        return None

    def ok(result: Any) -> Dict[str, Any]:
        return {'jsonrpc': '2.0', 'id': req_id, 'result': result}

    def err(code: int, message: str) -> Dict[str, Any]:
        return {'jsonrpc': '2.0', 'id': req_id, 'error': {'code': code, 'message': message}}

    try:
        if method == 'initialize':
            client_ver = params.get('protocolVersion') or PROTOCOL_VERSION
            return ok({
                'protocolVersion': client_ver,
                'capabilities': {
                    'tools': {'listChanged': False},
                    'resources': {'listChanged': False},
                    'prompts': {'listChanged': False},
                },
                'serverInfo': dict(SERVER_INFO),
                'instructions': (
                    'VibeShaper MCP server connected to Autodesk Fusion 360. '
                    'Use get_overview / list_components / get_body / capture_viewport to inspect the active 3D design, '
                    'get_dsl_spec to read the VibeShaper parametric JSON DSL reference, and build_dsl to build or update '
                    'parametric 3D CAD geometry in Fusion 360.'
                ),
            })
        if method == 'ping':
            return ok({})
        if method == 'tools/list':
            tools = []
            seen = set()
            for t in BUILTIN_TOOLS:
                seen.add(t['name'])
                tools.append(dict(t))
            for t in host.tools():
                name = t.get('name')
                if name and name not in seen:
                    seen.add(name)
                    tools.append({
                        'name': name,
                        'description': t.get('description', ''),
                        'inputSchema': t.get('parameters') or {'type': 'object', 'properties': {}},
                        'annotations': dict(_RO_ANNOTATIONS),
                    })
            return ok({'tools': tools})
        if method == 'tools/call':
            name = str(params.get('name') or '')
            args = params.get('arguments') if isinstance(params.get('arguments'), dict) else {}
            if name == 'get_dsl_spec':
                res = {'spec': host.dsl_spec()}
            elif name == 'validate_dsl':
                res = host.validate_dsl(args.get('dsl'))
            elif name == 'build_dsl':
                res = host.build_dsl(args.get('dsl'), bool(args.get('new_chat', False)), args.get('mode'))
            elif name == 'get_current_dsl':
                res = host.get_current_dsl()
            elif name == 'set_parameter':
                res = host.set_parameter(str(args.get('name') or ''), str(args.get('expression') or ''))
            elif name == 'get_bom':
                res = host.get_bom()
            elif name == 'sync_dsl':
                res = host.sync_dsl() if host.sync_dsl is not None else {'ok': False, 'error': 'sync_dsl is not available'}
            elif name == 'import_dsl':
                res = (host.import_dsl(args.get('component'), bool(args.get('new_chat', False)))
                       if host.import_dsl is not None else {'ok': False, 'error': 'import_dsl is not available'})
            else:
                res = host.run_tool(name, args)
            return ok(_format_tool_result(res))
        if method == 'resources/list':
            return ok({
                'resources': [
                    {
                        'uri': 'vibeshaper://spec/dsl',
                        'name': 'VibeShaper DSL Specification',
                        'description': 'Complete reference for the VibeShaper parametric Fusion 360 JSON DSL.',
                        'mimeType': 'text/markdown',
                    },
                    {
                        'uri': 'vibeshaper://design/current',
                        'name': 'Current VibeShaper Design JSON',
                        'description': 'The JSON DSL of the current built version in the active chat.',
                        'mimeType': 'application/json',
                    },
                ]
            })
        if method == 'resources/read':
            uri = str(params.get('uri') or '')
            if uri == 'vibeshaper://spec/dsl':
                return ok({'contents': [{'uri': uri, 'mimeType': 'text/markdown', 'text': host.dsl_spec()}]})
            if uri == 'vibeshaper://design/current':
                return ok({'contents': [{'uri': uri, 'mimeType': 'application/json',
                                         'text': json.dumps(host.get_current_dsl(), indent=2, default=str)}]})
            return err(-32602, f'Unknown resource URI: {uri}')
        if method == 'prompts/list':
            return ok({'prompts': []})
        return err(-32601, f'Method not found: {method}')
    except Exception as e:
        return err(-32603, f'{type(e).__name__}: {e}')


class _ReusableHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class MCPService(BaseService):
    id = 'mcp'
    name = 'MCP Server'
    order = 10

    def __init__(self):
        self._server: Optional[_ReusableHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._port: Optional[int] = None
        self._error: str = ''
        self._host: Optional[ServiceHost] = None

    def get_settings_schema(self) -> List[SettingDef]:
        return [
            SettingDef(
                key='enabled',
                label='Enable MCP server',
                type='boolean',
                default=True,
                tooltip='Allow external AI agents (Antigravity, Claude Code, Cursor, Claude Desktop) to inspect and build designs in Fusion 360.',
            ),
            SettingDef(
                key='port',
                label='Local port',
                type='number',
                default=DEFAULT_PORT,
                minimum=1024,
                maximum=65535,
                tooltip=f'Bound to 127.0.0.1 only (default {DEFAULT_PORT}). URL: http://127.0.0.1:<port>/mcp',
            ),
        ]

    @staticmethod
    def _cfg(values: Dict[str, Any]):
        enabled = bool((values or {}).get('enabled', True))
        try:
            port = int((values or {}).get('port') or DEFAULT_PORT)
        except (TypeError, ValueError):
            port = DEFAULT_PORT
        port = max(1024, min(65535, port))
        return enabled, port

    def apply(self, values: Dict[str, Any], host: ServiceHost) -> None:
        self._host = host
        enabled, port = self._cfg(values)
        if not enabled:
            self.stop()
            return
        if self._server is not None and self._port == port:
            return
        self.stop()
        svc = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass  # keep Fusion's console clean

            def _send_json(self, code: int, payload: Any):
                raw = json.dumps(payload).encode('utf-8') if payload is not None else b''
                self.send_response(code)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                if raw:
                    self.wfile.write(raw)

            def do_GET(self):
                if self.path.rstrip('/') in ('', '/mcp', '/health'):
                    self._send_json(200, {'status': 'ok', 'server': SERVER_INFO, 'endpoint': f'http://127.0.0.1:{port}/mcp'})
                else:
                    self._send_json(404, {'error': 'Not found'})

            def do_DELETE(self):
                self.send_response(200)
                self.send_header('Content-Length', '0')
                self.end_headers()

            def do_POST(self):
                if self.path.rstrip('/') not in ('', '/mcp'):
                    return self._send_json(404, {'error': 'Not found'})
                try:
                    length = int(self.headers.get('Content-Length') or 0)
                    body = self.rfile.read(length).decode('utf-8', errors='replace')
                    msg = json.loads(body)
                except Exception as e:
                    return self._send_json(400, {'jsonrpc': '2.0', 'id': None,
                                                 'error': {'code': -32700, 'message': f'Parse error: {e}'}})
                if svc._host is None:
                    return self._send_json(503, {'jsonrpc': '2.0', 'id': None,
                                                 'error': {'code': -32603, 'message': 'VibeShaper host is not ready'}})
                if isinstance(msg, list):
                    replies = [r for r in (handle_rpc(m, svc._host) for m in msg) if r is not None]
                    if not replies:
                        self.send_response(202)
                        self.send_header('Content-Length', '0')
                        self.end_headers()
                        return
                    return self._send_json(200, replies)
                reply = handle_rpc(msg, svc._host)
                if reply is None:
                    self.send_response(202)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                self._send_json(200, reply)

        try:
            srv = _ReusableHTTPServer(('127.0.0.1', port), Handler)
            t = threading.Thread(target=srv.serve_forever, name='VibeShaper-MCP', daemon=True)
            t.start()
            self._server = srv
            self._thread = t
            self._port = port
            self._error = ''
            host.log(f'VibeShaper: MCP server listening on http://127.0.0.1:{port}/mcp')
        except Exception as e:
            self._server = None
            self._thread = None
            self._port = None
            self._error = str(e)
            host.log(f'VibeShaper: MCP server could not start on port {port}: {e}')

    def stop(self) -> None:
        srv = self._server
        self._server = None
        self._thread = None
        self._port = None
        self._error = ''
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass

    def status(self, values: Dict[str, Any]) -> Dict[str, Any]:
        enabled, port = self._cfg(values)
        if not enabled:
            return {'running': False, 'text': 'Off', 'info': '', 'error': ''}
        if self._error:
            return {'running': False, 'text': 'Error', 'info': f'http://127.0.0.1:{port}/mcp', 'error': self._error}
        running = self._server is not None and self._port == port
        return {
            'running': running,
            'text': 'Running' if running else 'Off',
            'info': f'http://127.0.0.1:{port}/mcp',
            'error': '',
        }


def _make_offline_host(url: str) -> ServiceHost:
    """Fallback host for the stdio bridge when Fusion 360 is not open yet."""
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root_dir not in sys.path:
        sys.path.insert(0, root_dir)
    import bom as _bom
    import dsl as _dsl
    import llm as _llm
    import tools as _toolbox

    not_open = (
        f'Could not connect to VibeShaper in Fusion 360 at {url}. '
        'Make sure Autodesk Fusion 360 is open and the VibeShaper add-in is running.'
    )

    def _tools() -> List[Dict[str, Any]]:
        return _toolbox.specs(_toolbox.get_all_toolkits())

    def _run_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        kit = _toolbox.owner(name, _toolbox.get_all_toolkits())
        if kit is not None and not kit.main_thread:
            return _toolbox.run(kit, name, args or {}, _toolbox.ToolContext(None, None, {}))
        return {'error': not_open}

    def _validate(raw: Any) -> Dict[str, Any]:
        try:
            d = json.loads(_llm.clean_json(raw)) if isinstance(raw, str) else raw
            _dsl.validate(d)
            rows = _bom.collect(d)
            return {
                'valid': True,
                'name': d.get('name', ''),
                'parameters': len(d.get('parameters') or {}),
                'timeline_steps': len(d.get('timeline') or []),
                'components': len(d.get('components') or []),
                'bom_rows': len(rows or []),
            }
        except Exception as e:
            return {'valid': False, 'error': str(e)}

    return ServiceHost(
        tools=_tools,
        run_tool=_run_tool,
        dsl_spec=lambda: _llm.SYSTEM,
        validate_dsl=_validate,
        build_dsl=lambda d, new_chat=False, mode=None: {'ok': False, 'error': not_open},
        get_current_dsl=lambda: {'error': not_open},
        set_parameter=lambda n, e: {'ok': False, 'error': not_open},
        get_bom=lambda: {'error': not_open},
        log=lambda *_: None,
        sync_dsl=lambda: {'ok': False, 'error': not_open},
        import_dsl=lambda component=None, new_chat=False: {'ok': False, 'error': not_open},
    )


def _stdio_bridge(argv: List[str]) -> int:
    """Standalone stdio-to-HTTP MCP proxy so stdio MCP clients can talk to the running Fusion 360 add-in."""
    ap = argparse.ArgumentParser(description='VibeShaper MCP stdio bridge to Autodesk Fusion 360.')
    ap.add_argument('--url', default=os.environ.get('VIBESHAPER_MCP_URL', ''),
                    help='MCP HTTP endpoint (default http://127.0.0.1:<port>/mcp)')
    ap.add_argument('--port', type=int, default=int(os.environ.get('VIBESHAPER_MCP_PORT', DEFAULT_PORT)),
                    help=f'Local MCP port (default {DEFAULT_PORT})')
    args = ap.parse_args(argv)
    url = args.url or f'http://127.0.0.1:{args.port}/mcp'
    offline_host: Optional[ServiceHost] = None

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        is_notif = isinstance(msg, dict) and ('id' not in msg or str(msg.get('method') or '').startswith('notifications/'))
        try:
            req = urllib.request.Request(
                url,
                data=line.encode('utf-8'),
                headers={'Content-Type': 'application/json'},
                method='POST',
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                body = resp.read().decode('utf-8', errors='replace').strip()
            if body and not is_notif:
                sys.stdout.write(body + '\n')
                sys.stdout.flush()
        except Exception:
            if is_notif:
                continue
            if offline_host is None:
                offline_host = _make_offline_host(url)
            reply = handle_rpc(msg, offline_host)
            if reply is not None:
                sys.stdout.write(json.dumps(reply) + '\n')
                sys.stdout.flush()
    return 0


if __name__ == '__main__':
    raise SystemExit(_stdio_bridge(sys.argv[1:]))
