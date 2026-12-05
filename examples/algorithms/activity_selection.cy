def select_activities(starts: list[int64], finishes: list[int64]) -> int64:
    selected = 0
    last_finish = -1
    index = 0
    while index < len(starts):
        if starts[index] >= last_finish:
            selected = selected + 1
            last_finish = finishes[index]
        index = index + 1
    return selected

def main() -> int64:
    starts: list[int64] = [1, 3, 0, 5, 8, 5]
    finishes: list[int64] = [2, 4, 6, 7, 9, 9]
    return select_activities(starts, finishes)
