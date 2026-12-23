"""The command line: options, the submission directory, filters and refusals.

main.py calls main() once its dependencies import; everything that can refuse a
run (an unknown option, a flag that does not apply, a missing tool) happens
here, before utils/grading.py grades anything.
"""
import json
import os
import re
import sys
from typing import Any, NoReturn, Optional
import tempfile

from rich.console import Console

from tests import python_verdicts
from tests.piscine_presentation import PISCINE_MODULES
from utils import __version__, norminette
from utils.bootstrap import EXIT_CODES, EXIT_NO_VERDICT
from utils.grading import RunOptions, grade
from utils.preflight import preflight
from utils.projects import (
    SOURCE_HEADER_RULE_MODULES,
    get_current_exercise_mapping,
)
from utils.spec import (
    checks_extra_files,
    is_bonus,
    root_turn_in_of,
    uses_flake8,
    uses_function_check,
    uses_mypy,
    uses_norminette,
)
from utils.ui import BANNER_WIDTH
from utils.banner import print_header

console = Console(width=BANNER_WIDTH)

# --help, in the GNU layout that shell completion (zsh's _gnu_generic) reads.
HELP_TEXT = """\
Usage: claudenette [OPTION]... [FILTER]...
Grade the 42 project in the current directory; the directory's name selects it.

Options:
  --compact      show the summary table only, without the details of each case
  --mandatory    grade only the mandatory part (projects with a bonus)
  --bonus        grade only the bonus part (the result is then UNKNOWN)
  --skip-norm    do not run norminette (the result is then UNKNOWN)
  --skip-flake8  do not run flake8 (the result is then UNKNOWN)
  --skip-mypy    do not run mypy (the result is then UNKNOWN)
  --skip-fn      do not check forbidden functions (the result is then UNKNOWN)
  --skip-extra   do not check for extra files (the result is then UNKNOWN)
  --format FMT   text (the default) or json: one JSON document on stdout
  --version      print the Claudenette version and exit
  -h, --help     print this help and exit

Filters are substrings of exercise or function names: ex0 matches ex00 to ex09,
and 'claudenette ft_strchr ft_split' grades only those two functions.
A filtered run scores only what it ran.

Supported projects and statuses: https://github.com/rabeloivan/claudenette
"""

# Every option, in --help order; anything else starting with a dash is refused.
VALID_OPTIONS = (
    "--compact",
    "--mandatory",
    "--bonus",
    "--skip-norm",
    "--skip-flake8",
    "--skip-mypy",
    "--skip-fn",
    "--skip-extra",
    "--format",
    "--version",
    "--help",
)
KNOWN_OPTIONS = frozenset(VALID_OPTIONS) - {"--help"}


class Graded(SystemExit):
    """How main() ends after grading: the usual exit code, carrying what was
    graded (for --format json). A refusal ends with a plain SystemExit and
    carries nothing."""

    def __init__(self, code: int, run: dict[str, Any]):
        """Keep the exit code and the run's results for the caller."""
        super().__init__(code)
        self.run = run


FORMATS = ("text", "json")


def take_format(argv: list[str]) -> tuple[Optional[str], list[str]]:
    """Remove --format VALUE / --format=VALUE from argv: (format, the other
    arguments).

    None as the format when the value is missing or unknown."""
    rest: list[str] = []
    fmt: Optional[str] = "text"
    items = iter(argv)
    for arg in items:
        if arg == "--format":
            fmt = next(items, None)
        elif arg.startswith("--format="):
            fmt = arg[len("--format="):]
        else:
            rest.append(arg)
    return (fmt if fmt in FORMATS else None), rest


def run(argv: list[str]) -> NoReturn:
    """The command line: --format json grades silently and prints one JSON
    document."""
    fmt, argv = take_format(argv)
    if fmt is None:
        console.print(
            "[deep_pink2]Unknown --format: the formats are text and"
            " json.[/deep_pink2]"
        )
        sys.exit(EXIT_NO_VERDICT)
    if (
        fmt == "text"
        or "--help" in argv
        or "-h" in argv
        or "--version" in argv
    ):
        main(argv)
    json_main(argv)


