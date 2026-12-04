def binary_search(xs: list[int64], target: int64) -> int64:
    left = 0
    right = len(xs) - 1
    while left <= right:
        middle = (left + right) // 2
        value = xs[middle]
        if value == target:
            return middle
        if value < target:
            left = middle + 1
        else:
            right = middle - 1
    return -1

def main() -> int64:
    values: list[int64] = [1, 3, 5, 7, 9, 11]
    return binary_search(values, 7)
