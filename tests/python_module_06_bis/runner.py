"""Run Code Nexus 1.0: ex0-2 as Module 05's single files, ex3/ex4 as one tree."""
from pathlib import Path

from tests.python_module_05.runner import run_files
from tests.python_tree import run_tree_entry
from .checks import entries, mypy_verdict, run_tree_tool, structure_errors

PROBE = Path(__file__).with_name('probe.py')


def run_root_file(path, label):
    return run_files([path], label)


def run_package(index, label):
    files = entries()[index][2]
    return run_tree_entry(index, label, files, structure_errors, run_tree_tool,
                          mypy_verdict, PROBE)
