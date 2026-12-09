"""The supported projects: which directory name selects which tests/
package."""
import importlib
import os
import re
import sys
from types import ModuleType
from typing import Optional

from rich.console import Console

from utils.bootstrap import EXIT_NO_VERDICT, _tilde, install_lines
from utils.spec import TestMap
from utils.ui import BANNER_WIDTH

console = Console(width=BANNER_WIDTH)

# Every supported project: its package under tests/, the directory names that
# select it (compared lowercased) and its output layout. Projects of many
# independent functions get one block per function ('blocks'); the rushes and
# bsq get a delimiter between stages ('delimited'); one program with helpers
# prints its stages in sequence, as ft_printf does (None). C00-C13 are matched
# exactly by PISCINE_DIRECTORY instead, so a lowercase 'c00' is not a project.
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
    **{
        f'python_module_{number}': (
            (
                f'python-module-{number.replace("_", "-")}',
                f'python_module_{number}',
                f'python{number.replace("_", "")}',
            ),
            'blocks',
        )
        for number in (
            '00',
            '01',
            '02',
            '03',
            '04',
            '05',
            '05_bis',
            '06',
            '06_bis',
            '07',
            '08',
            '09',
            '10',
        )
    },
    'codexion': (('codexion',), None),
    'fly_in': (('fly-in', 'fly_in'), None),
    'call_me_maybe': (('call-me-maybe', 'call_me_maybe'), None),
    'a_maze_ing': (('a-maze-ing', 'a_maze_ing', 'amazeing'), None),
    'netpractice': (('netpractice', 'net_practice', 'net-practice'), None),
    'born2beroot': (('born2beroot', 'born2be_root', 'born2be-root'), None),
    'rag': (
        ('rag-against-the-machine', 'rag_against_the_machine', 'rag'),
        None,
    ),
    'pac_man': (('pac-man', 'pac_man', 'pacman'), None),
    'inception': (('inception',), None),
    'treenity': (('treenity', 'tree_nity', 'tree-nity'), None),
    'tap': (('tap', 'the-answer-protocol', 'the_answer_protocol'), None),
    'agent_smith': (('agent-smith', 'agent_smith', 'agentsmith'), None),
}


PISCINE_DIRECTORY = re.compile(r'^C(0[0-9]|1[0-3])$')


PROJECT_OF_DIRECTORY = {
    name: package for package, (names, _) in PROJECTS.items() for name in names
}
assert len(PROJECT_OF_DIRECTORY) == sum(
    len(names) for names, _ in PROJECTS.values()
)


# Piscine subjects that say "Norminette must be launched with the -R
# CheckForbiddenSourceHeader flag".
SOURCE_HEADER_RULE_MODULES = frozenset(
    ['C00', 'C01', 'C02', 'C03', 'C04', 'C05', 'C06', 'C07', 'C09']
)


def output_layout(module_name: str) -> Optional[str]:
    """Return the output layout registered for a test module."""
    return PROJECTS[module_name.split('.')[-1]][1]


def get_current_exercise_mapping() -> (
    tuple[Optional[TestMap], str, Optional[ModuleType]]
):
    """Select the test module from the working directory and load its
    mapping.
    """
    current_dir = os.path.basename(os.getcwd())

    # Project directories (unlike C00-C13) aren't consistently cased across
    # campuses/students (e.g. "Rush00"): the package on disk is lowercase, so
    # the name is normalized for the lookup while the user's actual directory
    # name is reported everywhere else.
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
            # A package installed by install.py (PyYAML arrived with
            # Inception): an update with git pull alone leaves it out. The
            # checkout itself is fine.
            setup, _, run = install_lines()
            for line in (
                (
                    f"Error: '{current_dir}' needs the '{missing_module}'"
                    " package."
                ),
                "Install Claudenette's dependencies again:",
                setup,
                "then run claudenette:",
                run,
            ):
                style = "deep_pink2" if line.startswith("Error") else "white"
                console.print(
                    f"[{style}]{line:^{BANNER_WIDTH}s}[/{style}]",
                    highlight=False,
                    soft_wrap=True,
                )
            sys.exit(EXIT_NO_VERDICT)
        error_msg = f"Error: Could not load configuration for '{current_dir}'."
        # Resolved from this file rather than hardcoded: the repo is named
        # lowercase 'claudenette', which a capital-C literal got away with
        # only on macOS's case-insensitive filesystem - and 42's clusters
        # run Linux. This also stays correct if the clone lives elsewhere.
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        missing_path = _tilde(
            os.path.join(repo_root, "tests", package_name, "__init__.py")
        )
        console.print(f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]")
        incomplete = 'This checkout is incomplete; this file is missing:'
        console.print(f"[white]{incomplete:^{BANNER_WIDTH}s}[/white]")
        console.print(
            f"[white]{missing_path:^{BANNER_WIDTH}s}[/white]",
            highlight=False,
            soft_wrap=True,
        )
        again = 'Update or clone claudenette again.'
        console.print(f"[white]{again:^{BANNER_WIDTH}s}[/white]")
        sys.exit(EXIT_NO_VERDICT)

    except AttributeError:
        error_msg = (
            f"Error: {current_dir} module is missing 'get_mapping()' function."
        )
        fix_msg = (
            "This is a bug in claudenette. Please report it:"
            " github.com/rabeloivan/claudenette/issues"
        )
        console.print(f"[deep_pink2]{error_msg:^{BANNER_WIDTH}s}[/deep_pink2]")
        console.print(f"[white]{fix_msg:^{BANNER_WIDTH}s}[/white]")
        sys.exit(EXIT_NO_VERDICT)
