destroyed: int64 = 0

class Tracked:
    def __init__(self):
        pass

    def __del__(self):
        global destroyed
        destroyed = destroyed + 1

def fail_with_local():
    value = Tracked()
    raise ValueError("expected")

def main() -> int64:
    try:
        fail_with_local()
    except ValueError:
        return destroyed
    return 0
