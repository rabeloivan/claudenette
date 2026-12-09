"""A scripted OpenAI-compatible chat server on 127.0.0.1, standard library
only.

It answers /chat/completions (plain JSON or SSE streaming) and /models under
any path prefix, cuts each reply at the request's stop sequences as real
providers do, and always reports usage. Every request body is kept for the
checks.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from typing import Any


def _tokens(text: str) -> int:
    """Return the token count the provider reports for text."""
    # Deliberately low (about half of what a real tokenizer counts, ~4
    # characters per token): an agent that counts with its own tokenizer still
    # reports at least this, one that drops the provider's usage (or counts
    # nothing) reports less.
    return max(1, len(text) // 8)


class MockProvider:
    """A scripted OpenAI-compatible provider on 127.0.0.1."""

    def __init__(self, replies: Any) -> None:
        """replies: a list of reply texts; the last one repeats."""
        self.replies = list(replies)
        self.requests: list[Any] = []
        self.usages: list[Any] = []
        self.lock = threading.Lock()
        handler = self._handler()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f'http://127.0.0.1:{self.port}/v1'
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True
        )

    def __enter__(self) -> Any:
        """Start serving."""
        self.thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        """Stop serving and close the socket."""
        self.server.shutdown()
        self.server.server_close()

    def _reply(self, body: Any) -> Any:
        """Record a request and return the next scripted completion."""
        with self.lock:
            self.requests.append(body)
            text = self.replies[min(len(self.requests), len(self.replies)) - 1]
        stops = body.get('stop') or []
        if isinstance(stops, str):
            stops = [stops]
        cut = [text.find(s) for s in stops if s and s in text]
        if cut:
            text = text[:min(cut)]
        prompt = ''.join(
            str(m.get('content', '')) for m in body.get('messages', [])
        )
        usage = {
            'prompt_tokens': _tokens(prompt),
            'completion_tokens': _tokens(text),
            'total_tokens': _tokens(prompt) + _tokens(text),
        }
        with self.lock:
            self.usages.append(usage)
        return text, usage

    def _handler(self) -> Any:
        """Return the request handler class bound to this provider."""
        provider = self

        class Handler(BaseHTTPRequestHandler):
            """Answer the models list and chat completion requests."""

            protocol_version = 'HTTP/1.1'

            def log_message(self, *args: Any) -> None:
                """Keep requests out of the grader's output."""
                pass

            def _json(self, status: int, payload: Any) -> None:
                """Send a JSON response."""
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                """List the scripted model, and answer 404 to anything else."""
                if self.path.rstrip('/').endswith('/models'):
                    self._json(
                        200,
                        {
                            'object': 'list',
                            'data': [
                                {
                                    'id': 'claudenette-mock',
                                    'object': 'model',
                                    'owned_by': 'local',
                                }
                            ],
                        },
                    )
                else:
                    self._json(404, {'error': {'message': 'not found'}})

            def do_POST(self) -> Any:
                """Answer a chat completion with the next scripted reply."""
                length = int(self.headers.get('Content-Length') or 0)
                try:
                    body = json.loads(self.rfile.read(length) or b'{}')
                except ValueError:
                    return self._json(
                        400, {'error': {'message': 'invalid JSON'}}
                    )
                if (
                    not self.path.split('?')[0]
                    .rstrip('/')
                    .endswith('/chat/completions')
                ):
                    return self._json(404, {'error': {'message': 'not found'}})
                text, usage = provider._reply(body)
                model = body.get('model', 'claudenette-mock')
                created = int(time.time())
                if body.get('stream'):
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream')
                    self.send_header('Cache-Control', 'no-cache')
                    self.send_header('Connection', 'close')
                    self.end_headers()
                    chunks = [
                        {'role': 'assistant', 'content': ''},
                        {'content': text},
                    ]
                    for delta in chunks:
                        event = {
                            'id': 'cn-1',
                            'object': 'chat.completion.chunk',
                            'created': created,
                            'model': model,
                            'choices': [
                                {
                                    'index': 0,
                                    'delta': delta,
                                    'finish_reason': None,
                                }
                            ],
                        }
                        self.wfile.write(
                            b'data: ' + json.dumps(event).encode() + b'\n\n'
                        )
                    final = {
                        'id': 'cn-1',
                        'object': 'chat.completion.chunk',
                        'created': created,
                        'model': model,
                        'choices': [
                            {'index': 0, 'delta': {}, 'finish_reason': 'stop'}
                        ],
                        'usage': usage,
                    }
                    self.wfile.write(
                        b'data: ' + json.dumps(final).encode() + b'\n\n'
                    )
                    self.wfile.write(b'data: [DONE]\n\n')
                    self.wfile.flush()
                    self.close_connection = True
                    return
                self._json(
                    200,
                    {
                        'id': 'cn-1',
                        'object': 'chat.completion',
                        'created': created,
                        'model': model,
                        'choices': [
                            {
                                'index': 0,
                                'finish_reason': 'stop',
                                'message': {
                                    'role': 'assistant',
                                    'content': text,
                                },
                            }
                        ],
                        'usage': usage,
                    },
                )

        return Handler
