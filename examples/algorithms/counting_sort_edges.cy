from counting_sort import counting_sort

def main() -> int64:
    empty: list[int64] = []
    values: list[int64] = [4, 0, 4, 0]
    sorted_empty = counting_sort(empty, 4)
    sorted_values = counting_sort(values, 4)
    if len(sorted_empty) != 0 or len(sorted_values) != 4:
        return 0
    if sorted_values[0] == 0 and sorted_values[1] == 0 and sorted_values[2] == 4 and sorted_values[3] == 4:
        return 1
    return 0
