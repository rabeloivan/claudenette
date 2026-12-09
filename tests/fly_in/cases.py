"""Claudenette's own fly-in maps: hidden-map stand-ins, parse errors,
unsolvable maps."""
from dataclasses import dataclass

# Maps that must be solved with valid moves ("evaluation maps may be
# different").
SOLVABLE = [
    (
        'a blocked zone on the shortest path',
        '''nb_drones: 3
start_hub: s 0 0
hub: short 1 0 [zone=blocked]
hub: long1 0 1
hub: long2 1 1 [max_drones=2]
end_hub: e 2 0
connection: s-short
connection: short-e
connection: s-long1
connection: long1-long2
connection: long2-e
''',
    ),
    (
        'a restricted shortcut with link capacity 2',
        '''nb_drones: 4
start_hub: s 0 0
hub: tunnel 1 0 [zone=restricted max_drones=2]
hub: a 0 1
hub: b 1 1
hub: c 2 1
end_hub: e 2 0
connection: s-tunnel [max_link_capacity=2]
connection: tunnel-e [max_link_capacity=2]
connection: s-a
connection: a-b
connection: b-c
connection: c-e
''',
    ),
    (
        'capacity metadata on start and end is ignored',
        '''# comments and blank lines are ignored

nb_drones: 3
start_hub: s 0 0 [max_drones=1 color=green]
hub: mid 1 0 [color=blue max_drones=3]
end_hub: e 2 0 [max_drones=1]
connection: s-mid [max_link_capacity=3]
connection: mid-e [max_link_capacity=3]
''',
    ),
    (
        'priority zones, negative coordinates, names with dots',
        '''nb_drones: 4
start_hub: base.0 -1 -1
hub: p.1 0 0 [zone=priority max_drones=2]
hub: n.1 0 -2 [max_drones=2]
hub: p.2 1 0 [zone=priority]
end_hub: goal.9 2 -1
connection: base.0-p.1 [max_link_capacity=2]
connection: base.0-n.1 [max_link_capacity=2]
connection: p.1-p.2
connection: n.1-goal.9 [max_link_capacity=2]
connection: p.2-goal.9
''',
    ),
    (
        '100 drones on a two-lane road',
        '''nb_drones: 100
start_hub: s 0 0
hub: a1 1 0 [max_drones=2]
hub: a2 2 0 [max_drones=2]
hub: a3 3 0 [max_drones=2]
end_hub: e 4 0
connection: s-a1 [max_link_capacity=2]
connection: a1-a2 [max_link_capacity=2]
connection: a2-a3 [max_link_capacity=2]
connection: a3-e [max_link_capacity=2]
''',
    ),
    (
        'a single drone straight to the end',
        '''nb_drones: 1
start_hub: s 0 0
end_hub: e 1 0
connection: s-e
''',
    ),
]

# (description, map, line the error is on). Subject VII.4.
INVALID = [
    (
        'first line is not nb_drones',
        'start_hub: s 0 0\nnb_drones: 2\nend_hub: e 1 0\n' 'connection: s-e\n',
        1,
    ),
    (
        'nb_drones is zero',
        'nb_drones: 0\nstart_hub: s 0 0\nend_hub: e 1 0\nconnection: s-e\n',
        1,
    ),
    (
        'nb_drones is not an integer',
        'nb_drones: two\nstart_hub: s 0 0\nend_hub: e 1 0\n'
        'connection: s-e\n',
        1,
    ),
    (
        'two start hubs',
        'nb_drones: 1\nstart_hub: s 0 0\nstart_hub: t 1 1\nend_hub: e 1 0\n'
        'connection: s-e\n',
        3,
    ),
    (
        'two end hubs',
        'nb_drones: 1\nstart_hub: s 0 0\nend_hub: e 1 0\nend_hub: f 2 0\n'
        'connection: s-e\n',
        4,
    ),
    (
        'duplicate zone name',
        'nb_drones: 1\nstart_hub: s 0 0\nhub: a 1 1\nhub: a 2 2\n'
        'end_hub: e 1 0\nconnection: s-e\n',
        4,
    ),
    (
        'a dash in a zone name',
        'nb_drones: 1\nstart_hub: s 0 0\nhub: a-b 1 1\nend_hub: e 1 0\n'
        'connection: s-e\n',
        3,
    ),
    (
        'a coordinate that is not an integer',
        'nb_drones: 1\nstart_hub: s 0 0\nhub: a 1.5 1\n'
        'end_hub: e 1 0\nconnection: s-e\n',
        3,
    ),
    (
        'an unknown zone type',
        'nb_drones: 1\nstart_hub: s 0 0\nhub: a 1 1 [zone=lava]\n'
        'end_hub: e 1 0\nconnection: s-e\n',
        3,
    ),
    (
        'max_drones zero',
        'nb_drones: 1\nstart_hub: s 0 0\nhub: a 1 1 [max_drones=0]\n'
        'end_hub: e 1 0\nconnection: s-e\n',
        3,
    ),
    (
        'max_link_capacity negative',
        'nb_drones: 1\nstart_hub: s 0 0\nend_hub: e 1 0\n'
        'connection: s-e [max_link_capacity=-2]\n',
        4,
    ),
    (
        'a connection to an undefined zone',
        'nb_drones: 1\nstart_hub: s 0 0\nend_hub: e 1 0\n'
        'connection: s-ghost\n',
        4,
    ),
    (
        'a duplicate connection written backwards',
        'nb_drones: 1\nstart_hub: s 0 0\n'
        'end_hub: e 1 0\nconnection: s-e\nconnection: e-s\n',
        5,
    ),
    (
        'a malformed metadata block',
        'nb_drones: 1\nstart_hub: s 0 0\nhub: a 1 1 [zone=normal\n'
        'end_hub: e 1 0\nconnection: s-e\n',
        3,
    ),
]

# Valid maps without a way to the end (VII.4: "detect it and report it
# clearly").
UNSOLVABLE = [
    (
        'start and end are disconnected',
        (
            'nb_drones: 2\nstart_hub: s 0 0\nhub: a 1 0\n'
            'end_hub: e 5 5\nconnection: s-a\n'
        ),
    ),
    (
        'the only path crosses a blocked zone',
        (
            'nb_drones: 2\nstart_hub: s 0 0\nhub: wall 1 0'
            ' [zone=blocked]\nend_hub: e 2 0\nconnection: s-wall\nconnection:'
            ' wall-e\n'
        ),
    ),
]


@dataclass(frozen=True)
class Bench:
    """A benchmark map and whether its turn count is graded."""

    name: str
    # the 9 easy/medium/hard maps; the challenger is reported only
    graded: bool


BENCH = [
    Bench(name, not name.startswith('challenger/'))
    for name in (
        'easy/01_linear_path.txt',
        'easy/02_simple_fork.txt',
        'easy/03_basic_capacity.txt',
        'medium/01_dead_end_trap.txt',
        'medium/02_circular_loop.txt',
        'medium/03_priority_puzzle.txt',
        'hard/01_maze_nightmare.txt',
        'hard/02_capacity_hell.txt',
        'hard/03_ultimate_challenge.txt',
        'challenger/01_the_impossible_dream.txt',
    )
]
