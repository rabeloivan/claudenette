"""NetPractice's training interface (net_practice 1.10), ported from its
JavaScript.

A level is rebuilt exactly as the browser built it for a login: the level
file's fields, then show.js's seeded generator (hash_login + level, xorshift)
filling the "[a-b]x" placeholders in display order. The goals are then run by a
port of sim.js on the student's exported values. JavaScript's number
conversions are reproduced where student text reaches them (Number() in
ip_to_int, parseInt() for "/n").
"""
import math
import re
from typing import Any

UINT = 0xFFFFFFFF
# String.prototype.trim / Number(): WhiteSpace and LineTerminator code points.
JS_SPACE = (
    '\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007'
    '\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
)
DECIMAL = re.compile(r'[+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)')
PREFIXED = re.compile(r'0(?:[xX][0-9a-fA-F]+|[oO][0-7]+|[bB][01]+)')


class LevelError(ValueError):
    """A level file Claudenette cannot read."""


# --- JavaScript semantics
# -------------------------------------------------------

def js_number(text: str) -> Any:
    """Number(text) for a string: NaN is float('nan')."""
    s = text.strip(JS_SPACE)
    if s == '':
        return 0.0
    if DECIMAL.fullmatch(s):
        return float(s.replace('Infinity', 'inf'))
    if PREFIXED.fullmatch(s):
        return float(int(s, 0))
    return math.nan


def js_parse_int(text: str) -> Any:
    """parseInt(text) with no radix."""
    s = text.lstrip(JS_SPACE)
    sign = 1
    if s[:1] in '+-' and s:
        sign = -1 if s[0] == '-' else 1
        s = s[1:]
    if s[:2] in ('0x', '0X'):
        hexadecimal = re.match(r'[0-9a-fA-F]*', s[2:])
        digits = hexadecimal.group() if hexadecimal else ''
        return sign * int(digits, 16) if digits else math.nan
    decimal = re.match(r'\d*', s)
    digits = decimal.group() if decimal else ''
    return sign * int(digits) if digits else math.nan


def to_int32(value: Any) -> Any:
    """Convert a number to a signed 32-bit integer, as JavaScript does."""
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return 0
        value = math.trunc(value)
    value &= UINT
    return value - (1 << 32) if value >= 1 << 31 else value


def hash_login(login: Any) -> Any:
    """Hash a login into the seed of its level, as the game does."""
    seed = 0
    units = login.encode('utf-16-le')
    codes = [
        int.from_bytes(units[i:i + 2], 'little')
        for i in range(0, len(units), 2)
    ]
    for i, code in enumerate(codes):
        seed += 973 * (code + i) if i % 2 == 0 else 5 * code * i
    return seed


# --- level files
# ----------------------------------------------------------------

class _Literal:
    """Reads the JavaScript literals of a level file (arrays, objects,
    strings)."""
    TOKEN = re.compile(
        r"\s+|//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|"
        r"-?\d+(?:\.\d+)?|[\[\]{}:,;=]|[A-Za-z_$][\w$]*",
        re.S,
    )

    def __init__(self, text: str) -> None:
        """Split a level file's JavaScript literal into tokens."""
        self.tokens = []
        pos = 0
        while pos < len(text):
            match = self.TOKEN.match(text, pos)
            if not match:
                raise LevelError(f'unexpected character at offset {pos}')
            token = match.group()
            pos = match.end()
            if not (token.isspace() or token.startswith(('//', '/*'))):
                self.tokens.append(token)
        self.at = 0

    def take(self, expected: Any = None) -> Any:
        """Return the next token, checking it when expected is given."""
        if self.at >= len(self.tokens):
            raise LevelError('unexpected end of file')
        token = self.tokens[self.at]
        if expected is not None and token != expected:
            raise LevelError(f'expected {expected!r}, found {token!r}')
        self.at += 1
        return token

    def value(self) -> Any:
        """Parse the next value: a list, an object, a string or a number."""
        token = self.take()
        if token == '[':
            items = []
            while self.tokens[self.at] != ']':
                items.append(self.value())
                if self.tokens[self.at] == ',':
                    self.take()
            self.take(']')
            return items
        if token == '{':
            entries = {}
            while self.tokens[self.at] != '}':
                key = self.take()
                key = _unquote(key) if key[0] in '\'"' else key
                self.take(':')
                entries[key] = self.value()
                if self.tokens[self.at] == ',':
                    self.take()
            self.take('}')
            return entries
        if token[0] in '\'"':
            return _unquote(token)
        if re.fullmatch(r'-?\d+(?:\.\d+)?', token):
            return float(token) if '.' in token else int(token)
        raise LevelError(f'unsupported value {token!r}')

    def variables(self) -> Any:
        """Return the var declarations of the level file."""
        found = {}
        while self.at < len(self.tokens):
            if self.take() != 'var':
                continue
            name = self.take()
            self.take('=')
            found[name] = self.value()
        return found


