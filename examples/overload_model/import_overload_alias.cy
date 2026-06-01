@overload
from import_overload_a import foo as aliased_foo

@overload
def aliased_foo(x: bool) -> int64:
    return 30

def main() -> int64:
    return aliased_foo("x") + aliased_foo(True)
