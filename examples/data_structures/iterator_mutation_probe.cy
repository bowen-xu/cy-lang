def main() -> int64:
    values: list[int64] = [1, 2]
    iterator = iter(values)
    count = 0
    total = 0
    for value in iterator:
        count = count + 1
        total = total + value
        if count == 1:
            values.append(3)
        if count >= 5:
            break
    return count * 100 + total
