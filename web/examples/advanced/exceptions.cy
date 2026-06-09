def checked_div(a: int64, b: int64) -> int64:
    if b == 0:
        raise ValueError("divide by zero")
    return a // b

def main() -> int64:
    try:
        return checked_div(42, 0)
    except ValueError as err:
        print(err.message)
        return 0
