def fibonacci(n: int64) -> int64:
    previous = 0
    current = 1
    index = 0
    while index < n:
        next_value = previous + current
        previous = current
        current = next_value
        index = index + 1
    return previous

def main() -> int64:
    return fibonacci(10)
