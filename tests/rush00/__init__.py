
from typing import Optional

from utils.spec import TestMap
from utils.summary import Summary

from .ex00.test_ex00 import last_summary, run_C_rush00


def get_mapping() -> TestMap:
    """Return the rush00 mapping: one entry for the five variants."""
    return {
        "ex00/ft_putchar.c": (
            "rush00",
            run_C_rush00,
            ["write"],
            {"allowed_files": ["main.c", "rush0[0-4].c"],
             # Shown with ft_putchar.c; each verdict still counts where the
             # runner uses it.
             "display_sources": ["main.c", "rush0[0-4].c"]},
        ),
    }


def get_summary() -> Optional[Summary]:
    """The Summary rush00 printed itself, for --format json (None if it printed
    none)."""
    return last_summary()
