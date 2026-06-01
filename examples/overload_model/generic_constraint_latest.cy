@overload
def pick[T](x: T) -> int64:
    return 1

@overload
def pick[T: int64](x: T) -> int64:
    return 2

@overload
def fallback[T](x: T) -> int64:
    return 10

@overload
def fallback[T: bool](x: T) -> int64:
    return 20

def use_int() -> int64:
    return pick(1)

def use_fallback() -> int64:
    return fallback(1)

def main() -> int64:
    return use_int() + use_fallback()
