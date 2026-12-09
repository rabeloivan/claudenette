"""Run Garden Guardian programs in disposable child processes and probe their
functions."""
from pathlib import Path

from tests.python_runner import run_entry
from .checks import exercise_of, mypy_verdict, structure_errors

PROBE = Path(__file__).with_name('probe.py')


def run_files(paths: list[str], label: str) -> bool:
    """Grade an exercise's files: prechecks, then the probe."""
    return run_entry(
        paths[0],
        label,
        exercise_of(paths[0]),
        structure_errors,
        PROBE,
        mypy_verdict=mypy_verdict,
        structure_title='Structure, error handling and type hints',
        behavior_title='Functions and errors',
    )
