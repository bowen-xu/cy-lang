class Style:
    @interface
    def weight(self) -> int64:
        return 0

class BoldStyle(Style):
    def weight(self) -> int64:
        return 3

class Glyph:
    style: vref[Style]
    code: int64

    def __init__(self, style: vref[Style], code: int64):
        self.style = style
        self.code = code

    def score(self) -> int64:
        return self.style.weight() + self.code

def main() -> int64:
    shared_style = BoldStyle()
    first = Glyph(vref[Style](shared_style), 1)
    second = Glyph(vref[Style](shared_style), 2)
    return first.score() + second.score()
