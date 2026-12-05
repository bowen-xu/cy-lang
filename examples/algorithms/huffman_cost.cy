def huffman_cost(weights: list[int64]) -> int64:
    used: list[bool] = []
    index = 0
    while index < len(weights):
        used.append(False)
        index = index + 1
    total = 0
    remaining = len(weights)
    while remaining > 1:
        first = -1
        second = -1
        index = 0
        while index < len(weights):
            if not used[index]:
                if first == -1 or weights[index] < weights[first]:
                    second = first
                    first = index
                elif second == -1 or weights[index] < weights[second]:
                    second = index
            index = index + 1
        combined = weights[first] + weights[second]
        total = total + combined
        weights[first] = combined
        used[second] = True
        remaining = remaining - 1
    return total

def main() -> int64:
    weights: list[int64] = [5, 9, 12, 13, 16, 45]
    return huffman_cost(weights)
