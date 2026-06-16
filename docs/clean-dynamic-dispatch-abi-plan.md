# Clean Dynamic Dispatch ABI Plan

## Scope

本文档补齐 zero-cost exception 迁移中的 A7 子计划：将 runtime `callable[...]` 调用和 `vref[...]` 动态方法调用从显式 `ExceptionState*` ABI 迁移到可参与 C++-style unwinder 的 clean dynamic-dispatch ABI。

当前 direct function / method / constructor call 已能通过 `_emit_call_or_invoke()` 在 active EH region 内生成 `invoke`；但 callable thunk 和 vref wrapper 的函数指针类型仍把 `ExceptionState*` 写进 ABI：

- `cyc/codegen/types.py::_llvm_function_type()` 为 runtime callable code pointer 追加 exception-state 参数。
- `cyc/codegen/vref_wrappers.py::_vref_wrapper_function_type()` 为 vref wrapper 追加 exception-state 参数。
- `cyc/codegen/calls.py::_emit_indirect_function_call()` 通过旧 callable code pointer 调用。
- `cyc/codegen/vref.py::_emit_vref_dynamic_call()` 通过旧 vref wrapper slot 调用。
- `cyc/mir/functions.py` 目前遇到实际 callable call / vref dynamic method call 会保守回退 explicit ABI。

目标不是靠 no-throw 分析隐藏问题，而是让动态分派本身拥有 clean ABI：正常路径不传 `ExceptionState*`，可能抛异常时由 indirect `invoke` 进入当前 EH landingpad。

## Current Status

