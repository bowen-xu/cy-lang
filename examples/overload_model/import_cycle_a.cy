import import_cycle_b
from import_cycle_b import f_ov

@overload
def f_ov(x: bool) -> int64:
    y = f_ov(1)
    return y + 100

def fa() -> int64:
    return 1

def use_b() -> int64:
    return import_cycle_b.fb()

def main() -> int64:
    return use_b() + f_ov(True)
