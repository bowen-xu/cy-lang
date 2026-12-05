def allowed(grid: ref[list[list[int64]]], row: int64, column: int64, value: int64) -> bool:
    index = 0
    while index < 9:
        if grid()[row][index] == value or grid()[index][column] == value:
            return False
        index = index + 1
    box_row = row // 3 * 3
    box_column = column // 3 * 3
    offset_row = 0
    while offset_row < 3:
        offset_column = 0
        while offset_column < 3:
            if grid()[box_row + offset_row][box_column + offset_column] == value:
                return False
            offset_column = offset_column + 1
        offset_row = offset_row + 1
    return True

def solve(grid: ref[list[list[int64]]], position: int64) -> bool:
    if position == 81:
        return True
    row = position // 9
    column = position % 9
    if grid()[row][column] != 0:
        return solve(grid, position + 1)
    value = 1
    while value <= 9:
        if allowed(grid, row, column, value):
            grid()[row][column] = value
            if solve(grid, position + 1):
                return True
            grid()[row][column] = 0
        value = value + 1
    return False

def valid_solution(grid: list[list[int64]]) -> bool:
    value = 1
    while value <= 9:
        row = 0
        while row < 9:
            row_count = 0
            column_count = 0
            index = 0
            while index < 9:
                if grid[row][index] == value:
                    row_count = row_count + 1
                if grid[index][row] == value:
                    column_count = column_count + 1
                index = index + 1
            if row_count != 1 or column_count != 1:
                return False
            row = row + 1
        box_row = 0
        while box_row < 9:
            box_column = 0
            while box_column < 9:
                count = 0
                offset_row = 0
                while offset_row < 3:
                    offset_column = 0
                    while offset_column < 3:
                        if grid[box_row + offset_row][box_column + offset_column] == value:
                            count = count + 1
                        offset_column = offset_column + 1
                    offset_row = offset_row + 1
                if count != 1:
                    return False
                box_column = box_column + 3
            box_row = box_row + 3
        value = value + 1
    return True

def main() -> int64:
    grid: list[list[int64]] = [
        [0, 3, 4, 6, 7, 8, 9, 1, 2],
        [6, 0, 2, 1, 9, 5, 3, 4, 8],
        [1, 9, 0, 3, 4, 2, 5, 6, 7],
        [8, 5, 9, 0, 6, 1, 4, 2, 3],
        [4, 2, 6, 8, 0, 3, 7, 9, 1],
        [7, 1, 3, 9, 2, 0, 8, 5, 6],
        [9, 6, 1, 5, 3, 7, 0, 8, 4],
        [2, 8, 7, 4, 1, 9, 6, 0, 5],
        [3, 4, 5, 2, 8, 6, 1, 7, 0]
    ]
    if solve(ref(grid), 0):
        if valid_solution(grid):
            return 1
    return 0
