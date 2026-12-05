def with_tax(pricer, tax: int64):
    def taxed(value: int64) -> int64:
        return pricer(value) + tax
    return taxed

def with_discount(pricer, discount: int64):
    def discounted(value: int64) -> int64:
        return pricer(value) - discount
    return discounted

def base_price(value: int64) -> int64:
    if value < 0:
        raise ValueError("negative price")
    return value * 2

def main() -> int64:
    taxed = with_tax(base_price, 5)
    priced = with_discount(taxed, 2)
    result = priced(10)
    try:
        invalid = priced(-1)
        return invalid
    except ValueError:
        return result
