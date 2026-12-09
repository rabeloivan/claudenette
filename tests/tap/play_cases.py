"""The server entry's gameplay cases: items picked up and dropped, robustness
against bad input and many clients, and talking to NPCs."""
import json
from pathlib import Path
import time

from tests.case_kit import Cases
from utils.ui import print_test_section

from .protocol import (
    ERR,
    LONG_LINE,
    connect,
    player_count,
    reply_json,
    short_reply,
    valid_look,
)
from .server import Client
from .world import explore, items_seen, npcs_seen, room_with, walk_to
from .world_files import name_candidates


def item_cases(cases: Cases, port: int, directory: Path) -> None:
    """Check taking, dropping and keeping items between players."""
    check = cases.check
    print_test_section('Items')
    dora, _ = connect(port, 'dora')
    eli, _ = connect(port, 'eli')
    world = explore(dora)
    items = items_seen(world)
    if not items:
        cases.verdict(
            (None, 'no item lies in a room'),
            'TAKE and DROP',
            'an item',
            'Items',
        )
        return
    # A multi-word name is the harder case: prefer an item that has one.
    named = {item: name_candidates(directory, item) for item in items}
    item = next(
        (i for i in items if any(' ' in n for n in named[i])), items[0]
    )
    room = room_with(world, 'items', item)
    here = reply_json(dora.command('LOOK'))['room']['id']
    walk_to(dora, world, here, room)
    walk_to(eli, world, world.start, room)
    dora.drain()
    eli.drain()
    reply = dora.command(f'TAKE {item}')
    after = reply_json(dora.command('LOOK'))
    inventory = reply_json(dora.command('INVENTORY'))
    check(
        reply == f'OK taken={item}'
        and valid_look(after)
        and item not in after['items']
        and isinstance(inventory, list)
        and item in inventory,
        'TAKE by id moves the item from the room to the inventory',
        f'OK taken={item}; gone from LOOK; listed by INVENTORY',
        f'{short_reply(reply)}; room items'
        f' {after["items"] if valid_look(after) else "?"}; inventory'
        f' {inventory}',
        title=f'TAKE {item}',
        value=f'OK taken={item}',
    )
    reply = eli.command(f'TAKE {item}')
    check(
        reply == 'ERR 404 ITEM_NOT_FOUND',
        'an item taken by someone else is gone for '
        'everyone (no duplication)',
        'ERR 404 ITEM_NOT_FOUND',
        short_reply(reply),
        title=f'TAKE {item} (eli)',
        value='ERR 404 ITEM_NOT_FOUND',
    )
    reply = dora.command(f'DROP {item}')
    seen = reply_json(eli.command('LOOK'))
    check(
        reply == f'OK dropped={item}'
        and valid_look(seen)
        and item in seen['items'],
        'DROP puts the item back in the room for the others',
        f'OK dropped={item}; eli\'s LOOK lists it',
        f'{short_reply(reply)}; eli sees'
        f' {seen["items"] if valid_look(seen) else "?"}',
        title=f'DROP {item}',
        value=f'OK dropped={item}',
    )
    reply = eli.command(f'TAKE {item}')
    check(
        reply == f'OK taken={item}',
        'a dropped item can be taken by another player',
        f'OK taken={item}',
        short_reply(reply),
        title=f'TAKE {item} (eli)',
        value=reply or '',
    )
    eli.command(f'DROP {item}')
    reply = dora.command(f'DROP {item}')
    check(
        reply == 'ERR 404 ITEM_NOT_IN_INVENTORY',
        'DROP of an item not held is refused',
        'ERR 404 ITEM_NOT_IN_INVENTORY',
        short_reply(reply),
        title=f'DROP {item} (not held)',
        value='ERR 404 ITEM_NOT_IN_INVENTORY',
    )
    reply = dora.command('TAKE item.claudenette_nothing')
    check(
        reply == 'ERR 404 ITEM_NOT_FOUND',
        'TAKE of an item not in the room is refused',
        'ERR 404 ITEM_NOT_FOUND',
        short_reply(reply),
        title='TAKE item.claudenette_nothing',
        value='ERR 404 ITEM_NOT_FOUND',
    )
    accepted = None
    for name in named[item]:
        reply = dora.command(f'TAKE {name}')
        if reply == f'OK taken={item}':
            accepted = name
            dora.command(f'DROP {item}')
            break
    if accepted:
        check(
            True,
            'an item can be taken by its display name',
            f'TAKE <name> answers ' f'OK taken={item}',
            '',
            title=f'TAKE {accepted}',
            value=f'OK taken={item}',
        )
    else:
        cases.verdict(
            (
                None,
                f'none of {", ".join(repr(n) for n in named[item][:3])} was '
                f'accepted for {item}; its display name could not be found',
            ),
            'an item can be taken by its display name',
            f'OK taken={item}',
            'TAKE <display name>',
        )
    inventory = dora.command('INVENTORY')
    check(
        isinstance(reply_json(inventory), list),
        'INVENTORY answers a JSON array',
        'OK [...]',
        short_reply(inventory),
        title='INVENTORY',
        value=short_reply(inventory),
    )
    dora.close()
    eli.close()


