class Node:
    value: int64
    next: ref[Node]

    def __init__(self, value: int64):
        self.value = value
        self.next = None

def sum_list(head: ref[Node]) -> int64:
    current = head
    total = 0
    while current != None:
        total = total + current.value
        current = current.next
    return total

def main() -> int64:
    first = new Node(1)
    second = new Node(2)
    third = new Node(3)
    first.next = second
    second.next = third
    total = sum_list(first)
    del third
    del second
    del first
    return total
