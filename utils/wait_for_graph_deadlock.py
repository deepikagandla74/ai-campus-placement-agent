"""Wait-for graph builder and deadlock-cycle detector."""
from __future__ import annotations

from typing import Dict, List, Set


def has_wait_for_cycle(edges: Dict[str, List[str]]) -> bool:
    visiting: Set[str] = set()
    visited: Set[str] = set()

    def _dfs(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for nxt in edges.get(node, []):
            if _dfs(nxt):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    return any(_dfs(n) for n in edges if n not in visited)
