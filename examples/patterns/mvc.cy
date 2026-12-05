class CounterModel:
    value: int64

    def __init__(self):
        self.value = 0

class CounterView:
    @interface
    def render(self, value: int64) -> int64:
        return value

class NumericView(CounterView):
    def render(self, value: int64) -> int64:
        return value * 10

class CounterController:
    model: CounterModel
    view: vref[CounterView]

    def __init__(self, view: vref[CounterView]):
        self.model = CounterModel()
        self.view = view

    def increment(self):
        self.model.value = self.model.value + 1

    def display(self) -> int64:
        return self.view.render(self.model.value)

def main() -> int64:
    view = NumericView()
    controller = CounterController(vref[CounterView](view))
    controller.increment()
    controller.increment()
    return controller.display()
