"""Growing Code / Python Module 00, local subject version 3.0."""
from functools import partial

from utils.spec import TestMap

from .cases import NAMES
from .checks import check_prechecks
from .runner import run_files

__all__ = ['get_mapping', 'check_prechecks']
PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the Module 00 mapping: six single exercises, then two groups."""
    mapping: TestMap = {}
    groups = [(name,) for name in NAMES[:6]] + [NAMES[6:8], NAMES[8:]]
    for index, names in enumerate(groups):
        paths = [f'ex{index}/{name}.py' for name in names]
        label = f'ex{index} ' + (
            'ft_count_harvest' if index == 6 else names[0]
        )
        mapping[paths[0]] = (
            label,
            partial(_run, paths=paths, label=label),
            [],
            {
                'skip_precheck': True,
                'python_precheck': True,
                'source_files': paths,
                'allowed_files': [p.split('/')[-1] for p in paths],
                'requires_python_modules': ['flake8']
                + (['mypy'] if index == 7 else []),
            },
        )
    return mapping


def _run(path: str, *, paths: list[str], label: str) -> bool:
    """Run an entry's files under its label."""
    return run_files(paths, label)


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
