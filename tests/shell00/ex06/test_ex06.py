import os
import shutil
import subprocess
import tempfile

from tests.case_kit import expected_check_factory
from utils.result_lines import print_exercise_result

from ...shell_utils import run_sh


def _build_fixture_repo(scratch: str) -> dict[str, str]:
    """Create a repository with ignored files; return the environment git
    ran with.
    """
    env = {**os.environ}
    subprocess.run(
        ["git", "init", "-q"], cwd=scratch, env=env, check=True, timeout=30
    )

    with open(f"{scratch}/.gitignore", "w") as f:
        # "nothere.log" matches nothing on disk - must NOT be reported,
        # since the exercise asks for *existing* ignored files only.
        f.write("*.log\nbuild/\nnothere.log\n")

    with open(f"{scratch}/tracked.txt", "w") as f:
        f.write("kept\n")
    subprocess.run(
        ["git", "add", "tracked.txt", ".gitignore"],
        cwd=scratch,
        env=env,
        check=True,
        timeout=30,
    )

    with open(f"{scratch}/debug.log", "w") as f:
        f.write("ignored file that exists\n")
    os.mkdir(f"{scratch}/build")
    with open(f"{scratch}/build/out.o", "w") as f:
        f.write("ignored via directory pattern\n")

    return env


def run_shell00_ex06(student_file: str) -> bool:
    """Grade ex06, git_ignore.sh."""
    abs_file = os.path.abspath(student_file)
    counter = [0, 0]
    check = expected_check_factory(counter)

    scratch = tempfile.mkdtemp(prefix="claudenette_shell00_ex06_")
    try:
        env = _build_fixture_repo(scratch)
        expected_raw = subprocess.run(
            ["git", "ls-files", "--others", "--ignored", "--exclude-standard"],
            cwd=scratch,
            env=env,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout
        expected = set(line for line in expected_raw.splitlines() if line)

        actual, err, code = run_sh(
            abs_file, interpreter="bash", cwd=scratch, env=env
        )
        actual_set = set(line for line in actual.splitlines() if line)

        check(
            actual_set == expected,
            "listed ignored files (as a set)",
            expected=sorted(expected),
            actual=sorted(actual_set),
            show_value=sorted(actual_set),
        )
        check(
            "nothere.log" not in actual_set,
            "does not list a .gitignore pattern that matches no real file",
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    passed, i = counter

    print_exercise_result(student_file, passed, i)
    return passed == i
