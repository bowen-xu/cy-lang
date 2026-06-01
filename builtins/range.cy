# Cy built-in range class
# Implements Python-compatible range with Iterator protocol.
# Uses @overload for multiple constructor signatures.
#
# Usage:
#   for i in range(10):        # 0..9
#   for i in range(0, 10):     # 0..9
#   for i in range(0, 10, 2):  # 0,2,4,6,8

class range_iterator:
    def __init__(self, start: int64, stop: int64, step: int64):
        self.current = start
        self.stop = stop
        self.step = step

    def __iter__(self) -> range_iterator:
        return self

    def __next__(self) -> int64:
        if self.step > 0:
            if self.current >= self.stop:
                raise StopIteration
        else:
            if self.current <= self.stop:
                raise StopIteration
        result = self.current
        self.current = self.current + self.step
        return result


class range:
    @overload
    def __init__(self, stop: int64):
        self.start = 0
        self.stop = stop
        self.step = 1

    @overload
    def __init__(self, start: int64, stop: int64, step: int64 = 1):
        self.start = start
        self.stop = stop
        self.step = step

    def __iter__(self) -> range_iterator:
        return range_iterator(self.start, self.stop, self.step)
