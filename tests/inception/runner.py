"""The Inception entries: the stack is read from its files, never started."""

from pathlib import Path

from tests.case_kit import Cases, report_entry
from utils.ui import print_command_execution, print_test_section

from . import images, repository, stack


def _makefile(root: Path) -> Cases:
    """Grade the Makefile."""
    cases = Cases()
    print_command_execution(
        'make -n (the commands your default rule would run; nothing '
        'is built or started)'
    )
    cases.verdict(
        stack.makefile_compose(root),
        'the Makefile builds the stack with ' 'docker compose',
        'docker compose with srcs/docker-compose.yml',
        'docker compose',
    )
    return cases


def _compose(root: Path) -> Cases:
    """Grade docker-compose.yml: services, network, volumes, restart and
    .env.
    """
    cases = Cases()
    print_command_execution(
        f'reading {stack.COMPOSE} and {stack.ENV_FILE} (nothing is ' 'started)'
    )
    try:
        compose = stack.load_compose(root)
    except stack.ComposeError as exc:
        cases.check(
            False,
            'docker-compose.yml can be read',
            'a YAML file with services',
            str(exc),
            title='Compose file',
        )
        return cases
    env = stack.read_env(root)

    print_test_section('Services')
    cases.verdict(
        stack.services_present(compose),
        'one container each for NGINX, ' 'WordPress and MariaDB',
        'nginx, wordpress and mariadb services',
        'Mandatory services',
    )
    cases.verdict(
        stack.own_images(root, compose),
        'every image is built from your own '
        'Dockerfile and named after its service',
        'build: and image: <service>, ' 'never the latest tag',
        'Own images',
    )
    cases.verdict(
        stack.restart_rules(compose),
        'containers restart after a crash',
        'a restart policy on every service',
        'Restart',
    )

    print_test_section('Network and ports')
    cases.verdict(
        stack.network_rules(compose),
        'a Docker network connects the containers',
        'a networks: entry, no host network, no links',
        'Network',
    )
    cases.verdict(
        stack.port_rules(compose),
        'NGINX is the only entrypoint, on 443',
        'nginx publishes 443 only; wordpress and mariadb publish nothing',
        'Ports',
    )

    print_test_section('Volumes, variables and domain')
    volumes, volume_login = stack.volume_rules(compose, env)
    cases.verdict(
        volumes,
        'the database and the website are named volumes in '
        '/home/<login>/data',
        'two named volumes, no bind mounts',
        'Volumes',
    )
    cases.verdict(
        stack.env_file(root, compose),
        'the variables live in srcs/.env',
        f'{stack.ENV_FILE} used by the compose file',
        '.env file',
    )
    domain = stack.domain_login(root, compose, env)
    if domain is None:
        login: stack.Verdict = (
            None,
            'no <login>.42.fr in DOMAIN_NAME or the NGINX server_name',
        )
    elif volume_login is None:
        login = (
            None,
            f'{domain}.42.fr found, but no volume under /home/<login>/data',
        )
    else:
        login = (
            domain == volume_login,
            f'{domain}.42.fr and /home/{volume_login}/data',
        )
    cases.verdict(
        login,
        'the domain and the volumes use the same login',
        '<login>.42.fr and /home/<login>/data with one login',
        'Login',
    )
    return cases


def _requirements(root: Path) -> Cases:
    """Grade the requirements: Dockerfiles, base images and entrypoints."""
    cases = Cases()
    print_command_execution(
        f'reading every Dockerfile, script and configuration under '
        f'{stack.REQUIREMENTS}'
    )
    try:
        compose = stack.load_compose(root)
    except stack.ComposeError:
        compose = {'services': {}}
    env = stack.read_env(root)

    print_test_section('Images')
    cases.verdict(
        images.base_images(root),
        'each image starts from the penultimate stable ' 'Debian or Alpine',
        f'debian:12 (bookworm) or alpine:3.23, checked '
        f'{images.CHECKED.isoformat()}',
        'Base images',
    )
    cases.verdict(
        images.dockerfile_passwords(root),
        'no password in a Dockerfile',
        'credentials from .env or secrets, never written in a Dockerfile',
        'Passwords',
    )
    cases.verdict(
        images.infinite_loops(root),
        'no container is kept alive by a hack',
        'no tail -f, sleep infinity, while true or bare shell',
        'PID 1',
    )

    print_test_section('Services')
    cases.verdict(
        images.single_purpose(root, compose),
        'WordPress runs php-fpm without ' 'nginx; MariaDB runs alone',
        'one service per container',
        'One service',
    )
    cases.verdict(
        images.tls_rules(root, compose),
        'NGINX accepts TLSv1.2 or TLSv1.3 only',
        'ssl_protocols TLSv1.2 and/or TLSv1.3, listen 443 ssl',
        'TLS',
    )
    cases.verdict(
        images.admin_name(env),
        'the WordPress administrator is not called admin',
        'an administrator name without admin/administrator',
        'Administrator',
    )
    return cases


def _project(root: Path) -> Cases:
    """Grade the documentation and the git repository."""
    cases = Cases()
    print_command_execution(
        'reading the documentation and git ls-files (what your '
        'repository tracks)'
    )
    cases.verdict(
        repository.docs_present(root),
        'user and developer documentation at the root',
        'USER_DOC.md and DEV_DOC.md',
        'Documentation',
    )
    cases.verdict(
        repository.credentials_in_git(root),
        'no credential is tracked by git',
        '.env and secrets/ ignored, no literal password in tracked files',
        'Credentials',
    )
    return cases


def run_makefile(path: str) -> bool:
    """Grade the Makefile entry."""
    return report_entry('Makefile', _makefile)


def run_compose(path: str) -> bool:
    """Grade the docker-compose.yml entry."""
    return report_entry('docker-compose.yml', _compose)


def run_requirements(path: str) -> bool:
    """Grade the requirements entry."""
    return report_entry('requirements', _requirements)


def run_project(path: str) -> bool:
    """Grade the documentation and git entry."""
    return report_entry('documentation and git', _project)
