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
        state.check_variant_method_ref_container_callable_return_immediate_call(
            state.tmp_path / "variant-method-container-callable-return-immediate-call",
            "\n                def inc(x: int64) -> int64:\n                    return x + 1\n\n                def add_twenty(x: int64) -> int64:\n                    return x + 20\n\n                class A:\n                    def get_list(self) -> list[callable[[int64], int64]]:\n                        return [inc]\n\n                    def get_dict(self) -> dict[int64, callable[[int64], int64]]:\n                        return {1: add_twenty}\n\n                class B:\n                    def get_list(self) -> list[callable[[int64], int64]]:\n                        return [inc]\n\n                    def get_dict(self) -> dict[int64, callable[[int64], int64]]:\n                        return {1: add_twenty}\n\n                def run(value: variant[A, B]) -> int64:\n                    funcs = value.get_list()\n                    mapping = value.get_dict()\n                    return funcs[0](20) + mapping[1](1)\n\n                def main() -> int64:\n                    value: variant[A, B] = A()\n                    return run(value)\n                ",
            target=state.variant_method_container_callable_return_immediate_call_ir_checks,
            detail_name="variant_method_container_callable_return_immediate_call",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"variant method container callable return immediate call guard failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_variant_method_ref_container_callable_return_immediate_call(
            state.tmp_path
            / "variant-method-ref-container-callable-return-immediate-call",
            "\n                def inc(x: int64) -> int64:\n                    return x + 1\n\n                def add_twenty(x: int64) -> int64:\n                    return x + 20\n\n                class A:\n                    funcs: list[callable[[int64], int64]]\n                    mapping: dict[int64, callable[[int64], int64]]\n\n                    def __init__(self):\n                        self.funcs = [inc]\n                        self.mapping = {1: add_twenty}\n\n                    def get_list(self) -> ref[list[callable[[int64], int64]]]:\n                        return ref(self.funcs)\n\n                    def get_dict(self) -> ref[dict[int64, callable[[int64], int64]]]:\n                        return ref(self.mapping)\n\n                class B:\n                    funcs: list[callable[[int64], int64]]\n                    mapping: dict[int64, callable[[int64], int64]]\n\n                    def __init__(self):\n                        self.funcs = [inc]\n                        self.mapping = {1: add_twenty}\n\n                    def get_list(self) -> ref[list[callable[[int64], int64]]]:\n                        return ref(self.funcs)\n\n                    def get_dict(self) -> ref[dict[int64, callable[[int64], int64]]]:\n                        return ref(self.mapping)\n\n                def run(value: variant[A, B]) -> int64:\n                    return value.get_list()()[0](20) + value.get_dict()()[1](1)\n\n                def main() -> int64:\n                    value: variant[A, B] = A()\n                    return run(value)\n                ",
            target=state.variant_method_ref_container_callable_return_immediate_call_ir_checks,
            detail_name="variant_method_ref_container_callable_return_immediate_call",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"variant method ref container callable return immediate call guard failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_variant_method_ref_container_callable_return_immediate_call(
            state.tmp_path
            / "variant-method-cref-container-callable-return-immediate-call",
            "\n                def inc(x: int64) -> int64:\n                    return x + 1\n\n                def add_twenty(x: int64) -> int64:\n                    return x + 20\n\n                class A:\n                    funcs: list[callable[[int64], int64]]\n                    mapping: dict[int64, callable[[int64], int64]]\n\n                    def __init__(self):\n                        self.funcs = [inc]\n                        self.mapping = {1: add_twenty}\n\n                    @const\n                    def get_list(self) -> cref[list[callable[[int64], int64]]]:\n                        return cref(self.funcs)\n\n                    @const\n                    def get_dict(self) -> cref[dict[int64, callable[[int64], int64]]]:\n                        return cref(self.mapping)\n\n                class B:\n                    funcs: list[callable[[int64], int64]]\n                    mapping: dict[int64, callable[[int64], int64]]\n\n                    def __init__(self):\n                        self.funcs = [inc]\n                        self.mapping = {1: add_twenty}\n\n                    @const\n                    def get_list(self) -> cref[list[callable[[int64], int64]]]:\n                        return cref(self.funcs)\n\n                    @const\n                    def get_dict(self) -> cref[dict[int64, callable[[int64], int64]]]:\n                        return cref(self.mapping)\n\n                def run(value: variant[A, B]) -> int64:\n                    return value.get_list()()[0](20) + value.get_dict()()[1](1)\n\n                def main() -> int64:\n                    value: variant[A, B] = A()\n                    return run(value)\n                ",
            target=state.variant_method_cref_container_callable_return_immediate_call_ir_checks,
            detail_name="variant_method_cref_container_callable_return_immediate_call",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"variant method cref container callable return immediate call guard failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_static_return_narrowing(
            state.tmp_path / "type-object-static-return-isinstance",
            "\n                def inc(x: int64) -> int64:\n                    return x + 1\n\n                class Factory:\n                    @staticmethod\n                    @interface\n                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]: ...\n\n                class Impl:\n                    @staticmethod\n                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:\n                        if use_tuple:\n                            return (inc,)\n                        return [inc]\n\n                def run(t: type[Factory]) -> int64:\n                    value = t.make(True)\n                    if isinstance(value, tuple[callable[[int64], int64]]):\n                        return value[0](41)\n                    return 0\n\n                def main() -> int64:\n                    t: type[Factory] = Impl\n                    return run(t)\n                ",
            callable_arg=41,
            target=state.type_object_static_return_isinstance_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"type-object static return isinstance narrowing guard failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_static_return_narrowing(
            state.tmp_path / "type-object-static-return-not-isinstance",
            "\n                def inc(x: int64) -> int64:\n                    return x + 2\n\n                class Factory:\n                    @staticmethod\n                    @interface\n                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]: ...\n\n                class Impl:\n                    @staticmethod\n                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:\n                        if use_tuple:\n                            return (inc,)\n                        return [inc]\n\n                def run(t: type[Factory]) -> int64:\n                    value = t.make(False)\n                    if not isinstance(value, tuple[callable[[int64], int64]]):\n                        return value[0](40)\n                    return 0\n\n                def main() -> int64:\n                    t: type[Factory] = Impl\n                    return run(t)\n                ",
            callable_arg=40,
            target=state.type_object_static_return_not_isinstance_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"type-object static return not-isinstance narrowing guard failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.check_type_object_static_return_narrowing(
            state.tmp_path / "type-object-static-return-match-binding",
            "\n                def inc(x: int64) -> int64:\n                    return x + 1\n\n                class Factory:\n                    @staticmethod\n                    @interface\n                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]: ...\n\n                class Impl:\n                    @staticmethod\n                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:\n                        if use_tuple:\n                            return (inc,)\n                        return [inc]\n\n                def run(t: type[Factory]) -> int64:\n                    value = t.make(True)\n                    match value:\n                        case tuple[callable[[int64], int64]] as funcs:\n                            return funcs[0](41)\n                        case list[callable[[int64], int64]] as funcs:\n                            return funcs[0](40)\n                    return 0\n\n                def main() -> int64:\n                    t: type[Factory] = Impl\n                    return run(t)\n                ",
            callable_arg=41,
            target=state.type_object_static_return_match_binding_ir_checks,
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"type-object static return match binding guard failed: {type(exc).__name__}: {exc}"
        )
