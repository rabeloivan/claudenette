import contextlib
import glob
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Container, Iterator, Optional, Union
from utils.runner import OUTPUT_LIMIT, run_capped

DRY_RUN_TIMEOUT = 30
# A larger file is an empty stand-in in the copy: make -n needs its name and
# its date, not its content.
COPIED_SIZE = 1 << 20

Make = Callable[..., subprocess.CompletedProcess]


def _not_regular(directory: str, names: list[str]) -> list[str]:
    """Skip .git and special files (a FIFO would block the copy)."""
    skipped = []
    for name in names:
        try:
            mode = os.lstat(os.path.join(directory, name)).st_mode
        except OSError:
            skipped.append(name)
            continue
        if name == '.git' or not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            skipped.append(name)
    return skipped


@contextlib.contextmanager
def scratch_exercise(student_file: str) -> Iterator[str]:
    """Yield the same file inside a copy of its exercise, as Libft and
    ft_printf build.

    Builds, `make fclean` and cleanup then happen in the copy, so grading never
    creates or deletes anything in the student's tree.
    """
    student_dir = os.path.dirname(os.path.abspath(student_file))
    with tempfile.TemporaryDirectory(prefix='claudenette-exercise-') as temp:
        copy = os.path.join(temp, os.path.basename(student_dir))
        shutil.copytree(student_dir, copy, ignore=_not_regular)
        yield os.path.join(copy, os.path.basename(student_file))


def run_make(student_dir: str, *targets: str,
             timeout: float = 30) -> subprocess.CompletedProcess:
    """`make <targets>` in the student's directory, never raising.

    A Makefile that hangs is the student's failure, not claudenette's: a
    TimeoutExpired escaping from a test is reported as CRASH, which blames the
    grader, so it comes back here as exit -1 with "TIMEOUT" on stderr.
    """
    try:
        return run_capped(
            ["make", *targets],
            cwd=student_dir,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            ["make", *targets], -1, stdout="", stderr="TIMEOUT"
        )


def _copy_or_stand_in(source: str, destination: str) -> None:
    """Copy a small regular file; leave an empty one, with the same date, for
    anything large, special or unreadable."""
    status = os.stat(source)
    if stat.S_ISREG(status.st_mode) and status.st_size <= COPIED_SIZE:
        with contextlib.suppress(OSError):
            shutil.copy2(source, destination)
            return
    Path(destination).touch()
    os.utime(destination, (status.st_atime, status.st_mtime))


@contextlib.contextmanager
def dry_make(root: Union[str, Path],
             skip: Container[str] = ()) -> Iterator[Make]:
    """Yield a function that runs `make -n <arguments>` in a copy of root,
    without .git and the names in skip.

    make -n still runs every $(shell ...) and the lines marked +, so it needs
    the copy as much as a build does. The paths it prints are given back as
    root's. Raises TimeoutExpired, as run_capped.
    """
    root = Path(root).resolve()
    with tempfile.TemporaryDirectory(prefix='claudenette-make-') as temp:
        copy = Path(temp).resolve() / root.name
        # What cannot be copied is missing from the copy, nothing more.
        with contextlib.suppress(shutil.Error):
            shutil.copytree(
                root, copy, symlinks=True, copy_function=_copy_or_stand_in,
                ignore=lambda _, names: [
                    name for name in names if name == '.git' or name in skip
                ],
            )

        def run(*arguments: str) -> subprocess.CompletedProcess:
            """`make -n <arguments>` in the copy."""
            result = run_capped(
                ['make', '-n', *arguments], cwd=copy, capture_output=True,
                text=True, errors='replace', timeout=DRY_RUN_TIMEOUT,
                env={**os.environ, 'PWD': str(copy)},
            )
            result.stdout = result.stdout.replace(str(copy), str(root))
            result.stderr = result.stderr.replace(str(copy), str(root))
            return result

        yield run