def _unquote(token: Any) -> Any:
    """Return a quoted JavaScript string without its quotes and escapes."""
    body = token[1:-1]
    return re.sub(
        r'\\(.)',
        lambda m: {'n': '\n', 't': '\t'}.get(m.group(1), m.group(1)),
        body,
    )


def parse_level(text: str) -> Any:
    """{'level', 'hosts', 'routes', 'ifs', 'links', 'goals'} from a levelN.js
    file."""
    found = _Literal(text).variables()
    missing = [
        n
        for n in ('level', 'hosts', 'routes', 'ifs', 'links', 'goals')
        if n not in found
    ]
    if missing:
        raise LevelError('missing ' + ', '.join(missing))
    return found


# --- show.js: the board a login sees
# --------------------------------------------

class _Generator:
    """The game's random generator, seeded by level and login."""

    def __init__(self, level: Any, login: Any) -> None:
        """Seed the generator with the level and login."""
        self.prev = level + hash_login(login)
        self.repl: dict[str, Any] = {}

    def random(self, a: Any, b: Any) -> Any:
        """Return the game's next random integer between a and b."""
        low, high = js_parse_int(a), js_parse_int(b)
        prev = to_int32(self.prev)
        prev = to_int32(prev ^ to_int32(prev << 13))
        prev = to_int32(prev ^ (prev >> 17))
        prev = to_int32(prev ^ to_int32(prev << 5))
        self.prev = prev
        return low + (prev & 0x7FFFFFFF) % (high - low + 1)

    def replace(self, text: str) -> Any:
        """random_repl(): None where the interface stops with an error."""
        out = text
        for match in re.finditer(r'\[(\d+)-(\d+)\]([a-z])', text):
            self.repl[match.group(3)] = self.random(
                match.group(1), match.group(2)
            )
            out = out.replace(
                match.group(0), str(self.repl[match.group(3)]), 1
            )
        for match in re.finditer(r'\[([a-z])\]', text):
            if match.group(1) not in self.repl:
                return None
            out = out.replace(
                match.group(0), str(self.repl[match.group(1)]), 1
            )
        if out == 'default':
            return out
        return None if re.search(r'[^\d./]', out) else out


class Board:
    """A level as the interface shows it for one login, before any edit."""

    def __init__(self, level: Any, login: Any) -> None:
        """Build the level's board as the game draws it for a login."""
        if not login:
            raise ValueError('an empty login is the random evaluation mode')
        self.number = level['level']
        self.hosts = [dict(h) for h in level['hosts']]
        self.routes = [dict(r) for r in level['routes']]
        self.ifs = [dict(i) for i in level['ifs']]
        self.links = [dict(link) for link in level['links']]
        self.goals = [dict(g) for g in level['goals']]
        generator = _Generator(self.number, login)
        host_by_id: dict[Any, Any] = {}
        # show_host, in board order
        for host in self.hosts:
            host_by_id.setdefault(host['id'], host)
            for route in self.routes:
                if route['hid'] == host['id']:
                    route['host'] = host
                    for field in ('route', 'gate'):
                        route[field] = generator.replace(route[field])
                        if route[field] is None:
                            raise LevelError(
                                f"route {route['rid']}: {field} placeholder"
                            )
        for itf in self.ifs:                          # show_ifs
            for field in ('ip', 'mask'):
                itf[field] = generator.replace(itf[field])
                if itf[field] is None:
                    raise LevelError(
                        f"interface {itf['if']}: {field} placeholder"
                    )
            itf['host'] = next(
                (h for h in reversed(self.hosts) if h['id'] == itf['hid']),
                None,
            )
        # draw_links: the last match wins
        for link in self.links:
            link['e1'] = next(
                i for i in reversed(self.ifs) if i['if'] == link['if1']
            )
            link['e2'] = next(
                i for i in reversed(self.ifs) if i['if'] == link['if2']
            )
            link['h1'] = next(
                h for h in reversed(self.hosts) if h['id'] == link['e1']['hid']
            )
            link['h2'] = next(
                h for h in reversed(self.hosts) if h['id'] == link['e2']['hid']
            )
        for goal in self.goals:                       # prep_goals
            for end, ifkey, hkey in (
                ('src', 'if_id1', 'id1'),
                ('dst', 'if_id2', 'id2'),
            ):
                host_key = 'h1' if end == 'src' else 'h2'
                for itf in self.ifs if goal.get(ifkey) else []:
                    if itf['if'] == goal[ifkey]:
                        goal.update(
                            {
                                host_key: itf['host'],
                                end: goal[ifkey],
                                end + '_type': 'if',
                                end + '_name': 'interface',
                            }
                        )
                if not goal.get(end) and goal.get(hkey):
                    for h in self.hosts:
                        if h['id'] == goal[hkey]:
                            goal.update(
                                {
                                    host_key: h,
                                    end: goal[hkey],
                                    end + '_type': 'hid',
                                    end + '_name': 'host',
                                }
                            )
                if not goal.get(end):
                    raise LevelError(f"goal {goal['id']}: no {end}")

    def editable(self) -> Any:
        """dl_config()'s shape with the defaults: {'routes': {...}, 'ifs':
        {...}}."""
        config: dict[str, Any] = {'routes': {}, 'ifs': {}}
        for route in self.routes:
            config['routes'][route['rid']] = {
                k: route[k]
                for k in ('route', 'gate')
                if route[k + '_edit'] == 'true'
            }
        for itf in self.ifs:
            config['ifs'][itf['if']] = {k: itf[k] for k in ('ip', 'mask')
                                        if itf[k + '_edit'] == 'true'}
        return config


