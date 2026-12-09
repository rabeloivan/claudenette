"""Verdicts a Python runner reports beside its cases, read by main.py for the
status.

mypy stays a visible case of the entry; its verdict (after the subject's
accepted errors) also decides the MYPY ERR status, which outranks the behavior
tests.

--skip-mypy: the CLI calls set_skip_mypy(); every runner asks skip_mypy()
before running mypy, so the switch lives here once. A skipped mypy makes no
case and no verdict: the entry becomes SKIPPED, never OK, as with --skip-norm.
"""
SKIP_MYPY = False
_mypy_failed = False
_mypy_skipped = False


def set_skip_mypy(skip: bool) -> None:
    """--skip-mypy, set once by the CLI before grading."""
    global SKIP_MYPY
    SKIP_MYPY = bool(skip)


def reset() -> None:
    """Forget the mypy verdict of the previous entry."""
    global _mypy_failed, _mypy_skipped
    _mypy_failed = False
    _mypy_skipped = False


def record_mypy(ok: bool) -> None:
    """Record a mypy verdict; any failure sticks."""
    global _mypy_failed
    _mypy_failed = _mypy_failed or not ok


def mypy_failed() -> bool:
    """Whether mypy failed on the current entry."""
    return _mypy_failed


def skip_mypy() -> bool:
    """True when mypy must not run (--skip-mypy); says so where its case would
    be."""
    global _mypy_skipped
    if not SKIP_MYPY:
        return False
    _mypy_skipped = True
    from utils.ui import console

    console.print(
        '[yellow]mypy: not run (--skip-mypy)[/yellow]', highlight=False
    )
    console.print()
    return True


def mypy_skipped() -> bool:
    """Whether this entry had a mypy check that --skip-mypy left out."""
    return _mypy_skipped
