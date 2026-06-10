def main() -> int64:
    text = "Cy语言"

    print(len(text))
    print(text.codepoint_len())
    print(text.grapheme_len())
    print(text.byte_slice(0, 2))

    return text.codepoint_len()
