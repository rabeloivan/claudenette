"""Exact optimum of a fly-in map: max-flow over a time-expanded network.

Drones are interchangeable, so the fewest turns T is the smallest T whose
time-expanded graph carries nb_drones units from (start, 0) to the end zone.
Zone capacity is a node capacity at the end of each turn (start and end have
none); each connection is one node per turn with its capacity, shared by both
directions; a move into a restricted zone enters the connection on turn t + 1
and lands at the end of turn t + 2. Used to confirm the subject's optima and to
know the optimum of Claudenette's own maps.
"""
from collections import deque
import sys
from typing import Optional

from .model import Network

INF = 10 ** 9


class _Flow:
    """A flow network for the lower bound of turns."""

    def __init__(self) -> None:
        """Start with no node."""
        self.graph: list[list[list[int]]] = []

    def node(self) -> int:
        """Add a node and return its index."""
        self.graph.append([])
        return len(self.graph) - 1

    def edge(self, a: int, b: int, capacity: int) -> None:
        """Add an edge with its residual edge."""
        self.graph[a].append([b, capacity, len(self.graph[b])])
        self.graph[b].append([a, 0, len(self.graph[a]) - 1])

    def maxflow(self, source: int, sink: int, limit: int) -> int:
        """Return the maximum flow from source to sink, up to limit."""
        total = 0
        while total < limit:
            level = [-1] * len(self.graph)
            level[source] = 0
            queue = deque([source])
            while queue:
                v = queue.popleft()
                for to, cap, _ in self.graph[v]:
                    if cap > 0 and level[to] < 0:
                        level[to] = level[v] + 1
                        queue.append(to)
            if level[sink] < 0:
                break
            pointer = [0] * len(self.graph)

            def push(v: int, flow: int) -> int:
                """Push flow along a path to the sink; return
                how much went through.
                """
                if v == sink:
                    return flow
                while pointer[v] < len(self.graph[v]):
                    edge = self.graph[v][pointer[v]]
                    to, cap, rev = edge
                    if cap > 0 and level[to] == level[v] + 1:
                        sent = push(to, min(flow, cap))
                        if sent:
                            edge[1] -= sent
                            self.graph[to][rev][1] += sent
                            return sent
                    pointer[v] += 1
                return 0
            while total < limit:
                sent = push(source, limit - total)
                if not sent:
                    break
                total += sent
        return total


def delivered_within(network: Network, turns: int) -> int:
    """How many drones can reach the end within `turns` turns (at most all)."""
    flow = _Flow()
    source, sink = flow.node(), flow.node()
    usable = [z for z, zone in network.zones.items() if zone.kind != 'blocked']
    inside, outside = {}, {}
    for t in range(turns + 1):
        for z in usable:
            inside[z, t], outside[z, t] = flow.node(), flow.node()
            limit = network.limit(z)
            flow.edge(
                inside[z, t], outside[z, t], INF if limit is None else limit
            )
            if t:
                flow.edge(outside[z, t - 1], inside[z, t], INF)  # wait
    flow.edge(source, inside[network.start, 0], network.drones)
    for t in range(turns + 1):
        flow.edge(outside[network.end, t], sink, INF)
    for pair, capacity in network.links.items():
        a, b = tuple(pair)
        if a not in usable or b not in usable:
            continue
        for t in range(turns):  # the connection is used during turn t + 1
            gate = flow.node()
            through = flow.node()
            flow.edge(gate, through, capacity)
            for here, there in ((a, b), (b, a)):
                cost = 2 if network.zones[there].kind == 'restricted' else 1
                if here == network.end or t + cost > turns:
                    continue
                inbound = flow.node()
                flow.edge(outside[here, t], inbound, INF)
                flow.edge(inbound, gate, INF)
                outbound = flow.node()
                flow.edge(through, outbound, INF)
                flow.edge(outbound, inside[there, t + cost], INF)
    return flow.maxflow(source, sink, network.drones)


def optimum(network: Network, horizon: int = 400) -> Optional[int]:
    """Fewest turns that deliver every drone, or None if the end is
    unreachable."""
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 20 * horizon + 1000))
    if delivered_within(network, horizon) < network.drones:
        return None
    low, high = 0, horizon
    while low < high:
        middle = (low + high) // 2
        if delivered_within(network, middle) >= network.drones:
            high = middle
        else:
            low = middle + 1
    return low
