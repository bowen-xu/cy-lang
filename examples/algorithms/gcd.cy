def gcd(a: int64, b: int64) -> int64:
    while b != 0:
        remainder = a % b
        a = b
        b = remainder
    return a

def main() -> int64:
    return gcd(84, 30)