- 已完成 D1/D3 的第一层基础设施：`cyc/codegen/types.py` 已提供 clean callable function/value type helper，`cyc/codegen/vref_wrappers.py` 已提供 clean vref wrapper function type helper。
- D2 已启动：`cyc/codegen/calls.py` 已提供 `_callable_clean_thunk()`，可生成无 `ExceptionState*` 的 clean callable thunk；若 target 仍是 legacy explicit ABI，clean thunk 会分配本地 `ExceptionState` 调用 target，并在 flag 置位时通过 `cy_throw` 转回 zero-cost unwinder。clean thunk 也会按调用上下文的 expected callable signature 适配返回值，例如目标函数返回 `int64` 而容器期望 `callable[..., variant[int64, str]]` 时，thunk 会构造 variant result 而不是泄漏窄 `i64` ABI。legacy `_callable_thunk()` 也已支持 clean target bridge：旧 callable value layout 继续接收调用方传入的 `ExceptionState*`，但 thunk 内部用 `invoke` 调 clean target，landingpad 捕获 C++ carrier exception 后把 caught `type_id` / `message` / `payload` 写回旧 state。因此 legacy callable storage 不再必须把无捕获 clean target 函数整体拉回 explicit ABI。
- MIR 已有第一层 callable ABI 标记：`MirVar.callable_abi == "clean"` 会让 function pointer / closure value codegen 选择 clean callable value type 和 clean thunk，也会让 indirect callable call 按 clean function pointer 类型取参；未标记变量仍保持 legacy ABI。
- 无捕获函数值已可使用 clean callable value ABI：直接 `return inc`、局部 `f: callable[...] = inc; f = dec; return f`、module-level `factory = make` 这类全局函数 alias storage，zero-cost 高阶函数中 `return f` 这类 callable 参数转发，以及普通 class method 返回 clean callable 字段（如 `return self.f`）后再由调用方接收时，会生成 clean callable thunk/value；target 若已 zero-cost 则直接调用，target 若仍是 legacy explicit ABI 则通过 clean thunk bridge 转换异常。
- 实际 runtime callable call 已开始迁移：`def apply(f: callable[[...], T]) -> T: return f(...)` 这类 clean callable 参数调用、`f: callable[...] = target; return f(...)` 这类局部 clean callable 变量调用、`f = forward(target); f(...)` 和 `forward(target)(...)` 这类 clean callable 参数转发后的调用，`helpers.forward(target)(...)` 这类 module-qualified clean callable 返回值立即调用，`Tool.forward(target)(...)` 这类 staticmethod clean callable 返回值立即调用，`box.f(...)` 这类 clean callable 字段直接调用，以及 `f = box.get(); f(...)` / `box.get()(...)` 这类 method 返回 clean callable 字段后的调用，会保持 clean 函数签名，callable code pointer 调用不追加 `ExceptionState*`，并可由 caller 传入 clean function value；若本函数需要释放 callable 参数、局部 callable 或 owned local，调用点会生成 cleanup-only indirect `invoke`。
- active EH region 内的 runtime callable call 已接入 clean indirect `invoke`：`try: return f(...) except ValueError: ...` 这类可证明 clean 的 callable call 会在 codegen 中从 callable aggregate 拆出 `callable_code` / `callable_env`，然后对 code pointer 发 LLVM `invoke`，异常进入本地 handler；该覆盖包括 clean callable 参数、由 clean target 初始化的局部 callable 变量，以及 try 前通过字段读取、method 返回、clean list/dict/tuple storage、direct loop target 或保存 iterator loop target 得到的 clean callable 局部。函数级 fast-path scanner 和 `_lower_try()` 分流现在使用同一类 clean callable/storage 上下文，避免支持性判定通过但实际 lowering 回退 explicit try layout，或反过来把复杂 dynamic ABI return 误放进 clean path。
- 简单 return-through-finally 组合已接入 clean callable indirect `invoke`：`try: return f(...) finally: mark()` 和 `try: return box.f(...) finally: mark()` 会保持 caller / target clean signature，callable 调用的异常边进入 `zero_finally_cleanup`，执行 `finally` 后继续传播给外层 handler。覆盖对象包括 clean callable 参数、由 clean target 初始化的局部 callable 变量，以及 clean callable 字段直接调用。若当前函数没有父 EH region，cleanup landing 会在 `resume` 前释放已登记的 owned local / callable env；局部 clean callable 变量与 owned list 同时存在时，cleanup 路径会先执行 `finally`，再释放 callable env 和 list。lowering 阶段会保留当前 HIR function 上下文，避免支持性扫描因拿到 MIR function 而丢失 clean callable 参数名。
- `finally` body 中调用 clean callable 参数或 clean callable 字段已接入 cleanup override 路径：旧异常先进入 `zero_finally_cleanup`，`finally` 内的 `f(...)` / `box.f(...)` 以 indirect `invoke` 运行；若 callable 抛出新异常，会进入 `zero_finally_call_cleanup_landing`，清理旧用户 payload 后传播新异常。内建旧异常和用户 payload 旧异常均有 executable 回归。
- `finally` body 中调用 clean vref dynamic method 也已有对应回归：`vref[Protocol]` 参数 receiver 会取 clean vtable slot 并生成 indirect `invoke`；若 vref wrapper 抛出新异常，会复用 `zero_finally_call_cleanup_landing` 清理旧用户 payload，再传播新异常。
- `catch` body 中的 clean dynamic dispatch 已打开基础主线：基础 vref receiver 调用可在关闭当前 catch 后把新异常交给同函数外层 handler；顶层 `tuple[vref...]` / `list[vref]` / `dict[..., vref]` 参数，以及第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 参数，在 catch body 内复制成局部变量后再动态调用（例如 `copy = items; return copy[i].method()` 或 `copy = items; return copy[i][j].method()`）也可保持 clean vref slot indirect `invoke`。未知 clean callable 参数调用因 callable 类型尚无 throws metadata，异常集合仍保守视作 `BaseException`，所以 `except BaseException` / catch-all 外层处理可保持 clean，精确窄 catch 等待更细的 callable target/throws metadata；若 clean callable callee 可追溯到静态函数 target（例如 `g: callable[...] = fail; return g(...)`），thrown-name 分析会使用 target 函数的真实异常集合，允许窄 `except RuntimeError` 等路径保持 clean。`g = f` 这类 catch-body 局部 clean callable alias 会按语句顺序传播，简单 `if/else` 中对已存在 callable 局部的 clean assignment 会按分支交集合并，分支后的 `return g(...)` 和 `value = g(...); return value` 都保持 clean indirect `invoke`。catch-body 支持性判定和 thrown-name 分析现在也携带 clean `list[callable]` / `dict[..., callable]` / `tuple[callable]` storage 和 saved iterator 上下文，顶层 clean storage 元素的直接调用（例如 `values[0](...)`）、先取出为局部 callable 再调用（例如 `f = values[0]; return f(...)`）、direct loop target（例如 `for f in values.values(): return f(...)`）以及 saved iterator loop target（例如 `it = iter(values.items()); for key, f in it: return f(key)`）都可保持 clean indirect `invoke`，并在 callable unwind 时通过 per-catch cleanup landing 清理局部 copy。
- callable 实参 ABI 闭包仍保持保守：若接收 callable 参数的 callee 仍是 legacy explicit ABI，传入的函数值仍会按 legacy callable value lowering，避免 clean callable struct 传给 legacy callable 参数；但无捕获 clean target 不再因此加入 explicit ABI target 集合，而是由 legacy thunk bridge 转换异常。该规则已覆盖 direct call、module-qualified call、`@staticmethod` call、普通 class method call 和 vref method callable 参数；attribute call lowering 会按 resolved callee 的 lowering mode 选择 clean 或 legacy callable value。
- 更复杂的 active EH callable call 仍需继续扩展：本地 `list[callable]` literal 若所有元素都是 clean callable value，或显式注解的空 `list[callable] = []`，现在会带 `list_elem_callable_abi=clean` metadata；list append 会按 clean callable context lower 实参，list get addr / cleanup 使用 clean callable layout，因此 `values.append(fail); values[0](...)` 可在 active EH region 内生成 clean indirect `invoke`。顶层 `list[callable]` 参数在 clean 函数中也会作为 clean element layout 进入 MIR，调用点传入 list literal 时会生成 clean callable value，callee 内 `values[0](...)` 可保持 clean indirect `invoke`。返回 `list[callable]` 的 clean helper若返回的是已证明 clean 的 list，return copy 会保留元素 clean ABI metadata，调用方接收后再 `values[0](...)` 仍可保持 clean indirect `invoke`；`list.append` 在 zero-cost 支持分析中按不产生 Cy 异常的内建容器操作处理。`list[callable]` 的 slice 和 concat 已传播 clean 元素 metadata：`source[:]`、`left + right`、slice replacement 的旧元素 cleanup / replacement retain 都会按 clean callable layout 处理，结果列表再 `values[0](...)` 可保持 clean indirect `invoke`；从 clean list 取出的局部 callable（如 `f = funcs[0]`）也会继续保留 clean ABI。本地 `tuple[callable]` literal 若元素可 clean，也会带 per-element callable ABI metadata，静态下标和所有分支均 clean 的动态下标 `values[i](...)` 都可生成 clean indirect `invoke`；顶层 `tuple[callable]` 参数、返回值、clean helper call result、rvalue tuple spill 和 class 字段都会保留 per-element clean ABI metadata，因此 `make_values()[0](...)` / `make_values()[i](...)` / `box.funcs[i](...)` 也可保持 clean indirect `invoke`；direct `for f in values:`、`for _, f in enumerate(values)`、保存的 `it = iter(values); for f in it` 与 `for _, f in enumerate(it)` 都会把 clean element ABI 传播到 loop target，循环体内 `f(...)` 也可保持 clean indirect `invoke`。顶层 `dict[..., callable]` value storage 已打开 clean 路径：dict literal、参数槽、return copy、调用结果、get/set/copy/cleanup 会保留 `dict_value_callable_abi=clean`，`values[key](...)` 可保持 clean indirect `invoke`；direct `for f in values.values()`、`for _, f in values.items()`、`for item in values.items()` 与 `for _, item in enumerate(values.items())` 会把 clean value ABI 传播到 loop target 或 items tuple target，循环体内 `f(...)` / `item[1](...)` 也可保持 clean indirect `invoke`。保存的 `iter(dict.values())` / `iter(dict.items())` 也会把 clean value ABI 传播到 loop target 或 items tuple target；dict callable key 与 set callable storage 仍保守。受限 zero-cost class 的顶层 `callable[...]` 字段和顶层 `tuple[callable]` 字段已使用 clean callable storage：class LLVM layout、字段 GEP/load/store、字段 cleanup、constructor 参数、字段直接动态调用、字段读到局部后的动态调用，以及字段经普通 method 返回后的动态调用都会传播 clean callable ABI metadata；`new Class(function)` 会生成 clean callable thunk，字段调用可在本地 `try/except` 中通过 indirect `invoke` 捕获异常。constructor 中把 clean callable 参数写入字段后再抛异常的路径已覆盖：callable 参数名会从 materialized slot 读取，字段 store 复制 closure env，构造失败时参数槽和已初始化字段分别清理各自 owner，避免 captured env 双重释放。by-value 捕获且捕获类型本身支持 zero-cost fast path 的 local function callable 已可返回 clean closure value，并在 active EH region 内通过 clean indirect `invoke` 捕获异常；无本地 handler但存在函数级 cleanup 时，clean captured closure 的 throwing call 会进入 `function_cleanup_landing`，释放 closure env 和其它 owned local 后 `resume` 给外层 handler；by-ref 捕获仍保持 legacy ABI。
- 当前补充：`list[callable]`、`tuple[callable]` 和 `dict[..., callable]` 的局部复制与普通名字重绑定会继续保留 clean ABI metadata，例如 `copy: list[callable] = values; copy[0](...)`、`copy = values; copy[0](...)`、`copy: tuple[callable, ...] = values; copy[i](...)` 或 `copy: dict[int64, callable] = values; copy[key](...)` 不会因为中间局部变量、赋值重绑定或 match-narrowed load 丢失 clean source 标记而回退 hidden `ExceptionState*`。
- by-ref 捕获闭包和多数复杂 vref dynamic call 仍使用 legacy ABI；explicit ABI target 可作为 clean callable thunk 的 bridge target，clean ABI target 也可作为 legacy callable thunk 的 bridge target。传给 explicit ABI callable 参数或仍保守的 legacy storage 时仍生成 legacy callable value；本地 tuple literal、顶层 tuple 参数、顶层 tuple 返回值和顶层 dict value storage 已有 per-element / per-value callable ABI metadata，direct tuple/enumerate loop、保存的 tuple iterator loop、direct dict values/items view loop 和保存的 dict view iterator loop 已可传播 clean value ABI，其它复杂元素级 storage 仍保守。nested function declaration 本身不再让外层函数回退 legacy ABI；只有实际调用、返回 callable、写入 storage 或形成 captured callable 的表达式边界参与 clean/legacy 判定。by-ref captured callable value 仍保持 legacy callable layout，但返回该 value 的 factory 可保持 clean signature；未使用的 nested helper 也不会把 clean target 函数拉回 explicit ABI。by-value 捕获的 clean `tuple[callable]` 已进入 closure env 主线：closure value lowering 会记录捕获源的 per-element callable ABI metadata，env layout、copy 和 release 使用 clean tuple element layout，且从 clean tuple/dict 元素取出的局部 callable 会继续保留 clean ABI。`list[tuple[callable]]`、`dict[..., tuple[callable]]` 的第一层嵌套容器元素级 tuple callable metadata 已打开：list/dict literal、append/set、get addr、copy、slice/slice replacement、cleanup/dtor wrapper、顶层参数、顶层返回值、局部声明和普通名字重绑定使用同一 clean tuple element layout；tuple 先绑定为局部变量再放入 list/dict 或作为 list/dict 返回值时，也会保留 clean tuple element metadata。从这些 clean list/dict storage 取出的 tuple 再下标调用 callable 时也会保持 clean indirect `invoke`。by-ref captured callable 仍保持 legacy tuple layout，不会仅因类型为 `tuple[callable]` 被误升级。保存的 dict view iterator 已覆盖 clean callable value 主线；更深层嵌套 storage 和其它复杂元素级 storage 仍保守。vref dynamic method 的顶层 callable 参数已具备受限 slot 级 ABI metadata：当该 vref slot 的运行时 actual methods 都可 zero-cost 且对应参数都是顶层 `callable[...]` 时，clean vref wrapper 和调用点会使用 clean callable layout；legacy vref wrapper 会把 legacy callable 参数包装成带 copy/release 回调的 clean adapter，再调用 clean actual method，保持双 slot vtable 可用。若 actual method 因仍保守的 callable storage、需要 interface slot instance 做签名/default/return 适配，或其它 unsupported body 仍为 explicit ABI，该 slot 参数继续保持 legacy callable layout；若 runtime actual method 与 interface slot 同签名、return 不是 variant/union 且已是 clean signature，clean vref wrapper 会直接调用 runtime actual method，不再绕过 explicit interface-slot shim。variant/union return 的 slot instance 可能携带 selected-index/closed-slot body 适配，因此仍保守保留 shim。无捕获 clean target 和受限 by-value captured clean target 不再被强制降级为 explicit ABI。更复杂的 per-element callable ABI metadata 仍待后续迁移。
- vref vtable 已建立迁移期双 slot layout：同一个 vtable global 同时携带 legacy erased slot array 和 clean erased slot array，legacy wrapper 继续使用 `fn(obj, args..., ExceptionState*) -> ret`，clean wrapper 使用 `fn(obj, args...) -> ret`。actual method 不再仅因出现在 vref table 中就被强制拉回 legacy ABI；只有 value 参数中含 runtime callable storage 的 vref method 仍保守使用 legacy actual method ABI。legacy slot 仍是默认调用路径。
- clean vref call 已打开受限路径：当前函数自身必须是 clean ABI，接收者可以是立即构造的 `HirVrefExpr`（actual class/method 可静态解析，且 vref target 不创建需要 unwind cleanup 的临时对象），可以是 `HirNameRef` 且 resolved type 为 `vref[T]` 的参数或局部值，可以是 direct `ref[vref[T]]` / `cref[vref[T]]` 名字引用的 nullary deref（例如 `x().run()`），可以是从 `HirNameRef` 起始的 vref 字段 receiver 链（例如 `self.item.run()` / `box.item.run()` / `self.holder.item.run()`），也可以是从 direct `ref` / `cref` 名字引用 nullary deref 起始的 vref 字段 receiver 链（例如 `box().item.run()`）。函数调用结果 receiver 已打开无 class-value 临时 cleanup 的窄路径：若普通 clean function 返回 `vref`、`ref` 或 `cref`，且该 call 和实参都不创建 cleanup 临时对象，则 `make_runner(p).run()` 或 `make_box(p)().item.run()` 这类 receiver 也可取 clean slot。`new Class(...)` 后立即 nullary deref 的字段 receiver 也有受限 clean 路径：只允许 heap object、非 placement、非 array，constructor 必须支持 zero-cost；constructor 若向外 unwind，会通过现有 payload/object ctor cleanup landing 释放已分配 heap object 并投递到当前 EH region。实参仍要求不创建 cleanup 临时也不在构造前 unwind；`Class` 本身带 `__del__` 或 owned field cleanup 不再阻止这条直接 heap-ref deref 路径，因为它不在当前表达式中创建 owned class-value temporary。实参可以是普通 clean helper call，例如 `new Box(make_runner(p))().item.run()`，只要 helper 本身满足上述 no-cleanup/no-unwind 约束。无 active EH region 且无需函数级 cleanup 时，`Opcode.VREF_CALL` 使用 `vref_abi == "clean"` metadata，codegen 从 clean slot array 取 wrapper，不追加 `ExceptionState*`。active zero-cost EH region 内，MIR lowering 会先提取 raw object 与 clean wrapper pointer，再通过 `MirInvokeTerminator` 发 indirect `invoke`，让 wrapper 抛出的异常进入本地 landingpad；无 active EH region 但当前函数有 owned local / constructor initialized-field cleanup 时，也会用同一套 clean indirect `invoke` unwind 到 `function_cleanup_landing`，cleanup 后释放 owned local（例如 `list`）再用 LLVM `resume` 继续传播给调用方 handler。
- 当前补充：vref dynamic method 的普通 value 实参可以来自 clean helper call，例如 `x.add(seed())`。在 active zero-cost EH region 中，helper call 会按 clean EH 边界降低（必要时为 `invoke`），随后 vref wrapper pointer 仍走 clean slot indirect `invoke`，caller 不携带 hidden `ExceptionState*`。
- 当前补充：无本地 handler 但存在 owned local cleanup 时，vref method 的 clean helper 实参与 vref call 本身都会接入 function cleanup-only landing。若实参 helper 抛出，先释放当前函数 owned local 再 `resume`；若 helper 正常返回而 vref wrapper 抛出，也复用同一个 cleanup landing。no-unwind helper 保持普通 `call`，避免给热路径增加不必要 EH 边。
- 当前补充：vref dynamic method 的顶层 clean callable 参数在 function cleanup-only 场景中也已覆盖。无本地 handler但存在 owned local 时，caller 会传 clean callable value，vref wrapper 取 clean slot 并 `invoke` 到 `function_cleanup_landing`；actual method 内部再 indirect `invoke` callable target，异常可经 wrapper 传播回 caller cleanup landing，先释放 owned local 再 `resume` 给外层 handler。
- 当前修正：普通 class-as-interface 的 `@interface` method default body 也参与 zero-cost fast-path 判定。这样 `class Runner: @interface def run(... callable ...)` 不会因为接口类自身被当作 runtime actual 而清空 clean callable 参数 metadata；其子类 actual method 和 clean vref wrapper 都可使用 clean callable layout。legacy callable storage 负例仍保持 legacy callable value。
- 当前修正：普通 class-as-interface 的 `vref[Base]` 参数 receiver dynamic call 已覆盖 clean EH 主线。clean vref call 的 thrown-name 分析会按 target class 枚举 runtime actual methods，并用 actual method 的 thrown set 证明外层 handler 覆盖；`dyn(x: vref[Base]) -> x.fail()` 不再因为 `x` 是 class-as-interface 参数而回退 hidden `ExceptionState*`。当 clean vref call 没有本地 handler但可能向外 unwind 时，lowering 会强制生成 cleanup-only landingpad；即使当前函数没有 owned local cleanup，也能让 wrapper 抛出的异常经 `resume` 可靠传播到调用方的 `invoke` handler。
- clean vref wrapper 已支持 legacy actual method bridge：若 actual method 当前仍是 legacy signature，clean wrapper 会分配局部 legacy exception state 调用 actual method；返回后若 flag 置位，则把 state 中的 `ExceptionObject` 交给 `cy_throw`，让异常重新进入 zero-cost unwinder。legacy vref wrapper 也已支持 clean actual method bridge：旧 slot 继续接收调用方传入的 `ExceptionState*`，wrapper 内部用 `invoke` 调 clean actual method，landingpad 捕获 C++ carrier exception 后把 caught `type_id` / `message` / `payload` 写回旧 state。若 actual method 已是 clean signature，clean wrapper 直接调用。对于 slot metadata 判定为 clean 的 callable 参数，legacy wrapper 会使用 legacy-callable-to-clean-callable adapter 调 clean actual；adapter env 复用 callable closure header，包含 legacy callable 的拥有副本，并提供 copy/release 回调，避免 actual method 保存或返回 callable 时产生悬垂 env。
- explicit ABI caller 不会调用 clean vref wrapper；nested vref-bearing 数据中，tuple 下标读出 vref 的窄路径已可走 clean slot：普通顶层 `tuple[vref[T], ...]` 值、clean helper 返回值接到局部变量后的顶层 tuple、clean helper 或 clean method 直接返回的 tuple call result、普通 class 字段中的 tuple、`ref` / `cref` deref 后的 tuple 值、静态下标如 `items[0].run()` / `x()[0].run()` / `make_items(p)[0].run()`，以及所有元素都是 `vref` 且 index 不创建 cleanup / 不提前 unwind 的动态下标如 `items[idx].run()` / `self.items[idx].run()` / `x()[idx].run()` / `make_items(p)[idx].run()` / `box.get_items()[idx].run()`。第一层容器包 tuple 的窄路径也已可走 clean slot：`list[tuple[vref[T], ...]]` 与 `dict[K, tuple[vref[T], ...]]` 的元素/值取出后再动态下标，例如 `items[i][j].run()` / `items[key][j].run()`，只要外层 receiver 和 index/key 表达式不创建 cleanup 临时、不在下标前 unwind，dict key 类型不含 runtime callable/vref dynamic ABI。更深层/复杂 ownership 的 nested vref-bearing 数据、返回 class value 并形成需要 cleanup 临时对象的函数调用结果字段、实参需要 cleanup 或可能在构造前 unwind 的 `new` receiver、任意复杂 receiver 表达式、需要调用实参 cleanup 的 vref target、以及更复杂 ownership 场景仍保守。下一步要把 clean vref indirect invoke 扩展到更多可证明安全的 receiver 形态，并补齐调用实参/临时对象 cleanup landing。
- 当前补充：顶层 `list[vref[T]]` 与 `dict[K, vref[T]]` 已打开受限 clean receiver 路径。`list[vref]` / `dict[..., vref]` 参数、返回值和返回后保存到局部变量的路径可保持 clean function signature；`items[idx].method()` / `items[key].method()` 会按 clean vref slot 提取 wrapper，并在 active zero-cost EH region 中生成 indirect `invoke`。`for item in items:`、`for idx, item in enumerate(items)`、`for item in items.values():` 和 `for key, item in items.items():` 这类 loop target receiver 也已锁住 clean indirect `invoke`；保存后的 `it = iter(items)`、`it = iter(items.values())`、`it = iter(items.items())` 再循环读取 vref receiver 时同样保持 clean indirect `invoke`。第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 元素取出后再下标调用也会保留 clean vref receiver 语义；direct list loop、`enumerate(list)`、dict `values()` / `items()` loop，以及保存后的 `iter(list)` / `iter(dict.values())` / `iter(dict.items())` 再循环读取 tuple 后动态下标调用也已保持 clean indirect `invoke`。index/key 表达式不能创建 cleanup 临时或在下标前 unwind；dict key 类型不能含 runtime callable/vref dynamic ABI；缺 key 语义不是本切片的 catchable EH 范围；更深层 nested vref storage 仍保守。
- 当前补充：顶层 `list[vref[T]]` 的普通局部名字重绑定不会丢失 clean receiver 能力。`copy: list[vref[T]] = items; copy[i].method()` 会和直接使用 `items[i].method()` 一样取 clean slot 并在 active EH region 中生成 indirect `invoke`，锁住 vref storage metadata 的基础传播边界。
- 当前补充：vref iterator protocol 的 `__iter__` 入口也已使用 clean slot。`iter(dyn_vref)`、保存 iterator 后再循环、以及 `__iter__` 自身抛出异常并由外层 `try/except` 捕获的路径，都会在 active zero-cost EH region 或函数 cleanup-only 场景中拆出 raw object / clean method pointer 并生成 indirect `invoke`；`__next__` 继续使用 iterator 专用 EH layout 分流 `StopIteration`，其它异常传播到外层 handler 或调用方。
- `tests/unit/test_codegen_eh.py::CodegenEHTests.test_clean_dynamic_dispatch_type_helpers_omit_exception_state` 锁住 legacy helper 继续带 exception state、clean helper 不带 exception state 的差异；`test_clean_callable_thunk_omits_exception_state` 锁住 clean thunk 的函数签名和内部 direct call 形态；`test_clean_callable_function_ptr_value_uses_clean_thunk_type` / `test_clean_callable_indirect_call_omits_exception_state_arg` 锁住 clean ABI 标记驱动的 value/call codegen。
- `test_try_function_with_tuple_vref_static_index_uses_clean_indirect_invoke` / `test_try_function_with_tuple_vref_dynamic_index_uses_clean_indirect_invoke` / `test_try_function_with_returned_tuple_vref_local_uses_clean_indirect_invoke` / `test_try_function_with_tuple_vref_call_result_dynamic_index_uses_clean_indirect_invoke` / `test_try_function_with_tuple_vref_call_result_static_index_uses_clean_indirect_invoke` / `test_try_function_with_tuple_vref_method_call_result_dynamic_index_uses_clean_indirect_invoke` / `test_try_function_with_tuple_vref_field_dynamic_call_uses_clean_indirect_invoke` / `test_try_function_with_nested_ref_vref_static_index_uses_clean_indirect_invoke` / `test_try_function_with_nested_ref_vref_dynamic_index_uses_clean_indirect_invoke` / `test_try_function_with_nested_cref_vref_dynamic_index_uses_clean_indirect_invoke` 锁住普通顶层 tuple、clean helper 返回后局部接收的顶层 tuple、clean helper/method 直接返回的 tuple call result、普通 class 字段中的 tuple，以及 `ref` / `cref` deref tuple 下标读出 vref 的 clean indirect `invoke`。
- `test_try_function_with_list_vref_dynamic_index_uses_clean_indirect_invoke` / `test_try_function_with_local_copy_list_vref_uses_clean_indirect_invoke` / `test_try_function_with_returned_list_vref_local_uses_clean_indirect_invoke` / `test_try_function_with_dict_vref_value_uses_clean_indirect_invoke` / `test_try_function_with_returned_dict_vref_value_uses_clean_indirect_invoke` / `test_try_function_with_list_tuple_vref_dynamic_index_uses_clean_indirect_invoke` / `test_try_function_with_returned_list_tuple_vref_local_uses_clean_indirect_invoke` / `test_try_function_with_dict_tuple_vref_dynamic_index_uses_clean_indirect_invoke` / `test_try_function_with_returned_dict_tuple_vref_local_uses_clean_indirect_invoke` / `test_try_function_with_list_vref_loop_target_uses_clean_indirect_invoke` / `test_try_function_with_list_tuple_vref_loop_target_uses_clean_indirect_invoke` / `test_try_function_with_returned_list_tuple_vref_loop_target_uses_clean_indirect_invoke` / `test_try_function_with_dict_vref_values_loop_target_uses_clean_indirect_invoke` / `test_try_function_with_dict_tuple_vref_values_loop_target_uses_clean_indirect_invoke` / `test_try_function_with_list_vref_enumerate_target_uses_clean_indirect_invoke` / `test_try_function_with_list_tuple_vref_enumerate_target_uses_clean_indirect_invoke` / `test_try_function_with_dict_vref_items_loop_target_uses_clean_indirect_invoke` / `test_try_function_with_dict_tuple_vref_items_loop_target_uses_clean_indirect_invoke` / `test_try_function_with_saved_list_vref_iterator_uses_clean_indirect_invoke` / `test_try_function_with_saved_list_tuple_vref_iterator_uses_clean_indirect_invoke` / `test_try_function_with_saved_dict_vref_values_iterator_uses_clean_indirect_invoke` / `test_try_function_with_saved_dict_tuple_vref_values_iterator_uses_clean_indirect_invoke` / `test_try_function_with_saved_dict_vref_items_iterator_uses_clean_indirect_invoke` / `test_try_function_with_saved_dict_tuple_vref_items_iterator_uses_clean_indirect_invoke` / `test_try_function_with_returned_dict_tuple_vref_saved_items_iterator_uses_clean_indirect_invoke` 锁住顶层 `list[vref]` 与 `dict[..., vref]` 参数、返回值、局部接收、局部重绑定、直接 loop target、saved iterator loop target，以及第一层 `list[tuple[vref...]]` / `dict[..., tuple[vref...]]` 参数和 clean helper 返回值取出 tuple 后再动态下标的 vref receiver clean indirect `invoke`。
- `test_vref_table_carries_legacy_and_clean_slots` 锁住 vtable 双 slot layout；`test_immediate_vref_call_uses_clean_slot_via_legacy_bridge` 锁住 clean caller 中立即构造 vref 使用 clean slot，并验证 clean wrapper 内部桥接 legacy actual method；`test_try_immediate_vref_call_uses_clean_indirect_invoke` 锁住 active `try/except` 内立即构造 vref 的 clean indirect `invoke`；`test_try_function_with_vref_param_uses_clean_indirect_invoke` 锁住 `vref[T]` 参数/局部 receiver 在 active `try/except` 内同样生成 clean indirect `invoke`；`test_try_function_with_vref_param_and_clean_helper_arg_uses_clean_indirect_invoke` 锁住 vref method 普通 value 实参来自 clean helper call 时仍生成 clean indirect `invoke`；`test_try_function_with_ref_vref_param_uses_clean_indirect_invoke` / `test_try_function_with_cref_vref_param_uses_clean_indirect_invoke` 锁住 direct `ref[vref[T]]` / `cref[vref[T]]` deref receiver 的 clean indirect `invoke`；`test_vref_param_call_with_owned_local_uses_function_cleanup_landing` 锁住无 active EH 但有 owned local cleanup 时，vref clean indirect call unwind 到函数 cleanup landing 后再传播给调用方 handler；`test_vref_param_call_with_owned_local_and_clean_helper_arg_uses_cleanup_landing` 锁住同一 cleanup-only 场景下 helper 实参抛出和 vref wrapper 抛出都会先释放 owned local 再 `resume`；`test_clean_vref_callable_param_with_owned_local_uses_cleanup_landing` 锁住 Protocol clean callable 参数经 vref method 传入、actual method 内 indirect callable invoke 抛出时，caller 的 owned local cleanup landing 仍执行；`test_class_vref_clean_callable_param_with_owned_local_uses_cleanup_landing` 锁住普通 class-as-interface 的同形 clean callable 参数 cleanup-only 路径；`test_try_function_with_vref_field_dynamic_call_uses_clean_slot` 锁住直接 vref 字段 receiver 取 clean slot，且字段动态调用抛出的异常能穿过 clean method 被外层 handler 捕获；`test_try_function_with_vref_field_dynamic_call_uses_clean_indirect_invoke` 锁住直接 vref 字段 receiver 在 active `try/except` 内生成 clean indirect `invoke` 并进入本地 handler；`test_try_function_with_nested_vref_field_dynamic_call_uses_clean_indirect_invoke` 锁住 `self.holder.item.run()` 这类嵌套字段链 receiver 的 clean indirect `invoke`；`test_try_function_with_ref_deref_vref_field_dynamic_call_uses_clean_indirect_invoke` 锁住 `box().item.run()` 这类 direct ref deref 后 vref 字段 receiver 的 clean indirect `invoke`；`test_try_function_with_ref_call_result_vref_field_dynamic_call_uses_clean_indirect_invoke` / `test_try_function_with_vref_call_result_dynamic_call_uses_clean_indirect_invoke` 锁住 clean function 返回 `ref` / `vref` 的 receiver；`test_try_function_with_new_ref_vref_field_dynamic_call_uses_clean_indirect_invoke` 锁住受限 `new Class(...)().field.run()` receiver；`test_try_function_with_cleanup_new_ref_vref_field_dynamic_call_uses_clean_invoke` 锁住带 `__del__` 的 heap `new` 直接 deref 字段 receiver 不再回退旧 ABI；`test_try_function_with_throwing_ctor_new_ref_vref_field_dynamic_call_uses_clean_invoke` 锁住 constructor 和 vref method 都可能抛异常时仍保持 clean receiver path，constructor unwind 先进入 payload ctor cleanup landing；`test_try_function_with_clean_helper_arg_new_ref_vref_field_dynamic_call_uses_clean_invoke` 锁住受限 `new` receiver 的 clean helper 实参；`test_new_ref_vref_field_dynamic_call_with_owned_local_uses_cleanup_landing` 锁住同一 receiver 在函数级 cleanup-only 场景中会先释放 owned local 再 `resume`。

