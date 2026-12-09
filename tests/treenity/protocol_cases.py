"""The protocol entry: the subject's Commands Specification driven through the
exact command lines - INFO, every command and error, ordering across clients,
shutdown."""
import json
import os
from pathlib import Path
import signal
import time
from typing import Any, Callable, Sequence

from tests.case_kit import Cases
from utils.ui import print_command_execution, print_test_section

from . import build
from .details import exit_detail, received_lines, show_bytes
from .harness import (
    SHUTDOWN,
    SHUTDOWN_GRACE,
    WAIT,
    Session,
    consumed,
    raw_input,
    raw_records,
)
from .ipc_watch import IpcWatch, ipc_snapshot, sysv_queues


EXAMPLE = [
    b'user.create:{"user":"reach","age":25}',
    b'user.update:{"user":"norminet","age":42}',
    b'user.delete:{"user":"froz","age":24}',
    b'user.create:{"user":"moulinette","age":1337}',
]


INVALID_IPC = 'claudenette-no-such-ipc-identifier'


def grade_protocol(root: Path) -> Any:
    """Grade the server and client against the subject's protocol."""
    cases = Cases()
    print_command_execution(
        './server, then ./client commands against it (built with make '
        'in a scratch copy)'
    )
    directory, reason = build.shared_build(root)
    if directory is None:
        cases.check(
            False,
            'the programs build',
            './server and ./client',
            reason,
            title='Build',
        )
        return cases
    session = Session(directory)
    try:
        _protocol_cases(session, cases)
    finally:
        session.close()
    return cases


