class Graph:
    adjacency: list[list[int64]]

    def __init__(self):
        self.adjacency = [[], [], []]

    def add_edge(self, source: int64, target: int64):
        self.adjacency[source].append(target)

    def degree(self, node: int64) -> int64:
        return len(self.adjacency[node])

def main() -> int64:
    graph = Graph()
    graph.add_edge(0, 1)
    graph.add_edge(0, 2)
    graph.add_edge(1, 2)
    return graph.degree(0) * 10 + graph.degree(1)
