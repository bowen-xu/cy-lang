def add_score(value: int64) -> int64:
    return value + 10

def double_score(value: int64) -> int64:
    return value * 2

def apply(strategy, value: int64) -> int64:
    return strategy(value)

def main() -> int64:
    first = apply(add_score, 5)
    second = apply(double_score, 7)
    return first + second
