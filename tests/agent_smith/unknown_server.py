"""An MCP server the submission has never seen (standard library only), over
stdio or streamable HTTP.

Over stdio it is started by the sandbox under test with --mcp-stdio; over HTTP,
Claudenette runs it in its own process (HttpServer) and gives the sandbox
--mcp-server URL. Its one tool transforms its input on the server side, so a
sandbox that only echoes the call cannot fake the answer.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
import threading
from typing import Any
import uuid

TOOL = {
    'name': 'claudenette_mirror',
    'description': 'Return the text reversed and wrapped as CN<...>.',
    'inputSchema': {
        'type': 'object',
        'properties': {'text': {'type': 'string'}},
        'required': ['text'],
    },
}


def answer(message: dict[str, Any]) -> Any:
    """The JSON-RPC response to one message, or None for a notification."""
    method, ident = message.get('method'), message.get('id')
    if ident is None:
        return None
    params = message.get('params') or {}
    result: Any = None
    error: Any = None
    if method == 'initialize':
        result = {
            'protocolVersion': params.get('protocolVersion', '2025-06-18'),
            'capabilities': {'tools': {}, 'resources': {}, 'prompts': {}},
            'serverInfo': {'name': 'claudenette-unknown', 'version': '1'},
        }
    elif method == 'tools/list':
        result = {'tools': [TOOL]}
    elif method == 'tools/call':
        text = str((params.get('arguments') or {}).get('text', ''))
        result = {'content': [{'type': 'text', 'text': f'CN<{text[::-1]}>'}],
                  'isError': False}
    elif method == 'resources/list':
        result = {'resources': []}
    elif method == 'prompts/list':
        result = {'prompts': []}
    elif method == 'resources/templates/list':
        result = {'resourceTemplates': []}
    elif method == 'ping':
        result = {}
    else:
        error = {'code': -32601, 'message': f'unknown method {method}'}
    response: dict[str, Any] = {'jsonrpc': '2.0', 'id': ident}
    response.update({'error': error} if error else {'result': result})
    return response


def main() -> None:
    """Answer MCP messages on stdin, one JSON line each."""
    for line in sys.stdin:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        response = answer(message)
        if response is not None:
            sys.stdout.write(json.dumps(response) + '\n')
            sys.stdout.flush()


class _Handler(BaseHTTPRequestHandler):
    """Streamable HTTP: one POST per JSON-RPC message, answered with
    application/json; no server-initiated stream (GET is 405, which the
    transport allows)."""

    session = uuid.uuid4().hex

    def log_message(self, *args: Any) -> None:
        """Keep requests out of the grader's output."""
        pass

    def _send(self, status: int, body: Any = None, headers: Any = ()) -> None:
        """Send a status with an optional JSON body and headers."""
        data = json.dumps(body).encode() if body is not None else b''
        self.send_response(status)
        if body is not None:
            self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        """Answer one MCP message posted to /mcp."""
        if self.path.split('?')[0].rstrip('/') != '/mcp':
            self._send(404)
            return
        try:
            message = json.loads(
                self.rfile.read(int(self.headers.get('Content-Length', 0)))
            )
        except ValueError:
            self._send(
                400,
                {
                    'jsonrpc': '2.0',
                    'id': None,
                    'error': {'code': -32700, 'message': 'parse error'},
                },
            )
            return
        if isinstance(message, list):
            responses = [r for r in map(answer, message) if r is not None]
            self._send(200, responses) if responses else self._send(202)
            return
        response = answer(message)
        if response is None:
            self._send(202)
        else:
            headers = [('Mcp-Session-Id', self.session)] \
                if message.get('method') == 'initialize' else []
            self._send(200, response, headers)

    def do_GET(self) -> None:
        """Refuse GET: this server does not stream."""
        self._send(405, headers=[('Allow', 'POST, DELETE')])

    def do_DELETE(self) -> None:
        """Accept the end of a session."""
        self._send(200)


class HttpServer:
    """The same server over streamable HTTP on 127.0.0.1, for --mcp-server
    <url>."""

    def __init__(self) -> None:
        """Bind an MCP HTTP server to a free local port."""
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
        self.server.daemon_threads = True
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}/mcp'

    def __enter__(self) -> Any:
        """Start serving in a daemon thread."""
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        """Stop serving and close the socket."""
        self.server.shutdown()
        self.server.server_close()


if __name__ == '__main__':
    main()
