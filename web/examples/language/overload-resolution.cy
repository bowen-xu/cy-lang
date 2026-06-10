@overload
from overload_import_a import imported_score

@overload
from overload_import_b import imported_score

@overload
def imported_score(value: bool) -> int64:
    return 70

@overload
def choose(value: int64) -> int64:
    return 1

@overload
def choose(value: int64) -> int64:
    return 2

@overload
def pick(value: int64) -> int64:
    return value + 1

@overload
def pick(value: bool) -> int64:
    return 10

def pick(value: float64) -> int64:
    return 20

@overload
def pick(value: int64) -> int64:
    return 30

class Box:
    @overload
    def score(self, value: int64) -> int64:
        return value + 1

    @overload
    def score(self, value: str) -> int64:
        return len(value)

    def score(self, value: bool) -> int64:
        return 7

    @overload
    def score(self, value: int64) -> int64:
        return value + 5

def main() -> int64:
    box = Box()
    latest_match = choose(0)
    module_float = pick(1.5)
    module_int = pick(4)
    method_bool = box.score(True)
    method_int = box.score(4)
    imported_text = imported_score("cy")
    imported_float = imported_score(1.5)
    imported_bool = imported_score(False)
    return latest_match + module_float + module_int + method_bool + method_int + imported_text + imported_float + imported_bool
