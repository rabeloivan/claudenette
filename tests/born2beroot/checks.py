"""In-VM checks: each reads the effective setup through a System and returns cases.

A case is (description, passed, expected, actual). Nothing here changes the machine;
the only student code run is monitoring.sh (with a stub wall). Commands run with
LC_ALL=C.
"""
import datetime
import json
import os
import re
import shlex
import subprocess
import tempfile
import urllib.request

# "the latest stable version": the current major releases (update when one ships).
LATEST = {'debian': 13, 'rocky': 10}
GRAPHICS = {
    'debian': {'xserver-xorg-core', 'xserver-xorg', 'xorg', 'xwayland', 'xvfb', 'xnest',
               'xserver-xephyr', 'tigervnc-standalone-server', 'weston', 'sway', 'mutter',
               'kwin-wayland', 'kwin-x11', 'wayfire', 'labwc', 'hyprland', 'cage',
               'gnome-shell', 'plasma-workspace', 'xfwm4', 'openbox', 'i3-wm'},
    'rocky': {'xorg-x11-server-Xorg', 'xorg-x11-server-Xwayland', 'xorg-x11-server-Xvfb',
              'xorg-x11-server-Xephyr', 'tigervnc-server', 'weston', 'mutter', 'gnome-shell',
              'kwin', 'sway', 'plasma-workspace'},
}
SYSTEM_PATH = {'/usr/local/sbin', '/usr/local/bin', '/usr/sbin', '/usr/bin', '/sbin', '/bin',
               '/snap/bin'}
PWQUALITY_DEFAULTS = {'minlen': 8, 'dcredit': 0, 'ucredit': 0, 'lcredit': 0, 'ocredit': 0,
                      'minclass': 0, 'maxrepeat': 0, 'maxclassrepeat': 0, 'usercheck': 1,
                      'difok': 1, 'enforce_for_root': False}
SUDO_LOG_DIR = '/var/log/sudo'


class System:
    """The machine, read-only: commands (LC_ALL=C) and files."""

    def run(self, *args, timeout=30, env=None):
        try:
            done = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                                  errors='replace',
                                  env={**os.environ, 'LC_ALL': 'C', **(env or {})})
        except FileNotFoundError:
            return 127, '', f'{args[0]}: not found'
        except subprocess.TimeoutExpired:
            return None, '', f'{args[0]}: still running after {timeout} s'
        return done.returncode, done.stdout, done.stderr

    def read(self, path):
        try:
            with open(path, errors='replace') as handle:
                return handle.read()
        except OSError:
            return None

    def listdir(self, path):
        try:
            return sorted(os.listdir(path))
        except OSError:
            return []

    def environ(self, name):
        return os.environ.get(name, '')

    def fetch(self, url):
        """The page's text after redirects, or ''."""
        try:
            with urllib.request.urlopen(url, timeout=10) as response:
                return response.read(200000).decode('utf-8', 'replace')
        except (OSError, ValueError):
            return ''

    def run_script(self, script, invoke):
        """Run monitoring.sh with a stub wall first in PATH: (code, stdout, stderr)."""
        with tempfile.TemporaryDirectory() as stub:
            wall = os.path.join(stub, 'wall')
            with open(wall, 'w') as handle:
                handle.write(WALL_STUB)
            os.chmod(wall, 0o755)
            path = stub + ':/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
            return self.run(*invoke, script, timeout=90, env={'PATH': path, 'LC_ALL': ''})


# wall [-n] [-t timeout] [-g group] [message | file]: print instead of broadcasting.
WALL_STUB = r'''#!/bin/sh
while [ $# -gt 0 ]; do
  case "$1" in
    -t|-g|--timeout|--group) shift 2 ;;
    -*) shift ;;
    *) break ;;
  esac
done
if [ $# -eq 0 ]; then cat; elif [ $# -eq 1 ] && [ -f "$1" ]; then cat "$1"; else echo "$*"; fi
'''


def case(description, passed, expected, actual=''):
    return (description, bool(passed), expected, actual)


# --- context -------------------------------------------------------------------------

def os_release(system):
    values = {}
    for line in (system.read('/etc/os-release') or '').splitlines():
        if '=' in line:
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip().strip('"')
    return values


def distribution(system):
    release = os_release(system)
    ids = [release.get('ID', '')] + release.get('ID_LIKE', '').split()
    return 'rocky' if 'rocky' in ids[:1] else ('debian' if 'debian' in ids[:1] else '')


