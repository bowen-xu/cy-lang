def generate(values: list[int64], used: ref[list[bool]], current: ref[list[int64]], results: ref[list[int64]], depth: int64):
    if depth == len(values):
        results().append(current()[0] * 100 + current()[1] * 10 + current()[2])
        return
    index = 0
    while index < len(values):
        if used()[index] == False:
            used()[index] = True
            current()[depth] = values[index]
            generate(values, used, current, results, depth + 1)
            used()[index] = False
        index = index + 1

def main() -> int64:
    values: list[int64] = [1, 2, 3]
    used: list[bool] = [False, False, False]
    current: list[int64] = [0, 0, 0]
    results: list[int64] = []
    generate(values, ref(used), ref(current), ref(results), 0)
    total = 0
    for value in results:
        total = total + value
    return len(results) * 10000 + total
