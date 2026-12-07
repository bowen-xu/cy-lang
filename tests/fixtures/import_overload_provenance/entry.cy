from dependency import Box

def choose(x: int64) -> int64:
    return 10

@overload
from dependency import choose

@overload
def choose(x: bool) -> int64:
    return 10

def main() -> int64:
    box = Box()
    return choose(1) + choose(True) + box.identity(9) + box.value(True) + box.value(1)
