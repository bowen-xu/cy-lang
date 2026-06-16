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

验收重点是两条线同时成立：异常语义不回退，正常路径 IR 干净。`fibonacci`、小函数递归和无 handler 普通调用在 O1/O2/O3 下不应出现 `__cy_exc_state`、`ExceptionState`、`call_exc_flag`；真实 throw/catch/rethrow、用户异常 payload、`try/finally` cleanup 需要通过 object/executable link 测试验证。

当前阶段的实施线要更窄：先让“普通函数 ABI 默认 clean、direct call / method / constructor 走 EH-aware builder、基础 `try/except` 与基础 `try/finally` 可真实 unwind、Fibonacci 热路径无旧 ABI 残留”闭环。conditional finally override、复杂 payload ownership、嵌套 dynamic callable/vref/container storage、destructor during unwinding 等组合只要被明确归入 legacy shim 或 unsupported boundary，并有一条防止误入 clean path 的回归，就不阻塞当前阶段。后续再按边界逐项删除 shim。

## 计划产物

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
| A0 基线 | 先确认性能瓶颈来自异常 ABI，而不是 primitive call | `tests/integration/test_optimization_cli.py`、`records.md`、`fibonacci.cy` | Fibonacci 热函数 IR 为 `define i64 @fibonacci(i64 %n)`，函数体无 `__cy_exc_state` / `call_exc_flag` / primitive residual call |
| A1 旧 ABI 收口 | 当前 `ExceptionState*` 注入和 flag check 分散，迁移风险高 | `cyc/mir/exception_abi.py`、`cyc/mir/functions.py`、`cyc/mir/expression_calls.py`、`cyc/mir/call_attr.py` | `rg "__cy_exc_state|call_exc_flag|ExceptionState" cyc` 的结果都能归类为集中入口、兼容边界或待迁移点 |
| A2 Runtime EH ABI | MIR/codegen 不能直接猜 C++ carrier 和 payload 布局 | `cyc/eh_abi.py`、`cyc/codegen/eh.py`、`support/eh.cpp` | `cy_throw` / `cy_rethrow` / `cy_begin_catch` / `cy_end_catch` / caught field reader ABI 固定，并有 object/executable link 测试 |
| A3 MIR EH 模型 | 异常控制流不能继续藏在普通 call 和 flag check 中 | `cyc/mir/eh.py`、`cyc/mir/ir.py`、`cyc/mir/exceptions.py`、`cyc/codegen/functions.py` | MIR 可一等表达 `invoke`、landingpad、catch dispatch、cleanup、throw、rethrow、resume；无 EH 函数不生成 EH 噪音 |
| A4 调用点统一 | 任何手写 `Opcode.CALL` 都可能绕过 handler / cleanup | `cyc/mir/expression_calls.py`、`cyc/mir/constructors.py`、`cyc/mir/class_assign.py`、`cyc/mir/sequence_loops.py`、`cyc/mir/variants.py` | active EH region 内可抛调用生成 `invoke`；普通热路径保持干净 `call` |
| A5 核心异常语义 | `raise`、catch binding、rethrow 必须走同一 runtime unwinder ABI | `cyc/mir/exceptions.py`、`cyc/mir/control_flow.py`、`cyc/mir/lifetimes.py` | 内建异常、用户异常 payload、`except ... as e`、bare `raise`、`raise e` 通过真实 unwinder 测试 |
| A6 `finally` / cleanup | `finally` 同时参与 normal、return、break/continue、unwind、override | `cyc/mir/exceptions.py`、`cyc/mir/control_flow.py`、`cyc/mir/cleanup.py` | 当前阶段先覆盖基础 normal / return / unwind cleanup 和已实现 override 纵切；未迁移组合必须显式回退 legacy shim 或 unsupported boundary，并写清删除条件 |
| A7 高级边界 | iterator、callable、vref、variant、module lifecycle 涉及动态 ABI / ownership | `cyc/mir/iterator_loops.py`、`cyc/mir/sequence_loops.py`、`cyc/mir/variants.py`、callable/vref/module lifecycle 相关模块 | 当前阶段只迁移影响主线热路径的顶层 clean storage / direct dynamic call；深层嵌套 storage、复杂 ownership 和析构期异常先作为可搜索边界 |
| A8 删除旧默认路径 | 长期双 ABI 会制造维护债 | `cyc/mir/exception_abi.py`、函数签名和 call lowering 入口、相关文档 | 普通 function / method / constructor 默认不再注入 hidden `ExceptionState*`，旧 ABI 只作为明确兼容 shim |

优先级上，A0-A3 是基础设施，A4-A5 是必须先闭环的用户语义主线，A6 只取基础 cleanup / finally 纵切，A7 只取顶层 clean dynamic-dispatch 纵切，A8 是收尾。任何阶段都不能只看 benchmark；必须同时看异常语义、IR 形态、资源清理和混合 ABI 边界。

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
- O1+ 热路径 IR 中不应出现 `__cy_exc_state`、`ExceptionState`、`call_exc_flag`。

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

