def partition(values: list[int64], low: int64, high: int64) -> int64:
    pivot = values[high]
    boundary = low
    index = low
    while index < high:
        if values[index] <= pivot:
            temporary = values[boundary]
            values[boundary] = values[index]
            values[index] = temporary
            boundary = boundary + 1
        index = index + 1
    temporary = values[boundary]
    values[boundary] = values[high]
    values[high] = temporary
    return boundary

def quick_sort_range(values: list[int64], low: int64, high: int64):
    if low < high:
        pivot = partition(values, low, high)
        quick_sort_range(values, low, pivot - 1)
        quick_sort_range(values, pivot + 1, high)

def main() -> int64:
    values: list[int64] = [5, 1, 4, 2, 3]
    quick_sort_range(values, 0, len(values) - 1)
    return values[0] * 10000 + values[1] * 1000 + values[2] * 100 + values[3] * 10 + values[4]
