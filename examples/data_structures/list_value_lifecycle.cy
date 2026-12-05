def make_values() -> list[int64]:
    values: list[int64] = [1, 2]
    return values

def main() -> int64:
    original = make_values()
    copy = original
    original.append(3)
    copy[0] = 9
    if len(original) == 3 and len(copy) == 2 and original[0] == 1 and copy[0] == 9:
        return 1
    return 0