- `DEFAULT_EXCEPTION_LOWERING_MODE` 已改为 `ZERO_COST`。函数 lowering 对支持主路径的函数返回 zero-cost mode；对尚未迁移的复杂边界显式返回 `EXPLICIT_STATE`，使旧 ABI 成为可搜索、可删除的 legacy boundary，而不是默认前提。zero-cost 支持性判定已经从整模块开关推进到函数级，避免无关泛型 class 或复杂 module declaration 污染普通 hot function；module lifecycle / init / fini 仍独立保守，但 generic class template 这类无运行时 lifecycle 的编译期声明会被跳过，不再作为 clean lifecycle 的阻塞项。module-level `@interface` function 是普通有函数体的 closed ABI module function 时，也可通过 decorator gate 进入 zero-cost fast path，不再因为 `@interface` marker 被拉回 hidden `ExceptionState*`；class-level concrete `@interface` method / default implementation 同样可通过 method decorator gate，direct call 和基础 vref wrapper 调用不再因为 marker 本身回退旧 ABI。signature-only / ellipsis interface requirement 仍不是 default body，不会被 protocol default materialization 误生成函数。函数值 target 的 clean callable ABI 判定也已改为看 target 函数本身是否可 zero-cost，避免无关 module-level gate 把 `apply(fail)` 这类高阶调用拉回旧 ABI。class value storage 的支持性判定也已和 class method 集合解耦，普通 class value 参数/返回只看字段、继承、析构等 storage 约束，复杂 sibling method 自己保留 legacy shim；继承只含 interface-only base 的 class value 不再因名义基类本身回退旧 ABI，因为这类 base 不贡献 storage layout；同一 storage 判定已同步用于受限 module global class lifecycle，因此只继承 interface-only base 的简单全局对象不会让 `main` / `__cy_module_init` 回退 hidden state；module lifecycle 也不再扫描无关 sibling method，只有实际 initializer / constructor / assign / destructor 调用链仍参与安全性检查；真正带存储 base 的一般继承仍保守，但 legacy by-value direct call 边界已能把 class value call result materialize 成参数地址，不再在 `use(make())` 这类普通调用上触发 LLVM 类型不匹配。顶层 callable 字段 clean storage 也只依赖当前 class value storage layout，不再要求整模块或整个 class method 集合都 clean；direct method owner gate 不再因为 owner class 存在未触碰的 nested callable/vref-bearing 字段而污染该 method，方法自身签名、body dynamic call、return/storage 使用仍由函数级 scanner 判定。
- nested function declaration 已按“声明不是执行边界”处理：外层函数的 zero-cost 支持性判定不再递归要求每个局部函数自身 clean。局部函数只有在被调用、返回为 callable、写入 storage 或形成 captured callable 时，才通过对应表达式位置触发 clean/legacy ABI 判定；by-ref captured callable value 仍保持 legacy layout，但不会反向污染返回它的 factory signature。
- 静态模板和闭合实例的边界已收紧：generic function template、`*args` template、`**kwargs` template 本身仍不是运行时 ABI 目标；但 monomorphized generic instance、fixed-arity varargs instance、fixed-key kwargs instance 已按普通闭合函数参与 zero-cost 判定，不应因为源级模板语法回退 hidden `ExceptionState*`。
- `ExceptionLoweringMode` 已存在，迁移期可区分 `EXPLICIT_STATE` 与 `ZERO_COST`。
- `MirFunction` 已能记录 exception lowering mode。
- `cyc/mir/eh.py`、`cyc/codegen/eh.py`、`cyc/eh_abi.py`、`support/eh.cpp` 已成为 zero-cost EH 的承载位置。
- MIR 已有 `MirInvokeTerminator`、`MirThrowTerminator`、`MirResumeTerminator`、`MirLandingPad` 等基础结构。
- 受限 `try/except`、内建异常、部分用户异常、bare rethrow、catch cleanup、constructor failure cleanup 已有实现基础。
- 同函数内受限 nested `try/except` 已可进入 zero-cost fast path：try body 中 nested try 只要自身可 zero-cost lowering 且 thrown names 可分析，就可以作为整体 lower；未匹配异常会通过 inner unmatched rethrow 接入同函数外层 EH region 或传播给调用方。函数级 fast-path scanner 会跳过已证明 zero-cost 的 try 内部，避免内部 clean dynamic dispatch 被二次扁平扫描误判为 legacy；实际 lowering `_lower_try()` 也会按当前 HIR function 中通往目标 try 的路径重建 clean callable/storage 上下文，覆盖 try 前的 clean callable 字段读取、method 返回值、list/dict/tuple storage、direct loop target 和保存 iterator loop target，避免支持性判定与实际 lowering 分流不一致。catch body 的 fast-path 结构检查会递归扫描分支内部的 unsupported `raise` / 控制流；已证明不向外 unwind 的 nested try 会被 may-unwind 分析跳过，unmatched 异常则通过 per-catch cleanup landing 清理旧 payload 后传播。catch body 中 cleanup-safe 的内建异常或用户异常新抛出，会先在旧 payload 存活时求值，再清理当前 scope、清理旧 caught payload、关闭当前 catch，最后传播到同函数外层 handler 或调用方。catch body 中的基础 clean vref dynamic call 已可关闭当前 catch并把新异常交给同函数外层 handler；顶层 `tuple[vref...]` / `list[vref]` / `dict[..., vref]` 参数，以及第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 参数，复制到 catch-body 局部变量后再动态调用也可保持 clean indirect `invoke`，不再把整个 handler 拉回显式 ABI。未知 clean callable dynamic call 因当前没有 throws metadata，异常集合保守建模为 `BaseException`，因此 `except BaseException` / catch-all 外层处理路径可保持 clean；可追溯到静态函数 target 的 clean callable alias 会使用 target 函数真实 thrown set，因此窄 catch 也可保持 clean。同一 catch body 内 `g = f` 这类 clean callable 局部别名会按语句顺序传播，简单 `if/else` 中对已存在 callable 局部的 clean 赋值会按所有分支交集合并，分支后无论直接 `return g(...)` 还是先 `value = g(...)` 再返回，都不再因为常见 alias/assignment 形态回退旧 ABI。catch-body 支持性判定和 thrown-name 分析已携带 clean `list[callable]` / `dict[..., callable]` / `tuple[callable]` storage 上下文，顶层 clean storage 元素的直接调用、先取出为局部 callable 后调用，以及 catch-body 内 clean storage 局部复制后再调用都可保持 clean indirect `invoke`；callable unwind 时 per-catch cleanup landing 会清理这些局部 copy。runtime `**kwargs` 构造、构造实参或构造器本体调用 explicit ABI helper，或构造器包含未迁移异常控制流时仍保守等待 constructor unwind / catch-cleanup 交互设计；catch body 中调用显式 `ExceptionState*` ABI callee 仍会保守回退。其它 nested try 仍保守回退旧显式 ABI，避免异常越过尚未迁移的 cleanup / handler 边界。
- 带 normal-only / no-unwind `finally` 的 `try/except/finally` 已可复用现有 zero-cost 组件：lowering 会把它结构化视作内层 zero-cost `try/except` 加外层 zero-cost `try/finally`，因此 `except` body 直接 `return` 前仍执行 `finally`，同时函数和调用方不再携带 hidden `ExceptionState*` / `call_exc_flag`。更复杂的 finally unwind / override 组合仍由既有受限 finally 路径或 legacy boundary 处理。
- 当前 built-in except binding / `ExceptionRecord` alias 的重新抛出已区分两类路径：跨函数或无同函数外层 handler 时可直接使用当前 caught exception context `cy_rethrow`；同函数外层 handler 捕获时会先把当前异常的 type/message/payload 复制到新的 `ExceptionObject`，执行 `cy_end_catch()` 关闭当前 catch，再 `invoke cy_throw` 到外层 landing，避免未关闭 catch context 时重新进入外层 handler。相关 JIT 不稳定用例已改为 executable-link 验证。
- 用户异常构造器 fast path 已覆盖经 overload resolution 选中的 `@overload __init__`：普通 raise 与 catch body 中的新抛出都覆盖无参/带参构造器组合，会调用对应 `MyError____init____ov*` constructor `invoke`，保持 clean ABI，不引入 `__cy_exc_state` / `call_exc_flag`。
- 用户异常 payload constructor failure cleanup 已支持更多已初始化字段精度：字段析构已从 caller-side payload cleanup 迁到 constructor-local cleanup；`__init__` 会为已触达的 `self.field` 维护运行时 initialized flag，后续 zero-cost throwing helper call unwind、cleanup-safe 的内建 direct `raise` 或受限用户异常 direct `raise` 时按 flag 精确清理部分初始化字段，再由 caller-side payload cleanup 释放 storage 并继续传播异常。zero-cost direct raise 现在会先构造异常对象/message，再执行本函数 pending cleanup 和 constructor-local cleanup，因此 `raise ValueError(self.field)` 这类消息读取不会看到已析构后的字段状态；cleanup-safe message 当前允许普通 zero-cost direct helper call，helper 若自身 unwind 会进入 constructor cleanup landing 清理已初始化字段，helper 正常返回后再抛目标内建异常。若 `raise MyError(...)` 发生在没有本地 handler 的 helper 中，且 payload constructor 可能 unwind，现在也会生成 cleanup-only landing，释放 payload storage 后用 LLVM `resume` 交给调用方 handler。直线字段初始化、no-unwind 前置调用、normal-only finally、所有分支都 definite initialized 的 `if/else`、无 guard `case _` 覆盖剩余路径的 `match`、bool subject 的无 guard `case True` / `case False` 全覆盖 `match`、受限 `if` 部分初始化字段，以及构造器体内受限用户异常 direct raise 都有 executable 回归；消息表达式调用 explicit/dynamic ABI、更一般的动态对象 ownership、构造器内未迁移异常控制流和复杂 payload record 传播仍需后续设计。
- catch body 中 zero-cost direct helper call 的 unwind cleanup 已改为按 catch clause 生成：cleanup 会清理当前 caught 用户异常 payload 并关闭旧 catch context；没有同函数外层 EH region 时继续 `resume` 给调用方，有外层 handler 时读取新异常字段、关闭新 catch context，并重新 `cy_throw` 到外层 landing，避免 `resume` 绕过同函数 Cy handler。
- 受限 normal-only `try/finally` 已允许 try body 或 finally body 中出现可证明不向外 unwind 的 nested `try/except`：内层 handler 自行完成后，外层 finally 继续按普通控制流执行；函数可因内层 handler 生成 personality/landingpad，但保持 clean signature。
- 受限 return-through-finally 已允许 finally body 调用 zero-cost direct helper，callee 内部可以有已本地处理的 nested `try/except`；try body 或 finally body 中出现可证明不向外 unwind 的 nested `try/except` 时，内层 handler 自行完成后，外层 return/finally 顺序保持不变；try body 内这类 nested try 自身执行 `return` 时也会先触发外层 `finally` 再返回；no-unwind 分析也会把这类 helper 识别为空 thrown set，避免外层 cleanup 生成不必要 call override landing。
- 受限 loop-exit-through-finally 已允许 try body 或 finally body 中出现可证明不向外 unwind 的 nested `try/except`：内层 handler 自行完成后，外层 break/continue-through-finally 顺序保持不变；try body 内这类 nested try 自身执行 `break` / `continue` 时也会先触发外层 `finally` 再跳转；no-unwind 分析也会把这类 helper 识别为空 thrown set；其它带未迁移提前控制流的 nested try 仍回退 explicit ABI。
- 受限 `try/finally` unwind cleanup 已支持同函数外层 handler：cleanup landing 执行 `finally` 后，如果存在外层 active EH region，会通过 `cy_rethrow` 进入外层 landing，而不是用 LLVM `resume` 绕过外层 `except`；无外层 handler 时仍使用 `resume` 传播到调用者，且会在 `resume` 前用进入 try/finally 前保存的 cleanup snapshot 释放当前函数 pending owned local / callable env。这个 snapshot 会在 try body 降低完成、离开 try scope 前抓取，因此也覆盖 try body 内部创建的 owned list/dict/set。`finally` 中可能 unwind 的 zero-cost direct call、clean callable 参数调用或基础 clean vref dynamic method 调用，会通过嵌套 cleanup landing 清理旧用户异常 payload、调用 `cy_end_catch()`；若存在外层 active EH region，新异常会通过 `cy_rethrow` 进入外层 landing，否则 `resume` 给调用者。直接 `raise RuntimeError` 这类 finally 覆盖路径在有外层 EH region 时会使用可 unwind 的 `invoke cy_throw`，避免冷 helper 直接终止进程。try/finally thrown-name 分析会合并 try body 和 finally body 的 thrown set，便于外层 handler 覆盖 override 场景。已证明 no-unwind 的 helper 仍保持普通 `call`，避免在 cleanup 路径引入不必要 EH 噪音。
- 受限条件式 `finally return` / `finally raise` / `finally break` / `finally continue` 已支持：覆盖分支会按 zero-cost cleanup 规则清理旧用户异常 payload，并执行新的控制流；非覆盖分支会在 active catch context 中 `cy_rethrow` 旧异常，避免 `begin_catch/end_catch` 后错误 `resume`。覆盖分支清理旧异常后，如果 return 表达式或 raise 构造实参中的 helper 再抛新异常，该新异常会直接传播到外层 handler，不再重复关闭旧 catch。
- 外层 unwind-finally 的 try body 中已允许嵌套 normal-only `try/finally`、无提前控制流的内层 unwind-finally、可证明不向外 unwind 的 nested `try/except`，以及无提前控制流且 thrown names 可分析的向外 unwind nested `try/except`：内层控制流先自行完成；若 inner unmatched exception 离开内层 try，会先进入外层 finally cleanup，再传播到调用方或同函数外层 handler。带 `return` / `break` / `continue` 的向外 unwind nested `try/finally` / `try/except` 仍保守回退。
- heap `new Class(...)`、array default constructor、sequence protocol direct call 已接入 EH-aware call builder；非 vref `__len__` / `__getitem__` / `__setitem__` 在无本地 handler 但当前函数存在 cleanup 时会生成 cleanup-only `invoke`，异常传播前先释放当前函数 pending owned local / class-value guard。
- 当所有成员类型都支持 zero-cost fast path 时，受限 `variant[...]` 值可进入 clean ABI；class value variant 的 method dispatch 已接入 EH-aware call builder，active zero-cost `try` 中可生成 caller-side `invoke`。
- 普通 direct attr-call 已接入 function cleanup-only 主线：module attr call、staticmethod、class method 和 variant member/static method 在无本地 handler 但当前函数存在 cleanup 时，会通过统一 call builder 生成 cleanup-only `invoke`，再把异常 `resume` 给外层 handler。
- operator overload、class value constructor 和 class assignment helper 已接入 function cleanup-only 主线：用户重载 operator、`Box()` 构造器调用和 `__assign__` 抛异常时，会先执行当前函数 pending cleanup，再传播到调用方 handler。cleanup-only invoke 只在 cleanup range 会实际发出 destructor/free/destroy 指令，或 constructor initialized-field cleanup 存在时生成，避免无析构普通 class value 引入空 landingpad。
- module lifecycle 已有受限 zero-cost 覆盖：simple primitive global、plain/destructible class module global、只继承 interface-only base 的简单 class module global，以及带无关 legacy sibling method 但 lifecycle 实际调用链 clean 的 class module global，可让 `main`、`__cy_module_init`、`__cy_module_fini` 保持 clean signature；class global constructor 在 init helper 中使用 `invoke`，constructor unwind 进入 cleanup-only landing，回滚已初始化 global 后 `resume` 原异常。真正带存储 base 的继承、协议/vref/callable 字段、legacy constructor/assign/destructor 和更复杂 ownership 仍保守。
- 非 vref iterator protocol 已有受限 zero-cost 覆盖：`__iter__` 初始化调用和 `__next__` 迭代调用都不走旧 `iter_exc_state`；`__iter__` 抛出的普通异常会经 active try cleanup 或 function cleanup-only landing 传播，`__next__` 通过 iterator 专用 landingpad 将 `StopIteration` 分流到 loop merge。其它异常在进入外层 handler 或继续向 caller 传播前会先经过当前 try scope / function scope cleanup，确保局部 owned value 和带 `__del__` 的精确 class value guard 被释放。`__next__` 路径仍应保持独立设计，不能退化成普通 `CALL -> invoke` 替换。
- vref iterator protocol 已接入同一主线：`__iter__` / `__next__` 作为 vref protocol surface 进入 clean vtable；`__next__` 在 active EH region 内拆出 raw object 与 clean method pointer，并生成 indirect `invoke`，`StopIteration` 仍由 iterator 专用 landingpad 分流。
- `ExceptionRecord` 安全 alias 传给只读 record-view helper 时可保持 clean ABI：callee 参数必须是 `ExceptionRecord`，且只读取 `message` / `type_id`、做 `type(...)` / `isinstance(...)` 视图操作，或在 caller 可证明唯一用户异常 payload 时读取并本地使用 `payload`；多用户 payload 场景下，`record.payload == None` / `None != record.payload` 这类只判空、不解引用的表达式也按 record-view 处理。helper 间链式转调会递归合并 use-kind，安全 record-view source 之间的 alias 重新绑定可继续保留 zero-cost；直接 positional / keyword 传参都可识别为只读视图，但将 record 放入 dict/list/tuple 等容器、传出、返回、重抛、不确定 alias、自递归/循环递归、unsafe payload cast、payload 传给 helper 或多个可能用户 payload 的内容访问仍保守回退。
- 顶层 runtime `callable[...]` / `vref[...]`，以及顶层 `ref` / `cref` 包裹的 callable/vref-bearing 数据，可作为普通数据穿过 clean ABI；`ref[tuple[vref[T]]]`、`cref[tuple[vref[T]]]` 和 `ref[callable[...]]` 这类未动态调用的地址数据已有回归覆盖。vref vtable 已具备 legacy/clean 双 slot layout；clean vref dynamic call 已打开受限路径：clean caller 中，立即构造且 actual method 可静态解析、target 不创建 cleanup 临时对象的 vref 调用会取 clean slot；`HirNameRef` 且 resolved type 为 `vref[T]` 的参数/局部 receiver 也可取 clean slot；direct `ref[vref[T]]` / `cref[vref[T]]` 名字引用的 nullary deref receiver（如 `x().run()`）可取 clean slot；tuple 下标读出 vref 的窄路径也可取 clean slot，包括普通顶层 `tuple[vref[T], ...]` 值、`ref` / `cref` deref 后的 tuple 值、静态下标（如 `items[0].run()` / `x()[0].run()`），以及所有元素都是 `vref` 且 index 不创建 cleanup / 不提前 unwind 的动态下标（如 `items[idx].run()` / `x()[idx].run()`）；从 `HirNameRef` 起始的 vref 字段 receiver 链（例如 `self.item.run()` / `box.item.run()` / `self.holder.item.run()`）也可取 clean slot；从 direct `ref` / `cref` 名字引用 nullary deref 起始的 vref 字段 receiver 链（例如 `box().item.run()`）也可取 clean slot；普通 clean function 返回 `vref` / `ref` / `cref` 且不创建 cleanup 临时对象时也可作为 receiver，例如 `make_runner(p).run()` / `make_box(p)().item.run()`；`new Class(...)` 后立即 deref 的字段 receiver 也有窄 clean 路径，要求 heap object、非 placement、非 array、constructor 支持 zero-cost；constructor 若向外 unwind，会通过已有 payload/object ctor cleanup landing 释放已分配 heap object 并投递到当前 EH region。实参仍要求不创建 cleanup 临时也不在构造前 unwind；`Class` 自身带 `__del__` 或 owned field cleanup 不再阻止这条直接 heap-ref deref 路径，因为它不会在当前表达式中创建 owned class-value temporary。active zero-cost EH region 内会拆出 raw object 与 clean wrapper pointer 并生成 indirect `invoke`，使 clean wrapper 抛出的异常进入本地 landingpad；无 active EH region 但当前函数有 owned local / constructor initialized-field cleanup 时，也会生成 clean indirect `invoke` unwind 到 `function_cleanup_landing`，cleanup 后释放 owned local并用 LLVM `resume` 继续传播；`finally` body 中的基础 vref 参数 receiver 动态调用也可在旧异常 cleanup 期间生成 clean indirect `invoke`，并在新异常覆盖旧用户异常前清理旧 payload。clean wrapper 可桥接 legacy actual method，局部捕获旧 exception state 并在 flag 置位时 `cy_throw`。explicit caller、更深层/复杂 ownership 的 nested vref-bearing 数据、返回 class value 并形成需要 cleanup 临时对象的函数调用结果字段、实参需要 cleanup 或可能在构造前 unwind 的 `new` receiver、复杂 receiver 表达式、需要调用实参 cleanup 的 vref target 和更复杂 ownership 场景仍保守，等待 vref receiver 分析与 cleanup landing 设计继续扩展。runtime callable 参数和局部 clean callable 变量已可按 clean ABI 间接调用；clean callable value 可以指向 zero-cost target，也可以指向 legacy explicit target，后者由 clean thunk 分配局部 `ExceptionState` 并在 flag 置位时 `cy_throw` 回 zero-cost unwinder。active EH region 内会拆出 `callable_code` / `callable_env` 并生成 indirect `invoke` 进入本地 handler，函数级 cleanup 场景会 unwind 到 cleanup-only landing；简单 return-through-finally 场景会进入 `zero_finally_cleanup`，执行 `finally` 后释放 callable env / owned local并继续传播；`finally` body 中的 clean callable 参数调用可用新异常覆盖旧异常并清理旧用户 payload。by-ref 捕获闭包、legacy callable storage、tuple 等未迁移元素级 storage、以及和 constructor cleanup / 捕获环境 ownership 组合的动态调用仍保守。普通编译期函数 alias 不应因此被强制保留 callable ABI。
- 当前补充：vref dynamic method 的普通 value 实参已覆盖 clean helper call，例如 `x.add(seed())`。在 active zero-cost EH region 中，helper call 本身可走 clean `invoke`，随后 vref clean slot indirect `invoke` 仍进入同一 landingpad，caller 不退回 hidden `ExceptionState*`。
- 当前补充：无本地 handler 但存在 owned local cleanup 时，vref dynamic method 的 helper 实参与 vref call 本身都会接入 function cleanup-only landing。helper 抛出或 vref wrapper 抛出都会先释放当前函数 owned local，再用 LLVM `resume` 继续传播；no-unwind helper 保持普通 `call`。
- 当前补充：vref dynamic method 的顶层 clean callable 参数已覆盖 function cleanup-only 场景。caller 传 clean callable value，vref wrapper 取 clean slot，actual method 内部 indirect `invoke` callable target 抛出的异常可经 wrapper 传播回 caller cleanup landing，先释放 owned local 再 `resume`。
- 当前补充：顶层 `list[vref[T]]` 与 `dict[K, vref[T]]` 已进入受限 clean dynamic dispatch 主线。`list[vref]` / `dict[..., vref]` 参数、返回值和返回后保存到局部变量的路径可保持 clean signature；active `try/except` 中的 `items[idx].method()` / `items[key].method()` 会取 clean vref slot 并生成 indirect `invoke`，异常进入本地 handler；`for item in items:`、`for idx, item in enumerate(items)`、`for item in items.values():` 和 `for key, item in items.items():` 这类 loop target receiver 也会保持 clean indirect `invoke`；保存后的 `iter(list[vref])`、`iter(dict.values())`、`iter(dict.items())` iterator loop target 也已接入同一 clean vref receiver 主线。第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 取出 tuple 后再动态下标的 receiver 也可取 clean slot，例如 `items[i][j].method()` / `items[key][j].method()`；对应 direct loop、enumerate、dict values/items loop 和 saved iterator loop target 也已保持 clean indirect `invoke`。index/key 表达式必须不创建 cleanup 临时且不在下标前 unwind；dict key 类型不能含 runtime callable/vref dynamic ABI；缺 key 语义不是本切片的 catchable EH 范围；更深层 nested vref storage 仍保守。
- 当前修正：普通 class-as-interface 的 `@interface` method default body 现在允许进入 zero-cost fast-path 判定，避免接口类自身作为 runtime actual 时把 clean callable 参数 metadata 清空；class-as-interface vref clean wrapper 可和 Protocol vref 一样使用 clean callable layout。
- 当前修正：普通 class-as-interface 的 `vref[Base]` 参数 receiver dynamic call 已可保持 clean EH。thrown-name 分析会从 `vref` target 推导 runtime actual methods，合并 actual method 的 thrown set，使调用方 `try/except` 可证明覆盖 `x.fail()` 这类动态调用；无本地 handler但可能向外 unwind 的 clean vref call 会生成 cleanup-only landingpad 并 `resume`，避免 wrapper 抛出的 C++ carrier exception 越过调用方 handler。
- 当前补充：vref protocol magic methods（`__len__` / `__getitem__` / `__setitem__` / `__iter__` / `__next__`）已作为协议 surface 进入 vtable，即使未显式标记 `@interface`；sequence / iterator lowering 可在 active EH region 内拆出 raw object 与 clean method pointer 并生成 indirect `invoke`。clean wrapper 调 clean actual method 时使用直接 `call` / `ret`，由调用点的 indirect `invoke` 负责异常边和 cleanup；legacy wrapper 仍作为旧 `ExceptionState*` 兼容桥。runtime actual method 与 interface slot 同签名、return 不是 variant/union 且已是 clean signature 时，clean wrapper 会直接调用 runtime actual method，不再绕过 explicit interface-slot shim；需要 slot instance 做签名/default/return 适配的路径仍保守保留 shim/bridge。variant/union return 的 slot instance 可能携带 selected-index/closed-slot body 适配，不能仅按 ABI 签名等价删除。
- 简单 return-through-finally 的 runtime callable 调用已接入 clean indirect `invoke`：lowering 阶段保留当前 HIR function 上下文，使 `try: return f(...) finally: mark()` 能识别 `f` 是 clean callable 参数或由 clean target 初始化的局部 callable 变量；`f(...)` unwind 到 `zero_finally_cleanup`，执行 `finally` 后继续传播给外层 handler，caller / target / handler 均不需要 hidden `ExceptionState*` 或 `call_exc_flag`。若没有同函数父 EH region，cleanup landing 会使用进入 try/finally 前保存的 cleanup snapshot，在 `resume` 前释放当前函数 pending owned local / callable env。
- 受限 zero-cost class 的顶层 callable 字段已迁移到 clean storage：class LLVM layout 会为对应字段使用 clean callable value type，MIR 字段 GEP/load/store/cleanup 会传播 `callable_abi=clean`，`new Class(function)` 生成 clean callable thunk，字段读到局部后可在本地 `try/except` 中生成 clean indirect `invoke`。constructor 中 clean callable 参数写入字段后再抛异常的路径已覆盖，字段 store 会复制 captured env，构造失败 cleanup 会分别释放参数槽和已初始化字段的 owner。本地 `list[callable]` literal 在所有元素都是 clean callable value 时会携带 clean 元素 ABI metadata；显式注解的空 `list[callable] = []` 也可作为 clean list，后续 `append(clean callable)`、list get/cleanup 与 `values[0](...)` 使用 clean callable layout。顶层 `list[callable]` 参数在 clean 函数中也会作为 clean element layout 进入 MIR，callee 内取元素调用可保持 clean indirect `invoke`；`list[callable]` slice / concat 后会继续保留 clean 元素 ABI。本地 `tuple[callable]` literal、顶层 `tuple[callable]` 参数和 clean helper 返回的顶层 `tuple[callable]` 会保留 per-element clean callable ABI metadata，静态下标、direct loop 和保存 iterator loop 中的 callable 调用都可保持 clean indirect `invoke`。顶层 `dict[..., callable]` value storage 会保留 clean callable value ABI metadata，dict value 下标调用可保持 clean indirect `invoke`；direct `for f in values.values()`、`for _, f in values.items()`、`for item in values.items()` 与 `for _, item in enumerate(values.items())` 也会把 clean value ABI 传播到 loop target 或 items tuple target。保存的 dict view iterator 也会传播 clean callable value ABI；dict callable key、set callable storage、legacy callable storage 和更复杂 constructor cleanup / ownership 组合仍保守。
- clean callable value metadata 已补齐若干主线传播：module-level function alias storage 可声明为 clean callable；`list[callable]` 元素取出后赋给局部 callable 会继续保留 clean ABI；所有元素均 clean 的 `tuple[callable]` 动态下标会把 clean ABI 合并到结果变量；clean callable thunk 会按 expected callable signature 适配返回值，例如把窄 `int64` 返回值 box 成 `variant[int64, str]`。
- clean callable thunk 已支持 legacy explicit target bridge：无捕获函数值可以生成 clean callable thunk；若目标函数仍带 hidden `ExceptionState*`，thunk 会分配本地 state 调用目标，检测 flag 后把 state.object 交给 `cy_throw`，让异常重新进入 zero-cost unwinder。同一个 target 可以同时拥有 legacy thunk 和 clean bridge thunk；传入 legacy callable storage 或 explicit callable 参数时仍强制 legacy lowering。
- owned list/dict/set 本地变量在受限普通 `try/except` 中已可保持 clean ABI：active zero-cost try body 内的 direct raise 只清理当前 try scope，不提前释放 try 外层声明且 handler 仍要读取的容器。顶层基础 `list/dict/set` 参数与返回值也已具备受限 clean signature；元素、key/value 不能包含 dynamic callable/vref ABI，且自身不能需要 cleanup。对应 value-boundary clone 已覆盖普通 `call`、zero-cost `invoke`、store 和 return，`dict[str, int64]` 这类 runtime keyword unpack 辅助值可在用户异常构造路径中保持 clean ABI。
- 析构函数抛异常策略已先按编译期限制收紧：`__del__` 内直接 `raise`、普通 helper/method/constructor/runtime callable/vref dynamic call 都会被拒绝，避免在 destructor during unwinding 语义和 clean dynamic-dispatch ABI 定义前引入 double-exception 边界。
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
- 热函数体内无 `__cy_exc_state`、`call_exc_flag`、异常 flag load/store。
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

