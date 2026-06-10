class ScoreBook:
    total: int64
    count: int64

    def __init__(self):
        self.total = 0
        self.count = 0

    def add(self, score: int64):
        if score < 0:
            raise ValueError("negative score")
        self.total = self.total + score
        self.count = self.count + 1

    def average(self) -> int64:
        return self.total // self.count

def average(scores: list[int64]) -> int64:
    book = ScoreBook()
    for score in scores:
        book.add(score)
    return book.average()

def main() -> int64:
    try:
        scores: list[int64] = [90, 80]
        return average(scores)
    except ValueError:
        return 1
