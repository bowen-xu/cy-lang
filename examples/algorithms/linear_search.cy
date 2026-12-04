def linear_search(values: list[int64], target: int64) -> int64:
    index = 0
    while index < len(values):
        if values[index] == target:
            return index
        index = index + 1
    return -1

def main() -> int64:
    values: list[int64] = [8, 13, 21, 34]
    return linear_search(values, 21)
