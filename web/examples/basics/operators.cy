def main() -> int64:
    a = 17
    b = 5

    print(a + b)
    print(a - b)
    print(a * b)
    print(a // b)
    print(a % b)

    if a > b and b != 0:
        return a // b
    return 0