def hostname(system):
    code, out, _ = system.run('hostname')
    return out.strip() if code == 0 else (system.read('/etc/hostname') or '').strip()


def login(system):
    """The student's login: whoever ran sudo, else the hostname without 42."""
    user = system.environ('SUDO_USER')
    if user and user != 'root':
        return user, 'sudo'
    name = hostname(system)
    return (name[:-2], 'hostname') if name.endswith('42') else ('', '')


# --- system -------------------------------------------------------------------------

def check_system(system):
    release = os_release(system)
    dist = distribution(system)
    cases = []
    name = release.get('PRETTY_NAME', 'unknown')
    version = release.get('VERSION_ID', '')
    debian_version = (system.read('/etc/debian_version') or '').strip()
    unstable = dist == 'debian' and (not version or '/sid' in debian_version
                                     or debian_version in ('sid', 'testing'))
    cases.append(case('Debian or Rocky, a stable release', dist and not unstable,
                      'Debian or Rocky, not testing/unstable', name))
    major = int(version.split('.')[0]) if version.split('.')[0].isdigit() else 0
    latest = LATEST.get(dist)
    cases.append(case(f'The latest stable release ({dist.title()} {latest})',
                      latest and major == latest, f'{dist.title()} {latest}', name))
    installed = installed_packages(system, dist)
    found = sorted(installed & GRAPHICS.get(dist, set()))
    cases.append(case('No graphical server installed (X.org, Wayland or equivalent)',
                      installed and not found, 'none',
                      ', '.join(found) if found else 'the package list could not be read'))
    return cases


def installed_packages(system, dist):
    if dist == 'rocky':
        code, out, _ = system.run('rpm', '-qa', '--qf', '%{NAME}\n')
        return set(out.split()) if code == 0 else set()
    code, out, _ = system.run('dpkg-query', '-W', '-f', '${Package} ${db:Status-Abbrev}\n')
    if code != 0:
        return set()
    return {line.split()[0].split(':')[0] for line in out.splitlines()
            if len(line.split()) > 1 and line.split()[1].startswith('ii')}


# --- security module -------------------------------------------------------------------

def check_security_module(system):
    dist = distribution(system)
    if dist == 'rocky':
        code, out, _ = system.run('getenforce')
        config = system.read('/etc/selinux/config') or ''
        mode = re.search(r'^\s*SELINUX\s*=\s*(\w+)', config, re.M)
        return [case('SELinux is enforcing now', out.strip() == 'Enforcing', 'Enforcing',
                     out.strip() or 'getenforce failed'),
                case('SELinux is enforcing at startup', mode and mode.group(1) == 'enforcing',
                     'SELINUX=enforcing in /etc/selinux/config',
                     f'SELINUX={mode.group(1)}' if mode else 'not set')]
    enabled = (system.read('/sys/module/apparmor/parameters/enabled') or '').strip()
    code, out, _ = system.run('systemctl', 'is-enabled', 'apparmor')
    cmdline = system.read('/proc/cmdline') or ''
    off = re.search(r'\bapparmor=0\b|\bsecurity=(?!apparmor)\w+', cmdline)
    return [case('AppArmor is running', enabled == 'Y', 'enabled (Y)', enabled or 'not loaded'),
            case('AppArmor starts at boot', out.strip() == 'enabled' and not off,
                 'apparmor.service enabled, not disabled on the kernel command line',
                 off.group(0) if off else out.strip() or 'unknown')]


# --- partitions ----------------------------------------------------------------------

def block_devices(system):
    code, out, _ = system.run('lsblk', '-J', '-o', 'NAME,TYPE,FSTYPE,MOUNTPOINT')
    try:
        return json.loads(out).get('blockdevices', []) if code == 0 else []
    except ValueError:
        return []


def encrypted_volumes(devices, inside=False):
    """[(name, mountpoint, fstype)] of LVM volumes held by an encrypted device."""
    found = []
    for device in devices:
        crypt = inside or device.get('type') == 'crypt'
        if crypt and device.get('type') == 'lvm':
            found.append((device.get('name'), device.get('mountpoint'), device.get('fstype')))
        found += encrypted_volumes(device.get('children', []), crypt)
    return found


def check_partitions(system):
    volumes = encrypted_volumes(block_devices(system))
    listing = ', '.join(f'{name} ({mount or fs or "-"})' for name, mount, fs in volumes)
    return [case('At least 2 encrypted partitions using LVM', len(volumes) >= 2,
                 'two or more LVM volumes on an encrypted device', listing or 'none')]


