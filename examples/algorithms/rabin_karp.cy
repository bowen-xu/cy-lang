def rabin_karp(text: str, pattern: str) -> int64:
    length = len(pattern)
    if length == 0:
        return 0
    if length > len(text):
        return -1
    high = 1
    index = 1
    while index < length:
        high = high * 256 % 101
        index = index + 1

    pattern_hash = 0
    text_hash = 0
    index = 0
    while index < length:
        pattern_hash = (pattern_hash * 256 + pattern.byte_at(index)) % 101
        text_hash = (text_hash * 256 + text.byte_at(index)) % 101
        index = index + 1

    start = 0
    while start <= len(text) - length:
        if pattern_hash == text_hash:
            matched = 0
            while matched < length and text.byte_at(start + matched) == pattern.byte_at(matched):
                matched = matched + 1
            if matched == length:
                return start
        if start < len(text) - length:
            text_hash = (256 * (text_hash - text.byte_at(start) * high) + text.byte_at(start + length)) % 101
            if text_hash < 0:
                text_hash = text_hash + 101
        start = start + 1
    return -1

def main() -> int64:
    return rabin_karp("abracadabra", "dab")
