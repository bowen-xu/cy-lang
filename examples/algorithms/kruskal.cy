def find_root(parent: ref[list[int64]], node: int64) -> int64:
    root = node
    while parent()[root] != root:
        root = parent()[root]
    return root

def kruskal(sources: list[int64], targets: list[int64], weights: list[int64], size: int64) -> int64:
    parent: list[int64] = []
    node = 0
    while node < size:
        parent.append(node)
        node = node + 1
    total = 0
    selected = 0
    edge = 0
    while edge < len(weights):
        left = find_root(ref(parent), sources[edge])
        right = find_root(ref(parent), targets[edge])
        if left != right:
            parent[left] = right
            total = total + weights[edge]
            selected = selected + 1
        edge = edge + 1
    if selected != size - 1:
        return -1
    return total

def main() -> int64:
    sources: list[int64] = [0, 2, 1, 0, 1]
    targets: list[int64] = [1, 3, 2, 2, 3]
    weights: list[int64] = [1, 1, 2, 4, 5]
    return kruskal(sources, targets, weights, 4)
