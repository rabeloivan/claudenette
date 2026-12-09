
from utils.spec import TestMap

from .ex00.test_ex00 import run_C10_ex00
from .ex01.test_ex01 import run_C10_ex01
from .ex02.test_ex02 import run_C10_ex02
from .ex03.test_ex03 import run_C10_ex03


def get_mapping() -> TestMap:
    """Return the C10 mapping, one entry per exercise."""
    return {
        "ex00/Makefile": (
            "ex00",
            run_C10_ex00,
            ["close", "open", "read", "write"],
            {"allowed_files": ["*.c", "*.h"]},
        ),
        "ex01/Makefile": (
            "ex01",
            run_C10_ex01,
            ["close", "open", "read", "write", "strerror", "basename"],
            {"allowed_files": ["*.c", "*.h"]},
        ),
        "ex02/Makefile": (
            "ex02",
            run_C10_ex02,
            [
                "close",
                "open",
                "read",
                "write",
                "malloc",
                "free",
                "strerror",
                "basename",
            ],
            # Its several-file cases are compared against the real tail(1) -
            # see ex03 below for why that is declared rather than assumed.
            {
                "allowed_files": ["*.c", "*.h"],
                "requires_tools": ["tail"],
            },
        ),
        "ex03/Makefile": (
            "ex03",
            run_C10_ex03,
            [
                "close",
                "open",
                "read",
                "write",
                "malloc",
                "free",
                "strerror",
                "basename",
            ],
            # This exercise is graded by diffing the student's output against
            # the real hexdump(1), so without it there is nothing to compare
            # to. Declared here so preflight() refuses the run with install
            # instructions instead of the test reporting KO, which would blame
            # the student for claudenette's own missing dependency.
            {
                "allowed_files": ["*.c", "*.h"],
                "requires_tools": ["hexdump"],
            },
        ),
    }
