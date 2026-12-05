def safe(board: ref[list[int64]], row: int64, column: int64) -> bool:
    previous = 0
    while previous < row:
        previous_column = board()[previous]
        if previous_column == column:
            return False
        if previous_column - previous == column - row:
            return False
        if previous_column + previous == column + row:
            return False
        previous = previous + 1
    return True

def place(board: ref[list[int64]], row: int64, size: int64) -> bool:
    if row == size:
        return True
    column = 0
    while column < size:
        if safe(board, row, column):
            board()[row] = column
            if place(board, row + 1, size):
                return True
        column = column + 1
    return False

def main() -> int64:
    board: list[int64] = [-1, -1, -1, -1]
    if place(ref(board), 0, 4):
        return 1
    return 0
