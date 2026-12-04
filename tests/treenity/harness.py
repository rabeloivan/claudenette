"""Running ./server and ./client: background processes, timeouts and IPC snapshots."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import threading
import time

CLIENT_TIMEOUT = 15     # one management command; generous for emulated machines
WAIT = 15               # a message or an exit the subject expects
SHUTDOWN = 5            # the subject's commit timeout
SHUTDOWN_GRACE = 5      # scheduling margin on top of it
OUTPUT_LIMIT = 4 << 20  # bytes kept per stream


class Process:
    """A background process whose stdout is collected as bytes."""

    def __init__(self, argv, cwd, stdin=None, env=None):
        self.argv = [str(a) for a in argv]
        self.output = bytearray()
        self.lock = threading.Lock()
        self.proc = subprocess.Popen(self.argv, cwd=cwd, env=env,
                                     stdin=subprocess.PIPE if stdin is not None
                                     else subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     start_new_session=True)
        self.errors = bytearray()
        self.readers = [threading.Thread(target=self._read, args=(self.proc.stdout,
                                                                  self.output), daemon=True),
                        threading.Thread(target=self._read, args=(self.proc.stderr,
                                                                  self.errors), daemon=True)]
        for reader in self.readers:
            reader.start()
        if stdin is not None:
            try:
                self.proc.stdin.write(stdin)
                self.proc.stdin.close()
            except OSError:
                pass

    def _read(self, stream, sink):
        # Kept up to a bound: a consumer that floods (a message sent again and again)
        # is already wrong, and must not fill the grader's memory.
        for chunk in iter(lambda: stream.read1(4096), b''):
            with self.lock:
                if len(sink) < OUTPUT_LIMIT:
                    sink.extend(chunk)

    def stdout(self):
        with self.lock:
            return bytes(self.output)

    def stderr(self):
        with self.lock:
            return bytes(self.errors).decode('utf-8', 'replace')

    def wait_output(self, predicate, timeout=WAIT):
        """True once predicate(stdout bytes) holds, False after the timeout."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate(self.stdout()):
                return True
            if self.proc.poll() is not None:
                for reader in self.readers:
                    reader.join(1)
                return predicate(self.stdout())
            time.sleep(0.05)
        return predicate(self.stdout())

    def signal(self, number):
        if self.proc.poll() is None:
            try:
                self.proc.send_signal(number)
            except ProcessLookupError:
                pass

    def wait(self, timeout=WAIT):
        """The exit code, negative for a signal, or None when it is still running."""
        try:
            code = self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            return None
        for reader in self.readers:
            reader.join(1)
        return code

    def kill(self):
        """Kills the process and everything it started."""
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            pass


def lines(data):
    return data.decode('utf-8', 'replace').splitlines()


class Session:
    """The built programs and everything started from them, killed at the end."""

    def __init__(self, bindir):
        self.bindir = Path(bindir)
        self.cwd = self.bindir
        self.started = []

    def spawn(self, argv, stdin=None, env=None):
        process = Process(argv, self.cwd, stdin=stdin, env=env)
        self.started.append(process)
        return process

    def server(self):
        """(process, IPC identifier or None)."""
        process = self.spawn([self.bindir / 'server'])
        process.wait_output(lambda out: b'\n' in out, WAIT)
        first = lines(process.stdout())
        return process, (first[0].strip() or None) if first else None

    def client(self, ipc, *args, stdin=b'', timeout=CLIENT_TIMEOUT):
        """(exit code or None when it hung, stdout bytes, stderr text)."""
        try:
            result = subprocess.run([str(self.bindir / 'client'), ipc, *args], cwd=self.cwd,
                                    input=stdin, capture_output=True, timeout=timeout,
                                    check=False, start_new_session=True)
        except subprocess.TimeoutExpired as exc:
            return None, exc.stdout or b'', (exc.stderr or b'').decode('utf-8', 'replace')
        return result.returncode, result.stdout, result.stderr.decode('utf-8', 'replace')

    def subscribe(self, ipc, topic, name, *options):
        """A subscribed consumer, or None when it did not confirm in time."""
        process = self.spawn([self.bindir / 'client', ipc, 'subscribe', topic, name,
                              *options])
        confirmed = process.wait_output(lambda out: b'\n' in out, WAIT)
        return process if confirmed else None, process

    def close(self):
        for process in reversed(self.started):
            if process.proc.poll() is None:
                process.signal(signal.SIGTERM)
        deadline = time.monotonic() + SHUTDOWN + SHUTDOWN_GRACE
        for process in self.started:
            left = max(0.1, deadline - time.monotonic())
            if process.wait(left) is None:
                process.kill()


def consumed(process, header_lines=1):
    """The text messages a consumer printed after its confirmation line."""
    return lines(process.stdout())[header_lines:]


def raw_records(data):
    """[(offset, key, value)] after the confirmation line, or None when malformed."""
    newline = data.find(b'\n')
    if newline < 0:
        return None
    body, records, at = data[newline + 1:], [], 0
    while at < len(body):
        if len(body) - at < 8:
            return None
        offset = int.from_bytes(body[at:at + 4], 'little')
        size = int.from_bytes(body[at + 4:at + 8], 'little')
        key = body[at + 8:at + 8 + size]
        at += 8 + size
        if len(key) != size or len(body) - at < 4:
            return None
        size = int.from_bytes(body[at:at + 4], 'little')
        value = body[at + 4:at + 4 + size]
        at += 4 + size
        if len(value) != size:
            return None
        records.append((offset, key, value))
    return records


def raw_input(records):
    out = bytearray()
    for key, value in records:
        out += len(key).to_bytes(4, 'little') + key + len(value).to_bytes(4, 'little') + value
    return bytes(out)


def ipc_snapshot():
    """The IPC resources visible system-wide: /tmp and /dev/shm entries, POSIX message
    queues and System V message queues."""
    seen = set()
    for directory in ('/tmp', '/dev/shm', '/dev/mqueue'):
        try:
            seen.update(f'{directory}/{name}' for name in os.listdir(directory))
        except OSError:
            pass
    if shutil.which('ipcs'):
        try:
            result = subprocess.run(['ipcs', '-q'], capture_output=True, timeout=10,
                                    check=False)
            for row in result.stdout.decode('utf-8', 'replace').splitlines():
                fields = row.split()
                if len(fields) >= 2 and fields[0].startswith('0x'):
                    seen.add(f'System V queue key={fields[0]} id={fields[1]}')
        except subprocess.TimeoutExpired:
            pass
    return seen


def own_scratch(name):
    """Claudenette's own temporary directories, never the student's resources."""
    return Path(name).name.startswith(('claudenette-', 'tmp')) and os.path.isdir(name)
