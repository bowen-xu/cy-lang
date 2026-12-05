class Inventory:
    def reserve(self, quantity: int64) -> int64:
        return quantity * 2

class Payment:
    def charge(self, amount: int64) -> int64:
        return amount + 5

class Checkout:
    inventory: Inventory
    payment: Payment

    def __init__(self):
        self.inventory = Inventory()
        self.payment = Payment()

    def purchase(self, quantity: int64) -> int64:
        cost = self.inventory.reserve(quantity)
        return self.payment.charge(cost)

def main() -> int64:
    checkout = Checkout()
    return checkout.purchase(4)
