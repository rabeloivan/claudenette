"""Which IPC resources belong to the server under test.

/tmp, /dev/shm, /dev/mqueue and the System V queues are shared by every program
and every user on the machine, so a resource that appears while the server runs
is not necessarily the server's. A new resource left after the stop counts as a
leak only when it is tied to the server: its owner is this user, and either the
server declared it (its identifier, a consumer's channel, a path starting with
one of them), or a process of the server or of its consumers held it (Linux
/proc, sampled while they run), or such a process last sent to or read from it
(System V queues).
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Optional, Union

from .harness import Process

DIRECTORIES = ('/tmp', '/dev/shm', '/dev/mqueue')
SAMPLE_EVERY = 0.05  # seconds between two looks at the watched processes
PROC = Path('/proc')
SYSV = re.compile(r'^System V queue key=(\S+) id=(\d+)$')


def ipc_snapshot() -> Any:
    """The IPC resources visible system-wide: /tmp and /dev/shm entries, POSIX
    message queues and System V message queues."""
    seen: set[str] = set()
    for directory in DIRECTORIES:
        try:
            seen.update(
                f'{directory}/{name}' for name in os.listdir(directory)
            )
        except OSError:
            pass
    if shutil.which('ipcs'):
        try:
            result = subprocess.run(
                ['ipcs', '-q'], capture_output=True, timeout=10, check=False
            )
            for row in result.stdout.decode('utf-8', 'replace').splitlines():
                fields = row.split()
                if len(fields) >= 2 and fields[0].startswith('0x'):
                    seen.add(f'System V queue key={fields[0]} id={fields[1]}')
        except subprocess.TimeoutExpired:
            pass
    return seen


def _process_group(pid: Union[int, str]) -> Optional[int]:
    """The process group of a running process, or None."""
    try:
        stat = (PROC / str(pid) / 'stat').read_text()
    except OSError:
        return None
    fields = stat[stat.rfind(')') + 2:].split()
    return int(fields[2]) if len(fields) > 2 else None


def _unix_sockets() -> Any:
    """{socket inode: bound path} from /proc/net/unix."""
    sockets: dict[str, str] = {}
    try:
        rows = (PROC / 'net' / 'unix').read_text().splitlines()[1:]
    except OSError:
        return sockets
    for row in rows:
        fields = row.split()
        if len(fields) >= 8 and fields[7].startswith('/'):
            sockets[fields[6]] = fields[7]
    return sockets


def sysv_queues() -> dict[str, tuple[int, int, int]]:
    """{queue id: (last sender pid, last reader pid, owner uid)} from
    /proc/sysvipc/msg."""
    queues: dict[str, tuple[int, int, int]] = {}
    try:
        rows = (PROC / 'sysvipc' / 'msg').read_text().splitlines()[1:]
    except OSError:
        return queues
    for row in rows:
        fields = row.split()
        if len(fields) >= 8:
            queues[fields[1]] = (
                int(fields[5]),
                int(fields[6]),
                int(fields[7]),
            )
    return queues


class IpcWatch:
    """The server's processes and what they hold, sampled in the background
    between start() and stop()."""

    def __init__(self) -> None:
        """Start with no process group and no IPC resource seen."""
        # process groups of the server and its consumers
        self.groups: set[int] = set()
        self.pids: set[int] = set()       # every process seen in them
        # paths they had open, mapped or bound as a socket
        self.paths: set[str] = set()
        self.declared: set[str] = (
            set()
        )  # identifiers the server printed or reported
        self.lock = threading.Lock()
        self.running = threading.Event()
        self.thread: Optional[threading.Thread] = None

    def follow(self, process: Process) -> None:
        """Watches a process started in its own session (Session.spawn)."""
        with self.lock:
            self.groups.add(process.proc.pid)
            self.pids.add(process.proc.pid)

    def declare(self, identifier: Any) -> None:
        """Note an IPC identifier the student passed on the command line."""
        if isinstance(identifier, str) and identifier.strip():
            with self.lock:
                self.declared.add(identifier.strip())

    def start(self) -> None:
        """Sample the watched processes in a thread, where /proc exists."""
        if not (PROC / 'self' / 'fd').is_dir():
            return
        self.running.set()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        """Stop sampling."""
        self.running.clear()
        if self.thread is not None:
            self.thread.join(5)
            self.thread = None

    def _run(self) -> None:
        """Sample until stopped."""
        while self.running.is_set():
            self.sample()
            time.sleep(SAMPLE_EVERY)

    def _members(self) -> Any:
        """Return the processes in the watched groups."""
        with self.lock:
            groups = set(self.groups)
        members = set()
        for entry in PROC.iterdir():
            if entry.name.isdigit() and _process_group(entry.name) in groups:
                members.add(int(entry.name))
        return members

    def sample(self) -> None:
        """One look at every process of the watched groups."""
        members = self._members()
        paths, sockets = set(), set()
        for pid in members:
            base = PROC / str(pid)
            try:
                descriptors = list((base / 'fd').iterdir())
            except OSError:
                continue
            for descriptor in descriptors:
                try:
                    target = os.readlink(descriptor)
                except OSError:
                    continue
                if target.startswith('socket:['):
                    sockets.add(target[8:-1])
                elif target.startswith('/'):
                    paths.add(target.removesuffix(' (deleted)'))
            try:
                maps = (base / 'maps').read_text().splitlines()
            except OSError:
                maps = []
            for row in maps:
                fields = row.split(None, 5)
                if len(fields) == 6 and fields[5].startswith('/'):
                    paths.add(fields[5].removesuffix(' (deleted)'))
        if sockets:
            bound = _unix_sockets()
            paths.update(bound[inode] for inode in sockets if inode in bound)
        with self.lock:
            self.pids |= members
            self.paths |= paths

    def _declared_path(self, path: str) -> bool:
        """Whether a path is one of the declared identifiers, in any
        IPC directory.
        """
        for identifier in self.declared:
            for root in ('',) + DIRECTORIES:
                name = (
                    root + '/' + identifier.lstrip('/') if root else identifier
                )
                if name.startswith('/') and (
                    path == name or path.startswith(name)
                ):
                    return True
        return False

    def owns(self, resource: str, queues: Any = None) -> bool:
        """True when a resource from ipc_snapshot() is tied to the watched
        server."""
        uid = os.getuid()
        match = SYSV.match(resource)
        if match:
            queues = sysv_queues() if queues is None else queues
            sender, reader, owner = queues.get(match.group(2), (0, 0, None))
            if owner is not None and owner != uid:
                return False
            return (match.group(2) in self.declared or sender in self.pids
                    or reader in self.pids)
        try:
            status = os.lstat(resource)
        except OSError:
            return False
        if status.st_uid != uid:
            return False
        # By path, not inode: /tmp hands a removed FIFO's inode number to the
        # next file.
        return resource in self.paths or self._declared_path(resource)
