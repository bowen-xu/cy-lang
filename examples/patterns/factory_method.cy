class Product:
    @interface
    def score(self) -> int64:
        return 0

class Button(Product):
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def score(self) -> int64:
        return self.value

class Creator:
    @interface
    def create(self) -> vref[Product]: ...

class ButtonCreator(Creator):
    product: Button

    def __init__(self):
        self.product = Button(42)

    def create(self) -> vref[Product]:
        return vref[Product](self.product)

def use_creator(creator: vref[Creator]) -> int64:
    product = creator.create()
    return product.score()

def main() -> int64:
    creator = ButtonCreator()
    return use_creator(vref[Creator](creator))
