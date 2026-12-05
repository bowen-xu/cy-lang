def merge(left: list[tuple[int64, int64]], right: list[tuple[int64, int64]]) -> list[tuple[int64, int64]]:
    result: list[tuple[int64, int64]] = []
    left_index = 0
    right_index = 0
    while left_index < len(left) and right_index < len(right):
        if left[left_index][0] <= right[right_index][0]:
            result.append(left[left_index])
            left_index = left_index + 1
        else:
            result.append(right[right_index])
            right_index = right_index + 1
    while left_index < len(left):
        result.append(left[left_index])
        left_index = left_index + 1
    while right_index < len(right):
        result.append(right[right_index])
        right_index = right_index + 1
    return result

def main() -> int64:
    left: list[tuple[int64, int64]] = [(1, 10), (2, 20)]
    right: list[tuple[int64, int64]] = [(1, 11), (2, 21)]
    result = merge(left, right)
    if result[0][1] == 10 and result[1][1] == 11 and result[2][1] == 20 and result[3][1] == 21:
        return 1
    return 0
