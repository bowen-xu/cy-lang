"""Stage implementation for the compiler gate."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


class _CallableStorageWorkspaceState(Protocol):
    """Declare the probe callbacks, temporary directory, and IR evidence map consumed by this stage."""

    tmp_path: Path
    errors: list[str]
    check_vref_dynamic_ref_container_callable_return_immediate_call: Callable[..., None]
    check_top_level_callable_return_immediate_call: Callable[..., None]
    vref_dynamic_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_cref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_ref_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_cref_callable_return_immediate_call_ir_checks: dict[str, bool]


def run(state: _CallableStorageWorkspaceState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    try:
        state.check_vref_dynamic_ref_container_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-container-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                def add_twenty(x: int64) -> int64:\n             "
                + "       return x + 20\n\n                class Provider:\n                 "
                + "   @interface\n                    def get_list(self) -> list[callable[[in"
                + "t64], int64]]: ...\n\n                    @interface\n                    "
                + "def get_dict(self) -> dict[int64, callable[[int64], int64]]: ...\n\n      "
                + "          class Impl:\n                    def get_list(self) -> list[call"
                + "able[[int64], int64]]:\n                        return [inc]\n\n          "
                + "          def get_dict(self) -> dict[int64, callable[[int64], int64]]:\n  "
                + "                      return {1: add_twenty}\n\n                def run(p:"
                + " vref[Provider]) -> int64:\n                    funcs = p.get_list()\n    "
                + "                mapping = p.get_dict()\n                    return funcs[0"
                + "](20) + mapping[1](1)\n\n                def main() -> int64:\n           "
                + "         impl = Impl()\n                    return run(vref[Provider](impl"
                + "))\n                "
            ),
            target=state.vref_dynamic_container_callable_return_immediate_call_ir_checks,
            detail_name="vref_dynamic_container_callable_return_immediate_call",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic container callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_vref_dynamic_ref_container_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-ref-container-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                def add_twenty(x: int64) -> int64:\n             "
                + "       return x + 20\n\n                class Provider:\n                 "
                + "   @interface\n                    def get_list(self) -> ref[list[callable"
                + "[[int64], int64]]]: ...\n\n                    @interface\n               "
                + "     def get_dict(self) -> ref[dict[int64, callable[[int64], int64]]]: ..."
                + "\n\n                class Impl:\n                    funcs: list[callable["
                + "[int64], int64]]\n                    mapping: dict[int64, callable[[int64"
                + "], int64]]\n\n                    def __init__(self):\n                   "
                + "     self.funcs = [inc]\n                        self.mapping = {1: add_tw"
                + "enty}\n\n                    def get_list(self) -> ref[list[callable[[int6"
                + "4], int64]]]:\n                        return ref(self.funcs)\n\n         "
                + "           def get_dict(self) -> ref[dict[int64, callable[[int64], int64]]"
                + "]:\n                        return ref(self.mapping)\n\n                de"
                + "f run(p: vref[Provider]) -> int64:\n                    return p.get_list("
                + ")()[0](20) + p.get_dict()()[1](1)\n\n                def main() -> int64:"
                + "\n                    impl = Impl()\n                    return run(vref[P"
                + "rovider](impl))\n                "
            ),
            target=state.vref_dynamic_ref_container_callable_return_immediate_call_ir_checks,
            detail_name="vref_dynamic_ref_container_callable_return_immediate_call",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic ref container callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_vref_dynamic_ref_container_callable_return_immediate_call(
            state.tmp_path / "vref-dynamic-cref-container-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                def add_twenty(x: int64) -> int64:\n             "
                + "       return x + 20\n\n                class Provider:\n                 "
                + "   @const\n                    @interface\n                    def get_lis"
                + "t(self) -> cref[list[callable[[int64], int64]]]: ...\n\n                  "
                + "  @const\n                    @interface\n                    def get_dict"
                + "(self) -> cref[dict[int64, callable[[int64], int64]]]: ...\n\n            "
                + "    class Impl:\n                    funcs: list[callable[[int64], int64]]"
                + "\n                    mapping: dict[int64, callable[[int64], int64]]\n\n  "
                + "                  def __init__(self):\n                        self.funcs "
                + "= [inc]\n                        self.mapping = {1: add_twenty}\n\n       "
                + "             @const\n                    def get_list(self) -> cref[list[c"
                + "allable[[int64], int64]]]:\n                        return cref(self.funcs"
                + ")\n\n                    @const\n                    def get_dict(self) ->"
                + " cref[dict[int64, callable[[int64], int64]]]:\n                        ret"
                + "urn cref(self.mapping)\n\n                def run(p: vref[Provider]) -> in"
                + "t64:\n                    return p.get_list()()[0](20) + p.get_dict()()[1]"
                + "(1)\n\n                def main() -> int64:\n                    impl = Im"
                + "pl()\n                    return run(vref[Provider](impl))\n              "
                + "  "
            ),
            target=state.vref_dynamic_cref_container_callable_return_immediate_call_ir_checks,
            detail_name="vref_dynamic_cref_container_callable_return_immediate_call",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "vref dynamic cref container callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "variant-method-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class A:\n                    def make(self) -> c"
                + "allable[[int64], int64]:\n                        return inc\n\n          "
                + "      class B:\n                    def make(self) -> callable[[int64], in"
                + "t64]:\n                        return inc\n\n                def run(value"
                + ": variant[A, B]) -> int64:\n                    return value.make()(41)\n"
                + "\n                def main() -> int64:\n                    value: variant"
                + "[A, B] = A()\n                    return run(value)\n                "
            ),
            callable_arg=41,
            target=state.variant_method_callable_return_immediate_call_ir_checks,
            dispatch_kind="variant_method",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "variant method callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "variant-method-ref-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class A:\n                    f: callable[[int64]"
                + ", int64]\n\n                    def __init__(self):\n                     "
                + "   self.f = inc\n\n                    def get(self) -> ref[callable[[int6"
                + "4], int64]]:\n                        return ref(self.f)\n\n              "
                + "  class B:\n                    f: callable[[int64], int64]\n\n           "
                + "         def __init__(self):\n                        self.f = inc\n\n    "
                + "                def get(self) -> ref[callable[[int64], int64]]:\n         "
                + "               return ref(self.f)\n\n                def run(value: varian"
                + "t[A, B]) -> int64:\n                    return value.get()()(41)\n\n      "
                + "          def main() -> int64:\n                    value: variant[A, B] ="
                + " A()\n                    return run(value)\n                "
            ),
            callable_arg=41,
            target=state.variant_method_ref_callable_return_immediate_call_ir_checks,
            dispatch_kind="variant_method",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "variant method ref callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.check_top_level_callable_return_immediate_call(
            state.tmp_path / "variant-method-cref-callable-return-immediate-call",
            (
                "\n                def inc(x: int64) -> int64:\n                    return "
                + "x + 1\n\n                class A:\n                    f: callable[[int64]"
                + ", int64]\n\n                    def __init__(self):\n                     "
                + "   self.f = inc\n\n                    @const\n                    def get"
                + "(self) -> cref[callable[[int64], int64]]:\n                        return "
                + "cref(self.f)\n\n                class B:\n                    f: callable["
                + "[int64], int64]\n\n                    def __init__(self):\n              "
                + "          self.f = inc\n\n                    @const\n                    "
                + "def get(self) -> cref[callable[[int64], int64]]:\n                        "
                + "return cref(self.f)\n\n                def run(value: variant[A, B]) -> in"
                + "t64:\n                    return value.get()()(41)\n\n                def "
                + "main() -> int64:\n                    value: variant[A, B] = A()\n        "
                + "            return run(value)\n                "
            ),
            callable_arg=41,
            target=state.variant_method_cref_callable_return_immediate_call_ir_checks,
            dispatch_kind="variant_method",
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "variant method cref callable return immediate call guard failed: "
            + f"{type(exc).__name__}: {exc}"
        )
