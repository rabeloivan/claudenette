"""In-VM checks of the machine itself: system, security module, partitions,
user and hostname, and the bonus partitions. Each reads the effective setup
through a System (machine.py) and returns cases. Nothing here changes the
machine. SSH and the firewall are in network.py, the account rules in
accounts.py, monitoring.sh in monitoring.py.
"""
import json
import re
from typing import Any

from .machine import (
    Case,
    System,
    case,
    distribution,
    hostname,
    login,
    os_release,
)

# "the latest stable version": the current major releases (update when one
# ships).
LATEST = {'debian': 13, 'rocky': 10}
GRAPHICS = {
    'debian': {
        'xserver-xorg-core',
        'xserver-xorg',
        'xorg',
        'xwayland',
        'xvfb',
        'xnest',
        'xserver-xephyr',
        'tigervnc-standalone-server',
        'weston',
        'sway',
        'mutter',
        'kwin-wayland',
        'kwin-x11',
        'wayfire',
        'labwc',
        'hyprland',
        'cage',
        'gnome-shell',
        'plasma-workspace',
        'xfwm4',
        'openbox',
        'i3-wm',
    },
    'rocky': {
        'xorg-x11-server-Xorg',
        'xorg-x11-server-Xwayland',
        'xorg-x11-server-Xvfb',
        'xorg-x11-server-Xephyr',
        'tigervnc-server',
        'weston',
        'mutter',
        'gnome-shell',
        'kwin',
        'sway',
        'plasma-workspace',
    },
}


# --- context
# -------------------------------------------------------------------------


# --- system
# -------------------------------------------------------------------------

def check_system(system: System) -> list[Case]:
    """Check the operating system: its distribution, version and no
    graphical interface.
    """
    release = os_release(system)
    dist = distribution(system)
    cases = []
    name = release.get('PRETTY_NAME', 'unknown')
    version = release.get('VERSION_ID', '')
    debian_version = (system.read('/etc/debian_version') or '').strip()
    unstable = dist == 'debian' and (not version or '/sid' in debian_version
                                     or debian_version in ('sid', 'testing'))
    cases.append(
        case(
            'Debian or Rocky, a stable release',
            dist and not unstable,
            'Debian or Rocky, not testing/unstable',
            name,
        )
    )
    major = (
        int(version.split('.')[0]) if version.split('.')[0].isdigit() else 0
    )
    latest = LATEST.get(dist)
    cases.append(
        case(
            f'The latest stable release ({dist.title()} {latest})',
            latest and major == latest,
            f'{dist.title()} {latest}',
            name,
        )
    )
    installed = installed_packages(system, dist)
    found = sorted(installed & GRAPHICS.get(dist, set()))
    cases.append(
        case(
            'No graphical server installed (X.org, Wayland or equivalent)',
            installed and not found,
            'none',
            (
                ', '.join(found)
                if found
                else 'the package list could not be read'
            ),
        )
    )
    return cases


def installed_packages(system: System, dist: str) -> Any:
    """Return the names of the installed packages."""
    if dist == 'rocky':
        code, out, _ = system.run('rpm', '-qa', '--qf', '%{NAME}\n')
        return set(out.split()) if code == 0 else set()
    code, out, _ = system.run(
        'dpkg-query', '-W', '-f', '${Package} ${db:Status-Abbrev}\n'
    )
    if code != 0:
        return set()
    return {line.split()[0].split(':')[0] for line in out.splitlines()
            if len(line.split()) > 1 and line.split()[1].startswith('ii')}


# --- security module
# -------------------------------------------------------------------

def check_security_module(system: System) -> list[Case]:
    """Check that AppArmor (Debian) or SELinux (Rocky) is running."""
    dist = distribution(system)
    if dist == 'rocky':
        code, out, _ = system.run('getenforce')
        config = system.read('/etc/selinux/config') or ''
        mode = re.search(r'^\s*SELINUX\s*=\s*(\w+)', config, re.M)
        return [
            case(
                'SELinux is enforcing now',
                out.strip() == 'Enforcing',
                'Enforcing',
                out.strip() or 'getenforce failed',
            ),
            case(
                'SELinux is enforcing at startup',
                mode and mode.group(1) == 'enforcing',
                'SELINUX=enforcing in /etc/selinux/config',
                f'SELINUX={mode.group(1)}' if mode else 'not set',
            ),
        ]
    enabled = (
        system.read('/sys/module/apparmor/parameters/enabled') or ''
    ).strip()
    code, out, _ = system.run('systemctl', 'is-enabled', 'apparmor')
    cmdline = system.read('/proc/cmdline') or ''
    off = re.search(r'\bapparmor=0\b|\bsecurity=(?!apparmor)\w+', cmdline)
    return [
        case(
            'AppArmor is running',
            enabled == 'Y',
            'enabled (Y)',
            enabled or 'not loaded',
        ),
        case(
            'AppArmor starts at boot',
            out.strip() == 'enabled' and not off,
            'apparmor.service enabled, not disabled on the kernel command'
            ' line',
            off.group(0) if off else out.strip() or 'unknown',
        ),
    ]


