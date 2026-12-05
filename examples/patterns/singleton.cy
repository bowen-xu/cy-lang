class Service:
    value: int64

    def __init__(self):
        self.value = 0

shared: ref[Service] = None

def instance() -> ref[Service]:
    global shared
    if shared == None:
        shared = new Service()
    return shared

def shutdown():
    global shared
    del shared

def main() -> int64:
    first = instance()
    second = instance()
    first.value = 42
    result = second.value
    shutdown()
    return result
