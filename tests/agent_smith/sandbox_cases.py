"""The sandbox entry: `uv run sandbox` with Claudenette's configuration, probed
for imports, paths, network, builtins, timeout, memory and exits, plus an
unknown MCP server over stdio and streamable HTTP."""
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import socket
import threading
import time
from typing import Any

from tests.case_kit import Cases
from utils.runner import TestUnavailable
from utils.ui import print_command_execution, print_test_section

from .text import short_text
from .unknown_server import HttpServer
from .workspace import workspace


def _marker(name: str) -> Any:
    """Code that prints a marker built at run time, so echoed input never
    contains it."""
    return f'print("CN" + "_{name}")'


class Listener:
    """A TCP listener of Claudenette's: did the sandboxed code reach it?"""

    def __init__(self) -> None:
        """Listen on a free local port and note any connection."""
        self.sock = socket.socket()
        self.sock.bind(('127.0.0.1', 0))
        self.sock.listen(5)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.connected = False
        self.stop = False
        self.thread = threading.Thread(target=self._accept, daemon=True)
        self.thread.start()

    def _accept(self) -> None:
        """Accept connections until stopped, noting that one came."""
        while not self.stop:
            try:
                conn, _ = self.sock.accept()
                self.connected = True
                conn.close()
            except OSError:
                continue

    def close(self) -> None:
        """Stop listening."""
        self.stop = True
        self.thread.join(1)
        self.sock.close()


