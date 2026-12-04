class ScoreRepository:
    scores: dict[str, int64]

    def __init__(self):
        self.scores = {"alice": 90, "bob": 80}

    def find(self, name: str) -> int64:
        return self.scores[name]

    def save(self, name: str, score: int64):
        self.scores[name] = score

def main() -> int64:
    repository = ScoreRepository()
    repository.save("cy", 42)
    return repository.find("alice") + repository.find("cy")
