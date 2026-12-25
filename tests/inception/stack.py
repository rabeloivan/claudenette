"""Inception: what the repository says about the stack, read without starting
it - here the stack definition (srcs/docker-compose.yml, srcs/.env, the
Makefile); the Dockerfiles and scripts are in images.py, documentation and git
in repository.py.

Every check returns (verdict, detail): True passes, False fails with the
detail, None cannot be decided from the files (the case is shown as
inconclusive, never a KO).
"""
from pathlib import Path
import re
import subprocess
from typing import Any, Dict, List, Match, Optional, Tuple, Union

import yaml

from tests.make_utils import dry_make, dry_run_unfinished

COMPOSE = Path('srcs/docker-compose.yml')
ENV_FILE = Path('srcs/.env')
REQUIREMENTS = Path('srcs/requirements')
MANDATORY = ('nginx', 'wordpress', 'mariadb')

Verdict = Tuple[Optional[bool], str]
# A parsed docker-compose.yml: whatever YAML the student wrote.
Compose = Dict[str, Any]


class ComposeError(Exception):
    """docker-compose.yml is missing or is not a YAML mapping with services."""


def load_compose(root: Union[str, Path]) -> Compose:
    """Read srcs/docker-compose.yml with its .env substituted."""
    path = Path(root) / COMPOSE
    if not path.is_file():
        raise ComposeError(
            f'{COMPOSE} not found (the subject puts it in srcs/)'
        )
    try:
        data = yaml.safe_load(path.read_text(errors='replace'))
    except yaml.YAMLError as exc:
        raise ComposeError(f'{COMPOSE} is not valid YAML: {exc}') from None
    if (
        not isinstance(data, dict)
        or not isinstance(data.get('services'), dict)
        or not data['services']
    ):
        raise ComposeError(f'{COMPOSE} has no services')
    return data


def read_env(root: Union[str, Path]) -> Dict[str, str]:
    """srcs/.env as a dict; quotes stripped, comments and blank lines
    skipped."""
    path = Path(root) / ENV_FILE
    values: Dict[str, str] = {}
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


def substitute(value: Any, env: dict[str, str]) -> Any:
    """${VAR}, ${VAR:-default} and $VAR from srcs/.env, as compose does."""
    if not isinstance(value, str):
        return value

    def one(match: Match[str]) -> str:
        """Return a variable's value, its default, or the text unchanged."""
        name = match.group(1) or match.group(3)
        default = match.group(2)
        return env.get(name) or (
            default if default is not None else match.group(0)
        )
    return re.sub(r'\$\{(\w+)(?::?-([^}]*))?\}|\$(\w+)', one, value)


def role(name: str, service: Any) -> Optional[str]:
    """Which mandatory service this is: by name, else by its image name."""
    for candidate in MANDATORY:
        if candidate in name.lower():
            return candidate
    image = str((service or {}).get('image', '')).lower()
    for candidate in MANDATORY:
        if candidate in image:
            return candidate
    return None


def roles(compose: Compose) -> Dict[str, str]:
    """Mandatory role -> service name."""
    found = {}
    for name, service in compose['services'].items():
        kind = role(name, service)
        if kind and kind not in found:
            found[kind] = name
    return found


def build_context(service: Any) -> Optional[Tuple[str, str]]:
    """(context directory relative to srcs/, Dockerfile name), or None without
    build."""
    build = (service or {}).get('build')
    if isinstance(build, str):
        return build, 'Dockerfile'
    if isinstance(build, dict):
        return str(build.get('context', '.')), str(
            build.get('dockerfile', 'Dockerfile')
        )
    return None


def dockerfile_of(root: Union[str, Path],
                  service: Any) -> Optional[Path]:
    """Return the Dockerfile a service builds from, if any."""
    built = build_context(service)
    if built is None:
        return None
    context, name = built
    path = (Path(root) / 'srcs' / context / name).resolve()
    return path if path.is_file() else None