def _protocol_cases(session: Session, cases: Cases) -> None:
    """Check the server and every client command in one session."""
    check = cases.check
    print_test_section('Server')
    server, ipc = session.server()
    if not check(
        ipc is not None,
        'the server prints its IPC identifier on stdout',
        'a first line such as /tmp/operator.server.1337',
        f'nothing within {WAIT}s'
        f' ({exit_detail(server.proc.poll(), server.stderr())})',
        title='./server',
        value=ipc or '',
    ):
        return

    print_test_section('Topics')
    code, out, err = session.client(ipc, 'create', 'user_events')
    check(
        code == 0 and out.strip() == b'topic created',
        'create prints the confirmation',
        'topic created, exit 0',
        f'{show_bytes(out)!r}, {exit_detail(code, err)}',
        title='create user_events',
        value='topic created',
    )
    session.client(ipc, 'create', 'orders')
    code, out, err = session.client(ipc, 'create', 'user_events')
    check(
        code == 2,
        'creating an existing topic is a topic error',
        'exit 2',
        exit_detail(code, err),
        title='create user_events (again)',
        value='exit 2',
    )
    code, out, err = session.client(ipc, 'list')
    listed = out.decode('utf-8', 'replace').strip().split(',')
    check(
        code == 0 and sorted(listed) == ['orders', 'user_events'],
        'list prints the topics, comma-separated',
        'user_events,orders (any order), exit 0',
        f'{show_bytes(out)!r}, {exit_detail(code, err)}',
        title='list',
        value=show_bytes(out),
    )
    code, out, err = session.client(ipc, 'create', 'bad name!')
    check(
        code == 1,
        'a topic name outside ^[a-zA-Z0-9_.-]{1,32}$ is rejected',
        'exit 1',
        exit_detail(code, err),
        title='create "bad name!"',
        value='exit 1',
    )
    code, out, err = session.client(INVALID_IPC, 'list')
    check(code == 1, 'an invalid IPC identifier is a general error', 'exit 1',
          exit_detail(code, err), title=f'{INVALID_IPC} list', value='exit 1')
    code, out, err = session.client(INVALID_IPC, 'produce', 'no_such_topic')
    check(
        code == 1,
        'an invalid IPC identifier comes before a missing topic (1 > 2)',
        'exit 1',
        exit_detail(code, err),
        title=f'{INVALID_IPC} produce no_such_topic',
        value='exit 1',
    )

    print_test_section("The subject's example")
    consumer, process = session.subscribe(
        ipc, 'user_events', 'client0', '--prefix', 'user.create'
    )
    first = consumed(process, 0)[:1]
    if not check(
        consumer is not None and first == ['subscribed to user_events'],
        'subscribe confirms on stdout',
        'subscribed to user_events',
        f'{first or "nothing"}'
        f' ({exit_detail(process.proc.poll(), process.stderr())})',
        title='subscribe user_events client0 --prefix user.create',
        value='subscribed to user_events',
    ):
        return
    code, out, err = session.client(ipc, 'produce', 'user_events',
                                    stdin=b'\n'.join(EXAMPLE) + b'\n')
    check(code == 0, 'produce reads key:body lines from stdin', 'exit 0',
          exit_detail(code, err), title='produce user_events', value='exit 0')
    wanted = [EXAMPLE[0].decode(), EXAMPLE[3].decode()]
    consumer.wait_output(lambda _: len(consumed(consumer)) >= 2)
    time.sleep(0.5)
    got = consumed(consumer)
    check(
        got == wanted,
        'the consumer receives the user.create messages, in order',
        ' | '.join(wanted),
        received_lines(got),
        title='client0 output',
        value='2 messages',
    )
    info = wait_info(session, ipc, 'client0', lambda i: i.get('offset') == 4)
    expected = {'client': 'client0', 'topic': 'user_events', 'offset': 4,
                'prefix': 'user.create'}
    check(
        isinstance(info, dict)
        and all(info.get(k) == v for k, v in expected.items())
        and isinstance(info.get('ipc'), str)
        and info.get('ipc') != '',
        'info reports the committed offset (next offset to consume)',
        json.dumps({**expected, 'ipc': '<consumer channel>'}),
        show_bytes(info if isinstance(info, str) else json.dumps(info)),
        title='info client0',
        value='offset 4',
    )

    print_test_section('Errors and exit codes')
    for argv, expected_code, description in (
        (
            ('produce', 'no_such_topic'),
            2,
            'producing to a missing topic is a topic error',
        ),
        (
            ('subscribe', 'no_such_topic', 'lost'),
            2,
            'subscribing to a missing topic is a topic error',
        ),
        (('info', 'nobody'), 2, 'info on an unknown client is a client error'),
        (
            ('subscribe', 'user_events', 'bad/name'),
            1,
            'a client name outside ^[a-zA-Z0-9_.-]{1,32}$ is rejected',
        ),
        (
            ('subscribe', 'user_events', 'client0'),
            2,
            'a second active subscriber with the same name is rejected',
        ),
    ):
        code, out, err = session.client(ipc, *argv)
        check(
            code == expected_code,
            description,
            f'exit {expected_code}',
            exit_detail(code, err),
            title=' '.join(argv),
            value=f'exit {expected_code}',
        )

    print_test_section('Offsets')
    consumer.signal(signal.SIGINT)
    code = consumer.wait(SHUTDOWN + SHUTDOWN_GRACE)
    check(
        code == 0,
        'a consumer stops cleanly on SIGINT',
        'exit 0',
        exit_detail(code),
        title='SIGINT client0',
        value='exit 0',
    )
    session.client(
        ipc,
        'produce',
        'user_events',
        stdin=(
            b'user.create:{"user":"marvin"}\nuser.update:{"user":"marvin"}\n'
        ),
    )
    back, process = session.subscribe(
        ipc, 'user_events', 'client0', '--prefix', 'user.create'
    )
    if back is not None:
        back.wait_output(lambda _: len(consumed(back)) >= 1)
        time.sleep(0.7)
    got = consumed(process)
    check(back is not None and got == ['user.create:{"user":"marvin"}'],
          'a returning consumer resumes from its committed offset',
          'only user.create:{"user":"marvin"} (offset 4)', received_lines(got),
          title='subscribe client0 again', value='1 new message')
    replay, process = session.subscribe(
        ipc, 'user_events', 'replay', '--offset', '1'
    )
    every = [line.decode() for line in EXAMPLE[1:]] + [
        'user.create:{"user":"marvin"}',
        'user.update:{"user":"marvin"}',
    ]
    if replay is not None:
        replay.wait_output(lambda _: len(consumed(replay)) >= len(every))
        time.sleep(0.5)
    got = consumed(process)
    check(
        got == every,
        '--offset replays from that offset; no prefix matches every key',
        f'the {len(every)} messages from offset 1, in order',
        received_lines(got),
        title='subscribe user_events replay --offset 1',
        value=f'{len(every)} messages',
    )
    for process in (back, replay):
        if process is not None:
            process.signal(signal.SIGINT)
            process.wait(SHUTDOWN + SHUTDOWN_GRACE)

    print_test_section('Raw mode')
    session.client(ipc, 'create', 'raw_events')
    records = [(b'sensor.temp', b'21.5'), (b'sensor.bin', b'a\x00b\nc:d')]
    code, out, err = session.client(ipc, 'produce', 'raw_events', '--raw',
                                    stdin=raw_input(records))
    check(
        code == 0,
        'produce --raw reads [keysize][key][valuesize][value] records',
        'exit 0',
        exit_detail(code, err),
        title='produce raw_events --raw',
        value='exit 0',
    )
    reader, process = session.subscribe(
        ipc, 'raw_events', 'raw_reader', '--raw'
    )
    wanted_records = [(0, *records[0]), (1, *records[1])]
    if reader is not None:
        reader.wait_output(
            lambda out: (raw_records(out) or []) == wanted_records
            or len(raw_records(out) or []) >= 2
        )
        time.sleep(0.5)
    got = raw_records(process.stdout())
    check(
        got == wanted_records,
        'subscribe --raw writes [offset][keysize][key][valuesize][value]',
        'offsets 0 and 1, keys and values byte for byte, little-endian sizes',
        (
            'malformed output'
            if got is None
            else f'{len(got)} record(s): {repr(got)[:120]}'
        ),
        title='subscribe raw_events raw_reader --raw',
        value='2 records',
    )
    if reader is not None:
        reader.signal(signal.SIGINT)
        reader.wait(SHUTDOWN + SHUTDOWN_GRACE)
    code, out, err = session.client(ipc, 'produce', 'raw_events', '--raw',
                                    stdin=raw_input(records)[:-3])
    check(
        code == 1,
        'a partial record at the end of the input is a producer error',
        'exit 1',
        exit_detail(code, err),
        title='produce --raw (truncated)',
        value='exit 1',
    )

    print_test_section('Ordering and concurrency')
    _ordering_cases(session, ipc, check)

    print_test_section('Shutdown')
    _shutdown_cases(session, ipc, check)
    server.signal(signal.SIGTERM)
    server.wait(SHUTDOWN + SHUTDOWN_GRACE)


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


