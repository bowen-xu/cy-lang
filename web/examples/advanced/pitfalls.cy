def main() -> int64:
    values: list[int64] = []
    table: dict[str, int64] = {}
    maybe: optional[int64] = None

    values.append(42)
    table["answer"] = values[0]

    if isinstance(maybe, NoneType):
        maybe = table["answer"]

    if isinstance(maybe, int64):
        return maybe
    return 0
