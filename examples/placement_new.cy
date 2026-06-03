class Box:
    def __init__(self, value: int64):
        self.value = value


def main() -> int64:
    p: ref[Box] = new Box(1)
    q: ref[Box] = new (p) Box(7)
    values: ref[array[int64, 3]] = new array[int64, 3]([1, 2, 3])
    again: ref[array[int64, 3]] = new (values) array[int64, 3]([4, 5, 6])
    result = p.value + q.value + values()[0] + again()[1] + values()[2]
    del values
    del p
    return result
