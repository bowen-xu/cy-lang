# Active unwind 期间的析构与终止计划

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

状态：待设计和实现。当前调用入口 owner 的隔离候选仍受本问题阻断。

## 契约与证据

语法设计规定：正常清理中析构可抛异常；已有异常正在传播时，析构再次抛出应按 C++ 风格 terminate。正常清理中第一个析构抛异常后，仍须按既有规则清理剩余成员并传播该异常；finally 主动替代异常是不同的控制流。

真实程序中，异常传播期间 tuple 的第一个成员析构记录 2 并再次抛异常，现有代码仍析构下一个成员并执行外层 catch，JIT/native O0/O2 均记录 `213`；目标是在记录 `2` 后立即终止。无先前异常的对照必须继续记录 `213` 并允许外层捕获。普通局部析构及 callable 值捕获释放也存在同类既有缺口；入参 owner 候选使原来泄漏的资源清理变得可达，不能以问题原已存在为由忽略违反契约的路径。现有一项单元/集成断言仅检查未捕获异常，不足以证明进程终止。

## 实施边界

- 在 MIR 及实际 cleanup 调用中区分正常清理与活动异常传播，并贯通 class、tuple、array、variant、容器、字段和 callable 捕获。正常清理发生第一个异常后，剩余项进入活动异常模式；活动异常模式下析构再次抛出须立即终止，不得执行后续析构或外层 handler。finally 中用户代码的覆盖行为不能一律当作析构二次异常。
- 模式与 owner 身份、成员初始化状态及资源转移相互关联但不能互相替代。待抛异常尚未物理 throw、或内部已经 begin-catch 但仍待重抛时，运行时未捕获异常计数可能为零；不能用该计数独立推断清理模式。
- callable 环境当前 release callback ABI 为 `void(ptr)`。外层捕获旧回调的异常无法撤销回调内部已执行的后续析构；需要明确版本/能力、可信效果及旧新 producer/consumer 混用规则，覆盖跨模块与动态库，不能擅自宣称旧二进制透明兼容。
- 现有 provider 未暴露直接设置 LLVM TLS 的能力；隐藏的每模块 TLS 在跨动态库时不共享，本机工具链归档也不能作为部署依赖。任何状态桥都须验证单一来源、线程、嵌套、重入、异常恢复和实际加载路径。
- 终止入口须符合约定且不被用户源码或外部链接输入同名覆盖。实测 LLVM trap 与系统 C++ terminate 的信号及输出不同，不能仅凭不可捕获就断言等价。具体 handler、平台及 ABI 兼容策略仍需确定；不修改 LLJIT 子模块或绕过 native/provider 边界。

## 验收

通过隔离子进程观察事件与退出状态，覆盖正常单次析构异常、活动异常中的二次析构、首个异常后剩余成员再次抛异常、至少三个成员的顺序及不可执行的外层 catch；核对 finally 主动覆盖和内部正常 catch。覆盖直接 class、嵌套聚合/容器、callable 捕获、vref/间接调用、参数复制失败、构造与赋值；分别记录资源创建/释放和已完成成员。对 JIT/native O0/O2、独立 object、动态库及并发重入做行为测试，运行相关完整单元、集成和项目 gate。未完成 ABI 与实际消费者前，不将仅添加 metadata 或局部类型特例视作实现。
