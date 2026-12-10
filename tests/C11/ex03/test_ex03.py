import os
from typing import Any

from utils.compiler import compile_source
from utils.runner import run_test_case
from utils.ui import print_command_execution, print_test_fail, print_test_pass
from utils.result_lines import print_exercise_result


def has_digit(s: str) -> bool:
    """Whether s contains a digit."""
    return any(c.isdigit() for c in s)


def run_C11_ex03(student_file: str) -> bool:
    """Grade ex03, ft_count_if.c."""
    test_dir = os.path.dirname(os.path.abspath(__file__))
    harness_path = os.path.join(test_dir, "ex03_harness.c")
    exe_path = "./count_if"

    if not compile_source([student_file, harness_path], exe_path):
        return False

    print_command_execution(exe_path)

    test_cases: list[Any] = [
        ["hello", "world", "foo"],
        ["hello", "wor1d", "foo"],
        ["4", "2"],
        ["abc"],
        [],
        ["a", "b1", "c", "d2", "e5"],
    ]

    # Count all nonzero predicate results, including negative values.
    test_cases = [(tab, truth) for truth in (1, -7, 42) for tab in test_cases]
    passed_count = 0
    total_count = len(test_cases)

    for i, (tab, truth) in enumerate(test_cases, 1):
        expected = sum(1 for s in tab if has_digit(s))
        input_str = f"{len(tab)}\n" + "\n".join(tab)
        actual, err, code = run_test_case(
            exe_path, input_data=input_str, args=[str(truth)]
        )
        desc = (
            f"ft_count_if(tab={tab}, length={len(tab)}, f=has_digit,"
            f" true={truth})"
        )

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
                f"{desc}: return value not as expected",
                expected=expected,
                actual=actual,
            )

    print_exercise_result("ex03/ft_count_if.c", passed_count, total_count)

    if os.path.exists(exe_path):
        os.remove(exe_path)

    return passed_count == total_count
