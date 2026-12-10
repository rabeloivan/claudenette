"""The protocol entry's shutdown cases (a clean stop that releases every IPC
resource) and wait_info, which polls a server until INFO answers."""
import json
import os
import signal
import time
from typing import Any, Callable

from .details import exit_detail, show_bytes
from .harness import SHUTDOWN, SHUTDOWN_GRACE, WAIT, Session
from .ipc_watch import IpcWatch, ipc_snapshot, sysv_queues


def wait_info(
    session: Session, ipc: str, name: str, ready: Any, timeout: Any = WAIT
) -> Any:
    """The parsed info JSON once ready(info) holds, the last answer
    otherwise."""
    deadline = time.monotonic() + timeout
    last: Any = ''
    while True:
        code, out, err = session.client(ipc, 'info', name)
        text = out.decode('utf-8', 'replace').strip()
        try:
            info = json.loads(text) if code == 0 else None
        except ValueError:
            info = None
        last = (
            info
            if isinstance(info, dict)
            else (text or exit_detail(code, err))
        )
        if (
            isinstance(info, dict)
            and ready(info)
            or time.monotonic() > deadline
        ):
            return last
        time.sleep(0.3)


def shutdown_cases(
    session: Session, ipc: str, check: Callable[..., bool]
) -> None:
    """Check that the server shuts down cleanly and releases its IPC
    resources.
    """
    before, watch = ipc_snapshot(), IpcWatch()
    other, other_ipc = session.server()
    if not check(
        other_ipc is not None and other_ipc != ipc,
        'a second server runs separately, with its own identifier',
        'a different IPC identifier',
        f'{other_ipc!r}',
        title='second ./server',
        value=other_ipc or '',
    ):
        return
    watch.follow(other)
    watch.declare(other_ipc)
    watch.start()
    session.client(other_ipc, 'create', 'second_only')
    code, out, err = session.client(ipc, 'list')
    check(b'second_only' not in out and code == 0, 'servers do not interfere',
          'the first server does not list second_only', show_bytes(out),
          title='list on the first server', value='independent')
    subscribers = []
    for name in ('watcher_a', 'watcher_b'):
        consumer, process = session.subscribe(other_ipc, 'second_only', name)
        watch.follow(process)
        subscribers.append(process)
        info = wait_info(
            session, other_ipc, name, lambda i: 'ipc' in i, timeout=1
        )
        if isinstance(info, dict):
            watch.declare(info.get('ipc'))
    session.client(
        other_ipc, 'produce', 'second_only', stdin=b'late:message\n'
    )
    time.sleep(0.5)
    other.signal(signal.SIGTERM)
    started = time.monotonic()
    codes = [p.wait(SHUTDOWN + SHUTDOWN_GRACE) for p in subscribers]
    check(
        codes == [0, 0],
        'on SIGTERM the server gets every subscribed consumer to exit 0',
        f'both consumers exit 0 within {SHUTDOWN}s (+{SHUTDOWN_GRACE}s'
        ' margin)',
        ', '.join(exit_detail(c) for c in codes),
        title='SIGTERM ./server (consumers)',
        value='exit 0, exit 0',
    )
    left = max(0.1, SHUTDOWN + SHUTDOWN_GRACE - (time.monotonic() - started))
    code = other.wait(left)
    check(
        code is not None and code >= 0,
        'the server handles SIGTERM and exits',
        f'exits by itself within {SHUTDOWN}s (+{SHUTDOWN_GRACE}s margin)',
        exit_detail(code),
        title='SIGTERM ./server',
        value=exit_detail(code),
    )
    time.sleep(0.5)
    watch.stop()
    queues = sysv_queues()
    leaked = sorted(
        name
        for name in ipc_snapshot() - before
        if (not os.path.isdir(name.split(' ')[0]) or name.startswith('System'))
        and watch.owns(name, queues)
    )
    check(
        code is not None and not leaked,
        'the server removes its IPC resources on stop',
        "none of the server's resources left in /tmp, /dev/shm, /dev/mqueue or"
        " ipcs -q",
        ', '.join(leaked[:5]) or 'the server did not stop',
        title='IPC cleanup',
        value='nothing left',
    )
    code, out, err = session.client(other_ipc, 'list')
    check(
        code in (1, 3),
        'a client of a stopped server fails instead of hanging',
        'exit 1 (identifier gone) or 3 (communication)',
        exit_detail(code, err),
        title='list on the stopped server',
        value=exit_detail(code),
    )
    # The other two precedence pairs ("1 > 3 > 2"): an argument error beats the
    # lost server, and the lost server beats the topic it cannot ask about.
    code, out, err = session.client(
        other_ipc, 'subscribe', 'second_only', 'bad/name'
    )
    check(
        code == 1,
        'an invalid client name comes before the lost server (1 > 3)',
        'exit 1',
        exit_detail(code, err),
        title='subscribe bad/name on the stopped server',
        value='exit 1',
    )
    code, out, err = session.client(other_ipc, 'produce', 'no_such_topic')
    check(
        code in (1, 3),
        'the lost server comes before a missing topic (3 > 2)',
        'exit 3 (or 1: identifier gone), never 2',
        exit_detail(code, err),
        title='produce no_such_topic on the stopped server',
        value=exit_detail(code),
    )
