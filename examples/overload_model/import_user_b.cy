from import_base import mix

@overload
def mix(x: bool) -> int64:
    return 30

def main() -> int64:
    return mix(1.0) + mix(True)
