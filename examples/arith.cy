def main() -> int64:
    i8: int8 = 8
    i16: int16 = -16
    u8: uint8 = 4
    u16: uint16 = 20
    f32: float32 = 3.5
    f64: float64 = 2.0
    yes: bool = True
    no: bool = False

    a = i8 + i16
    print("i8(8) + i16(-16) =", a)
    b = i16 - u8
    print("i16(-16) - u8(4) =", b)
    c = u8 * u16
    print("u8(4) * u16(20) =", c)
    d = u16 // i8
    print("u16(20) // i8(8) =", d)
    e = i16 / u8
    print("i16(-16) / u8(4) =", e)

    f = f32 + i8
    print("f32(3.5) + i8(8) =", f)
    g = f64 - u16
    print("f64(2.0) - u16(20) =", g)
    h = f32 * f64
    print("f32(3.5) * f64(2.0) =", h)
    j = f64 / f32
    print("f64(2.0) / f32(3.5) =", j)
    k = f32 // f64
    print("f32(3.5) // f64(2.0) =", k)

    m = yes + i8
    print("bool(True) + i8(8) =", m)
    n = no + u16
    print("bool(False) + u16(20) =", n)
    p = yes * no
    print("bool(True) * bool(False) =", p)
    q = yes // yes
    print("bool(True) // bool(True) =", q)
    r = yes / i8
    print("bool(True) / i8(8) =", r)

    return 0
