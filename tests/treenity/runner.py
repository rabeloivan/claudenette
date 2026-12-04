"""The treenity entries: git workflow, Makefile, the protocol and the fish scenario.

The programs are built in scratch copies and driven from outside, through the exact
command lines, stdout and exit codes of the subject's Commands Specification. What an
IPC identifier looks like (a path, a number) is the student's choice: it is only
passed back to the client.
"""
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import time

from tests.call_me_maybe.runner import _check_factory
from utils.reporting import function_report
from utils.runner import TestInconclusive, TestUnavailable
from utils.ui import (CasePresentation, print_command_execution, print_exercise_result,
                      print_test_section, print_test_unknown)

from . import build, data, gitflow
from .harness import (SHUTDOWN, SHUTDOWN_GRACE, WAIT, Session, consumed, ipc_snapshot,
                      raw_input, raw_records)

EXAMPLE = [b'user.create:{"user":"reach","age":25}', b'user.update:{"user":"norminet","age":42}',
           b'user.delete:{"user":"froz","age":24}', b'user.create:{"user":"moulinette","age":1337}']
INVALID_IPC = 'claudenette-no-such-ipc-identifier'


class Cases:
    """Numbered cases of one entry; an undecidable case is shown with '?' and noted."""

    def __init__(self):
        self.counter = [0, 0]
        self.check = _check_factory(self.counter)
        self.notes = []

    def verdict(self, result, description, expected, title):
        ok, detail = result
        if ok is None:
            self.counter[1] += 1
            print_test_unknown(self.counter[1], description, presentation=CasePresentation(
                title, expected=expected, actual=detail))
            self.notes.append(f'{title}: {detail}.')
            return None
        return self.check(ok, description, expected, detail, title=title,
                          value=detail if ok else '')


def _report(name, body):
    root = Path.cwd()
    with function_report(name) as group:
        cases = body(root)
        passed, total = cases.counter
        decided = total - len(cases.notes)
        print_exercise_result(name, passed, decided)
        success = decided > 0 and passed == decided
        if group is not None:
            group.success = success
        if success and cases.notes:
            raise TestInconclusive(' '.join(cases.notes))
        return success


def _show(data_bytes, limit=120):
    text = data_bytes.decode('utf-8', 'replace') if isinstance(data_bytes, bytes) else data_bytes
    text = text.strip().replace('\n', ' | ')
    return text if len(text) <= limit else text[:limit] + '...'


def _received(lines, limit=160):
    """Received lines for a detail: the count, and the start of the list."""
    if not lines:
        return 'nothing'
    text = ' | '.join(lines)
    shown = text if len(text) <= limit else text[:limit] + '...'
    return f'{len(lines)} line(s): {shown}'


def _exit(code, stderr=''):
    if code is None:
        return 'still running (timed out)'
    shown = f'exit {code}' if code >= 0 else f'killed by signal {-code}'
    return shown + (f', stderr: {_show(stderr, 80)}' if stderr.strip() else '')


# ---------------------------------------------------------------- git workflow

def _git(root):
    cases = Cases()
    print_command_execution('git log main, git for-each-ref refs/heads (the rules of the '
                            "subject's gitinette)")
    if not gitflow.is_repository(root):
        raise TestUnavailable('this directory is not a git repository, so the Git Workflow '
                              'Guidelines cannot be checked. Run Claudenette in your clone.')
    if not gitflow.has_main(root):
        cases.check(False, 'the history is integrated on a main branch', 'a local main '
                    'branch with commits', 'no local main branch', title='main branch')
        return cases
    history = gitflow.commits(root)
    cases.check(bool(history), 'the history is integrated on a main branch',
                'a local main branch with commits', 'main has no commits', title='main branch',
                value=f'{len(history)} commit(s) on main')
    bad = gitflow.bad_messages(history)
    shown = '; '.join(f'{c["hash"][:8]} "{c["subject"]}"' for c in bad[:4])
    cases.check(not bad, 'every commit message follows Conventional Commits',
                'type(scope): summary, type among ' + ', '.join(gitflow.COMMIT_TYPES),
                f'{len(bad)} commit(s): {shown}', title='Commit messages',
                value=f'{len(history) - sum(len(c["parents"]) > 1 for c in history)} commits')
    names = gitflow.branches(root)
    wrong = gitflow.bad_branches(names)
    cases.check(not wrong, 'every branch is named <type>/<name>', 'e.g. feat/producer-client',
                ', '.join(wrong[:6]), title='Branch names', value=f'{len(names)} branch(es)')
    return cases


