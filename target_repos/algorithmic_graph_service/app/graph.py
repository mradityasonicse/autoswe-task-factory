from typing import Dict, List, Set, Tuple, Optional
import heapq

class GraphService:
    def __init__(self):
        self.adj_list: Dict[str, List[Tuple[str, float]]] = {}

    def add_node(self, node: str) -> None:
        if node not in self.adj_list:
            self.adj_list[node] = []

    def add_edge(self, u: str, v: str, weight: float = 1.0) -> None:
        self.add_node(u)
        self.add_node(v)
        self.adj_list[u].append((v, weight))

    def shortest_path(self, start: str, target: str) -> Optional[float]:
        if start not in self.adj_list or target not in self.adj_list:
            return None
        if start == target:
            return 0.0

        pq: List[Tuple[float, str]] = [(0.0, start)]
        distances: Dict[str, float] = {start: 0.0}

        while pq:
            curr_dist, u = heapq.heappop(pq)
            if curr_dist > distances.get(u, float('inf')):
                continue
            if u == target:
                return curr_dist

            for neighbor, weight in self.adj_list.get(u, []):
                new_dist = curr_dist + weight
                if new_dist < distances.get(neighbor, float('inf')):
                    distances[neighbor] = new_dist
                    heapq.heappush(pq, (new_dist, neighbor))

        return None

    def has_cycle(self) -> bool:
        visited: Set[str] = set()
        rec_stack: Set[str] = set()

        def dfs(node: str) -> bool:
            visited.add(node)
            rec_stack.add(node)
            for neighbor, _ in self.adj_list.get(node, []):
                if neighbor not in visited:
                    if dfs(neighbor):
                        return True
                elif neighbor in rec_stack:
                    return True
            rec_stack.remove(node)
            return False

        for n in self.adj_list:
            if n not in visited:
                if dfs(n):
                    return True
        return False
