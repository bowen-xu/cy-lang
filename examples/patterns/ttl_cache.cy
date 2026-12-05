class TtlCache:
    key: int64
    value: int64
    expires_at: int64
    present: bool

    def __init__(self):
        self.key = 0
        self.value = 0
        self.expires_at = 0
        self.present = False

    def put(self, key: int64, value: int64, now: int64, ttl: int64):
        self.key = key
        self.value = value
        self.expires_at = now + ttl
        self.present = True

    def get(self, key: int64, now: int64) -> int64:
        if self.present and self.key == key and now < self.expires_at:
            return self.value
        return -1

def main() -> int64:
    cache = TtlCache()
    cache.put(7, 42, 100, 5)
    if cache.get(7, 104) == 42 and cache.get(7, 105) == -1:
        return 1
    return 0