# --- partitions
# ----------------------------------------------------------------------

def block_devices(system: System) -> Any:
    """Return the block devices lsblk lists."""
    code, out, _ = system.run(
        'lsblk', '-J', '-o', 'NAME,TYPE,FSTYPE,MOUNTPOINT'
    )
    try:
        return json.loads(out).get('blockdevices', []) if code == 0 else []
    except ValueError:
        return []


def encrypted_volumes(devices: Any, inside: Any = False) -> Any:
    """[(name, mountpoint, fstype)] of LVM volumes held by an encrypted
    device."""
    found = []
    for device in devices:
        crypt = inside or device.get('type') == 'crypt'
        if crypt and device.get('type') == 'lvm':
            found.append(
                (
                    device.get('name'),
                    device.get('mountpoint'),
                    device.get('fstype'),
                )
            )
        found += encrypted_volumes(device.get('children', []), crypt)
    return found


def check_partitions(system: System) -> list[Case]:
    """Check the encrypted LVM partitions the subject asks for."""
    volumes = encrypted_volumes(block_devices(system))
    listing = ', '.join(
        f'{name} ({mount or fs or "-"})' for name, mount, fs in volumes
    )
    return [
        case(
            'At least 2 encrypted partitions using LVM',
            len(volumes) >= 2,
            'two or more LVM volumes on an encrypted device',
            listing or 'none',
        )
    ]


# --- ssh
# -------------------------------------------------------------------------------


# --- firewall
# -------------------------------------------------------------------------


# --- user and hostname
# -------------------------------------------------------------------

def check_user(system: System) -> list[Case]:
    """Check the user, its groups and the hostname."""
    user, source = login(system)
    name = hostname(system)
    if not user:
        return [
            case(
                'The login is known',
                False,
                'run with sudo from your login user',
                f'SUDO_USER is not set and the hostname {name!r} does not end'
                ' with 42',
            )
        ]
    code, group_text, _ = system.run('id', '-nG', user)
    groups = group_text.split() if code == 0 else []
    # Ruling R5: Rocky's administrators group is wheel.
    admin = (
        'wheel'
        if distribution(system) == 'rocky' and 'wheel' in groups
        else 'sudo'
    )
    return [
        case(
            'The hostname is your login followed by 42',
            name == user + '42',
            user + '42',
            name,
        ),
        case(f'A user named {user} exists', code == 0, user, 'no such user'),
        case(
            f'{user} belongs to user42 and {admin}',
            {'user42', admin} <= set(groups),
            f'user42, {admin}',
            ' '.join(groups) or 'no groups',
        ),
    ]


# --- password policy
# -------------------------------------------------------------------


# --- sudo
# ------------------------------------------------------------------------------


# --- monitoring
# -----------------------------------------------------------------------


# --- bonus
# ---------------------------------------------------------------------------

BONUS_MOUNTS = ('/', '/home', '/var', '/srv', '/tmp', '/var/log')


def check_bonus(system: System) -> list[Case]:
    """Check the bonus partitions and services."""
    volumes = encrypted_volumes(block_devices(system))
    mounts = {mount for _, mount, _ in volumes if mount}
    swap = any(fs == 'swap' or mount == '[SWAP]' for _, mount, fs in volumes)
    missing = [m for m in BONUS_MOUNTS if m not in mounts] + (
        [] if swap else ['swap']
    )
    cases = [case('Partitions like the bonus example', not missing,
                  ', '.join(BONUS_MOUNTS) + ', swap on encrypted LVM',
                  'missing ' + ', '.join(missing))]
    states = {}
    for unit in ('lighttpd', 'mariadb', 'nginx', 'apache2', 'httpd'):
        _, out, _ = system.run('systemctl', 'is-active', unit)
        states[unit] = out.strip()
    code, php, _ = system.run('php', '-v')
    cases.append(
        case(
            'lighttpd, MariaDB and PHP run',
            states['lighttpd'] == 'active'
            and states['mariadb'] == 'active'
            and code == 0,
            'lighttpd and mariadb active, php installed',
            f'lighttpd {states["lighttpd"]}, mariadb {states["mariadb"]}, php '
            f'{"ok" if code == 0 else "missing"}',
        )
    )
    page = system.fetch('http://127.0.0.1/')
    cases.append(
        case(
            'WordPress answers on the web server',
            'wp-' in page or 'WordPress' in page,
            'a WordPress page at http://127.0.0.1/',
            page.strip()[:80] or 'no answer',
        )
    )
    banned = [
        u for u in ('nginx', 'apache2', 'httpd') if states[u] == 'active'
    ]
    cases.append(
        case(
            'No NGINX or Apache', not banned, 'neither runs', ', '.join(banned)
        )
    )
    return cases
