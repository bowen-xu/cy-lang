class Document:
    pages: list[int64]

    def __init__(self, pages: list[int64]):
        self.pages = pages

    def clone(self) -> Document:
        return Document(self.pages)

def main() -> int64:
    pages: list[int64] = [1, 2]
    original = Document(pages)
    copy = original.clone()
    copy.pages.append(3)
    return len(original.pages) * 10 + len(copy.pages)
