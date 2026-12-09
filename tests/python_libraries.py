"""Real third-party libraries the Python Module exercises import.

install.py installs them in .deps/student/, which is never on Claudenette's own
sys.path. Each scenario gets a directory of symbolic links to the selected
distributions and their dependencies, so a library left out is truly absent:
neither its module nor its metadata can be found.
"""
import email
from email.message import Message
import fnmatch
from pathlib import Path
import re
from typing import Iterable, Optional, Union

STUDENT = Path(__file__).resolve().parents[1] / '.deps' / 'student'


def _key(name: str) -> str:
    """Normalise a distribution name for comparison."""
    return re.sub(r'[-_.]+', '-', name).lower()


def _distributions() -> dict[str, tuple[Path, Message]]:
    """Return the installed distributions by normalised name."""
    found: dict[str, tuple[Path, Message]] = {}
    seen: dict[str, int] = {}
    for info in STUDENT.glob('*.dist-info'):
        try:
            metadata = email.message_from_string(
                (info / 'METADATA').read_text(encoding='utf-8')
            )
        except OSError:
            continue
        key = _key(metadata['Name'])
        seen[key] = seen.get(key, 0) + 1
        found[key] = (info, metadata)
    # Two dist-info directories for one name are a stale upgrade: the version
    # is unknown, so the library counts as missing and preflight asks for a
    # reinstall.
    return {key: entry for key, entry in found.items() if seen[key] == 1}


def installed_version(name: str) -> Optional[str]:
    """The installed version of a student library, or None."""
    entry = _distributions().get(_key(name))
    return entry[1]['Version'] if entry else None


def _requirements(metadata: Message) -> list[str]:
    """Return the names a distribution requires, extras excluded."""
    # Markers are not evaluated: a requirement for another Python or platform
    # is simply not installed, and scenario_path skips names it cannot find.
    names = []
    for requirement in metadata.get_all('Requires-Dist') or []:
        spec, _, marker = requirement.partition(';')
        if 'extra' not in marker:
            names.append(
                _key(re.split(r'[\s<>=!~\[(]', spec.strip(), maxsplit=1)[0])
            )
    return names


def _top_level(info: Path) -> set[str]:
    """Return the top-level names a distribution installs."""
    entries = set()
    try:
        record = (info / 'RECORD').read_text(encoding='utf-8')
    except OSError:
        return {info.name}
    for line in record.splitlines():
        first = line.split(',', 1)[0].split('/', 1)[0]
        if first and first != '..' and first not in ('bin', '__pycache__'):
            entries.add(first)
    return entries


def scenario_path(names: Iterable[str], scratch: Union[str, Path]) -> Path:
    """A directory exposing only the named libraries and what they need."""
    distributions = _distributions()
    wanted, pending = set(), [_key(n) for n in names]
    while pending:
        key = pending.pop()
        if key in wanted or key not in distributions:
            continue
        wanted.add(key)
        pending.extend(_requirements(distributions[key][1]))
    target = Path(scratch) / (
        'libraries-' + ('-'.join(sorted(wanted)) or 'none')
    )
    if target.exists():
        return target
    target.mkdir(parents=True)
    for key in sorted(wanted):
        for entry in _top_level(distributions[key][0]):
            source = STUDENT / entry
            link = target / entry
            if source.exists() and not link.exists():
                link.symlink_to(source, target_is_directory=source.is_dir())
    return target


def missing(names: Iterable[str]) -> list[str]:
    """The named libraries absent from the student install."""
    distributions = _distributions() if STUDENT.is_dir() else {}
    return [n for n in names if _key(n) not in distributions]


# python3 -S skips site, which is what defines exit() and quit(); scripts run
# that way get them back from this prelude, as under a plain python3.
SITE_BUILTINS = (
    'import builtins, _sitebuiltins\n'
    "builtins.exit = _sitebuiltins.Quitter('exit', 'Ctrl-D (i.e. EOF)')\n"
    "builtins.quit = _sitebuiltins.Quitter('quit', 'Ctrl-D (i.e. EOF)')\n"
)


def script_runner(script: str) -> str:
    """Source of a wrapper that runs script as __main__ after SITE_BUILTINS."""
    return (SITE_BUILTINS + 'import os, runpy, sys\n'
            f'sys.argv = [{script!r}]\n'
            f'sys.path[0] = os.path.dirname(os.path.abspath({script!r}))\n'
            f'runpy.run_path({script!r}, run_name="__main__")\n')


def gitignore_ignores(text: str, name: str) -> bool:
    """Whether a .gitignore ignores the file `name` sitting beside it, as git
    decides: the last matching pattern wins, `!` re-includes, a trailing `/`
    matches directories only, a leading `/` or `**/` anchors to this directory,
    a pattern with another `/` names a deeper path, and matching is
    case-sensitive."""
    ignored = False
    for line in text.splitlines():
        pattern = line.rstrip()
        if not pattern or pattern.startswith('#'):
            continue
        negated = pattern.startswith('!')
        pattern = pattern[1:] if negated else pattern
        if pattern.endswith('/'):
            continue
        while pattern.startswith('**/'):
            pattern = pattern[3:]
        pattern = pattern.removeprefix('/')
        if pattern == '**' or (
            '/' not in pattern and fnmatch.fnmatchcase(name, pattern)
        ):
            ignored = not negated
    return ignored
