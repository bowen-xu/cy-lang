class SparseMatrix:
    rows: list[int64]
    columns: list[int64]
    values: list[int64]

    def __init__(self):
        self.rows = []
        self.columns = []
        self.values = []

    def add(self, row: int64, column: int64, value: int64):
        self.rows.append(row)
        self.columns.append(column)
        self.values.append(value)

    def row_dot(self, row: int64, vector: list[int64]) -> int64:
        total = 0
        index = 0
        while index < len(self.values):
            if self.rows[index] == row:
                total = total + self.values[index] * vector[self.columns[index]]
            index = index + 1
        return total

def main() -> int64:
    matrix = SparseMatrix()
    matrix.add(0, 0, 2)
    matrix.add(0, 2, 3)
    matrix.add(1, 1, 4)
    vector: list[int64] = [5, 6, 7]
    return matrix.row_dot(0, vector)
