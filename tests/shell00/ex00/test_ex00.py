from tests.case_kit import expected_check_factory
from utils.runner import run_test_case
from utils.ui import display_str
from utils.result_lines import print_exercise_result


def run_shell00_ex00(student_file: str) -> bool:
    """Grade ex00, z."""
    counter = [0, 0]
    check = expected_check_factory(counter)

    # The timeout matters here specifically, not just as a generic safety
    # net: a FIFO with no active companion writer is a real, valid solution
    # technique for this exercise, and `cat` on one blocks forever with no
    # writer attached (the same risk the allowed-function and norminette
    # checks guard against, hit here for real).
    actual, err, code = run_test_case("cat", args=[student_file], timeout=5)

    if err == "TIMEOUT":
        check(
            False,
            "`cat z` completing within 5s (it may depend on a companion "
            "process that isn't running in this environment)",
        )
    else:
        check(
            actual == "Z\n",
            f"`cat z` output {display_str(actual)}",
            expected="Z\n",
            actual=actual,
        )

    passed, i = counter

    print_exercise_result(student_file, passed, i)
    return passed == i