# ---------------------------------------------------------------- Makefile

def _makefile(root):
    cases = Cases()
    lang = build.language(root)
    if lang is None:
        cases.check(False, 'the project is written in C++ or Go', 'C++ sources or a go.mod',
                    'neither found', title='Language')
        return cases
    print_command_execution(f'make, make test, make re and make clean in a scratch copy '
                            f'({lang})')
    build.require_toolchain(lang)
    directory = build.scratch_copy(root)
    pristine = build.files_of(directory)

    code, output = build.make(directory)
    built = build.executables(directory)
    if not (code == 0 and len(built) == 2):
        reason = build.foreign_failure(output)
        if reason:
            raise TestUnavailable(reason)
    cases.check(code == 0 and len(built) == 2, 'make builds ./server and ./client',
                'exit 0 and two executables at the root', f'{_exit(code)}, built: '
                f'{", ".join(built) or "nothing"}; {build.tail(output)}', title='all',
                value='server and client')
    if code != 0:
        return cases

    if lang == 'c++':
        standards = build.cxx_standards(directory)
        if standards is None:
            result = (None, 'make -n -B printed no C++ compile command')
        else:
            missing = sum(1 for found in standards if not found)
            old = sorted({s for found in standards for s in found if s in build.OLD_STANDARDS})
            used = sorted({s for found in standards for s in found})
            result = (not missing and not old,
                      f'-std=c++{"/".join(used)}' if not missing and not old else
                      f'{missing} compile command(s) without -std' if missing else
                      f'-std=c++{"/".join(old)}')
        cases.verdict(result, 'CXXFLAGS select C++17 or later', '-std=c++17 (or later) on '
                      'every compile command', 'C++ standard')

    code, output = build.make(directory, 'test')
    framework = build.missing_test_framework(lang, output)
    if code != 0 and framework:
        cases.verdict((None, framework), 'make test builds and runs the unit tests',
                      'exit 0', 'test')
    else:
        cases.check(code == 0, 'make test builds and runs the unit tests', 'exit 0',
                    f'{_exit(code)}; {build.tail(output)}', title='test', value='exit 0')
    ok, description, expected, detail, count = _test_suite(directory, lang)
    cases.check(ok, description, expected, detail, title='Unit tests',
                value=f'{count} file(s) about prefixes')

    before = {name: (directory / name).stat().st_mtime_ns for name in build.EXECUTABLES
              if (directory / name).exists()}
    time.sleep(1.1)
    code, output = build.make(directory, 're')
    rebuilt = [name for name in build.executables(directory)
               if (directory / name).stat().st_mtime_ns != before.get(name)]
    cases.check(code == 0 and len(rebuilt) == 2, 'make re rebuilds both executables',
                'exit 0, server and client built again', f'{_exit(code)}, rebuilt: '
                f'{", ".join(rebuilt) or "nothing"}', title='re', value='both rebuilt')

    code, output = build.make(directory, 'clean')
    left = sorted(build.files_of(directory) - pristine)
    cases.check(code == 0 and not left, 'make clean removes every generated file',
                'only the files of the repository remain', f'{_exit(code)}; left: '
                f'{", ".join(left[:6])}{" ..." if len(left) > 6 else ""}', title='clean',
                value='clean tree')
    return cases


