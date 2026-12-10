import os
import shutil
import tempfile

from tests.case_kit import expected_check_factory
from utils.result_lines import print_exercise_result

from ...shell_utils import run_sh


def _build_fixture(scratch: str) -> list[tuple[str, str]]:
    """Create dotfiles and files with distinct modification times."""
    # A mix of dotfiles (must be excluded) and non-dotfiles, with distinct,
    # explicitly-set mtimes (10s apart - well outside filesystem mtime
    # granularity) so sort order is unambiguous.
    entries = [
        ("oldest.txt", "file"),
        ("adir", "dir"),
        (".hidden", "file"),
        ("newer.txt", "file"),
        ("bdir", "dir"),
        ("newest.txt", "file"),
    ]
    base = 1_700_000_000
    for offset, (name, kind) in enumerate(entries):
        path = os.path.join(scratch, name)
        if kind == "dir":
            os.mkdir(path)
        else:
            open(path, "w").close()
        t = base + offset * 10
        os.utime(path, (t, t))
    return entries


def _expected_midls(scratch: str, entries: list[tuple[str, str]]) -> str:
    """Return midLS's expected output, newest first."""
    # Newest-first, matching bare `ls -t` semantics - the subject says only
    # "sorted by modification date" with no explicit direction, so this is
    # a judgment call (documented here, not silently assumed) rather than
    # something the subject pins down exactly.
    visible = [
        (name, kind) for name, kind in entries if not name.startswith(".")
    ]
    visible.sort(
        key=lambda e: os.path.getmtime(os.path.join(scratch, e[0])),
        reverse=True,
    )
    return ", ".join(
        name + "/" if kind == "dir" else name for name, kind in visible
    )


def run_shell00_ex04(student_file: str) -> bool:
    """Grade ex04, midLS."""
    # main.py passes the mapping key as-is (relative to wherever it was
    # launched from) - once run_sh below switches the subprocess's cwd to
    # the fixture dir, that relative path would resolve against the wrong
    # directory unless resolved to absolute first. Kept separate from
    # student_file itself, which print_exercise_result below still needs
    # in its original relative form for a short "exNN/name" label.
    abs_file = os.path.abspath(student_file)
    counter = [0, 0]
    check = expected_check_factory(counter, quote=True)

    scratch = tempfile.mkdtemp(prefix="claudenette_shell00_ex04_")
    try:
        entries = _build_fixture(scratch)
        expected = _expected_midls(scratch, entries)

        actual, err, code = run_sh(abs_file, cwd=scratch)
        actual_stripped = actual.rstrip("\n")
        check(
            actual_stripped == expected,
            "output (mtime-sorted, dotfile-excluded listing)",
            expected=expected,
            actual=actual_stripped,
            show_value=actual_stripped,
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    passed, i = counter

    print_exercise_result(student_file, passed, i)
    return passed == i
