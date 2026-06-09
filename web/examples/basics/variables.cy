def main() -> int64:
    count: int64 = 40
    step = 2
    ok: bool = count + step == 42
    name: str = "Cy"

    if ok:
        print(name, count + step)

    return count + step
