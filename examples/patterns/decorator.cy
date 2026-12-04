def with_tax(pricer, tax: int64):
    def taxed(value: int64) -> int64:
        return pricer(value) + tax
    return taxed

def base_price(value: int64) -> int64:
    return value * 2

def main() -> int64:
    priced = with_tax(base_price, 3)
    return priced(10)
