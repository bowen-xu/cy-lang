def sift_down(values: ref[list[int64]], start: int64, end: int64):
    root = start
    while root * 2 + 1 <= end:
        child = root * 2 + 1
        if child + 1 <= end and values()[child] < values()[child + 1]:
            child = child + 1
        if values()[root] >= values()[child]:
            return
        temporary = values()[root]
        values()[root] = values()[child]
        values()[child] = temporary
        root = child

def heap_sort(values: ref[list[int64]]):
    start = len(values()) // 2 - 1
    while start >= 0:
        sift_down(values, start, len(values()) - 1)
        start = start - 1
    end = len(values()) - 1
    while end > 0:
        temporary = values()[0]
        values()[0] = values()[end]
        values()[end] = temporary
        end = end - 1
        sift_down(values, 0, end)

def main() -> int64:
    values: list[int64] = [5, 1, 4, 2, 3]
    heap_sort(ref(values))
    return values[0] * 10000 + values[1] * 1000 + values[2] * 100 + values[3] * 10 + values[4]
