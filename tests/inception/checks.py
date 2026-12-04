"""Inception: what the repository says about the stack, read without starting it.

Every check returns (verdict, detail): True passes, False fails with the detail, None
cannot be decided from the files (the case is shown as inconclusive, never a KO).
"""
from datetime import date
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
from typing import Dict, List, Optional, Tuple

import yaml

COMPOSE = Path('srcs/docker-compose.yml')
ENV_FILE = Path('srcs/.env')
REQUIREMENTS = Path('srcs/requirements')
MANDATORY = ('nginx', 'wordpress', 'mariadb')
DOCS = ('USER_DOC.md', 'DEV_DOC.md')

# "built either from the penultimate stable version of Alpine or Debian". Checked on
# 2026-12-03 against debian.org (13 "trixie" stable since 2025-08-09, 13.8 on 2026-11-21)
# and alpinelinux.org (3.24.0 on 2026-06-09 the newest stable branch, 3.25 not yet
# released; Alpine branches every May-June and November-December). Refresh in every
# release. 'next' is the earliest date the following stable branch may exist: from then
# on neither row is certain, so both are inconclusive (never a KO, never a false OK)
# until the table is refreshed.
CHECKED = date(2026, 12, 3)
BASES = {
    'debian': {'penultimate': ('12', 'bookworm', 'oldstable'),
               'newest': ('13', 'trixie', 'stable'), 'next': date(2027, 6, 1)},
    'alpine': {'penultimate': ('3.23',), 'newest': ('3.24',), 'next': date(2027, 1, 1)},
}
Verdict = Tuple[Optional[bool], str]


class ComposeError(Exception):
    """docker-compose.yml is missing or is not a YAML mapping with services."""


def load_compose(root) -> dict:
    path = Path(root) / COMPOSE
    if not path.is_file():
        raise ComposeError(f'{COMPOSE} not found (the subject puts it in srcs/)')
    try:
        data = yaml.safe_load(path.read_text(errors='replace'))
    except yaml.YAMLError as exc:
        raise ComposeError(f'{COMPOSE} is not valid YAML: {exc}') from None
    if not isinstance(data, dict) or not isinstance(data.get('services'), dict) \
            or not data['services']:
        raise ComposeError(f'{COMPOSE} has no services')
    return data


def read_env(root) -> Dict[str, str]:
    """srcs/.env as a dict; quotes stripped, comments and blank lines skipped."""
    path = Path(root) / ENV_FILE
    values = {}
    if not path.is_file():
        return values
    for line in path.read_text(errors='replace').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip().removeprefix('export ').strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        values[key] = value
    return values


def substitute(value, env):
    """${VAR}, ${VAR:-default} and $VAR from srcs/.env, as compose does."""
    if not isinstance(value, str):
        return value

    def one(match):
        name = match.group(1) or match.group(3)
        default = match.group(2)
        return env.get(name) or (default if default is not None else match.group(0))
    return re.sub(r'\$\{(\w+)(?::?-([^}]*))?\}|\$(\w+)', one, value)


def role(name, service) -> Optional[str]:
    """Which mandatory service this is: by name, else by its image name."""
    for candidate in MANDATORY:
        if candidate in name.lower():
            return candidate
    image = str((service or {}).get('image', '')).lower()
    for candidate in MANDATORY:
        if candidate in image:
            return candidate
    return None


def roles(compose) -> Dict[str, str]:
    """Mandatory role -> service name."""
    found = {}
    for name, service in compose['services'].items():
        kind = role(name, service)
        if kind and kind not in found:
            found[kind] = name
    return found


def build_context(service) -> Optional[Tuple[str, str]]:
    """(context directory relative to srcs/, Dockerfile name), or None without build."""
    build = (service or {}).get('build')
    if isinstance(build, str):
        return build, 'Dockerfile'
    if isinstance(build, dict):
        return str(build.get('context', '.')), str(build.get('dockerfile', 'Dockerfile'))
    return None


def dockerfile_of(root, service) -> Optional[Path]:
    built = build_context(service)
    if built is None:
        return None
    context, name = built
    path = (Path(root) / 'srcs' / context / name).resolve()
    return path if path.is_file() else None


# --- Makefile -------------------------------------------------------------------------

