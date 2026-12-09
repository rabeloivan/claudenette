"""monitoring.sh: found through cron every ten minutes, run with a stub wall,
and its output compared line by line with the facts read from the machine."""
import datetime
import re
import shlex
from typing import Any

from .machine import Case, System, case


def _cron_lines(system: System) -> Any:
    """[(source, line)] of cron entries: root's crontab, /etc/crontab,
    /etc/cron.d."""
    lines = []
    code, out, _ = system.run('crontab', '-l', '-u', 'root')
    for line in out.splitlines() if code == 0 else []:
        lines.append(('root crontab', line, False))
    for path in ['/etc/crontab'] + [
        f'/etc/cron.d/{n}' for n in system.listdir('/etc/cron.d')
    ]:
        for line in (system.read(path) or '').splitlines():
            lines.append((path, line, True))
    return [
        (source, line.strip(), has_user)
        for source, line, has_user in lines
        if line.strip() and not line.strip().startswith('#')
    ]


def every_ten_minutes(fields: Any) -> Any:
    """Whether cron fields run a job every ten minutes."""
    minute, rest = fields[0], fields[1:5]
    if rest != ['*', '*', '*', '*']:
        return False
    if minute in ('*/10', '0-59/10', '00-59/10'):
        return True
    values = minute.split(',')
    return len(values) == 6 and all(v.isdigit() for v in values) and \
        sorted(int(v) % 10 for v in values) == [int(values[0]) % 10] * 6 and \
        len({int(v) for v in values}) == 6


def find_monitoring(system: System) -> Any:
    """(script path, how it runs (argv prefix), every-10-min source, startup
    source)."""
    script, invoke, every, startup = None, None, '', ''
    for source, line, has_user in _cron_lines(system):
        if 'monitoring' not in line:
            continue
        fields = line.split()
        reboot = fields[0] == '@reboot'
        schedule = [] if reboot else fields[:5]
        command = fields[(1 if reboot else 5) + (1 if has_user else 0):]
        found = next(
            (t for t in command if t.rstrip(';').endswith('monitoring.sh')),
            None,
        )
        if found and script is None:
            script = found.rstrip(';')
            invoke = (
                ['bash']
                if any(
                    t.endswith('bash') for t in command[: command.index(found)]
                )
                else []
            )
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
                found = next(
                    (t for t in tokens if t.endswith('monitoring.sh')), None
                )
                if found:
                    script = found
                    invoke = (
                        ['bash']
                        if tokens and tokens[0].endswith('bash')
                        else []
                    )
            if name.endswith('.service') and re.search(
                r'WantedBy=\S*(multi-user|default)', text
            ):
                startup = startup or f'{unit_dir}/{name}'
            if name.endswith('.timer'):
                if re.search(r'OnBootSec=', text):
                    startup = startup or f'{unit_dir}/{name}'
                if re.search(
                    r'OnCalendar=\s*\*:0?0/10\b|OnCalendar=\s*\*:\*/10|'
                    r'OnUnitActiveSec=\s*10\s*min',
                    text,
                ):
                    every = every or f'{unit_dir}/{name}'
    for path in ('/etc/rc.local',):
        if 'monitoring.sh' in (system.read(path) or ''):
            startup = startup or path
    return script, invoke, every, startup


PERCENT = re.compile(r'\d+(?:[.,]\d+)?\s*%')


def _line(lines: Any, *words: Any, exclude: Any = ()) -> Any:
    """Return the first line containing one of words and none of exclude."""
    for line in lines:
        low = line.lower()
        if any(w in low for w in words) and not any(x in low for x in exclude):
            return line
    return None


def facts(system: System) -> Any:
    """The values monitoring.sh must agree with."""
    _, kernel, _ = system.run('uname', '-r')
    _, arch, _ = system.run('uname', '-m')
    cpuinfo = system.read('/proc/cpuinfo') or ''
    physical = (
        len(set(re.findall(r'^physical id\s*:\s*(\d+)', cpuinfo, re.M))) or 1
    )
    vcpu = len(re.findall(r'^processor\s*:', cpuinfo, re.M))
    return_boot = boot_times(system)
    _, addresses, _ = system.run('hostname', '-I')
    macs = set()
    for name in system.listdir('/sys/class/net'):
        mac = (system.read(f'/sys/class/net/{name}/address') or '').strip()
        if mac and mac != '00:00:00:00:00:00':
            macs.add(mac.lower())
    return {
        'kernel': kernel.strip(),
        'arch': arch.strip(),
        'physical': physical,
        'vcpu': vcpu,
        'boot': return_boot,
        'ipv4': [a for a in addresses.split() if '.' in a],
        'macs': macs,
    }


MONTHS = [
    'Jan',
    'Feb',
    'Mar',
    'Apr',
    'May',
    'Jun',
    'Jul',
    'Aug',
    'Sep',
    'Oct',
    'Nov',
    'Dec',
]


def boot_times(system: System) -> Any:
    """{'YYYY-MM-DD HH:MM'} of the last boot, from uptime -s and who -b, one
    minute either side (the two may round differently)."""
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
        stamps.add(
            (
                int(year),
                MONTHS.index(named.group(1)) + 1,
                int(named.group(2)),
                int(named.group(3)),
                int(named.group(4)),
            )
        )
    result = set()
    for y, mo, d, h, mi in stamps:
        base = datetime.datetime(y, mo, d, h, mi)
        for delta in (-1, 0, 1):
            result.add(
                (base + datetime.timedelta(minutes=delta)).strftime(
                    '%Y-%m-%d %H:%M'
                )
            )
    return result


