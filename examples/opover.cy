class Vec:
    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

    def __add__(self, other: Vec) -> Vec:
        return Vec(self.x + other.x, self.y + other.y)

def main() -> int64:
    a = Vec(1, 2)
    b = Vec(3, 4)
    c = a + b
    return c.x + c.y
