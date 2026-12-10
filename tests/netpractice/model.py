"""NetPractice's training interface (net_practice 1.10), ported from its
JavaScript.

A level is rebuilt exactly as the browser built it for a login: the level
file's fields, then show.js's seeded generator (hash_login + level, xorshift)
filling the "[a-b]x" placeholders in display order. The goals are run by
simulation.py, a port of sim.js. JavaScript's number conversions are
reproduced where student text reaches them (Number() in ip_to_int, parseInt()
for "/n").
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
