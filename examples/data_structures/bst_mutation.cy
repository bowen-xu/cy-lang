class Node:
    value: int64
    left: ref[Node]
    right: ref[Node]

    def __init__(self, value: int64):
        self.value = value
        self.left = None
        self.right = None

def insert(root: ref[Node], value: int64) -> ref[Node]:
    if root == None:
        return new Node(value)
    if value < root.value:
        root.left = insert(root.left, value)
    elif value > root.value:
        root.right = insert(root.right, value)
    return root

def contains(root: ref[Node], value: int64) -> bool:
    current = root
    while current != None:
        if value == current.value:
            return True
        if value < current.value:
            current = current.left
        else:
            current = current.right
    return False

def remove(root: ref[Node], value: int64) -> ref[Node]:
    if root == None:
        return None
    if value < root.value:
        root.left = remove(root.left, value)
    elif value > root.value:
        root.right = remove(root.right, value)
    else:
        if root.left == None:
            replacement = root.right
            del root
            return replacement
        if root.right == None:
            replacement = root.left
            del root
            return replacement
        successor = root.right
        while successor.left != None:
            successor = successor.left
        root.value = successor.value
        root.right = remove(root.right, successor.value)
    return root

def destroy(root: ref[Node]):
    if root != None:
        destroy(root.left)
        destroy(root.right)
        del root

def main() -> int64:
    root: ref[Node] = None
    root = insert(root, 4)
    root = insert(root, 2)
    root = insert(root, 6)
    root = insert(root, 1)
    root = insert(root, 3)
    root = remove(root, 2)
    valid = contains(root, 1) and not contains(root, 2) and contains(root, 3)
    destroy(root)
    if valid:
        return 1
    return 0
