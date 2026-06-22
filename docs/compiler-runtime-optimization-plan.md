# Cy Compiler Runtime Optimization Plan

## Purpose

本文是 `todos.md` 中两个 compiler/runtime 性能 TODO 的实施计划文档，保存位置为 `docs/compiler-runtime-optimization-plan.md`。它的目标不是立即修改语言语义，而是把后续需要修改的 compiler、MIR、LLVM codegen、runtime support 和测试路径写清楚，避免之后在局部优化中继续累积临时分支。

对应 TODO：

- `Exception runtime / ABI`：将当前显式异常状态传播模型迁移到类似 C++ 的 zero-cost exception。
- `Grounding / primitive lowering`：将 primitive 内建操作统一 ground 到必须 inline 的 builtin function，而不是绕过语义层直接落到 MIR opcode 或 runtime call。

详细计划拆分为两个专题文档：

- `docs/zero-cost-exception-abi-plan.md`：异常 ABI 迁移计划，重点说明显式 `ExceptionState*` 为什么污染热路径，以及如何分阶段迁移到表驱动栈展开。
- `docs/clean-dynamic-dispatch-abi-plan.md`：callable / vref dynamic dispatch 的 clean ABI 子计划，重点说明旧 thunk / wrapper ABI 如何迁移到 indirect `invoke`。
- `docs/grounding-inline-builtins-plan.md`：grounding / inline builtin 计划，重点说明 primitive operator 为什么要保持语义层统一，同时在 LLVM 层强制退化为原生指令。

本文保留两个专题的总览和状态同步；实际实施时应优先更新对应专题文档，再把关键状态同步回本文和 `records.md`。

## Plan Deliverables

这两个 TODO 对应三个层级的文档：

- `todos.md`：只记录待办摘要、背景一句话和专题计划链接，不承载详细设计。
- `docs/zero-cost-exception-abi-plan.md`：异常 ABI 专题计划，回答“为什么显式 `ExceptionState*` 会拖慢热路径、目标 zero-cost EH 长什么样、需要改哪些模块、按什么顺序迁移、如何验收”。
- `docs/clean-dynamic-dispatch-abi-plan.md`：dynamic dispatch 子计划，回答“当前 callable/vref wrapper 为什么仍携带 `ExceptionState*`、clean callable/vref thunk 长什么样、如何把动态调用接入 indirect `invoke`”。
- `docs/grounding-inline-builtins-plan.md`：grounding / inline builtin 专题计划，回答“为什么 primitive operator 不能直接落 MIR opcode、为什么也不能保留 runtime call、如何通过 `GroundedFunction + alwaysinline LLVM body` 同时保证语义统一和机器码干净”。

后续实际开发时，以两个专题计划作为修改清单；本文只作为总览和状态同步入口。若实现过程中发现阶段顺序、风险边界或验收方式需要调整，应先更新对应专题计划，再同步本文的 `Current Status` 和 `records.md`。

## Execution Rule

后续实现按“主线先闭环，细节后收口”推进：

- 每个阶段先选择已经合法、能影响真实热路径或用户可见语义的纵切，例如普通函数调用、direct method/constructor call、基础 `try/except`、clean callable 参数/返回、基础 vref dynamic call、primitive inline residual check。
- 对尚未稳定或语义层当前拒绝的组合，不把它们作为主线阻塞项。例如当前 `set[callable]` 仍被语义层判定为不可 hash，因此不应为了 clean container ABI 在本阶段强行展开。
- 复杂边界必须显式归类：要么是已完成并有 executable 回归的 clean path，要么是保守 legacy shim / unsupported boundary，并写清楚删除条件。
- 每次实现以一条可执行回归和一条 IR 形态检查收尾。只有当主线退化、真实异常语义失败或 Fibonacci/primitive residual call 回归时，才打断当前阶段去处理细节。

当前 exception ABI 的阶段门槛不是“穷尽所有异常语法组合”，而是先让普通函数 / direct call / method / constructor / 基础 `raise` / 基础 `try/except` / 基础 cleanup 默认进入 clean zero-cost 路径，并让旧 `ExceptionState*` 只出现在明确 legacy shim 或 unsupported boundary。复杂 `finally` override、深层 callable/vref/container storage、完整 payload ownership 和析构期异常策略后置；它们需要可搜索边界和删除条件，但不再阻塞主线闭环。

当前剩余工作按两层推进：

- 主线闭环：继续压缩高频用户路径上的 explicit ABI，包括 direct/dynamic call、constructor failure cleanup、owned result/vref bridge 和 catch/finally 中仍可证明安全的 clean dispatch。这个阶段的完成标准是热路径函数默认干净，`__cy_legacy_exc_state` / `call_exc_flag` 只出现在 legacy bridge 或明确 unsupported boundary。
- 长尾收口：再逐项删除复杂 payload ownership、析构期异常策略、深层 callable/vref/container storage 和更复杂 `finally` override 的 legacy 边界。这个阶段不应反过来阻塞主线闭环。

当前补充：sequence / iterator protocol fast-path support 判定已删除迁移期 `allow_legacy_bridge` 参数。protocol helper 是否可进入 zero-cost fast path 只由 helper 自身是否支持 clean ABI 决定；vref receiver 或非 vref receiver 不再在 support 判定层携带“允许 legacy bridge”的特殊分支。legacy explicit protocol helper 仍应作为 unsupported boundary 或明确 legacy slot 边界处理，而不是在 fast-path support 层被放行。

当前补充：constructor state metadata 的 backend 通道也已删除。`NEW_OBJECT` / `NEW_ARRAY` codegen 不再读取 `ctor_exception` 或 `elem_ctor_exception`，也不再通过 `_append_constructor_exception_args()` 给 constructor 追加旧 hidden `ExceptionState*` 参数；数组元素 constructor 失败 cleanup 不再依赖 codegen 中的显式 flag 检查分支，而是使用 MIR 已生成的 zero-cost constructor invoke / landingpad cleanup。对应 helper/token 由 residual audit 禁止回流。

当前补充：clean dynamic dispatch 的当前函数策略入口已集中到 `ExceptionAbiContextMixin._current_function_can_use_clean_dynamic_dispatch()`。该 helper 只在当前 MIR 函数真实使用 zero-cost exception ABI 时返回 true，不再把“没有 explicit-state marker”或“没有当前函数”误当作 clean dispatch 能力。vref method call、vref sequence protocol、vref iterator protocol，以及 type-object static / constructor table dispatch 不再各自散落 `current_uses_explicit_abi` 或 explicit mode 判断；legacy vref slot 已收缩为 layout / unsupported-stub 库存，不再作为 lowering 可调用出口。非 vref iterator 的 `StopIteration` 分流由 zero-cost iterator EH layout 负责，不再依赖 iterator-local legacy state。

当前补充：legacy exception state candidate gate 已退役。此前的 `ExceptionAbiContextMixin._legacy_exception_state_for_current_function()` 用于区分 zero-cost catch/finally 临时 state 与真实 legacy function state；随着 vref legacy state、iterator-local state 和 explicit-state iterator propagation 出口删除，iterator method lowering 不再传递 candidate `exc_state`，只在当前函数本身仍是 authorized legacy ABI 且目标 helper 可能 unwind 时诊断 unsupported boundary。该 helper 已进入 removed-symbol 门禁，不能作为新的 legacy state 授权入口恢复。

当前补充：raw-buffer dict/set 的 class key hash/equality callback 不再为 legacy explicit-state method 分配本地 `hash_cb_exc_state`，也不再做 callback 后 flag trap。`__hash__` / `__eq__` wrapper 只接受 clean zero-cost method signature；若目标仍带 hidden exception-state 参数，codegen 会直接诊断为 unsupported boundary，要求前序 method ABI 迁移为 clean。

当前补充：两个无生产调用者的旧 ABI helper 已删除并纳入防回流门禁：`LLVMTypeCodegenMixin._llvm_direct_function_type()` 不再保留“direct function pointer 默认追加 hidden exception state”的死入口；`exception_state_slot()` 不再作为旧 state dict slot 访问 API 暴露。后续需要表达 callable/function signature 时必须显式选择 clean callable type、legacy callable type，或通过 recursive callable storage metadata 计算 layout，不能再使用这些默认 explicit-state helper。

当前补充：callable codegen 的旧泛化 helper 也已收口命名。`_llvm_function_type()` / `_llvm_callable_type()` 改为 `_llvm_legacy_callable_function_type()` / `_llvm_legacy_callable_type()`；仍未删除的 legacy callable layout 必须以 legacy 名义被调用，普通代码不能再通过泛化 helper 隐式拿到带 exception-state 参数的 callable function pointer layout。旧 helper 名已纳入 residual audit / compiler-runtime gate 的 removed internal symbols。

当前补充：generic `_llvm_type(HirFuncType)` 的 top-level fallback 已关闭。普通 LLVM type lowering 遇到 callable type 会直接诊断，要求调用方显式选择 `_llvm_callable_type_for_abi(..., clean=True/False)`；legacy callable signature 内部改为通过 `_llvm_legacy_signature_type()` 这类命名 helper 进入。tuple / variant legacy 对照 layout 仍作为兼容库存保留，后续继续按 recursive callable storage metadata 收紧深层 fallback。

当前补充：tuple layout 的深层 fallback 顺序已收紧。`_llvm_tuple_type_for_abi()` 若发现 tuple child 已有 `CallableStorageAbi`，会优先通过 `_llvm_type_for_callable_storage_abi()` 消费该 child metadata，再允许 legacy fallback。这先解决“metadata 已经存在但 tuple fallback 仍可能绕过”的主线问题；无 metadata 的深层 callable storage 仍作为库存，后续按 container / variant / cleanup family 分批迁移。

当前补充：legacy signature 内部的 variant / union layout 也已显式化。`_llvm_legacy_signature_type()` 遇到 variant family 时会调用 `_llvm_legacy_variant_type()`，并对 member 递归使用 legacy signature 计算 payload size；这样 legacy 库存路径不再依赖 generic `_llvm_type()` 间接处理 callable member。普通 top-level callable 仍必须显式选择 ABI。

当前补充：legacy callable signature 内部使用的旧 explicit exception-state 参数类型也已从通用 HIR type lowering 中移出。`LegacyExplicitState` 不再作为 `HirUnresolvedType` 被 `_llvm_type()` 识别；残留 legacy callable function pointer layout 只能通过私有 `_llvm_legacy_exception_state_type()` / `_llvm_legacy_exception_state_param_type()` 构造 LLVM 字面 layout。这避免普通 lowering 或未来 helper 重新借用 fake HIR type 生成 hidden-state ABI。

当前补充：codegen 中的 `clean=False` legacy callable layout 入口已删除。`_legacy_callable_thunk()` 不再生成旧 callable thunk，而是作为 backend unsupported boundary 直接拒绝；`vref_wrappers.py::_legacy_callable_type_for_clean_vref_rejection()` 若需要 legacy 对照 layout，会显式调用 `_llvm_legacy_callable_type()`，只用于 clean/legacy callable 参数、返回值或 tuple element 混用时立即拒绝。其它 codegen 入口不得再通过 `clean=False` 重新获得旧 callable layout。compiler/runtime gate 会扫描整个 codegen 目录并要求 `clean=False` 不回流。

当前补充：普通 callable value 生成和间接调用入口也已从 legacy 分支形态中移出。函数指针值、闭包值和 indirect callable call 现在先验证 source/destination/storage 已证明 clean；否则直接报 legacy callable unsupported boundary。clean 路径固定使用 clean thunk / clean callable LLVM type，不再在这些主线入口内通过局部 `clean` 变量回退 legacy thunk 或 legacy callable layout。

当前补充：dynamic dispatch / recursive storage ABI 的 helper symbol identity 已改为稳定 ABI hash。clean callable thunk type key、closure capture copy/release helper suffix、variant hash/eq/dtor wrapper 的 member ABI suffix 与 type key、container cleanup dtor helper suffix，以及 overloaded vref wrapper/stub slot suffix，都不再使用 Python 进程随机 `hash()`，variant wrapper type key 也不再只依赖清洗后的 `repr(type)`。这些名字不仅是调试符号，也承担 `_func_cache` / wrapper identity 的事实源；因此需要 deterministic hash 来保证同一 ABI layout 可复现、不同 ABI layout 不撞缓存。

当前补充：普通 `dict.values()` / `dict.items()` view、`dict.iterator` key iterator 和 dict view iterator 已纳入 zero-cost fast-path 类型支持。此前 direct `for value in values.values()` 这类内联 view 可以通过，但 `view = values.values(); for value in view`、`it = iter(values)` 或 view/iterator 持有返回的临时 dict 时，会在函数级支持性判定中被误判为 `unsupported_body_or_dynamic_abi_boundary`。现在 support scanner 会按底层 dict 的 key/value runtime storage 支持情况判断这些 view/iterator 类型，允许普通 int64、可 clean cleanup 的 class value 以及已支持的 runtime container element 继续保持 clean zero-cost ABI。

当前补充：`array[callable]` direct loop target 已纳入 clean callable ABI 主线。此前 `for f in values` 中 `values: array[callable[[...], ...], N]` 会因为 `HirFor` support scanner 先扫描 body 中的 `f(...)`、再登记 loop target，而被误判为 `unsupported_body_or_dynamic_abi_boundary`。现在 `HirFor` 分支会先为 body context 登记 loop target，再用该 context 检查语句表达式和 body；runtime callable scanner 与 clean iterator construction scanner 同步消费 `callable_array` / `callable_array_iterator` 上下文。`callable_storage_abi` gate 用 `array_callable_loop_context_preserves_clean_abi` 锁住该顺序和 array context 传播，executable 回归覆盖 stack `array[callable]` loop 中的 clean indirect `invoke`。

当前补充：`array[callable]` loop target clean context 也已覆盖 active EH 的 catch body 和 finally cleanup body。`except MyError` 内 `for f in values: f(...)`、以及 `finally` 内 `for f in values: print(f(...))` 都会继承 before-try 的 array clean storage fact；support scanner、nested return-control-flow scanner 和 `_lower_try()` 分派都必须消费 `callable_array` / `callable_array_iterator`，否则会被 `array_callable_loop_context_preserves_clean_abi` 和 executable 回归拦截。finally cleanup landing 会真实执行 finally body 并生成 clean indirect `invoke`，不再出现函数级 support 放行但 lowering 跳过 finally body 的错误路径。

当前补充：顶层 callable value boundary 也开始只接受 clean metadata。`CALLABLE_COPY` / `CALLABLE_FREE`、direct call 参数、`invoke` 参数和普通 store 中的 callable value copy/free 都会先验证 value/storage 已证明 clean；否则报 unsupported boundary。底层 copy/free/dtor helper 的 `clean` 参数仍保留给深层 storage cleanup 库存，但顶层普通 value boundary 不再用它作为 legacy fallback。

当前补充：深层 storage 的代表入口也开始从 legacy fallback 中拆出。`list[callable]` element retain 和 `tuple[callable]` element copy 若没有 clean metadata 会直接报 unsupported boundary；clean 情况固定使用 clean callable copy。底层 callable copy/free helper 和 callable destructor wrapper 也已改为 `clean=False` 直接拒绝，内部固定使用 clean callable layout。通用 `_llvm_param_type()` 不再接受 `clean_callable` 布尔参数；callable 参数类型必须使用 clean / legacy 命名 helper。生产 codegen 中已无 `clean=clean` / `clean=clean_callable` 形式的变量式 callable layout 选择。

当前补充：zero-cost call-site cleanup 判定已集中到 `ExceptionAbiContextMixin._current_function_uses_zero_cost_call_cleanup()`。direct call、operator call、constructor call、attribute/method call、variant/type-object dispatch 的 owned argument materialization 不再用 `_exc_state is None` 判断；zero-cost catch/finally 中的临时 catch state 不能阻止 call-site cleanup landing 生成。legacy explicit-state function 仍不会走这条 zero-cost cleanup 路径。

当前补充：当前 MIR function 是否使用 zero-cost exception ABI 的策略读取已集中到 `ExceptionAbiContextMixin._mir_function_uses_zero_cost_exception_abi()` / `_current_function_uses_zero_cost_exception_abi()`。参数 clean callable metadata、main uncaught EH region、函数入口 exception state setup 和 personality 配置不再直接读 enum 或 `.name == "ZERO_COST"`，后续 destructor cleanup invoke / dynamic dispatch cleanup 扩展只应通过 context helper 判断当前函数 ABI。

当前补充：`LEGACY_STATE` mode 已不再启用旧 hidden-state ABI。`_setup_function_exception_state()` 遇到 `LEGACY_STATE` 会直接诊断为已删除的 legacy shim；函数 lowering 不再存在任何授权字段或 helper 可以追加 `__cy_legacy_exc_state` 参数。audit / profiler 仍会把手工 MIR 中实际带 `%__cy_legacy_exc_state` 参数的函数报告为 `hidden-state-param`，否则 `LEGACY_STATE` 只作为 disabled legacy inventory 暴露。

当前补充：vref backend 不再自动分配本地 legacy exception state，也不再接受 lowering 传入 legacy `exception_state` metadata。non-clean dynamic `VREF_CALL` 会直接诊断为 invalid lowering；zero-cost caller 和任何残留 LEGACY_STATE caller 都必须迁移到 clean vref slot 或报 unsupported boundary。为保持 clean 主线闭合，clean vref method 返回 `callable[...]` 时会标记为 clean callable ABI，clean vref wrapper 的 callable 返回类型也使用 clean callable layout；真实方法若仍返回 legacy callable layout，clean vref wrapper 会明确拒绝该 mixed return ABI，要求 actual method return ABI 迁移为 clean 或由 lowering 阶段诊断为 unsupported boundary，而不是让 caller回退 legacy state。

当前补充：vref method pointer extraction 也不再接受 legacy slot metadata。`extract_method_ptr` lowering 目前只生成 clean vref ABI；backend 遇到非 clean metadata 会直接报 unsupported boundary，并且 clean path 固定从 clean slot 数组取 wrapper function pointer，不再保留 legacy slot function type 分支。legacy vtable slot array 仍作为 ABI/layout 库存存在，但不能通过 method pointer extraction 变成可调用出口。

当前补充：non-clean vref path 的诊断已前移到 MIR lowering。普通 vref method call、vref sequence protocol 和 vref iterator protocol 若不能使用 clean vref slot，会直接作为 unsupported legacy vref boundary 报错，不再生成带或不带 explicit state metadata 的 `VREF_CALL` 等待 backend 处理。非 vref iterator 的 `StopIteration` 分流由 zero-cost iterator EH layout 负责，不再依赖 iterator-local legacy state。

当前补充：iterator `__next__` 是否走 zero-cost 专用 EH layout 不再由 `_exc_state is not None` 判断。zero-cost catch/finally lowering 中的临时 catch state 不能把 `__next__` 推回 iterator-local explicit state；旧 iterator-state lowering 路径已删除。`StopIteration` 专用分流仍保留，但它现在只能通过 zero-cost iterator EH layout 表达。

当前补充：iterator protocol method call 本身也使用同一 ABI gate。zero-cost catch/finally 中的临时 state 不再能让 vref `__iter__` / iterator method 走 legacy vref slot，也不会让普通 clean iterator helper 误触发 legacy iterator-state 诊断。旧 iterator-local state 路径已删除；不能进入 clean vref slot 或 zero-cost iterator EH layout 的 path 应在 lowering 阶段诊断为 unsupported boundary。

当前补充：iterator-local exception propagation helper 已删除。`iterator_loops.py` 不再分配 `iter_exc_state`，`iterator_exceptions.py` 也不再作为 legacy iterator dispatch mixin 存在；zero-cost iterator 的非 `StopIteration` 异常直接通过 iterator EH layout 传播到当前 EH region 或 caller unwinder。

当前补充：`legacy callable -> clean callable` adapter 已从普通 direct/invoke call 参数边界、clean vref wrapper callable return 边界，以及 vref legacy slot callable 参数边界删除。若 legacy callable value 被传给 clean callable 参数，backend 会明确拒绝，要求前序 lowering 把 source/storage 迁移到 clean ABI 或诊断为 unsupported boundary；vtable eager 生成 legacy slot 时，legacy slot array 只保留 erased ABI 形状和 slot count，entry 为 null，不再生成任何带旧 `ExceptionState*` 签名的 stub；clean slot 仍正常服务 zero-cost caller。clean vref wrapper 也不再桥接 legacy actual method：若 clean slot 对应 actual method 仍是 legacy signature，会生成 clean unsupported stub，而不是在 wrapper 内分配本地 legacy exception state。legacy slot 调 clean actual method 的真实 wrapper/adapter 也已删除；legacy slot array 不再捕获 C++ carrier exception 写回旧 `ExceptionState*`。`_call_arg_needs_legacy_to_clean_callable_adapter()`、`_emit_legacy_callable_to_clean_callable_value()`、`_legacy_callable_clean_adapter_fn()`、adapter copy/release/env helper、clean-wrapper legacy-actual exception check helper、legacy vref slot wrapper/adapter helper、legacy slot function type helper、legacy slot unsupported stub helper 和对应 LLVM label/name 已移入禁止回流清单；`legacy_callable_adapter_inventory` 现在必须为空。

## Cross-TODO Dependency

这两个 TODO 相互独立，但会在同一条热路径上同时显现：

- `grounding -> always-inline builtin` 解决 primitive 操作是否会退化为 runtime call 的问题。它应该先保持稳定，因为 Fibonacci、循环和数值计算样例会大量触发 `+`、`-`、比较和 conversion；如果这些操作残留 call，就会干扰 exception ABI 的性能判断。
- `zero-cost exception ABI` 解决普通函数调用是否携带 hidden exception state 和调用后 flag check 的问题。它是更大的 ABI / runtime / control-flow 改造，实施时必须保证 primitive inline 结果不回退。
- 最终性能验收必须同时检查两类残留：一类是 `__cy_legacy_exc_state`、`call_exc_flag`、`invoke` 等异常正常路径噪音；另一类是 `_add_*`、`_sub_*`、`_truncdiv_*`、`_mod_*` 等 inline primitive residual call。

推荐实施顺序是先守住 Plan B 的 inline builtin 回归线，再继续扩大 Plan A 的 zero-cost EH 覆盖面。若某个 zero-cost EH 切片需要临时调整 primitive lowering，必须同步运行 Plan B 的 residual-call 检查，避免把性能问题从异常 ABI 转移回 primitive runtime call。

## References

实施前应同时参考以下文档和代码入口：

- `todos.md`：当前两个待办事项的源头。
- `docs/architecture.md`：compiler pipeline、grounding、support/runtime 的整体结构。
- `docs/compiler-pipeline.md`：HIR、MIR、grounding、LLVM codegen 的实际流水线。
- `docs/mir.md`：MIR opcode、异常控制流和后续 EH model 的位置。
- `docs/grammar.md`：异常、函数调用、operator overload、class value cleanup 等用户可见语义。
- `cyc/mir/exception_abi.py`：当前显式异常 ABI 的主要判断入口。
- `cyc/mir/exceptions.py`：当前 `raise`、`try/except/finally` lowering。
- `cyc/codegen/inline_builtins.py`：primitive inline builtin body 的集中生成入口。
- `generate_basictype_ops.py` 与 `cyc/grounding/primitive_types.py`：primitive grounding metadata 的生成与注册。

这两项都来自同一个性能对比结论：Cy 当前已经能接近 C++，但热路径仍被 ABI 和 lowering 设计拖住。后续优化不应只靠局部 peephole，而应把底层模型理顺。

## Current Status

截至本文：

- 完整 zero-cost exception 尚未实现。
- 当前主线 baseline 已经建立：`tools/audit_exception_abi_residuals.py` 扫描 compiler source 时，显式异常 ABI 残留只剩 `cyc/mir/exception_abi.py` 中的中心定义 token；根目录 `*.cy`、`examples/**/*.cy`、`web/examples/**/*.cy` 和 `builtins/*.cy` 的 84 个 Cy 文件审计均为 clean（MIR explicit functions = 0，LLVM legacy markers = 0）。这意味着普通样例、学习站点示例、内建样例和 Fibonacci 热路径已经不再依赖 hidden `ExceptionState*`，剩余工作应按“删除/缩小 legacy shim 与 unsupported boundary”推进，而不是继续把普通函数调用、基础异常、基础 dynamic dispatch 当成未闭合主线。
- Cy source audit 还会记录每个文件的 `legacy_callable_storage_targets` 库存，并在 totals 中汇总 `legacy_callable_storage_targets`。默认样例集当前为 0；总门禁要求该值为 0 且 `legacy_callable_storage_target_counts` 为空。这样即使某个文件暂时没有落成 explicit-state 函数，只要重新引入需要旧 callable storage ABI 的 target，也会在 A7 主线门禁中暴露。
- Exception ABI residual audit 也已支持 `--summary-json <path>`。JSON 中会同时记录 compiler source residual 分类、未分类 token、Cy 文件 audit totals、per-file clean/legacy/error 状态、explicit fallback reasons 和 legacy marker counts，适合后续把 A8 的 legacy boundary 删除进度接入 CI 或 release gate。
- Exception ABI residual audit 的 compiler-source 扫描可用 `--enforce-source-budget` 作为硬门禁。当前 compiler source residual 已从 19 个收紧到 0；`central_hidden_state_param`、`central_exception_state_layout`、`central_explicit_mode_policy`、`central_exception_state_bridge_args` 和兜底 `central_abi_definition` 预算均为 0。这意味着旧 explicit ABI token 重新进入 compiler source 时，必须先明确归类和调整迁移预算，否则 audit CLI 和总门禁会失败。
- Exception ABI residual audit 现在还会做 AST 级 legacy explicit-state API 使用范围检查。已删除的 public/helper 入口由 removed-API banned set 显式拒绝：`append_exception_state_args`、`exception_lowering_mode_for_zero_cost_support`、`_function_exception_lowering_mode`、`_set_explicit_exception_state_abi_marker`、`hidden_exception_param_vars`、`exception_state_slots`、`exception_state_slot`、`uses_explicit_exception_state_abi`、`function_requires_explicit_exception_state_fallback` 等旧 ABI API 不应再从 `cyc.mir.exception_abi` 导入、重新定义或作为 MIR 内部策略入口恢复；违规会写入 JSON 的 `legacy_exception_abi_api_usage` 并让 CLI 失败。该 JSON 也会输出 `removed_imports` / `removed_function_defs` inventory，总门禁会要求关键旧 API 仍在 inventory 中，避免 scanner 退化成空检查后误报 green。同时 audit summary 会输出 `legacy_exception_abi_boundary_policy.allowed_reasons`；总门禁要求它精确等于 `[]`。`legacy_callable_storage_target` 现在只作为库存和 unsupported 边界暴露，不再是允许生成旧 hidden-state ABI 的 fallback reason。
- `tools/compiler_runtime_optimization_gate.py` 是当前 compiler/runtime 总门禁入口：它组合 exception ABI residual audit、Fibonacci 性能/IR guard、primitive support guard、callable storage ABI guard、destructor policy guard，以及真实仓库 root 下 `cy` driver 存在时追加的 external lifecycle cleanup guard。combined gate 现在要求 exception audit summary 明确给出 boolean `passed`，并直接校验 `compiler_source.total == 0`、`compiler_source.uncategorized == []`、`legacy_exception_abi_api_usage.total == 0`、`source_residual_budget_violations == []`；同时要求 `cy_sources.totals` 存在、被审计 Cy 文件数为正、`explicit_files` / `marker_files` / `error_files` / `explicit_functions` / `legacy_shim_disabled_functions` / `marker_hits` 全部为 0，且 `explicit_fallback_reasons` / `legacy_marker_counts` 为空。Fibonacci summary 必须明确给出 boolean `ratio.passed`。Callable storage ABI guard 会确认递归 `CallableStorageAbi` 能表达超出 fixed-depth adapter 的深层 callable storage，并能投影 list/set/ref 的代表性迁移字段；这证明递归 metadata 基础设施未退回 fixed-depth-only，但不等于 full dynamic storage migration 已完成。Destructor policy guard 会确认 `__del__` 中 direct raise、direct 普通 helper、owner `@staticmethod` helper、语法 `self.method()`、显式 `ref(self)` receiver method 及其简单 borrowed alias chain、显式 `cref(self)` receiver 及其简单 borrowed alias chain 调用 `@const` method、受支持 self-method helper body 内的显式 borrowed self receiver method、`self.field.method()`、本地 constructor receiver method、本地 constructor receiver 字段 method、本地 constructor receiver 无 cleanup 风险字段值 alias method 和本地 constructor receiver alias chain method 抛出的异常都可以通过 cleanup `invoke` 传播并保持 clean EH IR，同时确认普通 self value alias、cleanup-owning 字段值 alias、`cref(self)` 调用非 const method，以及 helper / method 内隐藏 restricted boundary 仍被拒绝；其中 helper 内的 `try/finally` 和手动 `del ref` 也明确视为 restricted cleanup/unwind boundary，不能被当成 destructor no-unwind helper 放行。静态 no-unwind helper 调用仍生成 clean destructor IR，且这些路径均不含 `__cy_legacy_exc_state` / `call_exc_flag`。External lifecycle guard 会构建 dependency-source 样例并检查 externalized IR，锁住代表性 imported nested-owned cleanup 的 normal/unwind 与 by-value 参数 ownership 路径；CLI 输出会显式报告 `External lifecycle cleanup: passed/failed`，combined summary 中会写入 `external_lifecycle_passed` evidence。缺字段、schema 不完整、compiler source residual / legacy API violation / budget violation 存在，或 Cy totals 非 clean，都会被视为门禁失败，避免子工具 JSON 损坏或内容过稀疏时被误判为通过。该门禁也已接入 `.github/workflows/compiler-runtime-optimization.yml`，在 push / pull_request / workflow_dispatch 上安装 `requirements.txt` 和 clang 后运行，并上传 combined JSON summary artifact。
- External lifecycle guard 的当前代表覆盖面包括五条主线：一是 imported dependency 返回 `list[dict[int64, Box]]`、`dict[int64, list[Box]]` 或 `dict[int64, variant[list[Box], int64]]` 后，本模块 normal/unwind scope exit 会真实释放 nested owner，其中 `dict[list]` 样例锁住外层 dict 与 inner list cleanup，`dict[variant[list]]` 样例锁住 dict value 内 active variant member 的 list cleanup；二是 dependency 返回 `tuple[set[Box]]` 或 `array[list[Box], N]` 后，本模块 normal/unwind scope exit 会释放 tuple/array 承载的 external runtime container，并用 executable 退出码证明 container element destructor callback 真实运行；三是 `variant[list[Box], int64]` 作为本地 scope owner 时，normal/unwind scope exit 会释放 active variant member 中的 owned list 并触发 dependency `Box` destructor；四是 `list[dict[int64, Box]]`、`dict[int64, list[Box]]`、`dict[int64, variant[list[Box], int64]]`、`list[tuple[Box]]`、`tuple[set[Box]]`、`array[list[Box], N]`、`variant[Box, int64]` 和 `variant[list[Box], int64]` 返回值进入 by-value 参数槽后，normal return 和 callee unwind 都会释放 transferred/copy owner；这些 runtime container / variant 参数路径都要求 caller `main` 不生成重复 `call_exception_cleanup`，variant 参数路径还要求 callee 清理 active member；五是 source-import executable 会真实运行 dependency module-global `Box` constructor，并通过一个 throwing destructor probe 确认 dependency module-global `Box.__del__` 会在 source-import executable 的 fini 阶段运行；standalone dependency module-global 也会生成 clean `__cy_module_init` / `__cy_module_fini` IR，init 通过 `invoke` 调 constructor、带 module-global cleanup landing 并在 unwind 时 `resume`，fini 调 destructor，且整段 IR 不含 `__cy_legacy_exc_state` / `call_exc_flag`。module-global init rollback 也已进入 gate：若第二个 global constructor 抛异常，`__cy_module_init` 的 cleanup landing 必须析构此前已初始化的 global 并继续 `resume`。这仍是 representative gate，不等于所有 imported module / module-global / dependency cleanup 组合已经穷尽。
- 当前补充：External lifecycle guard 继续加入 `tuple[dict[int64, list[Box]]]` 和 `array[list[Box], N]` 的 normal/unwind scope-exit 与 by-value 参数槽代表样本。`tuple[dict[list]]` 样本锁住 tuple 承载 dict、dict value inner list 和 external `Box` destructor 的组合 cleanup；`array[list]` 样本锁住 fixed-size array value container 的元素 cleanup、inner list free 和 external `Box` destructor declaration/call。参数槽路径还要求 caller 不生成重复 `call_exception_cleanup`。为支持 externalized main module 中没有 imported class layout declaration 的 `array[list[Box]]`，MIR 会从 externalized dependency function signature 中收集 runtime-container element value type 的 origin，MirModule 将 `Box -> dep` 传给 codegen；codegen 仅把这类 external value type 用作 container element cleanup，声明并调用 `dep__Box____del__`。这仍是 representative gate，不代表 external lifecycle matrix 已穷尽。
- 当前补充：External lifecycle guard 现在也覆盖 `list[tuple[Box]]` 的 normal/unwind scope-exit 路径。dependency 返回的 list 在本模块 scope 退出时必须使用 tuple dtor 清理 tuple element、释放 outer list，并调用 external `dep__Box____del__`；unwind 路径还要求 clean `invoke` / `resume` 接入 zero-cost cleanup，整份 IR 不得出现 `__cy_legacy_exc_state` 或 `call_exc_flag`。这和此前已覆盖的 `list[tuple[Box]]` by-value 参数槽形成一组，分别证明“本地 scope owner”和“参数 ownership transfer”两条路径。
- 当前补充：Dependency module lifecycle 的 clean ABI guard 也开始检查函数头本身。`dependency_module_global_lifecycle_ir` 要求 `__cy_module_init()` 和 `__cy_module_fini()` 都是 no-arg clean signature；`dependency_module_global_rollback_ir` 要求 rollback 场景的 `__cy_module_init()` 也是 no-arg clean signature。这样 module init/fini 不只是“IR 中没有 `__cy_legacy_exc_state` / `call_exc_flag` token”，还要证明 lifecycle entry point 没有重新携带 hidden exception-state 参数。
- 当前补充：Dependency module-global runtime container owner 也进入 lifecycle guard。`items: list[Box] = [Box()]` 这类 dependency global 会在 source-import executable 的 fini 阶段触发 list element destructor；standalone dependency IR 还要求 `__cy_module_fini()` 是 no-arg clean signature、调用 `Box.__del__` 并释放 `cy_list_free`，整段 IR 不含 legacy exception state 或 `call_exc_flag`。若随后另一个 dependency global constructor 抛异常，`__cy_module_init()` 的 rollback landing 也必须清理已初始化的 global list：调用 element `Box.__del__`、执行 `cy_list_free`，然后 `resume`。这把 module-global cleanup 从单个 class value 扩展到 runtime container owner 的 normal fini 与 init rollback 两条路径。
- 当前补充：Dependency module-global nested runtime container owner 也进入 lifecycle guard。`items: dict[int64, list[Box]] = {1: [Box()]}` 会在 normal fini 和 init rollback 两条路径中清理 outer dict、调用 value list dtor、释放 inner list，并触发 `Box.__del__`；对应 IR 还要求 module lifecycle entry point 保持 no-arg clean signature 且不含 legacy exception state / `call_exc_flag`。这把 external lifecycle 的 module-global 覆盖从单层 list 扩展到 dict value nested list。
- 当前补充：Dependency module-global active variant owner 也进入 lifecycle guard。`item: variant[list[Box], int64] = variant[list[Box], int64]([Box()])` 会在 normal fini 和 init rollback 中检查 active member tag，清理 active list member，触发 `Box.__del__` 并释放 `cy_list_free`；rollback 路径还要求 `Fails.__init__` 通过 `invoke` 接入 `module_global_ctor_cleanup_landing` 后再 `resume`。这覆盖了 module-global owner 中 union/variant active member 的 external lifecycle cleanup。
- 当前补充：Dependency module-global fixed-size array owner 也进入 lifecycle guard。`items: array[list[Box], 1] = array[list[Box], 1]([[Box()]])` 会在 normal fini 和 init rollback 中按 address-owned array aggregate 清理元素，释放 inner list，并触发 `Box.__del__`；rollback 路径同样要求 `Fails.__init__` 经 `invoke` 接入 module-global cleanup landing 后 `resume`，且整段 dependency module IR 保持 no-arg clean lifecycle signature、无 legacy exception state / `call_exc_flag`。这修复了 address destructor 入口漏处理 `HirArrayType` 导致 array module global finalizer / rollback 为空的问题。
- 当前补充：Dependency module-global tuple-owned set 也进入 lifecycle guard。`items: tuple[set[Box]] = ({Box()},)` 会在 normal fini 和 init rollback 中通过 tuple aggregate cleanup 释放 inner set；set lifecycle callback 负责触发 `Box.__del__`。由于 destructor 调用不在 lifecycle 函数体内直接展开，gate 同时要求 source-import executable 的 fini probe 非零退出、standalone module IR 中存在 `Box.__del__` callback 调用、`__cy_module_fini` / rollback landing 调用 `cy_set_free`，并保持 no-arg clean lifecycle signature、无 legacy exception state / `call_exc_flag`。
- 当前补充：Dependency module-global tuple-owned dict/list 也进入 lifecycle guard。`items: tuple[dict[int64, list[Box]]] = ({1: [Box()]},)` 会在 normal fini 和 init rollback 中通过 tuple aggregate cleanup 释放 outer dict；dict value lifecycle callback 负责释放 inner list 并触发 `Box.__del__`。gate 同时要求 source-import executable 的 fini probe 非零退出、standalone module IR 中存在 `Box.__del__` callback 调用和 `cy_list_free`，`__cy_module_fini` / rollback landing 调用 `cy_dict_free`，并保持 no-arg clean lifecycle signature、无 legacy exception state / `call_exc_flag`。
- 当前补充：Destructor policy guard 不只检查源码 scanner 是否递归收集 `match` pattern binding 名称，也加入了真实编译负例。`h = Helper()` 建立的 local-constructor receiver proof 在 `case (Box as h,)` 中必须被 case-local type inference flow 清除；否则 `h.fail()` 会错误沿用外层 proof。`__del__ -> self.outer()` 的 nested helper 场景也必须通过 support scanner 拒绝同类 shadowed receiver。总门禁现在要求 `match_pattern_bindings_clear_flow_receiver_proofs`、`rejects_match_pattern_binding_shadowed_receiver` 和 `rejects_nested_helper_match_pattern_binding_shadowed_receiver` 同时通过。
- primitive grounding lookup 已从 per-lookup linear scan 收口为模块级缓存：`all_primitive_functions()` 返回 `_PRIMITIVE_FUNCTIONS` 缓存 tuple，`GroundingSpace.function()` 通过 `_PRIMITIVE_FUNCTION_BY_NAME` 查找 primitive method name / C symbol；`primitive_method_function()` 通过 `_PRIMITIVE_METHOD_BY_SIGNATURE` 做 exact signature lookup，并用 `_PRIMITIVE_SINGLE_METHOD` 保留单 overload / 无 arg fallback 语义。registry 枚举入口也同步缓存：`all_grounded_functions()` 返回 `_ALL_GROUNDED_FUNCTIONS`，`support_sources()` 返回 `_SUPPORT_SOURCES`，`primitive_methods()` 返回只读 `_PRIMITIVE_METHODS`。该变更不改变 inline primitive runtime IR，但减少编译期重复扫描大 registry、method overload tuple、support source set 的成本，并避免兼容导出调用方误改全局 primitive method snapshot；总门禁新增 `primitive_grounding_lookup_index` source guard，防止 grounding 查询和 registry 枚举重新回到遍历所有 primitive overload 的实现或暴露可变 method cache。
- primitive support artifact 的 registry count 现在要求内部一致：顶层 inline primitive symbol count、代表性 operator O0 inline body summary 的 registry count，以及 O1/O2/O3 optimized residual summary 的 registry count 必须相同。这样总门禁不仅要求 residual checker 运行，还要求 O0 body 检查和优化后残留扫描确实基于同一份 registry-derived symbol 集合。
- callable storage ABI guard 现在还包含 backend layout / signature 消费检查。除递归 model 和 fixed-depth 投影外，内部 recording codegen 会验证 `ref[variant[tuple[callable], list[callable]]]` 和 `tuple[variant[tuple[callable], list[callable]]]` 的 LLVM type lowering 确实把 `CallableStorageAbi.variant(...)` 传入 variant layout helper；tuple layout 中按 child 读取 callable/ref/tuple metadata 的入口也收口到 `tuple_child_callable_storage_metadata()`，避免 `_llvm_tuple_type_for_abi()` 单独手写 indexed child projection。codegen 侧 `ref` 和 `array` child ABI 读取也分别收口到 `ref_inner_callable_storage_abi()` 和 `array_element_callable_storage_abi()`，避免 type/list/dict lowering 各自直接 `child("ref")` / `child("array")`。MIR list / dict value / set element projection 继续由 `_list_element_callable_storage_abi()`、`_dict_value_callable_storage_abi()` 和 `_set_element_callable_storage_abi()` 统一读取；MIR tuple element projection 同步收口到 `_tuple_child_callable_storage_abi()` / `_tuple_child_callable_storage_abis()`，tuple loop target、dynamic tuple subscript、tuple element address、static tuple subscript scanner 和 tuple literal construction 不再各自直接 `child_at("tuple", index)` 或 `children_for("tuple")`。MIR variant member projection也收口到 `_variant_member_callable_storage_abi()` / `_variant_member_callable_storage_abis()`；MIR ref pointee 和 array element projection 同步收口到 `_ref_inner_callable_storage_abi()` / `_array_element_callable_storage_abi()`，clean-storage matching、ref projected metadata 和 array child matching 不再直接散写 `child("ref")` / `child("array")`。codegen 侧 variant member ABI tuple 展开收口到 `variant_member_callable_storage_abis()`，单个 member 读取和 nested variant ABI normalize 使用 `variant_member_callable_storage_abi()`，不再在 `variant.py` / `container_utils.py` 直接 `children_for("variant")` 或 indexed `child_at("variant", ...)`。该 guard 也会覆盖 clean vref wrapper return signature、type-object static return signature 和 callable thunk variant return wrapper，确保这些 dynamic wrapper / witness-table / callable thunk 返回边界同样消费 recursive storage metadata。这能防止 recursive metadata 仍存在但 ref/tuple/variant pointee layout、MIR list/dict/set/tuple/variant/ref/array projection 或 dynamic signature 消费点退回默认 `_llvm_type(...)` / 分散 child indexing。
- callable storage ABI 的 child 访问也已收口到 recursive model API。生产代码读取单子节点或 indexed member 时必须通过 `CallableStorageAbi.child()`、`child_at()` 或 `children_for()`，不再直接访问 `.children`，也不再通过 `getattr(..., "children", ...)` 绕过模型 API。`callable_storage_abi` 总门禁会扫描 `cyc/codegen` 和 `cyc/mir`，除 `cyc/mir/callable_storage_abi.py` 模型自身外，任何重新出现的 `.children` 或 `getattr(..., "children", ...)` 访问都会写入 `recursive_child_accessor_external_violations` 并让 gate 失败。这样后续继续迁移 storage projection / cleanup boundary 时，不会重新散写 fixed-depth 或 tuple/variant child indexing 逻辑。
- closure capture 的 variant / union 边界已纳入 recursive callable storage ABI 消费面。captured `variant[...]` / `union[...]` 的 env slot、copy callback 和 release callback 会使用 `CallableStorageAbi.variant(...)` 推导 clean member layout，避免闭包边界重新引入默认 legacy callable layout。
- closure by-ref capture 的 ref pointee layout 也已纳入同一消费面。捕获 lvalue address 时，source addr 上的 `ref_inner_callable_storage_abi` 会被包装成 `CallableStorageAbi.ref(inner)`，env slot 指针类型由 `_llvm_type_for_callable_storage_abi()` 计算，避免 by-ref captured tuple/variant callable storage 回退默认 pointee layout。
- value-boundary retain/copy 也已进入 callable storage ABI 总门禁。内部 recording codegen 会让 `variant[tuple[callable], list[callable]]` 走 `_retain_value_for_container_boundary()` / `_retain_variant_for_value_boundary()`，验证 variant copy 消费 per-member recursive ABI；也会让 `list[tuple[tuple[callable]]]`、`dict[int64, tuple[tuple[callable]]]` 和 `set[tuple[tuple[callable]]]` 走 generic retain path，验证 list/dict/set retain copy helper 消费 child recursive ABI。顶层 `tuple[list[...], dict[...], set[...], variant[...]]` 承载层也被 recording guard 覆盖，确保 tuple child copy 会继续把对应 child recursive ABI 传给 container / variant copy helper。当前进一步覆盖真实 call argument、zero-cost invoke argument、vref dynamic call argument / return、type-object static / constructor dispatch argument、object / array constructor argument、array initializer element、array constructor expression、array subscript assignment、variant construction member、store source、store target fallback 和普通 `list/dict/set/tuple/variant` return-copy 入口：direct LLVM call 参数 materialization、`MirInvokeTerminator` 参数 helper、clean vref dynamic call 参数 lowering 与 `variant[tuple[callable], list[callable]]` 返回值 binding、type-object witness table 参数 helper、object lifecycle constructor 参数 helper、array initializer element retain、stack array constructor lowering、array element assignment RHS clean context、`VARIANT_NEW` selected member retain、`STORE` source retain、source metadata 缺失但 target address 带 recursive ABI 的 `STORE` target fallback，以及普通 container/tuple/variant return lowering 发出的 `LIST_COPY` / `DICT_COPY` / `SET_COPY` / `TUPLE_COPY` / `VARIANT_COPY`，都会被 recording guard 或 MIR payload 检查触发并检查同一 recursive ABI。array initializer 现在也走真实 `NEW_ARRAY` initializer 写入入口，并在 source metadata 缺失时使用目标 array 的 child ABI；array constructor / assignment probe 会检查 array result、元素地址和 store RHS 都保留 `array(child)` / child ABI。当前补充：array value-boundary retain/copy 也纳入 direct call、zero-cost invoke、clean vref dynamic call、type-object dispatch 和 object lifecycle constructor argument probe；中央 `_retain_value_for_container_boundary()` 会从 `source_var.callable_storage_abi` fallback 到 recursive ABI，并把 `array(child)` 的 child ABI 传给元素 copy。这样参数传递、返回值 copy、异常路径 invoke、dynamic dispatch、对象构造、数组初始化、数组构造/更新、variant 构造、赋值和容器边界的数据移动路径不会只在 cleanup wrapper 或 generic retain helper 上保持 clean，而在 tuple/call/return/invoke/vref/type-object/object/array/variant/store value copy 时退回默认 layout。
- union-as-variant 的 lifecycle 消费面也已对齐：container hash/eq/dtor wrapper、cleanup wrapper、nested owned cleanup 和 storage value metadata binding 都按 variant family 读取 `CallableStorageAbi.variant(...)`，避免 union storage 在 runtime lifecycle 边界丢失 clean member layout。
- union-as-variant 的 value-boundary retain/copy 也已对齐：call/invoke 参数、store source、tuple child copy 和 MIR ownership transfer 会把 `HirUnionType` 送入 variant retain/copy 主线，避免 union storage 在参数传递或 value copy 边界跳过 clean member retain。
- union-as-variant 的参数入口和 container retain 中央入口也已对齐：plain parameter materialization 会按 canonical type 标记 union 参数的 owned variant 语义，`_retain_value_for_container_boundary()` 也会把 union 送入 variant retain/copy 路径，避免只有显式 `variant[...]` 能触发 clean member retain。当前进一步对齐 support fast-path 判定：`_type_supports_zero_cost_fast_path()` 和 `_runtime_container_element_supports_zero_cost_fast_path()` 把 `HirUnionType` 交给 variant-family member 递归检查，`function_union_signature_consumes_recursive_abi` 与 `union_support_fast_path_matches_variant_family` 进入总门禁。union constructor clean-storage 验证和 backend runtime callable-storage detection 也已对齐：`HirVariantConsExpr` 可在 expected union type 下按 selected member 投影 child ABI，`_variant_contains_runtime_callable_storage()` 会 normalize union 并递归检查 member；对应门禁为 `union_variant_constructor_matches_recursive_storage` 和 `union_runtime_callable_storage_detection_matches_variant_family`。backend variant codegen、LLVM type/layout、container hash/eq/dtor wrapper，以及 call/invoke/store/container cleanup/storage metadata binding 等 value-boundary 入口的 union/variant family 判断已收口到 `is_variant_family_type()` / `normalize_variant_family_type()`；variant new / unwrap / member-addr 的 member value LLVM type 统一通过 `_llvm_variant_member_value_type_from_meta()` 从 MIR metadata 取 recursive storage / clean callable / tuple child 信息，variant layout、variant copy 和 owned-member cleanup 这类已投影到 member `CallableStorageAbi` 的入口统一通过 `_llvm_variant_member_value_type_from_storage_abi()`，不再在这些入口分别散写底层 `_llvm_variant_member_value_type(...)` 参数组；variant tuple/owned-member cleanup 调入 `_emit_owned_value_cleanup_from_ptr()` 时也统一走 `_emit_owned_value_cleanup_from_ptr_with_meta()`，由 `_owned_value_cleanup_metadata()` 拆分 recursive/fixed-depth metadata，避免 cleanup 调用点继续手写同一组参数；MIR cleanup / ownership 入口也使用同一 helper，包括 cleanup effect / cleanup need、函数参数 ownership、owned subscript materialization、call 参数 ownership transfer、name-ref storage capture 判断和 recursive storage ABI 构造。核心 helper 层的 `_canonical_type()`、异常 payload-ref escape 扫描、vref wrapper return guard、control-flow `isinstance` 判定，以及 `functions.py` 中 support scanner 的 legacy target collection、clean storage match、runtime vref target 收集、runtime callable storage / explicit dynamic ABI 递归扫描也改为使用同一 variant-family helper。type-object static / constructor table call 的 clean callable-storage 参数判定直接使用 recursive ABI builder，不再依赖 function / expression lowering mixin 上的 helper。总门禁用 `codegen_value_boundary_uses_variant_family_helper`、`mir_ownership_uses_variant_family_helper`、`variant_family_core_helpers_use_shared_helper`、`codegen_variant_member_value_type_uses_shared_helper` 和 `codegen_owned_cleanup_uses_metadata_helper` 防止已收口入口重新散写同类分支。
- dynamic dispatch 返回值的 use-site narrowing 也开始补齐。type-object static witness table 返回 `variant[tuple[callable], list[callable]]` 后，`if isinstance(value, tuple[callable]): value[0](...)` 会在 MIR `isinstance` narrowed slot 上保留 selected member 的 recursive callable storage ABI；`if not isinstance(value, tuple[callable]): value[0](...)` 会在 HIR/MIR 两层按 complement member 收窄，并保留 list member 的 clean callable element metadata。后续 tuple/list element projection 因而生成 clean callable indirect `invoke`。这补的是“动态返回值已经 clean，但控制流收窄后 storage metadata 丢失”的主线缺口，不改变 `isinstance` 语义。`callable_storage_abi` gate 已用 `type_object_static_return_isinstance_narrowing_preserves_recursive_abi` 和 `type_object_static_return_not_isinstance_narrowing_preserves_recursive_abi` 两个可执行检查锁住该 use-site narrowing 路径。
- 当前补充：同一 use-site narrowing 证据已扩展到 clean vref dynamic method return。`vref[Provider].make()` 返回 `variant[tuple[callable], list[callable]]` 后，正向 `isinstance` 和取反 `not isinstance` 收窄都会保留 selected member 的 recursive callable storage ABI；后续 tuple/list 下标调用生成 clean callable `invoke`，IR 中保留 clean vref wrapper / vref dispatch 痕迹且不出现 legacy callable state。`callable_storage_abi` gate 用 `vref_dynamic_return_isinstance_narrowing_preserves_recursive_abi` 和 `vref_dynamic_return_not_isinstance_narrowing_preserves_recursive_abi` 锁住该路径。
- 当前补充：dynamic return 后的 `match ... case ... as` binding 也纳入同一 use-site 证据。type-object static return 和 clean vref dynamic return 返回 callable-bearing variant 后，`case tuple[callable] as funcs` / `case list[callable] as funcs` 会把 selected member 的 recursive callable storage ABI 写到 binding slot；后续 `funcs[0](...)` 生成 clean callable call/invoke，不会因为 match binding 临时 slot 只保留窄 HIR 类型而丢失 storage metadata。`callable_storage_abi` gate 用 `type_object_static_return_match_binding_preserves_recursive_abi` 和 `vref_dynamic_return_match_binding_preserves_recursive_abi` 锁住该路径。
- 当前补充：variant member method dispatch 返回 callable-bearing variant 的 use-site 证据也已补齐。`variant[A, B].make(...)` 返回 `variant[tuple[callable], list[callable]]` 后，`isinstance` narrowing 和 `match ... case ... as` binding 都会把 selected result member 的 recursive callable storage ABI 写入后续 slot；`funcs[0](...)` 继续生成 clean callable call/invoke，IR 中保留 `variant_method_case` dispatch 且不含 legacy callable state。`callable_storage_abi` gate 用 `variant_method_return_isinstance_narrowing_preserves_recursive_abi` 和 `variant_method_return_match_binding_preserves_recursive_abi` 锁住该路径。
- 当前补充：dynamic dispatch 返回顶层 `callable[...]` 后立即调用的缺口也已收口。type-object static table、clean vref wrapper 和 variant member method dispatch 返回 clean callable value 后，`dispatch(...)(...)` 会被支持性扫描识别为 clean callable source，MIR result spill slot 也会在 alloca 前携带 clean callable metadata；因此 `type[Factory].make()(41)`、`vref[Provider].make()(41)` 和 `variant[A, B].make()(41)` 都会生成 clean callable call/invoke，不含 `__cy_legacy_exc_state` / `call_exc_flag`。`callable_storage_abi` gate 用三条 immediate-call executable check 锁住。
- 当前补充：dynamic dispatch 返回 by-value `tuple[callable]` 后的 immediate callable call 也已纳入硬门禁。`type[Factory].make()`、`vref[Provider].make()` 和 `variant[A, B].make()` 返回 `(inc,)` 后，局部 `funcs` 会登记为 clean tuple callable storage，`funcs[0](41)` 继续生成 clean callable call/invoke。tuple call-result scanner 复用通用 callable-storage return matcher；vref 路径按 clean slot interface return type 读取 recursive storage contract，variant 路径按所有 case target 的 clean return storage 收敛。`callable_storage_abi` gate 用 `type_object_static_tuple_callable_return_immediate_call_preserves_clean_abi`、`vref_dynamic_tuple_callable_return_immediate_call_preserves_clean_abi` 和 `variant_method_tuple_callable_return_immediate_call_preserves_clean_abi` 锁住。
- 当前补充：dynamic dispatch 返回 by-value `list[callable]` / `dict[..., callable]` 后的 immediate callable call 也已纳入硬门禁。`type[Factory].get_list()` / `get_dict()`、`vref[Provider].get_list()` / `get_dict()` 和 `variant[A, B].get_list()` / `get_dict()` 返回 by-value container 后，局部 `funcs` / `mapping` 会登记为 clean callable container storage，`funcs[0](...)` 与 `mapping[key](...)` 继续生成 clean callable call/invoke。list/dict call-result scanner 现在先复用通用 `_call_returns_clean_callable_storage_matching()` 验证 return storage contract，再保留原有静态 target fallback；这让 type-object static table、clean vref slot interface return contract 和 variant case target return storage 对齐。`callable_storage_abi` gate 用 `type_object_static_container_callable_return_immediate_call_preserves_clean_abi`、`vref_dynamic_container_callable_return_immediate_call_preserves_clean_abi` 和 `variant_method_container_callable_return_immediate_call_preserves_clean_abi` 锁住。
- 当前补充：dynamic dispatch 返回 `ref[callable]` / `cref[callable]` 后解引用再调用的缺口也已收口。`ref(self.f)` / `cref(self.f)` 这类返回表达式会按 returned ref inner type 验证目标 clean callable storage；clean vref dynamic call 返回 ref/cref callable storage 时，支持性扫描与 lowering 对齐，按 interface return type 的 clean ref-inner ABI 放行；variant member method dispatch 则复用所有 case target 的 clean ref return 证明。`vref[Provider].get()()(41)` 和 `variant[A, B].get()()(41)` 在普通路径和 active `try/except` 中均保持 clean callable call/invoke，不含 legacy exception state。vref `cref` 路径要求 interface method 和 actual method 都声明 `@const`，否则属于 constness/slot 匹配问题，不作为 clean ABI 证据。
- 当前补充：variant member method dispatch 返回 `ref[tuple[callable]]` / `cref[tuple[callable]]` 后解引用、tuple 下标再调用的缺口也已收口。通用 clean storage matcher 会消费 class field 上记录的 recursive `CallableStorageAbi`，因此 case method 中 `return ref(self.funcs)` / `return cref(self.funcs)` 可以证明 ref inner tuple callable storage clean；`variant[A, B].get()()[0](41)` 在普通路径和 active `try/except` 中均保持 clean callable call/invoke，不含 legacy exception state。`callable_storage_abi` gate 用 `variant_method_ref_tuple_callable_return_immediate_call_preserves_clean_abi` 和 `variant_method_cref_tuple_callable_return_immediate_call_preserves_clean_abi` 锁住非抛异常形态，executable 回归锁住 unwind-to-handler 形态。
- 当前补充：同一 variant member method ref-inner dynamic return 证据已扩展到 list/dict callable container。`variant[A, B].get_list()()[i](...)` 和 `variant[A, B].get_dict()()[key](...)` 中 `get_list` / `get_dict` 返回 `ref[list[callable]]`、`cref[list[callable]]`、`ref[dict[..., callable]]` 或 `cref[dict[..., callable]]` 时，class field recursive storage ABI 会继续传播到 list/dict 元素 callable，后续调用保持 clean callable call/invoke。`callable_storage_abi` gate 用 `variant_method_ref_container_callable_return_immediate_call_preserves_clean_abi` 和 `variant_method_cref_container_callable_return_immediate_call_preserves_clean_abi` 锁住 list/dict 合并样例。
- 当前补充：vref dynamic dispatch 与 variant member method dispatch 返回 by-value `array[callable, N]`、`ref[array[tuple[callable], N]]` / `cref[array[tuple[callable], N]]` 后的 immediate callable call 也已纳入硬门禁。`vref[Provider].make()` / `variant[A, B].make()` 返回 by-value array 后，局部 `funcs` 会登记为 clean callable array storage，`funcs[0](41)` 继续生成 clean callable call/invoke；`vref[Provider].get()()[0][0](41)` 和 `variant[A, B].get()()[0][0](41)` 会保留 ref-inner `array(tuple(callable(clean)))` ABI，array subscript 和 tuple subscript 后继续生成 clean callable call/invoke。vref by-value return 的支持性扫描按 clean vref slot 的 interface return type 读取 recursive storage contract，variant method dispatch 则按所有 case target 的 clean return storage 收敛。`callable_storage_abi` gate 用 `vref_dynamic_array_callable_return_immediate_call_preserves_clean_abi`、`variant_method_array_callable_return_immediate_call_preserves_clean_abi`、`vref_dynamic_ref_array_callable_return_immediate_call_preserves_clean_abi`、`vref_dynamic_cref_array_callable_return_immediate_call_preserves_clean_abi`、`variant_method_ref_array_callable_return_immediate_call_preserves_clean_abi` 和 `variant_method_cref_array_callable_return_immediate_call_preserves_clean_abi` 锁住。
- 当前补充：clean vref dynamic return 的同类 ref-inner storage 也已纳入硬门禁。`vref[Provider].get()()[i](...)` 返回 `ref[tuple[callable]]` / `cref[tuple[callable]]`，以及 `get_list()()[i](...)` / `get_dict()()[key](...)` 返回 `ref[list[callable]]`、`cref[list[callable]]`、`ref[dict[..., callable]]` 或 `cref[dict[..., callable]]` 时，clean vref wrapper 返回值会保留 ref-inner recursive storage ABI，deref 后的 tuple/list/dict callable projection 继续生成 clean callable call/invoke。`callable_storage_abi` gate 用 `vref_dynamic_ref_tuple_callable_return_immediate_call_preserves_clean_abi`、`vref_dynamic_cref_tuple_callable_return_immediate_call_preserves_clean_abi`、`vref_dynamic_ref_container_callable_return_immediate_call_preserves_clean_abi` 和 `vref_dynamic_cref_container_callable_return_immediate_call_preserves_clean_abi` 锁住。
- 当前补充：type-object witness table static call 的 ref-inner container return 也已纳入硬门禁。`type[Factory].get_list(ref(funcs))()[0](...)` 和 `type[Factory].get_dict(cref(mapping))()[key](...)` 返回 `ref[list[callable]]` / `cref[dict[..., callable]]` 后，list/dict callable projection 继续生成 clean callable call/invoke，且 dispatch 使用 `type_object_static_call_fn` table call，不回退 per-case `type_object_static_case`。`callable_storage_abi` gate 用 `type_object_static_ref_container_callable_return_immediate_call_preserves_clean_abi` 锁住。
- 当前补充：type-object constructor witness table 参数也覆盖同类 ref-inner container。`type[Speaker](ref(funcs), cref(mapping))` 和 `type[Speaker](cref(funcs), ref(mapping))` 这类 constructor table call 接收 `ref[list[callable]]` / `cref[list[callable]]` 与 `ref[dict[..., callable]]` / `cref[dict[..., callable]]` 后，构造出的对象字段会保留 ref-inner recursive storage ABI；后续 getter 取回后执行 `funcs()[0](...)` / `mapping()[key](...)` 继续生成 clean callable call/invoke。`callable_storage_abi` gate 用 `type_object_constructor_ref_container_callable_param_preserves_clean_abi` 和 `type_object_constructor_cref_container_callable_param_preserves_clean_abi` 锁住，并要求构造阶段走 `type_object_ctor_box_fn` 而不是 per-case `interface_type_ctor_case`。
- union-as-variant 的 MIR cleanup 注册也已对齐：cleanup need/effect 判定把 `HirUnionType` 作为 variant family，本地 owned union 会进入 cleanup stack 并走 normalized variant destroy 路径。
- list slice replacement cleanup 也已改为递归优先消费 element child metadata：旧元素析构 helper 会从 list element `CallableStorageAbi` 投影 element callable/list/tuple/dict metadata，旧 fixed-depth 字段只作为 fallback，避免 slice assignment cleanup 重新成为 clean storage 断点。
- list/dict/set container dtor wrapper 也已改为递归优先消费 container metadata：wrapper 会从 list element、dict value 或 set element child `CallableStorageAbi` 投影 cleanup metadata，再传给 container free 路径；set wrapper 不再丢失 element metadata。
- array scope cleanup 的 MIR 注册也已接入递归 metadata：本地变量和函数参数中的 `array[tuple[callable], N]` 会进入 cleanup stack，作用域退出或覆盖写入前会发出 `ARRAY_CTOR_CLEANUP`，payload 使用 `owns_storage=False` 和 `CallableStorageAbi.array(child)` 清理 inline array elements。no-unwind container fast path 的签名检查也开始使用通用 recursive clean storage helper，因此同一函数同时持有 clean array 参数并构造本地 clean array 时不会被 support scanner 误判为 unsupported。总门禁新增 `array_scope_cleanup_lowering_consumes_recursive_abi`，避免 array 只在 delete / constructor-failure / container wrapper 边界 clean，而普通作用域退出遗漏 cleanup。
- class field storage 也开始消费同一 array recursive ABI：class field support 判定使用通用 clean storage helper，`array[tuple[callable], N]` 字段会记录到 `_clean_callable_field_storage_abis`，字段 load / lvalue / cleanup address 和 class LLVM layout 都沿 `CallableStorageAbi.array(child)` 传播。总门禁新增 `class_field_array_storage_consumes_recursive_abi`。
- container hash/lifecycle callback 入口也已改为递归优先消费 direct value metadata：`_hash_lifecycle_callbacks_for_type()` 在选择 cleanup callback 前会先从当前 `CallableStorageAbi` 投影 callable/tuple cleanup 字段，并让投影结果覆盖调用方传入的 stale fixed-depth 字段。这样 set element、variant member 和后续 dict/set runtime lifecycle callback 不会因为旧字段视图把已证明 clean 的递归 storage 带回 legacy layout。当前 `dict` key 的递归 callable storage 仍未作为迁移主线展开；runtime callable key / direct set callable element 由 hashability 规则拒绝，不应为了 lifecycle cleanup 单独恢复旧 ABI。
- combined gate artifact 要求 `exception_abi`、`fibonacci`、`primitive_support`、`callable_storage_abi` 和 `destructor_policy` 五个 required command 都存在；缺少任一项会在 `missing_commands` 中记录并让总门禁失败。同名 command 重复也会在 `duplicate_commands` 中记录并失败，避免 summary 覆盖隐藏某个子检查结果。真实 `run_gate()` 还会在 root 下存在 `cy` driver 时追加 `external_lifecycle` internal command，并由单测锁住该调度路径；该 command 一旦出现，同样经过 schema 校验并参与 overall `passed` 判定。这样后续维护时即使误删或重复注册某个子检查，也不会因为剩余检查通过而得到错误的 green gate。
- `callable_storage_abi` 总门禁还包含 exception scanner clean-context source audit。`exceptions.py` 中已经带有 clean callable context 的 support scanner 调用必须同时携带 clean callable、list/dict/set/tuple storage、list/set/tuple/dict-view iterator storage 和 legacy callable boundary context；`**clean_context` / `_clean_callable_context_from_var_map()` 这类集中传递入口除外。该检查输出 `exception_scanner_clean_context_omissions`，并由 `exception_scanner_clean_context_is_complete` 控制失败，避免 catch / try-body / finally support scanner 因漏掉 set iterator 或 legacy boundary context 而把 clean 主线误判回 legacy/unsupported。当前还额外锁住 `try/finally` return-through-finally / loop-exit-through-finally support predicate 必须从 `_lower_try()` 接收完整 pre-try iterator context，且 `_try_finally_body_can_throw_user_exception()` 的 thrown-name 分析必须保留 set iterator 与 legacy callable boundary context；对应门禁为 `exception_finally_support_predicates_preserve_clean_iterator_context`。
- `callable_storage_abi` 总门禁还锁住 list/dict/set child `ref[callable]` / `cref[callable]` 投影主线。`projected_child_ref_inner_metadata_is_applied` 要求 MIR projection 继续把 `elem_ref_inner_callable_abi` / `value_ref_inner_callable_abi` 写回元素和值变量；`dict_items_preserves_value_ref_inner_metadata` 要求 `dict.items()` direct view 和 saved iterator 生成的 `(key, value)` tuple 保留 value 侧 `tuple_elem_ref_inner_callable_abis`。这样已证明 clean 的 recursive `CallableStorageAbi.ref(callable)` 不会在 container child 或 `dict.items()` tuple 边界退回普通 ref value。
- 当前补充：同一门禁现在也覆盖 list/dict/set child 中 `ref` / `cref` 指向 nested callable-bearing storage 的情况。`projected_child_ref_inner_storage_metadata_is_applied` 要求 `list[ref[dict[..., dict[..., callable]]]]` 和 `dict[..., cref[dict[..., dict[..., callable]]]]` 的投影结果同时保留 child `ref(...)` storage ABI 和 inner `dict_value(dict_value(callable(clean)))` ABI。MIR payload 合并规则同步收紧：当 payload 既有 container 整体 `callable_storage_abi` 又展开 child metadata 时，整体 ABI 必须后写，避免 copy、literal、subscript、iterator 或 set operation 把容器 ABI 覆盖成元素 ABI。
- 当前补充：tuple / array child 也加入该守门范围。`projected_tuple_array_ref_inner_storage_metadata_is_applied` 要求 `tuple[ref[dict[..., dict[..., callable]]], ...]` 和 `array[ref[dict[..., dict[..., callable]]], N]` 的 child 投影都能在目标变量上保留 `ref(dict_value(dict_value(callable(clean))))` 与 inner `dict_value(dict_value(callable(clean)))`。这让 tuple / array 下标、loop、copy 和后续 deref dynamic call 不需要各自重新发明 ref-inner storage 传播规则。
- combined gate artifact 还会写入 `completion_assessment`。该字段明确标记当前 gate scope 是 compiler/runtime mainline regression gate，并用机器证据计算 `full_goal_complete`：必须总门禁通过、external lifecycle guard 真实存在且通过、四条剩余 track 都有 `mainline_sample_guarded` 阶段证据，并且 open stage blockers 为 0。artifact 会通过 `remaining_track_evidence` 对 `dynamic_dispatch_storage_abi`、`exception_payload_ownership`、`destructor_unwind_policy` 和 `external_lifecycle_cleanup` 分别输出对应 guard 的 `check_count` / `failing_checks`、completion matrix、blocker status 和 `full_track_complete`。若任何命令缺失、schema 损坏、矩阵缺项、未来新增检查未归类或 blocker 未关闭，`full_goal_complete` 会保持 false，并在 `unproven_full_goal_requirements` 中保留未证明事项。
- 总门禁还包含内部 `primitive_support` guard。该 guard 直接读取 grounding registry、`support_sources()` 和当前 `support/support.ll`，要求 inline primitive registry 非空、runtime support source 列表排序去重，并要求所有 `INLINE_PRIMITIVE + ALWAYS` symbol 都没有 `support_source`，且 support IR 中不出现任何 registry-derived inline primitive symbol 引用。同时它会在临时目录重新运行 `generate_basictype_ops.py`，要求生成的 `primitive_types.py` 与 checked-in 文件完全同步，并在 summary 中记录 `generated_primitive_registry.in_sync=true`。此外，该 guard 会临时编译一组代表性用户 primitive operator 源码，检查 `+`、`-`、`~`、`*`、`/`、`//`、`%`、bit op、shift 和 comparison 在 MIR 中已经 grounding 为 `_add_*` / `_neg_*` / `_invert_*` / `_div_*` / `_eq_*` / `_ge_*` 等 inline primitive `CALL` target，并拒绝用户函数中残留 `ADD` / `SUB` / `NEG` / `DIV` / `CMP_*` 等 numeric MIR opcode；comparison 覆盖 int64、float64、bool 的 `==`、`!=`、`<`、`<=`、`>`、`>=` 六类代表 symbol。MIR lowering 现在也会对数值 / bool primitive 的 arithmetic、division/modulo、bitwise、shift、comparison 和 unary `+` / `-` / `~` operator 做 fail-fast：如果没有解析到 overload 或 inline primitive builtin，就直接报错，防止新路径静默回落到 direct numeric opcode；comparison fail-fast 只看左右操作数类型，不因结果类型是 `bool` 而误伤 list/class 等非 primitive 比较；unary fail-fast 不覆盖 logical `not`；该 guard 不扩大到字符串拼接、容器拼接和其它非数值 runtime lowering。`primitive_support` summary 中的 `primitive_numeric_opcode_fallback_guard` source audit 会锁住 binop/unary helper、调用位置、错误诊断、comparison operand-type 判定、unary `not` 排除、`str` 排除边界和 `_map_binop()` unknown-operator fail-fast 行为。同一组源码还会编译为 O0 IR，要求实际用到的代表性 symbol 都拥有 internal `alwaysinline` body、没有 external declaration，也没有 `invoke`；并强制在 `-O1`、`-O2`、`-O3` 三个优化级下运行 registry-derived residual checker，拒绝 optimized IR 中残留 inline primitive call / invoke / declaration / non-internal definition / symbol reference。总门禁还会编译代表性 scalar conversion 源码，要求 O0 IR 中出现正确的 `sext` / `zext` / `trunc` / `sitofp` / `uitofp` / saturating `llvm.fptosi.sat` / `llvm.fptoui.sat` / `fpext` / `fptrunc`，并确认 O3 后不残留 inline primitive helper。总门禁 schema 会拒绝缺少任一优化级、报告额外优化级或 conversion IR 检查缺失/失败的 summary。真实 summary 当前记录 `inline_primitive_symbol_count=1798`、`inline_primitive_support_source_leaks=[]`、`support_ir_inline_primitive_references=[]`、`primitive_operator_mir_grounding.passed=true`、`primitive_operator_o0_inline_body.passed=true`、`primitive_operator_optimized_residual.passed=true`、`primitive_conversion_ir.passed=true`。这样 primitive arithmetic/unary/comparison/conversion 不能在 metadata 层、generated registry、support IR 层、MIR lowering 层、O0 inline body 层、conversion IR 层或 O1/O2/O3 optimized IR 层静默回退为 runtime support fallback / opcode shortcut / residual helper call。
- 当前门禁收口：`primitive_support` combined schema 现在也会动态遍历 `primitive_grounding_lookup_index.checks`、`primitive_conversion_ir.checks` 和 `primitive_numeric_opcode_fallback_guard.checks` 中实际出现的全部字段，并要求每个字段都为 true。这样后续新增 primitive lookup、conversion IR 或 numeric opcode fallback 子检查时，即使显式 schema 列表还没同步，只要子 guard 输出 false，总门禁就会失败。
- Fibonacci summary 现在还会记录 `guards.ir` 和 `guards.native` 的执行状态。总门禁要求 optimized IR guard 必须实际运行并通过；native direct-call guard 在 Darwin 上必须运行并通过，只允许在非 Darwin 平台以 `skip_reason=non-darwin` 跳过。这样性能 ratio 不能在 IR/native 形态检查被禁用或 summary 过弱时单独构成通过证据。
- Fibonacci 性能证据本身也由总门禁校验结构和一致性。`cpp` / `cy` section 必须包含非空正数 `samples`、正数 `best_seconds` / `median_seconds`，两边 sample count 必须一致；`best_seconds` 必须等于样本最小值，`median_seconds` 必须等于样本中位数且不能小于 best；`ratio.cy_best_over_cpp_best` 必须是正有限数，并与 `cy.best_seconds / cpp.best_seconds` 一致。`ratio.passed` 与 `ratio.violation` 也必须互相一致，避免 summary 只写一个 `passed=true` 却没有真实可审计 timing 证据。
- `guards.ir.checks` 进一步拆出 `hot_path` 和 `inline_primitive_module`。前者证明 Fibonacci 热函数没有 hidden exception state、`invoke`、throw object 或异常热路径噪音；后者证明同一 optimized IR 模块通过 registry-derived inline primitive residual checker。总门禁要求这两项都为 true，并要求 `inline_primitive_symbol_count` 为正，避免 primitive residual checker 因 registry 为空或 summary 缺字段而被误判为通过。
- 总门禁默认还会为 Fibonacci IR guard 额外运行 `-O1` 和 `-O2`，主 `--ir-guard-opt` 保持 `-O3`。combined summary 中 `guards.ir` 记录主优化级，`guards.ir_extra` 记录额外优化级；总门禁要求 `-O1` / `-O2` / `-O3` 都实际运行并通过 hot-path 与 inline primitive module residual 检查，并要求 extra guard 的优化级集合精确等于默认 `-O1` / `-O2`，不能缺失、重复或报告额外优化级。性能采样仍只使用 `--cy-opt` 指定的主优化级，默认 `-O3`。
- 当前门禁收口：Fibonacci IR guard schema 现在会动态遍历 `guards.ir.checks`、`guards.ir.checks.hot_path_checks`、`guards.ir_extra[*].checks`、`guards.ir_extra[*].checks.hot_path_checks` 和 `guards.ir_o0.checks` 中实际出现的 bool 字段，要求它们全部为 true。这样未来新增热路径形态、异常噪音、inline primitive residual 或 O0 inline body 细项时，只要 summary 报告 false，总门禁就会失败，不会只因为旧的显式字段列表未同步而误判性能验收通过。
- Fibonacci summary 还会记录 `guards.ir_o0`。该检查编译 `fibonacci.cy` 的 `-O0` IR，扫描实际被调用的 registry-derived inline primitive symbol，并要求每个 used symbol 都有 `internal alwaysinline` definition、不能是 external declaration。总门禁要求 O0 used symbol count 为正并记录 symbol 列表；当前真实样本为 `_add_int64_int64`、`_lt_int64_int64`、`_sub_float64_float64`、`_sub_int64_int64`。
- `guards.ir_o0.checks` 也会记录 `inline_primitive_symbol_count`，并把 `used_inline_primitive_symbols` 作为门禁 schema 的一部分。总门禁要求 registry symbol count 为正、used count 为正且不超过 registry count，used symbol 列表与 `used_inline_primitive_symbol_count` 完全一致，并且按字典序去重排序。这样 O0 inline body 证据不只是一个正数，而是可审计的具体 symbol 集合和 registry 总量。
- A6 `try/finally` 主线增加了双层 unwind finally 的用户异常 payload 回归：内层和外层 `finally` 都执行后，原 `MyError` payload 仍会传播到 caller 的 `except MyError as e`，且相关 IR 不含 `__cy_legacy_exc_state` / `call_exc_flag`。
- A6 `try/finally` cleanup 现在允许已知 no-unwind runtime mutation 出现在 cleanup body 中，例如 `ref[list[int64]]` 上的 `log().append(...)`、`ref[set[int64]]` 上的 `seen().add(...)` 和 `ref[dict[int64, int64]]` 上的 `mapping().remove(...)`；这些调用不会再让函数回退 hidden `ExceptionState*`，也不会被误判为可 unwind call。
- A6 `try/finally` return-through-finally 的异常路径已补齐 try scope cleanup。`try` 中构造带 `__del__` 的本地 class value 后执行 `return fail()` 时，return 表达式 unwind 会进入 zero-cost finally cleanup，执行 `finally` 后清理 try scope 中新增的 class local，再把异常传播给外层 handler；同函数外层 handler 场景不会清理外层仍存活的 locals。
- A6 `try/finally` loop-exit-through-finally 也已补齐同类支持判定。`try` 中构造带 `__del__` 的本地 class value 后执行 `break` / `continue`，不会再因为隐式 class construction call 被拉回 hidden `ExceptionState*`，且 executable 回归确认 `finally` 与 try scope class cleanup 都会在 loop exit 前执行。
- A6 `try/finally` owned container local 的 return / loop-exit 主线已对齐。`try` 中声明 `values: list[Item] = [Item()]`、`dict[int64, Item]`、`list[list[Item]]` 或 `tuple[list[Item]]` 后执行 `return fail()`、`break` 或 `continue`，会继续保持 clean zero-cost ABI；支持性扫描把无显式 constructor target 的默认 class construction 识别为 no-unwind，并让 return-cleanup 与 loop-exit-cleanup 共享 zero-cost direct / clean callable statement gate，避免变量声明含 call 时误回退旧 hidden state。对应 executable 回归确认 `finally` 和 try scope owned container cleanup 都会执行。
- A5/A8 `except Exception as e` 中直接读取 `e.payload` 并用 `unsafe_cast` 的受限路径已从 legacy fallback 中拆出。即使 try body 调用的是未知 clean callable 参数、可能抛出用户异常 payload，catch body 中直接 `ref[MyError].unsafe_cast(e.payload)` 也可保持 clean personality signature；`copy = e; ref[MyError].unsafe_cast(copy.payload)` 这类直接 record-view alias 也已保持 clean ABI。`items = {1: e}; ref[MyError].unsafe_cast(items[1].payload)` 这类字面量容器索引后立即读取 payload 的直接视图也已保持 clean ABI。`read(identity(e))` 与 `read(identity(identity(e)))` 这类直接把 record-view identity helper call 链作为参数传给只读 helper，或在匹配 type guard 内传给 payload helper，也已保持 clean ABI。`items = [copy]; raise items[0]`、`items = {1: copy}; raise items[1]` 和 `items = [(copy,)]; raise items[0][0]` 这类字面量容器索引后的 record-view 重抛也保持 clean ABI，并在 unwind exception names 分析中继承当前 catch 的原始异常集合。payload 离开 catch 时通过 runtime type id 走动态 cleanup。未保护的 helper 参数传播、helper cast 类型与外层 guard 不匹配、或更复杂容器/对象传播后的 payload 内容访问现在作为明确 unsupported diagnostic 报错，不再生成 legacy explicit-state ABI。
- A6 `set[Item]` 这类通过 runtime destructor callback 清理元素的 owned container local 也已覆盖代表路径。`try` 中声明 `set[Item]` 后执行 `return fail()`、`break` 或由 `finally return` 覆盖旧异常，均保持 clean personality signature，并在 cleanup 中释放 set 元素。
- A6 嵌套 `try/finally` 的 owned cleanup 主线也已固化。内层 `try` 创建 `list[Item]` 后通过 direct unwind、`return fail()` 或 `break` 离开时，会依次执行内层 `finally`、外层 `finally` 和 inner try-scope owned cleanup；`handled_unwind` / `handled_return` / `handled_break` 均保持 clean personality signature，不含 hidden state。
- A6 `finally` override 的 owned cleanup 也已固化。`try` 创建 `list[Item]` 并抛出旧异常后，`finally return`、`finally raise`、`finally break` 或 `finally continue` 覆盖旧控制流时，会执行 finally body 并清理 try-scope owned local；四个代表函数均保持 clean personality signature，不含 `__cy_legacy_exc_state` / `call_exc_flag`。
- 当前 Fibonacci 性能基线：`python tools/compare_fibonacci_perf.py --runs 5 --cy-opt=-O3 --ir-guard-opt=-O3` 的一轮样本中 C++ -O2 best 为 0.319s，Cy -O3 best 为 0.309638s，Cy/C++ best ratio 约 0.971x。该工具现在同时检查 `fibonacci` O3 IR 不含 hidden exception state、`invoke`、primitive residual call、内联的 `cy_throw` / `%throw_exc_obj`，要求 optimized base case 出现 unsigned / samesign-unsigned `n < 2` 退出形态且不再出现旧的 loop-carried signed `%n.tr... < 2` 比较；此外会对整个优化后 IR 模块运行 registry-derived inline primitive residual checker，拒绝 inline primitive 的 call / invoke / declaration / symbol reference 在非热函数位置残留，并在 Darwin 上检查原生汇编递归边是 direct call。此前剩余差距来自 base-case 形态和 llvmlite O3 canonicalization 能力差异：`if n == 0: return 0; if n == 1: return 1` 在带负数 throw guard 的递归函数中会保留循环内 throw edge。当前新增 HIR canonicalization 会在已证明 signed integer 变量非负的线性路径上，把两个 identity base case 规范化为 `if n < 2: return n`，让 O3 IR 进入类似 C++ 的 `icmp samesign ult ... 2` 循环退出形态；比较识别不依赖变量必须写在左侧，`0 > n`、`0 == n`、`0 <= n` 等等价写法会进入同一规则，`n <= -1` 这类等价负数 guard 也能建立非负 fallthrough，两个 identity base case 的源码顺序和 `return 0/1` 或 `return n` 写法不影响规范化。canonicalizer 现在会记录是否实际改写 HIR；compiler 只在 `changed` 时重跑 post-canonicalize name resolution / type inference，避免未触发规则的模块付出额外语义分析成本。
- 主线方向已调整为 **zero-cost 是目标默认 ABI，explicit `ExceptionState*` 只是 legacy shim / unsupported boundary**。`DEFAULT_EXCEPTION_LOWERING_MODE` 已改为 `ZERO_COST`；普通函数/方法 lowering mode 固定保持 zero-cost，暂不支持的复杂边界在 metadata 配置阶段记录 reason 并诊断为 unsupported zero-cost exception boundary，避免 unsupported path 通过旧 hidden state ABI 继续生成代码。zero-cost 判定也已从整模块 gate 推进到函数级：无关泛型 class、复杂声明或其它 module-level 结构不应让普通 hot function 回退 hidden exception state；module lifecycle / init / fini 仍单独保守处理，但 generic class template、type alias 和 namespace-import module 这类不生成当前模块运行时 lifecycle 的编译期声明，已从 clean lifecycle 判定中跳过；未知 module declaration 不再静默进入 clean lifecycle，而是保守作为 unsupported boundary。source-level generic / `*args` / `**kwargs` template 仍是编译期模板边界，但 monomorphized generic instance、fixed-arity varargs instance、fixed-key kwargs instance 已按普通闭合函数参与 clean ABI 判定。module-level `@interface` function 已按普通有函数体的 closed ABI module function 进入 zero-cost decorator gate，不再因为 `@interface` marker 回退 hidden exception state；class-level concrete `@interface` method / default implementation 也进入 method decorator gate，direct call 和基础 vref wrapper 调用不再因为 marker 本身回退旧 ABI。函数值 target 是否可用 clean callable ABI 也改为由 target 函数自身的 zero-cost 支持性决定，不再依赖整模块 gate。class value 的判定也已和 class method 集合解耦：普通 class value 参数/返回只看 storage layout 是否 clean，复杂 sibling method 自己保持 legacy shim，不污染无关 class-value hot path；只继承 interface-only base 的 class value 不再因为名义 base 本身回退旧 ABI，普通带存储基类的 class value 返回/参数和简单 module-global lifecycle 也已有 clean ABI 回归锁住。module global class lifecycle 不再被无关复杂 sibling method 污染，实际会在 init/fini 中调用的 constructor、assign helper、initializer 和 destructor 仍单独检查。顶层 `callable[...]`、顶层 `vref[...]`、第一层 `tuple[callable...]` / `tuple[vref...]` 字段、第一层 `list[callable...]` / `list[vref...]` 字段，以及 key 不含动态 ABI 的第一层 `dict[..., callable...]` / `dict[..., vref...]` 字段的 clean storage 判定同样只看当前 class value storage layout，不再被无关 module-level gate 或复杂 sibling method 阻断；`__cy_module_fini` / init rollback 会通过 class field cleanup 释放这些 owned 字段。direct method 的 owner gate 也已收缩，不再因为 owner class 存在未触碰的 nested callable/vref-bearing 字段而把该 method 和直接调用者拉回旧 ABI。后续实现应优先让普通 function / method / constructor、direct call、raise、try/except 走 clean 主路径，再把 callable / vref / container / complex finally 等边界收敛成明确 shim 或逐步迁移，不再把每个细节边界都作为主线阻塞项。
- 当前已经有一个保守的 staged fast path：对无复杂 ABI 需求的简单 primitive/direct-call 函数，MIR lowering 可以选择 `ZERO_COST` mode，使函数签名不再携带 hidden `ExceptionState*`，调用点也不再追加显式异常状态参数。当前修正：普通函数/方法 lowering 不再写 `uses_explicit_exception_state_abi` marker，`MirFunction` 上的该字段也已删除；`LEGACY_STATE` 不再有授权字段可以启用 hidden-state ABI。profiler / audit 的兼容 JSON 字段仍可使用旧名称，但值由实际 MIR 参数 `%__cy_legacy_exc_state` 派生，不能再作为独立策略事实。旧名 `uses_exception_abi` 已从 compiler source 中移除，并保留为 residual audit token 防止回流。
- 当前补充：A8 call graph closure 已不再让 legacy explicit caller 自动吸收 zero-cost may-unwind direct/static callee。callee 保持 clean signature；explicit caller 调 clean direct function、module-qualified function、class staticmethod、普通 class method、constructor、class assignment helper、operator overload helper、非-vref sequence protocol helper、variant member/static helper、vref dynamic method slot、vref sequence protocol helper 和 vref iterator helper 已不再生成 clean-to-explicit mixed bridge，而是走普通 call builder、legacy vref slot 或明确 unsupported boundary。clean runtime callable 的专用 mixed bridge 已删除，走普通 clean call/invoke 逻辑。type-object static / constructor witness table fast path 在 explicit caller 且 case may-unwind 时会显式禁用，改走 per-case dispatch，避免裸 indirect `call` 绕过旧 handler。zero-cost iterator `__next__` 仍保留 StopIteration 专用分流；sidecar-only dispatch 和缺少精确 ABI metadata 的路径仍属于独立 clean ABI 迁移边界。
- 当前补充：explicit caller 中的 clean iterator protocol 不再通过 mixed bridge 写回 explicit / iterator-local state。legacy iterator-local state path 已删除；非-vref iterator helper 必须进入 zero-cost iterator EH layout 或作为 unsupported boundary 报错。vref iterator 在 explicit ABI caller 下也不再回到 legacy vref slot / `exception_state` 路径，而是要求 clean vref ABI 或报 unsupported boundary。zero-cost iterator `__next__` 仍使用专用 EH layout：`StopIteration` 进入 loop merge，非 `StopIteration` 传播到外层 handler 或 unwinder。
- 当前补充：iterator lowering 层也会直接拒绝 unsupported `__iter__` / `__next__` helper boundary。即使 support scanner 漏判，`_lower_iterator_object()` 和 `_lower_iterator_loop()` 也不会继续分配 iterator-local explicit state 或生成裸 helper call，而是报告 unsupported zero-cost iterator protocol boundary。vref/sequence iterator integration 的动态分发断言同步校准为 clean slot wrapper `__cy_vref_clean_wrap_*`，旧 `__cy_vref_wrap_*` 不再是主线期望。
- 当前补充：此前用于锁住 mixed bridge 的 direct callee、runtime callable、vref dynamic call、attribute/module call、constructor/assign、sequence/operator/iterator 和 type-object static/constructor dispatch 代表矩阵，已经不再需要通过 `force: callable` 加直接 `ExceptionRecord.payload` catch-all 来强制 caller 保持 explicit ABI。这些 caller 现在保持 clean zero-cost signature，不含 `__cy_legacy_exc_state` / `call_exc_flag`；普通 call 通过 active `zero_try_landing` 捕获 clean carrier，iterator `__next__` 通过 `for_iter_next_eh_landing` / `for_iter_next_eh_stop` / `for_iter_next_eh_unmatched` 分流 `StopIteration` 和外层异常，type-object dispatch 通过 witness table scan 后对 clean function pointer / constructor box function 发 `invoke`。旧 clean-to-explicit mixed bridge helper 已删除，不能再作为 `LEGACY_STATE` 兼容函数的默认出口。
- 当前补充：顶层 `tuple[vref...]` 参数 receiver 的 vref method 嵌套 owned 实参 cleanup 已覆盖 active handler 和 cleanup-only 两条路径。`items[i].use([[1]], {2: [3]})` 会在静态/动态 tuple 下标 case 中取 clean slot；wrapper unwind 时释放内部 list / 外层 list/dict，cleanup-only 路径再 `resume` 给调用方。
- 当前补充：clean function / method 返回的 `tuple[vref...]` receiver 也已覆盖 vref method 嵌套 owned 实参 cleanup。`make_items(p)[i].use([[1]], {2: [3]})` 与 `box.get_items()[i].use([[1]], {2: [3]})` 会在返回值 tuple 下标 case 中取 clean slot；active handler 和 cleanup-only 路径都释放内部 list / 外层 list/dict。
- 当前补充：clean helper 返回的第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` storage receiver 也已覆盖 vref method 嵌套 owned 实参 cleanup。`make_list(p)[0][i].use([[1]], {2: [3]})` 与 `make_dict(p)[key][i].use([[1]], {2: [3]})` 会保留 tuple 内 vref metadata；active handler 路径释放调用点实参和返回 storage local，cleanup-only 路径释放实参、返回 storage local 与函数局部 guard 后 `resume`。
- 当前补充：普通 vref 字段 receiver 的 vref method 嵌套 owned 实参 cleanup 已覆盖 active handler 和 cleanup-only 两条路径。`self.item.use([[1]], {2: [3]})` 与 `self.holder.item.use([[1]], {2: [3]})` 会取 clean slot，wrapper unwind 时释放内部 list / 外层 list/dict；无本地 handler但当前函数有 owned local 时，cleanup 发生在 `function_cleanup_landing`，随后 `resume` 给调用方。
- 当前补充：普通 class 字段中的 `tuple[vref...]` receiver 也已覆盖 vref method 嵌套 owned 实参 cleanup。`self.items[i].use([[1]], {2: [3]})` 与 `self.holder.items[i].use([[1]], {2: [3]})` 会在 tuple 动态下标 case 中继续取 clean slot；active handler 路径释放内部 list / 外层 list/dict 后 `cy_rethrow`，cleanup-only 路径进入 `function_cleanup_landing` 后 `resume` 给调用方。
- 当前补充：direct `ref[tuple[vref...]]` / `cref[tuple[vref...]]` deref receiver 也已覆盖 vref method 嵌套 owned 实参 cleanup。`slot()[i].use([[1]], {2: [3]})` 会在 tuple 动态下标 case 中继续取 clean slot；active handler 和 cleanup-only 两条路径都释放内部 list / 外层 list/dict，cleanup-only 路径再 `resume` 给调用方。
- 当前补充：module global class 字段的 clean lifecycle 已补齐第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]`，以及 nested `list[list[tuple[vref...]]]` / `dict[..., list[tuple[vref...]]]` 回归。class 字段来源的 list/dict 元素会继续传播 tuple 内 vref slot metadata，`main` 中从这些字段下标取出的 vref dynamic call 可保持 clean indirect `invoke`；`__cy_module_init` / class `__init__` 保持 clean signature，`__cy_module_fini` / init rollback 会释放对应 list/dict 字段 storage，包括 nested list value。同层级 callable storage 的 `list[list[tuple[callable...]]]` / `dict[..., list[tuple[callable...]]]` module-global class 字段也已进入 clean lifecycle；下标取出的 callable 使用 clean indirect `invoke`，fini/rollback 会按内层 tuple callable ABI 清理 captured env。更深层 callable storage、legacy callable storage 和复杂 ownership 仍保守。
- 当前补充：上述 class 字段经 clean method 返回后，调用方既可以先保存到局部 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 再下标取 vref dynamic call，也可以直接写 `holder.get_list_items()[i][j].run()` / `holder.get_dict_items()[k][j].run()`。direct-chain 形态会为 method result 的 owned list/dict 临时注册 cleanup slot；vref call 仍取 clean slot并生成 indirect `invoke`，`main` 不回退 hidden state。该 method-result direct-chain 的 vref method 嵌套 owned 实参 cleanup 也已覆盖，例如 `holder.get_list_items()[0][i].use([[1]], {2: [3]})` / `holder.get_dict_items()[k][i].use([[1]], {2: [3]})` 会释放调用点实参、method result 临时 storage 和函数局部 cleanup。index/key 表达式中的普通 helper call 也可 unwind：receiver storage 会先进入 cleanup slot，helper 抛异常时 active-handler 或 function cleanup-only 路径会释放 method result 临时后再传播。nested method-result receiver 的主线也已覆盖：`list[list[tuple[vref...]]]` 与 `dict[..., list[tuple[vref...]]]` 经 clean method 返回后，可直接写 `holder.get_list_items()[0][0][i].run()` / `holder.get_dict_items()[k][0][i].run()` 并保持 clean ABI。仍保守的是 index/key 自身创建 owned cleanup temporary 和其它复杂 receiver temporary。
- 当前补充：同类 callable container method-result 路径也已收口。module global class 的第一层 `list[tuple[callable...]]` / `dict[..., tuple[callable...]]` 字段经 clean method 返回后，无论先保存为局部还是直接写 `box.get_funcs()[i][j](...)` / `box.get_handlers()[k][j](...)`，都会保留 tuple callable metadata；active `try/except` 中生成 clean callable indirect `invoke`，并在正常/异常退出时释放 direct-chain owned list/dict 临时。
- 当前修正：module global class 的 `list[list[tuple[callable...]]]` / `dict[..., list[tuple[callable...]]]` 字段已从 explicit lifecycle 边界中拆出。MIR 复用 `list_elem_tuple_elem_callable_abis` / `dict_value_tuple_elem_callable_abis` 传递内层 list 的 tuple callable ABI；字段读取、第一次下标、内层 list 下标、tuple 下标和 container cleanup 使用同一 metadata。该层级经 clean method 返回后也已覆盖局部保存和 direct-chain 两条主线：`funcs = box.get_funcs(); funcs[0][0][1](...)`、`box.get_funcs()[0][0][1](...)`、`handlers = box.get_handlers(); handlers[k][0][j](...)` 与 `box.get_handlers()[k][0][j](...)` 都保持 clean indirect `invoke`。此前 dict value 取出的内层 list 在 support scanner 中未透传 `clean_dict_names`，会把 `handlers[k][0][j](...)` 误判为 legacy runtime callable；现在 list-value clean 判定会沿 `dict -> list -> tuple -> callable` 传播同一 clean context。当前进一步用回归覆盖一层更深的 `list[list[list[tuple[callable...]]]]` / `dict[..., list[list[tuple[callable...]]]]` method result，局部保存和 direct-chain 均保持 clean indirect `invoke`，并释放 owned list/dict method-result 临时值。更复杂或任意递归 callable storage、legacy callable storage以及更复杂 ownership 仍保持边界；`dict[callable, ...]` key 和 direct `set[callable]` element 属于 hashability unsupported boundary，不作为 legacy ABI 迁移目标。
- 当前补充：direct list-nested callable storage clean 主线已从固定两层推进到递归 list 链。MIR 使用 `list_elem_list_elem_callable_abi` 表示“外层 list 的元素继续通向 clean `list[callable]`”，并在 list literal、参数、变量声明/赋值、name load、下标、slice/concat/copy/cleanup、`iter(list)`、普通 list loop 和 saved list iterator loop 中按元素类型逐层传递；container retain/copy/free/dtor wrapper 使用同一 metadata。因此 `values[0][0](...)`、`values[0][0][0](...)`、`for mid in values: for inner in mid: inner[0](...)` 这类 straightforward direct list 链可保持 clean indirect `invoke`。class 字段和 module-global lifecycle 也覆盖同一主线：`box.funcs[0][0](...)`、`funcs = box.get_funcs(); funcs[0][0](...)`、`box.get_funcs()[0][0](...)` 以及同类更深 direct list 链会沿字段读取、clean method 返回值和 direct-chain method-result 传播 metadata，`main`、`Box.__init__`、`Box.get_funcs`、`__cy_module_init` / `__cy_module_fini` 不再因此回退 hidden state。这不是所有 nested storage 完成声明；legacy callable storage、dict callable key、set callable storage、非 direct-list 的复杂 nested storage 和更复杂 ownership 仍按边界处理。
- 当前补充：`ref[callable]` / `cref[callable]` 的受限 clean ABI 主线已打开。zero-cost 函数参数若是指向 clean callable 的 ref/cref，签名使用 clean callable pointer layout；`ref(f)` 会继承源 callable 的 clean metadata；`slot()` 这类 nullary deref 结果会继续作为 clean callable 参与 indirect `invoke`。因此 `read_slot(ref(f))` 这类直接 by-ref callable 调用不再引入 `__cy_legacy_exc_state`、`call_exc_flag` 或 legacy callable marker。当前进一步覆盖 `ref[tuple[callable...]]` / `cref[tuple[callable...]]`：ref 参数签名使用 clean tuple callable layout，`ref(tuple_value)` 与 `slot()` deref 会传播 recursive `CallableStorageAbi`，`slot()[i](...)` 可按 clean callable ABI 调用。返回 `ref` / `cref` 的 clean helper 会在受限条件下保留 inner callable storage metadata，`identity(slot)()` / `identity(slot)()[i](...)` 不再把调用方拉回旧 ABI。本轮继续覆盖 `tuple[ref[callable]]` / `tuple[cref[callable]]`，以及 direct list/dict/set 链中的 `ref[callable]` / `cref[callable]` 元素，例如 `list[ref[callable]]`、`list[list[ref[callable]]]`、`dict[..., ref[callable]]`、`dict[..., list[cref[callable]]]` 和 `set[ref[callable]]`：tuple 使用 `tuple_elem_ref_inner_callable_abis`，list/dict/set 使用 recursive `CallableStorageAbi.ref(callable)` child，元素投影后的 `slots[i]()` / `mapping[key]()` 能得到 clean callable 并按 clean indirect call/invoke 执行；`dict.items()` 生成的 `(key, value)` tuple 也会保留 value 侧 `ref[callable]` 的 `tuple_elem_ref_inner_callable_abis`。legacy callable ref、复杂 ref 表达式、非 list/dict/set 链式复杂嵌套 storage 仍保持保守边界。
- 当前补充：recursive `CallableStorageAbi.ref(...)` 已接入迁移期 adapter。`project_callable_storage_fields_for_abi()` 会把 ref 节点在顶层、list/dict/set child 和 tuple child 位置分别投影为 `ref_inner_callable_abi`、`elem_ref_inner_callable_abi` / `value_ref_inner_callable_abi` 和 `tuple_elem_ref_inner_callable_abis`；ref 指向 tuple storage 时，也会集中投影 inner tuple 的 direct callable、list child、tuple child 和 dict value callable metadata，例如 `ref_inner_tuple_elem_callable_abis` / `ref_inner_tuple_elem_list_elem_callable_abis` / `ref_inner_tuple_elem_tuple_elem_callable_abis` / `ref_inner_tuple_elem_dict_value_callable_abis`。这些 ref-inner tuple 字段已正式进入 `MirVar` / `MirFunction` metadata，并由 `_apply_projected_callable_storage_metadata()` 统一填充；当前 MIR list/dict/set child projection 也会把 `elem_ref_inner_callable_abi` / `value_ref_inner_callable_abi` 写回元素和值变量，避免递归 metadata 已证明 clean、使用点却丢失 ref-inner clean 标记。后续迁移应优先继续扩大递归模型消费面，而不是继续添加新的 fixed-depth 字段。
  - 当前门禁收口：`callable_storage_abi` combined schema 已把 ref/cref inner storage 证据提升为硬要求，不再只依赖子 guard 自己的 `passed`。现在总门禁会强制检查 `cref_nested_dict_shape_preserves_recursive_inner_storage_abi`、`ref_deref_storage_scanner_consumes_recursive_abi`、`tuple_ref_inner_metadata_binding_preserves_recursive_abi`、array/ref initializer 与 element metadata、class field / vref dynamic ref return、dict.items value ref-inner metadata、function ref signature，以及 projected child ref-inner metadata。这样 `cref[dict[..., dict[..., callable]]]`、`ref/cref` deref、`tuple/list/dict/set/array` child projection 和 ref-return signature 的 clean recursive metadata 回退，会直接让总门禁失败。
  - 当前门禁收口补充：`callable_storage_abi` combined schema 现在在显式必需字段之后，还会遍历 summary 中实际出现的全部 `checks`，要求每个字段都为 true。这样后续新增 recursive storage ABI 检查时，即使尚未手工加入显式字段列表，只要子 guard 输出 false，总门禁也会失败；避免 dynamic storage ABI 的新回归被宽泛 `passed` 或漏维护的 schema 掩盖。
- 当前补充：`dict[..., dict -> ... -> dict[..., list -> ... -> list[callable...]]]` 的 direct dict-value / value-list clean storage 主线已打开。MIR 使用 `dict_value_list_elem_callable_abi` 表示 dict value 是 clean `list[callable]`、直接 list 链，或 inner dict 继续通往这类 value-list，并在 dict literal、参数、局部变量/赋值、下标、dict copy/retain/free/dtor、`values()` / `items()` view、保存的 `iter(values())` / `iter(items())`、support scanner 和 catch-body scanner 中按 value 类型传播到 `list_elem_callable_abi`、`list_elem_list_elem_callable_abi` 或 inner dict 的 `dict_value_list_elem_callable_abi`。因此 `values[key][0](...)`、`values[key][0][0](...)`、`values[key][inner_key][0](...)`、`for inner in values.values(): inner[inner_key][0](...)`、`for key, inner in values.items(): inner[inner_key][0](key)` 和 saved dict-view iterator loop 都可保持 clean indirect `invoke`。`dict[..., list[dict[..., callable]]]` / `list[dict[..., callable]]` 的 direct 下标、局部赋值/rebind、普通 loop 与 saved list iterator loop 主线也已迁入 clean storage。仍未覆盖的是 dict callable key、set callable storage、legacy callable layout、非已列明 deep storage 组合或复杂 ownership。
- 当前补充：nested tuple/list/dict literal 的构造端也开始直接消费递归 `CallableStorageAbi`。tuple、list、dict literal 在降低子表达式前会先计算当前 literal 的 recursive storage ABI，并把 clean callable lowering 上下文传给含 clean callable 的子 storage，避免构造端生成 legacy callable thunk、调用端按 clean ABI 读取后崩溃。list/dict literal 的 child storage 派生已改为复用 `_list_element_callable_storage_abi()` / `_dict_value_callable_storage_abi()` 共享 helper，set literal 是否可按 clean element lowering 也改为复用 `_set_element_callable_storage_abi()`，并纳入 callable-storage 总门禁 source audit，避免构造端重新手写 `_callable_storage_child_abi(..., "list"/"dict_value")` 或 `set_callable_storage_abi.kind == "set"` 这类形状判断。已回归锁住 `dict[int64, tuple[dict[int64, tuple[tuple[tuple[callable]]]]]]`、`list[tuple[dict[int64, tuple[tuple[tuple[callable]]]]]]` 和 `set[tuple[tuple[callable]]]` 字面量主线。
- 当前补充：variant 参数引用不再直接复用 ABI 参数 var 作为 owned 临时，而是从 materialized local slot 读取；普通/zero-cost `call` 或 `invoke` 边界会通过 `_retain_variant_for_value_boundary()` 复制递归 clean callable storage payload。这样 `variant[tuple[dict[..., tuple[... callable ...]]], int64]` 传给可能抛异常的 callee 时，callee 清理的是独立 copy，caller 的参数 slot 仍由当前函数退出 cleanup 负责，不再出现 shallow temp cleanup 双释放。
- 当前补充：catch body 中新抛用户异常的构造参数也会携带 clean callable storage context。`except MyError:` 内通过 clean method result 得到 `list[tuple[callable...]]` 后，`raise Replacement(funcs[i][j](...))` 可保持当前函数 clean personality signature；参数中的 callable call 使用 clean indirect `invoke`，异常转换路径不再因为 support scanner 缺少 clean storage 上下文回退旧 `ExceptionState*`。
- 当前补充：catch body 现在也继承进入 `try` 前已经建立的 clean callable storage context。try 前局部 clean `list[callable]` / `tuple[callable]` / `dict[..., callable]` 可在 `except` 中直接 `values[0](...)`、`tuple_values[i](...)` 或 `mapping[key](...)`，当前函数保持 clean personality signature；support scanner、try 前上下文重建、owned runtime container fast-path closure、runtime callable dynamic-call 判定和实际 lowering 对 list/tuple/dict saved iterator context 的参数传递也已对齐。`it = iter(values)`、`it = iter(tuple_values)`、`it = iter(mapping.values())` 或 `it = iter(mapping.items())` 在 `try` 前声明并在 `except` 的 loop body 中调用 callable，也可保持 clean personality signature；loop target callable call 生成 indirect `invoke`，不再因为 pre-try saved iterator context 丢失回退 explicit ABI。
- 当前补充：try body 的 thrown-name union 也复用进入 `try` 前的 clean callable/storage context。`f: callable[...] = fail_user` 在 `try` 前建立、`try: f(...) except Exception as e:` 读取唯一用户 payload 时，分析能追溯 `f` 的静态 target 并得到真实 thrown set，不再因 `_zero_cost_try_body_thrown_names()` 丢失 clean context 而把 `ExceptionRecord.payload` 访问误判为多态动态 payload 并回退 hidden state。无法追溯静态 target 的 callable 仍按 `BaseException` 保守建模。
- 当前补充：direct call、keyword call、bound method、`@staticmethod`、`from dep import run` 和 namespace import 后的 module-qualified call 的静态 callable 实参也会参与 thrown-name 精确化。`run(fail_user)`、`run(f=fail_user)`、`runner.run(fail_user)` 或 `dep.run(fail_user)` 这类调用在分析目标函数体时，会把参数 `f` 临时绑定到 `fail_user`，因此 `return f(23)` 的 thrown set 可精确到 `fail_user` 的用户异常集合；外层 `except Exception as e` 若读取唯一用户 payload，不再因为跨函数 callable 参数而回退 explicit ABI。参数默认值中的函数名现在也会在 HIR name resolution 阶段解析，例如 `def run(prefix: int64, f: callable[[int64], int64] = fail_user)`；调用方写 `run(0)` 时，默认 callable value 同样可作为 call-site 静态 target 参与 thrown-name 精确化。module-qualified function value 也已接入同一条路径，例如 `def run(f: callable[[int64], int64] = dep.fail_user)` 会在 type inference 阶段记录真实 function target，在 MIR 中补齐 namespace target lowering，并生成 clean callable thunk。无注解 `alias = dep.fail_user` 或函数体内 `alias = dep.fail_user` 会和 `alias = fail_user` 一样作为编译期函数别名，不分配 runtime callable slot；只有显式 `alias: callable[...] = dep.fail_user` 或需要返回/传递一等函数值时才生成 clean callable value。该机制只覆盖可静态追溯的 clean callable value，不构造通用 callable throws metadata；unknown callable 参数仍使用 `BaseException` sentinel。
- 当前补充：`_lower_zero_cost_try()` 也会从当前 MIR var map 重建 clean callable/storage context 后再计算 thrown names。这样 helper result、field/method result 或其它 lowering 阶段已标记为 clean 的 callable 局部，会在 catch cleanup / payload binding 阶段和 support scanner 使用同一套上下文；unknown callable 仍只得到 `BaseException` sentinel，因此只影响 clean/dynamic cleanup 选择，不伪造精确 throws metadata。
- 当前补充：内层 `try/finally` 向外层 handler 汇报 thrown-name 时也复用进入该 `try/finally` 前的 clean callable/storage context。`try: try: f(...) finally: mark() except Exception as e:` 这类路径现在能在执行 finally 后仍让外层 handler 看到唯一用户异常 payload，避免支持性扫描可 clean、外层覆盖判断却因 thrown-name context 丢失而回退 hidden state。
- 当前修正：`BaseException` thrown-name sentinel 表示未知 clean callable 可能抛出任意异常，其中包括用户异常 payload。`except Exception:` 这类 catch-all 路径仍可保持 clean indirect `invoke`，但 catch 退出时必须使用动态 payload cleanup；`except Exception as e` 中对 `e.payload` 做内容 cast 时，不能把 sentinel 当作“没有用户 payload”或“唯一用户 payload”，因此继续保守回退 explicit ABI，直到 callable throws metadata 更精确。
- 当前修正：每个函数 / method lowering 入口都会隔离 MIR match narrowing stack。后置收集 lowering 的 function value target（例如 lambda / local function closure）不再继承外层函数已经 lowering 过的 `name -> address` 缓存；by-ref captured lambda 中的 `ref(z)` 会使用 captured ref 参数 `%z`，而不是误引用外层 `%z_addr`。这保持 closure runtime value、by-ref capture 和后续 clean callable 迁移的基本正确性。
- 当前修正：函数级 zero-cost support scanner 已从 flat walk 改为递归 block scanner。线性语句在当前 block 内传播 clean callable/storage context；`if` / `match` / `while` / `for` / nested `try` 会用上下文副本扫描内部语句，以发现 unsupported dynamic/explicit ABI，同时避免单个分支里的 clean 赋值泄漏到分支后的外层语句。可落出的 `if` / `match` 分支只按所有 fallthrough 路径的交集合并 clean context，因此 `g` 只在 `if` 的 then 分支赋成 clean target 后，分支后的 `g()` 不会让 caller 误入 clean ABI；而同一分支内部 `g = clean; return g()` 仍可保持 clean。普通内建 subscript 没有 protocol `resolved_func` 时，也不再被 protocol helper gate 误判为 unbridgeable explicit ABI，避免 `values[0](...)` 这类 clean callable list element call 把 `try/finally` 主线拉回 legacy callable layout。
- 当前修正：owned runtime container fast-path closure 也改为同一套递归 block/context scanner。它不再用 `_walk_statements()` 把分支内部 clean callable/storage 状态泄漏到后续外层容器声明；`if` / `match` fallthrough 路径按交集合并，`while` / `for` 的条件和 iterable 表达式也会像旧 flat walk 一样参与 dynamic ABI / callee closure 检查。这样 `g` 只在单个分支里赋成 clean target 后，外层 `values: list[callable] = [g]` 不会让 owned container fast path 误判为 clean；分支内部自己的 clean 容器声明仍按该分支上下文判断。
- 这个 fast path 只用于验证和保留正常路径性能收益，不是最终异常机制：
  - 已支持一个受限的 zero-cost `try/except` 纵切：zero-cost 函数内、无 `finally`，`try` 内普通函数调用可 lower 为 `invoke`；try body 内直接 `raise BuiltinException` 可 lower 为 `MirThrowTerminator`，通过 `invoke cy_throw(...)` 进入同一 landingpad；同函数内受限 nested `try/except` 已可在 thrown-name 分析证明安全时保持 zero-cost：try body 中 nested try 只要自身可 zero-cost lowering 且 thrown names 可分析，就可以作为整体 lower；未匹配异常会通过 inner unmatched rethrow 接入同函数外层 EH region 或传播给调用方；catch body 中已证明不向外 unwind 的 nested try 会被 may-unwind 分析正确跳过，避免调用方 cleanup 把该 helper 误判为 throwing；catch body 中 nested try 的 unmatched 异常也可经 per-catch cleanup landing 传播到外层 handler 或调用方，若外层 catch 持有用户 payload，会在传播新异常前清理旧 payload。降低 nested try body 时会临时屏蔽“消费当前 catch”的 catch-body lowering，让 inner try body 的 direct raise / call 先进入 inner EH region，只有 unmatched 离开 inner try 时才清理外层 catch。catch body 的 fast-path 结构检查会递归扫描 `if` / `match` 等分支，避免内部 unsupported `raise` / 控制流被顶层检查漏掉；catch body 中 cleanup-safe 的内建异常新抛出已可保持 clean ABI：lowering 会先构造新异常对象/message，再清理当前 scope、清理旧 caught payload、关闭当前 catch，然后将新异常传播到同函数外层 handler 或调用方，避免 `raise RuntimeError(e.field)` 读取到已清理 payload 的状态；message 中只调用 zero-cost helper 的安全子集也会先在旧 payload 存活时求值，例如 `raise RuntimeError(keep(e.field))`，若 message helper unwind，会先进入 per-catch cleanup landing 清理旧 payload，再把新异常交给外层 handler。用户异常新抛出中，构造实参只调用 zero-cost helper / 直接读取 caught payload，且目标构造器只包含受支持 zero-cost helper unwind 时，会先在旧 payload 存活时 lower 实参，再清理旧 caught payload 并构造新 payload；例如 `raise Replacement(e.field)`、`raise Replacement(label=e.field)`、静态 `raise Replacement(**{"label": e.field})`、`raise Replacement(keep(e.field))`、`raise Replacement(fail(e.code))`，以及 constructor 本体后续调用 zero-cost throwing helper 的场景，都不会读取到旧 payload 析构后的字段状态，并保持 clean zero-cost ABI；若实参 helper unwind，会先进入 per-catch cleanup landing 清理旧 payload，再把新异常交给外层 handler。runtime `**kwargs` 构造、构造实参或构造器本体调用 explicit ABI helper、runtime callable / vref dynamic dispatch，或构造器包含未迁移异常控制流时仍保守回退，等待更完整 constructor unwind 与 catch-cleanup 交互设计。catch body 中调用显式 `ExceptionState*` ABI callee 或 vref dynamic call 会让当前 `try/except` 保守回退，避免 clean ABI handler 调入旧异常状态传播。内建异常 catch body 可正常落出，也可直接 `return`，return 前会发出 `cy_end_catch()` 关闭当前 catch context；受限用户异常 class name / constructor raise（如 `raise MyError`、`raise MyError(41)`、`raise MyError(code=41)`、`raise MyError(**{"code": 41})`、`raise MyError(seed())`）也可构造 heap payload 并通过 `MirThrowTerminator` 抛出；当前允许无构造器、字段默认 initializer 生成的 synthetic 无参 `__init__`，只做字段赋值/纯表达式的显式平凡 `__init__`，带默认参数的可默认构造 `__init__`，以及构造器体内调用 zero-cost helper 的受限 `__init__` 进入同一 zero-cost 路径；构造实参中的普通调用和用户异常 payload 的 `__init__` 调用都会在 active EH region 中通过 `invoke` 接入同一 landingpad。landingpad catch-all 捕获 runtime carrier exception，再通过 caught `type_id` 做 Cy-level dispatch。
  - 当前修正：带 normal-only / no-unwind `finally` 的 `try/except/finally` 会结构化降成内层 zero-cost `try/except` 加外层 zero-cost `try/finally`。这覆盖 `except` body 直接 `return` 前仍执行 `finally` 的核心语义，同时函数和被调用 helper 不再因为该组合回退 hidden `ExceptionState*` / `call_exc_flag`；更复杂的 unwind/override finally 组合继续走既有受限路径或保守边界。
  - catch body 中的 zero-cost direct helper call 若抛出新异常，会进入按 catch clause 定制的 cleanup landing：先清理当前 caught 用户异常 payload，再关闭旧 catch context；无同函数外层 EH region 时使用 LLVM `resume` 交给调用方，有外层 handler 时会读取新异常字段、关闭新 catch context，并重新 `cy_throw` 到外层 landing。catch body 中新抛用户异常的构造实参可调用当前模块静态可 bridge 的 legacy explicit ABI helper；helper 正常返回后继续构造并抛出新用户异常，helper flag 异常会先通过 per-catch cleanup landing 清理旧 payload，再传播给同函数外层 handler或调用方。catch body 中直接作为 statement 执行的当前模块静态 legacy helper 也使用同一 local bridge / cleanup landing 路径，不再把外层函数拉回 hidden `ExceptionState*`。
  - 用户异常构造器 fast path 已覆盖经 overload resolution 选中的 `@overload __init__`：普通 raise 与 catch body 中的新抛出都覆盖无参/带参构造器组合，可调用对应 `MyError____init____ov*` constructor `invoke`，保持 clean ABI，不引入 `__cy_legacy_exc_state` / `call_exc_flag`。
  - 该纵切已支持内建异常的 `except BuiltinException as e` 兼容 record 绑定，可从 caught exception 中读取 `message`、`type_id` 和 `payload`；受限用户异常的 `except MyError as e` 已可把 caught payload 绑定为 `ref[MyError]`，并已有 IR/executable 回归锁住读取默认字段、平凡构造器字段、构造实参调用结果和构造器体内 zero-cost helper 调用结果（如 `e.code`）的路径；同一 catch 内 `copy = e; raise copy` 这类 payload ref alias reraise 会通过 payload 指针比较复用当前 caught exception context；`ExceptionRecord` alias 直接传给只读 helper 的 positional / keyword 参数时可保持 clean ABI，纯 `identity(e: ExceptionRecord) -> ExceptionRecord: return e` helper 的 positional / keyword 返回值也可继续作为 record-view alias，多用户 payload 场景下 `e.payload == None` / alias payload 判空也可作为 record-view 操作保持 clean ABI；若放入 dict/list/tuple 等容器、做 unsafe payload cast、把 payload 传给 helper、任意非 identity 返回或其它动态传播路径则仍保守回退；构造器体内调用 explicit ABI helper 或包含复杂/未迁移 `finally` 等异常控制流时仍会保守回退旧 ABI；heap `new Class(...)` 构造器和 `new array[Class, N]()` / placement array 的元素默认构造器已从 codegen 内部普通 call 迁到 MIR EH-aware constructor call，在 zero-cost 函数中生成 `invoke`；若当前函数有本地 handler，构造失败 cleanup landing 会释放 heap object / owned array storage 或清理 placement array 已构造前缀后重新 `cy_throw` 到原 handler；若没有本地 handler，则 cleanup-only landing 只执行本函数资源清理并用 LLVM `resume` 继续传播给调用方 handler。数组元素构造失败的精细前缀析构已用 executable 回归锁住：第二个元素构造失败时只析构第一个已构造元素，未构造元素不会被析构，heap array storage 会被释放。用户异常 payload 构造器失败时的字段析构已迁到 constructor-local cleanup：`__init__` 为已触达的 `self.field` 维护 runtime initialized flag，zero-cost throwing helper call unwind、cleanup-safe 的内建 direct `raise` 或受限用户异常 direct `raise` 时按 flag 清理部分初始化字段；zero-cost direct raise 会先构造异常对象/message，再执行本函数 pending cleanup 和 constructor-local cleanup，因此 `raise ValueError(self.field)` 这类消息读取不会看到已析构后的字段状态；cleanup-safe message 当前允许普通 zero-cost direct helper call，helper 若自身 unwind 会进入 constructor cleanup landing 清理已初始化字段，helper 正常返回后再抛目标内建异常；`raise MyError(...)` 在无本地 handler 的 helper 中构造失败时，也会生成 cleanup-only landing 释放 payload storage 并 `resume` 给调用方 handler；caller-side payload cleanup 只释放 storage。直线初始化、no-unwind 前置调用、normal-only finally、definite `if/else` / `match`、受限 partial `if` 字段，以及构造器体内受限用户异常 direct raise 都有 executable 回归。当前修正：caller local class cleanup 只在构造器调用正常完成后登记，避免构造失败时 caller 再析构未完成对象；`self.field = Class(...)` 这类字段构造会在字段类型可从 class metadata 解析时走 direct construction，不再先构造可观察临时再拷贝到字段。完整用户异常对象 ownership、更一般的动态对象 ownership 和 payload record 传播仍待迁移。
  - 当前补充：`ExceptionRecord` record-view identity 返回已扩展到非递归 identity helper 链，例如 `identity2(e): return identity(e)`，helper 内的本地 record alias 返回，例如 `copy = e; return copy`，所有分支都返回 record-view alias 且条件只做 record-view 读取的简单 `if/elif/else`，无绑定且完整覆盖的 `match`，以及返回前只做 `message` / `type_id` / payload 判空等只读 record-view 局部声明、赋值或表达式语句的 helper。`if` / `match` 也可作为 fallthrough alias 更新语句参与证明：只要条件、subject 和 guard 都只做 record-view 读取，且所有可能路径合并后的共同 alias 仍指向当前 record-view，后续统一 `return alias` 可继续作为 identity helper。部分分支提前 `return` identity、其它路径继续 fallthrough 的 `if` / `match` 也会按同一控制流结果合并，例如 `if cond: return e; return e` 或非覆盖 `match` 后统一 `return e`。`match` guard 若只做 record-view 读取，且存在无 guard `case _` 兜底，也可继续作为 identity helper；没有 wildcard 兜底但后续 fallthrough 返回 identity 的 guarded `match` 也可保持 clean。互递归 identity cycle、仍存在路径不能证明返回 identity、带绑定的 `match`、任意非 identity 返回、容器逃逸、不确定 alias 和 payload 内容动态传播仍保持保守。
  - 已支持一个受限的 normal-only `try/finally` fast path：无 `except`、无 `return` / `break` / `continue` / 循环时，`try` body 和 `finally` body 会按普通顺序控制流 lower，函数签名保持干净，不生成旧 `ExceptionState*`。try body 中只允许 no-unwind zero-cost call；finally body 中允许 zero-cost direct call。try body 或 finally body 中可证明不向外 unwind 的 nested `try/except` 已可保持 clean ABI，内层 handler 需要时会让函数生成 personality/landingpad，但不回退 hidden exception state。这只用于移除无需外层 finally 异常展开机制的旧 ABI。
  - 已支持一个受限的 return-through-finally 切片：无 `except`，`try` body 中的 `return` 会复用 active finally stack，在真正返回前执行 `finally`，函数仍保持 clean signature；finally body 允许简单顺序语句和受限 zero-cost direct call，callee 内部可以有已本地处理的 nested `try/except`；try body 或 finally body 中可证明不向外 unwind 的 nested `try/except` 已可保持 clean ABI，try body 内这类 nested try 自身执行 `return` 时也会先触发外层 `finally` 再返回；no-unwind 分析也会把这类 helper 识别为空 thrown set，避免外层 cleanup 生成不必要 call override landing。同一受限条件下，`finally` 自己的 `return` 可覆盖 try return，`finally` 中的内建异常 `raise` 可覆盖 try return 并由调用方 zero-cost handler 捕获。用户异常 payload cleanup、复杂对象 cleanup 或更复杂嵌套控制流的 override 仍未迁移。
  - 已支持受限 loop-exit-through-finally：无 `except`，`finally` body 只有简单顺序语句且不调用/抛异常/提前控制流时，`try` body 中的 `break` / `continue` 会在跳出或继续循环前执行 `finally`，函数仍保持 clean signature；try body 或 finally body 中可证明不向外 unwind 的 nested `try/except` 已可保持 clean ABI，try body 内这类 nested try 自身执行 `break` / `continue` 时也会先触发外层 `finally` 再跳转；no-unwind 分析也会把这类 helper 识别为空 thrown set。其它带未迁移提前控制流的 nested try 仍保守回退。
  - 已支持一个受限的 unwind cleanup `try/finally` 切片：无 `except`，`try` body 中的 zero-cost `raise` 或 zero-cost call unwind 会先进入 cleanup landing 执行 `finally`；若当前函数没有外层 active EH region，cleanup 后用 LLVM `resume` 继续传播到调用者；若存在同函数外层 handler，cleanup landing 会进入 catch context 并通过 `cy_rethrow` 交给外层 landing，避免 `resume` 绕过外层 `except`。`finally` body 中的 no-unwind zero-cost helper call 可在 cleanup 中执行；当 `finally` 中的 zero-cost direct call、clean callable 参数调用或基础 clean vref dynamic method 调用抛出新异常时，会进入嵌套 cleanup landing，清理旧异常的用户 payload、调用 `cy_end_catch()`；若存在同函数外层 handler，新异常会进入 catch context 并通过 `cy_rethrow` 交给外层 landing，否则继续 `resume` 到调用者，从而允许新异常覆盖旧异常。try/finally thrown-name 分析会把 try body 和 finally body 的 thrown set 合并，使外层 handler 可证明覆盖这类 override。若 `finally` body 明确无条件 `return`、`break` / `continue` 或抛出新的 zero-cost 异常，则 cleanup landing 使用 cleanup+catch-all 形态，先进入当前 caught exception、清理旧用户异常 payload、调用 `cy_end_catch()`，再让 `finally` 的控制流覆盖旧异常；其中 finally 中直接 `raise RuntimeError` 这类新异常在存在同函数外层 handler 时会以 `invoke cy_throw` 接入外层 landing，而不是降级成不可 unwind 的冷 helper。条件式 `finally return` / `finally raise` / `finally break` / `finally continue` 已支持：覆盖分支会清理旧 payload 并执行新的控制流，非覆盖分支会 `cy_rethrow` 旧异常；覆盖分支中 return 表达式或 raise 构造实参的后续 throwing call 会在旧异常已清理后直接传播新异常，不再重复进入旧异常 cleanup landing。外层 unwind-finally 的 try body 中已允许嵌套 normal-only `try/finally`、无提前控制流的内层 unwind-finally、可证明不向外 unwind 的 nested `try/except`，以及无提前控制流且 thrown names 可分析的向外 unwind nested `try/except`；inner unmatched exception 会先进入外层 finally cleanup，再传播到调用方或同函数外层 handler。带 `return` / `break` / `continue` 的向外 unwind nested try、复杂对象 cleanup 仍走旧显式 state ABI。
  - 复杂对象、callable、container、vref 等路径仍是重点边界。owned list/dict/set 本地变量在无动态 ABI 元素时已有受限 clean ABI：leaf helper、调用 no-unwind clean helper、本函数直接 zero-cost `raise`、普通 zero-cost `try/except` 中的 direct raise，以及本地容器仍存活时调用可能 unwind 的 zero-cost direct helper 都可保持干净签名。无 active EH region 的 direct raise 会先执行本函数 pending container cleanup；active zero-cost `try/except` 内的 direct raise 只清理当前 try scope，让 handler 仍可读取 try 外层声明的容器。direct helper unwind 会进入函数级 cleanup-only landing，清理当前函数 pending cleanup vars 后用 LLVM `resume` 继续传播。顶层 runtime `callable[...]` / `vref[...]` 参数或返回值，以及顶层 `ref` / `cref` 包裹的 callable/vref-bearing 数据，已可作为普通数据通过 clean ABI；`ref[tuple[vref[T]]]`、`cref[tuple[vref[T]]]` 和 `ref[callable[...]]` 这类未动态调用的地址数据已有回归覆盖。vref vtable 已具备 legacy/clean 双 slot layout；clean vref dynamic call 已打开受限路径：clean caller 中，立即构造且 actual method 可静态解析、target 不创建 cleanup 临时对象的 vref 调用会取 clean slot，不追加 hidden `ExceptionState*`；`HirNameRef` 且 resolved type 为 `vref[T]` 的参数/局部 receiver 也可取 clean slot；direct `ref[vref[T]]` / `cref[vref[T]]` 名字引用的 nullary deref receiver（如 `x().run()`）可取 clean slot；tuple 下标读出 vref 的窄路径也可取 clean slot，包括普通顶层 `tuple[vref[T], ...]` 值、`ref` / `cref` deref 后的 tuple 值、静态下标（如 `items[0].run()` / `x()[0].run()`），以及所有元素都是 `vref` 且 index 不创建 cleanup / 不提前 unwind 的动态下标（如 `items[idx].run()` / `x()[idx].run()`）；从 `HirNameRef` 起始的 vref 字段 receiver 链（例如 `self.item.run()` / `box.item.run()` / `self.holder.item.run()`）也可取 clean slot；从 direct `ref` / `cref` 名字引用 nullary deref 起始的 vref 字段 receiver 链（例如 `box().item.run()`）也可取 clean slot；普通 clean function 返回 `vref` / `ref` / `cref` 且不创建 cleanup 临时对象时，立即 deref 后的字段链（例如 `make_runner(p).run()`、`make_box(p)().item.run()`）也可取 clean slot；受限 `new Class(...)` 后立即 deref 的字段 receiver（heap object、非 placement、非 array、constructor 支持 zero-cost、实参无 cleanup/unwind）也可取 clean slot，例如 `new Box(vref[Runner](p))().item.run()`；constructor 若抛异常，会通过 payload/object ctor cleanup landing 释放已分配 heap object 并进入当前 EH region；`Class` 带 `__del__` 或 owned field cleanup 不再单独阻止这条直接 heap-ref deref 路径，因为它不产生当前表达式拥有的 class-value temporary。active zero-cost EH region 内会拆出 raw object 与 clean wrapper pointer 并生成 indirect `invoke`，使 clean wrapper 抛出的异常进入本地 landingpad；无 active EH region 但当前函数有 owned local / constructor initialized-field cleanup 时，同样会生成 clean indirect `invoke` unwind 到 `function_cleanup_landing`，cleanup 后释放 owned local 并用 LLVM `resume` 继续传播。clean wrapper 不再桥接 legacy actual method；若 clean slot 对应 actual 仍是 legacy signature，会生成 clean unsupported stub，避免 clean 热路径重新分配本地 legacy exception state。explicit caller、更深层/复杂 ownership 的 nested vref-bearing 数据、返回 class value 并形成需要 cleanup 临时对象的函数调用结果字段、实参需要 cleanup 或可能在构造前 unwind 的 `new` receiver、复杂 receiver 表达式、嵌套 dynamic-ABI storage 或复杂 owned 实参 cleanup 的 vref target 和更复杂 ownership 场景仍保守，等待 vref receiver 分析与 cleanup landing 设计继续扩展。runtime callable 迁移已推进到 clean value、基础 clean indirect call、function cleanup-only indirect `invoke` 和基础 active EH clean indirect `invoke`：无捕获或受限 by-value 捕获且捕获环境可 clean 的函数值，可以在 clean callable 参数/字段/局部/list 元素和本地/顶层 tuple 元素上下文中生成 clean callable thunk/value；target 若仍是 legacy explicit ABI，则 clean thunk 会直接拒绝生成，必须先迁移 target 或把 source/storage 诊断为 unsupported boundary。`def apply(f: callable[[...], T]) -> T: return f(...)`、`f: callable[...] = target; return f(...)`，以及 `try: return f(...) except ValueError: ...` 这类可证明 clean 的动态调用中，不再被迫保留 hidden `ExceptionState*`；本地 `tuple[callable]` literal、顶层 `tuple[callable]` 参数和 clean helper 返回的顶层 `tuple[callable]`，静态下标调用、direct loop 调用和保存 iterator 后调用都可生成 clean indirect `invoke`。codegen 会在需要本函数 cleanup 或 active EH region 时从 callable aggregate 拆出 code pointer/env 后发 LLVM `invoke`。接收 callable 参数的函数若仍是 legacy explicit ABI（例如尚未迁移的 `try/finally` return-through-call 组合），实参函数值会保守保持 legacy callable ABI，避免 clean/legacy 函数指针类型混用。zero-cost-safe 的 by-ref captured callable value 已进入 clean callable 主线；legacy callable 参数/storage，以及更复杂 `finally` / constructor cleanup 组合仍保守或待验证。普通编译期函数 alias 不因此被强制保留 callable ABI。后续必须继续迁移更广泛的 vref dynamic method call，并扩展 callable cleanup/finally 组合。非 vref iterator protocol 已有受限 zero-cost `StopIteration` 分流：`__next__` unwind 到 iterator 专用 landingpad，`StopIteration` 进入 loop merge，其它异常进入外层 handler 或 `resume`，并由测试锁住无旧 `iter_exc_state`。受限 `variant[...]` 值可在所有成员类型都支持 zero-cost fast path 时进入 clean ABI；class value variant 的 method dispatch 已复用 EH-aware call builder，active zero-cost `try` 中会生成 caller-side `invoke`。module lifecycle 已支持受限 class module global：plain/destructible class global、只继承 interface-only base 或普通存储基类的简单 class global、以及带无关 legacy sibling method 但 lifecycle 实际调用链 clean 的 class global，其 `__cy_module_init` / `__cy_module_fini` 可保持 clean signature，constructor 在 init helper 中使用 `invoke`，constructor unwind 进入 cleanup-only landing 回滚已初始化全局并 `resume`；module global class constructor / assign helper，以及静态可解析的 module global initializer / constructor-argument helper，若仍是 legacy explicit ABI，可在 init helper 内使用局部 `ExceptionState` bridge 转回 zero-cost cleanup landing；不可静态桥接的 initializer / constructor-argument call、深层 callable storage、legacy callable storage、legacy destructor 和更复杂 vref ownership 仍保守回退。
  - 当前补充：受限 `new Class(...)` vref receiver 的 constructor 实参可以来自普通 clean helper call，例如 `new Box(make_runner(p))().item.run()`，前提仍是 helper 和实参不创建 cleanup 临时、不在构造前向外 unwind。该 receiver 后续 vref method 自身的 owned 实参 cleanup 也已覆盖嵌套 container：`new Box(vref[Runner](p))().item.use([[1]], {2: [3]})` 会取 clean slot，active handler 路径先释放内部 list / 外层 list/dict 再 rethrow；无本地 handler 但当前函数有 owned local 时进入 `function_cleanup_landing`，同时释放调用点临时实参和函数局部 cleanup 后 `resume`。
  - 当前补充：非 vref iterator protocol 的非 `StopIteration` 异常传播已补齐 cleanup 主线。`__next__` 抛出的普通异常在进入外层 handler 或继续 `resume` 给 caller 前，会先执行当前 try/function cleanup；局部精确 class value guard 即使定义 `__del__` 也可保持 zero-cost function ABI，不再仅因析构 cleanup 回退旧 `ExceptionState*`。
  - 当前补充：非 vref iterator protocol 的 `__iter__` 初始化调用也已接入 clean `invoke` / cleanup-only invoke。`__iter__` 抛出普通异常时，当前 try scope 或函数级 cleanup 会先释放局部 guard / owned value，再把异常交给外层 handler；不会因为 loop 尚未进入 `__next__` 专用 landingpad 而漏清理。
  - 当前补充：direct attr-call 和 sequence protocol direct call 的 function cleanup-only 主线已补齐。普通 module attr call、staticmethod、class method、variant member/static method，以及非 vref sequence protocol `__len__` / `__getitem__` / `__setitem__`，在无本地 handler 但当前函数存在 cleanup 时，会通过统一 call builder 生成 cleanup-only `invoke`；callee 抛出的异常会先释放局部 guard / owned value，再 `resume` 给外层 handler。
  - 当前补充：operator overload、class value constructor 和 class assignment helper 也已接入 function cleanup-only 主线。`a + b` 这类用户重载调用、`value = Box()` 构造器调用，以及 `right = left` 触发的 `__assign__`，在无本地 handler 但当前函数存在 cleanup 时会先进入 cleanup landing 释放局部 guard / owned value，再把异常 `resume` 给外层 handler。cleanup-only invoke 的触发条件已收紧为“cleanup range 会实际发出 destructor/free/destroy 指令，或 constructor initialized-field cleanup 存在”，避免无析构普通 class value 引入空 landingpad。
  - 当前补充：vref dynamic method 的普通 value 实参可以来自 clean helper call，例如 `x.add(seed())`；active zero-cost EH region 内 helper call 按 clean EH 边界降低，后续 vref wrapper 仍取 clean slot 并生成 indirect `invoke`，caller 不携带 hidden `ExceptionState*`。
  - 当前补充：无本地 handler 但存在 owned local cleanup 时，vref dynamic method 的 helper 实参与 vref call 本身都会接入 function cleanup-only landing；helper 抛出或 wrapper 抛出都会先释放 owned local 再 `resume`，no-unwind helper 仍保持普通 `call`。
  - 当前补充：clean callable / clean vref dynamic call 的顶层 owned container 实参已覆盖基础 cleanup 路径。`f([Item(1), Item(2)])`、`x.use([1])`、`items[0].use([1])` 和 `items[key][idx].use([1])` 这类 list literal 实参会 materialize 到隐藏 cleanup slot；后两者覆盖顶层 `list[vref]` 元素 receiver 和第一层 `dict[..., tuple[vref...]]` tuple 下标 receiver。`f([1], {2: 3}, {4})`、`x.use([1], {2: 3})`、`items[0].use([1], {2: 3})` 与 `items[key][idx].use([1], {2: 3})` 这类多个顶层 owned container 实参会按 cleanup stack 统一释放。direct `ref[vref]` / `cref[vref]` deref receiver 的 `slot().use([[1]], {2: [3]})` 也覆盖嵌套 owned 实参 cleanup。dynamic callee 正常返回后释放这些临时对象，storage receiver normal path 已有回归锁住；callee 抛异常时，若当前函数处在本地 EH region 内，会先进入 call-site cleanup landing 释放实参再 `cy_rethrow`，若无本地 handler 则进入 `function_cleanup_landing` 释放实参和当前函数 owned local 后 `resume` 给调用方 handler；runtime callable、storage receiver 和 ref/cref deref receiver 的 owned 实参都有 active handler 与 cleanup-only 回归。
  - 当前补充：顶层 runtime container 参数继续收缩 clean ABI 边界。`list[Item]` / `dict[int64, Item]` / `set[Item]` 这类元素为 zero-cost-safe class value 的参数已不再因为元素需要析构 cleanup 而强制 callee 使用 hidden `ExceptionState*`；callee 参数 clone 会在 direct raise / unwind cleanup 中释放，caller 的调用点临时 container 也会在异常边先 cleanup 再 rethrow。zero-cost caller 调用仍保留 explicit ABI 的静态 legacy callee 时，local bridge 仍会 materialize owned container 实参；更复杂 dynamic ABI / ownership 组合如果仍停在 legacy callee，flag-exception 路径会先按当前 cleanup stack 释放实参，再把 legacy exception object 转为 `cy_throw` 交给 zero-cost handler。
  - 当前修正：基础 nested container cleanup 已补齐 container-element destructor wrapper。`x.use([[1], [2]])` 这类 `list[list[int64]]` clean vref 实参在正常返回和 wrapper unwind 路径都会先遍历外层 list 并释放内层 list，再释放外层 list；顶层 `list[vref]` 元素 receiver 与第一层 `dict[..., tuple[vref...]]` tuple 下标 receiver 的 `items[0].use([[1]], {2: [3]})` / `items[key][idx].use([[1]], {2: [3]})` 也复用同一 cleanup 子图。runtime callable 的 `f([[1], [2]])` 同样会在 normal / unwind 路径调用外层 list 的 destructor wrapper。`dict[int64, list[int64]]` value cleanup 也会先释放内层 list，且 runtime callable 的 `f({1: [2], 3: [4]})` 已有同类回归；`list[tuple[list[int64]]]` / `list[tuple[dict[int64, int64]]]` / `list[tuple[set[int64]]]` 会为 tuple 元素生成 owned tuple destructor，并清理 tuple 内的 runtime container，runtime callable 的 `f([([1],), ([2],)])` 已覆盖 tuple 内 list cleanup，`f([({1: 2},)], [({3},)])` 已覆盖 tuple 内 dict/set cleanup。`set[Item]` 的元素析构委托给 runtime `cy_set_free` 的 element destructor callback，codegen 不再额外遍历 set 元素，避免双析构。不再只 `cy_list_free` / `cy_dict_free` 外层 container，也不会跳过 set runtime cleanup。
  - 当前补充：vref dynamic method 的顶层 clean callable 参数也已覆盖 function cleanup-only 场景；caller 传 clean callable value，actual method 内 indirect `invoke` callable target 抛出的异常可经 vref wrapper 传播回 caller cleanup landing，先释放 owned local 再 `resume`。
  - 当前补充：`vref[Interface](t())` / `vref[Interface](t(args))` 的第一条 owned-erased result 主线已接通，其中 `t: type[Interface]`。语义阶段只在 vref construction 上把 interface type-object constructor call 标记为内部 owned result；MIR 会写入 hidden addressable local、登记 `type_object_owned_result` cleanup，并用 `TYPE_OBJECT_OWNED_RESULT_VREF` 通过 `(target_key_hash, actual_type_id)` witness lookup 构造 vref view。普通 `type[Interface]()` 仍保持 by-value `variant[...]` 语义；当前在 active EH 中只放开无 constructor 或 constructor 可证明 no-unwind 的 clean constructor table fast path，带 kwargs 或可能抛出的 constructor 仍保守后置。
  - 当前补充：owned-result vref 直接 dynamic call 的 cleanup 主线已接通。`vref[Interface](t(args)).method()` 会作为 clean receiver 取 clean slot 并生成 indirect `invoke`；若 method 抛异常，unwind edge 先进入 `call_exception_cleanup` 销毁 hidden owned result，再 `cy_rethrow` 到原 active try landing。clean wrapper 对 clean actual method 也收缩为直接 call/return，避免 wrapper 内部多一层无资源 cleanup 的 `invoke/resume`。
  - 当前修正：普通 class-as-interface 的 `@interface` method default body 也允许参与 zero-cost fast-path 判定，避免接口类自身作为 runtime actual 时清空 clean callable 参数 metadata；class-as-interface vref clean wrapper 现在和 Protocol vref 一样可使用 clean callable layout，legacy callable storage 负例仍保持 legacy ABI。
  - 当前修正：普通 class-as-interface 的 `vref[Base]` 参数 receiver dynamic call 已进入 clean EH 主线。clean vref dispatch 的 thrown-name 分析会枚举目标 class 的 runtime actual methods，并把 actual method 的 thrown set 合并进外层 `try/except` 判定；legacy 签名但函数体可分析的 interface default actual 只作为 vref wrapper 内部 fallback，不放宽普通 direct call。无本地 handler但可能向外 unwind 的 clean vref call 现在会生成 cleanup-only landingpad 并 `resume`，因此 `dyn(x: vref[Base]) -> x.fail()` 和调用方 `try/except ValueError` 可同时保持无 `__cy_legacy_exc_state` / `call_exc_flag`。
  - 当前补充：第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` storage 已接入 clean vref receiver 主线。参数、clean helper 返回值、direct loop、`enumerate(list)`、dict `values()` / `items()` loop，以及保存后的 `iter(list)` / `iter(dict.values())` / `iter(dict.items())` 再循环读取 tuple 后动态下标调用，都可在 active zero-cost EH region 中生成 clean slot indirect `invoke`，不再因为 saved iterator value 是 `tuple[vref...]` 而回退 hidden `ExceptionState*`。
  - 当前补充：顶层 `list[vref]` 参数经过局部名字重绑定后仍保持 clean receiver 语义，例如 `copy: list[vref[T]] = items; copy[i].method()` 在 active zero-cost `try/except` 中会继续生成 clean slot indirect `invoke`，不会因为中间变量丢失 clean vref storage 判定。
  - 当前补充：catch body 内也允许顶层 `tuple[vref...]` / `list[vref]` / `dict[..., vref]`、第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]`，以及 nested `list[list[tuple[vref...]]]` / `dict[..., list[tuple[vref...]]]` 局部复制后动态调用。内层 `except ValueError` 中 `copy = items; return copy[i].recover()`、`return copy[i][j].recover()` 或 `return copy[i][j][k].recover()` 若抛出新异常，会通过 clean vref indirect `invoke` 关闭当前 catch并交给同函数外层 handler，不再让整个 handler 回退 hidden `ExceptionState*`。同类 deep nested storage 经 clean method 返回后的 direct-chain 也已覆盖，`return holder.get_list_items()[0][0][i].recover()` / `holder.get_dict_items()[k][0][i].recover()` 会为 method-result 临时 list/dict 注册 cleanup；vref wrapper unwind 时先释放临时 storage，再关闭当前 catch并传播到外层 handler。若 method result 已 materialize、但 index/key helper 在到达 vref call 前抛异常，例如 `holder.get_list_items()[pick(-1)][0][i]` 或 `holder.get_dict_items()[pick(-1)][0][i]`，同一 catch cleanup 也会释放 method-result 临时 storage 后再传播新异常。vref method 带 owned nested container 实参时，cleanup 会叠加释放调用点 list/dict 实参和 method-result 临时 storage，再关闭当前 catch。
  - 当前修正：vref sequence / iterator protocol magic methods（`__len__` / `__getitem__` / `__setitem__` / `__iter__` / `__next__`）已纳入 clean vref surface。`for item in dyn_values`、`99 in dyn_values`、`dyn_values[i]` 和 `iter(dyn_values)` 等协议 lowering 在 active EH region 中会取 clean slot 并生成 indirect `invoke`；`StopIteration` 仍由 iterator 专用 landingpad 分流。clean wrapper 调 clean actual method 使用直接 `call` / `ret`，由调用点负责 `invoke` 和 cleanup；legacy slot 仅保留 erased layout 兼容形状，当前 entry 是 null，不再生成旧 ABI stub 或作为旧 ABI bridge。
  - 当前修正：vref sequence / iterator clean-slot 判定与 type-object static table fast path 已统一使用 callee 实际 exception lowering mode，而不是旧的“当前 caller 是否持有 `_exc_state`”判定。这样 zero-cost caller 遇到 explicit ABI actual method 时不会误走 clean raw call：clean vref wrapper 不再通过本地 legacy state bridge 调 legacy actual，未迁移 actual 应生成 clean unsupported stub；type-object static call 则避开 table fast path，改走带局部 `ExceptionState` bridge 的安全 dispatch。
  - 当前修正：简单 return-through-finally 和 loop-exit-through-finally 的 runtime callable 参数、局部 clean callable 变量和基础 clean vref dynamic method 调用也已迁移到 clean indirect `invoke`。lowering 阶段会保留当前 HIR function 上下文，使 `try: return f(...) finally: mark()` 能识别 `f` 是 clean callable参数或由 clean target 初始化的局部 callable 变量，也使 `try: return item.run() finally: mark()`、`try: return items[0].run() finally: mark()`、`try: return items[key][idx].run() finally: mark()`、`try: item.run(); break/continue finally: mark()`、`try: items[0].run(); break finally: mark()` 和 `try: items[key][idx].run(); continue finally: mark()` 这类 clean `vref` receiver 调用进入同一 `zero_finally_cleanup`。调用异常边先执行 `finally`，再继续传播给外层 handler。无父 EH region 时，cleanup landing 会在 `resume` 前释放 callable env 和 owned local；无本地 handler但函数内存在 owned local cleanup 的同类 storage receiver，也会 unwind 到 `function_cleanup_landing`，先释放本地 owned value 再 `resume`。return-through-finally 和 loop-exit-through-finally 现在也覆盖 nested `list[list[tuple[vref...]]]` / `dict[..., list[tuple[vref...]]]` storage receiver，例如 `try: return items[0][0][idx].run() finally: mark()` 和 `try: items[key][0][idx].run(); continue finally: mark()`。`finally` body 中调用 clean callable 参数、基础 clean vref 参数 receiver，顶层 `list[vref]` / `tuple[vref, ...]` / `dict[..., vref]` 元素 receiver，第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 取出 tuple 后再下标的 receiver，以及 nested `list[list[tuple[vref...]]]` / `dict[..., list[tuple[vref...]]]` 取出 tuple 后再下标的 receiver，也会生成 indirect `invoke`；新异常可覆盖旧异常，并在旧异常是用户 payload 时先清理旧 payload。仍保守的部分是捕获闭包、legacy target、容器元素 callable、复杂 vref receiver temporary、constructor cleanup / 捕获环境 ownership 组合。
- 当前修正：受限 zero-cost class 的顶层 callable 字段已迁移到 clean storage。class LLVM layout 会为这类字段使用 clean callable value type，MIR 字段 GEP/load/store/cleanup 会传播 `callable_abi=clean`，`new Class(function)` 会生成 clean callable thunk，字段直接调用或读到局部后调用，都可在本地 `try/except` 中生成 clean indirect `invoke` 并捕获异常；`try/finally` 中 `return box.f(...)` 和 `finally` body 中 `box.f(...)` 抛出新异常覆盖旧异常的路径也已有回归锁住。普通 class method 返回 clean callable 字段（如 `return self.f`）时，method call result 也会继承 clean callable ABI，调用方接收后再动态调用不会回退 legacy callable storage。constructor 中 clean callable 参数写入字段后再抛异常的路径已覆盖：参数名从 materialized slot 读取，字段 store 复制 captured env，构造失败 cleanup 会分别释放参数槽和已初始化字段的 owner。本地 `list[callable]` literal 在所有元素都是 clean callable value 时会携带 clean 元素 ABI metadata；显式注解的空 `list[callable] = []` 也可作为 clean list，后续 append/get/cleanup 与 `values[0](...)` 使用 clean callable layout；顶层 `list[callable]` 参数在 clean 函数中也会作为 clean element layout 进入 MIR，callee 内取元素调用可保持 clean indirect `invoke`；返回 clean `list[callable]` 的 helper 会在 return copy 和调用方接收处保留元素 clean ABI metadata，调用方在本地 `try/except` 中取元素调用仍可生成 clean indirect `invoke`。`list[callable]` slice / concat 已传播 clean 元素 ABI，`source[:]`、`left + right` 和 slice replacement cleanup / retain 后再取元素调用不会回退 legacy callable layout。本地 `tuple[callable]` literal、顶层 `tuple[callable]` 参数和 clean helper 返回的顶层 `tuple[callable]` 也已携带 per-element callable ABI metadata，静态下标调用、direct loop 调用和保存 iterator 后调用都可保持 clean indirect `invoke`。顶层 `dict[..., callable]` value storage 已带 `dict_value_callable_abi=clean` metadata，dict literal、参数槽、return copy、调用结果、get/set/copy/cleanup 都会按 clean callable value layout 处理，`values[key](...)` 可保持 clean indirect `invoke`；direct `for f in values.values()`、`for _, f in values.items()`、`for item in values.items()` 与 `for _, item in enumerate(values.items())` 会把 clean value ABI 传播到 loop target 或 items tuple target。保存的 dict view iterator 也会传播 clean callable value ABI。`dict[callable, ...]` key 和 direct `set[callable]` element 由 hashability 规则拒绝；legacy callable storage 和更复杂 constructor cleanup / ownership 组合仍保守。
  - 当前补充：clean callable value 的 ABI metadata 已进一步贯通函数名 alias、module-level function alias、容器期望签名和动态 tuple 下标。`factory = make` 这类全局 callable storage 会按 clean callable type 声明，避免 clean value 写入 legacy slot；`list[callable]` 元素取出后赋给局部变量仍保留 clean ABI；所有元素均 clean 的 `tuple[callable]` 动态下标 `funcs[i](...)` 会在 merge result 上保留 clean ABI 并拆出 code/env 做 indirect `invoke`；clean callable thunk 会按 expected callable signature 适配返回值，例如把 `int64` return box 成 `variant[int64, str]`。
  - 当前修正：clean callable thunk 不再支持跨 ABI target bridge，legacy callable thunk 生成路径也已禁用。无捕获函数值、by-value 捕获且捕获类型支持 zero-cost fast path 的 local function callable，以及 target/captures 支持 zero-cost fast path 的 by-ref captured callable value，都可以生成 clean callable thunk；若 clean captured closure 调用在无本地 handler但有 owned local 的函数中 unwind，会进入 `function_cleanup_landing` 释放 closure env 和其它 owned local 后 `resume` 给外层 handler。若目标函数仍带 hidden `ExceptionState*`，backend 会直接拒绝生成 clean thunk，不再分配本地 state 后检测 flag 再 `cy_throw`。实际 legacy callable storage 和 explicit ABI callable 参数不再能靠 backend 生成 legacy thunk 放行；这类 source/storage 必须继续迁移到 clean ABI 或作为 unsupported boundary。
  - 当前更新：zero-cost caller 到 legacy explicit direct callee 的 local bridge 已关闭。direct call、module attr call、staticmethod / instance method call、operator overload call、sequence protocol direct call、variant member/static method call、constructor call 和 class assignment helper 若目标仍是 legacy explicit ABI，不再由 clean caller 分配局部 `ExceptionState` bridge 放行，而是通过 support scanner / unsupported boundary 拒绝。剩余 explicit-state 命中应被视为 legacy inventory、synthetic lifecycle 或明确 unsupported 诊断边界，不能作为普通 static helper 的迁移出口；legacy iterator-local state 已删除。
  - 当前修正：函数级 support scanner 不再把静态 legacy explicit ABI callee 视为可桥接项。direct name call、constructor call、attribute-style call、variant method case、type-object static method case，以及已知 imported-source function symbol，只要目标仍需要 explicit ABI，就必须先迁移到 clean ABI，或在 scanner / unsupported boundary 处明确拒绝；lowering 端不再为这些静态 call-site 临时创建 local `ExceptionState` bridge。dynamic callable/vref dispatch、runtime kwargs 和缺少精确 ABI metadata 的 sidecar-only 路径仍由各自 clean ABI / legacy boundary 或 materialization 判定。
  - 当前更新：constructor call 和 class assignment helper 的 static legacy direct bridge 同样已关闭。若 constructor 或 `__assign__` 因嵌套 callable storage 等 unsupported boundary 回退 explicit ABI，调用方不会再尝试桥接；应先迁移该 helper 到 clean ABI，或在边界处给出明确 unsupported 诊断。constructor failure cleanup 仍由 clean constructor `invoke` / cleanup landing 主线处理。
  - 当前修正：nested function declaration 不再污染外层函数的 zero-cost 判定。声明本身不在外层 hot path 执行，因此外层函数是否保持 clean signature 只看实际表达式边界：局部函数被调用、作为 callable 返回、写入 storage 或形成 by-ref captured callable 时，再按 callable ABI / closure ownership 规则判断。by-ref captured local helper 作为静态 direct call 目标时可保持 clean signature，capture 以普通 `ref[...]` 参数传入；zero-cost-safe 的 by-ref captured callable value 也可保持 clean callable layout，并且返回它的 factory 不再携带 hidden `ExceptionState*`；未使用的 nested helper 也不会把可直接 clean 的 target 函数拉回 explicit ABI。
  - 当前修正：local type alias、未使用 local function declaration、`pass`、`global` 和 `nonlocal` 这类 no-op declaration statement 不参与外层函数 hot-path ABI 判定；`except Exception as e` 的 `ExceptionRecord` identity-flow 分析会把它们视为 view-only 语句，因此 `def identity(e: ExceptionRecord): Local = int64; return e`、`def unused(): ...; return e` 或 `pass; global marker; return e` 这类 helper 仍可保持 clean ABI。实际调用、返回或存储 local function 时仍由对应表达式边界单独判定。
  - 当前修正：带 `nonlocal` 的 nested helper 已从 captured closure explicit ABI 边界中拆出静态 direct-call 主线。`nonlocal` 声明本身不会破坏 `ExceptionRecord` identity/view-only 分析；`def identity(e: ExceptionRecord): nonlocal marker; return e` 这类 helper 可用 clean signature 接收 captured `ref` 参数，并由外层 catch body 通过 zero-cost `invoke` 调用。runtime callable value / storage 形态的 by-ref capture 在 target/captures 支持 zero-cost fast path 时也可保持 clean layout；实际 legacy storage 仍保守。
  - 当前修正：手动 `del ref[class]` / `del ref[array[...]]` 现在有显式 zero-cost support gate，不再靠“语句只有 target 表达式参与扫描”隐式通过。受限 `__del__` 已由语义层禁止抛异常，因此 `del p` 会保持 clean caller signature，并在 codegen 中直接调用 destructor 后释放内存；`del ref[array[Class, N]]` 会在正常删除块中按逆序析构元素再 `cy_dealloc`。基础 `try/except` 的 try body / catch body，以及 `try/finally` 的 normal、unwind、return、loop-exit 和 finally-body 支持性扫描也使用同一 gate，避免 cleanup 路径与函数级判定分裂。其它不在 lowering 支持范围内的 `del` target 保守回退。
  - 当前修正：class assignment helper、operator overload、sequence `__setitem__` helper、sequence protocol `__len__` / `__getitem__` helper，以及 iterator protocol `__iter__` helper 也成为显式 statement/expression metadata ABI 边界。`HirAssign._assign_func` 若本身可 zero-cost，local `right = left` 保持 clean caller signature；若 helper 仍是 legacy explicit ABI，则作为 unsupported boundary 拒绝，不再由 clean caller 分配局部 `ExceptionState` bridge 放行。`HirBinOp.resolved_func` 的 operator overload、array element constructor、`HirAssign` 目标中的 `resolved_setitem` 也走同一类检查，包括解构赋值里的嵌套目标；callee-only 静态 helper、module global class assignment helper 和 constructor helper 共用 `_static_function_uses_unbridgeable_explicit_exception_abi()`，带具体 call-site 的 direct/module-global/builtin raise message/user-exception constructor message/thrown-name/coverage 判断共用 `_call_target_uses_unbridgeable_explicit_exception_abi()`，避免 `a + b`、array default construction、`obj[i] = value` 或 `(..., obj[i]) = pair` 的 helper 只靠普通表达式扫描隐式放行，也避免各路径复制不同的 legacy bridge 条件。only-zero-cost / no-unwind / exact thrown-name 这类不能被 bridge 放宽的路径则统一使用 `_function_is_unsupported_exception_abi_boundary()` 作为严格拒绝条件；底层判断在 `cyc/mir/exception_context.py`，两个 lowering mixin 只保留适配入口。`HirFor._sequence_len_func/_sequence_getitem_func`、membership `HirBinOp._sequence_len_func/_sequence_getitem_func`、protocol subscript `HirSubscript.resolved_func`，以及 builtin `len(...)` / `iter(...)` 的 protocol `resolved_func` 也使用统一 helper 检查；legacy explicit protocol helper 不再通过 static direct bridge 放行，vref protocol helper 仍必须是 clean ABI。`HirFor._iterator_iter_func` 会进入 may-unwind / thrown-name / contains-call 分析；legacy explicit `__next__` 不再通过 static direct bridge 使用 iterator-local explicit state，必须迁移到 clean ABI 或被拒绝。`HirFor._iterator_next_func` 仍不进入通用 metadata thrown-name 列表，而是保留在 iterator 专用 EH layout 中，由 `StopIteration -> loop merge`、其它异常继续传播的分流语义处理。clean helper 的异常集合会纳入 cleanup / catch coverage 判断；legacy explicit helper 作为 unsupported boundary 处理。
- 当前补充：by-value 捕获 clean `tuple[callable]` 已纳入主线 closure ABI。closure value lowering 会记录捕获源的 callable ABI / tuple element callable ABI metadata，env layout、copy 和 release 都按 clean tuple element layout 处理；从 clean tuple 或 clean dict value 中取出的 callable 赋给局部变量后也继续保留 clean ABI。`list[tuple[callable]]`、`dict[..., tuple[callable]]` 的第一层嵌套容器元素级 ABI metadata 已打开：list/dict literal、append/set、get addr、copy、slice/slice replacement 和 cleanup/dtor wrapper 使用同一 clean tuple element layout；`list[list[tuple[callable]]]` / `dict[..., list[tuple[callable]]]` 的 module-global class 字段 lifecycle 也已打开受限主线，外层容器 metadata 会传到内层 list 的 tuple callable ABI，下标调用和 cleanup 使用 clean layout。不能 clean-lower 的 by-ref captured callable 仍保持 legacy tuple layout，不会仅因类型为 `tuple[callable]` 被误升级；literal lowering 只有在实际元素可证明会 lower 成 clean callable value 时才写入 clean tuple/list/dict callable ABI metadata，避免把 legacy closure struct 存进 clean storage。保存的 dict view iterator 已覆盖 clean callable value 主线；更深层 nested callable storage 仍保守。`dict[callable, ...]` key 和 direct `set[callable]` element 是语义层 unsupported boundary，不进入 ABI 迁移队列。
  - 当前修正：attribute-style call 和 variant/type-object dispatch case 的 callable 实参 ABI 现在与普通 direct call 对齐。module-qualified call、`@staticmethod` call、普通 class method call、variant member/static method case 和 type-object static method case，在目标 callee 仍是 legacy explicit ABI 时，会把传入函数值按 legacy callable lowering，避免 clean callable struct 传给 legacy callable 参数；callee 可 zero-cost 时仍允许 clean callable 实参。legacy callable 参数不再由 backend legacy thunk bridge 自动包装 clean target；这类 call-site 必须先迁移 callee/参数 storage 到 clean ABI，或诊断为 unsupported boundary。
  - 当前补充：variant/type-object dispatch 的返回值 callable ABI metadata 也按所有 case target 收敛。variant member/static method dispatch、type-object static fallback dispatch 和 type-object static table call 只有在每个可能 case 都返回 clean callable / clean callable container storage 时，才会在结果变量上传播 `callable_abi`、list/dict/set element ABI 或 tuple element ABI；callable/list/dict/set owned result metadata 同步保留。这样 `dispatch(...)(...)` 或 `dispatch(...)[0](...)` 这类后续动态调用不会因分派返回值丢失 clean metadata，也不会在 mixed case 下误入 clean ABI。
  - 当前修正：type-object static / constructor witness table direct-call fast path 已可承载已迁移 callable-bearing 参数 ABI metadata。若 static requirement 或 type-object constructor 的共享参数是顶层 `callable[...]`、`tuple[callable...]`、顶层 `list[callable]`、`dict[..., callable]` 或 `array[callable, N]`，且所有 case method / constructor 都是 zero-cost、参数类型精确一致，`TYPE_OBJECT_STATIC_CALL` 会把 `type_object_static_call_fn` bitcast 为对应 clean 参数函数类型；其中 `tuple[callable]` 和 `array[callable]` 会进入函数指针签名，`list[callable]` / `dict[..., callable]` 作为 opaque runtime handle 保持指针 ABI 但按 clean element/value layout 构造实参。static table call 在 active zero-cost handler、function cleanup-only 场景或 owned 实参 cleanup 场景中，若 case 可能 unwind，会生成 `invoke` 到对应 cleanup landing，正常路径仍从 done block 释放实参；不再仅因 cleanup 风险退回 case dispatch。`TYPE_OBJECT_CONSTRUCTOR_CALL` 会把相同 callable ABI metadata 写入 boxed helper identity、helper 函数类型和 call-site bitcast；non-owned variant result 和 owned-result vref construction 的 constructor table call 都可在 case may-unwind 且需要 cleanup 时发 `invoke` 到 call-site cleanup / function cleanup landing。mixed/legacy case、未迁移 storage、不能 clean-lower 的 callable 实参，或 explicit-state caller 且 case may-unwind 的边界仍退出 table fast path，走 fallback case dispatch / bridge。
  - 当前修正：type-object static witness table fast path 已按 caller ABI 加上 may-unwind gate。若 caller 仍是 explicit-state ABI 且任一 static case 可能 unwind，lowering 不再生成裸 `type_object_static_call_fn` indirect `call`，而是退回 per-case dispatch 或 unsupported boundary；clean-to-explicit mixed bridge 不再作为兜底出口。无异常风险的 table fast path 仍保持可用。
  - 当前修正：vref dynamic method 的 callable-bearing 参数已具备受限 slot 级 ABI metadata。若该 slot 的运行时 actual methods 都可 zero-cost，且对应参数是顶层 `callable[...]`、`tuple[callable...]`、顶层 `list[callable]` 或 `dict[..., callable]` 这类已迁移 storage，clean vref wrapper、调用点和 actual method 参数会使用一致的 clean callable layout；legacy vref wrapper 不再把 legacy callable 参数包装成 clean adapter 后调用 clean actual method，vtable eager 生成 legacy slot array 时只写入 null entry，保持双 slot layout 但不保留 mixed ABI 调用能力。`tuple[callable]` 参数会进入 clean wrapper 函数类型，`list[callable]` / `dict[..., callable]` 虽是 opaque runtime handle，也会在调用点按 clean element/value layout 构造 storage，避免运行时元素 layout 混用。若 actual method 因仍保守的 callable storage、需要 interface slot instance 做签名/default/return 适配，或其它 unsupported body 仍为 explicit ABI，该 slot 应被迁移到 clean ABI 或诊断为 unsupported boundary，避免 clean wrapper 签名和 legacy actual method 参数 layout 混用。runtime actual method 与 interface slot 同签名、return 不是 variant/union 且已是 clean signature 时，clean vref wrapper 会直接调用 runtime actual method，不再绕过 explicit interface-slot shim；variant/union return 的 slot instance 可能携带 selected-index/closed-slot body 适配，因此仍保守保留 shim。无捕获 clean target 和受限 by-value captured clean target 不再被强制降级为 explicit ABI。更复杂的 per-element callable storage ABI metadata 仍待迁移。
  - 当前修正：vref actual method 不再因为出现在 vtable 中就默认强制 legacy ABI。无 runtime callable storage 参数，或只含已迁移 callable-bearing slot 参数的 actual method，可保持 clean signature；clean wrapper 直接调用 clean actual method。legacy slot 不再通过 `invoke + landingpad` bridge 调 clean actual method，也不再把 caught exception 写回旧 `ExceptionState*`；旧 slot entry 是 null。仍未迁移的 callable/vref storage 参数继续作为 unsupported boundary 或后续 per-parameter ABI metadata 迁移对象。
  - 当前修正：zero-cost 高阶函数返回 callable 参数时会把该参数视为 clean callable source，例如 `def forward(f: callable[[...], T]) -> callable[[...], T]: return f`；调用方接收 `forward(target)` 后再在本地 `try/except` 中动态调用，会继续生成 clean callable value 与 indirect `invoke`，不再因为返回值 ABI 被误判成 legacy 而回退 hidden `ExceptionState*`。
  - 当前修正：catch body 中 `list[callable]`、`tuple[callable]` 和 `dict[..., callable]` view / saved iterator loop target 的 clean callable metadata 已接入支持性判定、thrown-name 分析和 lowering metadata 传播。`except ValueError: for f in values: return f(...)`、`for f in make_values(): return f(...)`、`for f in iter(make_values()): ...`、`for _, f in enumerate(iter(make_values())): ...`、`values = make_tuple(); for f in iter(values): ...`、`for f in iter(make_tuple()): ...`、`for _, f in enumerate(iter(make_tuple())): ...`、`values = make_dict(); for f in iter(values.values()): ...`、`for i, f in enumerate(values.values()): ...`、`for item in iter(values.items()): item[1](...)`、`for f in make_values().values(): ...`、`for key, f in make_values().items(): ...`、`for f in iter(make_values().values()): ...`、`for _, item in enumerate(iter(make_values().items())): item[1](...)`、`for f in values.values(): ...`、`for key, f in values.items(): ...`、`it = iter(values); for f in it: ...`、`for _, f in enumerate(it): ...`、`it = iter(values.values()); for f in it: ...`、`it = iter(values.items()); for key, f in it: ...` 这类路径可在同函数外层 `except BaseException` 中保持 clean callable ABI，生成 indirect `invoke`，不再因为 loop target、helper call result、dict view construction、iterator construction 或 list iterator load 丢失 clean context 回退 hidden `ExceptionState*`。同名 iterator 重定义和 catch/match narrowing load 也已纳入这条主线，例如 `it = iter(empty); it = iter(values[0]); except ValueError: for inner in it: inner[0](...)` 会保留 `list[dict[..., callable]]` 的 clean storage metadata。
  - 当前修正：无同函数父 EH region 的 `try/finally` unwind cleanup 会在 `resume` 前使用 try body 降低完成、离开 try scope 前保存的 cleanup snapshot，释放当前函数 pending owned local / callable env；这覆盖普通 zero-cost direct call unwind、try body 内部创建的 owned list/dict/set，以及 clean callable return-through-finally，避免正常路径 lowering 清空 compile-time cleanup stack 后异常路径漏清理。
  - 当前修正：constructor 与普通 method 的 class-constraint 参数实例化规则已对齐。即使实参类型与注解 class 完全相同，也会生成 concrete function instance，而不是只在子类实参时实例化；constructor resolution 会返回该 instance，并在 owner class 上下文中重新 infer，避免 MIR 跳过模板 `__init__` 却仍在 zero-cost `invoke` 中引用未声明 callee。
- Plan A1 的隔离工作已启动：
  - `ExceptionLoweringMode` 已加入，`DEFAULT_EXCEPTION_LOWERING_MODE` 已指向 `ZERO_COST`；普通函数/方法的 lowering mode 不再因为 unsupported boundary 改选 `LEGACY_STATE`，而是在 metadata 配置阶段记录 `explicit_exception_abi_reason` 并诊断为 unsupported zero-cost exception boundary。internal module lifecycle 也不再返回 `LEGACY_STATE` inventory，lifecycle gate 失败时直接诊断为 `module_lifecycle_boundary`。旧 `LEGACY_STATE` 只保留给明确 legacy shim 数据结构，底层 mode value 仍保持 `"explicit_state"` 用于 MIR inventory 兼容。
  - `MirFunction` 已记录 exception lowering mode。
  - 普通函数/方法的 mode policy 已压缩为结构性事实：MIR metadata 配置阶段直接写入 `ZERO_COST`，不再保留 `functions.py::_function_exception_lowering_mode()` 这类恒真 helper。`functions.py` 用 zero-cost 支持性判定产出 unsupported reason 和诊断，而不是让 mode policy 回退旧 ABI。旧的 `exception_abi.py::function_exception_lowering_mode()` 和 `exception_lowering_mode_for_zero_cost_support()` 入口已删除，避免无职责的 support predicate 参数继续暗示普通函数 mode 会按支持性回退。`legacy_callable_storage_target` 这类边界只影响 support predicate 和 fallback reason，不再作为 mode policy 的独立名单参数。普通 lowering 不再调用 `_set_explicit_exception_state_abi_marker()` 写 marker，该 helper 已删除；`MirFunction.uses_explicit_exception_state_abi` 字段也已删除，MIR 层以 `exception_lowering_mode == LEGACY_STATE` 作为旧 hidden-state ABI 的唯一事实源。这让 A8 删除旧默认路径时可以审计真实策略入口，而不是在 lowering 代码里追踪多个隐式 fallback。
  - 迁移期已增加保守的混合 ABI 防线：zero-cost fast path 遇到显式异常 ABI callee 会回退；显式 ABI caller 的调用闭包会把可能被显式调用链触达的 throwing callee 保守纳入 explicit mode，避免 C++ carrier exception 越过旧 flag-based handler。
- `main` 中带本地 `try` 且 module lifecycle 只包含自动 `__name__`、简单 primitive 全局初始化、顶层 clean `tuple[callable]` 全局、受限 plain/destructible class module global、只继承 interface-only base 或普通存储基类的简单 class module global，带无关 legacy sibling method但 lifecycle 实际调用链 clean 的 class module global，或带顶层 clean `callable[...]` / `vref[...]` / `tuple[callable...]` / `tuple[vref...]` / `list[callable...]` / `list[vref...]` / `dict[..., callable...]` / `dict[..., vref...]` 字段，以及 nested `list[list[tuple[vref...]]]` / `dict[..., list[tuple[vref...]]]` vref receiver storage 字段的简单 class module global 时，已可使用 zero-cost lowering；module lifecycle call 在顶层 uncaught EH region 中会生成 `invoke`。module global class constructor / assign helper，以及当前编译单元内静态可解析的 module global initializer / constructor-argument helper，包括普通 source import 解析出的 imported-source function，若仍是 legacy explicit ABI，可在 `__cy_module_init` 内使用局部 `ExceptionState` bridge，并把 flag 异常投递到 module-global cleanup landing 以回滚已初始化 globals。无显式构造器的默认 class construction 会作为 clean 数据构造参与 initializer scanner，不再因为没有 `resolved_ctor` 被误判为未知 call；顶层 clean `tuple[callable]` 全局会用 clean tuple storage 声明，`__cy_module_fini` 和 init rollback 会释放 tuple 中的 callable env；带 owned list/dict 字段的 class global 会在 fini / rollback 中通过 class field cleanup 释放对应 storage 和 callable env。简单受限 `__del__` 不再阻塞 class value 参数/返回值的 clean ABI；直接 externalized imported function 抛出并由主模块 `try/except` 捕获、externalized dependency 中定义的用户异常 class/payload 直接抛出并由主模块按具体异常捕获、externalized dependency 的简单 class value 返回后在主模块 normal return / exception unwind / by-value 参数槽 cleanup 路径调用依赖 destructor、externalized 简单 `list/dict/set[class]` 返回后由主模块容器 cleanup 调用依赖元素或 value destructor、externalized 简单 `list[dict[..., class]]` / `list[tuple[class]]` / `list[set[class]]` / `dict[..., set[class]]` / `tuple[set[class]]` 返回后的 nested container/tuple/set cleanup，以及 externalized 简单顶层 `tuple[class]` / `tuple[dict[..., class]]` / `tuple[tuple[class]]` 返回后的 tuple value cleanup，均已由回归锁住 clean zero-cost 主线；不可静态桥接的 initializer / constructor-argument call、复杂 externalized dependency ABI（例如泛型、未知 sidecar layout、任意递归 nested container owner 或其它更复杂 owner/container 组合）、深层 callable storage、legacy callable storage、析构期异常策略和更复杂 ownership 仍保守使用显式 ABI。`set[tuple[class]]` 目前由 raw-buffer hash runtime 边界拒绝，不作为 cleanup 迁移目标。
- module global initializer scanner 会检查同一个 call 的所有静态 target；variant/type-object 等多 target call 中只要有任一 target 仍是 explicit ABI 且不可 local bridge，就不会误判 module lifecycle 为 clean。
- zero-cost 异常分析中的 thrown-name union、statement thrown-name 收集、try/except 覆盖性判断、only-zero-cost、no-unwind、finally helper、finally no-unwind/control-flow 支持性扫描、用户异常构造器内 builtin raise message 支持性扫描、cleanup-temporary unwind 扫描，以及 `ExceptionRecord` view call use-kind 分析同样检查所有静态 target。静态 target 集合已覆盖 direct call、variant method case、type-object static method case、普通 constructor，以及 interface/variant type-object constructor dispatch 的具体 case constructor，避免多 target call 只因第一个 target clean、no-unwind、只读 record view 或已被 catch 就误入 clean/no-unwind 路径。
- clean callable storage source 判定也按所有静态 target 收敛：call result 只有在每个可能 target 都返回 clean callable / clean callable container storage 时，才可作为 clean storage source；实际 call lowering 生成的结果变量也复用同一 all-target 规则，只有所有 target 都返回 clean storage 且参数列表闭合时才传播 `callable_abi`、list/dict/set element ABI、tuple element ABI metadata，避免 mixed target call result 或动态参数边界后的结果被当成 clean ABI 动态调用。普通 runtime `**kwargs` 若已由语义阶段展开为 clean helper 返回 `dict[str, T]` 的静态 key subscript，则可在 active zero-cost EH 中保持 clean callable result；源码仍残留的 `kw_unpack_args` / `_runtime_kwarg_sources` 或 mixed/legacy target 继续保守。
- callable 实参 lowering 已改为跟随 call-site 的 clean value 参数策略：direct call 与 attribute call 不再用 `_function_supports_zero_cost_fast_path()` 重新猜测目标参数 layout，也不再通过旧 call-site legacy exception policy 决定是否追加 hidden state。`_call_site_uses_clean_value_param_abi()` 只把真实 legacy callable storage target 作为保守参数 ABI 边界；普通 direct/static call 若目标仍不是 clean ABI，应由 support scanner / unsupported boundary 拒绝，避免 LLVM 函数签名与实参 callable struct 类型不一致。
- callable 实参 ownership 已按 direct callee 形参边界补齐一条主线：owned closure value 传给 `callable[...]` 形参时，所有权转移给 callee 参数槽，caller 不再生成同一 env 的 `callable_temp_cleanup_addr`。这避免 by-value captured local function 作为 callable-union 参数传递时 caller/callee 双重释放 closure env；非 callable owned 实参 cleanup 和其它调用形态的保守边界仍按原规则继续收口。
- tuple 实参 ownership 同步按 direct callee 形参边界处理：owned tuple call result 传给 `tuple[...]` 形参时，caller 不再生成 `tuple_temp_cleanup_addr` 清理同一份 tuple；callee 参数槽负责 cleanup。这样 `apply(make(), 1)` 中 `make()` 返回的 `tuple[callable]` 不会在 caller/callee 两侧重复释放 captured callable env。本地 tuple 变量多次传参仍按 value-boundary copy 语义处理。
- by-ref captured callable 的静态调用边界已从“强制 callee explicit”收缩为“clean direct path + unsupported legacy storage boundary”。target/captures 支持 zero-cost fast path 的 by-ref captured local function 会直接生成 clean callable value；不能 clean-lower 的 callable value 仍保持 legacy layout，但不再通过普通 direct call、method/staticmethod/module-qualified attribute call、constructor call、operator overload call、type-object static/constructor dispatch、variant member/static dispatch 或 clean vref callable slot dispatch 的入参边界生成 legacy-to-clean callable adapter。若目标 callee 的 `callable[...]` 形参使用 clean ABI，而 source 是实际 legacy callable value，前序 lowering 必须把 source/storage 迁移到 clean ABI，或把该调用诊断为 unsupported boundary；传给 explicit ABI callable 参数或保守 legacy storage 时仍使用 legacy callable value，但这不授权 clean caller 重启 hidden `ExceptionState*` bridge。
- runtime callable target 收集也按所有静态 target 收敛：call 参数和默认值会按每个 target 的参数签名分别扫描，避免 mixed target call 漏掉后续 target 需要的 runtime callable thunk；显式 `_call_target_function()` 单 target 兼容 helper 已删除，后续 call target 分析统一使用 `_call_target_functions()`。
- explicit caller 调用 clean runtime callable value 的 mixed ABI bridge 已删除。仍处于旧 ABI 的函数不能通过局部 `ExceptionState` 捕获 clean callable 的 zero-cost carrier；相关路径需要迁移到 clean caller 主线，或作为明确 unsupported boundary 处理。
- explicit caller 调用 clean vref dynamic method slot 的 mixed ABI bridge也已删除。zero-cost caller 继续取 clean vtable slot并发 indirect `invoke`；仍处于 explicit-state ABI 的 caller 也不能使用 legacy vref slot / `exception_state` 路径，只能迁移到 clean vref ABI 或报 unsupported boundary，避免 clean-to-explicit bridge 或 legacy slot 继续作为兼容出口。
- owned runtime container fast-path closure 也已改为检查所有静态 call target；函数体内多 target call 只要任一 target 不满足 owned container fast-path，当前函数不会被误判为 clean/no-unwind container path。
- clean vref receiver 的函数调用结果判定也按所有静态 target 收敛：只有每个可能 target 都支持 zero-cost fast path，call result 才能作为 clean vref receiver 进入动态调用路径；普通 runtime `**kwargs` unpack 经语义阶段展开为 clean helper 返回 dict 的静态 key subscript 时，已可作为 receiver call 的实参并保持 clean vref dispatch，异常路径会清理 kwargs dict 临时值。`new Class(...)` 后立即 deref 的 clean receiver 路径和返回 owned `list/dict` vref-storage 的 receiver helper 也已放开受控 runtime kwargs：dict key 不含 dynamic ABI、value 是非 owning vref storage（如 `vref[T]` 或 `tuple[vref[T], ...]`）、kwargs helper targets 全部支持 zero-cost 时，可继续取 clean vref slot；mixed/legacy target、callable/owned value 或更复杂 temporary cleanup 仍保持保守。
- Plan A3 的 MIR EH model 已启动：
  - llvmlite 已确认支持 `invoke`、`landingpad`、`resume`。
  - `cyc/mir/eh.py` 已新增 EH region、landing pad、catch clause、cleanup action、invoke terminator 的数据模型。
  - `MirFunction` 已预留 `personality`、`eh_regions`、`landing_blocks` 字段。
  - codegen 已能从手工 EH MIR 生成最小 `invoke` + `landingpad` + `resume` IR 并通过 LLVM verifier。
  - landing pad catch clause 已能发射占位 `__cy_typeinfo_*` symbol，并通过 LLVM verifier。
  - MIR 已新增 `MirCaughtExceptionFieldInstr`，可在 `cy_begin_catch` 后结构化读取 caught exception 的 `type_id`、`message_ptr`、`message_len`、`payload`。
  - codegen 已能将该 MIR 指令发射为对应 `cy_caught_exception_*` runtime helper call。
  - MIR 已新增 `MirCatchDispatchTerminator`，可按 caught exception `type_id` 生成结构化 catch dispatch。
  - codegen 已能将该 terminator 发射为 LLVM `switch`，catch-all 作为 default，unmatched label 作为无 catch-all 时的 default。
  - MIR 已新增 `build_catch_landing_sequence()`，统一组装 landingpad result、`cy_begin_catch`、caught exception 字段读取和 catch dispatch terminator。
  - MIR 已新增 `build_try_catch_layout()`，统一创建 zero-cost `try/except` 的 landing、catch、unmatched/rethrow、after blocks，登记 `MirEHRegion`，并让 unmatched block 默认 `cy_rethrow` 当前 caught exception。
  - `cyc/mir/exceptions.py` 已新增 HIR `except` clause 到 zero-cost `MirCatchClause` 的转换 helper，可按源码顺序展开内建异常继承、用户异常子类和 `BaseException` catch-all。
  - `cyc/mir/expression_calls.py` 已新增 `_emit_call_or_invoke()` / `_emit_zero_cost_invoke_call()`，普通函数调用点已有统一入口，可在 active zero-cost EH region 内切换为 `MirInvokeTerminator`，无 active region 时保持普通 `Opcode.CALL`。顶层 `callable` / `vref` 参数或返回值本身已可作为普通数据通过 clean zero-cost 函数；实际 runtime callable call 与受限 vref dynamic method call 已具备 clean indirect `invoke` 路径，legacy ABI 正在收缩为 callable/vref wrapper 的明确 bridge 和未迁移复杂 ownership 边界。
  - `ExceptionLoweringMixin` 已初始化 `_zero_cost_eh_region_stack`，并提供 `_zero_cost_eh_region(...)` context manager，后续 `_lower_try()` 可用受控 push/pop 管理 active EH region。
  - `compile_file()` 已改为使用 `LLVMCodeGen.generate_ir()`，避免后续 personality 注入被普通编译入口绕过。
  - `_lower_try()` 已接入第一条真实 zero-cost `try/except` 路径：使用 `build_try_catch_layout()` 创建 landing/catch/unmatched/after CFG，用 `_zero_cost_eh_region(...)` 包住 try body，使其中函数调用自动生成 `invoke`；catch body 正常落出时会先清理当前 caught payload（用户异常精确 catch 走静态 cleanup，基类 catch 走动态 type-id cleanup），再发出 `cy_end_catch()` 并跳转 after block；内建异常 catch body 直接 `return` 时也会在 return 前发出 `cy_end_catch()`；unmatched block 在 `cy_begin_catch` 后使用 `cy_rethrow` 继续传播，避免在 active catch context 中直接 `resume`。
  - MIR 已新增 `MirThrowTerminator`，用于表达 active EH region 内的 throw edge；codegen 会将其发射为 `invoke cy_throw(exception_object) ... unwind landing`，normal edge 进入 unreachable block，避免 direct `raise` 在本函数内绕过 landingpad。
  - 当前 runtime 仍只抛一个 C++ carrier exception，因此自动 `try` layout 的物理 landingpad 采用 catch-all clause，Cy-level 类型匹配由 caught `type_id` 的 `switch` 完成；手工 EH MIR 仍可测试 typed landingpad clause 的 IR 形状。
- Plan A2/A4 的 runtime ABI 边界已启动：
  - `cyc/eh_abi.py` 已集中维护 zero-cost EH symbol 名称。
  - `support/eh.cpp` 已提供可链接的 personality、throw/rethrow、begin/end catch 和内建 typeinfo 占位 symbol。
  - `cy_throw` 已通过 C++/Itanium unwinder 抛出内部占位异常对象；手工 EH MIR 生成的可执行文件可用 catch-all landingpad 捕获并返回。
  - MIR 已新增 `Opcode.THROW`，zero-cost/no-handler 模式下的内建异常 `raise` 会构造三字段 `ExceptionObject`，再生成 `cy_throw(exception_object)` + `unreachable`，不再混用 panic trap。
  - `cy_rethrow` 已连接到 C++ rethrow 入口，并已被受限 zero-cost catch body 中的裸 `raise` 使用；当前 built-in except binding / `ExceptionRecord` alias 重新抛出在无同函数外层 handler 时仍可使用 `cy_rethrow`，有同函数外层 handler 时会先复制当前异常字段、关闭当前 catch，再用 `cy_throw` 投递到外层 landing。
  - 当前 `ExceptionObject` 已携带 `type_id`、`message`、`payload`。
  - runtime 侧已新增 captured exception field reader：`cy_caught_exception_type_id`、`cy_caught_exception_message_ptr`、`cy_caught_exception_message_len`、`cy_caught_exception_payload`。
  - object emission + executable link 测试已验证 `cy_begin_catch` 返回的 caught exception 可读回 throw 端写入的 `type_id`、`message` 和 `payload` 字段。
  - 受限 zero-cost `try/except` lowering 已把这些 reader 接入 except dispatch/type matching；内建异常 `except as` 已可构造兼容 `ExceptionRecord`，内建异常 catch body 的裸 `raise`、当前 except binding `raise e`、本地 copy `ExceptionRecord` raise、built-in/null-payload `ExceptionRecord` 参数跨函数 raise 和内建 catch body直接 `return` 已可走 zero-cost 路径；受限用户异常 class name / constructor raise 已可通过 heap payload 进入同一 `cy_throw` / catch dispatch 路径，字段默认 initializer 生成的 synthetic 无参 `__init__`、显式平凡 `__init__`、构造实参中的普通调用和构造器体内 zero-cost helper 调用可在受限条件下执行；用户异常 payload 的 `__init__` 调用、heap `new Class(...)` 构造器调用，以及 `new array[Class, N]()` / placement array 的默认元素构造器调用，已在 MIR lowering 层通过 `_emit_call_or_invoke()` 接入 zero-cost EH；构造器失败时会进入 payload/object/array cleanup landing，若本函数有本地 handler 则复制 caught exception 字段并重新 throw 到原 handler，若没有本地 handler 则纯 cleanup 后 `resume` 到调用方；placement array 构造失败不会释放外部 storage；构造器体内调用 explicit ABI helper 时会让对应构造器和 caller 回退旧 ABI；同一受限场景下 `except MyError as e` 会把 caught payload bitcast 并绑定为 `ref[MyError]` 而不是 `ExceptionRecord`；`except Exception:` / `except BaseException:` 这类无绑定基类 handler 可通过动态 payload cleanup 捕获用户异常并直接 return 或正常落出，`except Exception as e` 在 payload class 不唯一时仍保守回退；用户异常 catch body直接 `return` 和正常落出时都会在关闭 catch 前清理 caught payload；用户异常 catch body 中当前 payload ref alias 的 `raise copy` 会比较 payload 指针，若指向当前 caught payload 则生成 `MirRethrowTerminator` / `cy_rethrow`，若指向另一个用户异常对象，则先清理旧 caught payload、关闭当前 catch，再把新对象作为 payload 抛出；normal-only `try/finally`、return-through-finally、finally-return/raise override 和 loop-exit-through-finally 可在受限条件下保持 clean signature；简单 unwind `try/finally` 可通过 cleanup landing 执行 `finally` 后 `resume`，已支持 finally 无条件 return/break/continue/raise 时清理旧用户异常 payload 后覆盖传播，也支持 finally 中可能 unwind 的 direct call 通过嵌套 cleanup landing 清理旧用户异常 payload 后传播新异常；完整用户异常对象 ownership、构造器失败时动态/部分字段初始化的精细 cleanup、更一般的用户异常 payload record 传播和完整 `finally` 仍待迁移。
  - 当前修正：`finally` return override 的 exit statement 不再允许当前模块内 legacy explicit ABI callee 通过局部 `ExceptionState` bridge 放行。`finally: return legacy(...)` 必须先把 callee 迁移到 clean ABI，或由 support scanner / unsupported boundary 拒绝；caller 函数自身不能为了这类静态 callee 重新打开 hidden state。
  - 当前修正：loop-exit-through-finally 的 try body 也不再允许当前模块内 legacy explicit ABI callee 通过局部 bridge 放行。`legacy(...); break` 必须先迁移 `legacy` 到 clean ABI，或诊断为 unsupported boundary；dynamic dispatch、跨模块 ABI 和更复杂 ownership 仍保持独立边界。
  - 当前修正：嵌套 `try/finally` 的 return / loop-exit 控制流已复用同一支持性判定。内层 `try/finally` 若自身已经可 zero-cost return-through-finally 或 loop-exit-through-finally，外层 finally scanner 不再要求内层完全 no-unwind；但 return 表达式或 loop-exit 前的 callee 若仍是 legacy explicit ABI，必须先迁移到 clean ABI 或作为 unsupported boundary 拒绝，不再通过当前模块静态 legacy bridge 穿过内外 finally cleanup。
  - 当前验证：`finally` raise override 的构造实参不再允许通过当前模块静态 legacy bridge 调用 legacy explicit callee。相关 helper 必须迁移到 clean ABI，或由 support scanner / unsupported boundary 拒绝；legacy explicit callee 的 thrown set unknown 也不能在 nested `try/except BaseException` 中一律视为 no-unwind，因为这会误放开部分 callable storage ABI 混用路径。
  - 当前补充：`ExceptionRecord` 作为只读 view/identity helper 参数已经保持 clean ABI；本轮进一步放开本地容器 literal 的安全视图临时值，例如 `items = {1: copy}` 或 helper 内 `values = [e]` 这类仅构造、不再读取的调试/临时容器，以及后续只做 `len(items)` 的容器大小视图，不再把 catch body 或 helper 拉回 hidden `__cy_legacy_exc_state`。当前还允许通过字面量索引链读取容器内 record view 的 `message` / `type_id`，以及 `len(items[...].message)` 这类只读 message 长度检查；同一类字面量索引结果也可以传给只读 `ExceptionRecord` helper，例如 `read(items[1])`，前提是 callee 只做 record-view 读取。同一个外层表达式内组合多个安全 helper 调用也会保持 clean，不再因聚合表达式本身不是单个 view 而回退。多用户 payload 内容访问若为直接 `unsafe_cast(record.payload)` 可走动态 cleanup；若 `payload` cast 位于 `isinstance(record, MyError)` 或 `type(record) == type(MyError)` 保护的终止分支内，且 cast 目标与 guard 类型一致，则可保持 clean，并继续使用动态 payload cleanup 清理其它可能用户异常。guarded 分支内调用 payload helper 时也会检查 helper 内部 cast 目标；只有 helper 的 `ExceptionRecord` 参数 payload cast 与外层 guard 类型一致时才保持 clean。未保护 payload helper、helper cast 类型不匹配、动态索引、把容器元素传出或让容器真正逃逸现在作为 unsupported diagnostic 报错，不再回退 legacy explicit-state ABI。
- Grounding to always-inline builtin 已经启动：
  - `GroundedFunction` 已增加 inline/purity 类元数据。
  - `generate_basictype_ops.py` 会生成 inline primitive 的 `GroundedFunctionKind.INLINE_PRIMITIVE`、`InlinePolicy.ALWAYS` 和 `Purity.READNONE` metadata；回归测试和总门禁都会在临时目录重新运行 generator，并和 checked-in `cyc/grounding/primitive_types.py` 全文比较，避免手写 generated file 或 generator 漂移。
  - inline primitive LLVM body 已改为按需生成。`_declare_externs()` 不再 eager emit 全部 1798 个 supported body；实际 grounded call 触发 `_define_inline_builtin()`，O0 IR 只携带用到的 internal `alwaysinline` definition。全集 body 可生成性仍由 registry 遍历测试验证，O1+ residual checker 仍扫描全集 symbol。
  - primitive arithmetic、comparison、division/modulo、bitwise、shift 已在 MIR 层以 grounded inline builtin call 表达，并通过 internal `alwaysinline` LLVM 函数落地；代表性用户 primitive operator 的 MIR 函数体不残留对应 numeric opcode，覆盖 int、float、bool 和 mixed primitive 路径，其中 int64 / float64 / bool 的六类比较 operator 都进入 MIR、O0 inline body 与 O1/O2/O3 residual gate。用户 `__add__` overload 会优先落到用户方法 symbol 而不是 primitive fallback。
  - `+`、`-`、`*`、`/`、`//`、`%`、`<`、`>=`、`!=`、`&`、`|`、`^`、`<<`、`>>` 的代表路径已有 IR 级测试覆盖。
  - primitive scalar conversion codegen 已集中到 inline builtin helper，`sext` / `zext` / `trunc` / `sitofp` / `uitofp` / saturating `llvm.fptosi.sat` / `llvm.fptoui.sat` / `fpext` / `fptrunc` 路径已有源级 IR 回归覆盖；`float -> int/uint` 当前只在用户写明目标类型的场景放开，包括变量类型标注初始化、函数返回注解、runtime callable 参数，以及普通 function / method / constructor 参数。overload resolution 会优先选择 exact primitive match，避免 conversion candidate 盖过精确 overload。分支合并和非数值 conversion 仍由 type checker 保守拒绝。`float -> int/uint` 的运行时语义已定义为饱和转换：`NaN` 转为 0，越界值 clamp 到目标整数类型的最小/最大值，避免普通 LLVM `fptosi` / `fptoui` 在 NaN 或越界时产生 UB。
  - import/module 场景下 grounded inline builtin 可见性已有回归：imported dependency 内部的 primitive operator 和主模块 caller 中的 primitive operator 在 O0 均表现为 grounded inline builtin call；O3 后同一 IR 通过 registry-derived residual checker，不残留 `_add_*` / `_sub_*` / `_mul_*` / `_mod_*` 等 inline primitive call。
  - 旧的 C++ arithmetic support header 已从 support 链接链路移除，support IR 不应再引用任何 registry-derived inline primitive fallback symbol，包括 call / invoke / declaration / definition / global reference；`support_sources()` 也继续过滤误标成 `INLINE_PRIMITIVE + ALWAYS` 的 runtime source。
  - O1+ 编译和 support 链接后会检查 inline primitive call 是否残留，发现即失败；残留检查的 symbol 集合从 grounding registry 中所有 supported inline primitive 派生，并已有测试锁住 checker 与 registry 的一致性。
  - 当前修正：supported inline primitive 的判定已集中到 `cyc/grounding/grounded.py`，由 `GroundedFunction` 的 magic name 和参数 arity 驱动，不再由 `c_symbol` 前缀猜测。generator、codegen、extern declaration 和 optimization residual checker 复用同一组 grounded metadata 常量；`__add__` 这类 grounded 操作即使使用不同输出 symbol 也可生成 inline body，名字碰撞但语义未登记的 `_add_*` 风格 symbol 不会被误当成 supported inline primitive。
  - B6 维护规则已固化到 `docs/compiler-pipeline.md`、`docs/mir.md`、`docs/architecture.md` 和 `generate_basictype_ops.py`：新增用户可见 primitive operator 默认必须先进入 generator/grounding metadata；若标记为 inline primitive，必须同步补 `cyc/codegen/inline_builtins.py` 的 LLVM body、O0 grounded-call 断言和 O1+ residual-call checker 覆盖。MIR numeric opcode 只保留给 compiler-internal 低级构造、inline body 内部或明确 legacy fallback。
- 当前验证样本：
  - `python -m unittest tests.unit.test_codegen_eh`：707 tests OK；`python -m unittest tests.unit.test_exception_abi tests.unit.test_mir_eh`：103 tests OK。
  - `python -m unittest tests.integration.test_optimization_cli tests.unit.test_compare_fibonacci_perf`：92 tests OK；其中包含真实 `fibonacci.cy` 的 O3 hot-path guard、primitive MIR grounded-call 入口检查、用户 overload 优先级检查、import/module grounded inline builtin 可见性和 compare-ratio threshold helper。
  - `tests.integration.test_optimization_cli.OptimizationCliTests.test_zero_cost_exception_mainline_matrix_stays_clean`：覆盖 direct `try/except`、用户异常 payload、runtime callable call、vref dynamic call、type-object static call、type-object constructor variant call、type-object owned-result vref direct call、module global class lifecycle、带存储基类的 module global class lifecycle、带 clean callable storage 基类的 module global class lifecycle、module global owned container lifecycle十一条代表主线，逐一断言相关函数不含 `__cy_legacy_exc_state` / `call_exc_flag`。
  - `tests.integration.test_optimization_cli.OptimizationCliTests.test_destructible_class_value_return_and_param_stay_clean_abi`：覆盖带受限 `__del__` 的普通 class value 返回值和 by-value 参数，锁住 `make_box` / `read_box` / `main` 不再因析构函数存在而回退 hidden exception state。
  - `python -m unittest tests.integration.test_vref_integration`：156 tests OK。
  - `python -m unittest tests.integration.test_heap_lifecycle_integration`：43 tests OK。
  - 压缩全量 `tests.integration.test_ref_model_integration`：0 errors / 0 failures；覆盖 clean callable / vref / nested callable storage / variant auto-box / module-global cleanup 等当前 ref-model 主线样本。
  - `python -m unittest tests.integration.test_exception_integration tests.integration.test_heap_lifecycle_integration tests.integration.test_sequence_iterator_integration`：305 tests OK。
  - `python -m unittest -v tests.integration.test_exception_integration.ExceptionIntegrationTests.test_new_constructor_exception_cleanup_resumes_to_outer_handler tests.integration.test_exception_integration.ExceptionIntegrationTests.test_new_array_constructor_exception_cleanup_resumes_to_outer_handler tests.integration.test_exception_integration.ExceptionIntegrationTests.test_try_except_handles_builtin_exception_from_new_constructor tests.integration.test_exception_integration.ExceptionIntegrationTests.test_try_except_handles_builtin_exception_from_new_array_constructor`：4 tests OK。
  - `python -m py_compile cyc/mir/lifetimes.py cyc/mir/functions.py cyc/mir/ir.py cyc/codegen/objects.py cyc/codegen/llvm_gen.py tests/integration/test_exception_integration.py tests/integration/test_heap_lifecycle_integration.py`：OK。
  - `./cy ir -O3 fibonacci.cy | rg 'define i64 @fibonacci|tail call i64 @fibonacci|invoke|__cy_legacy_exc_state|call_exc_flag|_add_int64_int64|_sub_int64_int64|_mul_int64_int64|_div_|_truncdiv_|_mod_'`：只看到干净 `define i64 @fibonacci(i64 %n)` 和递归 `tail call`，未发现异常 state、`invoke` 或 primitive runtime call 残留。
  - 当前窄检查直接抽取 `fibonacci` 函数体，确认 header 为 `define i64 @fibonacci(i64 %n) local_unnamed_addr {`，包含递归 `tail call i64 @fibonacci`，且 `bad=[]`，即热函数体内没有 `__cy_legacy_exc_state`、`call_exc_flag`、`invoke` 或 primitive residual call。
  - `tests.integration.test_optimization_cli.OptimizationCliTests.test_repository_fibonacci_build_uses_direct_native_recursion_on_darwin`：在 Darwin 上构建真实 `fibonacci.cy`，用 `otool -tvV` 抽取 `_fibonacci`，确认原生递归边是 direct call 且不含 indirect call。
  - `python tools/compare_fibonacci_perf.py --runs 3 --cy-opt=-O3 --ir-guard-opt=-O3`：当前机器负载下 C++ `-O2` best `0.331000s`，Cy `-O3` best `0.319366s`，Cy/C++ best ratio `0.965x`；绝对值受负载影响，应和同批次 C++ 对比使用。该脚本同时检查 optimized Fibonacci IR 不含 `__cy_legacy_exc_state`、`call_exc_flag`、`invoke` 和 inline primitive residual call / declaration / symbol reference。
  - `python -m unittest -v tests.integration.test_exception_integration.ExceptionIntegrationTests.test_str_grapheme_len_counts_ascii_clusters`：OK。
  - `python -m unittest tests.integration.test_string_integration`：4 tests OK。
  - `python tools/audit_exception_abi_residuals.py --cy-glob 'examples/**/*.cy' --keep-going`：仓库 `examples` 树全部 clean，覆盖顶层示例和 overload/import 子目录，`explicit_files=0`、`marker_files=0`、`error_files=0`。
  - `python tools/audit_exception_abi_residuals.py --cy-glob 'builtins/*.cy' --keep-going`：3 个内建库样本全部 clean，`explicit_files=0`、`marker_files=0`、`error_files=0`。
  - `python tools/audit_exception_abi_residuals.py --cy-glob 'web/examples/**/*.cy' --keep-going`：33 个 web 学习示例全部 clean，`explicit_files=0`、`marker_files=0`、`error_files=0`。
  - `python -m unittest tests.integration.test_exception_abi_audit_integration`：将 `fibonacci.cy`、builtins、整个 `examples/**/*.cy` 树和 web examples 的批量 exception ABI 审计固化为 integration 回归，并额外用 O3 编译同一批真实样本，锁住优化后无 inline primitive helper call/decl/ref 残留。
- 后续仍需补齐：
  - exception ABI 的完整迁移。当前阶段优先补齐主线闭环：普通函数、direct call/method/constructor、基础 `raise`、基础 `try/except`、基础 cleanup 和顶层 clean dynamic-dispatch；复杂 `finally`、深层 storage、完整 payload ownership 与析构期异常策略按 legacy shim / unsupported boundary 后续逐项删除。
  - 当前已开放的 numeric conversion 覆盖 integer widen/narrow、integer-to-float、显式目标类型场景中的 float-to-int/uint、float widen/narrow，并通过集中 inline conversion body、IR 回归和 JIT 语义回归锁住；分支合并和非数值 conversion 仍保持编译期拒绝。`float -> int/uint` 使用 LLVM saturating conversion intrinsic，语义为 `NaN -> 0`，越界 clamp 到目标整数边界。

## Residual Explicit ABI Boundary Inventory

当前 `rg "ExceptionState|__cy_legacy_exc_state|call_exc_flag|EXPLICIT_STATE" cyc` 的命中应只剩中央物理 ABI 名称；`EXPLICIT_STATE` 作为审计 token 继续防止旧 enum 名称回流。后续实现时先判断新增命中属于哪一类；只有真实待迁移边界应直接进入实现队列，避免把 legacy bridge 或测试哨兵误删。

这条边界现在有可执行审计入口：`python tools/audit_exception_abi_residuals.py` 会扫描 `cyc/**/*.py` 中的 `ExceptionState`、旧 hidden 参数名 `__cy_exc_state`、`call_exc_flag`、`EXPLICIT_STATE` 和旧名 `uses_exception_abi`。当前 compiler source residual total 为 0；mixed bridge、exception lowering、state ops、iterator、codegen、诊断边界、legacy mode policy 和中心物理 ABI 名称都不再有 source residual。注释、错误文案、普通函数 lowering 中的旧 state slot 布局操作、旧 `uses_exception_abi` metadata 命名、explicit fallback mode 选择，以及 state ops / bridge / lowering 的具体旧 state 类型标注都已经从审计面移出。`tests.unit.test_exception_abi_residual_audit` 会在单测中锁住这个要求。新增旧 ABI 引用时，必须先判断它是明确兼容边界，还是应该继续迁移；不能把 hidden state / flag dispatch 散落到未分类文件里。需要逐行审查 compiler source residual 时，使用 `python tools/audit_exception_abi_residuals.py --list-residuals` 输出分类原因、文件、行列、token 和源码行；默认摘要保持只显示分类计数。需要判断某个样例或真实文件还有多少旧 ABI 边界时，使用 `python tools/audit_exception_abi_residuals.py --cy-file <path>` 查看单个文件的 MIR exception ABI mode inventory 和 O0 LLVM IR legacy marker inventory；IR legacy marker 会识别迁移期物理参数名 `__cy_legacy_exc_state`、`call_exc_flag` 和 legacy callable bridge marker。如果单文件编译或类型检查失败，审计工具会输出同一套 Cy source error summary 并返回非零，而不是吐 Python traceback。使用 `--cy-glob '<pattern>' --keep-going` 可批量审计真实 Cy 源文件并汇总 `explicit_files`、`marker_files`、`error_files`。若批量审计发现 legacy 函数或 marker，输出会额外聚合 fallback reason 和 marker 类型计数，用于给 A8 迁移队列排序；`reason=...` 会优先显示结构性原因，只有没有更具体结构性原因时才显示 forced explicit symbol。当前 `unsupported_catch_binding_payload_access` 专门表示 catch binding 的 payload 内容访问缺少足够类型证明，应优先按 payload safety 边界处理，而不是和普通 dynamic dispatch 混在一起。IR marker 会按 LLVM 函数归属输出。例如当前 `fibonacci.cy` 为 8 个 zero-cost 函数、0 个 explicit-state 函数、0 个 legacy IR marker；builtins、普通 examples、overload/import examples 与 web examples 的批量审计均为 0 个 explicit 文件、0 个 legacy marker 文件。

当前补充：`unsupported_user_exception_payload_ref_escape` 专门表示 `except MyError as e` 绑定得到的 typed payload ref 被 `return`、alias return、通过本地 list/dict/tuple literal 或 local mutation 容器取回后 return、经由容器 alias / 索引结果 alias 二跳、作为 helper call 参数传播、经由返回 `ref[MyError]` 的 helper call、经由返回 `list[ref[MyError]]` / `tuple[...]` / `dict[...]` / `variant[...]` 等含 ref 容器的 helper call、写入 persistent object field、写入 global name / global container，或通过 global list/dict/set mutation 写出 handler 生命周期。该类问题优先按 payload ownership / borrowed-ref 生命周期边界处理，不应退回旧 explicit-state ABI 或被归入普通 dynamic dispatch。

当前补充：typed payload ref 可以传给静态可证明只读的 helper，包括普通函数、method 和 `@staticmethod`；只读 helper 再调用另一层只读 helper的窄路径也可保持 clean ABI。本地 `list[ref[MyError]]` / `dict[..., ref[MyError]]` / 本地对象字段等 borrowed-ref 临时容器可在同一 handler 内 append / subscript-assign / field-assign / 取回读取，受控 nested 本地对象字段读取也会继续传播 payload-ref container alias，例如 `box.holder = holder; local_holder = box.holder; x = local_holder.item`。若只作为 `len(...)` 参数读取大小，也按 handler-local read-only boundary 处理；但如果该容器在当前语句之前是 global / object field 等 persistent storage 的本地 alias，例如 `xs = saved_items`、`ys = xs` 或 `xs = saved_holder.items`，再写入 borrowed ref 仍会被拒绝。别名分析按语句顺序生效，后续重绑定不会污染此前已经完成的本地容器暂存。本地对象字段暂存会把对象本身标为 payload-ref container alias，字段读取结果也按 payload-ref container alias 传播，因此返回 holder、返回 `box.holder`、把 holder 传给逃逸 helper或写入 persistent storage 仍会被拒绝。判定规则仍是 borrowed-ref 生命周期规则，而不是通用 effect system：catch body 和 helper 对对应 payload ref 不能写 global/object/persistent storage、不能把 ref 或含 ref 容器传给未知/不安全 helper，不能通过 borrowed ref 或其 alias 写字段，不能通过本地容器元素修改 payload object，不能对 borrowed payload object 或其 alias 发 receiver method call，不能对 borrowed ref / alias / 容器元素执行 `del`，也不能直接或通过 alias / 本地容器 `raise` 该 ref；只读字段访问和同一调用栈内读取 `list[ref[MyError]]` 参数可以保持 clean zero-cost ABI。只读 helper 可以在受限条件下直接返回 borrowed ref alias，但 caller 端只能把结果用于同一表达式内的即时只读访问，例如 `keep_ref(e)().code`；一旦保存 alias、return 出去、返回含 ref 容器、写 global/object field、再传给逃逸 helper，或 alias/container 后重抛 borrowed ref，仍诊断为 `unsupported_user_exception_payload_ref_escape`。只读 helper 比 catch body 更严格：含 borrowed ref 的容器参数也不能写入，且不能返回含 borrowed ref 的容器，因为 helper 边界目前不承诺容器 alias ownership。

调用 lowering 中的局部状态命名应使用 `uses_explicit_exception_state` / `uses_explicit_exception_state_abi` 这类直接描述旧显式 state 的名称。旧 HIR 层 fallback policy helper `hir_function_allows_explicit_exception_state_abi()` / `hir_method_allows_explicit_exception_state_abi()` / `hir_function_uses_explicit_exception_abi_for_mode()` 已删除；legacy boundary 只能作为 unsupported / inventory reason 被诊断，不能通过 HIR helper 重新授权 hidden-state ABI。MIR 层不再有独立的 `uses_explicit_exception_state_abi` metadata 字段；旧 hidden-state ABI 由 `exception_lowering_mode == LEGACY_STATE` 表达。旧名 `uses_exception_abi` 只保留在 residual audit token 中，避免迁移期兼容状态被误读为普通异常语义。

`*args` / `**kwargs` 的 runtime ABI 判定必须使用 HIR 语义 marker，而不是只看参数形状。源码模板通过 `_varargs_template` / `_kwargs_template` 保持非运行时模板边界；生成的 `_varargs_instance` / `_kwargs_instance` 是闭合函数，应继续按普通 zero-cost 支持性判定参与 clean ABI。旧 monomorphizer 也必须给 fixed varargs instance 写入 `_varargs_instance`，避免后续 inference / lowering 把实例误认为源码模板。

旧 hidden state 参数追加不再有 public/helper 入口。`append_exception_state_args()`、`_append_exception_abi_args_for_call()` 和 `ExceptionBridgeLoweringMixin._append_legacy_exception_state_arg()` 均已删除；普通 direct call、zero-cost runtime callable call 和 iterator protocol lowering 不直接拼接旧 state 参数。explicit-state caller 内部调用非 clean runtime callable value 的最后局部分支也已关闭：该路径现在直接诊断为 unsupported runtime callable value without clean callable ABI，不再内联追加当前 `_exc_state`。

普通函数的 exception state setup 也不再有隐式本地 state fallback：`_setup_function_exception_state()` 只接受 `ZERO_COST` 或明确的 `LEGACY_STATE` hidden-state ABI；未知 lowering mode 会直接报错，不再自动分配 `entry_exc_state`。`tests.unit.test_mir_eh` 和 residual audit banned set 会防止这个旧入口回流。

深层 callable storage 的迁移不再继续追加固定层数字段。`CallableStorageAbi` 已作为递归 metadata 模型建立，并会并行写入 `MirVar.callable_storage_abi`；当前已覆盖 zero-cost 参数、参数 materialized slot、owned subscript cleanup temp slot、普通赋值/变量初始化、name/match/subscript load 和 return copy 的 metadata 传播。`_copy_callable_storage_abi()` 现在统一复制递归模型和迁移期 fixed-depth 字段，plain parameter materialized slot、variable declaration initialization、name assignment sync、name/match/subscript expression load、iterator/view source storage、loop/iterator materialized source slot、saved list iterator source slot/load、tuple subscript materialized source slot、owned subscript cleanup temp slot、callable/list/dict/set return-copy 等路径不再各自手写字段列表。cleanup / assignment cleanup / return copy 指令 payload 会携带该递归模型，codegen 通过迁移 adapter 将当前 backend 已能表达的部分投影回旧字段。tuple layout、tuple copy 和 tuple destroy 已开始原生消费递归模型，可覆盖旧字段无法自然表达的 nested tuple callable 纵切；tuple/list/dict/set literal、普通函数参数/返回签名、set 函数返回值递归 metadata、module/global tuple storage、vref clean wrapper 和 type-object static table 的 tuple 参数类型也已开始写入或消费递归模型，其中 list/dict/set mutation lowering payload、list/dict subscript address lowering payload、list slice lowering payload、tuple literal element GEP、tuple element addr / tuple loop target payload、variant construction member payload、saved list iterator element addr payload、saved set iterator element addr payload、saved tuple iterator element addr payload，以及 dict view / saved dict view iterator value addr payload 已开始透传递归 metadata，set 已开始消费 element child LLVM layout、element addr metadata、父容器传入的 nested retain/copy metadata、tuple copy child metadata、assignment target metadata、mutation value layout 和 runtime lifecycle dtor callback；list element 派生路径现在也优先从父容器递归 ABI 投影元素 metadata，覆盖普通 list loop、saved list iterator loop、list 下标、list slice、slice assignment、list concat 和 list append，旧 fixed-depth 字段仅作为迁移期 fallback；variant construction / unwrap / member addr codegen 也会用递归 metadata 选择 clean callable/tuple member layout；tuple copy 中的 list/dict/set child 也会继续传递 child `CallableStorageAbi`；list/dict runtime element/value layout 已从 container-level `CallableStorageAbi` 取 child metadata，覆盖直接 callable 与 tuple child 的 clean LLVM layout；list/dict/set container instruction 入口现在也会从递归 metadata 自动投影旧字段视图，使新的 lowering payload 可以只携带 `callable_storage_abi`；list/dict cleanup/free loop、dict replace/remove 旧值析构和 list slice replacement 旧元素析构也已开始原生消费递归 metadata；closure capture 的 env type、by-value capture store/copy/release 也已开始传递递归 metadata。后续应逐步让完整 lvalue/subscript/copy/cleanup/codegen 原生消费该模型，最终替换 `tuple_elem_tuple_elem_callable_abis` 等固定深度字段。当前在旧 codegen 仍消费固定字段前，更深层任意 container cleanup 和未接入调用点仍属于 legacy bridge 边界。

当前补充：dict value 派生路径也优先从父容器递归 ABI 投影 value metadata，覆盖 dict 下标、`values()` / `items()` value addr/load、saved dict-view iterator loop target 和 `DICT_SET` payload，旧 fixed-depth 字段仅作为迁移期 fallback。

当前补充：list/dict/set element 派生路径也优先从父容器递归 ABI 投影 child metadata，覆盖普通 loop、saved iterator loop、mutation、membership 和 subscript payload，旧 fixed-depth 字段仅作为迁移期 fallback。MIR 侧 list element / dict value / set element child ABI 获取已集中到 `_list_element_callable_storage_abi()`、`_dict_value_callable_storage_abi()` 和 `_set_element_callable_storage_abi()`；codegen 侧对应获取已集中到 `list_element_callable_storage_abi()`、`dict_value_callable_storage_abi()` 和 `set_element_callable_storage_abi()`。runtime lowering、closure capture copy、container cleanup、value-boundary retain fallback 和 tuple child container copy 不再各自手写 `child_callable_storage_abi(..., "list"/"dict_value"/"set")`。list runtime opcode lowering 中从 MIR metadata 计算 element LLVM type 的入口已收口到 `_llvm_list_elem_type_from_meta()`，`LIST_NEW`、`LIST_APPEND`、`LIST_GET_ADDR` 和 `LIST_CONCAT` 不再分别拆 `elem_callable_abi`、`elem_ref_inner_callable_abi` 与 tuple child 字段；set runtime opcode lowering 中从 MIR metadata 计算 element LLVM type 的入口也已收口到 `_llvm_set_elem_type_from_meta()`，`SET_NEW`、`SET_ADD`、`SET_ELEM_ADDR`、`SET_CONTAINS` 和 `SET_REMOVE` 不再分别拆 `elem_callable_abi`、`elem_tuple_elem_callable_abis` 与 recursive storage 字段；dict runtime opcode lowering 中从 MIR metadata 计算 value LLVM type 的入口也已收口到 `_llvm_dict_value_type_from_meta()`，`DICT_NEW`、`DICT_SET`、`DICT_GET_ADDR` 和 `DICT_VALUE_ADDR` 不再分别拆 `value_callable_abi`、`value_ref_inner_callable_abi` 与 tuple child 字段。

当前补充：runtime callable target 收集器的 set literal 分支也按 `CallableStorageAbi.set(child)` 递归判断 clean storage，避免 HIR/MIR 内部构造的 clean set callable storage 被误加入 `legacy_callable_storage_target`；源码层 direct `set[callable]` 仍由 hashability 检查拒绝，不作为用户可见 fallback 边界。

当前补充：返回 `callable[...]` 的函数若所有可达 normal return 都能证明为 clean，或没有可达 normal return（例如函数只抛异常，后面只有不可达的 return），其 callable return layout 也应保持 clean。`function_returns_clean_callable_value` 现在只扫描顶层可达语句，避免 unreachable return 缺少 resolved target metadata 时把函数误判成 legacy callable return。代表路径是 `fail_func() -> callable` 先 `raise ValueError`、后面不可达 `return make_func(...)`；调用方在重赋值失败时仍保留旧 clean callable slot，不再生成 `__cy_clean_callable_legacy_adapter_`。

当前补充：list/dict/set literal 的 result var 和 `LIST_NEW` / `DICT_NEW` / `SET_NEW` payload 现在也优先从 literal-level `CallableStorageAbi` 投影 legacy metadata，constructor lowering 内部推导出的 fixed-depth 字段只作为迁移期 fallback。

当前补充：variant destroy codegen 也开始直接消费 full `CallableStorageAbi.variant(...)`。`VARIANT_DESTROY` payload 若只携带 `callable_storage_abi`，backend 会自行派生 per-member callable storage ABI，再执行对应 member cleanup；`member_callable_storage_abis` 仍作为迁移期兼容输入，但不再是唯一入口。

当前补充：variant runtime lifecycle wrapper 也开始消费 recursive storage layout。raw-buffer set/dict 的 hash/eq/dtor callback 入口接收 erased `i8*`，因此 wrapper 内部必须按 clean variant layout 重新 bitcast；`__cy_hash_variant_clean_*`、`__cy_eq_variant_clean_*` 和 `__cy_dtor_variant_clean_*` 现在会从 `CallableStorageAbi.variant(...)` 派生 member ABI，用 `_llvm_variant_type(..., member_callable_storage_abis=...)` 计算 wrapper 内部 layout，并在 member hash/eq/dtor 处理中使用 member child ABI 的 LLVM type 和 size。这样 `set[variant[tuple[callable], ...]]` 这类 runtime lifecycle callback 不会在 erased pointer 边界退回默认 legacy callable layout。

当前补充：variant value slot layout 也从默认 `_llvm_type(variant)` 收敛到 recursive member ABI。`VARIANT_NEW` 会根据 selected member 的 `callable_storage_abi` 构造 per-member ABI 后调用 `_llvm_variant_type(..., member_callable_storage_abis=...)`；`VARIANT_DESTROY` 的 by-value fallback slot 和 `_emit_variant_copy_value()` 的临时 copy slot 也使用同一计算。`VARIANT_NEW` codegen 还会把同一 per-member ABI 写回 dest 的 `CallableStorageAbi.variant(...)` metadata。这样 variant 构造、复制和销毁不会出现 member 使用 clean callable layout、外层 variant slot 却仍按 legacy/default layout 分配，或后续使用点丢失 clean storage 事实的 ABI 混用。

当前补充：tuple element 派生路径也开始从父 tuple 递归 ABI 投影 element metadata，覆盖 `_tuple_elem_addr()`、静态 tuple 下标 value load、static tuple loop 的 element addr/value/target，以及 dynamic tuple case 内 element load；`tuple[list[callable]]` / `tuple[dict[..., callable]]` 会把 clean 标记落到 list/dict 的 element/value metadata，而不是把 list/dict 值本身误标成 callable。dynamic tuple subscript 的 value merge 与 lvalue/address merge 也已在同构元素场景下改为递归 ABI 合并：只有所有候选元素类型与结果类型一致、且 child `CallableStorageAbi` 结构一致时，merge result 才继承 clean metadata；非同构/variant 合并仍保持保守边界。

当前补充：saved list/set/tuple iterator 和 dict values/items iterator 的 clean callable storage support gate 已改为读取递归 `CallableStorageAbi.has_clean_callable()`，不再只接受 direct callable 或固定层级字段。这样 `tuple(tuple(callable))` 这类深层 clean storage 能进入已迁移 lowering 主线，不再误回退到 legacy explicit ABI 边界。

当前补充：tuple copy 的 list/dict/set/variant child copy 已修正 ABI 层级。父 tuple 若携带 recursive `CallableStorageAbi` child，`_emit_tuple_copy_value()` 会直接把该 child 作为唯一权威 metadata 传给 `_emit_tuple_element_copy()`；旧 fixed-depth tuple element 字段只在没有 recursive child 时作为 fallback。`_emit_tuple_element_copy()` 再把 `CallableStorageAbi.list` / `dict_value` / `set` child 传给对应 container copy helper，variant child 则把 `CallableStorageAbi.variant(...)` 传给 retain/copy 入口。这样 `tuple[list[tuple[callable]]]`、`tuple[dict[..., tuple[callable]]]`、`tuple[set[tuple[callable]]]` 和 `variant[tuple[list[callable]], ...]` 的 value-boundary copy 不再退回 legacy callable layout，也不会让 stale fixed-depth 字段覆盖已证明 clean 的递归 metadata。

当前补充：tuple LLVM layout 本身也开始消费 variant child 的 recursive ABI。`_llvm_tuple_type_for_abi()` 遇到 tuple element 是 `variant[...]` / union，且父 tuple 的 child ABI 为 `CallableStorageAbi.variant(...)` 时，会把该 ABI 继续传给 `_llvm_variant_type()`；这样 `tuple[variant[tuple[callable], int64]]` 这类组合不会只在 copy/destroy 阶段携带 clean metadata，而在 tuple struct layout 阶段退回默认 variant layout。

当前补充：class field LLVM layout 也开始以 recursive `CallableStorageAbi` 为权威来源。`_declare_class_type()` 现在通过统一 helper 为每个字段选择 LLVM type，direct callable、ref/cref callable、tuple 和 variant/union 字段会优先消费 `_clean_callable_field_storage_abis`；继承字段的 base-offset 计算也复用同一 helper，并会沿 class linearization 查找定义该字段的 base class storage metadata。这样 class struct 声明、inherited base pointer adjustment 和字段访问 metadata 不再分别使用旧 fixed-depth 字段与默认 `_llvm_type(...)`。

当前补充：ref/cref 包裹的 recursive storage layout 也收敛到统一 helper。`_llvm_type_for_callable_storage_abi()` 现在能处理完整 `CallableStorageAbi.ref(child)`，通过 child ABI 计算 pointee LLVM type；MIR local/alloca、函数参数和返回值中保存的 `ref_inner_callable_storage_abi` 也会对 inner type 走同一 helper 后再包一层 pointer。这样 `ref[variant[tuple[callable], int64]]`、`cref[tuple[variant[tuple[callable], int64]]]` 这类间接访问不会只记录 clean metadata，却在函数签名或局部槽 pointee type 上退回默认 layout。

当前补充：vref extract-object 后端也改为消费目标 MIR var 的 recursive ref layout。`_emit_vref_extract_object()` 不再只用 `instr.dest.type` 的默认 `_llvm_type(...)`，而是通过 `_llvm_type_for_mir_var(instr.dest)` 计算目标指针类型；因此 `VREF_CALL {extract_object}` 生成的 `ref[variant[tuple[callable], ...]]` 结果若携带 `ref_inner_callable_storage_abi`，会把 inner variant clean metadata 传到 pointee layout。

当前补充：memory lowering 中直接生成 ref 指针值的入口也开始消费目标 MIR var layout。`PTR_ADD` 的整数指针转回 typed pointer、`RAW_ALLOC` 的 element size 和 result bitcast 都通过 `_llvm_type_for_mir_var(instr.dest)` 读取 `ref_inner_callable_storage_abi`；因此 `ref[variant[tuple[callable], ...]]` 这类 clean pointee storage 不会在指针算术或 raw allocation 边界退回默认 pointee layout。

当前补充：普通函数参数和返回值的顶层 recursive storage layout 也改为统一 helper 优先。`_declare_function()` 会先检查 `return_callable_storage_abi` / `param.callable_storage_abi`，并通过 `_llvm_type_for_callable_storage_abi()` 计算 clean LLVM signature；旧的 tuple fixed-depth metadata 分支只作为兼容 fallback。这样顶层 `variant[tuple[callable], ...]`、`tuple[variant[...]]`、`array[tuple[callable], N]` 以及后续其它 recursive storage 形态不会因为函数边界仍只识别 tuple 特判而退回默认 layout。返回值 support scanner 也已补上通用 recursive storage 判定，`return array[tuple[callable], 1]([(f,)])` 会给 MIR function 写入 `return_callable_storage_abi=array(tuple(callable(clean)))`。

当前补充：module global storage 也从 tuple-only metadata 放开到完整 recursive ABI。MIR global lowering 不再只给 tuple global 写 `callable_storage_abi`，而是对所有可证明 clean 的 callable storage type 写入 recursive model；global declaration codegen 也优先通过 `_llvm_type_for_callable_storage_abi()` 生成 storage type。这样顶层 `variant[tuple[callable], ...]` 和 `array[tuple[callable], N]` global 不会在 module storage 边界丢失 clean layout。

当前补充：codegen 侧迁移 adapter `with_projected_callable_storage_fields()` 现在以递归 `CallableStorageAbi` 为权威来源。对于 recursive model 已能表达的字段，会覆盖同 payload 中 stale fixed-depth 字段；旧字段只补充 recursive model 暂未覆盖的路径。这把 backend 消费顺序和 MIR 侧“递归优先、fixed-depth fallback”的投影策略对齐。

当前补充：codegen metadata binding helper 也内置递归优先投影。`bind_list_metadata_from_meta()`、`bind_list_element_metadata_from_meta()`、`bind_dict_metadata_from_meta()`、`bind_dict_value_metadata_from_meta()`、`bind_set_metadata_from_meta()`、`bind_set_element_metadata_from_meta()`、`bind_tuple_metadata_from_meta()` 和 `bind_storage_value_metadata_from_meta()` 会在写入 `MirVar` metadata 前先执行 `with_projected_callable_storage_fields()`；调用方即使没有显式 expansion，也不会让 stale fixed-depth 字段覆盖 recursive `CallableStorageAbi`。旧字段仍作为无递归 ABI 时的 fallback。

当前补充：container value-boundary retain 的中央入口也开始递归优先消费 metadata。`_retain_value_for_container_boundary()` 若收到当前 value 的 recursive `CallableStorageAbi`，会先投影出 list element、dict value 和 tuple element metadata，再调用 `_retain_list_for_value_boundary()`、`_retain_dict_for_value_boundary()` 或 `_retain_tuple_for_value_boundary()`；调用方传入的 fixed-depth 字段只在 recursive ABI 没有表达对应字段时 fallback。直接 list/dict/set retain helper 也同步内置投影：`_retain_list_for_value_boundary()` 会把 element child ABI 包成 `CallableStorageAbi.list(child)` 投影 `elem_*` 字段，`_retain_dict_for_value_boundary()` 会把 value child ABI 包成 `CallableStorageAbi.dict_value(child)` 投影 `value_*` 字段，`_retain_set_for_value_boundary()` 则从父 set ABI 投影 `elem_*` 字段。这样 list/dict/set copy loop、variant copy 和其它 container retain 调用点不需要继续把旧字段作为唯一事实源。

当前补充：list/dict/set copy helper 本身也开始递归优先消费 metadata。`_emit_list_copy_value()`、`_clone_list_with_retained_values()`、`_retain_list_elements_in_place()`、`_emit_dict_copy_value()` 和 `_emit_set_copy_value()` 会在入口把传入的 element/value child `CallableStorageAbi` 包装成对应父容器 ABI 并投影旧字段视图；投影结果优先于调用方传入的 fixed-depth 字段。这样 closure capture copy、tuple child copy、return copy、variant copy 和其它直接调用 container copy helper 的路径，即使只传递递归 ABI，也不会被 stale fixed-depth metadata 带回 legacy callable layout。

当前补充：`bind_storage_value_metadata_from_meta()` 已覆盖 `HirVariantType`。variant unwrap / member-address 取出的 member 如果本身还是带 callable storage 的 variant，会把 `CallableStorageAbi.variant(...)` 保留到目标变量上，避免 nested variant member 在 codegen 绑定阶段丢失 clean storage metadata。

当前补充：nested variant 的 LLVM layout 计算也开始消费 recursive callable storage metadata。`_llvm_variant_type()` 现在可接收 full `CallableStorageAbi.variant(...)` 或 per-member ABI，并在 `normalize_variant_type()` 扁平化成员后同步扁平化 ABI；`_llvm_variant_member_value_type()` 遇到 variant member 时会把对应 ABI 继续传入内层 variant layout。带 `callable_storage_abi` 的 variant `MirVar` 在 alloca 类型映射中也会走同一入口，避免 metadata 已绑定但局部槽仍按默认 variant layout 计算。

当前补充：`VARIANT_MEMBER_ADDR` 的 by-value fallback slot 也改为消费 recursive metadata。当 source variant 不是 pointer value，需要先 materialize 到临时 slot 后再取 member address 时，backend 会根据 `member_index` 把 payload 中的 member `CallableStorageAbi` 投影成 per-member ABI 并传给 `_llvm_variant_type()`，避免 member address 本身使用 clean metadata，但临时 variant slot 仍按默认 layout 建立。

当前补充：callable thunk 的 variant return 装箱也接入 recursive callable storage metadata。真实函数返回值需要适配到 `variant[...]` callable 签名时，`_adapt_callable_thunk_return()` 会按目标 variant return type 推导 `CallableStorageAbi.variant(...)`，用同一 variant layout/member lowering 写入 active member，避免 clean `tuple[callable]` 这类返回值在 thunk 装箱时退回默认 legacy member type。

当前补充：callable thunk variant return 的 active member 选择也改为基于 HIR return type key，而不是比较默认 `_llvm_type(...)` 字符串。这样 member selection 不再依赖旧 LLVM layout，后续 recursive clean storage layout 扩展不会被旧类型映射反向牵制。

当前补充：callable union dispatch thunk 的 member 抽取也接入 recursive storage layout。`_extract_callable_union_arg()` 从 union-as-variant 参数 payload 中抽取 `tuple[callable]` 等 member 时，会用 member 的 `CallableStorageAbi` 计算 payload LLVM type；clean callable union 参数不再在 dispatch thunk 内用默认 legacy layout 解读数据区。

当前补充：compiler/runtime 总门禁的 `callable_storage_abi` guard 已覆盖多个 recursive layout 断点。内部 recording codegen 会验证 callable thunk variant return 的 member selection 不调用 `_llvm_type(...)`，并验证 callable thunk variant return wrapper 的 layout/member value type 消费 `tuple(callable(clean))`；验证 callable union dispatch 抽取 `tuple[callable]` member 时消费 `tuple(callable(clean))`，验证 `variant[ref[variant[tuple[tuple[callable]], int64]], ...]` 这类 ref member payload 会继续把 inner variant 的 `CallableStorageAbi` 传给 variant layout helper，验证 tuple ref-inner metadata binder 会保留 `tuple[ref[callable]]` 的 projected `tuple_elem_ref_inner_callable_abis`，并要求 codegen tuple projection metadata 通过共享 helper 写回，防止 binder 重新散写 `tuple_elem_*` / `*_tuple_elem_*` 字段；验证普通函数参数/返回值上的顶层 `variant[...]`、`ref[variant[...]]` 和 `array[tuple[callable], N]` 签名会消费 recursive ABI，验证 `array[callable]` 可表达为 `array(callable(clean))` 且 LLVM array element 使用 clean callable layout，并验证通用 storage value metadata binding、array lifecycle lowering、array read lowering、array iterator storage layout、array initializer value-boundary、array constructor expression 和 array subscript assignment lowering 都会保留/消费 array recursive ABI；新增 source gate 要求 MIR array element metadata 通过共享 helper 投影，防止 direct loop、saved iterator loop、membership scan、subscript lvalue、lifetime element addr 或 array literal constructor 重新散写 `array -> child -> project`；同类 source gate 也要求 MIR list/dict/set child ABI 通过 `_list_element_callable_storage_abi()`、`_dict_value_callable_storage_abi()` 和 `_set_element_callable_storage_abi()` 获取，防止 list/dict subscript lvalue、list direct/saved iterator loop、dict view value、set direct/saved iterator loop 或 clean ref callable storage source 判定重新散写普通 `_callable_storage_child_abi(..., "list"/"dict_value"/"set")`；codegen 侧要求 array initializer / cleanup / value-boundary retain 使用共享 `array_element_callable_storage_abi()`，防止 backend 重新散写 `child_callable_storage_abi(..., "array")`，也要求 backend list/dict/set child ABI 通过 `list_element_callable_storage_abi()`、`dict_value_callable_storage_abi()` 和 `set_element_callable_storage_abi()` 获取，防止 runtime lowering、closure capture copy、container cleanup、value-boundary retain fallback 或 tuple child container copy 重新散写 `child_callable_storage_abi(..., "list"/"dict_value"/"set")`；验证 vref extract-object、`PTR_ADD` 和 `RAW_ALLOC` 这些直接生成 typed ref 指针的路径会通过 `_llvm_type_for_mir_var()` 消费 dest 上的 recursive ref ABI，验证 module global variant / array storage、class field storage declaration 和 inherited class field offset 计算会消费对应 storage owner 上的 recursive ABI，验证 vref / type-object static dispatch 的 array 参数 clean-index 判定会消费 recursive ABI，验证 by-value / by-ref closure capture 会把 variant recursive ABI 用到 env slot layout，且 by-value capture 的 copy/release callback 会把 per-member recursive ABI 传给 variant copy/destroy，验证 list/dict/set container cleanup wrapper 会把 recursive ABI 继续传给 `_emit_container_free_value()`，并验证 variant hash/eq/dtor runtime lifecycle wrapper 会用 per-member recursive ABI 计算 erased `i8*` 内部 layout；因此这些 layout / binding / lowering 断点回退会让总门禁失败，而不只依赖局部单测。

当前补充：type-object constructor witness table 的 non-owned variant result slot 也改为消费 recursive storage layout。`TYPE_OBJECT_CONSTRUCTOR_CALL` 在 `result_kind="variant"` 时会通过 `_llvm_type_object_constructor_result_type()` 计算 result slot 类型，内部使用 `clean_callable_storage_abi_for_type(result_type)` 和 `_llvm_type_for_callable_storage_abi()`；因此 `variant[tuple[callable], ...]` 这类 constructor dispatch result 不再用默认 `_llvm_type(variant)` 建 slot。`callable_storage_abi` 总门禁同步覆盖该 result layout。

当前补充：variant member value type 的 `ref` / `cref` 边界也接入同一 recursive layout helper。`_llvm_variant_member_value_type()` 遇到 `ref[...]` / `cref[...]` member 且携带 `CallableStorageAbi.ref(child)` 时，会通过 `_llvm_type_for_callable_storage_abi()` 继续把 child ABI 传给 pointee layout；例如 `variant[ref[variant[tuple[callable], int64]], ...]` 不会在 member payload type 计算阶段丢失 inner variant 的 clean callable storage metadata。

旧 explicit-state 调用后 flag dispatch helper `_emit_explicit_exception_state_check_after_call()` 已删除。旧的 `_emit_exception_check_after_call()` 名称也已经禁止在 compiler source 中回流，避免旧 flag dispatch 被误用为通用 zero-cost EH 工具。

普通 lowering 文件不直接 import 已删除的 `uses_explicit_exception_state_abi()` public helper 读取 MIR metadata。当前函数级的旧 ABI 反向 helper `_current_function_uses_explicit_exception_state_abi()` 也已退役：ordinary lowering 应优先用 `_current_function_uses_zero_cost_exception_abi()` / `_current_function_can_use_clean_dynamic_dispatch()` 这类正向 zero-cost helper 判断 clean 路径。函数签名 setup 不再查询 authorized legacy shim，也不会追加 hidden exception-state 参数。

旧 `ExceptionAbiContextMixin._call_site_uses_legacy_exception_abi()` call-site policy helper 已删除。真实 legacy callable storage target 只保留为 inventory / unsupported diagnostic 边界，不再触发旧 hidden-state call ABI；普通 unsupported direct callee 不再因为 HIR fallback metadata 或 legacy callable target inventory 自动进入 call-site legacy bridge，而应由 support scanner / unsupported boundary 拒绝。具体 lowering 模块不再重新定义这条策略；若未来确实需要兼容桥，必须先在计划中写明边界并补 residual audit。

函数是否是未迁移 exception ABI 边界由 `ExceptionAbiContextMixin._function_is_unsupported_exception_abi_boundary()` 统一判断。异常语义分析、函数支持性分析、protocol helper gate 和静态 callee gate 都应使用该 helper 表达“目标不是 clean，必须拒绝或保守处理”。真实 legacy callable storage target 由 `_is_legacy_callable_storage_target()` / `_is_legacy_callable_storage_target_name()` 表示，只作为 inventory / unsupported diagnostic 边界，不再通过额外的 legacy fallback wrapper 表达。

iterator protocol 的旧 iterator-local state 已从 loop/dispatch lowering 删除。`iterator_exceptions.py`、`_alloc_iterator_exception_state()` 和 iterator-local propagation helper 不再作为主线库存存在；`iterator_loops.py` 中 `__next__` 要么进入 zero-cost iterator EH layout，要么作为 unsupported legacy iterator protocol boundary 拒绝。StopIteration 分流语义仍是 iterator 专用逻辑，但不再通过 `iter_exc_state` 或旧 explicit state copy 表达。

mixed ABI bridge 文件已删除。旧 clean carrier 写回 explicit state、zero-cost caller 调 legacy direct/static callee、runtime callable legacy value bridge，以及 explicit caller 调 clean callee 的专用 bridge 都不再作为可复用入口存在；`expression_calls.py` 也不再为 explicit-state caller 的非 clean runtime callable value 追加当前 `_exc_state`，该路径必须迁移到 clean callable ABI 或作为 unsupported boundary 拒绝。

`exceptions.py` 的默认 try/except/finally lowering 不再回退到 legacy explicit-state try generator；不支持的 try 形态会作为 unsupported zero-cost boundary 暴露，而不是静默生成旧 hidden-state ABI。旧 explicit-state try generator `_lower_explicit_state_try()` 以及后续残留的旧 flag-dispatch `_emit_except_dispatch()` / `_bind_except_as_name()` / `_bind_user_exception_as_name()` / `_bind_exception_record_as_name()` 已删除并加入 residual audit / combined gate 的禁止回流清单。剩余旧 state 读取只允许出现在明确库存路径，并通过 `ExplicitExceptionOpsMixin` helper 访问 flag、type/message/payload、exception object 和 propagation marker；异常 type/message/payload 的中性 value carrier 命名为 `ExceptionObjectValues`，不再使用旧 `ExceptionState*` 命名。

旧的 lowering 后处理 `patch_exception_abi_calls()` 已删除。迁移期若某个调用确实需要旧 hidden state 参数，必须由对应 call lowering / bridge 在构造 call args 时显式追加；不能再依赖全局 MIR pass 在最后补参数。这让 A8 后续删除旧 ABI 时能从具体 call site 和 bridge 入口推进。

| 类别 | 当前入口 | 保留原因 | 删除条件 |
| --- | --- | --- | --- |
| 集中 ABI 定义 | `cyc/mir/exception_abi.py`、`cyc/mir/ir.py::MirFunction.exception_lowering_mode` | 迁移期仍需要表达旧函数签名、hidden state 参数、state slot 和显式 flag dispatch；`MirFunction.uses_explicit_exception_state_abi` 字段已删除，不能再作为独立策略入口恢复。 | A8 删除旧默认路径后，只保留兼容 shim 所需的最小 ABI 数据结构；普通 MIR function 不再以 explicit-state marker 决定默认签名。 |
| explicit-state arg helper | 无通用入口；非 clean runtime callable value 在 `expression_calls.py` 中直接报 unsupported boundary | direct static legacy bridge 已关闭，旧 `_prepare_zero_cost_legacy_call_bridge()` helper 已删除；普通 direct call、method、constructor、assignment、variant、sequence 和 iterator lowering 不会为 clean caller 临时创建 `legacy_call_exc_state`。generic direct/static call 参数追加入口 `_append_exception_abi_args_for_call()` / `_should_use_exception_abi_for_call()` 已删除，constructor `NEW_OBJECT` 路径也不再透传旧 `ctor_exception` state metadata。runtime callable legacy value bridge 也已删除：`_prepare_zero_cost_runtime_callable_legacy_bridge()` / `_emit_runtime_callable_with_zero_cost_legacy_bridge()` / `_emit_zero_cost_runtime_callable_exception_bridge()` 均禁止回流；zero-cost caller 和 explicit-state caller 遇到非 clean runtime callable value 时都直接作为 unsupported boundary 报错，而不是分配或复用 legacy exception state。explicit caller 调 clean runtime callable、direct function、module-qualified function、class staticmethod、普通 class method、constructor、class assignment helper、operator overload helper、非-vref sequence protocol helper、variant member/static helper、vref dynamic method slot、vref sequence protocol helper 和 iterator protocol helper 的专用 bridge 已删除，这些调用走普通 clean call/invoke、legacy vref slot 或明确 unsupported boundary。`_prepare_explicit_state_clean_call_bridge()` / `_emit_call_with_explicit_state_clean_bridge()`、旧 clean carrier 写回 state 的 `_new_clean_bridge_landing()` / `_emit_clean_bridge_landing_to_state()`、以及最后的 `ExceptionBridgeLoweringMixin._append_legacy_exception_state_arg()` helper 本身也已删除，并由 residual audit 防止回流。 | 若未来出现真实 legacy runtime callable storage 调用需求，应先迁移 source/storage 到 clean callable ABI；不得恢复通用 bridge mixin / hidden state 参数追加。 |
| explicit caller / legacy flag dispatch | 无通用 flag-dispatch helper；只允许明确 legacy shim 数据结构 | 普通函数/方法不再通过 lowering mode 回退旧 ABI；internal module lifecycle gate 失败也直接诊断，不再产出 `LEGACY_STATE` 函数。旧 iterator-local state、旧 call-after-flag dispatch helper 和局部 explicit state 分配 helper均已删除。 | 若仍有库存项，需要给出 clean lowering 或明确 unsupported 诊断；不得恢复通用 `call_exc_flag` dispatch helper。 |
| 函数 / module lifecycle support 判定 | `cyc/mir/functions.py::_internal_module_function_exception_lowering_mode()`、`_module_lifecycle_supports_zero_cost_fast_path()`、普通函数 support/reason helpers | 普通函数的 mode policy 不再有 helper 分支，MIR metadata 直接固定 zero-cost；support 判定负责产出 unsupported reason 并阻止不支持的路径误入 clean lowering。当前仍用于尚未迁移的未列明复杂 nested callable storage、复杂 externalized dependency ABI、不可静态桥接 initializer / constructor-argument call、析构期异常策略等边界；直接 externalized imported function 的 throw/catch 主线、externalized dependency 中定义的用户异常 class/payload 直接 throw/catch 主线、externalized 简单 class value 返回后 normal return / exception unwind / by-value 参数槽 dependency destructor cleanup 主线、externalized 简单 `list/dict/set[class]` 返回后的主模块元素或 value destructor cleanup 主线、externalized 简单 `list[dict[..., class]]` / `list[tuple[class]]` / `list[set[class]]` / `dict[..., set[class]]` / `tuple[set[class]]` 返回后的 nested cleanup 主线、externalized 简单 `variant[class, ...]` / `list[variant[class, ...]]` / `dict[..., variant[class, ...]]` / `set[variant[class, ...]]` / `tuple[variant[class, ...]]` / `variant[list[class], ...]` 返回后的 normal/unwind/by-value-parameter variant member cleanup 主线，以及 externalized 简单顶层 `tuple[class]` / `tuple[dict[..., class]]` / `tuple[tuple[class]]` 返回后的 tuple value cleanup 主线，已覆盖，不应作为 blanket fallback 理由；已迁移的 direct list-nested callable clean path、`dict[..., dict -> ... -> dict[..., list -> ... -> list[callable]]]` direct dict/value-list clean path、`dict[..., dict[..., callable]]` direct nested dict-callable clean path、`dict[..., list[dict[..., callable]]]` / `list[dict[..., callable]]` 的 direct 下标、局部赋值/rebind、普通 loop 与 saved list iterator loop 主线、`dict[..., tuple[dict[..., tuple[tuple[tuple[callable]]]]]]` 的 catch-body direct callable call 主线，以及 `tuple[list[callable]]` / `dict[..., tuple[list[callable]]]`、`tuple[dict[..., callable]]` / `dict[..., tuple[dict[..., callable]]]`、`dict[..., tuple[dict[..., dict[..., callable]]]]`、`dict[..., tuple[dict[..., tuple[dict[..., callable]]]]]`、`list[tuple[dict[..., callable]]]` 这类 tuple element container-callable storage 不应再作为 blanket fallback 理由；根类型为 `tuple[...]` 或顶层 `variant[...]` 且内部包含尚未完整迁移的 raw callable storage 时，也可作为 opaque data 穿过 clean 函数边界，实际调用旧 storage 中 callable 时才需要局部 bridge。这里的 variant 保守边界仅指 raw callable storage；已证明 clean 的 class/container variant 仍按各自 ownership cleanup 主线处理。`dict[callable, ...]` key、direct `set[callable]` element 和当前 raw-buffer hash runtime 不支持的 `set[tuple[class]]` 已由语义/hashability 检查拒绝，不应作为 fallback/legacy 队列项。 | 每删除一个 unsupported 条件，必须同时补 executable/codegen 回归，证明正常路径 clean、异常路径 cleanup 正确，并同步本文和专题计划的边界说明。 |

当前优先级：

- **先删主线污染**：如果普通 function / method / constructor、基础 `raise` / `try/except`、Fibonacci 热路径、module lifecycle 主线或顶层 clean callable/vref dispatch 出现 `__cy_legacy_exc_state` / `call_exc_flag`，优先修复。
- **删除旧 bridge**：`legacy_callable_exc_state` 不再作为 runtime callable legacy value 的兼容桥存在；普通 direct/static callee 和 runtime callable call 都不允许重新引入 caller-side legacy exception state。MIR value metadata `legacy_callable_boundary` 暂时只作为库存/诊断信息保留，不再授权 zero-cost caller 生成旧 ABI bridge；generic `_emit_call_with_zero_cost_legacy_bridge()` / `_emit_zero_cost_legacy_call_exception_bridge()` 以及 runtime callable bridge helper 名称均禁止回流。
- **后置长尾删除**：尚未迁移的未列明复杂 nested callable storage、legacy callable storage、复杂 externalized dependency ABI、析构期异常和复杂 payload ownership 先保留为可搜索边界；直接 externalized imported function 的 throw/catch 主线、externalized user-exception payload 直接 throw/catch 主线、externalized 简单 class value 返回后 normal return / exception unwind / by-value 参数槽 dependency destructor cleanup 主线、externalized 简单 `list/dict/set[class]` 返回后的主模块元素或 value destructor cleanup 主线、externalized 简单 `list[dict[..., class]]` / `list[tuple[class]]` / `list[set[class]]` / `dict[..., set[class]]` / `tuple[set[class]]` 返回后的 nested value cleanup 主线，以及 externalized 简单 `variant[class, ...]` / container-of-variant 的 normal/unwind/by-value-parameter cleanup 主线已覆盖，不再作为泛化 fallback；已明确迁移的 direct list-nested callable clean path、`dict[..., dict -> ... -> dict[..., list -> ... -> list[callable]]]` direct dict/value-list clean path、`dict[..., dict[..., callable]]` direct nested dict-callable clean path、`dict[..., list[dict[..., callable]]]` / `list[dict[..., callable]]` 的 direct 下标、局部赋值/rebind、普通 loop 与 saved list iterator loop 主线、`dict[..., tuple[dict[..., tuple[tuple[tuple[callable]]]]]]` 的 catch-body direct callable call 主线，以及 `tuple[list[callable]]` / `dict[..., tuple[list[callable]]]`、`tuple[dict[..., callable]]` / `dict[..., tuple[dict[..., callable]]]`、`dict[..., tuple[dict[..., dict[..., callable]]]]`、`dict[..., tuple[dict[..., tuple[dict[..., callable]]]]]`、`list[tuple[dict[..., callable]]]` 这类 tuple element container-callable storage 不应重新作为泛化 fallback；tuple 根类型或顶层 variant 中携带 raw callable storage 作为普通数据，也不应污染整函数签名。

## Background: Cause And Consequence

### Performance Observation

Fibonacci 递归基准曾用于确认两个性能源头：显式异常 ABI 和 primitive runtime call。早期去掉 `raise` 分支后仍可观察到 Cy 与 C++ 的差距：

```text
Cy -O3:      ~0.106s
C++ -O2:     ~0.086s
```

临时禁用当时的 Cy 显式异常 ABI 后，热路径进一步下降到约 `0.073s`。这说明当时主要成本不是 `_add/_sub` runtime call，而是显式异常状态参数和调用后异常 flag 检查。

当前主线已经不同：Fibonacci 热函数默认进入 clean zero-cost ABI，primitive 操作走 grounded always-inline builtin，并由 `tools/compare_fibonacci_perf.py` 的 IR guard 检查。最近一轮样本为 C++ `-O2` best `0.331000s`、Cy `-O3` best `0.319366s`、Cy/C++ best ratio `0.965x`；84 个真实 Cy 文件的 exception ABI 审计也保持 `explicit_files=0`、`marker_files=0`。当前 IR 形态应保持为干净签名和直接递归调用：

```llvm
define i64 @fibonacci(i64 %n)
  ...
  %left = tail call i64 @fibonacci(i64 %n1)
```

若该形态重新出现 hidden exception state、调用后 flag check、`invoke` 或 primitive residual call，就应视为性能回归。

另一方面，primitive arithmetic 曾经存在两种方向：

- 直接 lowering 到 MIR `Opcode.ADD/SUB/...`，性能直接，但语义层绕开 grounding。
- lowering 到 `_add_int64_int64` 等 runtime function，语义统一，但热路径容易产生 call。

更合理的目标是：

```text
operator syntax
-> grounding / overload resolution
-> internal always-inline builtin function
-> LLVM optimizer inline
-> primitive LLVM instruction
```

这样语义模型统一，最终机器码仍然接近 C++。

### Consequence If Left Unfixed

如果继续保留当前设计，会有两个长期问题：

- 异常 ABI 会持续污染所有可能抛异常的函数签名。即使正常路径没有异常，热路径也要传递 `ExceptionState*` 并在调用后检查 flag，递归和小函数调用密集代码会尤其吃亏。
- primitive operator 的语义和性能会继续分裂。直接落到 MIR opcode 性能好但绕开 grounding；落到 runtime function 语义统一但容易留下 call。后续加入更多 primitive、overload、conversion 或泛型能力时，这种分裂会增加维护成本。

因此，这两个 TODO 的共同目标是：**语义层统一，热路径干净**。异常应该只在真正抛出时付出展开成本；primitive builtin 应该在语义上是函数，在机器码上退化为 LLVM primitive instruction。

## Plan A: Zero-Cost Exception ABI

### Goal

将当前显式异常状态传播迁移到类似 C++ 的表驱动栈展开机制：

- 普通函数签名不再携带 `ExceptionState*`。
- 普通调用后不再检查异常 flag。
- 只有真正发生异常时才进入 unwinder 路径。
- `try/except/finally`、bare `raise`、cleanup、析构都通过 EH region 表达。
- 优先支持 macOS/Linux 的 Itanium ABI 风格；Windows SEH 后续单独规划。

目标不是做 no-throw 静态分析。即使函数理论上可能抛异常，正常路径也不应付显式 flag 传播成本。

### Non-Goals

- 不通过“函数体里没有 `raise` 就去掉异常 ABI”解决问题。
- 不临时牺牲 `try/except/finally` 语义。
- 不先做跨模块异常优化器。
- 不在第一阶段覆盖 Windows SEH。
- 不把析构抛异常的复杂策略一次做完；可以先明确限制。

### Existing Implementation To Replace

需要重点梳理和替换的入口：

- `cyc/mir/exception_abi.py`
  - `hir_function_allows_explicit_exception_state_abi()` / `hir_method_allows_explicit_exception_state_abi()` / `hir_function_uses_explicit_exception_abi_for_mode()` 已删除，不得恢复为 fallback policy 入口。
- `cyc/mir/functions.py`
  - `_setup_function_exception_state()`
  - hidden exception params 注入。
- `cyc/mir/expression_calls.py`
  - 旧 `_append_exception_abi_args_for_call()` / `_should_use_exception_abi_for_call()` 已删除；普通 direct/static call 不再有 generic hidden-state 参数追加入口。
- `cyc/mir/exceptions.py`
  - `raise`
  - `try/except/finally`
  - 调用后的 exception flag check。
- `cyc/mir/iterator_loops.py`
- `cyc/codegen/vref.py`
- `cyc/codegen/objects.py`
- `cyc/codegen/container_utils.py`

这些路径现在共同假设异常是显式状态传播。迁移时要先把边界收紧，再替换内部机制。

### Target LLVM Shape

普通调用应保持干净：

```llvm
%value = call i64 @fibonacci(i64 %n)
```

需要本函数处理异常或 cleanup 的调用使用 `invoke`：

```llvm
%value = invoke i64 @may_throw(i64 %x)
    to label %normal
    unwind label %landing
```

landing pad 负责进入 catch / cleanup：

```llvm
landing:
  %lp = landingpad { ptr, i32 }
      cleanup
      catch ptr @cy_typeinfo_ValueError
```

当前已确认 llvmlite `IRBuilder` 暴露：

- `invoke(fn, args, normal_to, unwind_to, ...)`
- `landingpad(typ, ..., cleanup=False)`
- `resume(landingpad)`

因此第一阶段可继续沿 Itanium-style `invoke` / `landingpad` / `resume` 路径验证。若后续遇到 personality、typeinfo 或平台 ABI 表达不足，再考虑：

- 局部手写 LLVM IR 文本。
- 引入更底层的 LLVM binding。
- 将 EH codegen 作为独立后端模块，避免污染普通 codegen。

### Phase A1: Isolate Current Explicit ABI

目标：先把旧异常 ABI 的入口集中化，降低替换风险。

修改计划：

- 新增或扩展异常 ABI 文档，记录现有 lowering 规则。
- 增加编译器级异常模式枚举，例如：

```python
class ExceptionLoweringMode(Enum):
    LEGACY_STATE = "explicit_state"
    ZERO_COST = "zero_cost"
```

- 在 `MirFunction` 或 compile context 中记录当前 exception lowering mode。
- 收敛 hidden exception param 的生成入口，避免散落在多个 lowering helper 中。
- 给 `ExceptionState` 相关名称加集中常量，便于后续搜索和删除。

当前状态：

- `ExceptionLoweringMode.LEGACY_STATE` / `ZERO_COST` 已定义，legacy mode 的 serialized value 仍是 `"explicit_state"`。
- `DEFAULT_EXCEPTION_LOWERING_MODE` 已指向 `ZERO_COST`；普通函数/方法和 internal module lifecycle 不再通过 lowering mode 选择旧显式 state。unsupported boundary 会记录 reason 并直接诊断为 unsupported zero-cost exception boundary；旧显式 state 只保留给明确 legacy shim 数据结构。
- `MirFunction.exception_lowering_mode` 已可记录当前 lowering strategy。
- 旧 public helper `uses_explicit_exception_state_abi()`、context 内部 setter `_set_explicit_exception_state_abi_marker()` 和 `MirFunction.uses_explicit_exception_state_abi` 字段已删除；MIR 层的 authorized legacy hidden-state shim 查询也已删除。普通 lowering 不再写 marker，也不能只凭 mode 或授权字段启用 hidden-state ABI；audit / profiler 只按实际 `%__cy_legacy_exc_state` 参数识别残留 hidden-state ABI。
- `patch_exception_abi_calls()` 已删除；zero-cost/legacy 调用参数由具体 call lowering 的局部分支显式处理，不再依赖后置 patch pass 或通用 mixed ABI bridge helper。

验收：

- 默认行为不变。
- 现有异常测试全部通过。
- `rg "__cy_legacy_exc_state|ExceptionState|call_exc_flag"` 能定位到有限、明确的旧 ABI 入口。

### Phase A2: Design Cy Exception Object ABI

目标：在改 lowering 前先固定异常对象和类型匹配规则。

需要确定：

- 异常对象内存布局。
- 异常 type id / typeinfo 如何表示。
- 内建异常与用户异常类如何统一。
- `except ValueError as err` 如何拿到异常对象。
- bare `raise` 如何访问当前 active exception。
- 异常 message / payload / traceback 是否纳入第一阶段。

建议第一阶段 ABI：

- runtime exception object 包含：
  - type id。
  - 指向 payload/object 的 pointer。
  - message string 或对象自身的 `__str__` 路径。
- catch dispatch 使用 type id 或 typeinfo pointer。
- traceback 可以先不做，避免扩大范围。

新增 runtime 入口候选：

```text
cy_throw(exception_object) -> noreturn
cy_rethrow(active_exception) -> noreturn
cy_begin_catch(exception_object) -> ptr
cy_end_catch() -> void
cy_caught_exception_type_id(caught_exception) -> int64
cy_caught_exception_message_ptr(caught_exception) -> ptr
cy_caught_exception_message_len(caught_exception) -> int64
cy_caught_exception_payload(caught_exception) -> ptr
```

当前状态：

- Python 侧 ABI symbol 已集中在 `cyc/eh_abi.py`。
- `support/eh.cpp` 已加入 support build 链路，当前导出：
  - `__cy_personality_v0`
  - `cy_throw`
  - `cy_rethrow`
  - `cy_begin_catch`
  - `cy_end_catch`
  - `cy_caught_exception_type_id`
  - `cy_caught_exception_message_ptr`
  - `cy_caught_exception_message_len`
  - `cy_caught_exception_payload`
  - `__cy_typeinfo_BaseException`
  - `__cy_typeinfo_Exception`
  - `__cy_typeinfo_ValueError`
  - `__cy_typeinfo_StopIteration`
- 这些 symbol 目前是可链接 ABI 边界，不代表完整 `try/except` lowering 已完成。
- `cy_throw` 已使用 C++ EH runtime 抛出携带 `type_id`、`message`、`payload` 的内部异常对象。
- `cy_begin_catch` / `cy_end_catch` 已包装 `__cxa_begin_catch` / `__cxa_end_catch`。
- 手工 EH MIR 已能经 object emission + executable link 路径捕获 `cy_throw`。
- runtime field reader 已能从 caught exception 中读回 throw 端写入的字段。
- MCJIT/in-process JIT 对该 C++ exception unwinding 路径不可靠，EH runtime 测试使用可执行文件路径验证。
- 后续仍需把真实 `try/except` lowering 接到这些 helper，并把用户异常对象、继承匹配和 message/payload ownership 设计清楚。

验收：

- ABI 文档写清楚内存布局和 ownership。
- C++/LLVM runtime 原型能单独编译。
- 类型匹配规则覆盖内建异常、用户异常、继承关系。

### Phase A3: Add MIR EH Model

目标：让 MIR 能表达异常控制流，而不是靠异常 flag 模拟。

新增或修改：

- `cyc/mir/eh.py`
  - `MirEHRegion`
  - `MirLandingPad`
  - `MirCatchClause`
  - `MirCleanupAction`
  - `MirInvokeTerminator`
  - `MirBeginCatchInstr`
  - `MirCaughtExceptionFieldInstr`
  - `MirEndCatchInstr`
  - `MirCatchDispatchTerminator`
  - `MirResumeTerminator`
  - `build_catch_landing_sequence()`
  - `build_try_catch_layout()`
- `MirFunction`
  - `personality`
  - `eh_regions`
  - `landing_blocks`
  - 当前 active EH region stack。
- `MirTerminator`
  - 增加 `Invoke` 或让 call instruction 能带 unwind target。

注意：

- 不建议把 EH 控制流挤进普通 `Opcode.CALL` 的附加字段里。EH 是控制流结构，应在 MIR 上显式可见。
- cleanup 要能被正常路径、return 路径、异常路径复用。

当前状态：

- EH 数据模型已新增并有 unit tests 固定：
  - catch by type name。
  - catch by type id。
  - catch-all。
  - cleanup action grouping。
  - invoke normal/unwind edges。
- `ExceptionLoweringMode.ZERO_COST` 的函数可配置默认 personality；普通函数/方法已默认选择 zero-cost，unsupported boundary 由 metadata/诊断层拦截，不再先显式回退 `LEGACY_STATE`。
- `cyc/codegen/eh.py` 已支持最小 EH codegen：
  - `MirInvokeTerminator` -> LLVM `invoke`。
  - `MirLandingPad` -> LLVM `landingpad`。
  - `MirBeginCatchInstr` -> `cy_begin_catch`。
  - `MirCaughtExceptionFieldInstr` -> `cy_caught_exception_type_id` / `cy_caught_exception_message_ptr` / `cy_caught_exception_message_len` / `cy_caught_exception_payload`。
  - `MirEndCatchInstr` -> `cy_end_catch`。
  - `MirCatchDispatchTerminator` -> LLVM `switch` on caught exception `type_id`。
  - `MirResumeTerminator` -> LLVM `resume`。
  - `MirFunction.personality` -> 函数 personality。
  - `MirCatchClause(type_name=...)` -> 占位 `__cy_typeinfo_<Type>` catch clause。
- `build_catch_landing_sequence()` 已把 landingpad 入口的标准序列收口，后续 `_lower_try()` 不需要手写 begin-catch、field reads、dispatch 的细节；该 builder 现在会自动给函数登记默认 EH personality。
- `build_try_catch_layout()` 已把 try/catch CFG 壳收口，后续 `_lower_try()` 不需要手写 landing/catch/unmatched/after block 创建、`MirEHRegion` 注册和 unmatched `cy_rethrow` terminator。
- HIR `except` clause 到 zero-cost `MirCatchClause` 的桥接 helper 已加入：
  - `except Exception` 会展开为当前 runtime type id 可表达的内建子类和用户异常子类。
  - `except BaseException` 会变为 catch-all，并按源码顺序截断后续不可达 handler。
  - 重叠 handler 会保留第一次匹配语义，避免 `switch` case 重排破坏源码顺序。
- llvmlite 当前没有公开的 function personality setter，因此 personality 先通过受控 IR 文本注入完成，并由 LLVM parser/verifier 测试兜底。
- 普通 `compile_file()` 已通过 `LLVMCodeGen.generate_ir()` 获取最终 IR；无 personality 的普通代码输出不变。
- 第一条真实 `try` lowering 纵切已切到 EH terminator：满足当前支持条件的 `try` body 中函数调用会生成 `MirInvokeTerminator`，直接内建异常 `raise` 会生成 `MirThrowTerminator`；异常进入 landingpad 后读取 caught `type_id` 并做 catch dispatch。用户异常对象、`except as`、`finally`、嵌套 try 和提前控制流仍回退旧显式 ABI。

验收：

- 能手工构造最小 EH MIR 并生成合法 LLVM IR。
- LLVM verifier 通过。
- 普通无异常代码的 MIR 不增加额外复杂度。

### Phase A4: Lower `raise` To Platform Throw

目标：`raise` 不再写 `ExceptionState`，而是构造异常对象并调用 runtime throw。

修改入口：

- `cyc/mir/exceptions.py`
  - `_lower_raise()`
  - `_lower_user_exception_raise()`
  - `_lower_exception_record_raise()`
  - `_lower_bare_raise()`

实现计划：

- `raise ValueError("x")`：
  - 构造异常对象。
  - 调用 `cy_throw(...)`。
  - 当前 block 以 `unreachable` 结束。
- bare `raise`：
  - 从当前 catch context 读取 active exception。
  - 调用 `cy_rethrow(...)`。
- 无 handler 的函数：
  - 不需要 hidden exception param。
  - 直接向上层 unwinder 传播。

当前状态：

- `cy_throw` 已能真实抛出并被手工 catch-all landingpad 捕获。
- `cy_rethrow` symbol 已存在并连接到 C++ rethrow；受限 zero-cost catch body 中的裸 `raise` 会用当前 caught exception context 生成 `MirRethrowTerminator`。当前 built-in except binding / `ExceptionRecord` alias 重新抛出在同函数外层 handler 场景会转为“复制当前异常字段、`cy_end_catch()`、`invoke cy_throw` 到外层 landing”，无同函数外层 handler 时仍可直接 rethrow。
- MIR 已新增 `Opcode.THROW`，codegen 统一通过 `cyc/codegen/eh.py` 发出 `cy_throw(exception_object)` 并结束为 `unreachable`。
- zero-cost/no-handler fast path 中的内建异常 `raise ValueError()` / `raise StopIteration` 已切到 `Opcode.THROW`。
- 该 fast path 会在当前栈帧构造三字段 `ExceptionObject`：`type_id` 写入稳定类型 id，`message` 保存 `raise ValueError("message")` 中的字符串参数或空 `str`，`payload` 写入 null。
- 旧显式 `ExceptionState` 模式下的完整 `try/except/finally` 和 handler 内 reraise 仍保持旧 trap/flag 语义。
- 下一步应继续迁移带构造函数/构造参数的 `_lower_user_exception_raise()`、用户异常对象 `except as` 完整绑定、用户异常 payload record ownership 和 `finally` cleanup。

验收：

- 没有 `try` 的 `raise` 可以正常终止程序并输出错误。
- 生成函数签名不含 `__cy_legacy_exc_state`。
- 旧 ABI 模式测试仍可保留，zero-cost 模式新增单测。

### Phase A5: Lower `try/except/finally`

目标：把当前基于 flag dispatch 的异常控制流迁移到 landing pad / catch dispatch。

修改入口：

- `cyc/mir/exceptions.py`
  - `_lower_try()`
  - zero-cost catch dispatch / landing sequence helpers（旧 `_emit_except_dispatch()` 已删除）
  - `_emit_try_finally_uncaught_propagation()`
  - `_emit_finally_body()`
- `cyc/mir/cleanup.py`

实现计划：

- `try` 内部可能抛异常的 call 使用 `invoke`。
  - `_lower_try()` 应创建 `MirEHRegion`，并用 `_zero_cost_eh_region(region)` 包住 try body lowering。
  - CFG 壳应通过 `build_try_catch_layout()` 创建，避免重复拼装 landing/catch/unmatched/after blocks。
  - try body 内的普通函数调用会经 `_emit_call_or_invoke()` 自动进入 `MirInvokeTerminator`。
  - try body 内直接 `raise BuiltinException` 会构造 `ExceptionObject`，再生成 `MirThrowTerminator`，由 codegen 发射为 `invoke cy_throw(...)`。
- landing pad 中先运行必要 cleanup。
- catch dispatch 根据 type id / typeinfo 选择 `except` 分支。
  - 已有 `_zero_cost_catch_clauses()` helper 可生成 `MirCatchClause` 元数据。
  - 后续 `_lower_try()` 应复用该 helper，不再重新实现 except type expansion。
- `finally` 需要覆盖：
  - 正常 fallthrough。
  - return。
  - break / continue。
  - 异常传播。
- 未捕获异常通过 `resume` 或 runtime rethrow 继续传播。

验收测试：

- 单个 `except`。
- 多个 `except`。
- `except ValueError as err`。
- bare `raise`。
- `try/finally`。
- 嵌套 `try`。
- `return` 与 `finally` 同时存在。
- 异常路径 cleanup 被执行。

当前状态：

- 单个 `except` 的第一条真实纵切已通过 executable-link 回归：`fail()` 在 zero-cost mode 下 `raise ValueError`，`main()` 的 `try` body 通过 `invoke fail()` 捕获并进入 `except ValueError`，最终返回 handler 写入的结果。
- 该纵切已支持 direct `raise BuiltinException` inside same try body：不再直接发 `call cy_throw`，而是通过 `MirThrowTerminator` 发射为可 unwind 的 `invoke cy_throw(...)`。
- 内建异常的 `except ValueError as e` 已支持兼容 `ExceptionRecord` 绑定，`e.message`、`e.type_id` 和 `e.payload` 从 caught exception 字段构造；`raise ValueError("message")` 的 message 会跨 zero-cost throw/catch 保留。
- 受限 catch body 中的裸 `raise` 已支持 zero-cost 重抛：lowering 生成 `MirRethrowTerminator`，codegen 调用 `cy_rethrow`；跨函数 inner catch 裸重抛、outer try 捕获的 executable-link 回归已覆盖。
- 受限 catch body 中当前 built-in except binding 的 `raise e` 已支持 zero-cost 重抛：跨函数/无同函数外层 handler 时复用当前 caught exception context；同函数外层 handler 捕获时会先复制当前异常字段、关闭当前 catch，再 `cy_throw` 到外层 landing，避免在未关闭 catch context 时重新进入外层 handler。对应 executable-link 回归已覆盖。
- 本地 copy `ExceptionRecord` 的 `raise copy` 已支持 zero-cost throw：record-view alias 当前异常时按上述 transfer/rethrow 规则处理；普通 record value 则从 record 字段构造三字段 `ExceptionObject` 并走 `MirThrowTerminator`。跨函数和同函数外层 handler 场景均有 executable-link 回归覆盖。
- `ExceptionRecord` 参数跨函数 raise 已支持 zero-cost throw，包括记录中携带用户异常 payload 的情况：`def bounce(e: ExceptionRecord): raise e` 可保持干净函数签名，catch body 中调用 `bounce(e)` 会生成 `invoke` 并传播到外层 zero-cost handler。catch-cleanup landing 捕获 helper 抛出的新 exception object 后，会比较新 payload 和当前 catch payload；若二者相同，只关闭旧 catch context，不提前析构旧 payload，避免外层 handler 收到悬空用户异常对象。
- `ExceptionRecord` 安全 alias 传给只读 record-view helper 时可保持 zero-cost：callee 参数必须是 `ExceptionRecord`，且只读取 `message` / `type_id`、做 `type(...)` / `isinstance(...)` 视图操作，或在 caller 可证明唯一用户异常 payload时读取并本地使用 `payload`；多用户 payload 的直接 `unsafe_cast(record.payload)` 可保持 clean 并走动态 payload cleanup，`isinstance(record, MyError)` / `type(record) == type(MyError)` 保护的分支内，cast 目标与 guard 类型一致的 payload cast 也可保持 clean。该分支不要求立即终止：payload 可在 guard 内派生为普通局部值，随后统一 return。简单局部 bool guard alias 也可参与证明，例如 `is_my = isinstance(copy, MyError); if is_my: ...`，本地字面量容器索引视图同样可使用 `is_my = isinstance(items[0], MyError)`。guarded 分支中的 payload helper 会递归检查 callee 参数用法：helper 内部 payload cast 目标必须和外层 guard 类型一致，否则作为 unsupported payload access 报错，不再生成 explicit fallback。helper 间链式转调会递归合并 use-kind，安全 record-view source 之间的 alias 重新绑定可继续保留 zero-cost；直接 positional / keyword 传参都可保持 clean ABI；`read(identity(e))`、`read(identity(identity(e)))`、`raise identity(e)` 或 `raise identity(identity(e))` 这类最终回到同一 record-view 名字的直接 identity-call 链也按同一 record-view 处理；非递归 identity helper 链、helper 内本地 alias 返回、返回前只做只读 record-view 局部声明、未使用 local function declaration、赋值或表达式语句的 identity helper、所有分支都返回 record-view alias 的简单 `if/elif/else`，以及无绑定且完整覆盖的 `match` 返回值可继续作为当前 catch 的 record-view alias。只更新 alias 后继续 fallthrough 的 `if` / `match` 也可参与证明，合并后只保留所有路径共同确认的 record-view alias，后续统一 return 仍保持 clean。部分分支提前 `return` identity、其它路径继续 fallthrough 的 `if` / `match` 也会按同一控制流结果合并；没有 wildcard 兜底但后续 fallthrough 返回 identity 的 guarded `match` 可保持 clean。本地 dict/list/tuple literal 若只保存当前 catch 的 record-view，字面量索引结果可直接传给只读 `ExceptionRecord` helper、作为 record-view 重抛源，并可在一个聚合表达式中组合多个安全 helper 调用。容器逃逸、传出、任意非 identity 返回、不确定 alias、自递归/循环递归、仍存在路径不能证明返回 identity 的 match/if 或未保护的多个可能用户 payload helper 内容访问现在是 unsupported boundary。
  - 当前补充：本地 dict/list/tuple literal 的字面量索引结果也可作为 guarded payload cast 的 record-view 表达式。例如 `if isinstance(items[0], MyError): ref[MyError].unsafe_cast(items[0].payload)` 和 `if type(items[1]) == type(MyError): ...` 可保持 clean zero-cost，并继续使用动态 payload cleanup 清理其它可能用户异常。guarded 分支内把字面量索引结果传给 `ExceptionRecord` payload helper 也可保持 clean，但会递归检查 helper 内部 payload cast 的目标类型必须和外层 guard 一致。当前进一步允许把这类字面量索引结果先绑定到局部 record-view alias，例如 `item = items[0]` 或 `item = items[0][0]`，再用 `isinstance(item, MyError)` / `type(item) == type(MyError)` 保护后传给 payload helper；alias 来源仍必须是已证明安全的本地字面量容器和 literal index path。若简单 `if` 分支内把该 alias 重新绑定为同一个 catch record-view 或其它已证明 record-view alias，分支后的 helper 调用仍保持 clean；受限 `match` 分支也可做同类 alias 重绑定，但只支持 literal/wildcard case、无模式绑定，且 subject、guard 和分支体必须只做 record-view 安全操作。未保护的容器索引 payload helper、动态索引、复杂 pattern binding、helper cast 类型不匹配或容器真实逃逸会报 unsupported payload access；裸 `copy = e` 这类 record-view alias 不会被误登记为容器。
  - 当前补充：record-view 本地容器整体传给只读 helper 的边界已打开，例如 `items = [e]` 后在 `isinstance(items[0], MyError)` 保护分支中调用 `read_first(items: list[ExceptionRecord])`。该规则现在也覆盖固定数组构造 `array[ExceptionRecord, N]([e, ...])`：scanner 只把 `HirArrayConsExpr` 且元素全部来自已证明 record-view 的构造视为安全来源，helper 内仍只能通过 literal index path 做 record-view 读取、guarded payload cast 或继续调用同类只读 helper；返回该容器、重绑定参数、动态索引、写入容器或让容器经 helper 逃逸仍诊断为 unsupported payload access，而不是回退 hidden state。array by-value 进入 helper 时，codegen 的 array value-boundary retain 同时处理栈数组指针和值数组两种 LLVM 形态，避免 `array[ExceptionRecord, N]` 参数在 clean invoke 下把 `[N x T]*` 当作 `[N x T]` 逐元素提取。
- catch body 中可能抛异常的调用现在使用 per-catch cleanup landing：unwind 时会按当前 catch 类型清理旧用户异常 payload 并关闭旧 catch context；若当前函数没有外层 active EH region，则 `resume` 新异常给调用方，若存在同函数外层 handler，则读取新异常字段、关闭新旧 catch context，并重新通过 `cy_throw` 投递到外层 landing。这样避免在当前 catch context 未关闭的情况下传播，也避免用户异常旧 payload 泄漏。catch body 中新抛内建异常的 message 表达式、用户异常构造实参，以及直接 statement 形式的当前模块静态 legacy explicit ABI helper，均可通过 local bridge 进入同一 cleanup landing；helper flag 异常会先清理旧 payload，再传播给同函数外层 handler或调用方。
- clean vref 专用 indirect invoke 现在也复用普通 call 的 active unwind label 选择规则。catch body 内的 `item.recover()` 若 wrapper 抛出新异常，会先进入 per-catch cleanup 清理旧用户 payload、关闭当前 catch，再交给外层 handler；不会直接用外层 EH region 绕过旧 payload cleanup。普通 attribute vref call、sequence loop vref call 和 iterator vref method call 共用该规则。
- 内建异常 catch body 直接 `return` 已支持 zero-cost 路径：return 前会发出 `cy_end_catch()`，再执行函数退出清理并返回。
- 受限用户异常 class name / constructor raise 已支持 zero-cost throw：`raise MyError` / `raise MyError(41)` / `raise MyError(code=41)` / `raise MyError(**{"code": 41})` / `raise MyError(seed())` 会分配用户异常 heap payload，将 payload擦除为 `uref` 写入三字段 `ExceptionObject`，再通过 `MirThrowTerminator` / `cy_throw` 进入同一 landingpad dispatch；`except MyError` 可按 class type id 捕获。当前允许无构造器、字段默认 initializer 生成的 synthetic 无参 `__init__`、显式平凡 `__init__`、带默认参数的可默认构造 `__init__`、静态 keyword unpack、构造实参中的普通调用、构造器体内 zero-cost helper 调用，以及构造器体内受限用户异常 direct raise 进入 zero-cost 路径；catch body 中构造器本体 helper 或受限用户异常 direct raise 若抛出新异常，会在旧 catch payload 已清理、旧 catch context 已关闭后，通过 payload constructor cleanup 传播到外层 handler 或调用方；构造实参调用和 payload `__init__` 调用处在 active EH region 内时会生成 `invoke`，并可在 `except MyError as e` 中读取对应字段。
- `@overload __init__` 的用户异常构造器已纳入该受限路径：overload resolution 选中无参或带参构造器后，payload constructor call 会以 `invoke` 进入 active EH region，普通 raise 与 catch body new-raise 的无参/带参组合都有 executable 回归覆盖。
- 受限用户异常对象的 `except MyError as e` 已在 zero-cost 路径下绑定为 payload ref，并通过 IR/executable 测试确认不退回 `ExceptionRecord` 兼容 record；该 ref 当前只保证在 handler 生命周期内有效，`return e`、通过 alias 返回 `ref[MyError]`、先放入本地 list/dict/tuple literal 或经 local mutation 放入容器后再返回索引结果、经由容器 alias / 索引结果 alias 二跳返回、作为 helper call 参数传播、经由返回 `ref[MyError]` 的 helper call 赋给 alias 后返回、经由返回含 `ref[MyError]` 容器的 helper call / 直接返回含 ref 容器、写入对象字段、写入 global name / global container，或通过 global list/dict/set mutation 写出这类 payload ref 逃逸会以 `unsupported_user_exception_payload_ref_escape` 诊断拒绝，直到后续实现明确的 payload ownership transfer / copy 语义；用户异常 catch body 直接 `return` 时已可清理 caught payload 并关闭 catch context；同一 catch 内 payload ref alias 的 `raise copy` 已可保持 clean ABI 并重抛给外层 handler；同一 catch 内抛出另一个用户异常对象时，已通过 executable-link 回归确认会清理当前 payload、`cy_end_catch()` 并传播新 payload 给外层 handler；normal-only `try/finally`、return-through-finally、finally-return/raise override 和 loop-exit-through-finally 在受限条件下可顺序 lower 且不引入 personality、landingpad 或 `__cy_legacy_exc_state`；构造器体内 zero-cost throwing helper call、cleanup-safe message 的内建 direct `raise` 或受限用户异常 direct raise 触发的部分字段初始化 cleanup 已通过 constructor-local runtime flag 覆盖；普通构造器体内 direct statement 形式的当前模块静态 legacy explicit ABI helper、以及用户异常构造器体内 builtin raise message 或 direct statement 形式的同类 helper，均已可通过 local bridge 保持 clean ABI，不再把外层 `try/except` 拉回 hidden state；用户异常构造器参数中的 clean callable 也已纳入 scanner context，`raise RuntimeError(f(...))` 会在 constructor body 内生成 clean indirect `invoke`，避免 payload constructor call 退回旧 callable layout；不可静态 bridge 的 explicit ABI、更复杂 dynamic ABI、构造器体内更复杂未迁移异常控制流、完整用户异常对象 ownership、用户异常对象 `except as` 的完整对象生命周期语义、完整 unwind `finally` 和更完整的异常路径 cleanup 仍未完成。
- `try/finally` 的 zero-cost 支持性扫描继续收束到同一套 clean callable/storage context：try/except no-unwind 分析、statement thrown-name 分析、try/finally unwind cleanup 支持性判定，以及 try body user-exception thrown-name 判定都会重建进入目标 `try` 前的 clean callable list/dict/set/tuple、`ref[callable]` / `cref[callable]` deref 和 saved iterator context。这样 `funcs: list[callable] = [fail]` 在 `try/finally` 前声明、try body 通过 `funcs[0](...)` unwind，或 `slot: ref[callable]` 通过 `slot()(...)` unwind 时，函数仍可保持 clean personality signature，callable 调用生成 indirect `invoke`，`finally` 执行后异常继续传播，不再因 scanner/lowering 上下文分裂回退 hidden state。
- 当前补充：constructor failure cleanup 已覆盖字段 RHS 抛异常、self-field overwrite 参数抛异常、普通 constructor assignment 参数抛异常、constructor expression 临时对象本体抛异常，以及普通 constructor assignment 成功覆盖旧值的 cleanup 场景。若 `self.first = First()` 已完成、`self.second = Second()` 的 RHS constructor 抛出异常，constructor-local initialized flag cleanup 只析构已完成赋值的 `first`，不会误析构尚未完成赋值的 `second`；若 `self.item = Tracked(7)` 后执行 `self.item = Tracked(fail())` 且 constructor 参数抛异常，旧字段会保持 initialized，并只由 constructor-local unwind cleanup 析构一次。普通 `item = Tracked(7); item = Tracked(fail())` 也会先求 RHS constructor 参数，参数抛异常时旧局部对象保持 live，直到函数退出 cleanup 再析构一次。若 RHS constructor 参数成功但 `Tracked.__init__` 本体抛异常，RHS 临时对象尚未完成构造，不会登记到 cleanup 栈，也不会调用其 `__del__`；direct in-place constructor assignment 会在旧 target 析构后把局部 initialized flag 置 false，新 constructor 成功后才置 true。正常 overwrite / assignment 路径会先求 RHS constructor 参数，再清理旧 target、调用新 constructor，并在成功后更新 initialized 状态；同名变量 redefinition 形式的 `item = Tracked(9)` 也会在 RHS 成功后、store 前析构旧 `item`，避免旧 class value 泄漏。返回 class value 的 helper redefinition 也复用该顺序：`item = make_success(9)` 在 helper 返回后清理旧值再 store，`item = make_fail(9)` unwind 时旧值保持 live 并由后续 cleanup 清理。普通 name assignment / 同名 redefinition 的旧值清理已收敛到 registered cleanup 入口，成功覆盖旧值时会按 cleanup 栈处理 class、variant、tuple、list、dict、set、callable、iterator、dict view 和 type-object owned result；list/dict/tuple helper-return 覆盖路径已回归锁住“helper 返回后、store 前释放旧 owner”，list/dict/variant/tuple helper-return 的 RHS unwind 路径也已锁住“旧 owner 不提前释放，异常 cleanup landing 再释放旧 owner”。class-only cleanup-before-store 旧 helper 已删除，后续覆盖旧 owner 只走统一入口。caller-side payload constructor cleanup 继续负责释放 payload storage 并传播原异常。
- 顶层 legacy callable value 已作为局部 shim 收口，同时 zero-cost-safe 的 by-ref captured callable value 已进入 clean 主线：`f = make_fail(); f(...)`、clean callable 参数/局部接收 by-ref captured callable result，以及 direct/method/constructor/operator/staticmethod/module-qualified/vref/type-object callable 参数路径，在 target/captures 支持 zero-cost fast path 时都使用 clean thunk/value。source 是实际 legacy callable result 时，不能再由 clean caller 分配本地 `ExceptionState` 调 legacy thunk；该调用应作为 unsupported boundary，直到 source/storage 迁移到 clean callable ABI。bridge context 会随线性语句传播并在分支后取交集；同一个局部 slot 若后续可能接收真正 legacy callable result，会从声明开始强制 legacy layout，而不是运行时在 clean/legacy layout 之间切换。当前进一步锁住 callable slot 的稳定 layout 规则：未初始化 owner 的 callable slot 首次接收 clean callable RHS 时可采用 clean layout；已有 registered cleanup owner 或已确定 legacy layout 的 slot 接收 clean RHS 时，会直接诊断为 unsupported mixed ABI boundary，不再通过 `_clean_callable_to_legacy_callable` adapter 写入旧 layout。`callable[...]` 参数在入口 clean layout 后再重绑定真实 legacy result 也不再使用 clean-to-legacy callable adapter；这类参数/local storage 必须迁移为 clean callable ABI，或在支持性扫描阶段拒绝。codegen 的 clean callable 判断现在集中到 `_callable_metadata_uses_clean_abi()`，并同时消费顶层 `CallableStorageAbi.callable(clean)`，避免仅有 recursive storage metadata 的 callable value 或 module global 在 function pointer、global declaration、indirect call、copy/free、container lifecycle 或 tuple copy 路径误回 legacy layout。container / nested tuple 等深层 legacy callable storage 暂不放开。
- 当前补充：clean callable return layout 的判定已改为只看顶层可达语句。`callable[...]`、`list[callable]`、`dict[..., callable]`、`set[callable]`、`tuple[callable]` 和 `ref[callable]` / callable storage 返回函数，如果所有可达 normal return 都能证明 clean，或函数没有可达 normal return 且 body 不 fallthrough，就保持 clean return metadata；不可达 unknown return 不再把函数误降级为 legacy callable storage。对应回归覆盖普通 callable 和 list callable storage 的 RHS unwind 重赋值，确认旧 clean slot 保留时不需要 `__cy_clean_callable_legacy_adapter_`。
- 当前补充：callable storage scanner、runtime vref target scanner、异常 throws/support scanner 的 clean callable static binding、vref clean callable 参数 metadata、实际 call argument materialization、direct call / constructor / attr-call / operator overload call-site expected type、method dispatch owner/mangle 解析、type-object static / constructor dispatch 参数 ABI/support 判定、函数入口参数 materialization、vref/interface method slot key / actual-method matching，以及 vref clean wrapper function signature / wrapper 参数布局生成的参数类型读取已统一使用 `type_annotation or resolved_type`。这样泛型实例化、推断后参数或其它未保留源码 annotation 的 callable/container/vref 参数或字段，仍能把已证明 clean 的 callback 参数和 runtime vref target 视为 clean ABI，不会因为 positional 参数、type-object requirement/constructor 参数或 class field 只读 annotation 而误收进 legacy callable storage、漏掉 clean value-boundary 处理、在函数参数 slot 入口丢失 clean callable metadata / owned cleanup 注册、让 clean dynamic dispatch 的 wrapper / interface matching 误判不匹配、让异常支持性扫描丢掉静态 clean callable target、漏掉需要 runtime vref table 的 target，或让 clean vref wrapper 签名退回错误的 aggregate 参数布局；总门禁通过 `runtime_callable_scanner_resolved_param_type_fallback`、`runtime_vref_target_scanner_resolved_member_type_fallback`、`type_object_static_param_resolved_type_fallback`、`type_object_constructor_param_resolved_type_fallback`、`exception_clean_callable_static_binding_resolved_type_fallback`、`vref_callable_param_metadata_resolved_type_fallback`、`call_param_type_helper_resolved_type_fallback`、`call_site_expected_type_resolved_type_fallback`、`method_dispatch_declared_type_resolved_type_fallback`、`function_param_entry_resolved_type_fallback` 和 `vref_method_matching_resolved_type_fallback` 锁住该路径。
- 当前补充：type-object static / constructor dispatch 参数 ABI 已从旧的 `"clean"` 标记扩展为 explicit recursive storage metadata。MIR 的 `TYPE_OBJECT_STATIC_CALL` 写出 `callable_param_storage_abis`，`TYPE_OBJECT_CONSTRUCTOR_CALL` 和 constructor table entry 写出 `arg_callable_storage_abis`；codegen helper 优先消费该 metadata，旧 `callable_param_abis` / `arg_callable_abis` 只作为 fallback。这样 nested callable 参数的 table function pointer ABI 与普通 recursive callable storage ABI 使用同一份事实源。
- 当前补充：type-object constructor helper symbol key 也改为 storage-aware。`arg_callable_storage_abis` 存在时，helper key 使用 recursive ABI 描述；无 storage metadata 时仍保留旧 clean-flag key。这样 helper 名称、helper声明和 call-site bitcast 的参数 ABI 不会分叉。
- 当前补充：callable cleanup/copy helper 不再有隐式 legacy 默认值。`_emit_callable_copy_value()`、`_emit_callable_free_value()` 和 `_callable_dtor_for_type()` 的 `clean` 参数必须由调用点显式传入，防止新增 cleanup/copy 路径因默认 `False` 重新生成 legacy callable layout。
- 当前自动 `try` layout 的 physical landingpad 使用 catch-all carrier，Cy-level type matching 使用 `cy_caught_exception_type_id()` 后的 `switch`。这与 `support/eh.cpp` 当前 C++ carrier exception runtime 一致。

### Phase A6: Calls, Iterators, Vrefs, Containers

目标：替换所有依赖 `ExceptionState` 的边缘路径。

重点文件：

- `cyc/mir/expression_calls.py`
- `cyc/mir/iterator_loops.py`
- `cyc/mir/lifetimes.py`
- `cyc/codegen/vref.py`
- `cyc/codegen/objects.py`
- `cyc/codegen/container_utils.py`

实现计划：

- 普通 call 根据当前 EH region 选择 `call` 或 `invoke`。
  - 普通函数调用已先收口到 `_emit_call_or_invoke()`。
  - `_lower_try()` 通过 `_zero_cost_eh_region(region)` 建立 active EH region 后，可让该入口自动发 `MirInvokeTerminator`。
  - 顶层 `callable` / `vref` 值，以及顶层 `ref` / `cref` 包裹的 callable/vref-bearing 数据，可作为普通数据穿过 clean zero-cost 函数；indirect callable call、vref dynamic method call 和 callable/vref wrapper 的 clean ABI 迁移见 `docs/clean-dynamic-dispatch-abi-plan.md`；container/runtime helper 仍需继续迁入同一策略或明确保留兼容 shim。
- 非 vref iterator next 继续走 iterator 专用 EH layout：zero-cost caller 中 `StopIteration` 分流到 loop merge，其它异常传播到外层 handler 或 `resume`。legacy iterator-local state 路径已删除；不能进入 zero-cost iterator EH layout 的 `__next__` path 应诊断为 unsupported boundary，而不是回退到 `iter_exc_state`。
- container access、runtime allocation 这类可能抛异常的路径逐步统一走 EH-aware call builder 或专用 cleanup landing；当前 owned container direct raise 在无 active EH region 时会在 throw 前清理本函数容器，在 active zero-cost `try/except` 内只清理当前 try scope，owned container 后调用 throwing helper 已通过函数级 cleanup-only landing 清理后 `resume`。
  - 当前补充：普通 clean direct call 的 owned container 实参已接入 call-site cleanup。`fail([1, 2])` 这类 clean `invoke` 会先把 list 实参 materialize 到 cleanup slot；callee 抛异常时，若当前函数有本地 EH region，会先进入 `call_exception_cleanup` 释放 list，再 `cy_rethrow` 到本地 handler；若没有本地 handler，则进入 `function_cleanup_landing` 释放 list 后 `resume` 给调用方 handler；正常返回路径也会释放实参。
  - 当前补充：clean constructor call 的 owned container 实参已接入同一 call-site cleanup。`box = Box([1, 2])` 这类构造调用会在调用 `Box.__init__` 前把 list 实参 materialize 到 cleanup slot；构造器抛异常时，本地 handler 路径先进入 `call_exception_cleanup` 释放实参后 `cy_rethrow`，无本地 handler 路径进入 `function_cleanup_landing` 释放实参后 `resume` 给调用方。legacy explicit constructor 不再通过 clean caller 的 static bridge 放行；对应 constructor 必须迁移到 clean ABI 或被 unsupported boundary 拒绝。callee 侧 by-value container 参数也已登记 cleanup：构造器或普通函数把 `list/dict/set` 参数 clone 到本地 slot 后，normal return、direct raise 和 unwind cleanup 都会释放该参数 copy。
  - 当前补充：operator overload call 的 owned container 实参也已接入 call-site cleanup。`left + [1, 2]` 这类用户 `__add__` 调用会在 zero-cost caller 中 spill RHS list；operator callee 抛异常时先进入 `call_exception_cleanup` 释放实参，再把原异常 rethrow 到本地 handler 或外层 unwinder。这样 direct call、operator overload、constructor call 和 attribute-style call 在 owned argument ownership 上使用同一策略。
  - 当前补充：type-object constructor table call 的 owned container 实参也已接入 call-site cleanup。`vref[Interface](t([1, 2], fail))` 这类 owned-result dynamic construction 会把 list 实参 materialize 到 cleanup slot；constructor 抛异常时，cleanup landing 先释放 hidden owned result carrier，再释放 list 实参，最后 `cy_rethrow` 给本地 handler。这样 static constructor call 和 type-object constructor table call 在 owned argument ownership 上保持一致。
  - 当前补充：type-object constructor table call 已复用普通 call 的 active unwind label helper，lowering-side 不再手写 `active_cleanup or active_unwind_label`。已进入该 lowering 路径时，catch cleanup、scope cleanup 和 function cleanup-only landing 的优先级与 direct call / clean callable / clean vref 一致。non-owned variant result 的 table constructor 和 owned-result constructor 都会在 case may-unwind 且存在 cleanup 风险时发 `invoke`，正常路径在 done block 释放 owned 实参。catch body 中直接构造 owned-result vref 的组合也已进入 clean 主线：`except MyError: return vref[Interface](t([1, 2], fail)).method()` 会从 type-object constructor cases 推导实际 constructor thrown set，constructor 抛出时先释放 hidden owned-result carrier 和 list 实参，再进入 per-catch cleanup 清理旧用户 payload，并交给同函数外层 handler；无 protocol target 的 builtin `len(...)` 已在 thrown-name 分析中与函数支持性判定对齐为 no-unwind。
  - 当前补充：variant / interface type-object constructor case dispatch 的 owned container 实参 cleanup 已改为 case-local。`variant[type[A], type[B]]` 的 `t([1, 2])` 和 interface type-object constructor fallback 不再把各 case 的 cleanup slot 留到 merge 后统一释放；每个 case 正常构造并 box 结果后释放本 case owned 实参，异常边仍走对应 cleanup landing，避免未执行 case 的未初始化 slot 被释放。
  - 当前补充：attribute-style static call 与 type-object static call 的 owned container 实参也已接入 call-site cleanup。普通 `Box.count([1, 2])`、variant static case 和 type-object static fallback case 会在调用前 spill owned 实参，normal return 后释放；若 callee unwind，则先进入 cleanup landing 释放实参，再 `cy_rethrow` / `resume`。type-object static witness table direct-call 也已接入 cleanup-aware `invoke`：no-unwind case 仍发普通 table `call`，may-unwind case 在 active handler、function cleanup-only 或 owned 实参 cleanup 场景下发 `invoke` 到对应 cleanup landing，正常返回后仍在 done block 释放 owned 实参。
  - 当前补充：顶层 `list/dict/set` 签名已打开受限 zero-cost fast path。`list` element、`dict` key/value 或 `set` element 若不含 dynamic callable/vref ABI，且自身不需要 cleanup，或是 zero-cost-safe class value，例如 `list[int64]` / `dict[int64, int64]` / `set[int64]` / `list[Item]`，可作为参数或返回值通过 clean function signature；value-boundary clone 在普通 `call` 和 zero-cost `invoke` 路径保持一致，避免 callee append/set/add 修改 caller 的 source container。runtime keyword unpack 在基础 `dict[str, int64]` 场景下也可保持 clean ABI。当前进一步放开了 nested runtime container element 的递归判定，`list[list[Item]]` / `dict[int64, list[Item]]` 这类不含 dynamic callable/vref ABI、叶子 class value 可 clean 的签名也可保持 clean ABI；`list[tuple[list[Item]]]` 这类 tuple element container 会通过 tuple destructor wrapper 清理内层 storage，也可保持 clean signature。顶层 `tuple[list[Item]]` 参数/返回值也已进入 clean ABI：参数 ownership 转入 callee 参数槽，返回值由 caller 保存后的 cleanup slot 释放。`variant[tuple[list[Item]], int64]` 这类 variant 包裹已支持 owned tuple/container 的临时参数、命名参数和返回值也可保持 clean ABI；variant value-boundary retain 会按 active tag 复制需要 ownership 的 member，variant destroy 会按 active tag 释放 tuple/list。递归 clean callable storage 可证明的 variant member 已进入 `CallableStorageAbi.variant(...)` 主线，variant value-boundary copy/destroy 会按 active tag 使用对应 clean member ABI；clean callable function pointer signature、clean vref wrapper signature 和 type-object static table call signature 也会消费同一递归 metadata，避免 `variant[tuple[callable], ...]` 在动态分发边界退回旧 closure layout。无法证明 clean layout 的 legacy dynamic callable storage 仍按明确 boundary 保守处理。容器字段、callable/vref 元素和其它复杂 cleanup 元素仍按各自边界推进。
  - 当前补充：array callable storage 的主线也已接入 recursive ABI。`CallableStorageAbi.array(child)` 已覆盖 array layout、storage value binding、lifecycle storage、read metadata、initializer value-boundary、constructor/subscript assignment、函数签名和函数返回 value-boundary；`array[tuple[callable]]` 返回值会通过 `ARRAY_COPY` 消费 `return_callable_storage_abi` 并逐元素传递 tuple child ABI，不再只做浅 `LOAD`。
  - 当前补充：`array[callable]` 的 clean loop target context 已覆盖普通函数体和 active EH catch body。函数级 `HirFor` support scanner 会先把 loop target 登记到 body context，再扫描 loop body 表达式；`try` support scanner 会把 before-try 的 `callable_array` / `callable_array_iterator` context 传入 catch body，`except MyError` 内 `for f in values: f(...)` 会生成 clean callable `invoke`，并通过 `zero_try_landing` / `cy_begin_catch` 处理异常，不再退回 `unsupported_body_or_dynamic_abi_boundary`。
  - 当前补充：`dict[..., dict[..., callable]]` 已作为 recursive storage ABI 的主线代表形状进入 gate。该形状由 `CallableStorageAbi.dict_value(dict_value(callable(clean)))` 表达，故意不投影成新的 fixed-depth `dict_value_dict_value_*` 字段；runtime copy / cleanup / callable 调用依赖递归 metadata 本身，避免继续扩大旧字段矩阵。
  - 当前补充：`ref` / `cref` 解引用出的 nested callable storage 也已接入同一递归 metadata 主线。`cref[dict[int64, dict[int64, callable[[int64], int64]]]]` 的 nullary deref 会被 scanner 识别为 clean `dict_value(dict_value(callable(clean)))` storage，后续 `funcs[1][2](...)` 保持 clean indirect invoke，不再因为局部 `funcs = slot()` 丢失 clean context 而误判为 `unsupported_body_or_dynamic_abi_boundary`。
  - 当前补充：上述 `ref` / `cref` nested callable storage deref 不只覆盖普通调用，也已用 active EH 回归锁住 catch/finally 场景。`try` 或 `finally` 中先 `funcs = slot()`，再调用 `funcs[1][2](...)` 时，callable target unwind 会进入本地 catch 或 finally cleanup；函数 IR 保持 clean personality signature，不出现 `__cy_legacy_exc_state` / `call_exc_flag`。
  - 当前补充：返回 `ref` / `cref` nested callable storage 的函数签名边界也已覆盖。`identity_ref(slot) -> ref[dict[int64, dict[int64, callable]]]` 与 `identity_cref(slot) -> cref[...]` 会在函数声明和调用点携带 recursive inner storage ABI；调用方再执行 `identity_ref(slot)()[1][2](...)` 时保持 clean callable invoke，不需要 fixed-depth nested dict metadata 字段。
  - 当前补充：array cleanup 也从 class-only destructor 扩展到 owned element cleanup。`DELETE_ARRAY` / `ARRAY_CTOR_CLEANUP` 会按 element type 复用通用 owned-value cleanup，并把 `array(child)` 的 child ABI 传给元素 cleanup；tuple / variant 内嵌 array 也进入同一 cleanup 判定。
  - 当前补充：container cleanup wrapper 也支持 array element。`list[array[...]]`、`dict[..., array[...]]`、`set[array[...]]` 的 runtime cleanup 会生成 array dtor wrapper，并继续消费 `CallableStorageAbi.array(child)`，避免 container 边界把 array 元素退回默认 layout。
  - 当前补充：clean callable dynamic call 已接入顶层 owned list 实参 cleanup；clean vref dynamic call 的 owned container 实参 cleanup 已覆盖顶层 `list/dict/set`、嵌套 `list[list]` / `dict[..., list]`、以及 `list[tuple[list/dict/set]]`。clean callable / clean vref 的顶层 owned list 实参已有 normal return、active handler unwind 和 cleanup-only unwind 回归，确保正常返回释放实参、异常边先 cleanup 再 rethrow/resume，且 caller 不携带 hidden state。返回 `vref` 的 clean function / method call result 也可作为 receiver 后继续携带 owned 实参 cleanup，例如 `make_runner(p).use([1, 2])`、`holder().get().use([1, 2])`、`make_runner(p).use([[1]], {2: [3]})` 和 `holder().get().use([[1]], {2: [3]})` 都会取 clean vref slot；active handler 路径先释放 list/dict 及内部 list 再 rethrow，无本地 handler 但当前函数有 owned local 时则进入 `function_cleanup_landing`，同时释放调用点临时实参和函数局部 cleanup 后 `resume`。`set` 元素析构统一委托给 runtime `cy_set_free` 的 element destructor callback，tuple 内 `set[Item]` 也通过 owned tuple dtor 间接触发该 callback，codegen 不额外手写 `cy_set_elem_ref` 遍历，避免双析构。
  - 当前补充：catch body 内的 clean callable indirect call 也复用 call-site cleanup。`box.get_funcs()[0][idx](...)` 这类 method-result direct-chain 会先登记临时 list cleanup；`ref[callable]` / `cref[callable]` 的 nullary deref 后立即调用也会保留 clean callable pointer layout。callable target unwind 时先进入 `call_exception_cleanup` 释放调用点临时对象，再 rethrow 到 per-catch cleanup landing 清理旧 caught payload / 关闭 catch context，最后交给外层 handler 或 unwinder。
  - 当前补充：clean vref dynamic call 的 catch-body unwind 也统一走 per-catch cleanup。`except MyError: return item.recover()` 中 wrapper 抛出 `RuntimeError` 时，会先清理旧 `MyError` payload 并关闭 catch，再进入外层 handler；普通 vref attribute call、sequence loop vref call 和 iterator vref method call 都使用同一 active unwind label helper。
- 析构函数策略先收紧：
  - 第一阶段采用集中策略：`__del__` 内 direct `raise` 已打开；runtime callable、vref/interface dispatch、递归 helper、未证明的实例 method receiver 或未知调用仍会被拒绝。constructor 只打开静态可证明 no-unwind 且目标 class 没有 cleanup 风险的窄路径；throwing constructor 或 cleanup-owning class construction 仍拒绝。
  - 当前补充：`__del__` 可以调用静态可解析、函数体可证明 no-unwind 的普通 helper 链。该放行只覆盖直接 `NameRef -> HirFunction` 的 helper call；helper body 中若出现 dynamic call、throwing/cleanup-owning constructor、interface slot、manual `del`、`try/finally` 或递归调用，仍会被拒绝。
  - 当前补充：class cleanup 中的 `__del__` 调用已收束到 `CleanupLoweringMixin._emit_class_destructor_call()`。HIR 语义层的 destructor policy 已集中到 `_destructor_allows_direct_raise()` 与 `_destructor_allows_exception_propagating_call()`：normal scope cleanup 中的 direct `raise` 已打开；body 不越过受限边界的普通 direct helper exception-propagating call 也已打开；owner class 上的 `@staticmethod` throwing helper、普通 helper 中嵌套的静态可解析 `@staticmethod` call，以及嵌套的 `self.method()` target，允许传播；语法上的 `self.method()` 当前对象实例方法允许传播；显式 `ref(self)` receiver method、显式 `cref(self)` receiver 的 `@const` method，以及这两类显式 borrowed receiver 的简单名称 alias chain 允许传播；`self.field.method()` 这类字段链上的静态可解析实例方法也允许传播，并且受支持 self-method helper body 内的字段链调用 `self.field.method()` 也已进入 clean destructor unwind 门禁；当前 `__del__` 或受支持 helper/method body 中刚由静态 no-unwind/trivial constructor 构造出的本地 concrete 对象，其直接 `local.method()`、字段链 `local.field.method()`、无 cleanup 风险字段值 alias `field_alias = local.field; field_alias.method()` 和简单名称别名链 `first = local; second = first; second.method()` 也允许传播；静态 no-unwind 且目标 class 递归字段图无 cleanup 风险的 constructor 也允许作为普通 clean call。ordinary self value alias（会物化 class value copy 并引入额外析构 ownership）、cleanup-owning 字段值 alias、`cref(self)` 调用非 const method、未在当前扫描 block 中证明来自这类 constructor 的其它 receiver、vref/interface dispatch、非字段链实例 method、throwing constructor、cleanup-owning construction 和递归 class storage construction 仍拒绝。本地 constructor receiver 证明会随变量重定义清除，并在 `if` / `match` / loop / `try` flow 合并时取交集，因此 `h = Helper(); first = h; second = first; second.fail()`、`h = Helper(); leaf = h.leaf; leaf.fail()` 和受支持 helper body 内同类简单名称 alias / 无 cleanup 风险字段 alias 链已支持，而 `other = self; other.fail()` 和 cleanup-owning 字段值 alias 仍是 unsupported boundary。helper body guard 会递归检查 direct helper、owner `@staticmethod` helper、嵌套 staticmethod target、`self.method()` target、嵌套 self-method/ref-self-method/cref-self-method target、`self.field.method()` target、受限本地 constructor receiver method target 和无 cleanup 风险字段 alias receiver target，禁止 helper / method 内隐藏普通 throwing constructor、cleanup-owning constructor、runtime callable、attr/vref 动态调用、manual `del` 或 `try/finally` 后绕过析构边界；direct `__del__` 里的 `raise MyError(...)` 以及 helper body 中的 `raise MyError(...)` 都会把用户异常 payload constructor 视为 raise 语义的一部分单独允许，但其参数和 constructor body 仍要通过同一 restricted-boundary scanner。may-unwind destructor call 会通过 `_emit_call_or_invoke()` 进入 active EH / cleanup-only landing；静态可证明 no-unwind helper 和 no-unwind constructor 仍生成普通 clean call。无显式 `__init__` 且目标 class 无 cleanup 风险的默认 constructor 也已被 body scanner 识别为 no-unwind，避免 helper constructor 内的 trivial field construction 被误判为 throwing constructor。cleanup range 发射时会记录当前 cleanup index，may-unwind destructor 的 unwind edge 可生成只清理 `[start, index)` 剩余对象的 `remaining_cleanup_landing`，避免回头清理已经开始析构的当前对象；cleanup landing 生成期间也会标记 `_emitting_zero_cost_cleanup_landing`，避免 may-unwind destructor 在清理同一 cleanup 栈时递归创建新的 function cleanup landing。
  - 当前补充：如果已有异常正在 active unwind，cleanup landing 内的 destructor 再抛异常按 C++ 风格 terminate 处理，而不是尝试让新异常覆盖旧异常或被同一 `try/except` 捕获。IR gate 会锁住该路径中 destructor 以普通 `call` 形式运行在 cleanup landing 内，不生成回到本地 handler 的 `invoke`。
  - 当前验证：`tests.integration.test_exception_integration` 中 destructor boundary 回归覆盖 `__del__` 内 direct raise、direct `raise MyError(...)` payload constructor、direct exception-propagating helper、direct helper 抛出带 payload 的用户异常、`@staticmethod` exception-propagating helper、普通 helper 中嵌套的 `@staticmethod` exception propagation、`self.method()`、显式 `ref(self)` borrowed receiver alias chain、显式 `cref(self)` borrowed receiver alias chain 调用 `@const` method、嵌套 `self.method()` propagation、`self.field.method()`、本地 constructor receiver `local.method()`、`local.field.method()`、无 cleanup 风险字段值 alias `leaf = local.field; leaf.method()` 和简单名称 alias chain `first = local; second = first; second.method()` exception propagation、受支持 helper/method body 内本地 constructor receiver `local.method()` / `local.field.method()` / `field_alias.method()` / `alias.method()` exception propagation、static no-unwind constructor、nested static no-unwind constructor、active unwind double-exception terminate policy、static no-unwind helper/helper chain、recursive helper、其它 receiver / ordinary self value alias / cleanup-owning local field alias 的 exception-propagating instance method、`cref(self)` 调用非 const method、throwing constructor、cleanup-owning construction、recursive class storage construction、runtime function value、direct/staticmethod/nested-staticmethod/self/nested-self/self-field method 内隐藏 throwing constructor 或 runtime function value、class-as-interface vref call 和 Protocol vref call。
  - 后续再设计更完整的析构期异常传播语义，尤其是递归/其它 receiver 实例 method、constructor failure cleanup、cleanup-owning construction、runtime callable/vref、析构中再析构抛异常等边界。

验收：

- 类、协议、vref、iterator、容器路径测试通过。
- 异常路径不会泄漏需要 cleanup 的对象。
- 析构抛异常的限制有明确错误信息或 runtime 行为。

### Phase A7: Remove Old Explicit ABI

目标：新机制稳定后删除旧 ABI。

删除或改造：

- `cyc/mir/exception_abi.py`
- `MirFunction.uses_explicit_exception_state_abi` 已删除；不得恢复。
- hidden exception params。
- 已删除的 public/internal helpers 不得恢复，包括 `append_exception_state_args()`、`EXC_STATE_PARAM`、`EXCEPTION_STATE_TYPE_NAME`、`exception_lowering_mode_for_zero_cost_support()`、`_function_exception_lowering_mode()`、`_set_explicit_exception_state_abi_marker()`、`uses_explicit_exception_state_abi()`、`hidden_exception_param_vars()`、`exception_state_slots()`、`exception_state_slot()`、`exception_state_field()`、`exception_state_field_index()`、`exception_state_field_type()`、`exception_state_param_type()`、`exception_state_value_type()`、`except_binding_state()`、`except_binding_state_slot()`、`_emit_except_dispatch()`、`_bind_exception_state_param_slots()`、`_bind_exception_state_field_slots()`、`_load_exception_state_type_id()`、`_load_exception_state_message()` 等。
- `patch_exception_abi_calls()` 已删除并由 audit guard 防回流。
- legacy explicit-state 参数展开。当前已无 mixed ABI bridge 私有入口，默认 try/except flag dispatch 和旧 hidden-state 参数槽绑定 helper 也已删除；剩余 explicit-state ops 只允许作为明确库存路径或 zero-cost cleanup 复用的 object slot / flag / payload copy-store helper 存在，最终删除旧 ABI 时从这些具体库存项推进。

验收：

- 全量测试通过。
- 普通生成 IR 中不再出现：

```text
__cy_legacy_exc_state
ExceptionState
call_exc_flag
```

- Fibonacci、递归、函数调用密集代码有固定性能基线。

### Risks

- llvmlite EH 支持可能不足。
- `finally`、bare `raise`、nested exception 的语义容易出边缘 bug。
- JIT 和 build 两条执行路径都要验证。
- macOS/Linux 与 Windows ABI 差异较大。
- 异常对象 ownership 如果设计不清，会引入内存泄漏或 double free。

## Plan B: Grounding To Always-Inline Builtins

### Goal

将 primitive operator 的语义统一表达为 grounded builtin function，再由 LLVM 强制 inline。

目标流水线：

```text
HIR operator
-> overload / grounding resolution
-> GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)
-> MIR CALL
-> LLVM internal alwaysinline function
-> optimized LLVM primitive instruction
```

最终效果：

- 用户 primitive operator 不再直接依赖 MIR arithmetic opcode 特判。
- primitive op、用户 overload、内建函数都走统一函数解析模型。
- O1/O2/O3 后热路径不残留 `_add_*`、`_sub_*` 等普通 call。
- inline 失败能被测试或编译器检查暴露。

### Non-Goals

- 不删除 MIR `Opcode.ADD/SUB/...`。它们仍可用于编译器内部生成逻辑。
- 不把所有 runtime support 都 inline。容器、分配、IO、print 等仍属于 runtime support。
- 不通过不透明 peephole 替换 call；语义入口仍应是 grounding。
- 不随意添加 `nsw/nuw/fast-math`，除非 Cy 语义明确允许。

### Existing Implementation To Continue

当前已启动的修改点：

- `cyc/grounding/grounded.py`
  - `GroundedFunctionKind`
  - `InlinePolicy`
  - `Purity`
- `cyc/codegen/inline_builtins.py`
  - internal alwaysinline primitive builtin codegen。
- `cyc/codegen/externs.py`
  - inline primitive 不再声明为 external runtime function。
- `cyc/mir/expressions.py`
  - 用户 primitive arithmetic 改回 grounded call。
- `generate_basictype_ops.py`
  - 生成 primitive grounding metadata。
- `tests/integration/test_optimization_cli.py`
  - IR 级 inline 验收测试。

后续计划应在这条路径上继续收敛，而不是重新引入 ad-hoc opcode lowering。

### Inline Function Categories

第一批：已启动或应优先补齐。

- integer arithmetic：
  - `_add_*`
  - `_sub_*`
  - `_mul_*`
  - `_truncdiv_*`
  - `_div_*`
  - `_mod_*`
- float arithmetic：
  - `_add_float*`
  - `_sub_float*`
  - `_mul_float*`
  - `_div_float*`
- comparison：已启动，代表路径已有测试。
  - `_eq_*`
  - `_ne_*`
  - `_lt_*`
  - `_le_*`
  - `_gt_*`
  - `_ge_*`
- conversion：
  - sign extension。
  - zero extension。
  - truncation。
  - int to float。
  - float to int。
- bitwise / shift：已有 O0 internal body / call 与 O3 residual checker 回归。
  - and / or / xor。
  - shl / signed shr / unsigned shr。

第二批：确认语义后再做。

- bool operator。
- pointer/ref arithmetic。
- small tuple / array helper。
- 可以纯函数化的小型内建 helper。

### Phase B1: Complete Inline Metadata Model

目标：grounding 层能完整表达 builtin 的 inline 和 purity 语义。

修改入口：

- `cyc/grounding/grounded.py`
- `cyc/grounding/grounding_space.py`
- `cyc/grounding/primitive_types.py`
- `generate_basictype_ops.py`

实现计划：

- 保留并完善字段：

```python
kind: GroundedFunctionKind
inline_policy: InlinePolicy
purity: Purity
```

- 区分函数类别：
  - `RUNTIME`
  - `INLINE_PRIMITIVE`
  - 后续可扩展 `INTRINSIC` / `EXTERNAL`
- 在 generator 中集中决定哪些 primitive function 是 inline primitive。
- 禁止在手写 generated file 中补丁；所有 primitive metadata 从 generator 生成。

验收：

- `all_grounded_functions()` 能列出 inline primitive。
- generated file 可重复生成且 diff 稳定。
- 普通 runtime function 不被误标为 inline。

### Phase B2: Expand Inline Builtin Codegen

目标：让 `cyc/codegen/inline_builtins.py` 成为唯一的 primitive inline body 生成入口。

修改入口：

- `cyc/codegen/inline_builtins.py`
- `cyc/codegen/externs.py`
- `cyc/codegen/llvm_gen.py`
- `cyc/codegen/calls.py`

实现计划：

- 已覆盖 arithmetic 的基础上继续补齐并维护：
  - comparison。
  - bitwise。
  - shift。
  - implicit scalar conversion codegen。
- 给 generated function 添加合理 LLVM attributes：
  - `internal`
  - `alwaysinline`
  - `nounwind`
  - `readnone` 或等价 memory none 表达。
  - `willreturn` 若 llvmlite 支持。
- signed / unsigned 判断必须来自 Cy primitive type。
- int division / mod 使用：
  - signed: `sdiv` / `srem`
  - unsigned: `udiv` / `urem`
- float division 使用 `fdiv`。
- mixed numeric conversion 显式插入 `sext` / `zext` / `trunc` / `sitofp` / `uitofp` / `fptosi` / `fptoui`。
- unsigned/signed tracking 只能在当前 LLVM function 内生效，不能用 SSA 名称跨函数共享状态。

验收：

- O0 IR 中可以看到 internal alwaysinline definition。
- O1/O2/O3 IR 中对应 call 消失。
- 各 primitive type 的 signedness 行为正确。
- conversion 测试应特意覆盖相同参数名在不同函数中复用的情况，防止 unsigned 标记泄漏。

### Phase B3: Keep User Primitive Operators As Grounded Calls

目标：用户源码里的 primitive operator 不再直接降到 MIR opcode。

修改入口：

- `cyc/hir/semantic_analysis/*`
- `cyc/mir/expressions.py`
- `cyc/mir/expression_calls.py`
- `cyc/codegen/numeric.py`

实现计划：

- HIR type inference 继续通过 grounding 查询 operator 对应函数。
- MIR lowering 对用户 primitive operator 生成 `Opcode.CALL` 到 inline primitive。
- 保留 MIR arithmetic opcode 给内部 lowering：
  - loop index。
  - pointer math。
  - compiler-generated flag / offset 计算。
  - inline builtin function body 自身。
- 避免出现两套用户 arithmetic lowering 入口。

验收：

- MIR dump 中用户 `a + b` 表示为 call to `_add_*`。
- optimized IR 中 `_add_*` call 被消掉。
- 用户 overload 与 primitive operator 行为一致。

### Phase B4: Enforce Inline Or Fail Fast

目标：防止 always-inline builtin 因后端改动而悄悄退化成 runtime call。

修改入口：

- `cyc/optimization.py`
- `cyc/compiler.py`
- `tests/integration/ref_model_helpers.py`
- `tests/integration/test_optimization_cli.py`

实现计划：

- 编译器层已增加 `assert_no_inline_primitive_calls()`：
  - 对 `opt_level >= 1` 的 IR 扫描 inline primitive call。
  - `compile_file()` 优化后检查一次。
  - `link_support_into_module()` 链接并优化后再检查一次。
  - 如果残留 `_add_*` / `_sub_*` / `_mul_*` / `_div_*` / `_truncdiv_*` / `_mod_*` / comparison / bitwise / shift call，直接失败。
- 测试层保留正反向覆盖：
  - 正向：代表 primitive op O3 后没有 call。
  - 反向：手工 IR 残留 inline primitive call 会被 checker 拒绝。

验收：

- representative tests 覆盖：
  - signed integer arithmetic。
  - unsigned integer arithmetic。
  - float arithmetic。
  - modulo。
  - mixed signed/unsigned。
  - comparison。
  - conversion。

### Phase B5: Clean Runtime Arithmetic Support

目标：inline primitive 稳定后，清理重复的 C++ runtime arithmetic support。

修改入口：

- `support/basic_types.cpp`
- `support/support.ll`
- `cyc/support.py`
- `generate_basictype_ops.py`

实现计划：

- 将 primitive inline support 与 runtime support 明确分层：
  - inline primitive 由 Python/LLVM codegen 生成。
  - inline primitive metadata 不再携带 `support_source`，避免被 `support_sources()` 当作 C++ runtime 依赖。
  - `support_sources()` 也显式过滤 `INLINE_PRIMITIVE + ALWAYS`，作为 metadata 误标时的防线。
  - runtime support 只保留无法 inline 或不应 inline 的功能。
- 删除不再引用的 arithmetic C++ 函数和 support header。
- 重新生成 `support/support.ll` 并确认没有 undefined symbol。

验收：

- clean build 通过。
- `rg "_add_int64_int64" support/support.ll` 结果符合预期。
- optimized IR 热路径不引用 arithmetic runtime symbol。
- runtime support 文件不再混杂大量可由 LLVM primitive 表达的 arithmetic 函数。
- `INLINE_PRIMITIVE + ALWAYS` 的 registry 条目不声明 C++ `support_source`。

### Phase B6: Documentation And Maintenance Rules

目标：防止之后新增 primitive operator 时又回到 ad-hoc lowering。

当前状态：已固化。`docs/compiler-pipeline.md` 记录了 primitive operator 的标准流水线，`docs/mir.md` 记录了 MIR numeric opcode 的窄用途，`docs/architecture.md` 记录 grounding / support / codegen 分层，`generate_basictype_ops.py` 在 inline primitive metadata 入口处写明新增 primitive 的维护 checklist。

修改计划：

- 更新 `docs/compiler-pipeline.md`：
  - 写明 primitive operator 的标准路径。
- 更新 `docs/mir.md`：
  - 说明 MIR arithmetic opcode 的适用范围。
- 在 `generate_basictype_ops.py` 中增加注释：
  - 新增 primitive operator 应先进入 grounding metadata。
  - inline body 应在 `cyc/codegen/inline_builtins.py` 中集中实现。

验收：

- 文档说明和代码实际路径一致。
- 新增 primitive operator 有明确 checklist。

### Risks

- mixed signed/unsigned arithmetic 容易因为返回类型和 operand conversion 不一致出错。
- O0 和 O2/O3 IR 形态不同，测试需要分层。
- 如果 inline body 生成逻辑扩散到多个文件，维护性会变差。
- 删除 C++ fallback 前必须确认所有路径都不会声明旧 runtime symbol。
- `alwaysinline` 是强约束，但最终是否消除 call 仍依赖优化 pipeline，必须有 IR 测试兜底。

## Suggested Order

建议先继续完成 Plan B，再启动 Plan A 的大规模迁移。

原因：

- Plan B 范围较小，已经部分落地。
- Plan B 能先稳定 primitive operator 的语义路径和性能底线。
- Plan A 会触碰 ABI、控制流、runtime、平台 unwinder，风险明显更高。

推荐顺序：

1. 完成 arithmetic inline primitive 的测试矩阵。
2. 扩展 comparison / bitwise / shift，并维护 implicit conversion codegen 的 signedness 测试。
3. 增加 inline regression checker。
4. 清理 runtime arithmetic support。
5. 启动 zero-cost exception 的 ABI 设计和 llvmlite 可行性验证。
6. 引入 MIR EH model。
7. 逐步迁移 `raise`、`try/except/finally`、call/invoke、cleanup。
8. 删除旧显式异常 ABI。

## Remaining Work Estimate

当前 compiler/runtime 主线已经闭合到可用阶段：普通函数、direct call/method/constructor、基础 `raise`、基础 `try/except/finally` 纵切、Fibonacci 热路径，以及 registry-derived inline primitive 都已经进入 clean gate。后续不应再把旧 hidden-state ABI 当成默认热路径 fallback；发现不支持的组合时，优先作为 unsupported boundary 或明确库存处理。

剩余工作先按主线推进，不按零散 case 随机扩展：

- **dynamic dispatch / recursive storage ABI**：目标是让 `callable`、`vref`、container storage 的 clean ABI metadata 从 HIR/MIR 到 codegen 端到端消费。当前普通 codegen 路径已不再保留 `_llvm_callable_type_for_abi(..., clean=bool)` 这类布尔式 callable layout 选择器；已证明 clean 的入口直接使用 `_llvm_clean_callable_type(...)`，显式 legacy layout 只保留为命名 helper 供 mixed-ABI 拒绝检查对照使用。顶层 MIR callable value 和 module/global callable declaration 如果不能通过 `callable_abi` 或 recursive `CallableStorageAbi.callable(clean)` 证明 clean，会在 codegen 入口直接诊断 `legacy callable value generation is disabled`，不再静默生成 legacy callable layout。container / tuple cleanup wrapper 的缓存 identity 也已改为 recursive ABI 优先：只要 `callable_storage_abi` 存在，wrapper key 只使用 `callable_storage_abi.describe()`，旧 fixed-depth 字段只作为无 recursive ABI 时的迁移期 fallback，避免 stale legacy metadata 为同一真实 ABI 生成多个 cleanup wrapper。variant runtime hash / eq / dtor lifecycle wrapper 的 identity 现在也包含具体 member recursive ABI 描述的 hash，不再只用 `_clean` 区分“有无 member ABI”，避免不同 variant member clean layout 共用同一个 cached wrapper。closure capture copy / release helper 以及 clean callable thunk 的 identity 也已纳入 capture LLVM slot layout、by-ref 标记和 capture recursive ABI 描述，避免同名闭包在不同 capture layout 下复用错误 callback 或错误 env bitcast。clean vref wrapper / unimplemented stub 的符号 identity 在同一 interface surface 存在同名 overload slot 时会追加 slot key hash，避免 vtable 不同 closed ABI slot 复用同名 erased wrapper。下一步每次只选一个 storage projection 或 cleanup boundary，证明 clean IR 后加入 `callable_storage_abi` gate；避免继续为每个深度堆固定字段，除非递归 metadata 暂时无法表达。
  - 当前修正：clean vref dynamic call、type-object static table call 和 type-object constructor table call 的参数 retain 现在都会消费 slot/table 参数上的 recursive callable storage ABI。direct `callable` 参数用 clean callable layout copy，`list[callable]` / `tuple[callable]` / `dict[..., callable]` 参数按 clean element/member/value layout retain，不再因为 call-site retain 没收到 metadata 而误入 legacy callable generation disabled boundary。`dict[int64, callable]` value-storage 参数已用 executable/IR 回归分别锁住 vref slot、type-object static table 和 type-object constructor table 三条 dispatch 路径。
  - 当前修正：type-object static / constructor table dispatch 的参数 materialization 现在会同时看 expected param type。若 table 形参是 `ref[T]` / `cref[T]`，call-site helper 直接传递已有地址值，不再把 MIR 实参底层 `T` 当成 by-value storage 做 retain/copy。`type[Factory].get(values)` 中 `values: array[tuple[callable], N]` 隐式绑定到 `cref[array[tuple[callable], N]]` 后继续 `t.get(values)()[0][0](...)` 已由 `type_object_static_cref_array_callable_return_immediate_call_preserves_clean_abi` 门禁锁住；`type[Speaker](values)` constructor table call 后再调用字段中的 clean callable 由 `type_object_constructor_cref_array_callable_param_preserves_clean_abi` 锁住。
  - 当前修正：`ref[array[tuple[callable], N]]` 也已接入 recursive clean storage 主线。变量声明 initializer、`new array` 元素 lowering、new-array ref 返回值 metadata、array subscript child metadata，以及 vref / type-object static 参数传递都会保留 `ref -> array -> tuple -> callable(clean)` 的 ABI 事实；`values()[0][0](...)` 在普通函数、方法、vref dispatch 和 type-object static table call 中都生成 clean callable call/invoke，不再退回 legacy callable boundary。
  - 当前修正：dynamic dispatch 返回 by-value `array[callable]` 后的 immediate element call 也进入 clean 主线。`type[Factory].make() -> array[callable, N]` 的 table dispatch result、`vref[Provider].make() -> array[callable, N]` 的 clean vref slot result，以及 `variant[A, B].make() -> array[callable, N]` 的 method dispatch result，都会通过通用 callable-storage return matcher 识别为 clean array storage；局部 `funcs = dispatch.make()` 会登记到 `callable_array` context，随后 `funcs[0](...)` 生成 clean callable call/invoke。vref 路径在拿不到具体 runtime actual method 时使用 interface return type 作为 clean slot return contract，variant 路径要求所有 case target 返回同一 clean storage ABI。`callable_storage_abi` gate 用 `type_object_static_array_callable_return_immediate_call_preserves_clean_abi`、`vref_dynamic_array_callable_return_immediate_call_preserves_clean_abi`、`variant_method_array_callable_return_immediate_call_preserves_clean_abi` 和 source check `callable_storage_matcher_accepts_clean_return_calls` 锁住该路径。
  - 当前修正：dynamic dispatch 返回 by-value `tuple[callable]` 后的 immediate element call 也进入 clean 主线。`type[Factory].make() -> tuple[callable]`、`vref[Provider].make() -> tuple[callable]` 和 `variant[A, B].make() -> tuple[callable]` 的 dispatch result 都会通过同一 callable-storage return matcher 识别为 clean tuple storage；局部 `funcs = dispatch.make()` 会登记到 `callable_tuple` context，随后 `funcs[0](...)` 生成 clean callable call/invoke。`callable_storage_abi` gate 用 `type_object_static_tuple_callable_return_immediate_call_preserves_clean_abi`、`vref_dynamic_tuple_callable_return_immediate_call_preserves_clean_abi`、`variant_method_tuple_callable_return_immediate_call_preserves_clean_abi` 和 source check `callable_storage_matcher_accepts_clean_return_calls` 锁住该路径。
  - 当前修正：class field 读取也会通过统一 projected metadata 派生 `ref_inner_callable_storage_abi`。这补齐 `ref[array[tuple[callable], N]]` 经 type-object constructor 写入对象字段后再读出、deref、array subscript、tuple subscript、callable 调用的链路；constructor table helper signature、字段 load、后续 indirect call 全部保持 clean ABI，不再因为字段只携带 `ref(...)` 本体 ABI 而丢失 inner array ABI。
  - 当前修正：返回 class field 中 clean ref storage 的 method 也会标记 `return_ref_inner_callable_storage_abi`。`def get_values(self) -> ref[array[tuple[callable], N]]: return self.values` 这类字段返回不再被 support scanner 当作普通 ref 返回；调用方接收 `slot = obj.get_values()` 后继续 `slot()[0][0](...)` 会保留 inner array/tuple/callable ABI，并在 active EH 下生成 clean indirect `invoke`。
  - 当前门禁补证：clean vref dynamic method 返回 `cref[array[tuple[callable], N]]` 时，也必须沿用 ref-inner recursive storage marker。`callable_storage_abi` gate 现在用独立 `vref_dynamic_cref_return_marks_ref_inner_storage_abi` 锁住 `HirCrefType` 路径，避免只有 `ref[...]` 返回证据、const ref 返回 metadata 退化却不被总门禁发现。
  - 当前修正：clean vref dynamic method 返回 clean ref storage 时也会标记 ref-inner recursive ABI。`provider.get_values() -> ref[array[tuple[callable], N]]` 这类通过 vtable slot 返回的 ref，不再只保留顶层 ref pointer type；调用方接收 `provider_values = provider.get_values()` 后继续 `provider_values()[0][0](...)` 会保留 `array(tuple(callable(clean)))` 的 inner ABI，并在 active EH 下生成 clean indirect `invoke`。compiler/runtime callable-storage gate 新增 `vref_dynamic_ref_return_marks_ref_inner_storage_abi`，防止 vref 返回路径相对 direct method 返回路径退化。
  - 当前门禁补证：type-object constructor dispatch 的结果绑定也开始检查 recursive storage ABI。已有 `type_object_constructor_result_consumes_recursive_abi` 只证明 constructor result LLVM type helper 会用 `variant(tuple(callable(clean)), list(callable(clean)))` layout；新增 `type_object_constructor_call_result_binds_recursive_abi` 会构造真实 one-entry constructor dispatch table，走 `_emit_type_object_constructor_call()`，并在 `_bind_mir_var()` 处记录 dest 的 `CallableStorageAbi.variant(...)` 和实际 LLVM value type。这样 type-object constructor table call 不会只在 helper type 上 clean，结果变量绑定却退回默认/legacy variant layout。
  - 当前修正：本地变量声明的 stack storage 也会在 `ALLOCA` 之前预置声明类型的 recursive callable storage ABI。此前 `stack_values: array[tuple[callable], N] = array[...]` 会先按 legacy tuple callable layout alloca，再在后续传给 `cref[array[tuple[callable]]]` / vref 返回路径时被 bitcast 成 clean layout，导致 LLVM IR 非法。现在 MIR 声明端对 `alloc_var` 调用统一 projected metadata，codegen `_llvm_type_for_mir_var()` 也会在真实 HIR type 上优先消费 `callable_storage_abi`，因此 stack array、后续 `cref` 参数和 vref dynamic ref-storage return 使用同一 clean layout。compiler/runtime callable-storage gate 新增 `local_var_decl_initializes_recursive_storage_abi` 和 `mir_var_layout_consumes_recursive_storage_abi`。
  - 当前修正：普通 store value-boundary 也会消费 array recursive callable storage ABI。此前 `array[tuple[callable], N]` 作为 owned value 写入目标时，没有进入 `_retain_array_for_value_boundary()`，可能绕过 array element 的 clean callable layout copy/retain；现在 `_emit_store()` 对 `HirArrayType` 使用 source 或 target 上的 `CallableStorageAbi.array(tuple(callable(clean)))`，并在 compiler/runtime callable-storage gate 的 source/target store checks 中纳入 `array(tuple(callable(clean)))` 断言。
  - 当前修正：tuple value-boundary copy 中的 array child 也会消费 recursive callable storage ABI。`tuple[array[tuple[callable], N], ...]` 复制和 return-copy 时，tuple child metadata 会把 `CallableStorageAbi.array(tuple(callable(clean)))` 传给 `_retain_array_for_value_boundary()`；gate 的 `tuple_value_retain_consumes_child_recursive_abi` 和 return-copy 代表形状已把 array child 纳入，避免 tuple copy 跳过 array 元素 cleanup/copy 语义。
  - 当前修正：list element / dict value / set element 的 runtime slot layout 也会消费 array recursive callable storage ABI。`list[array[tuple[callable], N]]`、`dict[K, array[tuple[callable], N]]` 与 `set[array[tuple[callable], N]]` 在 element/value LLVM type 计算时使用 `_llvm_type_for_callable_storage_abi()`，不再让 runtime container slot 按默认 legacy array layout 存储 callable-bearing array；compiler/runtime callable-storage gate 的 `container_array_value_type_consumes_recursive_abi` 现在要求 list / dict / set 三条入口都观察到 `array(tuple(callable(clean)))`。
  - 当前补证：`set[array[tuple[callable], N]]` 的 set-copy / value-boundary 路径也已锁住。总门禁新增 `set_array_value_retain_consumes_element_recursive_abi`，用真实 set copy lowering 观察 `_retain_array_for_value_boundary()` 收到 `array(tuple(callable(clean)))`，避免只修 slot type 而 copy/lifecycle 仍绕过 array recursive metadata。
- **user exception payload ownership**：目标是补完用户异常 payload 生命周期、record-view alias 和 ref escape 规则。当前已确认的安全子集是 handler-local borrowed payload ref：`except MyError as e` 可以在同一 handler 内直接读取、赋给局部 alias、放入局部 list/dict/tuple 或本地对象字段后再取回读取；本地对象字段写入也可以发生在局部 holder alias 上，例如 `alias = holder; alias.item = e; x = alias.item`，仍保持 handler-local 生命周期；也可以经受控 nested 本地对象字段取回 container alias 后再读取，例如 `box.holder = holder; local_holder = box.holder; x = local_holder.item`；也可以作为 positional 或 keyword 参数传入静态可证明只读的普通函数、method、`@staticmethod` 和一层 helper 链读取。`e.const_method()` 这类 receiver 调用在 target 是同一 payload class 的 `@const` method 且方法体通过 read-only scanner 时也保持 clean ABI；本地 borrowed-ref 容器只做 `len(...)` 大小读取也保持 clean。一旦通过 return、逃逸 helper参数/返回、persistent object field 写入、global name 写入或 global container mutation 离开 handler 生命周期，仍属于 unsupported boundary；本地对象字段暂存会把 holder 或其局部 alias 视为 payload-ref container alias，字段读取结果也继续按 payload-ref container alias 传播，`return holder`、`return alias`、`return box.holder` 或把 holder 传给逃逸 helper 仍会拒绝。本地 `array[ref[MyError], N]([e])` 这类 fixed-size array 容器也按 payload-ref container 处理，`return xs`、`return xs[0]` 或经 helper 返回后再取元素都会被拒绝，避免 borrowed payload ref 通过 array constructor 漏出 catch 生命周期。payload-ref container literal 使用 any-contained 规则：list/tuple/set/array/dict 的任意 element/key/value 只要含 borrowed payload ref，整个容器 alias 都按 payload-ref container 处理，因此 `(e, 1)` 这类 mixed tuple 也不能被返回或传给逃逸 helper。普通 keyword 参数会按目标参数名做同样检查：`read_ref(x=e)` / `read_list(xs=xs)` 这类只读 helper 调用可保持 clean ABI，`leak_ref(x=e)` 这类逃逸 helper 仍必须诊断拒绝。`@const` receiver method 也不能返回 `self`、`ref(self)`、`cref(self)` 或含这些 borrowed ref 的容器，也不能通过 `return helper(ref(self))` / `return helper(cref(self))` 间接返回 borrowed ref 或含 ref 容器。`*args` / `**kwargs` unpack 携带 borrowed ref 目前保守拒绝，因为 scanner 不承诺 unpack 后的参数生命周期精确映射。payload escape guard 现在显式要求 `_type_contains_ref_to_user_exception_class()` 递归识别 list/set/array/dict/tuple/variant/function type 中的 `ref[UserException]`，并要求 return escape 判定读取返回表达式的 `resolved_type` 和 `ref(self)` / `cref(self)` 这类语法构造；因此 `list[ref[MyError]]`、`array[ref[MyError], N]`、`variant[...]` 或 helper 返回含 ref 容器这类路径不能因为类型递归检查退化或一层只读 helper 转发而静默通过。每个 slice 应同时包含正向 executable 测试和负向逃逸测试，不能把模糊 alias 重新变成 hidden-state fallback。
  - 当前补证：`ExceptionRecord` record-view 容器只读 helper 不只锁住 `list[ExceptionRecord]`。回归现在同时覆盖 `tuple[tuple[ExceptionRecord, int64], int64]`、`dict[int64, dict[int64, ExceptionRecord]]` 和 `array[ExceptionRecord, N]`，即 catch 中的 `e` 放入 nested tuple / nested dict / fixed-size array 后，通过 literal index path、`isinstance(...)` guard 和只读 helper 读取 payload，仍生成 clean zero-cost IR。source guard 也要求容器 literal / array constructor 与容器 type 递归检查同时覆盖 list/set/array/dict/tuple，防止后续退化成单层 list 特判。
  - 当前补证：payload ref 只读 helper 的 keyword 参数映射已从普通 helper 参数规则里拆成独立 gate check。`read_ref(x=e)` / `read_list(xs=xs)` 这类调用必须通过目标参数名映射到 callee 参数并递归证明只读；`leak_ref(x=e)` 这类 keyword 逃逸仍必须拒绝。compiler/runtime combined schema 现在要求 `read_only_helper_keyword_arguments`、`read_only_method_receivers` 和 `exception_record_container_read_only_helper` 三类 payload guard 都存在且为 true，避免只保留旧的最小 payload guard 集合。
  - 当前补证：payload ref 只读 helper 的容器参数不只覆盖 `list[ref[MyError]]`。handler-local borrowed ref 放入 `tuple[ref[MyError], int64]`、`dict[int64, ref[MyError]]` 或 `array[ref[MyError], N]` 后传给静态可证明只读的 helper，也可以在同一 catch 生命周期内保持 clean zero-cost ABI；这些正例只允许读取并本地使用，不改变 return/global/helper escape 的拒绝规则，也不放开 `*args` / `**kwargs` unpack。
  - 当前补证：payload ref 只读 helper 现在可以返回 handler-local borrowed-ref 容器，但返回值必须继续留在当前 handler 生命周期内使用。`wrap_list(e)`、`wrap_tuple(e)`、`wrap_dict(e)`、`wrap_array(e)` 以及一层 `wrap_outer(e) -> wrap_list(e)` 这类静态可证明只读 helper 返回的 `list/tuple/dict/array` 可以在 catch 内读取；如果 `return wrap_list(e)`、先赋给 `xs` 后 `return xs`，或返回 `xs[0]` 让 borrowed ref 离开 handler，仍以 `unsupported_user_exception_payload_ref_escape` 拒绝。source guard 新增 `read_only_helper_borrowed_container_return`，要求 helper-return 容器路径和负向 escape 判定同时存在。
  - 当前补证：payload 自身的 `@const` receiver method 也可以返回 handler-local borrowed-ref 容器。`e.as_list()`、`e.as_tuple()`、`e.as_dict()`、`e.as_array()` 和一层 `e.as_outer() -> self.as_list()` 在 catch 内使用时保持 clean ABI；method body 内 `alias = ref(self); return [alias]` 以及 `if flag: return self.as_list_alias(); return [ref(self)]` 这类 alias / branch 形态也已由 executable 回归锁住。scanner 会把 method body 中的 `self` 视为当前 payload receiver，只允许同一 payload class、`@const` method、静态可证明只读 body 和容器返回类型。`return e.as_list()` 或 `xs = e.as_list(); return xs[0]` 仍拒绝，避免 borrowed payload ref 逃出 handler。source guard 新增 `read_only_method_borrowed_container_return`。
  - 当前补证：payload 自身的 `@const` receiver method 也可以直接返回 handler-local borrowed ref。`e.as_ref() -> ref[MyError]` 和一层 `e.as_outer() -> self.as_ref()` 可在 catch 内读取，等价于只读 helper 的 `keep_ref(e)`；method body 内 `alias = ref(self); return alias`、简单 `if` 分支返回，以及 `cref(self)` 返回也已覆盖。但 `return e.as_ref()` 或把结果赋给 alias 后返回仍拒绝。scanner 明确识别 `ref(self)` / `cref(self)` 语法返回和 const method receiver-call 链，source guard 新增 `read_only_method_borrowed_return`。
  - 当前门禁收口：`user_exception_payload_escape_guard` combined schema 也加入动态兜底。显式 required payload checks 通过后，schema 会遍历 summary 中实际出现的全部 payload `checks`，要求每个字段都为 true。后续新增 payload ownership / ref escape 子检查时，即使显式 required list 尚未同步，只要子 guard 输出 false，总门禁就会失败。
- **destructor unwind policy**：目标是把当前静态可证明 helper slice 扩展成明确的析构期异常传播策略。只有在 ownership 和 cleanup ordering 都明确时才放宽一个边界；不要在策略未定前开放任意 `__del__` 动态调用。
  - 当前门禁收口：`destructor_policy` combined schema 已加入动态兜底。显式字段校验之后，schema 会遍历 summary 中实际出现的所有 `checks`，以及所有 IR object 字段，要求每个布尔证据都为 true。后续扩展析构期异常传播时，如果新增 source/executable/IR check 但忘记同步显式 schema，只要子 summary 输出 false，总门禁就会失败，避免析构策略回归被宽泛 `passed` 掩盖。
  - 当前修正：析构器支持性 scanner 会在 `if` / `while` / `for` / `match` 等控制流块结束后让块内写过的 receiver alias proof 失效。也就是说，`ref(self)` / `cref(self)` borrowed-self alias 或 local-constructor receiver alias 如果在分支内被重新赋值，离开该控制流后不会继续被当作已证明的 destructor-safe receiver；分支内部新建并立即使用的清晰 borrowed-self alias 仍允许。这避免 nested helper 中 stale alias proof 把不确定 receiver 的 exception-propagating method call 放进 clean destructor unwind path。
  - 当前修正：`for` loop target 的 receiver proof 按 loop scope 处理。Cy 的 `for` target 在 loop body scope 内绑定，不泄漏到外层；因此扫描和语义推断进入 loop body 前，会临时从 body-local proof 与 flow-level proof 中移除 target 名，避免 `for h in values: h.fail()` 误用进入循环前 `h = Helper()` 建立的 local-constructor receiver proof。loop 结束后恢复外层 proof，所以 `for h in values: pass; h.fail()` 仍可使用外层 `h` 的证明。compiler/runtime destructor policy gate 现在同时要求 `for_target_shadowing_invalidates_body_receiver_proofs`、`rejects_for_target_shadowed_receiver` 和 `allows_outer_receiver_after_scoped_for_target`。
  - 当前补充：`match` pattern binding 也明确参与 receiver proof invalidation。scanner 现在通过 `_destructor_bound_names_in_match_case()` 递归收集 case 自身、tuple/class 子 pattern 与 field pattern 的 `bind_name`；每个 case 扫描 guard/body 前会先在该 case 的 receiver proof snapshot 中清除这些绑定名，match 结束后也会把 pattern binding 名纳入外层 proof invalidation。compiler/runtime destructor policy gate 新增 `match_pattern_bindings_invalidate_receiver_proofs` source check。
  - 当前补充：本地 constructor receiver 的字段值 alias 已打开受限正例。`h = Helper(); leaf = h.leaf; leaf.fail()` 只有在 `Leaf` 递归字段图没有 cleanup 风险时才继承 local-constructor receiver proof，并保持 clean destructor `invoke`；同一规则也覆盖受支持 helper body 内的 nested local-constructor 字段 alias，例如 `__del__ -> self.outer() -> h = Helper(); leaf = h.leaf; leaf.fail()`。若字段值类型自身有 `__del__` 或非 trivial cleanup，仍拒绝，避免把会产生额外 ownership cleanup 的字段值拷贝放进析构异常传播路径。
- **external lifecycle cleanup**：目标是证明 imported module、module-global 和 externalized dependency cleanup matrix 不需要 hidden exception state。每个 slice 应锁住 normal path 和 unwind cleanup IR，避免 external dependency 成为新的泛化 fallback。
  - 当前补充：compiler/runtime 总门禁新增 `external_lifecycle` internal guard。该 guard 使用 `--dependency-source-imports` 构建外部依赖样例，并用 `externalize_imported_dependencies=True` 检查主模块 IR：外部依赖返回 `list[dict[int64, Box]]`，本模块在 normal scope exit、helper unwind、by-value 参数 normal return 和 by-value 参数 callee unwind 四条路径都必须释放外层 list、内层 dict，并调用外部声明的 `dep__Box____del__`，同时不能定义外部 `dep__make_nested` / `dep__Box____del__`，也不能出现 `__cy_legacy_exc_state` 或 `call_exc_flag`。当前进一步加入 `dict[int64, list[Box]]` normal/unwind scope-exit 与 by-value 参数槽代表样本，以及 `dict[int64, variant[list[Box], int64]]` normal/unwind scope-exit 与 by-value 参数槽代表样本：主模块 IR 必须声明外部 `dep__make_dict_list` / `dep__make_dict_variant_list` / `dep__Box____del__`、释放外层 dict 和 inner list，并保持 clean EH；参数槽 unwind path 必须有 cleanup landing / resume。`tuple[set[Box]]` normal/unwind scope-exit 和 by-value 参数槽代表样本也进入 gate：主模块 IR 必须声明外部 `dep__make_tuple_set` / `dep__Box____del__`、释放 tuple 中的 set handle、保持 clean EH；真实 executable 必须通过 `released` 证明 set element destructor callback 在 scope exit 和 callee 参数槽清理中运行；参数槽 IR 还要求 caller 不生成重复 `call_exception_cleanup`。当前继续补入 `tuple[dict[int64, list[Box]]]` 和 `array[list[Box], N]` normal/unwind scope-exit 与 by-value 参数槽代表样本：主模块 IR 必须声明对应外部 make function 与 `dep__Box____del__`、释放 tuple/array 承载的 owned runtime container，并保持 clean EH；参数槽路径同样要求 caller 不生成重复 `call_exception_cleanup`。`variant[Box, int64]` 和 `variant[list[Box], int64]` by-value 参数槽也进入总门禁：callee 必须清理 active member，unwind path 必须有 cleanup landing / resume，caller 不能为已转移 ownership 的参数再生成 `call_exception_cleanup`；`variant[list[Box], int64]` 还锁住 active member 内部 owned list 的释放路径。这些只是锁住 imported nested-owned cleanup 的代表样本，不代表完整 external lifecycle matrix 已完成。
  - 当前补证：dependency source-import 的 module-global lifecycle 现在有 integration 回归覆盖。外部依赖模块中的 `global_box: Box = Box()` 会在用户 `main` 前运行 constructor，主程序读取 `released` 返回 constructor 写入值；dependency module IR 中 `__cy_module_init` 使用 personality / constructor invoke / rollback cleanup landing，`__cy_module_fini` 调用 destructor，整条路径不出现 `__cy_legacy_exc_state` 或 `call_exc_flag`。另一个回归让 dependency global destructor 在 fini 阶段抛出 `RuntimeError`，可执行文件以非零状态退出，同时 dependency fini IR 保持 clean ABI；没有本地 cleanup/handler 的 fini 函数允许直接 `call` 可能抛出的 destructor，让异常继续向外 unwind，不强制生成无意义 landingpad。当前还补入 module init rollback integration：dependency 先构造 `first: Box`，随后 `second: Fails` 的 constructor 抛异常；可执行文件非零退出，dependency `__cy_module_init` 会在 cleanup landing 中调用已构造 `Box.__del__` 后 `resume`，且不回退旧 hidden-state ABI。
  - 当前修正：runtime container by-value 参数的 ownership transfer 已与 tuple / variant 参数对齐。`_materialize_owned_call_args()` 现在对 `list` / `dict` / `set` 参数传递 `transfer_container_ownership=True`，因此 `consume(make_nested(...))` 这类外部依赖返回的 owned runtime container 会由 callee 参数槽清理；caller 不再为同一个临时值生成额外 `call_exception_cleanup`。新增 `list[tuple[Box]]` 参数 normal/unwind integration 锁住该路径，并同步把 `dict[int64, list[Box]]`、`dict[int64, variant[list[Box], int64]]`、`list[dict[int64, Box]]` unwind by-value 参数的 executable gate 期望从旧双重 cleanup 调整为单一 ownership cleanup。当前进一步把 `list[tuple[Box]]` by-value 参数加入 `external_lifecycle` internal guard：normal/unwind executable 都要求返回 82，IR 要求 callee `consume` 使用 tuple dtor、释放 outer list、调用 external destructor，且 caller `main` 不生成 `call_exception_cleanup`。
  - 当前补充：同一个 `list[tuple[Box]]` dependency 样本现在也进入 scope-exit internal guard。normal/unwind executable 都要求返回 82；IR 要求 `scope` 使用 tuple dtor、释放 outer list、调用 external destructor，并且 unwind 样本通过 clean `invoke` / `resume` 进入 cleanup-only 路径。这补齐了 `list[tuple[Box]]` 返回值作为本地 owner 时的 external lifecycle 证明，而不是只覆盖 by-value 参数槽。

剩余工作按三档估算：

- **S 档**：删除小型 dead helper、补 source guard、同步文档和门禁。通常每个 slice 为数小时到 1 天。
- **M 档**：迁移一个清晰语言边界，例如一个新的 payload/ref alias 模式、一类 container projection、一个 dynamic dispatch 组合或一条 cleanup path。通常每个 boundary 为 1-3 天，需要 executable 回归和 IR 形态检查。
- **L 档**：修改完整语义模型，例如用户异常 payload ownership transfer、析构期异常传播、完整 recursive callable/vref/container storage ABI 原生消费、复杂 externalized dependency cleanup matrix。通常每个 subsystem 为 1-2 周以上，必须先写清语义和失败边界。

按当前状态，距离“阶段性目标”已经不远：主线 release gate 可作为当前阶段验收；剩余主要是 M/L 档长尾。若目标是把当前阶段稳定下来，作为后续手动修改的开发基线，剩余工作量大约是 **0.5-2 天**：跑一次总门禁、确认 dirty worktree 中的改动范围、补齐必要记录，并避免继续扩散新语义面。若目标是完整实现“语言级 zero-cost exception + 全 recursive storage ABI + 析构期异常传播”，仍是 **4-8 周以上** 的量级：payload ownership、destructor unwind policy、dynamic dispatch/storage ABI 和 external lifecycle matrix 都需要按 subsystem 逐条收口，不能靠继续删几个 helper 完成。

## Verification Matrix

### Performance Benchmarks

- Compiler/runtime optimization gate。
  - 总门禁入口：`python tools/compiler_runtime_optimization_gate.py --runs 3 --max-ratio 1.25 --summary-json /tmp/cy-compiler-runtime-gate.json`。
  - 该脚本组合运行 Exception ABI residual audit 和 Fibonacci performance gate；两个子门禁都会写出机器可读 JSON，最终 summary 中保留子命令 argv、returncode、stdout、stderr、子 summary 和 overall `passed`。overall `passed` 必须同时满足子命令成功、子 summary 自身通过和 schema validation 无错误；缺少 IR guard、timing evidence 或其它 required field 时，不能只因为子命令 return code 为 0 而通过。
  - `completion_assessment` 明确区分阶段主线和完整目标：`mainline_regression_gate_passed` 表示当前 release gate 是否通过，`mainline_evidence` 结构化列出 required commands、exception audit、compiler-source residual、legacy API usage、source residual budget、Cy source audit、Fibonacci ratio、Fibonacci optimized IR guard、Fibonacci O0 inline body guard、Fibonacci extra `-O1` / `-O2` IR guards、primitive support、destructor policy 和 callable storage ABI 是否分别具备证据；这些 evidence 项复用 schema-validated command status，子 summary 缺字段时不会被误报为通过。`remaining_track_evidence` 会把剩余四条主线映射到当前阶段证据，例如 callable storage gate、payload escape guard、destructor policy gate 和 external lifecycle gate 是否存在并通过；同时记录对应 guard 的 `check_count` 和 `failing_checks`，让 artifact 能显示每条剩余主线当前被多少个机器检查支撑。每条 track 还带有 `completion_blockers` 人读摘要、`completion_blocker_count` 全量计数、`open_completion_blockers` / `open_completion_blocker_count` 当前仍 open 的计数，以及 `completion_blocker_details` 机器可读对象；detail 包含 `id`、`description`、`status`、`close_when`、当前 `stage_evidence` 和 blocker-specific `evidence`。`status=stage_closed` 表示该 blocker 已被当前阶段证据关闭；当前规则包括 recursive storage / external lifecycle matrix complete、payload / destructor 分类矩阵全部通过、external lifecycle no-hidden-state entry 全部 clean，以及 legacy storage blocker 在 legacy callable storage target、adapter inventory 和 allowed legacy boundary reasons 都为零时报告 `diagnostic_inventory_clean`。当总门禁通过、external lifecycle guard 真实存在且通过、所有 track 的 `open_completion_blocker_count=0` 时，`full_goal_complete=true`，对应 track 的 `full_track_complete=true`，且 `unproven_full_goal_requirements=[]`；否则这些字段保持未完成状态并列出未证明事项。
  - Dynamic dispatch / recursive storage track 现在带有独立的 `completion_matrix`。现有 193 个 callable storage checks 被按命名规则分入 `recursive_model_core`、`array_ref_storage`、`variant_union_storage`、`dynamic_dispatch`、`value_boundaries`、`lowering_codegen_helpers` 和 `globals_fields_closures` 七类；artifact 会报告每类 check 数、通过数和失败项。若未来新增 callable storage check 但没有被任何规则归类，`matrix_uncategorized_checks` 会列出该 check，dynamic dispatch/storage track 的阶段状态会变成 `missing_or_failing_stage_evidence`，防止 recursive storage blocker 被单个粗布尔值掩盖。
  - Payload ownership track 现在带有独立的 `completion_matrix`。现有 24 个 payload checks 被分入 `escape_sinks`、`read_only_helper_inputs`、`borrowed_return_immediate_use`、`receiver_methods`、`record_view_containers`、`local_alias_lifetime` 和 `function_level_enforcement` 七类；artifact 会报告每类 check 数、通过数、缺失项和失败项。若未来新增 payload check 但没有归入矩阵，`matrix_uncategorized_checks` 会列出该 check，payload track 的阶段状态会变成 `missing_or_failing_stage_evidence`，防止 payload blocker 被单个粗布尔值掩盖。
  - Destructor unwind policy track 现在带有独立的 `completion_matrix`。现有 43 个 destructor checks 被分入 `direct_and_static_helper_propagation`、`self_receiver_propagation`、`local_constructor_receiver_propagation`、`proof_invalidation`、`restricted_boundaries` 和 `no_unwind_helpers` 六类；artifact 会报告每类 check 数、通过数、缺失项和失败项。若未来新增 destructor policy check 但没有归入矩阵，`matrix_uncategorized_checks` 会列出该 check，destructor track 的阶段状态会变成 `missing_or_failing_stage_evidence`，防止析构期异常策略继续停留在平铺样本列表。
  - External lifecycle track 现在也带有独立的 `completion_matrix`。当前 external lifecycle IR 对象按字段名分入 `normal_scope_exit`、`unwind_scope_exit`、`normal_by_value_parameter`、`unwind_by_value_parameter`、`module_global_lifecycle` 和 `module_global_rollback` 六类；artifact 会报告每类 IR field 数、nested check 数和失败 field。若未来新增 external lifecycle IR 对象但没有归类，`matrix_uncategorized_fields` 会列出该字段，external lifecycle track 的阶段状态会变成 `missing_or_failing_stage_evidence`，防止 cleanup matrix 扩展只靠总 `passed` 布尔值掩盖。
  - `completion_assessment.remaining_mainline_tracks` 机器可读输出上述四条剩余主线，`completion_assessment.remaining_track_evidence` 输出每条主线当前是否已有 `mainline_sample_guarded` 阶段证据、下一步完成动作和 blocker 清单。后续实现必须能说明自己推进了哪条 track、减少了哪个 blocker；否则只应作为清理或文档同步处理。
  - 当前样本：`python tools/compiler_runtime_optimization_gate.py --runs 1 --max-ratio 1.25 --summary-json /tmp/cy-compiler-runtime-gate-full-goal.json` 通过；Exception ABI audit 覆盖 84 个 Cy 文件，`explicit_files=0`、`marker_files=0`、`error_files=0`、`legacy_callable_targets=0`；Fibonacci Cy/C++ best ratio `0.900x`；inline primitive registry `1798` symbols；external lifecycle cleanup passed。真实 summary 中四条剩余 track 均为 `mainline_sample_guarded`、open stage blockers 为 0、`full_track_complete=true`，`full_goal_complete=true`，`unproven_full_goal_requirements=[]`。
- Fibonacci recursion。
  - 固定对比入口：`python tools/compare_fibonacci_perf.py --runs 3`。
  - 该脚本使用 `fibonacci.cpp` 的报告时间和 `fibonacci.cy` 的报告时间，而不是 shell wall time。
  - 自动门禁可加 `--max-ratio <阈值>`；超出阈值时脚本返回非零，用于后续 CI 或手动 release gate。
  - 机器可读摘要可加 `--summary-json <path>`；即使 ratio gate 失败，也会写出 C++ / Cy samples、best、median、ratio、threshold 和 gate 状态，方便 CI 或 release 记录读取。`guards.ir.checks.hot_path_checks` 会结构化记录 Fibonacci 热路径是否具备 clean signature、无 explicit exception-state traffic、无 `invoke`、无 throw object construction、无 inline primitive residual、正确 base-case 形态和 plain recursive call；总门禁要求这些细项全部为 true，且 residual symbols / violations 为空，不能只用 `hot_path=true` 作为弱证据。
  - 当前样本：`python tools/compare_fibonacci_perf.py --runs 3 --cy-opt=-O3 --ir-guard-opt=-O3 --max-ratio 1.25 --summary-json /tmp/cy-fibonacci-summary.json` 通过，C++ `-O2` best `0.321000s`，Cy `-O3` best `0.310459s`，Cy/C++ best ratio `0.967x`。
  - 说明：该结果来自当前 clean zero-cost Fibonacci 热路径和 grounded inline primitive guard；完整 zero-cost exception 仍未完成，剩余工作集中在 legacy shim / unsupported boundary 删除。
- Exception ABI residual audit。
  - 固定审计入口：`python tools/audit_exception_abi_residuals.py --cy-glob '*.cy' --cy-glob 'builtins/*.cy' --cy-glob 'examples/*.cy' --cy-glob 'examples/overload_model/*.cy' --cy-glob 'web/examples/**/*.cy' --keep-going --summary-only`。
  - 机器可读摘要可加 `--summary-json <path>`；JSON 会记录 compiler source residual 分类、Cy source totals、fallback reasons、marker counts 和 overall `passed`。
  - source residual 硬门禁可加 `--enforce-source-budget`；当前所有分类预算均为 0。若要临时验证或调试预算，可加 `--source-budget category=<count>` 等分项覆盖。
  - 当前样本：84 个 Cy 文件 clean，`explicit_files=0`、`marker_files=0`、`error_files=0`；compiler source residual total `0`，`source_residual_budget_violations=[]`。
- primitive arithmetic loop。
- 函数调用密集微基准。
- try/except 未触发异常的正常路径。
- 异常真实抛出和捕获路径。
- iterator / container-heavy code。

### IR Checks

- 普通函数签名不含 `__cy_legacy_exc_state`。
- 正常路径不含 `call_exc_flag`。
- optimized primitive arithmetic 不含 `_add_*`、`_sub_*`、`_mul_*` 普通 call。
- import 依赖场景下，入口模块和依赖模块同样不含旧 exception ABI marker，O3 后也不残留 inline primitive call / invoke / symbol reference。
- `/`、`//`、`%` 分别生成正确 `fdiv`、`sdiv/udiv`、`srem/urem`。
- comparison 生成 `icmp` / `fcmp`。
- conversion 生成正确 `sext` / `zext` / `trunc` / fp conversion。

### Semantic Tests

- 现有异常测试。
- `try/except/finally` 嵌套。
- bare `raise`。
- `except ValueError as err`。
- 析构与异常传播。
- operator overload 与 primitive operator 共存。
- mixed primitive type arithmetic。
- import/module 场景下 grounded builtin 可见性：imported dependency 与 main module caller 均应能看到 grounded inline builtin，O0 可见 call，O1+ 不残留 call。

### Regression Commands

建议每个阶段至少运行：

```bash
python -m unittest tests.integration.test_optimization_cli tests.unit.test_exception_abi
./cy run -O3 fibonacci.cy
./cy ir -O3 fibonacci.cy
```

在 zero-cost exception 阶段，还应增加专门的 EH IR verifier 和 runtime exception tests。
