class Node:
    weight: int64
    symbol: int64
    left: ref[Node]
    right: ref[Node]

    def __init__(self, weight: int64, symbol: int64, left: ref[Node], right: ref[Node]):
        self.weight = weight
        self.symbol = symbol
        self.left = left
        self.right = right

def weighted_depth(node: ref[Node], depth: int64) -> int64:
    if node.left == None and node.right == None:
        return node.weight * depth
    return weighted_depth(node.left, depth + 1) + weighted_depth(node.right, depth + 1)

def destroy(node: ref[Node]):
    if node != None:
        destroy(node.left)
        destroy(node.right)
        del node

def collect_codes(node: ref[Node], code: int64, depth: int64, codes: ref[list[int64]], lengths: ref[list[int64]]):
    if node.symbol >= 0:
        codes()[node.symbol] = code
        lengths()[node.symbol] = depth
        return
    collect_codes(node.left, code * 2, depth + 1, codes, lengths)
    collect_codes(node.right, code * 2 + 1, depth + 1, codes, lengths)

def build_tree(weights: list[int64]) -> ref[Node]:
    nodes: list[ref[Node]] = []
    used: list[bool] = []
    symbol = 0
    while symbol < len(weights):
        nodes.append(new Node(weights[symbol], symbol, None, None))
        used.append(False)
        symbol = symbol + 1
    remaining = len(nodes)
    while remaining > 1:
        first = -1
        second = -1
        index = 0
        while index < len(nodes):
            if not used[index]:
                if first == -1 or nodes[index].weight < nodes[first].weight:
                    second = first
                    first = index
                elif second == -1 or nodes[index].weight < nodes[second].weight:
                    second = index
            index = index + 1
        left = nodes[first]
        right = nodes[second]
        used[first] = True
        used[second] = True
        nodes.append(new Node(left.weight + right.weight, -1, left, right))
        used.append(False)
        remaining = remaining - 1
    return nodes[len(nodes) - 1]

def main() -> int64:
    weights: list[int64] = [5, 9, 12, 13, 16, 45]
    root = build_tree(weights)
    cost = weighted_depth(root, 0)
    codes: list[int64] = [0, 0, 0, 0, 0, 0]
    lengths: list[int64] = [0, 0, 0, 0, 0, 0]
    collect_codes(root, 0, 0, ref(codes), ref(lengths))
    symbol = 0
    while symbol < len(codes):
        print(symbol, codes[symbol], lengths[symbol])
        symbol = symbol + 1
    destroy(root)
    return cost
