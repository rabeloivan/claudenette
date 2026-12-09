"""The machine being checked: a System that runs commands in the VM (LC_ALL=C),
the case tuple every check returns, and the facts most checks need: the
distribution, the hostname and the student's login."""
import os
import subprocess
import tempfile
from typing import Any, Optional, Sequence
import urllib.request


# wall [-n] [-t timeout] [-g group] [message | file]: print instead of
# broadcasting.
WALL_STUB = r'''#!/bin/sh
while [ $# -gt 0 ]; do
  case "$1" in
    -t|-g|--timeout|--group) shift 2 ;;
    -*) shift ;;
    *) break ;;
  esac
done
if [ $# -eq 0 ]; then
  cat
elif [ $# -eq 1 ] && [ -f "$1" ]; then
  cat "$1"
else
  echo "$*"
fi
'''


# (description, passed, expected, actual): what every check returns.
Case = tuple[str, bool, Any, Any]


class System:
    """The machine, read-only: commands (LC_ALL=C) and files."""

    def run(self, *args: str, timeout: float = 30,
            env: Optional[dict[str, str]] = None,
            ) -> tuple[Optional[int], str, str]:
        """Run a command; return its exit code, stdout and stderr."""
        try:
            done = subprocess.run(
                args,
                capture_output=True,
                text=True,
                timeout=timeout,
                errors='replace',
                env={**os.environ, 'LC_ALL': 'C', **(env or {})},
            )
        except FileNotFoundError:
            return 127, '', f'{args[0]}: not found'
        except subprocess.TimeoutExpired:
            return None, '', f'{args[0]}: still running after {timeout} s'
        return done.returncode, done.stdout, done.stderr

    def read(self, path: str) -> Optional[str]:
        """Return a file's text, or None when it cannot be read."""
        try:
            with open(path, errors='replace') as handle:
                return handle.read()
        except OSError:
            return None

    def listdir(self, path: str) -> list[str]:
        """Return the sorted names in a directory, or none."""
        try:
            return sorted(os.listdir(path))
        except OSError:
            return []

    def environ(self, name: str) -> str:
        """Return an environment variable, or an empty string."""
        return os.environ.get(name, '')

    def fetch(self, url: str) -> str:
        """The page's text after redirects, or ''."""
        try:
            with urllib.request.urlopen(url, timeout=10) as response:
                body: bytes = response.read(200000)
                return body.decode('utf-8', 'replace')
        except (OSError, ValueError):
            return ''

    def run_script(self, script: str, invoke: Sequence[str],
                   ) -> tuple[Optional[int], str, str]:
        """Run monitoring.sh with a stub wall first in PATH: (code, stdout,
        stderr)."""
        with tempfile.TemporaryDirectory() as stub:
            wall = os.path.join(stub, 'wall')
            with open(wall, 'w') as handle:
                handle.write(WALL_STUB)
            os.chmod(wall, 0o755)
            path = (
                stub
                + ':/usr/local/sbin:/usr/local/bin'
                ':/usr/sbin:/usr/bin:/sbin:/bin'
            )
            return self.run(
                *invoke, script, timeout=90, env={'PATH': path, 'LC_ALL': ''}
            )


def case(description: str, passed: Any, expected: Any,
         actual: Any = '') -> Case:
    """Return one case: description, verdict, expected and actual values."""
    return (description, bool(passed), expected, actual)


def os_release(system: System) -> dict[str, str]:
    """Return the fields of /etc/os-release."""
    values: dict[str, str] = {}
    for line in (system.read('/etc/os-release') or '').splitlines():
        if '=' in line:
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip().strip('"')
    return values


def distribution(system: System) -> str:
    """Return 'debian' or 'rocky' from /etc/os-release, or an empty string."""
    release = os_release(system)
    ids = [release.get('ID', '')] + release.get('ID_LIKE', '').split()
    return (
        'rocky'
        if 'rocky' in ids[:1]
        else ('debian' if 'debian' in ids[:1] else '')
    )


def hostname(system: System) -> str:
    """Return the machine's hostname."""
    code, out, _ = system.run('hostname')
    return (
        out.strip()
        if code == 0
        else (system.read('/etc/hostname') or '').strip()
    )


def login(system: System) -> tuple[str, str]:
    """The student's login: whoever ran sudo, else the hostname without 42."""
    user = system.environ('SUDO_USER')
    if user and user != 'root':
        return user, 'sudo'
    name = hostname(system)
    return (name[:-2], 'hostname') if name.endswith('42') else ('', '')
