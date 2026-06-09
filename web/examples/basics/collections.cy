def main() -> int64:
    values: list[int64] = [1, 2, 3]
    values.append(4)

    pair: tuple[int64, str] = (7, "seven")
    table: dict[str, int64] = {"cy": 10, "lang": 20}
    seen: set[int64] = {1, 2, 2}
    fixed: array[int64, 3] = array[int64, 3]([5, 6, 7])

    total = len(values) + pair[0] + table["cy"] + len(seen) + fixed[2]

    if 4 in values:
        total = total + 10
    if "lang" in table:
        total = total + 20
    if 3 not in seen:
        total = total + 30

    print("collection total", total)
    return total
