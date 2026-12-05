def depth_first_count(graph: list[list[int64]], start: int64) -> int64:
    stack: list[int64] = [0, 0, 0, 0]
    seen: list[bool] = [False, False, False, False]
    size = 1
    stack[0] = start
    seen[start] = True
    count = 0
    while size > 0:
        size = size - 1
        node = stack[size]
        count = count + 1
        neighbor = 0
        while neighbor < len(graph):
            if graph[node][neighbor] != 0 and seen[neighbor] == False:
                seen[neighbor] = True
                stack[size] = neighbor
                size = size + 1
            neighbor = neighbor + 1
    return count

def main() -> int64:
    graph: list[list[int64]] = [[0, 1, 1, 0], [1, 0, 0, 1], [1, 0, 0, 1], [0, 1, 1, 0]]
    return depth_first_count(graph, 0)
