"""Refuse a run before grading when a tool a selected entry needs is
missing."""
import importlib
import importlib.util
import os
import shutil
import subprocess
import sys
from typing import Iterable

from rich.console import Console

from utils.bootstrap import EXIT_NO_VERDICT, REPO, _tilde, install_lines
from utils.spec import TestMap, entry_options
from utils.ui import BANNER_WIDTH

console = Console(width=BANNER_WIDTH)


def norminette_available() -> bool:
    """Whether norminette is reachable as a command or as a Python module."""
    # Mirrors utils/norminette.py's own resolution order: prefer the
    # binary, fall back to the importable module (norminette ships on
    # PyPI, so `pip install norminette` leaves it reachable that way even
    # when the console script isn't on PATH - e.g. a --user install whose
    # bin dir isn't exported).
    if shutil.which("norminette") is not None:
        return True
    try:
        return (
            subprocess.run(
                [sys.executable, "-m", "norminette", "--version"],
                capture_output=True,
                timeout=10,
            ).returncode
            == 0
        )
    except Exception:
        return False


# The Debian/Ubuntu package providing each tool a test grades against. All of
# them ship with macOS, so there a missing one means PATH has lost /usr/bin;
# on Linux one goes missing on a minimal install - plain ubuntu:22.04 has no
# hexdump (package bsdextrautils).
ORACLE_PACKAGES = {
    "hexdump": "bsdextrautils",
    "tail": "coreutils",
}


def oracle_hint(tool: str) -> str:
    """Tell how to install a missing oracle tool on this platform."""
    if sys.platform == "darwin":
        return (
            f"{tool} ships with macOS, in /usr/bin - check that it is on your"
            " PATH"
        )
    package = ORACLE_PACKAGES.get(tool)
    if package is None:
        return f"install the package providing {tool}"
    return (
        f"{tool} should be provided by the campus ({package}); ask campus"
        " staff if missing"
    )


