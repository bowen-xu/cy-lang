def greet(name: str = "Cy"):
    print("hello", name)

def main() -> int64:
    greet()
    greet("user")
    print("a", "b", "c", sep="-", end="\n")
    return 0
