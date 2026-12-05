def can_make(values: list[int64], index: int64, remaining: int64) -> bool:
    if remaining == 0:
        return True
    if index == len(values) or remaining < 0:
        return False
    if can_make(values, index + 1, remaining - values[index]):
        return True
    return can_make(values, index + 1, remaining)

def main() -> int64:
    values: list[int64] = [3, 34, 4, 12, 5, 2]
    if can_make(values, 0, 9):
        return 1
    return 0
