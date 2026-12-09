"""Push_swap 1.2: four mandatory strategies and an optional checker."""
from pathlib import Path

from tests.ft_printf.build import has_bonus_rule
from utils.spec import TestMap
from ..libft import get_advisories as readme_advisories
from .runner import run_mandatory, run_bonus
from . import heuristics

PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the push_swap mapping: the mandatory part, then the checker
    bonus.
    """
    sources = ['Makefile'] + [
        str(path)
        for path in sorted(Path('.').rglob('*'))
        if path.suffix in ('.c', '.h') and '.git' not in path.parts
    ]
    # Built in a scratch copy, so build outputs here are leftovers, as in
    # Libft. Checked recursively, as in ft_printf: a libft/ folder brings its
    # own Makefile, while its archive, objects or notes are extra files.
    allowed = ['Makefile', '*.c', '*.h', '*/Makefile', 'README.md', '.git']
    allowed += [path.as_posix() for path in Path('.').rglob('*')
                if '.git' not in path.parts and path.is_dir()
                and (any(path.rglob('*.c')) or any(path.rglob('*.h')))]
    options = {
        'source_files': sources,
        'allowed_files': allowed,
        'turn_in_files': [
            'Makefile',
            '*.h',
            '*.c',
            'libft/Makefile',
            'README.md',
        ],
        'recursive_extra_files': True,
        'runner_checks_norm': True,
        'runner_checks_symbols': True,
        'requires_tools': ['cc', 'make', 'nm'],
        'requires_python_modules': ['norminette'],
    }
    mapping: TestMap = {'.': ('push_swap', run_mandatory, [], options)}
    if has_bonus_rule(Path('.')):
        mapping['Makefile'] = (
            'checker_bonus',
            run_bonus,
            [],
            {**options, 'bonus': True, 'requires_mandatory': True},
        )
    return mapping


def get_advisories() -> list[str]:
    """Return the README notes and what the run noticed about the
    strategies.
    """
    # Chapter VII: the same README rules as Libft and ft_printf, plus what the
    # run itself noticed about the strategies.
    return readme_advisories() + heuristics.NOTES


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