# --- ssh -------------------------------------------------------------------------------

def listeners(system):
    """[(protocol, port, process names)] from ss."""
    code, out, _ = system.run('ss', '-tulnpH')
    found = []
    for line in out.splitlines() if code == 0 else []:
        fields = line.split()
        if len(fields) < 5:
            continue
        port = fields[4].rsplit(':', 1)[-1]
        names = re.findall(r'\("([^"]+)"', line)
        if port.isdigit():
            found.append((fields[0], int(port), names))
    return found


def check_ssh(system):
    dist = distribution(system)
    unit = 'sshd' if dist == 'rocky' else 'ssh'
    code, out, err = system.run('sshd', '-T')
    if code == 127:
        code, out, err = system.run('/usr/sbin/sshd', '-T')
    settings = {}
    for line in out.splitlines():
        key, _, value = line.partition(' ')
        settings.setdefault(key.lower(), []).append(value.strip())
    ports = settings.get('port', [])
    root_login = (settings.get('permitrootlogin') or ['unknown'])[0]
    _, active, _ = system.run('systemctl', 'is-active', unit)
    _, enabled, _ = system.run('systemctl', 'is-enabled', unit)
    _, socket, _ = system.run('systemctl', 'is-enabled', unit + '.socket')
    ssh_ports = sorted({port for _, port, names in listeners(system) if 'sshd' in names})
    return [
        case('The SSH service runs and starts at boot',
             active.strip() == 'active' and 'enabled' in (enabled.strip(), socket.strip()),
             'active and enabled', f'{active.strip()}, {enabled.strip()}'),
        case('SSH uses port 4242 only', ports == ['4242'], 'Port 4242',
             ', '.join(ports) or (err.strip()[:120] or 'sshd -T failed')),
        case('sshd listens on 4242 and nowhere else', ssh_ports == [4242], '4242',
             ', '.join(map(str, ssh_ports)) or 'not listening'),
        case('No SSH login as root', root_login == 'no', 'PermitRootLogin no', root_login),
    ]


# --- firewall -------------------------------------------------------------------------

def _port_numbers(spec):
    """{port} of a ufw/firewalld port spec such as 4242, 4242/tcp, 6000:6007/tcp."""
    spec = spec.split('/')[0]
    if re.fullmatch(r'\d+', spec):
        return {int(spec)}
    match = re.fullmatch(r'(\d+)[:-](\d+)', spec)
    return set(range(int(match.group(1)), int(match.group(2)) + 1)) if match else set()


def ufw_open_ports(system, status):
    """({port}, [unparsed rules]) allowed by an active ufw."""
    ports, unknown, rules = set(), [], False
    for line in status.splitlines():
        if line.startswith('--'):
            rules = True
            continue
        if not rules or not line.strip():
            continue
        match = re.match(r'(.+?)\s{2,}(ALLOW|LIMIT|DENY|REJECT)', line)
        if not match or match.group(2) in ('DENY', 'REJECT'):
            continue
        target = match.group(1).replace('(v6)', '').strip()
        target = re.sub(r'\s+on\s+\S+$', '', target)
        numbers = set()
        for spec in re.split(r',', target.split()[0] if target.split() else ''):
            numbers |= _port_numbers(spec)
        if not numbers:
            code, info, _ = system.run('ufw', 'app', 'info', target)
            listed = re.search(r'Ports?:\s*\n\s*(.+)', info) if code == 0 else None
            for spec in (listed.group(1).split(',') if listed else []):
                numbers |= _port_numbers(spec.strip())
        if numbers:
            ports |= numbers
        else:
            unknown.append(target)
    return ports, unknown


def firewalld_open_ports(system):
    ports, unknown = set(), []
    _, out, _ = system.run('firewall-cmd', '--list-ports')
    for spec in out.split():
        ports |= _port_numbers(spec)
    _, out, _ = system.run('firewall-cmd', '--list-services')
    for service in out.split():
        _, info, _ = system.run('firewall-cmd', f'--info-service={service}')
        match = re.search(r'^\s*ports:\s*(.*)$', info, re.M)
        numbers = set()
        for spec in (match.group(1).split() if match else []):
            numbers |= _port_numbers(spec)
        if numbers:
            ports |= numbers
        else:
            unknown.append(service)
    return ports, unknown


