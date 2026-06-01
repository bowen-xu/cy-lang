class Point:
    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

def main() -> int64:
    p = Point(3, 4)
    if hasattr(p, "x"):
        print(1)
    else:
        print(0)
    return 0
