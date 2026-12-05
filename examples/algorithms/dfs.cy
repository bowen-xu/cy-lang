def depth_first_search(graph: list[list[int64]], visited: ref[list[bool]], node: int64) -> int64:
    visited()[node] = True
    count = 1
    neighbor = 0
    while neighbor < len(graph):
        if graph[node][neighbor] != 0 and visited()[neighbor] == False:
            count = count + depth_first_search(graph, visited, neighbor)
        neighbor = neighbor + 1
    return count

def main() -> int64:
    graph: list[list[int64]] = [
        [0, 1, 1, 0],
        [1, 0, 0, 1],
        [1, 0, 0, 1],
        [0, 1, 1, 0]
    ]
    visited: list[bool] = [False, False, False, False]
    return depth_first_search(graph, ref(visited), 0)
