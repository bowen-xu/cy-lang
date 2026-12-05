def cross(xs: list[int64], ys: list[int64], a: int64, b: int64, c: int64) -> int64:
    return (xs[b] - xs[a]) * (ys[c] - ys[a]) - (ys[b] - ys[a]) * (xs[c] - xs[a])

def hull_size(xs: list[int64], ys: list[int64]) -> int64:
    hull: list[int64] = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    size = 0
    index = 0
    while index < len(xs):
        while size >= 2 and cross(xs, ys, hull[size - 2], hull[size - 1], index) <= 0:
            size = size - 1
        hull[size] = index
        size = size + 1
        index = index + 1
    lower_size = size
    index = len(xs) - 2
    while index >= 0:
        while size > lower_size and cross(xs, ys, hull[size - 2], hull[size - 1], index) <= 0:
            size = size - 1
        hull[size] = index
        size = size + 1
        index = index - 1
    return size - 1

def main() -> int64:
    xs: list[int64] = [0, 0, 1, 2, 2]
    ys: list[int64] = [0, 2, 1, 0, 2]
    return hull_size(xs, ys)
