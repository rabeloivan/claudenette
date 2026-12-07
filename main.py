import fnmatch
import glob
import importlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import time
import traceback

REPO = os.path.dirname(os.path.abspath(__file__))
LOCAL_DEPS = os.path.join(REPO, ".deps")
if os.path.isdir(LOCAL_DEPS):
    sys.path.insert(0, LOCAL_DEPS)
    # Let subprocesses importing norminette use the same local installation.
    os.environ["PYTHONPATH"] = LOCAL_DEPS + os.pathsep + os.environ.get("PYTHONPATH", "")
    os.environ["PATH"] = os.path.join(LOCAL_DEPS, "bin") + os.pathsep + os.environ.get("PATH", "")


# The verdict as an exit status, grep- and diff-style, so a script or a git
# hook can act on it without reading the output: 0 PASSED, 1 FAILED, and 2
# for no verdict - Status UNKNOWN, or a run that could not grade at all (not
# a module directory, an unknown option, no exercise matched, a missing
# tool). Every exit used to be 0 after grading and 1 before it, so FAILED
# and "could not run" looked the same and neither differed from PASSED.
EXIT_CODES = {"PASSED": 0, "FAILED": 1}
EXIT_NO_VERDICT = 2

# --help, in the GNU layout that shell completion (zsh's _gnu_generic) reads.
HELP_TEXT = """\
Usage: claudenette [OPTION]... [FILTER]...
Grade the 42 project in the current directory; the directory's name selects it.

Options:
  --compact     show the summary table only, without the details of each case
  --skip-norm   do not run norminette (the result is then UNKNOWN)
  --skip-fn     do not check forbidden functions (the result is then UNKNOWN)
  --version     print the Claudenette version and exit
  -h, --help    print this help and exit

Filters are substrings of exercise or function names: ex0 matches ex00 to ex09,
and 'claudenette ft_strchr ft_split' grades only those two functions.
A filtered run scores only what it ran.

Supported projects and statuses: https://github.com/rabeloivan/claudenette
"""

# Printed after the trailer: the preview line only for a module whose package
# sets PREVIEW = True, the report line for every module.
PREVIEW_NOTICE = "Preview module: not yet checked against a real submission, so a KO may be our mistake."
REPORT_LINE = "Wrong result? Report it: github.com/rabeloivan/claudenette/issues"


# Kept here, not imported from utils.ui (home_path): it runs before rich is known
# to be installed, when utils.ui cannot be imported.
def _tilde(path):
    home = os.path.expanduser("~")
    if path == home or path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


def install_lines():
    """The README's install and run commands, with this checkout's real paths.

    main.py runs from the student's directory, so a bare `requirements.txt`
    names a file that isn't there. The local installer works without sudo,
    system pip or venv support, including on managed campus machines.
    """
    return [
        f"python3 {_tilde(os.path.join(REPO, 'install.py'))}",
        "Dependencies are installed in this checkout; no sudo is required.",
        f"python3 {_tilde(os.path.join(REPO, 'main.py'))}",
    ]


try:
    from rich.console import Console
except ImportError:
    # rich is the one hard Python dependency, and this import is the very
    # first thing that can fail on a fresh clone - or when main.py is run by
    # a Python without the installed dependencies. A bare traceback doesn't
    # tell a student what to do about it.
    setup, install, run = install_lines()
    sys.stderr.write(
        "Claudenette needs the 'rich' package, which this Python doesn't have.\n\n"
        f"    {setup}\n    {install}\n\n"
        f"then run claudenette:\n\n    {run}\n"
    )
    sys.exit(EXIT_NO_VERDICT)

from utils.reporting import (
    exercise_report, function_report, start_compact_report, finish_compact_report,
    record_problem,
)
from utils.runner import RUNTIME_ISSUES, TestInconclusive, TestUnavailable
from tests.libft.harness_runner import check_student_definition
from tests.null_contracts import run_null_contracts
from tests.memory_contracts import run_memory_contracts
from tests.piscine_boundaries import run_boundary_contracts
from tests.piscine_presentation import PISCINE_MODULES, PiscinePresentation
from tests import python_verdicts

