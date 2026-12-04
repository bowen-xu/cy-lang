class Logger:
    @interface
    def cost(self) -> int64:
        return 0

class ConsoleLogger(Logger):
    def cost(self) -> int64:
        return 5

class NullLogger(Logger):
    def cost(self) -> int64:
        return 0

def run(logger: vref[Logger]) -> int64:
    return 100 - logger.cost()

def main() -> int64:
    console = ConsoleLogger()
    empty = NullLogger()
    return run(vref[Logger](console)) + run(vref[Logger](empty))
