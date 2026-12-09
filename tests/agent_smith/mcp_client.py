"""A minimal MCP client over stdio (JSON-RPC 2.0, one message per line),
standard library only."""
import json
import queue
import subprocess
import threading
import time
from typing import Any, Optional

PROTOCOL = '2025-06-18'


class MCPError(Exception):
    """An MCP server answered with an error or not at all."""


class StdioClient:
    """A JSON-RPC client of an MCP server over its stdin and stdout."""

    def __init__(self, process: Any) -> None:
        """Read the server's stdout and stderr in background threads."""
        self.process = process
        self.messages: queue.Queue[Any] = queue.Queue()
        self.stderr: list[str] = []
        self.next_id = 0
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._drain, daemon=True).start()

    def _read(self) -> None:
        """Queue every JSON message the server writes."""
        for raw in self.process.stdout:
            line = raw.decode('utf-8', 'replace').strip()
            if not line:
                continue
            try:
                self.messages.put(json.loads(line))
            except ValueError:
                self.stderr.append('(stdout, not JSON) ' + line[:200])
        self.messages.put(None)

    def _drain(self) -> None:
        """Keep the last lines the server writes on stderr."""
        for raw in self.process.stderr:
            self.stderr.append(raw.decode('utf-8', 'replace').rstrip())
            del self.stderr[:-200]

    def _send(self, message: dict[str, Any]) -> None:
        """Write one JSON message to the server."""
        self.process.stdin.write((json.dumps(message) + '\n').encode())
        self.process.stdin.flush()

    def request(
        self, method: str, params: Any = None, timeout: float = 60
    ) -> Any:
        """Send a request and return its result, raising MCPError otherwise."""
        self.next_id += 1
        ident = self.next_id
        message = {'jsonrpc': '2.0', 'id': ident, 'method': method}
        if params is not None:
            message['params'] = params
        try:
            self._send(message)
        except (BrokenPipeError, OSError) as exc:
            raise MCPError(f'the server closed its input ({exc})')
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise MCPError(f'no answer to {method} within {timeout:.0f} s')
            try:
                reply = self.messages.get(timeout=left)
            except queue.Empty:
                continue
            if reply is None:
                raise MCPError(f'the server exited before answering {method}: '
                               + ' | '.join(self.stderr[-3:]))
            # a request or notification from it
            if 'method' in reply:
                if 'id' in reply:
                    self._send(
                        {
                            'jsonrpc': '2.0',
                            'id': reply['id'],
                            'error': {
                                'code': -32601,
                                'message': 'not supported',
                            },
                        }
                    )
                continue
            if reply.get('id') != ident:
                continue
            if 'error' in reply:
                raise MCPError(
                    f"{method}:"
                    f" {reply['error'].get('message', reply['error'])}"
                )
            return reply.get('result', {})

    def initialize(self, timeout: float = 120) -> Any:
        """Initialise the session and return the server's answer."""
        result = self.request('initialize', {
            'protocolVersion': PROTOCOL, 'capabilities': {},
            'clientInfo': {'name': 'claudenette', 'version': '1'}}, timeout)
        self._send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        return result

    def tools(self) -> Any:
        """Return every tool the server lists, following its cursors."""
        found, cursor = [], None
        for _ in range(50):
            result = self.request(
                'tools/list', {'cursor': cursor} if cursor else {}
            )
            found += result.get('tools', [])
            cursor = result.get('nextCursor')
            if not cursor:
                break
        return found

    def call(self, name: str, arguments: Any, timeout: float = 60) -> Any:
        """(text, is_error)."""
        result = self.request(
            'tools/call', {'name': name, 'arguments': arguments}, timeout
        )
        texts = [item.get('text', '') for item in result.get('content', [])
                 if isinstance(item, dict)]
        text = '\n'.join(t for t in texts if t)
        if not text and result.get('structuredContent') is not None:
            text = json.dumps(result['structuredContent'])
        return text, bool(result.get('isError'))


def open_server(
    workspace: Any, argv: Any, extra_env: Optional[dict[str, str]]
) -> Any:
    """Start an MCP server in the workspace and return it with its client."""
    process = workspace.popen(
        argv,
        extra_env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return process, StdioClient(process)
