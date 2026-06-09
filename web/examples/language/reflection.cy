class Base:
    def __init__(self):
        pass

class Child(Base):
    def __init__(self):
        pass

def main() -> int64:
    child = Child()
    left = 1
    right = 2
    amount = 0

    if isinstance(child, Base):
        amount = amount + 10
    if type(left) == type(right):
        amount = amount + 20
    if hasattr(child, "__init__"):
        amount = amount + 12

    return amount
