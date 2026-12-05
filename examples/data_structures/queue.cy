class Queue:
    items: list[int64]
    head: int64
    tail: int64

    def __init__(self):
        self.items = [0, 0, 0, 0]
        self.head = 0
        self.tail = 0

    def enqueue(self, value: int64):
        self.items[self.tail] = value
        self.tail = self.tail + 1

    def dequeue(self) -> int64:
        value = self.items[self.head]
        self.head = self.head + 1
        return value

def main() -> int64:
    queue = Queue()
    queue.enqueue(3)
    queue.enqueue(7)
    return queue.dequeue() * 10 + queue.dequeue()
