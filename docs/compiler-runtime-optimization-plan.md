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

- 主线闭环：继续压缩高频用户路径上的 explicit ABI，包括 direct/dynamic call、constructor failure cleanup、owned result/vref bridge 和 catch/finally 中仍可证明安全的 clean dispatch。这个阶段的完成标准是热路径函数默认干净，`__cy_exc_state` / `call_exc_flag` 只出现在 legacy bridge 或明确 unsupported boundary。
- 长尾收口：再逐项删除复杂 payload ownership、析构期异常策略、深层 callable/vref/container storage 和更复杂 `finally` override 的 legacy 边界。这个阶段不应反过来阻塞主线闭环。

## Cross-TODO Dependency

这两个 TODO 相互独立，但会在同一条热路径上同时显现：

- `grounding -> always-inline builtin` 解决 primitive 操作是否会退化为 runtime call 的问题。它应该先保持稳定，因为 Fibonacci、循环和数值计算样例会大量触发 `+`、`-`、比较和 conversion；如果这些操作残留 call，就会干扰 exception ABI 的性能判断。
- `zero-cost exception ABI` 解决普通函数调用是否携带 hidden exception state 和调用后 flag check 的问题。它是更大的 ABI / runtime / control-flow 改造，实施时必须保证 primitive inline 结果不回退。
- 最终性能验收必须同时检查两类残留：一类是 `__cy_exc_state`、`call_exc_flag`、`invoke` 等异常正常路径噪音；另一类是 `_add_*`、`_sub_*`、`_truncdiv_*`、`_mod_*` 等 inline primitive residual call。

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
- 主线方向已调整为 **zero-cost 是目标默认 ABI，explicit `ExceptionState*` 只是 legacy shim / unsupported boundary**。`DEFAULT_EXCEPTION_LOWERING_MODE` 已改为 `ZERO_COST`；实际函数 lowering 仍会对暂不支持的复杂边界显式返回 `EXPLICIT_STATE`，避免 unsupported path 误进 clean ABI。zero-cost 判定也已从整模块 gate 推进到函数级：无关泛型 class、复杂声明或其它 module-level 结构不应让普通 hot function 回退 hidden exception state；module lifecycle / init / fini 仍单独保守处理，但 generic class template 本身不生成运行时 lifecycle，已从 clean lifecycle 判定中跳过。source-level generic / `*args` / `**kwargs` template 仍是编译期模板边界，但 monomorphized generic instance、fixed-arity varargs instance、fixed-key kwargs instance 已按普通闭合函数参与 clean ABI 判定。module-level `@interface` function 已按普通有函数体的 closed ABI module function 进入 zero-cost decorator gate，不再因为 `@interface` marker 回退 hidden exception state；class-level concrete `@interface` method / default implementation 也进入 method decorator gate，direct call 和基础 vref wrapper 调用不再因为 marker 本身回退旧 ABI。函数值 target 是否可用 clean callable ABI 也改为由 target 函数自身的 zero-cost 支持性决定，不再依赖整模块 gate。class value 的判定也已和 class method 集合解耦：普通 class value 参数/返回只看 storage layout 是否 clean，复杂 sibling method 自己保持 legacy shim，不污染无关 class-value hot path；只继承 interface-only base 的 class value 不再因为名义 base 本身回退旧 ABI，真正带存储 base 的一般继承仍保守，但 legacy by-value direct call 边界已能把 class value call result materialize 成参数地址，不再在 `use(make())` 这类普通调用上触发 LLVM 类型不匹配。module global class lifecycle 复用同一 interface-only base storage 判定，因此只继承 interface-only base 的简单全局 class value 也不会让 `main` / `__cy_module_init` 回退 hidden state；无关复杂 sibling method 也不再污染 module lifecycle，实际会在 init/fini 中调用的 constructor、assign helper、initializer 和 destructor 仍单独检查。顶层 callable 字段的 clean storage 判定同样只看当前 class value storage layout，不再被无关 module-level gate 或复杂 sibling method 阻断；direct method 的 owner gate 也已收缩，不再因为 owner class 存在未触碰的 nested callable/vref-bearing 字段而把该 method 和直接调用者拉回旧 ABI。后续实现应优先让普通 function / method / constructor、direct call、raise、try/except 走 clean 主路径，再把 callable / vref / container / complex finally 等边界收敛成明确 shim 或逐步迁移，不再把每个细节边界都作为主线阻塞项。
- 当前已经有一个保守的 staged fast path：对无复杂 ABI 需求的简单 primitive/direct-call 函数，MIR lowering 可以选择 `ZERO_COST` mode，使函数签名不再携带 hidden `ExceptionState*`，调用点也不再追加显式异常状态参数。
- 这个 fast path 只用于验证和保留正常路径性能收益，不是最终异常机制：
  - 已支持一个受限的 zero-cost `try/except` 纵切：zero-cost 函数内、无 `finally`，`try` 内普通函数调用可 lower 为 `invoke`；try body 内直接 `raise BuiltinException` 可 lower 为 `MirThrowTerminator`，通过 `invoke cy_throw(...)` 进入同一 landingpad；同函数内受限 nested `try/except` 已可在 thrown-name 分析证明安全时保持 zero-cost：try body 中 nested try 只要自身可 zero-cost lowering 且 thrown names 可分析，就可以作为整体 lower；未匹配异常会通过 inner unmatched rethrow 接入同函数外层 EH region 或传播给调用方；catch body 中已证明不向外 unwind 的 nested try 会被 may-unwind 分析正确跳过，避免调用方 cleanup 把该 helper 误判为 throwing；catch body 中 nested try 的 unmatched 异常也可经 per-catch cleanup landing 传播到外层 handler 或调用方，若外层 catch 持有用户 payload，会在传播新异常前清理旧 payload。降低 nested try body 时会临时屏蔽“消费当前 catch”的 catch-body lowering，让 inner try body 的 direct raise / call 先进入 inner EH region，只有 unmatched 离开 inner try 时才清理外层 catch。catch body 的 fast-path 结构检查会递归扫描 `if` / `match` 等分支，避免内部 unsupported `raise` / 控制流被顶层检查漏掉；catch body 中 cleanup-safe 的内建异常新抛出已可保持 clean ABI：lowering 会先构造新异常对象/message，再清理当前 scope、清理旧 caught payload、关闭当前 catch，然后将新异常传播到同函数外层 handler 或调用方，避免 `raise RuntimeError(e.field)` 读取到已清理 payload 的状态；message 中只调用 zero-cost helper 的安全子集也会先在旧 payload 存活时求值，例如 `raise RuntimeError(keep(e.field))`，若 message helper unwind，会先进入 per-catch cleanup landing 清理旧 payload，再把新异常交给外层 handler。用户异常新抛出中，构造实参只调用 zero-cost helper / 直接读取 caught payload，且目标构造器只包含受支持 zero-cost helper unwind 时，会先在旧 payload 存活时 lower 实参，再清理旧 caught payload 并构造新 payload；例如 `raise Replacement(e.field)`、`raise Replacement(label=e.field)`、静态 `raise Replacement(**{"label": e.field})`、`raise Replacement(keep(e.field))`、`raise Replacement(fail(e.code))`，以及 constructor 本体后续调用 zero-cost throwing helper 的场景，都不会读取到旧 payload 析构后的字段状态，并保持 clean zero-cost ABI；若实参 helper unwind，会先进入 per-catch cleanup landing 清理旧 payload，再把新异常交给外层 handler。runtime `**kwargs` 构造、构造实参或构造器本体调用 explicit ABI helper、runtime callable / vref dynamic dispatch，或构造器包含未迁移异常控制流时仍保守回退，等待更完整 constructor unwind 与 catch-cleanup 交互设计。catch body 中调用显式 `ExceptionState*` ABI callee 或 vref dynamic call 会让当前 `try/except` 保守回退，避免 clean ABI handler 调入旧异常状态传播。内建异常 catch body 可正常落出，也可直接 `return`，return 前会发出 `cy_end_catch()` 关闭当前 catch context；受限用户异常 class name / constructor raise（如 `raise MyError`、`raise MyError(41)`、`raise MyError(code=41)`、`raise MyError(**{"code": 41})`、`raise MyError(seed())`）也可构造 heap payload 并通过 `MirThrowTerminator` 抛出；当前允许无构造器、字段默认 initializer 生成的 synthetic 无参 `__init__`，只做字段赋值/纯表达式的显式平凡 `__init__`，带默认参数的可默认构造 `__init__`，以及构造器体内调用 zero-cost helper 的受限 `__init__` 进入同一 zero-cost 路径；构造实参中的普通调用和用户异常 payload 的 `__init__` 调用都会在 active EH region 中通过 `invoke` 接入同一 landingpad。landingpad catch-all 捕获 runtime carrier exception，再通过 caught `type_id` 做 Cy-level dispatch。
  - 当前修正：带 normal-only / no-unwind `finally` 的 `try/except/finally` 会结构化降成内层 zero-cost `try/except` 加外层 zero-cost `try/finally`。这覆盖 `except` body 直接 `return` 前仍执行 `finally` 的核心语义，同时函数和被调用 helper 不再因为该组合回退 hidden `ExceptionState*` / `call_exc_flag`；更复杂的 unwind/override finally 组合继续走既有受限路径或保守边界。
  - catch body 中的 zero-cost direct helper call 若抛出新异常，会进入按 catch clause 定制的 cleanup landing：先清理当前 caught 用户异常 payload，再关闭旧 catch context；无同函数外层 EH region 时使用 LLVM `resume` 交给调用方，有外层 handler 时会读取新异常字段、关闭新 catch context，并重新 `cy_throw` 到外层 landing。
  - 用户异常构造器 fast path 已覆盖经 overload resolution 选中的 `@overload __init__`：普通 raise 与 catch body 中的新抛出都覆盖无参/带参构造器组合，可调用对应 `MyError____init____ov*` constructor `invoke`，保持 clean ABI，不引入 `__cy_exc_state` / `call_exc_flag`。
  - 该纵切已支持内建异常的 `except BuiltinException as e` 兼容 record 绑定，可从 caught exception 中读取 `message`、`type_id` 和 `payload`；受限用户异常的 `except MyError as e` 已可把 caught payload 绑定为 `ref[MyError]`，并已有 IR/executable 回归锁住读取默认字段、平凡构造器字段、构造实参调用结果和构造器体内 zero-cost helper 调用结果（如 `e.code`）的路径；同一 catch 内 `copy = e; raise copy` 这类 payload ref alias reraise 会通过 payload 指针比较复用当前 caught exception context；`ExceptionRecord` alias 直接传给只读 helper 的 positional / keyword 参数时可保持 clean ABI，多用户 payload 场景下 `e.payload == None` / alias payload 判空也可作为 record-view 操作保持 clean ABI；若放入 dict/list/tuple 等容器、做 unsafe payload cast、把 payload 传给 helper 或其它动态传播路径则仍保守回退；构造器体内调用 explicit ABI helper 或包含复杂/未迁移 `finally` 等异常控制流时仍会保守回退旧 ABI；heap `new Class(...)` 构造器和 `new array[Class, N]()` / placement array 的元素默认构造器已从 codegen 内部普通 call 迁到 MIR EH-aware constructor call，在 zero-cost 函数中生成 `invoke`；若当前函数有本地 handler，构造失败 cleanup landing 会释放 heap object / owned array storage 或清理 placement array 前缀后重新 `cy_throw` 到原 handler；若没有本地 handler，则 cleanup-only landing 只执行本函数资源清理并用 LLVM `resume` 继续传播给调用方 handler。用户异常 payload 构造器失败时的字段析构已迁到 constructor-local cleanup：`__init__` 为已触达的 `self.field` 维护 runtime initialized flag，zero-cost throwing helper call unwind、cleanup-safe 的内建 direct `raise` 或受限用户异常 direct `raise` 时按 flag 清理部分初始化字段；zero-cost direct raise 会先构造异常对象/message，再执行本函数 pending cleanup 和 constructor-local cleanup，因此 `raise ValueError(self.field)` 这类消息读取不会看到已析构后的字段状态；cleanup-safe message 当前允许普通 zero-cost direct helper call，helper 若自身 unwind 会进入 constructor cleanup landing 清理已初始化字段，helper 正常返回后再抛目标内建异常；`raise MyError(...)` 在无本地 handler 的 helper 中构造失败时，也会生成 cleanup-only landing 释放 payload storage 并 `resume` 给调用方 handler；caller-side payload cleanup 只释放 storage。直线初始化、no-unwind 前置调用、normal-only finally、definite `if/else` / `match`、受限 partial `if` 字段，以及构造器体内受限用户异常 direct raise 都有 executable 回归。已构造数组元素的精细析构、完整用户异常对象 ownership、更一般的动态对象 ownership 和 payload record 传播仍待迁移。
  - 已支持一个受限的 normal-only `try/finally` fast path：无 `except`、无 `return` / `break` / `continue` / 循环时，`try` body 和 `finally` body 会按普通顺序控制流 lower，函数签名保持干净，不生成旧 `ExceptionState*`。try body 中只允许 no-unwind zero-cost call；finally body 中允许 zero-cost direct call。try body 或 finally body 中可证明不向外 unwind 的 nested `try/except` 已可保持 clean ABI，内层 handler 需要时会让函数生成 personality/landingpad，但不回退 hidden exception state。这只用于移除无需外层 finally 异常展开机制的旧 ABI。
  - 已支持一个受限的 return-through-finally 切片：无 `except`，`try` body 中的 `return` 会复用 active finally stack，在真正返回前执行 `finally`，函数仍保持 clean signature；finally body 允许简单顺序语句和受限 zero-cost direct call，callee 内部可以有已本地处理的 nested `try/except`；try body 或 finally body 中可证明不向外 unwind 的 nested `try/except` 已可保持 clean ABI，try body 内这类 nested try 自身执行 `return` 时也会先触发外层 `finally` 再返回；no-unwind 分析也会把这类 helper 识别为空 thrown set，避免外层 cleanup 生成不必要 call override landing。同一受限条件下，`finally` 自己的 `return` 可覆盖 try return，`finally` 中的内建异常 `raise` 可覆盖 try return 并由调用方 zero-cost handler 捕获。用户异常 payload cleanup、复杂对象 cleanup 或更复杂嵌套控制流的 override 仍未迁移。
  - 已支持受限 loop-exit-through-finally：无 `except`，`finally` body 只有简单顺序语句且不调用/抛异常/提前控制流时，`try` body 中的 `break` / `continue` 会在跳出或继续循环前执行 `finally`，函数仍保持 clean signature；try body 或 finally body 中可证明不向外 unwind 的 nested `try/except` 已可保持 clean ABI，try body 内这类 nested try 自身执行 `break` / `continue` 时也会先触发外层 `finally` 再跳转；no-unwind 分析也会把这类 helper 识别为空 thrown set。其它带未迁移提前控制流的 nested try 仍保守回退。
  - 已支持一个受限的 unwind cleanup `try/finally` 切片：无 `except`，`try` body 中的 zero-cost `raise` 或 zero-cost call unwind 会先进入 cleanup landing 执行 `finally`；若当前函数没有外层 active EH region，cleanup 后用 LLVM `resume` 继续传播到调用者；若存在同函数外层 handler，cleanup landing 会进入 catch context 并通过 `cy_rethrow` 交给外层 landing，避免 `resume` 绕过外层 `except`。`finally` body 中的 no-unwind zero-cost helper call 可在 cleanup 中执行；当 `finally` 中的 zero-cost direct call、clean callable 参数调用或基础 clean vref dynamic method 调用抛出新异常时，会进入嵌套 cleanup landing，清理旧异常的用户 payload、调用 `cy_end_catch()`；若存在同函数外层 handler，新异常会进入 catch context 并通过 `cy_rethrow` 交给外层 landing，否则继续 `resume` 到调用者，从而允许新异常覆盖旧异常。try/finally thrown-name 分析会把 try body 和 finally body 的 thrown set 合并，使外层 handler 可证明覆盖这类 override。若 `finally` body 明确无条件 `return`、`break` / `continue` 或抛出新的 zero-cost 异常，则 cleanup landing 使用 cleanup+catch-all 形态，先进入当前 caught exception、清理旧用户异常 payload、调用 `cy_end_catch()`，再让 `finally` 的控制流覆盖旧异常；其中 finally 中直接 `raise RuntimeError` 这类新异常在存在同函数外层 handler 时会以 `invoke cy_throw` 接入外层 landing，而不是降级成不可 unwind 的冷 helper。条件式 `finally return` / `finally raise` / `finally break` / `finally continue` 已支持：覆盖分支会清理旧 payload 并执行新的控制流，非覆盖分支会 `cy_rethrow` 旧异常；覆盖分支中 return 表达式或 raise 构造实参的后续 throwing call 会在旧异常已清理后直接传播新异常，不再重复进入旧异常 cleanup landing。外层 unwind-finally 的 try body 中已允许嵌套 normal-only `try/finally`、无提前控制流的内层 unwind-finally、可证明不向外 unwind 的 nested `try/except`，以及无提前控制流且 thrown names 可分析的向外 unwind nested `try/except`；inner unmatched exception 会先进入外层 finally cleanup，再传播到调用方或同函数外层 handler。带 `return` / `break` / `continue` 的向外 unwind nested try、复杂对象 cleanup 仍走旧显式 state ABI。
  - 复杂对象、callable、container、vref 等路径仍是重点边界。owned list/dict/set 本地变量在无动态 ABI 元素时已有受限 clean ABI：leaf helper、调用 no-unwind clean helper、本函数直接 zero-cost `raise`、普通 zero-cost `try/except` 中的 direct raise，以及本地容器仍存活时调用可能 unwind 的 zero-cost direct helper 都可保持干净签名。无 active EH region 的 direct raise 会先执行本函数 pending container cleanup；active zero-cost `try/except` 内的 direct raise 只清理当前 try scope，让 handler 仍可读取 try 外层声明的容器。direct helper unwind 会进入函数级 cleanup-only landing，清理当前函数 pending cleanup vars 后用 LLVM `resume` 继续传播。顶层 runtime `callable[...]` / `vref[...]` 参数或返回值，以及顶层 `ref` / `cref` 包裹的 callable/vref-bearing 数据，已可作为普通数据通过 clean ABI；`ref[tuple[vref[T]]]`、`cref[tuple[vref[T]]]` 和 `ref[callable[...]]` 这类未动态调用的地址数据已有回归覆盖。vref vtable 已具备 legacy/clean 双 slot layout；clean vref dynamic call 已打开受限路径：clean caller 中，立即构造且 actual method 可静态解析、target 不创建 cleanup 临时对象的 vref 调用会取 clean slot，不追加 hidden `ExceptionState*`；`HirNameRef` 且 resolved type 为 `vref[T]` 的参数/局部 receiver 也可取 clean slot；direct `ref[vref[T]]` / `cref[vref[T]]` 名字引用的 nullary deref receiver（如 `x().run()`）可取 clean slot；tuple 下标读出 vref 的窄路径也可取 clean slot，包括普通顶层 `tuple[vref[T], ...]` 值、`ref` / `cref` deref 后的 tuple 值、静态下标（如 `items[0].run()` / `x()[0].run()`），以及所有元素都是 `vref` 且 index 不创建 cleanup / 不提前 unwind 的动态下标（如 `items[idx].run()` / `x()[idx].run()`）；从 `HirNameRef` 起始的 vref 字段 receiver 链（例如 `self.item.run()` / `box.item.run()` / `self.holder.item.run()`）也可取 clean slot；从 direct `ref` / `cref` 名字引用 nullary deref 起始的 vref 字段 receiver 链（例如 `box().item.run()`）也可取 clean slot；普通 clean function 返回 `vref` / `ref` / `cref` 且不创建 cleanup 临时对象时，立即 deref 后的字段链（例如 `make_runner(p).run()`、`make_box(p)().item.run()`）也可取 clean slot；受限 `new Class(...)` 后立即 deref 的字段 receiver（heap object、非 placement、非 array、constructor 支持 zero-cost、实参无 cleanup/unwind）也可取 clean slot，例如 `new Box(vref[Runner](p))().item.run()`；constructor 若抛异常，会通过 payload/object ctor cleanup landing 释放已分配 heap object 并进入当前 EH region；`Class` 带 `__del__` 或 owned field cleanup 不再单独阻止这条直接 heap-ref deref 路径，因为它不产生当前表达式拥有的 class-value temporary。active zero-cost EH region 内会拆出 raw object 与 clean wrapper pointer 并生成 indirect `invoke`，使 clean wrapper 抛出的异常进入本地 landingpad；无 active EH region 但当前函数有 owned local / constructor initialized-field cleanup 时，同样会生成 clean indirect `invoke` unwind 到 `function_cleanup_landing`，cleanup 后释放 owned local 并用 LLVM `resume` 继续传播。clean wrapper 可桥接 legacy actual method：用局部 legacy exception state 调用 actual method，若 flag 置位则通过 `cy_throw` 重新进入 zero-cost unwinder。explicit caller、更深层/复杂 ownership 的 nested vref-bearing 数据、返回 class value 并形成需要 cleanup 临时对象的函数调用结果字段、实参需要 cleanup 或可能在构造前 unwind 的 `new` receiver、复杂 receiver 表达式、需要调用实参 cleanup 的 vref target 和更复杂 ownership 场景仍保守，等待 vref receiver 分析与 cleanup landing 设计继续扩展。runtime callable 迁移已推进到 clean value、基础 clean indirect call、function cleanup-only indirect `invoke` 和基础 active EH clean indirect `invoke`：无捕获或受限 by-value 捕获且捕获环境可 clean 的函数值，可以在 clean callable 参数/字段/局部/list 元素和本地/顶层 tuple 元素上下文中生成 clean callable thunk/value；target 若仍是 legacy explicit ABI，则 clean thunk 用局部 `ExceptionState` bridge 转回 zero-cost unwinder。`def apply(f: callable[[...], T]) -> T: return f(...)`、`f: callable[...] = target; return f(...)`，以及 `try: return f(...) except ValueError: ...` 这类可证明 clean 的动态调用中，不再被迫保留 hidden `ExceptionState*`；本地 `tuple[callable]` literal、顶层 `tuple[callable]` 参数和 clean helper 返回的顶层 `tuple[callable]`，静态下标调用、direct loop 调用和保存 iterator 后调用都可生成 clean indirect `invoke`。codegen 会在需要本函数 cleanup 或 active EH region 时从 callable aggregate 拆出 code pointer/env 后发 LLVM `invoke`。接收 callable 参数的函数若仍是 legacy explicit ABI（例如尚未迁移的 `try/finally` return-through-call 组合），实参函数值会保守保持 legacy callable ABI，避免 clean/legacy 函数指针类型混用。by-ref 捕获、legacy callable 参数/storage，以及更复杂 `finally` / constructor cleanup 组合仍保守或待验证。普通编译期函数 alias 不因此被强制保留 callable ABI。后续必须继续迁移更广泛的 vref dynamic method call，并扩展 callable cleanup/finally 组合。非 vref iterator protocol 已有受限 zero-cost `StopIteration` 分流：`__next__` unwind 到 iterator 专用 landingpad，`StopIteration` 进入 loop merge，其它异常进入外层 handler 或 `resume`，并由测试锁住无旧 `iter_exc_state`。受限 `variant[...]` 值可在所有成员类型都支持 zero-cost fast path 时进入 clean ABI；class value variant 的 method dispatch 已复用 EH-aware call builder，active zero-cost `try` 中会生成 caller-side `invoke`。module lifecycle 已支持受限 class module global：plain/destructible class global、只继承 interface-only base 的简单 class global、以及带无关 legacy sibling method 但 lifecycle 实际调用链 clean 的 class global，其 `__cy_module_init` / `__cy_module_fini` 可保持 clean signature，constructor 在 init helper 中使用 `invoke`，constructor unwind 进入 cleanup-only landing 回滚已初始化全局并 `resume`；initializer 中调用 explicit ABI helper、真正带存储 base 的继承、协议/vref/callable 字段、legacy constructor/assign/destructor 和更复杂 ownership 仍保守回退。
  - 当前补充：受限 `new Class(...)` vref receiver 的 constructor 实参可以来自普通 clean helper call，例如 `new Box(make_runner(p))().item.run()`，前提仍是 helper 和实参不创建 cleanup 临时、不在构造前向外 unwind。
  - 当前补充：非 vref iterator protocol 的非 `StopIteration` 异常传播已补齐 cleanup 主线。`__next__` 抛出的普通异常在进入外层 handler 或继续 `resume` 给 caller 前，会先执行当前 try/function cleanup；局部精确 class value guard 即使定义 `__del__` 也可保持 zero-cost function ABI，不再仅因析构 cleanup 回退旧 `ExceptionState*`。
  - 当前补充：非 vref iterator protocol 的 `__iter__` 初始化调用也已接入 clean `invoke` / cleanup-only invoke。`__iter__` 抛出普通异常时，当前 try scope 或函数级 cleanup 会先释放局部 guard / owned value，再把异常交给外层 handler；不会因为 loop 尚未进入 `__next__` 专用 landingpad 而漏清理。
  - 当前补充：direct attr-call 和 sequence protocol direct call 的 function cleanup-only 主线已补齐。普通 module attr call、staticmethod、class method、variant member/static method，以及非 vref sequence protocol `__len__` / `__getitem__` / `__setitem__`，在无本地 handler 但当前函数存在 cleanup 时，会通过统一 call builder 生成 cleanup-only `invoke`；callee 抛出的异常会先释放局部 guard / owned value，再 `resume` 给外层 handler。
  - 当前补充：operator overload、class value constructor 和 class assignment helper 也已接入 function cleanup-only 主线。`a + b` 这类用户重载调用、`value = Box()` 构造器调用，以及 `right = left` 触发的 `__assign__`，在无本地 handler 但当前函数存在 cleanup 时会先进入 cleanup landing 释放局部 guard / owned value，再把异常 `resume` 给外层 handler。cleanup-only invoke 的触发条件已收紧为“cleanup range 会实际发出 destructor/free/destroy 指令，或 constructor initialized-field cleanup 存在”，避免无析构普通 class value 引入空 landingpad。
  - 当前补充：vref dynamic method 的普通 value 实参可以来自 clean helper call，例如 `x.add(seed())`；active zero-cost EH region 内 helper call 按 clean EH 边界降低，后续 vref wrapper 仍取 clean slot 并生成 indirect `invoke`，caller 不携带 hidden `ExceptionState*`。
  - 当前补充：无本地 handler 但存在 owned local cleanup 时，vref dynamic method 的 helper 实参与 vref call 本身都会接入 function cleanup-only landing；helper 抛出或 wrapper 抛出都会先释放 owned local 再 `resume`，no-unwind helper 仍保持普通 `call`。
  - 当前补充：vref dynamic method 的顶层 clean callable 参数也已覆盖 function cleanup-only 场景；caller 传 clean callable value，actual method 内 indirect `invoke` callable target 抛出的异常可经 vref wrapper 传播回 caller cleanup landing，先释放 owned local 再 `resume`。
  - 当前补充：`vref[Interface](t())` / `vref[Interface](t(args))` 的第一条 owned-erased result 主线已接通，其中 `t: type[Interface]`。语义阶段只在 vref construction 上把 interface type-object constructor call 标记为内部 owned result；MIR 会写入 hidden addressable local、登记 `type_object_owned_result` cleanup，并用 `TYPE_OBJECT_OWNED_RESULT_VREF` 通过 `(target_key_hash, actual_type_id)` witness lookup 构造 vref view。普通 `type[Interface]()` 仍保持 by-value `variant[...]` 语义；当前在 active EH 中只放开无 constructor 或 constructor 可证明 no-unwind 的 clean constructor table fast path，带 kwargs 或可能抛出的 constructor 仍保守后置。
  - 当前补充：owned-result vref 直接 dynamic call 的 cleanup 主线已接通。`vref[Interface](t(args)).method()` 会作为 clean receiver 取 clean slot 并生成 indirect `invoke`；若 method 抛异常，unwind edge 先进入 `call_exception_cleanup` 销毁 hidden owned result，再 `cy_rethrow` 到原 active try landing。clean wrapper 对 clean actual method 也收缩为直接 call/return，避免 wrapper 内部多一层无资源 cleanup 的 `invoke/resume`。
  - 当前修正：普通 class-as-interface 的 `@interface` method default body 也允许参与 zero-cost fast-path 判定，避免接口类自身作为 runtime actual 时清空 clean callable 参数 metadata；class-as-interface vref clean wrapper 现在和 Protocol vref 一样可使用 clean callable layout，legacy callable storage 负例仍保持 legacy ABI。
  - 当前修正：普通 class-as-interface 的 `vref[Base]` 参数 receiver dynamic call 已进入 clean EH 主线。clean vref dispatch 的 thrown-name 分析会枚举目标 class 的 runtime actual methods，并把 actual method 的 thrown set 合并进外层 `try/except` 判定；legacy 签名但函数体可分析的 interface default actual 只作为 vref wrapper 内部 fallback，不放宽普通 direct call。无本地 handler但可能向外 unwind 的 clean vref call 现在会生成 cleanup-only landingpad 并 `resume`，因此 `dyn(x: vref[Base]) -> x.fail()` 和调用方 `try/except ValueError` 可同时保持无 `__cy_exc_state` / `call_exc_flag`。
  - 当前补充：第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` storage 已接入 clean vref receiver 主线。参数、clean helper 返回值、direct loop、`enumerate(list)`、dict `values()` / `items()` loop，以及保存后的 `iter(list)` / `iter(dict.values())` / `iter(dict.items())` 再循环读取 tuple 后动态下标调用，都可在 active zero-cost EH region 中生成 clean slot indirect `invoke`，不再因为 saved iterator value 是 `tuple[vref...]` 而回退 hidden `ExceptionState*`。
  - 当前补充：顶层 `list[vref]` 参数经过局部名字重绑定后仍保持 clean receiver 语义，例如 `copy: list[vref[T]] = items; copy[i].method()` 在 active zero-cost `try/except` 中会继续生成 clean slot indirect `invoke`，不会因为中间变量丢失 clean vref storage 判定。
  - 当前补充：catch body 内也允许顶层 `tuple[vref...]` / `list[vref]` / `dict[..., vref]` 和第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 局部复制后动态调用。内层 `except ValueError` 中 `copy = items; return copy[i].recover()` 或 `return copy[i][j].recover()` 若抛出新异常，会通过 clean vref indirect `invoke` 关闭当前 catch并交给同函数外层 handler，不再让整个 handler 回退 hidden `ExceptionState*`。
  - 当前修正：vref sequence / iterator protocol magic methods（`__len__` / `__getitem__` / `__setitem__` / `__iter__` / `__next__`）已纳入 clean vref surface。`for item in dyn_values`、`99 in dyn_values`、`dyn_values[i]` 和 `iter(dyn_values)` 等协议 lowering 在 active EH region 中会取 clean slot 并生成 indirect `invoke`；`StopIteration` 仍由 iterator 专用 landingpad 分流。clean wrapper 调 clean actual method 使用直接 `call` / `ret`，由调用点负责 `invoke` 和 cleanup；legacy wrapper 继续作为旧 ABI bridge。
  - 当前修正：简单 return-through-finally 的 runtime callable 参数和局部 clean callable 变量调用也已迁移到 clean indirect `invoke`。lowering 阶段会保留当前 HIR function 上下文，使 `try: return f(...) finally: mark()` 能识别 `f` 是 clean callable 参数或由 clean target 初始化的局部 callable 变量；`f(...)` 的异常边进入 `zero_finally_cleanup`，执行 `finally` 后继续传播给外层 handler。无父 EH region 时，cleanup landing 会在 `resume` 前释放 callable env 和 owned local。`finally` body 中调用 clean callable 参数或基础 clean vref dynamic method 也会生成 indirect `invoke`，新异常可覆盖旧异常，并在旧异常是用户 payload 时先清理旧 payload。仍保守的部分是捕获闭包、legacy target、容器元素 callable、复杂 vref receiver、constructor cleanup / 捕获环境 ownership 组合。
  - 当前修正：受限 zero-cost class 的顶层 callable 字段已迁移到 clean storage。class LLVM layout 会为这类字段使用 clean callable value type，MIR 字段 GEP/load/store/cleanup 会传播 `callable_abi=clean`，`new Class(function)` 会生成 clean callable thunk，字段直接调用或读到局部后调用，都可在本地 `try/except` 中生成 clean indirect `invoke` 并捕获异常；`try/finally` 中 `return box.f(...)` 和 `finally` body 中 `box.f(...)` 抛出新异常覆盖旧异常的路径也已有回归锁住。普通 class method 返回 clean callable 字段（如 `return self.f`）时，method call result 也会继承 clean callable ABI，调用方接收后再动态调用不会回退 legacy callable storage。constructor 中 clean callable 参数写入字段后再抛异常的路径已覆盖：参数名从 materialized slot 读取，字段 store 复制 captured env，构造失败 cleanup 会分别释放参数槽和已初始化字段的 owner。本地 `list[callable]` literal 在所有元素都是 clean callable value 时会携带 clean 元素 ABI metadata；显式注解的空 `list[callable] = []` 也可作为 clean list，后续 append/get/cleanup 与 `values[0](...)` 使用 clean callable layout；顶层 `list[callable]` 参数在 clean 函数中也会作为 clean element layout 进入 MIR，callee 内取元素调用可保持 clean indirect `invoke`；返回 clean `list[callable]` 的 helper 会在 return copy 和调用方接收处保留元素 clean ABI metadata，调用方在本地 `try/except` 中取元素调用仍可生成 clean indirect `invoke`。`list[callable]` slice / concat 已传播 clean 元素 ABI，`source[:]`、`left + right` 和 slice replacement cleanup / retain 后再取元素调用不会回退 legacy callable layout。本地 `tuple[callable]` literal、顶层 `tuple[callable]` 参数和 clean helper 返回的顶层 `tuple[callable]` 也已携带 per-element callable ABI metadata，静态下标调用、direct loop 调用和保存 iterator 后调用都可保持 clean indirect `invoke`。顶层 `dict[..., callable]` value storage 已带 `dict_value_callable_abi=clean` metadata，dict literal、参数槽、return copy、调用结果、get/set/copy/cleanup 都会按 clean callable value layout 处理，`values[key](...)` 可保持 clean indirect `invoke`；direct `for f in values.values()`、`for _, f in values.items()`、`for item in values.items()` 与 `for _, item in enumerate(values.items())` 会把 clean value ABI 传播到 loop target 或 items tuple target。保存的 dict view iterator 也会传播 clean callable value ABI；dict callable key、set callable storage、legacy callable storage 和更复杂 constructor cleanup / ownership 组合仍保守。
  - 当前补充：clean callable value 的 ABI metadata 已进一步贯通函数名 alias、module-level function alias、容器期望签名和动态 tuple 下标。`factory = make` 这类全局 callable storage 会按 clean callable type 声明，避免 clean value 写入 legacy slot；`list[callable]` 元素取出后赋给局部变量仍保留 clean ABI；所有元素均 clean 的 `tuple[callable]` 动态下标 `funcs[i](...)` 会在 merge result 上保留 clean ABI 并拆出 code/env 做 indirect `invoke`；clean callable thunk 会按 expected callable signature 适配返回值，例如把 `int64` return box 成 `variant[int64, str]`。
  - 当前修正：clean callable thunk 已支持 legacy explicit target bridge。无捕获函数值，以及 by-value 捕获且捕获类型支持 zero-cost fast path 的 local function callable，可以生成 clean callable thunk；若 clean captured closure 调用在无本地 handler 但有 owned local 的函数中 unwind，会进入 `function_cleanup_landing` 释放 closure env 和其它 owned local 后 `resume` 给外层 handler。若目标函数仍带 hidden `ExceptionState*`，thunk 会分配本地 state 调用目标，检测 flag 后通过 `cy_throw` 转回 zero-cost unwinder。legacy callable thunk 也已支持 clean target bridge：旧 callable value layout 继续接收调用方传入的 `ExceptionState*`，但 thunk 内部用 `invoke` 调 clean target，landingpad 捕获 C++ carrier exception 后把 caught `type_id` / `message` / `payload` 写回旧 state。同一个 target 可同时生成 legacy thunk 和 clean bridge thunk；by-ref 捕获、legacy callable storage 和 explicit ABI callable 参数仍强制 legacy callable value，避免 struct ABI 混用，但不再要求无捕获或受限 by-value 捕获的 clean target 函数整体回退 explicit ABI。
  - 当前修正：nested function declaration 不再污染外层函数的 zero-cost 判定。声明本身不在外层 hot path 执行，因此外层函数是否保持 clean signature 只看实际表达式边界：局部函数被调用、作为 callable 返回、写入 storage 或形成 by-ref captured callable 时，再按 callable ABI / closure ownership 规则判断。当前 by-ref captured callable value 仍保持 legacy callable layout，但返回它的 factory 不再仅因内部 local function 声明而携带 hidden `ExceptionState*`；未使用的 nested helper 也不会把可直接 clean 的 target 函数拉回 explicit ABI。
  - 当前补充：by-value 捕获 clean `tuple[callable]` 已纳入主线 closure ABI。closure value lowering 会记录捕获源的 callable ABI / tuple element callable ABI metadata，env layout、copy 和 release 都按 clean tuple element layout 处理；从 clean tuple 或 clean dict value 中取出的 callable 赋给局部变量后也继续保留 clean ABI。`list[tuple[callable]]`、`dict[..., tuple[callable]]` 的第一层嵌套容器元素级 ABI metadata 已打开：list/dict literal、append/set、get addr、copy、slice/slice replacement 和 cleanup/dtor wrapper 使用同一 clean tuple element layout；by-ref captured callable 仍保持 legacy tuple layout，不会仅因类型为 `tuple[callable]` 被误升级。保存的 dict view iterator 已覆盖 clean callable value 主线；更深层 nested callable storage 仍保守。
  - 当前修正：attribute-style call 的 callable 实参 ABI 现在与普通 direct call 对齐。module-qualified call、`@staticmethod` call 和普通 class method call 在目标 callee 仍是 legacy explicit ABI 时，会把传入函数值按 legacy callable lowering，避免 clean callable struct 传给 legacy callable 参数；callee 可 zero-cost 时仍允许 clean callable 实参。传入 legacy callable 参数的无捕获 clean target 由 legacy thunk bridge 负责异常转换，不再被 runtime callable target 收集强制拉回 explicit。
  - 当前修正：vref dynamic method 的顶层 callable 参数已具备受限 slot 级 ABI metadata。若该 slot 的运行时 actual methods 都可 zero-cost，且对应参数都是顶层 `callable[...]`，clean vref wrapper 与调用点会使用 clean callable layout，actual method 参数也保持 clean ABI；legacy vref wrapper 会把 legacy callable 参数包装成带 copy/release 回调的 clean adapter 后再调用 clean actual method，保持双 slot vtable 兼容。若 actual method 因 tuple 等 legacy callable storage、需要 interface slot instance 做签名/default/return 适配，或其它 unsupported body 仍为 explicit ABI，该 slot 参数继续保持 legacy callable layout，避免 clean wrapper 签名和 legacy actual method 参数 layout 混用。runtime actual method 与 interface slot 同签名、return 不是 variant/union 且已是 clean signature 时，clean vref wrapper 会直接调用 runtime actual method，不再绕过 explicit interface-slot shim；variant/union return 的 slot instance 可能携带 selected-index/closed-slot body 适配，因此仍保守保留 shim。无捕获 clean target 和受限 by-value captured clean target 不再被强制降级为 explicit ABI。更完整的元素级 callable storage ABI metadata 仍待迁移。
  - 当前修正：vref actual method 不再因为出现在 vtable 中就默认强制 legacy ABI。无 runtime callable storage 参数的 actual method 可保持 clean signature；clean wrapper 直接调用 clean actual method，legacy wrapper 通过 `invoke + landingpad` bridge 调 clean actual method，并把 caught exception 写回旧 `ExceptionState*`。只有 value 参数中含 runtime callable storage 的 vref method 仍保守保持 legacy actual method ABI，等待 per-parameter callable ABI metadata。
  - 当前修正：zero-cost 高阶函数返回 callable 参数时会把该参数视为 clean callable source，例如 `def forward(f: callable[[...], T]) -> callable[[...], T]: return f`；调用方接收 `forward(target)` 后再在本地 `try/except` 中动态调用，会继续生成 clean callable value 与 indirect `invoke`，不再因为返回值 ABI 被误判成 legacy 而回退 hidden `ExceptionState*`。
  - 当前修正：catch body 中 `tuple[callable]` 和 `dict[..., callable]` view / saved iterator loop target 的 clean callable metadata 已接入支持性判定和 thrown-name 分析。`except ValueError: for f in values: return f(...)`、`for f in values.values(): ...`、`for key, f in values.items(): ...`、`it = iter(values); for f in it: ...`、`it = iter(values.values()); for f in it: ...`、`it = iter(values.items()); for key, f in it: ...` 这类路径可在同函数外层 `except BaseException` 中保持 clean callable ABI，生成 indirect `invoke`，不再因为 loop target、dict view construction 或 iterator construction 丢失 clean context 回退 hidden `ExceptionState*`。
  - 当前修正：无同函数父 EH region 的 `try/finally` unwind cleanup 会在 `resume` 前使用 try body 降低完成、离开 try scope 前保存的 cleanup snapshot，释放当前函数 pending owned local / callable env；这覆盖普通 zero-cost direct call unwind、try body 内部创建的 owned list/dict/set，以及 clean callable return-through-finally，避免正常路径 lowering 清空 compile-time cleanup stack 后异常路径漏清理。
  - 当前修正：constructor 与普通 method 的 class-constraint 参数实例化规则已对齐。即使实参类型与注解 class 完全相同，也会生成 concrete function instance，而不是只在子类实参时实例化；constructor resolution 会返回该 instance，并在 owner class 上下文中重新 infer，避免 MIR 跳过模板 `__init__` 却仍在 zero-cost `invoke` 中引用未声明 callee。
- Plan A1 的隔离工作已启动：
  - `ExceptionLoweringMode` 已加入，`DEFAULT_EXCEPTION_LOWERING_MODE` 已指向 `ZERO_COST`；旧 `EXPLICIT_STATE` 只应由 unsupported boundary 或 legacy shim 显式选择。
  - `MirFunction` 已记录 exception lowering mode。
  - 显式 state ABI 判断已集中到 helper，避免后续迁移时继续依赖裸 `uses_exception_abi` bool。
  - 迁移期已增加保守的混合 ABI 防线：zero-cost fast path 遇到显式异常 ABI callee 会回退；显式 ABI caller 的调用闭包会把可能被显式调用链触达的 throwing callee 保守纳入 explicit mode，避免 C++ carrier exception 越过旧 flag-based handler。
  - `main` 中带本地 `try` 且 module lifecycle 只包含自动 `__name__`、简单 primitive 全局初始化、受限 plain/destructible class module global、只继承 interface-only base 的简单 class module global，或带无关 legacy sibling method 但 lifecycle 实际调用链 clean 的 class module global 时，已可使用 zero-cost lowering；module lifecycle call 在顶层 uncaught EH region 中会生成 `invoke`。initializer 调用 explicit ABI helper、真正带存储 base 的继承、协议/vref/callable 字段、legacy constructor/assign/destructor 等仍保守使用显式 ABI。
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
- Grounding to always-inline builtin 已经启动：
  - `GroundedFunction` 已增加 inline/purity 类元数据。
  - `generate_basictype_ops.py` 会生成 inline primitive 的 `GroundedFunctionKind.INLINE_PRIMITIVE`、`InlinePolicy.ALWAYS` 和 `Purity.READNONE` metadata；回归测试会在临时目录重新运行 generator，并和 checked-in `cyc/grounding/primitive_types.py` 全文比较，避免手写 generated file 或 generator 漂移。
  - primitive arithmetic、comparison、division/modulo、bitwise、shift 已在 MIR 层以 grounded inline builtin call 表达，并通过 internal `alwaysinline` LLVM 函数落地；代表性用户 primitive operator 的 MIR 函数体不残留对应 numeric opcode，用户 `__add__` overload 会优先落到用户方法 symbol 而不是 primitive fallback。
  - `+`、`-`、`*`、`/`、`//`、`%`、`<`、`>=`、`!=`、`&`、`|`、`^`、`<<`、`>>` 的代表路径已有 IR 级测试覆盖。
  - primitive scalar conversion codegen 已集中到 inline builtin helper，基础 `sext` / `zext` / `trunc` / `sitofp` / `fpext` / `fptrunc` 路径已有 IR 级测试覆盖；`uint -> float` 与 `float -> int/uint` 当前仍由 type checker 拒绝，并有负例锁住边界。
  - 旧的 C++ arithmetic support header 已从 support 链接链路移除，support IR 不应再声明或定义 inline primitive fallback。
  - O1+ 编译和 support 链接后会检查 inline primitive call 是否残留，发现即失败；残留检查的 symbol 集合从 grounding registry 中所有 supported inline primitive 派生，并已有测试锁住 checker 与 registry 的一致性。
