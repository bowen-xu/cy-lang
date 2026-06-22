# Cy Zero-Cost Exception ABI Plan

## 对应 TODO

`todos.md` 中的待办：

> 将 Cy 异常底层机制从当前显式 `ExceptionState*` 传播模型，迁移到类似 C++ zero-cost exception 的表驱动栈展开机制。

本文档记录这个 TODO 的前因后果、目标、边界、需要修改的模块、分阶段实施计划和验收标准。

## 执行摘要

这个计划要解决的是 Cy 当前异常 ABI 对正常执行路径的持续污染问题。现有实现通过 hidden `ExceptionState*` 参数和调用后的异常 flag 检查传播异常；它让 `try/except/finally`、用户异常和 cleanup 较早跑通，但 Fibonacci 等递归热路径证明：即使实际不抛异常，普通函数调用仍在为异常传播付费。

目标不是做 no-throw 分析，也不是为个别 benchmark 特判，而是把异常底层机制迁移到类似 C++ 的 zero-cost exception：普通调用保持干净 ABI；只有需要本地处理异常或 cleanup 的调用点使用 `invoke`；真正抛异常时由平台 unwinder 展开栈，并在 landingpad 中执行 catch dispatch、payload cleanup、`finally` 和 `resume`。

实现上应先收敛旧 explicit ABI 的入口，再固定 runtime unwinder ABI，随后让 MIR 一等表达 EH region / landingpad / catch / cleanup / resume。之后逐步把 function、method、constructor、sequence、variant、module lifecycle 等调用路径接入 EH-aware call builder，最后删除默认 `ExceptionState*` 签名注入和调用后 flag dispatch。

当前推进原则调整为“主线先闭环”：zero-cost 是目标默认 ABI，旧 explicit state 只作为 legacy shim 或暂未迁移边界。实现优先级不再是继续穷尽每一个 callable / vref / container / nested finally 细节，而是先保证普通 function / method / constructor、direct call、`raise`、`try/except` 和 Fibonacci 热路径默认 clean；复杂动态边界需要明确标注为 shim，随后逐步迁移。

验收重点是两条线同时成立：异常语义不回退，正常路径 IR 干净。`fibonacci`、小函数递归和无 handler 普通调用在 O1/O2/O3 下不应出现 `__cy_legacy_exc_state`、`ExceptionState`、`call_exc_flag`；真实 throw/catch/rethrow、用户异常 payload、`try/finally` cleanup 需要通过 object/executable link 测试验证。

当前阶段的实施线要更窄：先让“普通函数 ABI 默认 clean、direct call / method / constructor 走 EH-aware builder、基础 `try/except` 与基础 `try/finally` 可真实 unwind、Fibonacci 热路径无旧 ABI 残留”闭环。conditional finally override、复杂 payload ownership、嵌套 dynamic callable/vref/container storage、destructor during unwinding 等组合只要被明确归入 legacy shim 或 unsupported boundary，并有一条防止误入 clean path 的回归，就不阻塞当前阶段。后续再按边界逐项删除 shim。

当前 callable 迁移的边界是“zero-cost caller 只调用 clean callable；旧 callable storage 不能再靠本地 legacy exception state 桥接”。此前顶层 legacy callable value 可在 zero-cost caller 内用本地 `ExceptionState` 桥接并转成 `cy_throw`，该 runtime callable legacy bridge 现已删除；`legacy_callable_boundary` metadata 暂时只作为库存/诊断信息保留，不再授权生成 caller-side legacy ABI。受限 by-ref captured callable value 已可使用 clean callable layout：只要 target 和 captures 支持 zero-cost fast path，factory 返回值、clean callable 参数/局部重绑定、普通 direct/method/constructor/operator/staticmethod/module-qualified 调用、vref callable 参数和 type-object static/constructor callable 参数都可以直接使用 clean thunk/value，不再生成 caller-side legacy adapter；实际 legacy callable storage、explicit ABI callable 参数或无法证明 clean 的 callable value 作为 unsupported boundary 处理，而不是 shim 边界。同一个局部变量不会在 clean callable layout 和实际 legacy callable layout 之间运行时切换，若 scanner 发现后续会重绑定真正 legacy callable result，则从声明开始强制使用 legacy callable slot，并让当前函数保持 clean signature；但实际调用该旧 value 会被拒绝，直到对应 source/storage 迁移到 clean ABI。direct list-nested callable storage 已可沿 `list -> ... -> list[callable]` 递归传播 clean metadata（例如 `list[list[callable]]` / `list[list[list[callable]]]`，包括 class 字段和 clean method-result direct-chain）、`dict[..., dict -> ... -> dict[..., list -> ... -> list[callable]]]` direct dict/value-list clean storage、`dict[..., dict[..., callable]]` direct nested dict-callable storage、`dict[..., list[dict[..., callable]]]` / `list[dict[..., callable]]` 的 direct 下标、局部赋值/rebind、普通 loop、saved list iterator loop、同名 iterator 重定义和 catch/match narrowing load 主线，以及 `tuple[list[callable]]` / `dict[..., tuple[list[callable]]]`、`tuple[dict[..., callable]]` / `dict[..., tuple[dict[..., callable]]]`、`dict[..., tuple[dict[..., dict[..., callable]]]]`、`dict[..., tuple[dict[..., tuple[dict[..., callable]]]]]`、`list[tuple[dict[..., callable]]]` 这类 tuple element container-callable storage 已有受限 metadata 主线。根类型为 `tuple[...]` 或顶层 `variant[...]` 且内部携带尚未完全迁移的 raw callable storage 时，也可作为 opaque data 穿过 zero-cost 函数边界；实际取出并调用旧 storage 中 callable 的位置必须迁移为 clean storage 或诊断为 unsupported。这里的 variant 保守边界仅指 raw callable storage；已证明 clean 的 class/container variant 仍按各自 ownership cleanup 主线处理。其它更深或非已列明组合的 legacy callable storage 暂不视为已完全迁移。当前已新增 `CallableStorageAbi` 递归模型作为后续替换固定层数 `*_tuple_elem_*` 字段的入口，并已并行写入 zero-cost 参数、参数 materialized slot、owned subscript cleanup temp slot、普通赋值/变量初始化、name/match/subscript load 和 return copy 主线；`_copy_callable_storage_abi()` 现在统一复制递归模型和迁移期 fixed-depth 字段，plain parameter materialized slot、variable declaration initialization、name assignment sync、name/match/subscript expression load、iterator/view source storage、loop/iterator materialized source slot、saved list iterator source slot/load、tuple subscript materialized source slot、owned subscript cleanup temp slot、callable/list/dict/set return-copy 等路径不再各自手写字段列表。cleanup / assignment cleanup / return copy 指令 payload 会携带该递归模型，codegen 会通过迁移 adapter 将当前 backend 已能表达的部分投影回旧字段。tuple layout、tuple copy 和 tuple destroy 已开始原生消费递归模型；tuple child cleanup/copy metadata 现在由 codegen 共享 helper `tuple_child_callable_storage_metadata()` 统一从 recursive ABI 和迁移期字段中读取，closure tuple capture copy/release、普通 tuple value copy 与 variant/tuple destroy 不再手写 indexed child metadata；tuple/list/dict/set literal、普通函数参数/返回签名、set 函数返回值递归 metadata、module/global tuple storage、vref clean wrapper 和 type-object static table 的 tuple 参数类型也已开始写入或消费递归模型，其中 list/dict/set mutation lowering payload、list/dict subscript address lowering payload、list slice lowering payload、tuple literal element GEP、tuple element addr / tuple loop target payload、variant construction member payload、saved list iterator element addr payload、saved set iterator element addr payload、saved tuple iterator element addr payload，以及 dict view / saved dict view iterator value addr payload 已开始透传递归 metadata，set 已开始消费 element child LLVM layout、element addr metadata、父容器传入的 nested retain/copy metadata、tuple copy child metadata、assignment target metadata、mutation value layout 和 runtime lifecycle dtor callback；list element 派生路径现在也优先从父容器递归 ABI 投影元素 metadata，覆盖普通 list loop、saved list iterator loop、list 下标、list slice、slice assignment、list concat 和 list append，旧 fixed-depth 字段仅作为迁移期 fallback；variant construction / unwrap / member addr codegen 也会用递归 metadata 选择 clean callable/tuple member layout；variant member ABI 读取现在由 codegen 共享 helper `variant_member_callable_storage_abi()` 统一服务于 hash/eq wrapper、variant copy/destroy 和 variant layout；tuple copy 中的 list/dict/set child 也会继续传递 child `CallableStorageAbi`；list/dict runtime element/value layout 已从 container-level `CallableStorageAbi` 取 child metadata，覆盖直接 callable 与 tuple child 的 clean LLVM layout；list/dict/set container instruction 入口现在也会从递归 metadata 自动投影旧字段视图，使新的 lowering payload 可以只携带 `callable_storage_abi`；list/dict cleanup/free loop、dict replace/remove 旧值析构和 list slice replacement 旧元素析构也已开始原生消费递归 metadata；closure capture 的 env type、by-value capture store/copy/release 也已开始传递递归 metadata。array 的 direct call / invoke / vref / type-object / object constructor 实参 value-boundary 现在也会从 source var 的 recursive ABI fallback，按 `array(child)` 逐元素复制并把 child ABI 传给元素 retain/copy。更深层任意 container cleanup 和所有调用点完全摆脱固定深度 legacy 字段仍待迁移。在完整 lvalue/subscript/copy/cleanup/codegen 尚未迁到该模型前，不能继续通过追加 `tuple_tuple_tuple_*` 这类字段宣称完成深层 storage。

## 计划产物

当前补充：dict value 派生路径也优先从父容器递归 ABI 投影 value metadata，覆盖 dict 下标、`values()` / `items()` value addr/load、saved dict-view iterator loop target 和 `DICT_SET` payload，旧 fixed-depth 字段仅作为迁移期 fallback。

当前补充：MIR 侧 list element / dict value child ABI 获取已集中到 `ExpressionHelperMixin._list_element_callable_storage_abi()` / `_dict_value_callable_storage_abi()`。list/dict subscript lvalue、list direct/saved iterator loop、dict view value 和 clean ref callable storage source 判定不再直接散写 `_callable_storage_child_abi(..., "list"/"dict_value")`；总门禁新增 `mir_list_dict_set_child_metadata_uses_shared_helpers`。

当前补充：codegen 侧 list element / dict value child ABI 获取也已集中到 `list_element_callable_storage_abi()` / `dict_value_callable_storage_abi()`。这两个 helper 现在可直接接收 `CallableStorageAbi`，closure capture copy、container cleanup、generic value-boundary retain、list/dict retain fallback 和 tuple child list/dict copy 不再手写 `child_callable_storage_abi(..., "list")` 或 `child_callable_storage_abi(..., "dict_value")`；总门禁新增 `codegen_list_dict_child_metadata_uses_shared_helpers`。

当前补充：set element 派生路径也优先从父容器递归 ABI 投影 element metadata，覆盖普通 set loop、saved set iterator loop、`set.add` / `set.remove` / `set.contains` payload，旧 fixed-depth 字段仅作为迁移期 fallback。MIR 侧 set direct/saved iterator loop 使用 `_set_element_callable_storage_abi()`；codegen 侧 set element child ABI 获取已集中到 `cyc.codegen.callable_storage_meta.set_element_callable_storage_abi()`，set runtime lowering、closure capture copy、container cleanup 和 tuple child set copy 不再各自手写 `child_callable_storage_abi(..., "set")`；总门禁新增 `codegen_set_element_metadata_uses_shared_helper` 防回流检查。

当前补充：runtime callable target 收集器的 set literal 分支也按 `CallableStorageAbi.set(child)` 递归判断 clean storage，避免 HIR/MIR 内部构造的 clean set callable storage 被误加入 `legacy_callable_storage_target`；源码层 direct `set[callable]` 仍由 hashability 检查拒绝，不作为用户可见 fallback 边界。

当前补充：返回 `callable[...]` 的函数若所有可达 normal return 都能证明为 clean，或没有可达 normal return（例如函数只抛异常，后面只有不可达的 return），其 callable return layout 也应保持 clean。`function_returns_clean_callable_value` 现在只扫描顶层可达语句，避免 unreachable return 缺少 resolved target metadata 时把函数误判成 legacy callable return。代表路径是 `fail_func() -> callable` 先 `raise ValueError`、后面不可达 `return make_func(...)`；调用方在重赋值失败时仍保留旧 clean callable slot，不再生成 `__cy_clean_callable_legacy_adapter_`。同一规则已扩展到 `list[callable]`、`dict[..., callable]`、`set[callable]`、`tuple[callable]` 和 `ref[callable]` / callable storage 返回：只有可达 normal return 需要证明 clean；函数无可达 normal return 且 body 不 fallthrough 时，可以保持 clean return metadata，避免不可达 unknown return 把容器 callable storage 误降级为 legacy。

当前补充：`ref[callable]` / `cref[callable]` 的受限 clean 主线已接入。zero-cost 函数参数若是 `ref` / `cref` 指向 clean callable，函数签名会使用 clean callable pointer layout；`ref(f)` 会继承源 callable 的 clean ABI metadata；`slot()` 这类 nullary deref 结果会标记为 clean callable，后续 `f(...)` 生成 clean indirect `invoke`，不再因为取 callable 地址而把函数拉回 hidden `ExceptionState*`。当前进一步覆盖 `ref[tuple[callable...]]` / `cref[tuple[callable...]]` 的受限主线：ref 参数、`ref(tuple_value)`、nullary deref 和 tuple 下标会传播 recursive `CallableStorageAbi`，使 `slot()[i](...)` 使用 clean tuple callable layout。返回 `ref` / `cref` 的 clean helper 也会在受限条件下保留 inner callable storage metadata，因此 `identity(slot)()` 或 `identity(slot)()[i](...)` 不再丢失 clean ABI。本轮继续覆盖 `tuple[ref[callable]]` / `tuple[cref[callable]]`，以及 direct list/dict/set 链中的 `ref[callable]` / `cref[callable]` 元素，例如 `list[ref[callable]]`、`list[list[ref[callable]]]`、`dict[..., ref[callable]]`、`dict[..., list[cref[callable]]]` 和 `set[ref[callable]]`：tuple 使用 `tuple_elem_ref_inner_callable_abis`，list/dict/set 使用 recursive `CallableStorageAbi.ref(callable)` child，元素投影后的 `slots[i]()` / `mapping[key]()` 能得到 clean callable 并按 clean indirect call/invoke 执行；`dict.items()` 生成的 `(key, value)` tuple 也会保留 value 侧 `ref[callable]` 的 `tuple_elem_ref_inner_callable_abis`。该路径目前只覆盖能证明源 storage 是 clean callable 的直接 ref/cref 使用；legacy callable ref、复杂表达式 ref、非 list/dict/set 链式复杂嵌套 storage 仍按明确边界保守处理。

当前补充：`array[callable]` 的 clean loop target context 已覆盖 active EH catch body。`values: array[callable]` 在 `try` 前声明后，`except MyError` 内 `for f in values: f(...)` 会继承 before-try 的 array clean storage fact，并在 loop body 中把 `f` 识别为 clean callable target；runtime callable call 生成 clean indirect `invoke`，unwind 进入 `zero_try_landing` / catch cleanup，而不是把当前函数诊断为 `unsupported_body_or_dynamic_abi_boundary`。

当前补充：同一 array clean context 也已覆盖 `try/finally` cleanup body。`values: array[callable]` 在 `try/finally` 前声明后，`finally` 内 `for f in values: print(f(...))` 会在 support scanner、nested return-control-flow scanner 和 `_lower_try()` 分派阶段持续保留 `callable_array` / `callable_array_iterator` fact；cleanup landing 会真实 lower finally body，并把 loop target `f` 生成为 clean indirect `invoke`。这修复了此前“函数级 support 已放行，但 lowering 分派阶段丢失 array context，导致 finally body 没执行”的错误路径。

当前补充：recursive `CallableStorageAbi.ref(...)` 已接入迁移期 adapter。`project_callable_storage_fields_for_abi()` 会把 ref 节点在顶层、list/dict/set child 和 tuple child 位置分别投影为 `ref_inner_callable_abi`、`elem_ref_inner_callable_abi` / `value_ref_inner_callable_abi` 和 `tuple_elem_ref_inner_callable_abis`；ref 指向 tuple storage 时，也会集中投影 inner tuple 的 direct callable、list child、tuple child 和 dict value callable metadata，例如 `ref_inner_tuple_elem_callable_abis` / `ref_inner_tuple_elem_list_elem_callable_abis` / `ref_inner_tuple_elem_tuple_elem_callable_abis` / `ref_inner_tuple_elem_dict_value_callable_abis`。这些 ref-inner tuple 字段已正式进入 `MirVar` / `MirFunction` metadata，并由 `_apply_projected_callable_storage_metadata()` 统一填充；当前 MIR list/dict/set child projection 也会把 `elem_ref_inner_callable_abi` / `value_ref_inner_callable_abi` 写回元素和值变量，避免递归 metadata 已证明 clean、使用点却丢失 ref-inner clean 标记。`dict.items()` direct view 和 saved iterator 生成的 `(key, value)` tuple 也会保留 value 侧 `tuple_elem_ref_inner_callable_abis`；对应 source audit 已进入 `callable_storage_abi` 总门禁。后续迁移应优先继续扩大递归模型消费面，而不是继续添加新的 fixed-depth 字段。

当前补充：ref/cref inner storage 的 combined gate schema 已补齐。`callable_storage_abi` summary 中原本已经输出的 `cref_nested_dict_shape_preserves_recursive_inner_storage_abi`、`ref_deref_storage_scanner_consumes_recursive_abi`、`tuple_ref_inner_metadata_binding_preserves_recursive_abi`、array/ref initializer 与 element metadata、class field / vref dynamic ref return、projected child ref-inner metadata、`dict.items()` value ref-inner metadata，以及 function ref signature 现在都被 `_summary_schema_error()` 强制要求为 true。也就是说，这些递归 ref/cref 证明不再只是子 guard 的内部信息；任何一项回退都会让 compiler/runtime combined gate 失败。

当前补充：`callable_storage_abi` combined schema 也加入动态兜底。显式字段校验之后，schema 会遍历 summary 中实际出现的所有 `checks` 字段并要求它们全部为 true。后续新增 recursive callable/vref/container storage ABI 检查时，如果子 guard 报出 false，即使显式 schema 列表尚未更新，compiler/runtime combined gate 也会失败。

当前补充：codegen metadata binder 也已补齐 tuple ref-inner 字段。`bind_tuple_metadata_from_meta()`、`bind_list_element_metadata_from_meta()`、`bind_dict_value_metadata_from_meta()` 和 `bind_set_element_metadata_from_meta()` 都会把 projected `tuple_elem_ref_inner_callable_abis` 写回 `MirVar`，因此 top-level tuple、list element tuple、dict value tuple 和 set element tuple 的 `ref[callable]` / `cref[callable]` inner clean ABI 不会在 backend bind 阶段丢失。tuple projection fixed-depth metadata 的写回已集中到 `_bind_projected_metadata_group()` / `_bind_tuple_value_projection_metadata()`，避免各 binder 分别散写 `tuple_elem_*` / `*_tuple_elem_*` 字段；总门禁新增 `tuple_ref_inner_metadata_binding_preserves_recursive_abi` 和 `codegen_tuple_projection_metadata_uses_shared_helper`。

当前补充：list/dict/set literal 的 result var 和 `LIST_NEW` / `DICT_NEW` / `SET_NEW` payload 现在也优先从 literal-level `CallableStorageAbi` 投影 legacy metadata，constructor lowering 内部推导出的 fixed-depth 字段只作为迁移期 fallback。

当前补充：variant destroy codegen 也可从 full `CallableStorageAbi.variant(...)` 派生 member cleanup metadata。也就是说，新的 `VARIANT_DESTROY` payload 可以只携带 `callable_storage_abi`；backend 会在 destroy 入口展开 per-member ABI，`member_callable_storage_abis` 只保留为迁移期兼容字段。

当前补充：variant runtime lifecycle wrapper 也开始消费 recursive storage layout。raw-buffer set/dict 的 hash/eq/dtor callback 入口接收 erased `i8*`，因此 wrapper 内部必须按 clean variant layout 重新 bitcast；`__cy_hash_variant_clean_*`、`__cy_eq_variant_clean_*` 和 `__cy_dtor_variant_clean_*` 现在会从 `CallableStorageAbi.variant(...)` 派生 member ABI，用 `_llvm_variant_type(..., member_callable_storage_abis=...)` 计算 wrapper 内部 layout，并在 member hash/eq/dtor 处理中使用 member child ABI 的 LLVM type 和 size。这样 `set[variant[tuple[callable], ...]]` 这类 runtime lifecycle callback 不会在 erased pointer 边界退回默认 legacy callable layout。

当前补充：variant value slot layout 也从默认 `_llvm_type(variant)` 收敛到 recursive member ABI。`VARIANT_NEW` 会根据 selected member 的 `callable_storage_abi` 构造 per-member ABI 后调用 `_llvm_variant_type(..., member_callable_storage_abis=...)`；`VARIANT_DESTROY` 的 by-value fallback slot 和 `_emit_variant_copy_value()` 的临时 copy slot 也使用同一计算。`VARIANT_NEW` codegen 还会把同一 per-member ABI 写回 dest 的 `CallableStorageAbi.variant(...)` metadata。这样 variant 构造、复制和销毁不会出现 member 使用 clean callable layout、外层 variant slot 却仍按 legacy/default layout 分配，或后续使用点丢失 clean storage 事实的 ABI 混用。

当前补充：closure capture 的 variant / union 边界也开始消费 recursive storage layout。闭包 env slot、copy callback 和 release callback 对捕获的 `variant[...]` / `union[...]` 使用 `CallableStorageAbi.variant(...)` 推导 member ABI，并分别传给 `_llvm_variant_type()`、`_emit_variant_copy_value()` 和 `_emit_variant_destroy_for_ptr()`。这样 `variant[tuple[callable], ...]` 作为 captured value 穿过闭包边界时，不会在 env layout、copy 或 release 中退回默认 legacy callable layout。

当前补充：closure by-ref capture 也开始消费 recursive ref pointee layout。capture source 是 lvalue address 时，codegen 会从 `ref_inner_callable_storage_abi` 包装出 `CallableStorageAbi.ref(inner)`，并用 `_llvm_type_for_callable_storage_abi(ref_type, ref_abi)` 计算 env slot 指针类型。这样 `ref[variant[tuple[callable], ...]]`、`ref[tuple[callable]]` 等 by-ref capture 不再使用默认 pointee layout。递归 storage model 也已把 `HirUnionType` 归入 variant family，和 codegen 中 union-as-variant layout 保持一致。

当前补充：union-as-variant 的 backend lifecycle 消费点也已对齐。`HirUnionType` 现在不仅能构造 `CallableStorageAbi.variant(...)`，raw-buffer container hash/eq/dtor wrapper、cleanup wrapper、nested owned cleanup 和 storage value metadata binding 都按 variant family 消费它。这样 `union[tuple[callable], ...]` 作为容器元素、dict value 或中间 storage value 时，不会在 hash/eq/dtor、cleanup 或 bind 阶段丢失 clean member ABI。

当前补充：union-as-variant 的 value-boundary retain/copy 也已对齐。普通 LLVM call 参数、zero-cost EH invoke 参数、store source、tuple child copy 和 owned subscript materialization 的 ownership transfer 都把 `HirUnionType` 作为 variant family 处理，确保 `union[tuple[callable], ...]` 在参数传递、store 和 tuple copy 中进入 `_retain_variant_for_value_boundary()`，不会跳过 clean storage copy/retain。

当前补充：union-as-variant 的函数参数入口和 container retain 中央入口也已对齐。plain parameter materialization 会先按 canonical type 判断 owned callable/tuple/variant 标记，因此 `union[tuple[callable], ...]` 参数会带 `_variant_owned` 进入参数 slot；`_retain_value_for_container_boundary()` 也把 union 交给 variant retain/copy 路径，避免 container mutation / copy 边界只识别显式 `variant[...]`。

当前补充：union-as-variant 的 MIR cleanup 注册也已对齐。`_variant_needs_cleanup()`、`_type_needs_cleanup()` 和 cleanup-effect 判定都会把 `HirUnionType` 作为 variant family 处理；本地 owned union 会进入 cleanup stack，并由后续 `VARIANT_DESTROY` / normalized variant cleanup 路径释放内部 owned callable/container/class storage。

当前补充：tuple element 派生路径也开始从父 tuple 递归 ABI 投影 element metadata，覆盖 `_tuple_elem_addr()`、静态 tuple 下标 value load、static tuple loop 的 element addr/value/target，以及 dynamic tuple case 内 element load；`tuple[list[callable]]` / `tuple[dict[..., callable]]` 会把 clean 标记落到 list/dict 的 element/value metadata，而不是把 list/dict 值本身误标成 callable。dynamic tuple subscript 的 value merge 与 lvalue/address merge 也已在同构元素场景下改为递归 ABI 合并：只有所有候选元素类型与结果类型一致、且 child `CallableStorageAbi` 结构一致时，merge result 才继承 clean metadata；非同构/variant 合并仍保持保守边界。

当前补充：saved list/set/tuple iterator 和 dict values/items iterator 的 clean callable storage support gate 已改为读取递归 `CallableStorageAbi.has_clean_callable()`，不再只接受 direct callable 或固定层级字段。这样 `tuple(tuple(callable))` 这类深层 clean storage 能进入已迁移 lowering 主线，不再误回退到 legacy explicit ABI 边界。

当前补充：tuple copy 的 list/dict/set/variant child copy 已修正 ABI 层级。父 tuple 若携带 recursive `CallableStorageAbi` child，`_emit_tuple_copy_value()` 会直接把该 child 作为唯一权威 metadata 传给 `_emit_tuple_element_copy()`；旧 fixed-depth tuple element 字段只在没有 recursive child 时作为 fallback。`_emit_tuple_element_copy()` 再把 `CallableStorageAbi.list` / `dict_value` / `set` child 传给对应 container copy helper，variant child 则把 `CallableStorageAbi.variant(...)` 传给 retain/copy 入口。这样 `tuple[list[tuple[callable]]]`、`tuple[dict[..., tuple[callable]]]`、`tuple[set[tuple[callable]]]` 和 `variant[tuple[list[callable]], ...]` 的 value-boundary copy 不再退回 legacy callable layout，也不会让 stale fixed-depth 字段覆盖已证明 clean 的递归 metadata。

当前补充：generic `STORE` value-boundary 也会使用 target address 上的 recursive ABI 作为 fallback。此前 list/dict/tuple/variant store retain 主要依赖 source var metadata；array element addr、class field addr 或其它 storage address 已经携带 clean recursive ABI 时，如果 RHS source var metadata 不完整，store copy 仍可能退回默认 layout。现在 `_emit_store()` 对 list/dict 会从 source 或 target 投影 element/value child ABI，对 tuple/variant 会从 source 或 target 读取完整 recursive ABI，set 路径保持 source/target 双侧合并。`callable_storage_abi` 总门禁新增 `store_target_value_boundary_consumes_recursive_abi`，覆盖 source metadata 缺失但 target address 带 recursive ABI 的 list/dict/set/tuple/variant store。

当前补充：compiler/runtime 总门禁已加入 `callable_storage_abi` internal guard。该 guard 检查递归 `CallableStorageAbi` 能表达 `dict_value(tuple(dict_value(tuple(tuple(tuple(callable(clean)))))))` 这类超过 fixed-depth adapter 的深层 storage，也检查 list / set / ref 代表形态可以投影到当前迁移期 fixed fields，并确认 variant child clean metadata 不丢失。它只证明递归 metadata 基础设施未退化，不代表所有 lvalue/subscript/copy/cleanup/codegen 调用点都已完全摆脱 fixed-depth 字段；后续仍应继续扩大原生消费面。

