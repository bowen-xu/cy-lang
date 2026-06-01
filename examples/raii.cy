class Tracked:
    def __init__(self):
        self.value = 0
        # In real implementation, this would allocate resources

    def __del__(self):
        # In real implementation, this would clean up resources
        self.value = 0

def main() -> int64:
    t = Tracked()
    t.value = 42
    x = t.value
    return x