- 当前验证样本：
  - `python -m unittest tests.unit.test_codegen_eh tests.unit.test_exception_abi tests.unit.test_mir_eh`：371 tests OK。
  - `python -m unittest tests.integration.test_optimization_cli tests.unit.test_compare_fibonacci_perf`：60 tests OK；其中包含真实 `fibonacci.cy` 的 O3 hot-path guard、primitive MIR grounded-call 入口检查、用户 overload 优先级检查和 compare-ratio threshold helper。
  - `python -m unittest tests.integration.test_vref_integration`：156 tests OK。
  - `python -m unittest tests.integration.test_heap_lifecycle_integration`：43 tests OK。
  - 压缩全量 `tests.integration.test_ref_model_integration`：0 errors / 0 failures；覆盖 clean callable / vref / nested callable storage / variant auto-box / module-global cleanup 等当前 ref-model 主线样本。
  - `python -m unittest tests.integration.test_exception_integration tests.integration.test_heap_lifecycle_integration tests.integration.test_sequence_iterator_integration`：305 tests OK。
  - `python -m unittest -v tests.integration.test_exception_integration.ExceptionIntegrationTests.test_new_constructor_exception_cleanup_resumes_to_outer_handler tests.integration.test_exception_integration.ExceptionIntegrationTests.test_new_array_constructor_exception_cleanup_resumes_to_outer_handler tests.integration.test_exception_integration.ExceptionIntegrationTests.test_try_except_handles_builtin_exception_from_new_constructor tests.integration.test_exception_integration.ExceptionIntegrationTests.test_try_except_handles_builtin_exception_from_new_array_constructor`：4 tests OK。
  - `python -m py_compile cyc/mir/lifetimes.py cyc/mir/functions.py cyc/mir/ir.py cyc/codegen/objects.py cyc/codegen/llvm_gen.py tests/integration/test_exception_integration.py tests/integration/test_heap_lifecycle_integration.py`：OK。
  - `./cy ir -O3 fibonacci.cy | rg 'define i64 @fibonacci|tail call i64 @fibonacci|invoke|__cy_exc_state|call_exc_flag|_add_int64_int64|_sub_int64_int64|_mul_int64_int64|_div_|_truncdiv_|_mod_'`：只看到干净 `define i64 @fibonacci(i64 %n)` 和递归 `tail call`，未发现异常 state、`invoke` 或 primitive runtime call 残留。
  - `python tools/compare_fibonacci_perf.py --runs 1 --max-ratio 2.0`：当前机器负载下 C++ `-O2` best `0.318000s`，Cy `-O3` best `0.363599s`，Cy/C++ best ratio `1.143x`；绝对值受负载影响，应和同批次 C++ 对比使用。
  - `python -m unittest -v tests.integration.test_exception_integration.ExceptionIntegrationTests.test_str_grapheme_len_counts_ascii_clusters`：OK。
  - `python -m unittest tests.integration.test_string_integration`：4 tests OK。
