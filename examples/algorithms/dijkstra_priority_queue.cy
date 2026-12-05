class PriorityQueue:
    distances: list[int64]
    nodes: list[int64]
    used: list[bool]

    def __init__(self):
        self.distances = []
        self.nodes = []
        self.used = []

    def push(self, distance: int64, node: int64):
        self.distances.append(distance)
        self.nodes.append(node)
        self.used.append(False)

    def pop(self) -> int64, int64:
        best = -1
        index = 0
        while index < len(self.nodes):
            if not self.used[index]:
                if best == -1 or self.distances[index] < self.distances[best]:
                    best = index
            index = index + 1
        if best == -1:
            return -1, -1
        self.used[best] = True
        return self.distances[best], self.nodes[best]

def shortest_path(graph: list[list[int64]], source: int64, target: int64) -> int64:
    distance: list[int64] = [999, 999, 999, 999]
    distance[source] = 0
    queue = PriorityQueue()
    queue.push(0, source)
    while True:
        current_distance, node = queue.pop()
        if node == -1:
            return -1
        if current_distance == distance[node]:
            if node == target:
                return current_distance
            neighbor = 0
            while neighbor < len(graph):
                weight = graph[node][neighbor]
                if weight != 0 and current_distance + weight < distance[neighbor]:
                    distance[neighbor] = current_distance + weight
                    queue.push(distance[neighbor], neighbor)
                neighbor = neighbor + 1

def main() -> int64:
    graph: list[list[int64]] = [[0, 4, 1, 0], [0, 0, 0, 1], [0, 2, 0, 5], [0, 0, 0, 0]]
    return shortest_path(graph, 0, 3)
