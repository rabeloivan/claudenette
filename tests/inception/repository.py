"""Inception's repository: the two documentation files, the turn-in tree, and
credentials that git tracks."""
from pathlib import Path
import re
import subprocess
from typing import List, Optional, Union

from .stack import Verdict


DOCS = ('USER_DOC.md', 'DEV_DOC.md')


def docs_present(root: Union[str, Path]) -> Verdict:
    """Check that the documentation files the subject asks for exist."""
    missing = [name for name in DOCS
               if not (Path(root) / name).is_file()
               or not (Path(root) / name).read_text(errors='replace').strip()]
    if missing:
        return False, 'missing or empty: ' + ', '.join(missing)
    return True, ', '.join(DOCS)


CREDENTIAL_VALUE = re.compile(
    r'^[ \t]*-?[ \t]*["\']?(\w*(PASS|PWD|SECRET|TOKEN|API_?KEY)\w*)["\']?['
    r' \t]*[:=][ \t]*'
    r'["\']?([^"\'\s$#][^"\'\s#]*)',
    re.I | re.M,
)


def tree_under(directory: str,
               root: Union[str, Path] = '.') -> List[str]:
    """Every path below directory, relative to it (the extra-file list of an
    entry keyed on a subdirectory file); caches skipped as in the Python
    projects."""
    base = Path(root) / directory
    return [
        p.relative_to(base).as_posix()
        for p in sorted(base.rglob('*'))
        if not any(part in ('__pycache__', '.mypy_cache') for part in p.parts)
    ]


def tracked_files(root: Union[str, Path]) -> Optional[List[str]]:
    """Return the files git tracks, or None outside a repository."""
    if not (Path(root) / '.git').exists():
        return None
    try:
        result = subprocess.run(['git', '-C', str(root), 'ls-files', '-z'],
                                capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return [p for p in result.stdout.decode(errors='replace').split('\0') if p]


def credentials_in_git(root: Union[str, Path]) -> Verdict:
    """No .env, secrets/ file or literal password in what git tracks."""
    files = tracked_files(root)
    if files is None:
        return (
            None,
            'no git repository here (git ls-files is how this is checked)',
        )
    problems = []
    for name in files:
        path = Path(name)
        if path.name == '.env' or (
            path.parts
            and path.parts[0] == 'secrets'
            and path.name not in ('.gitkeep', '.gitignore')
        ):
            problems.append(f'{name} is tracked by git')
            continue
        full = Path(root) / name
        if full.suffix in (
            '.yml',
            '.yaml',
            '.sh',
            '.conf',
            '.cnf',
            '.sql',
            '.php',
            '',
        ) or full.name.startswith('Dockerfile'):
            try:
                text = full.read_text(errors='replace')
            except OSError:
                continue
            for match in CREDENTIAL_VALUE.finditer(text):
                value = match.group(3)
                if (
                    match.group(1).lower() == 'secrets'
                    or value.lower()
                    in ('true', 'false', 'yes', 'no', 'null', 'none')
                    or value.startswith(('/run/secrets', '/', '{', '<', '['))
                ):
                    continue
                problems.append(
                    f'{name}: {match.group(1)} has a literal value'
                )
                break
    return (not problems, '; '.join(problems) or 'none tracked')