当前补充：recursive `CallableStorageAbi` 已新增 `array(child)` 节点，并且 `_llvm_type_for_callable_storage_abi()` 会用 array child ABI 计算元素 LLVM layout。代表路径 `array[callable]` 现在可表达为 `array(callable(clean))`，LLVM array element 使用 clean callable function pointer layout；`bind_storage_value_metadata_from_meta()` 遇到 `HirArrayType` 也会保留目标变量上的 recursive ABI，避免通用 storage value binding 丢失 array clean metadata。array lifecycle codegen 的 `NEW_ARRAY`、placement array、delete array 和 constructor cleanup 也统一通过 `_llvm_array_storage_type()` 消费 recursive array ABI，不再直接按默认 `_llvm_type(array_type)` 计算 storage layout；MIR `DELETE_ARRAY` 和 array constructor cleanup payload 会显式携带 `callable_storage_abi`，避免 backend 入口只能靠类型重新推断。MIR array read 侧也开始投影 child ABI：`new array` / placement result 会携带 array storage ABI，array subscript address/value、direct `for x in array` 的 element address/value 和 loop target 会继承 `array(child)` 的 child metadata；saved array iterator 的 iterator storage var 会从 source array 复制 ABI，array slot、loaded array value、element address/value 和 loop target 会继续投影 child metadata；`value in array` membership scan 的 element address/value 也会投影 child metadata。array initializer 元素写入现在会从目标 array 的 recursive ABI 投影 child ABI 后再做 value-boundary retain/copy；stack array constructor expression 也会把 array result、元素地址和元素值 lowering 到同一 recursive child ABI；array subscript assignment 会用目标 array element type 作为 RHS clean callable context，因此 `values[i] = (f,)` 这类 `array[tuple[callable]]` 更新不会退回默认 callable layout。source var metadata 不完整时，array initializer / store 也会优先从目标 array 或 target address 的 recursive ABI 补齐 child metadata。array element MirVar 的 child ABI / fixed-depth field 投影已集中到 `ExpressionHelperMixin._apply_array_element_callable_storage_metadata()`，direct loop、saved iterator loop、membership scan、subscript lvalue、lifetime element addr 和 array literal constructor 都复用该 helper；总门禁新增 `array_element_metadata_uses_shared_helper`，防止这些路径重新散写 `array -> child -> project`。codegen 侧也把 array element child ABI 获取集中到 `cyc.codegen.callable_storage_meta.array_element_callable_storage_abi()`，array initializer value retain、array element cleanup 和 array value-boundary retain 复用同一入口；总门禁新增 `codegen_array_element_metadata_uses_shared_helper`，防止 backend 重新散写 `child_callable_storage_abi(..., "array")`。codegen 的 `array.iterator.storage` / `array.iterator` MIR var type 会消费 iterator var 上的 recursive array ABI，避免 saved iterator storage 的 array pointer 字段退回默认 element layout。`callable_storage_abi` 总门禁同步要求 array layout、array storage value binding、array lifecycle lowering、array read lowering、array iterator storage layout、array initializer value-boundary，以及 array constructor / subscript assignment lowering 检查都通过，其中 read lowering probe 覆盖 subscript、direct loop、saved iterator loop 和 membership scan。该补充闭合 array callable storage 的基础 metadata / type layout / 通用 value binding / lifecycle storage layout / read metadata / initializer value-boundary / 基础 constructor 与 subscript assignment 传播入口；完整 array cleanup 语义和更复杂 mutation 组合仍按后续边界继续收口。

当前补充：array 函数返回 value-boundary 也已接入 recursive ABI。`HirArrayType` 返回值 lowering 会在浅 `LOAD` 后发出 `ARRAY_COPY`，payload 携带 `return_callable_storage_abi`；codegen 通过 `_retain_array_for_value_boundary()` 逐元素复制，并把 `array(child)` 的 child ABI 继续传给元素 retain/copy。总门禁新增 `array_return_value_boundary_consumes_recursive_abi`，覆盖 `array[tuple[callable]]` 返回值不会退回默认 callable layout。

当前补充：array cleanup 不再只处理 class element destructor。`DELETE_ARRAY` 和 `ARRAY_CTOR_CLEANUP` 会按 array element type 调用通用 owned-value cleanup，并从 `CallableStorageAbi.array(child)` 投影 child ABI；因此 `array[tuple[callable]]` 这类 owned element storage 在 delete 和 constructor-failure prefix cleanup 中也会使用 clean child layout。tuple / variant 内嵌 array 的 cleanup 判定也已识别 `HirArrayType`，后续嵌套 array storage 可复用同一 element cleanup 路径。总门禁新增 `array_cleanup_consumes_recursive_element_abi`。

当前补充：container runtime cleanup wrapper 也能处理 array element。`_cleanup_fn_for_type()` 遇到 `HirArrayType` 会生成 `__cy_array_dtor_*` wrapper，wrapper 内部按 array recursive ABI 进入 element cleanup；因此 `list[array[tuple[callable]]]`、`dict[..., array[tuple[callable]]]`、`set[array[tuple[callable]]]` 在 container cleanup 边界不会丢失 `array(child)` 的 child ABI。总门禁新增 `array_cleanup_wrapper_consumes_recursive_element_abi`。

当前补充：MIR scope cleanup 也开始识别 array owned element。`HirArrayType` 已纳入 cleanup need/effect 判定，本地变量和函数参数中的 `array[tuple[callable], N]` 会注册 cleanup；作用域退出或覆盖写入前会发出 `ARRAY_CTOR_CLEANUP`，以 `owns_storage=False` 表达 inline array element cleanup，并携带 `CallableStorageAbi.array(child)` 让 backend 使用 child recursive ABI。no-unwind container fast path 的函数签名检查也使用通用 clean storage context，因此 clean array 参数和本地 clean array 构造可出现在同一函数中。总门禁新增 `array_scope_cleanup_lowering_consumes_recursive_abi`。

当前补充：class field storage 也支持 clean array recursive ABI。class field support 判定不再只靠 callable/list/dict/tuple 白名单，而是使用通用 clean storage context；`array[tuple[callable], N]` 字段会记录到 `_clean_callable_field_storage_abis`，后续字段 load、lvalue、cleanup address 和 class LLVM layout 都可沿 `CallableStorageAbi.array(child)` 传播。总门禁新增 `class_field_array_storage_consumes_recursive_abi`。

当前补充：vref / type-object static dispatch 的 clean callable-storage 参数判定也使用通用 clean storage context。`array[tuple[callable], N]` 参数会进入 clean param index，不再被旧 func/tuple/list/dict 白名单挡住；底层参数 value-boundary retain/copy 已由 `array(child)` 处理。总门禁新增 `dynamic_dispatch_array_param_marks_clean_callable_storage_abi`。

当前补充：union-as-variant 的 support fast-path 判定也与 variant family 对齐。`_type_supports_zero_cost_fast_path()` 和 `_runtime_container_element_supports_zero_cost_fast_path()` 现在把 `HirUnionType` 交给与 `HirVariantType` 相同的 member 递归检查；因此 `union[tuple[callable], ...]` 的 recursive `CallableStorageAbi.variant(...)` 可以穿过函数签名和 container element support scanner，不再被 default fallback 误拒绝。总门禁新增 `function_union_signature_consumes_recursive_abi` 和 `union_support_fast_path_matches_variant_family`。

当前补充：union-as-variant 的 constructor clean-storage 验证和 backend runtime callable-storage detection 也与 variant family 对齐。`HirVariantConsExpr` 的 legacy target 收集 / `_expr_matches_clean_callable_storage()` 可以在 expected type 为 `HirUnionType` 时按 selected member 投影 child ABI；`_variant_contains_runtime_callable_storage()` 也会 normalize union 并递归检查 member。总门禁新增 `union_variant_constructor_matches_recursive_storage` 和 `union_runtime_callable_storage_detection_matches_variant_family`。

当前补充：backend variant codegen 的 union / variant 判断开始收口到共享 helper。`is_variant_family_type()` 和 `normalize_variant_family_type()` 定义在 `cyc/hir/type_normalization.py`，`cyc/codegen/variant.py` 的 member layout、copy/destroy、runtime callable-storage detection、cleanup 判定和 LLVM variant layout 入口使用该 helper；`cyc/codegen/types.py` 的 recursive ABI layout、tuple child variant layout、MirVar layout 和默认 `_llvm_type()` 入口也使用该 helper；`cyc/codegen/container_utils.py` 的 hash/eq/dtor wrapper 入口会 normalize variant-family type，不再各自手写 `HirVariantType` / `HirUnionType` 分支。本轮继续把 direct call 参数、zero-cost invoke 参数、generic store、tuple child copy、container retain/cleanup wrapper 和 storage metadata binding 的 value-boundary 判断切到同一 helper；`callable_storage_abi` 总门禁新增 `codegen_value_boundary_uses_variant_family_helper`，防止这些已收口文件重新散写 union/variant 二分支。MIR 侧的 cleanup effect / cleanup need、函数参数 ownership 标记、owned subscript materialization、call 参数 ownership transfer、name-ref storage capture 判断和 recursive callable storage ABI 构造也开始使用 `is_variant_family_type()`，并由 `mir_ownership_uses_variant_family_helper` 防止回流。核心 helper 层也已对齐：`_canonical_type()` 使用 `normalize_variant_family_type()`，异常 payload-ref escape 扫描、vref wrapper return guard、control-flow `isinstance` 的静态 target / 动态 subject 判定，以及 `functions.py` 中 support scanner 的 legacy target collection、clean storage match、runtime vref target 收集、runtime callable storage / explicit dynamic ABI 递归扫描都使用 `is_variant_family_type()`；`variant_family_core_helpers_use_shared_helper` 防止这些入口恢复手写 union normalization 或 raw tuple 判断。type-object static / constructor table call 的 clean callable-storage 参数判定也改为直接使用 recursive ABI builder，避免 `VariantLoweringMixin` 依赖 function / expression lowering mixin 上的 helper。

当前补充：codegen 侧的迁移 adapter `with_projected_callable_storage_fields()` 已改为递归 `CallableStorageAbi` 优先。若同一个 payload 同时携带 recursive metadata 和旧 fixed-depth 字段，adapter 会用 recursive 投影覆盖它能表达的字段，旧字段只作为未投影路径的 fallback。这样 stale fixed-depth metadata 不能再覆盖已证明 clean 的递归 metadata；后续 codegen 入口应继续消费 `callable_storage_abi`，而不是依赖手写固定层数字段。

当前补充：codegen metadata binding helper 也内置递归优先投影。`bind_list_metadata_from_meta()`、`bind_list_element_metadata_from_meta()`、`bind_dict_metadata_from_meta()`、`bind_dict_value_metadata_from_meta()`、`bind_set_metadata_from_meta()`、`bind_set_element_metadata_from_meta()`、`bind_tuple_metadata_from_meta()` 和 `bind_storage_value_metadata_from_meta()` 会在写入 `MirVar` metadata 前先执行 `with_projected_callable_storage_fields()`；调用方即使没有显式 expansion，也不会让 stale fixed-depth 字段覆盖 recursive `CallableStorageAbi`。旧字段仍作为无递归 ABI 时的 fallback。

当前补充：container value-boundary retain 的中央入口也开始递归优先消费 metadata。`_retain_value_for_container_boundary()` 若收到当前 value 的 recursive `CallableStorageAbi`，会先投影出 list element、dict value 和 tuple element metadata，再调用 `_retain_list_for_value_boundary()`、`_retain_dict_for_value_boundary()` 或 `_retain_tuple_for_value_boundary()`；调用方传入的 fixed-depth 字段只在 recursive ABI 没有表达对应字段时 fallback。直接 list/dict/set retain helper 也同步内置投影：`_retain_list_for_value_boundary()` 会把 element child ABI 包成 `CallableStorageAbi.list(child)` 投影 `elem_*` 字段，`_retain_dict_for_value_boundary()` 会把 value child ABI 包成 `CallableStorageAbi.dict_value(child)` 投影 `value_*` 字段，`_retain_set_for_value_boundary()` 则从父 set ABI 投影 `elem_*` 字段。这样 list/dict/set copy loop、variant copy 和其它 container retain 调用点不需要继续把旧字段作为唯一事实源。

当前补充：list/dict/set copy helper 本身也开始递归优先消费 metadata。`_emit_list_copy_value()`、`_clone_list_with_retained_values()`、`_retain_list_elements_in_place()`、`_emit_dict_copy_value()` 和 `_emit_set_copy_value()` 会在入口把传入的 element/value child `CallableStorageAbi` 包装成对应父容器 ABI 并投影旧字段视图；投影结果优先于调用方传入的 fixed-depth 字段。这样 closure capture copy、tuple child copy、return copy、variant copy 和其它直接调用 container copy helper 的路径，即使只传递递归 ABI，也不会被 stale fixed-depth metadata 带回 legacy callable layout。

当前补充：list slice replacement 的旧元素 cleanup helper 也改为递归优先消费 element child metadata。`_emit_list_slice_replaced_dtors()` 接收 list element 的 `CallableStorageAbi` 后，会先投影 element callable/list/tuple/dict metadata，再选择 cleanup wrapper 和 element LLVM type；调用方传入的旧 fixed-depth 字段只作为 fallback，不能覆盖递归 clean metadata。

当前补充：list/dict/set container dtor wrapper 也改为递归优先消费 container metadata。`_container_dtor_for_type()` 现在会从 list element、dict value 或 set element child `CallableStorageAbi` 投影 cleanup metadata，再传给 `_emit_container_free_value()`；set dtor wrapper 也会携带同样的 element metadata，不再只按默认 set cleanup 调用。

当前补充：container hash/lifecycle callback 入口也开始递归优先消费 direct value metadata。`_hash_lifecycle_callbacks_for_type()` 会先从当前 `CallableStorageAbi` 投影 callable/tuple cleanup 字段，再选择 cleanup callback；调用方传入的旧 fixed-depth 字段只作为无递归 ABI 时的 fallback。这覆盖 set element、variant member 以及后续 dict/set runtime lifecycle callback 的 erased-pointer 边界，避免 stale metadata 把 clean recursive storage 带回 legacy layout。`dict` key 的递归 storage model 暂未展开，runtime callable key / direct set callable element 仍按 hashability boundary 拒绝。

当前补充：variant unwrap / member-address 这类通过 `bind_storage_value_metadata_from_meta()` 绑定结果变量的 codegen 路径，也已覆盖 nested `variant[...]` member 的 recursive metadata。若外层 variant 的 member 自身仍是带 callable storage 的 variant，unwrap 后的目标变量会保留 `CallableStorageAbi.variant(...)`，不再只因为 value type 是 `HirVariantType` 就丢失 clean storage 事实。

这个 TODO 的计划产物分为六类，后续实现时应按这些产物拆分提交或阶段性验收：

1. **性能与 IR 基线**：固定 Fibonacci、小函数递归和无 handler 普通调用的 clean ABI 形态，记录同批次 C++ 对比结果，作为之后判断回归的哨兵。
2. **runtime EH ABI**：集中定义 `cy_throw`、`cy_rethrow`、`cy_begin_catch`、`cy_end_catch`、caught field reader、type id / typeinfo 和 payload ownership，不让 MIR 或 codegen 直接猜 runtime 布局。
3. **MIR EH model**：让 `invoke`、landingpad、catch dispatch、cleanup、throw、rethrow、resume 成为 MIR 一等结构，codegen 只消费这些结构生成 LLVM EH IR。
4. **EH-aware call lowering**：所有可能抛异常的 direct call、method call、constructor call、protocol call 都经过统一 helper；active EH region 内生成 `invoke`，普通热路径保持干净 `call`。
5. **语言语义迁移**：逐步迁移 `raise`、`except ... as e`、bare rethrow、`raise e`、用户异常 payload、`try/finally`、constructor failure cleanup、iterator / sequence / variant / vref / callable 等边界。
6. **旧 ABI 删除**：当前显式 `ExceptionState*` ABI 只能作为迁移期兼容边界；当语言语义和高级边界迁移完成后，删除默认 hidden 参数注入和调用后 flag dispatch。

最终交付不是“某些函数刚好没有异常参数”，而是一套可维护的异常底层机制：正常路径不为异常付费，异常路径仍保持 Cy 的用户语义、对象生命周期和 cleanup 规则。

## 快速实施索引

这项工作应按“先收口旧机制，再建立新 ABI，再扩大语义覆盖”的顺序推进。下面的表用于真正修改代码时快速定位模块和退出条件。

| 阶段 | 核心问题 | 主要修改位置 | 阶段退出条件 |
| --- | --- | --- | --- |
| A0 基线 | 先确认性能瓶颈来自异常 ABI，而不是 primitive call | `tests/integration/test_optimization_cli.py`、`records.md`、`fibonacci.cy` | Fibonacci 热函数 IR 为 `define i64 @fibonacci(i64 %n)`，函数体无 `__cy_legacy_exc_state` / `call_exc_flag` / primitive residual call；Darwin 原生汇编中 `_fibonacci` 递归边保持 direct call |
| A1 旧 ABI 收口 | 当前 `ExceptionState*` 注入和 flag check 分散，迁移风险高 | `cyc/mir/exception_abi.py`、`cyc/mir/functions.py`、`cyc/mir/expression_calls.py`、`cyc/mir/call_attr.py` | `rg "__cy_legacy_exc_state|call_exc_flag|ExceptionState" cyc` 的结果都能归类为集中入口、兼容边界或待迁移点 |
| A2 Runtime EH ABI | MIR/codegen 不能直接猜 C++ carrier 和 payload 布局 | `cyc/eh_abi.py`、`cyc/codegen/eh.py`、`support/eh.cpp` | `cy_throw` / `cy_rethrow` / `cy_begin_catch` / `cy_end_catch` / caught field reader ABI 固定，并有 object/executable link 测试 |
| A3 MIR EH 模型 | 异常控制流不能继续藏在普通 call 和 flag check 中 | `cyc/mir/eh.py`、`cyc/mir/ir.py`、`cyc/mir/exceptions.py`、`cyc/codegen/functions.py` | MIR 可一等表达 `invoke`、landingpad、catch dispatch、cleanup、throw、rethrow、resume；无 EH 函数不生成 EH 噪音 |
| A4 调用点统一 | 任何手写 `Opcode.CALL` 都可能绕过 handler / cleanup | `cyc/mir/expression_calls.py`、`cyc/mir/constructors.py`、`cyc/mir/class_assign.py`、`cyc/mir/sequence_loops.py`、`cyc/mir/variants.py` | active EH region 内可抛调用生成 `invoke`；普通热路径保持干净 `call` |
| A5 核心异常语义 | `raise`、catch binding、rethrow 必须走同一 runtime unwinder ABI | `cyc/mir/exceptions.py`、`cyc/mir/control_flow.py`、`cyc/mir/lifetimes.py` | 内建异常、用户异常 payload、`except ... as e`、bare `raise`、`raise e` 通过真实 unwinder 测试 |
| A6 `finally` / cleanup | `finally` 同时参与 normal、return、break/continue、unwind、override | `cyc/mir/exceptions.py`、`cyc/mir/control_flow.py`、`cyc/mir/cleanup.py` | 当前阶段先覆盖基础 normal / return / unwind cleanup 和已实现 override 纵切；未迁移组合必须显式回退 legacy shim 或 unsupported boundary，并写清删除条件 |
| A7 高级边界 | iterator、callable、vref、variant、module lifecycle 涉及动态 ABI / ownership | `cyc/mir/iterator_loops.py`、`cyc/mir/sequence_loops.py`、`cyc/mir/variants.py`、callable/vref/module lifecycle 相关模块 | 当前阶段只迁移影响主线热路径的顶层 clean storage / direct dynamic call；深层嵌套 storage 和复杂 ownership 先作为可搜索边界；析构函数已打开 direct raise、body 不越过受限边界的 direct 普通 helper / owner `@staticmethod` helper / 普通 helper 中嵌套的静态可解析 `@staticmethod` 调用 / 语法上的 `self.method()` / 显式 `ref(self)` receiver method / 显式 `cref(self)` receiver 调用 `@const` method / 受支持 self-method helper body 内的显式 `ref(self)` 或 `cref(self)` receiver method / 受支持 self-method helper body 内显式 `cref(self)` receiver 调用 `@const` method / 字段链上的 `self.field.method()` / 受支持 self-method helper body 内的 `self.field.method()` / 当前析构或受支持 helper body 中刚由静态 no-unwind/trivial constructor 构造出的本地 concrete receiver `local.method()`、`local.field.method()`、无 cleanup 风险字段值 alias `field_alias = local.field; field_alias.method()` 和简单名称 alias chain 异常传播，以及静态 no-unwind 且递归字段图无 cleanup 风险的 constructor；递归/普通 self value alias/未证明 receiver 实例 method、throwing constructor、cleanup-owning construction、cleanup-owning 字段值 alias、递归 class storage construction、runtime callable/vref 等边界仍由语义层集中策略拒绝 |
| A8 删除旧默认路径 | 长期双 ABI 会制造维护债 | `cyc/mir/exception_abi.py`、函数签名和 call lowering 入口、相关文档 | 普通 function / method / constructor 默认不再注入 hidden `ExceptionState*`，旧 ABI 只作为明确兼容 shim |

优先级上，A0-A3 是基础设施，A4-A5 是必须先闭环的用户语义主线，A6 只取基础 cleanup / finally 纵切，A7 只取顶层 clean dynamic-dispatch 纵切，A8 是收尾。任何阶段都不能只看 benchmark；必须同时看异常语义、IR 形态、资源清理和混合 ABI 边界。

当前执行口径：主线先闭合，细节后收口。普通函数和常见调用 / 异常路径已经不应再因为某个未迁移边角回退到旧 hidden-state ABI；未覆盖组合应明确报 unsupported boundary，或进入可搜索库存。后续优先级如下：

- **第一优先级**：会影响普通用户热路径或 release gate 的回归，例如重新出现 `%__cy_legacy_exc_state`、`call_exc_flag`、inline primitive residual call，或基础 `raise` / `try/except` / direct call 语义失败。
- **第二优先级**：单个可证明的 M 档边界，例如一个 payload alias/ref escape 形态、一个 container/vref/callable metadata 投影缺口、一个 constructor/cleanup failure 纵切。一次可以合并多个同类文件修改，再集中跑测试。
- **第三优先级**：完整语义子系统，例如 destructor unwind policy、payload ownership transfer、完整 recursive storage ABI 原生消费。这些需要先定语义和验收矩阵，不应在小修中顺手展开。

当前 A6 纵切已用 executable 回归锁住双层 unwind finally 的用户异常 payload 传播：内层和外层 `finally` 都执行后，原 `MyError` payload 可继续传播到 caller handler，且相关 IR 不回退旧 explicit-state ABI。cleanup body 中的已知 no-unwind runtime mutation 也可进入 zero-cost path，例如 `ref[list[int64]]` 上的 `log().append(...)`、`ref[set[int64]]` 上的 `seen().add(...)` 和 `ref[dict[int64, int64]]` 上的 `mapping().remove(...)`；支持性扫描会把它们视为 no-unwind runtime methods，而不是 dynamic exception ABI calls。return-through-finally 的异常路径也已补齐 try scope cleanup：`try` 中先构造带 `__del__` 的本地 class value，再执行 `return fail()` 时，如果 return 表达式 unwind，landing 会先执行 `finally`，再清理 try scope 中新增的 class local，随后继续传播异常；同函数外层 handler 场景只清理当前 try scope，不清理外层 still-live locals。同类 loop-exit-through-finally 也已覆盖：`try` 中构造本地 class value 后 `break` / `continue`，会保持 clean zero-cost ABI，并在跳出/继续前同时执行 `finally` 与 try scope class cleanup。当前进一步把 no-unwind 默认 class construction 和 return-cleanup / loop-exit-cleanup 的 statement call gate 对齐，`try` 中声明 `list[Item]`、`dict[int64, Item]`、`list[list[Item]]`、`tuple[list[Item]]` 这类 owned container local 后再 `return fail()`、`break` 或 `continue`，也不再因为 container literal 内的 `Item()` 或变量声明含调用而回退 hidden `ExceptionState*`；异常边和 loop-exit 边都会执行 `finally` 并释放 try scope owned container。嵌套 `try/finally` 中的同类 owned local 也已固化：内层 `try` 创建 owned list 后通过 direct unwind、return-expression unwind 或 `break` 离开时，会依次执行内层 finally、外层 finally 和 inner try-scope cleanup，相关函数仍保持 clean personality signature。finally override 也覆盖了同类 cleanup：`finally return`、`finally raise`、`finally break` 覆盖旧异常时，会先执行 finally body 并清理 try-scope owned local，不生成 hidden state。

当前补充：exception support scanner 的 clean callable context 已继续收口。`_stmt_calls_explicit_exception_abi_function()`、dynamic exception ABI scanner、catch-body raise/var-decl scanner、try-body thrown-name scanner，以及 `finally` return / loop-exit / cleanup support scanner 会统一携带 clean callable、list/dict/set/tuple storage、list/set/tuple/dict-view iterator storage 和 legacy callable boundary context；否则同一 clean callable storage 在普通 `try/except` 可通过、进入 `finally` 或 catch new-exception 路径却误判为 explicit ABI 的问题会回流。compiler/runtime gate 已新增 `exception_scanner_clean_context_is_complete` source audit，禁止这些 scanner 调用漏掉 set iterator 或 legacy boundary context。

补充：`finally continue` 覆盖旧异常时的 try-scope owned local cleanup 已纳入同一 A6 override 回归；`finally return`、`finally raise`、`finally break`、`finally continue` 四条代表路径都保持 clean personality signature。

补充：`set[Item]` 这类元素析构委托给 runtime destructor callback 的 owned container local，也已纳入 A6 `try/finally` cleanup 回归。代表路径覆盖 return-expression unwind、loop break 和 `finally return` override，均不回退 hidden state。

