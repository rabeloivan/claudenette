"""Run Data Archivist programs in disposable child processes and probe their
files."""
from pathlib import Path

from tests.python_runner import run_entry
from .checks import RUNS, exercise_of, structure_errors

PROBE = Path(__file__).with_name('probe.py')


def run_files(paths: list[str], label: str) -> bool:
    """Grade an exercise's files: prechecks, then the probe."""
    exercise = exercise_of(paths[0])
    return run_entry(
        paths[0],
        label,
        exercise,
        structure_errors,
        PROBE,
        structure_title='Structure and type hints',
        behavior_title='Files and streams',
        run_case=RUNS[exercise],
        probe_timeout=30,
    )
