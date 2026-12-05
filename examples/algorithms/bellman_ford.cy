def shortest_distance(graph: list[list[int64]], source: int64, target: int64) -> int64:
    size = len(graph)
    distance: list[int64] = []
    index = 0
    while index < size:
        distance.append(999)
        index = index + 1
    distance[source] = 0

    pass_index = 0
    while pass_index < size - 1:
        source_node = 0
        while source_node < size:
            target_node = 0
            while target_node < size:
                weight = graph[source_node][target_node]
                if weight != 0 and distance[source_node] != 999:
                    candidate = distance[source_node] + weight
                    if candidate < distance[target_node]:
                        distance[target_node] = candidate
                target_node = target_node + 1
            source_node = source_node + 1
        pass_index = pass_index + 1

    source_node = 0
    while source_node < size:
        target_node = 0
        while target_node < size:
            weight = graph[source_node][target_node]
            if weight != 0 and distance[source_node] != 999:
                if distance[source_node] + weight < distance[target_node]:
                    return -1
            target_node = target_node + 1
        source_node = source_node + 1
    return distance[target]

def main() -> int64:
    graph: list[list[int64]] = [
        [0, 4, 5, 0],
        [0, 0, -2, 0],
        [0, 0, 0, 3],
        [0, 0, 0, 0]
    ]
    return shortest_distance(graph, 0, 3)
