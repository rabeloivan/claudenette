"""NetPractice's goals, run as the training interface's sim.js runs them on the
student's exported values (routing, private ranges, reachability), and their
descriptions."""
import math
from typing import Any

from .model import UINT, js_number, js_parse_int, to_int32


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
