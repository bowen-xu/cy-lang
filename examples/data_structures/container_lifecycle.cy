destroyed: int64 = 0

class Container:
    values: list[int64]

    def __init__(self, values: list[int64]):
        self.values = values

    def __del__(self):
        global destroyed
        destroyed = destroyed + 1

def make_container() -> Container:
    values: list[int64] = [1, 2]
    return Container(values)

def exercise() -> int64:
    original = make_container()
    copy = original
    original.values.append(3)
    copy.values[0] = 9
    if len(original.values) == 3 and len(copy.values) == 2 and original.values[0] == 1 and copy.values[0] == 9:
        return 1
    return 0

def main() -> int64:
    valid = exercise()
    if valid == 1 and destroyed == 2:
        return 1
    return 0
