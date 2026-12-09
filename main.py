import os
import sys

REPO = os.path.dirname(os.path.abspath(__file__))
LOCAL_DEPS = os.path.join(REPO, ".deps")
if os.path.isdir(LOCAL_DEPS):
    sys.path.insert(0, LOCAL_DEPS)
    # Let subprocesses importing norminette use the same local installation.
    os.environ["PYTHONPATH"] = (
        LOCAL_DEPS + os.pathsep + os.environ.get("PYTHONPATH", "")
    )
    os.environ["PATH"] = (
        os.path.join(LOCAL_DEPS, "bin")
        + os.pathsep
        + os.environ.get("PATH", "")
    )

from utils.bootstrap import (  # noqa: E402,F401
    EXIT_CODES, EXIT_NO_VERDICT, install_lines)

try:
    import rich  # noqa: F401
except ImportError:
    # rich is the one hard Python dependency, and this import is the very
    # first thing that can fail on a fresh clone - or when main.py is run by
    # a Python without the installed dependencies. A bare traceback doesn't
    # tell a student what to do about it.
    setup, install, run_line = install_lines()
    sys.stderr.write(
        "Claudenette needs the 'rich' package, which this Python doesn't"
        f" have.\n\n    {setup}\n    {install}\n\nthen run claudenette:\n\n   "
        f" {run_line}\n"
    )
    sys.exit(EXIT_NO_VERDICT)

# The entry point only: the command line lives in utils/cli.py, the grading
# loop in utils/grading.py. Re-exported for the developer tools that import
# main.
import importlib  # noqa: E402,F401
import shutil  # noqa: E402,F401
from utils.cli import HELP_TEXT, main, run  # noqa: E402,F401
from utils.grading import PREVIEW_NOTICE, REPORT_LINE  # noqa: E402,F401
from utils.preflight import (  # noqa: E402,F401
    norminette_available, oracle_hint, preflight)
from utils.projects import (  # noqa: E402,F401
    PISCINE_DIRECTORY,
    PROJECTS,
    PROJECT_OF_DIRECTORY,
    get_current_exercise_mapping,
    output_layout,
)
from utils.spec import (  # noqa: E402,F401
    TestSpec, source_module_of, turned_in_headers, uses_norminette,
)

if __name__ == "__main__":
    run(sys.argv[1:])
