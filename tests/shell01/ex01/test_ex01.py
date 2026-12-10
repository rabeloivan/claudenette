import os
import subprocess

from tests.case_kit import expected_check_factory
from utils.result_lines import print_exercise_result

from ...shell_utils import run_sh

# Real macOS accounts guaranteed to exist locally, rather than the
# subject's own Debian/Ubuntu-flavored example groups (adm, cdrom, sudo,
# dip, plugdev, lxd, lpadmin, libvirt) which don't exist on this machine.
TEST_USERS = [
    "daemon",
    os.environ.get("USER") or os.environ.get("LOGNAME") or "nobody",
]


def run_shell01_ex01(student_file: str) -> bool:
    """Grade ex01, print_groups.sh."""
    counter = [0, 0]
    check = expected_check_factory(counter, quote=True)

    for user in TEST_USERS:
        expected_groups = subprocess.run(
            ["id", "-Gn", user], capture_output=True, text=True, timeout=5
        ).stdout.split()
        expected = ",".join(expected_groups)

        env = {**os.environ, "FT_USER": user}
        actual, err, code = run_sh(student_file, env=env)
        actual_stripped = actual.rstrip("\n")

        check(
            actual_stripped == expected,
            f"FT_USER={user}: comma-separated groups",
            expected=expected,
            actual=actual_stripped,
            show_value=actual_stripped,
        )
        check(
            " " not in actual_stripped,
            f"FT_USER={user}: no spaces in the output",
        )

    passed, i = counter

    print_exercise_result(student_file, passed, i)
    return passed == i
