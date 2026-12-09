"""Peer-review hint about the four strategies: a note only, never a verdict.

The subject requires four distinct algorithms (simple O(n^2), medium O(n*sqrt
n), complex O(n log n), adaptive) without a way to measure the difference. A
finite measurement cannot prove a complexity class, and two legitimate
strategies may agree on some input, so these observations are printed as notes
(maintainer decision, 2026-11-28) and never change a case or the score.

Operation growth from 100 to 500 values was measured and rejected as a hint:
the control's O(n*sqrt n) chunk sort grows 8.67x, the O(n log n)/O(n*sqrt n)
midpoint is 8.69x, and a legitimate greedy "complex" sort grows about 9x. Only
identical operation streams across selectors are reported.
"""
from pathlib import Path
import random

from utils.runner import run_test_case

NOTES: list[str] = []
SIZES = (100, 500)


def _values(size: int) -> tuple[int, ...]:
    """Return the stack of a given size the strategy cases use."""
    # The same stacks the forced-strategy cases use (seed 73).
    return tuple(random.Random(73).sample(range(-1000000, 1000000), size))


def collect(binary: Path) -> list[str]:
    """Record notes for one push_swap binary; return them."""
    NOTES.clear()
    streams: dict[tuple[str, int], str] = {}
    for strategy in ('simple', 'medium', 'complex'):
        for size in SIZES:
            output, _, code = run_test_case(
                str(binary),
                args=['--' + strategy, *map(str, _values(size))],
                cwd=binary.parent,
                timeout=15,
            )
            if code != 0:
                return NOTES  # the graded cases already report the failure
            streams[strategy, size] = output
    for first, second in (
        ('simple', 'medium'),
        ('simple', 'complex'),
        ('medium', 'complex'),
    ):
        if all(
            streams[first, size] == streams[second, size] for size in SIZES
        ):
            NOTES.append(
                f'--{first} and --{second} printed identical operations for'
                ' 100 and 500 values; the subject requires a distinct'
                ' algorithm for each strategy.'
            )
    return NOTES
