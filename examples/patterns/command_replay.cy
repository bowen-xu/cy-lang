from command import Counter, IncrementCommand

def main() -> int64:
    counter = Counter(10)
    command = IncrementCommand(ref(counter), 5)
    command.execute()
    command.undo()
    command.execute()
    return counter.value