当前 A1/A8 的收口有可执行审计：`python tools/audit_exception_abi_residuals.py` 扫描 compiler source 中剩余 explicit ABI 字符串。当前 compiler source residual total 为 0；mixed bridge、exception lowering、state ops、iterator、codegen、诊断边界、legacy mode policy 和中心物理 ABI 名称均不再留下 source residual。核心 ABI 文件的旧模型注释、非结构性错误文案、函数 lowering 中的旧 state slot 布局、旧 `uses_exception_abi` metadata 命名、explicit fallback mode 选择、legacy runtime state type 名称，以及 state ops / bridge / lowering 的具体旧 state 类型标注都已经从审计面移出。对应单测为 `tests.unit.test_exception_abi_residual_audit`。如果后续新增命中没有分类，应该优先迁移或补明确定义的边界，而不是默认放行；需要逐行审查现有 compiler source residual 时，可加 `--list-residuals` 输出分类原因、文件、行列、token 和源码行，默认输出仍保持分类摘要。该工具也支持 `--cy-file <path>`，用于对具体 Cy 文件输出 MIR exception ABI mode inventory，并编译 O0 LLVM IR 统计 `__cy_legacy_exc_state` / `call_exc_flag` / legacy callable bridge marker；IR marker 会按 LLVM `define` 函数归属输出。单文件编译或类型检查失败时，工具会输出结构化 Cy source error summary 并返回非零，避免迁移排查时被 Python traceback 淹没。函数仍回退 serialized mode `"explicit_state"` 时，MIR 会记录 `explicit_exception_abi_reason`，审计输出会显示 `reason=...`；该 reason 现在优先报告结构性迁移边界，例如 module lifecycle、runtime vref、captured storage、decorator、varargs/kwargs、unsupported param/return type、catch binding payload safety、body/dynamic boundary，真实 legacy callable storage target 也只作为库存和 unsupported 边界暴露，不再允许生成旧 hidden-state fallback。其中 `unsupported_catch_binding_payload_access` 专门表示 catch binding 可能包含多个或未知用户异常 payload，但 catch body 对 `payload` 做了未证明安全的内容访问。直接 `e.payload`、直接 record-view alias 的 `copy.payload`，以及字面量容器索引后立即读取的 `items[1].payload` 这三类 `unsafe_cast` 视图已迁入 clean zero-cost 路径；未保护 helper 参数传播、helper cast 类型与外层 guard 不匹配或更复杂传播后的 payload 内容访问会报 unsupported diagnostic，不再生成 legacy explicit-state ABI。audit summary 还会输出 `legacy_exception_abi_boundary_policy.allowed_reasons`，总门禁要求它精确等于 `[]`，防止任何 unsupported reason 被重新放宽成旧 ABI fallback。批量样本审计使用 `--cy-glob '<pattern>' --keep-going`，会继续扫描可编译文件并汇总 `explicit_files`、`marker_files`、`error_files` 和 `legacy_callable_storage_targets`；若发现 legacy 函数、marker 或 legacy callable storage target，批量输出还会聚合 `Explicit-state fallback reasons`、`Legacy marker counts` 和 `Legacy callable storage targets`，用于判断 A8 剩余工作集中在哪些边界。当前根目录 `*.cy`、`builtins/*.cy`、`examples/*.cy`、`examples/overload_model/*.cy` 和 `web/examples/**/*.cy` 共 84 个文件均为 clean，并由 `tests.integration.test_exception_abi_audit_integration` 固化；同一集成测试还包含一个临时双文件 import 程序，要求依赖函数和入口函数同时保持 clean exception ABI，并在 O3 后不残留 inline primitive call / invoke / symbol reference。后续估算剩余 exception ABI 工作量时，应优先看真实 `"explicit_state"` 函数清单、`reason=...` 分类、legacy callable storage target 库存和函数级 IR marker 残留，再决定迁移哪个边界。

当前补充：`unsupported_user_exception_payload_ref_escape` 专门表示 `except MyError as e` 绑定得到的 typed payload ref 被 `return`、alias return、通过本地 list/dict/tuple literal 或 local mutation 容器取回后 return、经由容器 alias / 索引结果 alias 二跳、经由未证明只读的 helper call 参数传播、经由 helper call 结果保存后逃逸、经由返回 `list[ref[MyError]]` / `tuple[...]` / `dict[...]` / `variant[...]` 等含 ref 容器的 helper call、写入 persistent object field、写入 global name / global container，或通过 global list/dict/set mutation 写出 handler 生命周期。typed payload ref 目前允许以 positional 或 keyword 参数传给静态可证明只读的普通函数、method、`@staticmethod`，以及一层受控只读 helper 链；target 是同一 payload class、带 `@const` 装饰且方法体通过 read-only scanner 的 receiver method，例如 `e.size()`，也可保持 clean ABI。本地 `list[ref[MyError]]` / `dict[..., ref[MyError]]` / 本地对象字段等 borrowed-ref 临时容器可在同一 handler 内 append / subscript-assign / field-assign / 取回读取；受控的 nested 本地对象字段读取也可继续作为 payload-ref container alias，例如 `box.holder = holder; local_holder = box.holder; x = local_holder.item`。若只作为 `len(...)` 参数读取大小也可保持 clean ABI。若该容器在当前语句之前是 global / object field 等 persistent storage 的本地 alias，例如 `xs = saved_items`、`ys = xs` 或 `xs = saved_holder.items`，再写入 borrowed ref 仍会被拒绝；别名分析按语句顺序生效，后续重绑定不会污染此前已经完成的本地容器暂存。本地对象字段暂存会把对象本身标为 payload-ref container alias，字段读取结果也继续按 payload-ref container alias 传播，因此 `return holder`、`return box.holder`、把 holder 传给逃逸 helper 或写入 persistent storage 仍会被拒绝。catch body、只读 helper 和 `@const` receiver method 都不能写 persistent storage，不能转传给未知/不安全 helper，不能通过 borrowed ref 或其 alias 写字段，不能通过本地容器元素修改 payload object，非 `@const` method 或 `@const` 但方法体实际修改 / 释放 / 逃逸 borrowed payload 的 receiver call 仍会被拒绝，`@const` receiver method 中的 `return self`、`return ref(self)`、`return cref(self)` 或 `return [ref(self)]` 也会被拒绝，通过 `return helper(ref(self))` / `return helper(cref(self))` 或普通 keyword `return helper(x=ref(self))` 间接返回 borrowed ref 或含 ref 容器同样会被拒绝，`*args` / `**kwargs` unpack 携带 borrowed ref 目前整体保守拒绝，不能对 borrowed ref / alias / 容器元素执行 `del`，也不能直接或通过 alias / 本地容器 `raise` 该 borrowed ref。只读 helper 允许受限的直接 borrowed-ref alias 返回，但 caller 端必须立即解引用并只读使用，例如 `keep_ref(e)().code`；保存该返回值、返回该返回值或把它装进容器仍属于逃逸。该类问题优先按 payload ownership / borrowed-ref 生命周期边界处理，不应退回旧 explicit-state ABI 或被归入普通 dynamic dispatch。只读 helper 的规则更严格：含 borrowed ref 的容器参数也不能被写入，且普通只读 helper 不能返回含 borrowed ref 的容器，因为 helper 边界目前不承诺容器 alias ownership、unpack 参数映射或生命周期延长。

当前补充：`user_exception_payload_escape_guard` 的 combined schema 已加入动态兜底。除了显式要求 persistent storage、helper 参数、read-only helper、keyword helper、receiver method、record-view container、local container mutation、local object field alias、alias group、recursive return type 和 function-level gate 外，schema 还会遍历 summary 中实际出现的全部 payload checks 并要求为 true。后续新增 payload ownership / ref escape 子检查时，不会因为 required list 漏维护而被总门禁放过。

维护规则：MIR 层不再保留独立的 `uses_explicit_exception_state_abi` metadata 字段，旧 hidden-state ABI 也不再有授权字段或 helper 可以由 lowering 自动启用。旧 HIR fallback policy helper `hir_function_allows_explicit_exception_state_abi()` / `hir_method_allows_explicit_exception_state_abi()` / `hir_function_uses_explicit_exception_abi_for_mode()` 已删除；尚未迁移边界只能作为 unsupported / inventory reason 被诊断，不能重新授权 hidden-state ABI。若 audit / profiler 判断“函数是否实际使用旧 hidden-state ABI”，只能根据 MIR 参数里是否真的存在 `%__cy_legacy_exc_state`。旧名 `uses_exception_abi` 只保留在 residual audit token 中，用来防止不明确的旧字段名回流。

旧 hidden state 参数追加不再有 bridge-scoped helper：`append_exception_state_args()` public helper、generic direct/static 参数 helper，以及 `ExceptionBridgeLoweringMixin._append_legacy_exception_state_arg()` 均已删除。普通 direct call、zero-cost runtime callable call 和 iterator protocol lowering 不应直接拼接旧 state 参数；explicit-state caller 内部 runtime callable value 的最后局部分支也已关闭，非 clean runtime callable value 会直接报 unsupported runtime callable value without clean callable ABI，而不是追加当前 `_exc_state`。旧 hidden 参数名常量 `EXC_STATE_PARAM` 也已删除；审计 / profiler 若要识别真实残留，只能检查实际 MIR 参数名 `%__cy_legacy_exc_state`，不能通过公共常量重新授权生成 hidden 参数。`tests.unit.test_exception_abi_residual_audit` 和 removed-API banned set 会防止这些 helper 或常量回流。

raw-buffer hash/equality callback 的本地 explicit-state bridge 也已删除。class key / set element 的 `__hash__` 与 `__eq__` callback wrapper 不再分配 `hash_cb_exc_state`，也不再在 callback 返回后检查 legacy flag；wrapper 只调用 clean zero-cost method。若实际 method 仍是 legacy explicit-state signature，codegen 会直接报 unsupported boundary，而不是在 callback 中临时恢复旧 ABI。

旧 explicit-state 类型 helper 继续收口：`_llvm_direct_function_type()` 已删除，避免无调用者的 direct function pointer helper 继续表达“默认追加 hidden exception-state 参数”的 ABI；`exception_state_slot()` 也已删除，旧 state slot 访问只保留在仍有明确用途的 descriptor / shim 入口中。当前进一步删除 public `exception_state_field()` / `exception_state_field_index()` / `exception_state_field_type()` accessor；`EXCEPTION_STATE_FIELDS` 和 `LegacyExplicitStateSlots` 也已从 `exception_abi.py` 删除，旧 `LegacyExplicitState` struct layout 只在 codegen legacy callable type helper 内部用私有字面 layout 表达。`exception_state_param_type()` / `exception_state_value_type()` 和 `EXCEPTION_STATE_TYPE_NAME` 也已从 `exception_abi.py` 公共面删除；残留 legacy callable layout 如需构造旧 state 参数类型，只能在 codegen legacy callable type helper 内部私有表达。except binding 的 public state-view helper `except_binding_state()` / `except_binding_state_slot()` 也已删除，生产代码只保留 `except_binding_object_slots()` 这个 object-slot 入口。当前进一步把 setter 从 `set_except_binding_state()` 收口为 `set_except_binding_object_slots()`，并删除 `ExceptionBindingStateSlots` 中间结构；catch binding metadata 直接保存 `ExceptionObjectSlots`，不再暴露或复制一层旧 state-view。callable codegen 中原本泛化的 `_llvm_function_type()` / `_llvm_callable_type()` 也已改名为 `_llvm_legacy_callable_function_type()` / `_llvm_legacy_callable_type()`，让残留 legacy callable layout 必须显式命名；旧泛化 helper 名进入 removed-symbol 门禁。audit 和 combined gate 会把这些名称作为 removed API / internal symbol 检查。

函数入口的本地 explicit state fallback 也已关闭。`_setup_function_exception_state()` 不再为未知 lowering mode 分配 `entry_exc_state`；函数必须是 clean `ZERO_COST`，或明确进入 legacy hidden-state ABI，否则 lowering 直接失败。旧 iterator-local state path 已删除；旧 ABI 库存只能从真实 legacy boundary 或明确 shim 继续推进，不能通过隐式 entry state 悄悄复活。

当前补充：`LEGACY_STATE` mode 已不再启用 hidden-state ABI。`_setup_function_exception_state()` 遇到 `LEGACY_STATE` 会直接报错；`MirFunction.allow_legacy_exception_state_shim`、`_hidden_exception_param_vars()`、`HiddenLegacyExplicitStateParam` 和 authorized shim 查询 helper 已删除并进入防回流门禁。这样旧 enum 只表示 disabled legacy inventory 或 unsupported boundary，不能作为普通函数误入旧 ABI 的入口。audit 的 MIR inventory 会把没有 `%__cy_legacy_exc_state` 参数的 explicit mode 标成 `legacy-shim-disabled`，把手工 MIR 中真实残留的 hidden 参数标成 `hidden-state-param`。

旧 explicit-state 调用后 flag dispatch helper `_emit_explicit_exception_state_check_after_call()` 已删除，并由 residual audit / combined gate 防止回流。旧名 `_emit_exception_check_after_call()` 过于接近通用 zero-cost EH 语义，也已禁止回流。

MIR metadata 查询也应保持 policy/context scoped。旧 public helper `uses_explicit_exception_state_abi()`、context 内部 setter `_set_explicit_exception_state_abi_marker()` 和 `MirFunction.uses_explicit_exception_state_abi` 字段已删除；当前函数级的旧 ABI 反向 helper `_current_function_uses_explicit_exception_state_abi()` 也已退役。普通 call、variant、iterator 和 sequence lowering 不直接读取或写 marker，也不再用“不是 explicit ABI”来推导 clean 能力；需要判断 clean 主线时使用 `_current_function_uses_zero_cost_exception_abi()` 或 `_current_function_can_use_clean_dynamic_dispatch()`。函数签名 setup 不再调用 authorized legacy shim helper，也不会追加 hidden exception-state 参数。

旧 call-site legacy exception ABI 策略入口 `ExceptionAbiContextMixin._call_site_uses_legacy_exception_abi()` 已删除。legacy callable storage target name 只作为 inventory / unsupported diagnostic 边界保留，不再授权 call lowering 拼接旧 hidden-state 参数。普通 unsupported direct callee 即使 HIR fallback metadata 或 legacy callable target inventory 命中，也不能通过 call-site helper 自动桥接，而应由 support scanner / unsupported boundary 拒绝。具体 call / iterator / variant lowering 不再重新定义这条策略；`tests.unit.test_exception_abi_residual_audit` 会锁住该 helper 不可回流。

函数是否是未迁移 exception ABI 边界的策略入口归属 `ExceptionAbiContextMixin._function_is_unsupported_exception_abi_boundary()`。`exceptions.py` 和 `functions.py` 可以调用该 helper 判断 unsupported boundary，但不再各自包一层重复定义；这个入口服务支持性分析和 unsupported 诊断，不决定 call-site 是否拼接旧 hidden-state 参数。真实 legacy callable storage target 由 `_is_legacy_callable_storage_target()` / `_is_legacy_callable_storage_target_name()` 表示，只保留当前尚未完全迁移的 callable storage shim 库存和 unsupported 诊断，不再作为 generic fallback 判断。

iterator protocol lowering 的 legacy iterator-local state 主线已删除。`iterator_exceptions.py` 与 `_alloc_iterator_exception_state()` 不再作为 lowering 输出存在；`iterator_loops.py` 中的 `__next__` 只能走 zero-cost iterator 专用 EH layout，`StopIteration` 分流到 loop merge，其它异常进入当前 EH region 或继续 `resume`。若当前路径不能使用 zero-cost iterator EH layout，会在 lowering 阶段作为 unsupported legacy iterator protocol boundary 拒绝，不再分配 iterator-local state 或复制到外层 legacy state。

当前补充：`__iter__` / `__next__` helper 的 unsupported boundary 已前移到 iterator lowering 层本身。`_lower_iterator_object()` 和 `_lower_iterator_loop()` 在发出调用前会先检查 `_function_is_unsupported_exception_abi_boundary()`；命中时直接诊断为 unsupported zero-cost iterator protocol boundary。这防止 support scanner 漏判后重新落入裸 call 分支；legacy iterator-local state 分支已删除。

mixed ABI bridge 文件已删除。旧 clean carrier 写回 explicit state、zero-cost caller 调 legacy direct/static callee、runtime callable legacy value bridge，以及 explicit caller 调 clean callee 的专用 mixed bridge 都不再作为可复用入口存在；旧 state layout 继续集中在 state ops，`expression_calls.py` 也不再为 explicit-state caller 的非 clean runtime callable value 追加当前 `_exc_state`。

`exceptions.py` 中的默认 try/except/finally lowering 已关闭 legacy explicit-state try generator。`_lower_try()` 若不能证明当前形态支持 zero-cost lowering，会报告 unsupported zero-cost boundary；不再分配本地 try-level explicit state、生成 flag dispatch，再把当前函数悄悄带回旧 hidden-state ABI。旧 helper `_lower_explicit_state_try()` 以及后续残留的旧 flag-dispatch `_emit_except_dispatch()` / `_bind_except_as_name()` / `_bind_user_exception_as_name()` / `_bind_exception_record_as_name()` 已删除，并加入 residual audit / combined gate 的禁止回流清单。旧 hidden-state 参数槽绑定和直接 type/message 读取 helper `_bind_exception_state_param_slots()` / `_bind_exception_state_field_slots()` / `_load_exception_state_type_id()` / `_load_exception_state_message()` / `_exception_state_payload_class_name()` 也已删除；剩余 state ops 只保留仍被明确库存路径或 zero-cost cleanup 复用的 object slot、flag、payload、copy/store helper。剩余旧 state layout 访问只允许出现在明确库存路径，并集中在 `exception_state_ops.py`；`exceptions.py` 侧保留语言控制流、payload cleanup 和 unsupported boundary 诊断。

## 文档边界与使用方式

本文档是 zero-cost exception ABI 迁移的专题计划。`todos.md` 只保留待办摘要和本文链接；`docs/compiler-runtime-optimization-plan.md` 只保留 compiler/runtime 性能优化总览；本文件负责记录异常 ABI 迁移的技术原因、目标模型、修改路径、风险和验收标准。

后续实施时按以下规则维护：

- 每次扩大 zero-cost EH 覆盖面，先确认对应阶段和边界，再修改代码。
- 若某个路径暂时回退到旧显式 ABI，必须在本文档或相关代码注释中写明回退原因。
- 每次落地新的异常 ABI 切片，需要同步更新本文档的当前状态、`records.md` 的验证记录，以及必要时更新 `docs/compiler-runtime-optimization-plan.md` 的总览。
- 能触发真实 unwinder 的行为优先用 object/executable link 测试验证；JIT 只作为辅助，不作为最终验收。

## 参考文档与代码入口

- `todos.md`：待办事项来源。
- `docs/grammar.md`：异常、`try/except/finally`、`raise`、函数调用、对象生命周期、class value cleanup 的用户语义。
- `docs/compiler-pipeline.md`：HIR、MIR、LLVM codegen 的流水线。
- `docs/mir.md`：MIR 指令、terminator、block 和异常控制流的设计位置。
- `docs/architecture.md`：compiler/runtime/support 的整体边界。
- `docs/compiler-runtime-optimization-plan.md`：两个性能 TODO 的总览。
- `docs/clean-dynamic-dispatch-abi-plan.md`：callable / vref dynamic dispatch 的 clean ABI 子计划。
- `cyc/mir/exception_abi.py`：当前异常 ABI 判断入口。
- `cyc/mir/functions.py`：函数签名、hidden 参数、函数 lowering。
- `cyc/mir/expression_calls.py`：普通 call、method call、callable call lowering。
- `cyc/mir/exceptions.py`：`raise`、`try/except/finally` lowering。
- `cyc/mir/cleanup.py`、`cyc/mir/lifetimes.py`：异常路径和作用域退出时的资源清理。
- `cyc/mir/iterator_loops.py`、`cyc/mir/sequence_loops.py`、`cyc/mir/variants.py`：容易残留旧 ABI 的高级路径。
- `cyc/codegen/eh.py`、`cyc/eh_abi.py`、`support/eh.cpp`：zero-cost EH 的 codegen/runtime 边界。
- `tests/unit/test_codegen_eh.py`、`tests/unit/test_mir_eh.py`、`tests/unit/test_exception_abi.py`：EH 单元测试。
- `tests/integration/test_exception_integration.py`：异常语义集成测试。

## 前因

Cy 当前异常机制的核心是显式状态传播：可能抛异常的函数会额外接收 hidden `ExceptionState*` 参数；调用者在调用后读取异常 flag，再决定继续执行、进入 handler，或继续向上传播。

这个模型早期实现成本低，也方便先把 `try/except/finally`、内建异常、用户异常和 cleanup 跑通。但它有一个根本性能问题：**正常路径也在为异常付费**。只要函数理论上可能抛异常，即使实际没有异常发生，每次调用也要传递异常状态并检查 flag。

Fibonacci 递归基准暴露了这个问题：

```text
Cy -O3 with explicit exception ABI:        about 0.106s
Cy -O3 with exception ABI temporarily off: about 0.073s
C++ -O2 reference:                         about 0.086s
```

这个实验说明：

- `_add_int64_int64` / `_sub_int64_int64` 这类 primitive call 已经不是主要瓶颈。
- 真正拖慢热路径的是函数 ABI 被异常传播污染。
- 当前每次递归调用都要携带 hidden exception state，并在调用后检查 flag。
- 这种成本和实际是否抛异常无关。

因此，继续靠局部 peephole 或 no-throw 特判绕不开问题。要解决热路径性能，需要迁移异常底层机制。

## 后果

如果继续保留显式 `ExceptionState*` ABI：

- 递归、小函数调用、method dispatch、constructor、container access、iterator 等路径都会持续付费。
- 任何“可能抛异常”的函数签名都会长期携带 hidden 参数。
- 调用后 flag check 会扩大控制流，削弱 LLVM 优化效果。
- primitive builtin 即使全部 inline，函数调用密集代码仍会被异常 ABI 拖住。
- `try/except/finally`、cleanup、vref、callable、variant、iterator 会继续围绕旧 ABI 扩散实现细节。
- 后续想清理旧机制时，迁移面会越来越大。

## 目标

迁移到类似 C++ 的 zero-cost exception 模型：

- 普通函数和 method 的默认 ABI 不再包含 hidden `ExceptionState*`。
- 普通调用点不再生成调用后异常 flag check。
- 正常路径使用干净 `call`。
- 当前函数需要处理异常或 cleanup 时，可能 unwind 的调用使用 LLVM `invoke`。
- `raise` 通过 runtime throw 进入平台 unwinder。
- `try/except/finally` 在 MIR 中显式表达为 EH region、landingpad、catch dispatch、cleanup 和 `resume`。
- cleanup、析构、`finally` 能在异常展开路径上执行。
- `except T as err` 能拿到类型正确的异常对象或 payload。
- bare `raise` 能重新抛出当前 active exception。
- macOS/Linux 优先采用 Itanium-style ABI；Windows SEH 后续单独规划。
- O1+ 热路径 IR 中不应出现 `__cy_legacy_exc_state`、`ExceptionState`、`call_exc_flag`。

## 非目标

- 不用 no-throw 静态分析作为主要方案。no-throw 以后可以是优化，但不能是异常正确性的前提。
- 不用 Fibonacci 特判或临时禁用异常 ABI 作为最终机制。
- 不为了性能牺牲 `try/except/finally` 语义。
- 不在第一阶段实现完整 traceback。
- 不在第一阶段覆盖 Windows SEH。
- 不一次性解决析构函数抛异常的全部语义；可以先限制析构期间抛异常为 abort 或编译错误。
- 不让旧显式 ABI、新 zero-cost ABI、临时 fast path 三套机制长期并存。

## 当前状态

仓库已经有部分迁移基础，后续实现应在这些入口上继续收敛：

