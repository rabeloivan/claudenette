"""Inception: a Docker Compose stack (NGINX, WordPress, MariaDB), graded from
its files."""
from pathlib import Path

from tests.libft import get_advisories as readme_advisories
from tests.python_project import tree_paths
from utils.spec import TestMap

from .repository import tree_under
from .runner import run_compose, run_makefile, run_project, run_requirements

__all__ = ['get_mapping', 'get_advisories']
PRESERVE_ORDER = True

# The README's project-specific comparisons ("A Project description section
# must also ... include a comparison between").
README_TOPICS = (
    'Virtual Machines vs Docker',
    'Secrets vs Environment Variables',
    'Docker Network vs Host Network',
    'Docker Volumes vs Bind Mounts',
)


def get_mapping() -> TestMap:
    """Return the Inception mapping: Makefile, compose file, requirements,
    documentation.
    """
    # "All the files required for the configuration of your project must be
    # placed in a srcs folder"; the root holds the Makefile, the README and the
    # two docs, plus secrets/ in the subject's example (and .gitignore, which
    # keeps them out of git). Under srcs/ the layout is the student's.
    # srcs/.env and secrets/ are local by design (ignored by git, checked
    # there).
    root = [
        '.git',
        '.gitignore',
        'Makefile',
        'README.md',
        'USER_DOC.md',
        'DEV_DOC.md',
        'secrets',
        'secrets/*',
        'srcs',
        'srcs/*',
    ]
    nested = [p for p in tree_paths() if p.startswith(('srcs/', 'secrets/'))]
    common = {
        'skip_precheck': True,
        'recursive_extra_files': True,
        'allowed_files': root + nested,
        'turn_in_files': [
            'Makefile',
            'srcs/docker-compose.yml',
            'srcs/.env',
            'srcs/requirements/<service>/Dockerfile',
            'secrets/',
            'README.md',
            'USER_DOC.md',
            'DEV_DOC.md',
        ],
    }
    return {
        'Makefile': (
            'Makefile',
            run_makefile,
            [],
            {**common, 'requires_tools': ['make']},
        ),
        # Keys below the root check the files of their own directory.
        'srcs/docker-compose.yml': (
            'docker-compose.yml',
            run_compose,
            [],
            {
                **common,
                'allowed_files': tree_under('srcs'),
                'requires_python_modules': ['yaml'],
            },
        ),
        'srcs/requirements': (
            'requirements',
            run_requirements,
            [],
            {
                **common,
                'allowed_files': tree_under('srcs/requirements'),
                'requires_python_modules': ['yaml'],
            },
        ),
        '.': ('documentation and git', run_project, [], common),
    }


def get_advisories() -> list[str]:
    """Return the README notes, including the ones on its Inception
    sections.
    """
    notes = readme_advisories()
    readme = Path('README.md')
    text = (
        readme.read_text(errors='replace').lower() if readme.is_file() else ''
    )
    missing = [
        topic
        for topic in README_TOPICS
        if not all(word.lower() in text for word in topic.split(' vs '))
    ]
    if readme.is_file() and missing:
        notes.append(
            'README.md does not compare: '
            + ', '.join(missing)
            + ' (the subject '
            'asks for these in the Project description).'
        )
    notes.append(
        'The bonus services are not graded, and the stack is never started: '
        'run it yourself and check the site on https://<login>.42.fr.'
    )
    return notes


# Not yet validated against a real submission: main.py prints a
# preview notice after the score. Remove after the joint validation.
PREVIEW = True
