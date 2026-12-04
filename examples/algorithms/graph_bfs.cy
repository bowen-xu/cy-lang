def shortest_hops(graph: list[list[int64]], start: int64, target: int64) -> int64:
    size = len(graph)
    distance: list[int64] = []
    queue: list[int64] = []
    index = 0
    while index < size:
        distance.append(-1)
        index = index + 1
    distance[start] = 0
    queue.append(start)
    head = 0

    while head < len(queue):
        current = queue[head]
        if current == target:
            return distance[current]
        neighbor = 0
        while neighbor < size:
            if graph[current][neighbor] != 0 and distance[neighbor] == -1:
                distance[neighbor] = distance[current] + 1
                queue.append(neighbor)
            neighbor = neighbor + 1
        head = head + 1
    return -1

def main() -> int64:
    graph: list[list[int64]] = [
        [0, 1, 1, 0],
        [1, 0, 0, 1],
        [1, 0, 0, 1],
        [0, 1, 1, 0]
    ]
    return shortest_hops(graph, 0, 3)
