class Snapshot:
    values: list[int64]

    def __init__(self, values: list[int64]):
        self.values = values

    def total(self) -> int64:
        result = 0
        for value in self.values:
            result = result + value
        return result

def main() -> int64:
    source: list[int64] = [1, 2]
    snapshot = Snapshot(source)
    source.append(3)
    return snapshot.total() * 10 + len(source)
