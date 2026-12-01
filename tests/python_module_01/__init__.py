"""Code Cultivation / Python Module 01, local subject version 3.2."""
from functools import partial

from .checks import FILES, check_prechecks
from .runner import run_files

__all__ = ['get_mapping', 'check_prechecks']
PRESERVE_ORDER = True


def get_mapping():
    mapping = {}
    for index, name in enumerate(FILES):
        path = f'ex{index}/{name}.py'
        label = f'ex{index} {name}'
        mapping[path] = (
            label, partial(_run, paths=[path], label=label), [], {
                'skip_precheck': True,
                'python_precheck': True,
                'source_files': [path],
                'allowed_files': [name + '.py'],
                'requires_python_modules': ['flake8', 'mypy'],
            },
        )
    return mapping


def _run(path, *, paths, label):
    return run_files(paths, label)


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
