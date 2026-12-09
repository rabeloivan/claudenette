"""The Answer Protocol (TAP): a TCP text adventure server with a CLI and a GUI
client in C, C++, Rust, Go or Zig, speaking RFC 42TAP."""
from pathlib import Path
import re
import subprocess
from typing import Any

from tests.libft import get_advisories as readme_advisories
from tests.case_kit import take_advice
from utils.spec import TestMap

from .runner import run_build, run_server, run_world

__all__ = ['get_mapping', 'get_advisories']
PRESERVE_ORDER = True

# "For this project, the following additional sections are required in your
# README.md".
README_SECTIONS = (
    'Architecture',
    'Protocol Implementation',
    'Combat System',
    'Quest System',
    'World Design',
    'Server Logging',
    'Group Contributions',
    'Building and Running',
    'Testing',
)


def get_mapping() -> TestMap:
    """Return the TAP mapping: language and build tool, world, server."""
    # The subject sets no file layout, so there is no extra-file check. Every
    # entry reads the whole repository; the keys only have to exist and differ
    # ('./' and './.' name the submission directory like '.').
    common = {'skip_precheck': True}
    return {
        '.': ('language and build tool', run_build, [], common),
        './': ('world', run_world, [], {**common, 'requires_tools': ['make']}),
        './.': (
            'server',
            run_server,
            [],
            {**common, 'requires_tools': ['make']},
        ),
    }


def _authors() -> Any:
    """Return the author emails of the commits, or None when git cannot
    tell.
    """
    try:
        result = subprocess.run(
            ['git', 'log', '--format=%ae'],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return {
        line.strip().lower()
        for line in result.stdout.splitlines()
        if line.strip()
    }


def get_advisories() -> list[str]:
    """Return the README notes, the team notes and the advice gathered."""
    notes = readme_advisories() + take_advice()
    readme = Path('README.md')
    if readme.is_file():
        lines = readme.read_text(errors='replace').splitlines()
        missing = [
            section
            for section in README_SECTIONS
            if not any(
                re.match(
                    r'^#{1,6}\s*' + re.escape(section) + r'\b',
                    line.strip(),
                    re.IGNORECASE,
                )
                for line in lines
            )
        ]
        if missing:
            notes.append(
                'README.md has no '
                + ', '.join(f'"{s}"' for s in missing)
                + ' section (the subject requires them).'
            )
    if Path('.git').exists():
        authors = _authors()
        if authors is not None and len(authors) < 2:
            notes.append(
                f'The history has {len(authors)} commit author(s); the subject'
                ' asks that each member of the group (2 or 3) has commits.'
            )
    return notes


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
