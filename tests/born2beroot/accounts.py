"""The accounts' rules: the password policy (login.defs, shadow ageing,
pwquality and its PAM arguments) and the sudo configuration."""
import os
import re
from typing import Any, Union

from .machine import Case, System, case, distribution, login


SYSTEM_PATH = {
    '/usr/local/sbin',
    '/usr/local/bin',
    '/usr/sbin',
    '/usr/bin',
    '/sbin',
    '/bin',
    '/snap/bin',
}


PWQUALITY_DEFAULTS = {
    'minlen': 8,
    'dcredit': 0,
    'ucredit': 0,
    'lcredit': 0,
    'ocredit': 0,
    'minclass': 0,
    'maxrepeat': 0,
    'maxclassrepeat': 0,
    'usercheck': 1,
    'difok': 1,
    'enforce_for_root': False,
}


SUDO_LOG_DIR = '/var/log/sudo'


def login_defs(system: System) -> Any:
    """Return the settings of /etc/login.defs."""
    values = {}
    for line in (system.read('/etc/login.defs') or '').splitlines():
        fields = line.split()
        if len(fields) >= 2 and not fields[0].startswith('#'):
            values[fields[0]] = fields[1]
    return values


def shadow_ageing(system: System, user: str) -> Any:
    """Return the password ageing fields of a user in /etc/shadow."""
    for line in (system.read('/etc/shadow') or '').splitlines():
        fields = line.split(':')
        if fields[0] == user and len(fields) > 5:
            return fields[3], fields[4], fields[5]
    return None


def _pwquality_values(text: str, values: Any) -> None:
    """Read pwquality settings from text into values."""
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


def pam_pwquality_args(system: System, dist: str) -> Any:
    """The pam_pwquality arguments of the password stack, or None if it is not
    used."""
    files = (
        ['/etc/pam.d/system-auth', '/etc/pam.d/password-auth']
        if dist == 'rocky'
        else ['/etc/pam.d/common-password']
    )
    for path in files:
        for line in (system.read(path) or '').splitlines():
            line = line.split('#', 1)[0]
            fields = line.split()
            if (
                len(fields) >= 3
                and fields[0] == 'password'
                and fields[2].endswith('pam_pwquality.so')
            ):
                return fields[3:]
    return None


def pwquality(system: System, dist: str) -> Any:
    """(effective settings, pam arguments or None)."""
    values = dict(PWQUALITY_DEFAULTS)
    _pwquality_values(
        system.read('/etc/security/pwquality.conf') or '', values
    )
    for name in system.listdir('/etc/security/pwquality.conf.d'):
        if name.endswith('.conf'):
            _pwquality_values(
                system.read(f'/etc/security/pwquality.conf.d/{name}') or '',
                values,
            )
    args = pam_pwquality_args(system, dist)
    _pwquality_values('\n'.join(args or []), values)
    return values, args


