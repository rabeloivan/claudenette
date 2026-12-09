"""treenity: a message queue (server and client over System V queues, POSIX
queues or FIFOs) in C++17 or Go, developed under the subject's Git Workflow
Guidelines."""
from pathlib import Path
import platform
import re

from tests.libft import get_advisories as readme_advisories
from utils.spec import TestMap

from . import gitflow
from .runner import run_aquarium, run_git, run_makefile, run_protocol

__all__ = ['get_mapping', 'get_advisories']
PRESERVE_ORDER = True

# "Your README.md must also contain the following sections".
README_SECTIONS = ('Architecture', 'IPC Choice', 'Data Structures', 'Testing')


def get_mapping() -> TestMap:
    """Return the treenity mapping: git workflow, Makefile, protocol,
    aquarium.
    """
    # The subject sets no file layout, so there is no extra-file check. Every
    # entry reads the whole repository; the keys only have to exist and differ
    # ('./' and './.' name the submission directory like '.').
    common = {'skip_precheck': True}
    return {
        '.': (
            'git workflow',
            run_git,
            [],
            {**common, 'requires_tools': ['git']},
        ),
        # A file key turns on the extra-file check of its directory: allow
        # everything.
        'Makefile': (
            'Makefile',
            run_makefile,
            [],
            {
                **common,
                'allowed_files': ['*', '.*'],
                'requires_tools': ['make'],
            },
        ),
        './': (
            'server and client',
            run_protocol,
            [],
            {**common, 'requires_tools': ['make']},
        ),
        './.': (
            'fish and aquarium',
            run_aquarium,
            [],
            {**common, 'requires_tools': ['make']},
        ),
    }


def get_advisories() -> list[str]:
    """Return the README notes, including the ones on its treenity sections."""
    notes = readme_advisories()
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
    if gitflow.is_repository('.') and gitflow.has_main('.'):
        notes.extend(gitflow.merge_notes('.', gitflow.commits('.')))
    if platform.system() != 'Linux':
        notes.append(
            f'This ran on {platform.system()}; the subject targets Linux,'
            ' where its IPC mechanisms and the provided fish and aquarium'
            ' run.'
        )
    return notes


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
