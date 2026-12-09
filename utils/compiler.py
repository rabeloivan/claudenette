import os
import subprocess
from typing import Iterable, Optional

from rich.console import Console

from utils.build_dir import build_path
from utils.runner import run_capped
from utils.ui import begin_stage, print_command_execution
from utils.reporting import (
    current_group,
    defer_stage_blank,
    record_problem,
    staged_report,
)

console = Console()

# Added to every harness build on top of the flags a test asks for (35 tests
# pass their own list), and left out of the printed command, which only
# summarises what the student would type.
#
# -fsigned-char: 42 grades on x86_64, where plain char is signed - as it is
# on macOS arm64. On arm64 Linux (Docker on Apple Silicon, ARM machines) char
# is unsigned, and a comparison through plain char such as
# `(int)(char)a[i] - (int)(char)b[i]` passes the 0x80-vs-0x01 case it fails
# on the campus machines: known-bad libft comparisons scored OK that way.
HARNESS_FLAGS = ["-fsigned-char"]

# A harness build takes well under a second; one still running after this is a
# source that never compiles (e.g. it includes a device that never ends).
COMPILE_TIMEOUT = 60

# -ftrivial-auto-var-init=pattern fills every uninitialised local with 0xAA
# bytes - the stack counterpart of free_tracker's poisoned malloc. Without
# it a local the student forgot to set usually held a lucky value: ft_atoi
# with `sign = 1;` deleted scored 20/20. Added only where the compiler knows
# the flag (clang, gcc >= 12; the Ubuntu 22.04 image's gcc 11 does not), so
# it is probed once. A variable whose correct start is non-zero - a flag
# meant to begin at 1 - can still pass by luck; catching those would take a
# second build with =zero, deliberately not paid for.
_STACK_INIT_FLAG = "-ftrivial-auto-var-init=pattern"
_stack_init_supported: list[bool] = []


def _harness_flags() -> list[str]:
    """Return the harness compile flags, probing once for stack
    initialisation.
    """
    if not _stack_init_supported:
        try:
            probe = subprocess.run(
                [
                    "cc",
                    _STACK_INIT_FLAG,
                    "-x",
                    "c",
                    "-c",
                    "-",
                    "-o",
                    os.devnull,
                ],
                input="int\tg_probe;\n",
                capture_output=True,
                text=True,
                timeout=30,
            )
            _stack_init_supported.append(probe.returncode == 0)
        except (OSError, subprocess.SubprocessError):
            _stack_init_supported.append(False)
    return HARNESS_FLAGS + (
        [_STACK_INIT_FLAG] if _stack_init_supported[0] else []
    )


# Sources the grader itself supplies to every build of the current entry, such
# as the ft_putchar.c Piscine Reloaded promises: "we will compile your code
# with our ft_putchar.c". main.py sets them per entry, so no other entry
# inherits them.
_LINKED_SOURCES: list[str] = []


def set_linked_sources(paths: Iterable[object]) -> None:
    """Set the sources every later compile links in addition to its own."""
    _LINKED_SOURCES[:] = [str(path) for path in paths]


# The compiler's diagnostic of the last build compile_source ran with
# quiet_failure=True, for a caller that reports a failed build as a case.
LAST_BUILD_ERROR = ['']


def compile_source(
    source_files: Iterable[str],
    output_name: str,
    flags: Optional[list[str]] = None,
    announce: bool = True,
    quiet_failure: bool = False,
    display_root: Optional[str] = None,
) -> bool:
    """Compile sources into an executable and report whether it built."""
    if flags is None:
        flags = ["-Wall", "-Wextra", "-Werror"]
    source_files = list(source_files) + [
        path for path in _LINKED_SOURCES if path not in source_files
    ]

    target = build_path(output_name)
    # A failed build must not leave an earlier binary of the same name to run.
    if target != output_name and os.path.exists(target):
        os.remove(target)
    command = ["cc"] + flags + _harness_flags() + source_files + ["-o", target]
    student_file = os.path.basename(source_files[0])
    # Include directories configure the harness, not the readable command
    # summary. Keep them in the actual compiler invocation.
    display_flags = [
        flag
        for index, flag in enumerate(flags)
        if not flag.startswith('-I')
        and (index == 0 or flags[index - 1] != '-I')
    ]
    flags_str = " ".join(display_flags)
    # The displayed command is a readable summary, not a reproduction - it
    # already names only the first source, omitting the harness and any
    # reference objects. An output path is shortened to its basename only when
    # it is absolute: the Piscine modules name their binaries "./strlen" (built
    # in the run's private directory, see utils/build_dir.py), while libft
    # builds into a temp directory whose /var/folders/... path is pure noise.
    display_output = (
        os.path.basename(output_name)
        if os.path.isabs(output_name)
        else output_name
    )
    display_cmd = f"cc {flags_str} {student_file} -o {display_output}"

    group = current_group()
    first_build = group is None or group.compilations == 0
    announce = announce and first_build
    if group is not None:
        group.compilations += 1
    if announce:
        print_command_execution(display_cmd)

    try:
        try:
            # stdin closed: a source including /dev/stdin cannot wait on the
            # terminal.
            result = run_capped(
                command,
                capture_output=True,
                text=True,
                stdin=subprocess.DEVNULL,
                timeout=COMPILE_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            # A build that never ends is the submission's failure (a compile
            # error), not the grader's: an escaping TimeoutExpired reads as
            # CRASH.
            result = subprocess.CompletedProcess(
                command, -1, "", f"cc did not finish within {COMPILE_TIMEOUT}s"
            )

        if result.returncode != 0:
            if quiet_failure:
                LAST_BUILD_ERROR[0] = result.stderr
                return False
            if staged_report() is not None:
                begin_stage('build', after_silent_stage=True)
                if announce:
                    print_command_execution(display_cmd, failed_build=True)
            if not first_build:
                console.print(
                    "[deep_pink2]Compilation failed for additional"
                    " checks:[/deep_pink2]"
                )
            console.print("[deep_pink2]cc: ERROR[/deep_pink2]")
            clean_err = result.stderr.replace(source_files[0], student_file)
            # a private build copy: name its files, not the copy's path
            if display_root:
                clean_err = clean_err.replace(
                    display_root.rstrip('/') + '/', ''
                )
            record_problem(
                'compile',
                clean_err.strip() or 'Compiler exited without a diagnostic.',
            )
            console.print(
                clean_err.strip(),
                style='deep_pink2',
                markup=False,
                highlight=False,
            )
            if not defer_stage_blank():
                print()
            return False
        else:
            if announce and staged_report() is None:
                console.print("[sea_green2]cc: OK![/sea_green2]")
                print()
            return True

    except Exception as e:
        record_problem('compile', f'Could not run the compiler: {e}')
        console.print(f"[red]System Error: {e}[/red]")
        return False
