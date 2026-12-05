class Expression:
    @interface
    def evaluate(self) -> int64:
        return 0

class Literal(Expression):
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def evaluate(self) -> int64:
        return self.value

class Add(Expression):
    left: vref[Expression]
    right: vref[Expression]

    def __init__(self, left: vref[Expression], right: vref[Expression]):
        self.left = left
        self.right = right

    def evaluate(self) -> int64:
        return self.left.evaluate() + self.right.evaluate()

def main() -> int64:
    one = Literal(1)
    two = Literal(2)
    three = Literal(3)
    inner = Add(vref[Expression](one), vref[Expression](two))
    expression = Add(vref[Expression](inner), vref[Expression](three))
    return expression.evaluate()
