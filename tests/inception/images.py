"""Inception's images: the Dockerfiles and container scripts - the base image
against the penultimate stable release, passwords in Dockerfiles, infinite
loops, one service per container, TLS, the WordPress admin name. Each check
returns a Verdict (stack.py)."""
from datetime import date
import json
import os
from pathlib import Path
import re
import shlex
from typing import Any, Dict, List, Optional, Tuple, Union

from .stack import (ENV_FILE, REQUIREMENTS, Compose, Verdict, dockerfile_of,
                    roles)


# "built either from the penultimate stable version of Alpine or Debian".
# Checked on 2026-12-03 against debian.org (13 "trixie" stable since
# 2025-08-09, 13.8 on 2026-11-21) and alpinelinux.org (3.24.0 on 2026-06-09 the
# newest stable branch, 3.25 not yet released; Alpine branches every May-June
# and November-December). Refresh in every release. 'next' is the earliest date
# the following stable branch may exist: from then on neither row is certain,
# so both are inconclusive (never a KO, never a false OK) until the table is
# refreshed.
CHECKED = date(2026, 12, 3)


BASES: Dict[str, Dict[str, Any]] = {
    'debian': {
        'penultimate': ('12', 'bookworm', 'oldstable'),
        'newest': ('13', 'trixie', 'stable'),
        'next': date(2027, 6, 1),
    },
    'alpine': {
        'penultimate': ('3.23',),
        'newest': ('3.24',),
        'next': date(2027, 1, 1),
    },
}


def dockerfiles(root: Union[str, Path]) -> List[Path]:
    """Return the Dockerfiles under srcs/requirements."""
    return sorted(
        p
        for p in (Path(root) / REQUIREMENTS).rglob('Dockerfile*')
        if p.is_file()
    )


def instructions(path: Path) -> List[Tuple[str, str]]:
    """(INSTRUCTION, arguments) with line continuations joined, comments
    dropped."""
    joined, current = [], ''
    for line in path.read_text(errors='replace').splitlines():
        stripped = line.strip()
        if not current and (not stripped or stripped.startswith('#')):
            continue
        if stripped.endswith('\\'):
            current += stripped[:-1] + ' '
            continue
        current += stripped
        joined.append(current)
        current = ''
    if current:
        joined.append(current)
    result = []
    for line in joined:
        head, _, rest = line.partition(' ')
        result.append((head.upper(), rest.strip()))
    return result


def base_verdict(image: str, today: Optional[date] = None) -> Verdict:
    """One FROM image against the penultimate-stable table."""
    today = today or date.today()
    image = image.split('@')[0]
    name, _, tag = image.partition(':')
    name = (
        name.split('/')[-1]
        if name.startswith(('docker.io/', 'library/'))
        else name
    )
    name = name.removeprefix('library/')
    if name not in BASES:
        return False, f'{image}: not Debian or Alpine (a ready-made image)'
    if not tag or tag == 'latest':
        return False, f'{image}: no version (latest)'
    table = BASES[name]
    release = tag.split('-')[0]
    if any(
        release == v or release.startswith(v + '.')
        for v in table['penultimate']
    ):
        if today >= table['next']:
            # A newer branch may exist by now: this one may be third newest.
            return None, (
                f'{image}: the penultimate {name} release when this check was '
                f'written ({CHECKED.isoformat()}); a newer release may have '
                'replaced it'
            )
        return True, image
    if any(
        release == v or release.startswith(v + '.') for v in table['newest']
    ):
        if today >= table['next']:
            return (
                None,
                (
                    f'{image}: the newest {name} release when this check was'
                    f' written ({CHECKED.isoformat()}); a newer one may have'
                    ' made it the penultimate'
                ),
            )
        return False, f'{image}: the newest stable {name}, not the penultimate'
    return False, f'{image}: not the penultimate stable {name} ' \
        f'({" / ".join(table["penultimate"])})'


