from time import time

def fibonacci(n: int64) -> int64:
    if n < 0:
        raise ValueError("n must be a non-negative integer")
    if n == 0:
        return 0
    if n == 1:
        return 1
    return fibonacci(n - 1) + fibonacci(n - 2)

def main() -> int64:
    t1 = time()
    res = fibonacci(40)
    t2 = time()
    print(res)
    print("execution time:", t2 - t1, "seconds")
    return 0