def _test_suite(directory, lang):
    """(ok, description, expected, detail, count): the framework and the prefix tests."""
    if lang == 'go':
        tests = [p for p in Path(directory).rglob('*_test.go')
                 if 'testing' in p.read_text(errors='replace')]
        framework = 'go test (*_test.go importing testing)'
    else:
        tests = [p for p in Path(directory).rglob('*')
                 if p.suffix in ('.cpp', '.cc', '.cxx') and 'third_party' not in p.parts
                 and 'gtest/gtest.h' in p.read_text(errors='replace')]
        framework = 'Google Test (#include <gtest/gtest.h>)'
    prefix = [p for p in tests if 'prefix' in p.read_text(errors='replace').lower()]
    detail = ('no test file' if not tests else
              f'{len(tests)} test file(s), none about prefixes')
    return (bool(prefix), 'unit tests for prefix matching use the required framework',
            f'{framework}, testing prefix matching', detail, len(prefix))


# ---------------------------------------------------------------- protocol

def _protocol(root):
    cases = Cases()
    print_command_execution('./server, then ./client commands against it (built with make '
                            'in a scratch copy)')
    directory, reason = build.shared_build(root)
    if directory is None:
        cases.check(False, 'the programs build', './server and ./client', reason,
                    title='Build')
        return cases
    session = Session(directory)
    try:
        _protocol_cases(session, cases)
    finally:
        session.close()
    return cases


