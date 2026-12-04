class Shape:
    @interface
    def accept(self, visitor: vref[ShapeVisitor]) -> int64:
        return 0

class ShapeVisitor:
    @interface
    def visit_circle(self, radius: int64) -> int64:
        return 0

    @interface
    def visit_square(self, side: int64) -> int64:
        return 0

class Circle(Shape):
    radius: int64

    def __init__(self, radius: int64):
        self.radius = radius

    def accept(self, visitor: vref[ShapeVisitor]) -> int64:
        return visitor.visit_circle(self.radius)

class Square(Shape):
    side: int64

    def __init__(self, side: int64):
        self.side = side

    def accept(self, visitor: vref[ShapeVisitor]) -> int64:
        return visitor.visit_square(self.side)

class AreaVisitor(ShapeVisitor):
    def visit_circle(self, radius: int64) -> int64:
        return radius * radius

    def visit_square(self, side: int64) -> int64:
        return side * side

def main() -> int64:
    visitor = AreaVisitor()
    circle = Circle(3)
    square = Square(4)
    return circle.accept(vref[ShapeVisitor](visitor)) + square.accept(vref[ShapeVisitor](visitor))
