import os
import tempfile

from tests.case_kit import expected_check_factory
from utils.runner import run_test_case
from utils.ui import display_str, print_command_execution, print_test_fail
from utils.result_lines import print_exercise_result

from ..build_utils import (
    build_via_makefile,
    check_all_c_files,
    check_makefile_rules,
    cleanup_build,
)
from ...make_utils import scratch_exercise

BINARY = "ft_display_file"


def run_C10_ex00(student_file: str) -> bool:
    """Grade ex00, Makefile."""
    # Build in a copy of the exercise, as Libft and ft_printf do.
    with scratch_exercise(student_file) as copied:
        return _run_C10_ex00(copied)


def _run_C10_ex00(student_file: str) -> bool:
    """Grade ex00 from the scratch copy of the student's directory."""
    student_dir = os.path.dirname(student_file)

    checks_ok = check_all_c_files(
        student_dir, ["close", "open", "read", "write"]
    )

    build_result, binary_path = build_via_makefile(student_dir, BINARY)
    if not os.path.exists(binary_path):
        print_test_fail(
            1,
            f"`make` did not produce {BINARY} "
            f"(stderr: {display_str(build_result.stderr)})",
        )
        print_exercise_result("ex00/display_file", 0, 1)
        cleanup_build(student_dir, BINARY)
        return False

    print_command_execution(binary_path)

    counter = [0, 0]
    check = expected_check_factory(counter, quote=True)

    actual, err, code = run_test_case(binary_path, input_data="", args=[])
    check(
        err == "File name missing.\n",
        "no arguments: stderr",
        expected="File name missing.\n",
        actual=err,
        show_value=err,
    )

    actual, err, code = run_test_case(
        binary_path, input_data="", args=["a", "b"]
    )
    check(
        err == "Too many arguments.\n",
        "two arguments: stderr",
        expected="Too many arguments.\n",
        actual=err,
        show_value=err,
    )

    actual, err, code = run_test_case(
        binary_path,
        input_data="",
        args=["/nonexistent/path/claudenette_test.txt"],
    )
    check(
        err == "Cannot read file.\n",
        "nonexistent file: stderr",
        expected="Cannot read file.\n",
        actual=err,
        show_value=err,
    )

    # A directory opens but cannot be read (read() fails with EISDIR on Linux
    # and macOS), which is what "Cannot read file." is for.
    with tempfile.TemporaryDirectory() as tmpdir:
        actual, err, code = run_test_case(
            binary_path, input_data="", args=[tmpdir]
        )
    check(
        actual == "" and err == "Cannot read file.\n",
        "a directory as the file: stderr",
        expected="Cannot read file.\n",
        actual=err,
        show_value=err,
    )

    contents = [
        b"hello world\n",
        b"",
        bytes(range(256)) * 4,
        ("x" * 50000).encode(),
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        for i, content in enumerate(contents):
            path = os.path.join(tmpdir, f"file{i}.txt")
            with open(path, "wb") as f:
                f.write(content)

            actual, err, code = run_test_case(
                binary_path, input_data="", args=[path]
            )
            expected = content.decode("latin-1")
            check(
                actual == expected,
                f"a {len(content)}-byte file's content on stdout",
                expected=expected,
                actual=actual,
                show_value=actual,
            )

    # The subject requires a Makefile with all/clean/fclean, but everything
    # above only ever invoked the default target - see check_makefile_rules.
    # Run last: it ends on fclean, which removes the binary the cases needed.
    for rule_ok, rule_desc, rule_exp, rule_act in check_makefile_rules(
        student_dir, BINARY
    ):
        check(rule_ok, rule_desc, expected=rule_exp, actual=rule_act)

    passed_count, total_count = counter

    print_exercise_result("ex00/display_file", passed_count, total_count)

    cleanup_build(student_dir, BINARY)

    return passed_count == total_count and checks_ok