- `DEFAULT_EXCEPTION_LOWERING_MODE` 已改为 `ZERO_COST`。普通函数/方法的 lowering mode 现在固定选择 zero-cost；对尚未迁移的复杂边界，metadata 配置阶段记录 `explicit_exception_abi_reason` 并直接诊断为 unsupported zero-cost exception boundary，不再先显式返回 `LEGACY_STATE`。internal module lifecycle 也不再返回 `LEGACY_STATE` inventory：`__cy_module_init` / `__cy_module_fini` 不能通过 zero-cost lifecycle gate 时直接诊断为 `module_lifecycle_boundary`。`LEGACY_STATE` 的 serialized mode value 仍是 `"explicit_state"`，但只保留给明确 legacy shim 数据结构，使旧 ABI 成为可搜索、可删除的库存，而不是普通函数或 lifecycle 的 fallback 前提。zero-cost 支持性判定已经从整模块开关推进到函数级，避免无关泛型 class 或复杂 module declaration 污染普通 hot function；module lifecycle / init / fini 仍独立保守，但 generic class template、type alias 和 namespace-import module 这类无当前模块运行时 lifecycle 的编译期声明会被跳过，不再作为 clean lifecycle 的阻塞项；未知 module declaration 不再静默进入 clean lifecycle，而是保守作为 unsupported boundary。module-level `@interface` function 是普通有函数体的 closed ABI module function 时，也可通过 decorator gate 进入 zero-cost fast path，不再因为 `@interface` marker 被拉回 hidden `ExceptionState*`；class-level concrete `@interface` method / default implementation 同样可通过 method decorator gate，direct call 和基础 vref wrapper 调用不再因为 marker 本身回退旧 ABI。signature-only / ellipsis interface requirement 仍不是 default body，不会被 protocol default materialization 误生成函数。函数值 target 的 clean callable ABI 判定也已改为看 target 函数本身是否可 zero-cost，避免无关 module-level gate 把 `apply(fail)` 这类高阶调用拉回旧 ABI。class value storage 的支持性判定也已和 class method 集合解耦，普通 class value 参数/返回只看字段、继承、析构等 storage 约束，复杂 sibling method 自己保留 legacy shim；继承只含 interface-only base 的 class value 不再因名义基类本身回退旧 ABI，因为这类 base 不贡献 storage layout；普通带存储基类的 class value 返回/参数和简单 module-global lifecycle 也已有 clean ABI 回归锁住。module lifecycle 不再扫描无关 sibling method，只有实际 initializer / constructor / assign / destructor 调用链仍参与安全性检查。顶层 callable 字段 clean storage 也只依赖当前 class value storage layout，不再要求整模块或整个 class method 集合都 clean；direct method owner gate 不再因为 owner class 存在未触碰的 nested callable/vref-bearing 字段而污染该 method，方法自身签名、body dynamic call、return/storage 使用仍由函数级 scanner 判定。
- MIR function metadata 已同步收缩到同一模型：普通 function / method lowering 不再写 `uses_explicit_exception_state_abi` marker，`MirFunction` 上的该字段也已删除。MIR 层只以 `exception_lowering_mode == LEGACY_STATE` 表示旧 hidden-state ABI inventory；真实 hidden-state ABI 不再有授权字段可自动生成，只有实际 MIR 参数中残留 `%__cy_legacy_exc_state` 时才会被 audit / profiler 识别为 `hidden-state-param`。zero-cost function / method 即使源码层可能抛异常，也不再保留旧 ABI marker。
- A8 call graph closure 已收口：legacy explicit caller 不再因为 direct/static zero-cost callee 可能 unwind 而把 callee 吸收到旧的 exception ABI function set；当前唯一集合是 `_legacy_callable_storage_target_names`，只表示真实 legacy callable storage target。explicit caller 调 clean direct/module-qualified function、runtime callable、class method / staticmethod、constructor、class assignment helper、operator overload helper、sequence protocol helper、variant member/static helper、vref dynamic method slot、vref sequence protocol helper 和 iterator protocol helper 的 clean-to-explicit mixed bridge 已删除；这些路径改走普通 call builder、clean invoke、legacy vref slot或明确 unsupported boundary。zero-cost iterator `__next__` 仍保留 StopIteration 专用分流；sidecar-only dispatch 和缺少精确 ABI metadata 的路径仍按各自边界推进。
- 当前更新：zero-cost caller 到 legacy explicit direct callee 的 local bridge 已关闭。direct call、module attr call、staticmethod / instance method call、operator overload call、sequence protocol direct call、variant member/static method call、constructor call 和 class assignment helper 若目标仍是 legacy explicit ABI，不再由 clean caller 分配局部 `ExceptionState` bridge 放行，而是通过 support scanner / unsupported boundary 拒绝。剩余 explicit-state 命中应被视为 legacy inventory、iterator-local state、synthetic lifecycle 或明确 unsupported 诊断边界，不能作为普通 static helper 的迁移出口。
- explicit caller 中的 clean iterator protocol 不再通过 mixed bridge 写回 explicit / iterator-local state。非-vref iterator helper 若在 legacy iterator state 下仍是 clean may-unwind callee，会作为 unsupported boundary 报错；vref iterator 在 explicit ABI caller 下也不能回到 legacy vref slot / `exception_state` 路径，只能迁移到 clean vref ABI 或报 unsupported boundary。zero-cost iterator `__next__` 继续使用专用 EH layout：`StopIteration` 进入 loop merge，非 `StopIteration` 传播到外层 handler 或 unwinder。
- A8 代表性 mixed-call 矩阵已前移到 clean caller 主线。direct callee、runtime callable、vref dynamic call、attribute/module call、constructor/assign、sequence/operator/iterator 和 type-object static/constructor dispatch 这些路径，即使 catch-all 分支直接查看 `ExceptionRecord.payload`，也不再为了测试 mixed bridge 而强制 caller 回退 legacy ABI；对应 caller 现在应保持 clean personality signature，不含 `__cy_legacy_exc_state` / `call_exc_flag`。普通 call 使用当前 `try` 的 `zero_try_landing`，iterator `__next__` 使用 `for_iter_next_eh_*` 专用 landing 分流 `StopIteration`，type-object dispatch 使用 witness table scan 后对 clean function pointer / constructor box function 发 `invoke`。旧 clean-to-explicit mixed bridge helper 已删除，不能再作为兼容函数的默认出口。
- nested function declaration 已按“声明不是执行边界”处理：外层函数的 zero-cost 支持性判定不再递归要求每个局部函数自身 clean。局部函数只有在被调用、返回为 callable、写入 storage 或形成 captured callable 时，才通过对应表达式位置触发 clean/legacy ABI 判定；by-ref captured local helper 作为静态 direct call 时可保持 clean signature，capture 以普通 `ref[...]` 参数传入；若 by-ref captured callable value 的 target/captures 支持 zero-cost fast path，也可作为 clean callable value 返回或传参，不会反向污染返回它的 factory signature。
- local type alias、未使用 local function declaration、`pass`、`global` 和 `nonlocal` 已按 no-op declaration statement 处理：函数级 zero-cost support scanner 会跳过 local type alias / local function declaration，`ExceptionRecord` identity-flow 分析也把这些 no-op statement 视为 view-only 语句，避免 `identity(e: ExceptionRecord)` 这类 helper 仅因内部类型别名、未使用局部函数、空语句、global 或 nonlocal 声明回退 hidden exception state。实际调用、返回或存储 local function 仍由表达式边界单独判定。
- 函数级 zero-cost support scanner 已加固分支上下文隔离：当前实现使用递归 block scanner，而不是把嵌套语句拍平成一条共享上下文的 walk。线性语句只更新当前 block 的 clean callable/storage context；`if` / `match` / `while` / `for` / nested `try` 内部语句会在上下文副本中扫描，以发现 unsupported dynamic/explicit ABI；可落出的 `if` / `match` 路径按交集合并回外层。这样单个分支里的 clean 赋值不会泄漏到分支后的 outer context，同一分支内部的后续 clean callable call 又不会被误回退。普通内建 subscript 的 `resolved_func is None` 不再进入 protocol helper explicit ABI gate，避免 clean callable list/dict/tuple element call 被误判成 legacy helper 边界。
- owned runtime container fast-path closure 已使用同样的递归 block/context 模型。该 closure 负责判断本地 owned list/dict/set 等容器是否可在 zero-cost 函数中安全 cleanup；它不能比函数级 support scanner 更宽松。现在分支内部 clean callable/storage 状态不会泄漏到分支后的外层容器声明，`if` / `match` 只合并所有 fallthrough 路径的交集，`while` / `for` 的条件和 iterable 表达式也会参与 dynamic ABI 与 callee closure 检查。
- 带 `nonlocal` 的 nested helper 已收窄边界：`nonlocal` 声明本身在 `ExceptionRecord` identity/view-only 分析中视为 no-op；若该 local helper 只是静态 direct call 目标，capture 会以 `ref[...]` 参数传入，函数签名不再携带 hidden `ExceptionState*`。作为 runtime callable value 返回或写入 clean callable 参数/局部时，zero-cost-safe 的 by-ref capture 也可使用 clean callable layout；写入实际 legacy storage 或 explicit ABI callable 参数时仍使用 legacy callable layout。
- 手动 `del ref[class]` / `del ref[array[...]]` 已有显式 zero-cost support gate。`DELETE_OBJECT` / `DELETE_ARRAY` 不再靠隐式 statement fallthrough 进入 clean path；`del ref[array[Class, N]]` 已覆盖正常删除块内的元素逆序析构和 `cy_dealloc`。当前 `__del__` 可直接 `raise`，可调用静态可证明 no-unwind 的普通 helper 链，也可调用 body 不越过受限边界的普通 direct helper、owner `@staticmethod` helper、普通 helper 中嵌套的静态可解析 `@staticmethod` 调用、语法上的 `self.method()`、当前 `__del__` 或受支持 self-method helper body 内的显式 `borrowed: ref[Box] = ref(self); alias = borrowed; alias.method()`、显式 `borrowed: cref[Box] = cref(self); alias = borrowed; alias.const_method()`、字段链上的 `self.field.method()`，以及当前析构或受支持 helper/method body 中刚由静态 no-unwind/trivial constructor 构造出的本地 concrete receiver `local.method()` / `local.field.method()`；若字段值类型无 cleanup 风险，`field_alias = local.field; field_alias.method()` 也会继承该 receiver 证明；简单名称别名链 `first = local; second = first` 会继承该 receiver 证明，因此 `second.method()` 也可传播异常；静态 no-unwind 且目标 class 的递归字段图没有 cleanup 风险的 constructor 也可作为 clean call。仍拒绝 throwing constructor、cleanup-owning construction、cleanup-owning 字段值 alias、递归 class storage construction、runtime callable、vref/interface dispatch、递归 helper、ordinary self value alias、未证明 receiver 实例 method、manual `del`、`try/finally` 或未知调用。本地 constructor receiver 证明会随变量重定义清除，并在控制流合并时取交集；因此 `h = Helper(); first = h; second = first; second.fail()`、`h = Helper(); leaf = h.leaf; leaf.fail()` 和受支持 helper body 内的同类简单名称 alias / 无 cleanup 风险字段 alias 链已支持，而 `other = self; other.fail()` 和 cleanup-owning 字段值 alias 仍被拒绝。`ref(self)` / `cref(self)` 路径只记录显式 borrowed receiver 及其简单名称 alias chain；其中 `cref(self)` 仍只能调用 `@const` method，不能提升为可调用非 const 方法的 receiver，也不把普通 `other = self` 值拷贝误当作借用，因为后者会物化 class value copy 并引入额外析构 ownership。helper body guard 会继续递归检查 direct helper、owner `@staticmethod` helper、嵌套 staticmethod target、`self.method()` target、嵌套 self-method/ref-self-method/cref-self-method target、`self.field.method()` target、受限本地 constructor receiver method target 和无 cleanup 风险字段 alias receiver target，防止 helper / method 内隐藏 throwing constructor、cleanup-owning constructor、runtime callable 或 attr/vref 动态调用后绕过当前析构边界；direct `__del__` 里的 `raise MyError(...)` 和 helper body 中的 `raise MyError(...)` 都会把用户异常 payload constructor 作为 raise 语义的一部分单独允许，但参数和 constructor body 仍要通过同一 restricted-boundary scanner。无显式 `__init__` 且目标 class 无 cleanup 风险的默认 constructor 也已被 body scanner 识别为 no-unwind，避免 helper constructor 内的 trivial field construction 被误判为 throwing constructor。这个策略已集中到 `_destructor_allows_direct_raise()` 与 `_destructor_allows_exception_propagating_call()` 两个 HIR policy hook；后续扩展析构期异常传播时，应继续从这里打开语义边界，而不是在 raise/call inference 中添加分叉。class cleanup 中的 destructor call 已收束为 `_emit_class_destructor_call()`；may-unwind destructor 入口会走 `_emit_call_or_invoke()`。cleanup range 发射时会记录当前 cleanup index，may-unwind destructor 的 unwind edge 可创建只清理 `[start, index)` 剩余对象的 `remaining_cleanup_landing`；生成 cleanup landing 时也会置位 `_emitting_zero_cost_cleanup_landing`，防止 cleanup landing 内 may-unwind destructor 为同一 cleanup stack 递归创建新的 cleanup landing。active unwind cleanup 中 destructor 再抛异常按 C++ 风格 terminate，不尝试覆盖旧异常或被同一 handler捕获；compiler/runtime gate 会检查该 cleanup landing 内 destructor 是普通 `call` 而不是回到本地 handler 的 `invoke`。完整析构期异常传播语义仍未完成。基础 `try/except` 的 try body / catch body，以及 `try/finally` 的 normal、unwind、return、loop-exit 和 finally-body 扫描也复用同一 gate，unsupported `del` target 会保守回退。
- 当前补充：析构器支持性 scanner 现在会在 `if` / `while` / `for` / `match` body 结束后清除块内写过的 receiver alias proof。分支内新建并立即使用的 `ref(self)` / `cref(self)` borrowed receiver 仍允许；但若 alias 在控制流内被重新赋值，离开控制流后不会继续沿用旧 self-borrowed / local-constructor receiver 证明。
- 当前补充：`for` loop target 名称本身也会清除 receiver alias proof。HIR 中 `HirFor.target` 是字符串、`HirFor.targets` 是字符串列表，scanner 现在统一从 `_destructor_assigned_names_in_for_target()` 收集这些名字，并让 `_destructor_assigned_names_in_target()` 支持字符串 target，避免 `for h in ...` 后仍沿用循环前 `h = Helper()` 的 local-constructor receiver 证明。
- 当前补充：`match` pattern binding 也会清除 receiver alias proof。scanner 会递归收集 case / tuple subpattern / class field subpattern 的 `bind_name`，并在扫描每个 case 的 guard/body 前从该 case 的 proof snapshot 中移除这些名字；正常 type inference flow 也会在 case-local flow 中先移除同名 local-constructor / self-ref receiver proof，再推断 guard/body。这样 `h = Helper(); match (self,): case (Box as h,): h.fail()` 不会误用外层 `h` 的 receiver proof，而会作为未证明 receiver 调用被拒绝。
- 当前门禁补充：`destructor_policy` combined schema 现在也有动态兜底。显式检查 `__del__` direct raise、helper/staticmethod/self/ref/cref/local-constructor receiver、active unwind terminate policy 等代表路径之后，schema 会遍历 summary 中实际出现的所有 `checks` 和所有 IR object 字段，要求全部为 true。后续新增析构策略检查或 IR 证据时，若子 guard 输出 false，即使显式 schema 列表尚未更新，总门禁也会失败。
- class assignment helper、operator overload、sequence `__setitem__` helper、sequence protocol `__len__` / `__getitem__` helper，以及 iterator protocol `__iter__` helper 已有显式 statement/expression metadata ABI gate。`HirAssign._assign_func`、`HirBinOp.resolved_func`、array element constructor 或 assignment target 中的 `resolved_setitem` 可 clean 时对应 assignment/operator/constructor path 保持 clean ABI；legacy explicit helper 不再通过 static direct bridge 放行，而是作为 unsupported boundary 拒绝，直到对应 helper 迁移到 clean ABI。assignment、setitem、operator、element-constructor、module global class assignment helper 和 constructor helper 等 callee-only 阻塞判定共用 `_static_function_uses_unbridgeable_explicit_exception_abi()`；带具体 call-site 的 direct/module-global/builtin raise message/user-exception constructor message/thrown-name/coverage 判断共用 `_call_target_uses_unbridgeable_explicit_exception_abi()`，避免各路径手写不同的“旧 ABI 且不可 bridge”条件。only-zero-cost / no-unwind / exact thrown-name 这类不能被 bridge 放宽的路径则统一使用 `_function_is_unsupported_exception_abi_boundary()` 作为严格拒绝条件；底层判断在 `cyc/mir/exception_context.py`，两个 lowering mixin 只保留适配入口。`resolved_setitem` gate 会递归检查解构赋值目标，避免 `(..., obj[i]) = pair` 这类 statement-level helper 只靠 RHS 表达式扫描被误放行。`HirFor._sequence_len_func/_sequence_getitem_func`、membership `HirBinOp._sequence_len_func/_sequence_getitem_func`、protocol subscript `HirSubscript.resolved_func`，以及 builtin `len(...)` / `iter(...)` 的 protocol `resolved_func` 也使用同一类检查；legacy explicit protocol helper 不再通过 static direct bridge 放行，vref protocol helper 仍必须是 clean ABI。`HirFor._iterator_iter_func` 会进入 may-unwind、thrown-name 和 contains-call 分析；legacy explicit `__next__` 不再通过 static direct bridge 使用 iterator-local explicit state，必须迁移到 clean ABI 或被拒绝；`HirFor._iterator_next_func` 仍不并入通用 metadata target，因为 `StopIteration` 是 loop termination，必须继续通过 iterator 专用 EH layout 分流。clean helper 的异常集合会纳入 cleanup / catch coverage 判断；legacy explicit helper 作为 unsupported boundary 处理。
- 静态模板和闭合实例的边界已收紧：generic function template、`*args` template、`**kwargs` template 本身仍不是运行时 ABI 目标；但 monomorphized generic instance、fixed-arity varargs instance、fixed-key kwargs instance 已按普通闭合函数参与 zero-cost 判定，不应因为源级模板语法回退 hidden `ExceptionState*`。
- 当前维护规则：MIR 不再仅凭 `param.is_args` / `param.is_kwargs` 判断模板边界，而是优先使用 HIR 语义 marker。`_varargs_template` / `_kwargs_template` 表示源码模板，`_varargs_instance` / `_kwargs_instance` 表示已生成闭合实例；后者即使保留 template back-reference，也必须按普通函数参与 zero-cost lowering mode 判定。
- `ExceptionLoweringMode` 已存在，迁移期可区分 `LEGACY_STATE` 与 `ZERO_COST`，legacy mode 的 serialized value 仍是 `"explicit_state"`。
- `MirFunction` 已能记录 exception lowering mode。
- `cyc/mir/eh.py`、`cyc/codegen/eh.py`、`cyc/eh_abi.py`、`support/eh.cpp` 已成为 zero-cost EH 的承载位置。
- MIR 已有 `MirInvokeTerminator`、`MirThrowTerminator`、`MirResumeTerminator`、`MirLandingPad` 等基础结构。
- 受限 `try/except`、内建异常、部分用户异常、bare rethrow、catch cleanup、constructor failure cleanup 已有实现基础。
- 同函数内受限 nested `try/except` 已可进入 zero-cost fast path：try body 中 nested try 只要自身可 zero-cost lowering 且 thrown names 可分析，就可以作为整体 lower；未匹配异常会通过 inner unmatched rethrow 接入同函数外层 EH region 或传播给调用方。函数级 fast-path scanner 会跳过已证明 zero-cost 的 try 内部，避免内部 clean dynamic dispatch 被二次扁平扫描误判为 legacy；实际 lowering `_lower_try()` 也会按当前 HIR function 中通往目标 try 的路径重建 clean callable/storage 上下文，覆盖 try 前的 clean callable 字段读取、method 返回值、list/dict/tuple storage、direct loop target 和保存 iterator loop target，避免支持性判定与实际 lowering 分流不一致。catch body 的 fast-path 结构检查会递归扫描分支内部的 unsupported `raise` / 控制流；已证明不向外 unwind 的 nested try 会被 may-unwind 分析跳过，unmatched 异常则通过 per-catch cleanup landing 清理旧 payload 后传播。catch body 中 cleanup-safe 的内建异常或用户异常新抛出，会先在旧 payload 存活时求值，再清理当前 scope、清理旧 caught payload、关闭当前 catch，最后传播到同函数外层 handler 或调用方。catch body 中的基础 clean vref dynamic call 已可关闭当前 catch并把新异常交给同函数外层 handler；顶层 `tuple[vref...]` / `list[vref]` / `dict[..., vref]` 参数，第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 参数，以及 nested `list[list[tuple[vref...]]]` / `dict[..., list[tuple[vref...]]]` 参数，复制到 catch-body 局部变量后再动态调用也可保持 clean indirect `invoke`，不再把整个 handler 拉回显式 ABI。同类 deep nested storage 经 clean method 返回后也可在 catch body 中直接链式调用；method-result 临时 list/dict 会在 vref wrapper unwind 时清理，再关闭当前 catch 并传播新异常。若 method result 已 materialize 但 index/key helper 在到达 vref call 前抛异常，同一 catch cleanup 也会先释放 method-result 临时 storage。vref method 带 owned nested container 实参时，cleanup 会同时释放调用点实参和 method-result 临时 storage，再关闭当前 catch。未知 clean callable dynamic call 因当前没有 throws metadata，异常集合保守建模为 `BaseException`，因此 `except BaseException` / catch-all 外层处理路径可保持 clean；可追溯到静态函数 target 的 clean callable alias 会使用 target 函数真实异常集合，因此窄 catch 也可保持 clean。同一 catch body 内 `g = f` 这类 clean callable 局部别名会按语句顺序传播，简单 `if/else` 中对已存在 callable 局部的 clean 赋值会按所有分支交集合并，分支后无论直接 `return g(...)` 还是先 `value = g(...); return value`，都不再因为常见 alias/assignment 形态回退旧 ABI。catch-body 支持性判定、thrown-name 分析和 runtime callable dynamic-call 判定已携带 clean `list[callable]` / `dict[..., callable]` / `tuple[callable]` storage 及其 saved iterator 上下文；顶层 clean storage 元素的直接调用、先取出为局部 callable 后调用、catch-body 内 clean storage 局部复制后再调用，以及进入 `try` 前已存在的 clean storage 或 saved iterator 在 `except` 中调用，都可保持 clean indirect `invoke`。`it = iter(values)` 在 `try` 前声明并在 `except` 的 loop body 中调用 `f(...)` 已通过函数级 scanner、owned-container gate、nested try unwind 分析和 lowering context 对齐进入 clean path；callable unwind 时 per-catch cleanup landing 会清理这些局部 copy。静态可解析的普通 direct call 和用户异常构造器调用即使使用 runtime `**kwargs` unpack，也可在 active zero-cost EH 中通过 `invoke` 调用 kwargs 生成 helper、完成参数展开并保持 caller clean；但构造实参或构造器本体调用不可静态 bridge 的 explicit ABI helper，或构造器包含未迁移异常控制流时仍保守等待 constructor unwind / catch-cleanup 交互设计；catch body 中调用显式 `ExceptionState*` ABI callee 仍会保守回退。其它 nested try 仍保守回退旧显式 ABI，避免异常越过尚未迁移的 cleanup / handler 边界。
- 当前补充：返回 clean callable 的普通 direct call 也覆盖语义阶段已展开的 runtime `**kwargs`。`choose(**make_kwargs())` 在 active zero-cost EH 内会先以 `invoke` 调用 kwargs helper，再以 `invoke` 调用 `choose`；call result 保留 clean callable ABI，后续 `f(...)` 生成 clean indirect `invoke`。源码仍残留 `kw_unpack_args` / `_runtime_kwarg_sources`、mixed/legacy target 或更复杂动态参数边界仍保持保守。
- 当前补充：基础 `try/except` 的 try body thrown-name union 也携带进入目标 `try` 前的 clean callable/storage context。若 clean callable alias 可追溯到静态函数 target，`try: f(...) except Exception as e:` 的 payload 唯一性判定会使用 target 的真实 thrown set；因此唯一用户异常 payload 的 `ref[MyError].unsafe_cast(e.payload)` 可保持 clean ABI。无法追溯静态 target 的 callable 继续按 `BaseException` 保守处理，不放宽窄 catch。catch body 内 runtime callable indirect call 若依赖 method-result 临时 storage，例如 `box.get_funcs()[0][idx](...)`，现在也会在 callable unwind 时先执行 call-site cleanup，再进入 per-catch cleanup 处理旧 caught payload。clean vref 专用 indirect invoke 也使用同一 active unwind label 选择；`except MyError: return item.recover()` 这类路径会先清理旧用户 payload并关闭当前 catch，再把 vref wrapper 的新异常交给外层 handler。
- 当前补充：`_lower_zero_cost_try()` 在实际 lowering catch cleanup / payload binding 前，也会从当前 MIR var map 重建 clean callable/storage context 后再计算 try body thrown names。这样 helper result、field/method result 或其它 lowering 阶段已标记为 clean 的 callable 局部，会和 support scanner 使用同一套上下文；unknown callable 仍只得到 `BaseException` sentinel，因此只触发动态 payload cleanup 或保守 fallback，不伪造精确 throws metadata。
- 当前修正：`BaseException` thrown-name sentinel 代表 unknown clean callable，可能包含用户异常 payload。catch-all 路径仍可 clean，但 catch cleanup 会按动态 payload cleanup 发射；`except Exception as e` 中若对 `e.payload` 做 unsafe cast 或传出等内容访问，则不能把 sentinel 当作无用户 payload 或唯一用户 payload，必须保守回退 explicit ABI。只读 record-view 判空仍可按现有规则处理。
- 带 normal-only / no-unwind `finally` 的 `try/except/finally` 已可复用现有 zero-cost 组件：lowering 会把它结构化视作内层 zero-cost `try/except` 加外层 zero-cost `try/finally`，因此 `except` body 直接 `return` 前仍执行 `finally`，同时函数和调用方不再携带 hidden `ExceptionState*` / `call_exc_flag`。更复杂的 finally unwind / override 组合仍由既有受限 finally 路径或 legacy boundary 处理。
- 当前 built-in except binding / `ExceptionRecord` alias 的重新抛出已区分两类路径：跨函数或无同函数外层 handler 时可直接使用当前 caught exception context `cy_rethrow`；同函数外层 handler 捕获时会先把当前异常的 type/message/payload 复制到新的 `ExceptionObject`，执行 `cy_end_catch()` 关闭当前 catch，再 `invoke cy_throw` 到外层 landing，避免未关闭 catch context 时重新进入外层 handler。相关 JIT 不稳定用例已改为 executable-link 验证。
- 用户异常构造器 fast path 已覆盖经 overload resolution 选中的 `@overload __init__`：普通 raise 与 catch body 中的新抛出都覆盖无参/带参构造器组合，会调用对应 `MyError____init____ov*` constructor `invoke`，保持 clean ABI，不引入 `__cy_legacy_exc_state` / `call_exc_flag`。
- 用户异常 payload constructor failure cleanup 已支持更多已初始化字段精度：字段析构已从 caller-side payload cleanup 迁到 constructor-local cleanup；`__init__` 会为已触达的 `self.field` 维护运行时 initialized flag，后续 zero-cost throwing helper call unwind、cleanup-safe 的内建 direct `raise` 或受限用户异常 direct `raise` 时按 flag 精确清理部分初始化字段，再由 caller-side payload cleanup 释放 storage 并继续传播异常。zero-cost direct raise 现在会先构造异常对象/message，再执行本函数 pending cleanup 和 constructor-local cleanup，因此 `raise ValueError(self.field)` 这类消息读取不会看到已析构后的字段状态；cleanup-safe message 当前允许普通 zero-cost direct helper call，helper 若自身 unwind 会进入 constructor cleanup landing 清理已初始化字段，helper 正常返回后再抛目标内建异常；message 中的 helper 必须是 clean ABI，legacy explicit ABI helper 不再通过局部 `ExceptionState` bridge 转回 zero-cost unwinder。构造器 clean callable 参数也会被 scanner 识别为 clean context，因此 `raise RuntimeError(f(...))` 这类 message 调用会生成 clean indirect `invoke`，而不是在用户异常 payload 构造路径混用 clean constructor signature 与 legacy callable value。若 `raise MyError(...)` 发生在没有本地 handler 的 helper 中，且 payload constructor 可能 unwind，现在也会生成 cleanup-only landing，释放 payload storage 后用 LLVM `resume` 交给调用方 handler。直线字段初始化、no-unwind 前置调用、normal-only finally、所有分支都 definite initialized 的 `if/else`、无 guard `case _` 覆盖剩余路径的 `match`、bool subject 的无 guard `case True` / `case False` 全覆盖 `match`、受限 `if` 部分初始化字段，以及构造器体内受限用户异常 direct raise 都有 executable 回归；仍为 legacy explicit ABI 的 helper、更复杂 dynamic ABI、更一般的动态对象 ownership、构造器内未迁移异常控制流和复杂 payload record 传播仍需后续设计。
- 当前补充：constructor failure cleanup 已覆盖字段 RHS unwind、self-field overwrite 参数 unwind、普通 constructor assignment 参数 unwind、constructor expression 临时对象本体 unwind，以及普通 constructor assignment 成功覆盖旧值的 cleanup 精度。字段赋值只有在 RHS constructor 正常返回并完成 store 后才标记 initialized；因此后续字段 RHS 抛异常时，constructor-local cleanup 只析构已经完成赋值的字段，不会误析构尚未完成初始化的字段。对已初始化 self-field 的 constructor overwrite，会先求 RHS constructor 参数；若参数抛异常，旧字段仍由 constructor-local cleanup 只析构一次；若参数正常返回，才执行 initialized flag guarded overwrite cleanup、置 false、调用新 constructor，并在成功后置 true。普通已初始化局部对象的 constructor assignment 也先求 RHS 参数，参数抛异常时旧对象保持 live，随后由函数退出 cleanup 析构一次；若 RHS 成功，则在 store 前析构旧对象，避免旧 class value 泄漏。若 constructor expression 的 `__init__` 本体抛异常，临时对象尚未完成构造，只有已构造成员 cleanup 可参与，临时对象自身不会登记到 cleanup 栈或调用 `__del__`；direct in-place constructor assignment 用局部 initialized flag 表达旧 target 已析构、新 target 尚未 live 的异常路径。返回 class value 的 helper redefinition 也复用同一异常安全顺序：helper 正常返回后才清理旧值并 store，helper unwind 时旧值仍保持 live。普通 name assignment / 同名 redefinition 已复用 registered cleanup 入口处理旧 owner 覆盖，list/dict/tuple helper-return 覆盖路径会在 helper 返回后、store 前释放旧 owner；list/dict/variant/tuple helper-return 的 RHS unwind 路径会把旧 owner 保持 live 到函数 cleanup landing 再释放；其它已登记 owner kind 也通过同一入口清理。class-only cleanup-before-store 旧 helper 已删除。payload storage 仍由 caller-side constructor cleanup 释放后继续传播原异常。
- catch body 中 zero-cost direct helper call 的 unwind cleanup 已改为按 catch clause 生成：cleanup 会清理当前 caught 用户异常 payload并关闭旧 catch context；若 helper 抛出的新 exception object 携带的 payload 与当前 catch payload 是同一个指针，则跳过旧 payload cleanup，只关闭旧 catch context，保证 `def bounce(e: ExceptionRecord): raise e` 这类跨函数 record 重抛不会把用户异常对象提前析构。没有同函数外层 EH region 但需要 payload cleanup 时，cleanup landing 也会用 catch-all 读取新异常字段并重新 `cy_throw` 给调用方；有外层 handler 时同样读取新异常字段、关闭新 catch context，并重新 `cy_throw` 到外层 landing，避免 `resume` 绕过同函数 Cy handler。catch body 中新抛内建异常的 message 表达式或新抛用户异常的构造实参若调用 helper，该 helper 必须是 clean ABI；legacy explicit helper 不再通过当前模块静态 bridge 放行，而应迁移或诊断为 unsupported boundary。
- 受限 normal-only `try/finally` 已允许 try body 或 finally body 中出现可证明不向外 unwind 的 nested `try/except`：内层 handler 自行完成后，外层 finally 继续按普通控制流执行；函数可因内层 handler 生成 personality/landingpad，但保持 clean signature。
- 受限 return-through-finally 已允许 finally body 调用 zero-cost direct helper，callee 内部可以有已本地处理的 nested `try/except`；try body 或 finally body 中出现可证明不向外 unwind 的 nested `try/except` 时，内层 handler 自行完成后，外层 return/finally 顺序保持不变；try body 内这类 nested try 自身执行 `return` 时也会先触发外层 `finally` 再返回；no-unwind 分析也会把这类 helper 识别为空 thrown set，避免外层 cleanup 生成不必要 call override landing。
- 受限 loop-exit-through-finally 已允许 try body 或 finally body 中出现可证明不向外 unwind 的 nested `try/except`：内层 handler 自行完成后，外层 break/continue-through-finally 顺序保持不变；try body 内这类 nested try 自身执行 `break` / `continue` 时也会先触发外层 `finally` 再跳转；no-unwind 分析也会把这类 helper 识别为空 thrown set；其它带未迁移提前控制流的 nested try 仍回退 explicit ABI。
- 受限 `try/finally` unwind cleanup 已支持同函数外层 handler：cleanup landing 执行 `finally` 后，如果存在外层 active EH region，会通过 `cy_rethrow` 进入外层 landing，而不是用 LLVM `resume` 绕过外层 `except`；无外层 handler 时仍使用 `resume` 传播到调用者，且会在 `resume` 前用进入 try/finally 前保存的 cleanup snapshot 释放当前函数 pending owned local / callable env。这个 snapshot 会在 try body 降低完成、离开 try scope 前抓取，因此也覆盖 try body 内部创建的 owned list/dict/set。`finally` 中可能 unwind 的 zero-cost direct call、clean callable 参数调用、基础 clean vref 参数 receiver 调用，顶层 `list[vref]` / `tuple[vref, ...]` / `dict[..., vref]` 元素 receiver 调用，第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 取出 tuple 后再下标的 receiver 调用，或 nested `list[list[tuple[vref...]]]` / `dict[..., list[tuple[vref...]]]` 取出 tuple 后再下标的 receiver 调用，会通过嵌套 cleanup landing 清理旧用户异常 payload、调用 `cy_end_catch()`；若存在外层 active EH region，新异常会通过 `cy_rethrow` 进入外层 landing，否则 `resume` 给调用者。直接 `raise RuntimeError` 这类 finally 覆盖路径在有外层 EH region 时会使用可 unwind 的 `invoke cy_throw`，避免冷 helper 直接终止进程。try/finally thrown-name 分析会合并 try body 和 finally body 的 thrown set，便于外层 handler 覆盖 override 场景。已证明 no-unwind 的 helper 仍保持普通 `call`，避免在 cleanup 路径引入不必要 EH 噪音。
- 当前补充：`try/finally` 相关 scanner 已统一携带进入目标 `try` 前的 clean callable/storage context。`_try_except_may_unwind_in_zero_cost_context()`、statement unwind thrown-name 分析、`_try_finally_supports_zero_cost_unwind_cleanup()`、`_try_finally_body_can_throw_user_exception()`，以及内层 `try/finally` 向外层 handler 汇报 thrown-name 的 `_try_finally_unwind_exception_names_in_zero_cost_context()`，都会把 clean callable list/dict/set/tuple 与 saved iterator context 传给 explicit ABI 判定、变量声明判定和动态调用判定。这样 try 前声明的 clean callable storage 在 try body 中调用并向外 unwind 时，可以进入 `zero_finally_cleanup` 执行 finally 后继续传播，而不会因为支持性扫描与外层覆盖判断使用不同上下文而回退 hidden `ExceptionState*`。
- 受限条件式 `finally return` / `finally raise` / `finally break` / `finally continue` 已支持：覆盖分支会按 zero-cost cleanup 规则清理旧用户异常 payload，并执行新的控制流；非覆盖分支会在 active catch context 中 `cy_rethrow` 旧异常，避免 `begin_catch/end_catch` 后错误 `resume`。覆盖分支清理旧异常后，如果 return 表达式或 raise 构造实参中的 helper 再抛新异常，该新异常会直接传播到外层 handler，不再重复关闭旧 catch。
- 当前补充：`finally` return override 的 return 表达式若调用 helper，该 helper 必须是 clean ABI。当前模块内 legacy explicit ABI callee 不再通过局部 `ExceptionState` bridge 覆盖旧异常；对应 callee 必须迁移到 clean ABI，或由 support scanner / unsupported boundary 拒绝。dynamic callable/vref、loop-exit-through-finally 和跨模块 legacy ABI 仍不随此放宽。
- 当前补充：return-through-finally 的 return 表达式已允许基础 clean vref dynamic method call。`try: return item.run() finally: mark()`、`try: return items[0].run() finally: mark()`、`try: return items[key][idx].run() finally: mark()` 和 `try: return items[0][0][idx].run() finally: mark()` 会取 clean vref slot并生成 indirect `invoke`，异常边进入 `zero_finally_cleanup` 执行 finally 后继续传播，不再因 scanner 将 clean vref 动态调用误判为旧 dynamic ABI 而回退 hidden state。这里的 storage receiver 覆盖顶层 `list[vref]`、第一层 `dict[..., tuple[vref...]]`，以及 nested `list[list[tuple[vref...]]]` / `dict[..., list[tuple[vref...]]]`。
- 当前补充：loop-exit-through-finally 的 try body 中也允许基础 clean vref dynamic method call。`try: item.run(); break finally: mark()`、`try: items[0].run(); break finally: mark()`、`try: items[key][idx].run(); continue finally: mark()` 和 `try: items[key][0][idx].run(); continue finally: mark()` 会在动态调用异常边进入 `zero_finally_cleanup`，执行 finally 后传播到外层 handler；正常边仍执行 break / continue-through-finally 控制流，不引入 hidden state。这里的 storage receiver 覆盖顶层 `list[vref]`、第一层 `dict[..., tuple[vref...]]`，以及 nested `list[list[tuple[vref...]]]` / `dict[..., list[tuple[vref...]]]`。
- 当前补充：loop-exit-through-finally 的 try body 不再允许当前模块内静态 legacy explicit ABI callee 通过局部 `ExceptionState` bridge 放行。例如 `legacy(...); break` 必须先把 `legacy` 迁移到 clean ABI，或诊断为 unsupported boundary；dynamic dispatch、跨模块 ABI 和更复杂 loop/cleanup ownership 仍不随此放宽。
- 当前补充：嵌套 `try/finally` 的 return / loop-exit 支持性判定不再把“可能 unwind”作为一刀切阻塞项。若内层 `try/finally` 自身已满足 zero-cost return-through-finally 或 loop-exit-through-finally 条件，外层 finally scan 会把它视为受支持的控制流；但内层 return 表达式或 loop-exit 前的 callee 若仍是 legacy explicit ABI，不再通过当前模块静态 legacy bridge 传播，必须迁移到 clean ABI 或诊断为 unsupported boundary。
- 当前补充：finally-raise override 的构造实参路径现在只允许 clean ABI helper。`finally: raise Replacement(legacy(...))` 这类 legacy explicit callee 不再通过静态 bridge 覆盖旧异常，必须迁移到 clean ABI 或诊断为 unsupported boundary。一个明确边界是 legacy explicit callee 的 unknown thrown set：没有更细的 throws metadata 与 callable/storage ABI metadata 前，不能仅因为存在 `except BaseException` 就把它当作 no-unwind，否则会让部分 callable storage 路径误用 clean layout。
- 当前补充：constructor call、class assignment helper 和 heap / placement array element default constructor 不再通过 legacy bridge 放行。构造器或 `__assign__` 因嵌套 callable storage 保持 explicit ABI 时，zero-cost caller 会把它作为 unsupported boundary 拒绝，直到对应 helper 迁移到 clean ABI；heap / placement array element default constructor 也遵循同一规则。已迁移的 clean array 元素构造失败前缀析构仍由 executable 回归锁住：第二个元素失败时只析构第一个已构造元素。
- 外层 unwind-finally 的 try body 中已允许嵌套 normal-only `try/finally`、无提前控制流的内层 unwind-finally、可证明不向外 unwind 的 nested `try/except`，以及无提前控制流且 thrown names 可分析的向外 unwind nested `try/except`：内层控制流先自行完成；若 inner unmatched exception 离开内层 try，会先进入外层 finally cleanup，再传播到调用方或同函数外层 handler。带 `return` / `break` / `continue` 的向外 unwind nested `try/finally` / `try/except` 仍保守回退。
- heap `new Class(...)`、array default constructor、sequence protocol direct call 已接入 EH-aware call builder；非 vref `__len__` / `__getitem__` / `__setitem__` 在无本地 handler 但当前函数存在 cleanup 时会生成 cleanup-only `invoke`，异常传播前先释放当前函数 pending owned local / class-value guard。
- 当所有成员类型都支持 zero-cost fast path 时，受限 `variant[...]` 值可进入 clean ABI；class value variant 的 method dispatch 已接入 EH-aware call builder，active zero-cost `try` 中可生成 caller-side `invoke`。
- 普通 direct attr-call 已接入 function cleanup-only 主线：module attr call、staticmethod、class method 和 variant member/static method 在无本地 handler 但当前函数存在 cleanup 时，会通过统一 call builder 生成 cleanup-only `invoke`，再把异常 `resume` 给外层 handler。
- operator overload、class value constructor 和 class assignment helper 已接入 function cleanup-only 主线：用户重载 operator、`Box()` 构造器调用和 `__assign__` 抛异常时，会先执行当前函数 pending cleanup，再传播到调用方 handler。cleanup-only invoke 只在 cleanup range 会实际发出 destructor/free/destroy 指令，或 constructor initialized-field cleanup 存在时生成，避免无析构普通 class value 引入空 landingpad。
- module lifecycle 已有受限 zero-cost 覆盖：simple primitive global、顶层 clean `tuple[callable]` global、plain/destructible class module global、只继承 interface-only base 或普通存储基类的简单 class module global，带无关 legacy sibling method 但 lifecycle 实际调用链 clean 的 class module global，以及带顶层 clean `callable[...]` / `vref[...]` / `tuple[callable...]` / `tuple[vref...]` / `list[callable...]` / `list[vref...]` / `dict[..., callable...]` / `dict[..., vref...]` 字段的简单 class module global，可让 `main`、`__cy_module_init`、`__cy_module_fini` 保持 clean signature；class global constructor 在 init helper 中使用 `invoke`，constructor unwind 进入 cleanup-only landing，回滚已初始化 global 后 `resume` 原异常；无显式构造器的默认 class construction 会作为 clean 数据构造参与 initializer scanner，不再因为没有 `resolved_ctor` 被误判为未知 call；顶层 clean `tuple[callable]` global 会用 clean tuple storage 声明，module fini 与 init rollback 会按 tuple 元素 callable ABI 释放 env；带 owned `list[callable]` / `dict[..., callable]` / `list[vref]` / `dict[..., vref]` 字段的 class global 会通过 class field cleanup 在 fini / rollback 中释放 storage 和 callable env，避免只放开 clean ABI 却遗漏 ownership cleanup；`list[list[tuple[callable...]]]` / `dict[..., list[tuple[callable...]]]` 以及一层更深的 `list[list[list[tuple[callable...]]]]` / `dict[..., list[list[tuple[callable...]]]]` module-global class 字段已打开受限 clean lifecycle，字段读取、method result 局部保存和 direct-chain 下标调用会传播内层 tuple callable ABI，module fini / rollback 会递归释放 container 与 callable env；module global class constructor / assign helper，以及当前编译单元内静态可解析的 module global initializer / constructor-argument helper，包括普通 source import 解析出的 imported-source function，即使仍是 legacy explicit ABI，也可在 init helper 内用局部 `ExceptionState` bridge 转回 zero-cost `cy_throw` 并进入同一 module-global cleanup landing。initializer scanner 会检查一个 call 的所有静态 target，避免 variant/type-object 等多 target call 只因第一个 target clean 就误判 module lifecycle clean。直接 externalized imported function 抛出并由主模块 `try/except` 捕获、externalized dependency 中定义的用户异常 class/payload 直接抛出并由主模块按具体异常捕获、externalized 简单 class value 返回后在主模块 normal return / exception unwind / by-value 参数槽 cleanup 路径调用依赖 destructor、externalized 简单 `list/dict/set[class]` 返回后由主模块容器 cleanup 调用依赖元素或 value destructor、externalized 简单 `list[dict[..., class]]` / `list[tuple[class]]` / `list[set[class]]` / `dict[..., list[class]]` / `dict[..., variant[list[class], ...]]` / `dict[..., set[class]]` / `tuple[set[class]]` 返回后的 normal/unwind/by-value-parameter nested container/tuple/set cleanup、externalized 简单 `variant[class, ...]` / `list[variant[class, ...]]` / `dict[..., variant[class, ...]]` / `set[variant[class, ...]]` / `tuple[variant[class, ...]]` / `variant[list[class], ...]` 返回后的 normal/unwind/by-value-parameter variant member cleanup，以及 externalized 简单顶层 `tuple[class]` / `tuple[dict[..., class]]` / `tuple[tuple[class]]` 返回后的 tuple value cleanup，已锁住 clean zero-cost 主线；其中 `tuple[set[class]]` by-value 参数路径还检查 caller 不生成重复 `call_exception_cleanup`，`dict[..., variant[list[class], ...]]` by-value 参数路径锁住 callee 参数槽释放外层 dict、active variant member 的 inner list 和 dependency destructor。`dict[..., tuple[dict[..., tuple[tuple[tuple[callable]]]]]]` 的 catch-body direct callable call 也已锁住 clean indirect `invoke`；更复杂或任意递归 callable storage、legacy callable storage、不可静态桥接的 initializer / constructor-argument call、复杂 externalized dependency ABI、legacy destructor、任意递归 nested container ownership 和更复杂 ownership 仍保守。`set[tuple[class]]` 当前由 raw-buffer hash runtime 边界拒绝，不作为 cleanup 迁移目标。
- 当前补充：nested variant callable storage 的 codegen layout 主线已补齐。`CallableStorageAbi.variant(...)` 不只在 unwrap/member-address 后绑定到 `MirVar`，也会进入 `_llvm_variant_type()` 的 payload size/layout 计算；variant 成员扁平化后，对应 ABI 会同步扁平化并继续传给内层 variant member lowering。带 recursive ABI 的 variant alloca 也使用同一 layout 入口，避免局部槽和后续 member access 使用不同 storage 事实。
- 当前补充：tuple LLVM layout 也会继续向 variant child 传递 recursive ABI。`tuple[variant[tuple[callable], int64]]` 这类组合的 tuple struct type 不再只依赖默认 `_llvm_type(variant)`，而是把父 tuple child `CallableStorageAbi.variant(...)` 交给 variant layout 计算；copy/destroy 与 layout 阶段使用同一 clean storage 事实。
- 当前补充：class field layout 也接入 recursive callable storage。class struct 声明不再只识别 direct callable 和 fixed-depth tuple field map，而是优先读取 `_clean_callable_field_storage_abis`，并按 direct callable、ref/cref callable、tuple 和 variant/union 的 recursive ABI 生成字段 LLVM type；inherited base field offset 计算同样沿 class linearization 查找 base class 字段 metadata，避免 base pointer adjustment 仍按默认 field layout 估算。
- 当前补充：ref/cref 包裹的 recursive storage layout 也接入统一 helper。完整 `CallableStorageAbi.ref(child)` 会用 child ABI 计算 pointee layout；MIR var、函数参数和返回值中保存的 `ref_inner_callable_storage_abi` 也会先按 inner type 计算 clean layout，再包成 pointer。`ref[variant[tuple[callable], int64]]` 这类 indirect storage 因此不会在 signature / local slot 阶段退回默认 pointee layout。
- 当前补充：vref extract-object 后端也消费目标 MIR var 的 recursive ref layout。`VREF_CALL {extract_object}` 生成 `ref[...]` / `cref[...]` 结果时，会通过 `_llvm_type_for_mir_var(instr.dest)` 计算目标指针类型；目标若携带 `ref_inner_callable_storage_abi`，inner variant / tuple 等 clean storage metadata 不会在 vref raw-object 转 ref view 的边界丢失。
- 当前补充：memory lowering 的 pointer-producing 路径也消费目标 MIR var 的 recursive ref layout。`PTR_ADD` 在整数地址转 typed pointer 时使用目标 ref/cref layout，`RAW_ALLOC` 在计算 element size 和 result bitcast 时也使用同一目标 layout；目标若是 `ref[variant[tuple[callable], ...]]`，allocation size 与返回 pointer type 都不会退回默认 pointee layout。
- 当前补充：函数签名的顶层 recursive storage 也使用统一 helper。`return_callable_storage_abi` / `param.callable_storage_abi` 会优先决定 LLVM signature，覆盖顶层 `variant[...]`、`tuple[...]`、`array[tuple[callable], N]` 及后续 recursive storage 形态；旧 tuple fixed-depth 字段只作为兼容 fallback，避免函数边界继续成为 clean layout 断点。返回值 support scanner 也已补上通用 recursive storage 判定，因此 array constructor expression 返回值会把 `array(child)` metadata 写入 MIR function，再由 LLVM signature 消费。
- 当前补充：module global storage declaration 也消费完整 recursive ABI。MIR global lowering 会对所有可证明 clean callable storage type 写入 `callable_storage_abi`，codegen 声明 global 时优先用 `_llvm_type_for_callable_storage_abi()` 计算 storage type；顶层 `variant[tuple[callable], ...]` 和 `array[tuple[callable], N]` global 不再因为旧 tuple-only 分支丢失 clean layout。
- 当前补充：`VARIANT_MEMBER_ADDR` 的 by-value fallback slot 也使用同一 recursive layout。source variant 不是 pointer 时，backend 会按 `member_index` 把 member ABI 投影成 per-member ABI 后再 materialize 临时 variant slot，避免取址路径里 member pointer 是 clean layout、临时 payload slot 却仍按默认 layout 计算。
- 当前补充：callable thunk 的 variant return 装箱也沿用同一 recursive ABI。真实函数返回值适配到 `variant[...]` callable return 时，会按目标 variant return type 推导 `CallableStorageAbi.variant(...)`，再用 clean member lowering 写入 payload；clean `tuple[callable]` 等返回值不再在 thunk 装箱处退回默认 legacy member type。
- 当前补充：callable thunk variant return 的 member 选择也脱离默认 LLVM layout。`_variant_return_member_index()` 现在按 HIR return type key 匹配目标 member，而不是比较 `_llvm_type(...)` 字符串；这样 recursive clean layout 迁移不会被旧 LLVM type 选择逻辑反向牵制。
- 当前补充：callable union dispatch thunk 的 member 抽取也消费 recursive layout。`_extract_callable_union_arg()` 从 union-as-variant payload 中抽取 `tuple[callable]` 等 member 时，会按 member 的 `CallableStorageAbi` 计算 LLVM payload type，不再用默认 `_llvm_type(member_type)` 解读 clean variant 数据区。
- 当前补充：compiler/runtime 总门禁已覆盖上述两个 thunk 断点。`callable_storage_abi` internal guard 会验证 member selection 不调用 `_llvm_type(...)`，并验证 union dispatch 抽取 clean tuple callable member 时消费 recursive ABI；这些路径回退旧 layout 会直接导致 gate 失败。
- 当前补充：type-object constructor witness table 的 non-owned variant result slot 也消费 recursive layout。`TYPE_OBJECT_CONSTRUCTOR_CALL` 不再用默认 `_llvm_type(variant_type)` 创建 result slot，而是通过 `_llvm_type_object_constructor_result_type()` 按 `clean_callable_storage_abi_for_type(result_type)` 计算；总门禁也会验证 constructor result layout 消费 recursive variant ABI。
- 当前补充：variant member value type 的 `ref` / `cref` 边界也接入 recursive layout helper。`_llvm_variant_member_value_type()` 遇到 `ref[...]` / `cref[...]` member 且携带 `CallableStorageAbi.ref(child)` 时，会继续把 child ABI 传给 pointee layout；`variant[ref[variant[tuple[callable], int64]], ...]` 这类组合不会在 member payload type 计算阶段丢失 inner variant clean metadata。
- 当前补充：module global class 的 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 字段，以及 nested `list[list[tuple[vref...]]]` / `dict[..., list[tuple[vref...]]]` 字段已通过 executable/codegen 回归锁住。class 字段来源的 list/dict 下标结果会继续携带 tuple 内 vref slot metadata，`main` 中 `holder.list_items[i][j].run()` / `holder.dict_items[k][j].run()` 和 nested `holder.list_items[i][j][k].run()` / `holder.dict_items[k][i][j].run()` 可生成 clean vref indirect `invoke`，module init/fini 仍保持 clean lifecycle 并释放 list/dict 字段 storage。
- 当前补充：这些 class 字段经 clean method 返回后，局部保存路径和 direct-chain 路径都已覆盖。`items = holder.get_list_items(); items[i][j].run()`、`holder.get_list_items()[i][j].run()`、`dict_items = holder.get_dict_items(); dict_items[k][j].run()` 与 `holder.get_dict_items()[k][j].run()` 都会生成 clean indirect `invoke`；method call 本身可在 active zero-cost EH / cleanup 区中用 `invoke`，owned list/dict method result 会 spill 到隐藏 cleanup slot，正常/异常退出时释放临时 storage。该 method-result direct-chain 的 vref method 嵌套 owned 实参 cleanup 也已覆盖，例如 `holder.get_list_items()[0][i].use([[1]], {2: [3]})` / `holder.get_dict_items()[k][i].use([[1]], {2: [3]})` 会释放调用点实参、method result 临时 storage 和函数局部 cleanup。index/key 中的普通 helper call 可在 receiver storage materialize 后 unwind，active-handler 与 function cleanup-only 两条路径都会释放 method result 临时后再 rethrow/resume。nested `list[list[tuple[vref...]]]` 与 `dict[..., list[tuple[vref...]]]` method result direct-chain 也已覆盖，`holder.get_list_items()[0][0][i].run()` / `holder.get_dict_items()[k][0][i].run()` 保持 clean ABI。更复杂 receiver temporary cleanup 组合，以及 index/key 自身创建 owned cleanup temporary 的组合仍保守。
- 当前补充：class callable tuple-container 字段经 clean method 返回后的局部保存路径也已覆盖。`funcs = box.get_funcs()` / `handlers = box.get_handlers()` 这类 `list[tuple[callable...]]` / `dict[..., tuple[callable...]]` method result 会把 clean tuple callable metadata 传播到调用方局部；active zero-cost `try/except` 中从局部容器下标取 callable 再调用会生成 clean indirect `invoke`。同一规则已扩展到 `list[list[tuple[callable...]]]` / `dict[..., list[tuple[callable...]]]` method result：局部保存路径和 direct-chain 路径都会沿 `dict -> list -> tuple -> callable` 透传 clean context，`handlers[k][0][j](...)` 不再因为 dict value 中的 inner list 丢失 `clean_dict_names` 而回退 explicit ABI。当前回归还覆盖一层更深的 `list[list[list[tuple[callable...]]]]` / `dict[..., list[list[tuple[callable...]]]]`，局部保存与 direct-chain 都保持 clean indirect `invoke`，并释放 owned list/dict method-result 临时值。函数级 fast-path scanner 会跳过已证明 zero-cost 的 try body，不再用空 clean storage 上下文二次扫描内部 callable call。
- 当前补充：catch body 中新抛异常的构造实参会复用同一 clean callable context。若 handler 先声明 clean callable container 局部，再在 `raise Replacement(funcs[i][j](...))` 的实参中调用 clean callable，support scanner 会按当前 clean storage 上下文判定该 call 可进入 zero-cost；实际 lowering 会从 `_var_map` 中的 clean list/dict/tuple metadata 重建上下文，因此参数 callable call 可生成 indirect `invoke` 并进入 catch cleanup landing。
- 当前补充：external lifecycle guard 已加入 `tuple[dict[int64, list[Box]]]` 的 normal/unwind scope-exit 与 by-value 参数槽代表样本，锁住 tuple -> dict -> list -> external destructor 组合 cleanup；参数槽路径还检查 caller 不生成重复 `call_exception_cleanup`。fixed-size array runtime-container 代表样本也已接入：dependency 返回 `array[list[Box], N]` 时，主模块 normal/unwind scope cleanup 与 by-value 参数槽 cleanup 都必须释放 array 承载的 inner list，并调用外部声明的 `dep__Box____del__`；dependency module-global `array[list[Box], N]` owner 也已覆盖 normal fini 和 init rollback，address-owned array aggregate 会清理 inner list、触发 `Box.__del__` 并保持 clean lifecycle signature。dependency module-global `tuple[set[Box]]` 和 `tuple[dict[int64, list[Box]]]` owner 也进入 guard：tuple cleanup 释放 inner runtime container，对应 set/dict lifecycle callback 触发 `Box.__del__` 或释放 inner list，normal fini 和 rollback 都保持 clean lifecycle ABI。MIR 只从 externalized dependency signature 中收集 runtime-container element value type 的 origin，不把裸 `array[Box]` / 任意 external class value 自动纳入 clean fast path。
- 非 vref iterator protocol 已有受限 zero-cost 覆盖：clean `__iter__` 初始化调用和 clean `__next__` 迭代调用走 EH-aware call / iterator 专用 landingpad；clean caller 中的 legacy explicit ABI `__next__` 不再使用 iterator-local `ExceptionState` bridge，必须迁移到 clean ABI 或由 support scanner / unsupported boundary 拒绝。`StopIteration` 仍由 iterator 专用 landingpad 分流到 loop merge，其它异常重新投递到当前 zero-cost EH region 或 caller unwinder。`__iter__` 抛出的普通异常会经 active try cleanup 或 function cleanup-only landing 传播；`__next__` 其它异常在进入外层 handler 或继续向 caller 传播前会先经过当前 try scope / function scope cleanup，确保局部 owned value 和带 `__del__` 的精确 class value guard 被释放。`__next__` 路径仍应保持独立设计，不能退化成普通 `CALL -> invoke` 替换。
- 当前修正：`__next__` 的 zero-cost 判定不再把临时 `_exc_state` 视为 legacy caller 证据。zero-cost `catch` / `finally` body 内部可能为了 exception record 绑定保留 `_exc_state`，但这不应让 iterator loop 回退 iterator-local explicit state；判定现在跟随当前 MIR function 的 exception ABI mode。legacy explicit-state function 仍保留旧 iterator-state 路径，zero-cost function 则继续使用 iterator 专用 landingpad 分流 `StopIteration`。
- 当前修正：iterator method call 的 explicit state 参数也已按当前函数 ABI mode 过滤。即使 zero-cost catch/finally 中传入了临时 `_exc_state`，vref iterator protocol 也不能因此构造 legacy slot metadata；普通 clean iterator helper 也不能因此被误判为 legacy iterator-state 调用。legacy iterator-local state path 已删除；不能进入 clean vref slot 或 zero-cost iterator EH layout 的 path 应诊断为 unsupported boundary。
- 当前修正：iterator-local exception propagation helper 已随 legacy iterator-local state 删除。zero-cost iterator 的非 `StopIteration` 异常直接通过 iterator EH layout 传播到当前 EH region 或 caller unwinder；zero-cost catch/finally 的临时 state 不再可能生成 iterator-local legacy state，也不会复制到外层 legacy state。
- 当前补充：legacy state candidate 过滤 helper 已退役。`ExceptionAbiContextMixin._legacy_exception_state_for_current_function()` 曾用于在 vref / iterator 迁移期区分 zero-cost catch/finally 临时 state 与真实 legacy function state；随着 vref legacy state、iterator-local state 和 explicit-state iterator propagation 出口删除，普通 lowering 不再传递 candidate state。剩余 guard 直接判断当前函数是否是 authorized legacy ABI，并在目标 helper 可能 unwind 时诊断 unsupported boundary；该 helper 名称已纳入 removed-symbol 门禁，不能恢复为新的 legacy state 授权入口。
- 当前补充：zero-cost call-site cleanup 判定也已集中为 `ExceptionAbiContextMixin._current_function_uses_zero_cost_call_cleanup()`。owned argument cleanup 不再由 `_exc_state is None` 决定；zero-cost catch body 内部即使存在临时 catch state，`fail([1, 2])` 这类 clean direct call 也会为 owned list 实参生成 `call_exception_cleanup` 并在 callee unwind 时释放该实参。operator、constructor、attribute/method call、variant/type-object dispatch 共用同一 helper。
- 当前补充：zero-cost function mode 判定已集中为 `ExceptionAbiContextMixin._mir_function_uses_zero_cost_exception_abi()` / `_current_function_uses_zero_cost_exception_abi()`。参数 clean ABI 标记、函数 entry exception state setup、main uncaught handler 和 personality 注入都通过该 helper 判断当前函数 ABI，不再散落 enum / string name 检查。
- vref iterator protocol 已接入同一主线：`__iter__` / `__next__` 作为 vref protocol surface 进入 clean vtable；`__next__` 在 active EH region 内拆出 raw object 与 clean method pointer，并生成 indirect `invoke`，`StopIteration` 仍由 iterator 专用 landingpad 分流。
- `ExceptionRecord` 安全 alias 传给只读 record-view helper 时可保持 clean ABI：callee 参数必须是 `ExceptionRecord`，且只读取 `message` / `type_id`、做 `type(...)` / `isinstance(...)` 视图操作，或在 caller 可证明唯一用户异常 payload 时读取并本地使用 `payload`；多用户 payload 场景下，`record.payload == None` / `None != record.payload` 这类只判空、不解引用的表达式也按 record-view 处理。多用户 payload 的直接 `unsafe_cast(record.payload)` 可保持 clean 并走动态 payload cleanup；`isinstance(record, MyError)` 或 `type(record) == type(MyError)` 保护的分支内，若 `unsafe_cast(record.payload)` 的目标与 guard 类型一致，也可保持 clean。该分支可以直接终止，也可以只在 guard 内把 payload 派生为普通局部值后继续落出并统一 return。简单局部 bool guard alias 可参与同一证明，例如 `is_my = isinstance(copy, MyError); if is_my: ...`；本地字面量容器索引视图也可使用 `is_my = isinstance(items[0], MyError)` 后再读取 `items[0].payload`。guarded 分支中调用 payload helper 时，会递归检查 helper 内部 `ExceptionRecord` 参数的 payload cast 目标；只有 helper cast 目标与外层 guard 类型一致才保持 clean，mismatched helper 报 unsupported diagnostic。helper 间链式转调会递归合并 use-kind，安全 record-view source 之间的 alias 重新绑定可继续保留 zero-cost；直接 positional / keyword 传参都可识别为只读视图；`read(identity(e))`、`read(identity(identity(e)))`、`raise identity(e)` 或 `raise identity(identity(e))` 这类最终回到同一 record-view 名字的直接 identity-call 链也按 record-view 处理；非递归 identity helper 链、helper 内本地 alias 返回、返回前只做只读 record-view 局部声明、未使用 local function declaration、赋值或表达式语句的 identity helper、所有分支都返回 record-view alias 的简单 `if/elif/else`，以及无绑定且完整覆盖的 `match` 返回值可继续作为当前 catch 的 record-view alias。只更新 alias 后继续 fallthrough 的 `if` / `match` 也可参与证明，合并后只保留所有路径共同确认的 record-view alias，后续统一 return 仍保持 clean。部分分支提前 `return` identity、其它路径继续 fallthrough 的 `if` / `match` 也会按同一控制流结果合并；没有 wildcard 兜底但后续 fallthrough 返回 identity 的 guarded `match` 可保持 clean。record 放入本地 dict/list/tuple literal 后，若容器只做 `len(container)`，或只通过字面量索引链读取元素的 `message` / `type_id`（含 `len(container[...].message)`），也可作为 record-view 临时值保持 clean；字面量索引结果还可以直接传给只读 `ExceptionRecord` helper，或作为 `raise items[...]` 的 record-view 重抛源，同一外层表达式中由多个安全 helper 调用组成的聚合也可保持 clean。未保护 payload helper、动态索引、传出容器元素、容器逃逸、任意非 identity 返回、不确定 alias、自递归/循环递归、仍存在路径不能证明返回 identity 的 match/if、payload 传给 helper 或多个可能用户 payload 的未保护 helper 内容访问现在是 unsupported boundary。
- 当前补充：record 放入本地 dict/list/tuple literal 后，字面量索引结果也可作为 guarded payload cast 的 record-view 表达式。`isinstance(items[0], MyError)` 或 `type(items[1]) == type(MyError)` 保护的终止分支内，cast 目标与 guard 类型一致的 `items[...].payload` unsafe cast 可保持 clean，并继续用动态 payload cleanup 清理其它可能用户异常。guarded 分支内把字面量索引结果传给 `ExceptionRecord` payload helper 也可保持 clean，但会递归检查 helper 内部 payload cast 的目标类型必须和外层 guard 一致。当前进一步允许把这类字面量索引结果先绑定到局部 record-view alias，例如 `item = items[0]` 或 `item = items[0][0]`，再用 `isinstance(item, MyError)` / `type(item) == type(MyError)` 保护后传给 payload helper；alias 来源仍必须是已证明安全的本地字面量容器和 literal index path。若简单 `if` 分支内把该 alias 重新绑定为同一个 catch record-view 或其它已证明 record-view alias，分支后的 helper 调用仍保持 clean；受限 `match` 分支也可做同类 alias 重绑定，但只支持 literal/wildcard case、无模式绑定，且 subject、guard 和分支体必须只做 record-view 安全操作。未保护的容器索引 payload helper、动态索引、复杂 pattern binding、helper cast 类型不匹配或容器真实逃逸会报 unsupported payload access；裸 `copy = e` 这类 record-view alias 仍走 alias 规则，不会被误归类为容器。
- 当前补充：record-view 本地容器也可以整体传给静态可证明只读的 helper，例如 `items = [e]` 后在 `isinstance(items[0], MyError)` 保护分支中调用 `read_first(items: list[ExceptionRecord])`。固定数组构造 `array[ExceptionRecord, N]([e, ...])` 也进入同一安全子集，但只接受元素全部来自已证明 record-view 的 `HirArrayConsExpr`，不把动态来源或默认初始化 array 当作 payload view。callee 必须只通过 literal index path 做 record-view 读取、guarded payload cast 或继续调用同类只读 helper；返回该容器、重绑定参数、动态索引、写入容器或让容器经 helper 逃逸仍会作为 unsupported payload access 拒绝。array by-value 参数的 codegen 同步处理栈数组指针和值数组两种 LLVM 形态，避免 clean invoke 时把 `[N x T]*` 误当作 `[N x T]` 做逐元素 retain。
- 顶层 runtime `callable[...]` / `vref[...]`，以及顶层 `ref` / `cref` 包裹的 callable/vref-bearing 数据，可作为普通数据穿过 clean ABI；`ref[tuple[vref[T]]]`、`cref[tuple[vref[T]]]` 和 `ref[callable[...]]` 这类未动态调用的地址数据已有回归覆盖。vref vtable 已具备 legacy/clean 双 slot layout；clean vref dynamic call 已打开受限路径：clean caller 中，立即构造且 actual method 可静态解析、target 不创建 cleanup 临时对象的 vref 调用会取 clean slot；`HirNameRef` 且 resolved type 为 `vref[T]` 的参数/局部 receiver 也可取 clean slot；direct `ref[vref[T]]` / `cref[vref[T]]` 名字引用的 nullary deref receiver（如 `x().run()`）可取 clean slot；tuple 下标读出 vref 的窄路径也可取 clean slot，包括普通顶层 `tuple[vref[T], ...]` 值、`ref` / `cref` deref 后的 tuple 值、静态下标（如 `items[0].run()` / `x()[0].run()`），以及所有元素都是 `vref` 且 index 不创建 cleanup / 不提前 unwind 的动态下标（如 `items[idx].run()` / `x()[idx].run()`）；从 `HirNameRef` 起始的 vref 字段 receiver 链（例如 `self.item.run()` / `box.item.run()` / `self.holder.item.run()`）也可取 clean slot；从 direct `ref` / `cref` 名字引用 nullary deref 起始的 vref 字段 receiver 链（例如 `box().item.run()`）也可取 clean slot；普通 clean function 返回 `vref` / `ref` / `cref` 且不创建 cleanup 临时对象时也可作为 receiver，例如 `make_runner(p).run()` / `make_box(p)().item.run()`；`new Class(...)` 后立即 deref 的字段 receiver 也有窄 clean 路径，要求 heap object、非 placement、非 array、constructor 支持 zero-cost；constructor 若向外 unwind，会通过已有 payload/object ctor cleanup landing 释放已分配 heap object 并投递到当前 EH region。实参仍要求不创建 cleanup 临时也不在构造前 unwind；`Class` 自身带 `__del__` 或 owned field cleanup 不再阻止这条直接 heap-ref deref 路径，因为它不会在当前表达式中创建 owned class-value temporary。active zero-cost EH region 内会拆出 raw object 与 clean wrapper pointer 并生成 indirect `invoke`，使 clean wrapper 抛出的异常进入本地 landingpad；无 active EH region 但当前函数有 owned local / constructor initialized-field cleanup 时，也会生成 clean indirect `invoke` unwind 到 `function_cleanup_landing`，cleanup 后释放 owned local并用 LLVM `resume` 继续传播；`finally` body 中的基础 vref 参数 receiver 动态调用也可在旧异常 cleanup 期间生成 clean indirect `invoke`，并在新异常覆盖旧用户异常前清理旧 payload。clean wrapper 不再桥接 legacy actual method；若 clean slot 对应 actual 仍是 legacy signature，会生成 clean unsupported stub，避免 clean 热路径重新分配本地 legacy exception state。explicit caller、更深层/复杂 ownership 的 nested vref-bearing 数据、返回 class value 并形成需要 cleanup 临时对象的函数调用结果字段、实参需要 cleanup 或可能在构造前 unwind 的 `new` receiver、复杂 receiver 表达式、嵌套 dynamic-ABI storage 或复杂 owned 实参 cleanup 的 vref target 和更复杂 ownership 场景仍保守，等待 vref receiver 分析与 cleanup landing 设计继续扩展。runtime callable 参数和局部 clean callable 变量已可按 clean ABI 间接调用；clean callable value 必须指向 clean target，legacy explicit target 需要迁移或诊断为 unsupported boundary，不再由 clean thunk 分配局部 `ExceptionState` 桥接。active EH region 内会拆出 `callable_code` / `callable_env` 并生成 indirect `invoke` 进入本地 handler，函数级 cleanup 场景会 unwind 到 cleanup-only landing；简单 return-through-finally 场景会进入 `zero_finally_cleanup`，执行 `finally` 后释放 callable env / owned local并继续传播；`finally` body 中的 clean callable 参数调用可用新异常覆盖旧异常并清理旧用户 payload。zero-cost-safe 的 by-ref captured callable value 已可作为 clean callable 参数/局部/返回值和常见动态分派实参使用；legacy callable storage、tuple 等未迁移元素级 storage、以及和 constructor cleanup / 捕获环境 ownership 组合的动态调用仍保守。普通编译期函数 alias 不应因此被强制保留 callable ABI。
- 当前补充：clean function call result 作为 vref receiver 时，实参中的受控 runtime kwargs 展开也已进入 clean 主线。语义阶段会把 `make_runner(**make_kwargs()).run()` 改写为从 clean helper 返回的 `dict[str, T]` 中按静态 key 取值；该 subscript value 不含 owned cleanup，kwargs dict 临时值会在 `make_runner` 或 vref wrapper unwind 时通过 call-site cleanup 释放。因此 caller 可保持 zero-cost personality signature，取 clean vref slot 并生成 indirect `invoke`。同一受控 kwargs 模型已扩展到下方列出的 `new Class(...)` receiver 和返回 owned `list/dict` vref-storage container 的 receiver helper；更复杂的 owned receiver 实参、mixed/legacy target 和复杂 temporary cleanup 仍保持保守。
- 当前补充更新：`new Class(...)` 后立即 deref 的 vref 字段 receiver 已收缩受控 runtime kwargs 边界。`new Box(**make_kwargs())().item.run()` 中，若 kwargs helper 返回 `dict[str, vref[T]]`、value 是非 owned vref、helper targets 全部支持 zero-cost，则 constructor 以 clean `invoke` 执行，后续字段 vref receiver 继续取 clean slot；kwargs dict 临时值在 constructor 或 vref wrapper unwind 时通过 call-site cleanup 释放。callable/owned kwargs value、返回 owned container 的 receiver helper、mixed/legacy target 和更复杂 temporary cleanup 仍保持保守。
- 当前补充更新：返回 owned vref-storage container 的 receiver helper 也收缩到同一受控 kwargs 模型。`make_items(**make_kwargs())[0].run()` 中，若 `make_items` 返回 `list[vref[T]]` 或 key 安全的 `dict[..., vref/tuple-vref storage]`、kwargs value 是非 owning vref storage（如 `vref[T]` 或 `tuple[vref[T], ...]`）、helper targets 全部支持 zero-cost，则 caller 保持 clean personality，返回 container 临时值和 kwargs dict 都在 vref wrapper unwind 时清理。callable/owned kwargs value、mixed/legacy target 和更复杂 temporary cleanup 仍保持保守。
- 当前补充：受限 `new Class(...)` vref 字段 receiver 的 vref method 嵌套 owned 实参 cleanup 已覆盖 active handler 和 cleanup-only 两条路径。`new Box(vref[Runner](p))().item.use([[1]], {2: [3]})` 会取 clean slot，wrapper unwind 时释放内部 list / 外层 list/dict；无本地 handler但当前函数有 owned local 时，cleanup 发生在 `function_cleanup_landing`，随后 `resume` 给调用方。
- 当前补充：direct `ref[vref]` / `cref[vref]` deref receiver 的 vref method 嵌套 owned 实参 cleanup 已覆盖 active handler 和 cleanup-only 两条路径。`slot().use([[1]], {2: [3]})` 会取 clean slot，wrapper unwind 时释放内部 list / 外层 list/dict；无本地 handler但当前函数有 owned local 时，cleanup 发生在 `function_cleanup_landing`，随后 `resume` 给调用方。
- 当前补充：顶层 `tuple[vref...]` 参数 receiver 的 vref method 嵌套 owned 实参 cleanup 已覆盖 active handler 和 cleanup-only 两条路径。`items[i].use([[1]], {2: [3]})` 会在静态/动态 tuple 下标 case 中取 clean slot；wrapper unwind 时释放内部 list / 外层 list/dict，cleanup-only 路径再 `resume` 给调用方。
- 当前补充：clean function / method 返回的 `tuple[vref...]` receiver 也已覆盖 vref method 嵌套 owned 实参 cleanup。`make_items(p)[i].use([[1]], {2: [3]})` 与 `box.get_items()[i].use([[1]], {2: [3]})` 会在返回值 tuple 下标 case 中取 clean slot；active handler 和 cleanup-only 路径都释放内部 list / 外层 list/dict。
- 当前补充：clean helper 返回的第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` storage receiver 也已覆盖 vref method 嵌套 owned 实参 cleanup。`make_list(p)[0][i].use([[1]], {2: [3]})` 与 `make_dict(p)[key][i].use([[1]], {2: [3]})` 会保留 tuple 内 vref metadata；active handler 路径释放调用点实参和返回 storage local，cleanup-only 路径释放实参、返回 storage local 与函数局部 guard 后 `resume`。
- 当前补充：普通 vref 字段 receiver 的 vref method 嵌套 owned 实参 cleanup 已覆盖 active handler 和 cleanup-only 两条路径。`self.item.use([[1]], {2: [3]})` 与 `self.holder.item.use([[1]], {2: [3]})` 会取 clean slot，wrapper unwind 时释放内部 list / 外层 list/dict；无本地 handler但当前函数有 owned local 时，cleanup 发生在 `function_cleanup_landing`，随后 `resume` 给调用方。
- 当前补充：普通 class 字段中的 `tuple[vref...]` receiver 也已覆盖 vref method 嵌套 owned 实参 cleanup。`self.items[i].use([[1]], {2: [3]})` 与 `self.holder.items[i].use([[1]], {2: [3]})` 会在 tuple 动态下标 case 中继续取 clean slot；active handler 路径释放内部 list / 外层 list/dict 后 `cy_rethrow`，cleanup-only 路径进入 `function_cleanup_landing` 后 `resume` 给调用方。
- 当前补充：direct `ref[tuple[vref...]]` / `cref[tuple[vref...]]` deref receiver 也已覆盖 vref method 嵌套 owned 实参 cleanup。`slot()[i].use([[1]], {2: [3]})` 会在 tuple 动态下标 case 中继续取 clean slot；active handler 和 cleanup-only 两条路径都释放内部 list / 外层 list/dict，cleanup-only 路径再 `resume` 给调用方。
- 当前补充：vref dynamic method 的普通 value 实参已覆盖 clean helper call，例如 `x.add(seed())`。在 active zero-cost EH region 中，helper call 本身可走 clean `invoke`，随后 vref clean slot indirect `invoke` 仍进入同一 landingpad，caller 不退回 hidden `ExceptionState*`。
- 当前补充：无本地 handler 但存在 owned local cleanup 时，vref dynamic method 的 helper 实参与 vref call 本身都会接入 function cleanup-only landing。helper 抛出或 vref wrapper 抛出都会先释放当前函数 owned local，再用 LLVM `resume` 继续传播；no-unwind helper 保持普通 `call`。这条 cleanup-only 路径已覆盖基础 `vref` 参数 receiver、顶层 `list[vref]` 元素 receiver，以及第一层 `dict[..., tuple[vref...]]` 取出 tuple 后再下标的 receiver；更复杂 receiver 仍按 clean vref receiver 边界推进。
- 当前补充：clean vref dynamic method 的顶层 owned container 实参已接入 zero-cost cleanup。`x.use([1])`、`items[0].use([1])` 和 `items[key][idx].use([1])` 会为 list literal 实参登记隐藏 cleanup slot；后两者覆盖顶层 `list[vref]` 元素 receiver 和第一层 `dict[..., tuple[vref...]]` tuple 下标 receiver。`x.use([1], {2: 3})`、`items[0].use([1], {2: 3})` 和 `items[key][idx].use([1], {2: 3})` 这类多个顶层 owned container 实参也会逐个登记 cleanup。vref wrapper 正常返回时释放这些临时对象，storage receiver normal path 已有回归锁住；wrapper 抛出时先进入 `call_exception_cleanup` 按 cleanup stack 释放实参，再 `cy_rethrow` 给外层 landingpad 匹配。无本地 handler 但当前函数有 owned local 时，同类 storage receiver 多 owned 实参会进入 `function_cleanup_landing`，同时释放调用点临时实参和函数局部 cleanup 后 `resume` 给调用方。
- 当前修正：基础 nested container cleanup 已补齐 container-element destructor wrapper。`list[list[int64]]` 这类嵌套 container 被作为 clean vref 实参时，外层 list cleanup 会先遍历元素并释放内层 list，然后释放外层 list；顶层 `list[vref]` 元素 receiver 与第一层 `dict[..., tuple[vref...]]` tuple 下标 receiver 传入 `list[list[int64]]` / `dict[int64, list[int64]]` 实参时，也会在异常路径和正常路径使用同一 cleanup 子图。返回 `vref` 的 clean function / method call result 作为 receiver 时，同类 `make_runner(p).use([[1]], {2: [3]})` / `holder().get().use([[1]], {2: [3]})` 也会先释放内部 list，再释放外层 list/dict；无本地 handler 但存在 owned local cleanup 时，同一子图位于 `function_cleanup_landing`，随后 `resume` 给调用方。`dict[int64, list[int64]]` value cleanup 会先释放内层 list；`list[tuple[list[int64]]]` / `list[tuple[dict[int64, int64]]]` / `list[tuple[set[int64]]]` 会为 tuple 元素生成 owned tuple destructor，并清理 tuple 内的 runtime container。`set[Item]` 的元素析构委托给 runtime `cy_set_free` 注册的 element destructor callback，codegen 不额外遍历 set 元素，避免 runtime 已拥有元素析构语义时发生双析构。异常路径和正常路径使用同一 cleanup 语义。
- 当前补充：vref dynamic method 的顶层 clean callable 参数已覆盖 function cleanup-only 场景。caller 传 clean callable value，vref wrapper 取 clean slot，actual method 内部 indirect `invoke` callable target 抛出的异常可经 wrapper 传播回 caller cleanup landing，先释放 owned local 再 `resume`。
- 当前补充：顶层 `list[vref[T]]` 与 `dict[K, vref[T]]` 已进入受限 clean dynamic dispatch 主线。`list[vref]` / `dict[..., vref]` 参数、返回值和返回后保存到局部变量的路径可保持 clean signature；active `try/except` 中的 `items[idx].method()` / `items[key].method()` 会取 clean vref slot 并生成 indirect `invoke`，异常进入本地 handler；`for item in items:`、`for idx, item in enumerate(items)`、`for item in items.values():` 和 `for key, item in items.items():` 这类 loop target receiver 也会保持 clean indirect `invoke`；保存后的 `iter(list[vref])`、`iter(dict.values())`、`iter(dict.items())` iterator loop target 也已接入同一 clean vref receiver 主线。第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 取出 tuple 后再动态下标的 receiver 也可取 clean slot，例如 `items[i][j].method()` / `items[key][j].method()`；对应 direct loop、enumerate、dict values/items loop 和 saved iterator loop target 也已保持 clean indirect `invoke`。method-result direct-chain 已进一步覆盖 nested `list[list[tuple[vref...]]]` / `dict[..., list[tuple[vref...]]]`。index/key 表达式必须不创建 cleanup 临时；普通 helper call 可 unwind 并走已登记 receiver cleanup；dict key 类型不能含 runtime callable/vref dynamic ABI；缺 key 语义不是本切片的 catchable EH 范围；其它更复杂 nested vref storage 仍逐项推进。
- 当前修正：普通 class-as-interface 的 `@interface` method default body 现在允许进入 zero-cost fast-path 判定，避免接口类自身作为 runtime actual 时把 clean callable 参数 metadata 清空；class-as-interface vref clean wrapper 可和 Protocol vref 一样使用 clean callable layout。
- 当前修正：普通 class-as-interface 的 `vref[Base]` 参数 receiver dynamic call 已可保持 clean EH。thrown-name 分析会从 `vref` target 推导 runtime actual methods，合并 actual method 的 thrown set，使调用方 `try/except` 可证明覆盖 `x.fail()` 这类动态调用；无本地 handler但可能向外 unwind 的 clean vref call 会生成 cleanup-only landingpad 并 `resume`，避免 wrapper 抛出的 C++ carrier exception 越过调用方 handler。
- 当前补充：vref protocol magic methods（`__len__` / `__getitem__` / `__setitem__` / `__iter__` / `__next__`）已作为协议 surface 进入 vtable，即使未显式标记 `@interface`；zero-cost sequence / iterator lowering 可在 active EH region 内拆出 raw object 与 clean method pointer 并生成 indirect `invoke`。explicit ABI caller 不再取 clean vref protocol slot 后通过 mixed bridge 写回 `ExceptionState`；vref method / sequence / iterator 回到明确 unsupported boundary 或保留的 legacy inventory，而不是通过 clean-to-explicit mixed bridge。clean wrapper 调 clean actual method时使用直接 `call` / `ret`，由 zero-cost 调用点的 indirect `invoke` 负责异常边和 cleanup；legacy slot 只保留 erased layout 形状和 slot count，entry 为 null，不再生成旧 `ExceptionState*` 兼容 stub。runtime actual method 与 interface slot 同签名、return 不是 variant/union 且已是 clean signature 时，clean wrapper 会直接调用 runtime actual method，不再绕过 explicit interface-slot shim；需要 slot instance 做签名/default/return 适配的路径仍保守保留 shim/bridge。variant/union return 的 slot instance 可能携带 selected-index/closed-slot body 适配，不能仅按 ABI 签名等价删除。
- 当前修正：vref sequence / iterator clean-slot 判定与 type-object static table fast path 已改为检查 callee 实际 lowering mode，而不是依赖当前 caller 是否持有旧 `_exc_state`。因此 zero-cost caller 不会把 explicit ABI actual method 误判为 clean ABI；clean vref wrapper 不再通过本地 legacy state bridge 调 legacy actual，未迁移 actual 应生成 clean unsupported stub。explicit-state caller 中的 type-object static / constructor table fast path 会检查 case 是否可能 unwind；若可能 unwind，则退回 per-case dispatch 或 unsupported boundary，clean-to-explicit mixed bridge 不再作为兜底出口，避免裸 indirect `call` 绕过旧 handler。
- 简单 return-through-finally 的 runtime callable 调用已接入 clean indirect `invoke`：lowering 阶段保留当前 HIR function 上下文，使 `try: return f(...) finally: mark()` 能识别 `f` 是 clean callable 参数或由 clean target 初始化的局部 callable 变量；`f(...)` unwind 到 `zero_finally_cleanup`，执行 `finally` 后继续传播给外层 handler，caller / target / handler 均不需要 hidden `ExceptionState*` 或 `call_exc_flag`。基础 clean vref receiver 的 return / loop-exit 表达式也已接入同一主线，例如 `try: return item.run() finally: mark()` 和 `try: item.run(); break/continue finally: mark()`。若没有同函数父 EH region，cleanup landing 会使用进入 try/finally 前保存的 cleanup snapshot，在 `resume` 前释放当前函数 pending owned local / callable env。
- 受限 zero-cost class 的顶层 callable 字段已迁移到 clean storage：class LLVM layout 会为对应字段使用 clean callable value type，MIR 字段 GEP/load/store/cleanup 会传播 `callable_abi=clean`，`new Class(function)` 生成 clean callable thunk，字段读到局部后可在本地 `try/except` 中生成 clean indirect `invoke`。constructor 中 clean callable 参数写入字段后再抛异常的路径已覆盖，字段 store 会复制 captured env，构造失败 cleanup 会分别释放参数槽和已初始化字段的 owner。本地 `list[callable]` literal 在所有元素都是 clean callable value 时会携带 clean 元素 ABI metadata；显式注解的空 `list[callable] = []` 也可作为 clean list，后续 `append(clean callable)`、list get/cleanup 与 `values[0](...)` 使用 clean callable layout。顶层 `list[callable]` 参数在 clean 函数中也会作为 clean element layout 进入 MIR，callee 内取元素调用可保持 clean indirect `invoke`；direct list-nested callable storage 会沿 `list -> ... -> list[callable]` 递归传播 clean metadata，`list[callable]` slice / concat 后也会继续保留 clean 元素 ABI。本地 `tuple[callable]` literal、顶层 `tuple[callable]` 参数和 clean helper 返回的顶层 `tuple[callable]` 会保留 per-element clean callable ABI metadata，静态下标、direct loop 和保存 iterator loop 中的 callable 调用都可保持 clean indirect `invoke`；`tuple[list[callable]]` 与 `dict[..., tuple[list[callable]]]` 会继续把 tuple 元素里的 list callable ABI 传播到 tuple/list/dict 下标、copy/retain 和 cleanup。顶层 `dict[..., callable]` value storage 会保留 clean callable value ABI metadata，dict value 下标调用可保持 clean indirect `invoke`；`dict[..., dict -> ... -> dict[..., list -> ... -> list[callable]]]` direct dict/value-list storage 会把 clean metadata 传播到 value list、下一层 list 或 inner dict。direct `for f in values.values()`、`for _, f in values.items()`、`for item in values.items()` 与对应 saved dict view iterator 会把 clean value/list/dict metadata 传播到 loop target 或 items tuple target。`dict[callable, ...]` key 和 direct `set[callable]` element 是 hashability unsupported boundary：runtime callable 不定义稳定 hash/equality，因此由语义/typeflow 层拒绝，不作为 legacy ABI 迁移目标；legacy callable storage 和更复杂 constructor cleanup / ownership 组合仍保守。
- clean callable value metadata 已补齐若干主线传播：module-level function alias storage 可声明为 clean callable；`list[callable]` 元素取出后赋给局部 callable 会继续保留 clean ABI；所有元素均 clean 的 `tuple[callable]` 动态下标会把 clean ABI 合并到结果变量；clean callable thunk 会按 expected callable signature 适配返回值，例如把窄 `int64` 返回值 box 成 `variant[int64, str]`。
- clean callable thunk 不再支持跨 ABI target bridge：无捕获函数值可以生成 clean callable thunk，但目标函数若仍带 hidden `ExceptionState*`，backend 会直接拒绝生成 clean thunk，不再分配本地 state 后检测 flag 再 `cy_throw`。legacy callable thunk 的生成路径也已禁用；同一个 target 不应再同时依赖 clean thunk 和 legacy explicit target bridge。传入 legacy callable storage 或 explicit callable 参数时不能继续靠 backend 生成 legacy thunk 放行，后续应从 legacy storage 本身继续迁移到 clean callable ABI，或在 lowering / codegen 边界诊断为 unsupported。
- clean callable local / param 后续重绑定主线已收口：`f: callable[...] = clean_target`、`f: callable[...] = helpers.clean_target` 或 clean callable 参数后续接收 zero-cost-safe 的 by-ref captured callable result 时，slot 继续保持 clean layout，调用点直接使用 clean thunk/value，不生成 `legacy_callable_exc_state` 或 legacy-to-clean adapter。只有后续 source 是实际 legacy callable result 时，support scanner 才会从声明开始把 `f` 视为 legacy callable slot，并保留 `legacy_callable_boundary` metadata 作为库存/诊断信息；当前函数保持 clean signature，但实际 `f(...)` 调用不会再用局部 `legacy_callable_exc_state` 桥接，而是作为 unsupported boundary 拒绝，直到该 source/storage 迁移到 clean callable ABI。当前 runtime callable legacy value bridge 已删除：MIR value 标记、legacy callable-return source 或 raw callable storage element 都不再授权 zero-cost caller 分配 `legacy_callable_exc_state`；普通参数重绑定也不应通过 clean-to-legacy callable adapter 重新引入 mixed ABI 调用路径。
- 当前更新：zero-cost caller 调用仍是 legacy explicit ABI 的普通 direct / attribute-style / operator / sequence protocol / variant member callee 时，不再分配局部 `ExceptionState` bridge，也不再追加 hidden-state 参数。constructor call 和 class assignment helper 同样不再通过 static bridge 放行。对应 callee 必须先迁移到 clean ABI，或由 support scanner / unsupported boundary 拒绝；这避免普通 static call 继续把旧 explicit-state ABI 作为迁移出口。legacy explicit ABI 的 iterator `__next__` 仍是独立边界：它不使用普通 legacy bridge，而在 iterator 专用 lowering 中处理 `StopIteration` 分流。
- 当前更新：函数级 zero-cost support scanner 不再把“可静态解析”作为放行 legacy explicit callee 的理由。direct name call、constructor call、array element default constructor、attribute-style call、variant method case、type-object static method case 和 imported-source function symbol 若目标仍是 legacy explicit ABI，都应被视为 unsupported boundary，直到该目标能 clean-lower。dynamic callable/vref dispatch、runtime kwargs、缺少精确 ABI metadata 的 sidecar-only 路径继续按各自 clean ABI / unsupported 边界推进。
- owned list/dict/set 本地变量在受限普通 `try/except` 中已可保持 clean ABI：active zero-cost try body 内的 direct raise 只清理当前 try scope，不提前释放 try 外层声明且 handler 仍要读取的容器。顶层基础 `list/dict/set` 参数与返回值也已具备受限 clean signature；元素、key/value 不能包含 dynamic callable/vref ABI。元素是 zero-cost-safe class value 时，即使需要析构 cleanup，也可作为 `list[Item]` / `dict[int64, Item]` / `set[Item]` 这类参数进入 clean signature，参数 clone 与调用点临时 container 会通过现有 cleanup 子图释放。runtime container element 的判定已递归到 nested container：`list[list[Item]]` / `dict[int64, list[Item]]` 这类不含 dynamic callable/vref ABI、叶子 class value 可 clean 的签名也可保持 clean ABI；`list[tuple[list[Item]]]` 这类 tuple element container 会通过 tuple destructor wrapper 清理内层 storage，也可保持 clean signature。顶层 `tuple[list[Item]]` 参数/返回值也已进入 clean ABI：参数 ownership 转入 callee 参数槽，返回值由 caller 保存后的 cleanup slot 释放。`variant[tuple[list[Item]], int64]` 这类 variant 包裹已支持 owned tuple/container 的临时参数、命名参数和返回值也可保持 clean ABI；variant value-boundary retain 会按 active tag 复制需要 ownership 的 member，variant destroy 会按 active tag 释放 tuple/list。含 raw runtime callable storage 的顶层 variant 仍作为 opaque data 通过 clean 边界，不在 variant retain/destroy 中触碰内部 legacy callable layout。其它需要 cleanup 的复杂元素仍按各自边界推进。对应 value-boundary clone 已覆盖普通 `call`、zero-cost `invoke`、store 和 return，`dict[str, int64]` 这类 runtime keyword unpack 辅助值可在用户异常构造路径中保持 clean ABI。
- clean constructor call 的 owned container 实参已接入调用点 cleanup。`Box([1, 2])` 这类构造调用在 `__init__` 抛异常时，不再让 caller 直接跳到 handler 或外层 unwinder；而是先进入 `call_exception_cleanup` 或 `function_cleanup_landing` 释放已经创建的 list 实参，再 rethrow/resume。这个逻辑位于 constructor call 统一入口，因此变量声明构造、表达式构造、assignment 构造和 legacy explicit constructor bridge 可复用同一 cleanup 行为。函数/方法/构造器入口的 by-value `list/dict/set` 参数本地 clone 也已登记 cleanup，direct raise 会先释放参数 copy 再进入 `cy_throw`。
- operator overload call 的 owned container 实参已接入调用点 cleanup。用户 `__add__` / 其它 operator overload 若接收 `list/dict/set/tuple/callable` 等 owned RHS，zero-cost caller 会先 spill 到 cleanup slot；operator callee unwind 时先释放实参，再 rethrow/resume。这样 operator lowering 不再绕过 direct call 的 owned argument cleanup 规则。
- type-object constructor table call 也复用 owned argument cleanup 规则。non-owned variant result 和 owned-result vref construction 都可在 case may-unwind 且存在 cleanup 风险时生成 boxed helper `invoke`；owned-result vref construction 例如 `vref[Interface](t([1, 2], True))` 会在 dynamic constructor call 前 spill list 实参到 cleanup slot；constructor unwind 时，cleanup landing 同时销毁 hidden owned result carrier 和 list 实参，然后 rethrow 到本地 handler 或外层 unwinder。普通 variant result 的 `type[Interface]([1, 2], True)` 也会在 helper unwind 时先释放 list 实参，再向调用方 handler 传播。catch body 中的 direct owned-result vref construction 也已保持 clean：support scanner 会从 type-object constructor cases 推导 actual constructor thrown set，并把无 protocol target 的 builtin `len(...)` 作为 no-unwind builtin 处理；因此 constructor 抛出的新异常会先经过 call-site cleanup，再通过 per-catch cleanup 清理旧用户 payload并交给外层 handler。
- attribute-style static call 与 type-object static call 也复用 owned argument cleanup 规则。普通 `@staticmethod` call、variant static case 和 type-object static fallback case 会在调用前 spill owned 实参，normal return 后释放；callee unwind 时先执行实参 cleanup，再 rethrow/resume。type-object static witness table direct-call 已接入同一 cleanup 模型：no-unwind 或无 cleanup 风险时保留普通 indirect `call`；当前函数已有 pending cleanup、active handler cleanup 或本次 owned 实参需要 cleanup 且 case 可能 unwind 时，table call 会生成 indirect `invoke` 到对应 cleanup landing，正常路径仍在 done block 释放 owned 实参。cleanup slot 的 `alloca` 统一放在函数 entry block alloca 区，避免 landing block 早于 case block 翻译时丢失变量绑定。
- 析构函数抛异常策略已按当前主线语义收紧：normal cleanup 中 `__del__` direct `raise` 和 direct 普通 helper 抛异常可以传播到外层 handler；已有异常正在 active unwind 时，destructor 再抛异常按 C++ 风格 terminate。constructor、runtime callable、vref/interface dispatch、递归 helper 和未知调用仍由语义层拒绝，避免在 clean dynamic-dispatch ABI 和完整析构语义定义前引入未审计 double-exception 边界。
- 变体、析构、复杂 cleanup、完整 `finally` 仍是高风险迁移区。

## 本次性能试验确认的结论

本 TODO 的直接触发点不是抽象的“异常机制应该更现代”，而是明确的热路径性能证据。

在 Fibonacci 对比中，primitive arithmetic inline 后仍与 C++ 有差距；当临时禁用当前异常传播 ABI，生成干净函数签名、移除 hidden `ExceptionState*` 参数和调用后 flag check 后，性能明显接近甚至超过同机 C++ baseline 的部分结果。这说明：

- `_add_int64_int64` / `_sub_int64_int64` 之类 primitive helper 不再是主要矛盾。
- 当前显式异常状态传播会污染每一个可能抛异常的普通调用。
- 即使源码中的异常分支处于冷路径，当前 ABI 仍会让正常递归路径为异常付费。
- LLVM 难以把这种手写 flag propagation 优化成 C++ 异常那种表驱动 unwind 模型。

因此后续不能只靠 no-throw 分析、Fibonacci 特判或继续扩大 fast path。最终目标必须是把 Cy 的异常底层机制改成 zero-cost exception：正常路径不携带异常状态，不检查异常 flag；只有真正发生异常时才通过 unwinder 离开当前栈帧，并在 landingpad 上执行 catch / cleanup / finally。

## 实际修改路线图

下面是后续实现时建议采用的工程路线。它比阶段列表更偏向“改哪些代码、每步交付什么”，用于真正动手时拆 PR / commit。

### Step 1. 锁住热路径回归哨兵

修改目标：

- 固定 `fibonacci.cy`、小函数递归、无 handler 普通函数调用的 O1/O2/O3 IR 形态。
- 测试只检查目标函数体，避免 `main` 的顶层 uncaught handler 造成误判。
- 将性能对比命令和代表性结果写入 `records.md`。

重点文件：

- `tests/integration/test_optimization_cli.py`
- `tools/compare_fibonacci_perf.py`
- `records.md`

验收标准：

- `define i64 @fibonacci(i64 %n)` 这类热函数签名无 hidden exception state。
- 热函数体内无 `__cy_legacy_exc_state`、`call_exc_flag`、异常 flag load/store。
- 如果存在 `raise` 冷分支，异常对象构造不应阻止 LLVM 优化递归热路径。

### Step 2. 收敛显式 ABI 入口

修改目标：

- 所有旧 `ExceptionState*` 的使用必须经过集中 helper。
- 禁止新增手写 hidden 参数 patch、手写 flag check、手写 exception state slot。
- mixed ABI 的回退规则必须显式，不能让 C++ carrier exception 越过旧 flag-based handler。

重点文件：

- `cyc/mir/exception_abi.py`
- `cyc/mir/functions.py`
- `cyc/mir/expression_calls.py`
- `cyc/mir/call_attr.py`

验收标准：

- `rg "__cy_legacy_exc_state|call_exc_flag|ExceptionState" cyc` 的每个结果都可归类为旧 ABI 集中入口、兼容边界或待迁移 TODO。
- zero-cost 函数不会被旧 ABI helper 误 patch。

### Step 3. 固定 runtime unwinder ABI

修改目标：

- 把 Cy 异常对象、C++ carrier exception、personality、throw/rethrow、begin/end catch、caught field reader 集中到 runtime EH ABI。
- MIR 和 codegen 不直接猜 runtime 布局，只调用 ABI helper。
- 内建异常和用户异常 payload 的 ownership 规则写成可测试行为。

重点文件：

- `cyc/eh_abi.py`
- `cyc/codegen/eh.py`
- `support/eh.cpp`
- `tests/unit/test_codegen_eh.py`
- `tests/integration/test_exception_integration.py`

验收标准：

- object/executable link 测试可真实 throw/catch/rethrow。
- caught exception 可读回 `type_id`、`message`、`payload`。
- uncaught exception 进入统一 diagnostic/trap，不暴露 C++ carrier 文案。

### Step 4. 让 MIR 一等表达 EH

修改目标：

- `invoke`、landingpad、catch dispatch、cleanup、resume、throw、rethrow 都必须是 MIR 概念。
- codegen 只负责把 MIR EH 结构翻译成 LLVM EH IR。
- 普通 call lowering 中不再临时拼异常边。

重点文件：

- `cyc/mir/eh.py`
- `cyc/mir/ir.py`
- `cyc/mir/exceptions.py`
- `cyc/codegen/functions.py`
- `cyc/codegen/eh.py`

验收标准：

- MIR unit test 能断言 EH region / landing / catch / cleanup 结构。
- LLVM verifier 通过。
- 无 EH 普通函数不生成 personality / landingpad。

### Step 5. 全面接入 EH-aware call builder

修改目标：

- function、method、constructor、sequence protocol、非 vref iterator protocol、variant method dispatch 等调用路径统一经过 call/invoke builder 或专用 EH-aware helper。
- active EH region 内生成 `invoke`，普通热路径生成干净 `call`。
- 暂不迁移路径必须写明边界，例如 callable、vref、destructor cleanup；iterator `StopIteration` 必须继续走专用 landingpad 分流，不能按普通异常调用迁移。

重点文件：

- `cyc/mir/expression_calls.py`
- `cyc/mir/constructors.py`
- `cyc/mir/class_assign.py`
- `cyc/mir/sequence_loops.py`
- `cyc/mir/variants.py`
- `cyc/mir/lifetimes.py`

验收标准：

- `try` 内可抛 direct call / method call / constructor call / protocol call 都能 unwind 到本地 handler。
- `try` 外热路径没有多余 `invoke` 或 EH metadata。

### Step 6. 补齐语言语义核心

修改目标：

- `raise BuiltinException(...)`、`raise UserException(...)`、bare `raise`、`raise e` 统一走 zero-cost EH。
- `except BuiltinException as e` 绑定兼容 record。
- `except MyError as e` 绑定 typed payload ref；当前 ref 只保证在 handler 生命周期内有效，逃逸返回先作为 unsupported boundary。
- `try/finally` 覆盖 normal、return、break/continue、unwind、override 路径。

重点文件：

- `cyc/mir/exceptions.py`
- `cyc/mir/control_flow.py`
- `cyc/mir/cleanup.py`
- `cyc/mir/lifetimes.py`
- `tests/integration/test_exception_integration.py`
- `tests/integration/test_heap_lifecycle_integration.py`

验收标准：

- catch body 正常落出、return、重抛、新异常覆盖旧异常都不泄漏 payload。
- finally 的控制流行为与 `docs/grammar.md` 一致。
- 简单 finally 不再强制回退旧 explicit ABI。

### Step 7. 迁移高级边界并删除旧默认路径

修改目标：

- iterator、container、variant、vref、callable、module lifecycle 分别完成 ABI 设计和迁移。
- 删除普通函数默认 hidden `ExceptionState*` 注入。
- 旧 explicit ABI 只保留为必要兼容 shim，最终尽量移除。

重点文件：

- `cyc/mir/iterator_loops.py`
- `cyc/mir/sequence_loops.py`
- `cyc/mir/variants.py`
- callable / vref lowering 相关模块
- module init/fini lowering 相关模块
- `docs/compiler-pipeline.md`
- `docs/mir.md`
- `docs/grammar.md`

验收标准：

- 全量异常、生命周期、iterator、sequence、variant 测试通过。
- 普通 O1+ IR 不出现旧异常状态传播符号。
- Fibonacci 和小函数递归性能保持接近 clean ABI baseline。

## 目标模型

普通热路径：

```llvm
%value = call i64 @fibonacci(i64 %n)
```

需要本函数处理异常或 cleanup 的调用点：

```llvm
%value = invoke i64 @may_throw(i64 %x)
    to label %normal
    unwind label %landing
