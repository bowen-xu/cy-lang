def partition(values: ref[list[int64]], low: int64, high: int64) -> int64:
    pivot = values()[high]
    boundary = low
    index = low
    while index < high:
        if values()[index] <= pivot:
            temporary = values()[boundary]
            values()[boundary] = values()[index]
            values()[index] = temporary
            boundary = boundary + 1
        index = index + 1
    temporary = values()[boundary]
    values()[boundary] = values()[high]
    values()[high] = temporary
    return boundary

def quick_sort(values: ref[list[int64]], low: int64, high: int64):
    if low < high:
        pivot = partition(values, low, high)
        quick_sort(values, low, pivot - 1)
        quick_sort(values, pivot + 1, high)

def main() -> int64:
    empty: list[int64] = []
    values: list[int64] = [3, 1, 3, 2, 1]
    quick_sort(ref(empty), 0, len(empty) - 1)
    quick_sort(ref(values), 0, len(values) - 1)
    if len(empty) == 0 and values[0] == 1 and values[1] == 1 and values[2] == 2 and values[3] == 3 and values[4] == 3:
        return 1
    return 0
