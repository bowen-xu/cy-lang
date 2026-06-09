protocol Speaker:
    def speak(self) -> str

class Dog:
    def __init__(self, name: str):
        self.name = name

    def speak(self) -> str:
        return "woof " + self.name

def say(speaker: Speaker) -> int64:
    text = speaker.speak()
    print(text)
    return len(text)

def main() -> int64:
    dog = Dog("cy")
    return say(dog)
