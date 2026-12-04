class Renderable:
    @interface
    def render_score(self) -> int64:
        return 0

class Button(Renderable):
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def render_score(self) -> int64:
        return self.value + 1

class Label(Renderable):
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def render_score(self) -> int64:
        return self.value + 2

def render(item: vref[Renderable]) -> int64:
    return item.render_score()

def main() -> int64:
    button = Button(10)
    label = Label(20)
    return render(vref[Renderable](button)) + render(vref[Renderable](label))
