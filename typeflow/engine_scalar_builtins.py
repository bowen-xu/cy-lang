"""TypeFlow scalar builtin responsibilities."""

from __future__ import annotations

__all__ = ["ScalarBuiltins"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol, cast

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import (
    FLOAT_PRIMITIVES,
    INTEGER_LIKE_PRIMITIVES,
    INTEGER_PRIMITIVES,
)
from typeflow.engine_model import TypeFlowError
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _ScalarBuiltinsHost(Protocol):
    """Declare the minimal host interface required for scalar builtin inference."""

    max_variant_members: int
    _binop_candidate_types: Callable[..., tuple[TypeKey, ...]]
    _types_support_comparison: Callable[..., bool]
    _infer_static_callable_item: Callable[..., AbstractValue]
    _infer_binop: Callable[..., AbstractValue]
    _modulo_result_type: Callable[..., str]
    _is_static_int_const: Callable[..., bool]
    _const_value_fits_type: Callable[..., bool]
    _tuple_literal_from_values: Callable[..., AbstractValue]
    _type_set_assignable_to: Callable[..., bool]
    _print_call_parts: Callable[
        ..., tuple[list[AbstractValue], AbstractValue | None, AbstractValue | None]
    ]
    _primitive_zero_value: Callable[..., AbstractValue]
    _coerce_numeric_value_to_declared_primitive: Callable[..., AbstractValue | None]
    _primitive_is_numeric: Callable[..., bool]
    _infer_class_bool_overload: Callable[..., AbstractValue | None]
    _infer_dunder_str_method: Callable[..., AbstractValue | None]
    _infer_class_str_overload: Callable[..., AbstractValue | None]
    _infer_class_str_like_overload: Callable[..., AbstractValue | None]

    _check_orderable_candidates: Callable[..., None]
    _static_min_max_value: Callable[..., AbstractValue]
    _infer_pow_call: Callable[..., AbstractValue]
    _infer_pow_mod_call: Callable[..., AbstractValue]
    _pow_mod_result_type: Callable[..., str | None]
    _static_pow_mod_const: Callable[..., object]
    _infer_divmod_call: Callable[..., AbstractValue]
    _infer_ord_call: Callable[..., AbstractValue]
    _infer_chr_call: Callable[..., AbstractValue]
    _is_valid_unicode_scalar: Callable[..., bool]
    _infer_print_call: Callable[..., AbstractValue]
    _check_print_separator: Callable[..., None]
    _direct_primitive_constructor_type: Callable[..., TypeKey | None]
    _infer_direct_primitive_constructor_call: Callable[..., AbstractValue]
    _infer_none_type_constructor_call: Callable[..., AbstractValue]
    _infer_bool_constructor_call: Callable[..., AbstractValue]
    _infer_str_constructor_call: Callable[..., AbstractValue]
    _infer_repr_call: Callable[..., AbstractValue]
    _static_repr_const: Callable[..., object]


class ScalarBuiltins:
    """Infer pow/divmod/ord/chr/print and primitive constructors."""

    def _check_orderable_candidates(
        self: _ScalarBuiltinsHost,
        name: str,
        candidates: tuple[AbstractValue, ...],
    ) -> None:
        candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        supports_comparison = (
            # Cross-responsibility host contract.
            self._types_support_comparison  # pyright: ignore[reportPrivateUsage]
        )
        invalid: list[str] = []
        for left in candidates:
            if left.type_set.is_top:
                continue
            for right in candidates:
                if right.type_set.is_top:
                    continue
                for left_type in left.type_set.members:
                    for expanded_left in candidate_types(left_type):
                        for right_type in right.type_set.members:
                            for expanded_right in candidate_types(right_type):
                                if not supports_comparison(
                                    "<", expanded_left, expanded_right
                                ):
                                    invalid.append(
                                        f"{expanded_left} < {expanded_right}"
                                    )
        if invalid:
            raise TypeFlowError(
                f"{name}(...) values are not orderable: {', '.join(sorted(set(invalid)))}"
            )

    def _static_min_max_value(
        self: _ScalarBuiltinsHost,
        name: str,
        candidates: tuple[AbstractValue, ...],
        *,
        key: AbstractValue | None = None,
        env: TypeEnv,
    ) -> AbstractValue:
        infer_static_item = (
            # Cross-responsibility host contract.
            self._infer_static_callable_item  # pyright: ignore[reportPrivateUsage]
        )
        check_orderable = (
            # Cross-responsibility host contract.
            self._check_orderable_candidates  # pyright: ignore[reportPrivateUsage]
        )
        result = AbstractValue.bottom()
        for candidate in candidates:
            result = result.join(
                candidate.with_type_set(candidate.type_set, origin=name),
                max_members=self.max_variant_members,
            )
        if key is not None:
            keyed_candidates: list[tuple[AbstractValue, AbstractValue]] = []
            for index, candidate in enumerate(candidates):
                key_value = infer_static_item(
                    key,
                    [candidate],
                    env,
                    call_site=f"{name}:key{index}",
                )
                keyed_candidates.append((key_value, candidate))
            check_orderable(f"{name} key", tuple(key for key, _ in keyed_candidates))
            if any(key.const_value is UNKNOWN_CONST for key, _ in keyed_candidates):
                return result
            try:
                chosen = (
                    min(
                        keyed_candidates,
                        key=lambda item: cast(
                            int | float | str | bool, item[0].const_value
                        ),
                    )[1]
                    if name == "min"
                    else max(
                        keyed_candidates,
                        key=lambda item: cast(
                            int | float | str | bool, item[0].const_value
                        ),
                    )[1]
                )
            except (TypeError, ValueError):
                return result
            return chosen.with_type_set(chosen.type_set, origin=name)
        check_orderable(name, candidates)
        if any(candidate.const_value is UNKNOWN_CONST for candidate in candidates):
            return result
        try:
            chosen = (
                min(
                    candidates,
                    key=lambda candidate: cast(
                        int | float | str | bool, candidate.const_value
                    ),
                )
                if name == "min"
                else max(
                    candidates,
                    key=lambda candidate: cast(
                        int | float | str | bool, candidate.const_value
                    ),
                )
            )
        except (TypeError, ValueError):
            return result
        return chosen.with_type_set(chosen.type_set, origin=name)

    def _infer_pow_call(
        self: _ScalarBuiltinsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        infer_pow_mod = (
            # Cross-responsibility host contract.
            self._infer_pow_mod_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_binop = (
            # Cross-responsibility host contract.
            self._infer_binop  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) not in {2, 3}:
            raise TypeFlowError("pow(...) expects 2 or 3 arguments")
        if len(args) == 3:
            return infer_pow_mod(args)
        value = infer_binop("**", args[0], args[1])
        return value.with_type_set(value.type_set, origin="pow")

    def _infer_pow_mod_call(
        self: _ScalarBuiltinsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        pow_result_type = (
            # Cross-responsibility host contract.
            self._pow_mod_result_type  # pyright: ignore[reportPrivateUsage]
        )
        static_pow = (
            # Cross-responsibility host contract.
            self._static_pow_mod_const  # pyright: ignore[reportPrivateUsage]
        )
        base, exp, mod = args
        if base.type_set.is_top or exp.type_set.is_top or mod.type_set.is_top:
            return AbstractValue.unknown(origin="pow")
        result = AbstractValue.bottom()
        invalid: list[str] = []
        for base_type in base.type_set.members:
            for expanded_base in candidate_types(base_type):
                for exp_type in exp.type_set.members:
                    for expanded_exp in candidate_types(exp_type):
                        for mod_type in mod.type_set.members:
                            for expanded_mod in candidate_types(mod_type):
                                result_type = pow_result_type(
                                    expanded_base, expanded_exp, expanded_mod
                                )
                                if result_type is None:
                                    invalid.append(
                                        f"{expanded_base}, {expanded_exp}, {expanded_mod}"
                                    )
                                    continue
                                result = result.join(
                                    AbstractValue.of_type(
                                        result_type,
                                        const_value=static_pow(
                                            base, exp, mod, parse_type(result_type)
                                        ),
                                        origin="pow",
                                    ),
                                    max_members=self.max_variant_members,
                                )
        if invalid:
            raise TypeFlowError(
                "pow(...) with modulo expects integer primitive arguments, got possible "
                + f"type(s): {', '.join(sorted(set(invalid)))}"
            )
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _pow_mod_result_type(
        self: _ScalarBuiltinsHost,
        base_type: TypeKey,
        exp_type: TypeKey,
        mod_type: TypeKey,
    ) -> str | None:
        if (
            base_type not in INTEGER_PRIMITIVES
            or exp_type not in INTEGER_PRIMITIVES
            or mod_type not in INTEGER_PRIMITIVES
        ):
            return None
        modulo_result = (
            # Cross-responsibility host contract.
            self._modulo_result_type  # pyright: ignore[reportPrivateUsage]
        )
        return modulo_result(base_type, mod_type)

    def _static_pow_mod_const(
        self: _ScalarBuiltinsHost,
        base: AbstractValue,
        exp: AbstractValue,
        mod: AbstractValue,
        result_type: TypeKey,
    ) -> object:
        is_static_int = (
            # Cross-responsibility host contract.
            self._is_static_int_const  # pyright: ignore[reportPrivateUsage]
        )
        fits_type = (
            # Cross-responsibility host contract.
            self._const_value_fits_type  # pyright: ignore[reportPrivateUsage]
        )
        if mod.const_value == 0 and is_static_int(mod.const_value):
            raise TypeFlowError("pow(...) modulo by zero")
        if (
            not is_static_int(base.const_value)
            or not is_static_int(exp.const_value)
            or not is_static_int(mod.const_value)
        ):
            return UNKNOWN_CONST
        try:
            value = pow(
                cast(int, base.const_value),
                cast(int, exp.const_value),
                cast(int, mod.const_value),
            )
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            return UNKNOWN_CONST
        return value if fits_type(value, result_type) else UNKNOWN_CONST

    def _infer_divmod_call(
        self: _ScalarBuiltinsHost,
        args: list[AbstractValue],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        infer_binop = (
            # Cross-responsibility host contract.
            self._infer_binop  # pyright: ignore[reportPrivateUsage]
        )
        tuple_from_values = (
            # Cross-responsibility host contract.
            self._tuple_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) != 2:
            raise TypeFlowError("divmod(...) expects 2 arguments")
        site_prefix = call_site or "divmod"
        quotient = infer_binop(
            "//", args[0], args[1], site_key=f"{site_prefix}:quotient"
        )
        remainder = infer_binop(
            "%", args[0], args[1], site_key=f"{site_prefix}:remainder"
        )
        return tuple_from_values([quotient, remainder])

    def _infer_ord_call(
        self: _ScalarBuiltinsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) != 1:
            raise TypeFlowError("ord(...) expects 1 argument")
        value = args[0]
        if not assignable_to(value.type_set, "str"):
            raise TypeFlowError(
                f"ord(...) expects str, got {value.type_set.to_storage_type()}"
            )
        const_value: object = UNKNOWN_CONST
        if isinstance(value.const_value, str):
            if len(value.const_value) != 1:
                raise TypeFlowError("ord(...) expects a single Unicode scalar")
            const_value = ord(value.const_value)
        return AbstractValue.of_type("int64", const_value=const_value, origin="ord")

    def _infer_chr_call(
        self: _ScalarBuiltinsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        is_static_int = (
            # Cross-responsibility host contract.
            self._is_static_int_const  # pyright: ignore[reportPrivateUsage]
        )
        valid_scalar = (
            # Cross-responsibility host contract.
            self._is_valid_unicode_scalar  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) != 1:
            raise TypeFlowError("chr(...) expects 1 argument")
        value = args[0]
        if not assignable_to(value.type_set, "int64"):
            raise TypeFlowError(
                f"chr(...) expects int64, got {value.type_set.to_storage_type()}"
            )
        const_value: object = UNKNOWN_CONST
        if is_static_int(value.const_value):
            if not valid_scalar(value.const_value):
                raise TypeFlowError(
                    f"chr(...) expects a valid Unicode scalar, got {value.const_value!r}"
                )
            const_value = chr(cast(int, value.const_value))
        return AbstractValue.of_type("str", const_value=const_value, origin="chr")

    def _is_valid_unicode_scalar(self: _ScalarBuiltinsHost, value: int) -> bool:
        return 0 <= value <= 0x10FFFF and not 0xD800 <= value <= 0xDFFF

    def _infer_print_call(
        self: _ScalarBuiltinsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        print_parts = (
            # Cross-responsibility host contract.
            self._print_call_parts  # pyright: ignore[reportPrivateUsage]
        )
        infer_str = (
            # Cross-responsibility host contract.
            self._infer_str_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        check_separator = (
            # Cross-responsibility host contract.
            self._check_print_separator  # pyright: ignore[reportPrivateUsage]
        )
        args, sep, end = print_parts(args)
        for arg in args:
            converted = infer_str([arg])
            if converted.type_set.is_bottom:
                return AbstractValue.bottom()
        if sep is not None:
            check_separator(sep, "sep")
        if end is not None:
            check_separator(end, "end")
        return AbstractValue.of_type("NoneType", origin="print")

    def _check_print_separator(
        self: _ScalarBuiltinsHost, value: AbstractValue, name: str
    ) -> None:
        if value.type_set.is_top:
            return
        valid = {parse_type("str"), parse_type("NoneType")}
        invalid = [member for member in value.type_set.members if member not in valid]
        if invalid:
            raise TypeFlowError(
                f"print {name} expects str or NoneType, got possible "
                + f"type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )

    def _direct_primitive_constructor_type(
        self: _ScalarBuiltinsHost, name: str
    ) -> TypeKey | None:
        try:
            typ = parse_type(name)
        except ValueError:
            return None
        if typ in INTEGER_LIKE_PRIMITIVES or typ in FLOAT_PRIMITIVES:
            return typ
        return None

    def _infer_direct_primitive_constructor_call(
        self: _ScalarBuiltinsHost, typ: TypeKey, args: list[AbstractValue]
    ) -> AbstractValue:
        infer_bool = (
            # Cross-responsibility host contract.
            self._infer_bool_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        zero_value = (
            # Cross-responsibility host contract.
            self._primitive_zero_value  # pyright: ignore[reportPrivateUsage]
        )
        coerce_numeric = (
            # Cross-responsibility host contract.
            self._coerce_numeric_value_to_declared_primitive  # pyright: ignore[reportPrivateUsage]
        )
        if typ == parse_type("bool"):
            return infer_bool(args)
        if len(args) > 1:
            raise TypeFlowError(f"{typ}(...) expects 0 or 1 arguments")
        if not args:
            return zero_value(typ)
        coerced = coerce_numeric((typ,), args[0])
        if coerced is None:
            raise TypeFlowError(
                f"{typ}(...) expects numeric primitive, got {args[0].type_set.to_storage_type()}"
            )
        return coerced.with_type_set(coerced.type_set, origin=f"{typ} constructor")

    def _infer_none_type_constructor_call(
        self: _ScalarBuiltinsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        zero_value = (
            # Cross-responsibility host contract.
            self._primitive_zero_value  # pyright: ignore[reportPrivateUsage]
        )
        if args:
            raise TypeFlowError("NoneType(...) expects 0 arguments")
        return zero_value(parse_type("NoneType"))

    def _infer_bool_constructor_call(
        self: _ScalarBuiltinsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        zero_value = (
            # Cross-responsibility host contract.
            self._primitive_zero_value  # pyright: ignore[reportPrivateUsage]
        )
        primitive_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        coerce_numeric = (
            # Cross-responsibility host contract.
            self._coerce_numeric_value_to_declared_primitive  # pyright: ignore[reportPrivateUsage]
        )
        class_bool = (
            # Cross-responsibility host contract.
            self._infer_class_bool_overload  # pyright: ignore[reportPrivateUsage]
        )
        assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) > 1:
            raise TypeFlowError("bool(...) expects 0 or 1 arguments")
        if not args:
            return zero_value(parse_type("bool"))
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin="bool constructor")
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            if primitive_numeric(member):
                coerced = coerce_numeric(
                    (parse_type("bool"),),
                    value.with_type_set(TypeSet.of(member), origin="bool constructor"),
                )
                if coerced is None:
                    invalid.append(member)
                else:
                    result = result.join(
                        coerced.with_type_set(
                            coerced.type_set, origin="bool constructor"
                        ),
                        max_members=self.max_variant_members,
                    )
                continue
            overloaded = class_bool(value, member)
            if overloaded is None:
                invalid.append(member)
                continue
            if not assignable_to(overloaded.type_set, "bool"):
                raise TypeFlowError(
                    "bool(...) method '__bool__' must return bool, "
                    + f"got {overloaded.type_set.to_storage_type()}"
                )
            result = result.join(
                overloaded.with_type_set(
                    overloaded.type_set, origin="bool constructor"
                ),
                max_members=self.max_variant_members,
            )
        if invalid:
            raise TypeFlowError(
                "bool(...) expects numeric primitive or __bool__ "
                + f"method, got {', '.join(str(item) for item in sorted(invalid))}"
            )
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_str_constructor_call(
        self: _ScalarBuiltinsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        dunder_str = (
            # Cross-responsibility host contract.
            self._infer_dunder_str_method  # pyright: ignore[reportPrivateUsage]
        )
        class_str = (
            # Cross-responsibility host contract.
            self._infer_class_str_overload  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) > 1:
            raise TypeFlowError("str(...) expects 0 or 1 arguments")
        if not args:
            return AbstractValue.of_type(
                "str", const_value="", origin="str constructor"
            )
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.of_type("str", origin="str constructor")
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            if member.kind == TypeKind.PRIMITIVE:
                primitive = dunder_str(
                    value.with_type_set(TypeSet.of(member), origin="str constructor"),
                    [],
                )
                if primitive is None:
                    invalid.append(member)
                else:
                    result = result.join(
                        primitive.with_type_set(
                            primitive.type_set, origin="str constructor"
                        ),
                        max_members=self.max_variant_members,
                    )
                continue
            overloaded = class_str(value, member)
            if overloaded is None:
                invalid.append(member)
            else:
                result = result.join(
                    overloaded.with_type_set(
                        overloaded.type_set, origin="str constructor"
                    ),
                    max_members=self.max_variant_members,
                )
        if invalid:
            raise TypeFlowError(
                "str(...) is not valid for possible type(s): "
                + f"{', '.join(str(item) for item in sorted(invalid))}"
            )
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_repr_call(
        self: _ScalarBuiltinsHost, name: str, args: list[AbstractValue]
    ) -> AbstractValue:
        class_str_like = (
            # Cross-responsibility host contract.
            self._infer_class_str_like_overload  # pyright: ignore[reportPrivateUsage]
        )
        static_repr = (
            # Cross-responsibility host contract.
            self._static_repr_const  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) != 1:
            raise TypeFlowError(f"{name}(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.of_type("str", origin=name)
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            narrowed = value.with_type_set(
                TypeSet.of(member), origin=f"{name} receiver"
            )
            if member.kind == TypeKind.CLASS:
                overloaded = class_str_like(name, "__repr__", narrowed, member)
                if overloaded is None:
                    raise TypeFlowError(
                        f"{name}(...) is not valid for class {member}; missing __repr__(self) "
                        + "-> str"
                    )
                if name == "ascii" and isinstance(overloaded.const_value, str):
                    overloaded = replace(
                        overloaded,
                        const_value=overloaded.const_value.encode(
                            "ascii", "backslashreplace"
                        ).decode("ascii"),
                    )
                result = result.join(
                    overloaded.with_type_set(overloaded.type_set, origin=name),
                    max_members=self.max_variant_members,
                )
                continue
            result = result.join(
                AbstractValue.of_type(
                    "str",
                    const_value=static_repr(name, narrowed),
                    origin=name,
                ),
                max_members=self.max_variant_members,
            )
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _static_repr_const(
        self: _ScalarBuiltinsHost, name: str, value: AbstractValue
    ) -> object:
        if value.const_value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        if (
            isinstance(value.const_value, (int, float, str, bool))
            or value.const_value is None
        ):
            return (
                ascii(value.const_value) if name == "ascii" else repr(value.const_value)
            )
        return UNKNOWN_CONST
