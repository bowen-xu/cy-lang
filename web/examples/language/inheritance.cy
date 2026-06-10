class Animal:
    def speak(self) -> str:
        return "..."

class Dog(Animal):
    def speak(self) -> str:
        return "woof"

def main() -> int64:
    dog = Dog()
    print(dog.speak())
    return len(dog.speak())
