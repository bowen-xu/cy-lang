"""Function declaration lowering."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import replace
from typing import cast

__all__: list[str] = ["FunctionDeclarationLoweringMixin"]

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.grounding.grounding_space import grounding_for_module
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirFor,
    HirFunction,
    HirMatch,
    HirMatchCase,
    HirNewExpr,
    HirNode,
    HirPrimitiveType,
    HirStatement,
    HirTry,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.symbol_identity import FunctionCapability, FunctionInstanceKind
from cyc.hir.traversal import direct_hir_children
from cyc.mir.constructor_cleanup_state import ConstructorCleanupContext
from cyc.mir.dynamic_cleanup import (
    field_assigned_local_names,
    function_has_ref_deref_assignment,
    function_needs_dynamic_cleanup,
    subscript_assigned_local_names,
)
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirCatchClause,
    MirEHRegion,
    MirEndCatchInstr,
    MirInvokeTerminator,
    MirLandingPad,
    MirReportUnraisableInstr,
    MirResumeTerminator,
    MirRethrowTerminator,
    MirThrowTerminator,
    build_catch_landing_sequence,
)
from cyc.mir.exception_abi import ExceptionLoweringMode
from cyc.mir.function_contract import (
    MODULE_INIT_FUNCTION_NAME,
    FunctionCaptureParameterModes,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirModule,
    MirOperand,
    MirVar,
    Opcode,
)
from cyc.mir.prelude_definition_demand import PreludeDefinitionDemand


def _active_function(host: FunctionLoweringHost) -> MirFunction:
    current = cast(MirFunction | None, host._current_func)
    if current is None:
        raise RuntimeError("function lowering requires an active MIR function")
    return current


def _active_block(host: FunctionLoweringHost) -> MirBasicBlock:
    current = cast(MirBasicBlock | None, host._current_block)
    if current is None:
        raise RuntimeError("function lowering requires an active MIR block")
    return current


def _mir_function_has_escaping_unwind(function: MirFunction) -> bool:
    """Check whether the lowered MIR function contains exception terminators that may escape the function boundary."""

    for block in function.blocks.values():
        terminator = block.terminator
        if isinstance(terminator, MirResumeTerminator):
            return True
        if (
            isinstance(terminator, (MirThrowTerminator, MirRethrowTerminator))
            and terminator.unwind_label is None
        ):
            return True
    return False


def _module_exception_type_names(
    host: FunctionLoweringHost,
) -> tuple[tuple[int, str], ...]:
    """Collect the ``(type_id, name)`` entries of the exceptions of the current module.

    These are the built-in exceptions and the classes of the module that derive from
    ``BaseException``. Every destructor wrapper of a module asks for the entries, and
    reading the whole class table for each made the cost grow with the square of the number
    of classes. The entries depend on the classes and the class fields of the module only,
    so they are kept from the tables they were read from until either is replaced or grows.
    """

    classes, class_fields = host._classes, host._class_fields
    memo = host._module_exception_type_names
    names = memo.value_for(classes, class_fields)
    if names is not None:
        return names
    found: set[str] = set(BUILTIN_EXCEPTIONS)
    for class_name in sorted(set(classes) | set(class_fields)):
        if host._exception_class_matches(class_name, "BaseException"):
            found.add(class_name)
    entries: dict[int, str] = {}
    for name in sorted(found):
        type_id = host._type_id(HirUnresolvedType(name=name))
        _ = entries.setdefault(type_id, name)
    names = tuple(sorted(entries.items()))
    memo.read(classes, class_fields, names)
    return names


class FunctionDeclarationLoweringMixin:
    """Encapsulate MIR lowering behavior for declaration_lowering."""

    def _direct_called_functions(
        self: FunctionLoweringHost, func: HirFunction
    ) -> list[HirFunction]:
        called: list[HirFunction] = []
        called_ids: set[int] = set()
        for stmt in self._walk_statements(func.body):
            for expr in self._stmt_expressions(stmt):
                for node in self._walk_expressions(expr):
                    if isinstance(node, HirNewExpr):
                        for ctor in (
                            (node).resolved_ctor,
                            node.resolved_element_constructor,
                        ):
                            if (
                                isinstance(ctor, HirFunction)
                                and id(ctor) not in called_ids
                            ):
                                called_ids.add(id(ctor))
                                called.append(ctor)
                    if not isinstance(node, HirCall):
                        continue
                    for resolved in self._call_target_functions(node):
                        if id(resolved) not in called_ids:
                            called_ids.add(id(resolved))
                            called.append(resolved)
        return called

    def _is_varargs_template(self: FunctionLoweringHost, func: HirFunction) -> bool:
        """Determine whether the function should be lowered solely through fixed-arity parameter instances."""
        if func.specialization.is_instance(FunctionSpecializationKind.VARARGS):
            return False
        if func.specialization.is_template(FunctionSpecializationKind.VARARGS):
            return True
        return any(param.is_args for param in func.params)

    def _is_kwargs_template(self: FunctionLoweringHost, func: HirFunction) -> bool:
        """Determine whether the function should be lowered solely through fixed-keyword instances."""
        if func.specialization.is_instance(FunctionSpecializationKind.KWARGS):
            return False
        if func.specialization.is_template(FunctionSpecializationKind.KWARGS):
            return True
        return any(param.is_kwargs for param in func.params)

    def _is_generic_function_template(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        """Determine whether the generic function remains a template lowered solely via monomorphized instances."""
        return bool(func.generic_params) and not func.specialization.is_instance(
            FunctionSpecializationKind.GENERIC
        )

    def _is_union_param_template(self: FunctionLoweringHost, func: HirFunction) -> bool:
        """Determine whether a function with union parameters still requires lowering via concrete instances."""
        return func.specialization.is_template(
            FunctionSpecializationKind.UNION_PARAMETER
        ) and not func.specialization.is_instance(
            FunctionSpecializationKind.UNION_PARAMETER
        )

    def _is_duck_param_template(self: FunctionLoweringHost, func: HirFunction) -> bool:
        """Determine whether a function with duck-typed parameters still requires lowering via concrete instances."""
        return func.specialization.is_template(
            FunctionSpecializationKind.DUCK_PARAMETER
        ) and not func.specialization.is_instance(
            FunctionSpecializationKind.DUCK_PARAMETER
        )

    def _is_class_constraint_param_template(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        """Determine whether a function with class-constrained parameters still requires lowering via concrete instances."""
        return func.specialization.is_template(
            FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER
        ) and not func.specialization.is_instance(
            FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER
        )

    def _is_signature_only_interface(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        """@interface + ... declarations describe ABI but define no function body."""
        return bool((func).is_interface_abi and (func).is_ellipsis_body)

    def _is_generic_class_template(self: FunctionLoweringHost, cls: HirClass) -> bool:
        return bool(cls.generic_params) and not cls.is_generic_class_instance

    def _is_class_member_alias(self: FunctionLoweringHost, func: HirFunction) -> bool:
        if func.provenance.class_member_order is not None:
            return True
        for cls in self._classes.values():
            for member in cls.members:
                if isinstance(member, HirFunction) and member is func:
                    return True
        return False

    def _lower_class(
        self: FunctionLoweringHost,
        cls: HirClass,
        mir: MirModule,
        demand: PreludeDefinitionDemand,
    ) -> None:
        """Lower class methods as functions with mangled names."""
        for member in cls.members:
            if isinstance(member, HirFunction):
                lower_for_vref = (
                    self._lowered_function_name(member)
                    in (self).function_runtime_vref_reachable_method_names
                )
                if self._is_generic_function_template(member) and not lower_for_vref:
                    continue
                if self._is_kwargs_template(member) and not lower_for_vref:
                    continue
                if self._is_union_param_template(member) and not lower_for_vref:
                    continue
                if (
                    self._is_class_constraint_param_template(member)
                    and not lower_for_vref
                ):
                    continue
                if self._is_duck_param_template(member) and not lower_for_vref:
                    continue
                if self._is_signature_only_interface(member):
                    continue
                if member.provenance.provider_sealed_interface:
                    self._append_external_function_declaration(member, mir, cls=cls)
                    continue
                demand.lower_definition(mir, member, cls)

    def _append_lowered_definition(
        self: FunctionLoweringHost,
        mir: MirModule,
        mir_func: MirFunction,
        *,
        internal: bool,
    ) -> None:
        """Add a lowered definition to the module, marking a prelude definition as its own.

        Args:
            mir: The module being lowered.
            mir_func: The definition that was lowered.
            internal: Whether the definition is a prelude one lowered with internal linkage.
        """

        if internal:
            mir_func.is_internal_linkage = True
            mir_func.is_synthetic_helper = True
        mir.functions.append(mir_func)

    def _lower_method(
        self: FunctionLoweringHost, func: HirFunction, cls: HirClass
    ) -> MirFunction:
        """Lower a method. First param (self) is a struct pointer with no alloca."""
        mangled_name = self._function_abi_symbol_name(
            func,
            fallback_owner_name=cls.name,
        )
        is_destructor = (
            self._method_binds_receiver(func)
            and (func.symbol_identity.source_name or func.source_name or func.name)
            == "__del__"
            and not func.is_ellipsis_body
        )
        if is_destructor:
            body_may_unwind = self._body_exception_effect_summary(
                func.body, func, set()
            ).may_unwind
            if body_may_unwind:
                body_name = f"__cy_dtor_body__{mangled_name}"
                body_mf = self._lower_method_body(
                    func,
                    cls,
                    symbol_name=body_name,
                    source_name=None,
                )
                self._nested_functions.append(body_mf)
                return self._build_destructor_unraisable_wrapper(
                    func,
                    cls,
                    wrapper_name=mangled_name,
                    body_name=body_name,
                )
            direct_mf = self._lower_method_body(
                func,
                cls,
                symbol_name=mangled_name,
                source_name=func.symbol_identity.source_name,
            )
            if _mir_function_has_escaping_unwind(direct_mf):
                body_name = f"__cy_dtor_body__{mangled_name}"
                direct_mf.name = body_name
                direct_mf.source_name = None
                self._nested_functions.append(direct_mf)
                return self._build_destructor_unraisable_wrapper(
                    func,
                    cls,
                    wrapper_name=mangled_name,
                    body_name=body_name,
                )
            return direct_mf
        return self._lower_method_body(
            func,
            cls,
            symbol_name=mangled_name,
            source_name=func.symbol_identity.source_name,
        )

    def _lower_method_body(
        self: FunctionLoweringHost,
        func: HirFunction,
        cls: HirClass,
        *,
        symbol_name: str,
        source_name: str | None,
    ) -> MirFunction:
        """Lower a class method body and return the corresponding MIR function."""
        saved_state = self.capture_function_execution_state()
        method_grounding = saved_state.grounding
        if func.provenance.builtin_module:
            method_grounding = grounding_for_module(func.provenance.builtin_module)
        elif func.provenance.origin_module_name == "std":
            method_grounding = grounding_for_module("std")
        return_type = self._function_effective_return_type(func)
        mf = MirFunction(
            name=symbol_name,
            source_name=source_name,
            owner_type_name=cls.name,
            is_constructor=func.symbol_identity.source_name == "__init__",
            return_type=return_type,
            is_synthetic_helper=(
                func.symbol_identity.instance_kind == FunctionInstanceKind.SYNTHETIC
                or func.provenance.builtin_module is not None
                or func.span is None
                or func.span.is_synthetic
            ),
        )
        mf.debug_source_path = func.provenance.origin_source_path
        mf.debug_span = func.span
        self._configure_function_return_callable_abi(mf, func, return_type)
        mf.is_method = True
        mf.binds_receiver = self._method_binds_receiver(func)
        self._configure_function_exception_abi_metadata(mf, func, is_method=True)
        self._configure_exception_lowering(mf)
        entry = mf.new_block("entry")
        mf.entry_block = entry
        self.apply_function_execution_state(
            replace(
                saved_state,
                current_function=mf,
                current_block=entry,
                variables={},
                cleanup_entries=[],
                cleanup_landing_pads=[],
                by_ref_capture_names=set(),
                capture_parameter_modes=FunctionCaptureParameterModes(),
                current_origin_module=func.provenance.origin_module_name,
                current_hir_function=func,
                grounding=method_grounding,
                match_narrowing_stack=[],
                zero_cost_regions=[],
                dynamic_cleanup_stack=None,
                dynamic_slot_vars={},
                dynamic_scope_marks=[],
                dynamic_region_marks={},
                dynamic_temp_region_depth=0,
                subscript_assigned_names=subscript_assigned_local_names(func),
                array_elem_guard_state={},
                field_assigned_names=field_assigned_local_names(func),
                has_ref_deref_assignment=function_has_ref_deref_assignment(func),
                class_field_guard_state={},
                ref_owner_state={},
                ref_expr_owners={},
            )
        )

        if mf.binds_receiver:
            self._append_method_self_param(func, cls.name)
            user_params = func.params[1:]
        else:
            user_params = func.params
        pending_params = self._append_user_param_vars(user_params)
        self._setup_function_exception_state(mf)
        if function_needs_dynamic_cleanup(func):
            self._init_dynamic_cleanup_stack()
        self._materialize_param_slots(pending_params)
        self._preallocate_implicit_destructure_locals(func)

        field_init_tracking = (
            mf.binds_receiver and (func.source_name or func.name) == "__init__"
        )
        if field_init_tracking:
            self._constructor_initialized_fields_stack.append(set())
            self._push_constructor_cleanup_context(cls.name)
        try:
            if (func).is_ellipsis_body:
                _active_block(self).terminator = MirInstr(opcode=Opcode.TRAP)
            else:
                for stmt in func.body:
                    if _active_block(self).terminator is not None:
                        break
                    self._lower_stmt(stmt)
        finally:
            if field_init_tracking:
                _ = self._constructor_cleanup_context_stack.pop()
                _ = self._constructor_initialized_fields_stack.pop()

        if _active_block(self).terminator is None:
            self._emit_function_exit_cleanups()

        self._terminate_open_function_block()
        self._configure_exception_lowering(mf)
        user_params, user_names = _collect_user_debug_variable_names(func)
        mf.debug_user_param_names = user_params
        mf.debug_local_slots = {
            name: slot for name, slot in self._var_map.items() if name in user_names
        }

        self.apply_function_execution_state(saved_state)
        return mf

    def _build_destructor_unraisable_wrapper(
        self: FunctionLoweringHost,
        func: HirFunction,
        cls: HirClass,
        *,
        wrapper_name: str,
        body_name: str,
    ) -> MirFunction:
        """Generate a thin wrapper for a potentially throwing ``__del__`` that catches and reports exceptions to stderr."""
        saved_state = self.capture_function_execution_state()
        wrapper = MirFunction(
            name=wrapper_name,
            source_name=func.symbol_identity.source_name,
            owner_type_name=cls.name,
            is_constructor=False,
            is_synthetic_helper=True,
            return_type=None,
        )
        wrapper.is_method = True
        wrapper.binds_receiver = True
        wrapper.exception_lowering_mode = ExceptionLoweringMode.ZERO_COST

        entry = wrapper.new_block("entry")
        normal_block = wrapper.new_block("normal")
        landing_block = wrapper.new_block("destructor_unraisable_landing")
        handle_block = wrapper.new_block("destructor_unraisable_handle")
        wrapper.entry_block = entry
        with wrapper.push_synthetic_debug_span():
            self.apply_function_execution_state(
                replace(
                    saved_state,
                    current_function=wrapper,
                    current_block=entry,
                    variables={},
                    cleanup_entries=[],
                    cleanup_landing_pads=[],
                    by_ref_capture_names=set(),
                    capture_parameter_modes=FunctionCaptureParameterModes(),
                    current_origin_module=func.provenance.origin_module_name,
                    current_hir_function=func,
                    match_narrowing_stack=[],
                    zero_cost_regions=[],
                    dynamic_cleanup_stack=None,
                    dynamic_slot_vars={},
                    dynamic_scope_marks=[],
                    dynamic_region_marks={},
                    dynamic_temp_region_depth=0,
                    subscript_assigned_names=set(),
                    array_elem_guard_state={},
                    field_assigned_names=set(),
                    has_ref_deref_assignment=False,
                    class_field_guard_state={},
                    ref_owner_state={},
                    ref_expr_owners={},
                )
            )
            self._append_method_self_param(func, cls.name)
            self_param = wrapper.params[0]
            entry.terminator = MirInvokeTerminator(
                callee=MirOperand(kind="const", value=body_name),
                args=(self_param,),
                normal_label=normal_block.label,
                unwind_label=landing_block.label,
            )
            normal_block.terminator = MirInstr(opcode=Opcode.RET_VOID)

            # Catch uncaught exceptions inside destructors at exit, print to stderr, free user exception payload, and return normally.
            catch_all = MirCatchClause(
                type_name=None,
                type_id=None,
                target_label=handle_block.label,
            )
            landing_pad = MirLandingPad(
                label=landing_block.label,
                cleanup=False,
                catches=[catch_all],
            )
            sequence = build_catch_landing_sequence(
                wrapper,
                landing_block,
                landing_pad=landing_pad,
                catches=(catch_all,),
                unmatched_label=handle_block.label,
                name_prefix="destructor_unraisable",
            )
            wrapper.eh_regions.append(
                MirEHRegion(name="destructor_unraisable", landing_pad=landing_pad)
            )

            self._set_current_block(handle_block)
            handle_block.instructions.append(
                MirReportUnraisableInstr(
                    context=f"{cls.name}.__del__",
                    type_id=sequence.type_id,
                    message_ptr=sequence.message_ptr,
                    message_len=sequence.message_len,
                    exception_type_names=_module_exception_type_names(self),
                )
            )
            self._emit_exception_payload_dynamic_value_cleanup(
                sequence.payload, sequence.type_id
            )
            _active_block(self).instructions.append(MirEndCatchInstr())
            _active_block(self).terminator = MirInstr(opcode=Opcode.RET_VOID)
            self._configure_exception_lowering(wrapper)
        self.apply_function_execution_state(saved_state)
        return wrapper

    def _push_constructor_cleanup_context(
        self: FunctionLoweringHost, class_name: str
    ) -> None:
        self_var = self._var_map.get("self")
        field_flags: dict[str, MirVar] = {}
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        current_func = _active_function(self)
        current_block = _active_block(self)
        for field_name in self._class_fields.get(class_name, {}):
            flag = current_func.new_var(f"{field_name}_initialized")
            flag.type = bool_type
            field_flags[field_name] = flag
            current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=flag))
            current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="const", value=False, type=bool_type),
                    rhs=MirOperand(kind="var", value=flag),
                )
            )
        context = ConstructorCleanupContext(
            class_name=class_name,
            self_var=self_var,
            field_flags=field_flags,
            initialized_fields=set(),
        )
        self._constructor_cleanup_context_stack.append(context)

    def _lower_function(self: FunctionLoweringHost, func: HirFunction) -> MirFunction:
        saved_state = self.capture_function_execution_state()
        function_grounding = saved_state.grounding
        if func.provenance.builtin_module:
            function_grounding = grounding_for_module(func.provenance.builtin_module)
        elif func.provenance.origin_module_name == "std":
            function_grounding = grounding_for_module("std")
        elif func.symbol_identity.has(FunctionCapability.VARIADIC_PRINT):
            function_grounding = grounding_for_module(
                func.name,
                visible_builtin_module=func.symbol_identity.grounding_module,
            )
        return_type = self._function_effective_return_type(func)
        is_entry = func.symbol_identity.has(FunctionCapability.ENTRYPOINT)
        mf = MirFunction(
            # Definitions and calls must consume the same explicit ABI identity. An imported overload
            # may retain a local HIR name while specifying the final symbol via symbol identity;
            # falling back to func.name here would emit mismatched LLVM symbols at call and definition sites.
            name=self._lowered_function_name(func),
            source_name=func.symbol_identity.source_name,
            is_entrypoint=is_entry,
            return_type=return_type,
            is_synthetic_helper=(
                not is_entry
                and (
                    func.symbol_identity.instance_kind == FunctionInstanceKind.SYNTHETIC
                    or func.provenance.builtin_module is not None
                    or func.span is None
                    or func.span.is_synthetic
                )
            ),
        )
        mf.debug_source_path = func.provenance.origin_source_path
        mf.debug_span = func.span
        self._configure_function_return_callable_abi(mf, func, return_type)
        self._configure_function_exception_abi_metadata(mf, func, is_method=False)
        self._configure_exception_lowering(mf)
        entry = mf.new_block("entry")
        mf.entry_block = entry
        self.apply_function_execution_state(
            replace(
                saved_state,
                current_function=mf,
                current_block=entry,
                variables={},
                cleanup_entries=[],
                cleanup_landing_pads=[],
                by_ref_capture_names=set(),
                capture_parameter_modes=FunctionCaptureParameterModes(),
                current_origin_module=func.provenance.origin_module_name,
                current_hir_function=func,
                match_narrowing_stack=[],
                zero_cost_regions=[],
                grounding=function_grounding,
                dynamic_cleanup_stack=None,
                dynamic_slot_vars={},
                dynamic_scope_marks=[],
                dynamic_region_marks={},
                dynamic_temp_region_depth=0,
                subscript_assigned_names=subscript_assigned_local_names(func),
                array_elem_guard_state={},
                field_assigned_names=field_assigned_local_names(func),
                has_ref_deref_assignment=function_has_ref_deref_assignment(func),
                class_field_guard_state={},
                ref_owner_state={},
                ref_expr_owners={},
            )
        )
        self._append_capture_params(func)

        pending_params = self._append_user_param_vars(func.params)
        self._setup_function_exception_state(mf)
        if function_needs_dynamic_cleanup(func):
            self._init_dynamic_cleanup_stack()
        self._materialize_param_slots(pending_params)
        self._preallocate_implicit_destructure_locals(func)

        top_level_eh = (
            self._build_zero_cost_main_uncaught_region()
            if (
                func.symbol_identity.has(FunctionCapability.ENTRYPOINT)
                and self._mir_function_uses_zero_cost_exception_abi(mf)
            )
            else None
        )
        if (func).is_ellipsis_body:
            _active_block(self).terminator = MirInstr(opcode=Opcode.TRAP)
        elif top_level_eh is not None:
            with self._zero_cost_eh_region(top_level_eh):
                self._emit_module_lifecycle_call(MODULE_INIT_FUNCTION_NAME)
                for stmt in func.body:
                    if _active_block(self).terminator is not None:
                        break
                    self._lower_stmt(stmt)
        else:
            if func.symbol_identity.has(FunctionCapability.ENTRYPOINT):
                self._emit_module_lifecycle_call(MODULE_INIT_FUNCTION_NAME)
            for stmt in func.body:
                if _active_block(self).terminator is not None:
                    break
                self._lower_stmt(stmt)

        if _active_block(self).terminator is None:
            self._emit_function_exit_cleanups()

        self._terminate_open_function_block()
        self._configure_exception_lowering(mf)
        user_params, user_names = _collect_user_debug_variable_names(func)
        mf.debug_user_param_names = user_params
        mf.debug_local_slots = {
            name: slot for name, slot in self._var_map.items() if name in user_names
        }
        self.apply_function_execution_state(saved_state)
        return mf

    def _build_zero_cost_main_uncaught_region(
        self: FunctionLoweringHost,
    ) -> MirEHRegion | None:
        current_func = cast(MirFunction | None, self._current_func)
        if current_func is None:
            return None
        landing_block = current_func.new_block("main_uncaught_landing")
        trap_block = current_func.new_block("main_uncaught_trap")
        landing_pad = MirLandingPad(
            label=landing_block.label,
            cleanup=False,
            catches=[
                MirCatchClause(
                    type_name=None, type_id=None, target_label=trap_block.label
                )
            ],
        )
        sequence = build_catch_landing_sequence(
            current_func,
            landing_block,
            landing_pad=landing_pad,
            catches=(
                MirCatchClause(
                    type_name=None, type_id=None, target_label=trap_block.label
                ),
            ),
            unmatched_label=trap_block.label,
            name_prefix="main_uncaught",
        )
        previous_state = self.capture_function_execution_state()
        self.apply_function_execution_state(
            replace(previous_state, current_block=trap_block)
        )
        self._emit_exception_payload_dynamic_value_cleanup(
            sequence.payload, sequence.type_id
        )
        _active_block(self).terminator = MirRethrowTerminator(
            caught_exception=sequence.caught_exception,
            unwind_label=None,
        )
        self.apply_function_execution_state(previous_state)
        return MirEHRegion(
            name="main_uncaught",
            landing_pad=landing_pad,
        )

    def _setup_function_exception_state(
        self: FunctionLoweringHost, mf: MirFunction
    ) -> None:
        if self._mir_function_uses_zero_cost_exception_abi(mf):
            return
        if (mf).exception_lowering_mode == ExceptionLoweringMode.LEGACY_STATE:
            message = "".join(
                (
                    f"{mf.name}: legacy exception state shim has been removed; ",
                    "ordinary functions must use zero-cost exception lowering",
                )
            )
            raise TypeError(message)

        raise TypeError(
            f"unsupported exception lowering mode: {mf.exception_lowering_mode!r}"
        )

    def _configure_exception_lowering(
        self: FunctionLoweringHost, mf: MirFunction
    ) -> None:
        if self._mir_function_uses_zero_cost_exception_abi(mf) and (mf).landing_blocks:
            mf.personality = DEFAULT_EH_PERSONALITY

    def _configure_function_exception_abi_metadata(
        self: FunctionLoweringHost,
        mf: MirFunction,
        func: HirFunction,
        *,
        is_method: bool,
    ) -> None:
        _ = is_method
        mf.exception_lowering_mode = ExceptionLoweringMode.ZERO_COST
        self._annotate_exception_abi_fallback_reason(mf, func)
        self._reject_unsupported_exception_abi_fallback(mf, func)


def _collect_match_pattern_bindings(case: HirMatchCase, out: set[str]) -> None:
    if case.bind_name is not None:
        out.add(case.bind_name)
    for child in (*case.pattern_elements, *case.pattern_fields):
        _collect_match_pattern_bindings(child, out)


def _walk_function_local_hir(body: Sequence[HirStatement]) -> Iterator[HirNode]:
    """Traverse HIR nodes belonging to one function body without entering nested functions."""

    pending: list[HirNode] = list(reversed(body))
    while pending:
        node = pending.pop()
        if isinstance(node, HirFunction):
            continue
        yield node
        children = direct_hir_children(node)
        if children:
            pending.extend(reversed(children))


def _collect_user_debug_variable_names(
    func: HirFunction,
) -> tuple[tuple[str, ...], frozenset[str]]:
    """Extract debug-visible parameter and local variable names from explicit HIR declaration nodes and non-synthetic provenance."""

    user_params = tuple(
        p.name
        for p in func.params
        if not (p.span is not None and p.span.is_synthetic)
    )
    names: set[str] = set(user_params)
    for node in _walk_function_local_hir(func.body):
        if isinstance(node, HirVarDecl):
            if (
                not node.is_implicit_assignment_helper
                and not node.is_synthetic_call_unpack_temp
                and node.span is not None
                and not node.span.is_synthetic
            ):
                names.add(node.name)
        elif isinstance(node, HirFor):
            if node.span is not None and not node.span.is_synthetic:
                names.update(node.targets)
        elif isinstance(node, HirTry):
            if node.span is not None and not node.span.is_synthetic:
                names.update(
                    exc_var
                    for _, exc_var, _ in node.except_clauses
                    if exc_var is not None
                )
        elif (
            isinstance(node, HirMatch)
            and node.span is not None
            and not node.span.is_synthetic
        ):
            for case in node.cases:
                _collect_match_pattern_bindings(case, names)
    return (user_params, frozenset(names))
