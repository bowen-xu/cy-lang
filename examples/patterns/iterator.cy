class CounterIterator:
    current: int64
    limit: int64

    def __init__(self, limit: int64):
        self.current = 0
        self.limit = limit

    def __iter__(self) -> ref[CounterIterator]:
        return ref(self)

    def __next__(self) -> int64:
        if self.current >= self.limit:
            raise StopIteration
        self.current = self.current + 1
        return self.current

def main() -> int64:
    values = CounterIterator(4)
    total = 0
    for value in values:
        total = total + value
    return total
