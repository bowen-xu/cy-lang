@overload
from import_overload_a import foo, boo
@overload
from import_overload_b import foo, boo

@overload
def foo(x: bool) -> int64:
    return 30

def main() -> int64:
    return foo("x") + foo(1.0) + foo(True) + boo(1) + boo(False)
