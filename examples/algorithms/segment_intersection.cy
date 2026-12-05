class Point:
    x: int64
    y: int64

    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

def orientation(a: Point, b: Point, c: Point) -> int64:
    return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)

def between(a: int64, b: int64, value: int64) -> bool:
    return (a <= value and value <= b) or (b <= value and value <= a)

def on_segment(a: Point, b: Point, point: Point) -> bool:
    return between(a.x, b.x, point.x) and between(a.y, b.y, point.y)

def intersects(a: Point, b: Point, c: Point, d: Point) -> bool:
    first = orientation(a, b, c)
    second = orientation(a, b, d)
    third = orientation(c, d, a)
    fourth = orientation(c, d, b)
    if ((first > 0 and second < 0) or (first < 0 and second > 0)) and ((third > 0 and fourth < 0) or (third < 0 and fourth > 0)):
        return True
    if first == 0 and on_segment(a, b, c):
        return True
    if second == 0 and on_segment(a, b, d):
        return True
    if third == 0 and on_segment(c, d, a):
        return True
    if fourth == 0 and on_segment(c, d, b):
        return True
    return False

def main() -> int64:
    a = Point(0, 0)
    b = Point(4, 4)
    c = Point(0, 4)
    d = Point(4, 0)
    if intersects(a, b, c, d):
        return 1
    return 0
