destroyed: int64 = 0

class Resource:
    value: int64

    def __init__(self):
        self.value = 7

    def __del__(self):
        global destroyed
        destroyed = destroyed + 1

class Pool:
    item: ref[Resource]
    available: bool

    def __init__(self):
        self.item = new Resource()
        self.available = True

    def acquire(self) -> ref[Resource]:
        if self.available:
            self.available = False
            return self.item
        return None

    def release(self):
        self.available = True

    def close(self):
        del self.item

def main() -> int64:
    pool = Pool()
    first = pool.acquire()
    value = first.value
    pool.release()
    second = pool.acquire()
    value = value + second.value
    pool.close()
    if value == 14 and destroyed == 1:
        return 1
    return 0
