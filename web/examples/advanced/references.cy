def bump(x: ref[int64]):
    x() = x() + 1

def main() -> int64:
    value = 41
    bump(ref(value))
    return value
