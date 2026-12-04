def make_multiplier(factor: int64):
    def multiply(value: int64) -> int64:
        return value * factor
    return multiply

def main() -> int64:
    triple = make_multiplier(3)
    double = make_multiplier(2)
    return triple(4) + double(5)
