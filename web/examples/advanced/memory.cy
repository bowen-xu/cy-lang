class Box:
    value: int64

    def __init__(self, value: int64):
        self.value = value

def main() -> int64:
    pointer = new Box(42)
    value = pointer().value
    del pointer
    return value
