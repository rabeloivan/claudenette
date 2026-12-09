from typing import Any

from ..harness_runner import run_harness_cases, run_allocation_cases

FUNCTION = "ft_strmapi"

CASES = [
    ("hello world", "a plain lowercase string"),
    ("HELLO", "an already uppercase string"),
    ("", "the empty string"),
    ("a1b2c3", "letters interleaved with digits"),
    ("abcdefghij", "a longer run, so an off-by-one in the index shows"),
]


def _mapped(text: str) -> Any:
    """Return text with even indices uppercased and odd ones lowercased."""
    # f uppercases at even indices and lowercases at odd ones, so the expected
    # value depends on the index as well as the character.
    out = []
    for i, c in enumerate(text):
        if i % 2 == 0:
            out.append(c.upper() if "a" <= c <= "z" else c)
        else:
            out.append(c.lower() if "A" <= c <= "Z" else c)
    return "".join(out)


def run_libft_ft_strmapi(student_file: str) -> bool:
    """Grade ft_strmapi: its harness cases, then its allocation failures."""
    cases = [
        ([text], None, _mapped(text), "ft_strmapi over %s" % description)
        for text, description in CASES
    ]
    behavior_ok = run_harness_cases(
        student_file, FUNCTION, FUNCTION, cases, with_free_tracker=True
    )
    allocation_ok = run_allocation_cases(student_file, FUNCTION)
    return behavior_ok and allocation_ok
