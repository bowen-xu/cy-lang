from collections import defaultdict

from cyc.grounding.grounded import INLINE_PRIMITIVE_BINARY_METHODS, INLINE_PRIMITIVE_UNARY_METHODS

types = [
    "int8",
    "int16",
    "int32",
    "int64",
    "uint8",
    "uint16",
    "uint32",
    "uint64",
    "float32",
    "float64",
    "bool",
]

# User-visible primitive operators must enter through this generated
# grounding metadata first. If a new primitive symbol is meant to inline,
# also add its LLVM body to cyc/codegen/inline_builtins.py and cover both
# the O0 grounded call and the O1+ residual-call checker.

def grounding_call(
    method: str,
    params: tuple[str, ...],
    rettyp: str,
    symbol: str,
) -> str:
    extra = ""
    support_source = ', support_source="support/basic_types.cpp"'
    is_inline_primitive = (
        len(params) == 1 and method in INLINE_PRIMITIVE_UNARY_METHODS
    ) or (
        len(params) == 2 and method in INLINE_PRIMITIVE_BINARY_METHODS
    )
    if is_inline_primitive:
        extra = ", kind=GroundedFunctionKind.INLINE_PRIMITIVE, inline_policy=InlinePolicy.ALWAYS, purity=Purity.READNONE"
        support_source = ""
    params_repr = f'("{params[0]}")' if len(params) == 1 else f'("{params[0]}", "{params[1]}")'
    return (
        f'GroundedFunction("{method}", {params_repr}, "{rettyp}", '
        f'"{symbol}"{support_source}{extra})'
    )


def is_signed(typ: str) -> bool:
    if typ.startswith("int"):
        return True
    elif typ.startswith("uint"):
        return False


def is_int_or_uint(typ: str) -> bool:
    return typ.startswith("int") or typ.startswith("uint")


def is_float(typ: str) -> bool:
    return typ.startswith("float")


def is_bool(typ: str) -> bool:
    return typ == "bool"


def get_num(typ: str) -> int:
    if typ.startswith("int"):
        return int(typ[3:])
    elif typ.startswith("uint"):
        return int(typ[4:])
    elif typ.startswith("float"):
        return int(typ[5:])
    else:
        raise ValueError(f"Invalid type: {typ}")


add_groundings: dict[str, list] = defaultdict(list)
pos_groundings: dict[str, list] = defaultdict(list)
neg_groundings: dict[str, list] = defaultdict(list)
invert_groundings: dict[str, list] = defaultdict(list)
sub_groundings: dict[str, list] = defaultdict(list)
mul_groundings: dict[str, list] = defaultdict(list)
truncdiv_groundings: dict[str, list] = defaultdict(list)
div_groundings: dict[str, list] = defaultdict(list)
mod_groundings: dict[str, list] = defaultdict(list)
and_groundings: dict[str, list] = defaultdict(list)
or_groundings: dict[str, list] = defaultdict(list)
xor_groundings: dict[str, list] = defaultdict(list)
shl_groundings: dict[str, list] = defaultdict(list)
shr_groundings: dict[str, list] = defaultdict(list)
eq_groundings: dict[str, list] = defaultdict(list)
ne_groundings: dict[str, list] = defaultdict(list)
lt_groundings: dict[str, list] = defaultdict(list)
le_groundings: dict[str, list] = defaultdict(list)
gt_groundings: dict[str, list] = defaultdict(list)
ge_groundings: dict[str, list] = defaultdict(list)
indent = "    " * 3
# Unary plus (+)
for typ in types:
    if is_int_or_uint(typ) or is_float(typ) or is_bool(typ):
        pos_groundings[typ].append(grounding_call("__pos__", (typ,), typ, f"_pos_{typ}"))


# Unary negation (-)
for typ in types:
    if is_bool(typ):
        continue
    neg_groundings[typ].append(grounding_call("__neg__", (typ,), typ, f"_neg_{typ}"))


# Bitwise invert (~)
for typ in types:
    if is_int_or_uint(typ) or is_bool(typ):
        invert_groundings[typ].append(grounding_call("__invert__", (typ,), typ, f"_invert_{typ}"))