## Non-Goals

- 不改变 `vref[T] = object pointer + interface vtable pointer` 的基本表示。
- 不把 `vref` 动态调用退化成静态 direct call。
- 不让旧 explicit callable/vref wrapper 静默混入 clean function；迁移期间必须能区分 old ABI slot 和 clean ABI slot。
- 不同时重写 class-as-interface / Protocol surface 规则；vtable surface 仍遵循当前实现。
- 不在 destructor throwing 策略确定前放宽 `__del__` 内动态调用限制。

## Target ABI

### Callable

迁移后 runtime callable 的 code pointer 应有两类显式表示：

```text
legacy callable code:
  fn(env, args..., ExceptionState*) -> ret

clean callable code:
  fn(env, args...) -> ret
```

最终默认应是 clean callable code。迁移期可以保留 legacy callable wrapper 作为兼容 shim，但 shim 必须局部、可枚举、可删除。

active zero-cost EH region 内：

```llvm
%result = invoke ret %callable_code(%env, %arg0, ...)
    to label %normal unwind label %landing
```

无 active EH region 且本函数没有 cleanup requirement 时：

```llvm
%result = call ret %callable_code(%env, %arg0, ...)
```

若本函数有 pending cleanup 且 callable 可能 unwind，则调用点进入 function cleanup-only landing。

