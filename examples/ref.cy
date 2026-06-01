def increment(x: ref[int64]):
    x() = x() + 1

def main() -> int64:
    a = 41
    r = ref(a)
    increment(r)
    return a
