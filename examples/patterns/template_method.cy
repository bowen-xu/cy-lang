class Report:
    @interface
    def header(self) -> int64:
        return 10

    @interface
    def body(self) -> int64:
        return 0

    @interface
    def footer(self) -> int64:
        return 1

class DetailedReport(Report):
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def header(self) -> int64:
        return 20

    def body(self) -> int64:
        return self.value

class ReportRenderer:
    def render(self, report: vref[Report]) -> int64:
        return report.header() + report.body() + report.footer()

def main() -> int64:
    report = DetailedReport(7)
    renderer = ReportRenderer()
    return renderer.render(vref[Report](report))