def json_main(argv: list[str]) -> NoReturn:
    """Grade with every byte of output - the grader's and the programs' - set
    aside at the file-descriptor level, then print one JSON document on the
    real stdout.

    A run that refuses before grading (no project here, a flag that does not
    apply, a missing tool) reports what it printed as "error", with no
    status."""
    sys.stdout.flush()
    saved = os.dup(1)
    with tempfile.TemporaryFile() as capture:
        os.dup2(capture.fileno(), 1)
        code = EXIT_NO_VERDICT
        run: dict[str, Any] = {}
        try:
            main(argv)
        except SystemExit as stop:
            code = stop.code if isinstance(stop.code, int) else EXIT_NO_VERDICT
            run = stop.run if isinstance(stop, Graded) else {}
        finally:
            sys.stdout.flush()
            os.dup2(saved, 1)
            os.close(saved)
        capture.seek(0)
        printed = capture.read().decode("utf-8", "replace")
    document: dict[str, Any] = {"version": __version__}
    result = run.get("result")
    if result is None:
        document.update(
            status=None, exit_code=code, error=refusal_text(printed)
        )
    else:
        document.update(
            project=run["project"],
            module=run["module"],
            preview=run["preview"],
            part=run["part"],
            skipped_checks=run["skipped"],
            entries=[
                {"name": name, "status": status, "bonus": bonus}
                for name, status, bonus in result.entries
            ],
            score=result.summary.score,
            score_unit=result.summary.unit,
            bonus=result.summary.bonus,
            status=result.status,
            exit_code=code,
            notes=result.notes,
            advisories=result.advisories,
        )
    print(json.dumps(document, indent=2))
    sys.exit(code)