# Every supported project: its package under tests/, the directory names that select
# it (compared lowercased) and its output layout. Projects of many independent
# functions get one block per function ('blocks'); the rushes and bsq get a
# delimiter between stages ('delimited'); one program with helpers prints its stages
# in sequence, as ft_printf does (None). C00-C13 are matched exactly by
# PISCINE_DIRECTORY instead, so a lowercase 'c00' is not a project.
PROJECTS = {
    **{f'C{index:02}': ((), 'blocks') for index in range(14)},
    'shell00': (('shell00',), 'blocks'),
    'shell01': (('shell01',), 'blocks'),
    'rush00': (('rush00',), 'delimited'),
    'rush01': (('rush01',), 'delimited'),
    'rush02': (('rush02',), 'delimited'),
    'bsq': (('bsq',), 'delimited'),
    'piscine_reloaded': (('piscine_reloaded', 'piscine-reloaded'), 'blocks'),
    'libft': (('libft',), 'blocks'),
    'ft_printf': (('ft_printf',), None),
    'get_next_line': (('get_next_line',), None),
    'push_swap': (('push_swap',), None),
    **{f'python_module_{number}': ((f'python-module-{number.replace("_", "-")}', f'python_module_{number}',
                                    f'python{number.replace("_", "")}'), 'blocks')
       for number in ('00', '01', '02', '03', '04', '05', '05_bis', '06', '06_bis',
                      '07', '08', '09', '10')},
    'codexion': (('codexion',), None),
    'fly_in': (('fly-in', 'fly_in'), None),
    'call_me_maybe': (('call-me-maybe', 'call_me_maybe'), None),
    'a_maze_ing': (('a-maze-ing', 'a_maze_ing', 'amazeing'), None),
    'netpractice': (('netpractice', 'net_practice', 'net-practice'), None),
    'born2beroot': (('born2beroot', 'born2be_root', 'born2be-root'), None),
    'rag': (('rag-against-the-machine', 'rag_against_the_machine', 'rag'), None),
    'pac_man': (('pac-man', 'pac_man', 'pacman'), None),
    'inception': (('inception',), None),
    'treenity': (('treenity', 'tree_nity', 'tree-nity'), None),
}
PISCINE_DIRECTORY = re.compile(r'^C(0[0-9]|1[0-3])$')
PROJECT_OF_DIRECTORY = {name: package for package, (names, _) in PROJECTS.items() for name in names}
assert len(PROJECT_OF_DIRECTORY) == sum(len(names) for names, _ in PROJECTS.values())


# Piscine subjects that say "Norminette must be launched with the -R
# CheckForbiddenSourceHeader flag".
SOURCE_HEADER_RULE_MODULES = frozenset(['C00', 'C01', 'C02', 'C03', 'C04', 'C05', 'C06', 'C07', 'C09'])


def source_module_of(entry, module):
    """The Piscine module whose rules an entry reuses (Piscine Reloaded), else its own."""
    return (entry[3] if len(entry) == 4 else {}).get("source_module", module)


def output_layout(module_name):
    return PROJECTS[module_name.split('.')[-1]][1]
from utils import __version__
from utils.compiler import set_linked_sources
from utils.extra_files import check_no_extra_files
from utils.functions import check_allowed_functions
from utils import norminette
from utils.norminette import check_norminette
from utils import ui
from utils.ui import BANNER_WIDTH, print_final_summary, print_header

console = Console(width=BANNER_WIDTH)


def norminette_available():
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


def oracle_hint(tool):
    if sys.platform == "darwin":
        return f"{tool} ships with macOS, in /usr/bin - check that it is on your PATH"
    package = ORACLE_PACKAGES.get(tool)
    if package is None:
        return f"install the package providing {tool}"
    return f"{tool} should be provided by the campus ({package}); ask campus staff if missing"


def uses_norminette(entry):
    """Whether grading this mapping entry runs norminette at all."""
    options = entry[3] if len(entry) == 4 else {}
    if options.get("runner_checks_norm"):
        return True
    return not options.get("skip_precheck", False) and not options.get("python_precheck")