### Vref

迁移后 vtable slot 指向 clean wrapper：

```text
legacy vref wrapper:
  fn(obj, args..., ExceptionState*) -> ret

clean vref wrapper:
  fn(obj, args...) -> ret
```

clean wrapper 调用实际方法时，按 actual method 的 lowering mode 选择：

- actual method 已 clean：普通 `call` 或 wrapper 内部需要 cleanup 时 `invoke`。
- actual method 仍 legacy：通过显式 bridge 调用，且该 vref slot / caller 仍应被标记为兼容边界，不能伪装成完全 clean。

active zero-cost EH region 内的 vref dynamic call 应变成 indirect `invoke`，而不是 `Opcode.VREF_CALL` 内部普通 call 后检查 flag。

## MIR Changes

建议先不要把 `VREF_CALL` 继续作为普通 instruction 承载可 unwind 调用。新增或扩展 MIR 表达：

- `MirInvokeTerminator` 已支持 `callee.kind == "var"`，可承载 indirect invoke。
- callable lowering 可先把 code pointer / env / args lower 成 MIR var，再用 `MirInvokeTerminator`。
- vref lowering 可拆成：
  - extract object pointer
  - extract vtable slot / wrapper pointer
  - bitcast 到 clean wrapper type
  - indirect call/invoke