def makefile_compose(root) -> Verdict:
    """The default rule runs docker compose with srcs/docker-compose.yml."""
    if not (Path(root) / 'Makefile').is_file():
        return False, 'no Makefile at the repository root'
    try:
        result = subprocess.run(['make', '-n'], cwd=root, capture_output=True, text=True,
                                timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f'make -n could not run: {exc}'
    text = result.stdout + result.stderr
    compose_call = re.search(r'docker(-|\s+)compose', text)
    if not compose_call:
        return False, 'make (the default rule) never runs docker compose'
    names_file = 'srcs/docker-compose.yml' in text or re.search(
        r'cd\s+\S*srcs\b', text) or re.search(r'-f\s+\S*docker-compose\.ya?ml', text)
    if not names_file:
        return False, 'make runs docker compose without srcs/docker-compose.yml'
    line = next(line.strip() for line in text.splitlines()
                if re.search(r'docker(-|\s+)compose', line))
    return True, line if len(line) <= 60 else line[:57] + '...'


# --- docker-compose.yml ---------------------------------------------------------------

def services_present(compose) -> Verdict:
    found = roles(compose)
    missing = [kind for kind in MANDATORY if kind not in found]
    if missing:
        return False, 'no service for ' + ', '.join(missing)
    return True, ', '.join(found[kind] for kind in MANDATORY)


def own_images(root, compose) -> Verdict:
    """Every service is built from its own Dockerfile and its image is named after it."""
    problems = []
    for name, service in compose['services'].items():
        service = service or {}
        if build_context(service) is None:
            problems.append(f'{name}: no build (a ready-made image)')
            continue
        if dockerfile_of(root, service) is None:
            problems.append(f'{name}: its Dockerfile is missing')
        image = service.get('image')
        if image is None:
            problems.append(f'{name}: no image name (compose would call it '
                            f'<project>-{name})')
            continue
        image = str(image)
        base, _, tag = image.rpartition(':') if ':' in image.split('/')[-1] else (image, '', '')
        if base.split('/')[-1] != name:
            problems.append(f'{name}: image "{image}" is not named after the service')
        if tag == 'latest':
            problems.append(f'{name}: image "{image}" uses the latest tag')
    return (not problems, '; '.join(problems) or 'each image named after its service')


def network_rules(compose) -> Verdict:
    problems = []
    if not compose.get('networks'):
        problems.append('no top-level networks: entry')
    for name, service in compose['services'].items():
        service = service or {}
        if str(service.get('network_mode', '')).lower() == 'host':
            problems.append(f'{name}: network_mode: host')
        for key in ('links', 'external_links'):
            if key in service:
                problems.append(f'{name}: {key}:')
    found = roles(compose)
    for kind in MANDATORY:
        name = found.get(kind)
        if name and not (compose['services'][name] or {}).get('networks'):
            problems.append(f'{name}: not attached to a network')
    return (not problems, '; '.join(problems) or 'own network, no host network or links')


def restart_rules(compose) -> Verdict:
    missing = [name for name, service in compose['services'].items()
               if str((service or {}).get('restart', 'no')).strip("'\"") in ('no', 'None')]
    if missing:
        return False, 'no restart policy for ' + ', '.join(missing)
    return True, 'every container restarts'


def _published(service) -> List[str]:
    ports = []
    for entry in (service or {}).get('ports', []) or []:
        if isinstance(entry, dict):
            ports.append(f"{entry.get('published', '')}:{entry.get('target', '')}")
        else:
            ports.append(str(entry))
    return ports


def port_rules(compose) -> Verdict:
    """NGINX alone is reachable, on 443 only; WordPress and MariaDB publish nothing."""
    found = roles(compose)
    problems = []
    nginx = found.get('nginx')
    if nginx:
        published = _published(compose['services'][nginx])
        hosts = [p.split(':')[-2] if p.count(':') >= 1 else p for p in published]
        if not published:
            problems.append(f'{nginx} publishes no port (443 is the entrypoint)')
        elif any(h.split('/')[0] != '443' for h in hosts) or \
                any(p.split(':')[-1].split('/')[0] != '443' for p in published):
            problems.append(f'{nginx} publishes {", ".join(published)} (443 only)')
    for kind in ('wordpress', 'mariadb'):
        name = found.get(kind)
        if name and _published(compose['services'][name]):
            problems.append(f'{name} publishes {", ".join(_published(compose["services"][name]))}')
    return (not problems, '; '.join(problems) or 'nginx 443 only')


def _mounts(service):
    """(source, target, is_named) for each volume of a service."""
    found = []
    for entry in (service or {}).get('volumes', []) or []:
        if isinstance(entry, dict):
            source, target = str(entry.get('source', '')), str(entry.get('target', ''))
            named = entry.get('type', 'volume') == 'volume'
        else:
            parts = str(entry).split(':')
            source, target = (parts[0], parts[1]) if len(parts) > 1 else ('', parts[0])
            named = bool(source) and not source.startswith(('/', '.', '~', '$'))
        found.append((source, target, named))
    return found


def volume_rules(compose, env) -> Tuple[Verdict, Optional[str]]:
    """Two named volumes (database, website) stored under /home/<login>/data.

    Also returns the login the volumes name, for the domain check.
    """
    declared = compose.get('volumes') or {}
    found = roles(compose)
    problems, logins, used = [], set(), {}
    for kind in ('mariadb', 'wordpress'):
        name = found.get(kind)
        if not name:
            continue
        mounts = _mounts(compose['services'][name])
        binds = [s for s, _, named in mounts if s and not named]
        named = [s for s, _, is_named in mounts if is_named]
        if binds:
            problems.append(f'{name}: bind mount {binds[0]} (named volumes only)')
        if not named:
            problems.append(f'{name}: no named volume')
        used[kind] = named
    for kind, names in used.items():
        for volume in names:
            spec = declared.get(volume) or {}
            device = substitute(str((spec.get('driver_opts') or {}).get('device', '')), env)
            match = re.match(r'^/home/([^/]+)/data(/|$)', device)
            if not match:
                problems.append(f'volume {volume}: stored at {device or "a Docker default"}, '
                                'not under /home/<login>/data')
            else:
                logins.add(match.group(1))
    if 'mariadb' in used and 'wordpress' in used and used['mariadb'] and used['wordpress'] \
            and set(used['mariadb']) == set(used['wordpress']):
        problems.append('the database and the website share one volume (two are required)')
    if len(logins) > 1:
        problems.append('the volumes name different logins: ' + ', '.join(sorted(logins)))
    login = next(iter(logins)) if len(logins) == 1 else None
    return (not problems, '; '.join(problems) or 'two named volumes in /home/'
            f'{login}/data'), login


def domain_login(root, compose, env) -> Optional[str]:
    """The login of <login>.42.fr: DOMAIN_NAME, else the NGINX server_name."""
    candidates = [env.get('DOMAIN_NAME', '')]
    for service in compose['services'].values():
        environment = (service or {}).get('environment') or {}
        if isinstance(environment, dict):
            candidates.append(str(environment.get('DOMAIN_NAME', '')))
    for path in sorted((Path(root) / REQUIREMENTS).rglob('*')):
        if path.is_file() and 'nginx' in path.as_posix().lower() and path.suffix in (
                '.conf', '', '.sh', '.template'):
            for match in re.finditer(r'server_name\s+([^;]+);', path.read_text(errors='replace')):
                candidates += match.group(1).split()
    for value in candidates:
        match = re.fullmatch(r'([A-Za-z0-9_-]+)\.42\.fr', substitute(value, env).strip())
        if match:
            return match.group(1)
    return None


def env_file(root, compose) -> Verdict:
    if not (Path(root) / ENV_FILE).is_file():
        return False, f'{ENV_FILE} is missing (it holds the variables and stays out of git)'
    text = (Path(root) / COMPOSE).read_text(errors='replace')
    if '${' not in text and '$' not in text and 'env_file' not in text:
        return False, f'{COMPOSE} uses no environment variable'
    return True, f'{ENV_FILE}'


# --- Dockerfiles and scripts ----------------------------------------------------------

def dockerfiles(root) -> List[Path]:
    return sorted(p for p in (Path(root) / REQUIREMENTS).rglob('Dockerfile*') if p.is_file())


def instructions(path) -> List[Tuple[str, str]]:
    """(INSTRUCTION, arguments) with line continuations joined, comments dropped."""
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


def base_verdict(image, today=None) -> Verdict:
    """One FROM image against the penultimate-stable table."""
    today = today or date.today()
    image = image.split('@')[0]
    name, _, tag = image.partition(':')
    name = name.split('/')[-1] if name.startswith(('docker.io/', 'library/')) else name
    name = name.removeprefix('library/')
    if name not in BASES:
        return False, f'{image}: not Debian or Alpine (a ready-made image)'
    if not tag or tag == 'latest':
        return False, f'{image}: no version (latest)'
    table = BASES[name]
    release = tag.split('-')[0]
    if any(release == v or release.startswith(v + '.') for v in table['penultimate']):
        if today >= table['next']:
            # A newer branch may exist by now: this one may be third newest.
            return None, (f'{image}: the penultimate {name} release when this check was '
                          f'written ({CHECKED.isoformat()}); a newer release may have '
                          'replaced it')
        return True, image
    if any(release == v or release.startswith(v + '.') for v in table['newest']):
        if today >= table['next']:
            return None, (f'{image}: the newest {name} release when this check was written '
                          f'({CHECKED.isoformat()}); a newer one may have made it the '
                          'penultimate')
        return False, f'{image}: the newest stable {name}, not the penultimate'
    return False, f'{image}: not the penultimate stable {name} ' \
        f'({" / ".join(table["penultimate"])})'


def base_images(root, today=None) -> Verdict:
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


def dockerfile_passwords(root) -> Verdict:
    """ENV/ARG lines that give a password-like name a literal value."""
    problems = []
    for path in dockerfiles(root):
        for head, rest in instructions(path):
            if head not in ('ENV', 'ARG'):
                continue
            pairs = re.findall(r'(\w+)\s*=\s*("[^"]*"|\'[^\']*\'|\S+)', rest) or \
                ([tuple(rest.split(None, 1))] if head == 'ENV' and len(rest.split()) > 1
                 else [])
            for name, value in pairs:
                value = value.strip('"\'')
                if SECRET_NAME.search(name) and value and not value.startswith('$') \
                        and not value.startswith('/run/secrets') and '_FILE' not in name:
                    problems.append(f'{path.relative_to(root)}: {head} {name}=…')
    return (not problems, '; '.join(problems) or 'no password in any Dockerfile')


LOOPS = [
    (re.compile(r'\btail\s+(-\w*f\w*|--follow)\b'), 'tail -f'),
    (re.compile(r'\bsleep\s+infinity\b'), 'sleep infinity'),
    (re.compile(r'\bwhile\s+(true|:|\[\s*1\s*\]|\(\(\s*1\s*\)\))\s*;?\s*(do\b|$)'),
     'while true'),
    (re.compile(r'\bfor\s*\(\(\s*;\s*;\s*\)\)'), 'for (( ; ; ))'),
]


def _script_files(root) -> List[Path]:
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


def _bare_shell(arguments) -> bool:
    text = arguments.strip()
    try:
        words = json.loads(text) if text.startswith('[') else shlex.split(text)
    except (ValueError, TypeError):
        return False
    return bool(words) and os.path.basename(str(words[0])) in ('bash', 'sh', 'zsh') \
        and len(words) == 1


def infinite_loops(root) -> Verdict:
    """No tail -f, sleep infinity, while true or a bare shell keeps a container alive."""
    problems = []
    for path in dockerfiles(root):
        for head, rest in instructions(path):
            if head in ('CMD', 'ENTRYPOINT'):
                for pattern, label in LOOPS:
                    if pattern.search(rest):
                        problems.append(f'{path.relative_to(root)}: {head} {label}')
                if _bare_shell(rest):
                    problems.append(f'{path.relative_to(root)}: {head} runs a bare shell')
    for path in _script_files(root):
        for number, line in enumerate(path.read_text(errors='replace').splitlines(), 1):
            code = line.split('#', 1)[0] if not line.lstrip().startswith('#!') else ''
            for pattern, label in LOOPS:
                if pattern.search(code):
                    problems.append(f'{path.relative_to(root)}:{number}: {label}')
    return (not problems, '; '.join(problems) or 'no tail -f, sleep infinity or endless loop')


def _installs(path) -> str:
    return ' '.join(rest for head, rest in instructions(path) if head == 'RUN').lower()


def single_purpose(root, compose) -> Verdict:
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
        if kind == 'wordpress' and not re.search(r'php[\d.]*-fpm|php\d*-fpm|php-fpm', installed):
            problems.append(f'{name}: no php-fpm installed')
        if kind == 'mariadb' and 'mariadb' not in installed:
            problems.append(f'{name}: MariaDB is not installed')
    return (not problems, '; '.join(problems) or 'one service per container')


def tls_rules(root, compose) -> Verdict:
    """NGINX listens on 443 with ssl_protocols limited to TLSv1.2 and/or TLSv1.3."""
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
        return False, 'no ssl_protocols directive (the defaults may allow older TLS)'
    allowed = {'TLSv1.2', 'TLSv1.3'}
    for value in protocols:
        names = set(value.split())
        if not names or not names <= allowed:
            return False, f'ssl_protocols {value.strip()} (TLSv1.2 or TLSv1.3 only)'
    if not re.search(r'listen\s+(\[::\]:)?443\b[^;]*\bssl\b', text):
        return False, 'no "listen 443 ssl"'
    if re.search(r'listen\s+(\[::\]:)?80\b', text):
        return False, 'also listens on port 80 (443 only)'
    return True, 'TLSv1.2/TLSv1.3 on 443'


def admin_name(env) -> Verdict:
    """The WordPress administrator's name contains no admin/administrator."""
    names = [(k, v) for k, v in env.items()
             if re.search(r'ADMIN', k, re.I) and re.search(r'(USER|LOGIN|NAME)', k, re.I)
             and not re.search(r'(PASS|MAIL|PWD)', k, re.I)]
    if not names:
        return None, f'no administrator name in {ENV_FILE} (looked for *ADMIN*USER*)'
    bad = [f'{k}={v}' for k, v in names if 'admin' in v.lower()]
    if bad:
        return False, '; '.join(bad)
    return True, names[0][1]


# --- documentation and git ------------------------------------------------------------

def docs_present(root) -> Verdict:
    missing = [name for name in DOCS
               if not (Path(root) / name).is_file()
               or not (Path(root) / name).read_text(errors='replace').strip()]
    if missing:
        return False, 'missing or empty: ' + ', '.join(missing)
    return True, ', '.join(DOCS)


CREDENTIAL_VALUE = re.compile(
    r'^[ \t]*-?[ \t]*["\']?(\w*(PASS|PWD|SECRET|TOKEN|API_?KEY)\w*)["\']?[ \t]*[:=][ \t]*'
    r'["\']?([^"\'\s$#][^"\'\s#]*)', re.I | re.M)


def tree_under(directory, root='.') -> List[str]:
    """Every path below directory, relative to it (the extra-file list of an entry
    keyed on a subdirectory file); caches skipped as in the Python projects."""
    base = Path(root) / directory
    return [p.relative_to(base).as_posix() for p in sorted(base.rglob('*'))
            if not any(part in ('__pycache__', '.mypy_cache') for part in p.parts)]


def tracked_files(root) -> Optional[List[str]]:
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


def credentials_in_git(root) -> Verdict:
    """No .env, secrets/ file or literal password in what git tracks."""
    files = tracked_files(root)
    if files is None:
        return None, 'no git repository here (git ls-files is how this is checked)'
    problems = []
    for name in files:
        path = Path(name)
        if path.name == '.env' or (path.parts and path.parts[0] == 'secrets'
                                   and path.name not in ('.gitkeep', '.gitignore')):
            problems.append(f'{name} is tracked by git')
            continue
        full = Path(root) / name
        if full.suffix in ('.yml', '.yaml', '.sh', '.conf', '.cnf', '.sql', '.php', '') \
                or full.name.startswith('Dockerfile'):
            try:
                text = full.read_text(errors='replace')
            except OSError:
                continue
            for match in CREDENTIAL_VALUE.finditer(text):
                value = match.group(3)
                if match.group(1).lower() == 'secrets' or \
                        value.lower() in ('true', 'false', 'yes', 'no', 'null', 'none') or \
                        value.startswith(('/run/secrets', '/', '{', '<', '[')):
                    continue
                problems.append(f'{name}: {match.group(1)} has a literal value')
                break
    return (not problems, '; '.join(problems) or 'none tracked')
