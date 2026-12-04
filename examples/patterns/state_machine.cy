class TrafficLight:
    state: int64

    def __init__(self):
        self.state = 0

    def tick(self):
        self.state = (self.state + 1) % 3

    def is_green(self) -> bool:
        return self.state == 1

def main() -> int64:
    light = TrafficLight()
    light.tick()
    if light.is_green():
        return 1
    return 0
