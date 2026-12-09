"""The output file of A-Maze-ing, read and measured by Claudenette's own code.

Wall bits (subject IV.5): 1 North, 2 East, 4 South, 8 West; a set bit is a
closed wall. Cells are (x, y): x is the column, y the row, as in ENTRY/EXIT.
The measures follow the subject's definitions, the same ones its provided
analysis script uses: loops are edges - cells + 1 over the region reachable
from the entry, and a dead end counts only when one of its closed walls faces
an ordinary cell (dead ends boxed in by the border or the "42" are tolerated).
"""
from collections import deque
from dataclasses import dataclass, field
import re
from typing import Any, Iterable, Optional

NORTH, EAST, SOUTH, WEST = 1, 2, 4, 8
CLOSED = 15
SIDES = {NORTH: (0, -1), EAST: (1, 0), SOUTH: (0, 1), WEST: (-1, 0)}
OPPOSITE = {NORTH: SOUTH, SOUTH: NORTH, EAST: WEST, WEST: EAST}
LETTERS = {'N': NORTH, 'E': EAST, 'S': SOUTH, 'W': WEST}
HEX = re.compile(r'[0-9A-Fa-f]+')
COORDINATE = re.compile(r'\s*(-?\d+)\s*,\s*(-?\d+)\s*')


Cell = tuple[int, int]


class FormatError(Exception):
    """The output file does not follow the subject's format."""


@dataclass
class Maze:
    """A maze read from the output file: wall bits, entry, exit and path."""

    grid: list[list[int]]  # grid[y][x] -> wall bits
    entry: Cell
    exit: Cell
    path: str
    warnings: list[str] = field(default_factory=list)

    @property
    def width(self) -> int:
        """Return the number of columns."""
        return len(self.grid[0])

    @property
    def height(self) -> int:
        """Return the number of rows."""
        return len(self.grid)

    def cells(self) -> list[Cell]:
        """Return every cell, row by row."""
        return [(x, y) for y in range(self.height) for x in range(self.width)]

    def inside(self, cell: Cell) -> bool:
        """Whether a cell lies inside the maze."""
        return 0 <= cell[0] < self.width and 0 <= cell[1] < self.height

    def walls(self, cell: Cell) -> int:
        """Return the wall bits of a cell."""
        return self.grid[cell[1]][cell[0]]

    def neighbour(self, cell: Cell, side: int) -> Cell:
        """Return the cell on one side of another."""
        dx, dy = SIDES[side]
        return cell[0] + dx, cell[1] + dy

    def is_open(self, cell: Cell, side: int) -> bool:
        """Open from both sides (a mismatch is reported by incoherent(), not
        here)."""
        other = self.neighbour(cell, side)
        return (self.inside(other) and not self.walls(cell) & side
                and not self.walls(other) & OPPOSITE[side])

    def passages(self, cell: Cell) -> list[Cell]:
        """Return the cells a cell opens onto."""
        return [
            self.neighbour(cell, side)
            for side in SIDES
            if self.is_open(cell, side)
        ]

    def region(self, start: Cell) -> set[Cell]:
        """Return the cells reachable from start."""
        seen = {start}
        queue = deque([start])
        while queue:
            for nxt in self.passages(queue.popleft()):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return seen

    def distance(self, start: Cell, goal: Cell) -> Optional[int]:
        """Return the length of the shortest path from start to goal,
        or None.
        """
        seen = {start: 0}
        queue = deque([start])
        while queue:
            cell = queue.popleft()
            if cell == goal:
                return seen[cell]
            for nxt in self.passages(cell):
                if nxt not in seen:
                    seen[nxt] = seen[cell] + 1
                    queue.append(nxt)
        return None