- `rg "__cy_exc_state|call_exc_flag|ExceptionState" cyc` 的每个结果都可归类为旧 ABI 集中入口、兼容边界或待迁移 TODO。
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
- `except MyError as e` 绑定 typed payload ref。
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

- 普通无 EH 热路径不应因为迁移工作重新出现 `__cy_exc_state`、`ExceptionState` 或 `call_exc_flag`。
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
- 不出现 `__cy_exc_state`、`call_exc_flag`、`ExceptionState`、primitive runtime call。
- 性能对比始终与同批次 C++ baseline 一起记录。

建议命令：

```bash
./cy ir -O3 fibonacci.cy | rg 'define i64 @fibonacci|tail call i64 @fibonacci|invoke|__cy_exc_state|call_exc_flag|_add_int64_int64|_sub_int64_int64|_mul_int64_int64|_div_|_truncdiv_|_mod_'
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

- `rg "__cy_exc_state|call_exc_flag|ExceptionState" cyc tests` 的结果可解释。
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
- iterator `__next__` 只能通过 iterator 专用 EH layout 迁移：`StopIteration` 分流到 loop merge，其它异常传播到外层 handler 或 `resume`；不能重新落回旧 `iter_exc_state`，也不能当普通 call 简单替换。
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
- `except MyError as e` 绑定 typed payload ref。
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
- `cyc/mir/iterator_exceptions.py`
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

验收：

- 全量测试通过。
- 普通 O1+ IR 不出现 `__cy_exc_state`、`ExceptionState`、`call_exc_flag`。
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
- `fibonacci` 函数体内不出现 `__cy_exc_state`、`call_exc_flag`、`invoke`。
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
./cy ir -O3 fibonacci.cy | rg 'define i64 @fibonacci|tail call i64 @fibonacci|invoke|__cy_exc_state|call_exc_flag|_add_int64_int64|_sub_int64_int64|_mul_int64_int64|_div_|_truncdiv_|_mod_'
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
- O1/O2/O3 的热路径 IR 不含 `__cy_exc_state`、`ExceptionState`、`call_exc_flag` 或无意义的 `invoke`。
- 全量异常、生命周期、高级调用和优化测试通过；真实 unwind 行为使用 object/executable link 测试覆盖。

最终允许保留的旧 ABI 代码必须非常窄，并满足两个条件：一是只作为兼容 shim 或未迁移平台边界存在；二是有文档说明为什么不能删除，以及后续删除条件。

## 阶段记录模板

每次完成一个 zero-cost EH 切片，应在 `records.md` 追加记录，格式建议包含：

```text
- YYYY-MM-DD: 推进 zero-cost EH <切片名称>：
  - 修改范围：<主要文件 / 模块>
  - 语义覆盖：<raise / catch / finally / cleanup / constructor / iterator 等>
  - IR 形态：<是否有 clean signature、invoke、landingpad、resume、无 __cy_exc_state>
  - 验证命令：<实际运行的 unittest / py_compile / cy ir / perf 命令>
  - 剩余边界：<仍回退旧 ABI 的路径和原因>
