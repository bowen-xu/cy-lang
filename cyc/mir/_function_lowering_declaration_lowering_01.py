"""Function lowering 的 declaration_lowering 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.symbol_identity import FunctionCapability
from cyc.mir.constructor_cleanup_state import ConstructorCleanupContext
from cyc.mir.functions import (
    DEFAULT_EH_PERSONALITY,
    ExceptionLoweringMode,
    HirCall,
    HirClass,
    HirFunction,
    HirNewExpr,
    HirPrimitiveType,
    MODULE_INIT_FUNCTION_NAME,
    MirCatchClause,
    MirEHRegion,
    MirFunction,
    MirInstr,
    MirLandingPad,
    MirModule,
    MirOperand,
    MirRethrowTerminator,
    MirVar,
    Opcode,
    PrimitiveKind,
    build_catch_landing_sequence,
    grounding_for_module,
)

class _FunctionLoweringDeclarationLowering01:
    """封装 declaration_lowering 相关的 MIR lowering 行为。"""

    def _direct_called_functions(self, func: HirFunction) -> list[HirFunction]:
        called: list[HirFunction] = []
        called_ids: set[int] = set()
        for stmt in self._walk_statements(func.body):
            for expr in self._stmt_expressions(stmt):
                for node in self._walk_expressions(expr):
                    if isinstance(node, HirNewExpr):
                        for ctor in (
                            getattr(node, "resolved_ctor", None),
                            getattr(node, "resolved_elem_ctor", None),
                        ):
                            if isinstance(ctor, HirFunction) and id(ctor) not in called_ids:
                                called_ids.add(id(ctor))
                                called.append(ctor)
                    if not isinstance(node, HirCall):
                        continue
                    for resolved in self._call_target_functions(node):
                        if isinstance(resolved, HirFunction) and id(resolved) not in called_ids:
                            called_ids.add(id(resolved))
                            called.append(resolved)
        return called

    def _is_varargs_template(self, func: HirFunction) -> bool:
        """判断函数是否应仅通过定长参数实例完成 lowering。"""
        if func.specialization.is_instance(FunctionSpecializationKind.VARARGS):
            return False
        if func.specialization.is_template(FunctionSpecializationKind.VARARGS):
            return True
        return any(param.is_args for param in func.params)

    def _is_kwargs_template(self, func: HirFunction) -> bool:
        """判断函数是否应仅通过固定关键字实例完成 lowering。"""
        if func.specialization.is_instance(FunctionSpecializationKind.KWARGS):
            return False
        if func.specialization.is_template(FunctionSpecializationKind.KWARGS):
            return True
        return any(param.is_kwargs for param in func.params)

    def _is_generic_function_template(self, func: HirFunction) -> bool:
        """判断泛型函数是否仍是只由单态实例 lowering 的模板。"""
        return bool(func.generic_params) and not func.specialization.is_instance(
            FunctionSpecializationKind.GENERIC
        )

    def _is_union_param_template(self, func: HirFunction) -> bool:
        """判断 union 参数函数是否仍需通过具体实例 lowering。"""
        return func.specialization.is_template(
            FunctionSpecializationKind.UNION_PARAMETER
        ) and not func.specialization.is_instance(
            FunctionSpecializationKind.UNION_PARAMETER
        )

    def _is_duck_param_template(self, func: HirFunction) -> bool:
        """判断鸭子类型参数函数是否仍需通过具体实例 lowering。"""
        return func.specialization.is_template(
            FunctionSpecializationKind.DUCK_PARAMETER
        ) and not func.specialization.is_instance(
            FunctionSpecializationKind.DUCK_PARAMETER
        )

    def _is_class_constraint_param_template(self, func: HirFunction) -> bool:
        """判断 class 约束参数函数是否仍需通过具体实例 lowering。"""
        return func.specialization.is_template(
            FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER
        ) and not func.specialization.is_instance(
            FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER
        )

    def _is_signature_only_interface(self, func: HirFunction) -> bool:
        """@interface + ... declarations describe ABI but define no function body."""
        return bool(getattr(func, "is_interface_abi", False) and getattr(func, "is_ellipsis_body", False))

    def _is_generic_class_template(self, cls: HirClass) -> bool:
        return bool(cls.generic_params) and not getattr(cls, "_generic_class_instance", False)

    def _is_class_member_alias(self, func: HirFunction) -> bool:
        if func.provenance.class_member_order is not None:
            return True
        for cls in self._classes.values():
            for member in cls.members:
                if isinstance(member, HirFunction) and member is func:
                    return True
        return False

    def _lower_class(self, cls: HirClass, mir: MirModule):
        """Lower class methods as functions with mangled names."""
        for member in cls.members:
            if isinstance(member, HirFunction):
                lower_for_vref = self._lowered_function_name(member) in getattr(
                    self, "_runtime_vref_reachable_method_names", set()
                )
                if self._is_generic_function_template(member) and not lower_for_vref:
                    continue
                if self._is_kwargs_template(member) and not lower_for_vref:
                    continue
                if self._is_union_param_template(member) and not lower_for_vref:
                    continue
                if self._is_class_constraint_param_template(member) and not lower_for_vref:
                    continue
                if self._is_duck_param_template(member) and not lower_for_vref:
                    continue
                if self._is_signature_only_interface(member):
                    continue
                mir_func = self._lower_method(member, cls)
                mir.functions.append(mir_func)

    def _lower_method(self, func: HirFunction, cls: HirClass) -> MirFunction:
        """Lower a method. First param (self) is a struct pointer with no alloca."""
        prev_exc_state = self._exc_state
        prev_origin_module = self._current_function_origin_module
        prev_hir_func = getattr(self, "_current_hir_func", None)
        prev_match_narrowing_stack = list(getattr(self, "_match_narrowing_stack", []))
        prev_zero_cost_eh_regions = self._zero_cost_eh_region_stack
        self._current_function_origin_module = func.provenance.origin_module_name
        self._current_hir_func = func
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        self._match_narrowing_stack = []
        # 本地函数可能在外层函数的 active EH region 中即时 lowering。region label
        # 只属于各自 MirFunction，禁止把外层 landing block 传播给内层函数。
        self._zero_cost_eh_region_stack = []
        return_type = self._function_effective_return_type(func)
        mf = MirFunction(
            name=self._function_abi_symbol_name(
                func,
                fallback_owner_name=cls.name,
            ),
            source_name=func.symbol_identity.source_name,
            owner_type_name=cls.name,
            is_constructor=func.symbol_identity.source_name == "__init__",
            return_type=return_type,
        )
        self._configure_function_return_callable_abi(mf, func, return_type)
        mf.is_method = True
        mf.binds_receiver = self._method_binds_receiver(func)
        self._configure_function_exception_abi_metadata(mf, func, is_method=True)
        self._configure_exception_lowering(mf)
        self._current_func = mf

        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry

        if mf.binds_receiver:
            self._append_method_self_param(func, cls.name)
            user_params = func.params[1:]
        else:
            user_params = func.params
        pending_params = self._append_user_param_vars(user_params)
        self._setup_function_exception_state(mf)
        self._materialize_param_slots(pending_params)
        self._preallocate_implicit_destructure_locals(func)

        field_init_tracking = (
            mf.binds_receiver
            and (func.source_name or func.name) == "__init__"
        )
        if field_init_tracking:
            self._constructor_initialized_fields_stack.append(set())
            self._push_constructor_cleanup_context(cls.name)
        try:
            if getattr(func, "is_ellipsis_body", False):
                self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            else:
                for stmt in func.body:
                    if self._current_block.terminator is not None:
                        break
                    self._lower_stmt(stmt)
        finally:
            if field_init_tracking:
                self._constructor_cleanup_context_stack.pop()
                self._constructor_initialized_fields_stack.pop()

        if self._current_block.terminator is None:
            self._emit_function_exit_cleanups()

        self._terminate_open_function_block()
        self._configure_exception_lowering(mf)

        self._exc_state = prev_exc_state
        self._current_function_origin_module = prev_origin_module
        self._current_hir_func = prev_hir_func
        self._match_narrowing_stack = prev_match_narrowing_stack
        self._zero_cost_eh_region_stack = prev_zero_cost_eh_regions
        return mf

    def _push_constructor_cleanup_context(self, class_name: str) -> None:
        self_var = self._var_map.get("self")
        field_flags: dict[str, MirVar] = {}
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        for field_name in self._class_fields.get(class_name, {}):
            flag = self._current_func.new_var(f"{field_name}_initialized")
            flag.type = bool_type
            field_flags[field_name] = flag
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=flag))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=False, type=bool_type),
                rhs=MirOperand(kind="var", value=flag),
            ))
        context = ConstructorCleanupContext(
            class_name=class_name,
            self_var=self_var,
            field_flags=field_flags,
            initialized_fields=set(),
        )
        self._constructor_cleanup_context_stack.append(context)

    def _lower_function(self, func: HirFunction) -> MirFunction:
        prev_grounding = self._grounding
        prev_exc_state = self._exc_state
        prev_origin_module = self._current_function_origin_module
        prev_hir_func = getattr(self, "_current_hir_func", None)
        prev_match_narrowing_stack = list(getattr(self, "_match_narrowing_stack", []))
        prev_zero_cost_eh_regions = self._zero_cost_eh_region_stack
        self._current_function_origin_module = func.provenance.origin_module_name
        self._current_hir_func = func
        if func.symbol_identity.has(FunctionCapability.VARIADIC_PRINT):
            self._grounding = grounding_for_module(
                func.name,
                visible_builtin_module=func.symbol_identity.grounding_module,
            )
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        self._match_narrowing_stack = []
        # 本地函数可能在外层函数的 active EH region 中即时 lowering。region label
        # 只属于各自 MirFunction，禁止把外层 landing block 传播给内层函数。
        self._zero_cost_eh_region_stack = []
        return_type = self._function_effective_return_type(func)
        mf = MirFunction(
            # 定义与调用必须消费同一个显式 ABI 身份。imported overload
            # 可能保留本地 HIR 名称，同时通过 symbol identity 指定最终符号；
            # 若这里退回 func.name，调用点和定义点会生成不同的 LLVM 符号。
            name=self._lowered_function_name(func),
            source_name=func.symbol_identity.source_name,
            is_entrypoint=func.symbol_identity.has(FunctionCapability.ENTRYPOINT),
            return_type=return_type,
        )
        self._configure_function_return_callable_abi(mf, func, return_type)
        self._configure_function_exception_abi_metadata(mf, func, is_method=False)
        self._configure_exception_lowering(mf)
        self._current_func = mf

        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry
        self._append_capture_params(func)

        pending_params = self._append_user_param_vars(func.params)
        self._setup_function_exception_state(mf)
        self._materialize_param_slots(pending_params)
        self._preallocate_implicit_destructure_locals(func)

        top_level_eh = self._build_zero_cost_main_uncaught_region() if (
            func.symbol_identity.has(FunctionCapability.ENTRYPOINT)
            and self._mir_function_uses_zero_cost_exception_abi(mf)
        ) else None
        if getattr(func, "is_ellipsis_body", False):
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
        elif top_level_eh is not None:
            with self._zero_cost_eh_region(top_level_eh):
                self._emit_module_lifecycle_call(MODULE_INIT_FUNCTION_NAME)
                for stmt in func.body:
                    if self._current_block.terminator is not None:
                        break
                    self._lower_stmt(stmt)
        else:
            if func.symbol_identity.has(FunctionCapability.ENTRYPOINT):
                self._emit_module_lifecycle_call(MODULE_INIT_FUNCTION_NAME)
            for stmt in func.body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(stmt)

        if self._current_block.terminator is None:
            self._emit_function_exit_cleanups()

        self._terminate_open_function_block()
        self._configure_exception_lowering(mf)
        self._grounding = prev_grounding
        self._exc_state = prev_exc_state
        self._current_function_origin_module = prev_origin_module
        self._current_hir_func = prev_hir_func
        self._match_narrowing_stack = prev_match_narrowing_stack
        self._zero_cost_eh_region_stack = prev_zero_cost_eh_regions
        return mf

    def _build_zero_cost_main_uncaught_region(self) -> MirEHRegion | None:
        if self._current_func is None:
            return None
        landing_block = self._current_func.new_block("main_uncaught_landing")
        trap_block = self._current_func.new_block("main_uncaught_trap")
        landing_pad = MirLandingPad(
            label=landing_block.label,
            cleanup=False,
            catches=[MirCatchClause(type_name=None, type_id=None, target_label=trap_block.label)],
        )
        sequence = build_catch_landing_sequence(
            self._current_func,
            landing_block,
            landing_pad=landing_pad,
            catches=(MirCatchClause(type_name=None, type_id=None, target_label=trap_block.label),),
            unmatched_label=trap_block.label,
            name_prefix="main_uncaught",
        )
        previous_block = self._current_block
        self._current_block = trap_block
        self._emit_exception_payload_dynamic_value_cleanup(sequence.payload, sequence.type_id)
        self._current_block.terminator = MirRethrowTerminator(
            caught_exception=sequence.caught_exception,
            unwind_label=None,
        )
        self._current_block = previous_block
        return MirEHRegion(
            name="main_uncaught",
            landing_pad=landing_pad,
        )

    def _setup_function_exception_state(self, mf: MirFunction) -> None:
        if self._mir_function_uses_zero_cost_exception_abi(mf):
            self._exc_state = None
            return
        if getattr(mf, "exception_lowering_mode", None) == ExceptionLoweringMode.LEGACY_STATE:
            raise TypeError(
                f"{mf.name}: legacy exception state shim has been removed; "
                "ordinary functions must use zero-cost exception lowering"
            )

        raise TypeError(f"unsupported exception lowering mode: {mf.exception_lowering_mode!r}")

    def _configure_exception_lowering(self, mf: MirFunction) -> None:
        if (
            self._mir_function_uses_zero_cost_exception_abi(mf)
            and getattr(mf, "landing_blocks", None)
        ):
            mf.personality = DEFAULT_EH_PERSONALITY

    def _configure_function_exception_abi_metadata(
        self,
        mf: MirFunction,
        func: HirFunction,
        *,
        is_method: bool,
    ) -> None:
        mf.exception_lowering_mode = ExceptionLoweringMode.ZERO_COST
        self._annotate_exception_abi_fallback_reason(mf, func)
        self._reject_unsupported_exception_abi_fallback(mf, func)