def parse(data: bytes) -> Maze:
    """Parse the output file's bytes; FormatError names the first problem."""
    try:
        text = data.decode('ascii')
    except UnicodeDecodeError:
        raise FormatError('the file is not plain ASCII text')
    if '\r' in text:
        raise FormatError('lines end with \\r\\n; the subject asks for \\n')
    if not text.endswith('\n'):
        raise FormatError('the last line does not end with \\n')
    lines = text[:-1].split('\n')
    if '' not in lines:
        raise FormatError(
            'no empty line between the grid and the entry, exit and path'
        )
    blank = lines.index('')
    rows, footer = lines[:blank], lines[blank + 1:]
    if not rows:
        raise FormatError('no grid rows before the empty line')
    grid: list[list[int]] = []
    for number, row in enumerate(rows, start=1):
        if not HEX.fullmatch(row):
            raise FormatError(
                f'line {number} is not hexadecimal digits only: {row[:40]!r}'
            )
        if grid and len(row) != len(grid[0]):
            raise FormatError(
                f'line {number} has {len(row)} cells, line 1 has'
                f' {len(grid[0])}'
            )
        grid.append([int(char, 16) for char in row])
    if len(footer) != 3:
        raise FormatError(
            f'{len(footer)} line(s) after the empty line; the subject asks for'
            ' exactly 3 (entry, exit, path)'
        )
    points = []
    for name, line in zip(('entry', 'exit'), footer):
        match = COORDINATE.fullmatch(line)
        if not match:
            raise FormatError(f'the {name} line is not "x,y": {line!r}')
        points.append((int(match.group(1)), int(match.group(2))))
    path = footer[2]
    if not re.fullmatch(r'[NESW]*', path):
        raise FormatError(
            f'the path line holds letters other than N, E, S, W: {path[:40]!r}'
        )
    return Maze(grid, points[0], points[1], path)


def incoherent(maze: Maze) -> list[str]:
    """Shared walls encoded differently by the two cells, as 'x,y side'
    strings."""
    found = []
    for cell in maze.cells():
        for side in (EAST, SOUTH):
            other = maze.neighbour(cell, side)
            if maze.inside(other) and bool(maze.walls(cell) & side) != bool(
                    maze.walls(other) & OPPOSITE[side]):
                found.append(
                    f'{cell[0]},{cell[1]}'
                    f' {"east" if side == EAST else "south"}'
                )
    return found


def open_border(maze: Maze) -> list[str]:
    """Return the border cells whose outer wall is open."""
    found = []
    for x, y in maze.cells():
        for side, outside in ((NORTH, y == 0), (SOUTH, y == maze.height - 1),
                              (WEST, x == 0), (EAST, x == maze.width - 1)):
            if outside and not maze.walls((x, y)) & side:
                found.append(f'{x},{y}')
    return sorted(set(found))


def open_areas(maze: Maze) -> list[Cell]:
    """Top-left corners of 3x3 blocks with no wall inside (subject: never 3x3
    open)."""
    found = []
    for y in range(maze.height - 2):
        for x in range(maze.width - 2):
            block = [(x + dx, y + dy) for dy in range(3) for dx in range(3)]
            inner = [(c, EAST) for c in block if c[0] < x + 2] + \
                    [(c, SOUTH) for c in block if c[1] < y + 2]
            if all(maze.is_open(c, side) for c, side in inner):
                found.append((x, y))
    return found


def closed_cells(maze: Maze) -> set[Cell]:
    """Return the cells closed on all four sides."""
    return {cell for cell in maze.cells() if maze.walls(cell) == CLOSED}


def groups(cells: Iterable[Cell]) -> list[list[Cell]]:
    """8-connected groups of cells, each sorted, the groups sorted left to
    right."""
    left = set(cells)
    found = []
    while left:
        start = left.pop()
        group, queue = {start}, [start]
        while queue:
            x, y = queue.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    other = (x + dx, y + dy)
                    if other in left:
                        left.discard(other)
                        group.add(other)
                        queue.append(other)
        found.append(sorted(group))
    return sorted(
        found, key=lambda g: (min(c[0] for c in g), min(c[1] for c in g))
    )


def pattern_problem(maze: Maze) -> str:
    """'' when the fully closed cells draw a "42" by ruling 3, else what is
    missing."""
    cells = closed_cells(maze)
    if len(cells) < 10:
        return (
            f'{len(cells)} fully closed cell(s); a visible "42" needs at'
            ' least 10'
        )
    parts = [g for g in groups(cells) if len(g) >= 3]
    if len(parts) < 2:
        return (
            'the fully closed cells form a single group, not a "4" beside'
            ' a "2"'
        )
    four, two = parts[0], parts[1]
    if max(c[0] for c in four) >= min(c[0] for c in two):
        return 'the two groups of fully closed cells are not side by side'
    return ''


