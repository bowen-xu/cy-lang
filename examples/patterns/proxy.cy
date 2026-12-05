class Service:
    @interface
    def request(self, value: int64) -> int64:
        return 0

class RealService(Service):
    def request(self, value: int64) -> int64:
        return value * 2

class AccessProxy(Service):
    service: vref[Service]
    allowed: bool

    def __init__(self, service: vref[Service], allowed: bool):
        self.service = service
        self.allowed = allowed

    def request(self, value: int64) -> int64:
        if self.allowed:
            return self.service.request(value)
        return 0

def main() -> int64:
    service = RealService()
    allowed = AccessProxy(vref[Service](service), True)
    denied = AccessProxy(vref[Service](service), False)
    return allowed.request(12) + denied.request(12)
