def main() -> int64:
    total = 0

    for i in range(1, 6):
        total = total + i

    n = 3
    while n > 0:
        print("count", n)
        n = n - 1

    return total
