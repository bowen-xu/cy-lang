def foo(x: int64, y: float64 = 1.0) -> int64:
    return 1

@overload
def foo(x: int64) -> int64:
    return 2

@overload
def foo(x: int64, y: int64 = 3) -> int64:
    return 3

def main() -> int64:
    return foo(1)
