def shortest_paths(distance: ref[list[list[int64]]], size: int64):
    middle = 0
    while middle < size:
        source = 0
        while source < size:
            target = 0
            while target < size:
                through_middle = distance()[source][middle] + distance()[middle][target]
                if through_middle < distance()[source][target]:
                    distance()[source][target] = through_middle
                target = target + 1
            source = source + 1
        middle = middle + 1

def main() -> int64:
    distances: list[list[int64]] = [
        [0, 3, 10],
        [3, 0, 1],
        [10, 1, 0]
    ]
    shortest_paths(ref(distances), 3)
    return distances[0][2]
