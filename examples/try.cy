def main() -> int64:
    x = 0
    try:
        raise ValueError
        x = 42
    except Exception:
        x = 99
    return x
