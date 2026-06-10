from time import time

def fibonacci(n: int64) -> int64:
    # if n < 0:
    #     raise ValueError("n 必须是非负整数")
    if n == 0:
        return 0
    if n == 1:
        return 1
    return fibonacci(n - 1) + fibonacci(n - 2)

def main() -> int64:
    t1 = time()
    res = fibonacci(37)
    t2 = time()
    print(res)
    print("执行时间", t2 - t1, "秒")
    return 0