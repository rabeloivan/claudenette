import hashlib
import os
from typing import Optional

from utils.ui import print_command_execution, print_test_fail, print_test_pass
from utils.result_lines import print_exercise_result

# a.txt and sw.diff are 42's own resources for this exercise and are not
# shipped. The expected b is known by the SHA-256 of each of its lines
# (computed once from them), so b is graded line by line without publishing
# either file. When the two files sit in RESOURCE_DIR (a developer copy), the
# expected text is shown too.
RESOURCE_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "resources"
)
A_PATH = os.path.join(RESOURCE_DIR, "a.txt")
DIFF_PATH = os.path.join(RESOURCE_DIR, "sw.diff")
EXPECTED_LINE_HASHES = (
    "41827d2a613a12fc",
    "81bbbd461a414b31",
    "28439787ce091d24",
    "e3b0c44298fc1c14",
    "e3b0c44298fc1c14",
    "2aac481574805244",
    "a80562008aa8bf7d",
    "e3b0c44298fc1c14",
    "e3b0c44298fc1c14",
    "e3b0c44298fc1c14",
    "e3b0c44298fc1c14",
    "e3b0c44298fc1c14",
)


def line_hash(line: str) -> str:
    """Return a short hash of a line."""
    return hashlib.sha256(line.encode("latin-1", "replace")).hexdigest()[:16]


def expected_text() -> Optional[list[str]]:
    """The expected lines when 42's resources are present, else None."""
    try:
        with open(A_PATH, newline="") as fh:
            a_lines = fh.read().split("\n")
        with open(DIFF_PATH, newline="") as fh:
            diff_lines = fh.read().split("\n")
    except OSError:
        return None
    lines = apply_normal_diff(a_lines, diff_lines)
    return (
        lines
        if [line_hash(line) for line in lines] == list(EXPECTED_LINE_HASHES)
        else None
    )


def apply_normal_diff(a_lines: list[str], diff_lines: list[str]) -> list[str]:
    """Rebuild `b` from `a` and a normal-format (not unified) diff.

    Implemented here rather than shelling out to patch(1) so the exercise has
    no tool dependency beyond what the grader already requires - and so the
    result is deterministic rather than subject to patch's fuzz/offset
    heuristics.

    Normal diff commands, all 1-indexed and referring to the ORIGINAL file on
    the left of the letter and the NEW file on the right:
        <r>a<r>   append the following '>' lines after that line of a
        <r>d<r>   delete those lines of a
        <r>c<r>   replace those lines of a with the following '>' lines
    where <r> is either `N` or `N,M`.
    """
    def parse_range(text: str) -> tuple[int, int]:
        """Parse a line range of a normal diff."""
        if "," in text:
            start, end = text.split(",", 1)
            return int(start), int(end)
        n = int(text)
        return n, n

    edits = []
    i = 0
    while i < len(diff_lines):
        line = diff_lines[i]
        op_at = None
        for k, ch in enumerate(line):
            if ch in "acd":
                op_at = k
                break
        if op_at is None or not line[:op_at]:
            i += 1
            continue

        op = line[op_at]
        a_start, a_end = parse_range(line[:op_at])
        i += 1

        added = []
        while i < len(diff_lines):
            nxt = diff_lines[i]
            if nxt.startswith("< ") or nxt == "<":
                i += 1
            elif nxt == "---":
                i += 1
            elif nxt.startswith("> "):
                added.append(nxt[2:])
                i += 1
            elif nxt == ">":
                added.append("")
                i += 1
            else:
                break
        edits.append((op, a_start, a_end, added))

    # Apply back-to-front so earlier edits don't shift later line numbers.
    out = list(a_lines)
    for op, a_start, a_end, added in reversed(edits):
        if op == "a":
            out[a_start:a_start] = added
        elif op == "d":
            del out[a_start - 1:a_end]
        elif op == "c":
            out[a_start - 1:a_end] = added
    return out


def run_shell00_ex07(student_file: str) -> bool:
    """Grade ex07, b."""
    expected = expected_text()
    count = len(EXPECTED_LINE_HASHES)

    print_command_execution(
        "diff a b  (compared against the subject's sw.diff)"
    )

    with open(student_file, newline="", encoding="latin-1") as fh:
        actual = fh.read().split("\n")

    passed = 0
    total = 2

    # 1. Line count. Reported separately because "your file has 9 lines, it
    #    should have 11" is far more actionable than the first differing line
    #    when a whole block is missing.
    if len(actual) == count:
        print_test_pass(1, f"b has {count} lines as expected")
        passed += 1
    else:
        print_test_fail(
            1,
            "b does not have the expected number of lines",
            expected=f"{count} lines",
            actual=f"{len(actual)} lines",
        )

    # 2. Content, first difference reported precisely. Trailing whitespace
    #    matters here: sw.diff's second replacement line genuinely ends in a
    #    space, and `diff a b` would not match without it.
    first_bad = next(
        (
            n
            for n, (want, got) in enumerate(
                zip(EXPECTED_LINE_HASHES, actual), 1
            )
            if want != line_hash(got)
        ),
        None,
    )

    if first_bad is None and len(actual) == count:
        print_test_pass(
            2, "b matches the file sw.diff describes, byte for byte"
        )
        passed += 1
    elif first_bad is None:
        print_test_fail(
            2,
            "b matches as far as it goes but is the wrong length",
            expected=f"{count} lines",
            actual=f"{len(actual)} lines",
        )
    else:
        print_test_fail(
            2,
            "b differs from what sw.diff describes, first at line"
            f" {first_bad}",
            expected=(
                expected[first_bad - 1]
                if expected is not None
                else (
                    f"line {first_bad} of the b that sw.diff describes "
                    "(diff a b with the subject's files shows it)"
                )
            ),
            actual=actual[first_bad - 1],
        )

    print_exercise_result("ex07/b", passed, total)
    return passed == total
