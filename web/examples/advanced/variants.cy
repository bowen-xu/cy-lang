def score(value: optional[int64] = None) -> int64:
    if isinstance(value, NoneType):
        return 5
    if isinstance(value, int64):
        return value
    return 0

def same_numeric_kind(value: int64 | float64) -> int64:
    if isinstance(value, int64):
        return 10
    return 20

def main() -> int64:
    values: array[int64 | float64, 2] = array[int64 | float64, 2]([1, 2.5])
    total = 0

    if isinstance(values[0], int64):
        total = total + values[0]
    if isinstance(values[1], float64):
        total = total + 4

    total = total + score(22)
    total = total + score()
    total = total + same_numeric_kind(7)

    return total
