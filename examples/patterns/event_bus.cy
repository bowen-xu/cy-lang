class Listener:
    @interface
    def on_event(self, event: int64) -> NoneType:
        pass

class SumListener(Listener):
    total: int64

    def __init__(self):
        self.total = 0

    def on_event(self, event: int64) -> NoneType:
        self.total = self.total + event

class EventBus:
    listeners: list[vref[Listener]]

    def __init__(self):
        self.listeners = []

    def subscribe(self, listener: vref[Listener]):
        self.listeners.append(listener)

    def publish(self, event: int64):
        for listener in self.listeners:
            listener.on_event(event)

def main() -> int64:
    listener = SumListener()
    bus = EventBus()
    bus.subscribe(vref[Listener](listener))
    bus.publish(2)
    bus.publish(5)
    return listener.total
