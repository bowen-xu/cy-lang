class Stage:
    @interface
    def process(self, value: int64) -> int64:
        return value

class AddStage(Stage):
    def process(self, value: int64) -> int64:
        return value + 3

class MultiplyStage(Stage):
    def process(self, value: int64) -> int64:
        return value * 2

class Pipeline:
    first: vref[Stage]
    second: vref[Stage]

    def __init__(self, first: vref[Stage], second: vref[Stage]):
        self.first = first
        self.second = second

    def run(self, value: int64) -> int64:
        return self.second.process(self.first.process(value))

def main() -> int64:
    add = AddStage()
    multiply = MultiplyStage()
    pipeline = Pipeline(vref[Stage](add), vref[Stage](multiply))
    return pipeline.run(4)
