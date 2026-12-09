"""NetPractice 6.3: ten exported configurations, graded by the interface's own
goals."""


from utils.spec import TestMap

from ..libft import get_advisories as readme_advisories
from .runner import LEVEL_COUNT, run_level

__all__ = ['get_mapping', 'get_advisories']
PRESERVE_ORDER = True
LEVEL_FILES = [f'level{n}.json' for n in range(1, LEVEL_COUNT + 1)]


def get_mapping() -> TestMap:
    """Return the NetPractice mapping: one entry per level file."""
    # "submit 10 files in your repository (one file per level). Place them at
    # the root": the level files and the required README.md are the turn-in
    # files.
    options = {
        'skip_precheck': True,
        'allowed_files': ['.git', 'README.md'] + LEVEL_FILES,
        'turn_in_files': ['README.md', 'level1.json ... level10.json'],
    }
    return {name: (name[:-5], run_level(n), [], options)
            for n, name in enumerate(LEVEL_FILES, 1)}


def get_advisories() -> list[str]:
    """Return the README notes."""
    return readme_advisories()


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
