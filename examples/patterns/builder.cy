class Query:
    page: int64
    size: int64
    active_only: bool

    def __init__(self):
        self.page = 1
        self.size = 10
        self.active_only = False

    def with_page(self, page: int64) -> Query:
        self.page = page
        return self

    def with_size(self, size: int64) -> Query:
        self.size = size
        return self

    def active(self) -> Query:
        self.active_only = True
        return self

    def score(self) -> int64:
        if self.active_only:
            return self.page * 100 + self.size
        return self.page * 10 + self.size

def main() -> int64:
    query = Query().with_page(2).with_size(20).active()
    return query.score()