可选实现路径：

1. 新增 `Opcode.CALLABLE_CODE` / `Opcode.VREF_METHOD_PTR` 这类纯值 instruction，把分派目标提取为 MIR var。
2. 让 `_emit_call_or_invoke()` 接收 var callee，复用现有 invoke terminator。
3. 保留 `Opcode.VREF_CALL` 仅作为 legacy explicit ABI shim，逐步删除。

## Codegen Changes

主要文件：

- `cyc/codegen/types.py`
- `cyc/codegen/calls.py`
- `cyc/codegen/vref.py`
- `cyc/codegen/vref_wrappers.py`
- `cyc/codegen/vref_tables.py`
- `cyc/mir/call_attr.py`
- `cyc/mir/expression_calls.py`
- `cyc/mir/functions.py`

### D1. Callable clean function type

- 增加 clean callable LLVM function type helper，例如 `_llvm_clean_function_type(hir_type)`。（已完成类型 helper）
- runtime callable value 的 code pointer 需要能区分 clean / legacy。（已完成 MIR/codegen 标记入口，默认 lowering 尚未切换）
- 迁移初期可增加 metadata bit 或独立 lowering path，避免同一 struct field 被不同 ABI 解释。
- direct function alias 当前已可保持 clean direct call；runtime callable storage 仍保守 legacy，直到 thunk migration 完成。

