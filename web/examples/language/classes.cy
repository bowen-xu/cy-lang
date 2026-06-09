class Counter:
    value: int64

    def __init__(self, start: int64):
        self.value = start

    def inc(self):
        self.value = self.value + 1

def main() -> int64:
    counter = Counter(41)
    counter.inc()
    return counter.value
