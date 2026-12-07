def choose(x: int64, y: int64 = 1) -> int64:
    return 20

class Box:
    @overload
    def value(self, x: bool) -> int64:
        return 1

    @overload
    def value(self, x: int64) -> int64:
        return 2

    def identity[T](self, x: T) -> T:
        return x
