class Base:
    def __init__(self):
        pass

    @overload
    def value(self, x: int64) -> int64:
        return 1

class Child(Base):
    def __init__(self):
        pass

    @overload
    def value(self, x: int64, y: int64 = 1) -> int64:
        return 2

def main() -> int64:
    c = Child()
    return c.value(1)
