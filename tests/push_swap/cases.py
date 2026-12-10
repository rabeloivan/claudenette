"""Reproducible valid/invalid CLI domains for Push_swap 1.2."""
from dataclasses import dataclass
import itertools
import random
from typing import Sequence

STRATEGIES = ('default', 'simple', 'medium', 'complex', 'adaptive')


def shown(values: Sequence[object]) -> str:
    """Values as typed on the command line: `2 1`, never a Python tuple."""
    return ' '.join(map(str, values))


@dataclass(frozen=True)
class Case:
    """One push_swap case: its values, selector and limits."""

    description: str
    values: tuple
    strategy: str = 'default'
    bench: bool = False
    limit: int | None = None
    arguments: tuple | None = None
    at_most: int | None = None
    every_order: bool = False
    matches_adaptive: bool = False

    def argv(self) -> list[str]:
        """Return the case's command-line arguments."""
        # The subject's examples write --bench before the selector (p.16).
        prefix = ['--bench'] if self.bench else []
        if self.strategy != 'default':
            prefix.append('--' + self.strategy)
        return prefix + list(self.arguments if self.arguments is not None
                             else map(str, self.values))


def with_inversions(size: int, inversions: int,
                    seed: int) -> tuple[int, ...]:
    """Distinct integers with exactly `inversions` inverted pairs (Lehmer
    code)."""
    remaining, code = inversions, []
    for position in range(size):
        take = min(remaining, size - 1 - position)
        code.append(take)
        remaining -= take
    assert remaining == 0
    pool, order = list(range(size)), []
    for take in code:
        order.append(pool.pop(take))
    ranks = sorted(random.Random(seed).sample(range(-100000, 100000), size))
    return tuple(ranks[rank] for rank in order)


