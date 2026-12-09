"""The server entry's protocol cases (connection, commands, errors, events),
the EVT STATS player count and the server log."""
import json
from pathlib import Path
import re
from typing import Collection

from tests.case_kit import Cases
from utils.ui import print_test_section

from . import build
from .play_cases import item_cases, npc_cases, robustness_cases
from .protocol import (
    connect,
    player_count,
    reply_json,
    short_reply,
    valid_look,
)
from .server import GREETING, Client, Server


def server_cases(cases: Cases, server: Server, directory: Path) -> None:
    """Check the protocol commands against a running server."""
    check, port = cases.check, server.port
    # _start hands over only a server whose port greeted.
    assert port is not None

    ana, reply = connect(port, 'ana')
    if not check(
        ana.greeting == GREETING and reply == 'OK connected',
        'each connection is greeted, then CONNECT answers OK connected',
        f'{GREETING}, then OK connected',
        f'{short_reply(ana.greeting)}, then ' f'{short_reply(reply)}',
        title='CONNECT ana',
        value='OK connected',
    ):
        return
    dup = Client(port)
    reply = dup.command('CONNECT ana')
    check(
        reply == 'ERR 201 NAME_IN_USE',
        'a name already in use is refused',
        'ERR 201 NAME_IN_USE',
        short_reply(reply),
        title='CONNECT ana (again)',
        value='ERR 201 NAME_IN_USE',
    )
    dup.close()
    look = reply_json(ana.command('look'))
    check(
        valid_look(look),
        'command names are case-insensitive',
        'look answers like LOOK',
        'no LOOK JSON for "look"',
        title='look',
        value='LOOK JSON',
    )

    print_test_section('Rooms')
    look = reply_json(ana.command('LOOK'))
    if not check(
        valid_look(look) and 'ana' in look['players'],
        'LOOK returns the room, its exits, players, items and NPCs as JSON',
        '{"room": {"id", "name", "description", "exits"}, "players", "items",'
        ' "npcs"}',
        short_reply(json.dumps(look) if look else None),
        title='LOOK',
        value=look['room']['id'] if valid_look(look) else '',
    ):
        return
    start = look['room']['id']
    exits = look['room']['exits']
    reply = ana.command('MOVE nowhere_at_all')
    check(reply == 'ERR 301 NO_EXIT', 'a direction without an exit is refused',
          'ERR 301 NO_EXIT', short_reply(reply), title='MOVE nowhere_at_all',
          value='ERR 301 NO_EXIT')
    if not check(bool(exits), 'the start room has an exit', 'an exit', 'none',
                 title='Exits', value=', '.join(exits)):
        return
    direction, target = next(iter(exits.items()))
    bruno, _ = connect(port, 'bruno')
    carla, _ = connect(port, 'carla')
    for client in (ana, bruno, carla):
        client.drain()
    reply = ana.command(f'MOVE {direction}')
    check(reply == f'OK room={target}', 'MOVE answers the room it leads to',
          f'OK room={target}', short_reply(reply), title=f'MOVE {direction}',
          value=f'OK room={target}')
    left = bruno.event(lambda e: e == 'EVT ROOM PRESENCE LEAVE ana')
    check(
        left is not None,
        'the room left is told: EVT ROOM PRESENCE LEAVE',
        'EVT ROOM PRESENCE LEAVE ana (to bruno)',
        'nothing',
        title='Presence (leave)',
        value=left or '',
    )
    back = (
        next(
            (
                d
                for d, t in reply_json(ana.command('LOOK'))['room'][
                    'exits'
                ].items()
                if t == start
            ),
            None,
        )
        if valid_look(reply_json(ana.command('LOOK')))
        else None
    )
    if back is not None:
        bruno.drain(0.1)
        ana.command(f'MOVE {back}')
        entered = bruno.event(lambda e: e == 'EVT ROOM PRESENCE ENTER ana')
        check(
            entered is not None,
            'the room entered is told: EVT ROOM PRESENCE ENTER',
            'EVT ROOM PRESENCE ENTER ana (to bruno)',
            'nothing',
            title='Presence (enter)',
            value=entered or '',
        )
    else:
        cases.advise(
            f'No exit leads back from {target} to {start}, so ENTER was not '
            'checked in the start room.'
        )

    print_test_section('Chat')
    for client in (ana, bruno, carla):
        client.drain()
    reply = ana.command('CHAT GLOBAL hello from ana')
    got = bruno.event(lambda e: e == 'EVT GLOBAL CHAT ana hello from ana')
    check(
        reply == 'OK' and got is not None,
        'CHAT GLOBAL reaches every player',
        'OK, and EVT GLOBAL CHAT ana hello from ana to bruno',
        f'{short_reply(reply)}; bruno got'
        f' {short_reply(got) if got else "nothing"}',
        title='CHAT GLOBAL',
        value='OK',
    )
    moved = carla.command(f'MOVE {direction}')
    for client in (ana, bruno, carla):
        client.drain()
    reply = ana.command('CHAT ROOM psst')
    got = bruno.event(lambda e: e == 'EVT ROOM CHAT ana psst')
    leak = carla.event(lambda e: 'psst' in e, timeout=1)
    other_room = (moved or '').startswith('OK room=')
    check(
        reply == 'OK' and got is not None and (leak is None or not other_room),
        'CHAT ROOM reaches the room only',
        'OK; bruno (same room) gets EVT ROOM CHAT; '
        'carla (another room) does not',
        f'{short_reply(reply)}; bruno got'
        f' {short_reply(got) if got else "nothing"}; carla got'
        f' {short_reply(leak) if leak else "nothing"}',
        title='CHAT ROOM',
        value='OK',
    )
    reply = ana.command('CHAT GROUP anyone')
    check(
        reply == 'ERR 401 NOT_IN_GROUP',
        'CHAT GROUP outside a group is refused',
        'ERR 401 NOT_IN_GROUP',
        short_reply(reply),
        title='CHAT GROUP (no group)',
        value='ERR 401 NOT_IN_GROUP',
    )
    reply = ana.command('WHO')
    count = player_count(reply)
    check(
        count == 3,
        'WHO counts the players on the server',
        'OK players=3 (or the subject\'s {"room": [...], "server": 3})',
        short_reply(reply),
        title='WHO',
        value=short_reply(reply),
    )

    print_test_section('Groups')
    for client in (ana, bruno, carla):
        client.drain()
    reply = ana.command('GROUP CREATE')
    group = (
        reply[len('OK group='):]
        if (reply or '').startswith('OK group=')
        else None
    )
    check(
        bool(group),
        'GROUP CREATE answers the group id',
        'OK group=<group-id>',
        short_reply(reply),
        title='GROUP CREATE',
        value=short_reply(reply),
    )
    reply = ana.command('GROUP CREATE')
    check(
        reply == 'ERR 402 ALREADY_IN_GROUP',
        'a second GROUP CREATE is refused',
        'ERR 402 ALREADY_IN_GROUP',
        short_reply(reply),
        title='GROUP CREATE (again)',
        value='ERR 402 ALREADY_IN_GROUP',
    )
    reply = ana.command('GROUP INVITE bruno')
    invite = bruno.event(lambda e: e == 'EVT GROUP INVITE ana')
    check(
        reply == 'OK' and invite is not None,
        'GROUP INVITE tells the invited player',
        'OK, and EVT GROUP INVITE ana to bruno',
        f'{short_reply(reply)}; bruno got '
        f'{short_reply(invite) if invite else "nothing"}',
        title='GROUP INVITE bruno',
        value='OK',
    )
    reply = bruno.command('GROUP JOIN ana')
    joined = ana.event(lambda e: e == 'EVT GROUP JOIN bruno')
    check(
        group is not None
        and reply == f'OK group={group}'
        and joined is not None,
        'GROUP JOIN answers the group and tells its members',
        f'OK group={group}, and EVT GROUP JOIN bruno to ana',
        f'{short_reply(reply)}; ana got '
        f'{short_reply(joined) if joined else "nothing"}',
        title='GROUP JOIN ana',
        value=reply or '',
    )
    reply = ana.command('CHAT GROUP rally at the square')
    got = bruno.event(lambda e: e == 'EVT GROUP CHAT ana rally at the square')
    check(
        reply == 'OK' and got is not None,
        'CHAT GROUP reaches the group',
        'OK, and EVT GROUP CHAT ana rally at the square to bruno',
        f'{short_reply(reply)}; bruno got'
        f' {short_reply(got) if got else "nothing"}',
        title='CHAT GROUP',
        value='OK',
    )
    reply = bruno.command('GROUP LEAVE')
    gone = ana.event(lambda e: e == 'EVT GROUP LEAVE bruno')
    check(
        reply == 'OK' and gone is not None,
        'GROUP LEAVE tells the group',
        'OK, and EVT GROUP LEAVE bruno to ana',
        f'{short_reply(reply)}; ana got '
        f'{short_reply(gone) if gone else "nothing"}',
        title='GROUP LEAVE',
        value='OK',
    )
    reply = bruno.command('GROUP LEAVE')
    check(
        reply == 'ERR 401 NOT_IN_GROUP',
        'GROUP LEAVE outside a group is refused',
        'ERR 401 NOT_IN_GROUP',
        short_reply(reply),
        title='GROUP LEAVE (again)',
        value='ERR 401 NOT_IN_GROUP',
    )

    item_cases(cases, port, directory)
    robustness_cases(cases, port, ana, bruno)
    npc_cases(cases, port, directory)
    _stats_case(cases, port)
    for client in (ana, bruno, carla):
        client.close()


