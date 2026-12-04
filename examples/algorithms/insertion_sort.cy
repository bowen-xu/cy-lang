def insertion_sort(xs: list[int64]):
    index = 1
    while index < len(xs):
        current = xs[index]
        position = index - 1
        while position >= 0 and xs[position] > current:
            xs[position + 1] = xs[position]
            position = position - 1
        xs[position + 1] = current
        index = index + 1

def main() -> int64:
    values: list[int64] = [5, 2, 4, 1, 3]
    insertion_sort(values)
    return values[0] * 10000 + values[1] * 1000 + values[2] * 100 + values[3] * 10 + values[4]