def centre_cells(maze: Maze) -> set[Cell]:
    """The centre; with an even side every middle cell counts, as in the
    subject's tool."""
    xs = (
        {maze.width // 2}
        if maze.width % 2
        else {maze.width // 2 - 1, maze.width // 2}
    )
    ys = (
        {maze.height // 2}
        if maze.height % 2
        else {maze.height // 2 - 1, maze.height // 2}
    )
    return {(x, y) for x in xs for y in ys}


def loops(maze: Maze, region: set[Cell]) -> int:
    """Return how many loops a connected region holds."""
    edges = sum(
        1 for cell in region for nxt in maze.passages(cell) if nxt > cell
    )
    return edges - len(region) + 1


def real_dead_ends(maze: Maze, region: set[Cell]) -> list[Cell]:
    """Return the dead ends of a region, ignoring closed cells."""
    closed = closed_cells(maze)
    found = []
    for cell in region:
        if len(maze.passages(cell)) != 1:
            continue
        if any(
            maze.walls(cell) & side
            and maze.inside(maze.neighbour(cell, side))
            and maze.neighbour(cell, side) not in closed
            for side in SIDES
        ):
            found.append(cell)
    return sorted(found)


def follow(maze: Maze, path: str) -> tuple[Optional[Cell], str]:
    """The cell the path reaches from the entry, or a message for the first bad
    step."""
    cell = maze.entry
    for index, letter in enumerate(path, start=1):
        side = LETTERS[letter]
        if not maze.is_open(cell, side):
            return (
                None,
                (
                    f'step {index} ({letter}) from {cell[0]},{cell[1]} crosses'
                    ' a wall'
                ),
            )
        cell = maze.neighbour(cell, side)
    return cell, ''


def check(maze: Maze, config: dict[str, Any], perfect: bool,
          needs_pattern: bool) -> list[str]:
    """Every rule the subject sets for one generated maze: a list of
    problems."""
    problems = []
    width, height = config['WIDTH'], config['HEIGHT']
    if (maze.width, maze.height) != (width, height):
        return [
            f'the grid is {maze.width}x{maze.height}; the configuration asks'
            f' for {width}x{height}'
        ]
    if maze.entry != config['ENTRY'] or maze.exit != config['EXIT']:
        problems.append(
            f'entry/exit lines are {maze.entry} and {maze.exit}; the'
            f' configuration says {config["ENTRY"]} and {config["EXIT"]}'
        )
    mismatched = incoherent(maze)
    if mismatched:
        problems.append(
            f'{len(mismatched)} shared wall(s) encoded differently by the two'
            f' cells (first: {mismatched[0]})'
        )
    border = open_border(maze)
    if border:
        problems.append(f'the outer border is open at {", ".join(border[:4])}')
    areas = open_areas(maze)
    if areas:
        problems.append(f'a 3x3 open area at {areas[0][0]},{areas[0][1]}')
    if needs_pattern:
        problem = pattern_problem(maze)
        if problem:
            problems.append(problem)
    if problems:
        return problems
    if not maze.inside(maze.entry) or maze.walls(maze.entry) == CLOSED:
        return ['the entry is not an open cell of the maze']
    region = maze.region(maze.entry)
    closed = closed_cells(maze)
    unreachable = [
        c for c in maze.cells() if c not in region and c not in closed
    ]
    if unreachable:
        problems.append(
            f'{len(unreachable)} cell(s) cannot be reached from the entry'
            f' (first: {unreachable[0][0]},{unreachable[0][1]})'
        )
    if maze.exit not in region:
        problems.append('the exit cannot be reached from the entry')
        return problems
    end, step_problem = follow(maze, maze.path)
    shortest = maze.distance(maze.entry, maze.exit)
    if step_problem:
        problems.append('the path ' + step_problem)
    elif end is not None and end != maze.exit:
        problems.append(f'the path ends at {end[0]},{end[1]}, not at the exit')
    elif len(maze.path) != shortest:
        problems.append(
            f'the path has {len(maze.path)} steps; the shortest has {shortest}'
        )
    count = loops(maze, region)
    if perfect:
        if count:
            problems.append(f'PERFECT=True but the maze has {count} loop(s)')
    else:
        missing = [
            c
            for c in [
                (0, 0),
                (width - 1, 0),
                (0, height - 1),
                (width - 1, height - 1),
            ]
            if c not in region
        ]
        if missing:
            problems.append(
                f'corner {missing[0][0]},{missing[0][1]} is not an open'
                ' corridor'
            )
        if not centre_cells(maze) & region:
            problems.append('the centre is not an open corridor')
        if count < 2:
            problems.append(
                f'{count} independent route(s); a playable board needs at'
                ' least 2'
            )
        dead = real_dead_ends(maze, region)
        if len(dead) > 2:
            problems.append(
                f'{len(dead)} dead ends; a couple (2) are tolerated'
            )
    return problems