# Add (+)
for type1 in types:
    for type2 in types:
        if is_int_or_uint(type1) and is_int_or_uint(type2):
            sign1 = is_signed(type1)
            sign2 = is_signed(type2)
            num1 = get_num(type1)
            num2 = get_num(type2)
            if sign1 or sign2:
                rettyp = f"int{max(num1, num2)}"
            else:
                rettyp = f"uint{max(num1, num2)}"
        elif is_int_or_uint(type1) and is_float(type2):
            rettyp = type2
        elif is_int_or_uint(type1) and is_bool(type2):
            rettyp = type1
        elif is_float(type1) and is_int_or_uint(type2):
            rettyp = type1
        elif is_float(type1) and is_float(type2):
            num1 = get_num(type1)
            num2 = get_num(type2)
            rettyp = f"float{max(num1, num2)}"
        elif is_float(type1) and is_bool(type2):
            rettyp = type1
        elif is_bool(type1) and is_int_or_uint(type2):
            rettyp = type2
        elif is_bool(type1) and is_float(type2):
            rettyp = type2
        elif is_bool(type1) and is_bool(type2):
            rettyp = "int8"
        else:
            continue

        grounding = grounding_call("__add__", (type1, type2), rettyp, f"_add_{type1}_{type2}")
        add_groundings[type1].append(grounding)
        grounding = grounding_call("__sub__", (type1, type2), rettyp, f"_sub_{type1}_{type2}")
        sub_groundings[type1].append(grounding)
        grounding = grounding_call("__mul__", (type1, type2), rettyp, f"_mul_{type1}_{type2}")
        mul_groundings[type1].append(grounding)


# Bitwise (&, |, ^, <<, >>)
bitwise_value_types = [typ for typ in types if is_int_or_uint(typ) or is_bool(typ)]
for type1 in bitwise_value_types:
    for type2 in bitwise_value_types:
        if is_bool(type1) and is_bool(type2):
            rettyp = "bool"
        elif is_bool(type1):
            rettyp = type2
        elif is_bool(type2):
            rettyp = type1
        else:
            sign1 = is_signed(type1)
            sign2 = is_signed(type2)
            num1 = get_num(type1)
            num2 = get_num(type2)
            prefix = "int" if sign1 or sign2 else "uint"
            rettyp = f"{prefix}{max(num1, num2)}"

        and_groundings[type1].append(grounding_call("__and__", (type1, type2), rettyp, f"_and_{type1}_{type2}"))
        or_groundings[type1].append(grounding_call("__or__", (type1, type2), rettyp, f"_or_{type1}_{type2}"))
        xor_groundings[type1].append(grounding_call("__xor__", (type1, type2), rettyp, f"_xor_{type1}_{type2}"))

for type1 in bitwise_value_types:
    for type2 in bitwise_value_types:
        shl_groundings[type1].append(grounding_call("__lshift__", (type1, type2), type1, f"_shl_{type1}_{type2}"))
        shr_groundings[type1].append(grounding_call("__rshift__", (type1, type2), type1, f"_shr_{type1}_{type2}"))


# Comparison (==, !=, <, <=, >, >=)
comparison_specs = [
    ("__eq__", "_eq_", eq_groundings),
    ("__ne__", "_ne_", ne_groundings),
    ("__lt__", "_lt_", lt_groundings),
    ("__le__", "_le_", le_groundings),
    ("__gt__", "_gt_", gt_groundings),
    ("__ge__", "_ge_", ge_groundings),
]

for type1 in types:
    for type2 in types:
        for method, prefix, groundings in comparison_specs:
            grounding = grounding_call(method, (type1, type2), "bool", f"{prefix}{type1}_{type2}")
            groundings[type1].append(grounding)


