class Counter:
    value: int64

    def __init__(self, value: int64):
        self.value = value

class IncrementCommand:
    counter: ref[Counter]
    amount: int64

    def __init__(self, counter: ref[Counter], amount: int64):
        self.counter = counter
        self.amount = amount

    def execute(self):
        self.counter().value = self.counter().value + self.amount

    def undo(self):
        self.counter().value = self.counter().value - self.amount

def main() -> int64:
    counter = Counter(10)
    command = IncrementCommand(ref(counter), 5)
    command.execute()
    command.undo()
    return counter.value
