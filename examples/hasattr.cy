def main() -> int64:
    x = 42
    if hasattr(x, "real"):
        print("has real")
        return 1
    print("no real")
    return 0