def refusal_text(printed: str) -> str:
    """The message of a run that stopped before grading, without the banner."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", printed)
    marker = f"Claudenette version {__version__}"
    if marker in text:
        text = text.split(marker, 1)[1]
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line and set(line) != {"-"})


def main(argv: list[str]) -> NoReturn:
    """Grade the project in the current directory; exits with its verdict."""
    # Answers from anywhere, before the banner and the submission-directory
    # check.
    if "--help" in argv or "-h" in argv:
        print(HELP_TEXT, end="")
        sys.exit(0)
    if "--version" in argv:
        print(f"Claudenette version {__version__}")
        sys.exit(0)
    print_header()

    test_map, dir_name, test_module = get_current_exercise_mapping()

    if test_map is None:
        # The directory name selects the module; the list of names lives in the
        # README and --help, where it does not wrap over seven centered lines.
        error_msg = (
            f"Current directory '{dir_name}' is not a supported project."
        )
        fix_msg = (
            "Run claudenette from the project directory (e.g. C00, libft,"
            " python-module-00); see --help."
        )
        console.print(f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]")
        console.print(f"[white]{fix_msg:^{BANNER_WIDTH}s}[/white]")
        sys.exit(EXIT_NO_VERDICT)
    assert test_module is not None  # it comes with every mapping

    # Each subject names its own norminette flags; see utils/norminette.py.
    norminette.set_default_rules(
        ["CheckForbiddenSourceHeader"]
        if test_module.__name__.split('.')[-1] in SOURCE_HEADER_RULE_MODULES
        else []
    )

    # C00-C13 are titled "C 00" however the directory spells it.
    package_name = test_module.__name__.split('.')[-1]
    if re.match(r"^C\d\d$", package_name):
        display_name = f"{package_name[0]} {package_name[1:]}"
    else:
        display_name = dir_name
    # Flags are pulled out by name rather than via argparse so the existing
    # "everything else is a substring filter" behaviour stays exactly as it
    # was (filters are matched against mapping keys, which never start with
    # a dash).
    skip_norm = "--skip-norm" in argv
    skip_fn = "--skip-fn" in argv
    skip_flake8 = "--skip-flake8" in argv
    skip_mypy = "--skip-mypy" in argv
    skip_extra = "--skip-extra" in argv
    only_mandatory = "--mandatory" in argv
    only_bonus = "--bonus" in argv
    compact = "--compact" in argv

    def refuse(error_msg: str, fix_msg: str) -> NoReturn:
        """Print a refusal and its fix, centred, then exit with status 1."""
        console.print(
            f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]",
            highlight=False,
        )
        console.print(
            f"[white]{fix_msg:^{BANNER_WIDTH}s}[/white]", highlight=False
        )
        sys.exit(EXIT_NO_VERDICT)

    unknown_flags = [
        a for a in argv if a.startswith("-") and a not in KNOWN_OPTIONS
    ]
    if unknown_flags:
        refuse(
            f"Unknown option: {' '.join(unknown_flags)}",
            "Valid options: --compact, --mandatory, --bonus, --skip-*,"
            " --format, --version, --help",
        )
    if only_mandatory and only_bonus:
        refuse("--mandatory and --bonus exclude each other.",
               "Run without both to grade the mandatory part and the bonus.")
    # A project without a bonus has nothing for either to select.
    if (only_mandatory or only_bonus) and not any(
        is_bonus(e) for e in test_map.values()
    ):
        flag = "--mandatory" if only_mandatory else "--bonus"
        refuse(f"{flag} does not apply: {display_name} has no bonus part.",
               f"Run again without {flag}.")

    targets = [a for a in argv if not a.startswith("-")]
    # Most modules use exercise-name order; libft follows the subject order.
    sorted_paths = (
        list(test_map)
        if getattr(test_module, "PRESERVE_ORDER", False)
        else sorted(test_map)
    )

    if targets:
        filtered_paths = []

        for path in sorted_paths:
            if any(t in path or t in test_map[path][0] for t in targets):
                filtered_paths.append(path)

        if not filtered_paths:
            error_msg = f"No exercises matched '{' '.join(targets)}'."
            fix_msg = (
                "Filters match exercise or function names; run without filters"
                " to grade everything."
            )
            console.print(
                f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]"
            )
            console.print(f"[white]{fix_msg:^{BANNER_WIDTH}s}[/white]")
            sys.exit(EXIT_NO_VERDICT)

        sorted_paths = filtered_paths

    if only_mandatory or only_bonus:
        part = "bonus" if only_bonus else "mandatory"
        sorted_paths = [
            p for p in sorted_paths if is_bonus(test_map[p]) == only_bonus
        ]
        if not sorted_paths:
            refuse(
                f"No {part} exercise matched '{' '.join(targets)}'.",
                f"Run without --{part}, or with filters naming {part}"
                " exercises.",
            )

    # --skip-norm bypasses norminette only. Where no selected exercise runs it
    # (shell exercises, a lone Makefile, the Python modules, whose flake8 is a
    # required style check), the flag would merely hide that nothing was
    # skipped.
    if skip_norm and not any(
        uses_norminette(test_map[k]) for k in sorted_paths
    ):
        error_msg = (
            f"--skip-norm does not apply: {display_name} runs no norminette"
            " check."
        )
        console.print(f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]")
        fix_msg = "Run again without --skip-norm."
        console.print(f"[white]{fix_msg:^{BANNER_WIDTH}s}[/white]")
        sys.exit(EXIT_NO_VERDICT)
    piscine_module = test_module.__name__.split('.')[-1]
    piscine = piscine_module in PISCINE_MODULES
    root_turn_in = root_turn_in_of(test_map, piscine)
    # Each new skip refuses the same way where nothing selected runs its check.
    for flag, given, applies, what in (
        (
            "--skip-flake8",
            skip_flake8,
            lambda k: uses_flake8(test_map[k]),
            "flake8",
        ),
        ("--skip-mypy", skip_mypy, lambda k: uses_mypy(test_map[k]), "mypy"),
        (
            "--skip-fn",
            skip_fn,
            lambda k: uses_function_check(test_map[k]),
            "allowed-functions",
        ),
        (
            "--skip-extra",
            skip_extra,
            lambda k: checks_extra_files(k, test_map[k], root_turn_in),
            "extra-files",
        ),
    ):
        if given and not any(applies(k) for k in sorted_paths):
            refuse(
                f"{flag} does not apply: {display_name} runs no {what} check.",
                f"Run again without {flag}.",
            )

    # Preflight the filtered set, not the whole module: asking for `ex00` must
    # not fail because some other exercise needs a tool this run never reaches.
    preflight(
        {k: test_map[k] for k in sorted_paths},
        skip_norm,
        skip_fn,
        skipped_python=[
            name
            for name, given in (("flake8", skip_flake8), ("mypy", skip_mypy))
            if given
        ],
    )
    python_verdicts.set_skip_mypy(skip_mypy)

    result = grade(
        test_map,
        test_module,
        dir_name,
        display_name,
        sorted_paths,
        root_turn_in,
        piscine,
        piscine_module,
        RunOptions(
            compact, skip_norm, skip_fn, skip_flake8, skip_mypy, skip_extra
        ),
    )
    raise Graded(
        EXIT_CODES.get(result.status, EXIT_NO_VERDICT),
        dict(
            project=dir_name,
            module=piscine_module,
            result=result,
            preview=bool(getattr(test_module, "PREVIEW", False)),
            skipped=[
                flag[len("--skip-"):]
                for flag, given in (
                    ("--skip-norm", skip_norm),
                    ("--skip-flake8", skip_flake8),
                    ("--skip-mypy", skip_mypy),
                    ("--skip-fn", skip_fn),
                    ("--skip-extra", skip_extra),
                )
                if given
            ],
            part=(
                "mandatory"
                if only_mandatory
                else "bonus" if only_bonus else "all"
            ),
        ),
    )
