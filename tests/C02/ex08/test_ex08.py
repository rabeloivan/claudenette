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


def expected_lowcase(s: str) -> str:
    """Return s with its ASCII letters lowercased."""
    result = []
    for c in s:
        if "A" <= c <= "Z":
            result.append(chr(ord(c) + 32))
        else:
            result.append(c)
    return "".join(result)


def run_C02_ex08(student_file: str) -> bool:
    """Grade ex08, ft_strlowcase.c."""
    test_dir = os.path.dirname(os.path.abspath(__file__))
    harness_path = os.path.join(test_dir, "ex08_harness.c")
    exe_path = "./strlowcase"

    if not compile_source([student_file, harness_path], exe_path):
        return False

    print_command_execution(exe_path)

    test_cases = [
        "",
        "HELLO",
        "hello",
        "Hello World",
        "HELLO123!",
        "MiXeD cAsE",
        "A" * 400,
    ]
    test_cases = extend_cases("C02", "ex08", test_cases)

    passed_count = 0
    total_count = len(test_cases)

    for i, s in enumerate(test_cases, 1):
        expected = expected_lowcase(s)
        actual, err, code = run_test_case(exe_path, input_data=s)
        desc = f"ft_strlowcase(str={display_str(s)})"

        marker = actual[0] if actual else ""
        content = actual[1:]
        ptr_ok = marker == "1"

        if ptr_ok and content == expected:
            print_test_pass(
                i,
                f"{desc}: return value and content {display_str(content)} as"
                " expected",
            )
            passed_count += 1
        elif not ptr_ok:
            print_test_fail(
                i, f"{desc}: did not return str (return value mismatch)"
            )
        else:
            print_test_fail(
                i,
                f"{desc}: content not as expected",
                expected=expected,
                actual=content,
            )

    print_exercise_result("ex08/ft_strlowcase.c", passed_count, total_count)

    if os.path.exists(exe_path):
        os.remove(exe_path)

    return passed_count == total_count
