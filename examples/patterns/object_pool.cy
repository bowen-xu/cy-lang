class ObjectPool:
    used: list[bool]

    def __init__(self):
        self.used = [False, False, False]

    def acquire(self) -> int64:
        index = 0
        while index < len(self.used):
            if not self.used[index]:
                self.used[index] = True
                return index
            index = index + 1
        return -1

    def release(self, index: int64):
        self.used[index] = False

def main() -> int64:
    pool = ObjectPool()
    first = pool.acquire()
    second = pool.acquire()
    pool.release(first)
    reused = pool.acquire()
    return first * 100 + second * 10 + reused
