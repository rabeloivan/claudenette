"""Verdicts a Python runner reports beside its cases, read by main.py for the status.

mypy stays a visible case of the entry; its verdict (after the subject's accepted
errors) also decides the MYPY ERR status, which outranks the behavior tests.
"""
_mypy_failed = False


def reset():
    global _mypy_failed
    _mypy_failed = False


def record_mypy(ok):
    global _mypy_failed
    _mypy_failed = _mypy_failed or not ok


def mypy_failed():
    return _mypy_failed
