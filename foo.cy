class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...

class Dog(Speaker):
    def __init__(self, name: str):
        self.name = name

    # @interface
    def speak(self) -> str:
        return "woof " + self.name

def say(speaker: Speaker) -> int64:
    text = speaker.speak()
    print(text)
    return len(text)

def say_dyn(speaker: vref[Speaker]) -> int64:
    text = speaker.speak()
    print(text)
    return len(text)

def main() -> int64:
    dog = Dog("cy")
    print(say(dog) + say_dyn(vref[Speaker](dog)))
    return 0