class Editor:
    text_length: int64

    def __init__(self, text_length: int64):
        self.text_length = text_length

    def save(self) -> int64:
        return self.text_length

    def restore(self, snapshot: int64):
        self.text_length = snapshot

def main() -> int64:
    editor = Editor(4)
    snapshot = editor.save()
    editor.text_length = 9
    editor.restore(snapshot)
    return editor.text_length
