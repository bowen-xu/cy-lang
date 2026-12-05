def longest_common_subsequence(left: list[int64], right: list[int64]) -> int64:
    rows: list[list[int64]] = []
    row = 0
    while row <= len(left):
        current: list[int64] = []
        column = 0
        while column <= len(right):
            current.append(0)
            column = column + 1
        rows.append(current)
        row = row + 1

    row = 1
    while row <= len(left):
        column = 1
        while column <= len(right):
            if left[row - 1] == right[column - 1]:
                rows[row][column] = rows[row - 1][column - 1] + 1
            elif rows[row - 1][column] >= rows[row][column - 1]:
                rows[row][column] = rows[row - 1][column]
            else:
                rows[row][column] = rows[row][column - 1]
            column = column + 1
        row = row + 1
    return rows[len(left)][len(right)]

def main() -> int64:
    left: list[int64] = [1, 2, 3, 4]
    right: list[int64] = [2, 1, 3, 5, 4]
    return longest_common_subsequence(left, right)
