"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from typing import Any

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


def run(state: Any) -> Any:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    try:
        state.check_type_object_constructor_cref_array_callable_param(
            state.tmp_path / "type-object-constructor-ref-array-callable-param",
            "\n                def inc(x: int64) -> int64:\n                    return x + 1\n\n                class Speaker:\n                    @interface\n                    def speak(self) -> int64: ...\n\n                class Dog:\n                    values: ref[array[tuple[callable[[int64], int64]], 1]]\n\n                    def __init__(self, values: ref[array[tuple[callable[[int64], int64]], 1]]):\n                        self.values = values\n\n                    def get_values(self) -> ref[array[tuple[callable[[int64], int64]], 1]]:\n                        return self.values\n\n                    def speak(self) -> int64:\n                        values = self.get_values()\n                        return values()[0][0](41)\n\n                def make_and_speak(t: type[Speaker]) -> int64:\n                    values: array[tuple[callable[[int64], int64]], 1] = array[tuple[callable[[int64], int64]], 1]([(inc,)])\n                    value = t(ref(values))\n                    if isinstance(value, Dog):\n                        return value.speak()\n                    return 0\n\n                def main() -> int64:\n                    t: type[Speaker] = Dog\n                    return make_and_speak(t)\n                ",
            target=state.type_object_constructor_ref_array_callable_param_ir_checks,
            detail_name="type_object_constructor_ref_array_callable_param",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"type-object constructor ref array callable param guard failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_constructor_cref_array_callable_param(
            state.tmp_path / "type-object-constructor-cref-array-callable-param",
            "\n                def inc(x: int64) -> int64:\n                    return x + 1\n\n                class Speaker:\n                    @interface\n                    def speak(self) -> int64: ...\n\n                class Dog:\n                    values: cref[array[tuple[callable[[int64], int64]], 1]]\n\n                    def __init__(self, values: cref[array[tuple[callable[[int64], int64]], 1]]):\n                        self.values = values\n\n                    def get_values(self) -> cref[array[tuple[callable[[int64], int64]], 1]]:\n                        return self.values\n\n                    def speak(self) -> int64:\n                        values = self.get_values()\n                        return values()[0][0](41)\n\n                def make_and_speak(t: type[Speaker]) -> int64:\n                    values: array[tuple[callable[[int64], int64]], 1] = array[tuple[callable[[int64], int64]], 1]([(inc,)])\n                    value = t(values)\n                    if isinstance(value, Dog):\n                        return value.speak()\n                    return 0\n\n                def main() -> int64:\n                    t: type[Speaker] = Dog\n                    return make_and_speak(t)\n                ",
            target=state.type_object_constructor_cref_array_callable_param_ir_checks,
            detail_name="type_object_constructor_cref_array_callable_param",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"type-object constructor cref array callable param guard failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_constructor_ref_container_callable_param(
            state.tmp_path / "type-object-constructor-ref-container-callable-param",
            "\n                def add20(x: int64) -> int64:\n                    return x + 20\n\n                def add1(x: int64) -> int64:\n                    return x + 1\n\n                class Speaker:\n                    @interface\n                    def speak(self) -> int64: ...\n\n                class Dog:\n                    funcs: ref[list[callable[[int64], int64]]]\n                    mapping: cref[dict[int64, callable[[int64], int64]]]\n\n                    def __init__(self, funcs: ref[list[callable[[int64], int64]]], mapping: cref[dict[int64, callable[[int64], int64]]]):\n                        self.funcs = funcs\n                        self.mapping = mapping\n\n                    def get_funcs(self) -> ref[list[callable[[int64], int64]]]:\n                        return self.funcs\n\n                    @const\n                    def get_mapping(self) -> cref[dict[int64, callable[[int64], int64]]]:\n                        return self.mapping\n\n                    def speak(self) -> int64:\n                        funcs = self.get_funcs()\n                        mapping = self.get_mapping()\n                        return funcs()[0](20) + mapping()[1](1)\n\n                def make_and_speak(t: type[Speaker]) -> int64:\n                    funcs = [add20]\n                    mapping = {1: add1}\n                    value = t(ref(funcs), cref(mapping))\n                    if isinstance(value, Dog):\n                        return value.speak()\n                    return 0\n\n                def main() -> int64:\n                    t: type[Speaker] = Dog\n                    return make_and_speak(t)\n                ",
            target=state.type_object_constructor_ref_container_callable_param_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"type-object constructor ref container callable param guard failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_constructor_ref_container_callable_param(
            state.tmp_path / "type-object-constructor-cref-container-callable-param",
            "\n                def add20(x: int64) -> int64:\n                    return x + 20\n\n                def add1(x: int64) -> int64:\n                    return x + 1\n\n                class Speaker:\n                    @interface\n                    def speak(self) -> int64: ...\n\n                class Dog:\n                    funcs: cref[list[callable[[int64], int64]]]\n                    mapping: ref[dict[int64, callable[[int64], int64]]]\n\n                    def __init__(self, funcs: cref[list[callable[[int64], int64]]], mapping: ref[dict[int64, callable[[int64], int64]]]):\n                        self.funcs = funcs\n                        self.mapping = mapping\n\n                    @const\n                    def get_funcs(self) -> cref[list[callable[[int64], int64]]]:\n                        return self.funcs\n\n                    def get_mapping(self) -> ref[dict[int64, callable[[int64], int64]]]:\n                        return self.mapping\n\n                    def speak(self) -> int64:\n                        funcs = self.get_funcs()\n                        mapping = self.get_mapping()\n                        return funcs()[0](20) + mapping()[1](1)\n\n                def make_and_speak(t: type[Speaker]) -> int64:\n                    funcs = [add20]\n                    mapping = {1: add1}\n                    value = t(cref(funcs), ref(mapping))\n                    if isinstance(value, Dog):\n                        return value.speak()\n                    return 0\n\n                def main() -> int64:\n                    t: type[Speaker] = Dog\n                    return make_and_speak(t)\n                ",
            target=state.type_object_constructor_cref_container_callable_param_ir_checks,
            detail_name="type_object_constructor_cref_container_callable_param",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"type-object constructor cref container callable param guard failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-callable-return-immediate-call",
            "\n                def inc(x: int64) -> int64:\n                    return x + 1\n\n                class Provider:\n                    @interface\n                    def make(self) -> callable[[int64], int64]: ...\n\n                class Impl:\n                    def __init__(self):\n                        pass\n\n                    def make(self) -> callable[[int64], int64]:\n                        return inc\n\n                def run(p: vref[Provider]) -> int64:\n                    return p.make()(41)\n\n                def main() -> int64:\n                    impl = Impl()\n                    return run(vref[Provider](impl))\n                ",
            callable_arg=41,
            target=state.vref_dynamic_callable_return_immediate_call_ir_checks,
            dispatch_kind="vref_dynamic",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"vref dynamic callable return immediate call guard failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-ref-callable-return-immediate-call",
            "\n                def inc(x: int64) -> int64:\n                    return x + 1\n\n                class Provider:\n                    @interface\n                    def get(self) -> ref[callable[[int64], int64]]: ...\n\n                class Impl:\n                    f: callable[[int64], int64]\n\n                    def __init__(self):\n                        self.f = inc\n\n                    def get(self) -> ref[callable[[int64], int64]]:\n                        return ref(self.f)\n\n                def run(p: vref[Provider]) -> int64:\n                    return p.get()()(41)\n\n                def main() -> int64:\n                    impl = Impl()\n                    return run(vref[Provider](impl))\n                ",
            callable_arg=41,
            target=state.vref_dynamic_ref_callable_return_immediate_call_ir_checks,
            dispatch_kind="vref_dynamic",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"vref dynamic ref callable return immediate call guard failed: {type(exc).__name__}: {exc}"
        )
