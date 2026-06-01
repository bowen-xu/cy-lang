def main() -> int64:
    x = 0
    try:
        raise
        x = 42
    catch Exception:
        x = 99
    return x
