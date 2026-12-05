class Node:
    value: int64
    previous: ref[Node]
    next: ref[Node]

    def __init__(self, value: int64):
        self.value = value
        self.previous = None
        self.next = None

def main() -> int64:
    first = new Node(1)
    second = new Node(2)
    third = new Node(3)
    first.next = second
    second.previous = first
    second.next = third
    third.previous = second
    forward = first.value * 100 + first.next.value * 10 + first.next.next.value
    backward = third.value * 100 + third.previous.value * 10 + third.previous.previous.value
    del third
    del second
    del first
    return forward + backward
