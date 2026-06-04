from collections import defaultdict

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


add_ops = []
sub_ops = []
mul_ops = []
truncdiv_ops = []
div_ops = []

add_groundings: dict[str, list] = defaultdict(list)
sub_groundings: dict[str, list] = defaultdict(list)
mul_groundings: dict[str, list] = defaultdict(list)
truncdiv_groundings: dict[str, list] = defaultdict(list)
div_groundings: dict[str, list] = defaultdict(list)
indent = "    " * 3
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

        funcdef = f'extern "C" cy_{rettyp}_t _add_{type1}_{type2}(cy_{type1}_t a, cy_{type2}_t b) {{ return (cy_{rettyp}_t)a + (cy_{rettyp}_t)b; }}'
        add_ops.append(funcdef)
        funcdef = f'extern "C" cy_{rettyp}_t _sub_{type1}_{type2}(cy_{type1}_t a, cy_{type2}_t b) {{ return (cy_{rettyp}_t)a - (cy_{rettyp}_t)b; }}'
        sub_ops.append(funcdef)
        funcdef = f'extern "C" cy_{rettyp}_t _mul_{type1}_{type2}(cy_{type1}_t a, cy_{type2}_t b) {{ return (cy_{rettyp}_t)a * (cy_{rettyp}_t)b; }}'
        mul_ops.append(funcdef)

        grounding = f'GroundedFunction("__add__", ("{type1}", "{type2}"), "{rettyp}", "_add_{type1}_{type2}", support_source="support/basic_types.cpp")'
        add_groundings[type1].append(grounding)
        grounding = f'GroundedFunction("__sub__", ("{type1}", "{type2}"), "{rettyp}", "_sub_{type1}_{type2}", support_source="support/basic_types.cpp")'
        sub_groundings[type1].append(grounding)
        grounding = f'GroundedFunction("__mul__", ("{type1}", "{type2}"), "{rettyp}", "_mul_{type1}_{type2}", support_source="support/basic_types.cpp")'
        mul_groundings[type1].append(grounding)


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
        ret = f"(cy_{typea}_t)a / (cy_{typeb}_t)b"
        if trunc is not None:
            ret = f"{trunc}({ret})"
        funcdef = f'extern "C" cy_{rettyp}_t _truncdiv_{type1}_{type2}(cy_{type1}_t a, cy_{type2}_t b) {{ return {ret}; }}'
        truncdiv_ops.append(funcdef)

        grounding = f'GroundedFunction("__truncdiv__", ("{type1}", "{type2}"), "{rettyp}", "_truncdiv_{type1}_{type2}", support_source="support/basic_types.cpp")'
        truncdiv_groundings[type1].append(grounding)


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

        funcdef = f'extern "C" cy_{rettyp}_t _div_{type1}_{type2}(cy_{type1}_t a, cy_{type2}_t b) {{ return (cy_{rettyp}_t)a / (cy_{rettyp}_t)b; }}'
        div_ops.append(funcdef)

        grounding = f'GroundedFunction("__div__", ("{type1}", "{type2}"), "{rettyp}", "_div_{type1}_{type2}", support_source="support/basic_types.cpp")'
        div_groundings[type1].append(grounding)


code = f"""#pragma once

#include <math.h>
#include "basic_types.hpp"

/* Add (+) */
{"\n".join(add_ops)}

/* Sub (-) */
{"\n".join(sub_ops)}

/* Mul (*) */
{"\n".join(mul_ops)}

/* TruncDiv (//) */
{"\n".join(truncdiv_ops)}

/* Div (/) */
{"\n".join(div_ops)}
"""

with open("support/basic_types_arith.hpp", "w") as f:
    f.write(code)


code = f"""# Code generated by generate_basictype_ops.py. Do not edit this file directly.

from .grounded import *
from collections import defaultdict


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
            # add (+)
            {f",\n{indent}".join(add_groundings["int8"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["int8"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["int8"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["int8"])},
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
            # add (+)
            {f",\n{indent}".join(add_groundings["int16"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["int16"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["int16"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["int16"])},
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
            # add (+)
            {f",\n{indent}".join(add_groundings["int32"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["int32"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["int32"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["int32"])},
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
            # add (+)
            {f",\n{indent}".join(add_groundings["int64"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["int64"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["int64"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["int64"])},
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
            # add (+)
            {f",\n{indent}".join(add_groundings["uint8"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["uint8"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["uint8"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["uint8"])},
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
            # add (+)
            {f",\n{indent}".join(add_groundings["uint16"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["uint16"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["uint16"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["uint16"])},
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
            # add (+)
            {f",\n{indent}".join(add_groundings["uint32"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["uint32"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["uint32"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["uint32"])},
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
            # add (+)
            {f",\n{indent}".join(add_groundings["uint64"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["uint64"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["uint64"])},
            # truncdiv (//)
            {f",\n{indent}".join(truncdiv_groundings["uint64"])},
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
            # add (+)
            {f",\n{indent}".join(add_groundings["float32"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["float32"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["float32"])},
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
            # add (+)
            {f",\n{indent}".join(add_groundings["float64"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["float64"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["float64"])},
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
            # add (+)
            {f",\n{indent}".join(add_groundings["bool"])},
            # sub (-)
            {f",\n{indent}".join(sub_groundings["bool"])},
            # mul (*)
            {f",\n{indent}".join(mul_groundings["bool"])},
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
        ],
    )


__register_primitive_types()
"""


with open("cyc/grounding/primitive_types.py", "w") as f:
    f.write(code)
