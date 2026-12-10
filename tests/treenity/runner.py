"""The treenity entries: git workflow, Makefile, the protocol and the fish
scenario.

The programs are built in scratch copies and driven from outside, through the
exact command lines, stdout and exit codes of the subject's Commands
Specification. What an IPC identifier looks like (a path, a number) is the
student's choice: it is only passed back to the client.
"""
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import time
from typing import Any, Optional

from tests.case_kit import Cases, report_entry
from utils.runner import TestUnavailable
from utils.ui import print_command_execution

from . import build, data, gitflow
from .details import exit_detail, show_bytes
from .harness import SHUTDOWN, SHUTDOWN_GRACE, WAIT, Session
from .protocol_cases import grade_protocol
from .shutdown_cases import wait_info


# ---------------------------------------------------------------- git workflow

def _git(root: Path) -> Any:
    """Grade the git workflow: main, branch names and commit messages."""
    cases = Cases()
    print_command_execution(
        'git log main, git for-each-ref refs/heads (the rules of the '
        "subject's gitinette)"
    )
    if not gitflow.is_repository(root):
        raise TestUnavailable(
            'this directory is not a git repository, so the Git Workflow '
            'Guidelines cannot be checked. Run Claudenette in your clone.'
        )
    if not gitflow.has_main(root):
        cases.check(
            False,
            'the history is integrated on a main branch',
            'a local main ' 'branch with commits',
            'no local main branch',
            title='main branch',
        )
        return cases
    history = gitflow.commits(root)
    cases.check(
        bool(history),
        'the history is integrated on a main branch',
        'a local main branch with commits',
        'main has no commits',
        title='main branch',
        value=f'{len(history)} commit(s) on main',
    )
    bad = gitflow.bad_messages(history)
    shown = '; '.join(f'{c["hash"][:8]} "{c["subject"]}"' for c in bad[:4])
    cases.check(
        not bad,
        'every commit message follows Conventional Commits',
        'type(scope): summary, type among ' + ', '.join(gitflow.COMMIT_TYPES),
        f'{len(bad)} commit(s): {shown}',
        title='Commit messages',
        value=(
            f'{len(history) - sum(len(c["parents"]) > 1 for c in history)}'
            ' commits'
        ),
    )
    names = gitflow.branches(root)
    wrong = gitflow.bad_branches(names)
    cases.check(
        not wrong,
        'every branch is named <type>/<name>',
        'e.g. feat/producer-client',
        ', '.join(wrong[:6]),
        title='Branch names',
        value=f'{len(names)} branch(es)',
    )
    return cases


# ---------------------------------------------------------------- Makefile

def _makefile(root: Path) -> Any:
    """Grade the Makefile: language, rules, flags and the binaries it
    builds.
    """
    cases = Cases()
    lang = build.language(root)
    if lang is None:
        cases.check(
            False,
            'the project is written in C++ or Go',
            'C++ sources or a go.mod',
            'neither found',
            title='Language',
        )
        return cases
    print_command_execution(
        f'make, make test, make re and make clean in a scratch copy '
        f'({lang})'
    )
    build.require_toolchain(lang)
    directory = build.scratch_copy(root)
    pristine = build.files_of(directory)

    code, output = build.make(directory)
    built = build.executables(directory)
    if not (code == 0 and len(built) == 2):
        reason = build.foreign_failure(output)
        if reason:
            raise TestUnavailable(reason)
    cases.check(
        code == 0 and len(built) == 2,
        'make builds ./server and ./client',
        'exit 0 and two executables at the root',
        f'{exit_detail(code)}, built: '
        f'{", ".join(built) or "nothing"}; {build.tail(output)}',
        title='all',
        value='server and client',
    )
    if code != 0:
        return cases

    if lang == 'c++':
        standards = build.cxx_standards(directory)
        if standards is None:
            result: tuple[Optional[bool], str] = (
                None, 'make -n -B printed no C++ compile command')
        else:
            missing = sum(1 for found in standards if not found)
            old = sorted(
                {
                    s
                    for found in standards
                    for s in found
                    if s in build.OLD_STANDARDS
                }
            )
            used = sorted({s for found in standards for s in found})
            result = (
                not missing and not old,
                (
                    f'-std=c++{"/".join(used)}'
                    if not missing and not old
                    else (
                        f'{missing} compile command(s) without -std'
                        if missing
                        else f'-std=c++{"/".join(old)}'
                    )
                ),
            )
        cases.verdict(
            result,
            'CXXFLAGS select C++17 or later',
            '-std=c++17 (or later) on ' 'every compile command',
            'C++ standard',
        )

    code, output = build.make(directory, 'test')
    framework = build.missing_test_framework(lang, output)
    if code != 0 and framework:
        cases.verdict(
            (None, framework),
            'make test builds and runs the unit tests',
            'exit 0',
            'test',
        )
    else:
        cases.check(
            code == 0,
            'make test builds and runs the unit tests',
            'exit 0',
            f'{exit_detail(code)}; {build.tail(output)}',
            title='test',
            value='exit 0',
        )
    ok, description, expected, detail, count = _test_suite(directory, lang)
    cases.check(ok, description, expected, detail, title='Unit tests',
                value=f'{count} file(s) about prefixes')

    before = {
        name: (directory / name).stat().st_mtime_ns
        for name in build.EXECUTABLES
        if (directory / name).exists()
    }
    time.sleep(1.1)
    code, output = build.make(directory, 're')
    rebuilt = [name for name in build.executables(directory)
               if (directory / name).stat().st_mtime_ns != before.get(name)]
    cases.check(
        code == 0 and len(rebuilt) == 2,
        'make re rebuilds both executables',
        'exit 0, server and client built again',
        f'{exit_detail(code)}, rebuilt: ' f'{", ".join(rebuilt) or "nothing"}',
        title='re',
        value='both rebuilt',
    )

    code, output = build.make(directory, 'clean')
    left = sorted(build.files_of(directory) - pristine)
    cases.check(
        code == 0 and not left,
        'make clean removes every generated file',
        'only the files of the repository remain',
        f'{exit_detail(code)}; left: '
        f'{", ".join(left[:6])}{" ..." if len(left) > 6 else ""}',
        title='clean',
        value='clean tree',
    )
    return cases


