
from utils.spec import TestMap

from .ex00.test_ex00 import run_C_rush01, run_C_rush01_bonus

# The bonus entry runs after the mandatory one it depends on.
PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the rush01 mapping: the 4x4 mandatory part, then the larger
    grids bonus.
    """
    return {
        "ex00": (
            "rush01",
            run_C_rush01,
            ["write", "malloc", "free"],
            {"allowed_files": ["*.c", "*.h"]},
        ),
        # "If you want bonus points, you may try to handle other map sizes (up
        # to 9x9)": 5x5, 7x7 and 9x9 grids, +25 after a complete mandatory
        # part.
        "./ex00": (
            "rush01_bonus",
            run_C_rush01_bonus,
            ["write", "malloc", "free"],
            {
                "allowed_files": ["*.c", "*.h"],
                "bonus": True,
                "requires_mandatory": True,
                "skip_precheck": True,
                "presentation_name": "rush01_bonus",
            },
        ),
    }
