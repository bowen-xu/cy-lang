from merge_sort import merge_sort

def main() -> int64:
    empty: list[int64] = []
    duplicates: list[int64] = [3, 1, 3, 2, 1]
    sorted_empty = merge_sort(empty)
    sorted_values = merge_sort(duplicates)
    if len(sorted_empty) != 0 or len(sorted_values) != 5:
        return 0
    if sorted_values[0] == 1 and sorted_values[1] == 1 and sorted_values[2] == 2 and sorted_values[3] == 3 and sorted_values[4] == 3:
        return 1
    return 0