def sorting_cases() -> list[Case]:
    """Return the sorting cases, from the trivial to the large ones."""
    result = [Case('no arguments: no output', ())]
    basic = [(0,), (42,), (-2147483648,), (2147483647,), (1, 2, 3),
             (2, 1), (3, 1, 2), (5, 4, 3, 2, 1),
             (-2147483648, 0, 2147483647, -1, 1)]
    for strategy in STRATEGIES:
        result += [Case(f'{strategy}: sort {shown(values)}', values, strategy)
                   for values in basic]
    result.append(Case('signed decimal and leading zeros', (3, -2, 0, 1),
                       arguments=('+003', '-02', '-0', '+1')))
    # Small stacks have a ceiling: 3 values in at most 5 operations, every
    # order of 5 values in at most 15.
    result += [
        Case(
            f'three-element order {shown(values)}, at most 5 operations',
            values,
            at_most=5,
        )
        for values in itertools.permutations((1, 2, 3))
    ]
    result.append(
        Case(
            'every order of 5 values, at most 15 operations',
            (1, 2, 3, 4, 5),
            at_most=15,
            every_order=True,
        )
    )
    for values in ((2, 3), (0, 1, 2, 3), tuple(range(10))):
        result.append(
            Case(f'already sorted {shown(values)}, no operations', values)
        )
    # The default selection is the adaptive strategy, operation for operation.
    for values in (
        (4, 67, 3, 87, 23),
        tuple(random.Random(4242).sample(range(-1000000, 1000000), 100)),
    ):
        result.append(
            Case(
                f'no selector prints the --adaptive operations, {len(values)}'
                ' values',
                values,
                matches_adaptive=True,
            )
        )
    rng = random.Random(421207)
    for size in (5, 17, 42):
        values = tuple(rng.sample(range(-10000, 10000), size))
        for strategy in STRATEGIES:
            result.append(
                Case(f'{strategy}: {size} distinct integers', values, strategy)
            )
    values = tuple(random.Random(50).sample(range(1, 201), 50))
    for strategy in ('simple', 'medium', 'complex', 'adaptive'):
        result.append(
            Case(f'{strategy}: 50 integers from 1 to 200', values, strategy)
        )
    # Ten elements give 45 pairs: these sit below/at/above the low boundary.
    # Five elements give 10 pairs: exact 0.2 and 0.5 are representable.
    boundaries = [(1, 2, 3, 4, 5), (2, 1, 3, 4, 5), (2, 3, 1, 4, 5),
                  (2, 3, 4, 1, 5), (3, 2, 4, 1, 5), (3, 4, 2, 1, 5),
                  (4, 3, 2, 1, 5), (5, 4, 3, 2, 1)]
    for values in boundaries:
        result.append(
            Case(
                f'adaptive benchmark: initial stack {shown(values)}',
                values,
                'adaptive',
                bench=True,
            )
        )
    # 100 values, 4950 pairs: just below and exactly at each threshold. The
    # adaptive strategy must announce the regime of the measured disorder.
    for inversions in (989, 990, 2474, 2475):
        values = with_inversions(100, inversions, inversions)
        result.append(
            Case(
                f'adaptive benchmark: 100 values, disorder '
                f'{inversions * 100 / 4950:.2f}%',
                values,
                'adaptive',
                bench=True,
            )
        )
    # 2/3 of the pairs are inverted: 66.67 rounded or 66.66 truncated.
    result.append(
        Case(
            'adaptive benchmark: disorder 66.67% or 66.66%',
            (2, 3, 1),
            'adaptive',
            bench=True,
        )
    )
    # 87 of 300 pairs: exactly 29.00%, which floating-point x100 truncation
    # misses (28.99 is neither the rounded nor the truncated exact value).
    result.append(
        Case(
            'adaptive benchmark: 25 values, disorder exactly 29.00%',
            with_inversions(25, 87, 87),
            'adaptive',
            bench=True,
        )
    )
    for values in ((5, 4, 3, 2, 1), (1, 2, 3, 4, 5)):
        result.append(
            Case(
                f'simple benchmark: {shown(values)}',
                values,
                'simple',
                bench=True,
            )
        )
    for strategy in STRATEGIES:
        result.append(
            Case(
                f'{strategy}: benchmark operation counts',
                (4, 1, 5, 2, 3),
                strategy,
                bench=True,
            )
        )
    for size, limit in ((100, 2000), (500, 12000)):
        for seed in (42, 127, 2026):
            values = tuple(
                random.Random(seed).sample(range(-1000000, 1000000), size)
            )
            result.append(
                Case(
                    f'adaptive: {size} random integers, seed {seed}, fewer'
                    f' than {limit} operations',
                    values,
                    'default',
                    limit=limit,
                )
            )
        top = {100: 500, 500: 1000}[size]
        values = tuple(
            random.Random(size + top).sample(range(1, top + 1), size)
        )
        result.append(
            Case(
                f'adaptive: {size} integers from 1 to {top}, fewer than'
                f' {limit} operations',
                values,
                'default',
                limit=limit,
            )
        )
        # Force every strategy at benchmark sizes, without imposing the
        # adaptive thresholds on the explicitly required quadratic baseline.
        for strategy in ('simple', 'medium', 'complex', 'adaptive'):
            values = tuple(
                random.Random(73).sample(range(-1000000, 1000000), size)
            )
            result.append(
                Case(
                    f'{strategy}: sorts {size} integers',
                    values,
                    strategy,
                    limit=limit if strategy == 'adaptive' else None,
                )
            )
        # "The smallest list possible": an already sorted stack prints nothing,
        # whatever strategy is forced and however large the input is.
        for strategy in STRATEGIES:
            result.append(
                Case(
                    f'{strategy}: {size} already sorted integers, no'
                    ' operations',
                    tuple(range(-size // 2, size - size // 2)),
                    strategy,
                )
            )
    return result


INVALID = [
    ('non-integer token', ('0', 'one', '2')),
    ('empty argument', ('', '1')),
    ('sign without digits', ('+',)),
    ('negative sign without digits', ('-',)),
    ('decimal fraction', ('1.5',)),
    ('numeric prefix followed by junk', ('12x',)),
    ('two signs', ('--1',)),
    ('duplicate integers', ('3', '2', '3')),
    ('duplicate numeric spellings', ('1', '+01')),
    ('duplicate signed zero', ('0', '-0')),
    ('above INT_MAX', ('2147483648',)),
    ('below INT_MIN', ('-2147483649',)),
    ('very large integer', ('9' * 80,)),
    ('2^32, zero after 32-bit wrap', ('4294967296',)),
    ('-2^32 - 1, -1 after 32-bit wrap', ('-4294967297',)),
    ('2^63, past the long range', ('9223372036854775808',)),
    ('-2^63 - 1, past the long range', ('-9223372036854775809',)),
    ('unknown option, not an integer', ('--fast', '1', '2')),
    ('error after valid values', ('3', '1', '2', 'bad')),
]

# Only one algorithm selector is allowed (maintainer, 2026-12-10).
CONFLICTING = [
    ('two algorithm selectors', ('--simple', '--complex', '3', '2', '1')),
    (
        'two algorithm selectors after --bench',
        ('--bench', '--medium', '--adaptive', '3', '2', '1'),
    ),
    ('repeated algorithm selector', ('--simple', '--simple', '3', '2', '1')),
]


def conflicting(strategy: str,
                bonus: bool) -> list[tuple[str, tuple[str, ...]]]:
    """Return the conflicting-selector inputs run under one selector."""
    return CONFLICTING if strategy == 'default' and not bonus else []


def checker_cases() -> list[tuple[str, tuple[int, ...], str, str, str]]:
    """Return the checker cases: description, values, operations and
    outputs.
    """
    result = [
        ('no arguments', (), '', '', ''),
        ('already sorted', (1, 2, 3), '', 'OK\n', ''),
        ('unsorted at EOF', (2, 1), '', 'KO\n', ''),
        ('single value', (0,), '', 'OK\n', ''),
        (
            'subject successful sequence',
            (3, 2, 1, 0),
            'rra\npb\nsa\nrra\npa\n',
            'OK\n',
            '',
        ),
        (
            'subject incomplete sequence',
            (3, 2, 1, 0),
            'sa\nrra\npb\n',
            'KO\n',
            '',
        ),
        ('stack b must end empty', (1,), 'pb\n', 'KO\n', ''),
        ('0 1 2 without instructions', (0, 1, 2), '', 'OK\n', ''),
        (
            'ten values after sa, pb, rrr',
            (0, 9, 1, 8, 2, 7, 3, 6, 4, 5),
            'sa\npb\nrrr\n',
            'KO\n',
            '',
        ),
        (
            'five values sorted by pb, ra, pb, ra, sa, ra, pa, pa',
            (0, 9, 1, 8, 2),
            'pb\nra\npb\nra\nsa\nra\npa\npa\n',
            'OK\n',
            '',
        ),
    ]
    # Empty/singleton stacks are no-ops; combined instructions must still
    # affect the nonempty stack. Finish each transition with a known sorting
    # suffix.
    for op in ('sa', 'sb', 'ss', 'pa', 'ra', 'rb', 'rr', 'rra', 'rrb', 'rrr'):
        result.append(
            (f'{op} on a singleton/empty b', (7,), op + '\n', 'OK\n', '')
        )
    from .model import apply
    rng = random.Random(421208)
    from .model import OPERATIONS
    for index in range(40):
        values = tuple(rng.sample(range(-30, 31), rng.randint(1, 8)))
        a: list[int] = list(values)
        b: list[int] = []
        ops = [rng.choice(OPERATIONS) for _ in range(25)]
        for op in ops:
            apply(a, b, op)
        while b:
            ops.append('pa')
            apply(a, b, 'pa')
        # Independent selection-sort suffix exercises nontrivial intermediate
        # b.
        while a:
            steps = a.index(min(a))
            for _ in range(steps):
                ops.append('ra')
                apply(a, b, 'ra')
            ops.append('pb')
            apply(a, b, 'pb')
        while b:
            ops.append('pa')
            apply(a, b, 'pa')
        result.append((
            f'operation transitions and restoration, seed case {index + 1}',
            values,
            ''.join(op + '\n' for op in ops),
            'OK\n',
            '',
        ))
        result.append((f'nonempty b after seed case {index + 1}', values,
                       ''.join(op + '\n' for op in ops) + 'pb\n', 'KO\n', ''))
    # A 500-value push_swap stream piped into the checker: thousands of lines.
    for size in (100, 500):
        values = tuple(
            random.Random(size).sample(range(-100000, 100000), size)
        )
        ops = long_stream(values)
        stream = ''.join(op + '\n' for op in ops)
        result.append(
            (
                f'{size} values, {len(ops)} instructions sorting them',
                values,
                stream,
                'OK\n',
                '',
            )
        )
        result.append(
            (
                f'{size} values, the same instructions without the last pa',
                values,
                ''.join(op + '\n' for op in ops[:-1]),
                'KO\n',
                '',
            )
        )
    for text in ('bad\n', 'sa', '\n', 'sa \n', ' sa\n', 'SA\n', 'sa\r\n',
                 'sa\n\n', 'pa\0\n', 'ra\nunknown\n'):
        result.append(
            (
                f'reject malformed operation {text!r}',
                (2, 1),
                text,
                '',
                'Error\n',
            )
        )
    return result


def long_stream(values: Sequence[int]) -> list[str]:
    """A correct, deliberately long sequence: shortest-direction selection
    sort."""
    from .model import apply
    a: list[int] = list(values)
    b: list[int] = []
    ops: list[str] = []
    while a:
        index = a.index(min(a))
        op = 'ra' if index <= len(a) // 2 else 'rra'
        for _ in range(index if op == 'ra' else len(a) - index):
            ops.append(op)
            apply(a, b, op)
        ops.append('pb')
        apply(a, b, 'pb')
    while b:
        ops.append('pa')
        apply(a, b, 'pa')
    return ops
