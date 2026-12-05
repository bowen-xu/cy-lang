def prime_factors(value: int64) -> list[int64]:
    factors: list[int64] = []
    factor = 2
    while factor * factor <= value:
        while value % factor == 0:
            factors.append(factor)
            value = value // factor
        factor = factor + 1
    if value > 1:
        factors.append(value)
    return factors

def main() -> int64:
    factors = prime_factors(84)
    return factors[0] * 1000 + factors[1] * 100 + factors[2] * 10 + factors[3]
