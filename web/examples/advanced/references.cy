class Animal(Protocol):
    @interface
    def speak(self) -> int64: ...

class Dog(Animal):
    def __init__(self, score: int64):
        self.score = score

    def speak(self) -> int64:
        return self.score

class Cat(Animal):
    def __init__(self, score: int64):
        self.score = score

    def speak(self) -> int64:
        return self.score

def bump(x: ref[int64]) -> int64:
    x() = x() + 1
    return x()

def read_only(x: cref[int64]) -> int64:
    return x + 1

def erase_and_restore(x: ref[int64]) -> int64:
    erased: uref = x
    restored: ref[int64] = ref[int64].unsafe_cast(erased)
    restored() = restored() + 10
    return restored()

def dynamic_speak(x: vref[Animal]) -> int64:
    return x.speak()

def borrowed_choice(x: ref[Dog] | ref[Cat]) -> int64:
    return x.speak()

def main() -> int64:
    value = 41
    bump(ref(value))
    readonly = read_only(value)
    erased = erase_and_restore(ref(value))

    dog = Dog(3)
    cat = Cat(5)
    dyn = dynamic_speak(vref[Animal](dog))
    choice_a = borrowed_choice(ref(dog))
    choice_b = borrowed_choice(ref(cat))

    return value + readonly + erased + dyn + choice_a + choice_b
