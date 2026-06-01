import import_cycle_a
from import_cycle_a import f_ov

@overload
def f_ov(x: int64) -> int64:
    return 10

def fb() -> int64:
    return import_cycle_a.fa()
