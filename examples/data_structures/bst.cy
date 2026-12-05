class Node:
    value: int64
    left: ref[Node]
    right: ref[Node]

    def __init__(self, value: int64):
        self.value = value
        self.left = None
        self.right = None

def contains(root: ref[Node], target: int64) -> bool:
    current = root
    while current != None:
        if current.value == target:
            return True
        if target < current.value:
            current = current.left
        else:
            current = current.right
    return False

def main() -> int64:
    root = new Node(4)
    left = new Node(2)
    right = new Node(6)
    root.left = left
    root.right = right
    found = contains(root, 6)
    missing = contains(root, 5)
    del right
    del left
    del root
    if found and not missing:
        return 1
    return 0
