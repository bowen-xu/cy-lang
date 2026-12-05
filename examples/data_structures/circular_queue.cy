class CircularQueue:
    items: list[int64]
    head: int64
    tail: int64
    size: int64

    def __init__(self):
        self.items = [0, 0, 0]
        self.head = 0
        self.tail = 0
        self.size = 0

    def enqueue(self, value: int64):
        self.items[self.tail] = value
        self.tail = (self.tail + 1) % len(self.items)
        self.size = self.size + 1

    def dequeue(self) -> int64:
        value = self.items[self.head]
        self.head = (self.head + 1) % len(self.items)
        self.size = self.size - 1
        return value

def main() -> int64:
    queue = CircularQueue()
    queue.enqueue(1)
    queue.enqueue(2)
    queue.enqueue(3)
    first = queue.dequeue()
    queue.enqueue(4)
    return first * 1000 + queue.dequeue() * 100 + queue.dequeue() * 10 + queue.dequeue()
