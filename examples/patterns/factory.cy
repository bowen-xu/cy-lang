class Circle:
    radius: int64

    def __init__(self, radius: int64):
        self.radius = radius

    def area_twice(self) -> int64:
        return self.radius * self.radius * 2

class Square:
    side: int64

    def __init__(self, side: int64):
        self.side = side

    def area_twice(self) -> int64:
        return self.side * self.side * 2

def make_area(kind: int64, size: int64) -> int64:
    if kind == 0:
        circle = Circle(size)
        return circle.area_twice()
    square = Square(size)
    return square.area_twice()

def main() -> int64:
    return make_area(0, 3) + make_area(1, 4)
