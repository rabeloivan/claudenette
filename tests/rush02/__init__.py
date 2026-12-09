
from utils.spec import TestMap

from .ex00.test_ex00 import run_rush02_bonus, run_rush02_ex00

# The bonus entry runs after the mandatory one it depends on.
PRESERVE_ORDER = True


def get_mapping() -> TestMap:
    """Return the rush02 mapping: the mandatory part, then the bonus."""
    return {
        "ex00/Makefile": (
            "rush02",
            run_rush02_ex00,
            ["write", "malloc", "free", "open", "read", "close"],
            {"allowed_files": ["*.c", "*.h", "*.dict"]},
        ),
        # The subject's bonuses this grader can check (another-language
        # dictionary, "-" reading stdin): +25 after a complete mandatory part.
        "./ex00/Makefile": (
            "rush02_bonus",
            run_rush02_bonus,
            ["write", "malloc", "free", "open", "read", "close"],
            {"allowed_files": ["*.c", "*.h", "*.dict"], "bonus": True,
             "requires_mandatory": True, "skip_precheck": True,
             "presentation_name": "rush02_bonus"},
        ),
    }
