class Deque:
    items: list[int64]
    head: int64
    size: int64

    def __init__(self):
        self.items = [0, 0, 0, 0]
        self.head = 0
        self.size = 0

    def push_front(self, value: int64):
        self.head = (self.head + len(self.items) - 1) % len(self.items)
        self.items[self.head] = value
        self.size = self.size + 1

    def push_back(self, value: int64):
        index = (self.head + self.size) % len(self.items)
        self.items[index] = value
        self.size = self.size + 1

    def pop_front(self) -> int64:
        value = self.items[self.head]
        self.head = (self.head + 1) % len(self.items)
        self.size = self.size - 1
        return value

    def pop_back(self) -> int64:
        index = (self.head + self.size - 1) % len(self.items)
        value = self.items[index]
        self.size = self.size - 1
        return value

def main() -> int64:
    values = Deque()
    values.push_back(2)
    values.push_front(1)
    values.push_back(3)
    return values.pop_front() * 100 + values.pop_back() * 10 + values.pop_front()