def preflight(test_map, skip_norm, skip_fn):
    python_modules = set()
    for entry in test_map.values():
        options = entry[3] if len(entry) == 4 else {}
        python_modules.update(options.get("requires_python_modules", []))
    missing_python = [name for name in sorted(python_modules)
                      if importlib.util.find_spec(name) is None]
    from tests import python_libraries
    student = set()
    for entry in test_map.values():
        options = entry[3] if len(entry) == 4 else {}
        student.update(options.get("requires_student_libraries", []))
    missing_python += python_libraries.missing(sorted(student))
    if missing_python:
        setup, install, run = install_lines()
        console.print()
        console.print("[deep_pink2]Claudenette can't grade without these tools:[/deep_pink2]")
        print()
        console.print(f"  [deep_pink2]missing:[/deep_pink2] {', '.join(missing_python)}", highlight=False)
        console.print(f"  [white]fix:[/white]     {setup}", highlight=False, soft_wrap=True)
        console.print(f"           {install}", highlight=False)
        console.print(f"  [white]then:[/white]    {run}", highlight=False, soft_wrap=True)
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
    missing_oracles = {}
    for key, entry in test_map.items():
        options = entry[3] if len(entry) == 4 else {}
        for tool in options.get("requires_tools", []):
            if shutil.which(tool) is None:
                missing_oracles.setdefault(tool, []).append(key)

    # Python entries (python_precheck) run flake8 instead of norminette and build no
    # C: they need neither cc, nm nor norminette.
    needs_c_toolchain = any(
        not (entry[3] if len(entry) == 4 else {}).get("skip_precheck", False)
        and not (entry[3] if len(entry) == 4 else {}).get("python_precheck", False)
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
        console.print(f"  [deep_pink2]missing:[/deep_pink2] {', '.join(missing_pip)}")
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
            console.print("  [white]fix:[/white]     install your distro's C toolchain")
            console.print(
                "           [bright_black]On 42 Ubuntu 22.04.5 these are campus tools; "
                "ask campus staff if missing. No sudo is required by Claudenette.[/bright_black]"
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
            "[bright_black]Grading without these would report PASSED for checks that "
            "never ran.[/bright_black]"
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
            "[bright_black]There is no flag for this one - the exercise is graded "
            "against that tool's own output.[/bright_black]"
        )
        # This Python evidently has what claudenette needs, so the example
        # repeats it in the command shown to the user.
        this_run = f"{_tilde(sys.executable)} {_tilde(os.path.join(REPO, 'main.py'))}"
        console.print(
            "[bright_black]Grade the rest meanwhile by naming exercises, e.g. "
            f"`{this_run} ex00 ex01`.[/bright_black]",
            highlight=False,
        )
    print()
    sys.exit(EXIT_NO_VERDICT)


def turned_in_headers(key, test_map):
    """Headers beside a file key that are not mapping keys themselves.

    ft_list.h (every C12 exercise), ft_btree.h (C13) and the headers of the
    Makefile-built exercises are turned in and must follow the norm, but only
    keys were ever norminetted - a header breaking the norm scored OK, where
    the norm applies to every file. A directory key needs none of this:
    norminette already recurses into it.
    """
    here = os.path.dirname(key) or "."
    keys = {os.path.normpath(k) for k in test_map}
    return [
        os.path.join(here, name)
        for name in sorted(os.listdir(here))
        if name.endswith(".h") and os.path.normpath(os.path.join(here, name)) not in keys
    ]


def get_current_exercise_mapping():
    current_dir = os.path.basename(os.getcwd())

    # Project directories (unlike C00-C13) aren't consistently cased across
    # campuses/students (e.g. "Rush00"): the package on disk is lowercase, so the
    # name is normalized for the lookup while the user's actual directory name is
    # reported everywhere else.
    if PISCINE_DIRECTORY.match(current_dir):
        package_name = current_dir
    elif current_dir.lower() in PROJECT_OF_DIRECTORY:
        package_name = PROJECT_OF_DIRECTORY[current_dir.lower()]
    else:
        return None, current_dir, None

    try:
        module = importlib.import_module(f"tests.{package_name}")
        mapping = module.get_mapping()
        return mapping, current_dir, module

    except ImportError as exc:
        missing_module = (exc.name or "").split(".")[0]
        if missing_module and missing_module not in ("tests", "utils"):
            # A package installed by install.py (PyYAML arrived with Inception): an
            # update with git pull alone leaves it out. The checkout itself is fine.
            setup, _, run = install_lines()
            for line in (f"Error: '{current_dir}' needs the '{missing_module}' package.",
                         "Install Claudenette's dependencies again:", setup,
                         "then run claudenette:", run):
                style = "deep_pink2" if line.startswith("Error") else "white"
                console.print(f"[{style}]{line:^{BANNER_WIDTH}s}[/{style}]", highlight=False,
                              soft_wrap=True)
            sys.exit(EXIT_NO_VERDICT)
        error_msg = f"Error: Could not load configuration for '{current_dir}'."
        # Resolved from this file rather than hardcoded: the repo is named
        # lowercase 'claudenette', which a capital-C literal got away with
        # only on macOS's case-insensitive filesystem - and 42's clusters
        # run Linux. This also stays correct if the clone lives elsewhere.
        repo_root = os.path.dirname(os.path.abspath(__file__))
        missing_path = _tilde(os.path.join(repo_root, "tests", package_name, "__init__.py"))
        console.print(f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]")
        console.print(f"[white]{'This checkout is incomplete; this file is missing:':^{BANNER_WIDTH}s}[/white]")
        console.print(f"[white]{missing_path:^{BANNER_WIDTH}s}[/white]", highlight=False, soft_wrap=True)
        console.print(f"[white]{'Update or clone claudenette again.':^{BANNER_WIDTH}s}[/white]")
        sys.exit(EXIT_NO_VERDICT)

    except AttributeError:
        error_msg = f"Error: {current_dir} module is missing 'get_mapping()' function."
        fix_msg = "This is a bug in claudenette. Please report it: github.com/rabeloivan/claudenette/issues"
        console.print(f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]")
        console.print(f"[white]{fix_msg:^{BANNER_WIDTH}s}[/white]")
        sys.exit(EXIT_NO_VERDICT)


if __name__ == "__main__":
    # Answers from anywhere, before the banner and the submission-directory check.
    if "--help" in sys.argv[1:] or "-h" in sys.argv[1:]:
        print(HELP_TEXT, end="")
        sys.exit(0)
    if "--version" in sys.argv[1:]:
        print(f"Claudenette version {__version__}")
        sys.exit(0)
    print_header()

    test_map, dir_name, test_module = get_current_exercise_mapping()

    if test_map is None:
        # The directory name selects the module; the list of names lives in the
        # README and --help, where it does not wrap over seven centered lines.
        error_msg = f"Current directory '{dir_name}' is not a supported project."
        fix_msg = "Run claudenette from the project directory (e.g. C00, libft, python-module-00); see --help."
        console.print(f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]")
        console.print(f"[white]{fix_msg:^{BANNER_WIDTH}s}[/white]")
        sys.exit(EXIT_NO_VERDICT)

    # Each subject names its own norminette flags; see utils/norminette.py.
    norminette.DEFAULT_RULES[:] = (["CheckForbiddenSourceHeader"]
                                   if test_module.__name__.split('.')[-1] in SOURCE_HEADER_RULE_MODULES
                                   else [])

    if re.match(r"^C(0[0-9]|1[0-3])$", dir_name):
        display_name = f"{dir_name[0]} {dir_name[1:]}"
    else:
        display_name = dir_name
    # Flags are pulled out by name rather than via argparse so the existing
    # "everything else is a substring filter" behaviour stays exactly as it
    # was (filters are matched against mapping keys, which never start with
    # a dash).
    argv = sys.argv[1:]
    skip_norm = "--skip-norm" in argv
    skip_fn = "--skip-fn" in argv
    compact = "--compact" in argv

    unknown_flags = [
        a for a in argv if a.startswith("-")
        and a not in ("--skip-norm", "--skip-fn", "--compact", "--version")
    ]
    if unknown_flags:
        error_msg = f"Unknown option: {' '.join(unknown_flags)}"
        console.print(f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]")
        fix_msg = "Valid options: --skip-norm, --skip-fn, --compact, --version, --help"
        console.print(f"[white]{fix_msg:^{BANNER_WIDTH}s}[/white]")
        sys.exit(EXIT_NO_VERDICT)

    targets = [a for a in argv if not a.startswith("-")]
    # Most modules use exercise-name order; libft follows the subject order.
    sorted_paths = (
        list(test_map) if getattr(test_module, "PRESERVE_ORDER", False) else sorted(test_map)
    )

    if targets:
        filtered_paths = []

        for path in sorted_paths:
            if any(t in path or t in test_map[path][0] for t in targets):
                filtered_paths.append(path)

        if not filtered_paths:
            error_msg = f"No exercises matched '{' '.join(targets)}'."
            fix_msg = "Filters match exercise or function names; run without filters to grade everything."
            console.print(f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]")
            console.print(f"[white]{fix_msg:^{BANNER_WIDTH}s}[/white]")
            sys.exit(EXIT_NO_VERDICT)

        sorted_paths = filtered_paths

    # --skip-norm bypasses norminette only. Where no selected exercise runs it
    # (shell exercises, a lone Makefile, the Python modules, whose flake8 is a
    # required style check), the flag would merely hide that nothing was skipped.
    if skip_norm and not any(uses_norminette(test_map[k]) for k in sorted_paths):
        error_msg = f"--skip-norm does not apply: {display_name} runs no norminette check."
        console.print(f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]")
        fix_msg = "Run again without --skip-norm."
        console.print(f"[white]{fix_msg:^{BANNER_WIDTH}s}[/white]")
        sys.exit(EXIT_NO_VERDICT)

    # Preflight the filtered set, not the whole module: asking for `ex00` must
    # not fail because some other exercise needs a tool this run never reaches.
    preflight({k: test_map[k] for k in sorted_paths}, skip_norm, skip_fn)

    console.print(
        f"[sea_green2]{'Generating test for ' + display_name + '...':^{BANNER_WIDTH}s}[/sea_green2]",
        highlight=False,
    )
    print()

    start_time = time.time()
    results: list[tuple[str, str]] = []
    # Display names of any separately evaluated entries, kept out of the
    # mandatory score streak. Libft 19.3 has no such entries.
    bonus_names = set()
    inconclusive_entries = set()
    bonus_blocked = False
    # What rush00 was told - see rush00_printed_own_summary below.
    rush00_precheck_ok = False
    last_was_grouped = False
    piscine_module = test_module.__name__.split('.')[-1]
    piscine = piscine_module in PISCINE_MODULES
    # Reloaded entries present themselves as the Piscine module their test comes from.
    presenters = {path: PiscinePresentation(source_module_of(test_map[path], piscine_module), path,
                                            (test_map[path][3] if len(test_map[path]) == 4 else {})
                                            .get('presentation_name'))
                  for path in sorted_paths} if piscine else {}
    display_names = {test_map[path][0]: presenter.name for path, presenter in presenters.items()}
    if compact:
        start_compact_report([display_names.get(test_map[path][0], test_map[path][0]) for path in sorted_paths])

    # The Piscine turns in exNN/ directories: anything else at the repository
    # root (an output capture, a stray file) is an extra file for every exercise,
    # as bsq's root check already makes it. Built from the whole module, so a
    # filtered run does not report the other exercises' directories.
    # The same holds for any module whose every entry lives in a subdirectory
    # (Python Modules 00-05 and 08-10); modules that already check the whole
    # tree recursively need nothing more.
    # An entry sits in a subdirectory when its key has one (ex0/file.py) or names
    # the directory every one of its files lives in (Python Modules 08-10: 'ex0').
    def entry_top(path, entry):
        parts = os.path.normpath(path).split(os.sep)
        if len(parts) > 1 or piscine:
            return parts[0]
        files = (entry[3] if len(entry) == 4 else {}).get('source_files') or []
        if files and all(os.path.normpath(f).split(os.sep)[0] == path for f in files):
            return path
        return None

    # Whether the last unit's output already ends with a blank line (a PASS/FAIL
    # summary, Missing file, not implemented): the notes then add no second one.
    last_block_gap = False
    root_turn_in = None
    tops = {entry_top(path, entry) for path, entry in test_map.items()}
    recursive = any((entry[3] if len(entry) == 4 else {}).get('recursive_extra_files')
                    for entry in test_map.values())
    if None not in tops and '.' not in tops and not recursive:
        root_turn_in = sorted(tops)

    for student_file_path in sorted_paths:
        with exercise_report(lambda: results[-1], compact=compact,
                             concise=True,
                             presenter=presenters.get(student_file_path),
                             stages=output_layout(test_module.__name__)):
            mapping_entry = test_map[student_file_path]
            if len(mapping_entry) == 4:
                ex_name, run_func, allowed_fns, options = mapping_entry
            else:
                ex_name, run_func, allowed_fns = mapping_entry
                options = {}
            contract_module = source_module_of(mapping_entry, test_module.__name__.split(".")[-1])
            set_linked_sources(options.get("link_sources", ()))
            extra_norm_rules = options.get("norm_rules")
            extra_compile_flags = options.get("compile_flags")
            skip_precheck = options.get("skip_precheck", False)
            extra_allowed_files = options.get("allowed_files")
            strict_symbols = options.get("strict_symbols")
            if options.get("bonus", False):
                bonus_names.add(ex_name)
            # SKIPPED counts as complete here: every check that ran passed, and
            # the user chose --skip-norm/--skip-fn knowing the risk. The bonus
            # is still graded but awards no points (see print_final_summary).
            mandatory = [status for name, status in results if name not in bonus_names]
            # An entry UNKNOWN only by an inconclusive check passed every graded case.
            if options.get("requires_mandatory") and any(
                status not in ("OK", "SKIPPED") and name not in inconclusive_entries
                for name, status in results if name not in bonus_names
            ):
                if not bonus_blocked:
                    console.print("[bright_black]Bonus requires a complete mandatory pass.[/bright_black]")
                bonus_blocked = True
                # A mandatory part that could not be checked (UNKNOWN) says
                # nothing against the bonus: it is unknown too, not KO.
                unchecked = all(status in ("OK", "SKIPPED", "UNKNOWN") for status in mandatory)
                results.append((ex_name, "UNKNOWN" if unchecked else "KO"))
                last_block_gap = False
                continue

            # TODO is checked BEFORE the file-exists test on purpose. An exercise
            # claudenette has no test for can't be graded whether the student
            # turned it in or not, and checking existence first would report the
            # grader's own gap as "Missing file: ..." - blaming the student for
            # something they may well have done. TODO is the honest status, and
            # it's the only way that branch is reachable at all for an exercise
            # whose deliverable isn't present.
            if run_func is None:
                if not last_was_grouped:
                    console.print("-" * BANNER_WIDTH, style="bright_black")
                    print()

                console.print(
                    f"[yellow]Test for {student_file_path} not implemented yet.[/yellow]"
                )
                results.append((ex_name, "TODO"))
                print()
                last_was_grouped = True
                last_block_gap = True
                continue

            required_paths = list(dict.fromkeys([student_file_path] + options.get("source_files", [])))
            missing_paths = [path for path in required_paths if not os.path.exists(path)]
            # A directory key holding nothing but .git (an empty repository root,
            # say) turned nothing in: ABSENT, not the linter's verdict on no files.
            empty = (not missing_paths and os.path.isdir(student_file_path)
                     and not [entry for entry in os.listdir(student_file_path) if entry != ".git"])
            if missing_paths or empty:
                if not last_was_grouped:
                    console.print("-" * BANNER_WIDTH, style="bright_black")
                    print()

                if empty:
                    shown = os.path.basename(os.getcwd()) if student_file_path == "." else student_file_path
                    console.print(f"[deep_pink2]Nothing turned in: {shown} is empty[/deep_pink2]")
                else:
                    console.print(f"[deep_pink2]Missing file: {', '.join(missing_paths)}[/deep_pink2]")
                results.append((ex_name, "ABSENT"))
                print()
                last_was_grouped = True
                last_block_gap = True
                continue

            last_was_grouped = False
            console.print("-" * BANNER_WIDTH, style="bright_black")
            print()

            # "You must not leave any additional files..." applies regardless
            # of whether this exercise is C at all, so this check is entirely
            # independent of skip_precheck. Directory-keyed mappings (rush01's
            # "ex00", bsq's ".") have no single "the primary file" to default
            # to, so they rely entirely on an explicit allowed_files pattern
            # list; a file-keyed mapping always at least allows itself.
            if os.path.isdir(student_file_path):
                check_dir = student_file_path
                allowed_set = extra_allowed_files
            else:
                check_dir = os.path.dirname(student_file_path) or "."
                explicit = list(extra_allowed_files or [])
                own_name = os.path.basename(student_file_path)
                # A file key implicitly allows itself, which is what makes the
                # check work for a Piscine exercise that declares no list at all.
                # Skip the prefix when the explicit list already matches the file:
                # libft's shared list covers every key through "ft_*.c", so
                # prepending added nothing except a different first entry per key -
                # which printed "allowed: Makefile, Makefile, ..." and, worse, made
                # 45 identical checks look distinct so none could be cached.
                if any(fnmatch.fnmatch(own_name, pattern) for pattern in explicit):
                    allowed_set = explicit
                else:
                    allowed_set = [own_name] + explicit

            root_passed = check_no_extra_files(
                '.', root_turn_in, turn_in_files=[f'{top}/' for top in root_turn_in],
            ) if root_turn_in else True
            files_passed = check_no_extra_files(
                check_dir, allowed_set, turn_in_files=options.get('turn_in_files'),
                recursive=options.get('recursive_extra_files', False),
            ) if allowed_set else True
            files_passed = root_passed and files_passed

            if options.get("python_precheck"):
                norm_passed, fns_passed = test_module.check_prechecks(
                    required_paths, skip_norm=skip_norm, skip_fn=skip_fn,
                )
                checks_bypassed = skip_norm or skip_fn
            elif skip_precheck:
                # Norminette and "allowed functions" are C-specific concepts
                # (style rules, nm -u on a compiled object) - for an exercise
                # whose deliverable isn't C at all (a shell one-liner, a
                # filesystem artifact), running them isn't just unnecessary,
                # it's a category error, even though they happen to no-op
                # harmlessly rather than misfire. Neither check means anything
                # for these exercises, so skip both entirely instead of relying
                # on the no-op.
                norm_passed = True
                fns_passed = True
                checks_bypassed = False
            else:
                # skip_precheck means "this check doesn't apply here"; --skip-norm
                # / --skip-fn mean "it applies but the student chose not to run
                # it". Only the second is dishonest to report as a plain OK, so
                # only the second sets checks_bypassed - see the ladder below.
                #
                # A key that is neither C source nor a directory of it - the
                # Makefile of C10, C11 ex05 and rush02, C09's libft_creator.sh -
                # has no norm and no symbols of its own; each of those tests runs
                # norminette and nm on the sources itself. Handing the Makefile to
                # norminette only ever worked by accident: every version prints
                # "'Makefile' is not valid C or C header file", 3.3.59 exited 0 on
                # it, and 3.3.60 exits 1 - which made every one of those exercises
                # NORM ERR on a fresh install. skip_precheck would be the wrong
                # fix: it also tells preflight() the module needs no toolchain,
                # and these tests do need norminette, cc and nm for their sources.
                key_is_source = bool(options.get("source_files")) or os.path.isdir(student_file_path) or student_file_path.endswith(
                    (".c", ".h")
                )
                if skip_norm or not key_is_source or options.get("runner_checks_norm"):
                    norm_passed = True
                else:
                    norm_passed = True
                    for source in options.get("source_files", [student_file_path]):
                        norm_passed = check_norminette(source, extra_rules=extra_norm_rules) and norm_passed
                if not skip_norm and not os.path.isdir(student_file_path) and not options.get("source_files"):
                    for header in turned_in_headers(student_file_path, test_map):
                        norm_passed = (
                            check_norminette(header, extra_rules=extra_norm_rules)
                            and norm_passed
                        )
                # Shown in the same stage; their verdicts count later, where the
                # runner checks them again from the cache.
                display_sources = sorted({
                    path for pattern in options.get("display_sources", ())
                    for path in glob.glob(os.path.join(os.path.dirname(student_file_path), pattern))})
                if not skip_norm and key_is_source:
                    for source in display_sources:
                        check_norminette(source, extra_rules=extra_norm_rules)

                if (skip_fn or not key_is_source or options.get("runner_checks_symbols")
                        or options.get("runner_checks_functions")):
                    fns_passed = True
                else:
                    fns_passed = True
                    for variant_index, flags in enumerate(options.get("compile_variants", [extra_compile_flags])):
                        for source in options.get("source_files", [student_file_path]):
                            fns_passed = check_allowed_functions(
                                source, allowed_fns, extra_flags=flags,
                                strict_symbols=strict_symbols,
                                announce=variant_index == 0,
                            ) and fns_passed
                    for source in display_sources:
                        check_allowed_functions(source, allowed_fns, strict_symbols=strict_symbols)

                checks_bypassed = skip_norm or skip_fn
            runner_norm_results = {}
            runner_function_results = []

            def check_runner_norm(source):
                runner_norm_results[os.path.abspath(source)] = check_norminette(
                    source, extra_rules=extra_norm_rules,
                )

            def check_runner_functions():
                for variant_index, flags in enumerate(options.get("compile_variants", [extra_compile_flags])):
                    for source in options.get("source_files", [student_file_path]):
                        runner_function_results.append(check_allowed_functions(
                            source, allowed_fns, extra_flags=flags,
                            strict_symbols=strict_symbols, announce=variant_index == 0,
                        ))

            # run_func is student-controlled code and test code alike - either
            # side can raise (a harness that isn't defensive about malformed
            # program output, e.g. tests/C12/ex15, or a genuine bug in the test
            # itself). Uncaught, that exception used to kill the whole process,
            # silently leaving every later exercise ungraded with no indication
            # why. Catch it, report it plainly, and let the existing priority
            # ladder below fold it in like any other failure.
            crashed = False
            unavailable = False
            python_verdicts.reset()
            summaries_before = ui.SUMMARIES_PRINTED
            with function_report(os.path.splitext(os.path.basename(student_file_path))[0],
                                 enabled=student_file_path.endswith(".c") and dir_name.lower() != "rush00") as group:
                try:
                    implementation_available = (
                        dir_name.lower() != "libft"
                        or not student_file_path.endswith(".c")
                        or check_student_definition(
                            student_file_path, os.path.splitext(os.path.basename(student_file_path))[0]
                        )
                    )
                    tests_passed = False
                    if implementation_available:
                        if dir_name.lower() == "rush00":
                            # rush00 prints its own summary block instead of using the
                            # generic one, so it's the only run_func that has to be told
                            # the precheck verdict - otherwise a norm/forbidden failure
                            # here is computed and then discarded. See run_C_rush00.
                            #
                            # Everything that can stop the status being OK/KO belongs in
                            # it. Leaving out the extra-files verdict and the --skip-*
                            # bypass printed rush00's own "Status: PASSED" followed by
                            # the generic "FAILED" or "UNKNOWN" - two contradicting
                            # verdicts, the first of which was the one a reader saw.
                            rush00_precheck_ok = (
                                files_passed and norm_passed and fns_passed and not checks_bypassed
                            )
                            tests_passed = run_func(student_file_path, precheck_ok=rush00_precheck_ok)
                        elif options.get("runner_checks_functions"):
                            tests_passed = run_func(
                                student_file_path,
                                norm_check=None if skip_norm else check_runner_norm,
                                function_check=None if skip_fn else check_runner_functions,
                            )
                        elif options.get("runner_checks_norm"):
                            tests_passed = run_func(
                                student_file_path, check_symbols=not skip_fn,
                                norm_check=None if skip_norm else check_runner_norm,
                            )
                        elif options.get("runner_checks_symbols"):
                            tests_passed = run_func(student_file_path, check_symbols=not skip_fn)
                        else:
                            tests_passed = run_func(student_file_path)
                        boundary_passed = run_boundary_contracts(contract_module, student_file_path)
                        tests_passed = tests_passed and boundary_passed
                        null_passed = run_null_contracts(contract_module, student_file_path, options)
                        memory_passed = run_memory_contracts(contract_module, student_file_path, options)
                        tests_passed = tests_passed and null_passed and memory_passed and not RUNTIME_ISSUES
                    if group is not None:
                        group.success = tests_passed
                except TestInconclusive as exc:
                    # Every case ran and none failed; one finding has no verdict.
                    # Its case is already shown; the explanation follows the status.
                    unavailable = True
                    tests_passed = True
                    if group is not None:
                        group.success = True
                        group.inconclusive = True
                    record_problem('inconclusive', str(exc))
                    inconclusive_entries.add(ex_name)
                    ui.INCONCLUSIVE_ENTRIES.add(ex_name)
                    ui.INCONCLUSIVE_NOTES.append(str(exc))
                except TestUnavailable as exc:
                    unavailable = True
                    if group is not None:
                        group.unavailable = True
                    record_problem('environment', str(exc))
                    print()
                    console.print(f'Test unavailable: {exc}', style='yellow', markup=False)
                except Exception as exc:
                    if group is not None:
                        group.success = False
                    crashed = True
                    tests_passed = False
                    console.print(
                        f"[deep_pink2]Error: the test itself crashed "
                        f"({type(exc).__name__}: {exc})[/deep_pink2]",
                        highlight=False,
                    )
                    console.print(
                        "[deep_pink2]This is a bug in claudenette's test for this "
                        "exercise, not necessarily your submission.[/deep_pink2]"
                    )
                    print()
                    traceback.print_exc()

            # A header, Makefile or script whose harness did not build returns
            # before printing its summary (only .c units have a grouped one):
            # close the block as any other unit does.
            if (piscine and group is None and dir_name.lower() != "rush00" and not tests_passed
                    and not unavailable and not crashed and ui.SUMMARIES_PRINTED == summaries_before):
                ui.print_exercise_result(student_file_path, 0, 0)
            last_block_gap = ui.SUMMARIES_PRINTED != summaries_before

            # Complete source prechecks even if an unavailable/crashed runner
            # stopped before reaching its header or runtime presentation stage.
            if options.get("runner_checks_norm") and not skip_norm:
                for source in options.get("source_files", [student_file_path]):
                    if os.path.abspath(source) not in runner_norm_results:
                        check_runner_norm(source)
                norm_passed = all(runner_norm_results.values())

            if options.get("runner_checks_functions") and not skip_fn:
                if not runner_function_results:
                    check_runner_functions()
                fns_passed = all(runner_function_results)

            # Python modules: flake8 is their style check (FLAKE8 ERR, NORM ERR's rank)
            # and mypy, when the subject asks for it, outranks the behavior tests.
            python_entry = bool(options.get("python_precheck"))
            if not files_passed:
                results.append((ex_name, "EXTRA FILES"))
            elif not norm_passed:
                results.append((ex_name, "FLAKE8 ERR" if python_entry else "NORM ERR"))
            elif not fns_passed:
                results.append((ex_name, "FORBIDDEN FN"))
            elif python_entry and python_verdicts.mypy_failed():
                results.append((ex_name, "MYPY ERR"))
            elif crashed:
                results.append((ex_name, "CRASH"))
            elif unavailable and not (ex_name in inconclusive_entries and checks_bypassed):
                # A skipped check outranks an inconclusive one: SKIPPED, note kept.
                results.append((ex_name, "UNKNOWN"))
            elif not tests_passed:
                results.append((ex_name, "KO"))
            elif checks_bypassed:
                # Everything that actually ran passed - but a check the student
                # asked to skip might not have. Reporting OK here would recreate
                # exactly the false-PASSED that preflight() exists to prevent,
                # so it gets its own status: not a failure, just not vouched for.
                results.append((ex_name, "SKIPPED"))
            else:
                results.append((ex_name, "OK"))

    if compact:
        finish_compact_report()

    # rush00 prints its own multi-variant Result/Final score/Status block
    # inline (see run_C_rush00) since its real grading - a per-team random
    # draw across 5 variants with a >100% bonus mechanic - doesn't fit the
    # generic one-name-per-mapping-key summary below.
    #
    # It prints that block exactly when it was handed a clean precheck and
    # ran to the end - so this asks what it was told rather than reading it
    # back from the status. The status alone was wrong once: with a check
    # bypassed and a variant failing, KO outranks SKIPPED, rush00 had been
    # told to stay quiet, and neither summary printed - no Result, no
    # Status. ABSENT and TODO never call run_func, and CRASH raised before
    # the block; EXTRA FILES / NORM ERR / FORBIDDEN FN / SKIPPED all mean it
    # was told to stay quiet, so the generic summary reports the real
    # verdict instead of a misleading "125% PASSED".
    rush00_printed_own_summary = (
        dir_name.lower() == "rush00"
        and rush00_precheck_ok
        and results
        and results[0][1] in ("OK", "KO")
    )

    # Right above the score, where it can't be missed - the whole point of
    # SKIPPED is that the student knows this run doesn't predict the real
    # moulinette.
    # Advisories: requirements a module can check but that don't decide the
    # grade - a program cannot judge what libft's README.md says.
    # They print right above the score, in the same yellow as the warnings
    # below, and never touch it. A module opts in with get_advisories(),
    # which runs with the student's directory as cwd, like get_mapping().
    get_advisories = getattr(test_module, "get_advisories", None)
    advisories = get_advisories() if callable(get_advisories) else []
    if advisories:
        if compact or not last_block_gap:
            print()
        for line in advisories:
            console.print(f"[yellow]Note: {line}[/yellow]", highlight=False)

    if skip_norm or skip_fn:
        bypassed = []
        if skip_norm:
            bypassed.append("norminette (--skip-norm)")
        if skip_fn:
            bypassed.append("allowed functions (--skip-fn)")
        print()
        console.print(
            f"[yellow]Warning: did not check {', '.join(bypassed)}.[/yellow]"
        )
        console.print(
            "[yellow]Exercises marked SKIPPED passed the checks that ran, but this "
            "score does not[/yellow]"
        )
        console.print("[yellow]predict the real moulinette.[/yellow]")

    if rush00_printed_own_summary:
        # run_C_rush00 returns score > 0, the same test its Status uses.
        status = "PASSED" if results[0][1] == "OK" else "FAILED"
    else:
        visible_results = [(display_names.get(name, name), result) for name, result in results]
        status = print_final_summary(visible_results, bonus_names=bonus_names, compact=compact,
                                     score_unit='%' if dir_name.lower() == 'rush00' else '/100')
        if ui.INCONCLUSIVE_NOTES:
            print()
        for note in ui.INCONCLUSIVE_NOTES:
            console.print(f"[yellow]Note: {note}[/yellow]", highlight=False)

    elapsed = time.time() - start_time
    console.print(
        f"\n[bright_black]Test completed. Total elapsed time: {elapsed:.2f}s.[/bright_black]",
        highlight=False,
    )
    trailer = "Claudenette is a test automation tool. Its score is not an official Moulinette grade."
    console.print(f"\n[orange3]{trailer:^{BANNER_WIDTH}s}[/orange3]", highlight=False)
    notice = (PREVIEW_NOTICE, REPORT_LINE) if getattr(test_module, "PREVIEW", False) else (REPORT_LINE,)
    for line in notice:
        console.print(f"[orange3]{line:^{BANNER_WIDTH}s}[/orange3]", highlight=False)

    sys.exit(EXIT_CODES.get(status, EXIT_NO_VERDICT))
