class PriorityQueue:
    priorities: list[int64]
    values: list[int64]
    used: list[bool]

    def __init__(self):
        self.priorities = []
        self.values = []
        self.used = []

    def push(self, priority: int64, value: int64):
        self.priorities.append(priority)
        self.values.append(value)
        self.used.append(False)

    def pop(self) -> int64:
        best = -1
        index = 0
        while index < len(self.values):
            if not self.used[index]:
                if best == -1 or self.priorities[index] < self.priorities[best]:
                    best = index
            index = index + 1
        if best == -1:
            return -1
        self.used[best] = True
        return self.values[best]

def main() -> int64:
    queue = PriorityQueue()
    queue.push(3, 30)
    queue.push(1, 10)
    queue.push(2, 20)
    return queue.pop() * 10000 + queue.pop() * 100 + queue.pop()
