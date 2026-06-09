def make_offset(base: int64):
    def apply(x: int64) -> int64:
        return x + base
    return apply

def main() -> int64:
    add_ten = make_offset(10)
    double = lambda (x: int64): x * 2
    return double(add_ten(11))