STATS = re.compile(r'^EVT STATS players=(\d+)$')


def _stats_case(cases: Cases, port: int) -> None:
    """RFC 6.2.4: EVT STATS players=<n>, "Updated player count". Its trigger is
    not set, so it must appear at least once in the session; seen right after a
    connect, it must agree with WHO."""
    print_test_section('Player count')
    lia, _ = connect(port, 'lia')
    lia.drain()
    mia, _ = connect(port, 'mia')
    got = lia.event(lambda e: e.startswith('EVT STATS'))
    who = player_count(lia.command('WHO'))
    seen = [e for e in Client.seen if e.startswith('EVT STATS')]
    if got is not None:
        match = STATS.match(got)
        ok = match is not None and (
            who is None or int(match.group(1)) == who)
        shown = f'{got} (WHO: {who})'
    else:
        ok = bool(seen) and all(STATS.match(e) for e in seen)
        shown = (
            ', '.join(sorted(set(seen))[:3])
            or 'never sent in the whole session'
        )
    cases.check(
        ok,
        'EVT STATS players=<n> tells the player count',
        "EVT STATS players=<n>, n = WHO's count when sent after a connect",
        shown,
        title='EVT STATS',
        value=short_reply(got or seen[0], 60) if (got or seen) else '',
    )
    for client in (lia, mia):
        client.close()


