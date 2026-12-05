class LruCache:
    keys: list[int64]
    values: list[int64]
    last_used: list[int64]
    clock: int64

    def __init__(self):
        self.keys = [-1, -1]
        self.values = [0, 0]
        self.last_used = [0, 0]
        self.clock = 0

    def get(self, key: int64) -> int64:
        index = 0
        while index < 2:
            if self.keys[index] == key:
                self.clock = self.clock + 1
                self.last_used[index] = self.clock
                return self.values[index]
            index = index + 1
        return -1

    def put(self, key: int64, value: int64):
        slot = 0
        if self.keys[1] == key or self.last_used[1] < self.last_used[0]:
            slot = 1
        if self.keys[0] == key:
            slot = 0
        self.clock = self.clock + 1
        self.keys[slot] = key
        self.values[slot] = value
        self.last_used[slot] = self.clock

def main() -> int64:
    cache = LruCache()
    cache.put(1, 10)
    cache.put(2, 20)
    first = cache.get(1)
    cache.put(3, 30)
    if first == 10 and cache.get(2) == -1 and cache.get(3) == 30:
        return 1
    return 0
