"""How an Agent Smith case shows a long reply: on one line, cut at a limit."""
from typing import Any

from tests.case_kit import clip


def short_text(text: str, limit: Any = 140) -> Any:
    """Return text on one line, clipped to limit characters."""
    text = ' | '.join(
        line.strip() for line in str(text).strip().splitlines() if line.strip()
    )
    return clip(text, limit)
