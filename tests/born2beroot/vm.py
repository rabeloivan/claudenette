"""In-VM mode: one block per requirement group, run as root inside the VM."""
import os
import subprocess
from typing import Callable, Optional
from utils.spec import TestMap

from utils.reporting import function_report
from utils.runner import TestUnavailable
from utils.ui import (
    CasePresentation,
    print_command_execution,
    print_test_fail,
    print_test_pass,
)
from utils.result_lines import print_exercise_result

from . import accounts, checks, machine, monitoring, network

BLOCKS = [
    (
        'system',
        checks.check_system,
        'cat /etc/os-release; the installed packages',
    ),
    (
        'security module',
        checks.check_security_module,
        'AppArmor (Debian) or SELinux (Rocky)',
    ),
    ('partitions', checks.check_partitions, 'lsblk'),
    ('ssh', network.check_ssh, 'sshd -T; systemctl; ss -tulnp'),
    (
        'firewall',
        network.check_firewall,
        'ufw status verbose (firewall-cmd on Rocky)',
    ),
    ('user and hostname', checks.check_user, 'hostname; id -nG <login>'),
    (
        'password policy',
        accounts.check_password_policy,
        (
            '/etc/login.defs; /etc/shadow; pwquality settings and'
            ' pam_pwquality arguments'
        ),
    ),
    (
        'sudo',
        accounts.check_sudo,
        'sudo -l -U <login> (the effective Defaults)',
    ),
    (
        'monitoring',
        monitoring.check_monitoring,
        (
            'cron and systemd entries; monitoring.sh run once, wall shown here'
            ' instead'
        ),
    ),
]
BONUS = (
    'bonus',
    checks.check_bonus,
    'lsblk; systemctl; curl http://127.0.0.1/',
)


def in_vm(system: Optional[machine.System] = None) -> bool:
    """Linux, Debian or Rocky, inside a virtual machine."""
    system = system or machine.System()
    if os.uname().sysname != 'Linux' or not machine.distribution(system):
        return False
    try:
        done = subprocess.run(
            ['systemd-detect-virt', '--vm'],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0 and done.stdout.strip() not in ('', 'none')


def run_block(
    name: str,
    check: Callable[[machine.System], list[machine.Case]],
    command: str,
) -> Callable[[str], bool]:
    """Return the runner of one VM block of checks."""
    def run(path: str) -> bool:
        """Run the block's checks as root and print their cases."""
        if os.geteuid() != 0:
            raise TestUnavailable(
                'the VM\'s settings can only be read as root: run '
                'Claudenette with sudo, from your login user'
            )
        with function_report(name) as group:
            print_command_execution(command)
            passed = total = 0
            for description, ok, expected, actual in check(machine.System()):
                total += 1
                view = CasePresentation(description, '', expected=expected,
                                        actual=None if ok else str(actual))
                if ok:
                    passed += 1
                    print_test_pass(total, description, presentation=view)
                else:
                    print_test_fail(
                        total,
                        description,
                        expected=expected,
                        actual=str(actual),
                        presentation=view,
                    )
            print_exercise_result(name, passed, total)
            success: bool = total > 0 and passed == total
            if group is not None:
                group.success = success
            return success
    return run


def mapping() -> TestMap:
    """Return the VM mapping, one entry per block of checks."""
    # Every block grades the machine, not a file: the keys are only distinct
    # names for the current folder (which must exist), so no extra-file check
    # applies.
    entries: TestMap = {}
    for index, (name, check, command) in enumerate(BLOCKS):
        entries['./' * index + '.'] = (
            name,
            run_block(name, check, command),
            [],
            {'skip_precheck': True},
        )
    name, check, command = BONUS
    entries['./' * len(BLOCKS) + '.'] = (
        name,
        run_block(name, check, command),
        [],
        {'skip_precheck': True, 'bonus': True, 'requires_mandatory': True},
    )
    return entries


def advisories() -> list[str]:
    """Return the advisories shown when grading inside the VM."""
    return [
        'Running anything inside the VM changes its disk, so signature.txt no'
        ' longer matches: run Claudenette on a clone or a snapshot of the VM,'
        ' and delete that snapshot afterwards (the subject requires that no'
        ' snapshot exists).'
    ]
