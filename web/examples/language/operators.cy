class Vec:
    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

    def __add__(self, other: Vec) -> Vec:
        return Vec(self.x + other.x, self.y + other.y)

    def __eq__(self, other: Vec) -> bool:
        return self.x == other.x and self.y == other.y

def main() -> int64:
    left = Vec(10, 20)
    right = Vec(3, 9)
    total = left + right

    if total == Vec(13, 29):
        return total.x + total.y
    return 0