def _protocol_cases(session, cases):
    check = cases.check
    print_test_section('Server')
    server, ipc = session.server()
    if not check(ipc is not None, 'the server prints its IPC identifier on stdout',
                 'a first line such as /tmp/operator.server.1337',
                 f'nothing within {WAIT}s ({_exit(server.proc.poll(), server.stderr())})',
                 title='./server', value=ipc or ''):
        return

    print_test_section('Topics')
    code, out, err = session.client(ipc, 'create', 'user_events')
    check(code == 0 and out.strip() == b'topic created', 'create prints the confirmation',
          'topic created, exit 0', f'{_show(out)!r}, {_exit(code, err)}',
          title='create user_events', value='topic created')
    session.client(ipc, 'create', 'orders')
    code, out, err = session.client(ipc, 'create', 'user_events')
    check(code == 2, 'creating an existing topic is a topic error', 'exit 2',
          _exit(code, err), title='create user_events (again)', value='exit 2')
    code, out, err = session.client(ipc, 'list')
    listed = out.decode('utf-8', 'replace').strip().split(',')
    check(code == 0 and sorted(listed) == ['orders', 'user_events'],
          'list prints the topics, comma-separated', 'user_events,orders (any order), exit 0',
          f'{_show(out)!r}, {_exit(code, err)}', title='list', value=_show(out))
    code, out, err = session.client(ipc, 'create', 'bad name!')
    check(code == 1, 'a topic name outside ^[a-zA-Z0-9_.-]{1,32}$ is rejected',
          'exit 1', _exit(code, err), title='create "bad name!"', value='exit 1')
    code, out, err = session.client(INVALID_IPC, 'list')
    check(code == 1, 'an invalid IPC identifier is a general error', 'exit 1',
          _exit(code, err), title=f'{INVALID_IPC} list', value='exit 1')
    code, out, err = session.client(INVALID_IPC, 'produce', 'no_such_topic')
    check(code == 1, 'an invalid IPC identifier comes before a missing topic (1 > 2)',
          'exit 1', _exit(code, err), title=f'{INVALID_IPC} produce no_such_topic',
          value='exit 1')

    print_test_section("The subject's example")
    consumer, process = session.subscribe(ipc, 'user_events', 'client0', '--prefix',
                                          'user.create')
    first = consumed(process, 0)[:1]
    if not check(consumer is not None and first == ['subscribed to user_events'],
                 'subscribe confirms on stdout', 'subscribed to user_events',
                 f'{first or "nothing"} ({_exit(process.proc.poll(), process.stderr())})',
                 title='subscribe user_events client0 --prefix user.create',
                 value='subscribed to user_events'):
        return
    code, out, err = session.client(ipc, 'produce', 'user_events',
                                    stdin=b'\n'.join(EXAMPLE) + b'\n')
    check(code == 0, 'produce reads key:body lines from stdin', 'exit 0',
          _exit(code, err), title='produce user_events', value='exit 0')
    wanted = [EXAMPLE[0].decode(), EXAMPLE[3].decode()]
    consumer.wait_output(lambda _: len(consumed(consumer)) >= 2)
    time.sleep(0.5)
    got = consumed(consumer)
    check(got == wanted, 'the consumer receives the user.create messages, in order',
          ' | '.join(wanted), _received(got), title='client0 output',
          value='2 messages')
    info = _wait_info(session, ipc, 'client0', lambda i: i.get('offset') == 4)
    expected = {'client': 'client0', 'topic': 'user_events', 'offset': 4,
                'prefix': 'user.create'}
    check(isinstance(info, dict) and all(info.get(k) == v for k, v in expected.items())
          and isinstance(info.get('ipc'), str) and info.get('ipc') != '',
          'info reports the committed offset (next offset to consume)',
          json.dumps({**expected, 'ipc': '<consumer channel>'}),
          _show(info if isinstance(info, str) else json.dumps(info)), title='info client0',
          value='offset 4')

    print_test_section('Errors and exit codes')
    for argv, expected_code, description in (
            (('produce', 'no_such_topic'), 2, 'producing to a missing topic is a topic error'),
            (('subscribe', 'no_such_topic', 'lost'), 2,
             'subscribing to a missing topic is a topic error'),
            (('info', 'nobody'), 2, 'info on an unknown client is a client error'),
            (('subscribe', 'user_events', 'bad/name'), 1,
             'a client name outside ^[a-zA-Z0-9_.-]{1,32}$ is rejected'),
            (('subscribe', 'user_events', 'client0'), 2,
             'a second active subscriber with the same name is rejected')):
        code, out, err = session.client(ipc, *argv)
        check(code == expected_code, description, f'exit {expected_code}', _exit(code, err),
              title=' '.join(argv), value=f'exit {expected_code}')

    print_test_section('Offsets')
    consumer.signal(signal.SIGINT)
    code = consumer.wait(SHUTDOWN + SHUTDOWN_GRACE)
    check(code == 0, 'a consumer stops cleanly on SIGINT', 'exit 0', _exit(code),
          title='SIGINT client0', value='exit 0')
    session.client(ipc, 'produce', 'user_events',
                   stdin=b'user.create:{"user":"marvin"}\nuser.update:{"user":"marvin"}\n')
    back, process = session.subscribe(ipc, 'user_events', 'client0', '--prefix', 'user.create')
    if back is not None:
        back.wait_output(lambda _: len(consumed(back)) >= 1)
        time.sleep(0.7)
    got = consumed(process)
    check(back is not None and got == ['user.create:{"user":"marvin"}'],
          'a returning consumer resumes from its committed offset',
          'only user.create:{"user":"marvin"} (offset 4)', _received(got),
          title='subscribe client0 again', value='1 new message')
    replay, process = session.subscribe(ipc, 'user_events', 'replay', '--offset', '1')
    every = [line.decode() for line in EXAMPLE[1:]] + ['user.create:{"user":"marvin"}',
                                                        'user.update:{"user":"marvin"}']
    if replay is not None:
        replay.wait_output(lambda _: len(consumed(replay)) >= len(every))
        time.sleep(0.5)
    got = consumed(process)
    check(got == every, '--offset replays from that offset; no prefix matches every key',
          f'the {len(every)} messages from offset 1, in order', _received(got),
          title='subscribe user_events replay --offset 1', value=f'{len(every)} messages')
    for process in (back, replay):
        if process is not None:
            process.signal(signal.SIGINT)
            process.wait(SHUTDOWN + SHUTDOWN_GRACE)

    print_test_section('Raw mode')
    session.client(ipc, 'create', 'raw_events')
    records = [(b'sensor.temp', b'21.5'), (b'sensor.bin', b'a\x00b\nc:d')]
    code, out, err = session.client(ipc, 'produce', 'raw_events', '--raw',
                                    stdin=raw_input(records))
    check(code == 0, 'produce --raw reads [keysize][key][valuesize][value] records',
          'exit 0', _exit(code, err), title='produce raw_events --raw', value='exit 0')
    reader, process = session.subscribe(ipc, 'raw_events', 'raw_reader', '--raw')
    wanted = [(0, *records[0]), (1, *records[1])]
    if reader is not None:
        reader.wait_output(lambda out: (raw_records(out) or []) == wanted
                           or len(raw_records(out) or []) >= 2)
        time.sleep(0.5)
    got = raw_records(process.stdout())
    check(got == wanted, 'subscribe --raw writes [offset][keysize][key][valuesize][value]',
          'offsets 0 and 1, keys and values byte for byte, little-endian sizes',
          'malformed output' if got is None else f'{len(got)} record(s): {repr(got)[:120]}',
          title='subscribe raw_events raw_reader --raw', value='2 records')
    if reader is not None:
        reader.signal(signal.SIGINT)
        reader.wait(SHUTDOWN + SHUTDOWN_GRACE)
    code, out, err = session.client(ipc, 'produce', 'raw_events', '--raw',
                                    stdin=raw_input(records)[:-3])
    check(code == 1, 'a partial record at the end of the input is a producer error',
          'exit 1', _exit(code, err), title='produce --raw (truncated)', value='exit 1')

    print_test_section('Ordering and concurrency')
    _ordering_cases(session, ipc, check)

    print_test_section('Shutdown')
    _shutdown_cases(session, ipc, check)
    server.signal(signal.SIGTERM)
    server.wait(SHUTDOWN + SHUTDOWN_GRACE)


