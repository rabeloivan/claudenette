from tests.piscine_inputs import extend_cases
import os

from utils.compiler import compile_source
from utils.runner import run_test_case
from utils.ui import (
    display_str,
    print_command_execution,
    print_test_fail,
    print_test_pass,
)
from utils.result_lines import print_exercise_result


def expected_is_alpha(s: str) -> int:
    """Return 1 when s holds only letters (or is empty), else 0."""
    if len(s) == 0:
        return 1
    for c in s:
        if not (("a" <= c <= "z") or ("A" <= c <= "Z")):
            return 0
    return 1


def run_C02_ex02(student_file: str) -> bool:
    """Grade ex02, ft_str_is_alpha.c."""
    test_dir = os.path.dirname(os.path.abspath(__file__))
    harness_path = os.path.join(test_dir, "ex02_harness.c")
    exe_path = "./str_is_alpha"

    if not compile_source([student_file, harness_path], exe_path):
        return False

    print_command_execution(exe_path)

    test_cases = [
        "",
        "hello",
        "HELLO",
        "HelloWorld",
        "hello world",
        "hello1",
        "1hello",
        "hell1o",
        "!",
        " ",
        "\n",
        "\t",
        "a" * 2000,
    ]
    test_cases = extend_cases("C02", "ex02", test_cases)

    passed_count = 0
    total_count = len(test_cases)

    for i, s in enumerate(test_cases, 1):
        expected = expected_is_alpha(s)
        actual, err, code = run_test_case(exe_path, input_data=s)
        desc = f"ft_str_is_alpha(str={display_str(s)})"

        try:
            actual_val = int(actual)
        except ValueError:
            actual_val = None

        if actual_val == expected:
            print_test_pass(i, f"{desc}: returned {actual_val} as expected")
            passed_count += 1
        else:
            print_test_fail(
                i,
                f"{desc}: returned value not as expected",
                expected=expected,
                actual=actual,
            )

    print_exercise_result("ex02/ft_str_is_alpha.c", passed_count, total_count)

    if os.path.exists(exe_path):
        os.remove(exe_path)

    return passed_count == total_count
