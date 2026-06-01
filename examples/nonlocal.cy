def main() -> int64:
    x = 10
    def inner():
        nonlocal x
        x = x + 32
    inner()
    return x
