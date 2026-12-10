"""Oracle for shell01 ex08 (add_chelou).

The three bases:

    FT_NBR1  is written in base  '\\"?!
    FT_NBR2  is written in base  mrdoc
    the sum is printed in base   gtaio luSnemf   (note: the 6th digit is a
    space)

test_ex08.py checks two known answers against these bases at grading time
(FT_NBR1=\\'?"\\"'\\ + FT_NBR2=rcrdmddd -> "Salut"), so a bad edit to this file
fails loudly instead of silently mis-grading.

Computing the expected answer rather than hardcoding it follows
tests/rush02/numbers.py.
"""

from typing import Optional

BASE_NBR1 = "'\\\"?!"
BASE_NBR2 = "mrdoc"
BASE_OUT = "gtaio luSnemf"


def is_valid(value: str, base: str) -> bool:
    """Whether value is a number written in base."""
    # An empty string has no digits at all, so it isn't a number in any base.
    if not value:
        return False
    return all(c in base for c in value)


def to_int(value: str, base: str) -> int:
    """Return the value of a number written in base."""
    n = 0
    for c in value:
        n = n * len(base) + base.index(c)
    return n


def to_base(n: int, base: str) -> str:
    """Return n written in base."""
    if n == 0:
        return base[0]
    digits = []
    while n:
        digits.append(base[n % len(base)])
        n //= len(base)
    return "".join(reversed(digits))


def expected_output(nbr1: str, nbr2: str) -> Optional[str]:
    """The line add_chelou.sh should print, or None if the input is invalid.

    Returning None models "no defined output for this input", which
    the test treats as 'anything but a plausible number' rather than pinning an
    exact string - the subject never specifies an error message.
    """
    if not is_valid(nbr1, BASE_NBR1) or not is_valid(nbr2, BASE_NBR2):
        return None
    return to_base(to_int(nbr1, BASE_NBR1) + to_int(nbr2, BASE_NBR2), BASE_OUT)
