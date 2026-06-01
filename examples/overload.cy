@overload
def pick(x: bool) -> int64:
    return 1

@overload
def pick(x: float64) -> int64:
    return 2

def main() -> int64:
    a = pick(True)
    b = pick(1.0)
    print(a, b)
    return a + b
