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


def args_desc(params: list[str]) -> str:
    """Describe the arguments of a case."""
    if not params:
        return "(no args)"
    return "[" + ", ".join(display_str(p) for p in params) + "]"


def run_C06_ex02(student_file: str) -> bool:
    """Grade ex02, ft_rev_params.c."""
    exe_path = "./rev_params"

    if not compile_source([student_file], exe_path):
        return False

    print_command_execution(exe_path)

    test_cases = [
        [],
        ["test1", "test2", "test3"],
        ["hello"],
        ["hello world", "foo"],
        ["", "b"],
        ["a", "a", "b"],
    ]

    passed_count = 0
    total_count = len(test_cases)

    for i, params in enumerate(test_cases, 1):
        expected = "".join(p + "\n" for p in reversed(params))
        actual, err, code = run_test_case(exe_path, input_data="", args=params)
        desc = f"ft_rev_params(argv={args_desc(params)})"

        if actual == expected:
            print_test_pass(i, f"{desc}: output as expected")
            passed_count += 1
        else:
            print_test_fail(
                i,
                f"{desc}: output not as expected",
                expected=expected,
                actual=actual,
            )

    print_exercise_result("ex02/ft_rev_params.c", passed_count, total_count)

    if os.path.exists(exe_path):
        os.remove(exe_path)

    return passed_count == total_count
