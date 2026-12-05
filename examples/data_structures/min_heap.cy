class MinHeap:
    items: list[int64]
    size: int64

    def __init__(self):
        self.items = [0, 0, 0, 0, 0]
        self.size = 0

    def push(self, value: int64):
        index = self.size
        self.items[index] = value
        self.size = self.size + 1
        while index > 0:
            parent = (index - 1) // 2
            if self.items[parent] <= self.items[index]:
                return
            temporary = self.items[parent]
            self.items[parent] = self.items[index]
            self.items[index] = temporary
            index = parent

    def pop(self) -> int64:
        result = self.items[0]
        self.size = self.size - 1
        self.items[0] = self.items[self.size]
        index = 0
        while index * 2 + 1 < self.size:
            child = index * 2 + 1
            if child + 1 < self.size and self.items[child + 1] < self.items[child]:
                child = child + 1
            if self.items[index] <= self.items[child]:
                return result
            temporary = self.items[index]
            self.items[index] = self.items[child]
            self.items[child] = temporary
            index = child
        return result

def main() -> int64:
    heap = MinHeap()
    heap.push(5)
    heap.push(2)
    heap.push(4)
    heap.push(1)
    return heap.pop() * 1000 + heap.pop() * 100 + heap.pop() * 10 + heap.pop()