- 后续仍需补齐：
  - exception ABI 的完整迁移。当前阶段优先补齐主线闭环：普通函数、direct call/method/constructor、基础 `raise`、基础 `try/except`、基础 cleanup 和顶层 clean dynamic-dispatch；复杂 `finally`、深层 storage、完整 payload ownership 与析构期异常策略按 legacy shim / unsupported boundary 后续逐项删除。
  - 未开放的 conversion 语义仍保持编译期拒绝。当前已开放的 integer widen/narrow、signed int-to-float、float widen/narrow 已通过集中 inline conversion body 和 IR 回归锁住；后续若开放 `uint -> float` 或 `float -> int/uint`，需要同步补 `uitofp` / `fptosi` / `fptoui` 的语义测试和 residual-call 检查。

## Background: Cause And Consequence

### Performance Observation

Fibonacci 递归基准中，去掉 `raise` 分支后仍可观察到 Cy 与 C++ 的差距：

```text
Cy -O3:      ~0.106s
C++ -O2:     ~0.086s
```

临时禁用 Cy 当前异常 ABI 后，热路径进一步下降到约 `0.073s`。后续引入保守 staged fast path 后，当前样本已经达到 Cy `-O3` best `0.086013s`、C++ `-O2` best `0.074000s`、ratio `1.162x`。这说明主要成本不是 `_add/_sub` runtime call，而是显式异常状态参数和调用后异常 flag 检查。

