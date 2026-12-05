def merge(left: list[int64], right: list[int64]) -> list[int64]:
    result: list[int64] = []
    left_index = 0
    right_index = 0
    while left_index < len(left) and right_index < len(right):
        if left[left_index] <= right[right_index]:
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

def merge_sort(values: list[int64]) -> list[int64]:
    if len(values) <= 1:
        return values
    middle = len(values) // 2
    left = merge_sort(values[0:middle])
    right = merge_sort(values[middle:len(values)])
    return merge(left, right)

def main() -> int64:
    values: list[int64] = [5, 1, 4, 2, 3]
    sorted_values = merge_sort(values)
    return sorted_values[0] * 10000 + sorted_values[1] * 1000 + sorted_values[2] * 100 + sorted_values[3] * 10 + sorted_values[4]
