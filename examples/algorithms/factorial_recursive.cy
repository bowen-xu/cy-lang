def factorial(n: int64) -> int64:
    if n <= 1:
        return 1
    return n * factorial(n - 1)

def main() -> int64:
    return factorial(6)
