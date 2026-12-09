"""The configuration a run is given: finding the student's file (make -n run),
reading it with or without comments, changing its numbers, and sending its high
scores to a scratch file."""
from pathlib import Path, PurePosixPath
import shlex
import subprocess
from typing import Any, Optional, Union


def find_config(root: Union[str, Path]) -> Optional[str]:
    """The configuration the Makefile's run rule passes, else a .json at the
    root."""
    root = Path(root)
    try:
        done = subprocess.run(
            ['make', '-n', 'run'],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        words = shlex.split(done.stdout) if done.returncode == 0 else []
    except (subprocess.TimeoutExpired, OSError, ValueError):
        words = []
    for word in words:
        if word.endswith('.json') and (root / word).is_file():
            return word
    candidates = [p.name for p in sorted(root.glob('*.json'))
                  if p.is_file() and 'score' not in p.name.lower()]
    if 'config.json' in candidates:
        return 'config.json'
    return candidates[0] if candidates else None


def without_comments(text: str) -> str:
    """The configuration with its whole-line # and // comments removed."""
    return '\n'.join('' if line.lstrip().startswith(('#', '//')) else line
                     for line in text.splitlines())


def with_comments(text: str) -> str:
    """# comment lines at column 0: first line, after the opening brace, last
    line."""
    lines = text.splitlines()
    opening = next((i for i, line in enumerate(lines) if '{' in line), 0)
    lines.insert(
        opening + 1, '# claudenette: a comment line inside the object'
    )
    return (
        '# claudenette: a comment line before the object\n'
        + '\n'.join(lines)
        + '\n# claudenette: a comment line after the object\n'
    )


def mutate_numbers(value: Any, replacement: Any) -> Any:
    """Every number (bools excepted), at any depth, replaced."""
    if isinstance(value, dict):
        return {
            key: mutate_numbers(item, replacement)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [mutate_numbers(item, replacement) for item in value]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return replacement
    return value


SCORE_WORDS = ('score', 'high', 'save', 'leader', 'record', 'best')


SCORES_FILE = 'claudenette_scores.json'


def _scores_target(original: str) -> str:
    """The corrupted file's path: the original's folder (inside the copy), our
    name."""
    path = PurePosixPath(original.strip().replace('\\', '/'))
    if (
        path.is_absolute()
        or original.strip().startswith('~')
        or '..' in path.parts
    ):
        return SCORES_FILE
    return (
        str(path.parent / SCORES_FILE)
        if str(path.parent) != '.'
        else SCORES_FILE
    )


def redirect_scores(value: Any) -> tuple[Any, list[str], str]:
    """(config, targets, why): the highscore file's path renamed to a corrupted
    copy's.

    The .json strings whose key or value names scores (score, high, save, ...)
    are the highscore file; with none, a single .json string is. Several
    unnamed ones are ambiguous: no target, and why says so (level files must
    not be broken by us).
    """
    found: list[tuple[str, str]] = []

    def collect(item: Any, key: str) -> None:
        """Collect the score file paths under key from a configuration item."""
        if isinstance(item, dict):
            for name, sub in item.items():
                collect(sub, str(name))
        elif isinstance(item, list):
            for sub in item:
                collect(sub, key)
        elif isinstance(item, str) and item.strip().lower().endswith('.json'):
            found.append((key, item))
    collect(value, '')
    named = [
        item
        for key, item in found
        if any(word in (key + ' ' + item).lower() for word in SCORE_WORDS)
    ]
    chosen = (
        set(named) if named else {found[0][1]} if len(found) == 1 else set()
    )
    if not chosen:
        why = (
            'names no .json file'
            if not found
            else (
                f'names {len(found)} .json files and none of them for the'
                ' highscores'
            )
        )
        return value, [], why

    def walk(item: Any) -> Any:
        """Return a configuration item with the chosen paths redirected."""
        if isinstance(item, dict):
            return {key: walk(sub) for key, sub in item.items()}
        if isinstance(item, list):
            return [walk(sub) for sub in item]
        if isinstance(item, str) and item in chosen:
            return _scores_target(item)
        return item
    return walk(value), sorted({_scores_target(item) for item in chosen}), ''
