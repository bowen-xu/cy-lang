def kmp_search(text: str, pattern: str) -> int64:
    if len(pattern) == 0:
        return 0
    prefix: list[int64] = []
    index = 0
    while index < len(pattern):
        prefix.append(0)
        index = index + 1

    matched = 0
    index = 1
    while index < len(pattern):
        if pattern.byte_at(index) == pattern.byte_at(matched):
            matched = matched + 1
            prefix[index] = matched
            index = index + 1
        elif matched > 0:
            matched = prefix[matched - 1]
        else:
            index = index + 1

    index = 0
    matched = 0
    while index < len(text):
        if text.byte_at(index) == pattern.byte_at(matched):
            index = index + 1
            matched = matched + 1
            if matched == len(pattern):
                return index - matched
        elif matched > 0:
            matched = prefix[matched - 1]
        else:
            index = index + 1
    return -1

def main() -> int64:
    return kmp_search("ababcabcabababd", "ababd")
