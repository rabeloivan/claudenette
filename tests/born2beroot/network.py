"""In-VM checks of the network: the listening sockets, SSH (port 4242, no root
login) and the firewall (UFW or firewalld, only 4242 open). Each reads the
effective setup through a System (machine.py) and returns cases; nothing here
changes the machine."""
import re
from typing import Any

from .machine import Case, System, case, distribution


def listeners(system: System) -> Any:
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


def check_ssh(system: System) -> list[Case]:
    """Check SSH: running on port 4242 only, with root login refused."""
    dist = distribution(system)
    unit = 'sshd' if dist == 'rocky' else 'ssh'
    code, out, err = system.run('sshd', '-T')
    if code == 127:
        code, out, err = system.run('/usr/sbin/sshd', '-T')
    settings: dict[str, list[str]] = {}
    for line in out.splitlines():
        key, _, value = line.partition(' ')
        settings.setdefault(key.lower(), []).append(value.strip())
    ports = settings.get('port', [])
    root_login = (settings.get('permitrootlogin') or ['unknown'])[0]
    _, active, _ = system.run('systemctl', 'is-active', unit)
    _, enabled, _ = system.run('systemctl', 'is-enabled', unit)
    _, socket, _ = system.run('systemctl', 'is-enabled', unit + '.socket')
    ssh_ports = sorted(
        {port for _, port, names in listeners(system) if 'sshd' in names}
    )
    return [
        case(
            'The SSH service runs and starts at boot',
            active.strip() == 'active'
            and 'enabled' in (enabled.strip(), socket.strip()),
            'active and enabled',
            f'{active.strip()}, {enabled.strip()}',
        ),
        case(
            'SSH uses port 4242 only',
            ports == ['4242'],
            'Port 4242',
            ', '.join(ports) or (err.strip()[:120] or 'sshd -T failed'),
        ),
        case(
            'sshd listens on 4242 and nowhere else',
            ssh_ports == [4242],
            '4242',
            ', '.join(map(str, ssh_ports)) or 'not listening',
        ),
        case(
            'No SSH login as root',
            root_login == 'no',
            'PermitRootLogin no',
            root_login,
        ),
    ]


def _port_numbers(spec: Any) -> Any:
    """{port} of a ufw/firewalld port spec such as 4242, 4242/tcp,
    6000:6007/tcp."""
    spec = spec.split('/')[0]
    if re.fullmatch(r'\d+', spec):
        return {int(spec)}
    match = re.fullmatch(r'(\d+)[:-](\d+)', spec)
    return (
        set(range(int(match.group(1)), int(match.group(2)) + 1))
        if match
        else set()
    )


def ufw_open_ports(system: System, status: Any) -> Any:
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
        for spec in re.split(
            r',', target.split()[0] if target.split() else ''
        ):
            numbers |= _port_numbers(spec)
        if not numbers:
            code, info, _ = system.run('ufw', 'app', 'info', target)
            listed = (
                re.search(r'Ports?:\s*\n\s*(.+)', info) if code == 0 else None
            )
            for spec in (listed.group(1).split(',') if listed else []):
                numbers |= _port_numbers(spec.strip())
        if numbers:
            ports |= numbers
        else:
            unknown.append(target)
    return ports, unknown


def firewalld_open_ports(system: System) -> Any:
    """Return the ports firewalld opens and the services it could not map."""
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


def check_firewall(system: System) -> list[Case]:
    """Check that the firewall is active and opens only port 4242."""
    listening = {port for _, port, _ in listeners(system)}
    if distribution(system) == 'rocky':
        _, state, _ = system.run('firewall-cmd', '--state')
        _, enabled, _ = system.run('systemctl', 'is-enabled', 'firewalld')
        active = state.strip() == 'running'
        boot = enabled.strip() == 'enabled'
        ports, unknown = (
            firewalld_open_ports(system) if active else (set(), [])
        )
        name = 'firewalld'
        default_deny = True
    else:
        _, status, _ = system.run('ufw', 'status', 'verbose')
        _, enabled, _ = system.run('systemctl', 'is-enabled', 'ufw')
        conf = system.read('/etc/ufw/ufw.conf') or ''
        active = 'Status: active' in status
        boot = enabled.strip() == 'enabled' and bool(
            re.search(r'^ENABLED=yes', conf, re.M)
        )
        ports, unknown = (
            ufw_open_ports(system, status) if active else (set(), [])
        )
        name = 'UFW'
        default = re.search(r'Default:\s*(\w+)\s*\(incoming\)', status)
        default_deny = default is not None and default.group(1) in (
            'deny', 'reject')
    # Ruling R4: a port beyond 4242 is accepted only for a service listening on
    # it (bonus).
    extra = sorted(p for p in ports - {4242} if p not in listening or p == 22)
    return [
        case(
            f'{name} is active and starts at boot',
            active and boot,
            'active, enabled',
            f'{"active" if active else "inactive"},'
            f' {"enabled" if boot else "not enabled"}',
        ),
        case(
            'Incoming connections are denied by default',
            active and default_deny,
            'default deny (incoming)',
            'allow' if active else 'firewall inactive',
        ),
        case(
            'Port 4242 is open',
            4242 in ports,
            '4242 allowed',
            ', '.join(map(str, sorted(ports))) or 'nothing allowed',
        ),
        case(
            'No other port open (except for a service listening on it)',
            active and not extra and not unknown,
            'only 4242',
            ', '.join([str(p) for p in extra] + unknown),
        ),
    ]
