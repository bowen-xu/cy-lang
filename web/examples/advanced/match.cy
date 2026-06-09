class Point:
    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

def classify(value: variant[int64, str]) -> int64:
    match value:
        case int64 as number:
            return number
        case str as text:
            return len(text)
    return 0

def locate(point: Point) -> int64:
    match point:
        case Point(x: 20, y as y):
            return y
        case Point(x as x, y as y):
            return x + y
    return 0

def main() -> int64:
    pair = (1, (2, 3))
    total = 0

    match pair:
        case (int64 as head, (int64 as left, int64 as right)):
            total = total + head + left + right

    total = total + classify(30)
    total = total + classify("cy")
    total = total + locate(Point(20, 4))
    return total
