"""Configuration files Claudenette writes for A-Maze-ing, and what each must
produce."""
from dataclasses import dataclass
from typing import Any, Optional

OUTPUT = 'claudenette_maze.txt'


def config_text(
    width: Any,
    height: Any,
    entry: tuple[Any, Any],
    exit_: tuple[Any, Any],
    perfect: Any,
    seed: Optional[int] = None,
    output: str = OUTPUT,
    comment: bool = True,
    seed_key: str = 'SEED',
) -> str:
    """Return a configuration file's text."""
    lines = ['# Written by Claudenette'] if comment else []
    lines += [
        f'WIDTH={width}',
        f'HEIGHT={height}',
        f'ENTRY={entry[0]},{entry[1]}',
        f'EXIT={exit_[0]},{exit_[1]}',
        f'OUTPUT_FILE={output}',
        f'PERFECT={perfect}',
    ]
    if seed is not None:
        # Ruling 1 (2026-12-02): the key is the one of the student's default
        # configuration file whose name contains "seed"; SEED when it has none.
        lines.append(f'{seed_key}={seed}')
    return '\n'.join(lines) + '\n'


@dataclass(frozen=True)
class Generation:
    """One generation case: its dimensions, entry, exit and options."""

    description: str
    width: int
    height: int
    entry: tuple
    exit: tuple
    perfect: bool
    # Ruling 3: the "42" is graded from the subject's example size (20x15) up;
    # on 5x5 it cannot fit and is not required (the console message is a note).
    pattern: bool

    @property
    def config(self) -> dict[str, Any]:
        """Return the case's configuration as keys and values."""
        return {
            'WIDTH': self.width,
            'HEIGHT': self.height,
            'ENTRY': self.entry,
            'EXIT': self.exit,
        }

    def text(self, seed: Optional[int] = None, seed_key: str = 'SEED') -> str:
        """Return the case's configuration file text, with an optional seed."""
        return config_text(
            self.width,
            self.height,
            self.entry,
            self.exit,
            self.perfect,
            seed,
            seed_key=seed_key,
        )


PERFECT = [
    Generation(
        'the subject\'s example, 20x15', 20, 15, (0, 0), (19, 14), True, True
    ),
    Generation(
        '30x20, entry and exit on the edges',
        30,
        20,
        (0, 7),
        (29, 12),
        True,
        True,
    ),
    Generation(
        '25x25, opposite corners swapped', 25, 25, (24, 24), (0, 0), True, True
    ),
    Generation(
        '5x5, too small for the "42"', 5, 5, (0, 0), (4, 4), True, False
    ),
]
PLAYABLE = [
    Generation(
        'the subject\'s example, 20x15', 20, 15, (0, 0), (19, 14), False, True
    ),
    Generation('31x21, odd sides', 31, 21, (0, 0), (30, 20), False, True),
    Generation(
        '24x18, entry and exit on the edges',
        24,
        18,
        (0, 9),
        (23, 8),
        False,
        True,
    ),
    Generation(
        '5x5, too small for the "42"', 5, 5, (0, 0), (4, 4), False, False
    ),
]
BONUS = [PLAYABLE[0], PLAYABLE[1], PLAYABLE[2]]
SEEDED = PLAYABLE[0]

GOOD = config_text(20, 15, (0, 0), (19, 14), True)

# Invalid configurations: (description, text or None for a missing file). Each
# must end with a clear message, no traceback, and no maze written.
INVALID = [
    ('a configuration file that does not exist', None),
    ('an empty configuration file', ''),
    ('a missing mandatory key (WIDTH)', GOOD.replace('WIDTH=20\n', '')),
    ('a line without "="', GOOD.replace('HEIGHT=15', 'HEIGHT 15')),
    ('a non-integer WIDTH', GOOD.replace('WIDTH=20', 'WIDTH=twenty')),
    ('a zero HEIGHT', GOOD.replace('HEIGHT=15', 'HEIGHT=0')),
    ('a negative WIDTH', GOOD.replace('WIDTH=20', 'WIDTH=-20')),
    ('an entry outside the maze', GOOD.replace('ENTRY=0,0', 'ENTRY=20,0')),
    ('an exit outside the maze', GOOD.replace('EXIT=19,14', 'EXIT=19,15')),
    ('the entry equal to the exit', GOOD.replace('EXIT=19,14', 'EXIT=0,0')),
    ('a coordinate that is not "x,y"', GOOD.replace('ENTRY=0,0', 'ENTRY=0')),
    (
        'a PERFECT value that is not a boolean',
        GOOD.replace('PERFECT=True', 'PERFECT=maybe'),
    ),
]
