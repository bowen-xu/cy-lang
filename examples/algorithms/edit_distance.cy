def minimum_edits(left: list[int64], right: list[int64]) -> int64:
    table: list[list[int64]] = []
    row = 0
    while row <= len(left):
        current: list[int64] = []
        column = 0
        while column <= len(right):
            current.append(0)
            column = column + 1
        table.append(current)
        row = row + 1

    row = 0
    while row <= len(left):
        table[row][0] = row
        row = row + 1
    column = 0
    while column <= len(right):
        table[0][column] = column
        column = column + 1

    row = 1
    while row <= len(left):
        column = 1
        while column <= len(right):
            if left[row - 1] == right[column - 1]:
                table[row][column] = table[row - 1][column - 1]
            else:
                deletion = table[row - 1][column] + 1
                insertion = table[row][column - 1] + 1
                replacement = table[row - 1][column - 1] + 1
                best = deletion
                if insertion < best:
                    best = insertion
                if replacement < best:
                    best = replacement
                table[row][column] = best
            column = column + 1
        row = row + 1
    return table[len(left)][len(right)]

def main() -> int64:
    left: list[int64] = [1, 2, 3]
    right: list[int64] = [1, 3, 4, 3]
    return minimum_edits(left, right)
