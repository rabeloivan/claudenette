"""The TAP entries: language and build tool, the world, the server.

The server is started with the group's own `make run-server` in a scratch copy
and driven over TCP with RFC 42TAP lines only. The world is discovered by
walking it with LOOK and MOVE, so the group's world format does not matter.
"""
from pathlib import Path
from typing import Any

from tests.case_kit import Cases, report_entry
from utils.runner import TestUnavailable
from utils.ui import print_command_execution, print_test_section

from . import build
from .protocol import connect, short_reply
from .server import GREETING, Client, Server
from .server_cases import log_case, log_text, server_cases
from .world import (
    branches,
    explore,
    has_loop,
    items_seen,
    npcs_seen,
    undirected,
)
from .world_files import world_items

_shared = {}


# ---------------------------------------------------------------- scratch copy
# and start

def _shared_copy(root: Path) -> Any:
    """Return the scratch copy shared by the entries of one repository."""
    key = str(Path(root).resolve())
    if key not in _shared:
        _shared[key] = build.scratch_copy(root)
    return _shared[key]


def _prepare(root: Path) -> Any:
    """A scratch copy the server can be started from, or TestUnavailable."""
    if build.makefile(root) is None:
        raise TestUnavailable(
            'no Makefile: Claudenette starts the server with '
            '`make run-server` and drives the build through make.'
        )
    missing = build.missing_toolchain(build.languages(root))
    if missing:
        raise TestUnavailable(
            f'{missing} is not installed here, and run-server needs it.'
        )
    return _shared_copy(root)


def _start(cases: Cases, directory: Path) -> Any:
    """A started Server, or None after a failed case (or TestUnavailable)."""
    server = Server(directory)
    port, reason = server.start()
    if port is None:
        output = server.text()
        network, busy = build.network_failure(output), build.port_busy(output)
        server.stop()
        if network:
            raise TestUnavailable(
                'run-server needs the network to build here: ' + network
            )
        if busy:
            # Another program holds the server's port: the machine's state, not
            # the submission's (maintainer ruling 2026-12-09).
            raise TestUnavailable(
                'the server could not take its port, which another program '
                'already uses: ' + busy + '. Free the port (or stop the '
                'other server) and rerun.'
            )
        cases.check(
            False,
            f'make run-server starts a server that greets with "{GREETING}"',
            f'a TCP port sending "{GREETING}"',
            reason,
            title='make run-server',
        )
        return None
    cases.check(
        True,
        f'make run-server starts a server that greets with "{GREETING}"',
        f'a TCP port sending "{GREETING}"',
        '',
        title='make run-server',
        value=f'port {port}',
    )
    return server


# ---------------------------------------------------------------- language and
# build

def _build(root: Path) -> Any:
    """Grade the languages, the Makefile targets, make lint and make clean."""
    cases = Cases()
    print_command_execution(
        'the sources\' languages, the Makefile targets, make lint and '
        'make clean in a scratch copy'
    )
    print_test_section('Language')
    found = build.languages(root)
    shown = ', '.join(f'{lang} ({count} file{"s" if count > 1 else ""})'
                      for lang, count in sorted(found.items()))
    cases.check(
        bool(found),
        'the sources are written in C, C++, Rust, Go or Zig',
        'source files in one of the allowed languages',
        'no C, C++, Rust, Go or Zig ' 'source file',
        title='Languages',
        value=shown,
    )
    python = build.python_files(root)
    cases.check(
        not python,
        'no Python file (the subject forbids Python for this project)',
        'no *.py file and no python script',
        ', '.join(python[:5]) + (' ...' if len(python) > 5 else ''),
        title='Python',
        value='none',
    )

    print_test_section('Build tool')
    name = build.makefile(root)
    if name is None:
        cases.verdict(
            (None, 'no Makefile; Claudenette drives the build through make'),
            'the build tool has the subject\'s targets',
            ', '.join(build.TARGETS),
            'Makefile',
        )
        return cases
    directory = build.scratch_copy(root)
    known = build.targets(directory)
    if known is None:
        cases.check(
            False,
            f'{name} declares the subject\'s targets',
            ', '.join(build.TARGETS),
            'make could not read the Makefile',
            title='Targets',
        )
        return cases
    missing = [t for t in build.TARGETS if t not in known]
    cases.check(
        not missing,
        f'{name} declares the subject\'s targets',
        ', '.join(build.TARGETS),
        'missing: ' + ', '.join(missing),
        title='Targets',
        value=', '.join(build.TARGETS),
    )

    absent = build.missing_toolchain(found)
    if absent:
        # lint and clean call the language's own tools: without them, nothing
        # is learnt.
        for target in ('lint', 'clean'):
            if target in known:
                cases.verdict(
                    (
                        None,
                        (
                            f'{absent} is not installed here, and make'
                            f' {target} needs it'
                        ),
                    ),
                    f'make {target} passes',
                    'exit 0',
                    target,
                )
        return cases
    if 'lint' in known:
        code, output = build.make(directory, 'lint')
        lowered = output.lower()
        if (
            code == 127
            or 'command not found' in lowered
            or ': not found' in lowered
        ):
            cases.verdict(
                (
                    None,
                    (
                        'the linter is not installed here:'
                        f' {build.tail(output, 2)}'
                    ),
                ),
                'make lint passes',
                'exit 0',
                'lint',
            )
        else:
            cases.check(
                code == 0,
                'make lint passes (the language\'s standard linting)',
                'exit 0',
                f'exit {code}: {build.tail(output)}',
                title='lint',
                value='exit 0',
            )
    if 'clean' in known:
        pristine = set(build.own_files(directory)) | set(
            build.tracked_files(directory)
        )
        code, output = build.make(directory, 'clean')
        gone = sorted(p for p in pristine if not (directory / p).exists())
        cases.check(
            code == 0 and not gone,
            'make clean keeps every file of the repository',
            'exit 0, no repository file removed',
            f'exit {code}'
            + ('; removed: ' + ', '.join(gone[:5]) if gone else ''),
            title='clean',
            value='exit 0',
        )
    return cases


