from typing import Any

from ..harness_runner import run_harness_cases

FUNCTION = "ft_isprint"


def _expected(start: int, end: Any) -> Any:
    """Return the expected 1/0 classification of every int from start to
    end.
    """
    # space through '~'. 127 (DEL) is the off-by-one that a
    #   `c <= 127` bound gets wrong, and it is inside this range.
    #
    # The subject requires exactly 1 or 0 rather than any non-zero value, so
    # the harness prints the returned int itself and substitutes '?' for
    # anything else - which never matches the string built here.
    return "".join(
        "1" if 32 <= c <= 126 else "0" for c in range(start, end + 1)
    )


def run_libft_ft_isprint(student_file: str) -> bool:
    """Grade ft_isprint through its harness cases."""
    cases = [
        (
            ["0", "127"],
            None,
            _expected(0, 127),
            "every code point 0..127 classified",
        ),
        # The rest of the domain ctype(3) gives these functions: "an unsigned
        # char or the value of EOF". Nothing past 127 is a letter, digit or
        # printable in the C locale, and EOF is none of them - where a lookup
        # table indexed by c, or a bound on one side only, goes wrong.
        (
            ["-1", "255"],
            None,
            _expected(-1, 255),
            "EOF and 128..255 classified as nothing",
        ),
    ]
    return run_harness_cases(student_file, FUNCTION, FUNCTION, cases)