def dry_run_unfinished() -> str:
    """What to say of a `make -n` that raised TimeoutExpired."""
    return (f'make -n did not end within {DRY_RUN_TIMEOUT} s and'
            f' {OUTPUT_LIMIT >> 20} MiB of output')


def _objects(student_dir: str) -> list[str]:
    """Return the object files under a directory."""
    return sorted(
        glob.glob(os.path.join(student_dir, "**", "*.o"), recursive=True)
    )


def check_makefile_rules(
    student_dir: str,
    binary_name: str,
    build_rule: Optional[str] = "all",
    clean: bool = True,
    fclean: bool = True,
) -> list[tuple[bool, str, str, str]]:
    """Run the rules a subject names and check each one does its job.

    C10 (all, clean, fclean), rush02 ($NAME, clean, fclean) and C11 ex05
    (clean) all require rules that the behaviour tests never invoke, so a
    Makefile missing them built, ran, passed every case and still omitted a
    stated deliverable.

    Rules are checked by behaviour, never by grepping the Makefile - a rule can
    come from a variable or a pattern - and the behaviour has to be real:

    - The build rule runs after `fclean` and the binary is deleted by hand, so
      it has to produce the binary itself. Checked while the default target's
      binary still existed, a Makefile with no `all` passed.
    - `clean` has to remove the object files the build left. Exiting 0 is not
      enough: a name listed only in .PHONY is a target to make with nothing to
      do, so `make clean` exits 0 ("Nothing to be done") - and `make -n clean`
      prints that same line on stdout, so it cannot tell a real rule apart
      either. A Makefile that leaves no objects has nothing to clean and
      passes.
    - `fclean` has to remove the binary.

    Returns [(passed, description, expected, actual), ...] for the caller to
    fold into its own check() counter.
    """
    binary_path = os.path.join(student_dir, binary_name)
    results: list[tuple[bool, str, str, str]] = []

    run_make(student_dir, "fclean")
    if os.path.exists(binary_path):
        os.remove(binary_path)

    # build_rule=None is the default target: C11 ex05's transcript just says
    # `make`.
    result = run_make(student_dir, *([build_rule] if build_rule else []))
    built = result.returncode == 0 and os.path.exists(binary_path)
    shown = f"make {build_rule}" if build_rule else "make"
    results.append((
        built,
        f"`{shown}` builds {binary_name} from a clean tree",
        f"exit 0, {binary_name} present",
        "exit %d, %spresent (%s)" % (
            result.returncode,
            "" if os.path.exists(binary_path) else "not ",
            result.stderr.strip() or "no stderr",
        ),
    ))

    if clean:
        # Judged on its own: if the build rule above produced nothing (no
        # `all`, say), build through the default target so `clean` still has
        # objects to prove itself on.
        objects = _objects(student_dir)
        if not objects:
            run_make(student_dir)
            objects = _objects(student_dir)
        result = run_make(student_dir, "clean")
        left = _objects(student_dir) if objects else []
        results.append(
            (
                result.returncode == 0 and not left,
                "`make clean` exists and removes the object files",
                "exit 0, no .o left",
                "exit %d, %s (%s)"
                % (
                    result.returncode,
                    (
                        (
                            "left: "
                            + ", ".join(
                                os.path.relpath(p, student_dir) for p in left
                            )
                        )
                        if left
                        else "no .o left"
                    ),
                    result.stderr.strip() or "no stderr",
                ),
            )
        )

    if fclean:
        result = run_make(student_dir, "fclean")
        results.append(
            (
                result.returncode == 0 and not os.path.exists(binary_path),
                f"`make fclean` succeeds and removes {binary_name}",
                f"exit 0, {binary_name} gone",
                "exit %d, %s (%s)"
                % (
                    result.returncode,
                    binary_name
                    + (
                        " still present"
                        if os.path.exists(binary_path)
                        else " gone"
                    ),
                    result.stderr.strip() or "no stderr",
                ),
            )
        )

    return results