def check_firewall(system):
    listening = {port for _, port, _ in listeners(system)}
    if distribution(system) == 'rocky':
        _, state, _ = system.run('firewall-cmd', '--state')
        _, enabled, _ = system.run('systemctl', 'is-enabled', 'firewalld')
        active = state.strip() == 'running'
        boot = enabled.strip() == 'enabled'
        ports, unknown = firewalld_open_ports(system) if active else (set(), [])
        name = 'firewalld'
        default_deny = True
    else:
        _, status, _ = system.run('ufw', 'status', 'verbose')
        _, enabled, _ = system.run('systemctl', 'is-enabled', 'ufw')
        conf = system.read('/etc/ufw/ufw.conf') or ''
        active = 'Status: active' in status
        boot = enabled.strip() == 'enabled' and bool(re.search(r'^ENABLED=yes', conf, re.M))
        ports, unknown = ufw_open_ports(system, status) if active else (set(), [])
        name = 'UFW'
        default = re.search(r'Default:\s*(\w+)\s*\(incoming\)', status)
        default_deny = bool(default) and default.group(1) in ('deny', 'reject')
    # Ruling R4: a port beyond 4242 is accepted only for a service listening on it (bonus).
    extra = sorted(p for p in ports - {4242} if p not in listening or p == 22)
    return [
        case(f'{name} is active and starts at boot', active and boot, 'active, enabled',
             f'{"active" if active else "inactive"}, {"enabled" if boot else "not enabled"}'),
        case('Incoming connections are denied by default', active and default_deny,
             'default deny (incoming)', 'allow' if active else 'firewall inactive'),
        case('Port 4242 is open', 4242 in ports, '4242 allowed',
             ', '.join(map(str, sorted(ports))) or 'nothing allowed'),
        case('No other port open (except for a service listening on it)',
             active and not extra and not unknown, 'only 4242',
             ', '.join([str(p) for p in extra] + unknown)),
    ]


# --- user and hostname -------------------------------------------------------------------

def check_user(system):
    user, source = login(system)
    name = hostname(system)
    if not user:
        return [case('The login is known', False, 'run with sudo from your login user',
                     f'SUDO_USER is not set and the hostname {name!r} does not end with 42')]
    code, groups, _ = system.run('id', '-nG', user)
    groups = groups.split() if code == 0 else []
    # Ruling R5: Rocky's administrators group is wheel.
    admin = 'wheel' if distribution(system) == 'rocky' and 'wheel' in groups else 'sudo'
    return [
        case('The hostname is your login followed by 42', name == user + '42', user + '42',
             name),
        case(f'A user named {user} exists', code == 0, user, 'no such user'),
        case(f'{user} belongs to user42 and {admin}', {'user42', admin} <= set(groups),
             f'user42, {admin}', ' '.join(groups) or 'no groups'),
    ]


# --- password policy -------------------------------------------------------------------

def login_defs(system):
    values = {}
    for line in (system.read('/etc/login.defs') or '').splitlines():
        fields = line.split()
        if len(fields) >= 2 and not fields[0].startswith('#'):
            values[fields[0]] = fields[1]
    return values


def shadow_ageing(system, user):
    for line in (system.read('/etc/shadow') or '').splitlines():
        fields = line.split(':')
        if fields[0] == user and len(fields) > 5:
            return fields[3], fields[4], fields[5]
    return None


def _pwquality_values(text, values):
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        key, sep, value = line.partition('=')
        key = key.strip()
        if key == 'enforce_for_root':
            values[key] = True
        elif sep and key in PWQUALITY_DEFAULTS:
            try:
                values[key] = int(value.strip())
            except ValueError:
                pass


def pam_pwquality_args(system, dist):
    """The pam_pwquality arguments of the password stack, or None if it is not used."""
    files = ['/etc/pam.d/system-auth', '/etc/pam.d/password-auth'] if dist == 'rocky' \
        else ['/etc/pam.d/common-password']
    for path in files:
        for line in (system.read(path) or '').splitlines():
            line = line.split('#', 1)[0]
            fields = line.split()
            if len(fields) >= 3 and fields[0] == 'password' and fields[2].endswith(
                    'pam_pwquality.so'):
                return fields[3:]
    return None


def pwquality(system, dist):
    """(effective settings, pam arguments or None)."""
    values = dict(PWQUALITY_DEFAULTS)
    _pwquality_values(system.read('/etc/security/pwquality.conf') or '', values)
    for name in system.listdir('/etc/security/pwquality.conf.d'):
        if name.endswith('.conf'):
            _pwquality_values(system.read(f'/etc/security/pwquality.conf.d/{name}') or '',
                              values)
    args = pam_pwquality_args(system, dist)
    _pwquality_values('\n'.join(args or []), values)
    return values, args


