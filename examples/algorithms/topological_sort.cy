def topological_count(graph: list[list[int64]], size: int64) -> int64:
    indegree: list[int64] = []
    queue: list[int64] = []
    node = 0
    while node < size:
        indegree.append(0)
        node = node + 1

    source = 0
    while source < size:
        target = 0
        while target < size:
            if graph[source][target] != 0:
                indegree[target] = indegree[target] + 1
            target = target + 1
        source = source + 1

    node = 0
    while node < size:
        if indegree[node] == 0:
            queue.append(node)
        node = node + 1

    head = 0
    processed = 0
    while head < len(queue):
        source = queue[head]
        head = head + 1
        processed = processed + 1
        target = 0
        while target < size:
            if graph[source][target] != 0:
                indegree[target] = indegree[target] - 1
                if indegree[target] == 0:
                    queue.append(target)
            target = target + 1
    return processed

def main() -> int64:
    graph: list[list[int64]] = [
        [0, 1, 1, 0],
        [0, 0, 0, 1],
        [0, 0, 0, 1],
        [0, 0, 0, 0]
    ]
    return topological_count(graph, 4)
