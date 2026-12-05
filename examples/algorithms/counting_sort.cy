def counting_sort(values: list[int64], maximum: int64) -> list[int64]:
    counts: list[int64] = []
    value = 0
    while value <= maximum:
        counts.append(0)
        value = value + 1
    for item in values:
        counts[item] = counts[item] + 1

    result: list[int64] = []
    value = 0
    while value <= maximum:
        while counts[value] > 0:
            result.append(value)
            counts[value] = counts[value] - 1
        value = value + 1
    return result

def main() -> int64:
    values: list[int64] = [4, 1, 3, 2, 1]
    sorted_values = counting_sort(values, 4)
    return sorted_values[0] * 10000 + sorted_values[1] * 1000 + sorted_values[2] * 100 + sorted_values[3] * 10 + sorted_values[4]
