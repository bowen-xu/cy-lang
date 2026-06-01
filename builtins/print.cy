# Cy built-in print function

def print(*values, sep: str = " ", end: str = "\n") -> None:
    for v in values:
        s = v.__str__()
        _print(s)
        _print(sep)
    _print(end)
