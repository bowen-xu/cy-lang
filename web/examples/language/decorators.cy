@overload
def size(value: int64) -> int64:
    return value

@overload
def size(value: str) -> int64:
    return len(value)

class Math:
    @staticmethod
    def twice(value: int64) -> int64:
        return value * 2

def main() -> int64:
    return size(20) + size("cy") + Math.twice(10)
