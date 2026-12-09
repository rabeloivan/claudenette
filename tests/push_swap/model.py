"""Independent Push_swap machine: the first argument is the top of stack a."""
from collections import Counter
from fractions import Fraction
from typing import Iterable, Sequence

OPERATIONS = (
    'sa',
    'sb',
    'ss',
    'pa',
    'pb',
    'ra',
    'rb',
    'rr',
    'rra',
    'rrb',
    'rrr',
)


def apply(a: list[int], b: list[int], operation: str) -> None:
    """Apply one push_swap operation to the stacks."""
    def swap(stack: list[int]) -> None:
        """Swap the top two elements of a stack."""
        if len(stack) >= 2:
            stack[0], stack[1] = stack[1], stack[0]

    def rotate(stack: list[int], reverse: bool = False) -> None:
        """Rotate a stack up, or down when reverse."""
        if len(stack) > 1:
            if reverse:
                stack.insert(0, stack.pop())
            else:
                stack.append(stack.pop(0))

    if operation in ('sa', 'ss'):
        swap(a)
    if operation in ('sb', 'ss'):
        swap(b)
    if operation == 'pa' and b:
        a.insert(0, b.pop(0))
    if operation == 'pb' and a:
        b.insert(0, a.pop(0))
    if operation in ('ra', 'rr'):
        rotate(a)
    if operation in ('rb', 'rr'):
        rotate(b)
    if operation in ('rra', 'rrr'):
        rotate(a, True)
    if operation in ('rrb', 'rrr'):
        rotate(b, True)
    if operation not in OPERATIONS:
        raise ValueError(f'unknown operation {operation!r}')


def replay(
    values: Iterable[int], stream: str
) -> tuple[list[int], list[int], Counter[str]]:
    """Reject malformed streams before replay; preserve trailing LF
    semantics."""
    a: list[int] = list(values)
    b: list[int] = []
    if stream and not stream.endswith('\n'):
        raise ValueError('last operation is missing its newline')
    operations = stream[:-1].split('\n') if stream else []
    for index, operation in enumerate(operations, 1):
        if operation not in OPERATIONS:
            raise ValueError(
                f'operation {index}: invalid instruction {operation!r}'
            )
        apply(a, b, operation)
    return a, b, Counter(operations)


def disorder(values: Sequence[int]) -> Fraction:
    """Return the share of out-of-order pairs in values."""
    pairs = len(values) * (len(values) - 1) // 2
    mistakes = sum(a > b for i, a in enumerate(values) for b in values[i + 1:])
    return Fraction(mistakes, pairs) if pairs else Fraction(0)


def regime(values: Sequence[int]) -> str:
    """Return the disorder regime: simple, medium or complex."""
    value = disorder(values)
    return (
        'simple'
        if value < Fraction(1, 5)
        else 'medium' if value < Fraction(1, 2) else 'complex'
    )
