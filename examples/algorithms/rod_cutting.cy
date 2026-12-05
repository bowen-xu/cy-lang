def maximum_revenue(prices: list[int64], length: int64) -> int64:
    revenue: list[int64] = []
    index = 0
    while index <= length:
        revenue.append(0)
        index = index + 1

    size = 1
    while size <= length:
        piece = 1
        while piece <= size:
            candidate = prices[piece - 1] + revenue[size - piece]
            if candidate > revenue[size]:
                revenue[size] = candidate
            piece = piece + 1
        size = size + 1
    return revenue[length]

def main() -> int64:
    prices: list[int64] = [1, 5, 8, 9, 10, 17, 17, 20]
    return maximum_revenue(prices, 8)