def check_password_policy(system):
    dist = distribution(system)
    defs = login_defs(system)
    want = {'PASS_MAX_DAYS': '30', 'PASS_MIN_DAYS': '2', 'PASS_WARN_AGE': '7'}
    got = {k: defs.get(k, 'unset') for k in want}
    cases = [case('New accounts: expire after 30 days, 2 days between changes, warn 7 days '
                  'before', got == want, 'PASS_MAX_DAYS 30, PASS_MIN_DAYS 2, PASS_WARN_AGE 7',
                  ', '.join(f'{k} {v}' for k, v in got.items()))]
    user, _ = login(system)
    for account in ['root'] + ([user] if user else []):
        ageing = shadow_ageing(system, account)
        cases.append(case(f'{account}: expires after 30 days, 2 days between changes, warns '
                          '7 days before', ageing == ('2', '30', '7'), 'min 2, max 30, warn 7',
                          'no such account' if ageing is None else
                          f'min {ageing[0] or "-"}, max {ageing[1] or "-"}, '
                          f'warn {ageing[2] or "-"}'))
    values, args = pwquality(system, dist)
    cases.append(case('pam_pwquality checks every password change', args is not None,
                      'pam_pwquality.so in the password stack', 'not used'))
    rules = [
        ('At least 10 characters', values['minlen'] >= 10, 'minlen=10',
         f'minlen={values["minlen"]}'),
        ('An uppercase letter, a lowercase letter and a digit',
         max(values['ucredit'], values['lcredit'], values['dcredit']) <= -1,
         'ucredit=-1 lcredit=-1 dcredit=-1',
         f'ucredit={values["ucredit"]} lcredit={values["lcredit"]} dcredit={values["dcredit"]}'),
        ('No more than 3 identical characters in a row', 1 <= values['maxrepeat'] <= 3,
         'maxrepeat=3', f'maxrepeat={values["maxrepeat"]}'),
        ('The password must not contain the user name', values['usercheck'] != 0,
         'usercheck on', f'usercheck={values["usercheck"]}'),
        ('7 characters not in the previous password', values['difok'] >= 7, 'difok=7',
         f'difok={values["difok"]}'),
        ('The root password follows the policy', values['enforce_for_root'],
         'enforce_for_root', 'not set'),
    ]
    cases += [case(f'Password: {d}', ok and args is not None, e, a) for d, ok, e, a in rules]
    return cases


# --- sudo ------------------------------------------------------------------------------

def _split_defaults(text):
    items, current, quoted, escaped = [], '', False, False
    for char in text:
        if escaped:
            current += char
            escaped = False
        elif char == '\\':
            current += char
            escaped = True
        elif char == '"':
            quoted = not quoted
            current += char
        elif char == ',' and not quoted:
            items.append(current.strip())
            current = ''
        else:
            current += char
    if current.strip():
        items.append(current.strip())
    return items


def sudo_defaults(text):
    """{option: value or True/False} from `sudo -l -U <user>` Matching Defaults."""
    match = re.search(r'Matching Defaults entries for .*?:\n((?:[ \t]+.*\n?)+)', text)
    values = {}
    if not match:
        return values
    for item in _split_defaults(' '.join(match.group(1).split('\n'))):
        key, sep, value = item.partition('=')
        key = key.strip()
        if sep:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] == '"':
                value = value[1:-1]
            values[key.rstrip('+-')] = value.replace('\\:', ':').replace('\\"', '"')
        elif key.startswith('!'):
            values[key[1:]] = False
        else:
            values[key] = True
    return values


def _under(path, folder):
    path = os.path.normpath(str(path))
    return path == folder or path.startswith(folder + '/')