def base_images(root: Union[str, Path],
                today: Optional[date] = None) -> Verdict:
    """Check that each image builds from the penultimate stable Alpine or
    Debian.
    """
    problems, unsure, seen = [], [], []
    for path in dockerfiles(root):
        stages = set()
        for head, rest in instructions(path):
            if head != 'FROM':
                continue
            words = [w for w in rest.split() if not w.startswith('--')]
            if not words:
                continue
            image = words[0]
            if len(words) >= 3 and words[1].lower() == 'as':
                stages.add(words[2].lower())
            if image.lower() in stages:
                continue
            verdict, detail = base_verdict(image, today)
            label = f'{path.relative_to(root)}: {detail}'
            if verdict is False:
                problems.append(label)
            elif verdict is None:
                unsure.append(label)
            else:
                seen.append(image)
    if not dockerfiles(root):
        return False, f'no Dockerfile under {REQUIREMENTS}'
    if problems:
        return False, '; '.join(problems)
    if unsure:
        return None, '; '.join(unsure)
    return True, ', '.join(sorted(set(seen)))


SECRET_NAME = re.compile(r'(PASS|PWD|SECRET|TOKEN|API_?KEY)', re.I)


def dockerfile_passwords(root: Union[str, Path]) -> Verdict:
    """ENV/ARG lines that give a password-like name a literal value."""
    problems = []
    for path in dockerfiles(root):
        for head, rest in instructions(path):
            if head not in ('ENV', 'ARG'):
                continue
            pairs = re.findall(
                r'(\w+)\s*=\s*("[^"]*"|\'[^\']*\'|\S+)', rest
            ) or (
                [tuple(rest.split(None, 1))]
                if head == 'ENV' and len(rest.split()) > 1
                else []
            )
            for name, value in pairs:
                value = value.strip('"\'')
                if (
                    SECRET_NAME.search(name)
                    and value
                    and not value.startswith('$')
                    and not value.startswith('/run/secrets')
                    and '_FILE' not in name
                ):
                    problems.append(
                        f'{path.relative_to(root)}: {head} {name}=…'
                    )
    return (
        not problems,
        '; '.join(problems) or 'no password in any Dockerfile',
    )


LOOPS = [
    (re.compile(r'\btail\s+(-\w*f\w*|--follow)\b'), 'tail -f'),
    (re.compile(r'\bsleep\s+infinity\b'), 'sleep infinity'),
    (
        re.compile(
            r'\bwhile\s+(true|:|\[\s*1\s*\]|\(\(\s*1\s*\)\))\s*;?\s*(do\b|$)'
        ),
        'while true',
    ),
    (re.compile(r'\bfor\s*\(\(\s*;\s*;\s*\)\)'), 'for (( ; ; ))'),
]


def _script_files(root: Union[str, Path]) -> List[Path]:
    """Return the script files under srcs/requirements."""
    found = []
    for path in sorted((Path(root) / REQUIREMENTS).rglob('*')):
        if not path.is_file() or path.name.startswith('Dockerfile'):
            continue
        try:
            head = path.read_bytes()[:256]
        except OSError:
            continue
        if path.suffix in ('.sh', '.bash') or head.startswith(b'#!'):
            found.append(path)
    return found


def _bare_shell(arguments: str) -> bool:
    """Whether a command only starts a bare shell."""
    text = arguments.strip()
    try:
        words = json.loads(text) if text.startswith('[') else shlex.split(text)
    except (ValueError, TypeError):
        return False
    return (
        bool(words)
        and os.path.basename(str(words[0])) in ('bash', 'sh', 'zsh')
        and len(words) == 1
    )


