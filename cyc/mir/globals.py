"""MIR lowering support for module-level global variables."""

from __future__ import annotations

from collections.abc import Generator, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast, override

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListLiteral,
    HirModule,
    HirNameRef,
    HirNode,
    HirSetLiteral,
    HirType,
    HirVarDecl,
)
from cyc.hir.traversal import walk_hir
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirEHRegion,
    MirLandingPad,
    MirResumeTerminator,
)
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.expression_helper_contract import OptionalCallableAbis
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirGlobalVar,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)
from cyc.mir.std_container_literals import (
    lower_std_container_literal_into_slot,
    std_container_class_for_literal,
)

if TYPE_CHECKING:
    _GlobalVariableHostBase = FunctionLoweringHost
else:

    class _GlobalVariableHostBase:
        pass


__all__: list[str] = [
    "GlobalVariableLoweringMixin",
    "GlobalVariableLoweringOrchestrator",
]


class GlobalVariableLoweringMixin(_GlobalVariableHostBase):
    """Collect module globals and emit current-module initialization stores."""

    def collect_module_globals(self, hir_module: HirModule) -> list[MirGlobalVar]:
        """Collect global declarations of the current module via the public responsibility entry."""

        return GlobalVariableLoweringMixin._collect_module_globals(self, hir_module)

    def collect_module_global_decls(
        self, hir_module: HirModule
    ) -> list[HirVarDecl]:
        """Collect the module global dependency closure via the public responsibility entry."""

        return GlobalVariableLoweringMixin._collect_module_global_decls(self, hir_module)

    def emit_module_global_initializers(self) -> None:
        """Emit module global initialization via the public responsibility entry."""

        GlobalVariableLoweringMixin._emit_module_global_initializers(self)

    def emit_module_global_finalizers(self) -> None:
        """Emit module global finalization cleanup via the public responsibility entry."""

        GlobalVariableLoweringMixin._emit_module_global_finalizers(self)

    @property
    @override
    def _global_var_map(self) -> dict[tuple[str | None, str], MirVar]: ...
    @_global_var_map.setter
    def _global_var_map(self, value: dict[tuple[str | None, str], MirVar]) -> None: ...
    @property
    @override
    def _global_init_stack(self) -> list[tuple[MirVar, HirType | None]]: ...
    @_global_init_stack.setter
    def _global_init_stack(
        self, value: list[tuple[MirVar, HirType | None]]
    ) -> None: ...

    @override
    def _collect_module_globals(self, hir_module: HirModule) -> list[MirGlobalVar]:
        self._global_var_map = {}
        globals_: list[MirGlobalVar] = []
        for decl in self._module_global_decls:
            globals_.append(
                self._register_module_global_decl(decl, hir_module, is_external=False)
            )
        for decl in self._collect_external_module_global_decls(hir_module):
            globals_.append(
                self._register_module_global_decl(decl, hir_module, is_external=True)
            )
        return globals_

    def _register_module_global_decl(
        self,
        decl: HirVarDecl,
        hir_module: HirModule,
        *,
        is_external: bool,
    ) -> MirGlobalVar:
        storage_type = decl.resolved_type or decl.type_annotation
        module_name = self._global_origin_name(decl, hir_module.name)
        mir_var = MirVar(
            name=f"@{module_name}__{decl.name}",
            type=storage_type,
            type_hint=self._class_name_from_type(storage_type),
        )
        callable_abi = self._module_global_callable_abi(decl)
        mir_var.callable_abi = callable_abi
        callable_storage_abi = self._callable_storage_abi_for_clean_signature(
            storage_type
        )
        mir_var.callable_storage_abi = callable_storage_abi
        tuple_elem_callable_abis = self._module_global_tuple_elem_callable_abis(decl)
        mir_var.tuple_elem_callable_abis = tuple_elem_callable_abis
        self._global_var_map[self._global_key(decl)] = mir_var
        return MirGlobalVar(
            name=decl.name,
            symbol=mir_var.name,
            type=storage_type,
            callable_abi=callable_abi,
            callable_storage_abi=callable_storage_abi,
            tuple_elem_callable_abis=tuple_elem_callable_abis,
            is_external_declaration=is_external,
        )

    @override
    def _module_global_callable_abi(self, decl: HirVarDecl) -> str | None:
        if not isinstance(
            self._canonical_type(decl.resolved_type or decl.type_annotation),
            HirFuncType,
        ):
            return None
        target = decl.function_alias_target
        if isinstance(target, HirFunction) and self._callable_target_can_use_clean_abi(
            target
        ):
            return "clean"
        return None

    def _module_global_tuple_elem_callable_abis(
        self, decl: HirVarDecl
    ) -> tuple[str | None, ...] | None:
        return self._tuple_type_callable_abis_for_clean_signature(
            decl.resolved_type or decl.type_annotation
        )

    @override
    def _collect_module_global_decls(self, hir_module: HirModule) -> list[HirVarDecl]:
        seen: set[tuple[str | None, str]] = set()
        result: list[HirVarDecl] = []
        pending: list[HirVarDecl] = []

        def add(decl: HirVarDecl) -> None:
            if not self._is_lowerable_module_global(decl):
                return
            if self._should_externalize_imported_dependency(decl):
                return
            key = self._global_key(decl)
            if key in seen:
                return
            seen.add(key)
            result.append(decl)
            pending.append(decl)

        for decl in hir_module.declarations:
            if isinstance(decl, HirVarDecl):
                add(decl)

        for func in self._iter_lowered_functions(hir_module):
            for decl in self._walk_global_refs(func.body):
                add(decl)
            for param in func.params:
                for decl in self._walk_global_refs(param.class_assign_arguments):
                    add(decl)

        while pending:
            decl = pending.pop()
            if decl.initializer is None:
                continue
            for dep in self._walk_global_refs([decl.initializer]):
                add(dep)

        result.sort(
            key=lambda decl: (
                0
                if self._global_origin_name(decl, hir_module.name) != hir_module.name
                else 1,
                self._global_origin_name(decl, hir_module.name),
                decl.provenance.module_order or 0,
                decl.name,
            )
        )
        return result

    def _collect_external_module_global_decls(
        self, hir_module: HirModule
    ) -> list[HirVarDecl]:
        if not self._externalize_imported_dependencies:
            return []
        seen: set[tuple[str | None, str]] = {
            self._global_key(decl) for decl in self._module_global_decls
        }
        result: list[HirVarDecl] = []

        def add(decl: HirVarDecl) -> None:
            if not self._is_lowerable_module_global(decl):
                return
            if not self._should_externalize_imported_dependency(decl):
                return
            key = self._global_key(decl)
            if key in seen:
                return
            seen.add(key)
            result.append(decl)

        for func in self._iter_lowered_functions(hir_module):
            for decl in self._walk_global_refs(func.body):
                add(decl)
            for param in func.params:
                for decl in self._walk_global_refs(param.class_assign_arguments):
                    add(decl)
        for decl in self._module_global_decls:
            if decl.initializer is None:
                continue
            for dep in self._walk_global_refs([decl.initializer]):
                add(dep)

        result.sort(
            key=lambda decl: (
                self._global_origin_name(decl, hir_module.name),
                decl.provenance.module_order or 0,
                decl.name,
            )
        )
        return result

    def _is_lowerable_module_global(self, decl: HirNode) -> bool:
        if not isinstance(decl, HirVarDecl):
            return False
        if not decl.is_global:
            return False
        if decl.provenance.builtin_module is not None:
            return False
        if decl.name.startswith("__") and decl.name != "__name__":
            return False
        if decl.is_const:
            return False
        if decl.class_alias_target is not None:
            return False
        return decl.type_alias_target is None

    def _iter_lowered_functions(self, hir_module: HirModule) -> Iterator[HirFunction]:
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                if self._should_externalize_imported_dependency(decl):
                    continue
                if decl.symbol_identity.owner_name or self._is_class_member_alias(decl):
                    continue
                if self._is_varargs_template(decl):
                    continue
                if self._is_generic_function_template(decl):
                    continue
                if self._is_union_param_template(decl):
                    continue
                if self._is_class_constraint_param_template(decl):
                    continue
                if self._is_duck_param_template(decl):
                    continue
                if self._is_signature_only_interface(decl):
                    continue
                yield decl
            elif isinstance(decl, HirClass):
                if self._should_externalize_imported_dependency(decl):
                    continue
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        if self._is_generic_function_template(member):
                            continue
                        if self._is_union_param_template(member):
                            continue
                        if self._is_class_constraint_param_template(member):
                            continue
                        if self._is_duck_param_template(member):
                            continue
                        if self._is_signature_only_interface(member):
                            continue
                        yield member

    @override
    def _emit_module_global_initializers(self) -> None:
        self._global_init_stack = []
        for decl in self._module_global_decls:
            if decl.initializer is None:
                continue
            target = self._global_var_map.get(self._global_key(decl))
            if target is None:
                continue
            with self._current_func.push_debug_span(decl.span):
                if self._emit_module_global_constructor_initializer(decl, target):
                    self._mark_module_global_initialized(decl, target)
                    continue
                if self._emit_class_assign_for_decl(decl, target):
                    self._mark_module_global_initialized(decl, target)
                    continue
                value, _ = self._lower_module_global_initializer_expr(decl)
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=value),
                        rhs=MirOperand(kind="var", value=target),
                    )
                )
                self._mark_module_global_initialized(decl, target)
        self._global_init_stack = []

    def _std_container_literal_host(self) -> FunctionLoweringHost:
        return cast(FunctionLoweringHost, cast(object, self))

    def _emit_module_global_constructor_initializer(
        self, decl: HirVarDecl, target: MirVar
    ) -> bool:
        init = decl.initializer
        if isinstance(init, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
            literal_host = self._std_container_literal_host()
            std_cls = std_container_class_for_literal(
                literal_host._classes,
                self._canonical_type(init.resolved_type),
                init,
            )
            if std_cls is not None:
                if self._uses_zero_cost_exceptions() and self._global_init_stack:
                    with self._module_global_cleanup_eh_region(
                        "module_global_container_cleanup"
                    ):
                        lower_std_container_literal_into_slot(
                            literal_host,
                            init,
                            target,
                            std_cls,
                            register_cleanup=False,
                        )
                else:
                    lower_std_container_literal_into_slot(
                        literal_host,
                        init,
                        target,
                        std_cls,
                        register_cleanup=False,
                    )
                return True
        if not isinstance(init, HirCall):
            return False
        if not isinstance(init.callee, HirNameRef):
            return False
        if not isinstance(init.callee.resolved_def, HirClass):
            return False
        class_name = init.callee.resolved_def.name
        ctor = self._resolved_constructor_for_call(init)
        self._emit_constructor_call(
            class_name=class_name,
            self_var=target,
            ctor=ctor,
            args=self._lower_module_global_constructor_arg_exprs(ctor, init),
            unwind_label=self._build_zero_cost_module_global_ctor_cleanup_landing().label
            if ctor is not None and self._uses_zero_cost_exceptions()
            else None,
        )
        return True

    def _lower_module_global_constructor_arg_exprs(
        self, ctor: HirFunction | None, init: HirCall
    ) -> list[MirVar]:
        # Actual arguments are padded with defaults during lowering; the exception region covers the entire evaluation,
        # so any resolved call, conversion, and default expression shares the same global rollback boundary.
        if self._uses_zero_cost_exceptions() and self._global_init_stack:
            with self._module_global_cleanup_eh_region(
                "module_global_ctor_arg_cleanup"
            ):
                return self._lower_constructor_arg_exprs(ctor, init)
        return self._lower_constructor_arg_exprs(ctor, init)

    def _lower_module_global_initializer_expr(
        self, decl: HirVarDecl
    ) -> ExpressionLoweringResult:
        initializer = decl.initializer
        if initializer is None:
            raise TypeError("module global initializer is required")
        # Operators, subscripts, and implicit conversions may also call unwinding functions; wrap
        # the actual lowering directly instead of relying only on explicit call expressions in source.
        if self._uses_zero_cost_exceptions() and self._global_init_stack:
            with self._module_global_cleanup_eh_region("module_global_init_cleanup"):
                return self._lower_expr(initializer)
        return self._lower_expr(initializer)

    @override
    def _emit_module_global_finalizers(self) -> None:
        for decl in reversed(self._module_global_decls):
            target = self._global_var_map.get(self._global_key(decl))
            if target is None:
                continue
            decl_type = self._canonical_type(decl.resolved_type or decl.type_annotation)
            if self._variant_needs_cleanup(decl_type):
                self._emit_variant_destructor_for_addr(target, decl_type)
                continue
            if self._tuple_needs_cleanup(decl_type):
                self._emit_destructor_for_address(target, decl_type)
                continue
            class_name = self._class_name_from_type(decl_type)
            if class_name is None:
                if self._type_needs_cleanup(decl_type):
                    self._emit_destructor_for_address(target, decl_type)
                continue
            self._emit_class_destructor_for_addr(target, class_name)

    def _mark_module_global_initialized(self, decl: HirVarDecl, target: MirVar) -> None:
        decl_type = self._canonical_type(decl.resolved_type or decl.type_annotation)
        if not self._type_needs_cleanup(decl_type):
            return
        self._global_init_stack.append((target, decl_type))

    def _emit_module_global_init_rollback(self) -> None:
        if not self._global_init_stack:
            return
        for target, decl_type in reversed(self._global_init_stack):
            class_name = self._class_name_from_type(decl_type)
            if class_name is not None:
                self._emit_class_destructor_for_addr(target, class_name)
            else:
                self._emit_destructor_for_address(target, decl_type)

    def _build_zero_cost_module_global_ctor_cleanup_landing(self) -> MirBasicBlock:
        cleanup_block = self._current_func.new_block(
            "module_global_ctor_cleanup_landing"
        )
        landing_pad = MirLandingPad(label=cleanup_block.label, cleanup=True)
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        previous_block = self._current_block
        # Temporarily store the current landing block during the module cleanup phase.
        self._current_block = cleanup_block  # pyright: ignore[reportUnannotatedClassAttribute]
        previous_cleanup_landing = self.set_zero_cost_cleanup_landing(True)
        try:
            self._emit_module_global_init_rollback()
            self._current_block.terminator = MirResumeTerminator(landing_pad=landing_pad.result)
        finally:
            _ = self.set_zero_cost_cleanup_landing(previous_cleanup_landing)
            self._current_block = previous_block
        return cleanup_block

    @contextmanager
    def _module_global_cleanup_eh_region(
        self, name: str
    ) -> Generator[None, None, None]:
        landing = self._build_zero_cost_module_global_ctor_cleanup_landing()
        landing_pad = cast(
            MirLandingPad, self._current_func.landing_blocks[landing.label]
        )
        region = MirEHRegion(name=name, landing_pad=landing_pad)
        with self._zero_cost_eh_region(region):
            yield

    @override
    def _module_global_for_decl(self, declaration: HirVarDecl) -> MirVar | None:
        return self._global_var_map.get(self._global_key(declaration))

    def _module_global_for_name(self, name: str) -> MirVar | None:
        current_module = self._current_function_origin_module
        return self._global_var_map.get(
            (current_module, name)
        ) or self._global_var_map.get((None, name))

    def _global_key(self, decl: HirVarDecl) -> tuple[str | None, str]:
        return (decl.provenance.origin_module_name, decl.name)

    def _global_origin_name(self, decl: HirVarDecl, fallback: str) -> str:
        return decl.provenance.origin_module_name or fallback

    def _walk_global_refs(self, nodes: Iterable[HirNode]) -> list[HirVarDecl]:
        refs: list[HirVarDecl] = []
        for node in walk_hir(nodes):
            if not isinstance(node, HirNameRef):
                continue
            target = node.resolved_def
            if isinstance(target, HirVarDecl) and target.is_global:
                refs.append(target)
        return refs


@dataclass(slots=True)
class GlobalVariableLoweringOrchestrator(GlobalVariableLoweringMixin):
    """Explicit dispatch collaborator owning module global lowering entries."""

    host: FunctionLoweringHost

    @override
    def set_zero_cost_cleanup_landing(self, active: bool) -> bool:
        """Toggle the exception cleanup landing state and return the previous state.

        Args:
            active: Whether an exception cleanup landing is being generated.

        Returns:
            The state before toggling.
        """
        return self.host.set_zero_cost_cleanup_landing(active)

    @property
    @override
    def _module_global_decls(self) -> list[HirVarDecl]:
        return self.host._module_global_decls

    @_module_global_decls.setter
    @override
    def _module_global_decls(self, value: list[HirVarDecl]) -> None:
        self.host._module_global_decls = value

    @property
    @override
    def _global_var_map(self) -> dict[tuple[str | None, str], MirVar]:
        return self.host._global_var_map

    @_global_var_map.setter
    @override
    def _global_var_map(self, value: dict[tuple[str | None, str], MirVar]) -> None:
        self.host._global_var_map = value

    @property
    @override
    def _global_init_stack(self) -> list[tuple[MirVar, HirType | None]]:
        return self.host._global_init_stack

    @_global_init_stack.setter
    @override
    def _global_init_stack(self, value: list[tuple[MirVar, HirType | None]]) -> None:
        self.host._global_init_stack = value

    @property
    @override
    def _current_block(self) -> MirBasicBlock:
        return self.host._current_block

    @_current_block.setter
    @override
    def _current_block(self, value: MirBasicBlock) -> None:
        self.host._current_block = value

    @property
    @override
    def _current_func(self) -> MirFunction:
        return self.host._current_func

    @_current_func.setter
    @override
    def _current_func(self, value: MirFunction) -> None:
        self.host._current_func = value

    @property
    @override
    def _current_function_origin_module(self) -> str | None:
        return self.host._current_function_origin_module

    @_current_function_origin_module.setter
    @override
    def _current_function_origin_module(self, value: str | None) -> None:
        self.host._current_function_origin_module = value

    @property
    @override
    def _externalize_imported_dependencies(self) -> bool:
        return self.host._externalize_imported_dependencies

    @_externalize_imported_dependencies.setter
    @override
    def _externalize_imported_dependencies(self, value: bool) -> None:
        self.host._externalize_imported_dependencies = value

    @override
    def _canonical_type(self, typ: HirType | None) -> HirType | None:
        return self.host._canonical_type(typ)

    @override
    def _class_name_from_type(self, typ: HirType | None) -> str | None:
        return self.host._class_name_from_type(typ)

    @override
    def _callable_storage_abi_for_clean_signature(
        self, typ: HirType | None
    ) -> CallableStorageAbi | None:
        return self.host._callable_storage_abi_for_clean_signature(typ)

    @override
    def _callable_target_can_use_clean_abi(
        self, target: HirFunction | None
    ) -> bool:
        return self.host._callable_target_can_use_clean_abi(target)

    @override
    def _emit_constructor_call(
        self,
        *,
        class_name: str,
        self_var: MirVar,
        ctor: HirFunction | None,
        args: list[MirVar],
        unwind_label: str | None = None,
    ) -> None:
        self.host._emit_constructor_call(
            class_name=class_name,
            self_var=self_var,
            ctor=ctor,
            args=args,
            unwind_label=unwind_label,
        )

    @override
    def _lower_constructor_arg_exprs(
        self, ctor: HirFunction | None, call: HirCall
    ) -> list[MirVar]:
        return self.host._lower_constructor_arg_exprs(ctor, call)

    @override
    def _lower_expr(self, expression: HirExpression) -> ExpressionLoweringResult:
        return self.host._lower_expr(expression)

    @override
    def _resolved_constructor_for_call(self, call: HirCall) -> HirFunction | None:
        return self.host._resolved_constructor_for_call(call)

    @override
    def _should_externalize_imported_dependency(self, decl: HirNode) -> bool:
        return self.host._should_externalize_imported_dependency(decl)

    @override
    def _is_class_constraint_param_template(self, func: HirFunction) -> bool:
        return self.host._is_class_constraint_param_template(func)

    @override
    def _is_class_member_alias(self, func: HirFunction) -> bool:
        return self.host._is_class_member_alias(func)

    @override
    def _is_duck_param_template(self, func: HirFunction) -> bool:
        return self.host._is_duck_param_template(func)

    @override
    def _is_generic_function_template(self, func: HirFunction) -> bool:
        return self.host._is_generic_function_template(func)

    @override
    def _is_signature_only_interface(self, func: HirFunction) -> bool:
        return self.host._is_signature_only_interface(func)

    @override
    def _is_union_param_template(self, func: HirFunction) -> bool:
        return self.host._is_union_param_template(func)

    @override
    def _is_varargs_template(self, func: HirFunction) -> bool:
        return self.host._is_varargs_template(func)

    @override
    def _tuple_needs_cleanup(self, value_type: HirType | None) -> bool:
        return self.host._tuple_needs_cleanup(value_type)

    @override
    def _tuple_type_callable_abis_for_clean_signature(
        self, tuple_type: HirType | None
    ) -> OptionalCallableAbis | None:
        return self.host._tuple_type_callable_abis_for_clean_signature(tuple_type)

    @override
    def _type_needs_cleanup(self, value_type: HirType | None) -> bool:
        return self.host._type_needs_cleanup(value_type)

    @override
    def _uses_zero_cost_exceptions(self) -> bool:
        return self.host._uses_zero_cost_exceptions()

    @override
    def _variant_needs_cleanup(self, value_type: HirType | None) -> bool:
        return self.host._variant_needs_cleanup(value_type)

    @override
    def _zero_cost_eh_region(
        self, region: MirEHRegion
    ) -> AbstractContextManager[MirEHRegion]:
        return self.host._zero_cost_eh_region(region)

    @override
    def _emit_class_assign_for_decl(self, decl: HirVarDecl, target: MirVar) -> bool:
        return self.host._emit_class_assign_for_decl(decl, target)

    @override
    def _emit_class_destructor_for_addr(
        self, address: MirVar, class_name: str | None
    ) -> None:
        self.host._emit_class_destructor_for_addr(address, class_name)

    @override
    def _emit_variant_destructor_for_addr(
        self, address: MirVar, variant_type: HirType | None
    ) -> None:
        self.host._emit_variant_destructor_for_addr(address, variant_type)

    @override
    def _std_container_literal_host(self) -> FunctionLoweringHost:
        return self.host

    @override
    def _emit_destructor_for_address(
        self, addr: MirVar, typ: HirType | None
    ) -> None:
        self.host._emit_destructor_for_address(addr, typ)

    @override
    def collect_module_globals(self, hir_module: HirModule) -> list[MirGlobalVar]:
        """Collect global declarations in the current module that need to be materialized."""

        return self._collect_module_globals(hir_module)

    @override
    def collect_module_global_decls(
        self, hir_module: HirModule
    ) -> list[HirVarDecl]:
        """Collect module global declarations and their initialization dependency closure."""

        return self._collect_module_global_decls(hir_module)

    @override
    def emit_module_global_initializers(self) -> None:
        """Emit the module global initialization path."""

        self._emit_module_global_initializers()

    @override
    def emit_module_global_finalizers(self) -> None:
        """Emit the module global finalization cleanup path."""

        self._emit_module_global_finalizers()

    def module_global_for_decl(self, declaration: HirVarDecl) -> MirVar | None:
        """Return the lowered storage corresponding to a module global declaration."""

        return self._module_global_for_decl(declaration)

    def module_global_for_name(self, name: str) -> MirVar | None:
        """Look up lowered global storage in the current module context."""

        return self._module_global_for_name(name)

    def module_global_callable_abi(self, decl: HirVarDecl) -> str | None:
        """Return the projected ABI of a module global callable."""

        return self._module_global_callable_abi(decl)

    def module_global_cleanup_eh_region(
        self, name: str
    ) -> AbstractContextManager[None]:
        """Return the zero-cost cleanup region for module global initialization."""

        return self._module_global_cleanup_eh_region(name)
