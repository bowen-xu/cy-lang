def minimum_spanning_tree(graph: list[list[int64]]) -> int64:
    size = len(graph)
    included: list[bool] = []
    cheapest: list[int64] = []
    index = 0
    while index < size:
        included.append(False)
        cheapest.append(999)
        index = index + 1
    cheapest[0] = 0

    total = 0
    count = 0
    while count < size:
        current = -1
        weight = 999
        index = 0
        while index < size:
            if not included[index] and cheapest[index] < weight:
                current = index
                weight = cheapest[index]
            index = index + 1
        if current == -1:
            return -1
        included[current] = True
        total = total + weight
        neighbor = 0
        while neighbor < size:
            edge = graph[current][neighbor]
            if edge != 0 and not included[neighbor] and edge < cheapest[neighbor]:
                cheapest[neighbor] = edge
            neighbor = neighbor + 1
        count = count + 1
    return total

def main() -> int64:
    graph: list[list[int64]] = [
        [0, 1, 4, 0],
        [1, 0, 2, 5],
        [4, 2, 0, 1],
        [0, 5, 1, 0]
    ]
    return minimum_spanning_tree(graph)
