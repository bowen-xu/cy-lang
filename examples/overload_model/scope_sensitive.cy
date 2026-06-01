@overload
def pick(x: bool) -> int64:
    return 10

@overload
def pick(x: float64) -> int64:
    return 20

def before_overwrite() -> int64:
    return pick(1.0)

def pick(x: float64) -> int64:
    return 30

def after_overwrite() -> int64:
    return pick(1.0)

@overload
def pick(x: int64) -> int64:
    return 40

def after_new_overload() -> int64:
    return pick(1)

@overload
def scoped(x: int64) -> int64:
    return 100

def nested_scope() -> int64:
    def scoped(x: float64) -> int64:
        return 200

    return scoped(1.0)

def main() -> int64:
    return before_overwrite() + after_overwrite() + after_new_overload() + nested_scope()
