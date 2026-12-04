def count_primes(limit: int64) -> int64:
    flags: list[bool] = []
    index = 0
    while index <= limit:
        flags.append(True)
        index = index + 1
    flags[0] = False
    flags[1] = False

    factor = 2
    while factor * factor <= limit:
        if flags[factor]:
            multiple = factor * factor
            while multiple <= limit:
                flags[multiple] = False
                multiple = multiple + factor
        factor = factor + 1

    count = 0
    for value in range(0, limit + 1):
        if flags[value]:
            count = count + 1
    return count

def main() -> int64:
    return count_primes(30)
