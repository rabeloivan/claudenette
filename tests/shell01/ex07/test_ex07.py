import os

from tests.case_kit import expected_check_factory
from utils.result_lines import print_exercise_result

from ...shell_utils import run_sh


def _expected_r_dwssap(passwd_text: str, line1: int, line2: int) -> str:
    """Return r_dwssap.sh's expected output for lines line1 to line2."""
    # Verified character-by-character against the subject's own worked
    # example ("for lines 7 to 15"): reversed login names like
    # "sorebrek_brk_" decode back to real account names ("_krb_kerberos"),
    # and the shown order is descending-alphabetical on the *reversed*
    # strings themselves, confirming FT_LINE1/FT_LINE2 are a 1-indexed
    # inclusive *positional* slice of the sorted list, not a value filter.
    lines = passwd_text.splitlines()
    non_comment = [line for line in lines if not line.startswith("#")]
    every_other = non_comment[1::2]
    logins = [line.split(":")[0] for line in every_other]
    reversed_logins = [login[::-1] for login in logins]
    sorted_desc = sorted(reversed_logins, reverse=True)
    selected = sorted_desc[line1 - 1:line2]
    return ", ".join(selected) + "."


def run_shell01_ex07(student_file: str) -> bool:
    """Grade ex07, r_dwssap.sh."""
    counter = [0, 0]
    check = expected_check_factory(counter, quote=True)

    with open("/etc/passwd", "r") as f:
        passwd_text = f.read()

    # Two different ranges - not just the subject's own "7 to 15" example -
    # to confirm the positional-slice logic generalizes rather than being
    # coincidentally right for one range.
    for line1, line2 in [(7, 15), (1, 5), (20, 20)]:
        expected = _expected_r_dwssap(passwd_text, line1, line2)
        env = {**os.environ, "FT_LINE1": str(line1), "FT_LINE2": str(line2)}
        actual, err, code = run_sh(student_file, env=env)
        actual_stripped = actual.rstrip("\n")
        check(
            actual_stripped == expected,
            f"FT_LINE1={line1} FT_LINE2={line2}: output",
            expected=expected,
            actual=actual_stripped,
            show_value=actual_stripped,
        )

    passed, i = counter

    print_exercise_result(student_file, passed, i)
    return passed == i
