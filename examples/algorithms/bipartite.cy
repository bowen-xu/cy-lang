def is_bipartite(graph: list[list[int64]]) -> bool:
    size = len(graph)
    colors: list[int64] = []
    queue: list[int64] = []
    node = 0
    while node < size:
        colors.append(-1)
        node = node + 1

    start = 0
    while start < size:
        if colors[start] == -1:
            colors[start] = 0
            queue.append(start)
            head = 0
            while head < len(queue):
                current = queue[head]
                head = head + 1
                neighbor = 0
                while neighbor < size:
                    if graph[current][neighbor] != 0:
                        if colors[neighbor] == -1:
                            colors[neighbor] = 1 - colors[current]
                            queue.append(neighbor)
                        elif colors[neighbor] == colors[current]:
                            return False
                    neighbor = neighbor + 1
        start = start + 1
    return True

def main() -> int64:
    graph: list[list[int64]] = [
        [0, 1, 0, 1],
        [1, 0, 1, 0],
        [0, 1, 0, 1],
        [1, 0, 1, 0]
    ]
    if is_bipartite(graph):
        return 1
    return 0
