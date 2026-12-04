def max_value(weights: list[int64], values: list[int64], capacity: int64) -> int64:
    best: list[int64] = []
    index = 0
    while index <= capacity:
        best.append(0)
        index = index + 1

    item = 0
    while item < len(weights):
        current_capacity = capacity
        while current_capacity >= weights[item]:
            candidate = best[current_capacity - weights[item]] + values[item]
            if candidate > best[current_capacity]:
                best[current_capacity] = candidate
            current_capacity = current_capacity - 1
        item = item + 1
    return best[capacity]

def main() -> int64:
    weights: list[int64] = [2, 3, 4, 5]
    values: list[int64] = [3, 4, 5, 6]
    return max_value(weights, values, 5)
