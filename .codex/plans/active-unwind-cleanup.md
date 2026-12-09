# Active unwind 期间的析构与终止计划

## 2026-12-09 语义演进（已被 Python 风格 `__del__` 不可抛异常语义取代）

- 经用户确认，Cy 语言将 `__del__` 异常语义由 C++ 风格 `active_unwind` `std::terminate` 演进为 **Python 风格不可抛异常语义**：
  - HIR 放开 `__del__` 内部全部调用/构造/callable/`raise` 限制；
  - MIR 在可能抛异常的 `ClassName____del__` 出口包一层 `nothrow` 薄包装（无抛异常的 `__del__` 保持零包装零开销），经 `MirReportUnraisableInstr` 调用标准 libc `write(2, ...)` 向 `stderr` 输出 CPython 风格报告（`Exception ignored in: ClassName.__del__\nExcType[: message]\n`），释放用户异常 payload、平衡 `cy_end_catch` 后正常返回；
  - 编译器移除 `active_unwind` 双模式 thunk 与 `cy_terminate` 路径，同时修复 `MirRethrowTerminator` 的 Itanium C++ ABI catch-stack 平衡；既有 `support/` 与 `lljit/` 子模块 ABI 保持 100% 兼容不改动。
- 详细稳定结论已并入 [`.codex/design/grammar.md`](../design/grammar.md) 与 [`.codex/design/compiler-pipeline.md`](../design/compiler-pipeline.md)；以下历史记录仅作归档参考。

## 2026-12-09 已落地实现与验证

- 已通过主仓库提交 `d1a63b563`、`dcfb4abd2` 与 `lljit/` 提交 `bcd3093` 落地并快进合并至 `codex/goal-compiler-unwind-lifecycle`。
- MIR 与 codegen 显式区分正常清理与活动异常传播模式，并接入 LLJIT/native 导出的受控 terminate 运行时入口；异常传播期间析构再次抛出时立即终止，不再继续后续析构或进入外围 `except`；析构内部自行捕获及无先前异常的首次析构抛异常保持原语义。
- 验证：包含 `tests/integration/test_hash_query_unwind_integration.py` 与 `tests/integration/test_active_unwind_cleanup_integration.py` 在内的 JIT/native O0/O2 回归全部通过（8 组基线生命周期与哈希异常清理集成测试 `140 passed, 14 subtests passed`；`lljit/tests` `242 passed`）。

## 2026-12-08 finally 对照与动态提供者探针

- 测试版清理模式另覆盖 `finally` 外部局部在异常传播中析构、`finally` 主动覆盖异常、
  `finally` 内局部正常退出时析构抛异常、以及新异常传播期间该析构再抛异常。JIT/native
  O0/O2 的 16 个组合均符合各自预期；不能据此推断回调 ABI 已闭合。
- 本机 Cy 原型经 `dlopen`/`dlsym` 获取独立 Mach-O dylib 的 terminate 入口，在模块定义
  同名 provider 与 `std::terminate` 时，JIT/native O0/O2 均输出 `125` / SIGABRT，且验证
  第二异常身份；直接符号调用的对照均输出 `12` / 99。但若输入 IR 自身替换 `dlsym`，
  四种组合均输出 `12` / 96；独立 native 程序经 `DYLD_INSERT_LIBRARIES` 可替换内部
  `std::terminate`。因此尚未证明可信绑定，不可合入或视为跨平台方案。
- 实验硬编码临时路径、没有错误处理、版本协商、provider 生命周期或部署设计；详细范围和
  可复现脚本见 `/private/tmp/cy-ctor-unwind-mode.UZzalA/CONSTRUCTOR-EXPERIMENT.md`。

## 2026-12-08 构造字段与 finally 活动异常实验（未合入）

- 构造函数经 `finally` 传播异常时，是否清理已初始化字段不应依赖局部 cleanup 数量；字段清理
  应在调用析构前撤销初始化标记，并将后继边写入析构 lowering 后的当前块。单独修正这三点
  虽使已有构造回归的 6 个子测试通过，但字段析构抛出时会进入外围 handler，不能独立合入。
