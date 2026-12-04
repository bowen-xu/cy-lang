class CelsiusSensor:
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def read_celsius(self) -> int64:
        return self.value

class FahrenheitAdapter:
    sensor: CelsiusSensor

    def __init__(self, sensor: CelsiusSensor):
        self.sensor = sensor

    def read_fahrenheit(self) -> int64:
        return self.sensor.read_celsius() * 9 // 5 + 32

def main() -> int64:
    sensor = CelsiusSensor(20)
    adapted = FahrenheitAdapter(sensor)
    return adapted.read_fahrenheit()
