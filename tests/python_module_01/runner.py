"""Run Code Cultivation programs in disposable child processes and probe their
classes."""
from pathlib import Path

from tests.python_runner import run_entry
from .checks import exercise_of, structure_errors

PROBE = Path(__file__).with_name('probe.py')


def run_files(paths: list[str], label: str) -> bool:
    """Grade an exercise's files: prechecks, then the probe."""
    return run_entry(
        paths[0],
        label,
        exercise_of(paths[0]),
        structure_errors,
        PROBE,
        fatal=lambda errors: any(
            'Plant class' in e or 'must use' in e for e in errors
        ),
    )