def robustness_cases(
    cases: Cases, port: int, ana: Client, bruno: Client
) -> None:
    """Check that malformed lines get an error and leave the session usable."""
    check = cases.check
    print_test_section('Malformed lines')
    for line, title in (
        ('FLY away', 'unknown command'),
        ('MOVE', 'MOVE without a direction'),
        ('TAKE', 'TAKE without an item'),
    ):
        reply = ana.command(line)
        alive = valid_look(reply_json(ana.command('LOOK')))
        check(
            bool(reply and ERR.match(reply)) and alive,
            f'{title}: an ERR reply, and the connection still works',
            'ERR <3 digits> <text>, then LOOK answers',
            f'{short_reply(reply)}; LOOK '
            f'{"answers" if alive else "does not answer"}',
            title=line,
            value=short_reply(reply),
        )
    ana.send('LOOK ' + 'x' * LONG_LINE + '\n')
    reply = ana.reply()
    alive = valid_look(reply_json(ana.command('LOOK')))
    check(
        bool(reply and (ERR.match(reply) or reply.startswith('OK'))) and alive,
        f'a {LONG_LINE}-byte line gets a reply and the connection still works',
        'ERR <3 digits> <text> (or OK), then LOOK answers',
        f'{short_reply(reply)}; LOOK '
        f'{"answers" if alive else "does not answer"}',
        title=f'{LONG_LINE}-byte line',
        value=short_reply(reply),
    )

    print_test_section('TCP framing')
    frag, _ = connect(port, 'fumiko', nodelay=True)
    frag.send('LO')
    time.sleep(0.3)
    frag.send('OK\n')
    look = reply_json(frag.reply())
    check(
        valid_look(look),
        'a command split across two packets is answered once complete',
        'LOOK JSON for "LO" + "OK\\n"',
        'no LOOK reply',
        title='LO|OK',
        value='LOOK JSON',
    )
    frag.send('LOOK\nINVENTORY\n')
    first, second = frag.reply(), frag.reply()
    check(
        valid_look(reply_json(first)) and isinstance(reply_json(second), list),
        'two commands in one packet get two replies, in order',
        'LOOK JSON, then the INVENTORY array',
        f'{short_reply(first, 50)} / {short_reply(second, 50)}',
        title='LOOK\\nINVENTORY',
        value='two replies',
    )
    frag.close()
    name = 'zoë_日本'
    uni, reply = connect(port, name)
    look = reply_json(uni.command('LOOK'))
    check(
        reply == 'OK connected'
        and valid_look(look)
        and name in look['players'],
        'a UTF-8 name is accepted and listed intact',
        f'OK connected; LOOK lists "{name}"',
        f'{short_reply(reply)}; players'
        f' {look["players"] if valid_look(look) else "?"}',
        title=f'CONNECT {name}',
        value='OK connected',
    )
    uni.close()

    print_test_section('Disconnects')
    bruno.drain(0.5)
    before = player_count(bruno.command('WHO'))
    gina, reply = connect(port, 'gina')
    bruno.drain(0.3)
    gina.abort()
    left = bruno.event(
        lambda e: e == 'EVT ROOM PRESENCE LEAVE gina', timeout=5
    )
    after = player_count(bruno.command('WHO'))
    check(
        left is not None and before is not None and after == before,
        'a client that vanishes is removed: LEAVE event and WHO count',
        f'EVT ROOM PRESENCE LEAVE gina to bruno; WHO back to {before}',
        f'event {short_reply(left) if left else "none"}; WHO {before} ->'
        f' {after}',
        title='gina resets the connection',
        value='LEAVE, count restored',
    )
    again, reply = connect(port, 'gina')
    check(
        reply == 'OK connected',
        'the name of a vanished player is free again',
        'OK connected',
        short_reply(reply),
        title='CONNECT gina (again)',
        value='OK connected',
    )
    again.close()
    hugo, _ = connect(port, 'hugo')
    bruno.drain(0.3)
    hugo.abort()
    reply = ana.command('CHAT GLOBAL still here')
    got = bruno.event(
        lambda e: e == 'EVT GLOBAL CHAT ana still here', timeout=5
    )
    check(
        reply == 'OK' and got is not None,
        'a broadcast right after a client vanished still reaches the others',
        'OK, and EVT GLOBAL CHAT ana still here to bruno',
        f'{short_reply(reply)}; bruno got'
        f' {short_reply(got) if got else "nothing"}',
        title='CHAT GLOBAL after a reset',
        value='delivered',
    )
    ivo, _ = connect(port, 'ivo')
    reply = ivo.command('QUIT')
    closed = ivo.reply(timeout=3) is None and ivo.closed
    check(
        reply == 'OK bye' and closed,
        'QUIT answers OK bye and closes the connection',
        'OK bye, then the server closes',
        f'{short_reply(reply)}; connection '
        f'{"closed" if closed else "still open"}',
        title='QUIT',
        value='OK bye',
    )
    back, reply = connect(port, 'ivo')
    check(
        reply == 'OK connected',
        'the name of a player who quit is free again',
        'OK connected',
        short_reply(reply),
        title='CONNECT ivo (again)',
        value='OK connected',
    )
    back.close()


