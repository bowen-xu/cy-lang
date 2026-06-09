def classify(score: int64) -> str:
    if score >= 90:
        return "A"
    elif score >= 60:
        return "pass"
    else:
        return "fail"

def main() -> int64:
    print(classify(87))
    return 0