# TruncDiv (//)
for type1 in types:
    for type2 in types:
        if is_int_or_uint(type1) and is_int_or_uint(type2):
            sign1 = is_signed(type1)
            sign2 = is_signed(type2)
            num1 = get_num(type1)
            num2 = get_num(type2)
            if sign1 or sign2:
                rettyp = f"int{max(num1, num2)}"
            else:
                rettyp = f"uint{max(num1, num2)}"
            if sign1:
                typea = f"int{num1}"
            if sign2:
                typeb = f"int{num2}"
            trunc = None
        elif is_int_or_uint(type1) and is_float(type2):
            rettyp = type2
            typea = type2
            typeb = type2
            trunc = "truncf" if type2 == "float32" else "trunc"
        elif is_int_or_uint(type1) and is_bool(type2):
            rettyp = type1
            typea = type1
            typeb = type1
        elif is_float(type1) and is_int_or_uint(type2):
            rettyp = type1
            typea = type1
            typeb = type1
            trunc = "truncf" if type1 == "float32" else "trunc"
        elif is_float(type1) and is_float(type2):
            num1 = get_num(type1)
            num2 = get_num(type2)
            rettyp = f"float{max(num1, num2)}"
            typea = rettyp
            typeb = rettyp
            trunc = "truncf" if rettyp == "float32" else "trunc"
        elif is_float(type1) and is_bool(type2):
            rettyp = type1
            typea = type1
            typeb = type1
            trunc = "truncf" if type1 == "float32" else "trunc"
        elif is_bool(type1) and is_int_or_uint(type2):
            rettyp = type2
            typea = type2
            typeb = type2
            trunc = None
        elif is_bool(type1) and is_float(type2):
            rettyp = type2
            typea = type2
            typeb = type2
            trunc = "truncf" if type2 == "float32" else "trunc"
        elif is_bool(type1) and is_bool(type2):
            rettyp = "int8"
            typea = rettyp
            typeb = rettyp
            trunc = None
        else:
            continue
        grounding = grounding_call("__truncdiv__", (type1, type2), rettyp, f"_truncdiv_{type1}_{type2}")
        truncdiv_groundings[type1].append(grounding)


# Mod (%)
for type1 in types:
    for type2 in types:
        if not is_int_or_uint(type1) or not is_int_or_uint(type2):
            continue
        sign1 = is_signed(type1)
        sign2 = is_signed(type2)
        if sign1 != sign2:
            continue
        num1 = get_num(type1)
        num2 = get_num(type2)
        prefix = "int" if sign1 else "uint"
        rettyp = f"{prefix}{max(num1, num2)}"

        grounding = grounding_call("__mod__", (type1, type2), rettyp, f"_mod_{type1}_{type2}")
        mod_groundings[type1].append(grounding)


# Div (/)
for type1 in types:
    for type2 in types:
        if is_float(type1) and is_float(type2):
            num1 = get_num(type1)
            num2 = get_num(type2)
            rettyp = f"float{max(num1, num2)}"
        elif is_float(type1) and (is_int_or_uint(type2) or is_bool(type2)):
            rettyp = type1
        elif (is_int_or_uint(type1) or is_bool(type1)) and is_float(type2):
            rettyp = type2
        elif (
            (is_int_or_uint(type1) or is_bool(type1))
            and (is_int_or_uint(type2))
            or is_bool(type2)
        ):
            rettyp = "float64"
        else:
            continue

        grounding = grounding_call("__div__", (type1, type2), rettyp, f"_div_{type1}_{type2}")
        div_groundings[type1].append(grounding)