LOG_CHECKS = (
    ('client IP', re.compile(r'127\.0\.0\.1|::1')),
    (
        'a command with its player and parameters',
        re.compile(
            r'ana.*(psst|hello from ana|rally at the square)|'
            r'(psst|hello from ana|rally at the square).*ana'
        ),
    ),
    (
        'timestamps',
        re.compile(
            r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}|\b\d{2}:\d{2}:\d{2}\b'
            r'|"(ts|time|timestamp)"\s*:\s*\d{9,}'
        ),
    ),
    ('level INFO', re.compile(r'\binfo\b', re.I)),
    ('level WARN or ERROR', re.compile(r'\b(warn|warning|error)\b', re.I)),
)


def log_text(server: Server, directory: Path, tracked: Collection[str]) -> str:
    """The server's output plus every log-looking file it created in its
    folder."""
    parts = [server.text()]
    for relative in sorted(build.files_after(directory) - tracked):
        path = Path(directory) / relative
        if 'log' not in path.name.lower() and path.suffix.lower() not in (
            '.jsonl',
            '.txt',
        ):
            continue
        try:
            if path.stat().st_size <= 5_000_000:
                parts.append(path.read_text(errors='replace'))
        except OSError:
            continue
    return '\n'.join(parts)


def log_case(cases: Cases, text: str) -> None:
    """Check that the server logs what the subject asks for."""
    print_test_section('Server logging')
    missing = [
        name for name, pattern in LOG_CHECKS if not pattern.search(text)
    ]
    cases.check(
        not missing,
        'the server logs connections, commands, levels and timestamps',
        'client IP, "ana" with her chat text, timestamps, INFO and WARN/ERROR',
        'missing: ' + ', '.join(missing) + ' (in its output and log files)',
        title='Server log',
        value='structured log',
    )