def check_password_policy(system: System) -> list[Case]:
    """Check the password expiry and strength policy the subject sets."""
    dist = distribution(system)
    defs = login_defs(system)
    want = {'PASS_MAX_DAYS': '30', 'PASS_MIN_DAYS': '2', 'PASS_WARN_AGE': '7'}
    got = {k: defs.get(k, 'unset') for k in want}
    cases = [
        case(
            'New accounts: expire after 30 days, 2 days between changes, warn'
            ' 7 days before',
            got == want,
            'PASS_MAX_DAYS 30, PASS_MIN_DAYS 2, PASS_WARN_AGE 7',
            ', '.join(f'{k} {v}' for k, v in got.items()),
        )
    ]
    user, _ = login(system)
    for account in ['root'] + ([user] if user else []):
        ageing = shadow_ageing(system, account)
        cases.append(
            case(
                f'{account}: expires after 30 days, 2 days between changes,'
                ' warns 7 days before',
                ageing == ('2', '30', '7'),
                'min 2, max 30, warn 7',
                (
                    'no such account'
                    if ageing is None
                    else (
                        f'min {ageing[0] or "-"}, max {ageing[1] or "-"}, '
                        f'warn {ageing[2] or "-"}'
                    )
                ),
            )
        )
    values, args = pwquality(system, dist)
    cases.append(
        case(
            'pam_pwquality checks every password change',
            args is not None,
            'pam_pwquality.so in the password stack',
            'not used',
        )
    )
    rules = [
        (
            'At least 10 characters',
            values['minlen'] >= 10,
            'minlen=10',
            f'minlen={values["minlen"]}',
        ),
        (
            'An uppercase letter, a lowercase letter and a digit',
            max(values['ucredit'], values['lcredit'], values['dcredit']) <= -1,
            'ucredit=-1 lcredit=-1 dcredit=-1',
            (
                f'ucredit={values["ucredit"]} lcredit={values["lcredit"]}'
                f' dcredit={values["dcredit"]}'
            ),
        ),
        (
            'No more than 3 identical characters in a row',
            1 <= values['maxrepeat'] <= 3,
            'maxrepeat=3',
            f'maxrepeat={values["maxrepeat"]}',
        ),
        (
            'The password must not contain the user name',
            values['usercheck'] != 0,
            'usercheck on',
            f'usercheck={values["usercheck"]}',
        ),
        (
            '7 characters not in the previous password',
            values['difok'] >= 7,
            'difok=7',
            f'difok={values["difok"]}',
        ),
        (
            'The root password follows the policy',
            values['enforce_for_root'],
            'enforce_for_root',
            'not set',
        ),
    ]
    cases += [
        case(f'Password: {d}', ok and args is not None, e, a)
        for d, ok, e, a in rules
    ]
    return cases


def _split_defaults(text: str) -> Any:
    """Split a sudoers Defaults line on its commas, honouring quotes and
    escapes.
    """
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


def sudo_defaults(text: str) -> dict[str, Union[str, bool]]:
    """{option: value or True/False} from `sudo -l -U <user>` Matching
    Defaults."""
    match = re.search(
        r'Matching Defaults entries for .*?:\n((?:[ \t]+.*\n?)+)', text
    )
    values: dict[str, Union[str, bool]] = {}
    if not match:
        return values
    for item in _split_defaults(' '.join(match.group(1).split('\n'))):
        key, sep, value = item.partition('=')
        key = key.strip()
        if sep:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] == '"':
                value = value[1:-1]
            values[key.rstrip('+-')] = value.replace('\\:', ':').replace(
                '\\"', '"'
            )
        elif key.startswith('!'):
            values[key[1:]] = False
        else:
            values[key] = True
    return values


def _under(path: Any, folder: Any) -> Any:
    """Whether path is folder or lies inside it."""
    path = os.path.normpath(str(path))
    return path == folder or path.startswith(folder + '/')


def check_sudo(system: System) -> list[Case]:
    """Check the sudo rules: attempts, message, logs, TTY and secure path."""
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
        case(
            '3 attempts at most',
            str(tries) == '3',
            'passwd_tries=3',
            f'passwd_tries={tries}',
        ),
        case(
            'A custom message on a wrong password',
            isinstance(message, str)
            and message
            and message != 'Sorry, try again.',
            'badpass_message="<your message>"',
            'the default message',
        ),
        case(
            'Commands are logged in /var/log/sudo/',
            isinstance(logfile, str) and _under(logfile, SUDO_LOG_DIR),
            f'logfile={SUDO_LOG_DIR}/<file>',
            f'logfile={logfile}' if logfile else 'no logfile',
        ),
        case(
            'Inputs and outputs are logged',
            values.get('log_input') is True
            and values.get('log_output') is True,
            'log_input, log_output',
            ', '.join(
                k
                for k in ('log_input', 'log_output')
                if values.get(k) is not True
            )
            + ' not set',
        ),
        case(
            'Input/output logs are saved in /var/log/sudo/',
            _under(iolog, SUDO_LOG_DIR),
            f'iolog_dir={SUDO_LOG_DIR}',
            f'iolog_dir={iolog}',
        ),
        case(
            'TTY mode is required',
            values.get('requiretty') is True,
            'requiretty',
            'not set',
        ),
        case(
            'Paths usable by sudo are restricted',
            secure and not outside,
            'secure_path with system directories only',
            'no secure_path' if not secure else ':'.join(outside),
        ),
    ]
