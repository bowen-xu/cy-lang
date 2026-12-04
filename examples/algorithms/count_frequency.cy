def frequency(values: list[int64]) -> dict[int64, int64]:
    counts: dict[int64, int64] = {}
    for value in values:
        if value in counts:
            counts[value] = counts[value] + 1
        else:
            counts[value] = 1
    return counts

def main() -> int64:
    values: list[int64] = [2, 3, 2, 4, 3, 2]
    counts = frequency(values)
    return counts[2] * 100 + counts[3] * 10 + counts[4]
