Score = int64
NameToScore = dict[str, Score]

def get_score(scores: NameToScore, name: str) -> Score:
    return scores[name]

def main() -> int64:
    scores: NameToScore = {"cy": 42}
    value_type = type(scores["cy"])

    if value_type == type(1):
        return get_score(scores, "cy")
    return 0
