class Observer:
    @interface
    def update(self, value: int64) -> NoneType:
        pass

class TotalObserver(Observer):
    total: int64

    def __init__(self):
        self.total = 0

    def update(self, value: int64) -> NoneType:
        self.total = self.total + value

class Subject:
    observers: list[vref[Observer]]

    def __init__(self):
        self.observers = []

    def subscribe(self, observer: vref[Observer]):
        self.observers.append(observer)

    def notify(self, value: int64):
        for observer in self.observers:
            observer.update(value)

def main() -> int64:
    first = TotalObserver()
    second = TotalObserver()
    subject = Subject()
    subject.subscribe(vref[Observer](first))
    subject.subscribe(vref[Observer](second))
    subject.notify(3)
    subject.notify(4)
    return first.total * 10 + second.total
