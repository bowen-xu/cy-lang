def prefix_sum(values: list[int64]) -> list[int64]:
    result: list[int64] = []
    total = 0
    for value in values:
        total = total + value
        result.append(total)
    return result

def main() -> int64:
    values: list[int64] = [2, 4, 6, 8]
    sums = prefix_sum(values)
    return sums[0] * 1000 + sums[1] * 100 + sums[2] * 10 + sums[3]
