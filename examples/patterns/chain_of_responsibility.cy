class Handler:
    @interface
    def handle(self, value: int64) -> int64:
        return 0

class FinalHandler(Handler):
    def handle(self, value: int64) -> int64:
        return value * 2

class PositiveHandler(Handler):
    next_handler: vref[Handler]

    def __init__(self, next_handler: vref[Handler]):
        self.next_handler = next_handler

    def handle(self, value: int64) -> int64:
        if value < 0:
            return -1
        return self.next_handler.handle(value)

class LimitHandler(Handler):
    next_handler: vref[Handler]

    def __init__(self, next_handler: vref[Handler]):
        self.next_handler = next_handler

    def handle(self, value: int64) -> int64:
        if value > 10:
            return -2
        return self.next_handler.handle(value)

def main() -> int64:
    final = FinalHandler()
    positive = PositiveHandler(vref[Handler](final))
    limit = LimitHandler(vref[Handler](positive))
    return limit.handle(5) + limit.handle(-1) + limit.handle(11)
