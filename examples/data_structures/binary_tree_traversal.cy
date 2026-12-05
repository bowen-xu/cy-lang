class BinaryTree:
    values: list[int64]
    left: list[int64]
    right: list[int64]

    def __init__(self):
        self.values = [4, 2, 6, 1, 3]
        self.left = [1, 3, -1, -1, -1]
        self.right = [2, 4, -1, -1, -1]

    def inorder_sum(self, node: int64) -> int64:
        if node == -1:
            return 0
        return self.inorder_sum(self.left[node]) + self.values[node] + self.inorder_sum(self.right[node])

def main() -> int64:
    tree = BinaryTree()
    return tree.inorder_sum(0)