```

landingpad 进入 catch/cleanup：

```llvm
%lp = landingpad { ptr, i32 }
    cleanup
    catch ptr @__cy_typeinfo_ValueError
```

未匹配异常继续传播：

```llvm
resume { ptr, i32 } %lp
```

目标链路：

```text
source raise / throwing call
-> MIR throw/invoke
-> LLVM invoke/landingpad/resume
-> runtime unwinder
-> catch dispatch / cleanup
-> normal handler or resume
```

## 实施原则

- 先收敛旧 ABI 边界，再替换机制。
- 所有 hidden state 注入、调用参数 patch、调用后 flag check 必须集中在少数 helper。
- MIR 必须一等表达 EH 控制流，不把异常边藏在普通 `Opcode.CALL` 的 metadata 中。
- 每个函数和调用点必须能说明自己属于 explicit ABI、zero-cost ABI，还是保守回退。
- runtime ABI 细节集中在 `cyc/eh_abi.py`、`cyc/codegen/eh.py`、`support/eh.cpp`。
- zero-cost EH 行为优先用 object/executable link 测试验证，不依赖 JIT 对 C++ unwinder 的不稳定支持。
- 每个阶段完成后更新 `records.md`，记录关键命令、IR 形态和性能数据。

## 阶段依赖与落地顺序

这个 TODO 不适合一次性大替换。推荐按下面顺序推进，每一步都要求保留旧语义测试，通过后再扩大覆盖面。

1. **A0 固定基线**：先把 Fibonacci、小函数调用、简单 `try/except` 的 IR 形态和性能记录下来。没有基线就无法判断后续是优化还是误伤。
2. **A1 收紧旧 ABI 边界**：先把 hidden state、调用参数追加、调用后 flag check 收敛到集中入口。此阶段应尽量不改变语义，只减少后续迁移的搜索面。
3. **A2 固定 runtime EH ABI**：先把 `cy_throw`、`cy_rethrow`、`cy_begin_catch`、`cy_end_catch`、caught field reader、typeinfo 和 payload ownership 定住，避免 MIR/codegen 各自猜 runtime layout。
4. **A3 完整 MIR EH 表达**：用 MIR 一等结构表达 `invoke`、landingpad、catch dispatch、cleanup、resume。codegen 只消费这些结构，不在普通 call lowering 中临时拼 EH。
5. **A4 统一 call/invoke builder**：所有 function/method/constructor/protocol call 都必须经过 EH-aware helper。active EH region 内生成 `invoke`，普通热路径保持干净 `call`。
6. **A5 迁移 `raise` / catch binding / rethrow**：把语言核心异常操作切到 runtime unwinder，并把 payload ownership、catch binding 生命周期、bare rethrow 和 `raise e` 规则锁住。
7. **A6 补齐 `finally`**：把 normal、return、break/continue、unwind、override 五类离开路径统一到 cleanup action，不再靠局部特判维持语义。
8. **A7 迁移高级边界**：iterator、container、variant、vref、callable、module lifecycle 单独推进，因为它们涉及动态分派、ownership 和特殊控制流。
9. **A8 删除旧显式 ABI 默认路径**：只有当前面边界都完成后，才删除默认 `ExceptionState*` 注入和 flag dispatch，避免长期双机制维护。

跨阶段必须维护的不变量：

- 普通无 EH 热路径不应因为迁移工作重新出现 `__cy_legacy_exc_state`、`ExceptionState` 或 `call_exc_flag`。
- 当前尚未迁移的边界必须显式标注回退原因，不能静默混用两种 ABI。
- 能真实触发 unwinder 的行为优先用 object/executable link 测试验证。
- 每次扩大 zero-cost 覆盖面，都要同步更新 `records.md` 中的 IR 形态、测试命令和性能数据。

## 详细修改计划

### A0. 固定基线与回归哨兵

前因后果：当前已经证明 `ExceptionState*` 是 Fibonacci 热路径的核心成本。后续每次改 ABI 都需要知道是否性能或 IR 形态回退。

主要修改：

- 在 `tests/integration/test_optimization_cli.py` 固定 IR 断言。
- 保留 Fibonacci、小函数递归、try-normal-path 三类样本。
- 在 `records.md` 记录基线命令和典型输出。

验收：

- `./cy ir -O3 fibonacci.cy` 中只出现干净 `define i64 @fibonacci(i64 %n)` 和递归 `call/tail call`。
- 不出现 `__cy_legacy_exc_state`、`call_exc_flag`、`ExceptionState`、primitive runtime call。
- 性能对比始终与同批次 C++ baseline 一起记录。

建议命令：

```bash
./cy ir -O3 fibonacci.cy | rg 'define i64 @fibonacci|tail call i64 @fibonacci|invoke|__cy_legacy_exc_state|call_exc_flag|_add_int64_int64|_sub_int64_int64|_mul_int64_int64|_div_|_truncdiv_|_mod_'
python tools/compare_fibonacci_perf.py --runs 5 --cy-opt=-O3 --max-ratio <release-threshold>
```

### A1. 收紧旧显式 ABI 边界

前因后果：旧 ABI 当前会从函数签名、call patch、flag check 多处扩散。如果不先集中，后续迁移时会不断出现漏网路径。

主要修改文件：

- `cyc/mir/exception_abi.py`
- `cyc/mir/functions.py`
- `cyc/mir/expression_calls.py`
- `tests/unit/test_exception_abi.py`

修改计划：

- 让是否使用 explicit exception state 的判断只通过 `exception_abi.py`。
- 函数签名 hidden 参数注入只保留一个集中入口。
- 调用点 hidden arg patch 和 call 后 flag check 只通过 EH-aware call helper。
- 为 zero-cost function 增加负向断言：不得被旧 ABI patch。
- 对混合 ABI 增加保守规则：zero-cost caller 遇到 explicit callee 必须明确回退或通过桥接层处理。

验收：

- `rg "__cy_legacy_exc_state|call_exc_flag|ExceptionState" cyc tests` 的结果可解释。
- zero-cost 函数签名保持干净。
- explicit ABI 仍能通过现有异常语义测试。

### A2. 固定 runtime EH ABI

前因后果：zero-cost EH 依赖 runtime object 与 unwinder 边界。如果 MIR/codegen 直接猜 runtime layout，后续维护成本会很高。

主要修改文件：

- `cyc/eh_abi.py`
- `support/eh.cpp`
- support link / object emission 相关测试 helper
- `tests/unit/test_codegen_eh.py`
- `tests/integration/test_exception_integration.py`

修改计划：

- 固定 `cy_throw`、`cy_rethrow`、`cy_begin_catch`、`cy_end_catch` ABI。
- 固定 caught exception field reader：type id、message ptr、message len、payload。
- 固定内建异常 typeinfo/type id 命名规则。
- 明确用户异常 payload ownership：谁分配、谁释放、catch binding 何时清理。
- 明确 uncaught exception 诊断路径。
- 在 runtime 边界封装 C++ carrier exception，不把 C++ 类型泄漏到 MIR lowering。

验收：

- object/executable 测试能真实 throw/catch/rethrow。
- caught exception 可读回 type id、message、payload。
- uncaught exception 能走统一 trap/diagnostic。

### A3. 补齐 MIR EH 表达

前因后果：只要异常控制流仍用普通 block 和 flag 模拟，后续就难以统一 `try/except/finally`、cleanup 和 constructor failure。

主要修改文件：

- `cyc/mir/eh.py`
- `cyc/mir/ir.py`
- `cyc/mir/exceptions.py`
- `cyc/codegen/eh.py`
- `cyc/codegen/functions.py`
- `tests/unit/test_mir_eh.py`
- `tests/unit/test_codegen_eh.py`

修改计划：

- 确保 EH region、landingpad、catch dispatch、cleanup、invoke、throw、resume 都是一等 MIR 结构。
- `MirFunction` 记录 personality、EH region、landing block。
- `build_try_catch_layout()` 统一创建 try/except CFG。
- `build_catch_landing_sequence()` 统一组装 landingpad、begin catch、field reader、catch dispatch。
- codegen 只从 MIR EH 结构生成 LLVM EH IR，避免在普通 codegen 中散落文本拼接。

验收：

- MIR unit test 能直接断言 EH 结构。
- LLVM verifier 通过。
- 普通无 EH 函数不生成 personality、landingpad 或 EH 噪音。

### A4. 统一 call/invoke builder

前因后果：当前最大风险是某些路径仍手写 `Opcode.CALL`。这些调用如果发生在 active EH region 内，异常可能绕过 handler 或 cleanup。

主要修改文件：

- `cyc/mir/expression_calls.py`
- `cyc/mir/call_attr.py`
- `cyc/mir/constructors.py`
- `cyc/mir/class_assign.py`
- `cyc/mir/sequence_loops.py`
- `cyc/mir/variants.py`
- `cyc/mir/cleanup.py`
- `cyc/mir/assignments.py`

修改计划：

- 所有普通 function/method/constructor/protocol 调用统一经过 `_emit_call_or_invoke()` 或同类 helper。
- active zero-cost EH region 内生成 `MirInvokeTerminator`。
- 普通区域生成干净 `Opcode.CALL`。
- 对不能迁移的路径显式标注原因和边界。
- iterator `__next__` 只能通过 iterator 专用 EH layout 迁移：zero-cost caller 中 `StopIteration` 分流到 loop merge，其它异常传播到外层 handler 或 `resume`，不能当普通 call 简单替换。legacy iterator-local state 路径已删除；若某个 iterator path 不能使用 zero-cost iterator EH layout，应诊断为 unsupported boundary，而不是回退到 `iter_exc_state`。
- 不轻率迁移 destructor cleanup，直到析构抛异常策略明确。
- 不轻率迁移 variant/vref/callable，直到其 ABI 和 ownership 边界设计完成。

验收：

- `try` 内可抛 direct call、method call、constructor call、sequence protocol call 生成 `invoke`。
- `try` 外热路径仍是普通干净 `call`。
- executable-link 测试验证异常能真实 unwind 到 handler。

### A5. 迁移 `raise`、catch binding 和 rethrow

前因后果：`raise` 如果继续写 `ExceptionState`，旧 ABI 就留在语言核心。`except ... as e` 又涉及 payload ownership，必须和 runtime ABI 一起定清楚。

主要修改文件：

- `cyc/mir/exceptions.py`
- `cyc/mir/cleanup.py`
- `cyc/mir/lifetimes.py`
- `support/eh.cpp`
- `tests/integration/test_exception_integration.py`

修改计划：

- `raise BuiltinException(...)` 构造 exception object 并调用 `cy_throw`。
- `raise UserException(...)` 构造 payload，失败时正确 cleanup。
- `except BuiltinException as e` 绑定兼容 record。
- `except MyError as e` 绑定 typed payload ref；返回、通过 alias 返回该 ref、先放入本地 list/dict/tuple literal 或经 local mutation 放入容器后再返回索引结果、经由容器 alias / 索引结果 alias 二跳返回、作为 helper call 参数传播、经由返回 `ref[MyError]` 的 helper call 赋给 alias 后返回、通过含 `ref[MyError]` 的容器返回类型逃逸、写入对象字段、写入 global name / global container，或通过 global list/dict/set mutation 写出都会被拒绝，直到 payload ownership transfer / copy 语义明确。
- bare `raise` 使用当前 active exception context 调 `cy_rethrow`。
- `raise e` 区分当前 caught alias、其它 payload、新异常对象。
- catch body normal exit、return exit、override exit 时正确 `cy_end_catch()` 并清理 payload。

验收：

- 内建异常、用户异常、`except ... as e`、bare rethrow、binding rethrow、payload alias rethrow 均有 executable 测试。
- catch body 正常落出和 return 都不会泄漏 payload。

### A6. 补齐 `try/finally`

前因后果：`finally` 同时参与正常落出、return、break/continue、异常传播和覆盖传播，是最容易产生语义漏洞的部分。

主要修改文件：

- `cyc/mir/exceptions.py`
- `cyc/mir/control_flow.py`
- `cyc/mir/cleanup.py`
- `cyc/mir/lifetimes.py`
- `tests/integration/test_exception_integration.py`

修改计划：

- 将 finally body 抽象成可复用 cleanup action。
- normal fallthrough 执行 finally。
- return-through-finally 在真实 return 前执行 finally。
- break/continue-through-finally 在跳转前执行 finally。
- unwind-through-finally 在 cleanup landing 中执行 finally，再 `resume`。
- finally 中 `return` / `break` / `continue` / `raise` 覆盖旧控制流时，先清理旧异常 payload 并关闭 catch context。
- 对复杂对象 cleanup、嵌套 try/finally、finally 内调用逐步扩大支持。

验收：

- `finally` 的 normal、return、break/continue、unwind、override 路径都有测试。
- cleanup 顺序与 `docs/grammar.md` 一致。
- 不再因为简单 `finally` 回退旧 explicit ABI。

### A7. 迁移高级边界

前因后果：iterator、container、variant、vref、callable、module lifecycle 是旧 ABI 最容易残留的位置。它们涉及动态 dispatch、ownership 或特殊控制流，不能靠简单替换 `CALL -> invoke` 解决。当前非 vref iterator 已经有受限 StopIteration 分流模型；owned container 的 leaf/no-unwind helper、direct raise、普通 zero-cost `try/except` 中的 direct raise，以及作用域内 zero-cost throwing helper call 已有受限 clean ABI。无 active EH region 的 direct raise 会在 throw 前释放本函数容器；active zero-cost `try/except` 内的 direct raise 只清理当前 try scope，避免提前释放 handler 仍需读取的 try 外层容器；throwing helper call 会通过函数级 cleanup-only landing 清理后 `resume`。vref/callable 仍是更大的动态 ABI 设计问题。

主要修改文件：

- `cyc/mir/iterator_loops.py`
- `cyc/mir/sequence_loops.py`
- `cyc/mir/variants.py`
- `cyc/mir/cleanup.py`
- `cyc/codegen/vref*.py`
- callable lowering 相关模块
- module init/fini lowering 相关模块

修改计划：

- sequence protocol 的直接 call 继续接入 EH-aware call builder。
- 非 vref iterator protocol 继续维护专用 EH layout：
  - `StopIteration` landingpad 分流到 loop merge。
  - 其它异常进入外层 handler 或 `resume`。
  - 测试继续断言 `for_iter_next_eh_stop` 和无旧 `iter_exc_state`，防止回退。
- 顶层 callable / vref 值，以及顶层 ref/cref 包裹的 callable/vref-bearing 数据，先作为普通数据允许通过 clean ABI；真正的 callable call / vref dynamic method call 仍先设计 clean dynamic-dispatch ABI，再接入 indirect `invoke`。
- variant 继续分阶段迁移：受限 class value member method dispatch 已接入 EH-aware call builder；variant 成员析构、复杂 ownership 和动态 cleanup 仍需单独收敛。
- module init/fini 需要保证 global constructor/destructor 和 uncaught exception 路径一致。
- 析构函数抛异常策略必须先定，再迁移 destructor cleanup。

验收：

- iterator 正常结束不变成 uncaught exception。
- callable/vref/variant 异常传播不会绕过 handler。
- 没有实际 dynamic dispatch 的 callable / vref 参数或返回值，以及顶层 ref/cref 包裹的 callable/vref-bearing 数据，不再单独迫使函数回退 explicit ABI。
- module init/fini 异常下已初始化资源能正确清理。
- 高级路径 IR 不再追加 hidden `ExceptionState*`，除非文档明确仍处于兼容边界。

### A8. 删除旧显式 ABI

前因后果：迁移完成后如果继续保留默认显式 ABI，会形成双机制维护成本和性能回归入口。

主要修改文件：

- `cyc/mir/exception_abi.py`
- `cyc/mir/functions.py`
- `cyc/mir/expression_calls.py`
- `cyc/mir/exceptions.py`
- 旧 ABI 相关 tests/docs

修改计划：

- 删除默认 hidden `ExceptionState*` 函数签名注入。
- 删除调用点 hidden arg patch。
- 删除调用后 flag dispatch。
- 删除旧 `ExceptionState` runtime 边界或收缩为兼容 shim。
- 更新 `docs/compiler-pipeline.md`、`docs/mir.md`、`docs/grammar.md`。

当前进展：

- zero-cost caller 调 legacy direct/static callee 的 caller-side bridge 已删除；runtime callable legacy value bridge 也已删除。
- explicit caller 调 clean runtime callable、direct function、module-qualified function、class staticmethod、普通 class method、constructor、class assignment helper、operator overload helper、非-vref sequence protocol helper、variant member/static helper、vref dynamic method slot、vref sequence protocol helper 和 iterator protocol helper 的专用 mixed bridge 已删除；这些路径改走普通 call builder、clean invoke、legacy vref slot或明确 unsupported boundary，由 callee ABI metadata 决定是否追加旧 state 参数。
- `_prepare_explicit_state_clean_call_bridge()` / `_emit_call_with_explicit_state_clean_bridge()` 已无普通 lowering 调用点，helper 本身也已删除；旧 clean carrier 写回 explicit state 的 `_new_clean_bridge_landing()` / `_emit_clean_bridge_landing_to_state()` 也已删除，并由 residual audit 防止回流。`ExceptionBridgeLoweringMixin` 和 `_append_legacy_exception_state_arg()` 已删除，`exception_bridges.py` 文件本身不再存在；下一步继续压缩 remaining `LEGACY_STATE` fallback / explicit flag dispatch 边界。
- generic direct/static call 参数追加入口 `_append_exception_abi_args_for_call()` / `_should_use_exception_abi_for_call()` 已删除；constructor `NEW_OBJECT` 路径也不再透传旧 `ctor_exception` state metadata。direct/module/method/constructor/operator/sequence/variant helper 若仍需要 legacy explicit ABI，必须迁移到 clean ABI 或诊断为 unsupported boundary。
- 当前补充：constructor state metadata 的 backend 消费入口也已删除。`cyc/codegen/objects.py` 不再保留 `_append_constructor_exception_args()` 或 `_emit_array_ctor_exception_edge()`，`NEW_OBJECT` / `NEW_ARRAY` 不会从 MIR meta 中读取 `ctor_exception` / `elem_ctor_exception` 追加旧 hidden state 参数；constructor failure cleanup 只应来自 MIR zero-cost invoke / landingpad 主线。
- 当前补充：clean dynamic dispatch 的当前函数策略入口已集中到 `ExceptionAbiContextMixin._current_function_can_use_clean_dynamic_dispatch()`。该 helper 只在当前 MIR 函数真实使用 zero-cost exception ABI 时返回 true；无当前函数、disabled shim inventory 或 authorized legacy shim 都不能被当成 clean may-unwind dispatch 上下文。vref method call、vref sequence protocol、vref iterator protocol，以及 type-object static / constructor table dispatch 共享该入口判断 clean dispatch eligibility；legacy explicit caller 仍不走 clean dynamic dispatch，但该 guard 不再分散在多个 lowering 模块中。
- 当前补充：vref dynamic call backend 不再保留“缺少 explicit state 时本地分配 `vref_exc_state`”的 fallback，也不再接受 lowering 传入 legacy `exception_state` metadata。non-clean `VREF_CALL` dynamic call 视为 invalid lowering / unsupported boundary；zero-cost caller 只能使用 clean vref slot，LEGACY_STATE caller 也不能再借 legacy erased slot 继续调用 hidden `ExceptionState*` ABI。vref method pointer extraction 同样只接受 clean metadata，backend 会拒绝非 clean method pointer extraction，并且 clean path 固定取 clean slot wrapper function pointer，不再保留 legacy slot function type 分支。clean vref wrapper 的 direct callable return 也已改为 clean callable layout；真实方法若仍返回 legacy callable layout，clean wrapper 会拒绝该 mixed return ABI，要求 actual method return ABI 迁移为 clean 或由 lowering 阶段诊断为 unsupported boundary，避免接口 callable return 把调用方重新拉回 runtime callable legacy bridge。clean vref wrapper 若遇到 legacy actual method signature，也会生成 clean unsupported stub，不再分配本地 legacy exception state 并检查 flag。
- 当前补充：non-clean vref no-state path 的 invalid lowering 已前移到 MIR。普通 vref method call、vref sequence protocol 和 vref iterator protocol 如果不能使用 clean vref slot，也没有 explicit state metadata，会直接诊断为 unsupported legacy vref boundary；非 vref `StopIteration` 分流由 zero-cost iterator EH layout 负责，legacy iterator-local state path 已删除。

验收：

- 全量测试通过。
- 普通 O1+ IR 不出现 `__cy_legacy_exc_state`、`ExceptionState`、`call_exc_flag`。
- Fibonacci、小函数递归、try-normal-path 性能保持接近 clean ABI baseline。

## 首轮落地切片

首轮不追求一次性删除旧 ABI，而是先把最影响热路径、最容易验证的路径推进到 clean ABI。建议以 Fibonacci 和简单 `try/except` 为主线，做一个可回归、可扩展的纵切。

### Slice 1. 函数签名与普通调用热路径

目标：

- `fibonacci(n: int64) -> int64` 这类普通函数在 O1+ 下保持干净签名。
- 普通递归调用不携带 hidden `ExceptionState*`。
- 函数体没有本地 handler 时，正常路径不生成 `invoke`、landingpad 或 flag check。

修改重点：

- `cyc/mir/exception_abi.py`：保守判断哪些函数可以进入 zero-cost mode。
- `cyc/mir/functions.py`：确保 zero-cost 函数不注入 hidden exception state 参数。
- `cyc/mir/expression_calls.py`：普通调用在无 active EH region 时保持 `Opcode.CALL`。
- `tests/integration/test_optimization_cli.py`：锁住 Fibonacci IR 中的函数签名、递归 call 和无旧 ABI 残留。

完成条件：

- `define i64 @fibonacci(i64 %n)` 是默认形态。
- `fibonacci` 函数体内不出现 `__cy_legacy_exc_state`、`call_exc_flag`、`invoke`。
- 如果 `main` 为了处理 uncaught exception 生成 `invoke`，测试必须只检查 Fibonacci 热函数体，不用全局 grep 误判。

### Slice 2. 顶层 uncaught exception 边界

目标：

- zero-cost `main` 不让 C++ carrier exception 直接逃出进程。
- 未捕获 Cy 异常进入统一 runtime diagnostic / trap 路径。
- user exception payload 在 trap 前有明确 cleanup。

修改重点：

- `cyc/mir/functions.py`：给 zero-cost `main` 构造顶层 catch-all EH region。
- `cyc/codegen/eh.py`：确保 landingpad、`cy_begin_catch()`、field reader、`cy_end_catch()` 的 IR 形态稳定。
- `support/eh.cpp`：保持 uncaught carrier exception 的 runtime 边界集中。
- `tests/integration/test_exception_integration.py`：用 executable-link 测试验证真实 unwinder 行为。

完成条件：

- 真实可执行文件中的 uncaught exception 不表现为 C++ abort 文案。
- trap 前关闭 catch context。
- 用户异常 payload 不泄漏或重复释放。

### Slice 3. 受限 `try/except` 纵切

目标：

- active zero-cost EH region 内的普通 function/method/constructor call 生成 `invoke`。
- `raise BuiltinException(...)` 和受限用户异常进入同一 landingpad。
- catch dispatch 由 Cy-level `type_id` 完成，不把 C++ carrier 类型暴露给 MIR。

修改重点：

- `cyc/mir/eh.py`：继续完善 EH region、landing block、catch clause、cleanup action。
- `cyc/mir/exceptions.py`：`try/except` lowering 只组装 MIR EH，不直接拼 codegen 细节。
- `cyc/mir/expression_calls.py`：active region 中统一走 `_emit_call_or_invoke()`。
- `cyc/mir/constructors.py`：用户异常 payload 构造和 constructor failure cleanup 接入 EH-aware call。
- `tests/unit/test_mir_eh.py`、`tests/unit/test_codegen_eh.py`、`tests/integration/test_exception_integration.py`：分别覆盖 MIR 形态、LLVM 形态和真实执行。
- 当前补充：catch body 中的 direct statement call、内建异常 message 和用户异常构造实参现在只允许 clean ABI helper 进入 zero-cost cleanup landing；当前模块静态 legacy explicit ABI helper 不再通过 local `ExceptionState` bridge 放行。对应 helper 必须先迁移到 clean ABI，或诊断为 unsupported boundary；may-unwind 分析中的 `visiting` 状态仍必须在 unsupported/早返回路径上清理，避免污染后续 thrown-name 分析。

完成条件：

- `try` 内可抛调用生成 `invoke ... unwind landing`。
- catch body 正常落出和 `return` 都会清理 payload 并 `cy_end_catch()`。
- unmatched exception 已经进入 catch context 时使用 `cy_rethrow` 继续传播；cleanup-only landing 仍使用 LLVM `resume`。

## 修改边界

为避免迁移期间扩大不确定性，以下边界首轮应保持保守：

- 不迁移 runtime `callable[...]` 和 `vref[...]` 的异常 ABI，先设计 clean dynamic-dispatch ABI。
- 不把 iterator `StopIteration` 当普通异常简单迁移；已有非 vref loop 分流必须继续作为专用模型维护。
- 不扩大析构函数抛异常语义；若析构期抛异常，先保持当前限制或显式 trap。
- 不把 no-throw 静态分析作为正确性基础。即使后续加入 no-throw，它也只能作为额外优化。
- 不让 JIT 作为真实 unwinder 验收依据；能触发 C++ unwinder 的路径使用 object/executable link 测试。

## 风险与决策点

- **平台 ABI**：macOS/Linux 先走 Itanium-style；Windows SEH 后续单独设计。
- **llvmlite 表达能力**：若某些 EH IR 无法直接表达，应封装在 `cyc/codegen/eh.py`，不要散落文本拼接。
- **析构抛异常**：第一阶段建议限制为 abort 或编译错误，避免 double exception 语义扩散。
- **iterator `StopIteration`**：非 vref 路径已有专用分流；后续扩展时必须保持 `StopIteration -> loop merge`、其它异常传播的区分，不应简单当普通异常传播。
- **callable/vref ABI**：当前 wrapper ABI 包含 explicit exception state；迁移计划见 `docs/clean-dynamic-dispatch-abi-plan.md`。
- **混合 ABI**：迁移期必须有明确回退或桥接规则，否则 C++ carrier exception 可能越过旧 flag-based handler。

## 验证矩阵

- 单元测试：

```bash
python -m unittest tests.unit.test_codegen_eh tests.unit.test_mir_eh tests.unit.test_exception_abi
```

- 异常语义集成测试：

```bash
python -m unittest tests.integration.test_exception_integration
```

- 相关高级路径：

```bash
python -m unittest tests.integration.test_heap_lifecycle_integration
python -m unittest tests.integration.test_sequence_iterator_integration
```

- Fibonacci IR 哨兵：

```bash
./cy ir -O3 fibonacci.cy | rg 'define i64 @fibonacci|tail call i64 @fibonacci|invoke|__cy_legacy_exc_state|call_exc_flag|_add_int64_int64|_sub_int64_int64|_mul_int64_int64|_div_|_truncdiv_|_mod_'
```

## 完成定义

这个 TODO 完成时，需要同时满足语义、ABI、IR 和维护性四个层面的条件。只让 Fibonacci 热函数签名变干净，不等于完成；只让某个 `try/except` executable 测试通过，也不等于完成。

必须满足：

- 普通 Cy function / method / constructor 默认不再注入 hidden `ExceptionState*`。
- 普通 call 默认不追加 hidden exception argument，也不生成调用后 flag check。
- 需要本函数处理异常或 cleanup 的调用点，通过 MIR EH region 生成 `invoke` / landingpad / cleanup / resume。
- `raise`、`except ... as e`、bare `raise`、`raise e`、用户异常 payload、uncaught exception trap 都走统一 runtime unwinder ABI。
- `try/finally` 的 normal、return、break/continue、unwind、override 路径与 `docs/grammar.md` 一致。
- iterator、sequence、variant、vref、callable、module init/fini 等高级边界要么完成 zero-cost 迁移，要么有明确且局部的兼容 shim；不能再让旧 explicit ABI 成为普通默认路径。
- O1/O2/O3 的热路径 IR 不含 `__cy_legacy_exc_state`、`ExceptionState`、`call_exc_flag` 或无意义的 `invoke`。
- 全量异常、生命周期、高级调用和优化测试通过；真实 unwind 行为使用 object/executable link 测试覆盖。

最终允许保留的旧 ABI 代码必须非常窄，并满足两个条件：一是只作为兼容 shim 或未迁移平台边界存在；二是有文档说明为什么不能删除，以及后续删除条件。

## 阶段记录模板

每次完成一个 zero-cost EH 切片，应在 `records.md` 追加记录，格式建议包含：

```text
- YYYY-MM-DD: 推进 zero-cost EH <切片名称>：
  - 修改范围：<主要文件 / 模块>
  - 语义覆盖：<raise / catch / finally / cleanup / constructor / iterator 等>
  - IR 形态：<是否有 clean signature、invoke、landingpad、resume、无 __cy_legacy_exc_state>
  - 验证命令：<实际运行的 unittest / py_compile / cy ir / perf 命令>
  - 剩余边界：<仍回退旧 ABI 的路径和原因>
