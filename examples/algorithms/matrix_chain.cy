def minimum_cost(dimensions: list[int64]) -> int64:
    count = len(dimensions) - 1
    costs: list[list[int64]] = []
    row = 0
    while row < count:
        current: list[int64] = []
        column = 0
        while column < count:
            current.append(0)
            column = column + 1
        costs.append(current)
        row = row + 1

    length = 2
    while length <= count:
        start = 0
        while start + length <= count:
            end = start + length - 1
            costs[start][end] = 999999
            split = start
            while split < end:
                candidate = costs[start][split] + costs[split + 1][end] + dimensions[start] * dimensions[split + 1] * dimensions[end + 1]
                if candidate < costs[start][end]:
                    costs[start][end] = candidate
                split = split + 1
            start = start + 1
        length = length + 1
    return costs[0][count - 1]

def main() -> int64:
    dimensions: list[int64] = [10, 20, 30, 40]
    return minimum_cost(dimensions)
