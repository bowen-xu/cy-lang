class Point:
    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

def main() -> int64:
    p = Point(3, 4)
    return p.x + p.y
