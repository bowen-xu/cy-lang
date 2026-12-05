class Node:
    value: int64
    height: int64
    left: ref[Node]
    right: ref[Node]

    def __init__(self, value: int64):
        self.value = value
        self.height = 1
        self.left = None
        self.right = None

def height(node: ref[Node]) -> int64:
    if node == None:
        return 0
    return node.height

def update_height(node: ref[Node]):
    left_height = height(node.left)
    right_height = height(node.right)
    if left_height > right_height:
        node.height = left_height + 1
    else:
        node.height = right_height + 1

def rotate_right(root: ref[Node]) -> ref[Node]:
    new_root = root.left
    middle = new_root.right
    new_root.right = root
    root.left = middle
    update_height(root)
    update_height(new_root)
    return new_root

def rotate_left(root: ref[Node]) -> ref[Node]:
    new_root = root.right
    middle = new_root.left
    new_root.left = root
    root.right = middle
    update_height(root)
    update_height(new_root)
    return new_root

def insert(root: ref[Node], value: int64) -> ref[Node]:
    if root == None:
        return new Node(value)
    if value < root.value:
        root.left = insert(root.left, value)
    elif value > root.value:
        root.right = insert(root.right, value)
    else:
        return root
    update_height(root)
    balance = height(root.left) - height(root.right)
    if balance > 1:
        if value > root.left.value:
            root.left = rotate_left(root.left)
        return rotate_right(root)
    if balance < -1:
        if value < root.right.value:
            root.right = rotate_right(root.right)
        return rotate_left(root)
    return root

def destroy(root: ref[Node]):
    if root != None:
        destroy(root.left)
        destroy(root.right)
        del root

def main() -> int64:
    root: ref[Node] = None
    root = insert(root, 3)
    root = insert(root, 2)
    root = insert(root, 1)
    result = root.value * 100 + root.left.value * 10 + root.right.value
    destroy(root)
    return result