### D2. Clean callable thunk

- 为 clean callable 生成无 `ExceptionState*` 的 thunk。（已完成 helper，默认路径未切换）
- thunk 调用 clean target 时不追加 hidden state。
- thunk 调用 legacy target 时会使用本地 `ExceptionState` bridge；legacy thunk 调用 clean target 时会使用 `invoke + landingpad` bridge，把 clean target 的 unwinder exception 转回旧 `ExceptionState*`。传入 legacy callable storage 或 explicit ABI callable 参数时仍保持 legacy callable 类型。普通 direct call 与 attribute-style call 都会按 callee lowering mode lowering callable 实参，避免 clean callable struct 写入 legacy callable 参数。
- 无 active EH region 且无本函数 cleanup requirement 的 callable call 可按 clean code pointer 发普通 indirect `call`；有 callable 参数或 owned local cleanup 时会进入 function cleanup-only landing；active EH region 内的基础 callable call 已可拆出 code pointer/env 后发 indirect `invoke`。
- `try/finally` 中 `return f(...)` 的简单 return-through-finally 路径已迁移到 clean indirect `invoke`；异常边执行 `finally`，无父 EH region 时再执行 outgoing function cleanup 后 `resume`。该路径已覆盖 clean callable 参数、局部 clean callable 变量，以及局部 callable 与 owned list 共存时的 cleanup 顺序。`finally` body 内部调用 clean callable 参数也已迁移到 indirect `invoke`，并可用 callable 抛出的新异常覆盖旧异常。`finally` body 内部调用 clean vref dynamic method 的基础参数 receiver 场景也已锁回归：新异常覆盖旧异常前会清理旧用户 payload。catch body 中 `tuple[callable]` loop target、`dict[..., callable].values()/items()` loop target 以及对应 saved iterator loop target 也已传播 clean metadata，内层 catch 中 `for f in values: return f(...)`、`for f in values.values(): ...`、`for key, f in values.items(): ...`、`it = iter(values); for f in it: ...` 或 `it = iter(values.items()); for key, f in it: ...` 抛出的 callable 异常可通过同函数外层 handler 捕获而不回退 explicit state ABI。更复杂的 constructor cleanup / 捕获环境 ownership 组合仍需逐步验证。
- callable env copy/free 保持现有 ownership 语义，不因 ABI 变化泄漏。by-value 捕获的 clean closure 会继续使用现有 closure env copy/release callback；normal path、cleanup-only unwind path、constructor 中 clean callable 参数复制到字段后构造失败的路径，本地 `list[callable]` clean literal / append / return copy / slice / concat、顶层 `list[callable]` clean 参数，本地 `tuple[callable]` clean literal / static subscript call / direct loop / saved iterator loop / 顶层参数 / 顶层返回值，by-value 捕获 `tuple[callable]` 的 closure env copy/release，`list[tuple[callable]]` / `dict[..., tuple[callable]]` 的 literal、append/set、overwrite、slice、copy、cleanup、顶层参数、顶层返回值和局部 tuple 值流入 list/dict 返回值，以及顶层 `dict[..., callable]` clean value storage 的 copy/get/set/cleanup 和 direct values/items view loop 路径，都有回归锁住 closure env 释放。by-ref 捕获继续保守 legacy。顶层 class callable 字段已有 per-field clean ABI metadata；保存的 dict view iterator 已覆盖 clean callable value 主线，更深层 nested callable storage 仍使用 legacy 或保守边界，直到更完整的 nested per-element ABI metadata 与 clean storage migration 完成。

