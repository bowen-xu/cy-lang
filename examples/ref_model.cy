class Animal:
    def __init__(self):
        pass

    @interface
    def speak(self) -> int64:
        return 1

class Dog(Animal):
    def __init__(self):
        pass

    def speak(self) -> int64:
        return 2

def bump(x: ref[int64]):
    x() = x() + 1

def read_ref(x: cref[int64]) -> int64:
    return x()

def dyn_speak(x: vref[Animal]) -> int64:
    return x.speak()

def untyped_ref_roundtrip() -> int64:
    value = 7
    typed: ref[int64] = ref(value)
    erased: uref = typed
    restored: ref[int64] = ref[int64].unsafe_cast(erased)
    restored() = 8
    return value

def main() -> int64:
    value = 40
    bump(ref(value))
    c: cref[int64] = value
    d = Dog()
    v: vref[Animal] = vref[Animal](d)
    empty: uref = None
    maybe_animal: vref[Animal] = None
    temp_v: vref[Animal] = vref[Animal](Dog())
    return read_ref(c) + dyn_speak(v) + dyn_speak(temp_v) + untyped_ref_roundtrip()
