"""Starting the student's server through `make run-server` and talking TAP to
it.

The port is not set by the RFC or the subject: the server is started as the
group wrote it, and the TCP ports its processes listen on are found from
outside (/proc on Linux, lsof elsewhere). The one that greets with the RFC line
is the server.
"""
import atexit
import os
from pathlib import Path
import platform
import pty
import re
import select
import signal
import socket
import struct
import subprocess
import threading
import time
from typing import Any, Optional

GREETING = 'OK hello proto=1'
# run-server may compile first, on slow or emulated machines
STARTUP = 180
REPLY = 5              # one command's reply
EVENT = 3              # an event caused by another client
OUTPUT_LIMIT = 1 << 20
_running: list['Server'] = []


def _stop_all() -> None:
    """Stop every server still running."""
    for server in list(_running):
        server.stop()


atexit.register(_stop_all)


class Server:
    """`make run-server` in its own process group, with its output kept."""

    def __init__(self, directory: Path) -> None:
        """Prepare to run make run-server in a directory."""
        self.directory = Path(directory)
        self.output = bytearray()
        self.port: Optional[int] = None
        self.proc: Optional[subprocess.Popen[bytes]] = None
        self.lock = threading.Lock()

    def start(self) -> tuple[Optional[int], Optional[str]]:
        """(port, None) once a port greets, or (None, reason)."""
        env = dict(os.environ)
        # A terminal, not a pipe: C stdio then flushes each line, so a log
        # written to stdout is seen even when the server is killed without
        # flushing.
        self.master, slave = pty.openpty()
        self.proc = subprocess.Popen(
            ['make', '-C', str(self.directory), 'run-server'],
            stdin=subprocess.DEVNULL,
            stdout=slave,
            stderr=slave,
            env=env,
            start_new_session=True,
        )
        os.close(slave)
        _running.append(self)
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        deadline = time.monotonic() + STARTUP
        tried: dict[int, int] = {}
        while time.monotonic() < deadline:
            for port in listening_ports(self.proc.pid):
                if tried.get(port, 0) >= 3:
                    continue
                tried[port] = tried.get(port, 0) + 1
                if greets(port):
                    self.port = port
                    return port, None
            if self.proc.poll() is not None:
                return (
                    None,
                    (
                        f'make run-server exited ({self.proc.returncode})'
                        f' without a server listening: {self.tail()}'
                    ),
                )
            time.sleep(0.2)
        if tried:
            return (
                None,
                (
                    'the server listens on'
                    f' {", ".join(map(str, sorted(tried)))} but never sends'
                    f' "{GREETING}"'
                ),
            )
        return None, f'no TCP port listening after {STARTUP}s: {self.tail()}'

    def _read(self) -> None:
        """Copy the server's terminal output until it closes."""
        while True:
            try:
                chunk = os.read(self.master, 4096)
            except OSError:         # EIO on Linux once every writer has closed
                break
            if not chunk:
                break
            with self.lock:
                if len(self.output) < OUTPUT_LIMIT:
                    self.output.extend(chunk.replace(b'\r\n', b'\n'))
        try:
            os.close(self.master)
        except OSError:
            pass

    def tail(self, lines: Any = 4) -> Any:
        """Return the last lines of the server's output on one line."""
        with self.lock:
            text = bytes(self.output).decode('utf-8', 'replace')
        kept = [line for line in text.strip().splitlines() if line.strip()]
        return ' | '.join(kept[-lines:]) if kept else '(no output)'

    def text(self) -> Any:
        """Return the server's output so far."""
        with self.lock:
            return bytes(self.output).decode('utf-8', 'replace')

    def alive(self) -> Any:
        """Whether the server process still runs."""
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        """Terminate the server's process group, then kill it if needed."""
        if self.proc is None:
            return
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(self.proc.pid, sig)
            except (ProcessLookupError, PermissionError):
                break
            try:
                self.proc.wait(timeout=3)
                break
            except subprocess.TimeoutExpired:
                continue
        # A server that left make's group (setsid, a daemon) is still found by
        # its port.
        for pid in _group_pids(self.proc.pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        if self in _running:
            _running.remove(self)
        self.proc = None
        self.reader.join(timeout=2)     # the last lines of the log


# ---------------------------------------------------------------- port
# discovery

def _group_pids(pgid: int) -> Any:
    """Process ids whose process group is pgid."""
    if platform.system() == 'Linux':
        pids = []
        for entry in os.listdir('/proc'):
            if not entry.isdigit():
                continue
            try:
                stat = Path(f'/proc/{entry}/stat').read_text()
            except OSError:
                continue
            fields = stat[stat.rfind(')') + 2:].split()
            if len(fields) > 2 and fields[2] == str(pgid):
                pids.append(int(entry))
        return pids
    try:
        out = subprocess.run(
            ['ps', '-A', '-o', 'pid=,pgid='],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    pids = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == str(pgid):
            pids.append(int(parts[0]))
    return pids


def listening_ports(pgid: int) -> Any:
    """Return the TCP ports a process group listens on."""
    pids = _group_pids(pgid)
    if not pids:
        return []
    if platform.system() == 'Linux':
        return _linux_ports(pids)
    return _lsof_ports(pids)


def _linux_ports(pids: list[int]) -> Any:
    """Return the listening ports of processes, from /proc."""
    inodes = set()
    for pid in pids:
        try:
            for fd in os.listdir(f'/proc/{pid}/fd'):
                try:
                    link = os.readlink(f'/proc/{pid}/fd/{fd}')
                except OSError:
                    continue
                if link.startswith('socket:['):
                    inodes.add(link[8:-1])
        except OSError:
            continue
    ports = set()
    for table in ('/proc/net/tcp', '/proc/net/tcp6'):
        try:
            lines = Path(table).read_text().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            fields = line.split()
            if len(fields) > 9 and fields[3] == '0A' and fields[9] in inodes:
                ports.add(int(fields[1].rsplit(':', 1)[1], 16))
    return sorted(ports)


def _lsof_ports(pids: list[int]) -> Any:
    """Return the listening ports of processes, from lsof."""
    try:
        out = subprocess.run(
            [
                'lsof',
                '-nP',
                '-a',
                '-iTCP',
                '-sTCP:LISTEN',
                '-p',
                ','.join(map(str, pids)),
                '-Fn',
            ],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return sorted(
        {int(m.group(1)) for m in re.finditer(r'^n.*:(\d+)$', out, re.M)}
    )


def greets(port: int) -> Any:
    """Whether a port sends the RFC greeting on connection, over IPv4 or
    IPv6.
    """
    for host in ('127.0.0.1', '::1'):
        try:
            with socket.create_connection((host, port), timeout=2) as sock:
                sock.settimeout(3)
                data = b''
                while b'\n' not in data and len(data) < 256:
                    chunk = sock.recv(256)
                    if not chunk:
                        break
                    data += chunk
                if data.split(b'\n', 1)[0].rstrip(b'\r') == GREETING.encode():
                    return True
        except OSError:
            continue
    return False


# ---------------------------------------------------------------- one client

class Client:
    """A TCP client: replies are the non-EVT lines, events are kept aside.

    Client.seen keeps every event any client received, for session-wide
    checks."""

    seen: list[str] = []

    def __init__(self, port: int, nodelay: Any = False) -> None:
        """Connect to the server on IPv4, or IPv6 when that fails."""
        sock: Optional[socket.socket] = None
        for host in ('127.0.0.1', '::1'):
            try:
                sock = socket.create_connection((host, port), timeout=REPLY)
                break
            except OSError:
                continue
        if sock is None:
            raise OSError(f'cannot connect to port {port}')
        self.sock: socket.socket = sock
        if nodelay:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.buffer = b''
        self.events: list[str] = []
        self.replies: list[str] = []
        self.closed = False
        self.greeting = self.reply()

    def send(self, data: Any) -> None:
        """Send text or bytes to the server."""
        if isinstance(data, str):
            data = data.encode('utf-8')
        self.sock.sendall(data)

    def _fill(self, timeout: Any) -> Any:
        """Read what arrives within timeout; False once the server closed."""
        if self.closed:
            return False
        ready, _, _ = select.select([self.sock], [], [], max(timeout, 0))
        if not ready:
            return True
        try:
            chunk = self.sock.recv(65536)
        except OSError:
            chunk = b''
        if not chunk:
            self.closed = True
            return False
        self.buffer += chunk
        while b'\n' in self.buffer:
            raw, self.buffer = self.buffer.split(b'\n', 1)
            line = raw.rstrip(b'\r').decode('utf-8', 'replace')
            if line.startswith('EVT '):
                self.events.append(line)
                Client.seen.append(line)
            else:
                self.replies.append(line)
        return True

    def reply(self, timeout: Any = REPLY) -> Any:
        """The next non-EVT line, or None (closed or silent)."""
        deadline = time.monotonic() + timeout
        while not self.replies:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not self._fill(min(remaining, 0.2)):
                if not self.replies:
                    return None
        return self.replies.pop(0)

    def command(self, line: str, timeout: Any = REPLY) -> Any:
        """Send a command line and return the reply."""
        self.send(line + '\n')
        return self.reply(timeout)

    def event(self, predicate: Any, timeout: Any = EVENT) -> Any:
        """The first kept event that predicate accepts (consumed), or None."""
        deadline = time.monotonic() + timeout
        while True:
            for index, line in enumerate(self.events):
                if predicate(line):
                    return self.events.pop(index)
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not self._fill(min(remaining, 0.2)):
                for index, line in enumerate(self.events):
                    if predicate(line):
                        return self.events.pop(index)
                return None

    def drain(self, wait: Any = 0.3) -> None:
        """Read what arrives within wait and forget the events."""
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline and self._fill(0.05):
            pass
        self.events.clear()

    def abort(self) -> None:
        """Close with a reset, as a client that vanishes mid-session."""
        try:
            self.sock.setsockopt(
                socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0)
            )
        except OSError:
            pass
        self.close()

    def close(self) -> None:
        """Close the connection."""
        try:
            self.sock.close()
        except OSError:
            pass
        self.closed = True