### D3. Vref clean wrapper type

- 增加 clean vref wrapper type helper，例如 `_vref_clean_wrapper_function_type(method)`。（已完成类型 helper）
- vtable slot metadata 必须知道 slot 是 clean 还是 legacy；迁移期可生成 parallel vtable 或在 vtable global 名称中区分 ABI。
- clean wrapper 不追加 `ExceptionState*`。
- actual method 是 clean 时直接 call；actual method 是 legacy 时不应被 clean slot 误用。

### D4. Vref indirect invoke lowering

- `_lower_vref_method_call()` 不再直接发普通 `Opcode.VREF_CALL` 作为唯一形式。
- 在 active zero-cost EH region 内，提取 wrapper pointer 后发 `MirInvokeTerminator`.
- 无 active EH region 但需要 cleanup 时走 function cleanup-only landing。
- legacy `Opcode.VREF_CALL` 保留为 explicit ABI fallback。

### D5. Support predicates and mixed ABI

- `cyc/mir/functions.py` 中 `_expr_uses_dynamic_exception_abi_call()` 需要拆分：
  - dynamic dispatch exists
  - dynamic dispatch requires legacy ABI
  - dynamic dispatch can use clean ABI
- 顶层 callable/vref 数据已经可以通过 clean ABI；下一步要把实际 dynamic call 分批迁移。
- 若 callable/vref target 可能触达 legacy method / legacy thunk，caller 仍保守回退或使用明确 bridge。vref method 的顶层 callable 参数现在由 slot 级 metadata 决定 clean/legacy lowering；metadata 只在所有已知 runtime actual methods 都可 clean 时打开，避免 clean wrapper 签名和 legacy actual method 参数 layout 混用。