- 在测试版显式清理模式原型上，将 finally 用户代码执行完之后的 outgoing cleanup 标为活动
  异常模式，双字段测试在 JIT/native O0/O2 均输出 `125` / SIGABRT，验证第二异常身份且没有
  清理下一字段。用户 finally 本身不被一律标为活动析构清理，以保留其覆盖异常的语义。
- 带测试 fixture 的异常与嵌套作用域集成为 282 通过、35 子测试通过、1 失败；失败项依赖旧
  LLVM `call` 文本，原型生成 `invoke`，因此尚未执行该测试后续行为断言。此原型仍有未解决的
  回调 ABI、终止入口隔离与异常载荷问题。详见 `/private/tmp/cy-ctor-unwind-mode.UZzalA/CONSTRUCTOR-EXPERIMENT.md`。

## 2026-12-08 闭包清理与 ABI 实验（未合入）

- 隔离原型给闭包环境增加 active release 回调，并让正常清理中的首次异常切换到活动异常模式。
  JIT/native O0/O2 的直接 class 捕获和 list 捕获在二次异常时按事件及第二异常身份终止；
  首次异常、剩余捕获清理、外层局部和同函数 catch 对照也符合所测预期。
- 该原型直接把环境头从两个指针扩为三个指针，缺少版本识别，不能合入。旧生产者和新消费者
  混用时，旧捕获值被当作回调地址，活动异常清理在 O0/O2 均触发 SIGBUS；新生产者和旧消费者
  混用时，第二异常仍能进入外围 handler，且可能多析构捕获。独立编译的主模块与依赖对象在
  本机 native O0/O2 复现了 IR 合并版全部八种正常／活动异常、新旧组合结果；未验证动态库。
- 原型含测试专用终止符号及临时 metadata；部分适配后的测试不能算未修改回归通过。具体矩阵、
  测试限制及之前一次正常清理探针的更正见 `/private/tmp/cy-closure-mode-freeze.OrPDju/EXPERIMENT.md`。
  后续须先解决双向版本／能力识别、终止入口隔离和异常载荷生命周期，再验证完整 ABI 与并发。

2026-12-08 隔离模式原型：直接 class、递归 tuple/array、class 字段、list 和 dict value 的
14 个源码在 JIT/native O0/O2 共 56 个身份及顺序配置符合预期；相关聚合／容器／内部捕获测试
30 项、8 子测试通过。dict key、set 元素和闭包捕获仍进入外围 handler，闭包捕获 list 还会多
析构一个元素。原型使用测试专用可抢占终止入口，不能合入；未完成版本化回调、旧二进制兼容、
异常消息所有权、部分构造、并发与跨平台验证。详见 `/private/tmp/cy-unwind-mode-freeze.Pi5xUQ/EXPERIMENT.md`。

2026-12-08 本机 C++ 对照：Darwin arm64、Apple clang 17 的 O0/O2 在二次析构异常时，
terminate handler 的 `std::current_exception()` 为第二异常；直接在正常 unwind 中调用 terminate
时则为空。析构内部捕获对照继续执行并保留第一个异常。本机 IR 在调用 terminate helper 前对第二
异常执行 `__cxa_begin_catch`。此证据不证明其他平台、Cy 或符号隔离；验收须对真实入口核对事件、
后续析构是否被禁止及 handler 内异常身份，避免只验证 SIGABRT。

状态：已完成核心实现并合并至 `codex/goal-compiler-unwind-lifecycle`（提交 `d1a63b563`、`dcfb4abd2` 与 `lljit bcd3093`）。以下保留原契约与前期调研记录供追溯。

## 契约与证据

语法设计规定：正常清理中析构可抛异常；已有异常正在传播时，析构再次抛出应按 C++ 风格 terminate。正常清理中第一个析构抛异常后，仍须按既有规则清理剩余成员并传播该异常；finally 主动替代异常是不同的控制流。

