def is_byte_palindrome(text: str) -> bool:
    left = 0
    right = len(text) - 1
    while left < right:
        if text.byte_at(left) != text.byte_at(right):
            return False
        left = left + 1
        right = right - 1
    return True

def main() -> int64:
    if is_byte_palindrome("level") and not is_byte_palindrome("cy"):
        return 1
    return 0
