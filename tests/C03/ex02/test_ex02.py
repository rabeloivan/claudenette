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

DUMP_LEN = 512


def expected_dump(dest_initial: str, src: str) -> str:
    """Return the expected destination buffer after ft_strcat."""
    result = dest_initial + src + "\x00"
    return result + "\xff" * (DUMP_LEN - len(result))


def run_C03_ex02(student_file: str) -> bool:
    """Grade ex02, ft_strcat.c."""
    test_dir = os.path.dirname(os.path.abspath(__file__))
    harness_path = os.path.join(test_dir, "ex02_harness.c")
    exe_path = "./strcat"

    if not compile_source([student_file, harness_path], exe_path):
        return False

    print_command_execution(exe_path)

    test_cases = [
        ("Hello, ", "World!"),
        ("", "abc"),
        ("abc", ""),
        ("", ""),
        ("Hi", " there, how are you?"),
        ("start-", "x" * 300),
    ]
    test_cases = extend_cases("C03", "ex02", test_cases)

    passed_count = 0
    total_count = len(test_cases)

    for i, (dest_initial, src) in enumerate(test_cases, 1):
        expected = expected_dump(dest_initial, src)
        input_str = f"{len(dest_initial)}\n{dest_initial}{src}"
        actual, err, code = run_test_case(exe_path, input_data=input_str)
        desc = (
            f"ft_strcat(dest={display_str(dest_initial)},"
            f" src={display_str(src)})"
        )

        marker = actual[0] if actual else ""
        dump = actual[1:]
        ptr_ok = marker == "1"

        if ptr_ok and dump == expected:
            print_test_pass(i, f"{desc}: return value and append as expected")
            passed_count += 1
        elif not ptr_ok:
            print_test_fail(
                i, f"{desc}: did not return dest (return value mismatch)"
            )
        else:
            print_test_fail(
                i,
                f"{desc}: content not as expected",
                expected=expected,
                actual=dump,
            )

    print_exercise_result("ex02/ft_strcat.c", passed_count, total_count)

    if os.path.exists(exe_path):
        os.remove(exe_path)

    return passed_count == total_count
