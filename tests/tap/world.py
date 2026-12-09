"""The world as discovered by walking it with LOOK and MOVE: rooms, exits,
routes, loops, branches, and the items and NPCs seen."""
from collections import deque
from typing import Any, Optional

from .protocol import reply_json, short_reply, valid_look
from .server import Client


MAX_ROOMS = 200


MAX_MOVES = 3000


class World:
    """Rooms found by walking: LOOK of each room and the observed MOVE
    results."""

    def __init__(self) -> None:
        """Start with no room explored."""
        self.looks: dict[str, dict[str, Any]] = {}
        self.edges: dict[str, dict[str, str]] = (
            {}
        )  # room -> {direction: room reached}
        self.mismatches: list[tuple[str, str, Any, Any]] = (
            []
        )  # (room, direction, LOOK target, MOVE result)
        self.start: Optional[str] = None
        self.errors: list[str] = []


def route(world: World, source: str, target: Any) -> Any:
    """Return the directions from source to target, or None when
    unreachable.
    """
    if source == target:
        return []
    queue: deque[tuple[str, list[str]]] = deque([(source, [])])
    seen = {source}
    while queue:
        room, steps = queue.popleft()
        # The exits LOOK reports, corrected by where MOVE actually led.
        known = (
            dict(world.looks[room]['room']['exits'])
            if room in world.looks
            else {}
        )
        known.update(world.edges.get(room, {}))
        for direction, nxt in known.items():
            if nxt not in seen:
                if nxt == target:
                    return steps + [direction]
                seen.add(nxt)
                queue.append((nxt, steps + [direction]))
    return None


def explore(client: Client) -> Any:
    """Breadth-first over the exits LOOK reports, walking with MOVE."""
    world = World()
    look = reply_json(client.command('LOOK'))
    if not valid_look(look):
        world.errors.append('LOOK did not return the RFC JSON')
        return world
    world.start = here = look['room']['id']
    world.looks[here] = look
    queue, moves = deque([here]), 0
    while queue and len(world.looks) < MAX_ROOMS and moves < MAX_MOVES:
        room = queue.popleft()
        for direction, target in world.looks[room]['room']['exits'].items():
            path = route(world, here, room)
            if path is None:
                world.errors.append(f'no way back to {room}')
                return world
            for step in path:
                reply = client.command(f'MOVE {step}')
                moves += 1
                if not (reply or '').startswith('OK room='):
                    world.errors.append(
                        f'MOVE {step} on a known path: {short_reply(reply)}'
                    )
                    return world
            here = room
            reply = client.command(f'MOVE {direction}')
            moves += 1
            if not (reply or '').startswith('OK room='):
                world.mismatches.append(
                    (room, direction, target, short_reply(reply))
                )
                continue
            look = reply_json(client.command('LOOK'))
            if not valid_look(look):
                world.errors.append(f'LOOK after MOVE {direction} from {room}')
                return world
            reached = look['room']['id']
            here = reached
            world.edges.setdefault(room, {})[direction] = reached
            if reached != target or reply != f'OK room={reached}':
                world.mismatches.append((room, direction, target, reply))
            if reached not in world.looks:
                world.looks[reached] = look
                queue.append(reached)
    return world


def undirected(world: World) -> Any:
    """Return each room's neighbours, ignoring exit direction."""
    neighbours: dict[str, set[str]] = {room: set() for room in world.looks}
    for room, exits in world.edges.items():
        for reached in exits.values():
            if reached != room and reached in neighbours:
                neighbours[room].add(reached)
                neighbours[reached].add(room)
    return neighbours


def has_loop(neighbours: Any) -> Any:
    """A cycle of three or more rooms once reciprocal exits are merged."""
    edges = sum(len(n) for n in neighbours.values()) // 2
    seen, components = set(), 0
    for room in neighbours:
        if room in seen:
            continue
        components += 1
        stack = [room]
        while stack:
            current = stack.pop()
            if current not in seen:
                seen.add(current)
                stack.extend(neighbours[current] - seen)
    return edges > len(neighbours) - components


def branches(neighbours: Any) -> Any:
    """Return the rooms with three neighbours or more."""
    return sorted(room for room, n in neighbours.items() if len(n) >= 3)


def items_seen(world: World) -> Any:
    """Return the items seen in any room."""
    return sorted(
        {
            item
            for look in world.looks.values()
            for item in look['items']
            if isinstance(item, str)
        }
    )


def npcs_seen(world: World) -> Any:
    """Return the NPCs seen in any room."""
    return sorted({npc for look in world.looks.values() for npc in look['npcs']
                   if isinstance(npc, str)})


def room_with(world: World, kind: Any, wanted: Any) -> Any:
    """Return a room whose look lists wanted under kind, or None."""
    for room, look in world.looks.items():
        if wanted in look[kind]:
            return room
    return None


def walk_to(client: Client, world: World, here: Any, room: Any) -> Any:
    """Walk to room; the room reached, or None."""
    path = route(world, here, room)
    if path is None:
        return None
    for step in path:
        if not (client.command(f'MOVE {step}') or '').startswith('OK room='):
            return None
    return room