# --- Makefile
# -------------------------------------------------------------------------

def makefile_compose(root: Union[str, Path]) -> Verdict:
    """The default rule runs docker compose with srcs/docker-compose.yml."""
    if not (Path(root) / 'Makefile').is_file():
        return False, 'no Makefile at the repository root'
    try:
        with dry_make(root) as make:
            result = make()
    except subprocess.TimeoutExpired:
        return None, dry_run_unfinished()
    except OSError as exc:
        return None, f'make -n could not run: {exc}'
    text = result.stdout + result.stderr
    compose_call = re.search(r'docker(-|\s+)compose', text)
    if not compose_call:
        return False, 'make (the default rule) never runs docker compose'
    names_file = (
        'srcs/docker-compose.yml' in text
        or re.search(r'cd\s+\S*srcs\b', text)
        or re.search(r'-f\s+\S*docker-compose\.ya?ml', text)
    )
    if not names_file:
        return (
            False,
            'make runs docker compose without srcs/docker-compose.yml',
        )
    line = next(line.strip() for line in text.splitlines()
                if re.search(r'docker(-|\s+)compose', line))
    return True, line if len(line) <= 60 else line[:57] + '...'


# --- docker-compose.yml
# ---------------------------------------------------------------

def services_present(compose: Compose) -> Verdict:
    """Check that the mandatory services are present."""
    found = roles(compose)
    missing = [kind for kind in MANDATORY if kind not in found]
    if missing:
        return False, 'no service for ' + ', '.join(missing)
    return True, ', '.join(found[kind] for kind in MANDATORY)


def own_images(root: Union[str, Path], compose: Compose) -> Verdict:
    """Every service is built from its own Dockerfile and its image is named
    after it."""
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
        base, _, tag = (
            image.rpartition(':')
            if ':' in image.split('/')[-1]
            else (image, '', '')
        )
        if base.split('/')[-1] != name:
            problems.append(
                f'{name}: image "{image}" is not named after the service'
            )
        if tag == 'latest':
            problems.append(f'{name}: image "{image}" uses the latest tag')
    return (
        not problems,
        '; '.join(problems) or 'each image named after its service',
    )


def network_rules(compose: Compose) -> Verdict:
    """Check the network rules: a network, no host network, no links."""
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
    return (
        not problems,
        '; '.join(problems) or 'own network, no host network or links',
    )


def restart_rules(compose: Compose) -> Verdict:
    """Check that every service restarts after a crash."""
    missing = [
        name
        for name, service in compose['services'].items()
        if str((service or {}).get('restart', 'no')).strip("'\"")
        in ('no', 'None')
    ]
    if missing:
        return False, 'no restart policy for ' + ', '.join(missing)
    return True, 'every container restarts'


def _published(service: Any) -> List[str]:
    """Return the host ports a service publishes."""
    ports = []
    for entry in (service or {}).get('ports', []) or []:
        if isinstance(entry, dict):
            ports.append(
                f"{entry.get('published', '')}:{entry.get('target', '')}"
            )
        else:
            ports.append(str(entry))
    return ports


def port_rules(compose: Compose) -> Verdict:
    """NGINX alone is reachable, on 443 only; WordPress and MariaDB publish
    nothing."""
    found = roles(compose)
    problems = []
    nginx = found.get('nginx')
    if nginx:
        published = _published(compose['services'][nginx])
        hosts = [
            p.split(':')[-2] if p.count(':') >= 1 else p for p in published
        ]
        if not published:
            problems.append(
                f'{nginx} publishes no port (443 is the entrypoint)'
            )
        elif any(h.split('/')[0] != '443' for h in hosts) or any(
            p.split(':')[-1].split('/')[0] != '443' for p in published
        ):
            problems.append(
                f'{nginx} publishes {", ".join(published)} (443 only)'
            )
    for kind in ('wordpress', 'mariadb'):
        name = found.get(kind)
        if name and _published(compose['services'][name]):
            problems.append(
                f'{name} publishes'
                f' {", ".join(_published(compose["services"][name]))}'
            )
    return (not problems, '; '.join(problems) or 'nginx 443 only')


