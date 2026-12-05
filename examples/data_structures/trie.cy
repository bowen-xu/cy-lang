class Trie:
    children: list[list[int64]]
    terminal: list[bool]

    def __init__(self):
        self.children = [[-1, -1, -1]]
        self.terminal = [False]

    def insert(self, word: str):
        node = 0
        index = 0
        while index < len(word):
            letter = word.byte_at(index) - 97
            child = self.children[node][letter]
            if child == -1:
                child = len(self.children)
                self.children.append([-1, -1, -1])
                self.terminal.append(False)
                self.children[node][letter] = child
            node = child
            index = index + 1
        self.terminal[node] = True

    def contains(self, word: str) -> bool:
        node = 0
        index = 0
        while index < len(word):
            letter = word.byte_at(index) - 97
            node = self.children[node][letter]
            if node == -1:
                return False
            index = index + 1
        return self.terminal[node]

def main() -> int64:
    trie = Trie()
    trie.insert("ab")
    trie.insert("ac")
    if trie.contains("ab") and trie.contains("ac") and not trie.contains("a"):
        return 1
    return 0
