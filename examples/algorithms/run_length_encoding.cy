def encode_bytes(text: str) -> list[int64]:
    encoded: list[int64] = []
    index = 0
    while index < len(text):
        byte = text.byte_at(index)
        count = 1
        index = index + 1
        while index < len(text) and text.byte_at(index) == byte:
            count = count + 1
            index = index + 1
        encoded.append(byte)
        encoded.append(count)
    return encoded

def main() -> int64:
    encoded = encode_bytes("aaabbc")
    return len(encoded) * 100 + encoded[1] * 10 + encoded[3]
