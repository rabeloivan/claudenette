"""One graded case of a Python behaviour probe.

A probe runs in a child process and writes its cases to a JSON file, which the
runner reads back and reports. Both sides use ProbeResult so the four fields
keep one meaning: `ok` is a bool, and `actual` is kept, as text, only for a
failure. Scripts that run with the student's code in an isolated interpreter
cannot import this module; they write the same four keys and their parent reads
them with `ProbeResult.from_dict`."""
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ProbeResult:
    """One probe's description, verdict, expected and actual values."""

    description: str
    ok: bool
    expected: Any
    actual: str = ''

    @classmethod
    def of(
        cls, description: str, ok: Any, expected: Any, actual: Any = ''
    ) -> 'ProbeResult':
        """A case from a check: `expected` is kept as given (it may be any JSON
        value)."""
        return cls(description, bool(ok), expected, '' if ok else str(actual))

    @classmethod
    def from_dict(cls, data: dict) -> 'ProbeResult':
        """Build a result from its dictionary form."""
        return cls(
            data['description'], data['ok'], data['expected'], data['actual']
        )

    def to_dict(self) -> dict:
        """Return the result as a dictionary."""
        return {'description': self.description, 'ok': self.ok,
                'expected': self.expected, 'actual': self.actual}


def write_results(path: Any, results: list) -> None:
    """The completed-run file a probe leaves for its runner."""
    Path(path).write_text(
        json.dumps(
            {'completed': True, 'results': [r.to_dict() for r in results]}
        ),
        encoding='utf-8',
    )
