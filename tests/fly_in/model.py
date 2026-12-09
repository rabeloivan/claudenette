"""Fly-in maps and an independent replay of a program's turn lines.

The replay is Claudenette's own simulator: it rebuilds every drone's position
turn by turn from the printed moves and checks each movement, occupancy and
capacity rule of the subject (VII.2, VII.3, VII.5). It never trusts the
program's own state.
"""
from dataclasses import dataclass, field
import re
from typing import Optional

ANSI = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')
TOKEN = re.compile(r'D(\d+)-(\S+)\Z')
METADATA = re.compile(r'\[([^\]]*)\]\s*\Z')
KINDS = ('normal', 'blocked', 'restricted', 'priority')


class MapError(ValueError):
    """A map breaks the subject's format."""


@dataclass
class Zone:
    """A zone: its name, kind and capacity."""

    name: str
    kind: str = 'normal'
    capacity: int = 1


@dataclass
class Network:
    """A parsed map: drones, zones, links, start and end."""

    drones: int
    zones: dict[str, Zone]
    start: str
    end: str
    # frozenset({a, b}) -> capacity
    links: dict[frozenset[str], int] = field(default_factory=dict)
    # frozenset({a, b}) -> "a-b" as written
    names: dict[frozenset[str], str] = field(default_factory=dict)

    def neighbours(self, zone: str) -> list[str]:
        """Return the zones linked to a zone."""
        return [next(iter(key - {zone})) for key in self.links if zone in key]

    def limit(self, zone: str) -> Optional[int]:
        """Occupancy limit; start and end have none."""
        return (
            None
            if zone in (self.start, self.end)
            else self.zones[zone].capacity
        )


def _metadata(text: str, number: int) -> tuple[str, dict[str, str]]:
    """Split a line's [metadata] from its text."""
    match = METADATA.search(text)
    if not match:
        if '[' in text or ']' in text:
            raise MapError(f'line {number}: malformed metadata')
        return text.strip(), {}
    values: dict[str, str] = {}
    for item in match[1].split():
        key, sep, value = item.partition('=')
        if not sep or not key or not value:
            raise MapError(f'line {number}: malformed metadata {item!r}')
        values[key] = value
    return text[:match.start()].strip(), values


def _positive(value: str, what: str, number: int) -> int:
    """Return a positive integer, or raise MapError for the line."""
    if not re.fullmatch(r'\d+', value) or int(value) <= 0:
        raise MapError(f'line {number}: {what} must be a positive integer')
    return int(value)