def _number(line: str) -> Any:
    """Return the first number after a line's label, or None."""
    match = (
        re.search(r'(?<![\w.])(\d+)(?![\w.%])', line.split(':', 1)[-1])
        if line
        else None
    )
    return int(match.group(1)) if match else None


def output_cases(text: str, known: dict[str, Any]) -> list[Case]:
    """Check each line of the monitoring output against the machine."""
    lines = [line for line in text.splitlines() if line.strip()]
    arch = next(
        (
            line
            for line in lines
            if known['kernel'] and known['kernel'] in line
        ),
        None,
    )
    physical = _line(lines, 'physical', 'pcpu')
    vcpu = _line(lines, 'vcpu', 'virtual')
    memory = _line(lines, 'mem', 'ram')
    disk = _line(lines, 'disk', 'storage')
    load = _line(
        lines, 'cpu load', 'cpu usage', 'load', exclude=('physical', 'vcpu')
    )
    boot = _line(lines, 'boot', 'reboot')
    lvm = _line(lines, 'lvm')
    tcp = _line(lines, 'tcp', 'connection')
    users = _line(lines, 'user log', 'users', 'user')
    network = _line(lines, 'network', 'ip', 'mac')
    sudo = _line(lines, 'sudo')
    shown = re.search(r'(\d{4}-\d{2}-\d{2})\D+(\d{1,2}):(\d{2})', boot or '')
    boot_ok = (
        shown is not None
        and f'{shown.group(1)} {int(shown.group(2)):02d}:{shown.group(3)}'
        in known['boot']
    )
    return [
        case(
            'Architecture and kernel version',
            arch and known['arch'] in arch,
            f'the kernel {known["kernel"]} and {known["arch"]}',
            arch or 'not found',
        ),
        case(
            'Physical processors',
            _number(physical) == known['physical'],
            str(known['physical']),
            physical or 'no line about physical CPUs',
        ),
        case(
            'Virtual processors',
            _number(vcpu) == known['vcpu'],
            str(known['vcpu']),
            vcpu or 'no line about vCPUs',
        ),
        case(
            'Available RAM and its use in %',
            memory and PERCENT.search(memory),
            'used/total and a percentage',
            memory or 'no memory line',
        ),
        case(
            'Available storage and its use in %',
            disk and PERCENT.search(disk),
            'used/total and a percentage',
            disk or 'no disk line',
        ),
        case(
            'CPU load in %',
            load and PERCENT.search(load),
            'a percentage',
            load or 'no CPU load line',
        ),
        case(
            'Date and time of the last boot',
            boot_ok,
            min(known['boot']) if known['boot'] else 'uptime -s',
            boot or 'no boot line',
        ),
        case(
            'LVM is active',
            lvm and re.search(r'\b(yes|active)\b', lvm, re.I),
            'yes',
            lvm or 'no LVM line',
        ),
        case(
            'Active connections',
            _number(tcp) is not None,
            'a number',
            tcp or 'no connections line',
        ),
        case(
            'Users using the server',
            _number(users) is not None,
            'a number',
            users or 'no users line',
        ),
        case(
            'IPv4 and MAC address',
            network
            and any(ip in network for ip in known['ipv4'])
            and any(mac in network.lower() for mac in known['macs']),
            'the server\'s IPv4 and MAC',
            network or 'no network line',
        ),
        case(
            'Commands run with sudo',
            _number(sudo) is not None,
            'a number',
            sudo or 'no sudo line',
        ),
    ]


def check_monitoring(system: System) -> list[Case]:
    """Check the monitoring script: its schedule, wall broadcast and output."""
    script, invoke, every, startup = find_monitoring(system)
    cases = [
        case(
            'monitoring.sh runs every 10 minutes',
            every,
            'a cron line */10 * * * * (or a timer)',
            'none found in root\'s crontab, /etc/crontab, /etc/cron.d or'
            ' systemd',
        ),
        case(
            'monitoring.sh runs at server startup',
            startup,
            '@reboot (or a systemd unit)',
            'nothing runs it at startup',
        ),
    ]
    text = system.read(script) if script else None
    first = (text or '').splitlines()[:1]
    bash = bool(
        first and re.match(r'#!\s*(/usr)?/bin/(env\s+)?bash\b', first[0])
    ) or bool(invoke and not (first and first[0].startswith('#!')))
    shown = 'not found' if text is None else (first[0] if first else 'empty')
    cases.append(
        case(
            'monitoring.sh is a bash script',
            text is not None and bash,
            '#!/bin/bash',
            shown,
        )
    )
    if text is None:
        return cases
    code, out, err = system.run_script(script, invoke or ['bash'])
    cases.append(
        case(
            'monitoring.sh shows no error',
            code == 0 and not err.strip(),
            'exit 0, nothing on stderr',
            err.strip()[:200] or f'exit {code}',
        )
    )
    if not out.strip():
        cases.append(case('monitoring.sh output could be read', False,
                          'the 12 lines (wall replaced to read them)',
                          'nothing: does it call wall by its full path?'))
        return cases
    return cases + output_cases(out, facts(system))