def npc_cases(cases: Cases, port: int, directory: Path) -> None:
    """Check the NPCs and combat."""
    check = cases.check
    print_test_section('NPCs and combat')
    kai, _ = connect(port, 'kai')
    status = reply_json(kai.command('STATUS'))
    check(
        isinstance(status, dict)
        and status.get('hp') == 100
        and 'max_hp' in status,
        'STATUS of a new player: 100 HP',
        '{"hp": 100, "max_hp": ..., "status": ...}',
        short_reply(json.dumps(status) if status is not None else None),
        title='STATUS',
        value='hp 100',
    )
    quests = kai.command('QUESTS')
    check(
        isinstance(reply_json(quests), list),
        'QUESTS answers a JSON list',
        'OK [...]',
        short_reply(quests),
        title='QUESTS',
        value=short_reply(quests),
    )
    for command in ('TALK', 'ATTACK', 'QUEST'):
        reply = kai.command(f'{command} claudenette_nobody')
        check(
            reply == 'ERR 404 NPC_NOT_FOUND',
            f'{command} of an NPC not in the room is ' 'refused',
            'ERR 404 NPC_NOT_FOUND',
            short_reply(reply),
            title=f'{command} claudenette_nobody',
            value='ERR 404 NPC_NOT_FOUND',
        )

    world = explore(kai)
    here = reply_json(kai.command('LOOK'))
    here = here['room']['id'] if valid_look(here) else world.start
    talked = found_405 = found_attack = found_quest = found_406 = None
    quest_ids = set()
    for npc in npcs_seen(world):
        room = room_with(world, 'npcs', npc)
        if walk_to(kai, world, here, room) is None:
            continue
        here = room
        name = None
        for candidate in [npc] + name_candidates(directory, npc):
            reply = kai.command(f'TALK {candidate}')
            if reply and reply.startswith('OK ') and len(reply) > 3:
                name, talked = candidate, talked or (npc, candidate, reply)
                break
        if name is None:
            continue
        reply = kai.command(f'QUEST {name}')
        if reply and reply.startswith('OK '):
            offered = reply_json(reply)
            quest_ids.add(
                str(offered.get('quest_id', reply))
                if isinstance(offered, dict)
                else reply
            )
        if reply and reply.startswith('OK ') and found_quest is None:
            found_quest = (name, reply)
        elif reply == 'ERR 406 NO_QUEST_AVAILABLE' and found_406 is None:
            found_406 = name
        reply = kai.command(f'ATTACK {name}')
        if reply == 'ERR 405 NPC_NOT_HOSTILE' and found_405 is None:
            found_405 = name
        elif reply and reply.startswith('OK ') and found_attack is None:
            found_attack = (name, reply)
        if not valid_look(reply_json(kai.command('LOOK'))):
            break
        here = reply_json(kai.command('LOOK'))['room']['id']
    if talked:
        check(True, 'TALK to an NPC answers its dialogue', 'OK <dialogue>', '',
              title=f'TALK {talked[1]}', value=short_reply(talked[2], 60))
    else:
        cases.verdict(
            (
                None,
                (
                    'no NPC accepted TALK with its id or a name found in the'
                    ' world files'
                ),
            ),
            'TALK to an NPC answers its dialogue',
            'OK <dialogue>',
            'TALK',
        )
        kai.close()
        return
    for found, description, expected, title in (
        (
            found_quest,
            'QUEST to a quest-giver answers the quest',
            'OK <quest>',
            'QUEST',
        ),
        (
            found_406,
            'QUEST to an NPC without a quest is refused',
            'ERR 406 NO_QUEST_AVAILABLE',
            'QUEST (no quest)',
        ),
        (
            found_405,
            'ATTACK on a non-hostile NPC is refused',
            'ERR 405 NPC_NOT_HOSTILE',
            'ATTACK (not hostile)',
        ),
        (
            found_attack,
            'ATTACK on an enemy answers the combat result',
            'OK <result>',
            'ATTACK',
        ),
    ):
        if found:
            name = found[0] if isinstance(found, tuple) else found
            value = (
                short_reply(found[1], 60)
                if isinstance(found, tuple)
                else expected
            )
            check(
                True,
                description,
                expected,
                '',
                title=f'{title}: {name}',
                value=value,
            )
        else:
            cases.advise(
                f'{description}: no NPC showed it ({expected} never seen).'
            )
    if len(quest_ids) < 2:
        cases.advise(
            f'QUEST offered {len(quest_ids)} distinct quest(s) on a first'
            ' visit; the subject asks for at least 2 (a later one may unlock'
            ' after the first).'
        )
    status = reply_json(kai.command('STATUS'))
    check(
        isinstance(status, dict) and isinstance(status.get('hp'), int),
        'STATUS still answers after combat',
        '{"hp": ..., "max_hp": ..., "status": ...}',
        short_reply(json.dumps(status) if status is not None else None),
        title='STATUS (after)',
        value=f'hp {status.get("hp")}' if isinstance(status, dict) else '',
    )
    kai.close()
