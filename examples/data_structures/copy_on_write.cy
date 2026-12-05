class Buffer:
    values: list[int64]
    owners: int64

    def __init__(self, values: list[int64]):
        self.values = values
        self.owners = 1

class CowList:
    buffer: ref[Buffer]

    def __init__(self, buffer: ref[Buffer]):
        self.buffer = buffer

    def clone(self) -> CowList:
        self.buffer.owners = self.buffer.owners + 1
        return CowList(self.buffer)

    def set_value(self, index: int64, value: int64):
        if self.buffer.owners > 1:
            old = self.buffer
            old.owners = old.owners - 1
            self.buffer = new Buffer(old.values)
        self.buffer.values[index] = value

    def get(self, index: int64) -> int64:
        return self.buffer.values[index]

    def close(self):
        self.buffer.owners = self.buffer.owners - 1
        if self.buffer.owners == 0:
            del self.buffer

def main() -> int64:
    values: list[int64] = [1, 2]
    buffer = new Buffer(values)
    original = CowList(buffer)
    copy = original.clone()
    copy.set_value(0, 9)
    result = original.get(0) * 10 + copy.get(0)
    copy.close()
    original.close()
    return result
