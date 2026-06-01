def choose(x: int64) -> int64:
    return 10

@overload
from import_order_base import choose

@overload
def choose(x: bool) -> int64:
    return 30

def main() -> int64:
    return choose(1) + choose(True)
