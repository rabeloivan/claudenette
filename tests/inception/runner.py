"""The Inception entries: the stack is read from its files, never started."""
from pathlib import Path

from tests.call_me_maybe.runner import _check_factory
from utils.reporting import function_report
from utils.runner import TestInconclusive
from utils.ui import (CasePresentation, print_command_execution, print_exercise_result,
                      print_test_section, print_test_unknown)

from . import checks


class Cases:
    """Numbered cases of one entry; an undecidable case is shown with '?' and noted."""

    def __init__(self):
        self.counter = [0, 0]
        self.check = _check_factory(self.counter)
        self.notes = []

    def verdict(self, result, description, expected, title):
        ok, detail = result
        if ok is None:
            self.counter[1] += 1
            print_test_unknown(self.counter[1], description, presentation=CasePresentation(
                title, expected=expected, actual=detail))
            self.notes.append(f'{title}: {detail}.')
            return None
        return self.check(ok, description, expected, detail, title=title,
                          value=detail if ok else '')


def _makefile(root):
    cases = Cases()
    print_command_execution('make -n (the commands your default rule would run; nothing '
                            'is built or started)')
    cases.verdict(checks.makefile_compose(root), 'the Makefile builds the stack with '
                  'docker compose', 'docker compose with srcs/docker-compose.yml',
                  'docker compose')
    return cases


def _compose(root):
    cases = Cases()
    print_command_execution(f'reading {checks.COMPOSE} and {checks.ENV_FILE} (nothing is '
                            'started)')
    try:
        compose = checks.load_compose(root)
    except checks.ComposeError as exc:
        cases.check(False, 'docker-compose.yml can be read', 'a YAML file with services',
                    str(exc), title='Compose file')
        return cases
    env = checks.read_env(root)

    print_test_section('Services')
    cases.verdict(checks.services_present(compose), 'one container each for NGINX, '
                  'WordPress and MariaDB', 'nginx, wordpress and mariadb services',
                  'Mandatory services')
    cases.verdict(checks.own_images(root, compose), 'every image is built from your own '
                  'Dockerfile and named after its service', 'build: and image: <service>, '
                  'never the latest tag', 'Own images')
    cases.verdict(checks.restart_rules(compose), 'containers restart after a crash',
                  'a restart policy on every service', 'Restart')

    print_test_section('Network and ports')
    cases.verdict(checks.network_rules(compose), 'a Docker network connects the containers',
                  'a networks: entry, no host network, no links', 'Network')
    cases.verdict(checks.port_rules(compose), 'NGINX is the only entrypoint, on 443',
                  'nginx publishes 443 only; wordpress and mariadb publish nothing', 'Ports')

    print_test_section('Volumes, variables and domain')
    volumes, volume_login = checks.volume_rules(compose, env)
    cases.verdict(volumes, 'the database and the website are named volumes in '
                  '/home/<login>/data', 'two named volumes, no bind mounts', 'Volumes')
    cases.verdict(checks.env_file(root, compose), 'the variables live in srcs/.env',
                  f'{checks.ENV_FILE} used by the compose file', '.env file')
    domain = checks.domain_login(root, compose, env)
    if domain is None:
        login = (None, 'no <login>.42.fr in DOMAIN_NAME or the NGINX server_name')
    elif volume_login is None:
        login = (None, f'{domain}.42.fr found, but no volume under /home/<login>/data')
    else:
        login = (domain == volume_login, f'{domain}.42.fr and /home/{volume_login}/data')
    cases.verdict(login, 'the domain and the volumes use the same login',
                  '<login>.42.fr and /home/<login>/data with one login', 'Login')
    return cases


def _requirements(root):
    cases = Cases()
    print_command_execution(f'reading every Dockerfile, script and configuration under '
                            f'{checks.REQUIREMENTS}')
    try:
        compose = checks.load_compose(root)
    except checks.ComposeError:
        compose = {'services': {}}
    env = checks.read_env(root)

    print_test_section('Images')
    cases.verdict(checks.base_images(root), 'each image starts from the penultimate stable '
                  'Debian or Alpine', f'debian:12 (bookworm) or alpine:3.23, checked '
                  f'{checks.CHECKED.isoformat()}', 'Base images')
    cases.verdict(checks.dockerfile_passwords(root), 'no password in a Dockerfile',
                  'credentials from .env or secrets, never written in a Dockerfile',
                  'Passwords')
    cases.verdict(checks.infinite_loops(root), 'no container is kept alive by a hack',
                  'no tail -f, sleep infinity, while true or bare shell', 'PID 1')

    print_test_section('Services')
    cases.verdict(checks.single_purpose(root, compose), 'WordPress runs php-fpm without '
                  'nginx; MariaDB runs alone', 'one service per container', 'One service')
    cases.verdict(checks.tls_rules(root, compose), 'NGINX accepts TLSv1.2 or TLSv1.3 only',
                  'ssl_protocols TLSv1.2 and/or TLSv1.3, listen 443 ssl', 'TLS')
    cases.verdict(checks.admin_name(env), 'the WordPress administrator is not called admin',
                  'an administrator name without admin/administrator', 'Administrator')
    return cases


def _project(root):
    cases = Cases()
    print_command_execution('reading the documentation and git ls-files (what your '
                            'repository tracks)')
    cases.verdict(checks.docs_present(root), 'user and developer documentation at the root',
                  'USER_DOC.md and DEV_DOC.md', 'Documentation')
    cases.verdict(checks.credentials_in_git(root), 'no credential is tracked by git',
                  '.env and secrets/ ignored, no literal password in tracked files',
                  'Credentials')
    return cases


def _report(name, body, path):
    # Every entry reads the whole stack: the submission directory, where main.py runs.
    root = Path.cwd()
    with function_report(name) as group:
        cases = body(root)
        passed, total = cases.counter
        decided = total - len(cases.notes)
        print_exercise_result(name, passed, decided)
        success = decided > 0 and passed == decided
        if group is not None:
            group.success = success
        if success and cases.notes:
            raise TestInconclusive(' '.join(cases.notes))
        return success


def run_makefile(path):
    return _report('Makefile', _makefile, path)


def run_compose(path):
    return _report('docker-compose.yml', _compose, path)


def run_requirements(path):
    return _report('requirements', _requirements, path)


def run_project(path):
    return _report('documentation and git', _project, path)
