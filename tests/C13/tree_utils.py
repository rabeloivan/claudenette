from typing import Optional
NONE = -999999


class Node:
    """A binary tree node of the Python model."""

    def __init__(self, val: int) -> None:
        """Make a leaf holding val."""
        self.val = val
        self.left: Optional[Node] = None
        self.right: Optional[Node] = None


def build_tree(values: list[int]) -> Optional[Node]:
    """Build a tree from values in level order, NONE marking a gap."""
    def build(i: int) -> Optional[Node]:
        """Build the subtree at index i."""
        if i >= len(values) or values[i] == NONE:
            return None
        node = Node(values[i])
        node.left = build(2 * i + 1)
        node.right = build(2 * i + 2)
        return node

    return build(0)


def prefix(node: Optional[Node],
           out: Optional[list[int]] = None) -> list[int]:
    """Return the values in prefix order."""
    if out is None:
        out = []
    if node is None:
        return out
    out.append(node.val)
    prefix(node.left, out)
    prefix(node.right, out)
    return out


def infix(node: Optional[Node],
          out: Optional[list[int]] = None) -> list[int]:
    """Return the values in infix order."""
    if out is None:
        out = []
    if node is None:
        return out
    infix(node.left, out)
    out.append(node.val)
    infix(node.right, out)
    return out


def suffix(node: Optional[Node],
           out: Optional[list[int]] = None) -> list[int]:
    """Return the values in suffix order."""
    if out is None:
        out = []
    if node is None:
        return out
    suffix(node.left, out)
    suffix(node.right, out)
    out.append(node.val)
    return out


def level_count(node: Optional[Node]) -> int:
    """Return the number of levels of a tree."""
    if node is None:
        return 0
    return 1 + max(level_count(node.left), level_count(node.right))


def levels(node: Optional[Node]) -> list[tuple[int, int, bool]]:
    """Return each value with its level and whether it opens the level."""
    # BFS: returns list of (val, level, is_first_in_level).
    out: list[tuple[int, int, bool]] = []
    if node is None:
        return out
    queue = [(node, 0)]
    qi = 0
    current_level = -1
    while qi < len(queue):
        n, lvl = queue[qi]
        qi += 1
        out.append((n.val, lvl, lvl != current_level))
        current_level = lvl
        if n.left is not None:
            queue.append((n.left, lvl + 1))
        if n.right is not None:
            queue.append((n.right, lvl + 1))
    return out


def wire(values: list[int]) -> str:
    """Encode values as the harness reads them: a count, then the list."""
    return f"{len(values)}\n" + ",".join(str(x) for x in values)