code = f"""# Code generated by generate_basictype_ops.py. Do not edit this file directly.

from collections import defaultdict

from .grounded import (
    GroundedFunction,
    GroundedFunctionKind,
    GroundedPrimitiveType,
    InlinePolicy,
    Purity,
)


PRIMITIVE_TYPES: dict[str, GroundedPrimitiveType] = {{}}


def __register_primitive_type(
    name: str, c_type: str, llvm_type: str, methods: list[GroundedFunction]
) -> GroundedPrimitiveType:
    method_map: dict[str, list[GroundedFunction]] = defaultdict(list)
    for method in methods:
        method_map[method.name].append(method)

    pt = GroundedPrimitiveType(
        name, c_type, llvm_type, {{name: tuple(overloads) for name, overloads in method_map.items()}}
    )
    PRIMITIVE_TYPES[name] = pt
    return pt

def __register_primitive_types():
    __register_primitive_type(
        "int8",
        "cy_int8_t",
        "i8",
        [
            GroundedFunction("__str__", ("int8"), "str", "_int8_to_str", support_source="support/basic_types.cpp"),
            # pos (+x)
            {f",\n{indent}".join(pos_groundings["int8"])},
            # neg (-x)
            {f",\n{indent}".join(neg_groundings["int8"])},
            # invert (~x)
            {f",\n{indent}".join(invert_groundings["int8"])},
            # add (+)
            {f",\n{indent}".join(add_groundings["int8"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["int8"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["int8"])},
            # bitwise / shift
            {f",\n{indent}".join(and_groundings["int8"] + or_groundings["int8"] + xor_groundings["int8"] + shl_groundings["int8"] + shr_groundings["int8"])},
            # eq (==)
            {f",\n{indent}".join(eq_groundings["int8"])},
            # ne (!=)
            {f",\n{indent}".join(ne_groundings["int8"])},
            # lt (<)
            {f",\n{indent}".join(lt_groundings["int8"])},
            # le (<=)
            {f",\n{indent}".join(le_groundings["int8"])},
            # gt (>)
            {f",\n{indent}".join(gt_groundings["int8"])},
            # ge (>=)
            {f",\n{indent}".join(ge_groundings["int8"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["int8"])},
            # mod (%)
            {f",\n{indent}".join(mod_groundings["int8"])},
            # div (/)
            {f",\n{indent}".join(div_groundings["int8"])},
        ]
    )

    __register_primitive_type(
        "int16",
        "cy_int16_t",
        "i16",
        [
            GroundedFunction("__str__", ("int16"), "str", "_int16_to_str", support_source="support/basic_types.cpp"),
            # pos (+x)
            {f",\n{indent}".join(pos_groundings["int16"])},
            # neg (-x)
            {f",\n{indent}".join(neg_groundings["int16"])},
            # invert (~x)
            {f",\n{indent}".join(invert_groundings["int16"])},
            # add (+)
            {f",\n{indent}".join(add_groundings["int16"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["int16"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["int16"])},
            # bitwise / shift
            {f",\n{indent}".join(and_groundings["int16"] + or_groundings["int16"] + xor_groundings["int16"] + shl_groundings["int16"] + shr_groundings["int16"])},
            # eq (==)
            {f",\n{indent}".join(eq_groundings["int16"])},
            # ne (!=)
            {f",\n{indent}".join(ne_groundings["int16"])},
            # lt (<)
            {f",\n{indent}".join(lt_groundings["int16"])},
            # le (<=)
            {f",\n{indent}".join(le_groundings["int16"])},
            # gt (>)
            {f",\n{indent}".join(gt_groundings["int16"])},
            # ge (>=)
            {f",\n{indent}".join(ge_groundings["int16"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["int16"])},
            # mod (%)
            {f",\n{indent}".join(mod_groundings["int16"])},
            # div (/)
            {f",\n{indent}".join(div_groundings["int16"])},
        ]
    )

    __register_primitive_type(
        "int32",
        "cy_int32_t",
        "i32",
        [
            GroundedFunction("__str__", ("int32"), "str", "_int32_to_str", support_source="support/basic_types.cpp"),
            # pos (+x)
            {f",\n{indent}".join(pos_groundings["int32"])},
            # neg (-x)
            {f",\n{indent}".join(neg_groundings["int32"])},
            # invert (~x)
            {f",\n{indent}".join(invert_groundings["int32"])},
            # add (+)
            {f",\n{indent}".join(add_groundings["int32"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["int32"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["int32"])},
            # bitwise / shift
            {f",\n{indent}".join(and_groundings["int32"] + or_groundings["int32"] + xor_groundings["int32"] + shl_groundings["int32"] + shr_groundings["int32"])},
            # eq (==)
            {f",\n{indent}".join(eq_groundings["int32"])},
            # ne (!=)
            {f",\n{indent}".join(ne_groundings["int32"])},
            # lt (<)
            {f",\n{indent}".join(lt_groundings["int32"])},
            # le (<=)
            {f",\n{indent}".join(le_groundings["int32"])},
            # gt (>)
            {f",\n{indent}".join(gt_groundings["int32"])},
            # ge (>=)
            {f",\n{indent}".join(ge_groundings["int32"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["int32"])},
            # mod (%)
            {f",\n{indent}".join(mod_groundings["int32"])},
            # div (/)
            {f",\n{indent}".join(div_groundings["int32"])},
        ]
    )

    __register_primitive_type(
        "int64",
        "cy_int64_t",
        "i64",
        [
            GroundedFunction("__str__", ("int64"), "str", "_int64_to_str", support_source="support/basic_types.cpp"),
            # pos (+x)
            {f",\n{indent}".join(pos_groundings["int64"])},
            # neg (-x)
            {f",\n{indent}".join(neg_groundings["int64"])},
            # invert (~x)
            {f",\n{indent}".join(invert_groundings["int64"])},
            # add (+)
            {f",\n{indent}".join(add_groundings["int64"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["int64"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["int64"])},
            # bitwise / shift
            {f",\n{indent}".join(and_groundings["int64"] + or_groundings["int64"] + xor_groundings["int64"] + shl_groundings["int64"] + shr_groundings["int64"])},
            # eq (==)
            {f",\n{indent}".join(eq_groundings["int64"])},
            # ne (!=)
            {f",\n{indent}".join(ne_groundings["int64"])},
            # lt (<)
            {f",\n{indent}".join(lt_groundings["int64"])},
            # le (<=)
            {f",\n{indent}".join(le_groundings["int64"])},
            # gt (>)
            {f",\n{indent}".join(gt_groundings["int64"])},
            # ge (>=)
            {f",\n{indent}".join(ge_groundings["int64"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["int64"])},
            # mod (%)
            {f",\n{indent}".join(mod_groundings["int64"])},
            # div (/)
            {f",\n{indent}".join(div_groundings["int64"])},
        ]
    )

    __register_primitive_type(
        "uint8",
        "cy_uint8_t",
        "i8",
        [
            GroundedFunction("__str__", ("uint8"), "str", "_uint8_to_str", support_source="support/basic_types.cpp"),
            # pos (+x)
            {f",\n{indent}".join(pos_groundings["uint8"])},
            # neg (-x)
            {f",\n{indent}".join(neg_groundings["uint8"])},
            # invert (~x)
            {f",\n{indent}".join(invert_groundings["uint8"])},
            # add (+)
            {f",\n{indent}".join(add_groundings["uint8"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["uint8"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["uint8"])},
            # bitwise / shift
            {f",\n{indent}".join(and_groundings["uint8"] + or_groundings["uint8"] + xor_groundings["uint8"] + shl_groundings["uint8"] + shr_groundings["uint8"])},
            # eq (==)
            {f",\n{indent}".join(eq_groundings["uint8"])},
            # ne (!=)
            {f",\n{indent}".join(ne_groundings["uint8"])},
            # lt (<)
            {f",\n{indent}".join(lt_groundings["uint8"])},
            # le (<=)
            {f",\n{indent}".join(le_groundings["uint8"])},
            # gt (>)
            {f",\n{indent}".join(gt_groundings["uint8"])},
            # ge (>=)
            {f",\n{indent}".join(ge_groundings["uint8"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["uint8"])},
            # mod (%)
            {f",\n{indent}".join(mod_groundings["uint8"])},
            # div (/)
            {f",\n{indent}".join(div_groundings["uint8"])},
        ]
    )

    __register_primitive_type(
        "uint16",
        "cy_uint16_t",
        "i16",
        [
            GroundedFunction("__str__", ("uint16"), "str", "_uint16_to_str", support_source="support/basic_types.cpp"),
            # pos (+x)
            {f",\n{indent}".join(pos_groundings["uint16"])},
            # neg (-x)
            {f",\n{indent}".join(neg_groundings["uint16"])},
            # invert (~x)
            {f",\n{indent}".join(invert_groundings["uint16"])},
            # add (+)
            {f",\n{indent}".join(add_groundings["uint16"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["uint16"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["uint16"])},
            # bitwise / shift
            {f",\n{indent}".join(and_groundings["uint16"] + or_groundings["uint16"] + xor_groundings["uint16"] + shl_groundings["uint16"] + shr_groundings["uint16"])},
            # eq (==)
            {f",\n{indent}".join(eq_groundings["uint16"])},
            # ne (!=)
            {f",\n{indent}".join(ne_groundings["uint16"])},
            # lt (<)
            {f",\n{indent}".join(lt_groundings["uint16"])},
            # le (<=)
            {f",\n{indent}".join(le_groundings["uint16"])},
            # gt (>)
            {f",\n{indent}".join(gt_groundings["uint16"])},
            # ge (>=)
            {f",\n{indent}".join(ge_groundings["uint16"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["uint16"])},
            # mod (%)
            {f",\n{indent}".join(mod_groundings["uint16"])},
            # div (/)
            {f",\n{indent}".join(div_groundings["uint16"])},
        ]
    )

    __register_primitive_type(
        "uint32",
        "cy_uint32_t",
        "i32",
        [
            GroundedFunction("__str__", ("uint32"), "str", "_uint32_to_str", support_source="support/basic_types.cpp"),
            # pos (+x)
            {f",\n{indent}".join(pos_groundings["uint32"])},
            # neg (-x)
            {f",\n{indent}".join(neg_groundings["uint32"])},
            # invert (~x)
            {f",\n{indent}".join(invert_groundings["uint32"])},
            # add (+)
            {f",\n{indent}".join(add_groundings["uint32"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["uint32"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["uint32"])},
            # bitwise / shift
            {f",\n{indent}".join(and_groundings["uint32"] + or_groundings["uint32"] + xor_groundings["uint32"] + shl_groundings["uint32"] + shr_groundings["uint32"])},
            # eq (==)
            {f",\n{indent}".join(eq_groundings["uint32"])},
            # ne (!=)
            {f",\n{indent}".join(ne_groundings["uint32"])},
            # lt (<)
            {f",\n{indent}".join(lt_groundings["uint32"])},
            # le (<=)
            {f",\n{indent}".join(le_groundings["uint32"])},
            # gt (>)
            {f",\n{indent}".join(gt_groundings["uint32"])},
            # ge (>=)
            {f",\n{indent}".join(ge_groundings["uint32"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["uint32"])},
            # mod (%)
            {f",\n{indent}".join(mod_groundings["uint32"])},
            # div (/)
            {f",\n{indent}".join(div_groundings["uint32"])},
        ]
    )

    __register_primitive_type(
        "uint64",
        "cy_uint64_t",
        "i64",
        [
            GroundedFunction("__str__", ("uint64"), "str", "_uint64_to_str", support_source="support/basic_types.cpp"),
            # pos (+x)
            {f",\n{indent}".join(pos_groundings["uint64"])},
            # neg (-x)
            {f",\n{indent}".join(neg_groundings["uint64"])},
            # invert (~x)
            {f",\n{indent}".join(invert_groundings["uint64"])},
            # add (+)
            {f",\n{indent}".join(add_groundings["uint64"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["uint64"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["uint64"])},
            # bitwise / shift
            {f",\n{indent}".join(and_groundings["uint64"] + or_groundings["uint64"] + xor_groundings["uint64"] + shl_groundings["uint64"] + shr_groundings["uint64"])},
            # eq (==)
            {f",\n{indent}".join(eq_groundings["uint64"])},
            # ne (!=)
            {f",\n{indent}".join(ne_groundings["uint64"])},
            # lt (<)
            {f",\n{indent}".join(lt_groundings["uint64"])},
            # le (<=)
            {f",\n{indent}".join(le_groundings["uint64"])},
            # gt (>)
            {f",\n{indent}".join(gt_groundings["uint64"])},
            # ge (>=)
            {f",\n{indent}".join(ge_groundings["uint64"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["uint64"])},
            # mod (%)
            {f",\n{indent}".join(mod_groundings["uint64"])},
            # div (/)
            {f",\n{indent}".join(div_groundings["uint64"])},
        ]
    )

    __register_primitive_type(
        "float32",
        "cy_float32_t",
        "float",
        [
            GroundedFunction("__str__", ("float32"), "str", "_float32_to_str", support_source="support/basic_types.cpp"),
            # pos (+x)
            {f",\n{indent}".join(pos_groundings["float32"])},
            # neg (-x)
            {f",\n{indent}".join(neg_groundings["float32"])},
            # add (+)
            {f",\n{indent}".join(add_groundings["float32"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["float32"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["float32"])},
            # eq (==)
            {f",\n{indent}".join(eq_groundings["float32"])},
            # ne (!=)
            {f",\n{indent}".join(ne_groundings["float32"])},
            # lt (<)
            {f",\n{indent}".join(lt_groundings["float32"])},
            # le (<=)
            {f",\n{indent}".join(le_groundings["float32"])},
            # gt (>)
            {f",\n{indent}".join(gt_groundings["float32"])},
            # ge (>=)
            {f",\n{indent}".join(ge_groundings["float32"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["float32"])},
            # div (/)
            {f",\n{indent}".join(div_groundings["float32"])},
        ]
    )

    __register_primitive_type(
        "float64",
        "cy_float64_t",
        "double",
        [
            GroundedFunction("__str__", ("float64"), "str", "_float64_to_str", support_source="support/basic_types.cpp"),
            # pos (+x)
            {f",\n{indent}".join(pos_groundings["float64"])},
            # neg (-x)
            {f",\n{indent}".join(neg_groundings["float64"])},
            # add (+)
            {f",\n{indent}".join(add_groundings["float64"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["float64"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["float64"])},
            # eq (==)
            {f",\n{indent}".join(eq_groundings["float64"])},
            # ne (!=)
            {f",\n{indent}".join(ne_groundings["float64"])},
            # lt (<)
            {f",\n{indent}".join(lt_groundings["float64"])},
            # le (<=)
            {f",\n{indent}".join(le_groundings["float64"])},
            # gt (>)
            {f",\n{indent}".join(gt_groundings["float64"])},
            # ge (>=)
            {f",\n{indent}".join(ge_groundings["float64"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["float64"])},
            # div (/)
            {f",\n{indent}".join(div_groundings["float64"])},
        ]
    )

    __register_primitive_type(
        "bool",
        "cy_bool_t",
        "i1",
        [
            GroundedFunction("__str__", ("bool"), "str", "_bool_to_str", support_source="support/basic_types.cpp"),
            # pos (+x)
            {f",\n{indent}".join(pos_groundings["bool"])},
            # invert (~x)
            {f",\n{indent}".join(invert_groundings["bool"])},
            # add (+)
            {f",\n{indent}".join(add_groundings["bool"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["bool"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["bool"])},
            # bitwise / shift
            {f",\n{indent}".join(and_groundings["bool"] + or_groundings["bool"] + xor_groundings["bool"] + shl_groundings["bool"] + shr_groundings["bool"])},
            # eq (==)
            {f",\n{indent}".join(eq_groundings["bool"])},
            # ne (!=)
            {f",\n{indent}".join(ne_groundings["bool"])},
            # lt (<)
            {f",\n{indent}".join(lt_groundings["bool"])},
            # le (<=)
            {f",\n{indent}".join(le_groundings["bool"])},
            # gt (>)
            {f",\n{indent}".join(gt_groundings["bool"])},
            # ge (>=)
            {f",\n{indent}".join(ge_groundings["bool"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["bool"])},
            # div (/)
            {f",\n{indent}".join(div_groundings["bool"])},
        ]
    )

    __register_primitive_type(
        "str",
        "cy_str_t",
        "{{i8*, i64}}",
        [
            GroundedFunction("__str__", ("str",), "str", "_str_to_str", support_source="support/basic_types.cpp"),
            GroundedFunction("byte_at", ("str", "int64"), "uint8", None, support_source="support/basic_types.cpp"),
            GroundedFunction("byte_slice", ("str", "int64", "int64"), "str", None, support_source="support/basic_types.cpp"),
            GroundedFunction("codepoint_at", ("str", "int64"), "int64", None, support_source="support/basic_types.cpp"),
            GroundedFunction("codepoint_len", ("str",), "int64", None, support_source="support/basic_types.cpp"),
            GroundedFunction("grapheme_len", ("str",), "int64", None, support_source="support/basic_types.cpp"),
        ],
    )


__register_primitive_types()
"""


with open("cyc/grounding/primitive_types.py", "w") as f:
    f.write(code)
