class Service:
    @interface
    def compute(self, value: int64) -> int64:
        return 0

class CountingService(Service):
    calls: int64

    def __init__(self):
        self.calls = 0

    def compute(self, value: int64) -> int64:
        self.calls = self.calls + 1
        return value * 2

class CachingProxy(Service):
    service: vref[Service]
    cached_key: int64
    cached_value: int64
    present: bool

    def __init__(self, service: vref[Service]):
        self.service = service
        self.cached_key = 0
        self.cached_value = 0
        self.present = False

    def compute(self, value: int64) -> int64:
        if self.present and self.cached_key == value:
            return self.cached_value
        self.cached_key = value
        self.cached_value = self.service.compute(value)
        self.present = True
        return self.cached_value

def main() -> int64:
    service = CountingService()
    proxy = CachingProxy(vref[Service](service))
    first = proxy.compute(7)
    second = proxy.compute(7)
    if first == 14 and second == 14 and service.calls == 1:
        return 1
    return 0