def preflight(test_map: TestMap, skip_norm: bool, skip_fn: bool,
              skipped_python: Iterable[str] = ()) -> None:
    """Refuse the run when a tool the selected entries need is missing."""
    python_modules = set()
    for entry in test_map.values():
        options = entry_options(entry)
        python_modules.update(options.get("requires_python_modules", []))
    # A skipped check needs no tool: --skip-flake8 / --skip-mypy without them
    # installed.
    python_modules.difference_update(skipped_python)
    missing_python = [name for name in sorted(python_modules)
                      if importlib.util.find_spec(name) is None]
    from tests import python_libraries
    student = set()
    for entry in test_map.values():
        options = entry_options(entry)
        student.update(options.get("requires_student_libraries", []))
    missing_python += python_libraries.missing(sorted(student))
    if missing_python:
        setup, install, run = install_lines()
        console.print()
        console.print(
            "[deep_pink2]Claudenette can't grade without these"
            " tools:[/deep_pink2]"
        )
        print()
        console.print(
            f"  [deep_pink2]missing:[/deep_pink2] {', '.join(missing_python)}",
            highlight=False,
        )
        console.print(
            f"  [white]fix:[/white]     {setup}",
            highlight=False,
            soft_wrap=True,
        )
        console.print(f"           {install}", highlight=False)
        console.print(
            f"  [white]then:[/white]    {run}", highlight=False, soft_wrap=True
        )
        skippable = [
            f"--skip-{name}"
            for name in ("flake8", "mypy")
            if name in missing_python
        ]
        if skippable:
            print()
            console.print(
                "[bright_black]To grade anyway, knowing the result is"
                f" incomplete: {' / '.join(skippable)}[/bright_black]",
                highlight=False,
            )
        print()
        sys.exit(EXIT_NO_VERDICT)
    # Without this, a missing external tool is not an error: check_norminette
    # and check_allowed_functions each print a yellow "skipping" line and
    # return True. On a machine with no norminette that means every exercise
    # reports OK and the run ends in "Status: PASSED" - from a tool whose
    # entire purpose is predicting whether the real moulinette will pass you.
    # The warning scrolls past mid-output and never reaches the summary, so
    # refuse to start instead.
    #
    # Only what this module actually needs is required: shell00/shell01 set
    # skip_precheck on every exercise and their deliverables aren't C, so
    # they need no toolchain at all.
    #
    # Some tests grade against a real system tool rather than a hardcoded
    # expectation - C10 ex03 diffs the student's hexdump against the system
    # one. Without that tool the exercise cannot be graded at ALL, which is
    # not the same thing as the student being wrong: reporting KO there blames
    # them for claudenette's own incomplete environment. Exercises declare
    # what they need via the mapping's `requires_tools` option and it is
    # checked here, so the run refuses with instructions instead.
    missing_oracles: dict[str, list[str]] = {}
    for key, entry in test_map.items():
        options = entry_options(entry)
        for tool in options.get("requires_tools", []):
            if shutil.which(tool) is None:
                missing_oracles.setdefault(tool, []).append(key)

    # Python entries (python_precheck) run flake8 instead of norminette and
    # build no C: they need neither cc, nm nor norminette.
    needs_c_toolchain = any(
        not entry_options(entry).get("skip_precheck", False)
        and not entry_options(entry).get("python_precheck", False)
        for entry in test_map.values()
    )
    if not needs_c_toolchain and not missing_oracles:
        return

    missing_pip = []
    missing_system = []

    if needs_c_toolchain and not skip_norm and not norminette_available():
        missing_pip.append("norminette")
    # cc is needed to build every C harness, not just the allowed-functions
    # check, so --skip-fn doesn't excuse it; nm is used only by that check.
    if needs_c_toolchain and shutil.which("cc") is None:
        missing_system.append("cc")
    if needs_c_toolchain and not skip_fn and shutil.which("nm") is None:
        missing_system.append("nm")

    if not missing_pip and not missing_system and not missing_oracles:
        return

    console.print()
    console.print(
        "[deep_pink2]Claudenette can't grade without these tools:[/deep_pink2]"
    )
    print()

    if missing_pip:
        setup, install, run = install_lines()
        console.print(
            f"  [deep_pink2]missing:[/deep_pink2] {', '.join(missing_pip)}"
        )
        console.print(f"  [white]fix:[/white]     {setup}", highlight=False)
        console.print(f"           {install}", highlight=False)
        console.print(f"  [white]then:[/white]    {run}", highlight=False)
        print()

    if missing_system:
        console.print(
            f"  [deep_pink2]missing:[/deep_pink2] {', '.join(missing_system)}"
        )
        if sys.platform == "darwin":
            console.print("  [white]fix:[/white]     xcode-select --install")
        else:
            console.print(
                "  [white]fix:[/white]     install your distro's C toolchain"
            )
            console.print(
                "           [bright_black]On 42 Ubuntu 22.04.5 these are"
                " campus tools; ask campus staff if missing. No sudo is"
                " required by Claudenette.[/bright_black]"
            )
        print()

    if missing_oracles:
        for tool, keys in sorted(missing_oracles.items()):
            console.print(f"  [deep_pink2]missing:[/deep_pink2] {tool}")
            console.print(
                f"  [white]needed by:[/white] {', '.join(sorted(keys))} "
                f"(graded against the real {tool})"
            )
            console.print(f"  [white]fix:[/white]       {oracle_hint(tool)}")
            print()

    if missing_pip or missing_system:
        console.print(
            "[bright_black]Grading without these would report PASSED for"
            " checks that never ran.[/bright_black]"
        )
        console.print(
            "[bright_black]To grade anyway, knowing the result is incomplete: "
            "--skip-norm / --skip-fn[/bright_black]"
        )
    else:
        # --skip-norm/--skip-fn only bypass the norm and forbidden-function
        # checks; neither can substitute for a missing oracle, so offering
        # them here would just send the student down a dead end.
        console.print(
            "[bright_black]There is no flag for this one - the exercise is"
            " graded against that tool's own output.[/bright_black]"
        )
        # This Python evidently has what claudenette needs, so the example
        # repeats it in the command shown to the user.
        this_run = (
            f"{_tilde(sys.executable)} {_tilde(os.path.join(REPO, 'main.py'))}"
        )
        console.print(
            "[bright_black]Grade the rest meanwhile by naming exercises, e.g. "
            f"`{this_run} ex00 ex01`.[/bright_black]",
            highlight=False,
        )
    print()
    sys.exit(EXIT_NO_VERDICT)