def check_sudo(system):
    user, _ = login(system)
    code, out, err = system.run('sudo', '-l', '-U', user or 'root')
    if code == 127:
        return [case('sudo is installed', False, 'sudo', 'not found')]
    values = sudo_defaults(out)
    tries = values.get('passwd_tries', '3')
    message = values.get('badpass_message')
    secure = [p for p in str(values.get('secure_path', '')).split(':') if p]
    outside = [p for p in secure if os.path.normpath(p) not in SYSTEM_PATH]
    logfile = values.get('logfile')
    iolog = values.get('iolog_dir', '/var/log/sudo-io')
    return [
        case('3 attempts at most', str(tries) == '3', 'passwd_tries=3', f'passwd_tries={tries}'),
        case('A custom message on a wrong password',
             isinstance(message, str) and message and message != 'Sorry, try again.',
             'badpass_message="<your message>"', 'the default message'),
        case('Commands are logged in /var/log/sudo/',
             isinstance(logfile, str) and _under(logfile, SUDO_LOG_DIR),
             f'logfile={SUDO_LOG_DIR}/<file>', f'logfile={logfile}' if logfile else 'no logfile'),
        case('Inputs and outputs are logged', values.get('log_input') is True
             and values.get('log_output') is True, 'log_input, log_output',
             ', '.join(k for k in ('log_input', 'log_output') if values.get(k) is not True)
             + ' not set'),
        case('Input/output logs are saved in /var/log/sudo/', _under(iolog, SUDO_LOG_DIR),
             f'iolog_dir={SUDO_LOG_DIR}', f'iolog_dir={iolog}'),
        case('TTY mode is required', values.get('requiretty') is True, 'requiretty',
             'not set'),
        case('Paths usable by sudo are restricted', secure and not outside,
             'secure_path with system directories only',
             'no secure_path' if not secure else ':'.join(outside)),
    ]


# --- monitoring -----------------------------------------------------------------------

def _cron_lines(system):
    """[(source, line)] of cron entries: root's crontab, /etc/crontab, /etc/cron.d."""
    lines = []
    code, out, _ = system.run('crontab', '-l', '-u', 'root')
    for line in out.splitlines() if code == 0 else []:
        lines.append(('root crontab', line, False))
    for path in ['/etc/crontab'] + [f'/etc/cron.d/{n}' for n in system.listdir('/etc/cron.d')]:
        for line in (system.read(path) or '').splitlines():
            lines.append((path, line, True))
    return [(source, line.strip(), has_user) for source, line, has_user in lines
            if line.strip() and not line.strip().startswith('#')]


def every_ten_minutes(fields):
    minute, rest = fields[0], fields[1:5]
    if rest != ['*', '*', '*', '*']:
        return False
    if minute in ('*/10', '0-59/10', '00-59/10'):
        return True
    values = minute.split(',')
    return len(values) == 6 and all(v.isdigit() for v in values) and \
        sorted(int(v) % 10 for v in values) == [int(values[0]) % 10] * 6 and \
        len({int(v) for v in values}) == 6


def find_monitoring(system):
    """(script path, how it runs (argv prefix), every-10-min source, startup source)."""
    script, invoke, every, startup = None, None, '', ''
    for source, line, has_user in _cron_lines(system):
        if 'monitoring' not in line:
            continue
        fields = line.split()
        reboot = fields[0] == '@reboot'
        schedule = [] if reboot else fields[:5]
        command = fields[(1 if reboot else 5) + (1 if has_user else 0):]
        found = next((t for t in command if t.rstrip(';').endswith('monitoring.sh')), None)
        if found and script is None:
            script = found.rstrip(';')
            invoke = ['bash'] if any(t.endswith('bash') for t in command[:command.index(found)]) \
                else []
        if reboot:
            startup = startup or f'{source}: {line}'
        elif len(schedule) == 5 and every_ten_minutes(schedule):
            every = every or f'{source}: {line}'
    for unit_dir in ('/etc/systemd/system', '/usr/local/lib/systemd/system'):
        for name in system.listdir(unit_dir):
            text = system.read(f'{unit_dir}/{name}') or ''
            if 'monitoring' not in text and 'monitoring' not in name:
                continue
            exec_line = re.search(r'^ExecStart=\s*(.*)$', text, re.M)
            if exec_line and script is None:
                tokens = shlex.split(exec_line.group(1))
                found = next((t for t in tokens if t.endswith('monitoring.sh')), None)
                if found:
                    script = found
                    invoke = ['bash'] if tokens and tokens[0].endswith('bash') else []
            if name.endswith('.service') and re.search(r'WantedBy=\S*(multi-user|default)',
                                                       text):
                startup = startup or f'{unit_dir}/{name}'
            if name.endswith('.timer'):
                if re.search(r'OnBootSec=', text):
                    startup = startup or f'{unit_dir}/{name}'
                if re.search(r'OnCalendar=\s*\*:0?0/10\b|OnCalendar=\s*\*:\*/10|'
                             r'OnUnitActiveSec=\s*10\s*min', text):
                    every = every or f'{unit_dir}/{name}'
    for path in ('/etc/rc.local',):
        if 'monitoring.sh' in (system.read(path) or ''):
            startup = startup or path
    return script, invoke, every, startup


