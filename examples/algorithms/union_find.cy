class DisjointSet:
    parent: list[int64]
    rank: list[int64]

    def __init__(self, size: int64):
        self.parent = []
        self.rank = []
        index = 0
        while index < size:
            self.parent.append(index)
            self.rank.append(0)
            index = index + 1

    def find(self, value: int64) -> int64:
        root = value
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[value] != value:
            next_value = self.parent[value]
            self.parent[value] = root
            value = next_value
        return root

    def join(self, left: int64, right: int64):
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root == right_root:
            return
        if self.rank[left_root] < self.rank[right_root]:
            self.parent[left_root] = right_root
        elif self.rank[left_root] > self.rank[right_root]:
            self.parent[right_root] = left_root
        else:
            self.parent[right_root] = left_root
            self.rank[left_root] = self.rank[left_root] + 1

def main() -> int64:
    sets = DisjointSet(5)
    sets.join(0, 1)
    sets.join(1, 2)
    sets.join(3, 4)
    same_first_group = sets.find(0) == sets.find(2)
    separate_groups = sets.find(0) != sets.find(3)
    if same_first_group and separate_groups:
        return 1
    return 0