def parse_map(text: str) -> Network:
    """Parse a map file's text into a Network."""
    drones: Optional[int] = None
    zones: dict[str, Zone] = {}
    start: Optional[str] = None
    end: Optional[str] = None
    links: dict[frozenset[str], int] = {}
    names: dict[frozenset[str], str] = {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        key, sep, rest = line.partition(':')
        if not sep:
            raise MapError(f'line {number}: expected "<key>: <value>"')
        key, rest = key.strip(), rest.strip()
        if drones is None:
            if key != 'nb_drones':
                raise MapError(
                    f'line {number}: the first line must be nb_drones'
                )
            drones = _positive(rest, 'nb_drones', number)
            continue
        if key in ('start_hub', 'end_hub', 'hub'):
            body, meta = _metadata(rest, number)
            parts = body.split()
            if len(parts) != 3:
                raise MapError(f'line {number}: expected <name> <x> <y>')
            name, x, y = parts
            if '-' in name:
                raise MapError(
                    f'line {number}: zone names cannot contain dashes'
                )
            if not all(re.fullmatch(r'-?\d+', v) for v in (x, y)):
                raise MapError(f'line {number}: coordinates must be integers')
            if name in zones:
                raise MapError(f'line {number}: duplicate zone {name}')
            kind = meta.get('zone', 'normal')
            if kind not in KINDS:
                raise MapError(f'line {number}: invalid zone type {kind}')
            capacity = _positive(
                meta.get('max_drones', '1'), 'max_drones', number
            )
            zones[name] = Zone(name, kind, capacity)
            if key == 'start_hub':
                if start is not None:
                    raise MapError(f'line {number}: a second start_hub')
                start = name
            elif key == 'end_hub':
                if end is not None:
                    raise MapError(f'line {number}: a second end_hub')
                end = name
        elif key == 'connection':
            body, meta = _metadata(rest, number)
            ends = body.split('-')
            if len(ends) != 2 or not all(ends):
                raise MapError(f'line {number}: expected <zone1>-<zone2>')
            a, b = ends
            if a not in zones or b not in zones:
                raise MapError(
                    f'line {number}: connection to an undefined zone'
                )
            pair = frozenset((a, b))
            if len(pair) != 2 or pair in links:
                raise MapError(f'line {number}: duplicate connection {body}')
            links[pair] = _positive(
                meta.get('max_link_capacity', '1'), 'max_link_capacity', number
            )
            names[pair] = body
        else:
            raise MapError(f'line {number}: unknown key {key}')
    if drones is None or start is None or end is None:
        raise MapError(
            'the map needs nb_drones, one start_hub and one end_hub'
        )
    return Network(drones, zones, start, end, links, names)


def turn_lines(output: str) -> list[list[str]]:
    """Lines made only of D<id>-<target> tokens (an optional "label:" may
    lead)."""
    turns: list[list[str]] = []
    for raw in ANSI.sub('', output).splitlines():
        line = raw.strip()
        label, sep, rest = line.partition(':')
        if sep and not TOKEN.match(
            label.strip().split()[-1] if label.strip() else ''
        ):
            line = rest.strip()
        tokens = line.split()
        if tokens and all(TOKEN.match(t) for t in tokens):
            turns.append(tokens)
    return turns


@dataclass
class Replay:
    """The outcome of replaying a program's moves: turns and problems."""

    turns: int = 0
    problems: list[str] = field(default_factory=list)
    delivered: int = 0


def replay(network: Network, output: str) -> Replay:
    """Replay a program's output on the network and report what breaks."""
    result = Replay()
    position = {d: network.start for d in range(1, network.drones + 1)}
    transit: dict = {}  # drone -> (link, destination)
    done: set = set()

    def fail(turn: int, message: str) -> None:
        """Record a problem at a turn."""
        result.problems.append(f'turn {turn}: {message}')

    lines = turn_lines(output)
    for turn, tokens in enumerate(lines, 1):
        moved = set()
        link_use: dict = {}
        for token in tokens:
            match = TOKEN.match(token)
            assert match is not None  # turn_lines keeps token-only lines
            drone, target = int(match[1]), match[2]
            if (
                drone not in position
                and drone not in transit
                and drone not in done
            ):
                fail(
                    turn,
                    f'{token}: there is no drone D{drone}'
                    f' (1..{network.drones})',
                )
                continue
            if drone in done:
                fail(turn, f'{token}: D{drone} was already delivered')
                continue
            if drone in moved:
                fail(turn, f'{token}: D{drone} moves twice in one turn')
                continue
            moved.add(drone)
            if drone in transit:
                link, destination = transit.pop(drone)
                if target != destination:
                    fail(
                        turn,
                        f'{token}: D{drone} is flying to {destination} and'
                        ' must land there',
                    )
                position[drone] = destination
                continue
            here = position[drone]
            if target in network.zones:
                pair = frozenset((here, target))
                if pair not in network.links:
                    fail(
                        turn, f'{token}: {here} and {target} are not connected'
                    )
                    position[drone] = target
                    continue
                if network.zones[target].kind == 'blocked':
                    fail(turn, f'{token}: {target} is a blocked zone')
                elif network.zones[target].kind == 'restricted':
                    fail(
                        turn,
                        f'{token}: {target} is restricted; reaching it takes'
                        ' two turns, the first on the connection'
                        f' (D{drone}-{network.names[pair]})',
                    )
                link_use[pair] = link_use.get(pair, 0) + 1
                position[drone] = target
                continue
            ends = target.split('-')
            link = frozenset(ends) if len(ends) == 2 else None
            if link is None or link not in network.links or here not in link:
                fail(
                    turn,
                    f'{token}: D{drone} is at {here}; {target} is neither a'
                    ' zone nor a connection from there',
                )
                continue
            pair = link
            destination = next(iter(pair - {here}))
            if network.zones[destination].kind != 'restricted':
                fail(
                    turn,
                    f'{token}: only a move toward a restricted zone stays on'
                    f' the connection; {destination} is'
                    f' {network.zones[destination].kind}',
                )
            link_use[pair] = link_use.get(pair, 0) + 1
            del position[drone]
            transit[drone] = (pair, destination)
        for drone, (pair, destination) in list(transit.items()):
            if drone not in moved:
                fail(
                    turn,
                    f'D{drone} was on {network.names[pair]} last turn and had'
                    f' to land in {destination} now; it cannot wait on the'
                    ' connection',
                )
                del transit[drone]
                position[drone] = destination
        for pair, used in link_use.items():
            if used > network.links[pair]:
                fail(
                    turn,
                    f'{used} drones on {network.names[pair]}'
                    f' (max_link_capacity {network.links[pair]})',
                )
        occupancy: dict = {}
        for zone in position.values():
            occupancy[zone] = occupancy.get(zone, 0) + 1
        for zone, count in occupancy.items():
            limit = network.limit(zone)
            if limit is not None and count > limit:
                fail(turn, f'{count} drones in {zone} (max_drones {limit})')
        for drone in [
            d for d, zone in position.items() if zone == network.end
        ]:
            del position[drone]
            done.add(drone)
        if len(result.problems) > 20:
            break
    result.turns = len(lines)
    result.delivered = len(done)
    if not lines:
        result.problems.append(
            'no turn line (D<id>-<zone> tokens) in the output'
        )
    elif position or transit:
        waiting = sorted(set(position) | set(transit))
        shown = ', '.join(f'D{d}' for d in waiting[:8])
        result.problems.append(
            f'the output ends with {len(waiting)} drone(s) not delivered: '
            f'{shown}'
        )
    return result


# Subject VII.6: the optimum of each shipped map.
OPTIMA = {
    'easy/01_linear_path.txt': 4,
    'easy/02_simple_fork.txt': 4,
    'easy/03_basic_capacity.txt': 4,
    'medium/01_dead_end_trap.txt': 8,
    'medium/02_circular_loop.txt': 10,
    'medium/03_priority_puzzle.txt': 6,
    'hard/01_maze_nightmare.txt': 13,
    'hard/02_capacity_hell.txt': 16,
    'hard/03_ultimate_challenge.txt': 26,
    'challenger/01_the_impossible_dream.txt': 43,
}


# The subject's maps, identified by content: Claudenette uses its local copy
# when present, else an identical copy inside the submission (the subject ships
# them).
MAP_SHA256 = {
    'challenger/01_the_impossible_dream.txt': (
        '20ce8948f80bf529c29c7abdbfd55a6028fbc2706d9b2ddf908ea6480a6b7501'
    ),
    'easy/01_linear_path.txt': (
        '70972368d7f799cad1eed7367f92996c726fb699ee7f2497c85179f2de94a7ca'
    ),
    'easy/02_simple_fork.txt': (
        '2df6f6180508903aea5c3b2c3c9a6d6259b79f85d35ea9ccc1d1c6e67b8b0329'
    ),
    'easy/03_basic_capacity.txt': (
        'a75828c20e5c30b618127480820200552a89e0ab15f19d02941c5ef4b06cce79'
    ),
    'hard/01_maze_nightmare.txt': (
        'bc4b110c79da42ef918d20fe7371c17bed9b47b8ab22fe2c6b2ff226dff43742'
    ),
    'hard/02_capacity_hell.txt': (
        '2cf80880d0c2fe78aeebc794ef122b3bc0e399fce8e2ae8e64f49f618dca95e3'
    ),
    'hard/03_ultimate_challenge.txt': (
        '1f184ccba42d7e70c39bdbccaa1ede9043a6bfd6cd9efadb3ba1216e60196249'
    ),
    'medium/01_dead_end_trap.txt': (
        'adbf174672910430231f35c84245517bbce58cc55f61c3726b5e0e6e3129cd32'
    ),
    'medium/02_circular_loop.txt': (
        '2b6022175f4e1614a7890f70b7db17e0d6c037125889db05c63c1cd4d4239a81'
    ),
    'medium/03_priority_puzzle.txt': (
        'd3c94c9d9225adef49d38dec64dc56f7b5d34f0d9a10f900132087412186dae1'
    ),
}
