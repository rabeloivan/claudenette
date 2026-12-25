"""How a treenity case shows what a program did: bytes on one line, the lines a
client received, and an exit code (or the signal that killed it)."""
from typing import Any, Sequence

from tests.case_kit import clip
from utils.runner import signal_text


def show_bytes(data_bytes: Any, limit: Any = 120) -> Any:
    """Return bytes as clipped, readable text."""
    text = (
        data_bytes.decode('utf-8', 'replace')
        if isinstance(data_bytes, bytes)
        else data_bytes
    )
    text = text.strip().replace('\n', ' | ')
    return clip(text, limit)


def received_lines(lines: Sequence[str], limit: Any = 160) -> Any:
    """Received lines for a detail: the count, and the start of the list."""
    if not lines:
        return 'nothing'
    text = ' | '.join(lines)
    shown = clip(text, limit)
    return f'{len(lines)} line(s): {shown}'


def exit_detail(code: Any, stderr: Any = '') -> Any:
    """Describe how a process ended, with the end of its stderr."""
    if code is None:
        return 'still running (timed out)'
    shown = f'exit {code}' if code >= 0 else f'crashed: {signal_text(-code)}'
    return shown + (
        f', stderr: {show_bytes(stderr, 80)}' if stderr.strip() else ''
    )