def _ordering_cases(
    session: Session, ipc: str, check: Callable[..., bool]
) -> None:
    """Check that a subscriber receives messages in the order they were
    sent.
    """
    session.client(ipc, 'create', 'ordered')
    reader, process = session.subscribe(ipc, 'ordered', 'ordered_reader')
    lines = [f'k{i:03}:message {i}' for i in range(100)]
    code, out, err = session.client(ipc, 'produce', 'ordered',
                                    stdin=('\n'.join(lines) + '\n').encode())
    if reader is not None:
        reader.wait_output(lambda _: len(consumed(reader)) >= 100, WAIT * 2)
    got = consumed(process)
    check(
        code == 0 and got == lines,
        'one producer: 100 messages arrive in offset order',
        'k000 ... k099, in order',
        f'{exit_detail(code, err)}, {len(got)} received'
        + (
            f', first difference at {_first_difference(got, lines)}'
            if got
            else ''
        ),
        title='produce 100 messages',
        value='100 in order',
    )

    session.client(ipc, 'create', 'shared')
    first, one = session.subscribe(ipc, 'shared', 'left', '--prefix', 'a.')
    second, two = session.subscribe(ipc, 'shared', 'right', '--prefix', 'a.')
    producers = [
        session.spawn(
            [session.bindir / 'client', ipc, 'produce', 'shared'],
            stdin=(
                '\n'.join(f'{tag}.{i:02}:{tag}' for i in range(50)) + '\n'
            ).encode(),
        )
        for tag in ('a', 'b')
    ]
    codes = [p.wait(WAIT * 2) for p in producers]
    for consumer in (first, second):
        if consumer is not None:
            consumer.wait_output(
                lambda _, c=consumer: len(consumed(c)) >= 50, WAIT * 2
            )
    time.sleep(0.5)
    wanted = [f'a.{i:02}:a' for i in range(50)]
    got = [consumed(one), consumed(two)]
    check(
        codes == [0, 0] and got == [wanted, wanted],
        'two producers at once; two consumers share a prefix',
        'each consumer gets a.00 ... a.49 in order, none of b.*',
        f'producers: {", ".join(exit_detail(c) for c in codes)}; received '
        f'{len(got[0])} and {len(got[1])}',
        title='concurrent producers, shared prefix',
        value='50 and 50',
    )
    for process in (reader, first, second):
        if process is not None:
            process.signal(signal.SIGINT)
            process.wait(SHUTDOWN + SHUTDOWN_GRACE)


def _first_difference(got: Sequence[Any], wanted: Sequence[Any]) -> Any:
    """Describe the first position where got and wanted differ."""
    for index, (a, b) in enumerate(zip(got, wanted)):
        if a != b:
            return f'#{index}: {a!r} instead of {b!r}'
    return f'#{min(len(got), len(wanted))}'


def _shutdown_cases(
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
