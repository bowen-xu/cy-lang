def main() -> int64:
    x = 10
    def inner() -> int64:
        nonlocal x
        x = x + 32
        return x
    inner()
    return x
