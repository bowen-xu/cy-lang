def main() -> int64:
    x = 0
    y = 1
    i = 0
    while i < 10:
        tmp = x + y
        x = y
        y = tmp
        i = i + 1
    return x
