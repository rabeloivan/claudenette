"""Codexion 1.5: one threaded program, graded by replaying its own log."""
from pathlib import Path

from utils.spec import TestMap

from ..libft import get_advisories as readme_advisories
from .runner import run_codexion

PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the codexion mapping: one entry for the whole program."""
    sources = ['Makefile'] + [
        str(path)
        for path in sorted(Path('.').rglob('*'))
        if path.suffix in ('.c', '.h') and '.git' not in path.parts
    ]
    # "Makefile at the root, *.c and *.h in the folder of your choice". No
    # libft.
    allowed = ['Makefile', '*.c', '*.h', 'README.md', '.git']
    allowed += [path.as_posix() for path in Path('.').rglob('*')
                if '.git' not in path.parts and path.is_dir()
                and (any(path.rglob('*.c')) or any(path.rglob('*.h')))]
    options = {
        'source_files': sources,
        'allowed_files': allowed,
        'turn_in_files': ['Makefile', '*.h', '*.c', 'README.md'],
        'recursive_extra_files': True,
        'runner_checks_norm': True,
        'runner_checks_symbols': True,
        'requires_tools': ['cc', 'make', 'nm'],
        'requires_python_modules': ['norminette'],
    }
    return {'.': ('codexion', run_codexion, [], options)}


def get_advisories() -> list[str]:
    """Return the README notes."""
    return readme_advisories()


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
