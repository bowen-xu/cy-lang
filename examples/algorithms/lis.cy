def longest_increasing_subsequence(values: list[int64]) -> int64:
    best: list[int64] = []
    index = 0
    while index < len(values):
        best.append(1)
        index = index + 1

    index = 0
    answer = 0
    while index < len(values):
        previous = 0
        while previous < index:
            if values[previous] < values[index] and best[previous] + 1 > best[index]:
                best[index] = best[previous] + 1
            previous = previous + 1
        if best[index] > answer:
            answer = best[index]
        index = index + 1
    return answer

def main() -> int64:
    values: list[int64] = [10, 9, 2, 5, 3, 7, 101, 18]
    return longest_increasing_subsequence(values)