def _wait_info(session, ipc, name, ready, timeout=WAIT):
    """The parsed info JSON once ready(info) holds, the last answer otherwise."""
    deadline = time.monotonic() + timeout
    last = ''
    while True:
        code, out, err = session.client(ipc, 'info', name)
        text = out.decode('utf-8', 'replace').strip()
        try:
            info = json.loads(text) if code == 0 else None
        except ValueError:
            info = None
        last = info if isinstance(info, dict) else (text or _exit(code, err))
        if isinstance(info, dict) and ready(info) or time.monotonic() > deadline:
            return last
        time.sleep(0.3)


def _ordering_cases(session, ipc, check):
    session.client(ipc, 'create', 'ordered')
    reader, process = session.subscribe(ipc, 'ordered', 'ordered_reader')
    lines = [f'k{i:03}:message {i}' for i in range(100)]
    code, out, err = session.client(ipc, 'produce', 'ordered',
                                    stdin=('\n'.join(lines) + '\n').encode())
    if reader is not None:
        reader.wait_output(lambda _: len(consumed(reader)) >= 100, WAIT * 2)
    got = consumed(process)
    check(code == 0 and got == lines, 'one producer: 100 messages arrive in offset order',
          'k000 ... k099, in order', f'{_exit(code, err)}, {len(got)} received'
          + (f', first difference at {_first_difference(got, lines)}' if got else ''),
          title='produce 100 messages', value='100 in order')

    session.client(ipc, 'create', 'shared')
    first, one = session.subscribe(ipc, 'shared', 'left', '--prefix', 'a.')
    second, two = session.subscribe(ipc, 'shared', 'right', '--prefix', 'a.')
    producers = [session.spawn([session.bindir / 'client', ipc, 'produce', 'shared'],
                               stdin=('\n'.join(f'{tag}.{i:02}:{tag}' for i in range(50))
                                      + '\n').encode())
                 for tag in ('a', 'b')]
    codes = [p.wait(WAIT * 2) for p in producers]
    for consumer in (first, second):
        if consumer is not None:
            consumer.wait_output(lambda _, c=consumer: len(consumed(c)) >= 50, WAIT * 2)
    time.sleep(0.5)
    wanted = [f'a.{i:02}:a' for i in range(50)]
    got = [consumed(one), consumed(two)]
    check(codes == [0, 0] and got == [wanted, wanted],
          'two producers at once; two consumers share a prefix',
          'each consumer gets a.00 ... a.49 in order, none of b.*',
          f'producers: {", ".join(_exit(c) for c in codes)}; received '
          f'{len(got[0])} and {len(got[1])}', title='concurrent producers, shared prefix',
          value='50 and 50')
    for process in (reader, first, second):
        if process is not None:
            process.signal(signal.SIGINT)
            process.wait(SHUTDOWN + SHUTDOWN_GRACE)