当前 IR 形态大致如下：

```llvm
define i64 @fibonacci(i64 %n, ptr %__cy_exc_state)
  ...
  %left = call i64 @fibonacci(i64 %n1, ptr %__cy_exc_state)
  %flag = load i64, ptr %__cy_exc_state
  ...
```

这会让普通路径在每次递归调用后都承担异常传播开销，即使实际没有异常发生。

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
  - `function_uses_exception_abi()`
  - `method_uses_exception_abi()`
- `cyc/mir/functions.py`
  - `_setup_function_exception_state()`
  - hidden exception params 注入。
- `cyc/mir/expression_calls.py`
  - `_append_exception_abi_args_for_call()`
  - `_should_use_exception_abi_for_call()`
- `cyc/mir/exceptions.py`
  - `raise`
  - `try/except/finally`
  - 调用后的 exception flag check。
- `cyc/mir/iterator_loops.py`
- `cyc/mir/iterator_exceptions.py`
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
    EXPLICIT_STATE = "explicit_state"
    ZERO_COST = "zero_cost"
```

- 在 `MirFunction` 或 compile context 中记录当前 exception lowering mode。
- 收敛 hidden exception param 的生成入口，避免散落在多个 lowering helper 中。
- 给 `ExceptionState` 相关名称加集中常量，便于后续搜索和删除。

当前状态：

- `ExceptionLoweringMode.EXPLICIT_STATE` / `ZERO_COST` 已定义。
- `DEFAULT_EXCEPTION_LOWERING_MODE` 已指向 `ZERO_COST`；旧显式 state 只应由 unsupported boundary 或 legacy shim 显式选择。
- `MirFunction.exception_lowering_mode` 已可记录当前 lowering strategy。
- `uses_explicit_exception_state_abi()` 已作为显式 state ABI 的集中判断入口。
- `patch_exception_abi_calls()` 已改用该 helper，zero-cost mode 的函数不会被当作旧 hidden-state ABI callee patch。

验收：

- 默认行为不变。
- 现有异常测试全部通过。
- `rg "__cy_exc_state|ExceptionState|call_exc_flag"` 能定位到有限、明确的旧 ABI 入口。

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
- `ExceptionLoweringMode.ZERO_COST` 的函数可配置默认 personality；普通支持主线的函数已默认选择 zero-cost，unsupported boundary 才显式回退 `EXPLICIT_STATE`。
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
- 生成函数签名不含 `__cy_exc_state`。
- 旧 ABI 模式测试仍可保留，zero-cost 模式新增单测。

### Phase A5: Lower `try/except/finally`

目标：把当前基于 flag dispatch 的异常控制流迁移到 landing pad / catch dispatch。

修改入口：

- `cyc/mir/exceptions.py`
  - `_lower_try()`
  - `_emit_except_dispatch()`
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
- built-in/null-payload `ExceptionRecord` 参数跨函数 raise 已支持 zero-cost throw：`def bounce(e: ExceptionRecord): raise e` 可保持干净函数签名，catch body 中调用 `bounce(e)` 会生成 `invoke` 并传播到外层 zero-cost handler。
- `ExceptionRecord` 安全 alias 传给只读 record-view helper 时可保持 zero-cost：callee 参数必须是 `ExceptionRecord`，且只读取 `message` / `type_id`、做 `type(...)` / `isinstance(...)` 视图操作，或在 caller 可证明唯一用户异常 payload 时读取并本地使用 `payload`；helper 间链式转调会递归合并 use-kind，安全 record-view source 之间的 alias 重新绑定可继续保留 zero-cost；直接 positional / keyword 传参都可保持 clean ABI，容器逃逸、传出、返回、重抛、不确定 alias、自递归/循环递归或多个可能用户 payload 仍保守回退。
- catch body 中可能抛异常的调用现在使用 per-catch cleanup landing：unwind 时会按当前 catch 类型清理旧用户异常 payload 并关闭旧 catch context；若当前函数没有外层 active EH region，则 `resume` 新异常给调用方，若存在同函数外层 handler，则读取新异常字段、关闭新旧 catch context，并重新通过 `cy_throw` 投递到外层 landing。这样避免在当前 catch context 未关闭的情况下传播，也避免用户异常旧 payload 泄漏。
- 内建异常 catch body 直接 `return` 已支持 zero-cost 路径：return 前会发出 `cy_end_catch()`，再执行函数退出清理并返回。
- 受限用户异常 class name / constructor raise 已支持 zero-cost throw：`raise MyError` / `raise MyError(41)` / `raise MyError(code=41)` / `raise MyError(**{"code": 41})` / `raise MyError(seed())` 会分配用户异常 heap payload，将 payload擦除为 `uref` 写入三字段 `ExceptionObject`，再通过 `MirThrowTerminator` / `cy_throw` 进入同一 landingpad dispatch；`except MyError` 可按 class type id 捕获。当前允许无构造器、字段默认 initializer 生成的 synthetic 无参 `__init__`、显式平凡 `__init__`、带默认参数的可默认构造 `__init__`、静态 keyword unpack、构造实参中的普通调用、构造器体内 zero-cost helper 调用，以及构造器体内受限用户异常 direct raise 进入 zero-cost 路径；catch body 中构造器本体 helper 或受限用户异常 direct raise 若抛出新异常，会在旧 catch payload 已清理、旧 catch context 已关闭后，通过 payload constructor cleanup 传播到外层 handler 或调用方；构造实参调用和 payload `__init__` 调用处在 active EH region 内时会生成 `invoke`，并可在 `except MyError as e` 中读取对应字段。
- `@overload __init__` 的用户异常构造器已纳入该受限路径：overload resolution 选中无参或带参构造器后，payload constructor call 会以 `invoke` 进入 active EH region，普通 raise 与 catch body new-raise 的无参/带参组合都有 executable 回归覆盖。
- 受限用户异常对象的 `except MyError as e` 已在 zero-cost 路径下绑定为 payload ref，并通过 IR/executable 测试确认不退回 `ExceptionRecord` 兼容 record；用户异常 catch body 直接 `return` 时已可清理 caught payload 并关闭 catch context；同一 catch 内 payload ref alias 的 `raise copy` 已可保持 clean ABI 并重抛给外层 handler；同一 catch 内抛出另一个用户异常对象时，已通过 executable-link 回归确认会清理当前 payload、`cy_end_catch()` 并传播新 payload 给外层 handler；normal-only `try/finally`、return-through-finally、finally-return/raise override 和 loop-exit-through-finally 在受限条件下可顺序 lower 且不引入 personality、landingpad 或 `__cy_exc_state`；构造器体内 zero-cost throwing helper call、cleanup-safe message 的内建 direct `raise` 或受限用户异常 direct raise 触发的部分字段初始化 cleanup 已通过 constructor-local runtime flag 覆盖；构造器体内调用 explicit ABI helper、消息表达式调用 explicit/dynamic ABI、构造器体内未迁移异常控制流、完整用户异常对象 ownership、用户异常对象 `except as` 的完整对象生命周期语义、完整 unwind `finally` 和更完整的异常路径 cleanup 仍未完成。
- 当前自动 `try` layout 的 physical landingpad 使用 catch-all carrier，Cy-level type matching 使用 `cy_caught_exception_type_id()` 后的 `switch`。这与 `support/eh.cpp` 当前 C++ carrier exception runtime 一致。

### Phase A6: Calls, Iterators, Vrefs, Containers

目标：替换所有依赖 `ExceptionState` 的边缘路径。

重点文件：

- `cyc/mir/expression_calls.py`
- `cyc/mir/iterator_loops.py`
- `cyc/mir/iterator_exceptions.py`
- `cyc/mir/lifetimes.py`
- `cyc/codegen/vref.py`
- `cyc/codegen/objects.py`
- `cyc/codegen/container_utils.py`

实现计划：

- 普通 call 根据当前 EH region 选择 `call` 或 `invoke`。
  - 普通函数调用已先收口到 `_emit_call_or_invoke()`。
  - `_lower_try()` 通过 `_zero_cost_eh_region(region)` 建立 active EH region 后，可让该入口自动发 `MirInvokeTerminator`。
  - 顶层 `callable` / `vref` 值，以及顶层 `ref` / `cref` 包裹的 callable/vref-bearing 数据，可作为普通数据穿过 clean zero-cost 函数；indirect callable call、vref dynamic method call 和 callable/vref wrapper 的 clean ABI 迁移见 `docs/clean-dynamic-dispatch-abi-plan.md`；container/runtime helper 仍需继续迁入同一策略或明确保留兼容 shim。
- 非 vref iterator next 继续走 iterator 专用 EH layout：`StopIteration` 分流到 loop merge，其它异常传播到外层 handler 或 `resume`；该路径不能退回旧 `iter_exc_state`，也不能当普通异常调用迁移。
- container access、runtime allocation 这类可能抛异常的路径逐步统一走 EH-aware call builder 或专用 cleanup landing；当前 owned container direct raise 在无 active EH region 时会在 throw 前清理本函数容器，在 active zero-cost `try/except` 内只清理当前 try scope，owned container 后调用 throwing helper 已通过函数级 cleanup-only landing 清理后 `resume`。
  - 当前补充：顶层 `list/dict/set` 签名已打开受限 zero-cost fast path。`list` element、`dict` key/value 或 `set` element 若不含 dynamic callable/vref ABI 且自身不需要 cleanup，例如 `list[int64]` / `dict[int64, int64]` / `set[int64]`，可作为参数或返回值通过 clean function signature；value-boundary clone 在普通 `call` 和 zero-cost `invoke` 路径保持一致，避免 callee append/set/add 修改 caller 的 source container。runtime keyword unpack 在基础 `dict[str, int64]` 场景下也可保持 clean ABI。容器字段、嵌套容器、class value 元素、callable/vref 元素和其它需要 cleanup 的元素仍保守。
- 析构函数策略先收紧：
  - 第一阶段已采用编译期限制：`__del__` 内直接 `raise`、普通 helper/method/constructor/runtime callable/vref dynamic call 都会被拒绝。
  - 后续再设计 destructor during unwinding。

验收：

- 类、协议、vref、iterator、容器路径测试通过。
- 异常路径不会泄漏需要 cleanup 的对象。
- 析构抛异常的限制有明确错误信息或 runtime 行为。

### Phase A7: Remove Old Explicit ABI

目标：新机制稳定后删除旧 ABI。

删除或改造：

- `cyc/mir/exception_abi.py`
- `MirFunction.uses_exception_abi`
- hidden exception params。
- `append_exception_state_args()`。
- `patch_exception_abi_calls()`。
- `ExceptionStateSlots` 在 codegen 中的特殊处理。

验收：

- 全量测试通过。
- 普通生成 IR 中不再出现：

```text
__cy_exc_state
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
  - runtime support 只保留无法 inline 或不应 inline 的功能。