def infinite_loops(root: Union[str, Path]) -> Verdict:
    """No tail -f, sleep infinity, while true or a bare shell keeps a container
    alive."""
    problems = []
    for path in dockerfiles(root):
        for head, rest in instructions(path):
            if head in ('CMD', 'ENTRYPOINT'):
                for pattern, label in LOOPS:
                    if pattern.search(rest):
                        problems.append(
                            f'{path.relative_to(root)}: {head} {label}'
                        )
                if _bare_shell(rest):
                    problems.append(
                        f'{path.relative_to(root)}: {head} runs a bare shell'
                    )
    for path in _script_files(root):
        for number, line in enumerate(
            path.read_text(errors='replace').splitlines(), 1
        ):
            code = (
                line.split('#', 1)[0]
                if not line.lstrip().startswith('#!')
                else ''
            )
            for pattern, label in LOOPS:
                if pattern.search(code):
                    problems.append(
                        f'{path.relative_to(root)}:{number}: {label}'
                    )
    return (
        not problems,
        '; '.join(problems) or 'no tail -f, sleep infinity or endless loop',
    )


def _installs(path: Path) -> str:
    """Return the RUN instructions of a Dockerfile as one line."""
    return ' '.join(
        rest for head, rest in instructions(path) if head == 'RUN'
    ).lower()


def single_purpose(root: Union[str, Path],
                   compose: Compose) -> Verdict:
    """WordPress runs php-fpm without nginx; MariaDB has no nginx."""
    found = roles(compose)
    problems = []
    for kind in ('wordpress', 'mariadb'):
        name = found.get(kind)
        if not name:
            continue
        path = dockerfile_of(root, compose['services'][name])
        if path is None:
            continue
        installed = _installs(path)
        if re.search(r'\b(apt-get|apt|apk)\b[^&;|]*\bnginx\b', installed):
            problems.append(f'{name}: installs nginx')
        if kind == 'wordpress' and not re.search(
            r'php[\d.]*-fpm|php\d*-fpm|php-fpm', installed
        ):
            problems.append(f'{name}: no php-fpm installed')
        if kind == 'mariadb' and 'mariadb' not in installed:
            problems.append(f'{name}: MariaDB is not installed')
    return (not problems, '; '.join(problems) or 'one service per container')


def tls_rules(root: Union[str, Path], compose: Compose) -> Verdict:
    """NGINX listens on 443 with ssl_protocols limited to TLSv1.2 and/or
    TLSv1.3."""
    name = roles(compose).get('nginx')
    if not name:
        return False, 'no nginx service'
    path = dockerfile_of(root, compose['services'][name])
    folder = path.parent if path else Path(root) / REQUIREMENTS / 'nginx'
    texts = []
    for file in sorted(folder.rglob('*')):
        if file.is_file() and not file.name.startswith('Dockerfile'):
            texts.append(file.read_text(errors='replace'))
    if path:
        texts.append(path.read_text(errors='replace'))
    text = '\n'.join(re.sub(r'#.*', '', t) for t in texts)
    protocols = re.findall(r'ssl_protocols\s+([^;]+);', text)
    if not protocols:
        return (
            False,
            'no ssl_protocols directive (the defaults may allow older TLS)',
        )
    allowed = {'TLSv1.2', 'TLSv1.3'}
    for value in protocols:
        names = set(value.split())
        if not names or not names <= allowed:
            return (
                False,
                f'ssl_protocols {value.strip()} (TLSv1.2 or TLSv1.3 only)',
            )
    if not re.search(r'listen\s+(\[::\]:)?443\b[^;]*\bssl\b', text):
        return False, 'no "listen 443 ssl"'
    if re.search(r'listen\s+(\[::\]:)?80\b', text):
        return False, 'also listens on port 80 (443 only)'
    return True, 'TLSv1.2/TLSv1.3 on 443'


def admin_name(env: dict[str, str]) -> Verdict:
    """The WordPress administrator's name contains no admin/administrator."""
    names = [
        (k, v)
        for k, v in env.items()
        if re.search(r'ADMIN', k, re.I)
        and re.search(r'(USER|LOGIN|NAME)', k, re.I)
        and not re.search(r'(PASS|MAIL|PWD)', k, re.I)
    ]
    if not names:
        return (
            None,
            f'no administrator name in {ENV_FILE} (looked for *ADMIN*USER*)',
        )
    bad = [f'{k}={v}' for k, v in names if 'admin' in v.lower()]
    if bad:
        return False, '; '.join(bad)
    return True, names[0][1]