```

记录重点是“本切片扩大了什么覆盖面、锁住了什么不变量、还没有覆盖什么”。不要只写测试通过，也不要把临时性能数字脱离同批次 C++ baseline 单独使用。

## 实施检查清单

- [x] A0：Fibonacci / primitive residual-call / records 基线已固定，热路径 IR 回归覆盖 clean signature、无 `call_exc_flag` 和无 primitive residual call。
- [~] A1：旧 ABI 入口已从默认路径收缩为 legacy shim / unsupported boundary；仍需持续给剩余 `ExceptionState*` 搜索结果补删除条件。
- [~] A2：runtime EH ABI、type id、caught field reader 和基础 payload cleanup 已固定；完整用户异常对象 ownership / traceback 仍后置。
- [~] A3：MIR EH 结构、`invoke` / landingpad / `resume` 和 codegen 消费路径已进入主线；少量 legacy explicit ABI lowering 仍保留兼容边界。
- [~] A4：普通 direct call / method / constructor 已接入 EH-aware builder，O3 主线回归锁住 helper -> constructor -> method 调用链无 hidden state；protocol / vref dynamic dispatch 作为 A7 clean dynamic-dispatch 继续收口。
- [~] A5：基础 `raise`、catch binding、bare rethrow、binding rethrow 已有 zero-cost 主线；完整用户异常对象生命周期和复杂 payload record 传播仍后置。
- [~] A6：基础 `try/finally` cleanup/override 纵切迁移中；复杂组合后置为 legacy shim / unsupported boundary，不阻塞当前主线闭环。
- [~] A7：iterator/container/variant/vref/callable/module lifecycle 的顶层 clean ABI 纵切迁移中；module global class lifecycle 已对齐 interface-only base storage 判定，并不再被无关 legacy sibling method 污染；direct method 不再被 owner class 中未触碰的 nested callable/vref-bearing 字段污染；深层 storage、复杂 ownership 和析构期异常后置为可搜索边界。
- [ ] A8：旧显式 `ExceptionState*` ABI 默认路径删除。
