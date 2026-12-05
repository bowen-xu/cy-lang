def shortest_path(graph: list[list[int64]], source: int64, target: int64) -> int64:
    size = len(graph)
    distances: list[int64] = []
    used: list[bool] = []
    index = 0
    while index < size:
        distances.append(999)
        used.append(False)
        index = index + 1
    distances[source] = 0

    step = 0
    while step < size:
        current = -1
        candidate = 999
        index = 0
        while index < size:
            if not used[index] and distances[index] < candidate:
                candidate = distances[index]
                current = index
            index = index + 1
        if current == -1:
            return -1
        used[current] = True

        neighbor = 0
        while neighbor < size:
            weight = graph[current][neighbor]
            if weight != 0 and distances[current] + weight < distances[neighbor]:
                distances[neighbor] = distances[current] + weight
            neighbor = neighbor + 1
        step = step + 1
    return distances[target]

def main() -> int64:
    graph: list[list[int64]] = [
        [0, 4, 1, 0],
        [0, 0, 0, 1],
        [0, 2, 0, 5],
        [0, 0, 0, 0]
    ]
    return shortest_path(graph, 0, 3)