```

记录重点是“本切片扩大了什么覆盖面、锁住了什么不变量、还没有覆盖什么”。不要只写测试通过，也不要把临时性能数字脱离同批次 C++ baseline 单独使用。

## 实施检查清单

- [x] A0：Fibonacci / primitive residual-call / records 基线已固定，热路径 IR 回归覆盖 clean signature、无 `call_exc_flag` 和无 primitive residual call。
- [~] A1：旧 ABI 入口已从默认路径收缩为 legacy shim / unsupported boundary；普通函数 lowering mode 固定 zero-cost，`functions.py` 不再手写默认 explicit fallback，也不再写 `uses_explicit_exception_state_abi` marker；`MirFunction.uses_explicit_exception_state_abi` 和 `allow_legacy_exception_state_shim` 字段已删除，函数 lowering 不再能自动生成旧 hidden-state 参数；旧的 lowering 后处理 `patch_exception_abi_calls()` 已删除，剩余 `ExceptionState*` 搜索结果必须是集中 layout、手工 MIR 残留检测或其它明确边界，并持续补删除条件。
- [~] A2：runtime EH ABI、type id、caught field reader 和基础 payload cleanup 已固定；完整用户异常对象 ownership / traceback 仍后置。
- [~] A3：MIR EH 结构、`invoke` / landingpad / `resume` 和 codegen 消费路径已进入主线；少量 legacy explicit ABI lowering 仍保留兼容边界。
- [~] A4：普通 direct call / method / constructor 已接入 EH-aware builder，O3 主线回归锁住 helper -> constructor -> method 调用链无 hidden state；protocol / vref dynamic dispatch 作为 A7 clean dynamic-dispatch 继续收口。
- [~] A5：基础 `raise`、catch binding、bare rethrow、binding rethrow 已有 zero-cost 主线；`except MyError as e` 的 typed payload ref 当前限定为 handler-local，handler 内 direct 读取、局部 alias 读取、局部 list/dict/tuple 暂存后取回读取、静态可证明只读 helper 的 positional / keyword 参数读取，以及 `@const` read-only receiver method 可保持 clean ABI，direct / alias / 本地 literal 容器索引 / 容器二跳 alias / helper 参数或返回 alias ref / 含 ref 容器返回 / object field 写入 / global name 写入和 mutation 逃逸会被诊断拒绝；完整用户异常对象生命周期和复杂 payload record 传播仍后置。
  - 当前补证：payload escape source guard 已把 keyword helper 参数映射拆成 `read_only_helper_keyword_arguments`，combined compiler/runtime schema 同步要求该 check、`read_only_method_receivers` 和 `exception_record_container_read_only_helper` 存在且为 true。这样 `read_ref(x=e)` 的 clean read-only 路径和 `leak_ref(x=e)` 的逃逸拒绝不会只依赖普通 `read_only_helper_arguments` 的宽泛源码形态。
  - 当前补证：静态可证明只读的 helper 可以在 handler 内返回 borrowed-ref 容器，例如 `wrap_list(e)`、`wrap_tuple(e)`、`wrap_dict(e)`、`wrap_array(e)` 和一层 `wrap_outer(e)`；这些返回值会被 scanner 继续视为 handler-local payload-ref container alias。若返回容器本身或其中元素通过 `return` 离开 handler，仍以 `unsupported_user_exception_payload_ref_escape` 拒绝，不会回退 hidden-state ABI。payload source guard 新增 `read_only_helper_borrowed_container_return` 锁住该边界。
  - 当前补证：payload 自身的 `@const` receiver method 也可以在 handler 内返回 borrowed-ref 容器，例如 `e.as_list()`、`e.as_tuple()`、`e.as_dict()`、`e.as_array()` 和一层 `e.as_outer()`；method body 中的 `self` 会作为当前 payload receiver 参与同一 read-only scanner。`alias = ref(self); return [alias]` 和简单 `if` 分支返回同类容器也已覆盖。返回容器或元素逃出 handler 仍拒绝。payload source guard 新增 `read_only_method_borrowed_container_return`。
  - 当前补证：payload 自身的 `@const` receiver method 也可以直接返回 borrowed ref，例如 `e.as_ref() -> ref[MyError]` 和一层 `e.as_outer() -> self.as_ref()`；method body 中的 `ref(self)` / `cref(self)` 会作为当前 payload receiver 的 borrowed alias 处理，alias 返回和简单 `if` 分支返回也已覆盖。返回 ref 离开 handler 仍拒绝。payload source guard 新增 `read_only_method_borrowed_return`。
- [~] A6：基础 `try/finally` cleanup/override 纵切迁移中；复杂组合后置为 legacy shim / unsupported boundary，不阻塞当前主线闭环。
- [~] A7：iterator/container/variant/vref/callable/module lifecycle 的顶层 clean ABI 纵切迁移中；module global class lifecycle 已覆盖 interface-only base 和普通存储基类主线，并不再被无关 legacy sibling method 污染；module global legacy constructor / assign helper、当前编译单元静态 initializer / constructor-argument helper 和普通 source-import initializer helper 已可用局部 bridge 回到 zero-cost cleanup landing；direct method 不再被 owner class 中未触碰的 nested callable/vref-bearing 字段污染；简单受限 `__del__` 不再阻塞普通 class value 参数/返回值 clean ABI，且析构策略已由语义层和 compiler/runtime gate 固定：`__del__` direct `raise`、direct 普通 helper、owner `@staticmethod`、语法 `self.method()`、当前析构或受支持 self-method helper body 内的显式 `ref(self)` / `cref(self)` borrowed receiver 及其简单 alias chain、`self.field.method()` 和当前析构或受支持 helper body 中构造出的本地 concrete receiver `local.method()` / `local.field.method()` / 无 cleanup 风险字段值 alias / alias chain 的异常传播已可经 cleanup `invoke` 到外层 handler，静态 no-unwind helper/constructor 调用保持 clean destructor IR，递归/ordinary self value alias/cleanup-owning 字段值 alias/未证明 receiver/throwing constructor/runtime callable/vref 等边界仍拒绝；`list[list[tuple[callable...]]]` / `dict[..., list[tuple[callable...]]]` module-global class 字段已从 explicit lifecycle 边界中拆出；直接 externalized imported function throw/catch、externalized user-exception payload 直接 throw/catch、externalized 简单 class value 返回后的 normal/unwind/by-value-parameter dependency destructor cleanup、externalized 简单 `list/dict/set[class]` 返回后的主模块元素或 value destructor cleanup、externalized 简单 `list[dict[..., class]]` / `list[tuple[class]]` / `list[set[class]]` / `dict[..., set[class]]` / `tuple[set[class]]` 返回后的 nested cleanup、externalized 简单 `variant[class, ...]` / container-of-variant 的 normal/unwind/by-value-parameter cleanup，以及 externalized 简单顶层 `tuple[class]` / `tuple[dict[..., class]]` / `tuple[tuple[class]]` 返回后的 tuple value cleanup 已覆盖 clean 主线；更深层 storage、复杂 externalized dependency ABI、复杂 ownership，以及完整析构异常传播方案后置为可搜索边界。
- [~] A7 补充：多 target call 的保守分析已从 module global initializer scanner 扩展到 zero-cost 异常分析、clean callable storage source 判定、实际 call lowering 结果变量 metadata 传播、runtime callable target 收集、owned runtime container fast-path closure 和 clean vref receiver call-result 判定；thrown-name union、statement thrown-name 收集、try/except 覆盖性判断、only-zero-cost、no-unwind、finally helper、finally no-unwind/control-flow 支持性扫描、用户异常构造器内 builtin raise message 支持性扫描、cleanup-temporary unwind 扫描、`ExceptionRecord` view call use-kind 分析、`callable_abi`、list/dict/set element ABI、tuple element ABI metadata、runtime callable thunk collection、owned container closure 和 vref receiver clean ABI gate 都会检查所有静态 target，避免 variant/type-object 等多 target call 只因第一个 target clean、no-unwind、只读 record view、无 callable 参数或已被 catch 就误入 clean/no-unwind、clean storage、clean container 或 clean vref dynamic-call 路径。显式 `_call_target_function()` 单 target 兼容 helper 已删除。
- [~] A7 destructor 补充：上一条 A7 状态中的析构策略以后者为准。normal cleanup 中 `__del__` direct `raise`、direct 普通 helper、受限 staticmethod/self/self-field/local-constructor receiver method、local-constructor field receiver method、无 cleanup 风险字段值 alias method、受支持 helper body 内的 nested local-constructor field alias method，以及显式 borrowed self receiver alias chain 抛异常可传播到外层 handler；active unwind cleanup 中 destructor 再抛异常按 C++ 风格 terminate；静态 no-unwind helper/constructor 保持 clean destructor IR；递归/ordinary self value alias/cleanup-owning 字段值 alias/未证明 receiver/throwing constructor/runtime callable/vref 等边界仍拒绝。
- [ ] A8：旧显式 `ExceptionState*` ABI 默认路径删除。当前普通函数/方法 mode policy 已固定为 `ZERO_COST`，internal module lifecycle gate 失败也直接诊断为 boundary，unsupported boundary 改由 metadata/诊断层拦截；legacy iterator-local state 已删除，下一步继续把剩余 legacy bridge / shim 数据结构逐项迁移或改成显式 unsupported 诊断。
  - 当前审计入口：`tools/audit_exception_abi_residuals.py --enforce-source-budget --summary-json <path>` 会输出 compiler source residual 分类、Cy source totals、explicit fallback reasons、legacy marker counts、`legacy_shim_disabled_functions` 和 legacy explicit-state API 使用范围，并按当前迁移预算执行硬失败。当前 compiler source residual total 为 0，所有 source residual 分类预算均为 0；`--source-budget category=count` 可用于临时覆盖预算，方便调试或分阶段 ratchet。审计工具用 removed-API banned set 明确拒绝 `append_exception_state_args`、`exception_lowering_mode_for_zero_cost_support`、`_function_exception_lowering_mode`、`_set_explicit_exception_state_abi_marker`、`hidden_exception_param_vars`、`exception_state_slots`、`exception_state_slot`、`uses_explicit_exception_state_abi`、`function_requires_explicit_exception_state_fallback` 等旧 public/internal API 从 `exception_abi.py` 暴露、导入、重新定义，或作为普通函数 lowering mode / marker 策略入口恢复；JSON 同时输出 `removed_imports` / `removed_function_defs` inventory，总门禁会校验关键旧 API 仍在 inventory 中。后续删除 legacy shim 时应以该 JSON totals/reasons/budget/API-usage violations 作为自动化门禁输入，而不是只读文本 summary。
