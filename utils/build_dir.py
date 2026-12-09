"""Where a harness binary named in the current directory is really built.

The Piscine tests name their harness binaries in the current directory
("./strcapitalize"), which is the student's submission. Built there, a binary
that outlived its test - a run stopped with Ctrl+C, a closed terminal - turned
the next run into EXTRA FILES for every exercise. Such names are built in one
private directory per run instead; the printed command and the program's
argv[0] keep the name the test gave.
"""
import atexit
import os
import shutil
import tempfile
from typing import Optional

_DIRECTORY: list[str] = []


def _bare(path: str) -> bool:
    """Whether a path is a bare file name, with no directory part."""
    return (
        not os.path.isabs(path)
        and os.path.dirname(os.path.normpath(path)) == ''
    )


def build_path(path: str) -> str:
    """The path compile_source writes for an output name: bare names go to the
    run's directory."""
    if not _bare(path):
        return path
    if not _DIRECTORY:
        directory = tempfile.mkdtemp(prefix='claudenette-build-')
        atexit.register(shutil.rmtree, directory, ignore_errors=True)
        _DIRECTORY.append(directory)
    return os.path.join(_DIRECTORY[0], os.path.basename(path))


def built_path(path: str) -> str:
    """The file to execute for a test's path: the built harness when one
    exists."""
    if _bare(path) and _DIRECTORY:
        candidate = os.path.join(_DIRECTORY[0], os.path.basename(path))
        if os.path.exists(candidate):
            return candidate
    return path


def build_directory() -> Optional[str]:
    """The run's private build directory, for a test that must run its harness
    from there by its relative name (C06 ex00 prints argv[0]: an emulator such
    as Rosetta replaces argv[0] with the path given to execve)."""
    return _DIRECTORY[0] if _DIRECTORY else None