def _first_difference(got, wanted):
    for index, (a, b) in enumerate(zip(got, wanted)):
        if a != b:
            return f'#{index}: {a!r} instead of {b!r}'
    return f'#{min(len(got), len(wanted))}'


def _shutdown_cases(session, ipc, check):
    before = ipc_snapshot()
    other, other_ipc = session.server()
    if not check(other_ipc is not None and other_ipc != ipc,
                 'a second server runs separately, with its own identifier',
                 'a different IPC identifier', f'{other_ipc!r}', title='second ./server',
                 value=other_ipc or ''):
        return
    session.client(other_ipc, 'create', 'second_only')
    code, out, err = session.client(ipc, 'list')
    check(b'second_only' not in out and code == 0, 'servers do not interfere',
          'the first server does not list second_only', _show(out),
          title='list on the first server', value='independent')
    subscribers = []
    for name in ('watcher_a', 'watcher_b'):
        consumer, process = session.subscribe(other_ipc, 'second_only', name)
        subscribers.append(process)
    session.client(other_ipc, 'produce', 'second_only', stdin=b'late:message\n')
    time.sleep(0.5)
    other.signal(signal.SIGTERM)
    started = time.monotonic()
    codes = [p.wait(SHUTDOWN + SHUTDOWN_GRACE) for p in subscribers]
    check(codes == [0, 0], 'on SIGTERM the server gets every subscribed consumer to exit 0',
          f'both consumers exit 0 within {SHUTDOWN}s (+{SHUTDOWN_GRACE}s margin)',
          ', '.join(_exit(c) for c in codes), title='SIGTERM ./server (consumers)',
          value='exit 0, exit 0')
    left = max(0.1, SHUTDOWN + SHUTDOWN_GRACE - (time.monotonic() - started))
    code = other.wait(left)
    check(code is not None and code >= 0, 'the server handles SIGTERM and exits',
          f'exits by itself within {SHUTDOWN}s (+{SHUTDOWN_GRACE}s margin)', _exit(code),
          title='SIGTERM ./server', value=_exit(code))
    time.sleep(0.5)
    leaked = sorted(name for name in ipc_snapshot() - before
                    if not os.path.isdir(name.split(' ')[0]) or name.startswith('System'))
    check(code is not None and not leaked, 'the server removes its IPC resources on stop',
          'nothing new in /tmp, /dev/shm, /dev/mqueue or ipcs -q',
          ', '.join(leaked[:5]) or 'the server did not stop', title='IPC cleanup',
          value='nothing left')
    code, out, err = session.client(other_ipc, 'list')
    check(code in (1, 3), 'a client of a stopped server fails instead of hanging',
          'exit 1 (identifier gone) or 3 (communication)', _exit(code, err),
          title='list on the stopped server', value=_exit(code))
    # The other two precedence pairs ("1 > 3 > 2"): an argument error beats the lost
    # server, and the lost server beats the topic it cannot ask about.
    code, out, err = session.client(other_ipc, 'subscribe', 'second_only', 'bad/name')
    check(code == 1, 'an invalid client name comes before the lost server (1 > 3)',
          'exit 1', _exit(code, err), title='subscribe bad/name on the stopped server',
          value='exit 1')
    code, out, err = session.client(other_ipc, 'produce', 'no_such_topic')
    check(code in (1, 3), 'the lost server comes before a missing topic (3 > 2)',
          'exit 3 (or 1: identifier gone), never 2', _exit(code, err),
          title='produce no_such_topic on the stopped server', value=_exit(code))


