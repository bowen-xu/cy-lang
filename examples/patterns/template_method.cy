class Report:
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def header(self) -> int64:
        return 10

    def body(self) -> int64:
        return self.value

    def footer(self) -> int64:
        return 1

    def render_score(self) -> int64:
        return self.header() + self.body() + self.footer()

class DetailedReport(Report):
    def header(self) -> int64:
        return 20

def main() -> int64:
    report = DetailedReport(7)
    return report.render_score()