# --- sim.js: the goals
# ---------------------------------------------------------

PRIVATE = [
    {
        'hid': '__none__',
        'rid': name,
        'route': route,
        'gate': '0.0.0.0',
        'route_edit': 'false',
        'gate_edit': 'false',
        'host': {'type': 'internet'},
    }
    for name, route in (
        ('private_class_A', '10.0.0.0/8'),
        ('private_class_B', '172.16.0.0/12'),
        ('private_class_C', '192.168.0.0/16'),
    )
]


class Simulation:
    """sim.js run on a board with the student's values for the editable
    fields."""

    def __init__(self, board: Any, config: Any) -> None:
        """Simulate the board with the student's configuration."""
        self.board, self.config = board, config
        self.logs: list[str] = []
        self.visited: list[Any] = []

    def log(self, text: str) -> None:
        """Record a line of the simulation log."""
        self.logs.append(text)

    # values: the student's text for an editable field, else the board's
    def _value(self, kind: Any, key: Any, field: Any, item: Any) -> Any:
        """Return the student's value of an editable field, else the
        board's.
        """
        if item[field + '_edit'] == 'true':
            return self.config[kind][key][field]
        return item[field]

    def if_ip_str(self, itf: Any) -> Any:
        """Return the IP address text of an interface."""
        return self._value('ifs', itf['if'], 'ip', itf)

    def if_mask_str(self, itf: Any) -> Any:
        """Return the mask text of an interface."""
        return self._value('ifs', itf['if'], 'mask', itf)

    def route_str(self, route: Any) -> Any:
        """Return the destination text of a route."""
        return self._value('routes', route['rid'], 'route', route)

    def gate_str(self, route: Any) -> Any:
        """Return the next-hop text of a route."""
        return self._value('routes', route['rid'], 'gate', route)

    def ip_to_int(self, text: str) -> Any:
        """Return an IP address as an integer, or None when invalid."""
        tab = [js_number(part) for part in text.split('.')]
        if len(tab) != 4:
            return None
        limits = (223, 255, 255, 255)
        if any(
            math.isnan(n) or n < 0 or n > top for n, top in zip(tab, limits)
        ):
            return None
        if tab[0] == 127:
            self.log('loopback address detected on outside interface')
            return None
        a, b, c, d = (to_int32(n) for n in tab)
        return ((a << 24) | (b << 16) | (c << 8) | d) & UINT

    @staticmethod
    def mask_to_int(text: str) -> Any:
        """Return a mask, dotted or /n, as an integer, or None when invalid."""
        if len(text) == 0:
            return None
        if text[0] == '/':
            cidr = js_parse_int(text[1:])
            if isinstance(cidr, float) or cidr < 0 or cidr > 32:
                return None
            return (
                UINT
                if cidr == 32
                else (((1 << cidr) - 1) << (32 - cidr)) & UINT
            )
        tab = [js_number(part) for part in text.split('.')]
        if len(tab) != 4 or any(
            math.isnan(n) or n < 0 or n > 255 for n in tab
        ):
            return None
        if tab[0] != 255 and (tab[1] != 0 or tab[2] != 0 or tab[3] != 0):
            return None
        if tab[0] == 255 and tab[1] != 255 and (tab[2] != 0 or tab[3] != 0):
            return None
        if tab[0] == 255 and tab[1] == 255 and tab[2] != 255 and tab[3] != 0:
            return None
        a, b, c, d = (to_int32(n) for n in tab)
        mask = ((a << 24) | (b << 16) | (c << 8) | d) & UINT
        if mask == 0:
            return 0
        inverse = ~mask & UINT
        return mask if ((inverse + 1) & inverse) & UINT == 0 else None

    def if_mask(self, itf: Any) -> Any:
        """Return an interface's mask as an integer."""
        return self.mask_to_int(self.if_mask_str(itf))

    def if_ip(self, itf: Any) -> Any:
        """Return an interface's IP address as an integer, or None when
        unusable.
        """
        ip = self.ip_to_int(self.if_ip_str(itf))
        mask = self.if_mask(itf)
        inverse = ~(mask or 0) & UINT
        host_part = (ip or 0) & inverse
        if host_part == 0 or host_part == inverse:
            return None
        return ip

    def gate(self, route: Any) -> Any:
        """Return a route's next hop as an integer."""
        return self.ip_to_int(self.gate_str(route))

    def ip_match_if(self, ip: Any, itf: Any) -> Any:
        """Whether an IP address is on an interface's network."""
        iip = self.if_ip(itf)
        if iip is None:
            self.log(f"on interface {itf['if']}: invalid IP address")
            return False
        imask = self.if_mask(itf)
        if imask is None:
            self.log(f"on interface {itf['if']}: invalid netmask")
            return False
        if iip == ip:
            self.log(f'duplicate IP ({self.if_ip_str(itf)})')
            return False
        return (iip & imask) == (ip & imask)

    def ip_match_route(self, ip: Any, route: Any) -> Any:
        """Whether an IP address matches a route's destination."""
        text = self.route_str(route)
        if text == 'default':
            text = '0.0.0.0/0'
        if route['host']['type'] == 'internet' and text == '0.0.0.0/0':
            self.log(f"invalid default route on internet {route['hid']}")
            return False
        tab = text.split('/')
        if len(tab) != 2:
            self.log(f"invalid route on host {route['hid']}")
            return False
        rip = self.ip_to_int(tab[0])
        if rip is None:
            self.log(f"invalid route on host {route['hid']}")
            return False
        rmask = self.mask_to_int('/' + tab[1])
        if rmask is None:
            self.log(f"invalid route on host {route['hid']}")
            return False
        return (rip & rmask) == (ip & rmask)

    def _send(self, ip_dest: Any, target: Any, itf: Any) -> Any:
        """Follow every link of an interface, in board order."""
        found = []
        for link in self.board.links:
            if link['if1'] == itf['if']:
                found += self.rec_route(
                    ip_dest, target, link['e2'], link['h2']
                )
            elif link['if2'] == itf['if']:
                found += self.rec_route(
                    ip_dest, target, link['e1'], link['h1']
                )
        return found

    def rec_route(
        self, ip_dest: Any, local_target: Any, input_itf: Any, host: Any
    ) -> Any:
        """Follow the routes towards ip_dest from a host, as the game does."""
        board = self.board
        if any(seen is host for seen in self.visited):
            self.log(f"on {host['id']}: loop detected")
            return []
        self.visited.append(host)
        if host['type'] == 'switch':
            self.log(f"on switch {host['id']}: pass to all connections")
            found = []
            for link in board.links:
                if link['e1']['hid'] == host['id']:
                    found += self.rec_route(
                        ip_dest, local_target, link['e2'], link['h2']
                    )
                elif link['e2']['hid'] == host['id']:
                    found += self.rec_route(
                        ip_dest, local_target, link['e1'], link['h1']
                    )
            return found
        if input_itf is not None:
            itf_ip = self.if_ip(input_itf)
            if itf_ip is None:
                self.log(
                    f"on {host['id']}: invalid IP on input interface"
                    f" {input_itf['if']}"
                )
                return []
            if itf_ip != local_target:
                self.log(f"on {host['id']}: packet not for me")
                return []
        self.log(f"on {host['id']}: packet accepted")
        if host['type'] == 'internet' and any(
            self.ip_match_route(ip_dest, r) for r in PRIVATE
        ):
            self.log('private subnets not routed over internet')
            return []
        own = [i for i in board.ifs if i['hid'] == host['id']]
        if input_itf is not None:
            reached = []
            for itf in own:
                itf_ip = self.if_ip(itf)
                if itf_ip is not None and itf_ip == ip_dest:
                    reached.append(itf)
            if reached:
                self.log(f"on {host['id']}: destination IP reached")
                return reached
        matches, found = 0, []
        for itf in own:
            if self.ip_match_if(ip_dest, itf):
                matches += 1
                self.log(f"on {host['id']}: send to {itf['if']}")
                found += self._send(ip_dest, ip_dest, itf)
        if matches > 1:
            self.log(
                f"on {host['id']}: error on destination ip - multiple"
                " interface match"
            )
            return []
        if matches == 1:
            return found
        self.log(f"on {host['id']}: destination does not match any interface. "
                 'pass through routing table')
        found, routes_matched, matches = [], 0, 0
        for route in board.routes:
            if route['hid'] == host['id'] and self.ip_match_route(
                ip_dest, route
            ):
                self.log(
                    f"on {host['id']}: route match {self.route_str(route)}"
                )
                routes_matched += 1
                ip_gate = self.gate(route)
                if ip_gate is None:
                    self.log(
                        f"on {host['id']}: invalid gate IP, route"
                        f" {self.route_str(route)}"
                    )
                    return []
                matches = 0
                for itf in own:
                    if self.ip_match_if(ip_gate, itf):
                        self.log(
                            f"on {host['id']}: send to gateway"
                            f" {self.gate_str(route)} through interface"
                            f" {itf['if']}"
                        )
                        matches += 1
                        found += self._send(ip_dest, ip_gate, itf)
                if matches > 1:
                    self.log(
                        f"on {host['id']}: error on gate ip - multiple"
                        " interface match"
                    )
                    return []
            # only the first matching route
            if routes_matched > 0:
                if matches == 0:
                    self.log(
                        f"on {host['id']}: route match but no interface for"
                        f" gateway {self.gate_str(route)}"
                    )
                return found
        self.log(f"on {host['id']}: destination does not match any route")
        return []

    def _way(
        self, name: str, target: Any, target_type: Any, start: int
    ) -> Any:
        """Return the hosts the routes reach from the interfaces of target."""
        found = []
        for itf in self.board.ifs:
            if target == itf[target_type]:
                self.visited = []
                itf_ip = self.if_ip(itf)
                if itf_ip is None:
                    self.log(
                        f"on interface {itf['if']}: invalid destination IP for"
                        " this way"
                    )
                else:
                    self.log(f'{name}: {target} ({self.if_ip_str(itf)})')
                    found += self.rec_route(itf_ip, 0, None, start)
                if found:
                    break
        return found

    def goal(self, goal: Any) -> Any:
        """(passed, the interface's status text) for one goal."""
        found = self._way(
            'Forward way', goal['dst'], goal['dst_type'], goal['h1']
        )
        if not found:
            return False, 'KO - No forward way, try again ...'
        if len(found) > 1:
            return False, 'KO - Multiple destination hosts match ... '
        if found[0][goal['dst_type']] != goal['dst']:
            return (
                False,
                (
                    f"KO - Correct IP reached but wrong {goal['dst_name']},"
                    " try again ..."
                ),
            )
        found = self._way(
            'Reverse way', goal['src'], goal['src_type'], goal['h2']
        )
        if not found:
            return False, 'KO - No reverse way, try again...'
        if len(found) > 1:
            return False, 'KO - Multiple origin hosts match... '
        if found[0][goal['src_type']] != goal['src']:
            return (
                False,
                (
                    f"KO - Correct IP reached but wrong {goal['src_name']},"
                    " try again..."
                ),
            )
        return True, 'OK - Congratulations!!'


def describe_goal(goal: Any) -> Any:
    """'host my PC ↔ host my little brother's computer', as the interface words
    it."""
    def end(side: Any, host_key: Any) -> Any:
        """Return the name of one end of a goal."""
        name = (
            goal[host_key]['name']
            if goal[side + '_type'] == 'hid'
            else goal[side]
        )
        return f"{goal[side + '_name']} {name}"
    return f"{end('src', 'h1')} needs to communicate with {end('dst', 'h2')}"