## Tests

### Callable

- runtime callable parameter / local variable inside `try/except`:
  - active zero-cost EH region 内 indirect `invoke`
  - caller 无 `__cy_exc_state` / `call_exc_flag`
  - callable target 抛 `ValueError` 时被 caller handler 捕获
- callable field storage:
  - zero-cost class 的顶层 callable 字段使用 clean LLVM layout
  - `new Class(function)` 生成 clean callable thunk，constructor 参数和字段 store 类型一致
  - 从字段读到局部再调用时生成 clean indirect `invoke`，本地 handler 可捕获异常
- callable target 正常返回时不走 landingpad。
- returned / assigned callable 迁移后不再强制 target function 保持 legacy ABI。
- closure capture callable env copy/free 不泄漏。

### Vref

- `vref[Base].method()` inside `try/except`:
  - dynamic slot call 生成 indirect `invoke`
  - caller 无 hidden exception state
  - overriding method 抛异常时被 caller handler 捕获
- vref protocol magic methods 属于同一 clean surface：
  - `__len__` / `__getitem__` / `__setitem__` / `__iter__` / `__next__` 会进入 vref protocol slot table，即使它们只是普通 class method，而不是显式 `@interface` member。
  - sequence / iterator protocol lowering 会拆出 raw object 与 clean method pointer；active zero-cost EH region 中生成 indirect `invoke`。
  - clean vref wrapper 调 clean actual method 时使用 `invoke + cleanup landingpad + resume`，让异常穿过 wrapper 进入 caller landingpad。
- no-throw vref call 在无 handler热路径保持普通 indirect `call`。
- vref temporary cleanup 在 dynamic method unwind 时仍执行。
- unimplemented slot trap 保持明确错误，不伪装成 Cy catchable exception，除非后续语言语义改为 catchable。

### Regression Guards

- legacy explicit tests 在未迁移路径继续存在，防止 carrier exception 越过旧 handler。
- `rg "__cy_exc_state|call_exc_flag" tests/unit/test_codegen_eh.py tests/integration/test_vref_integration.py` 的 callable/vref 期望应随每个阶段收缩。
- Fibonacci hot-path guard 必须持续通过，防止 dynamic-dispatch work 影响 direct-call 热路径。

## Suggested Order

1. 固定现状：保留 explicit dynamic dispatch 负例，同时新增 clean dynamic-dispatch TODO tests 的设计说明。
2. 增加 clean function type helpers，不改变默认 runtime callable/vref ABI。（已完成）
3. 迁移 callable thunk 的 clean ABI，并让 callable call 在 active EH region 内走 indirect `invoke`。（helper 已完成；storage/call lowering 尚未切换）
4. 迁移 vref wrapper / vtable clean ABI：先完成双 slot layout，再实现 legacy wrapper 到 clean method 的 bridge 或同一方法双入口，最后让 vref call 在 active EH region 内走 indirect `invoke`。
5. 删除或收缩 legacy callable/vref explicit fallback。
6. 重新评估 destructor dynamic call 限制；在 destructor unwinding 语义明确前保持拒绝。

## Completion Criteria

- 实际 callable call 和 vref dynamic method call 不再默认迫使 enclosing function 回退 hidden `ExceptionState*`。
- active zero-cost EH region 内动态分派异常能真实进入本地 handler。
- dynamic dispatch 正常路径不生成 `call_exc_flag`。
- legacy ABI 只保留为有文档说明的兼容 shim。
- 相关 callable/vref integration tests、EH unit tests、Fibonacci hot-path guard 全部通过。
