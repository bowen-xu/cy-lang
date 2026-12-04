def minimum_coins(coins: list[int64], amount: int64) -> int64:
    impossible = amount + 1
    best: list[int64] = []
    index = 0
    while index <= amount:
        best.append(impossible)
        index = index + 1
    best[0] = 0

    current = 1
    while current <= amount:
        for coin in coins:
            if coin <= current:
                candidate = best[current - coin] + 1
                if candidate < best[current]:
                    best[current] = candidate
        current = current + 1

    if best[amount] == impossible:
        return -1
    return best[amount]

def main() -> int64:
    coins: list[int64] = [1, 3, 4]
    return minimum_coins(coins, 6)
