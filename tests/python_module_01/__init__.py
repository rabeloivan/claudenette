"""Code Cultivation / Python Module 01, local subject version 3.2."""

from tests.python_runner import exercise_mapping
from utils.spec import TestMap

from .checks import FILES, check_prechecks
from .runner import run_files

__all__ = ['get_mapping', 'check_prechecks']
PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the Module 01 mapping, one entry per exercise."""
    return exercise_mapping(FILES, run_files)


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
