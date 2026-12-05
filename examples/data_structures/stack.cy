class Stack:
    items: list[int64]
    size: int64

    def __init__(self):
        self.items = [0, 0, 0, 0]
        self.size = 0

    def push(self, value: int64):
        self.items[self.size] = value
        self.size = self.size + 1

    def pop(self) -> int64:
        self.size = self.size - 1
        return self.items[self.size]

def main() -> int64:
    stack = Stack()
    stack.push(3)
    stack.push(7)
    return stack.pop() * 10 + stack.pop()