# ---------------------------------------------------------------- fish and aquarium

def _display():
    """(wrapper argv prefix, None) to run an X client, or (None, reason)."""
    if os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'):
        return [], None
    if shutil.which('xvfb-run'):
        return ['xvfb-run', '-a'], None
    return None, ('aquarium opens a window and there is no display here (no DISPLAY and '
                  'no xvfb-run)')


def _aquarium(root):
    cases = Cases()
    print_command_execution('./server, then the subject\'s aquarium (consumer) and fish '
                            '(producer) on one topic')
    if platform.system() != 'Linux':
        raise TestUnavailable("fish and aquarium are Linux programs; run Claudenette on "
                              'Linux for this scenario.')
    binaries = data.find(root)
    if binaries is None:
        raise TestUnavailable(data.missing_message())
    wrapper, reason = _display()
    if wrapper is None:
        raise TestUnavailable(reason)
    directory, reason = build.shared_build(root)
    if directory is None:
        cases.check(False, 'the programs build', './server and ./client', reason,
                    title='Build')
        return cases
    fish, aquarium = binaries
    session = Session(directory)
    try:
        server, ipc = session.server()
        if not cases.check(ipc is not None, 'the server starts', 'an IPC identifier',
                           'nothing on stdout', title='./server', value=ipc or ''):
            return cases
        session.client(ipc, 'create', 'aquarium')
        client = str(Path(directory) / 'client')
        tank = session.spawn([*wrapper, aquarium, client, ipc, 'aquarium', 'tank'])
        time.sleep(2)
        producer = session.spawn([*wrapper, fish, client, ipc, 'aquarium', '--seed', '42',
                                  '--min-delay', '50', '--max-delay', '150'])
        info = _wait_info(session, ipc, 'tank', lambda i: (i.get('offset') or 0) >= 10,
                          WAIT * 2)
        offset = info.get('offset') if isinstance(info, dict) else None
        cases.check(isinstance(offset, int) and offset >= 10,
                    'aquarium consumes what fish produces, committing as it goes',
                    'info tank: offset 10 or more', _show(json.dumps(info) if
                                                          isinstance(info, dict) else info),
                    title='fish -> aquarium', value=f'offset {offset}')
        received = [int(part.split('=', 1)[1]) for line in tank.stderr().splitlines()
                    + tank.stdout().decode('utf-8', 'replace').splitlines()
                    for part in line.split() if part.startswith('offset=')
                    and part.split('=', 1)[1].isdigit()]
        cases.check(len(received) >= 10 and received == sorted(set(received)),
                    'aquarium receives the events in offset order, once each',
                    'increasing offsets in its log', f'{len(received)} event(s): '
                    f'{received[:12]}', title='aquarium log', value=f'{len(received)} events')
        producer.signal(signal.SIGINT)
        producer.wait(SHUTDOWN + SHUTDOWN_GRACE)
    finally:
        session.close()
    return cases


def run_git(path):
    return _report('git workflow', _git)


def run_makefile(path):
    return _report('Makefile', _makefile)


def run_protocol(path):
    return _report('server and client', _protocol)


def run_aquarium(path):
    return _report('fish and aquarium', _aquarium)
