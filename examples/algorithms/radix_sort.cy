def radix_sort(values: ref[list[int64]]):
    exponent = 1
    while exponent <= 100:
        counts: list[int64] = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
        output: list[int64] = []
        index = 0
        while index < len(values()):
            output.append(0)
            digit = values()[index] // exponent % 10
            counts[digit] = counts[digit] + 1
            index = index + 1
        digit = 1
        while digit < 10:
            counts[digit] = counts[digit] + counts[digit - 1]
            digit = digit + 1
        index = len(values()) - 1
        while index >= 0:
            digit = values()[index] // exponent % 10
            counts[digit] = counts[digit] - 1
            output[counts[digit]] = values()[index]
            index = index - 1
        index = 0
        while index < len(values()):
            values()[index] = output[index]
            index = index + 1
        exponent = exponent * 10

def main() -> int64:
    values: list[int64] = [170, 45, 75, 90, 802, 24, 2, 66]
    radix_sort(ref(values))
    index = 1
    while index < len(values):
        if values[index - 1] > values[index]:
            return 0
        index = index + 1
    if values[0] == 2 and values[7] == 802:
        return 1
    return 0
