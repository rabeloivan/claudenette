import os

from tests.case_kit import expected_check_factory
from utils.ui import display_str
from utils.result_lines import print_exercise_result

# The exact filename from the subject, transcribed character-by-character
# (join, not a literal, to avoid any Python-string-escaping ambiguity):
# " \ ? $ * ' M a R V i N ' * $ ? \ "
FILENAME = "".join(
    [
        '"',
        "\\",
        "?",
        "$",
        "*",
        "'",
        "M",
        "a",
        "R",
        "V",
        "i",
        "N",
        "'",
        "*",
        "$",
        "?",
        "\\",
        '"',
    ]
)


def run_shell01_ex05(student_file: str) -> bool:
    """Grade ex05, the file with the subject's unusual name."""
    # student_file is the full path (main.py's mapping key is "ex05/" +
    # FILENAME directly, same convention as every other exercise) - Python
    # dict keys/os.path calls handle the unusual characters natively, no
    # special-casing needed anywhere.
    counter = [0, 0]
    check = expected_check_factory(counter)

    exists = os.path.exists(student_file) and not os.path.isdir(student_file)
    check(exists, f"a file named exactly {display_str(FILENAME)} exists")

    if exists:
        with open(student_file, "rb") as f:
            content = f.read()
        # "Create a file containing only '42', and nothing else" - read
        # literally as exactly those 2 bytes, no trailing newline. A
        # judgment call (the subject never mentions a newline either way),
        # documented rather than silently assumed.
        check(
            content == b"42",
            "content (exactly '42' and nothing else)",
            expected="42",
            actual=content.decode("latin-1"),
        )

    passed, i = counter

    print_exercise_result(student_file, passed, i)
    return passed == i
