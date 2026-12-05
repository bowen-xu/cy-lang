def modular_power(base: int64, exponent: int64, modulus: int64) -> int64:
    result = 1
    base = base % modulus
    while exponent > 0:
        if exponent % 2 == 1:
            result = result * base % modulus
        base = base * base % modulus
        exponent = exponent // 2
    return result

def main() -> int64:
    return modular_power(2, 10, 1000)
