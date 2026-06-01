from import_base import mix

@overload
def mix(x: str) -> int64:
    return 20

def main() -> int64:
    return mix(1.0) + mix("a")