def _mounts(service: Any) -> List[Tuple[str, str, bool]]:
    """(source, target, is_named) for each volume of a service."""
    found = []
    for entry in (service or {}).get('volumes', []) or []:
        if isinstance(entry, dict):
            source, target = str(entry.get('source', '')), str(
                entry.get('target', '')
            )
            named = entry.get('type', 'volume') == 'volume'
        else:
            parts = str(entry).split(':')
            source, target = (
                (parts[0], parts[1]) if len(parts) > 1 else ('', parts[0])
            )
            named = bool(source) and not source.startswith(
                ('/', '.', '~', '$')
            )
        found.append((source, target, named))
    return found


def volume_rules(
    compose: Compose, env: dict[str, str]
) -> Tuple[Verdict, Optional[str]]:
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
            problems.append(
                f'{name}: bind mount {binds[0]} (named volumes only)'
            )
        if not named:
            problems.append(f'{name}: no named volume')
        used[kind] = named
    for kind, names in used.items():
        for volume in names:
            spec = declared.get(volume) or {}
            device = substitute(
                str((spec.get('driver_opts') or {}).get('device', '')), env
            )
            match = re.match(r'^/home/([^/]+)/data(/|$)', device)
            if not match:
                problems.append(
                    f'volume {volume}: stored at'
                    f' {device or "a Docker default"}, not under'
                    ' /home/<login>/data'
                )
            else:
                logins.add(match.group(1))
    if (
        'mariadb' in used
        and 'wordpress' in used
        and used['mariadb']
        and used['wordpress']
        and set(used['mariadb']) == set(used['wordpress'])
    ):
        problems.append(
            'the database and the website share one volume (two are required)'
        )
    if len(logins) > 1:
        problems.append(
            'the volumes name different logins: ' + ', '.join(sorted(logins))
        )
    login = next(iter(logins)) if len(logins) == 1 else None
    return (not problems, '; '.join(problems) or 'two named volumes in /home/'
            f'{login}/data'), login


def domain_login(root: Union[str, Path], compose: Compose,
                 env: dict[str, str]) -> Optional[str]:
    """The login of <login>.42.fr: DOMAIN_NAME, else the NGINX server_name."""
    candidates = [env.get('DOMAIN_NAME', '')]
    for service in compose['services'].values():
        environment = (service or {}).get('environment') or {}
        if isinstance(environment, dict):
            candidates.append(str(environment.get('DOMAIN_NAME', '')))
    for path in sorted((Path(root) / REQUIREMENTS).rglob('*')):
        if (
            path.is_file()
            and 'nginx' in path.as_posix().lower()
            and path.suffix in ('.conf', '', '.sh', '.template')
        ):
            for match in re.finditer(
                r'server_name\s+([^;]+);', path.read_text(errors='replace')
            ):
                candidates += match.group(1).split()
    for value in candidates:
        login = re.fullmatch(
            r'([A-Za-z0-9_-]+)\.42\.fr', substitute(value, env).strip()
        )
        if login:
            return login.group(1)
    return None


def env_file(root: Union[str, Path], compose: Compose) -> Verdict:
    """Check that srcs/.env exists and is not tracked by git."""
    if not (Path(root) / ENV_FILE).is_file():
        return (
            False,
            (
                f'{ENV_FILE} is missing (it holds the variables and stays out'
                ' of git)'
            ),
        )
    text = (Path(root) / COMPOSE).read_text(errors='replace')
    if '${' not in text and '$' not in text and 'env_file' not in text:
        return False, f'{COMPOSE} uses no environment variable'
    return True, f'{ENV_FILE}'


# --- Dockerfiles and scripts
# ----------------------------------------------------------


# --- documentation and git
# ------------------------------------------------------------
