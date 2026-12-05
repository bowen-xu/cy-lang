def next_byte_offset(text: str, offset: int64) -> int64:
    first = text.byte_at(offset)
    if first < 128:
        return offset + 1
    if first < 224:
        return offset + 2
    if first < 240:
        return offset + 3
    return offset + 4

def is_codepoint_palindrome(text: str) -> bool:
    codepoints: list[int64] = []
    offset = 0
    while offset < len(text):
        codepoints.append(text.codepoint_at(offset))
        offset = next_byte_offset(text, offset)
    left = 0
    right = len(codepoints) - 1
    while left < right:
        if codepoints[left] != codepoints[right]:
            return False
        left = left + 1
        right = right - 1
    return True

def main() -> int64:
    if is_codepoint_palindrome("山a山") and not is_codepoint_palindrome("山a海"):
        return 1
    return 0
