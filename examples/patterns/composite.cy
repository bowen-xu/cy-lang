class Component:
    @interface
    def total(self) -> int64:
        return 0

class Leaf(Component):
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def total(self) -> int64:
        return self.value

class Pair(Component):
    left: vref[Component]
    right: vref[Component]

    def __init__(self, left: vref[Component], right: vref[Component]):
        self.left = left
        self.right = right

    def total(self) -> int64:
        return self.left.total() + self.right.total()

def main() -> int64:
    first = Leaf(3)
    second = Leaf(4)
    third = Leaf(5)
    pair = Pair(vref[Component](first), vref[Component](second))
    root = Pair(vref[Component](pair), vref[Component](third))
    return root.total()
