class TaxPolicy:
    @interface
    def tax(self, price: int64) -> int64:
        return 0

class FixedTax(TaxPolicy):
    def tax(self, price: int64) -> int64:
        return 5

class Checkout:
    policy: vref[TaxPolicy]

    def __init__(self, policy: vref[TaxPolicy]):
        self.policy = policy

    def total(self, price: int64) -> int64:
        return price + self.policy.tax(price)

def main() -> int64:
    policy = FixedTax()
    checkout = Checkout(vref[TaxPolicy](policy))
    return checkout.total(40)