def _test_suite(directory: Path, lang: str) -> Any:
    """(ok, description, expected, detail, count): the framework and the prefix
    tests."""
    if lang == 'go':
        tests = [p for p in Path(directory).rglob('*_test.go')
                 if 'testing' in p.read_text(errors='replace')]
        framework = 'go test (*_test.go importing testing)'
    else:
        tests = [
            p
            for p in Path(directory).rglob('*')
            if p.suffix in ('.cpp', '.cc', '.cxx')
            and 'third_party' not in p.parts
            and 'gtest/gtest.h' in p.read_text(errors='replace')
        ]
        framework = 'Google Test (#include <gtest/gtest.h>)'
    prefix = [
        p for p in tests if 'prefix' in p.read_text(errors='replace').lower()
    ]
    detail = ('no test file' if not tests else
              f'{len(tests)} test file(s), none about prefixes')
    return (
        bool(prefix),
        'unit tests for prefix matching use the required framework',
        f'{framework}, testing prefix matching',
        detail,
        len(prefix),
    )


# ---------------------------------------------------------------- protocol


# ---------------------------------------------------------------- fish and
# aquarium

def _display() -> Any:
    """(wrapper argv prefix, None) to run an X client, or (None, reason)."""
    if os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'):
        return [], None
    if shutil.which('xvfb-run'):
        return ['xvfb-run', '-a'], None
    return None, (
        'aquarium opens a window and there is no display here (no DISPLAY and '
        'no xvfb-run)'
    )


def _aquarium(root: Path) -> Any:
    """Grade the server with the subject's aquarium and fish on one topic."""
    cases = Cases()
    print_command_execution(
        './server, then the subject\'s aquarium (consumer) and fish '
        '(producer) on one topic'
    )
    if platform.system() != 'Linux':
        raise TestUnavailable(
            "fish and aquarium are Linux programs; run Claudenette on "
            'Linux for this scenario.'
        )
    binaries = data.find(root)
    if binaries is None:
        raise TestUnavailable(data.missing_message())
    wrapper, reason = _display()
    if wrapper is None:
        raise TestUnavailable(reason)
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
    fish, aquarium = binaries
    session = Session(directory)
    try:
        server, ipc = session.server()
        if not cases.check(
            ipc is not None,
            'the server starts',
            'an IPC identifier',
            'nothing on stdout',
            title='./server',
            value=ipc or '',
        ):
            return cases
        session.client(ipc, 'create', 'aquarium')
        client = str(Path(directory) / 'client')
        tank = session.spawn(
            [*wrapper, aquarium, client, ipc, 'aquarium', 'tank']
        )
        time.sleep(2)
        producer = session.spawn(
            [
                *wrapper,
                fish,
                client,
                ipc,
                'aquarium',
                '--seed',
                '42',
                '--min-delay',
                '50',
                '--max-delay',
                '150',
            ]
        )
        info = wait_info(
            session,
            ipc,
            'tank',
            lambda i: (i.get('offset') or 0) >= 10,
            WAIT * 2,
        )
        offset = info.get('offset') if isinstance(info, dict) else None
        cases.check(
            isinstance(offset, int) and offset >= 10,
            'aquarium consumes what fish produces, committing as it goes',
            'info tank: offset 10 or more',
            show_bytes(json.dumps(info) if isinstance(info, dict) else info),
            title='fish -> aquarium',
            value=f'offset {offset}',
        )
        received = [
            int(part.split('=', 1)[1])
            for line in tank.stderr().splitlines()
            + tank.stdout().decode('utf-8', 'replace').splitlines()
            for part in line.split()
            if part.startswith('offset=') and part.split('=', 1)[1].isdigit()
        ]
        cases.check(
            len(received) >= 10 and received == sorted(set(received)),
            'aquarium receives the events in offset order, once each',
            'increasing offsets in its log',
            f'{len(received)} event(s): ' f'{received[:12]}',
            title='aquarium log',
            value=f'{len(received)} events',
        )
        producer.signal(signal.SIGINT)
        producer.wait(SHUTDOWN + SHUTDOWN_GRACE)
    finally:
        session.close()
    return cases


def run_git(path: Path) -> Any:
    """Grade the git workflow entry."""
    return report_entry('git workflow', _git)


def run_makefile(path: Path) -> Any:
    """Grade the Makefile entry."""
    return report_entry('Makefile', _makefile)


def run_protocol(path: Path) -> Any:
    """Grade the server and client entry."""
    return report_entry('server and client', grade_protocol)


def run_aquarium(path: Path) -> Any:
    """Grade the fish and aquarium entry."""
    return report_entry('fish and aquarium', _aquarium)