真实程序中，异常传播期间 tuple 的第一个成员析构记录 2 并再次抛异常，现有代码仍析构下一个成员并执行外层 catch，JIT/native O0/O2 均记录 `213`；目标是在记录 `2` 后立即终止。无先前异常的对照必须继续记录 `213` 并允许外层捕获。普通局部析构及 callable 值捕获释放也存在同类既有缺口；入参 owner 候选使原来泄漏的资源清理变得可达，不能以问题原已存在为由忽略违反契约的路径。现有一项单元/集成断言仅检查未捕获异常，不足以证明进程终止。

哈希查询异常边候选同样暴露该问题：hash 记录 1 后抛出，析构记录 2 后再次抛出时，修改前四种后端/优化组合均返回 31（局部值漏析构），候选均返回 112（外层捕获析构异常），而契约要求立即终止。`tests/integration/test_hash_query_unwind_integration.py` 中四个对应回归当前失败；析构内部自行捕获异常的四个对照则通过。候选不得在该跨边界契约闭合前提交。

2026-12-07 在匹配 runtime 的隔离快照再次运行四种后端/优化组合，二次异常回归均返回 100（进入外围 RuntimeError handler），内部捕获对照四项通过。仅断言 SIGABRT 不能排除析构前其他异常退出：尝试在析构中使用 `print` 标记被前端作为可能传播异常的调用拒绝，直接 `_print` 不在用户代码可见的 grounding 域中；探针已撤回，未修改析构限制。后续验收仍须建立不改变生产可见性和异常语义的进程外事件观测。进一步的编译探针确认，即使在 `__del__` 中用 `try/except Exception` 包围 `print`，前端仍以 `__del__ cannot call exception-propagating function print` 拒绝；此探针只验证前端限制，并非运行期事件顺序验证。

独立测试探针把 Cy 源中的空标记函数替换为测试专用的无缓冲 `write` IR，并安装测试专用的 C++ terminate handler；在匹配 runtime 的隔离快照中独立复跑，JIT/native 后端 O0/O2 的双重异常均输出 `124` 并返回 100，表明进入析构后的外围 handler；无先前异常对照输出 `234` 并返回 100；显式调用标准 terminate 的对照输出 `125` 后收到 SIGABRT，而提前 abort 无输出。探针使用编译器 O0 IR、当前 macOS Itanium ABI 和测试专用 IR 插桩，未验证前端 O2、其他平台或生产入口隔离；标准 terminate 符号仅为对照，不是生产解决方案。

## 实施边界

