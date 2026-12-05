def allowed(grid: ref[list[list[int64]]], row: int64, column: int64, value: int64) -> bool:
    index = 0
    while index < 4:
        if grid()[row][index] == value or grid()[index][column] == value:
            return False
        index = index + 1
    box_row = row // 2 * 2
    box_column = column // 2 * 2
    offset_row = 0
    while offset_row < 2:
        offset_column = 0
        while offset_column < 2:
            if grid()[box_row + offset_row][box_column + offset_column] == value:
                return False
            offset_column = offset_column + 1
        offset_row = offset_row + 1
    return True

def solve(grid: ref[list[list[int64]]], position: int64) -> bool:
    if position == 16:
        return True
    row = position // 4
    column = position % 4
    if grid()[row][column] != 0:
        return solve(grid, position + 1)
    value = 1
    while value <= 4:
        if allowed(grid, row, column, value):
            grid()[row][column] = value
            if solve(grid, position + 1):
                return True
            grid()[row][column] = 0
        value = value + 1
    return False

def valid_solution(grid: list[list[int64]]) -> bool:
    value = 1
    while value <= 4:
        row = 0
        while row < 4:
            row_count = 0
            column_count = 0
            index = 0
            while index < 4:
                if grid[row][index] == value:
                    row_count = row_count + 1
                if grid[index][row] == value:
                    column_count = column_count + 1
                index = index + 1
            if row_count != 1 or column_count != 1:
                return False
            row = row + 1
        box_row = 0
        while box_row < 4:
            box_column = 0
            while box_column < 4:
                count = 0
                offset_row = 0
                while offset_row < 2:
                    offset_column = 0
                    while offset_column < 2:
                        if grid[box_row + offset_row][box_column + offset_column] == value:
                            count = count + 1
                        offset_column = offset_column + 1
                    offset_row = offset_row + 1
                if count != 1:
                    return False
                box_column = box_column + 2
            box_row = box_row + 2
        value = value + 1
    return True

def main() -> int64:
    grid: list[list[int64]] = [[1, 0, 0, 4], [0, 4, 1, 0], [0, 1, 4, 0], [4, 0, 0, 1]]
    if solve(ref(grid), 0):
        if valid_solution(grid):
            return 1
    return 0