# ---------------------------------------------------------------- world

def _world(root: Path) -> Any:
    """Grade the world: LOOK and MOVE through every exit."""
    cases = Cases()
    print_command_execution(
        'make run-server in a scratch copy, then LOOK and MOVE through '
        'every exit'
    )
    directory = _prepare(root)
    print_test_section('Server')
    server = _start(cases, directory)
    if server is None:
        return cases
    try:
        client, reply = connect(server.port, 'cn_scout')
        if not cases.check(
            reply == 'OK connected',
            'CONNECT answers OK connected',
            'OK connected',
            short_reply(reply),
            title='CONNECT cn_scout',
            value='OK connected',
        ):
            return cases
        world = explore(client)
        client.close()
    finally:
        server.stop()

    print_test_section('Map')
    if world.errors and not world.looks:
        cases.check(
            False,
            'the world can be explored with LOOK and MOVE',
            'LOOK JSON',
            world.errors[0],
            title='LOOK',
        )
        return cases
    neighbours = undirected(world)
    rooms = len(world.looks)
    cases.check(
        rooms >= 8 and not world.errors,
        'at least 8 rooms are reachable from the start room',
        'at least 8 rooms',
        f'{rooms} room(s)'
        + (
            f'; exploration stopped: {world.errors[0]}' if world.errors else ''
        ),
        title='Rooms',
        value=f'{rooms} rooms from {world.start}',
    )
    shown = '; '.join(
        f'{room} {direction}: LOOK says {target}, MOVE gave {got}'
        for room, direction, target, got in world.mismatches[:3]
    )
    cases.check(
        not world.mismatches,
        'every exit leads where LOOK says it does',
        'MOVE <exit> answers OK room=<the exit\'s room>',
        shown,
        title='Exits',
        value=f'{sum(len(e) for e in world.edges.values())} exits walked',
    )
    cases.check(
        has_loop(neighbours),
        'the rooms form a loop (a full circuit, not a line)',
        'a cycle of three or more rooms',
        'no cycle: every path is a dead end',
        title='Loop',
        value='a cycle of rooms',
    )
    forks = branches(neighbours)
    cases.check(
        bool(forks),
        'the map has a branch (a room with three or more neighbours)',
        'a room joined to three or more others',
        'no room has three neighbours',
        title='Branch',
        value=', '.join(forks[:4]),
    )

    print_test_section('Contents')
    items, npcs = items_seen(world), npcs_seen(world)
    cases.check(
        len(items) >= 2,
        'rooms hold items to take (at least 2 obtainable in-world)',
        'at least 2 items in rooms',
        f'{len(items)} item(s): {", ".join(items)}',
        title='Items',
        value=', '.join(items[:6]),
    )
    cases.check(
        len(npcs) >= 3,
        'NPCs live in the world (at least 3 roles)',
        'at least 3 NPCs in rooms',
        f'{len(npcs)} NPC(s): {", ".join(npcs)}',
        title='NPCs',
        value=', '.join(npcs[:6]),
    )
    declared = world_items(root)
    if declared is None:
        if len(items) < 4:
            cases.advise(
                f'Only {len(items)} distinct item(s) lie in rooms and no'
                ' "items" collection was found in a JSON or YAML world file;'
                ' the subject asks for at least 4 distinct items.'
            )
    else:
        every = sorted(set(declared) | set(items))
        cases.check(
            len(every) >= 4,
            'the world has at least 4 distinct items',
            'at least 4 items (world files and rooms)',
            f'{len(every)} item(s): {", ".join(every)}',
            title='Distinct items',
            value=f'{len(every)} items',
        )
    return cases


# ---------------------------------------------------------------- server

def _server(root: Path) -> Any:
    """Grade the server with RFC 42TAP commands from several clients."""
    cases = Cases()
    print_command_execution(
        'make run-server in a scratch copy, then RFC 42TAP commands from '
        'several clients'
    )
    directory = _prepare(root)
    print_test_section('Connection')
    server = _start(cases, directory)
    if server is None:
        return cases
    # The scratch copy has no .git: what the repository holds comes from the
    # submission.
    tracked = set(build.tracked_files(root))
    Client.seen.clear()
    try:
        server_cases(cases, server, directory)
    finally:
        server.stop()
    log_case(cases, log_text(server, directory, tracked))
    print_test_section('clean')
    if 'clean' in (build.targets(directory) or ()):
        code, output = build.make(directory, 'clean')
        left = sorted(build.files_after(directory) - tracked)
        cases.check(
            code == 0 and not left,
            'make clean removes what run-server built',
            'only the repository\'s files remain',
            f'exit {code}; left: ' + ', '.join(left[:5]),
            title='clean',
            value='clean tree',
        )
    return cases


# ---------------------------------------------------------------- entries

def run_build(path: Any) -> Any:
    """Grade the language and build tool entry."""
    return report_entry('language and build tool', _build)


def run_world(path: Any) -> Any:
    """Grade the world entry."""
    return report_entry('world', _world)


def run_server(path: Any) -> Any:
    """Grade the server entry."""
    return report_entry('server', _server)
