destroyed: int64 = 0

class Node:
    value: int64
    next: ref[Node]

    def __init__(self, value: int64):
        self.value = value
        self.next = None

    def __del__(self):
        global destroyed
        destroyed = destroyed + 1

def make_node(value: int64) -> ref[Node]:
    return new Node(value)

def main() -> int64:
    first = make_node(1)
    second = make_node(2)
    first.next = second
    alias = first
    alias.value = 3
    value = first.value + first.next.value
    del second
    del first
    if value == 5 and destroyed == 2:
        return 1
    return 0
