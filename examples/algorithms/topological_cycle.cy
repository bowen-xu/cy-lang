from topological_sort import topological_count

def main() -> int64:
    cycle: list[list[int64]] = [[0, 1, 0], [0, 0, 1], [1, 0, 0]]
    if topological_count(cycle, 3) < 3:
        return 1
    return 0
