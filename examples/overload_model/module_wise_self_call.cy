@overload
def chain(x: bool) -> int64:
    return chain(1)

@overload
def chain(x: int64) -> int64:
    return 7

def after_module_scan() -> int64:
    return chain(True)

def main() -> int64:
    return after_module_scan()