PERCENT = re.compile(r'\d+(?:[.,]\d+)?\s*%')


def _line(lines, *words, exclude=()):
    for line in lines:
        low = line.lower()
        if any(w in low for w in words) and not any(x in low for x in exclude):
            return line
    return None


def facts(system):
    """The values monitoring.sh must agree with."""
    _, kernel, _ = system.run('uname', '-r')
    _, arch, _ = system.run('uname', '-m')
    cpuinfo = system.read('/proc/cpuinfo') or ''
    physical = len(set(re.findall(r'^physical id\s*:\s*(\d+)', cpuinfo, re.M))) or 1
    vcpu = len(re.findall(r'^processor\s*:', cpuinfo, re.M))
    return_boot = boot_times(system)
    _, addresses, _ = system.run('hostname', '-I')
    macs = set()
    for name in system.listdir('/sys/class/net'):
        mac = (system.read(f'/sys/class/net/{name}/address') or '').strip()
        if mac and mac != '00:00:00:00:00:00':
            macs.add(mac.lower())
    return {'kernel': kernel.strip(), 'arch': arch.strip(), 'physical': physical,
            'vcpu': vcpu, 'boot': return_boot,
            'ipv4': [a for a in addresses.split() if '.' in a], 'macs': macs}


MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def boot_times(system):
    """{'YYYY-MM-DD HH:MM'} of the last boot, from uptime -s and who -b, one minute
    either side (the two may round differently)."""
    stamps = set()
    _, since, _ = system.run('uptime', '-s')
    found = re.search(r'(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})', since)
    year = found.group(1) if found else None
    if found:
        stamps.add(tuple(int(v) for v in found.groups()))
    _, who, _ = system.run('who', '-b')
    iso = re.search(r'(\d{4})-(\d{2})-(\d{2})\s+(\d{1,2}):(\d{2})', who)
    if iso:
        stamps.add(tuple(int(v) for v in iso.groups()))
    named = re.search(r'([A-Z][a-z]{2})\s+(\d{1,2})\s+(\d{1,2}):(\d{2})', who)
    if named and year and named.group(1) in MONTHS:
        stamps.add((int(year), MONTHS.index(named.group(1)) + 1, int(named.group(2)),
                    int(named.group(3)), int(named.group(4))))
    result = set()
    for y, mo, d, h, mi in stamps:
        base = datetime.datetime(y, mo, d, h, mi)
        for delta in (-1, 0, 1):
            result.add((base + datetime.timedelta(minutes=delta)).strftime('%Y-%m-%d %H:%M'))
    return result


def _number(line):
    match = re.search(r'(?<![\w.])(\d+)(?![\w.%])', line.split(':', 1)[-1]) if line else None
    return int(match.group(1)) if match else None


def output_cases(text, known):
    lines = [line for line in text.splitlines() if line.strip()]
    arch = next((line for line in lines if known['kernel'] and known['kernel'] in line), None)
    physical = _line(lines, 'physical', 'pcpu')
    vcpu = _line(lines, 'vcpu', 'virtual')
    memory = _line(lines, 'mem', 'ram')
    disk = _line(lines, 'disk', 'storage')
    load = _line(lines, 'cpu load', 'cpu usage', 'load', exclude=('physical', 'vcpu'))
    boot = _line(lines, 'boot', 'reboot')
    lvm = _line(lines, 'lvm')
    tcp = _line(lines, 'tcp', 'connection')
    users = _line(lines, 'user log', 'users', 'user')
    network = _line(lines, 'network', 'ip', 'mac')
    sudo = _line(lines, 'sudo')
    shown = re.search(r'(\d{4}-\d{2}-\d{2})\D+(\d{1,2}):(\d{2})', boot or '')
    boot_ok = bool(shown) and \
        f'{shown.group(1)} {int(shown.group(2)):02d}:{shown.group(3)}' in known['boot']
    return [
        case('Architecture and kernel version', arch and known['arch'] in arch,
             f'the kernel {known["kernel"]} and {known["arch"]}', arch or 'not found'),
        case('Physical processors', _number(physical) == known['physical'],
             str(known['physical']), physical or 'no line about physical CPUs'),
        case('Virtual processors', _number(vcpu) == known['vcpu'], str(known['vcpu']),
             vcpu or 'no line about vCPUs'),
        case('Available RAM and its use in %', memory and PERCENT.search(memory),
             'used/total and a percentage', memory or 'no memory line'),
        case('Available storage and its use in %', disk and PERCENT.search(disk),
             'used/total and a percentage', disk or 'no disk line'),
        case('CPU load in %', load and PERCENT.search(load), 'a percentage',
             load or 'no CPU load line'),
        case('Date and time of the last boot', boot_ok,
             min(known['boot']) if known['boot'] else 'uptime -s',
             boot or 'no boot line'),
        case('LVM is active', lvm and re.search(r'\b(yes|active)\b', lvm, re.I),
             'yes', lvm or 'no LVM line'),
        case('Active connections', _number(tcp) is not None, 'a number',
             tcp or 'no connections line'),
        case('Users using the server', _number(users) is not None, 'a number',
             users or 'no users line'),
        case('IPv4 and MAC address', network and any(ip in network for ip in known['ipv4'])
             and any(mac in network.lower() for mac in known['macs']),
             'the server\'s IPv4 and MAC', network or 'no network line'),
        case('Commands run with sudo', _number(sudo) is not None, 'a number',
             sudo or 'no sudo line'),
    ]