- 在 MIR 及实际 cleanup 调用中区分正常清理与活动异常传播，并贯通 class、tuple、array、variant、容器、字段和 callable 捕获。正常清理发生第一个异常后，剩余项进入活动异常模式；活动异常模式下析构再次抛出须立即终止，不得执行后续析构或外层 handler。finally 中用户代码的覆盖行为不能一律当作析构二次异常。
- 模式与 owner 身份、成员初始化状态及资源转移相互关联但不能互相替代。待抛异常尚未物理 throw、或内部已经 begin-catch 但仍待重抛时，运行时未捕获异常计数可能为零；不能用该计数独立推断清理模式。
- 直接 class 析构的模式应覆盖显式 raise 前的清理、rethrow、函数/作用域/剩余 owner 和部分字段的 landing；只有析构异常从调用逃逸时才进入终止边，析构内部自行捕获不算二次异常。finally 用户代码可以替代待传播异常，其局部值的正常退出和异常退出须分别判断，不能将整个 finally 一律标为活动异常清理。
- 构造器字段的 cleanup 生成可能通过 invoke 改变当前 MIR 基本块：`exception_constructor_cleanup.py` 和异常 payload 构造清理均有在清理后继续写原块的位置，须检查后续指令与终结边实际归属。字段析构开始前还须撤销运行时初始化标志，避免异常路径重入时再次清理；这不能单独替代活动异常终止策略。
- callable 环境当前 release callback ABI 为 `void(ptr)`。外层捕获旧回调的异常无法撤销回调内部已执行的后续析构；需要明确版本/能力、可信效果及旧新 producer/consumer 混用规则，覆盖跨模块与动态库，不能擅自宣称旧二进制透明兼容。
- 现有 provider 未暴露直接设置 LLVM TLS 的能力；隐藏的每模块 TLS 在跨动态库时不共享，本机工具链归档也不能作为部署依赖。任何状态桥都须验证单一来源、线程、嵌套、重入、异常恢复和实际加载路径。
- 终止入口须符合约定且不被用户源码或外部链接输入同名覆盖。实测 LLVM trap 与系统 C++ terminate 的信号及输出不同，不能仅凭不可捕获就断言等价。具体 handler、平台及 ABI 兼容策略仍需确定；不得绕过 native/provider 边界。LLVM `internal` wrapper 只能保护 wrapper 名称，不能单独保护其外部 terminate 引用；独立 object/动态库的绑定须与受控最终链接和平台动态装载边界一起验证。
- 用户已允许将 LLJIT 子模块纳入异常终止能力的修复范围。`lljit/.codex/design.md` 的 native implementation standard、C ABI、错误及所有权规则适用于子模块：C++23、禁止常规构建中的编译器扩展、C 兼容 ABI、异常不得穿过公开 C ABI；根目录的 C++ 规范不适用于该子模块。未发现独立的完整 C++ 风格规范或绑定规范；如需修改绑定代码，须先确认其适用规范，不能直接套用模板或未经确认创建新规范。子模块当前仍干净。
- 已核对 LLJIT 内建 runtime 符号表为显式枚举，当前无专用终止入口；向根目录 support 添加函数并不能证明旧 provider 能解析。即使新 provider 注册了符号，依赖 IR 仍可能抢占；校验必须覆盖链接前定义、旧 provider 能力、独立对象及动态库。当前 closure header 只存 copy/release 指针，release 签名为 `void(ptr)`，调用方外包一层无法回滚旧 release 内部已运行的后续析构。必须证明终止入口隔离及旧新回调兼容契约，不能仅为单个查询入口增加 abort。
- 全新临时构建中的独立 C ABI 探针进入 runtime archive，但未进入显式符号表，真实 `link_support_into_module` 拒绝该符号。当前 macOS 默认构建隐藏该符号；即使显式设为默认可见，ORC 进程符号探针仍无法解析，其他平台未验证。同名用户 Cy 函数在 JIT 中抢占调用并返回 99，而 native 与探针 archive 链接报重复符号。仅新增 support 函数和重建既不能证明可用，也不能保证符号隔离；这不是所有可能设计都不可行的证明。

- macOS 匹配 runtime 的隔离实验证明，直接调用标准 C++ `_ZSt9terminatev` 在 JIT/native O0/O2 可执行
  自定义 terminate handler；但 Cy 源码和依赖 IR 可定义同名符号，JIT 会调用用户实现而非终止。该路径
  不能直接作为隔离的终止契约，也未验证其他平台、跨动态库或 callback 活动模式。
- 独立复跑公开 `Library.link_static_library` 的 21 个探针对照全部匹配预期：真实 runtime archive 与显式
  runtime 表处于同一 JITDylib 会发生 typeinfo 重复定义，独立库可提取并执行实际 `cy_throw`；独立库直接
  接进程符号时测试 archive 的 terminate 进入自定义 handler，但从主库解析依赖时可被主库同名定义抢占。
  主模块内部同名定义在 O0/O2 仍获胜；原生 object 或 dylib 在 archive 之前同样可抢占；`find_symbol`
  对缺符号和部分物化错误均返回空，不能单独作为能力证明。仅验证当前 macOS、匹配 runtime 与测试对象，
  不能证明生产入口、其他平台、预加载动态库或旧新 callback ABI 的安全。

## 验收

通过隔离子进程观察事件与退出状态，覆盖正常单次析构异常、活动异常中的二次析构、首个异常后剩余成员再次抛异常、至少三个成员的顺序及不可执行的外层 catch；核对 finally 主动覆盖和内部正常 catch。覆盖直接 class、嵌套聚合/容器、callable 捕获、vref/间接调用、参数复制失败、构造与赋值；分别记录资源创建/释放和已完成成员。对 JIT/native O0/O2、独立 object、动态库及并发重入做行为测试，运行相关完整单元、集成和项目 gate。未完成 ABI 与实际消费者前，不将仅添加 metadata 或局部类型特例视作实现。