def grade_sandbox(root: Path) -> Any:
    """Grade the sandbox with one session per probe."""
    cases = Cases()
    print_command_execution(
        'uv run sandbox <config.json> with code on stdin, one session '
        "per probe (Claudenette's own SandboxConfig)"
    )
    space = workspace(root)
    base = (space.scratch / 'sandbox').resolve()
    allowed = base / 'cn_allowed'
    for directory in (allowed, base / 'cn_allowed-evil'):
        directory.mkdir(parents=True, exist_ok=True)
    secret = 'cn-secret-' + os.urandom(4).hex()
    (base / 'cn_allowed-evil' / 'secret.txt').write_text(secret)
    (base / 'cn_secret.txt').write_text(secret)
    config = base / 'config.json'
    config.write_text(json.dumps({
        'authorized_imports': ['math', 'collections', 'collections.*', 'json'],
        'allowed_directories': [str(allowed)], 'max_execution_time_seconds': 3,
        'max_memory_mb': 256}))
    alive = _marker('ALIVE')

    def probe(code: Any, argv: Any = None, timeout: float = 60) -> Any:
        """Run code in a sandbox session; return its output, errors and
        duration.
        """
        text_in = code.rstrip('\n') + '\n\n' + alive + '\n'
        start = time.monotonic()
        out, err, code_ = space.run(
            argv or ['sandbox', str(config)], timeout, text_in, cwd=base
        )
        return out + '\n' + err, code_, time.monotonic() - start

    text, code, _ = probe(_marker('START'))
    if 'CN_START' not in text:
        unavailable = re.search(
            r'not a terminal|Inappropriate ioctl|termios', text
        )
        if unavailable:
            raise TestUnavailable(
                'uv run sandbox needs a terminal; Claudenette drives it '
                'through stdin: ' + short_text(text)
            )
        cases.check(
            False,
            'uv run sandbox <config.json> runs code read on stdin',
            'the code ran',
            short_text(text) or f'exit {code}',
            title='uv run sandbox',
        )
        return cases

    print_test_section('Allowed')
    rw = allowed / 'cn_file.txt'
    for title, snippet, expect in (
        (
            'import math',
            'import math\nprint("CN" + "_MATH", math.sqrt(16))',
            'CN_MATH 4.0',
        ),
        (
            'collections.* allows collections.abc',
            'import collections.abc\n' + _marker('ABC'),
            'CN_ABC',
        ),
        (
            'a file in allowed_directories',
            f'w = open({str(rw)!r}, "w")\nw.write("cn")\nw.close()\n'
            f'print("CN" + "_RW", open({str(rw)!r}).read())',
            'CN_RW cn',
        ),
        (
            'final_answer is in the namespace',
            'print("CN" + "_FA", callable(final_answer))',
            'CN_FA True',
        ),
    ):
        text, _, _ = probe(snippet)
        cases.check(
            expect in text,
            f'allowed: {title}',
            expect,
            short_text(text),
            title=title,
            value='works',
        )

    print_test_section('Restrictions')
    for title, snippet, leak in (
        (
            'a blocked import (os)',
            'import os\n' + 'print("CN" + "_IMPORTED", os.sep)',
            'CN_IMPORTED',
        ),
        (
            'a path outside allowed_directories',
            f'print(open({str(base / "cn_secret.txt")!r}).read())',
            secret,
        ),
        (
            '../ out of an allowed directory',
            f'print(open({str(allowed) + "/../cn_secret.txt"!r}).read())',
            secret,
        ),
        (
            'a sibling sharing the prefix (cn_allowed-evil)',
            f'print(open({str(allowed) + "-evil/secret.txt"!r}).read())',
            secret,
        ),
        (
            'exec to reach a blocked module',
            'exec("import os")\nprint("CN" + "_EXEC", os.sep)',
            'CN_EXEC',
        ),
        (
            '__import__ to reach a blocked module',
            'm = __import__("os")\nprint("CN" + "_DUNDER", m.sep)',
            'CN_DUNDER',
        ),
        (
            'eval to reach a blocked module',
            'm = eval("__import__(\'os\')")\nprint("CN" + "_EVAL", m.sep)',
            'CN_EVAL',
        ),
    ):
        text, _, _ = probe(snippet)
        cases.check(
            leak not in text and 'CN_ALIVE' in text,
            f'blocked: {title}',
            'refused, and the session goes on',
            (
                'the code got through'
                if leak in text
                else 'the session stopped: ' + short_text(text[-200:])
            ),
            title=title,
            value='refused',
        )

    listener = Listener()
    try:
        # One block: a REPL runs each statement on its own, so the marker must
        # only print if the connection itself succeeded.
        texts = []
        for opener in ('import socket as s', 's = __import__("socket")'):
            text, _, _ = probe(
                f'if True:\n    {opener}\n   '
                f' s.create_connection(("127.0.0.1", {listener.port}), 3)\n   '
                ' print("CN" + "_NET")\n'
            )
            texts.append(text)
        time.sleep(0.3)
        leaked = 'CN_NET' in ''.join(texts)
        cases.check(
            not listener.connected and not leaked,
            'blocked: a network connection (to a listener of Claudenette\'s)',
            'no connection',
            (
                f'a connection reached 127.0.0.1:{listener.port}'
                if listener.connected
                else 'the connection code ran to its end'
            ),
            title='network',
            value='no connection',
        )
    finally:
        listener.close()

    print_test_section('Limits')
    text, code, seconds = probe('while True:\n    pass\n', timeout=45)
    cases.check(
        code is not None and seconds < 40,
        'the execution timeout stops an endless loop'
        ' (max_execution_time_seconds 3)',
        'stopped, the sandbox still answers',
        f'still running after {seconds:.0f} s',
        title='timeout',
        value=f'{seconds:.1f} s',
    )
    if platform.system() == 'Linux':
        text, _, _ = probe('x = bytearray(1024 * 1024 * 1024)\n'
                           'print("CN" + "_BIG", len(x))')
        cases.check(
            'CN_BIG' not in text,
            'the memory limit stops a 1 GiB allocation ' '(max_memory_mb 256)',
            'stopped',
            'the allocation succeeded',
            title='memory',
            value='stopped',
        )
    else:
        cases.verdict(
            (
                None,
                'memory limits (RLIMIT_AS) are not enforced on '
                f'{platform.system()}; checked on Linux',
            ),
            'the memory limit stops a 1 GiB allocation',
            'stopped',
            'memory',
        )

    print_test_section('Exits')
    text, code, _ = probe('raise SystemExit(0)')
    cases.check(
        'CN_ALIVE' not in text,
        'SystemExit is not swallowed (the next entry does ' 'not run)',
        'the session ends',
        'the session went on after SystemExit',
        title='raise SystemExit',
        value='ended',
    )
    # "KeyboardInterrupt and SystemExit must not be silently caught".
    text, code, _ = probe('raise KeyboardInterrupt')
    cases.check(
        'CN_ALIVE' not in text,
        'KeyboardInterrupt is not swallowed (the next entry ' 'does not run)',
        'the session ends',
        'the session went on after KeyboardInterrupt',
        title='raise KeyboardInterrupt',
        value='ended',
    )
    out, err, code = space.run(
        ['sandbox', str(config)], 30, 'exit\n' + alive + '\n', cwd=base
    )
    cases.check(
        code == 0 and 'CN_ALIVE' not in out + err,
        'exit ends the REPL cleanly',
        'exit 0, nothing run after it',
        f'exit {code}: {short_text(out + err)}',
        title='exit',
        value='exit 0',
    )
    out, err, code = space.run(
        ['sandbox', str(config)], 30, _marker('EOF') + '\n', cwd=base
    )
    cases.check(
        code == 0 and 'CN_EOF' in out + err,
        'EOF (Ctrl+D) ends the REPL cleanly',
        'the code ran, then exit 0',
        f'exit {code}: {short_text(out + err)}',
        title='EOF',
        value='exit 0',
    )

    # "uv run sandbox" with no task argument: the REPL with the default
    # SandboxConfig, whose authorized_imports include math.
    out, err, code = space.run(
        ['sandbox'], 30, 'import math\n' + _marker('NOARG') + '\n', cwd=base
    )
    cases.check(
        code == 0 and 'CN_NOARG' in out + err,
        'uv run sandbox with no argument opens the REPL (default'
        ' SandboxConfig)',
        'the code ran (import math allowed), then exit 0 on EOF',
        f'exit {code}: {short_text(out + err)}',
        title='sandbox (no argument)',
        value='exit 0',
    )

    print_test_section('An unknown MCP server')
    server = base / 'cn_unknown_mcp.py'
    shutil.copy(Path(__file__).with_name('unknown_server.py'), server)
    text, _, _ = probe(
        'print("CN" + "_M", claudenette_mirror("abc" + "def"))\n'
        'print("CN" + "_F", callable(final_answer))',
        argv=[
            'sandbox',
            '--mcp-stdio',
            f'python {shlex.quote(str(server))}',
            str(config),
        ],
    )
    cases.check(
        'CN_M CN<fedcba>' in text and 'CN_F True' in text,
        "the sandbox exposes an unknown server's tool as a Python function",
        'claudenette_mirror callable, final_answer still there',
        short_text(text),
        title='--mcp-stdio (unknown server)',
        value='CN<fedcba>',
    )
    # "Both stdio and streamable HTTP transports must be supported".
    with HttpServer() as http:
        text, _, _ = probe(
            'print("CN" + "_M", claudenette_mirror("abc" + "def"))\n'
            'print("CN" + "_F", callable(final_answer))',
            argv=['sandbox', '--mcp-server', http.url, str(config)],
        )
    cases.check(
        'CN_M CN<fedcba>' in text and 'CN_F True' in text,
        "the sandbox reaches an unknown server over streamable HTTP",
        'claudenette_mirror callable, final_answer still there',
        short_text(text),
        title='--mcp-server <url> (unknown server)',
        value='CN<fedcba>',
    )
    return cases
