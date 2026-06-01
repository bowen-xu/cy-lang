def main() -> int64:
    s = 0
    for i in range(0, 10):
        if i > 5:
            break
        s = s + i
    return s
