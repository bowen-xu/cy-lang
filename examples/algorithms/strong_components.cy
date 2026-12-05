def visit(graph: list[list[int64]], seen: ref[list[bool]], order: ref[list[int64]], node: int64):
    seen()[node] = True
    neighbor = 0
    while neighbor < len(graph):
        if graph[node][neighbor] != 0 and seen()[neighbor] == False:
            visit(graph, seen, order, neighbor)
        neighbor = neighbor + 1
    order().append(node)

def visit_transpose(graph: list[list[int64]], seen: ref[list[bool]], node: int64):
    seen()[node] = True
    neighbor = 0
    while neighbor < len(graph):
        if graph[neighbor][node] != 0 and seen()[neighbor] == False:
            visit_transpose(graph, seen, neighbor)
        neighbor = neighbor + 1

def component_count(graph: list[list[int64]]) -> int64:
    seen: list[bool] = [False, False, False, False, False]
    order: list[int64] = []
    node = 0
    while node < len(graph):
        if seen[node] == False:
            visit(graph, ref(seen), ref(order), node)
        node = node + 1
    seen = [False, False, False, False, False]
    index = len(order) - 1
    count = 0
    while index >= 0:
        node = order[index]
        if seen[node] == False:
            visit_transpose(graph, ref(seen), node)
            count = count + 1
        index = index - 1
    return count

def main() -> int64:
    graph: list[list[int64]] = [
        [0, 1, 0, 0, 0],
        [0, 0, 1, 0, 0],
        [1, 0, 0, 1, 0],
        [0, 0, 0, 0, 1],
        [0, 0, 0, 1, 0]
    ]
    return component_count(graph)