- 删除不再引用的 arithmetic C++ 函数和 support header。
- 重新生成 `support/support.ll` 并确认没有 undefined symbol。

验收：

- clean build 通过。
- `rg "_add_int64_int64" support/support.ll` 结果符合预期。
- optimized IR 热路径不引用 arithmetic runtime symbol。
- runtime support 文件不再混杂大量可由 LLVM primitive 表达的 arithmetic 函数。

### Phase B6: Documentation And Maintenance Rules

目标：防止之后新增 primitive operator 时又回到 ad-hoc lowering。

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

## Verification Matrix

### Performance Benchmarks

- Fibonacci recursion。
  - 固定对比入口：`python tools/compare_fibonacci_perf.py --runs 3`。
  - 该脚本使用 `fibonacci.cpp` 的报告时间和 `fibonacci.cy` 的报告时间，而不是 shell wall time。
  - 自动门禁可加 `--max-ratio <阈值>`；超出阈值时脚本返回非零，用于后续 CI 或手动 release gate。
  - 当前样本：C++ `-O2` best `0.318000s`，Cy `-O3` best `0.363599s`，Cy/C++ best ratio `1.143x`。
  - 说明：该结果来自 staged no-try primitive/direct-call fast path；完整 zero-cost exception 尚未完成。
- primitive arithmetic loop。
- 函数调用密集微基准。
- try/except 未触发异常的正常路径。
- 异常真实抛出和捕获路径。
- iterator / container-heavy code。

### IR Checks

- 普通函数签名不含 `__cy_exc_state`。
- 正常路径不含 `call_exc_flag`。
- optimized primitive arithmetic 不含 `_add_*`、`_sub_*`、`_mul_*` 普通 call。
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
- import/module 场景下 grounded builtin 可见性。

### Regression Commands

建议每个阶段至少运行：

```bash
python -m unittest tests.integration.test_optimization_cli tests.unit.test_exception_abi
./cy run -O3 fibonacci.cy
./cy ir -O3 fibonacci.cy
```

在 zero-cost exception 阶段，还应增加专门的 EH IR verifier 和 runtime exception tests。
