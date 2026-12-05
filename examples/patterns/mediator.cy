class Mediator:
    @interface
    def notify(self, sender: int64) -> int64:
        return 0

class DialogMediator(Mediator):
    def notify(self, sender: int64) -> int64:
        if sender == 1:
            return 10
        return 20

class Button:
    mediator: vref[Mediator]
    sender: int64

    def __init__(self, mediator: vref[Mediator], sender: int64):
        self.mediator = mediator
        self.sender = sender

    def click(self) -> int64:
        return self.mediator.notify(self.sender)

def main() -> int64:
    mediator = DialogMediator()
    first = Button(vref[Mediator](mediator), 1)
    second = Button(vref[Mediator](mediator), 2)
    return first.click() + second.click()
