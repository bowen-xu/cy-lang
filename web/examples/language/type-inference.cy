def twice(value):
    return value * 2

def add(a, b):
    return a + b

def numeric_score(value: int64 | float64) -> int64:
    if isinstance(value, int64):
        return value
    return 1

def main() -> int64:
    count = 21
    doubled = twice(count)

    label = add("Cy", " Lang")
    label_len = len(label)

    numbers: list[int64] = []
    numbers.append(doubled)
    numbers.append(label_len)

    explicit_total: int64 = numbers[0] + numbers[1]

    stored: int64 | str = explicit_total
    if explicit_total > 45:
        stored = "large"

    result = numeric_score(3.5)
    if isinstance(stored, int64):
        result = result + stored
    if isinstance(stored, str):
        result = result + len(stored)

    return result