def check_monitoring(system):
    script, invoke, every, startup = find_monitoring(system)
    cases = [
        case('monitoring.sh runs every 10 minutes', every, 'a cron line */10 * * * * (or a '
             'timer)', 'none found in root\'s crontab, /etc/crontab, /etc/cron.d or systemd'),
        case('monitoring.sh runs at server startup', startup, '@reboot (or a systemd unit)',
             'nothing runs it at startup'),
    ]
    text = system.read(script) if script else None
    first = (text or '').splitlines()[:1]
    bash = bool(first and re.match(r'#!\s*(/usr)?/bin/(env\s+)?bash\b', first[0])) or \
        bool(invoke and not (first and first[0].startswith('#!')))
    shown = 'not found' if text is None else (first[0] if first else 'empty')
    cases.append(case('monitoring.sh is a bash script', text is not None and bash,
                      '#!/bin/bash', shown))
    if text is None:
        return cases
    code, out, err = system.run_script(script, invoke or ['bash'])
    cases.append(case('monitoring.sh shows no error', code == 0 and not err.strip(),
                      'exit 0, nothing on stderr',
                      err.strip()[:200] or f'exit {code}'))
    if not out.strip():
        cases.append(case('monitoring.sh output could be read', False,
                          'the 12 lines (wall replaced to read them)',
                          'nothing: does it call wall by its full path?'))
        return cases
    return cases + output_cases(out, facts(system))


# --- bonus ---------------------------------------------------------------------------

BONUS_MOUNTS = ('/', '/home', '/var', '/srv', '/tmp', '/var/log')


def check_bonus(system):
    volumes = encrypted_volumes(block_devices(system))
    mounts = {mount for _, mount, _ in volumes if mount}
    swap = any(fs == 'swap' or mount == '[SWAP]' for _, mount, fs in volumes)
    missing = [m for m in BONUS_MOUNTS if m not in mounts] + ([] if swap else ['swap'])
    cases = [case('Partitions like the bonus example', not missing,
                  ', '.join(BONUS_MOUNTS) + ', swap on encrypted LVM',
                  'missing ' + ', '.join(missing))]
    states = {}
    for unit in ('lighttpd', 'mariadb', 'nginx', 'apache2', 'httpd'):
        _, out, _ = system.run('systemctl', 'is-active', unit)
        states[unit] = out.strip()
    code, php, _ = system.run('php', '-v')
    cases.append(case('lighttpd, MariaDB and PHP run',
                      states['lighttpd'] == 'active' and states['mariadb'] == 'active'
                      and code == 0, 'lighttpd and mariadb active, php installed',
                      f'lighttpd {states["lighttpd"]}, mariadb {states["mariadb"]}, php '
                      f'{"ok" if code == 0 else "missing"}'))
    page = system.fetch('http://127.0.0.1/')
    cases.append(case('WordPress answers on the web server', 'wp-' in page or 'WordPress'
                      in page, 'a WordPress page at http://127.0.0.1/',
                      page.strip()[:80] or 'no answer'))
    banned = [u for u in ('nginx', 'apache2', 'httpd') if states[u] == 'active']
    cases.append(case('No NGINX or Apache', not banned, 'neither runs', ', '.join(banned)))
    return cases
