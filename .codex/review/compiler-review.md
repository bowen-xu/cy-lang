# Cy 编译器 Review 与例子工作记录

## 2026-12-11 内建模块特化函数 DWARF 行号泄漏根因修复

- 在 DAP 真机 PTY 断点回归中发现，调用 `print(val)` 的程序在用户源文件第 3 行下断点时会命中两次
  （`breakpoint 5.1` 与 `breakpoint 5.2`）：原因是 `builtins/print.cy` 经变参特化生成的
  `print__va_*` 未设置 `origin_source_path`，且 `cyc/mir/function_declaration_lowering.py`
  计算 `is_synthetic_helper` 时未检查 `func.provenance.builtin_module is not None`，导致
  `ModuleDebugInfoEmitter` 回退将 `builtins/print.cy` 的第 3–8 行发射进用户 `.cy` 文件的
  DWARF 行号表。
- 在 `cyc/mir/function_declaration_lowering.py` 的方法与顶层函数 lowering 入口统一将
  `func.provenance.builtin_module is not None` 归入 `is_synthetic_helper`：默认非 `-g`
  编译与运行时 ABI 完全不变；`-g` 编译下内建特化不再污染用户文件 DWARF，侧车清单标记为
  `is_internal=True, source_path=None`。已由 `tests/unit/test_dwarf_debug_build.py`（4 项）
  与 `dap/tests/test_dap_session_e2e.py`（12 项）验证通过。

## 2026-12-08 引用目标与特化 ABI 的隔离复核

- 多目标读取不仅可同时含名字与字段/下标，还可含参数或未知目标；现有 deref 会在读取
  名字后提前返回，导致真实 Cy 对照 TypeFlow 为 0/11/99，而 JIT 分别为 1/13/97。
  对两个 `ref` 形参同址与异址调用的组合另得到 TypeFlow 11、JIT 21；条件别名不可只按形参号
  独立处理。运行范围、原始源码及不同 gate 的既有拒绝见
  `/private/tmp/cy-read-union-candidate-report.md`。
- 未知 `cref` 不代表不可被别名写：同一个值以隐式 `cref` 和 `ref` 传入，后者先写 2
  再读前者时，HEAD 及隔离候选均推断 1，JIT 为 2。引用位置、值来源、临时快照和
  可达 effects 须分开并在别名写及异常前缀失效；v2/v3 原型未闭合，完整单测均未完成，
  不得合入。合同与独立审查见 `/private/tmp/cy-ref-location-read-contract.md`。
- 导入函数特化的 `abi_name_override` 可被不同实例继承为同一个模板符号；调用方物化
  实例又可能丢失定义模块私有 helper。仅改符号的试验会新放行错误实参顺序，另一试验
  改变已有 duck 实例导出；两者均不可合入。独立对象与各克隆路径证据见
  `/private/tmp/cy-callable-identity-provider-v2-review.md`。

## 2026-12-08 哈希容器纵向实验与效果次序

- typed key 隔离纵切片将真实 variant 字典的 TypeFlow 常量由错误的 52 改为 21；
  set 字面量/add/remove 也有与运行时一致的定向结果。写入、删除、引用、摘要、动态
  键、视图和公开 `const_value` 接口尚未统一，两个原型均未合入。
- 单 marker 合并未知键写入虽使一例保留 str，但在“动态写 str、删除确定键、动态写
  bool”后错误保留旧 str；原基线该对照为精确 bool。相同类型的未知键只能表达可能
  相等，不能把不同时点的写移过删除或确定写。详见
  `/private/tmp/cy-dynamic-write-audit-report.md`。
- 公共 tuple 视图与内部 typed identity 不能靠 tuple 子类简单兼容：实验中 `==` 与
  `!=` 对相同视图同时为真，而且裸 Python 等价不能区分 int/bool tag。需统一权威事实、
  显式投影与缓存语义。`dict.items()` membership 使用值比较，与 hash-key 等价亦有
  差异；正负零对照在 JIT/native O0/O2、四 gate 得到 10。
- 参数复制效果审计补充了 `cref[list[ref[int64]]]` 经内部 ref 修改外部值及复制 hook
  抛异常前修改全局的真实反例；前者 JIT 为 8、TypeFlow 断言 1，后者 JIT 为 3、
  TypeFlow 断言 99。具体 gate 和后端范围见 `/private/tmp/cy-param-copy-alias-projection-audit.md`。

## 2026-12-08 TypeFlow 值参数与摘要投影

- 普通 Cy 的 dict/list/class 值参数在函数体内修改副本时，运行时调用者原值保持不变；
  TypeFlow 却可能把修改回放到调用者。三个对照分别为运行时 12/12/1、TypeFlow
  14/82/8；实证范围为干净快照 JIT O0。dict 的双写对照另核验 JIT O2。
- 不能简单屏蔽所有值参数效果：list/tuple 或 class 副本内的 `ref` 仍可能写外部目标，
  class 参数的 `__assign__` 可修改全局和引用目标；实例方法 `self` 还需借用原对象，
  但当前 TypeFlow 适配后的形参与普通 class 形参注解同形。上述对照及范围见
  `/private/tmp/cy-value-param-abi-findings.md`。摘要参数模式、复制图、别名及 hook
  效果均未闭合，尚无可合入补丁。

## 2026-12-08 哈希键身份与引用摘要边界

- `set[variant[int64,bool]]={1,True}` 在 JIT O0/O2 的长度为 2，TypeFlow 误推为 1；
  普通字典及 set 应共用与实际 storage/tag 一致的 hash key 身份。运行时迭代按哈希槽
  遍历，不能将静态 facts 内部的展示顺序视为运行时顺序。
- 模型验证 `ref(d[1])` 与 `ref(d[True])` 的 lvalue target 以及参数 index 写摘要会被
  裸 Python 键相等合并；真实 Cy 的引用对照 JIT 结果 109，而 TypeFlow 推断 132，该
  对照同时受字典键事实错误影响，不能将差异单独归因于引用层。
- 对不同未知键连续写入的真实 Cy 程序，运行时保留 str 可能性，但 TypeFlow 漏掉它，
  enforce 因此拒绝；apply 另被既有下标适配限制拦住。统一计划已纳入动态事件顺序、
  may-alias、摘要与引用路径；当前仍无可合入补丁。

## 2026-12-08 TypeFlow 静态字典键身份复核

- 真实 Cy 的 `dict[variant[int64,bool],int64]` 同时保存 1 和 True 时，运行结果为
  21，TypeFlow 却推断常量 52；计算所得 float 正零/负零分别为两个键时同样出现 21/52
  差异。原因是静态键归一采用 Python 相等语义，丢失了运行时 variant tag 与键位表示。
- 直接对字面量复用现有归一函数会扩大该错误；针对观测到的数值组合特殊处理虽然通过
  部分测试，不能覆盖类型转换、float32、NaN 和自定义 hash/eq，未合入。统一身份与
  消费者迁移计划见 `.codex/plans/typeflow-dict-key-identity.md`。运行时差异仅验证
  JIT O0/O2；独立编译及其他语义分支仍需按计划验收。

## 2026-12-08 调用绑定、捕获和字段选择的隔离反例

- 动态 `**` MIR 原型对若干默认值、多来源、缺参/重复键和异常路径的 JIT/native 对照
  符合实验预期，早期版本误把 `**rest` 特化后的隐藏字典参数当普通形参，拒绝基线可用程序；
  方法 receiver 也曾在展开来源之后求值。TypeFlow 尚不能一致表达来源异常和不可达路径，
  各原型未合入。按值 class 参数的复制在源码实参与函数入口间的确切时点待用户确认。
- 捕获转发不能简单合并各层 by-ref 标记：外层闭包按值捕获，子闭包对该值取引用时，
  基线 JIT O0/O2 返回 80，合并标记的候选误返回 84。分层边模式实验修复此对照，但
  合成声明重解析、实例槽、逃逸与异常等边界仍未闭合，未合入。
- TypeFlow 多对象引用的字段写入与条件细化需区分候选对象和实际选中路径。弱更新原型
  会漏报同一选择路径上已删除字段、也会让无关局部赋值丢失选中字段的类型；后者在真实
  Cy 的部分 gate 误拒原本正确程序。原型还在现有 `test_typeflow.py` 中触发 14 个测试
  断言失败，部分旧断言本身须依外部效果契约核对；独立事实见
  `/private/tmp/cy-field-selection-boundaries.md`，不能合入。

## 2026-12-08 TypeFlow 抽象状态哨兵身份修复

- 未知常量与已删除状态原为普通 `object()`；摘要 seed 或环境 deepcopy 会复制出新对象，
  导致以身份判断的分析误认其为具体常量或已恢复字段。使用私有、非字符串枚举成员作为
  稳定哨兵，让 copy/deepcopy 和 pickle 保持身份，保持两种状态不同且不作为源码标量。
- 实际 TypeFlow 反例中，冷分析能保留 `variant[int64, str]`，旧增量摘要复用却错误
  收窄为 `int64`；旧环境复制后被删除字段也可重新读取。新回归验证直接摘要、增量缓存
  多次复用、嵌套常量、所有 pickle 协议和删除字段，工作树 6 项通过；工作树完整 TypeFlow
  单元 2433 项、589 子测试与相关集成及桥接 279 项、106 子测试通过，Ruff、BasedPyright 通过。
- 干净提交加补丁的完整 unit 4721 项、2188 子测试通过，1 条既有收集警告；此快照不包含用户已有未提交测试，且启动时
  含五项新哨兵测试，后补的增量测试单独在实际工作树通过。JIT/native 已核对示例各 99 项
  通过、21 项未核对；项目 gate 与基线逐项一致，仍有 18 项异常 ABI 错误，Fibonacci
  比值 1.006、primitive registry 1798 与 external lifecycle 通过。
- 本批仅修复内部状态身份，不解决 global/parameter 别名、递归对象摘要、活动异常和
  class 自有字段生命周期。未发现摘要持久 pickle 格式；新对象可序列化不证明旧 pickle
  的跨版本迁移兼容。

## 2026-12-08 捕获作用域与动态绑定接入复核

- 捕获判定沿引用 scope 父链到函数 scope 的隔离候选修复两个简单例子；再重扫特化函数后，
  普通与泛型 callable union 的基线对照也恢复。但真实退出分支会复制当前 symbols 并将 parent
  接到函数 scope 的 parent：基线返回 42 的程序在候选中因误捕获分支局部而出现 callable
  thunk ABI 不兼容。复制的符号还可能是 global/nonlocal，不能把 scope 所属函数等同于所有
  绑定声明的 owner。该候选未合入；证据见 `/private/tmp/cy-capture-scope-chain-report.md`。
- 动态 `**` 的手写等价绑定程序在四种 TypeFlow gate、JIT/native、O0/O2 共 80 个配置
  符合预期；它不验证原始调用 lowering。实际 `cy_dict_get_ref` 对缺键直接 abort，必须先
  在同一快照证明键存在；多来源合并还须检查未知键之间的重复。接入图和限制见
  `/private/tmp/cy-dynamic-kwargs-integration-map.md`。调用计划及异常 cleanup 未实现。

## 2026-12-08 展开顺序与捕获身份的独立对照

- `use4(mark(1), *duo(), mark(3))` 按源码应记录 123，冻结基线记录 213；空 tuple
  来源也提前。七个 `*` 程序经四种 TypeFlow gate 的 JIT O0 和 `off` JIT O2 对照，
  形式与范围见 `/private/tmp/cy-call-unpack-binding-evidence.md`。目标和其他实参前
  统一执行 unpack temporary 是可见成因，必须保留实际源码顺序而不是固定移动全部临时。
- 一个 `**make()` 同时绑定两个参数时，基线可从两次来源调用得到 `(1,2)`，预期是
  同一次结果 `(1,1)`；动态未知键和重复键还会被忽略。两个动态来源及缺必需键的隔离
  探针以状态 134 退出，原因尚未确定。以上 `**` 执行范围仅为 JIT `off` O0/O2。
- 仅将闭包捕获集合改为声明身份比较，在旧遍历仍把循环局部误判为外层捕获时，会使原先
  正确返回 42 的程序在 JIT O0/O2 编译时报 callable thunk ABI 不兼容；旧实现的
  native O0/O2 亦返回 42。需要一起解决函数 owner 与捕获存储身份；候选未合入。
- 捕获的 tuple 在嵌套函数中只用于 `add(*values)` 时，基线误报未赋值；捕获扫描遗漏
  `HirStarArg`。仅加遍历仍把展开投影绑定到深复制的声明副本，且存在上述 owner 与按名
  建槽边界，不能当作完整修复。

## 2026-12-08 导入 overload ABI 归属修复

- 第二次名称解析原先把依赖模块已确定 ABI 的函数纳入当前模块 overload 重新编号，真实 HIR 中
  `dependency__choose` 会变为 `choose__ov3`；后续重新推断和依赖收集可能再追加同来源声明，
  最终生成重复符号。现按声明归属跳过导入函数；导入类成员未必有独立导入标记，因此不在导入方
  重整整组方法。来源模块本地 overload 与生成特化仍按原规则处理。
- 冻结快照的完整 unit 为 4739 项、2190 子测试通过、1 条既有收集警告；scope/import/generic
  相关集成 124 项及 20 子测试通过，新增真实 JIT/native O0/O2 对照 4 项通过。
  实际工作树使用匹配的临时 runtime 复验 117 项通过，新增示例在四 TypeFlow gate、O0/O2 的
  JIT 均返回 42；Ruff、BasedPyright 和 compileall 通过。
- 项目 gate 扫描 204 个源文件仍有与基线逐文件相同的 18 项异常 ABI 编译错误；Fibonacci 比值
  1.002、primitive registry 1798 与 external lifecycle 通过。独立审查的多模块、类、泛型与
  重导出可执行对照未发现新增回归；不同来源同名 class alias 等在基线已被拒绝，未验证运行语义。
  此修复不解决调用来源计划、动态 `**`、类型摘要或活动异常清理。

## 2026-12-08 全局摘要身份与特化事务

- 真实 Cy 中，dep 的 `state:str` 经直接或中间模块函数写入后，main 自有 `state:int64=7`
  在匹配 runtime 的实际工作树 `off`/`audit` O0/O2 均返回 7；`enforce`/`apply` 均把 main
  的 state 误判为 str 并拒绝。HIR 已保留被解析声明的来源，TypeFlow 摘要却只用裸名。
  同一 dep 全局的多个导入别名与 ref 在 runtime 指向同一 storage，不能按别名复制成独立变量。
- 修复还须保留全局声明和存储类型、引用目标与 transitive 摘要身份，并让全局读取依赖参与摘要
  缓存失效；不能按调用者同名或 `FunctionKey.module` 猜测。纵向计划和验证矩阵见
  `.codex/plans/typeflow-global-binding-identity.md`，当前尚未实现。
- kwargs 特化失败可能先修改调用方关键字，或在后续实例推断失败时留下父子实例；动态 `**`
  在进入特化前也可能已消耗调用来源。同一 HIR 再次推断会得到不同诊断。仅复制字典并延迟局部
  提交不足以恢复所有状态；临时证据在 `/private/tmp/cy-kwargs-transaction.F5Mzfz/`，未合入。

## 2026-12-08 调用目标、来源重建与 TypeFlow 效果

- `make_target()(*make_args())` 两个副作用按契约应记录 `12`，基线 JIT O0/O2 记录 `21`：
  当前先 lower 展开临时，再求调用目标。直接调用窄原型也保留该缺陷，且未覆盖方法和动态绑定。
- 调用来源与派生投影在重绑定后可能指向不同代声明；恢复模板旧来源会撤销 kwargs/varargs 特化。
  局部重建及单次递归重写实验有定向通过结果，但跨语句共享和异常摘要仍未闭合，候选未合入。
- TypeFlow 的分组求值会漏掉关键字展开在后续命名参数前的释放及 StopIteration 前缀写入；默认值
  的副作用、异常及未选重载也有待统一处理。模型证据及三项隔离实验索引见调用求值顺序计划。

## 2026-12-08 动态关键字来源遗漏

- 未修改基线中，`ref`/`cref`、零参普通函数及带默认值函数均可能完全跳过动态 `**make()`：
  空字典的副作用与来源异常不执行，非空未知键被忽略，字典对默认形参的覆盖也被忽略。
  四类路径在 JIT/native O0/O2 均复现；精确脚本及后续绑定契约见调用求值顺序计划。
- kwargs 特化逐语句重复 deepcopy 的隔离候选能修复一个闭包编译错误，但新放行的闭包程序中
  倒序显式实参和默认值仍按错误顺序执行，另有闭包循环 MIR 失败；该候选未合入。

## 2026-12-08 捕获遍历与 provider 身份交叉验证（原型未合入）

- 捕获扫描原先遗漏 `elif` 条件、`isinstance` 操作数及泛型构造参数；三个反例在基线被错误地
  报变量未初始化。隔离原型复用共享 `direct_hir_children` 后，这三个例子的 JIT `off`/`apply`
  返回 42，既有 scope 239 项及相关 capture/ref/overload 152 项、58 子测试通过。
- 遍历改变也会使循环局部 `ref(value)` 新进入捕获分析。真实程序中它与外层解构声明不同但按值
  相等，原型错误按引用捕获外层对象，JIT/native O0/O2 从基线正确的 42 变为 102。与所属函数和
  身份原型合并后该对照恢复 42，但 except 绑定捕获仍跨函数读取旧 MIR 槽，故组合原型未合入。
  反例与实验分别位于 `/private/tmp/cy_capture_newtraversal_regression.py` 和
  `/private/tmp/cy-capture-owner-audit.X0gGc9/REVIEW-ONLY.md`。
- 类型别名 TypeFlow 候选使原先 `audit/enforce/apply` 被拒绝的程序继续执行；当同名局部变量
  误写外层全局时四种 gate 都返回 82，预期 42。故不能仅以别名候选的既有 128 项通过视为安全。
  精确对照为 `/private/tmp/cy_alias_outer_value_probe.py`。
- native IR provider 创建重名 global 时 LLVM 自动更名，但按请求名称登记的缓存覆盖原符号；
  rename 别名、匿名符号和关闭后的旧 handle 同样需要核对。直接重排缓存的临时原型丢失 opaque
  pointer metadata；惰性全量扫描原型在大量未命中场景呈二次增长，均不能直接合入。
- 类型别名构造隔离原型覆盖部分现有直接初始化形式，但空列表的元素类型会在 TypeFlow 中丢失；
  `HirCall` 的语义子表达式还需与异常效果、捕获和所有权分析统一，不能仅以基础运行通过合入。

## 2026-12-08 非变量声明遮蔽修复

- 名称解析将先前绑定强制当作 `HirVarDecl`，使局部变量遮蔽函数、class 或类型别名时被误判为
  重定义。现只对变量声明建立重定义关系；遮蔽其他声明时先解析初始化表达式，再绑定新变量。
  初始化仍能引用原声明，变量槽和非变量声明的身份不再混淆。
- 隔离快照的完整 unit 为 4715 项、2188 子测试通过、1 条既有收集警告；作用域集成 351 项通过，
  JIT/native 示例各检查 99 项通过、21 项无预期未核对。项目 gate 因既有 18 个异常 ABI 编译错误
  失败；Fibonacci 比值 1.005，primitive registry 与 external lifecycle 通过。
- 实际工作树的新增 72 个 JIT/native O0/O2、四 TypeFlow gate 用例通过；工作树原生 LLJIT 与
  当前源码哈希不一致，测试以仅在临时目录配置的匹配 runtime 执行，没有覆盖工作区运行时产物。
  与用户已有泛型遮蔽用例联合验证为 11 项、106 子测试通过。
  Ruff、格式、BasedPyright（指定 Conda 解释器）及目标 compileall 通过。
- 本批不解决同名外层变量、未注解函数别名的重载选择、内建名称分派或活动异常清理。更广泛的
  分派原型曾放行 runtime 同名符号冲突并在 O0 产生错误结果，仍保留在隔离目录，不属于本批。

## 2026-12-08 捕获身份与函数别名复核（原型未合入）

- 隐式解构得到的外层声明与内层循环声明可能是不同但按 dataclass 值相等的 `HirVarDecl`；
  捕获去重和按引用集合因此不一致。真实程序应按值捕获并返回 42，基线 JIT/native O0/O2 均
  返回 102。仅改为身份比较会暴露循环局部误捕获，必须同时区分声明所属函数和局部子作用域。
- 隔离原型按所属函数和身份处理捕获，并在重复名称解析时重建后，反例的 JIT O0/O2 返回 42。
  重建最初使三个原本通过的 callable union/方法/运算符参数用例丢失捕获；对特化函数重新扫描后
  所测 68 项 lambda/capture/local-function 用例通过，但深拷贝后的捕获与调用点身份仍须核对。
- lambda 在后续名称解析中会保留旧一轮解构合成声明的引用；循环、except 与 match 也会重建声明，
  须检查同类风险。每轮
  在实际词法位置重绑的隔离实验修复了所测解构身份，但重入、泛型、默认参数与导入仍待验证。
  TypeFlow 和 MIR 同名变量槽也按文本丢失声明身份；不得据此视为完整闭包修复。
- 未注解的函数别名存在独立调用决议缺陷：初始化绑定 `dec` 后，重载选择重新按调用名 `inc`
  查找并选回旧函数；对跨模块导入还须保留定义处重载集合和来源身份。内建 `len` 等遮蔽又涉及
  HIR、TypeFlow、MIR 的一致分派。相关隔离候选仍有链式别名及部分 TypeFlow gate 缺口。
- 非变量声明遮蔽候选的 runtime optimization gate 完成：Fibonacci Cy/C++ 最佳比值 1.005，
  primitive registry 1798、external lifecycle 通过；整体因已有 18 个异常 ABI 编译错误失败。
  首次隔离运行因缺少 `cy` 启动脚本未执行 Fibonacci，补齐后重跑，不能把首次环境错误归因于代码。
  候选的完整 unit 仍在执行；自由变量扫描候选有已知分支与捕获模式边界，均未合入。

## 2026-12-08 类型别名、局部遮蔽与捕获身份

- 在匹配 runtime 的干净快照中，类型别名定义域候选覆盖直接/链式别名、泛型、引用、分支和
  导入；128 个 JIT/native O0/O2、四 gate 配置通过，相关 TypeFlow 单测 2336 项、383 子测试
  通过，完整 unit 4715 项、2188 子测试通过，另有 1 条既有收集警告。LLJIT/native 示例各
  检查 99 项通过，21 项无预期未核对；18 个异常 ABI 编译错误仍存在。
- 候选暴露已有局部同名函数错误：局部 callable 赋为 `dec` 后 `inc(43)` 原本返回 44，预期
  42；名称绑定错误地把外层 `HirFunction` 当作变量重定义目标。独立非变量声明遮蔽候选的
  72 个 JIT/native 配置和 351 项既有作用域测试通过，8 个基线对照失败；完整 unit 尚在运行。
- 将同一修正推广到外层变量时，局部 `value = value` 的 HIR 右值正确绑定外层声明，但 MIR
  先按名字覆盖 capture 槽，JIT O0 读未初始化值、O2 返回 0；引用/callable/container 对照
  还可能崩溃。按 capture 声明身份建立槽映射的隔离原型修复部分对照，但多层转发与声明所属
  函数尚未系统闭合，不能合入。用户已有分支/动态 cleanup 测试在基础与候选上均为 7 失败、
  1 通过，不能归因于本次候选。

## 2026-12-08 动态终止入口及 finally 模式对照

- 隔离模式原型对 finally 覆盖异常、其内局部正常析构、其内新异常期间析构以及 finally 后
  外围局部析构，分别在 JIT/native O0/O2 共 16 个配置符合事件、异常身份和退出预期。
- 同一 Cy 双重异常路径通过显式 `dlopen`/`dlsym` 查找预链接的本机 Mach-O provider；测试 IR
  同时定义同名入口和 `std::terminate` 时仍按期终止，而直接调用符号的对照返回 99。进一步
  用输入 IR 替换 `dlsym`，四种配置均执行假入口并返回 96；独立 native 的动态注入也可替换
  `std::terminate`。这些结果只支持继续探索可信 loader/provider 绑定，不能证明隔离完成。
- 探针未接入生产 provider，硬编码临时动态库且缺少错误、部署、能力协商和生命周期处理；
  实验与校验范围见 `/private/tmp/cy-ctor-unwind-mode.UZzalA/CONSTRUCTOR-EXPERIMENT.md`。

## 2026-12-08 finally 清理模式与终止符号对照

- 隔离构造器修正使已有 finally 字段清理回归 6 个子测试通过；但不同时传播活动异常模式时，
  析构抛出的第二异常进入外围 handler。合并测试版清理模式后，双字段反例在 JIT/native O0/O2
  输出 `125` / SIGABRT，第二异常身份正确，下一字段和外围 handler 均未执行。finally 用户
  主体与其结束后因异常离开作用域的清理必须分别建模。原型仅供实验，尚不能提交。
- 测试 fixture 下异常及嵌套作用域集成为 282 通过、35 子测试通过、1 失败；该失败为旧的
  `call` IR 断言与原型 `invoke` 不一致，行为断言未执行。构造回归 1 项、6 子测试通过。
  快照、范围及未覆盖项：`/private/tmp/cy-ctor-unwind-mode.UZzalA/CONSTRUCTOR-EXPERIMENT.md`。
- 独立本机对象测试：强制链接隐藏 provider 对象时，同名用户对象发生重复符号错误；缺失
  provider 对象时，同名动态库仍可满足隐藏声明。即使 provider 入口隐藏，用户对象仍可覆盖
  其调用的 `std::terminate` 并返回 99。预链接为 Mach-O dylib 的 C++ 窄对照则在相同伪定义下
  仍使自定义 handler 观察到当前异常；未验证 provider 入口本身、防预加载、Cy 路径和其他平台。
- interface ABI manifest 当前不编码 callable 生命周期能力，新旧闭包产物的 manifest 相同；
  object sidecar 及动态加载并非在所有底层入口强制校验。仅修改 manifest 版本不能覆盖已构建
  旧消费者或外部链接输入，也不应一律拒绝与 callable 无关的模块。

## 2026-12-08 闭包清理与独立对象 ABI 对照

- 隔离原型在闭包环境内增加活动异常 release 并逐捕获传递清理模式。直接 class 及 list 捕获
  的双重异常在 JIT/native O0/O2 观察到终止和第二异常身份；正常首次异常仍清理其余捕获，
  外层局部及同函数 catch 的窄对照也符合所测预期。原型使用测试专用入口，未合入。
- 新旧生产者／消费者分别编译，并用实际 LLJIT object emitter 和进程内 linker 链接独立对象。
  native O0/O2 活动异常时，旧／旧为 `124` / 100，旧消费者／新生产者为 `1234` / 100，
  新消费者／旧生产者为 `1` / SIGBUS，新／新为 `125` / SIGABRT；正常清理分别为
  `124`、`1234`、`124`、`1234`，均返回 100。此结果与此前 IR 合并和 JIT 测量一致，
  但不证明动态库或其他平台；每次链接使用独立进程。
- 直接扩展旧环境头会误读旧捕获，外包旧 release 又无法撤销其内部后续析构；必须先制定并
  验证双向 ABI 能力识别和兼容方案。原型、适配测试的限制及事件身份探针见
  `/private/tmp/cy-closure-mode-freeze.OrPDju/EXPERIMENT.md`。

## 2026-12-08 清理模式纵向实验（未合入）

- 匹配 runtime 的隔离原型为直接 class、tuple、array、class 字段、list 与 dict value 传递正常／活动
  异常模式，使用测试专用终止入口。已用事件序列和捕获的 `std::exception_ptr` 核对第二异常身份：
  14 个源码在 JIT/native O0/O2 共 56 个配置符合各自预期；相关聚合、容器和析构内部捕获测试为
  30 项及 8 个子测试通过。首轮直接析构和控制用例为 24 项通过，但早于异常身份探针插桩。
- 后续发现 dict key、set 元素及闭包直接捕获在四种配置仍输出 `124` / 返回 100；闭包捕获 list
  输出 `1234` / 返回 100。dict value 对照输出 `1325` / SIGABRT，其中 3 先于 2 是哈希槽迭代顺序。
  回调 ABI 必须携带模式，不能由外层统一捕获；旧二进制与异常消息借用容器的生命周期也须考虑。
- 首个 class 字段探针未声明字段类型，未实际覆盖预期递归析构，不能作为通过证据；现改为显式类型。
  首个 C++ 身份探针的 JIT 类型捕获受到跨模块 RTTI 及 LLVM 目标属性影响；现用实际 `cy_begin_catch`
  结果核对异常类型，并比较捕获时与 terminate handler 内的 `std::exception_ptr`。
- 快照和精确范围记录在 `/private/tmp/cy-unwind-mode-freeze.Pi5xUQ/EXPERIMENT.md`。原型包含测试
  专用符号、未完成的模式传播和不受保护的终止入口，不能合入，也不能作为完整修复或跨平台证据。

## 2026-12-08 二次异常的 C++ 对照

- 在 Darwin arm64、Apple clang 17 的独立 C++23 O0/O2 对照中，已有异常传播期间析构再次抛异常，
  terminate handler 的 `std::current_exception()` 是第二个异常，后续对象不会析构；析构内部捕获异常的
  对照正常继续并传播第一个异常。正常清理的首次析构异常仍清理剩余对象，再由外层捕获。
- 当前平台生成的二次异常 landingpad 在进入 terminate helper 前先调用 `__cxa_begin_catch`，而正常
  unwind 中直接调用 terminate 时 handler 的当前异常为空。此证据不验证 Cy、其他平台或符号隔离；
  下一步的 Cy 真实路径验收须检查第二异常身份，不能仅断言终止事件或信号。

## 2026-12-08 LLJIT 子模块规范

- 用户确认后，在 LLJIT 目标分支提交 `3d79fc5`，新增适用于其 `src/native/` 的 C++ 规范与
  C ABI/ctypes 绑定规范。规范沿用 C++23、既有窄 C ABI、错误与资源所有权边界，并要求验证实际加载的
  runtime；仅去除已确认草案的待批准措辞。
- `lljit/.codex/cy-lang-lljit-design.md` 是当前设计；旧 `lljit/.codex/design.md` 已声明废弃。
  本次仅核对规范与草案的差异和 Git 空白检查，未更改原生实现，活动异常清理仍待修复。

## 2026-12-08 虚引用的空值比较

- `vref` 使用对象地址与虚表地址组成的聚合；与 `None` 比较时原 codegen 直接比较聚合与整数，
  导致 LLVM IR 验证失败。由空 `ref` 转换得到的空虚引用仍可能持有非空虚表，空值应由对象地址判断。
- 对已解析的 `vref` 与 `NoneType` 的 `==` / `!=`，两个操作数均按原有顺序求值后，再以对象地址和空指针
  比较。没有改变两个非空虚引用的相等语义，也没有修复 tuple membership 或 optional/variant 的比较。
- 匹配当前生产源码与 runtime 的隔离快照中，专项集成与引用 ABI 单测 32 项、88 子测试通过，既有运算符
  和 tuple 集成 64 项通过；引用集成首次 482 项、72 子测试通过，另 2 项因快照缺少示例源码失败，补齐后
  单独重跑通过。以当前提交的干净快照只应用此补丁后，同一专项及 ABI 单测为 32 项、88 子测试通过。
  Ruff、BasedPyright 和 compileall 通过；LLJIT 与 native 示例各检查 99 项、失败 0、21 项未核对。
  完整 unit 首次为 4737 项和 2187 子测试通过、4 项失败，失败均因快照缺少根目录 `.cy` 源码；
  补齐后单独重跑相关 2 项和 3 个子测试通过，不能称完整套件一次通过。
- 示例异常 ABI 审计覆盖 166 个源码，仍有 18 个编译错误；修复后的活动异常回归仍为 8 项失败、
  4 项对照通过，二次析构异常仍未按契约终止。

## 2026-12-07 构造器 finally 字段清理

- 独立复现：构造器成功初始化 `Tracked` 字段后调用抛异常函数，直接调用时字段析构计数为 1；把调用放入 `try/finally` 后计数为 0；在 try 前增加一个需要析构的局部对象后计数为 2。普通 class 与异常 class 在匹配 runtime 的隔离 JIT O0 均一致，native/O2 尚未核验。已加入 `test_constructor_finally_cleans_initialized_field`；隔离验证为 2 个 `finally` 子测试失败，另有 1 项及 4 个对照子测试通过。
- `_emit_zero_cost_finally_outgoing_function_cleanup` 在局部 cleanup 范围为空时直接返回，跳过已初始化字段。只删除提前返回的内存原型虽恢复无异常析构的计数，但字段析构可能抛异常时产生无效 block label；清理过程中的终结块及活动异常下的二次析构必须一并处理，原型未落地。
- 进一步沿调用方复核，异常 payload 构造的 landing 也在字段清理后继续向原 cleanup block 写指令和终结边；若字段清理切换当前块，不能假定原块仍可追加。构造字段覆盖路径已有析构前清除 flag、并向当前块接续的做法，可作局部参照；是否触及实际路径及其活动异常语义仍须行为验证。
- 构造器字段 flag 在赋值或构造成功后置位；覆盖旧字段会在析构前清零，但异常退出清理只读取该 flag。源码路径显示，finally 出口的字段析构若生成 invoke，其函数级异常清理可能再次扫描尚为 true 的字段。因此仅修正当前块的 terminator 可能开放字段重入，尚未通过事件测试确认；不能把这一局部修改当作独立安全修复。
- 现有 finally 覆盖用户异常的 return/raise 两项对照在工作区因 LLJIT support runtime 源码哈希不一致而在链接前失败；使用已存在的匹配 runtime 隔离快照重跑为 2 项通过。该对照不验证二次析构异常或工作区运行时。

## 2026-12-07 泛型类型别名调用（候选已撤回）

- TypeFlow bootstrap 中，直接泛型类型工厂的 `HirNameRef` 已绑定到 `HirTypeAlias`，链式别名可能绑定到带 `type_alias_target` 的 `HirVarDecl`；适配器原将前者当作普通命名函数调用，导致 `audit`、`enforce` 和 `apply` 报 unknown call target，`off` 可编译。直接将别名目标适配为类型对象的候选使 JIT/native 简单用例 2 项及 16 个子测试通过，但这不是完整修复。
- 独立审查发现定义域遮蔽反例：模块级 `Alias = Box[Element]` 定义时 `Element = int64`，泛型函数内将同名 `Element` 绑定为 `str` 后调用 `Alias(42)`；候选在 `apply` 中错误解析为 `Box[str]` 并失败，而 `off`、`audit`、`enforce` 可编译。已独立复现并撤回本轮类型别名代码与对应候选测试；之前关于该缺陷已修复的报告不成立。定义域中的 `HirType.scope` 可查询原绑定，但泛型参数和跨模块信息需要进一步处理，不能直接在使用域重新适配。
- 引用类型别名链在 `apply` 的赋值分析另有错误，本轮不宣称类型别名链已修复。此项调查不解决活动异常或递归 class 所有权，四项二次异常和 18 个 EH 编译错误仍未解除。

## 2026-12-07 TypeFlow 下标调用消歧（验证中）

- `callbacks[key]()` 在 bootstrap 时仍为 `HirGenericClassConsExpr`，名称已绑定值但调用 fallback 尚未建立；原实现误建 `NewObject`，`apply` 报 unknown class，其他三种模式可执行。将其直接转换成调用会把合法 `list[ref[T]]` / `list[cref[T]]` 的零参解引用误判为函数调用，不能只按语法选择。
- 候选在适配时保留下标、调用参数及零参歧义，并在 TypeFlow 实际推导下标值后区分引用解引用与函数调用；语句路径复用已求值的抽象值，避免重复下标副作用。已解析 fallback 和实际 class 构造保持优先。审查发现将规则扩展到所有普通未推断调用会丢失泛型引用的预期类型上下文，现只沿已绑定为值的纯下标链消歧；经过调用、字段或字面量的其他表达式仍不属于该路径。候选不修改 HIR 或放宽异常 ABI。
- 在较早隔离快照中，JIT/native O0/O2 的下标 callable、ref/cref、引用类型别名及下标副作用等定向和相邻回归为 22 项及 92 个子测试通过。独立审查发现引用别名 raw 类型未规范化时仍被误判，候选现解析类型成员并保留 ref/lvalue 等 metadata；审查还发现解引用 callable 引用被错误计作调用的 StopIteration 效果，以及把 variant 成员展平后错误接受直接解引用，均已补充修订与单测。普通调用全面改写会造成泛型上下文回归，现沿已绑定值的纯下标链消歧，包含泛型形状根和多层下标；不穿过字面量、字段或调用。审查又发现不能还原的泛型根及带具体类型对象 metadata 的名称根被误判，已修正并补充单测。最终隔离快照的 JIT/native 回归为 30 项、108 个子测试通过，涵盖多层 callable/ref 的 JIT 四 gate O0/O2 与单层原生对照；工作区此前 TypeFlow 单元筛选为 2424 项、589 个子测试通过，有一条既有收集警告。完整单元回归使用更早快照，其他示例和活动异常缺陷仍未修复。

- 独立复核确认：不能还原的泛型根、具体泛型类型对象名称根及 class alias 根均保留既有类型对象优先级；下标链适配不重复修改 HIR。相关单元为 19 项、2 个子测试通过，未发现新的具体回归。该复核不代替动态 owner、异常 ABI 或完整单元测试。

- 较早候选的完整 unit 在隔离快照中为 4730 通过、4 失败、2190 子测试通过，1 条既有收集警告。4 项失败的快照缺少根目录 `generate_basictype_ops.py` 和 `lljit/CMakeLists.txt`；复制该快照到全新目录并仅补入上述原始文件后，四项单独重跑全部通过。随后使用包含两个文件的全新快照重跑完整 unit：4738 项、2190 个子测试通过，1 条既有收集警告；运行后核对快照与工作区的 1144 个编译器、TypeFlow、unit 和 support 源文件一致。

## 2026-12-07 递归复制与事件观察复核

- 只读复核确认，HIR 已解析的 `__assign__` 不构成默认逐字段复制计划；声明、值参数和返回等路径仍有直接存取，容器 retain 也没有 nominal class 递归复制。容器析构现有保护不能在复制、回滚及活动异常语义闭合前移除；异常 class 资格豁免也不证明拥有字段的复制安全。本轮未运行这些既有集成用例。
- 新增外部化 `trace` 依赖的事件回归：测试替换依赖实现而不是修改已优化 IR，分别断言双重异常的 `125` / SIGABRT、首个析构异常的 `234` / 返回 100、人工 terminate 的 `125` / SIGABRT 和提前 abort 的空输出 / SIGABRT。在匹配 runtime 的隔离快照中，JIT/native、前后端 O0/O2 对照 12 项通过，双重异常的 4 项均输出 `124`、返回 100 并失败。该回归仅覆盖 macOS Itanium ABI 与依赖外部化路径；handler 不验证当前异常身份，不能代替普通单模块或跨平台及符号隔离验收。

## 2026-12-07 异常终止入口与子模块范围

- 用户已允许将 `lljit/` 纳入异常终止能力的修复范围；核查时子模块工作区干净，提交仍为 `d99515832317ccb6cdcde1ede29a4edc8df776b8`。此前“子模块内未发现自己的 C++ 规范”的说法过于宽泛：`lljit/.codex/design.md` 明确规定 native C++23、C ABI、错误与所有权规则；但未发现独立完整的 C++ 风格或绑定规范。根目录 C++ 规范明确排除子模块；尚未修改子模块源码或创建规范。
- provider 显式登记 runtime 地址，但依赖 IR 可在链接时定义同名符号；现有策略只检查链接后仍为声明的符号，源码哈希也不是 ABI 或符号隔离保证。独立复跑 21 个 macOS archive 探针对照：独立 JITDylib 直接解析进程符号时测试 terminate 可进入自定义 handler，但同模块定义、错误的库依赖顺序和原生 object/dylib 可抢占；真实 runtime archive 在同一 JITDylib 与现有符号表产生重复 typeinfo。`find_symbol` 将部分物化错误当作缺符号，不能独立证明能力。未验证其他平台、预加载动态库及旧新 callback ABI，也未修改生产 provider。
- 活动异常既可能尚未物理 throw，也可能已经 begin-catch，不能依赖未捕获异常计数。聚合、容器和 callable release 内部可能先执行后续析构，外层统一捕获为时已晚；需要逐项传递清理模式及明确旧新 callback ABI 能力。重新核对隔离快照与工作区的 1100 个编译器、TypeFlow、集成测试及 support 源文件一致后，运行哈希查询定向用例：四种 JIT/native O0/O2 双重异常均返回 100 并失败，四个析构内部捕获对照通过。对同一快照运行全部示例的异常 ABI 审计仍为 166 个文件、18 个编译错误，进程以非零状态退出。

## 2026-12-07 泛型直接构造与原位失败

- 已解析的 `HirGenericClassConsExpr.resolved_call` 可指向具体 class 构造，但 class assignment 的前端识别只检查普通 `HirCall`；继承 `__assign__(cref[Base])` 的泛型派生类直接构造因此被误判为复制，并报来源不可寻址。该语法节点还可能回退为下标调用，不能仅按节点类型判断构造。
- 实验候选同时接通 HIR 的具体构造身份、MIR 变量重定义及赋值目标分发后，局部泛型构造、复制和失败析构的定向回归 25 项通过；但字段目标失败反例在匹配 runtime 的 JIT O0 独立复现返回 11（旧对象与未完成对象各析构一次），预期 42（只析构旧对象）。只读调查还在引用及容器元素观察到同类问题；非泛型对应路径也有既有缺口。字段、引用和元素的持久初始化状态必须与实际 owner 关联，不能把局部守卫推广为完整修复。
- 由于候选会让原先被拒绝的泛型路径错误执行，已撤回 HIR/MIR 候选及临时回归；撤回后确认原有前端拒绝恢复，复制、引用和异常效果回归为 184 项及 12 个子测试通过。泛型问题仍未修复，不能靠扩大拒绝或仅匹配示例名称解决。

## 2026-12-07 字符串加载的 native 指针元数据

- native provider 的聚合字段 GEP 保留字段的 LLVM 聚合类型，但未继续携带字段内部指针的 pointee metadata；
  因此读取 class 的 `str` 字段后，`byte_at`、`byte_slice`、`codepoint_at`、`codepoint_len` 和
  `grapheme_len` 在实际 provider 的 JIT O0/O2 共 10 项均报 GEP 缺少 pointee。已有字符串测试使用
  typed-pointer 测试 provider，不能代替真实 provider 验证。
- 初版在共享 MIR load 边界对所有结构等价聚合重建布局，完整回归出现 1 项新增 TypeError：match 的
  variant callable 槽有 ABI metadata，加载目标却未继承；对目标重新推导布局会丢失该必要契约。现已收窄到
  ABI 固定的 `str` 加载，并保留结构等价检查；不能据此声称其他聚合指针 metadata 均已修复。
- 收窄后，匹配 runtime 的隔离快照中，真实 provider 字符串字段 JIT/native O0/O2、tuple/list/array
  元素、跨模块字段、原有字符串回归及上述 callable 反例共 32 项通过；provider、callable、vref、引用和
  聚合异常清理共 297 项、27 子测试通过。Ruff、BasedPyright 与差异空白检查通过。初版的完整 vref 与
  异常集成有 489 项、39 子测试通过，class 参数复制与动态类型对象有 41 项、48 子测试通过；它们不是
  收窄后精确源码的验证结果。收窄后的异常 codegen、引用和 tuple 集成回归为 1196 项、52 子测试通过。
- 匹配 runtime 复测中，哈希查询二次异常的 JIT/native O0/O2 仍有 4 项失败，分支和动态作用域基线为
  7 失败、1 通过；18 个 EH 例子也没有解除限制。

## 2026-12-07 哈希扩容中的借用别名

- 直接 C ABI 调用中，`cy_dict_set` 的 value 可来自同一容器的 `cy_dict_get_ref`，`cy_set_add` 的 elem
  可来自 `cy_set_elem_ref`。插入触发扩容时，reserve 先释放旧缓冲区，随后才读取这些实参；独立原生
  O0/O2 对照中 dict/set 共 4 项失败，ASan 观察到 dict value 的 heap-use-after-free。该反例不证明 Cy
  生成的写入也保留此别名：现有 codegen 通常先将 retained key/value 物化到临时槽。
- 单纯延迟释放旧缓冲区能改善普通路径，但 callback 在扩容后抛出的异常可能借用旧缓冲区，析构临时 owner
  时仍可使异常消息悬空；私有候选的回滚也有类似借用边界。需要在迁移时保留准确的槽与投影身份，并与异常
  message/payload 所有权、未知外部回调及既有候选回滚契约共同设计。未落地临时方案；实验回归已撤出常规
  测试，原有 16 项 hash runtime 事务测试仍通过。

## 2026-12-07 owned result 析构与异常消息所有权

- `cy_type_object_owned_result_destroy` 在析构回调抛异常时保留原 header 和 data；生成的异常安全 wrapper
  再将 type id 清零、释放 data 并传播原异常。直接调用 runtime 时，回调重入可能重复析构，抛异常后也需
  调用方负责释放；wrapper 的异常边若遇到回调重建同一 header，也会误处理新 owner。这些边界尚未修复。
- 曾尝试在回调前清空 header，并在 C++ 栈展开时以 RAII 释放原 data；原生事务对照与真实 LLJIT wrapper
  的常规异常测试通过，但 `cy_throw` 只复制异常 message 的指针和长度。独立 ASan 反例令 message 借用
  data，旧直接 C ABI 调用方在 catch 中读取后再清理可正常退出，该候选则在 catch 前释放 data 并触发
  heap-use-after-free。直接调用是否允许这类借用尚无明确 ABI 排除规则，故候选已撤回，不宣称修复完成。
- 已加入原生 O0/O2 直接调用兼容性回归，以及真实 Cy 动态 type-object result 的 JIT/native O0/O2
  析构次数与异常传播对照。异常消息和 payload 的生命周期、raw helper 与旧 wrapper 的重入兼容、活动异常
  模式必须共同解决；现有 wrapper 在外层 catch 前本就释放 data，不能将直接调用反例当成新 Cy 路径回归。
  撤回后的匹配 runtime 快照中，owned-result 集成测试为 2 项、7 子测试通过；原生兼容测试 2 项通过，
  ASan/UBSan 对照通过。Ruff、BasedPyright 和 `git diff --check` 通过；未修改 LLJIT 子模块。

## 2026-12-07 值下标的 bootstrap 消歧（验证中）

- TypeFlow `apply` 在 HIR 正式类型推导之前运行；`values[key]` 的泛型外形虽然已绑定到值声明，
  `subscript_fallback` 却只在后续推导时填充，bootstrap 因而将值下标当作类型对象。简单 dict 下标和
  `values[keys[index]][0]` 的原基线均只在 `apply` 失败，其他三种模式可运行。
- 初版候选在 HIR 名称解析阶段物化 fallback，但循环解构声明二次绑定会使已推导的 fallback 被无类型节点
  替换，造成 9 项动态 tuple/vref 单测失败。现已撤除该 HIR 变更，改在 TypeFlow 适配时读取已绑定声明并
  临时转换为值下标，不改变 HIR 的后续推导或 fallback；已推导 fallback 继续优先。独立审查发现已解析类型
  对象但绑定为 class alias 的 HIR 会被误识别为下标，已补 `resolved_type` 优先条件与适配器回归；验证范围见下文。
  真实泛型工厂 `factory = Box[int64]; factory(42)` 的 `audit/enforce/apply` 在原基线和初版候选均报 unknown call
  target，现有对照只验证原本支持的 `off`，不把该限制计作修复。
- `callbacks[key]()` 是另一种带调用的歧义：原基线 `apply` 报 unknown class，其他模式通过；尝试在名称解析
  阶段直接写入 call fallback 会破坏普通编译，已撤除该尝试，不把此路径宣称修复。哈希查询异常边的活动
  unwind 四项失败与本批类型消歧无关，仍禁止将其作为安全候选提交。
- 未匹配 handler 经异常水位退出时，try 内对象已经清理但外围对象未清理；handler 中有局部 Guard 的裸
  `raise` 还可能被作用域清理覆盖，导致异常被吞。独立基线对照中，无 catch 局部对象时外层 handler 能
  接住异常但外围 Guard 漏析构；加入 catch 局部对象后反而正常返回。裸 `throw;` 依赖当前 C++ catch，
  修复须保留 pending transfer、正确配对 catch 生命周期及共享活动异常模式，不能简单恢复 terminator 或
  重复清理全部 owner。
- `finally` 对已绑定全局的赋值可能先按名字命中同名异常绑定槽，scalar 反例基线返回 11 而预期 50；
  `HirVarDecl` 重定义与普通 `HirAssign` 均有先查名称映射的路径。全局目标选择须与 cleanup 真实 owner
  身份一致，避免仅修槽选择却释放同名局部对象；TypeFlow `apply` 的同名异常绑定另有基线类型错误。
  独立原型把两条写入入口改为全局优先后，整数反例恢复，但全局 list 覆盖沿已有路径泄漏旧列表，class
  覆盖未正确析构旧值；带 list 的解构赋值从无效 IR 变为可执行但仍缺少旧 owner 清理。含 list 字段的
  全局异常 class 反例在遮蔽基线正常返回错误结果 420，而全局槽优先原型在 JIT/native O0/O2 均以
  SIGABRT 退出，构成新暴露的严重回归。该路径中 cleanup 栈没有全局 owner，因此仍跳过构造覆盖清理；
  必须先闭合全局覆盖、递归成员所有权及异常 cleanup，不能落地该原型。
- 异常效果目标收集还遗漏 `HirVarDecl` 的 `class_assign_function`：隔离 JIT O0 反例中复制 hook 抛异常，
  跨函数调用者的 Guard 漏析构。补目标的内存原型使普通析构对照从 1 恢复至 42，但析构再次抛异常时
  原型错误地进入外层 handler（23），未按契约终止；不得单独落地。复制 hook 的默认实参也不在普通 HIR
  子节点遍历中，需要纳入完整异常效果分析。
- 无显式 `__assign__` 的异常 class 自有 list 字段仍发生浅复制；独立基线复现 local、field、list 和
  tuple 副本写入反向修改源对象，返回路径可 abort。普通 class 的对应字段路径仍由既有 EH 边界拒绝；
  默认递归复制、失败回滚和字段析构必须作为同一生命周期契约闭合，不能先移除析构保护。
- 初版名称解析候选的独立快照中，相关测试 405 项、166 子测试通过；完整 unit 第二分片有 9 项新回归、
  3310 项和 759 子测试通过。初版的 JIT/native 示例各检查 99 项、失败 0，另有 21 项未核对预期；这些
  数字不能作为当前适配器候选的全量验收。
- 收窄至 TypeFlow 适配边界后，独立匹配 runtime 的快照中针对性测试 49 项、41 子测试通过，包含此前
  动态 tuple/vref 的失败用例及值下标 JIT/native 四 gate 测试；相关泛型绑定和嵌套下标集成另有 8 项、
  94 子测试通过。补全已有 call fallback 的优先级后，该版本源码在隔离快照的相同范围为 52 项、43 子测试
  通过；增加 `resolved_type` 优先条件后，最新隔离快照为 54 项、43 子测试通过，覆盖相同端到端范围；
  JIT/native 示例各检查 99 项通过、21 项无预期。独立插桩检查了泛型绑定和四 gate 的
  15 项、135 子测试，未观察到值下标在 bootstrap 中已带外层类型但无 fallback；手工构造的该状态仍按
  既有行为处理，不能据此声称所有 HIR 状态均已覆盖。
- 补全 call fallback 优先级前，适配器候选的完整 unit 四分片共 4718 项、2190 子测试通过，含初版的
  9 项失败用例。补类型对象优先条件前的独立基线加适配器快照，完整 unit 四分片共 4720 项、2190 个
  子测试通过（1 条既有收集警告）；示例 ABI 审计 166 个文件仍有 18 个编译错误，
  审计以非零状态结束。最新优先条件修订的适配器单测为 181 项、2 子测试通过，端到端针对性回归
  54 项、43 子测试通过；仅包含最新适配器变更的独立快照完整 unit 四分片共 4721 项、2190 个子测试
  通过，有一条既有收集警告；该结果不覆盖工作区未提交的哈希查询候选。最新源码的示例 ABI 审计扫描 166 个文件，
  仍有 18 个编译错误，整体以非零状态结束。最新适配器隔离快照的运行时优化门禁也因 204 个源文件中
  18 个 ABI 编译错误而失败；inline registry 为 1798 个符号、external lifecycle 检查通过，Fibonacci
  最佳比值 1.008（与其他研究任务并行，只记录该次结果）。
- 值下标和泛型构造的运行期名称读取缺少分支预扫描。只读操作数视图的原型修复了分支/顺序读取反例，
  但独立审查发现重解析时两类新误报：已特化的默认类型对象，以及普通默认实参中的定义域变量被视为
  调用方读取。现有 HIR 将显式、关键字和补齐的默认实参归一化到同一列表，重推断还可能清除目标与绑定；
  不能依靠参数位置、对象身份或当前作用域推断来源。`_complete_and_coerce_call_args` 把位置参数、关键字
  和默认值合并，类型重推断可清除 `resolved_func` 而保留参数列表；泛型改写和 coercion 还可能替换节点。
  原型已撤回，保留两个基线应通过的编译回归；完整修复需要贯通实参来源、定义域绑定、参数归一化、泛型
  重写和重推断。撤回后，包含两个新运行时对照的完整
  作用域集成测试在匹配 runtime 的隔离快照中为 241 项通过；TypeFlow 与名称解析相关单元/集成共 26 项、
  63 个子测试通过。当前哈希与 TypeFlow 工作区候选的隔离快照中，166 个示例源的异常 ABI 审计仍有
  18 个编译错误并以非零状态结束；哈希查询回归在另一修订前快照仍为 96 通过、4 项二次异常终止失败。
  这些结果不代表生命周期目标完成。
- 嵌套函数捕获 `values[key]` 的接收者或索引在原基线与初版均失败，捕获扫描尚未遍历这一泛型外形节点。
  临时仅补扫描虽能恢复部分单层闭包，却仍漏掉分支中外层读取后局部赋值的歧义诊断；对照直接读取 `key`
  的写法会被拒绝。名称解析和捕获发现必须共享已绑定的值表达式语义，不能只补捕获分支或改变捕获所有权。
- 工作区直接运行最新集成测试时，LLJIT 报运行时源码 hash 不匹配，不能把该次运行计为通过；已使用全新
  隔离快照及先前独立构建的匹配 runtime 重跑，不覆盖现有库或修改子模块。

## 2026-12-07 哈希只读查询的异常边（进行中）

- dict 下标和 dict/set membership 的运行时容器持有 hash/equality 回调；仅凭查询处的静态类型不能证明
  实际回调不会抛异常。异常效果暂按未知处理，MIR 为借用容器的查询显式建立正常和 unwind 后继；codegen
  在正常边完成结果转换，不经会 retain/转移容器的通用调用实参路径。
- 修改前同层 catch 的 O0 JIT 对照中异常逃逸；修改后进入 handler，并在 handler 前清理内层 Guard、保留
  外层 Guard。初版回归文件 92 项通过，覆盖 JIT/native O0/O2 的 hash/equality 查询、正常结果、
  同层捕获、借用容器、跨模块、缺失键和 TypeFlow 模式；随后新增的析构内部捕获对照 4 项通过，二次析构
  异常回归 4 项均失败，见下文。membership 在 TypeFlow
  off/audit/enforce/apply 的 O0 JIT 均通过。缺失 dict key 保持原本 abort 行为，JIT/native O0/O2 共 4 项
  通过。跨模块创建、另一模块借用 dict 的 hash 异常探针在基线 O0 JIT 返回 100（Guard 漏析构），
  修复后 JIT 与独立原生链接 O0/O2 均返回 42。直接返回 dict 下标的 apply 测试在修改前后均因类型推导拒绝。
- 控制流复核发现，内层 except 不匹配而异常继续向外传播时，外围 Guard 在修改前后均可能漏析构；普通抛异常
  调用及嵌套 handler 也有相同缺口。默认 unmatched rethrow 和已有外围 handler 的直接跳转均未按区域水位
  清理退出的 owner；catch 中裸 raise 同样可跳过外围清理。修复还须保证 catch 生命周期、活动异常与析构
  再抛异常语义，不能将目前结果视为完整异常清理闭环。
- 相关异常/容器回归 173 项与 36 个子测试、所有权和析构回归 32 项与 42 个子测试、EH codegen 和运行库
  策略 878 项与 58 个子测试通过；新增测试和本批编译器文件的 Ruff lint、BasedPyright 与 compileall 通过。新增测试和本批
  格式化文件的 Ruff format 检查通过；`contains_calls.py` 和 `lvalues.py` 在 HEAD 已不符合全文件格式，
  既有 `test_cref_integration.py` 有 17 项未使用变量 lint，均未做无关清理。引用测试原先只接受 LLVM
  `call`，现改为只检查已有运行结果；两项 ABI metadata 测试现同时检查查询 terminator 的嵌入指令，
  未删除 metadata 断言；该单测文件 202 项、3 个子测试通过，第四单测分片重跑为 518 项、346 个子测试
  通过（1 条既有收集警告）。相关引用与 ABI 单测 77 项通过。两项示例 ABI 审核仍受既有 18 个
  EH 拒绝阻塞。示例 JIT/native 各检查 99 项、失败 0，另 21 项未核对预期。修改后完整 unit 在四个隔离
  快照分片共 4715 项、2188 个子测试通过，1 条既有收集警告；第四分片在更新上述结构测试后重跑通过。
  修改前隔离快照为 4714 通过、2188 子测试通过、
  1 项因快照缺少 `lljit/CMakeLists.txt` 失败；该项在真实工作区单独通过，不能把快照全量结果记为通过。
- O2 优化可能给 `main` 添加 `range` 返回属性，现有测试辅助器的入口重命名正则无法匹配；回归改用实际
  `main` 入口。该问题在修改前快照同样存在，不将其误报为本次回归。
- 临时容器接收者仍存在既有 cleanup 缺口；不能用静态槽替代循环中多个动态实例的 owner。mutation、复制
  回滚、活动异常、前端回调目标解析和同层 finally EH 限制均未由本批修复。查询异常使更多 cleanup 路径可达，
  需验证活动异常期间析构再抛时是否按契约立即终止。隔离反例中基线 JIT/native O0/O2 返回 31（漏掉两个
  局部析构），候选均返回 112（析构抛出的 RuntimeError 被外层捕获），而约定要求立即终止且不可执行 handler；
  是候选使原不可达的违例路径可达，统一异常模式闭合之前候选不能视为完成或提交。基于当前哈希与
  TypeFlow 源码、匹配 runtime 的全新隔离快照重跑完整哈希查询回归，结果为 96 项通过、4 项二次异常
  终止失败，与上述限制一致。

## 2026-12-07 同名绑定与动态 cleanup 复核

- 以 `bb090d5cb` 源码及独立构建的 LLJIT runtime 复现 finally 同名遮蔽：catch 内 return 触发
  finally 副本时，HIR 的重定义目标是外层声明，MIR 却从当前名称映射取得异常记录槽；O0/O2、TypeFlow off
  的 list 反例在隔离进程中以 abort 退出。右值抛异常的对照在 enforce 模式仍因将 list 赋给
  `ExceptionRecord` 而拒绝；不能单独放开这一检查，既有实验表明该路径还会泄漏。
- 清理项、初始化 guard 和 moved 状态也依赖名称或类型回退；修复须使声明身份、真实存储、TypeFlow
  handler 作用域与 finally 的异常清理保持一致，不能只修改 cleanup 或临时恢复名称映射。
- 当前工作区候选的匹配 runtime 隔离快照中，用户已有的分支落空与动态作用域测试为 7 失败、1 通过：
  分支存活对象的析构被提前观察到，循环条件实例的异常回滚和动态逆序清理仍不完整。该结果是既有缺陷复现，
  不代表哈希查询或 TypeFlow 候选导致了这些失败。
- 循环条件临时对象每次求值均可能创建新实例，但静态 cleanup 栈只登记构造点。其事件与普通局部值必须
  共用实际构造顺序，并覆盖异常、finally、作用域水位、活动异常和稳定地址；另建独立清理栈不可行。
- class 自有 list 字段的独立测试仍被 zero-cost EH 边界拒绝；未改变该保护。完整 unit 已在固定源码与
  独立运行库快照启动，结果出来之前不得计为通过。
- dict 下标及 dict/set membership 当前在 codegen 以普通调用执行用户 hash/equality callback；异常效果
  未包含这些回调。只读查询可作为独立修复切片，但仍须从 HIR 传递已解析目标、连接 MIR 异常后继并清理
  实际求值产生的临时 owner；不可把通用 invoke 的容器 retain 行为误当作借用查询。隔离 LLJIT O0 中，
  dict 查找的 hash 抛异常和 set membership 的 equality 抛异常均未进入源码 catch，后端报告执行失败；
  不抛异常的 dict 对照返回 42。此处尚未修改实现。

## 2026-12-07 导入函数依赖的 class owner 身份

- `c2a4b51eb` 的跨模块函数去重只使用来源模块和名称，未区分同模块不同 class 的方法；导入方法与顶层
  同名函数相遇时，调用目标可能被错误加前缀，而 class 定义仍使用原方法符号。对照其父提交，LLJIT O0/O2
  通过；`c2a4b51eb` 均在生成代码时报找不到方法符号。
- 修正将 owner 纳入依赖身份，并用已解析的 owner-qualified 符号检测碰撞；已导入 class 的方法在依赖
  遍历时登记，避免给它们生成与实际定义不一致的重复函数。新增两个不同 class 的同名方法与顶层函数对照，
  同时在原生独立模块默认参数回归中加入同名方法与顶层函数。相关隔离快照测试 83 项、48 个子测试通过，
  包含 LLJIT/native O0/O2；Ruff、BasedPyright 和 compileall 通过。

## 2026-12-07 class 值参数复制的缺省实参

- 问题：值参数的 `__assign__(self, other, extra=...)` 只保留 hook 目标，没有保留缺省实参；MIR 发出的
  LLVM 调用参数不足。首批六个 LLJIT O0/O2 反例在修改前均因调用参数数量错误失败。
- 设计：HIR 沿用已有 overload 与补参逻辑，参数复制 metadata 只保存复制源之后的默认表达式；MIR 在复制
  前依次求值，异常效果包含参数初始化期间的实际默认表达式。已完成参数仍需 cleanup，未完成的目标不可析构，
  函数体 catch 不捕获进入函数体之前的异常。
- 默认表达式保留定义域的全局绑定；值读取和引用取址优先使用已解析的全局声明。函数签名中的默认表达式
  纳入导入依赖遍历，隐式复制的默认表达式纳入全局存储收集；模块内联时按来源区分同名函数，外部 ABI
  命名保持既有规则。内联前缀随特化符号名称组合，而不把不同实例固定成同一符号。
- 局部、跨模块、同名遮蔽、引用地址、多缺省值顺序、异常清理及重推断已加入独立回归；跨模块原生 O0/O2
  检查了全局值和默认函数。模块身份、泛型、引用和 class 复制相关测试在隔离快照中 124 项及 100 个子测试通过；
  额外的默认值异常目标析构计数对照在 LLJIT O0/O2 通过；普通默认值在 TypeFlow 四种 gate 的 LLJIT O0 通过。
  新增回归 30 项通过，99 个有预期的 LLJIT 和原生示例均通过、另 21 项未核对；Ruff 和除 `lower.py` 外的修改文件 BasedPyright
  通过。`lower.py` 的 `_static_condition_bool` 缺少 override 警告可在 HEAD 原文件复现。
- 此批不代表普通调用默认值求值顺序、所有 callable/容器默认值所有权或递归 class 生命周期已闭合；完整
  unit 与 runtime gate 沿用此前的超时和 18 个 EH 基线失败记录，本批未声明其通过。

## 2026-12-07 hash runtime 状态事务

- 本次基线：历史 53 项逐项分类见 `.codex/plans/compiler-example-lifecycle-goal.md`；99 个有预期示例
  的 LLJIT 和原生基线均通过，18 个 class 生命周期相关示例重新编译均被 EH 边界拒绝。七组既有
  untracked 生命周期测试合计 24 失败、4 通过、3 子测试通过，保留原文件未修改。
- 根因：dict/set rehash 在 hash/equality 回调成功前替换原存储；删除时析构回调之前仍将槽标为活跃。
  新增原生故障注入在 O0/O2 的 hash、equality、remove 两种容器上修改前 12 失败、4 通过。
- 实现：候选存储由局部 RAII 持有，完整迁移后才提交；失败只释放候选缓冲，旧项继续持有原所有权。
  删除在用户析构前撤销活跃状态和长度，失败后不会由 free 再完整析构。没有变更 C ABI。
- 窄回归：16 项故障注入全通过，另有 ASan/UBSan 的 8 组组合通过；相关 cleanup 契约单元共
  33 通过、30 子测试通过。隔离快照容器集成 143 通过、9 子测试通过。Ruff、BasedPyright
  和 compileall 通过。用户回调的 Cy 异常边、复制前缀回滚、free 时异常与活动 unwind 仍未完成，
  runtime 测试不证明 Cy handler 已可捕获；未放宽 class/EH 安全限制。
- 原位重建已有 LLJIT 库的命令被权限检查拦截；改在全新临时目录构建 native 库并建立隔离源码快照，
  不覆盖工作区已有产物或改变子模块。最终快照中事务/容器测试 150 通过、7 子测试通过，99 项示例
  的 LLJIT 与 native 均通过。完整 unit 在 900 秒约 24% 超时，不能视为通过；runtime gate 的性能、
  inline registry、external lifecycle 通过，但仍因基线 18 个 EH 编译失败而整体失败。

## 2026-12-07 全项目代码阅读：第一批主干与边界核对

### 范围与进度

- 状态：`进行中`。目标是完整阅读项目代码；本批只完成主干入口与部分边界文件，不能据此标记全仓已读完。
- 基线分支为 `codex/goal-compiler-example-bugs`。开始时 Web 有 3 个已跟踪修改、编译器指南相关未跟踪文件，
  以及 7 个未跟踪的生命周期集成测试；这些文件均为用户工作，本批只读，不暂存、不修改。
- 主仓 `git ls-files --cached --others --exclude-standard` 去重后为 1,745 个条目，其中 1,744 个普通文件
  合计 27,718,230 字节，另一个条目为 `lljit` 子模块。该数量包含文档、资源、生成源和配置，不等于手写源码数量。
  `lljit` 子模块另有 75 个已跟踪条目，基线提交为 `d99515832317ccb6cdcde1ede29a4edc8df776b8`。
- 阅读顺序沿用本文 R0–R8：入口和一条可执行切片 → 前端与语义 → MIR/所有权/EH → codegen/provider
  → support/LLJIT → TypeFlow → Web、工具、测试和例子。目录清点、符号检索、测试通过均不计为文件全文阅读。
- 已完整阅读的导航资料：根 `AGENTS.md`、`README.md`、`architecture.md`、`compiler-pipeline.md`、
  `code-reading-order.md`、`unimplemented-requirements.md` 与 `examples/README.md`。本长期记录仅阅读了
  当时的 1–220、324–602 行，未把剩余历史记录算作已读。

### 已完整阅读的代码与配置

下列 62 个代码或配置文件均读取到文件末尾；不以 facade 已读代替其所有实现模块已读：

| 区域 | 文件 |
|---|---|
| CLI 与编译编排 | `cy`；`cyc/main.py`；`cyc/compiler.py`；`cyc/support.py` |
| 语法 | `cyc/grammar/lexer.py`；`cyc/grammar/definition/Cy.g4` |
| HIR 入口 | `cyc/hir/modules.py`；`cyc/hir/nodes.py`；`cyc/hir/module_nodes.py`；`cyc/hir/builder.py` |
| HIR 语义编排 | `cyc/hir/semantic_analysis/__init__.py`；`name_resolution.py`；`module_inference.py` |
| MIR | `cyc/mir/ir.py`；`cyc/mir/function_module_orchestration.py` |
| LLVM 编排 | `cyc/codegen/llvm_gen.py`；`cyc/codegen/module_orchestration.py`；`cyc/codegen/ir_backend_registry.py` |
| Grounding | `cyc/grounding/grounded.py`；`cyc/grounding/grounding_space.py`；`generate_basictype_ops.py` |
| 后端服务 | `cyc/optimization.py`；`cyc/jit_backend.py`；`cyc/lljit_loader.py` |
| TypeFlow | `typeflow/engine.py`；`typeflow/cy_bridge.py`；`typeflow/reporting.py`；`typeflow/engine_analysis.py`；`typeflow/engine_model.py` |
| 内建与最小例子 | `builtins/print.cy`；`examples/hello.cy` |
| Support | `support/basic_types.hpp`；`support/_print.cpp` |
| LLJIT 子模块，只读 | `lljit/src/lljit/__init__.py`；`lljit/src/lljit/facade.py`；`lljit/src/native/safe_entry_api.cpp`；`lljit/src/native/cy_support_runtime_api.cpp` |
| Web 启动与路由 | `web/package.json`；`web/vite.config.ts`；`web/src/main.ts`；`web/src/App.vue`；`web/src/router/index.ts` |
| Web API 与状态 | `web/src/api/learn.ts`；`profiler.ts`；`compilerGuide.ts`；`web/src/stores/learn.ts`；`profiler.ts`；`web/vite/api/plugin.ts`；`runner.ts`；`sourceSnippets.ts` |
| 工具 | `tools/verify_example_results.py`；`tools/compiler_runtime_optimization_gate.py` |
| 编排单测 | `tests/unit/test_compiler_report_scope.py`；`test_compiler_ir_backend_provider.py`；`test_optimization_native_backend.py` |
| 用户已有未跟踪测试，只读 | `tests/integration/test_boolean_short_circuit_temporary_integration.py`；`test_branch_fallthrough_lifetime_integration.py`；`test_class_owned_fields_integration.py`；`test_class_subscript_constructor_unwind_integration.py`；`test_dynamic_scope_cleanup_integration.py`；`test_exception_class_owned_fields_integration.py`；`test_loop_temporary_lifetime_integration.py` |

部分阅读：`cyc/hir/semantic_analysis/type_inference.py` 的 1–350 行；`cyc/mir/lower.py` 的 1–420、
2571–2818 行。其余部分与不在表中的源码仍待逐文件阅读。ANTLR 生成代码、primitive registry 生成结果、
Unicode 数据和 `support/support.ll` 也尚未全文阅读；本批只核对语法、registry 的权威来源和当前 runtime 入口。
未读取 `node_modules`、构建输出或缓存作为项目源码。

### 主干阅读笔记

1. `compile_file()` 的输出边界是优化和 residual check 之后的 LLVM IR；support 链接、执行与构建产物
   由 CLI 后续调度，不属于该函数。依赖准备入口使用独立编译图，先物化 ABI/export 再执行优化。
2. `load_semantic_hir()` 负责 CST/HIR、builtin/入口注入、签名预声明、import、名称绑定、可选 TypeFlow
   bootstrap、类型推导和常量求值。单态化由后置 pass 完成，随后再次名称绑定和类型推导，再附加 import 依赖。
3. HIR `nodes.py` 是分层节点的兼容 facade；读完该文件不代表已经读完 type/expression/statement/
   declaration 定义。TypeInferrer、MIR 和 codegen 的 session/orchestrator 也是继续下钻的索引，不能代替
   feature collaborator、host contract 及其实现。
4. primitive 操作由 generator/grounding metadata 定义 runtime 与 internal always-inline 两类目标。
   O0 可以保留 internal call；O1+ 的 checker 检查 call/invoke、非 internal 定义、缺少 alwaysinline 的
   internal 定义、declaration 和其它符号引用，不能仅以 IR 出现函数名判断失败。
5. 当前默认 producer 由 `ir_backend_registry.py` 选为 native，`native`、`cpp`、`c++` 共用缓存身份。
   LLVM codegen 仍显式接收 class/protocol declaration context，以生成 MIR 尚未完整承载的 layout 与 ABI 表。
6. `support.py` 当前要求 LLJIT 内建 native runtime symbols，并拒绝 `support/support.ll` 和 MCJIT
   fallback。adapter 还检查 runtime 源码列表与摘要；may-throw entry 通过 native catching wrapper 进入，
   LLJIT facade 维护 callable owner 与资源释放状态。`architecture.md` 和 `compiler-pipeline.md` 中仍有
   MCJIT、外部 clang/ld、旧异常 stub 的历史描述，本批不据此判断当前实现。
7. TypeFlow 的 bridge/reporting 文件也是 facade。已读分析入口通过 CFG 和环境/return/effect/escape
   结果汇总，再执行 policy 与 lowering validation；`off/audit/enforce/apply` 的编译入口作用不同，不能视为
   默认 HIR 类型系统的替代品，也不能把完整高阶推断标记为已完成。
8. Web 为 Vue/Pinia/Monaco 客户端及 Vite 开发期 API。运行入口把多文件写入隔离目录，再启动 `cy run`；
   Profiler 客户端消费阶段、事件、snapshot 与 artifact。源码指南的新 API 通过完整 commit 和限定行区间
   读取 Git 内容。本批只读用户未提交实现，尚未核对全部视图与组件。
9. 已读的 7 个未跟踪测试表达 class owned 字段复制/返回、分支和动态构造顺序、短路与循环临时值、
   原位替换失败状态等预期。它们本批没有执行，不能把测试存在等同于实现通过，也不从历史日志推断最新结果。

### 验证与剩余阅读

- Conda `cylang`：编排范围、provider cache identity 和原生优化路由的 3 个单测文件合计 `11 passed`。
- `conda run -n cylang python -m cyc.main run examples/hello.cy`：输出 `Hello, Cy!`，报告 `exit code: 0`。
- 未执行全量 unit/integration、runtime gate、原生 build、Web typecheck/build 或 LLJIT 子模块测试；未修改
  编译器、Web、测试实现或子模块状态。窄测试不证明未读专题或整个项目正确。
- 下一阅读批次先补齐 HIR 分层节点、builder feature、name resolution 与 type inference 协作者、
  const evaluation/monomorphization 及相关测试；再逐项覆盖 MIR cleanup/EH/容器、provider/native IR、
  runtime、TypeFlow domain/CFG/solver/adapter 和其余 Web/工具/测试/例子。

## 2026-12-06 TypeFlow 显式引用调用 bootstrap

- 基线 `4b7bb3370`。bootstrap 先识别泛型类型对象 metadata；其他调用先使用表达式的已解析
  类型，缺失时再使用已绑定声明的已解析类型或显式 `ref`/`cref` 类型对象。
- 保留无注解调用、字段访问和其他引用类型已有行为；禁止按字符串或变量名猜测。
- 冻结 v2 使用完整 LLJIT：ref/cref 与同名 callable 四 gate、O0/O2 和类型优先级共 19 项通过；
  TypeFlow 核心与 HIR adapter 2297 项、383 个子测试通过；相邻 ref/cref/vref 138 项通过。
  同名引用/callable 参数的 native apply O0/O2 均返回 42。未注解、字段和类型别名的 apply
  调用仍保留基线拒绝，不能作为全面引用调用修复。
- 已解析泛型类型对象的 metadata 优先于引用分类。声明与类型信息冲突的防御性测试覆盖
  缺失类型、ref 和 callable 类型；普通泛型源码 trace 中声明已清空，未证实该冲突由源码到达。
  类型对象与同名引用并存的真实程序在 off/audit/enforce 的 O0/O2 返回 42；泛型 apply
  的 `T()` 仍有基线拒绝。完整 LLJIT 的定向及泛型回归 27 项、2 个子测试通过。



## 2026-12-06 泛型共享合流声明特化隔离审查

- 基线 `5e8f71db`，完整 LLJIT；未修改主工作树或子模块。
- if/match 的显式泛型 variant 合流声明未进入特化遍历，语义期存储类型仍含未绑定的类型形参。
  有作用域的语法树遍历需要同时覆盖共享预声明、try/except/finally、模式类型和局部类型别名。
- 特化访问状态按单轮 session 隔离，复用源 binding 的下一轮创建新快照；同轮共享声明只替换一次，
  防止 `T→U` 再被误替换为 `int64`。缓存模板和词法形参身份需要随每轮验证。
- 复制 session 时同步复制当前映射对应的词法形参身份：外围泛型 `T=int64` 与局部类型别名 `T=str`
  的合流声明分别保持原始绑定。普通映射复用和节点重推断不会继承旧轮次 visited 状态。
- 单轮实参和词法 binding 通过 `Mapping` 与只读代理组合封装，现有普通 `dict` 输入仍受支持；
  构建泛型实参的阶段保留可变 dict，特化阶段仅消费只读映射。
- 单轮对特化遍历到的语法节点按身份缓存重写结果，覆盖 generic constructor 与 resolved_call 共享参数、
  调用展开临时和运行时关键字来源；图引用与防御性循环均保持。真实 `Box[U](seed)` 的解析 HIR
  确实共享参数，但已观察到的特化时刻尚未出现同一轮链式替换，不能把该源码当成运行时反例。
- 源码 `work[T,U](U(), 3)` 可产生模块 class `U` 与泛型参数 `U` 并存的类型映射；运行期同时
  使用两种 type pattern 的用例覆盖词法身份。TypeFlow apply 对该模板字段读取仍保留基线拒绝。
- 原型验证包括 JIT/native、多个类型实参和跨模块缓存；`variant[type[T],str]` 与 `raise T()` 在
  TypeFlow apply 仍有基线同样的未初始化/未知调用错误，不能声称其 apply 支持已完整。
- 相关仍未闭合边界：try/except 自身未注解共享声明的类型合流、普通 class 的分支所有权，以及
  finally 内多路径预分配槽的 baseline dominance 错误；不把本特化补丁当成上述问题的修复。
- 索引：`/private/tmp/cy-match-generic-alias.cy`、`/private/tmp/cy-match-generic-typeobject.cy`、
  `/private/tmp/cy-match-generic-raise.cy`、`/private/tmp/cy-match-finally-generic.cy`。

本文件是编译器 review、修改和例子程序工作的长期记录入口。相关路线、计划、笔记、问题、决策、
验证结果与例子索引统一维护在这里，避免散落在临时对话或仓库根目录。

专项审计：[`grammar-implementation-audit.md`](grammar-implementation-audit.md) 逐节核对语法设计的实现状态、
受控限制、ad-hoc 边界与验证证据。

语法单元模块化重构路线见
[`../plans/syntax-unit-modularization.md`](../plans/syntax-unit-modularization.md)。初始审计确认 HIR/codegen
存在循环 facade/fragment，MIR 依赖开放式 mixin 状态；先建立依赖门禁与 typed metadata/session，
再迁移各语法单元。重构保持语言行为、ABI、LLJIT 和现有诊断边界不变。

## 1. 当前状态

### 2026-12-05 实际使用示例验证：算法与设计模式第一批

为验证语言能否承载常见用户程序，新增了 `examples/algorithms/` 和 `examples/patterns/` 第一批示例，并逐文件通过 CLI + LLJIT 执行。通过的示例包括：

- `sieve.cy`：列表追加、下标读写、嵌套循环和布尔列表，返回 10。
- `knapsack.cy`：一维 0/1 背包动态规划，返回 7。
- `strategy.cy`：函数值作为 Strategy，返回 29。
- `adapter.cy`：class 包装另一个 class，返回 68。
- `state_machine.cy`：class 状态字段和状态转换，返回 1。

同批次保留了 4 个符合用户自然写法但暴露实现问题的最小例子：

- `algorithms/gcd.cy`：变量作除数的 `%` 组合在 LLJIT 执行时触发 Python 进程段错误；常量除数 `%` 可运行，说明问题位于编译器生成/执行路径而不是算法逻辑。
- `algorithms/binary_search.cy`：列表参数配合 `len`、循环和动态下标访问时，编译器报告 `Undefined generic class: xs`；同类简单列表参数可以工作。
- `algorithms/insertion_sort.cy`：列表下标写入的排序程序触发编译器 abort；只读下标和追加路径可以工作。
- `patterns/factory.cy`：两个不同 class 在互斥分支中分别绑定同名局部变量时，编译器错误报告 `Cannot assign Square to Circle`；这是分支类型合并问题，不应通过把示例改成不自然的变量名来掩盖。

这些失败例子没有修改编译器实现，也没有改写成绕开问题的示例；它们作为后续回归和 bug 报告入口保留。用户可见索引见 [`examples/README.md`](../../examples/README.md)。

### 2026-12-05 实际使用示例验证：递归、动态规划与动态派发第二批

第二批新增并验证：

- `factorial_recursive.cy`、`fibonacci_iterative.cy`：递归调用、循环和函数返回，分别返回 720、55。
- `prefix_sum.cy`、`coin_change.cy`：列表参数、列表返回、追加、动态下标读写和嵌套循环，分别返回 2468、2。
- `closure_factory.cy`：闭包捕获外层值并返回函数，返回 22。
- `template_method.cy`：继承、覆写和基类方法调用覆写方法，返回 28。
- `dynamic_dispatch.cy`：`@interface`、`vref` 构造和两个 concrete class 的运行期派发，返回 33。

第二批全部通过 `conda run -n cylang python -m cyc.main run <file>` 的编译、链接和 LLJIT 执行验证。

### 2026-12-05 实际使用示例验证：图算法与对象协作模式第三批

第三批新增并验证：

- `floyd_warshall.cy`：嵌套列表、三层循环和动态下标写入，返回 4。
- `builder.cy`：class 的可变字段、链式方法和 `self` 返回，返回 220。
- `null_object.cy`：`vref` interface 的 Null Object 实现，返回 195。

第三批全部通过编译、链接和 LLJIT 执行；其中 Floyd-Warshall 也验证了嵌套列表的动态读写路径。

### 2026-12-05 实际使用示例验证：BFS、Repository 与 Visitor 第四批

第四批验证结果：

- `patterns/visitor.cy` 通过，Visitor 接口、两个 concrete shape 和 `vref` 调度返回 25。
- `algorithms/graph_bfs.cy` 暴露与前面列表问题相近的诊断：使用名为 `queue` 的局部列表、`append` 和 `len` 的 BFS 被报告为 `Undefined generic class: queue`；保留为复现。
- `patterns/repository.cy` 在 `dict[str, int64]` 的 class 封装和动态 key 访问路径上被拒绝为 `unsupported zero-cost exception boundary (unsupported_body_or_dynamic_abi_boundary)`；保留为复现。

这些结果说明普通列表和静态 interface 路径已有可用子集，但容器变量名/控制流组合以及可抛出字典访问的异常 ABI 边界仍需单独修复和回归。

### 2026-12-05 实际使用示例验证：查找、频次统计与行为封装第五批

第五批新增并验证：

- `linear_search.cy`：列表参数、循环和动态下标读取，返回 2。
- `count_frequency.cy`：`dict[int64, int64]`、`in` 判断和动态 key 写入，返回 321；这条路径与 class 中的动态字典访问不同，当前可运行。
- `decorator.cy`：闭包包装函数值，返回 23。
- `memento.cy`：对象状态快照、修改和恢复，返回 4。

第五批全部通过编译、链接和 LLJIT 执行。

- 最近更新：2026-10-06
- 当前阶段：全仓手写 Python coding-standard strict 已绿；TypeFlow engine/context/summary/fixture payload 边界已收口；HIR declaration、MIR session 继续按职责闭包收口；unit/integration 与 ABI/LLJIT/native 组合门禁均已绿，剩余仅为兼容 mixin 职责名迁移
- 2026-10-06 全仓 BasedPyright 快照：`1082 files / 1043 generated-source errors / 4635 generated-source warnings`；过滤 ANTLR 与 Unicode 生成源后为 `0 errors / 0 warnings`。
- 最新 MIR protected-use 快照：`cyc/mir` 目录 `277 files / 0 errors / 0 warnings`；全仓手写 Python coding-standard strict `1010 modules / 0 findings`。剩余架构项仍属于 composition-root/session 解耦库存，未计为架构完成。
- 2026-10-06 PRE-013 unit gate closure：统一 `tests/unit` 通过 `4590 passed / 2151 subtests`；仅有既有 `PytestCollectionWarning`。ABI、LLJIT/native 与完整 MirLowerer session/collaborator 迁移仍待完成。
- 2026-10-06 control-flow match dispatch completion：补齐显式 control-flow orchestrator 的 match subject/case/pattern/binding
  wrappers，修复 integration 暴露的 2 个 match-in-exception 回归；相关精准回归 `641 passed / 49 subtests`，另 2 个用例单独通过，
  并新增 MRO/dispatch 结构断言。
- 2026-10-06 PRE-004 TypeInferrer call-inference responsibility closure：新增 `CallInferenceAnalyzer`/`CallInferenceHost`，将名称/模块调用解析、
  参数补全与 coercion、runtime keyword unpack、generic specialization 和函数实例状态从 `TypeInferrer` 的 `CallInferenceMixin` 直接 MRO
  移入显式 analyzer；root 仅保留 typed adapter，调用顺序、generic specialization、payload ownership、HIR ABI 与后续 MIR/LLVM 边界不变。
  目标 compileall、Ruff、BasedPyright `0/0/0`，feature ownership audit `0 findings`，调用/函数/泛型/作用域/class-assign 精准回归 `278 passed`。
- 2026-10-07 PRE-004 TypeInferrer call-expression responsibility closure：新增 `CallExpressionAnalyzer`/`CallExpressionHost`，将调用分派、
  参数展开、method/interface、constructor、generic class 与 destructor-boundary 从 `CallExpressionInferenceMixin` 的 root 直接 MRO 移入
  显式 analyzer；root 只保留 typed compatibility adapters。二元运算结果表同步归位 `ExpressionInferenceAnalyzer`，Protocol 消费的泛型
  class 默认参数与实例化保留窄转口。compileall、Ruff、BasedPyright `0/0/0`，feature ownership audit `0 findings`，结构门禁
  `12 passed / 42 subtests`，调用/泛型/作用域/class-assign/ref-model/vref 精准回归 `871 passed / 41 subtests`；closed-interface/vref ABI、
  payload ownership、destructor exception boundary 与 HIR/MIR/LLVM 边界不变。
- 2026-10-07 PRE-004 TypeInferrer protocol-inference responsibility closure：新增 `ProtocolInferenceAnalyzer`/`ProtocolInferenceHost`，将
  protocol 声明、associated type、class interface、runtime surface/default 与 sequence/iterator protocol 从 root 的直接
  `ProtocolInferenceMixin` MRO 移入显式 analyzer；root 仅保留 typed compatibility adapters。compileall、Ruff、BasedPyright
  `0/0/0`，feature ownership audit `0 findings`，结构门禁 `11 passed / 27 subtests`，调用/泛型/作用域/class-assign/ref-model/vref
  精准回归 `871 passed / 41 subtests`；protocol resolution、class-interface/vref ABI、associated-type specialization、payload ownership
  与 HIR/MIR/LLVM 边界不变。
- 2026-10-07 PRE-004 TypeInferrer expression-form responsibility closure：新增 `ExpressionFormAnalyzer`/`ExpressionFormHost`，将
  ref/cref/vref、attribute、subscript、array/tuple/variant 与 collection expression 推断从 `TypeInferrer` 的
  `ExpressionFormInferenceMixin` 直接 MRO 移入显式 analyzer；root 仅保留 typed adapter。目标 compileall、Ruff、BasedPyright `0/0/0`，
  feature ownership audit `0 findings`，ref-model/vref/class-assign 精准回归 `448 passed`，vref 全量回归 `207 passed / 4 subtests`。
  保持 closed-interface、variant boxing、payload ownership、HIR ABI 与后续 MIR/LLVM 边界不变。
- 2026-10-07 PRE-004 TypeInferrer expression-inference responsibility closure：新增 `ExpressionInferenceAnalyzer`/`ExpressionInferenceHost`，将
  name/literal、operator、reflection、slice 与 expression dispatch 从 `TypeInferrer` 的 `ExpressionInferenceMixin` 直接 MRO 移入显式
  analyzer；root 仅保留 typed adapter。目标 compileall、Ruff、BasedPyright `0/0/0`，feature ownership audit `0 findings`，ref-model 精准回归
  `274 passed`，vref 回归 `207 passed / 4 subtests`；保持 expression dispatch、operator semantics、definite-assignment、payload ownership、
  HIR ABI 与后续 MIR/LLVM 边界不变。
- 2026-10-07 PRE-004 TypeInferrer statement-inference responsibility closure：新增 `StatementInferenceAnalyzer`/`StatementInferenceHost`，将
  statement dispatch、return、assignment、delete 与 storage/cleanup 语义从 `TypeInferrer` 的 `StatementInferenceMixin` 直接 MRO 移入显式
  analyzer；root 仅保留 typed adapter。目标 compileall、Ruff、BasedPyright `0/0/0`，feature ownership audit `0 findings`，ref-model 精准回归
  `274 passed`，vref 回归 `207 passed / 4 subtests`；保持 return/assignment 顺序、storage ownership、cleanup、HIR ABI 与后续 MIR/LLVM 边界不变。
- 2026-10-06 integration recheck：容器、sequence iterator、exception 集合 `471 passed / 35 subtests`；静态门禁仍为
  coding-standard `1010/0`、dependency `0 SCC`、feature ownership `0 findings`，全量 unit 长测仍按未验证记录。
- 2026-10-06 native/LLJIT recheck：`lljit/tests` 通过 `242 passed`；runtime optimization gate 单独运行约 90 秒无进度输出后中止，
  不计为该 gate 通过。
- 2026-10-06 array iterator host contract batch：`cyc/mir/array_iterator_loops.py` 的 52 条 `reportPrivateUsage` 已按既有
  array-iterator host contract 逐处收口为带中文原因的行级 ignore；array iterator CFG、cleanup、callable metadata、ownership
  和 ABI 不变。compileall、Ruff、BasedPyright 目标检查通过，MIR dependency/EH 精准回归 `232 passed / 16 subtests`；手写源码
  过滤后的 warning 快照由 `1252` 降至 `1200`，仍未宣称完成 composition-root/session 迁移或全仓 `0 warnings`。
- 2026-10-06 assignment composition-root batch：`AssignmentLoweringMixin` 已从 `MirLowerer` 直接 MRO 移除；赋值编排、目标
  存储、覆盖析构和 tuple 解构由 `AssignmentLoweringOrchestrator` 通过显式 host view 持有，root 只保留窄 dispatch wrapper。
  assignment cleanup 顺序、callable-storage metadata、tuple destructure 和 MIR ABI 不变；compileall、Ruff、BasedPyright 目标
  检查通过，MIR dependency/EH 精准回归 `233 passed / 16 subtests`，手写源码过滤后的全仓快照保持 `0 errors / 1200 warnings`。
- 2026-10-06 MIR session ownership batch：`MirLoweringSession` 现在唯一拥有 collaborator bundle 和 internal-module execution
  snapshot；`MirLowerer` 只通过受控 property 暴露兼容视图，消除 root/session 双重所有权。目标 compileall、Ruff、
  BasedPyright `0 errors / 0 warnings`，MIR dependency/EH 精准回归保持 `233 passed / 16 subtests`，全仓手写源码过滤快照
  保持 `0 errors / 1200 warnings`；完整 feature-lowerer 迁移仍未宣称完成。
- 2026-10-06 collaborator alias ownership follow-up：root 上 17 个 orchestrator 兼容别名改为从 session-owned
  `MirLoweringCollaborators` 读取的只读派生属性，root 初始化不再持有可替换 alias。目标 compileall、Ruff、BasedPyright
  `0 errors / 0 warnings`，MIR dependency/EH 精准回归保持 `233 passed / 16 subtests`，全仓手写源码过滤快照保持
  `0 errors / 1200 warnings`。
- 2026-10-06 dict-view host contract batch：`cyc/mir/dict_views.py` 的 89 条 `reportPrivateUsage` 已按既有
  `_DictViewHost` 窄 contract 逐处收口为带中文原因的行级 ignore；没有改变 dict-view storage、index-loop CFG、membership/
  element projection、cleanup、callable metadata、ownership 或 MIR ABI。目标 compileall、Ruff、BasedPyright 均通过，MIR
  dependency/EH 精准回归保持 `233 passed / 16 subtests`；手写源码过滤后的 protected-use 快照由 `1200` 降至 `1111`，仍未
  宣称完成 MirLowerer feature-lowerer/session facade 或最终 PRE-013 长测。
- 2026-10-06 MIR session facade dedup batch：删除 `cyc/mir/lower.py` 中与 `MirLoweringSessionFacade` 重复的 9 组函数状态
  property，保留 session facade 作为唯一的函数状态读写入口；sequence-membership block 更新改用既有受控 setter。没有改变
  lowering MRO、cleanup/EH、payload ownership 或 MIR ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，MIR dependency/EH
  精准回归保持 `233 passed / 16 subtests`；该批次只消除重复状态入口，完整 feature-lowerer/session facade 迁移仍未关闭。
- 2026-10-06 MIR control-flow composition-root batch：`ControlFlowLoweringMixin` 已从 `MirLowerer` 直接继承链移除；控制流
  内部 helper 由 `ControlFlowLoweringOrchestrator` 通过窄 `MatchControlFlowHost` contract 调用，root 仅保留显式 dispatch wrapper。
  控制流 CFG、match narrowing、静态条件优化、loop cleanup 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，
  MIR dependency/EH/function/callable 精准回归为 `368 passed / 89 subtests`；完整 MirLowerer feature-lowerer/session facade
  迁移仍未关闭。
- 2026-10-06 feature ownership gate repair：`cyc.mir.lowering_collaborators` 已登记为 composition-root 装配模块；审计器对
  `if TYPE_CHECKING` 中仅用于静态 contract 的 root import 做显式豁免，仍禁止运行时 feature implementation 反向导入 facade。
  ownership 单测 `2 passed`，实际 audit `findings=[]`；不改变运行时 import 图或 lowering 行为。
- 2026-10-06 control-flow variant narrowing follow-up：补齐 `isinstance` narrowing 与 variant-subset binding 的显式
  orchestrator 转口，修复移除 `ControlFlowLoweringMixin` 后暴露的内部 helper 缺口。scope/overloader 与 source-inventory 回归
  `131 passed / 2 subtests`，目标 compileall、Ruff、BasedPyright `0/0/0`；不改变 narrowing、CFG 或 MIR ABI。
- 2026-10-06 all-scope coding-standard closure：`cyc/grammar/definition/CyLexerBase.py` 补齐 lexer adapter Protocol 的公共
  docstring、收窄一处长行并为 4 个 ANTLR 私有状态访问补充中文 contract 原因；全仓手写 Python `--scope all --strict`
  达到 `1010 modules / 0 findings`。生成 ANTLR parser、registry 与 Unicode 数据仍按 manifest 排除，lexer wrapper 本身不再
  有规范例外。
- 2026-10-06 type-helper static contract batch：`cyc/mir/type_helpers.py` 的 126 条 `reportPrivateUsage` 均对应既有
  `_TypeHelperHost` 窄 contract，已逐处添加中文原因的行级例外；没有改变类型规范化、variant/iterator 判定、grounding 查询
  或 MIR ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，MIR variant/EH/callable 精准回归 `368 passed / 31 subtests`；
  过滤生成代码后的 MIR protected-use 快照由 `1111` 降至 `985`。
- 2026-10-06 match-pattern class contract batch：`cyc/mir/match_pattern_class_conditions.py` 的 90 条 `reportPrivateUsage`
  均对应既有 match-pattern host contract，已逐处添加中文原因的行级例外；class pattern field address、narrowing、guard CFG
  和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准回归 `161 passed / 11 subtests`；
  过滤生成代码后的 MIR protected-use 快照由 `985` 降至 `895`。
- 2026-10-06 match-pattern literal/tuple contract batch：`cyc/mir/match_pattern_literal_and_tuple_conditions.py` 的 74 条
  `reportPrivateUsage` 均对应既有 match-pattern/tuple host contract，已逐处添加中文原因的行级例外；literal/tuple nested
  condition、narrowing、guard CFG 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准
  回归保持 `161 passed / 11 subtests`；过滤生成代码后的 MIR protected-use 快照由 `895` 降至 `821`。
- 2026-10-06 match-binding contract batch：`cyc/mir/match_binding_lowering.py` 的 66 条 `reportPrivateUsage` 均对应既有
  match-binding host contract，已逐处添加中文原因的行级例外；binding storage、variant subset、callable metadata、ownership
  和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准回归保持 `161 passed / 11 subtests`；
  过滤生成代码后的 MIR protected-use 快照由 `821` 降至 `755`。
- 2026-10-06 match-pattern binding contract batch：`cyc/mir/match_pattern_pattern_bindings.py` 的 60 条 `reportPrivateUsage`
  均对应既有 match-pattern binding host contract，已逐处添加中文原因的行级例外；binding storage、variant subset、ownership
  和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准回归保持 `161 passed / 11 subtests`；
  过滤生成代码后的 MIR protected-use 快照由 `755` 降至 `695`。
- 2026-10-06 iterator-loop contract batch：`cyc/mir/iterator_loops.py` 的 76 条 `reportPrivateUsage` 均对应既有
  `_IteratorLoopHost` 窄 contract，已逐处添加中文原因的行级例外；iterator dispatch、CFG、cleanup、callable metadata、
  ownership 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，function/EH/callable 精准回归 `352 passed /
  78 subtests`；过滤生成代码后的 MIR protected-use 快照由 `695` 降至 `619`。
- 2026-10-06 dict-view iterator contract batch：`cyc/mir/dict_view_iterator_loops.py` 的 71 条 `reportPrivateUsage` 均对应既有
  dict-view iterator host contract，已逐处添加中文原因的行级例外；dict.values/items iterator、enumerate、cleanup、callable
  metadata、ownership 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，lower/dependency/EH/callable 精准
  回归 `361 passed / 14 subtests`；过滤生成代码后的 MIR protected-use 快照由 `619` 降至 `548`。
- 2026-10-06 hash-iterator contract batch：`cyc/mir/hash_iterator_loops.py` 的 65 条 `reportPrivateUsage` 均对应既有
  `_HashIteratorLoopHost` 窄 contract，已逐处添加中文原因的行级例外；dict/set iterator dispatch、CFG、cleanup、callable
  metadata、ownership 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，lower/dependency/EH/callable 精准
  回归 `361 passed / 14 subtests`；过滤生成代码后的 MIR protected-use 快照由 `548` 降至 `483`。
- 2026-10-06 PRE-013 gate recheck：dependency audit `615 modules / 2370 edges / 0 SCC`、feature ownership audit `0 findings`
  均通过；全量 `tests/unit` 单进程运行约 5 分钟无任何进度输出后中止，不能计为全量 unit 通过。已通过的窄回归和已有正确
  Python 3.14 integration/ABI/LLJIT 证据继续保留，但本轮最终 PRE-013 全量证明仍未关闭。
- 2026-10-06 dict-view values contract batch：`cyc/mir/dict_view_values.py` 的 19 条 `reportPrivateUsage` 已按窄
  host contract 逐处收口为行级 ignore；compileall、Ruff、BasedPyright 目标检查通过，MIR dependency/EH 精准回归
  `158 passed / 11 subtests`。手写源码过滤后的 BasedPyright warning 快照由 `1593` 降至 `1574`，仍未宣称全仓
  `0 warnings` 或完成 composition-root/session 迁移。
- 2026-10-06 hash-loop contract batch：`cyc/mir/hash_loops.py` 的 21 条 `reportPrivateUsage` 已按 `_HashLoopHost`
  窄 contract 逐处收口；hash-backed dict/set 循环 CFG、target binding、loop cleanup 与 callable metadata 不变。
  compileall、Ruff、BasedPyright 目标检查通过，MIR dependency/EH 精准回归保持 `158 passed / 11 subtests`；手写源码
  过滤后的 warning 快照由 `1574` 降至 `1553`，剩余 protected-use 仍属于后续 composition-root/session 库存。
- 2026-10-06 assignment overwrite cleanup contract batch：`cyc/mir/assignment_overwrite_cleanup.py` 的 23 条
  `reportPrivateUsage` 已按 `AssignmentLoweringHost` 窄 contract 收口；覆盖写入前 variant/tuple/array/container/callable
  析构的指令、ownership metadata 和 cleanup 顺序不变。compileall、Ruff、BasedPyright 目标检查通过，assignment/cleanup/
  container 结构回归 `20 passed / 30 subtests`；手写源码过滤后的 warning 快照由 `1553` 降至 `1530`。
- 2026-10-06 lifetime array allocation contract batch：`cyc/mir/lifetime_array_allocations.py` 的 26 条
  `reportPrivateUsage` 已按 `LifetimeArrayAllocationHost` 窄 contract 收口；array/placement allocation、zero-cost default
  constructor、callable-storage metadata 和 element address 生成不变。目标 compileall、Ruff、BasedPyright 通过；MIR lower
  structure `15 passed / 11 subtests`、callable-storage `202 passed / 3 subtests`。手写源码过滤后的 warning 快照由 `1530`
  降至 `1504`；`test_codegen_eh.py` 长时间无输出后中止，仍未形成 codegen EH 全量证据。
- 2026-10-06 match variant subset contract batch：`cyc/mir/match_variant_subset.py` 的 27 条
  `reportPrivateUsage` 已按 `_MatchVariantSubsetHost` 窄 contract 收口；variant tag dispatch、subset unwrap/rebox、
  case/merge/trap CFG 和 ownership metadata 不变。compileall、Ruff、BasedPyright 目标检查通过，match-pattern/lower
  结构回归 `17 passed / 11 subtests`；手写源码过滤后的 warning 快照由 `1504` 降至 `1477`。
- 2026-10-06 cleanup ownership destructor contract batch：`cyc/mir/cleanup_owned_value_destructors.py` 的 31 条
  `reportPrivateUsage` 已按 `CleanupLoweringContext` 窄 contract 收口；container/callable/iterator/view/variant/array/tuple
  cleanup 指令、payload metadata、ownership 与 zero-cost cleanup 顺序不变。compileall、Ruff、BasedPyright 目标检查通过，
  cleanup/EH/container 回归 `158 passed / 30 subtests`；手写源码过滤后的 warning 快照由 `1477` 降至 `1446`。
- 2026-10-06 match subpattern condition contract batch：`cyc/mir/match_pattern_subpattern_conditions.py` 的 30 条
  `reportPrivateUsage` 已按 `MatchPatternLoweringContext` 窄 contract 收口；type/tuple/class/literal subpattern 分派、
  variant tag 条件、field/tuple address 和 pattern-binding CFG 不变。compileall、Ruff、BasedPyright 目标检查通过，
  match-pattern/lower/EH 回归 `160 passed / 11 subtests`；手写源码过滤后的 warning 快照由 `1446` 降至 `1416`。
- 2026-10-06 range loop contract batch：`cyc/mir/range_loops.py` 的 31 条 `reportPrivateUsage` 已按 `_RangeLoopHost`
  窄 contract 收口；range 常量处理、step-zero 诊断、loop CFG、scope、cleanup 和 loop metadata 不变。compileall、Ruff、
  BasedPyright 目标检查通过，scope/lower/EH 回归 `173 passed / 13 subtests`；手写源码过滤后的 warning 快照由 `1416`
  降至 `1385`。
- 2026-10-06 class destructor cleanup contract batch：`cyc/mir/cleanup_class_destructors.py` 的 33 条
  `reportPrivateUsage` 已按 `CleanupLoweringContext` 窄 contract 收口；class destructor call/invoke、zero-cost unwind、
  field cleanup effect、recursive type cleanup 和 class metadata 查询不变。compileall、Ruff、BasedPyright 目标检查通过，
  cleanup/EH/class ABI 回归 `197 passed / 12 subtests`；手写源码过滤后的 warning 快照由 `1385` 降至 `1352`。
- 2026-10-06 cleanup scope-stack contract batch：`cyc/mir/cleanup_scope_stack.py` 的 43 条 `reportPrivateUsage` 已按
  `CleanupLoweringContext` 窄 contract 收口；scope stack、cleanup range、loop-exit cleanup、owner-moved 判定、cleanup dispatch
  与 active range context 不变。compileall、Ruff、BasedPyright 目标检查通过，cleanup/EH/scope 回归 `165 passed / 14 subtests`；
  手写源码过滤后的 warning 快照由 `1352` 降至 `1309`。
- 2026-10-06 lifetime orchestration contract batch：`cyc/mir/lifetimes.py` 的 57 条 `reportPrivateUsage` 已按
  `LifetimeLoweringHost` 窄 contract 收口；del/new、array/object placement、zero-cost constructor cleanup、payload rethrow、
  constructor call 和 lifetime ownership/ABI 边界不变。compileall、Ruff、BasedPyright 目标检查通过，cleanup/EH/callable-storage
  回归 `352 passed / 15 subtests`；手写源码过滤后的 warning 快照由 `1309` 降至 `1252`。
- MIR exception lowering state 已迁入 `MirLoweringSession.exception`，由 `MirExceptionLoweringState` 单一拥有；`MirLoweringSessionFacade` 与独立 EH probe 保留显式 property 兼容入口，host `.pyi`/Protocol 不再重复声明可变字段。目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，MIR/EH 相关单测 `201 passed / 84 subtests`，exception integration `288 passed / 39 subtests`。本批次不改变 raise/catch/finally、zero-cost EH、payload ownership、cleanup 或 ABI；完整 MirLowerer collaborator 迁移和 PRE-013 全量门禁仍未完成。
- `cyc/mir/cleanup_scope_stack.py` 的 session-owned cleanup-range property 写回已限定为单行 contract ignore，`basedpyright cyc/mir` 的真实 error 清零（当前仅剩既有 warning 库存）；MIR EH 与 exception integration 继续保持全绿。
- `externalize_imported_dependencies` 已迁入 `MirLoweringSession`，`MirLowerer` 仅通过 property 读写；variant standalone probe 以独立 property 保留默认兼容值，避免 root 与 feature fragment 共享普通可变字段。目标 compileall、Ruff、BasedPyright `0/0/0`，MIR EH/variant/capability 回归 `153 passed / 17 subtests`。
- TypeFlow sequence setitem stop-prefix effect 已拆为显式 `_apply_protocol_setitem_stop_effects` 协作者，保持 `__setitem__`/`__getitem__` fallback、StopIteration 过滤、materialization site 与环境合并；目标 compileall、Ruff、BasedPyright 均通过，TypeFlow `2129 passed / 383 subtests`，compiler strict `613 modules / 0 findings`，提交 `405a6ef1`。本批次不改变 sequence assignment、protocol dispatch 或 TypeFlow effect 语义。
- TypeFlow sequence assignment 的 protocol set/get 写回循环已拆为 `_apply_protocol_setitem_effects`，facade 仅保留 top/ref 分支和显式协作者装配；保留 `__setitem__` 优先、`__getitem__` ref-return 回写、materialization site 与环境合并。目标 compileall、Ruff、BasedPyright 通过，协议 assignment 精准回归 `2 passed`，TypeFlow `2129 passed / 383 subtests`，提交 `8303c21a`。本批次不改变 assignment、summary 回写或 TypeFlow effect 语义。
- MIR list membership 已从 `MirLowerer` 的继承链移为显式 `lower_list_membership(host, ...)`，旧 mixin 仅作为兼容入口保留；目标 compileall、Ruff 与 compiler strict `613 modules / 0 findings` 通过，membership 精准回归 `1 passed`，提交 `89596d62`。本批次保持 list scan block/operand/terminator 顺序与 ABI；其余 lowering mixin 仍待迁移。
- MIR membership expression dispatch 已移为显式 `lower_membership_expr(host, ...)` 与 `lower_positive_membership_expr`，`MirLowerer` 只保留窄 wrapper；保持 not-in 反转和 sequence/array/list/tuple/dict-view/hash 分派顺序。目标 compileall、Ruff、BasedPyright 0/0、compiler strict `613 modules / 0 findings`、feature ownership `0 findings`，MIR membership 精准回归 `1 passed`，提交 `26a32e62`。
- TypeFlow `ReferenceAssignment._check_index_assignable` 已将单一 receiver 类型的 slice/sequence/dict/set/tuple 判定抽为 `_check_index_assignable_for_type`，保留协议 fallback、错误类型和判定顺序；目标 compileall、Ruff、BasedPyright 均通过，精准回归 `32 passed`，TypeFlow `2129 passed / 383 subtests`，提交 `2931d136`。本批次不改变 lvalue/index assignment 语义。
- TypeFlow aggregate builtin 的单 iterable `min/max` 分支已抽为 `_infer_single_iterable_min_max_call`，保留静态 entries、prefix/tail、key/default、orderability 和 empty iterable 错误边界；目标 compileall、Ruff、BasedPyright 均通过，精准回归 `3 passed / 12 subtests`，TypeFlow `2129 passed / 383 subtests`，提交 `a758d6f4`。本批次不改变 aggregate builtin 结果或诊断语义。
- TypeFlow callable StopIteration 的 union method dispatch 已抽为 `_user_method_layers_may_raise_stop_iteration`，保留 builtin fallback、readonly/iterable consumption、static/receiver method、interface receiver、narrowing 与 StopIteration 短路；目标 compileall、Ruff、BasedPyright 均通过，精准回归 `13 passed / 38 subtests`，TypeFlow `2129 passed / 383 subtests`，提交 `516b4668`。本批次不改变 method effect 或 StopIteration 语义。
- `support_artifacts.py` 已以 `_SupportFacade`、`_LinkerCapability` 和 `_LLJITArtifactModule` 明确 support/native artifact 边界，并将 ABI materialization 转口集中到单一 helper；目标 compileall、Ruff、BasedPyright 均为 0，build/backend/native artifact 窄回归 `57 passed`，提交 `3c0b7c62`。未改变 in-process linker、静态 archive、object emission 或 LLJIT/native ABI 行为。
- `support.py` 与 `support_runtime_policy.py` 已将 LLJIT linking/runtime-symbol 表及 Tier A/B/C policy payload 收窄为显式 Protocol/类型边界；目标 compileall、Ruff、BasedPyright 均为 0，support policy `24 passed / 8 subtests`、build emit `12 passed`，提交 `fd67cf2f`。全量 `cyc` warnings 由 `7,917` 降至 `7,889`；native symbol policy 与 LLJIT ABI 行为不变。
- `jit_backend.py` 与 `optimization.py` 已将 LLJIT facade、runtime metadata、EH probe 和优化诊断边界收窄为显式 Protocol/typed payload；目标 compileall、Ruff、BasedPyright 均为 0，JIT/optimization 回归 `47 passed / 5 subtests`，提交 `006a1da5`。全量 `cyc` warnings 由 `7,889` 降至 `7,870`，不改变 run/link/EH 或 optimization level 语义。
- `profile_snapshots.py` 已将 HIR/MIR 外部容器、snapshot 节点/边、JSON recursive mapping/sequence 和 artifact 写入返回值收窄为显式类型；目标 compileall、Ruff、BasedPyright 均为 0，异常 ABI 相关回归 `18 passed`，提交 `33f41330`。全量 `cyc` warnings 由 `7,870` 降至 `7,854`，不改变 snapshot schema 或内容语义。
- `profiler.py` 已为 Null/real profiler 的状态字段、兼容空操作参数和文件写入返回值补齐显式类型；目标 compileall、Ruff、BasedPyright 均为 0，build backend/build emit 回归 `36 passed`，提交 `558c072c`。全量 `cyc` warnings 由 `7,854` 降至 `7,819`，不改变 profiler JSON/schema 或输出目录语义。
- `dict_views.py` 已显式消费 loop cleanup 返回值并标明不参与存储布局的 view type 参数；目标 compileall、Ruff 通过，callable-storage/MIR EH 回归 `345 passed / 3 subtests`，提交 `467f2463`。该微批次不改变 dict view ownership、loop cleanup、callable metadata 或 MIR ABI。
- 最新静态收口快照（2026-10-04）：coding-standard `980 modules / 0 findings`；`basedpyright typeflow` 为 `0 errors / 0 warnings / 0 notes`，`cyc` 的生成 parser/registry 边界错误仍排除在人工债务外；全仓 warnings、三大 composition root 和最终 PRE-013 仍不宣称完成。
- 本轮完成 `callable_storage_verify_03.py` 与 `callable_storage_verify_01.py` 的显式 HIR/MIR/LLVM/state Protocol：分别覆盖 array cleanup、type-object constructor/static return、vref wrapper、callable thunk/union signature，以及 recursive literal、projected metadata、iterator cleanup、container layout 和 recording codegen。两批单文件 compileall、Ruff、BasedPyright 均为 0；callable-storage 精准门禁均为 `8 passed / 33 subtests`，提交分别为 `e63410db`、`f9ba5381`。
- 最近 MIR 低风险类型批次补齐 `cleanup_scope_stack.py`、`function_params.py` 与 `exception_constructor_cleanup.py` 的 active function/block 可空边界；保留运行时脱离上下文保护，目标 compileall、Ruff、BasedPyright 与异常 lowering/analysis 精准回归通过。全仓 `cyc` 快照仍为 `1,075 errors / 8,006 warnings`，其中生成 primitive/ANTLR 边界不计入人工债务，手写 warnings 仍未收口。
- codegen/HIR/MIR 的十个静态 host `.pyi` 已为 18 个继承能力补齐显式 `@override`；目标 BasedPyright `0 errors / 0 warnings`，结构回归 `39 passed / 79 subtests`。最新全量 `cyc` 快照为 `1,075 errors / 7,988 warnings`；该批次只收紧静态 contract，不改变运行时 MRO、分派或 ABI。
- MIR expression/membership/tuple lowering fragments 再补齐 9 个继承 override；目标 compileall、Ruff、BasedPyright 通过，相关结构回归 `34 passed / 79 subtests`。最新全量 `cyc` 快照为 `1,075 errors / 7,979 warnings`；该批次不改变 ownership、cleanup、zero-cost EH 或 ABI。
- MIR cleanup ownership、invoke、function declaration/module lifecycle 与 lifetime helpers 已将静态非空 host contract 和运行时 guard 对齐；目标 compileall、Ruff、BasedPyright 通过，异常/cleanup/function dependency 精准回归 `62 passed / 171 subtests`。最新全量 `cyc` 快照为 `1,075 errors / 7,965 warnings`。
- HIR class/function/loop/match/variable semantic fragments 已将 `_resolve_type` 与 resolved initializer 的可空返回边界显式化；目标 compileall、Ruff、BasedPyright 通过，声明/引用精准回归通过。最新全量 `cyc` 快照为 `1,075 errors / 7,957 warnings`。
- `target_info.py`、`lljit_loader.py`、`optimization.py` 与 `profile_snapshots.py` 已将动态 LLJIT、regex 和外部节点边界收窄为 Protocol/cast/object；目标 compileall、Ruff、BasedPyright 通过，target/loader/optimization/main 状态单测 `21 passed`。最新全量 `cyc` 快照为 `1,075 errors / 7,949 warnings`。
- TypeInferrer 类型别名解析已迁入 `TypeAliasInferenceAnalyzer`，由 `TypeInferenceSemanticSession` 持有；新增结构门禁确认 feature 模块不反向导入 composition root，HIR 引用/声明精准回归 `15 passed`。这只是 semantic analyzer 增量，不宣称完整 TypeInferrer session/collaborator 迁移。
- 模块 class/protocol/type-alias/grounding/assigned 收集已迁入 `ModuleBindingAnalyzer`，由 semantic session 与 module orchestrator 共享；结构/引用回归 `16 passed`，feature ownership audit `0 findings`，保留原 binding 收集顺序和 TypeInferrer 兼容入口。
- tuple 类型推断已迁入 `tuple_type_analyzer.py` 的 `TupleTypeInferenceAnalyzer`，由 `TypeInferenceSemanticSession` 持有；`TypeInferrer` 仅保留窄宿主 contract 与兼容委托入口，feature 模块不反向导入 composition root。compileall、Ruff、目标 BasedPyright 均为 0，HIR 结构/引用回归 `17 passed`，feature ownership audit `0 findings`，提交 `0cc6b2b9`。该批次不改变 tuple 同质性、variant fallback、HIR/MIR/LLVM 或 ABI；完整 TypeInferrer session/collaborator 迁移仍未完成。
- variant/union target 归一化已迁入 `variant_target_analyzer.py` 的 `VariantTargetAnalyzer`，由 `TypeInferenceSemanticSession` 持有；root 仅保留 `is_variant_target` 与 target normalization 的兼容委托入口，职责模块不反向导入 composition root。compileall、Ruff、目标 BasedPyright 均为 0，HIR 结构/引用回归 `18 passed`，feature ownership audit `0 findings`，提交 `88c6f3b3`。该批次保留 union→variant normalization 与 unresolved target 诊断，不改变 variant storage、HIR/MIR/LLVM 或 ABI；完整 Variant feature analyzer 与 TypeInferrer session/collaborator 迁移仍未完成。
- Variant target analyzer 进一步接管成员选择与递归 storage-context 转换；`TypeInferrer` 仅通过窄 `check_variant_member_assignable` 宿主能力提供赋值检查。目标 compileall、Ruff、BasedPyright 仍为 0，结构/引用回归 `18 passed`，variant integration 精准回归 `54 passed / 185 deselected`，feature ownership audit `0 findings`，提交 `1d6fc9ee`。保留 `ilist` fail-fast、容器递归顺序和 variant member 首个匹配规则，不改变 storage/coercion、HIR/MIR/LLVM 或 ABI。
- Variant storage/coercion 的 list/ilist/dict/set/tuple/array/ref/cref 递归与 child assignability 已进一步迁入 analyzer；root 只提供显式 expression、array-size、hashability 和 inference capability。目标 compileall、Ruff、BasedPyright 0/0，结构/ref + variant integration `57 passed / 200 deselected`，feature ownership audit `0 findings`，提交 `fff88656`。保留容器递归顺序、`ilist` 限制、数组省略尺寸补全和 child resolved-type 校验，不改变 HIR/MIR/LLVM 或 ABI。
- Variant boxing 与 selected ref/cref member coercion 已迁入 analyzer；root 仅提供完整 assignability、cref binding 和 expression inference capability。目标 compileall、Ruff、BasedPyright 0/0，结构/ref + variant integration `57 passed / 200 deselected`，feature ownership audit `0 findings`，提交 `f4015085`。保留 selected-index、variant constructor re-inference 和 expected reference type 顺序，不改变 variant ownership、HIR/MIR/LLVM 或 ABI。
- Variant feature 的实际调用路径已全部改由 `VariantTargetAnalyzer` 提供，`TypeInferrer` 不再继承 `VariantTypeSupportMixin`；旧 `variant.py` 仅保留兼容导出，不再进入 composition-root MRO。目标 compileall、Ruff、BasedPyright 0/0，结构/ref + variant integration `57 passed / 200 deselected`，feature ownership audit `0 findings`，提交 `a068ad9f`。这是一个完整 feature family 的 root 解耦批次，但 TypeInferrer 其余 feature analyzer 迁移仍未完成。
- Operator overload resolution、参数补全、class-constraint specialization 与 special-method 映射已迁入 session-owned `OperatorInferenceAnalyzer`；`TypeInferrer` 不再继承 `OperatorInferenceMixin`，直接 bases 从 21 降为 20。目标 compileall、Ruff、BasedPyright 0/0，结构与 operator integration 回归 `15 passed`，feature ownership audit `0 findings`，提交 `7a569987`。旧 `operator_calls.py` 仅保留兼容导出；operator metadata、默认参数和 specialization 顺序不变。
- tools 类型批次最新快照（2026-10-05）：`basedpyright tools` `128 modules / 0 errors / 0 warnings / 0 notes`；该结果覆盖动态 gate state、payload、reader 和 callable-storage verify fragments，不使用整文件 suppression。
- MIR catch-body fast-path 入口已将 loop/if/match/普通 statement 分派迁入 `_catch_nested_statement_supports`，入口由 94 行降至 52 行；隔离 context、分支证明合并、case 证明不外泄和 zero-cost EH 判定顺序保持不变。
- TypeFlow `engine_expression_dispatch.py::infer_expr` 已将 name/type-literal、构造调用、命名调用与 operator family 迁入显式 helper，入口由 187 行降至 156 行；callback contract、分派顺序和 ref/cref/effect 传播保持不变。
- TypeFlow `builtin_method_custom_effects.py::apply_named_custom_type_effects` 已按 static-method 与 receiver-method 拆分，入口降至 69 行；overload narrowing、summary materialization、stop-iteration 过滤和 method-layer short-circuit 保持不变。
- TypeFlow `engine_method_effects.py::_apply_positional_custom_method_effects` 已复用统一 custom-method effect dispatcher，入口由 155 行降至 27 行；无 kwargs 调用的参数/表达式切片、receiver args 和 fallback 顺序保持不变。
- 最近行为复核（2026-10-04）：完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`；initialization 精准回归 `37 passed / 3 subtests`，HIR adapter 回归 `168 passed`，fixture effect payload 精准回归 `158 passed / 54 subtests`，binding-facts 精准回归 `107 passed / 8 subtests`，lvalue-cleanup 精准回归 `197 passed`，summary-solver 精准回归 `169 passed / 54 subtests`，numeric-comparisons 精准回归 `71 passed / 8 subtests`，本轮 string/static-membership/static-container/map-filter/operator/dict-index/lazy-iterator/builtin-call/call-effect/iterable-consumption/iterator-unpack/sequence-assignment/aggregate-builtins/summary-delete/named-call/expected-predicate/pattern-values/method-values/type-object-builtins/method-effects/variant-type-values/assignment-expected/statement-transfer/container-constructors/builtin-call-effects/allocation-calls/method-surface/literals-and-patterns batches 未引入 TypeFlow 行为回归。
- 依赖/ownership 快照：`599 modules / 2,264 edges / 0 SCC / 0 forbidden stage edges`；feature ownership `0 findings`。MIR EH + exception integration 仍保持既有通过记录。
- 仍明确 deferred：TypeInferrer/MirLowerer/LLVMCodeGen 完整 session/collaborator 迁移、`cyc/` 全仓 BasedPyright warnings、特殊长函数、大模块实际拆分，以及最终 compiler/ABI/LLJIT/native 全量门禁；tools 本身已收口为 0/0。
- 总体目标：系统 review 并改进编译器代码，同时用可运行的 Cy 例子固化语言行为和关键边界。
- 工作原则：从宏观到微观、从整体到局部、从核心到周围；先确认行为契约，再判断实现问题；
  先做窄而完整的纵向追踪，再扩展 review 范围。

## 2. 维护约定

每次相关工作都按以下顺序更新本文件：

1. 在“当前工作项”登记目标、范围、入口文件和预期验证。
2. 开始修改前记录已阅读的设计文档、测试和调用方。
3. 在“Review 笔记”记录事实、控制流、数据流、不变量和仍待确认的问题。
4. 发现问题时分配稳定编号，并写入“问题与决策日志”；不要只在对话中保留结论。
5. 修改后记录提交、行为保持依据和验证结果。
6. 新增或修改例子时更新“例子程序索引”，说明它展示或回归保护的语言行为。
7. 工作项结束后填写结论和后续动作，再将路线中的状态同步更新。
8. Review 中发现缺失或过宽的 type hint、`Any` 传播、动态字段和未建模数据结构时，必须记录
   精确位置、类型信息丢失的起点、下游影响和建议的数据边界；不能只在对话中指出。能够由
   Pyright 准确推导的普通局部变量不机械登记，除非其推导已被上游 `Any` 污染。

记录只保留对后续工作有复用价值的信息。一次性的命令输出、完整日志和大段 IR 不直接粘贴进来；
应记录结论，并指向稳定的测试、文件或产物。

状态统一使用：

- `待开始`
- `进行中`
- `已完成`
- `阻塞`
- `暂缓`

问题严重性统一使用：

- `P0`：会造成数据破坏、错误代码生成或无法安全发布。
- `P1`：重要语义、ABI、生命周期或异常路径错误。
- `P2`：局部正确性、可维护性、诊断或测试缺口。
- `P3`：低风险清理、命名、文档或例子改进。

## 3. Review 总路线

Review 按编译流水线推进。跨阶段问题在最早拥有该语义的阶段修复，避免在下游 emitter 中添加补丁。

具体执行顺序：

1. 先画清外部入口、编译主线、阶段输入输出、错误边界和运行/构建分叉，不从大型局部实现开始。
2. 以一个最小可运行程序为纵向切片，从 CLI 一直追踪到 LLVM IR 与 LLJIT，确认真实控制流和数据流。
3. 再逐阶段进入语法、HIR 语义、MIR、LLVM codegen、运行时等局部，优先检查核心语义与 ABI 边界。
4. 最后检查缓存、Profiler、Web、工具脚本和文档等外围设施，避免外围问题遮蔽编译器主线。

| 阶段 | 范围 | Review 重点 | 状态 |
|---|---|---|---|
| R0 | 基线与入口 | CLI、模块加载、编译入口、缓存键、阶段编排 | 进行中 |
| R1 | 语法与 HIR 构建 | CST 映射、来源位置、声明预绑定、import 与初始化顺序 | 待开始 |
| R2 | HIR 语义分析 | 名称绑定、类型推导、overload、泛型、协议、常量求值 | 待开始 |
| R3 | MIR lowering | 控制流、存储身份、copy/destroy/assignment/return、cleanup | 待开始 |
| R4 | 异常与生命周期 | zero-cost EH、invoke、catch、finally、payload 与 unwind | 待开始 |
| R5 | LLVM codegen | provider metadata、opaque pointer、callable、容器、variant、vref | 待开始 |
| R6 | 运行时与 LLJIT | support C ABI、符号注册、JIT 生命周期、in-process build | 待开始 |
| R7 | TypeFlow | CFG、路径敏感事实、借用/别名、gate 与编译器适配 | 进行中 |
| R8 | 例子与文档 | 正向示例、错误诊断示例、边界回归示例 | 待开始 |

### 每阶段的固定检查

- 外部可观察行为、公共 API、ABI、CLI 和文件格式是否保持兼容。
- 语义是否在正确层次决议，是否有 MIR/codegen 重新猜测 HIR 语义。
- 状态、所有权、身份和生命周期是否由清晰的领域对象表达。
- copy、destroy、assignment、return、正常退出和异常 cleanup 是否成对闭合。
- 生成文件是否从权威来源更新。
- 测试是否验证稳定行为，而非完整 IR 文本、临时名称或排版。
- 是否能用一个最小 Cy 例子说明或回归保护本阶段的关键行为。

## 4. 当前工作项

| 字段 | 内容 |
|---|---|
| 编号 | CR-001 |
| 状态 | 进行中 |
| 目标 | 建立编译器主干的真实阶段图，Review 各阶段契约及编排边界 |
| 范围 | CLI 请求至 LLVM IR，再到 `run` / `build` 分叉；暂不深入单个语言特性的局部实现 |
| 入口文件 | `cyc/main.py`、`cyc/compiler.py`、`cyc/hir/modules.py`、`cyc/mir/lower.py`、`cyc/codegen/llvm_gen.py`、`cyc/support.py` |
| 已读资料 | `.codex/design/architecture.md`、`.codex/design/compiler-pipeline.md`、`.codex/design/code-reading-order.md`、入口源码及直接测试索引 |
| 预期验证 | 用 `examples/hello.cy` 对照 `ir` 与 `run` 路径；运行入口、模块加载和编译编排的窄测试 |
| 完成条件 | 记录阶段输入输出、所有权、不变量、缓存键、错误转换和运行/构建分叉；所有发现均有源码或测试证据 |

当前产物：

- [`compile-file-flow.md`](compile-file-flow.md)：`compile_file()` 主流程、错误出口、数据形态、不变量和
  后续 Review 分段。

### PRR-001：TypeFlow 真实职责闭包审计

| 字段 | 内容 |
|---|---|
| 状态 | 进行中 |
| 目标 | 为 PRE-008 建立基于 AST 的方法调用图和 Tarjan SCC 证据，避免按编号分片机械重构 |
| 范围 | `typeflow/_engine_*_part_*.py` 与 `typeflow/engine.py` 的实例方法及 `self` 调用 |
| 已读资料 | Python 编程规范、重构规范、TypeFlow engine composition root、domain 值对象与单元/gate 测试 |
| 预期验证 | 合成调用图单元测试、当前 TypeFlow inventory、Ruff、BasedPyright、compileall |
| 完成条件 | 稳定报告方法节点、调用边、非平凡 SCC、跨职责边与未解析 capability，并据此选择首个迁移闭包 |

当前 inventory：1,373 个 engine 方法、4,495 条静态 `self` 调用边、2,187 条跨职责边和 39 个非平凡
递归 SCC。另有 3 个同名 capability 无法唯一解析，分别位于 builtin sequence、summary binding effect
和 external summary 边界；迁移这些闭包前必须先建立显式 contract，不能按名字任取一个实现。

首个闭包迁移：7 个自由名称递归方法已从 bindings mixin 提取到 `typeflow.free_name_analysis`，递归只在
纯分析模块内部；Engine 仅通过 `free_names_in_statements()` 与 `bound_names_after_statement()` 的窄入口
消费结果。Engine inventory 降为 1,365 个方法、4,474 条边和 38 个递归 SCC；完整 TypeFlow 单元与 gate
回归为 2,148 passed / 383 subtests passed。

相邻 capture-ref 闭包迁移：3 个捕获引用递归方法及表达式/模式子节点遍历已提取到
`typeflow.capture_ref_analysis`。新模块只接收显式语句、捕获集、作用域集合和只读 `lookup_binding`
能力，不依赖 Engine facade 或完整 `TypeEnv`；空出的 `_engine_bindings_part_10.py` 已从 composition root
删除。累计 inventory 降为 1,360 个方法、4,465 条边和 36 个递归 SCC，跨职责边仍为 2,187。

match-pattern 查询闭包迁移：CFG builder 与 Engine bindings 中重复的“模式是否绑定名称”递归，以及
StopIteration 中的 literal 表达式遍历，已统一到 `typeflow.match_pattern_analysis`。CFG、binding 和
StopIteration 只消费两个无状态查询入口，旧 mixin capability 由结构测试禁止回流。累计 inventory
降为 1,358 个方法、4,459 条边和 34 个递归 SCC，跨职责边仍为 2,187。

lvalue 形状分析闭包迁移：根名称查询、潜在可寻址表达式判断，以及从既有 lvalue target 编码恢复
稳定 owner 表达式，已统一到 `typeflow.lvalue_analysis`。29 个 binding、expression、types、values、
builtins 与 summaries 调用点改用纯函数；target 编码、类型推导、引用和所有权状态均未改变。累计
inventory 降为 1,354 个方法、4,432 条边、2,169 条跨职责边和 31 个递归 SCC。

TypeKey 结构分析闭包迁移：命名 generic、callable generic 的树遍历、invariant container 路径传播和
storage sum 查询已统一到 `typeflow.type_key_analysis`。共享模块只遍历 `TypeKey`；callable generic
是否为叶节点仍由 Engine 的 class/interface registry predicate 决定，未把注册表语义下沉到共享层。
累计 inventory 降为 1,350 个方法、4,421 条边、2,168 条跨职责边和 27 个递归 SCC。

## 5. Review 笔记

### 2026-07-28：全项目阅读基线

编译主线为：

```text
源码
  → ANTLR CST
  → HIR
  → 名称绑定、类型推导、overload 与泛型决议
  → MIR
  → LLVM IR
  → LLJIT 执行或构建
```

已确认的长期架构边界：

- HIR 负责语言语义；MIR 与 codegen 消费 resolved metadata，不重新猜测前端决议。
- primitive 行为由 grounding registry 和生成器维护，优化后由 residual gate 检查。
- 异常主线是 zero-cost EH，legacy hidden-state 只能存在于明确记录的受控边界。
- 容器、class value、引用、variant 和 callable 的 ABI review 必须覆盖完整生命周期。
- native/provider 边界负责传播 opaque-pointer 所需 metadata。
- `cy run` 和 `cy build` 的正常路径保持进程内执行与链接，不引入外部工具 fallback。
- TypeFlow 是独立的流敏感分析与 gate，不替代 HIR 类型系统。

高风险 review 区域：

1. 泛型单态化后的二次名称绑定与类型推导。
2. MIR cleanup stack 与正常/异常控制流的汇合。
3. callable、容器元素和 class value 的复制与析构闭包。
4. catch payload 的借用、保留和跨作用域逃逸。
5. native provider 的 pointee、calling convention 和返回 ABI metadata。
6. JIT/build support symbol 与 bitcode/archive 的组合。

### 2026-07-30：R0 编排边界——重复常量求值与单态化语义修复

`load_semantic_hir()` 已在名称绑定和首轮类型推导后运行 `ConstEvaluator`。返回
`compile_file()` 后，到 `_run_post_inference_hir_passes()` 再次调用 `ConstEvaluator` 之前，
唯一操作是附加 TypeFlow report universe；表达式、声明、名称绑定和类型信息都没有变化。

第二次调用当前没有必要性证据：

- `Monomorphizer` 在它之后才运行，而且实现中不读取 `_const_value`，因此第二次求值不是
  单态化的前置条件。
- `ConstEvaluator` 对未变化 HIR 重新遍历同一批声明；模块级和局部 const 的初始化表达式
  与首轮完全相同。
- Git 历史显示 `_run_post_inference_hir_passes()` 中的求值先存在，后来
  `load_semantic_hir()` 新增首轮求值时没有删除旧调用，符合演化遗留特征。
- 跳过第二次调用后，`hello.cy`、overload、default、泛型约束示例，以及同时包含局部 const
  与泛型实例化的最小探针均生成逐字相同的 LLVM IR。

真正必要的语义修复发生在单态化之后。单态化依赖首轮已经解析的调用目标和参数类型来生成
具体函数实例；其中变参实例会改写函数体，并显式清除表达式的 `resolved_type` 和名称引用的
`resolved_def`。因此必须在单态化后重新运行 `NameResolver` 和 `TypeInferrer`，使新 HIR
恢复 MIR lowering 所需的名称与类型信息。

当前单态化不会生成全新的 const 语义：普通泛型实例深拷贝已经求值的模板，变参改写也没有
合法途径把运行时参数变成 const 初始化值。若未来单态化开始生成或实质改写 const 初始化表达式，
则应在“单态化 → 名称绑定 → 类型推导”之后追加常量求值，而不是保留当前位于单态化之前的重复调用。

### 2026-07-30：`load_semantic_hir()` 类型边界清单

`load_semantic_hir()` 的若干类型问题此前只被宽泛归入 CR-003 和 CR-005，没有形成可逐项核对的
函数级清单。现登记为 CR-007，并保留与原问题的关联：

| 位置 | 当前类型状态 | 影响 | 关联 |
|---|---|---|---|
| `load_semantic_hir(compiled: dict | None)` | `dict` 缺少 key/value 类型，而且实际混存 loading HIR、ready HIR、LLVM IR 等产物 | `compiled[cache_key]` 静态上不是可证明的 `HirModule`；缓存类型与生命周期状态均不可检查 | CR-003、CR-007 |
| `load_semantic_hir(profiler=None)` | 参数和局部 `profiler` 均退化为 `Any` | `stage()`、`event()`、`snapshot()` 的参数和返回协议不受检查，错误可沿整个函数传播 | CR-005、CR-007 |
| `_build_hir(..., profiler=None)` | 缺少返回类型，`profiler` 也无类型 | 调用处解包出的 `hir_module` 与 `builder` 失去静态契约，后续字段写入和 helper 调用无法获得完整检查 | CR-007 |
| `_resolve_imports(compiled: dict, profiler=None)` | 递归加载边界继续接收宽泛 cache 和 `Any` profiler | import 递归把同一类型缺口传播到整个模块图，而不只影响入口模块 | CR-003、CR-005、CR-007 |
| `BUILTINS_HIR: dict[str, list]` | value 只标到裸 `list`，builtin declaration 元素类型缺失 | `inject_builtins()` 中深拷贝和合并声明列表时无法验证元素契约 | CR-007 |
| `hir_module._source_path`、`_include_entry_declarations`、`_loading` | 构造后动态写入，未由 `HirModule` 或显式 metadata/cache entry 声明 | module identity 与 loading lifecycle 既缺类型又缺所有权模型；不能只靠补字段注解解决 | CR-003、CR-007 |

`abs_path`、`module_name`、`cache_key`、`runtime_name` 等局部值可以从有类型输入和标准库调用准确推导，
本身不要求机械添加显式注解。修复重点应放在函数边界和数据结构：typed compilation context/cache、
显式 module load state、完整 profiler protocol，以及 `_build_hir()` 的准确 tuple 返回类型。

### 2026-07-30：`_tag_module_origin()` 注释因果关系

原注释以“尚未进行 import 解析”解释“所有声明来源都是当前模块”，混淆了调用时机与 pass 目的。
`_tag_module_origin()` 的实际职责是在 builtin 和 imported declarations 进入模块前，主动固定当前
源文件声明的原始模块归属及顺序，使这些声明后续被导入、复制或作为依赖插入其他模块时仍能保留
provenance。已按这一数据流修正注释，不改变调用顺序或行为。

### 2026-07-28：`compile_file()` 算法流程基线

`compile_file()` 的职责终点是已优化并通过 residual check 的 LLVM IR 字符串，不包含 support linking、
LLJIT 执行或构建产物生成。主干阶段为：输入规范化与缓存查询 → semantic HIR →
post-inference HIR → 可选 TypeFlow gate → MIR lowering → LLVM codegen → 优化与 residual check →
写入 LLVM 缓存。详细流程及各阶段 Review 边界见 [`compile-file-flow.md`](compile-file-flow.md)。

### 2026-07-28：R0 编排边界——MIR lowering 配置

`externalize_imported_dependencies` 是一次 MIR lowering 期间不变的编译策略，决定 imported function、class、
module global 和 ABI symbol 是在当前模块中定义还是只生成外部声明。当前 `compile_file()` 在构造
`MirLowerer` 后直接写入未声明的私有字段 `_externalize_imported_dependencies`，多个 lowering mixin 再通过
`getattr(self, "_externalize_imported_dependencies", False)` 读取。

这不是单纯缺少字段 type hint，而是调用边界没有显式表达稳定配置：

- `MirLowerer()` 自身无法说明该策略，调用方可以漏设。
- `getattr(..., False)` 会把漏设静默解释为另一种链接行为。
- 编译编排层直接修改 lowerer 私有状态，破坏对象的构造不变量。
- 该字段与 `lower_module()` 内派生的 `_module_name` 不同：前者来自调用方配置，后者来自输入模块。

建议先以带类型的构造参数表达该策略，并在所有 consumer 中直接读取；当前只有一个外部 lowering 配置，
无需提前引入配置容器。若后续出现多项同生命周期策略，再提取不可变 `MirLoweringOptions`。

### 2026-07-28：R0 编排层动态状态与 metadata 审计

审计范围为 `cyc/compiler.py` 及其直接依赖的 HIR module metadata、模块缓存、profiler、MIR lowerer 和
IR backend provider 边界。

| 位置 | 当前做法 | 判断 | 建议边界 |
|---|---|---|---|
| `item.module_metadata.typeflow_report_modules` | 字段已在 `HirModuleMetadata` 中显式声明 | 类型定义正确，但数据归属不正确 | report universe 应由当前入口的可达 import 图或显式 TypeFlow 上下文产生，不应从整个共享 cache 收集并写回所有缓存模块 |
| `hir_module._typeflow_return_gate_result` | 运行时创建字段，仓库内没有读取方 | 无效的动态状态 | 若只用于 profiler，直接使用局部 `result`；若后续确需跨阶段消费，再加入显式 metadata |
| `compiled: dict` | 同一字典混存 loading HIR、ready HIR 和 LLVM IR | 类型和生命周期未建模 | 以 compilation context/cache 对象分开 HIR、LLVM 与 module loading state |
| `HirModule._source_path`、`_include_entry_declarations`、`_loading` | loader 在构造后动态写字段 | module identity 与 loader lifecycle 混入 HIR 节点 | 稳定 identity 放显式 metadata；`loading` 放 cache entry/load session |
| `_CompilerProfiler` 与 `profiler=None` | protocol 缺少实际调用的 `snapshot()`，多个入口退化为 `Any` | 类型契约不完整 | 建立共享完整 profiler protocol，所有编排入口使用同一显式类型 |
| class/protocol 与 provider 检测 | 使用 `hasattr()` / `getattr()` 绕开已有 HIR 类型和 provider protocol | 静态契约被主动弱化 | 对 HIR 使用 `isinstance()` 和准确返回类型；对 provider 使用声明的 `cache_key()` 契约 |

其中 `typeflow_report_modules` 有实际行为风险。`_attach_typeflow_report_modules()` 遍历混合 `compiled.values()`，
会把缓存中所有 `HirModule` 放进 report universe，而不是只收集入口模块可达的 imports。共享 cache 先后编译
不相关入口时，TypeFlow `audit` / `enforce` / `apply` 可能分析无关函数；同时把入口相关上下文写回共享模块，
后一次编译会覆盖前一次上下文。当前测试只覆盖单一入口及其 imports，未覆盖共享 cache 中的不相关入口。
最小构造验证中，cache 同时包含 `entry_a` 与不可达的 `unrelated_b` 时，入口的 report universe 实际得到
`["entry_a", "unrelated_b"]`。

建议修复顺序：

1. 先为 TypeFlow report universe 增加“不相关缓存模块不得进入分析”的回归测试，并修正上下文归属。
2. 再引入明确的 compilation context/cache，分离模块加载状态、HIR cache 与 LLVM cache。
3. 在该边界上修复 `MirLowerer` 构造配置和 HIR module identity 字段。
4. 最后收紧 profiler、HIR declaration 和 IR provider 的类型契约，删除无消费方的动态字段。

## 6. 问题与决策日志

| 编号 | 日期 | 严重性 | 区域 | 摘要 | 状态 | 决策或后续动作 |
|---|---|---|---|---|---|---|
| CR-000 | 2026-07-28 | P3 | 协作流程 | 缺少统一的编译器 review 与例子工作记录入口 | 已完成 | 建立本文件，并由根 `AGENTS.md` 强制导航 |
| CR-001 | 2026-07-28 | P2 | MIR 编排 | imported dependency externalization 通过未声明私有字段注入并静默兜底 | 已完成 | `MirLowerer(*, externalize_imported_dependencies=False)` 显式接收配置；编译主线与 EH helper 测试改走构造边界 |
| CR-002 | 2026-07-28 | P1 | TypeFlow 编排 | report universe 来自整个共享 cache 并写回共享 HIR，可能污染分析范围 | 已完成 | 改为沿入口 HIR 的 `resolved_import_modules` 闭包遍历；补充不可达缓存模块隔离回归 |
| CR-003 | 2026-07-28 | P2 | HIR/缓存 | 混合 `compiled` 字典和 HIR 动态字段承载 cache 类型与 module loading 生命周期 | 待处理 | 建模 compilation context、typed cache entry 与 module identity |
| CR-004 | 2026-07-28 | P2 | TypeFlow 编排 | `_typeflow_return_gate_result` 动态写入且没有消费方 | 已完成 | 删除无效 HIR 字段写入；若未来确需跨阶段消费，再加入显式 metadata |
| CR-005 | 2026-07-28 | P2 | 类型边界 | profiler protocol 不完整，HIR/provider 检测使用 `hasattr`/`getattr` 弱化既有类型契约 | 进行中 | provider cache identity 已收口为 `IRBackendCacheKeyProvider`；继续补全 profiler protocol，并清理剩余 HIR/provider 动态边界 |
| CR-006 | 2026-07-30 | P3 | HIR 编排 | `load_semantic_hir()` 后、单态化前重复运行未变化 HIR 的常量求值 | 已完成 | 删除 post-inference 重复求值；保留单态化后的名称绑定与类型推导，并增加只调用首轮 `ConstEvaluator` 的回归测试 |
| CR-007 | 2026-07-30 | P2 | HIR 模块加载 | `load_semantic_hir()` 及直接 helper 的类型边界不完整，宽泛 cache、untyped profiler 和无返回类型 helper 传播 `Any` | 待处理 | 按函数级清单收紧签名；结构性问题分别通过 typed cache/load state、module metadata 和共享 profiler protocol 解决 |
| CR-008 | 2026-07-30 | P3 | HIR provenance | `_tag_module_origin()` 注释把调用时机错误表述为 provenance 标记的因果依据 | 已完成 | 改为说明在外部声明进入前固定当前源码声明的原始归属，供后续 import、复制和依赖插入保留来源 |
| CR-009 | 2026-08-14 | P2 | TypeFlow 结构 | `TypeFlowEngine` 由 100+ 编号 mixin 组成，分片通过开放式 `self` 和 facade 转口共享依赖，F401/F821 无法作为普通 lint 安全删除 | 进行中 | 已完成首批真实递归闭包与 facade owner 收口；2026-09-27 恢复后续 session/capability 迁移，先按职责闭包批次推进 |

新增问题时使用下一个连续编号。若问题转化为代码修改，应在同一行补充对应测试和提交。

## 7. 修改与验证日志

| 日期 | 工作项 | 修改边界 | 行为保持依据 | 验证 | 提交 |
|---|---|---|---|---|---|
| 2026-07-28 | CR-000 | 仅协作文档 | 不修改编译器、运行时、语言或 ABI | `git diff --check`；导航目标存在；精确审阅暂存区 | 见创建本文件的 `docs(review)` 提交 |
| 2026-07-30 | CR-001 | `cyc/compiler.py` 主线/helper 与 `load_semantic_hir()` 的中文阅读注释 | 仅修改 docstring 和注释，不改变语句、调用顺序或数据流 | `compileall`；`git diff --check`；`unittest` 6 项通过（环境未安装 `pytest`） | 未提交 |
| 2026-07-30 | CR-006 | 复核重复常量求值并修正单态化阶段注释 | 只修改注释、docstring 和 review 记录；重复调用仍保留 | 常量求值与单态化 `unittest` 8 项通过；5 个探针跳过第二次求值后 LLVM IR 逐字相同；`compileall` 与 `git diff --check` 通过 | 未提交 |
| 2026-07-30 | CR-008 | 修正 `_tag_module_origin()` 的中文注释 | 仅修改注释与 review 记录 | `git diff --check` | 未提交 |
| 2026-08-14 | CR-009 free-name 闭包 | 将 7 个递归自由名称方法迁为独立纯分析模块，Engine 只消费窄函数入口 | 输出集合、顺序绑定、global/nonlocal 与嵌套闭包遮蔽均由精准测试固定 | Ruff；BasedPyright 0/0；compileall；完整 TypeFlow 2,148 passed / 383 subtests passed | `6034b9e7` |
| 2026-08-14 | CR-009 capture-ref 闭包 | 将 3 个捕获引用递归方法及遍历 helper 迁为独立纯分析模块，删除一个编号 mixin | 保留 ref 目标、local/global、嵌套参数遮蔽语义；Engine 调用仍使用同一 `TypeEnv.lookup` | Ruff；BasedPyright 0/0；compileall；8 个精准/结构测试；完整 TypeFlow 2,148 passed / 383 subtests passed | `02481520` |
| 2026-08-14 | CR-009 match-pattern 查询闭包 | 统一 CFG、binding、StopIteration 的模式绑定和 literal 表达式遍历 | 保留深度优先遍历顺序与嵌套 element/field 语义；结构测试禁止旧 capability 回流 | Ruff；BasedPyright 0/0；compileall；5 个精准/结构测试；完整 TypeFlow 2,148 passed / 383 subtests passed | `777eb684` |
| 2026-08-14 | CR-009 lvalue 形状闭包 | 将 4 个左值语法/target 查询 helper 迁为纯分析模块，替换 29 个跨 owner 调用点 | 保留既有 target tuple 编码与恢复结果；不改类型、引用、placement 或 ownership 状态 | Ruff；BasedPyright 0/0；compileall；5 个精准/结构测试；完整 TypeFlow 2,148 passed / 383 subtests passed | `6868591e` |
| 2026-08-14 | CR-009 TypeKey 结构闭包 | 将 4 个类型树递归 capability 迁为纯分析模块，consumer 显式传入 registry leaf predicate | 保留命名 type param、callable registry、invariant variance 和 storage sum 判定语义 | Ruff；BasedPyright 0/0；compileall；6 个精准/结构测试；完整 TypeFlow 2,148 passed / 383 subtests passed | `3afed828` |
| 2026-08-14 | PRE-008 destructor gate 闭包 | 8 个 destructor workspace 改为显式依赖延迟 compiler/probe contract，删除 facade 对 compiler 入口和异常类型的动态注入；补齐 `compile_file()` cache/profiler 类型边界 | Cy 探针、允许/拒绝诊断和 zero-cost LLVM IR 断言不变；仅收窄预期基础设施失败，编程错误继续上浮 | 生产目标 Ruff；probe contract BasedPyright 0/0；compileall；2 个精准测试、8 个结构子测试 | 待提交 |
| 2026-08-14 | PRE-008 callable gate 闭包 | callable prepare/workspace/verify 显式依赖 source/compiler/probe contract；局部化 23 个覆盖共享 state 的循环变量，清除 family 的 F821/BLE001/B020 | 保留全部 callable storage metadata、ref/cref/container/variant/vref、copy/cleanup 和 LLVM fixture 断言；完整 callable guard 结果不变 | family Ruff；probe contract BasedPyright 0/0；compileall；完整 callable guard；AST 结构门禁 | 待提交 |
| 2026-08-14 | PRE-008 gate facade 收口 | external lifecycle prepare 显式导入 source/compiler/provider/LLVM contract；step loader 改为普通 import，删除向每个 step 复制 facade globals 的服务定位器行为 | 保留测试专用 typed-pointer backend、公开 facade 转口和三个 guard 的编译/执行语义 | gate family Ruff；probe contract BasedPyright 0/0；compileall；callable/destructor/external 三个完整 guard；3 个结构测试、54 个子测试 | 待提交 |
| 2026-08-14 | PRE-011 primitive gate 异常边界 | primitive support 聚合与 operator/conversion 探针统一依赖 `compiler_gate_probe_errors()`，不再把编程错误转换为 fail-closed 结果 | 保留 CompileError、I/O、运行时、值错误和子进程失败的既有摘要结构；`TypeError`、`AttributeError`、`KeyError` 继续上浮 | 生产目标 Ruff；compileall；3 个精准测试、2 个结构子测试；模块既有 BasedPyright 基线为 8 errors / 58 warnings，留待 PRE-002 职责建模 | 待提交 |
| 2026-08-14 | PRE-011 特殊异常边界 | LLJIT 状态探针只转换导入、I/O、运行时和参数值失败；highlight CLI、exception 批量审计和 TypeFlow worker 对必须保持可解析输出的宽边界增加最小行级说明 | capability 不可用仍生成原有 machine-readable 状态；任意单文件/子进程失败仍进入摘要而不中断批处理 | 全仓手写 `BLE001=0`；compileall；highlight/LLJIT 60 passed；exception CLI 2 passed | 待提交 |
| 2026-08-14 | PRE-008 LLJIT audit/status 闭包 | audit facade 不再向 scanner/status/CLI 动态复制 globals；status 与 CLI 显式导入 scanner、inventory、producer plan/scanning、surface contract，并以 callable 参数保留唯一测试 patch seam | 保留历史公开转口、migration JSON/CLI 输出和 capability blocker 语义；不改变 native IR/LLJIT 边界 | family Ruff F821/F401/I001；BasedPyright 0 errors / 157 warnings（argparse/既有类型债务留 PRE-002）；compileall；60 passed、2 结构子测试 | 待提交 |
| 2026-08-14 | PRE-008 compiler gate schema/CLI 闭包 | schema runtime 删除向 validator 动态复制 globals；每个 schema 显式依赖纯校验 helper、policy 与异常/primitive contract；CLI 显式依赖 policy 并延迟导入 facade runner | 保留全部 summary JSON 校验、CLI 参数和 facade 公开转口；schema 错误仍使成功命令 fail closed | tools F821 清零；family Ruff；compileall；8 passed / 654 subtests；schema payload 既有 BasedPyright 11 errors / 189 warnings留 PRE-002 | 待提交 |
| 2026-08-14 | PRE-008 TypeFlow domain/result-join 批次 | 数据模型分片使用 `TYPE_CHECKING` 自类型依赖；返回点/逃逸点合并迁入 `typeflow.engine_result_join`，控制流与 refinement consumer 直接依赖公开函数 | 保留 TypeFlow join/widening 语义、payload/context 所有权与既有 facade 私有方法契约；未改生成代码或 LLJIT/native IR | `ruff` 精准检查、compileall；`tests/unit/test_typeflow.py -k 'return_site or escape_site or abstract_value or type_env'`：6 passed；提交 `156ea78b` | 已提交 |
| 2026-08-14 | PRE-001 facade import 清理 | 删除 main/profiler/TypeFlow/tools 的陈旧转口和同名 alias；support 的构建编排依赖收敛为明确 `__all__` contract；测试改从真实 owner 导入私有 helper | 保留 CLI、profiling、support build patch seam 与 TypeFlow gate 公共入口；未改变运行时注册顺序 | 修改范围 Ruff 0；compileall；main/build/typeflow gate 40 passed；全仓手写 Ruff 由 515 降至 455；提交 `c955a8f1` | 已提交 |
| 2026-08-14 | PRE-006 HIR 只读边界 | 删除 MIR 对输入 match subject、catch declaration 和 expression storage hint 的语义字段写回；catch binding 类型由 `ExceptionLoweringState` 持有；新增精确合成节点 allowlist 门禁 | 保留 match lowering、zero-cost catch payload/object field、rethrow 与 callable signature 推导；剩余 9 处写入仅初始化新建临时 HIR 节点 | family Ruff/compileall；exception/match 298 passed、62 subtests；结构 gate 2 passed；提交 `fd80b044` | 已提交 |
| 2026-08-14 | PRE-008 TypeFlow fixture/cy_bridge facade | fixture 与 bridge 分片改为直接依赖 owner 模块；`FixtureOutcome` 迁入中性 model，cy bridge 保留公开结果/error contract | 不改变 fixture API、TypeFlow bootstrap、return gate 或 Cy HIR 类型转换行为 | Ruff/compileall；精准测试 16 passed、204 subtests；提交 `bc6e7e2`、`421efed6` | 已提交 |
| 2026-08-14 | PRE-008 TypeFlow facade owner migration | CFG、domain value、reporting、incremental、Cy HIR adapter 及 engine 全部分片改为直接依赖 owner；`BlockResult`/`EffectContext` 成为明确 contract，engine marker 迁入 `engine_constants` | `_engine_model` 不再承载外部类型/常量转口；公开 TypeFlow/Cy HIR API 与运行时行为保持不变 | 全手写 Ruff 0；compileall；BasedPyright engine model/constants 0/0；TypeFlow 2,349 passed、587 subtests；提交 `772da9f3` | 已提交 |
| 2026-08-14 | PRE-004 TypeInferrer 类型别名职责闭包 | 将类/协议/类型别名绑定收集、`ilist` 递归检查和类型别名解析迁入 `semantic_analysis/type_alias_inference.py`；`TypeInferrer` 仅保留显式参数装配包装，`HirTypeAlias.resolved_type` 改为声明式字段 | 类型别名存储上下文、构造器模板元数据、循环解析检查和错误类型保持不变；不改变 HIR/MIR、EH、ABI 或 LLJIT 边界 | Ruff；新模块 BasedPyright 0/0；compileall；alias integration 46 passed；`test_ref_types` 9 passed；scope integration 239 passed；提交 `70168203`、`9319fd1e` | 已提交 |
| 2026-08-14 | PRE-005 下层 HIR 语义实现依赖收口 | 全量 AST 门禁确认 MIR/codegen 不再导入 `cyc.hir.semantic_analysis.*`；两个既有穿透点均已改用 HIR 公共 owner | 只核对 import 边界并更新审计状态，不改变 lowering、codegen、ABI 或运行时行为 | `audit_feature_dependencies.py --json` 0 findings；feature/compiler dependency unit 9 passed；compiler dependency 514 个手写模块 / 1,896 条边 / SCC 0 | 已完成 |
| 2026-08-14 | PRE-003 统一源码清单与规范门禁基础设施 | generated-source manifest 统一 ANTLR、primitive registry、Unicode table 的排除边界；coding/dependency/feature/adhoc audit 复用共享 inventory；baseline 路径迁移精确对齐 | 审计边界和报告方式收敛，不改变产品行为、ABI、zero-cost EH、payload ownership 或 LLJIT/native IR | Ruff；相关 BasedPyright 0/0；compileall；30 个审计单元测试；feature/dependency JSON gate 通过；全仓 strict 暴露 860 模块/5,605 findings | 已完成基础设施，债务未完成 |
| 2026-08-14 | CR-002 report scope 收口 | `cyc/compiler.py` 不再把共享 `compiled` cache 当作 TypeFlow 依赖图；report modules 仅沿入口已解析 import 闭包收集，并保持入口优先与 identity 去重 | 不改变 HIR/MIR/LLVM 产物；只排除不可达模块，避免跨入口共享 cache 污染分析上下文 | Ruff；compileall；`tests/unit/test_compiler_report_scope.py` 1 passed；BasedPyright 仅报告 compiler composition root 既有 4 errors/46 warnings | `e1661ee0` |
| 2026-08-14 | CR-001 MIR 配置边界 | `MirLowerer` 接收 typed keyword configuration；删除 `cyc/compiler.py` 对 `_externalize_imported_dependencies` 的跨对象私有写入，EH helper fixture 改用公开构造边界并补齐最小组合状态 | 默认 false 与 split-object true 路径保持一致；不改变 MIR/LLVM ABI 或 zero-cost EH | Ruff；compileall；compiler/provider 6 passed；EH/capability 精准 11 passed；完整 `tests/unit/test_mir_eh.py` 143 passed | `09c4b280` |
| 2026-08-14 | PRE-004 codegen 声明上下文闭包 | 新增 `CodegenDeclarationContext`，由 `LLVMCodeGen` 构造函数接收 class/protocol 声明；compiler 中的 HIR 筛选改为准确 `isinstance`，旧 setter 保留兼容 | 只迁移 HIR 声明索引输入，不改变 IR factory、MIR/LLVM ABI、EH 或生成顺序；现有 setter 调用仍同步兼容字段 | compiler scope 515 模块/0 findings；依赖 515 modules/1,898 edges/SCC 0；Ruff；compileall；codegen/compiler 精准 220 tests、19 subtests | `c2a57782` |
| 2026-08-14 | CR-005 provider cache-key contract | 新增 `IRBackendCacheKeyProvider` runtime-checkable Protocol；`compile_file()` 通过显式 contract 获取稳定 provider cache key，保留不完整测试 doubles 的 identity fallback | 不改变完整 provider 的 cache key；未实现完整 provider contract 的旧测试对象仍按类型+identity 隔离，不扩大 ABI 或 native boundary | Ruff；compileall；provider/compiler 46 passed | `842acf81` |
| 2026-08-14 | CR-006 post-inference const evaluation | 删除 `load_semantic_hir()` 已完成后的重复 `ConstEvaluator` 遍历；单态化后仍执行 NameResolver/TypeInferrer 恢复新 HIR 语义 | 不改变常量值、单态化实例或 MIR 输入；只移除无语义增量的重复遍历 | `compileall`；compiler Ruff；post-inference 精准回归 1 passed | 当前批次 |
| 2026-08-14 | PRE-004 MIR host contract 校正 | `.pyi` 宿主契约声明真实 exception state、可空 current block/function，并让异常 host 复用 function host 的共享能力边界 | 仅修正静态 contract；MIR lowering、zero-cost EH 和运行时状态初始化不变 | `ruff`；`compileall`；`test_mir_eh` 143 passed；compiler BasedPyright 的剩余错误仍是 mixin 方法签名冲突，未以 suppression 掩盖 | 当前批次 |
| 2026-08-15 | PRE-004 codegen host-view 收尾 | LLVMCodeGen dispatcher 对 vref/table、memory、container cleanup、variant、call 使用显式 feature host view；host runtime MRO 保留为空壳，静态 contract 不再回注完整 facade | 只改变静态消费边界；zero-cost EH、payload ownership、MIR/LLVM ABI 和 LLJIT/native IR 生成路径保持不变 | 三个 composition root BasedPyright 0/0；`cyc` compileall；修改范围 Ruff；结构门禁 60 passed / 128 subtests；EH/container/vref/callable integration 631 passed / 74 subtests；`ExceptionAbi` 18 passed | 当前工作树 |
| 2026-08-15 | PRE-001 compiler 规范余项收口 | 将 compiler scope 余下超长签名/调用换行，动态 `_current_func` 访问改为显式字段与缺失上下文处理；移除同批次未使用导入，并让 residual audit 区分 Protocol `...` 契约声明与真实实现 | 仅改变静态可读性、契约表达和审计判定；未改变 MIR lowering、zero-cost EH、payload ownership、MIR/LLVM ABI 或 LLJIT/native IR | coding-standard strict 516 modules / 0 findings；`cyc` compileall；修改范围 Ruff；三个 composition root BasedPyright 0/0；`test_exception_abi_residual_audit` 47 passed；相关结构回归 26 tests / 73 subtests | 当前工作树 |
| 2026-08-15 | PRE-010 list index loop 职责闭包 | 将 `_lower_list_index_loop` 拆为状态准备、prologue、condition、body、step 和 callable metadata helper；静态 host contract 只在类型检查生效，运行时不改变 MRO | 保留 target binding restore、cleanup loop、list callable metadata 与 enumerate(index,value) 语义；不改变 MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR | 模块 compileall；Ruff；BasedPyright 0 errors；list/enumerate 精准 integration 2 passed；`test_exception_abi_residual_audit` 47 passed | 当前工作树 |
| 2026-08-15 | PRE-010 exception try-shape context 职责闭包 | 将 `_try_supports_zero_cost_fast_path` 的 special-form 判定与 callable context 初始化抽为命名 helper；body/catch 扫描暂保留在主编排方法，避免在本批次复制 payload/cleanup 状态 | 保留 try/except/finally 判定顺序、payload narrowing、callable ownership 与 zero-cost EH 语义；不改变 MIR/LLVM ABI 或 LLJIT/native IR 边界 | 模块 compileall；Ruff；BasedPyright 0 errors / 0 warnings；`test_mir_eh.py` 143 passed；exception integration 282 passed / 35 subtests | 当前工作树 |
| 2026-09-28 | PRE-010 catch-clause职责增量 | 将 catch clause binding、payload view 与 catch-body cleanup 判定抽为 `_catch_clauses_support_zero_cost_fast_path`，由 `TryCallableContext` 显式传递状态 | 保留 catch 顺序、payload ownership、cleanup 与 zero-cost EH 行为；nested body 扫描仍未拆完 | compileall；Ruff；BasedPyright 0 errors；MIR EH + exception integration 425 passed / 35 subtests | 批次完成；PRE-010 仍未整体完成 |
| 2026-09-28 | PRE-004 TypeInferrer session 初始化增量 | 将推断状态重置和模块级 binding 准备抽为显式 session helper，根入口只保留阶段编排 | 保留声明遍历顺序、类型别名解析、mixin 递归推断与 HIR 输出；未改变语义/ABI | compileall；Ruff；BasedPyright 0 errors；语义单测/集成 243 passed / 13 subtests | 批次完成；完整 semantic session 仍未完成 |
| 2026-09-28 | PRE-001 lexer base contract 增量 | 为手写 `CyLexerBase` 补齐模块/公共方法文档与返回标注；将 token/indent/opened 初始化和 OSError fallback 改为显式边界 | 保留 ANTLR lexer token 队列、缩进和括号状态行为；不修改生成 `cyc/grammar/antlr/` | compileall；Ruff；`test_highlight.py` 1 passed；全量 findings 1,004 → 976 | 批次完成 |
| 2026-09-28 | PRE-011 capability/AST optional-access 增量 | LLJIT capability、profile snapshot 可选字段与 highlight parser context 改为显式 try/Protocol 分支，清零动态 `hasattr` | 保留旧 capability 缺失 fallback、snapshot 字段兼容和 parser highlighting 行为；highlight parser-stub 类型债务仍存在 | Ruff；compileall；JIT 58 passed / 40 subtests；profile/highlight 5 passed；全量 findings 976 → 964 | 批次完成；类型债务待处理 |
| 2026-08-15 | PRE-007 ownership 门禁收口记录 | 新增 compiler feature ownership manifest、审计脚本和 2 个单元测试；脚本修复后可稳定报告 composition-root 反向导入、跨 feature concrete import 和 host 具体 mixin 继承 | 只增加静态审计，不改变编译行为、zero-cost EH、payload ownership、MIR/LLVM ABI 或 LLJIT/native IR | compileall；Ruff；2 passed；当前报告 120 条 concrete-cross-feature-import、1 条 host-inherits-concrete-mixin，作为未完成库存登记 | 当前工作树 |
| 2026-08-15 | PRE-007/IR factory 边界复核 | 将中性 HIR/MIR model、contract 和显式 composition root 纳入 ownership manifest；`IRFactoryCapabilityHost` 改为组合式 provider helper，不再继承具体 mixin；恢复 builder 控制流 helper 的 provider 返回值并同步 `.pyi` | 保持 provider 注入、lazy native backend、builder recording double、MIR/LLVM ABI 与 LLJIT/native IR 行为；只收敛静态边界和类型契约 | compiler coding-standard 516/0；ownership 0 findings；BasedPyright 三根类 0/0；IR factory/ownership/结构测试 14 passed / 50 subtests | 当前工作树 |
| 2026-08-15 | PRE-013 批次级回归复核 | 在不重复全量 TypeFlow/LLJIT 长测的前提下，完成全仓 compileall、依赖/feature/ownership gate 和本批次行为回归 | 保持 callable storage、zero-cost EH、payload/cleanup、container/vref、provider/native ABI 行为 | compileall 通过；dependency 516 modules / 1,945 edges / SCC 0；feature/ownership 0 findings；callable/EH/native/provider 1,069 passed / 53 subtests；exception 282 passed / 35 subtests；container/vref 334 passed / 4 subtests | 当前工作树 |
| 2026-09-27 | PRE-008 tools gate facade 收口 | 删除 `compiler_runtime_optimization_gate.py` 的开放式 `globals()/setattr` 注入，改为显式 policy/primitive/summary 导出；保留历史 `subprocess` 测试补丁入口；同步 finish fragment 空白格式 | 仅收敛 facade 装配与类型边界，不改变 gate 命令、摘要 schema、异常 ABI、primitive 或 native/LLJIT 行为 | compileall；目标 Ruff；`test_compiler_runtime_optimization_gate.py -k 'compiler_gate_steps_use_explicit_module_dependencies or callable_storage_steps_do_not_depend_on_facade_globals'`：2 passed / 46 subtests；完整旧 gate 单测的 callable/primitive 基线失败未由本批次引入 | `a67dc8a9` |
| 2026-09-27 | PRE-002 TypeFlow reporting 规范批次 | 为 `typeflow/reporting.py` 的公开报告模型、门禁属性和统计方法补齐中文 docstring，并补全 `_SemanticHIRTypeRelation.__init__` 返回类型；仅做规范和可读性收口 | 不改变差异分类、TypeFlow 结果合并、返回类型建议或受控写回语义 | compileall；目标 Ruff；`tests/unit/test_typeflow_cy_hir_adapter.py tests/unit/test_typeflow_cy_bridge.py`：206 passed；全仓 coding-standard findings 5,590 → 5,562 | 待提交 |
| 2026-09-27 | PRE-002 TypeFlow Cy bridge 规范批次 | 为 Cy/TypeFlow bridge 的错误类型、返回门禁结果、bootstrap 决策及状态属性补齐中文 docstring；补全异常构造器返回类型并移除空 `pass` | 仅改善公共 contract 的文档与签名，不改变 gate 模式、bootstrap 写回、异常匹配或 TypeFlow 结果语义 | compileall；目标 Ruff；`tests/unit/test_typeflow_cy_bridge.py`：39 passed；全仓 coding-standard findings 5,562 → 5,542 | 待提交 |
| 2026-09-27 | PRE-002 tools schema runtime 类型批次 | 将 gate summary 的 `Any` 边界收窄为 `object`，用 `TypeGuard[int | float]` 表达正浮点校验，并补齐 `GateCommandResult` 与命令构造函数文档 | 仅收窄 JSON schema 校验输入，不改变摘要字段、失败关闭规则或命令行参数 | compileall；目标 Ruff；BasedPyright：0 errors / 64 warnings；命令构造测试 2 passed；全仓 coding-standard findings 5,542 → 5,533 | 待提交 |
| 2026-09-27 | PRE-002 TypeFlow function summary 规范批次 | 为 `EffectSet`、函数/模块定义、summary key/status/summary 等公共模型补齐中文 docstring，并将返回字段写入从 `Any` 收窄为 `object` | 只改善 TypeFlow summary contract 的文档与静态边界，不改变函数 key、effect join 或 summary 生命周期 | compileall；目标 Ruff；TypeFlow model/adapter 精准测试 5 passed；全仓 coding-standard findings 5,533 → 5,503 | 待提交 |
| 2026-09-27 | PRE-002 TypeFlow type identity 规范批次 | 为 `TypeKind`、`TypeKey` 工厂、解析/成员转换函数和 `TypeAliasResolver` 公共方法补齐中文 docstring，并统一格式 | 只改善类型身份 contract 的文档和可读性，不改变 alias 循环检测、variant 展开、storage type 或类型字符串解析语义 | compileall；目标 Ruff；TypeKey/alias 精准测试 21 passed；全仓 coding-standard findings 5,503 → 5,478 | 待提交 |
| 2026-09-27 | PRE-011 TypeFlow differential adapter 边界批次 | 将 HIR primitive、literal size 和 resolved type 读取从 `getattr` 改为显式 Protocol/cast contract；补齐差异模型、关系接口和 map 比较函数文档 | 保留结构化 HIR 适配、缺失字段的 ValueError 行为和类型差异分类；不改变 TypeFlow 独立核心或 Cy HIR ABI | compileall；目标 Ruff；差异/解析精准测试 13 passed；全仓 coding-standard findings 5,478 → 5,464 | 待提交 |
| 2026-09-27 | PRE-002 TypeFlow control/CFG model 规范批次 | 为 `AbruptFlow`、`FlowResult`、CFG edge/block/graph 模型及查询属性补齐中文 docstring，并统一 CFG 格式 | 只改善控制流 contract 的文档和可读性，不改变 flow join、异常路由、终止判定或 CFG 构造行为 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 coding-standard findings 5,464 → 5,446 | 待提交 |
| 2026-09-27 | PRE-002 TypeFlow engine result contract 批次 | 为 `TypeFlowResult`、`BlockResult`、`EffectContext` 及异常类型补齐中文 docstring；明确 lowering 校验、block join 和参数 effect 记录职责 | 只改善 engine result/state contract 的文档和可读性，不改变返回点合并、lowering validation 或 effect ownership | compileall；目标 Ruff；TypeFlow result/effect 精准测试 330 passed / 13 subtests；全仓 coding-standard findings 5,446 → 5,422 | 待提交 |
| 2026-09-27 | PRE-002 tools Fibonacci gate 规范批次 | 为性能摘要、LLVM/native guard、inline primitive residual 和 CLI 公共函数补齐中文 docstring，并统一宽行格式 | 只改善 gate 工具 API 的文档和可读性，不改变 Fibonacci、zero-cost EH、inline primitive 或 native ABI 检查逻辑 | compileall；目标 Ruff；`tests/unit/test_compare_fibonacci_perf.py`：29 passed；全仓 coding-standard findings 5,422 → 5,391 | 待提交 |
| 2026-09-27 | PRE-002 TypeFlow model contract 批次 | 为 69 个 TypeFlow 表达式/语句/模式节点补齐中文 docstring，并将 `Literal.value` 从 `Any` 收窄为 `object`；移除无效空 `pass` | 仅改善独立 TypeFlow IR model 的公共 contract 与静态边界，不改变节点字段、构造和匹配语义 | compileall；目标 Ruff；TypeFlow model/adapter 精准测试 171 passed / 3 subtests；全仓 coding-standard findings 5,391 → 5,321 | 待提交 |
| 2026-09-27 | PRE-002 TypeFlow environment fragment 规范批次 | 为 `_TypeEnvPart01` 的公开环境查询、绑定声明和字段/index 写入方法补齐中文 docstring，并统一长行格式 | 只改善 TypeEnv fragment 的 contract 可读性，不改变 ownership、borrower、field fact 或参数写入语义 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 coding-standard findings 5,321 → 5,287 | 待提交 |
| 2026-09-27 | PRE-002 TypeFlow type-set fragment 规范批次 | 为 `_TypeSetPart01` 的 top/bottom、集合运算、subset 和 storage type 方法补齐中文 docstring | 只改善 TypeSet fragment 的 contract 可读性，不改变 join/meet/subtract 或 variant storage 语义 | compileall；目标 Ruff；TypeSet/variant 精准测试 106 passed；全仓 coding-standard findings 5,287 → 5,275 | 待提交 |
| 2026-09-27 | PRE-002 TypeFlow environment mutation fragment 批次 | 为 `_TypeEnvPart03` 的 assign、move/delete、allocation generation 和 join 方法补齐中文 docstring，并统一格式 | 只改善 TypeEnv mutation contract 的可读性，不改变绑定版本、删除/移动、allocation 或环境 join 语义 | compileall；目标 Ruff；环境/删除/分配精准测试 288 passed；全仓 coding-standard findings 5,275 → 5,259 | 待提交 |
| 2026-09-27 | PRE-002 tools TypeFlow report core 规范批次 | 为 report loader、JSON 序列化、失败/超时和路径展开公共函数补齐中文 docstring，并统一宽行格式 | 只改善 report 工具 API 的文档和输出 contract 可读性，不改变 HIR 加载、失败关闭或 JSON 字段语义 | compileall；目标 Ruff；TypeFlow Cy bridge/adapter 206 passed；全仓 coding-standard findings 5,259 → 5,245 | 已提交 `25f11d26` |
| 2026-09-27 | PRE-002 TypeFlow reporting fragment 规范批次 | 为 `_reporting_part_01/02/03` 的公共报告、批量分析、建议和 enforcement API 补齐中文 docstring，补全回调参数类型并统一格式 | 只改善 reporting fragment 的公共 contract 文档与签名，不改变返回点选择、差异分类或建议写回语义 | compileall；目标 Ruff；TypeFlow Cy bridge/adapter 206 passed；全仓 coding-standard findings 5,245 → 5,224 | 已提交 `bf9781fb` |
| 2026-09-27 | PRE-002 tools embedded TypeFlow report 规范批次 | 为嵌入式 Cy 源码提取器、AST visitor 和 materializer 补齐中文 docstring | 只改善工具 helper 的公共 contract 文档，不改变测试源码提取、路径作用域或伴随模块写入语义 | compileall；目标 Ruff；全仓 coding-standard findings 5,224 → 5,215 | 已提交 `dc8e5132` |
| 2026-09-27 | PRE-011 TypeFlow semantic HIR reporting contract 批次 | 为 reporting HIR 读取建立独立 Protocol/cast 边界，移除 `_reporting_part_01` 的隐式 `getattr(..., default)`；保留非函数成员过滤与缺省 resolved-type 语义 | TypeFlow 仍不导入 `cyc` 具体实现；HIR 报告、函数归属、返回点提取和 TypeFlow 分析行为保持不变 | compileall；目标 Ruff；HIR/bridge 206 passed；该模块动态 getattr 清零；全仓 coding-standard findings 5,215 → 5,167 | 已提交 `e0c944fc` |
| 2026-09-27 | PRE-008 TypeFlow reporting 职责命名批次 | 将三个编号分片重命名为 `reporting_hir_selection`、`reporting_return_analysis`、`reporting_enforcement`，更新 facade 导入；公开函数继续由 facade 保持兼容模块身份 | 消除旧 `_reporting_part_*` 生产路径和私有模块依赖，不改变公开 reporting API 或 TypeFlow 行为 | compileall；目标 Ruff；HIR/bridge 206 passed；旧编号生产引用 0；全仓 coding-standard findings 5,167 → 5,161 | 已提交 `7a7b5b26` |
| 2026-09-27 | PRE-011 TypeFlow reporting 共享 HIR contract 批次 | 抽出 `reporting_hir_contract`，统一模块、函数、控制流、resolved value 和 adapter Protocol；返回分析改为显式 cast/contract 并补全 callback 类型 | TypeFlow 继续通过结构 contract 消费 HIR，不导入 `cyc`；函数返回选择、报告标签和模块类型视图行为保持不变 | compileall；目标 Ruff；HIR/bridge 206 passed；return analysis 动态 getattr 清零；全仓 coding-standard findings 5,161 → 5,151 | 已提交 `6c0171d7` |
| 2026-09-27 | PRE-011 TypeFlow reporting facade 收口批次 | enforcement 写回改为显式 HIR annotation target contract，批处理仅捕获可预期分析异常；类型关系改为公开 contract，删除 facade 私有 helper 转口并将本地类型视图正式命名 | 保留三种既有写回字段和 fail-closed 报告行为；编程错误继续上浮，公开 reporting API 保持兼容 | compileall；目标 Ruff；TypeFlow 2,335 passed / 383 subtests；reporting family coding-standard findings 0；全仓 findings 5,151 → 5,132 | 已提交 `378b948a` |
| 2026-09-27 | PRE-002 TypeFlow value/environment fragment 规范批次 | 为 `AbstractValue` 构造、join、类型集合转换以及 `TypeEnv` escape/field invalidation 方法补齐中文 docstring，移除 `Any` 并清理长行 | 不改变类型集合合并、ownership/ref 传播、静态子值递归或字段事实失效语义 | compileall；目标 Ruff；TypeFlow 2,129 passed / 383 subtests；全仓 coding-standard findings 5,132 → 5,109 | 已提交 `e0559d88` |
| 2026-09-27 | PRE-008 TypeFlow domain operations contract 批次 | 将 `_domain_helpers` 重命名为 `domain_operations`，跨 fragment 使用的无状态合并、storage、variant、origin 和 static-child helper 改为公开职责 contract；补齐文档和宽行 | 不引入状态或新 facade；保留 TypeEnv/AbstractValue 合并、allocation、variant 和 ownership 事实语义 | compileall；目标 Ruff；TypeFlow 2,129 passed / 383 subtests；相关 fragment 私有导入清零；全仓 coding-standard findings 5,109 → 5,064 | 已提交 `c9405839` |
| 2026-09-27 | PRE-011 TypeFlow Cy bridge HIR contract 批次 | 将 Cy bridge 的函数 bootstrap、return/value scan、局部变量递归和结果环境读取改为共享 HIR Protocol/cast contract；补齐门禁公共 API 文档 | 保留 bridge facade 的 patch seam、返回门禁模式、异常模型和 TypeFlow 结果语义；不导入 Cy 具体实现到 TypeFlow contract | compileall；目标 Ruff；HIR/bridge 206 passed；该分片动态 getattr 清零；全仓 coding-standard findings 5,064 → 5,026 | 已提交 `3a9c7b19` |
| 2026-09-27 | PRE-011 tools producer scanner AST 边界批次 | 将 producer/support IR 扫描器的 AST 坐标读取从动态 `getattr` 改为显式 AST 字段，并拆分长排序表达式；保留 scanner 输出 schema 与排序稳定性 | 只收窄工具扫描器静态边界，不改变 LLJIT/native IR 审计规则或生产代码；跨模块私有 helper 导入仍登记为后续 tools 边界债务 | compileall；目标 Ruff；producer/support scanner 精准 10 passed；全仓 coding-standard findings 5,026 → 5,003 | 已提交 `7b6d6ff0` |
| 2026-09-27 | PRE-002 tools exception ABI summary 规范批次 | 为 exception ABI residual、MIR marker、payload guard 和 legacy adapter 摘要函数补齐中文 docstring，并拆分两处超长表达式 | 只改善审计工具的公共 contract 文档和格式，不改变 residual 分类、payload guard 或 exception ABI 判定 | compileall；目标 Ruff；`test_exception_abi_residual_audit.py`：47 passed；全仓 coding-standard findings 5,003 → 4,985；动态 MIR 对象读取与私有 policy 导入仍登记为后续边界债务 | 已提交 `8506861a` |
| 2026-09-27 | PRE-013 tools producer factory inventory 边界修复 | factory inventory 仅收集实例边界方法，排除 numeric builder 的 `@staticmethod _numeric_result` 内部转换 helper；保持 migration target/group 映射与输出 schema | 只修正审计器职责判定，不改变 IR factory、provider、LLJIT/native ABI 或生成行为 | compileall；目标 Ruff；完整 `test_cy_lljit_backend_audit.py`：60 passed / 2 subtests；原 7 个 inventory mismatch 全部消失 | 已提交 `1d87c682` |
| 2026-09-27 | PRE-002 tools callable storage gate 签名批次 | 为 callable storage gate probe、RecordingCodeGen 和嵌套 ABI 描述 helper 补齐参数/返回类型与中文文档；保留动态 gate state 作为外部探针边界 | 只改善 gate fragment 的签名和可读性，不改变 callable storage ABI 采样、生命周期证据或 gate schema | compileall；目标 Ruff；显式依赖/ABI gate 精准 2 passed / 46 subtests；全仓 coding-standard findings 4,985 → 4,952；完整旧 callable summary 测试仍有既有 4 项结构证据未满足 | 已提交 `8ed8668c` |
| 2026-09-27 | PRE-002 tools callable storage lifecycle probe 规范批次 | 为 union/cleanup/lifecycle gate probe 及嵌套 RecordingCodeGen 补齐中文模块、类、函数和签名文档 | 只改善 gate fragment 的公共 contract 可读性，不改变 union extraction、cleanup metadata、exception scanner 或 callable ABI 判定 | compileall；目标 Ruff；显式依赖 gate 2 passed / 46 subtests；完整旧 callable summary 测试仍保留既有结构证据失败；全仓 coding-standard findings 4,952 → 4,945 | 已提交 `e9bbab43` |
| 2026-09-27 | PRE-002 tools LLVM IR helper 边界规范批次 | 为 tooling-only LLVM IR 构造 helper 补齐 llvmlite 类型签名、可迭代参数类型和中文 API 文档 | 只改善 native/LLJIT fixture helper 的静态边界，不改变 LLVM IR 构造结果或生产 shim 使用规则 | compileall；目标 Ruff；tool helper 运行探针通过；全仓 coding-standard findings 4,945 → 4,926 | 已提交 `65b166bf` |
| 2026-09-27 | PRE-002 tools primitive lowering gate 规范批次 | 为 primitive operator/conversion gate 的公开 fixture、目标映射和 IR summary 补齐中文文档，并拆分两处超长诊断 | 只改善 primitive gate 工具 contract 的可读性，不改变 grounding、O0 inline body 或优化 residual 判定 | compileall；目标 Ruff；primitive MIR/O0/optimized/conversion 精准 4 passed；全仓 coding-standard findings 4,926 → 4,917 | 已提交 `fbcf2703` |
| 2026-09-27 | PRE-002 tools coding-standard visitor 文档批次 | 为 AST visitor 的模块、类、函数和赋值/import/异常访问器补齐中文职责文档 | 只改善规范审计器自身的可读性，不改变 finding 分类、policy 解析或 generated-source 边界 | compileall；目标 Ruff；`test_python_coding_standard_audit.py`：11 passed；全仓 coding-standard findings 4,917 → 4,904 | 已提交 `60c07c20` |
| 2026-09-27 | PRE-011 TypeFlow Cy HIR adapter optional metadata 边界批次 | 将 adapter 中重复的 Cy HIR 可选元数据读取收敛到单一动态边界 helper，移除 29 处分散 `getattr(..., default)`，并统一长行 | 保留私有/公开元数据双命名兼容、缺失字段的 `None` 语义和外部 Cy HIR 适配边界；不改变 TypeFlow model 或 Cy HIR ABI | compileall；目标 Ruff；`test_typeflow_cy_hir_adapter.py`：167 passed；该模块 coding-standard findings 清零；全仓 findings 4,904 → 4,864 | 已提交 `229dc9d5` |
| 2026-09-27 | PRE-011 TypeFlow Cy HIR adapter effect metadata 边界批次 | 将 part05 的 return-param、field/index write/delete 元数据读取统一走 adapter 动态边界 helper，并收口长行 | 保留私有/公开字段兼容、effect marker 和 UnsupportedHIRNode 行为；不改变 TypeFlow effect summary 或 Cy HIR ABI | compileall；目标 Ruff；`test_typeflow_cy_hir_adapter.py`：167 passed；该模块 coding-standard findings 清零；全仓 findings 4,864 → 4,827 | 已提交 `74875eca` |
| 2026-09-27 | PRE-011 TypeFlow Cy HIR adapter call metadata 边界批次 | 将 part09 的 call/function/type-object/ref metadata 读取统一走 adapter 动态边界 helper，并收口 call dispatch 长行 | 保留函数别名、imported dependency、ref-like load、type-object 和 method-call 分派顺序；不改变 TypeFlow call model 或 Cy HIR ABI | compileall；目标 Ruff；`test_typeflow_cy_hir_adapter.py`：167 passed；该模块 coding-standard findings 清零；全仓 findings 4,827 → 4,807 | 已提交 `cdfafaba` |
| 2026-09-27 | PRE-011 TypeFlow exception CFG edge contract 批次 | 将 `_EngineControlPart02` 的异常 edge 参数收窄为公开 `typeflow.cfg.Edge`，直接消费异常 payload/handler/bind metadata，并清理长行 | 保留 exception handler 优先级、unhandled narrowing、payload binding 和 TypeEnv 语义；不改变 TypeFlow CFG 或异常传播行为 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；该模块动态 getattr 与长行 findings 清零；全仓 findings 4,807 → 4,788 | 已提交 `7e024557` |
| 2026-09-27 | PRE-002 TypeFlow deferred formatting 批次 | 对 20 个高密度 TypeFlow 编号分片统一 100 字符行宽，保持语义和公开 API 不变 | 仅做机械格式化，未改变 TypeFlow 状态、CFG、payload 或 ownership 语义 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 4,788 → 4,136 | 已提交 `465e2eeb` |
| 2026-09-27 | PRE-008 TypeFlow fixture 职责命名批次 | 将 5 个 fixture 编号分片重命名为 `fixture_state`、`fixture_nodes`、`fixture_effects`、`fixture_writes`、`fixture_runner`；跨模块改用公开别名 contract | 保留 `typeflow.fixtures.run_fixture` 入口、fixture 构造和 TypeFlow 行为；旧编号生产引用为 0 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 4,136 → 4,072 | 已提交 `ad901a7f` |
| 2026-09-27 | PRE-002 tools deferred formatting 批次 | 对 gate schema、callable/external lifecycle、LLJIT/typeflow report 的 13 个高密度模块统一 100 字符行宽 | 仅做机械格式化，未改变 gate schema、callable ABI、LLJIT/native IR 或 report 输出 | compileall；目标 Ruff；优化 gate 2 passed / 46 subtests；完整 LLJIT backend audit 60 passed / 2 subtests；全仓 findings 4,072 → 4,015 | 已提交 `8929abba` |
| 2026-09-28 | PRE-008 TypeFlow control family 职责命名批次 | 将 7 个 control 编号分片按 CFG、statement transfer、expected expression/index-call/method/predicate/pattern 重命名，并让 `TypeFlowEngine` 继承公开职责类 | 保留 MRO 顺序、TypeFlow CFG/exception/payload 语义和公开 `TypeFlowEngine` 入口；旧编号生产引用为 0 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 4,015 → 3,895；BasedPyright 仍暴露既有开放式 mixin self 债务 | 已提交 `3b0b8942` |
| 2026-09-28 | PRE-008 TypeFlow core family 职责命名批次 | 将 2 个 core 编号分片按 initialization 与 analysis orchestration 重命名，并保持 `TypeFlowEngine` 原 MRO/公开入口 | 保留模块环境初始化、CFG 分析、异常路由和 TypeFlow result 语义；旧编号生产引用为 0 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 3,895 → 3,868；engine 剩余私有 family 与 mixin 类型债务仍登记 | 已提交 `6e3ef9ab` |
| 2026-09-28 | PRE-008 TypeFlow types family 职责命名批次 | 将 9 个 types 编号分片按 symbol resolution、class/interface relations、interface validation、function specialization、assignability、coercion、widening policy 重命名 | 保留类型解析、继承/接口、generic specialization、assignability 和 widening 语义；旧编号生产引用为 0 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 3,868 → 3,754；engine 剩余私有 family 与 mixin 类型债务仍登记 | 已提交 `d9ea88f5` |
| 2026-09-28 | PRE-008 TypeFlow bindings family 职责命名批次 | 将 13 个 bindings 编号分片按 assignment、field/sequence/string/set mutation、reference/lvalue cleanup、literal/pattern、callable 和 invoke 职责重命名 | 保留赋值、container facts、reference ownership、callable capture 和 invoke 语义；旧编号生产引用为 0 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 3,754 → 3,649；engine 剩余私有 family 与 mixin 类型债务仍登记 | 已提交 `d1beb9ef` |
| 2026-09-28 | PRE-008 TypeFlow summaries family 职责命名批次 | 将 10 个 summaries 编号分片按 call/effect、argument completion、function candidate、summary solving、declared effects、materialization、writes 和 joins 职责重命名 | 保留 summary solving、payload/effect materialization、return/write join 和调用候选语义；旧编号生产引用为 0 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 3,649 → 3,549；engine 剩余私有 family 与 mixin 类型债务仍登记 | 已提交 `0ec32bea` |
| 2026-09-28 | PRE-008 TypeFlow expression family 职责命名批次 | 将 11 个 expression 编号分片按 dispatch/inference、call argument projection、iterable/numeric/fixed builtins、expected types、generic binding、iterator/unpack、conditional/boolops 职责重命名 | 保留表达式推导、builtin 参数期望、generic binding 和 short-circuit 语义；旧编号生产引用为 0 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 3,549 → 3,394；engine 剩余私有 family 与 mixin 类型债务仍登记 | 已提交 `d825e1b7` |
| 2026-09-28 | PRE-008 TypeFlow refinement family 职责命名批次 | 将 16 个 refinement 编号分片按 method dispatch/surface、condition/access/membership、patterns、binding facts、operators/effects、static results、numeric comparisons、builtin kwargs 职责重命名 | 保留条件 narrowing、pattern/type reflection、operator effect 和 parameter fact 语义；旧编号生产引用为 0 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 3,394 → 3,151；engine 剩余私有 family 与 mixin 类型债务仍登记 | 已提交 `3da28a4a` |
| 2026-09-28 | PRE-008 TypeFlow builtins family 职责命名批次 | 将 19 个 builtins 编号分片按 kwargs、sequence/primitive/allocation、iterable/map/filter、container constructors、type-object、static facts、call/method effects 职责重命名 | 保留 builtin inference、container/static facts、ownership/effect 和 callable compatibility 语义；旧编号生产引用为 0 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 3,151 → 2,881；engine 剩余 stop-iteration/values family 与 mixin 类型债务仍登记 | 已提交 `392c6662` |
| 2026-09-28 | PRE-008 TypeFlow values family 职责命名批次 | 将 15 个 values 编号分片按 callable/index、dict/sequence/slice、reference/iterator、placement、variant/type reflection、pattern/field/method value 职责重命名 | 保留 value inference、reference/lvalue、pattern、field/method dispatch 语义；旧编号生产引用为 0 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 2,881 → 2,678；engine 仅剩 stop-iteration/phase family 与 mixin 类型债务仍登记 | 已提交 `a7a0cb7c` |
| 2026-09-28 | PRE-008 TypeFlow stop-iteration family 职责命名批次 | 将 12 个 stop-iteration 编号分片按 carrier/call、lazy iterable consumption、bool reduction、static membership effects、callbacks、expression/callable detection 职责重命名 | 保留 StopIteration carrier、lazy consumption、callback 与 callable detection 语义；旧编号生产引用为 0 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 2,678 → 2,516；engine 仅剩 phase/private host 边界与 mixin 类型债务仍登记 | 已提交 `d4139341` |
| 2026-09-28 | PRE-008 TypeFlow engine model contract 批次 | 将 `_engine_model.py` 提升为公开 `engine_model.py`，并统一 89 个 TypeFlow 模块的 model 导入边界 | 保留 TypeFlow result/error 公共 contract 与所有推导行为；消除 `typeflow.engine` 对私有 model module 的反向依赖 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,129 passed / 383 subtests；全仓 findings 2,516 → 2,428；`typeflow.engine` cross-module-private findings 为 0 | 已提交 `bb89f211` |
| 2026-09-28 | PRE-002 TypeFlow/tools 简单规范批次 | 对 `typeflow/` 与 `tools/` 共 272 个手写模块执行 Ruff format，并自动修复 85 个可机械 lint 问题；同步修复方法依赖审计器对新职责文件名的漏扫 | 仅改变排版、导入排序和静态审计覆盖，不改变编译、TypeFlow、gate、ABI 或 LLJIT 行为 | compileall；全量目标 Ruff；相关单测 2,478 passed / 587 subtests；全仓 findings 2,428 → 2,212 | 已提交 `c4137c35` |
| 2026-09-28 | PRE-008 TypeFlow shared contract 批次 | 将 `engine_constants` 的 19 个共享 marker/primitive 集合提升为显式公共导出；将 19 个跨 feature helper 从 `_engine_helpers.py` 迁入 `engine_helpers.py` 并补齐中文 Docstring | 保留动态字典 marker、运算符映射、切片和 escape 诊断语义；仅收敛导入边界，不改变 TypeFlow 行为 | compileall；目标 Ruff；`tests/unit/test_typeflow.py`：2,131 passed / 383 subtests；全仓 findings 2,212 → 2,057 | 待提交 |
| 2026-09-28 | PRE-002 tools gate Docstring 批次 | 为 86 个工具模块补齐模块职责 Docstring，并为重复的 gate `run`/`validate`/`main` 入口补齐中文参数和返回契约 | 仅补充规范文档，不改变 gate 状态、CLI、ABI 或审计行为 | compileall；目标 Ruff；规范审计相关单测 39 passed；全仓 findings 2,057 → 1,850 | 待提交 |
| 2026-09-28 | PRE-008 TypeFlow CFG/adapter contract 批次 | 将 3 个 CFG builder 与 10 个 Cy HIR adapter 编号分片改为公开职责模块和 collaborator 名称，并补齐 fragment `__all__` | 保留 CFG 构造、HIR 适配、MRO 和方法分派顺序；仅收敛模块/类导入边界 | compileall；目标 Ruff；TypeFlow/adapter/bridge 相关单测 2,343 passed / 383 subtests；全仓 findings 1,798 → 1,772 | 待提交 |
| 2026-09-28 | PRE-008 TypeFlow bridge/domain/session contract 批次 | 将 Cy bridge、incremental session、domain fragments、builtin/summary phases 改为公开职责模块和 collaborator 名称；共享 identity、sentinel、CFG route 与 adapter primitive helper 提升为显式 contract | 保留 TypeFlow bridge、incremental、domain、builtin/summary 行为及 facade MRO；TypeFlow cross-module-private findings 清零 | compileall；目标 Ruff；TypeFlow/bridge/module 相关单测 2,171 passed / 383 subtests；全仓 findings 1,772 → 1,701 | 待提交 |
| 2026-09-28 | PRE-011 TypeFlow HIR metadata boundary 批次 | 新增 `adapters.metadata.optional_attribute` 作为唯一外部 HIR 动态字段读取边界，将 adapter/Cy bridge 的 48 次重复 `getattr` 收敛，并将 CFG edge 改为明确字段访问 | 保留 HIR 兼容字段默认值、TypeFlow adapter 行为和 CFG edge 语义；TypeFlow dynamic-getattr findings 清零 | compileall；目标 Ruff；TypeFlow/adapter/bridge/fixture 相关单测 2,351 passed / 587 subtests；全仓 findings 1,701 → 1,625 | 已提交 `00311ecf` |
| 2026-09-28 | PRE-002 tools deferred `Any` 类型批次 | 将 tools 中 79 个仅用于容器/结果标注的 `typing.Any` 收窄为 `object`；不改变 gate、exception ABI、LLJIT/native IR 或报告运行逻辑 | 仅收窄工具脚本的静态类型边界；仍保留外部 gate payload 的运行时结构 | compileall；tools Ruff；规范/依赖/feature 相关 39 passed；全仓 findings 1,625 → 1,546 | 已提交 `0a586a22` |
| 2026-09-28 | PRE-008 tools compiler-gate 模块边界批次 | 将 compiler gate 顶层模块与 `schema`、`steps` 职责包从 `_compiler_gate_*` 私有路径提升为 `compiler_gate_*` 公开模块，统一生产、测试和动态 loader 导入路径 | 保留 gate facade、summary schema、CLI、step/schema loader 与测试 patch seam；不改变 gate、exception ABI、LLJIT/native IR 行为 | compileall；tools Ruff；模块导入探针；gate 边界结构测试 3 passed / 57 subtests；全仓 findings 1,546 → 1,511 | 待提交 |
| 2026-09-28 | PRE-008 tools compiler-gate 模块边界批次 | 将 compiler gate 顶层模块与 `schema`、`steps` 职责包从 `_compiler_gate_*` 私有路径提升为 `compiler_gate_*` 公开模块，统一生产、测试和动态 loader 导入路径 | 保留 gate facade、summary schema、CLI、step/schema loader 与测试 patch seam；不改变 gate、exception ABI、LLJIT/native IR 行为 | compileall；tools Ruff；模块导入探针；gate 边界结构测试 3 passed / 57 subtests；全仓 findings 1,546 → 1,511 | 已提交 `3b81aed7` |
| 2026-09-28 | PRE-008 tools LLJIT audit 模块边界批次 | 将 `_cy_lljit_*` audit、migration、producer、status 模块提升为 `cy_lljit_*` 公开路径，统一 facade、CLI、测试和 status 导入 | 保留 migration inventory、producer IR surface、capability blocker 与 native/LLJIT 输出；只收敛模块边界 | compileall；模块导入探针；`test_cy_lljit_backend_audit.py` + `test_main_lljit_status.py`：69 passed / 2 subtests；全仓 findings 1,511 → 1,481 | 已提交 `33969033` |
| 2026-09-28 | PRE-008 tools exception-ABI 模块边界批次 | 将 exception residual/Cy ABI audit、policy/model/scanning/summary 与 payload guard policy 从 `_exception_*` 私有路径提升为公开职责模块 | 保留 residual 分类、legacy boundary policy、payload escape guard 和 zero-cost EH 判定；只收敛模块边界 | compileall；目标 Ruff；`test_exception_abi_residual_audit.py`：47 passed；全仓 findings 1,481 → 1,461 | 待提交 |
| 2026-09-28 | PRE-008 tools exception-ABI 模块边界批次 | 将 exception residual/Cy ABI audit、policy/model/scanning/summary 与 payload guard policy 从 `_exception_*` 私有路径提升为公开职责模块 | 保留 residual 分类、legacy boundary policy、payload escape guard 和 zero-cost EH 判定；只收敛模块边界 | compileall；目标 Ruff；`test_exception_abi_residual_audit.py`：47 passed；全仓 findings 1,481 → 1,461 | 已提交 `1d108407` |
| 2026-09-28 | PRE-008 tools TypeFlow gate/report 模块边界批次 | 将 TypeFlow gate model/runner 与 report analysis/CLI/core/embedded/summary 从 `_typeflow_*` 私有路径提升为 `typeflow_*` 公开职责模块，统一 gate、semantic report facade 和测试导入 | 保留 gate/report 输出与 HIR metadata；批量替换暴露的测试 sidecar 私有字段引用已恢复原语义 | compileall；目标 Ruff；TypeFlow adapter 167 passed；全仓 findings 1,461 → 1,450 | 待提交 |
| 2026-09-28 | PRE-008 tools TypeFlow gate/report 模块边界批次 | 将 TypeFlow gate model/runner 与 report analysis/CLI/core/embedded/summary 从 `_typeflow_*` 私有路径提升为 `typeflow_*` 公开职责模块，统一 gate、semantic report facade 和测试导入 | 保留 gate/report 输出与 HIR metadata；批量替换暴露的测试 sidecar 私有字段引用已恢复原语义 | compileall；目标 Ruff；TypeFlow adapter 167 passed；全仓 findings 1,461 → 1,450 | 已提交 `56c38594` |
| 2026-09-28 | PRE-008 tools adhoc/report contract 批次 | 将 `cyc_adhoc_audit` 提升为公开职责模块，并将 TypeFlow report 跨模块使用的 exception/function/summary helper 改为公开 contract，补齐 `__all__` | 保留 audit 输出、TypeFlow report schema、HIR metadata 和 CLI 行为；不改变 compiler/LLJIT/native IR | compileall；目标 Ruff；TypeFlow gate + adhoc audit 25 passed；全仓 findings 1,450 → 1,449 | 待提交 |
| 2026-09-28 | PRE-008 tools adhoc/report contract 批次 | 将 `cyc_adhoc_audit` 提升为公开职责模块，并将 TypeFlow report 跨模块使用的 exception/function/summary helper 改为公开 contract，补齐 `__all__` | 保留 audit 输出、TypeFlow report schema、HIR metadata 和 CLI 行为；不改变 compiler/LLJIT/native IR | compileall；目标 Ruff；TypeFlow gate + adhoc audit 25 passed；全仓 findings 1,450 → 1,449 | 已提交 `6829e971` |
| 2026-09-28 | PRE-008 tools/compiler helper contract 批次 | 将 LLJIT scanner/status blocker、exception ABI Cy-file audit、compiler gate evidence/schema helper 与 `cyc.compiler.run_post_inference_hir_passes` 提升为公开 contract，补齐 Docstring/`__all__` | 保留 gate、exception ABI、TypeFlow、LLJIT/native IR 行为；tools 跨模块私有模块/符号导入清零 | compileall；tools Ruff；compiler gate 3 passed / 57 subtests；exception/typeflow/adhoc 72 passed；LLJIT audit/status 69 passed / 2 subtests；全仓 findings 1,449 → 1,401 | 待提交 |
| 2026-09-28 | PRE-011 tools MIR exception/primitive boundary 批次 | primitive gate 终结符改用 `MirInvokeTerminator` 显式类型判断；exception ABI summary/Cy-file audit 改用 `MirModule`/`MirFunction` 公共字段，移除 12 条工具侧动态读取 | 保留 primitive grounding、zero-cost EH、exception ABI summary 与 Cy-file audit 行为；不触及 callable-storage gate 的动态兼容边界 | compileall；目标 Ruff；exception ABI unit 65 passed；全仓 findings 1,401 → 1,389 | 待提交 |
| 2026-09-28 | PRE-002 `cyc.vref_abi` 公共 ABI 文档批次 | 为 vref/type-object ABI 符号构造函数补齐中文 contract 文档，拆分 4 条超长行 | 只改善公共 API 文档与格式；保留符号命名、稳定哈希和 ABI 输出 | compileall；目标 Ruff；vref/codegen 单测 21 passed / 16 subtests；全仓 findings 1,389 → 1,357 | 待提交 |
| 2026-09-28 | PRE-002 grounding contract 与 compiler patch seam 批次 | 为 `GroundingSpace`、grounded enums/registry 查询补齐中文 contract；恢复 `_run_post_inference_hir_passes` 兼容包装并让主编译路径继续经过该 seam | 保留 grounding 解析、primitive ABI、公开 helper 与旧 integration patch 行为 | compileall；目标 Ruff；optimization grounding/inline 精准测试 23 passed / 3 subtests；全仓 findings 1,357 → 1,340 | 待提交 |
| 2026-09-28 | PRE-002 CLI/model/optimization 规范与兼容批次 | 为 CLI 模型、EH/cache/optimization 公共 API 补齐文档并收窄优化类型/长行；恢复 `cyc.main` 两个 dependency-source 旧导入 seam | 保留优化 residual、dependency-source sidecar 发现、CLI facade 与 ABI 行为 | compileall；目标 Ruff；optimization/dependency-source 精准测试 25 passed / 3 subtests；全仓 findings 1,340 → 1,326 | 待提交 |
| 2026-09-28 | PRE-002 profiler contract 规范批次 | 为真实/空 profiler 与配置、阶段、事件、snapshot、artifact、finish 入口补齐中文文档和类型标注，拆分超长行 | 保留 profiling JSON schema、阶段错误状态与 snapshot/artifact 文件布局；私有 snapshot helper 边界暂不扩大 | compileall；目标 Ruff；profile JSON snapshot 精准测试 1 passed；全仓 findings 1,326 → 1,301 | 待提交 |
| 2026-09-28 | PRE-002 support facade contract 批次 | 新增最小 `_SupportProfiler` protocol，为 linking/JIT/build artifact 入口补齐中文文档和参数标注，拆分 7 条超长行 | 保留 LLJIT/native IR、zero-cost EH、runtime symbol policy 与 artifact 行为；私有 artifact facade 导入暂登记 | compileall；目标 Ruff；support runtime policy/LLJIT 精准回归 39 passed / 43 subtests；全仓 findings 1,301 → 1,276 | 待提交 |
| 2026-09-28 | PRE-011 LLJIT adapter capability contract 批次 | 为 Cy-facing options/result/report、profiler seam 与 native module capability 建立 Protocol；runtime metadata/EH probe 改用显式字段 | 保留 fail-closed capability 探测、LLJIT/native ABI、zero-cost EH 结果；loader `hasattr` 兼容边界暂登记 | compileall；目标 Ruff；LLJIT capability/EH 精准回归 75 passed / 37 subtests；全仓 findings 1,276 → 1,252 | 待提交 |
| 2026-09-28 | PRE-011 LLJIT loader protocol 文档批次 | 为 native loader 与 IRBuilder probe protocol 补齐中文方法契约 | 保留 workspace/site-package 选择、native C ABI 所有权解码与模块清理行为；包版本/文件路径检测仍是兼容边界 | compileall；目标 Ruff；`test_lljit_loader.py` 6 passed；全仓 findings 1,252 → 1,248 | 待提交 |
| 2026-09-28 | PRE-002 syntax/highlight contract 批次 | 为高亮模型、ANTLR declaration/use listener 回调和 CLI 入口补齐中文文档，拆分 15 条超长行，显式序列化 JSON 字段 | 保留 parser walker、模块符号索引、错误响应 schema；ANTLR 动态 visitor 边界暂登记 | compileall；目标 Ruff；`test_highlight.py` 1 passed；全仓 findings 1,248 → 1,200 | 待提交 |
| 2026-09-28 | PRE-002 lexer facade contract 批次 | 为 lexer/parser 异常与 ANTLR ErrorListener 回调补齐中文文档和精确标注，明确 `parse()` 返回 module context | 保留非致命 diagnostics 忽略行为与 lexer/parser 异常语义 | compileall；目标 Ruff；lexer/parse smoke；全仓 findings 1,200 → 1,183 | 待提交 |
| 2026-09-28 | PRE-002 compiler/runtime-policy contract 批次 | 为 `CompileError`、compiler profiler protocol、TypeFlow gate 与 native runtime policy 模型/验证 seam 补齐文档和类型，拆分 10 条超长行 | 保留 TypeFlow bridge 错误转换、runtime tier policy、LLJIT/native symbol validation 行为 | compileall；目标 Ruff；support runtime/TypeFlow gate 精准回归 40 passed / 8 subtests；全仓 findings 1,183 → 1,163 | 待提交 |
| 2026-09-28 | PRE-002 CLI facade contract 批次 | 为 run/ir/build/main 入口补齐文档与 profile 类型，拆分命令/链接长行；用模块级兼容 alias 保留旧 dependency-source helper seam | 保留 CLI 行为、直接/传递 sidecar 发现与 profile 输出；`cyc.main` 私有依赖导入继续登记 | compileall；目标 Ruff；旧 seam/profile 精准测试 3 passed；全仓 findings 1,163 → 1,144 | 待提交 |
| 2026-09-28 | PRE-008 CLI module-boundary 收口批次 | 将 main dependencies/models/options/status 提升为公开职责模块，主 CLI 改用公开导出；旧 `_main_*` 路径仅保留显式兼容转口 | 保留 dependency-source sidecar、profile、build/IR 与 CLI facade 行为；不改变 HIR/MIR/LLVM ABI | compileall；目标 Ruff；dependency-source/profile 精准集成 3 passed；全量 findings 1,144 → 1,131；私有模块导入 11 → 5、私有符号导入 33 → 25 | 已完成 |
| 2026-09-28 | PRE-008 build/support/profile module contract 批次 | 将 build backend models/helpers、support artifacts、profile snapshots 提升为公开职责模块，公开 dependency HIR/cache/overload contract，并保留旧私有 shim | 保留 LLJIT/native artifact、sidecar、profiling schema 与 patch/import seam；补齐 shared-library linker capability 传递 | compileall；目标 Ruff；build/backend/CLI 42 passed，profile/exception/dependency 精准 49 passed；全量 findings 1,131 → 1,053；跨模块私有导入清零 | 已完成 |
| 2026-09-28 | PRE-009 typeflow/tools 规范收口批次 | 对 259 个手写模块执行 Ruff 100 列机械格式化；恢复 `cyc.main._parse_common_args` 兼容入口；运行 TypeFlow/compiler-gate/exception-ABI/LLJIT 窄回归 | 全量规范 1,035 findings；typeflow 122、tools 743，残留以长行、动态访问和 gate 私有状态为主 | 批次完成；专项残留待处理 |
| 2026-09-28 | PRE-011 capability/dynamic-boundary 专项批次 | build/support/LLJIT capability 与 TypeFlow 写回改用显式 Protocol/字段分支；AST 审计位置读取不再使用动态 getattr | 保留旧 LLJIT report 缺省字段、loader fallback、support runtime 与 ABI 行为；动态边界仍有 profile/ANTLR/gate 兼容库存 | compileall；目标 Ruff；BasedPyright 相关模块 0 errors；窄回归 142 passed / 13 subtests；全量 findings 1,035 → 1,004 | 批次完成；专项残留待处理 |
| 2026-09-28 | PRE-011 callable-storage probe boundary | `LLVMCodeGen.set_codegen_builder()` 取代 gate 对 `_builder` 的跨对象写入，明确外部 probe 装配边界 | 保留 builder 生命周期、callable-storage ABI 与 LLVM IR 生成行为 | compileall、Ruff、BasedPyright 0 errors；结构 gate 2 passed / 46 subtests；全量 findings 964 → 939 | 已完成；剩余 9 处非 builder 私有状态写入待专项处理 |
| 2026-09-28 | PRE-011 callable-storage state injection boundary | 以 `MirLowerer.set_probe_function_state()`、`LLVMCodeGen.register_hir_classes()` 与 `set_llvm_type_probe()` 暴露窄 probe contract，清零 gate 跨对象私有状态写入 | 保留 MIR lowering、class layout、variant member selection 与 callable-storage ABI 行为 | compileall、Ruff、BasedPyright 0 errors；结构 gate 2 passed / 46 subtests；callable-storage ABI 202 passed / 3 subtests；全量 findings 939 → 927 | 已完成；其余规范与 composition-root 解耦仍待处理 |
| 2026-09-28 | PRE-011 callable-storage dynamic access 收口 | 对 gate 中已建模 `MirVar`/operand metadata 使用明确字段访问；legacy LLVM cleanup 对可选 `closed` 字段采用显式兼容分支 | 保留 callable-storage 断言与旧 engine cleanup 行为 | compileall、Ruff；结构 gate 2 passed / 46 subtests；callable-storage ABI 202 passed / 3 subtests；全量 findings 927 → 909 | 已完成；profile/ANTLR/highlight 动态边界仍待专项处理 |
| 2026-09-28 | PRE-011 highlight parser capability boundary | 高亮 parser context 的 `symbol`、`getSymbol`、`children`、`type_name` 可选访问改为显式 `AttributeError` 分支 | 保留 ANTLR parser stub 缺字段时的 token/children fallback 与高亮输出 | compileall、Ruff、`test_highlight.py` 1 passed；全量 findings 909 → 903 | 已完成；profile snapshot 与剩余 gate payload 动态边界仍待处理 |
| 2026-09-28 | PRE-011 profile snapshot compatibility boundary | 以 `_optional_attribute()` 集中 HIR/MIR snapshot 可选字段读取，并将 gate `RecordingCodeGen` 参数收窄为 `MirVar` | 保留跨语义阶段 snapshot schema、缺字段默认值与 callable-storage ABI 断言 | compileall、Ruff；结构 gate 2 passed / 46 subtests；callable-storage ABI 202 passed / 3 subtests；全量 findings 903 → 832；动态 getattr 清零 | 已完成；剩余规范与 composition-root 解耦仍待处理 |
| 2026-09-28 | PRE-002 core backend/CLI line contract | 拆分 build backend helper、dependency regex、CLI usage 与 support artifact diagnostic 的超长行 | 保留依赖 IR 符号匹配、CLI usage、linker diagnostic 与 artifact 行为 | compileall、目标 Ruff；build/backend/emit/JIT 79 passed / 5 subtests；全量 findings 832 → 823 | 已完成；tools/typeflow 长行与其他专项仍待处理 |
| 2026-09-28 | PRE-002 exception-ABI schema contract | 提取 `_missing_field()` 统一 schema 缺失字段错误构造并拆分长字符串 | 保留 exception ABI gate 错误文案语义、摘要判定与 payload guard 约束 | compileall、Ruff；`test_exception_abi.py` 18 passed；全量 findings 823 → 800 | 已完成；其他 gate schema 长行与专项问题仍待处理 |
| 2026-09-28 | PRE-002 destructor-policy schema contract | 提取 `_missing_field()` 收敛 destructor-policy schema 重复缺失字段构造 | 保留 zero-cost cleanup、析构传播与 active-unwind gate 判定 | compileall、Ruff；compiler runtime optimization gate 14 passed / 665 subtests；全量 findings 800 → 781 | 已完成；其他 gate schema 长行与专项问题仍待处理 |
| 2026-09-28 | PRE-002 primitive-support schema contract | 统一 primitive-support schema 核心 object/array 缺失字段错误构造 | 保留 grounding lookup、inline registry、numeric conversion 与 residual gate 判定 | compileall、Ruff；primitive gate 24 passed / 5 subtests；全量 findings 781 → 779 | 已完成；其他 gate schema 长行与专项问题仍待处理 |
| 2026-09-28 | PRE-004 TypeInferrer module orchestration | 从 `infer()` 提取模块声明/协议检查和单态化函数追加阶段，使 composition root 只保留稳定阶段顺序 | 保留声明顺序、runtime protocol cache 时点与递归单态化行为 | Ruff、compileall、BasedPyright 0 errors；相关语义 63 passed / 35 subtests | 增量完成；完整 semantic session/collaborator 迁移仍待处理 |
| 2026-09-28 | PRE-004 LLVMCodeGen module orchestration | 从 `generate()` 提取 MIR metadata/声明准备与 module ABI index/manifest 发射阶段 | 保留声明→body→index 三阶段顺序、MIR/LLVM ABI 与 vref/type-object manifest 行为 | Ruff、compileall、BasedPyright 0 errors；LLVM type/codegen/interface ABI 41 passed / 12 subtests | 增量完成；完整 codegen session/collaborator 迁移仍待处理 |
| 2026-09-28 | PRE-004 MirLowerer module preparation | 从 `lower_module()` 提取模块级 class/dependency/lifecycle/callable/vref 状态准备，并登记 `FunctionLoweringHost` contract | 保留 lowering 顺序、cleanup/EH、ownership 与 imported dependency externalization | Ruff、compileall、BasedPyright 0 errors；MIR/exception/ref/typeflow bridge 66 passed | 增量完成；完整 lowerer session/state owner 迁移仍待处理 |
| 2026-09-28 | PRE-004 MirLowerer declaration lowering | 将顶层 function/class/protocol 与 namespace class lowering 提取到 `_lower_module_declarations()` | 保留模板跳过、dependency externalization、默认实现与声明顺序 | Ruff、compileall、BasedPyright 0 errors；MIR/exception/ref/typeflow bridge 66 passed | 增量完成；nested function/lifecycle/cleanup session 仍待处理 |
| 2026-09-28 | PRE-004 MirLowerer function-value/finalization | 提取 nested function/value 补集去重与 module lifecycle/ABI 表收尾 helper | 保留 function-value 去重、lifecycle 顺序、nested functions 与 type-object ABI 表 | Ruff、compileall、BasedPyright 0 errors；MIR/exception/ref/typeflow bridge 66 passed | 增量完成；cleanup/EH/ownership session 单一 owner 仍待处理 |
| 2026-09-28 | PRE-010 try-body effect 增量 | 将 try body effect 汇总、静态 thrown type 收集和 callable proof 推进抽为 `_try_body_thrown_names`，补齐 host contract | 保留 nested-statement 检查顺序、payload narrowing、cleanup 与 zero-cost EH 行为 | Ruff、compileall、BasedPyright 0 errors；MIR EH 143 passed；exception integration 282 passed / 35 subtests | 增量完成；nested-statement shape 扫描仍待处理 |
| 2026-09-28 | PRE-011 typeflow/tools exception boundary | 将 TypeFlow module rollback、bridge/report worker 与 exception ABI audit CLI 的宽捕获改为显式异常集合；保留 fail-closed 与 strict/keep-going 语义 | 不改变 TypeFlow 结果合并、批量审计摘要、语法/编译错误归档或异常 ABI 判定 | Ruff、compileall；TypeFlow 2168 passed / 383 subtests；exception ABI residual 47 passed；coding-standard 779 → 771 findings | 批次完成；LLJIT/provider 外部边界的 9 条 broad catch 仍待专项复核 |
| 2026-09-28 | PRE-011 profiler exception-state | 将 `CompilerProfiler.stage()` 的错误记录改为 `finally + sys.exc_info()`，不再依赖宽泛异常捕获 | 保留异常自然传播、阶段错误摘要、耗时计算和嵌套 stage 栈清理 | Ruff、compileall；exception/interface ABI 51 passed；coding-standard 771 → 770 findings | 批次完成；backend 外部边界随后在 LLJIT/provider 批次收口 |
| 2026-09-28 | PRE-011 LLJIT/provider exception boundary | 将 build/JIT/support/artifact/highlight 外部边界改为显式异常集合，loader 延迟解析 LLJIT 错误基类 | 保留 capability fail-closed、uncaught Cy exception、active-unwind、link/object emission 和 parser fallback；不改 `lljit/` | Ruff、compileall；build/JIT + LLJIT integration 82 passed / 40 subtests；broad catch/ignore 0 | PRE-011 宽异常边界完成 |
| 2026-09-28 | PRE-002 compiler-gate policy line contract | 将 31 个超长策略常量改为等价相邻字面量分行 | 不改变 blocker/track/completion matrix、JSON 文案或 gate 判定 | Ruff、compileall；gate policy/completion 10 passed / 11 subtests；coding-standard 753 → 722 findings | 批次完成；剩余 105 个长行模块和 3 个 Any import |
| 2026-09-28 | PRE-002 deferred tools/typeflow 100-column formatting | 机械格式化 14 个 compiler-gate、audit 与 TypeFlow bridge 模块 | 不改变 gate schema、callable-storage ABI、native IR 或 TypeFlow 语义 | Ruff、compileall 通过；状态 probe 修复后精准回归 178 passed / 745 subtests；全量总结仍有 8 个既有 callable-storage ABI 断言未满足；coding-standard 722 → 714 findings | 格式批次完成；8 个 ABI 断言单独登记 |
| 2026-09-28 | PRE-010 try/except unwind 職责闭包 | 将 313 行总控拆为 try/catch 扫描、单语句判定与 call unwind 辅助函数，消费 `TryCallableContext` | 保持 raise/catch、nested try、clean callable proof、explicit exception ABI 与 zero-cost no-unwind 判定；未改 payload/cleanup 语义 | Ruff、compileall、BasedPyright 0/0；MIR EH + exception integration 425 passed / 35 subtests | 完成该长函数職责拆分；PRE-010 其他长函数仍待处理 |
| 2026-09-28 | PRE-010 catch-body fast-path 職责闭包 | 将 catch body 总控拆为 statement contract、loop metadata、if/match 路径分析和 context merge | 保持 loop/if/match 证明隔离、无 else 路径、catch binding/payload 与 legacy callable boundary | Ruff、compileall、BasedPyright 0/0；MIR EH + exception integration 425 passed / 35 subtests | 完成 catch-body 总控拆分；其他 PRE-010 长函数仍待处理 |

| 2026-09-29 | PRE-002 deferred tools/typeflow simple cleanup | 批量拆分 gate/bridge/engine 辅助模块超长字面量和表达式，收束 callable-storage gate 局部状态读取；补齐 report CLI 的 `ModuleLoadError` 加载失败边界 | 保持 gate schema、TypeFlow 报告合并、MIR/LLVM ABI、native IR 与 zero-cost EH 行为 | compileall、Ruff；TypeFlow 组合回归 2335 passed / 383 subtests；coding-standard 873 modules / 311 findings | 简单库存收口；49 个长行类别、3 个 `typing.Any`、composition-root/session 解耦与最终全量门禁仍待处理 |
| 2026-09-29 | PRE-002 TypeFlow line contract | 对 TypeFlow 剩余诊断、metadata、adapter 参数和 summary 拼接做职责内分行，保留错误文案、字段顺序与推断结果 | 不改变 TypeFlow domain join、materialization site、report schema 或 Cy HIR bridge 行为 | compileall、Ruff；TypeFlow 2335 passed / 383 subtests；coding-standard 873 modules / 245 findings，TypeFlow 长行已清零 | tools gate/workspace 长行、3 个 `typing.Any`、PRE-004/009/010 与 PRE-013 仍待处理 |
| 2026-09-29 | PRE-002 deferred tools gate/workspace | 拆分 gate workspace/verify fixture 的长 Cy 源码字面量与异常诊断表达式，保持 schema、fixture 值、ABI 和 EH 边界 | 不改变 gate 判定、MIR/LLVM ABI、native IR、zero-cost EH 或 TypeFlow 行为 | compileall、Ruff、diff whitespace；callable-storage/destructor-policy/external-lifecycle 18 passed / 683 subtests；coding-standard 873 modules / 56 findings | 剩余 53 个结构化 tools 长行、3 个 `typing.Any`，以及 PRE-004/009/010、PRE-013 仍待处理 |
| 2026-09-29 | PRE-004 feature ownership policy gate | 建立 HIR/MIR/codegen ownership manifest 并验证 composition root、具体 feature 跨边界导入、host mixin 与未分类模块规则 | 只增加静态审计与单测，不改变编译行为、MIR/LLVM ABI 或 EH/LLJIT 边界 | ownership audit 0 finding；feature ownership unit `2 passed`；目标 Ruff/compileall 通过 | 规则门禁已闭合，但三大 composition root 的 session/collaborator 结构迁移仍待完成 |
| 2026-09-29 | PRE-010 try-body nested scan | 将 try-body nested statement/cleanup/dynamic-call/callable proof 扫描抽为独立 helper，并以 `TryCallableContext` 传递可变证明集合 | 保持 nested try 跳过、raise/return 判定、payload narrowing、cleanup 与 zero-cost EH 语义 | compileall、Ruff、BasedPyright 0/0；MIR EH 143 passed；exception integration 282 passed / 35 subtests | 其余 list/container/destructor 特殊长函数与 PRE-004/009、PRE-013 仍待处理 |
| 2026-09-29 | PRE-010 catch-body loop context | 抽出 catch callable context 构造和 loop 分支证明 helper，主函数降至 94 行 | 保持 loop/if/match 分支顺序、证明隔离、payload/cleanup 判定和 zero-cost EH 行为 | compileall、Ruff、BasedPyright 0/0；MIR EH + exception integration 425 passed / 35 subtests | 其余 list/container/destructor 特殊长函数与 PRE-004/009、PRE-013 仍待处理 |
| 2026-09-29 | PRE-010 catch loop target registration | 将 loop target registration 按 collection/iterator 两类无状态 helper 拆分，保留 callable proof 更新顺序与同一 context owner | 不改变 list/dict/tuple/array iterator metadata、cleanup 或 zero-cost EH 行为 | compileall、Ruff、BasedPyright 0/0；MIR EH + exception integration 425 passed / 35 subtests | 其余特殊长函数与 PRE-004/009、PRE-013 仍待处理 |
| 2026-09-29 | PRE-010 list instruction dispatch | 将 list opcode family emitter 从总控 mixin 中拆出，facade 仅保留 membership/metadata projection/dispatch | 保持 callable storage ABI、retain/copy/destroy、slice ownership 与 metadata propagation | compileall、Ruff、BasedPyright 0/0；list/container 135 passed / 18 subtests；callable-storage ABI 202 passed / 3 subtests | concat/set-slice helper 仍偏长；其余 container destructor、PRE-004/009、PRE-013 仍待处理 |
| 2026-09-29 | PRE-010 container destructor projection | 将 container destructor type/recursive ABI projection 与 wrapper emission 分离，入口降至 49 行 | 保持 list/dict/set destructor ABI identity、cache key、cleanup emission 与 runtime free 行为 | compileall、Ruff、BasedPyright 0/0；cleanup structure 8 passed / 18 subtests；container + callable-storage 329 passed / 3 subtests | projection/wrapper 内部仍偏长；PRE-004/009、PRE-013 仍待处理 |
| 2026-09-29 | PRE-002 tools/cyc 规范余项 | 将剩余 gate/workspace 结构化长行等价分行，并把 `profile_snapshots`、`profiler`、`highlight` 的 `typing.Any` 边界收窄为 `object` | compileall、Ruff、`test_highlight.py` 1 passed；coding-standard `873 modules / 0 findings`；compiler-runtime gate 3 项历史失败仍单独登记 | PRE-004/009、TypeFlow mixin 类型债务与 PRE-013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow sequence builtin dispatch | 将 790 行 `_infer_builtin_method` 拆为 search、pop、dict、views、contains、set、mutator、sort、clear 九个职责 helper；根入口只保留顺序分派 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；保持 `dict.pop` 回落、payload/ownership 元数据和推断结果不变 | TypeFlow 开放式 mixin host 的 BasedPyright 既有 `130 errors / 285 warnings` 仍待 PRE-002/004 收口 |
| 2026-09-29 | PRE-010 TypeFlow StopIteration prefix dispatch | 将 358 行 `_apply_stop_iteration_prefix_effects_inner` 拆为 call/method/invoke/constructor、condition/operator、index 和 subexpression helper，`env` 保持唯一递归状态 owner | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；保持 StopIteration、borrow/ownership 和 call-effect 传播 | TypeFlow summary/builtin 其余大方法与开放式 mixin 类型债务仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow builtin static facts | 将 456 行 `_update_static_builtin_method_fact` 拆为已知 list、list prefix、set、dict 与 clear 五个事实更新 helper，根入口降至 29 行 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；保持静态 container facts、prefix tail、ownership 元数据和 fallback cleanup | list/dict helper 内部仍偏长；TypeFlow summary solver 与开放式 mixin 类型债务仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow named method dispatch | 将 `_infer_method_call_named` 的单 receiver 类型分派抽为 `_infer_named_method_for_type`，总入口只负责 builtin/type-object 预检、结果合并和统一错误 | 保持 interface fallback、readonly mutation 检查、generic specialization、summary materialization 和错误文案顺序 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变 method dispatch、ownership 或 Cy HIR bridge 行为 | summary/builtin 其余大方法、开放式 mixin 类型债务与 PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow iterator constructor | 将 `_infer_call` 中 `iter`、`enumerate`、`zip` 的元素/常量/ownership 推导抽为 `_infer_iterator_constructor_call`，通用入口只保留顺序分派 | 保持 strict zip 长度校验、iterator child facts、lazy effect 传播与错误文案 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变 iterator 类型、常量或 ownership 语义 | summary/builtin 其余大方法、开放式 mixin 类型债务与 PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow string scalar | 将 `_infer_str_method` 的标量/字节/码点查询抽为 `_infer_str_scalar_method`，入口继续负责后续搜索、替换、分割和 join 分派 | 保持静态常量结果、索引检查、错误文案与字符串 ownership 行为 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变字符串方法结果或 HIR bridge 边界 | string 其余方法、summary/builtin 大方法、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow string search | 将字符串 starts/ends/find/index/count 静态搜索推导抽为 `_infer_str_search_method`，总入口继续负责统一顺序 | 保持 bounds 校验、静态缺失 substring 错误、返回类型和错误文案 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变字符串搜索或 HIR bridge 行为 | string 替换/分割/join 仍待拆分，summary/builtin 大方法、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow string transform | 将 replace、大小写、对齐、zfill 与 expandtabs 推导抽为 `_infer_str_transform_method`，总入口只串联职责 helper 与剩余 strip/split/join | 保持 fill/tabsize/count 校验、静态常量、返回类型和错误文案 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变字符串转换或 HIR bridge 行为 | string strip/split/join、summary 大方法、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow string trim | 将 strip/lstrip/rstrip/removeprefix/removesuffix 推导抽为 `_infer_str_trim_method`，入口只剩 split/partition/join family | 保持可选 chars、prefix/suffix 参数校验、静态常量和错误文案 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变字符串 trim 或 HIR bridge 行为 | string split/partition/join、summary 大方法、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow string collection | 将 split/rsplit、splitlines、partition/rpartition、join 抽为 `_infer_str_collection_method`，splitlines 静态元素构造另抽纯 helper | 保持 list/tuple storage、container site、separator 校验、join 类型约束和错误文案 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变字符串集合结果或 HIR bridge 行为 | summary/builtin 大方法、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary direct fields | 将 summary effect 的直接字段必写/可能写 materialization 抽为 `_apply_summary_direct_field_writes`，主 pipeline 继续负责 index/container/delete 顺序 | 保持 delete slot 过滤、同一 TypeEnv ownership、field materialization 和 effect summary 语义 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变 summary effect 结果或 HIR bridge 行为 | summary index/container/delete 阶段与 PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary index writes | 将 summary effect 的参数 index 必写/可能写抽为 `_apply_summary_index_writes`，主 pipeline 继续负责 field-index/container/delete 阶段 | 保持 unknown index facts、existing fact join、delete precedence、environment propagation 与错误语义 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变 index materialization 或 HIR bridge 行为 | summary field-index/container/delete 阶段与 PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary contained/return fields | 将 contained object 与 return object 字段写入抽为 `_apply_summary_contained_and_return_field_writes`，主 pipeline 继续负责 delete 阶段 | 保持 contained object identity、return field materialization、maybe-field join 和环境传播 | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变 summary effect 或 HIR bridge 行为 | summary field-index/container/delete 阶段与 PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary field-index | 将参数字段路径 index 必写/可能写抽为 `_apply_summary_field_index_writes`，主 pipeline 继续负责 index-field/container/delete 阶段 | 保持 field-delete precedence、unknown index facts、existing fact join 和 environment propagation | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变 field-index materialization 或 HIR bridge 行为 | summary index-field/container/delete 阶段与 PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary index-field | 将 index 所指对象 field 必写/可能写抽为 `_apply_summary_index_field_writes`，主 pipeline 继续负责 field-index-field/container/delete 阶段 | 保持 index-delete precedence、unknown index facts、field-path assignment 和 environment propagation | compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；coding-standard `873 modules / 0 findings` | summary field-index-field/container/delete 阶段与 PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary field-index-field | 将嵌套字段路径 index-field 必写/可能写抽为 `_apply_summary_field_index_field_writes`，主 pipeline 继续负责 container/delete 阶段 | 保持 outer container lookup、delete precedence、unknown index facts、nested field assignment 与 environment propagation | compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests` | summary container/delete 阶段与 PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary delete | 将 summary 必删/可能删除 effects 抽为 `_apply_summary_delete_effects`，主入口只负责 effect family 顺序 orchestration | 保持 region deletion、maybe-deleted object IDs 与环境传播 | compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests` | summary container/delete 周边门禁、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary metadata | 将函数 summary 的声明 metadata 初始化抽为 `_initialize_summary_metadata`，主 solver 继续负责 iteration、CFG 和 convergence | 保持 declared/direct return metadata、field/index/deref metadata、parameter names 与 summary state | compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests` | summary iteration/convergence、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary parameter environment | 将 summary 参数 annotation、placeholder IDs、const/ref facts 与局部环境赋值抽为 `_prepare_summary_parameters`，主循环继续负责 CFG/effect convergence | 保持参数 coercion、object/contained ownership、const/ref facts 与 local storage type | compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests` | summary iteration/convergence、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary return normalization | 将每轮 CFG 返回值的 declared annotation fallback、assignability 与 storage coercion 抽为 `_normalize_summary_return_value`，主循环继续负责 effect join/convergence | 保持 bottom fallback、return annotation 检查、storage type 与错误语义 | compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests` | summary effect convergence、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary iteration analysis | 将每轮 active-summary 标记、effect/return stack、参数环境与 CFG 分析抽为 `_analyze_summary_iteration`，主循环继续负责 effect join/convergence | 保持 recursion guard、stack cleanup、parameter environment、CFG result 与异常传播 | compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests` | summary effect convergence、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary convergence state | 以 `next_summary` candidate 和 `FunctionSummary` equality 统一 convergence 判断，并以 `_copy_summary_effect_state` 消除收敛/非收敛重复赋值 | 保持 summary key/status/iteration、effect joins、delete sets、ownership facts 与递归收敛语义 | compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests` | summary effect extraction、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary global/captured effects | 将 global/captured writes 的 result 提取与 join 抽为 `_join_summary_global_and_captured_writes`，显式返回 current/next BindingFact | 保持 global/captured ownership roots、return-field materialization 和 convergence 语义 | compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests` | summary effect extraction、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary parameter-field effects | 将参数 field 必写/可能写的 result 提取与 join 抽为 `_join_summary_param_field_writes`，显式返回 current/next facts | 保持 parameter field ownership roots、return-field materialization 和 convergence 语义 | compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests` | summary effect extraction、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary parameter-index effects | 将参数 index 必写/可能写的 result 提取与 join 抽为 `_join_summary_param_index_writes`，复用 `EffectContext.param_indices` | 保持 index metadata、ownership roots、return-field materialization 和 convergence 语义 | compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests` | summary effect extraction、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 TypeFlow summary parameter-field-index effects | 将参数字段路径下 index 必写/可能写的 result 提取与 join 抽为 `_join_summary_param_field_index_writes` | 保持 `EffectContext.param_indices`、field path、return-field roots 与 current/next convergence 语义 | compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests` | summary effect extraction、PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-013 callable-storage source probe | container destructor wrapper 拆为 module-level emitter 后，更新 gate 读取真实 ABI key owner | 仅修正源码证据定位，不改生产 codegen、recursive storage ABI、cleanup 或 native IR | compileall、Ruff；精准单测 `4 passed / 91 deselected / 2 subtests`；summary 全绿 | PRE-004 session/collaborator 与其余 PRE-013 全量门禁仍待处理 |
| 2026-09-29 | PRE-009 callable storage projection | 将 recursive ABI projection/child lookup/variant member/array element 查询抽到 `callable_storage_projection.py`，facade 保留旧公开入口并继续绑定 MIR variable metadata | 保持旧 import 路径、ABI identity、legacy projection 和 cleanup metadata；不改 MIR/LLVM ABI | compileall、Ruff、BasedPyright 0/0；callable/container `218 passed / 36 subtests` | PRE-004 session/collaborator、其余 PRE-009/010 与 PRE-013 全量门禁仍待处理 |
| 2026-09-29 | PRE-009 dict-view model | 将 dict view 类型/来源/storage/元素类型计算抽到无状态 `dict_view_model.py`，MIR mixin 仅保留 host 编排与兼容 wrapper | 保持 view metadata、诊断、tuple element type、ownership 与 MIR opcode 语义 | compileall、Ruff、model BasedPyright 0/0；dict/container `62 passed / 71 deselected` | `dict_views.py` 的 index-loop lowering 仍待按职责继续复核；PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 match variant subset case | 将 variant subset 绑定中单 case 的解包、重包、写回和 merge 跳转抽为 `_emit_variant_subset_binding_case` | 保持 tag dispatch、trap block、member index、variant storage metadata 与 MIR ownership 顺序 | compileall、Ruff；match/variant `45 passed / 816 deselected / 22 subtests` | `match_control_flow.py` 其余 orchestration 与 PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 match case body orchestration | 将 case body 的 scope/narrowing/pattern binding/lowering/restore 抽为 `_lower_match_case_body`，根入口保留 dispatch/guard/merge | 保持 binding 恢复、narrowing stack、异常安全 finally 和 case body 顺序 | compileall、Ruff；match/variant `45 passed / 816 deselected / 22 subtests` | match dispatch 其余职责与 PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-010 array constructor cleanup orchestration | 将 array ctor cleanup payload 构造与 outer-unwind rethrow 抽为两个 helper，根函数保留 landing block 生命周期与路径选择 | 保持 `cleanup → resume`、`BeginCatch → fields → cleanup → rethrow` 顺序、payload ownership 与 constructed prefix | compileall、Ruff；array cleanup `4 passed`；1 个既有 catch-body callable ABI baseline failure 未归因 | PRE-010 其余生命周期函数与 PRE-004/013 仍待处理 |
| 2026-09-29 | PRE-004 TypeInferrer module orchestration | 新增 `module_inference.py` 与 `ModuleInferenceHost` 契约，承载模块 binding 准备、声明/协议检查和单态化追加；`TypeInferrer.infer()` 仅保留 session reset、阶段顺序与 runtime protocol cache | 保持声明顺序、类型别名解析、递归单态化、HIR 输出及 MIR/LLVM ABI、zero-cost EH、LLJIT/native IR 边界 | compileall、Ruff、BasedPyright `0 errors / 0 warnings`；semantic host/monomorphization `8 passed / 8 subtests` | 完整 TypeInferrer session/collaborator 迁移及 PRE-013 最终长测仍待处理 |
| 2026-09-29 | PRE-009 dict-view index-loop | 将 dict view index loop 按目标绑定、索引初始化、控制流块、条件和 body/回边 emitter 拆分，入口只保留阶段顺序与 merge/旧 binding 收尾 | 保持 values/items/enumerate 的 target binding、callable storage metadata、key/value/item tuple ownership、cleanup 与 MIR block 顺序 | compileall、Ruff；coding-standard `876 modules / 0 findings`；feature ownership `0 findings`；dict-view/container `40 passed / 87 deselected` | 其余大型职责模块、composition-root session owner 与 PRE-013 最终长测仍待处理 |
| 2026-09-29 | PRE-009 saved dict-view iterator loop | 将 saved dict-view iterator loop 按 target binding、enumerate index、控制流块、condition、body 和 step 回边拆分，入口只保留阶段顺序与 merge/旧 binding 收尾 | 保持 `iter(dict.values())`、`iter(dict.items())`、enumerate 的 callable storage metadata、ownership、index 更新、cleanup 与 MIR block 顺序 | compileall、Ruff；coding-standard `876 modules / 0 findings`；feature ownership `0 findings`；dict-view/container `40 passed / 87 deselected` | 其余大型职责模块、composition-root session owner 与 PRE-013 最终长测仍待处理 |
| 2026-09-29 | PRE-009 typed direct initialization family | 将 `build_typed_direct_init` 按 collection、scalar/reference、named class 与 variant/union 类型族拆为无状态 helper，入口仅保留类型分派 | 保持直接初始化诊断文本、默认值、引用目标、generic class 参数、variant storage 与 unresolved call HIR 结果 | compileall、Ruff、BasedPyright `0 errors / 0 warnings`；coding-standard `876 modules / 0 findings`；typed-direct/ref-model `17 passed / 257 deselected` | 其余大型职责模块、composition-root session owner 与 PRE-013 最终长测仍待处理 |
| 2026-09-30 | PRE-002 VariantFact fragment contract | 为 `VariantFactPart01` 补齐最终 dataclass 字段、构造器和 self 类型契约，消除 fragment standalone 类型误判 | 保持 `from_types`、tag state、known type、join 和 dataclass 继承/抽象域结果 | 目标 BasedPyright `0 errors / 0 warnings`；Ruff、compileall；TypeFlow `2129 passed / 383 subtests`；coding-standard strict `876 modules / 0 findings` | 其他 TypeFlow fragment/host contract 与全仓 BasedPyright 仍待处理 |
| 2026-09-30 | PRE-002 domain fragment follow-up boundary | 复核 TypeSet/BindingFact 同类字段注入方案；因会引入 domain import cycle 或 dataclass 构造器副作用而撤回，保留为后续统一 contract 批次 | 未改变 TypeSet/BindingFact 行为或运行时结构 | 试验变更已撤回；VariantFact 目标验证和完整 TypeFlow 回归保持全绿 | 需要统一 domain contract 后再处理，当前不作为已完成项 |
| 2026-09-30 | PRE-002/008 TypeFlow explicit domain objects | 将 `TypeSet`、`VariantFact` 与上界合并规则从机械 fragment 移入独立模块，`typeflow.domain` 保留兼容 re-export | 保持抽象域 join/meet/subtract、variant tag facts、TypeFlow bridge 与运行时边界 | compileall、Ruff、目标 BasedPyright 0/0；coding-standard 877/0；TypeFlow 2385 passed / 587 subtests；feature audits 0 findings | 其余 fragment/host 类型债务、composition-root session owner 与 PRE-013 最终长测仍待处理 |
| 2026-09-30 | PRE-002/008 AbstractValue and BindingFact contracts | 将值对象、共享值域元数据和无状态值运算从机械 fragment/domain facade 中隔离，保留 facade re-export 与兼容运算入口 | 保持 abstract value join、variant/ownership/ref 元数据、binding join、storage bound 与 TypeFlow bridge 行为 | compileall、Ruff、目标 BasedPyright 0/0；coding-standard 879/0；TypeFlow 2385 passed / 587 subtests；feature audits 0 findings | TypeEnv fragment、engine host/context 类型债务、composition-root session owner 与 PRE-013 最终长测仍待处理 |
| 2026-09-30 | PRE-002/008 TypeEnv contract | 将四个 TypeEnv 编号 fragment 合并为 `type_env.py`，`domain.py` 仅保留公共兼容入口，OwnershipFact 与生命周期运算归入同一领域对象 | 保持 binding/field/index write、escape、ownership、cleanup、join/overlay 与 TypeFlow bridge 行为 | compileall、Ruff、目标 BasedPyright 0/0；coding-standard 876/0；TypeFlow 2385 passed / 587 subtests；feature audits 0 findings | 其余 engine/context/type fragment、composition-root session owner 与 PRE-013 最终长测仍待处理 |
| 2026-09-30 | PRE-002/008 incremental session contract | 将三组增量会话编号 fragment 与结果模型拆为 `incremental_session.py`/`incremental_models.py`，`incremental.py` 保留兼容 facade | 保持模块依赖失效、摘要缓存/重放、稳定签名、静态参数恢复与增量重算行为 | compileall、Ruff、目标 BasedPyright 0 errors；coding-standard 875/0；增量回归 35 passed / 100 subtests；feature audits 0 findings | 其余 TypeFlow engine/context 类型库存、composition-root session owner 与 PRE-013 最终长测仍待处理 |
| 2026-09-30 | PRE-008 CFG builder contract | 将三个 CFG builder 编号 fragment 合并为 `cfg_builder.py`，数据模型/异常路由迁入 `cfg_models.py`，`cfg.py` 保留兼容 facade | 保持 try/except/finally、loop、match、StopIteration、cleanup edge 和 block/edge 编号行为 | compileall、Ruff、目标 CFG BasedPyright 0 errors；coding-standard 874/0；CFG/match/exception 137 passed / 3 subtests；feature audits 0 findings | 其余 TypeFlow engine/context 类型库存、其他大型职责模块、composition-root session owner 与 PRE-013 最终长测仍待处理 |
| 2026-09-30 | cumulative TypeFlow static snapshot | 完成 domain/TypeEnv/incremental/CFG 四批次后重采样全目录类型门禁 | 仅记录静态库存变化，不替代行为、ABI 或 LLJIT 验收 | `basedpyright typeflow`: 5903 errors / 15757 warnings；TypeFlow full suite 2385 passed / 587 subtests | TypeFlow engine/context、其他 fragment、composition-root session owner 与 PRE-013 最终门禁仍待处理 |
| 2026-09-30 | PRE-002 callable-effect parser cleanup | 拆分 `raises` 分支与最终序列化局部变量，消除 `typeflow/types.py` 两个 assignment diagnostics | 保持 effect key、索引排序、StopIteration 规则及错误文案 | BasedPyright 0 errors / 2 warnings；Ruff；type/effect 精准回归 372 passed / 239 subtests | `cy_bridge`/CyHIR adapter 分片、engine/context 类型库存、composition-root owner 与 PRE-013 仍待处理 |
| 2026-09-30 | TypeFlow static closeout snapshot | callable-effect parser 修复后重采样全目录类型门禁 | 仅记录静态库存变化，不替代行为、ABI 或最终 gate | `basedpyright typeflow`: 5901 errors / 15756 warnings / 0 notes | TypeFlow engine/context、cy_bridge/adapter fragments、composition-root owner 与 PRE-013 仍待处理 |
| 2026-09-30 | PRE-002/008 Cy HIR adapter context boundary | 新增 `cy_hir_context.py`，adapter fragments 直接依赖可选 Cy HIR context，facade 仅组合 host | 保持节点覆盖词表、primitive conversion、HIR→TypeFlow 映射与公开 facade 行为 | compileall、Ruff；facade/context BasedPyright 0 errors / 2 warnings；adapter/TypeFlow 170 passed；原 adapter facade cycle diagnostics 清零 | 其余 adapter fragment 类型库存、cy_bridge 分片、engine/context、composition-root owner 与 PRE-013 仍待处理 |
| 2026-09-30 | PRE-002/008 Cy TypeFlow bridge contract boundary | gate 常量、exception registry、bridge result/error contracts 与 failure formatting 迁入 `cy_bridge_context.py`；实现分片不再导入 facade | 保持 return/bootstrap models、gate 诊断、incremental-session patch seam 和公开 import 路径 | compileall、Ruff；facade/context 无 import-cycle；part01 BasedPyright 0/0；bridge 精准 37 passed | part02 object typing、engine/context、其他大型职责、composition-root owner 与 PRE-013 仍待处理 |
| 2026-09-30 | TypeFlow context-boundary static snapshot | adapter/bridge context 边界批次后重采样全目录类型门禁 | 仅记录静态库存变化，不替代行为、ABI 或最终 gate | `basedpyright typeflow`: 5884 errors / 15735 warnings / 0 notes；compileall/Ruff/coding-standard 876/0；TypeFlow/Cy bridge/Cy HIR adapter 2335 passed / 383 subtests | adapter part02、其他 fragment/engine/context、composition-root owner 与 PRE-013 仍待处理 |
| 2026-09-30 | PRE-002 Cy bridge HIR conversion typing | 为 bridge part02 引入 `HirType` 返回契约、HIR 写入 Protocol 与属性收窄 | 保持 TypeFlow→HIR primitive/variant/container/callable 映射与 bootstrap 写入顺序 | part02 BasedPyright 0/0、Ruff；完整 Cy bridge 39 passed；全目录快照 5861 errors / 15731 warnings | 其他 fragment/engine/context、composition-root owner 与 PRE-013 仍待处理 |
| 2026-09-30 | Cy HIR context warning closeout | 显式收窄 `vars(cy)` 节点 inventory，移除 context 的 Any warning | 保持节点覆盖枚举和 optional Cy import 行为 | context BasedPyright/Ruff 0/0；全目录快照 5861 errors / 15730 warnings | 其余 TypeFlow 静态库存与最终门禁仍待处理 |
| 2026-09-30 | Cy bridge context diagnostics closeout | 消除 context 隐式拼接与 enforcement error 属性 warning | 保持 gate failure message 与异常类型行为 | context BasedPyright/Ruff 0/0；Cy bridge 39 passed；全目录快照 5861 errors / 15728 warnings | 其余 TypeFlow 静态库存与最终门禁仍待处理 |
| 2026-09-30 | PRE-002 fixture node parser contract | 显式建模 fixture mapping/iterable/assignment-target 边界并收紧递归返回类型 | 保持合法 fixture 的 Expr/Stmt/Pattern 构造和错误分支 | fixture_nodes 0 errors / 192 warnings；Ruff；14 passed / 204 subtests；全目录快照 5757 errors / 15705 warnings | fixture 动态字段 warnings、其他 fragment/engine/context 与最终门禁仍待处理 |
| 2026-09-30 | PRE-002 fixture runner contract | 为 run/function/module/class/interface fixture records 增加输入边界 helper，收紧 expectation checks | 保持 JSON fixture 语义、engine 调用顺序和诊断断言 | fixture_runner 0 errors / 9 warnings；Ruff；14 passed / 204 subtests；全目录快照 5688 errors / 15654 warnings | engine mixin/adapter fragment、动态 schema warnings 与最终门禁仍待处理 |

## 8. 例子程序规划与索引

例子应小而完整，并至少包含以下信息：

- 展示的语言特性或回归行为。
- 预期标准输出或预期诊断。
- 对应的 review 问题、测试或设计边界。
- 是否适合作为用户教程；纯内部 ABI 探针不混入用户示例。

计划路线：

| 编号 | 主题 | 建议内容 | 状态 | 路径 |
|---|---|---|---|---|
| EX-001 | 基础值语义 | 变量、函数、控制流与基础类型 | 待开始 | 待定 |
| EX-002 | overload 与泛型 | 静态决议和单态化的可观察行为 | 待开始 | 待定 |
| EX-003 | class 与协议 | 构造、方法、继承、协议调用 | 待开始 | 待定 |
| EX-004 | 容器生命周期 | list/dict/set 的值语义与元素析构 | 待开始 | 待定 |
| EX-005 | 引用模型 | ref、cref、vref 与所有权边界 | 待开始 | 待定 |
| EX-006 | variant 与 match | tag narrowing、穷尽分支与诊断 | 待开始 | 待定 |
| EX-007 | 异常处理 | raise、catch、finally 与 cleanup | 待开始 | 待定 |
| EX-008 | callable 与闭包 | 捕获、传递、返回和生命周期 | 待开始 | 待定 |

## 9. 下一步

### 2026-09-28 callable-storage gate source-probe 收口

- 修正模块化源码聚合后的门禁证据定位：Protocol stub 与真实实现分离，legacy callable 检查使用当前公开 reject helper，MIR variable/layout 与 variant helper 检查改为多行/真实 owner 语义匹配。
- 仅修改 `tools/compiler_gate_steps/` 的 gate 读取逻辑，不改变生产 codegen、MIR/LLVM ABI、zero-cost EH、payload ownership 或 cleanup 行为。
- 验证：目标 compileall、Ruff；callable-storage summary `passed=True`、失败项 0；相关 gate unit `4 passed / 91 deselected`。

1. 用 `examples/hello.cy` 建立 R0 的第一条纵向切片。
2. 先略读 `cyc/main.py` 识别 `run`、`ir`、`build` 三个外部模式，不在依赖产物细节中展开。
3. 以 `cyc/compiler.py::compile_file()` 为核心，逐项记录 HIR load、post-inference、TypeFlow gate、MIR lowering、
   LLVM codegen、优化和 residual check 的阶段契约。
4. 回看 `cyc/hir/modules.py` 的加载/缓存边界，再向后核对 `cyc/support.py` 中 JIT 与构建分叉。
5. 对照直接测试确认实际行为；只有在证据闭合后才登记问题或提出修改。
2026-09-30 完成 fixture state/effect/write contract 批次：为 policy 配置、effect/write tuple 解包、delete-item iterable 和 return-field effects 增加显式边界类型；不改变 fixture schema、effect ownership 或 TypeFlow 结果。目标 BasedPyright 无 errors（仅动态 schema warnings）、Ruff 与 `14 passed / 204 subtests` 通过；`basedpyright typeflow` 当前 `5657 errors / 15541 warnings`，engine/context 类型库存、composition-root session owner 和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-09-30 完成 TypeFlow engine host-contract 小批次：为 StopIteration detection、builtin keyword normalization 和 type-object invoke 增加最小 Protocol 协作边界，消除三个 mixin 的开放式宿主属性/方法误诊断；不改变 TypeFlow 语义。目标 BasedPyright 均为 0 errors、Ruff/compileall 通过，完整 TypeFlow `2129 passed / 383 subtests`；全目录快照为 `5649 errors / 15541 warnings`。其余 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 TypeFlow summary/method keyword host-contract 批次：为 summary joins 与 builtin method keyword normalization 引入最小 Protocol 协作边界，目标 BasedPyright 均为 0 errors，Ruff 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5637 errors / 15513 warnings`。其余 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 TypeFlow widening/helper contract 批次：为 widening policy 宿主状态和动态字典 marker 增加显式 Protocol/TypeGuard 边界；目标 BasedPyright 均为 0 errors，Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5625 errors / 15494 warnings`。其余 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 TypeFlow call-keyword host-contract 批次：为 builtin call keyword layout 增加最小 Protocol 和 generic 容器类型，保留 dict/zip/print/min-max 等关键字布局行为；目标 BasedPyright `0 errors / 13 warnings`，Ruff/compileall 和完整 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5613 errors / 15492 warnings`。其余 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 TypeFlow function-candidate session contract：将 specialization、function key、summary cache/active/seeded、return materialization 和 solver 依赖收窄到最小 Protocol；目标 BasedPyright 0 errors，Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5601 errors / 15482 warnings`。其他 engine/context 与 Cy composition-root owner、PRE-013 仍未完成。
2026-09-30 完成 reporting HIR adapter contract 批次：将 HIR→TypeFlow 适配结果从宽 object 收窄为 Stmt/ModuleDef/ClassDef/InterfaceDef，并同步修正 return-site 分析边界；目标 BasedPyright 0 errors，Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5590 errors / 15480 warnings`。其余 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 external summary declaration contract：为 external return 与 parameter/return/global write metadata 转换引入显式 Protocol，保持 summary effects、ownership 和状态迁移；目标 BasedPyright 0 errors，Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5574 errors / 15478 warnings`。其余 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 builtin sequence method host contract：为 copy/string/list/set/dict 早期 builtin dispatch 建立最小 Protocol 协作边界；目标 BasedPyright 0 errors，Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5558 errors / 15462 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 summary writes session contract：为 summary write/delete 提取建立最小 Protocol，并校验 child-delete field paths 的结构类型；目标 BasedPyright 0 errors，Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5542 errors / 15442 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 summary values host contract：为 `engine_summary_values.py` 建立 summary value/lvalue materialization 的最小宿主 Protocol，明确静态容器事实、字段路径、索引值、summary cache 与递归 materialization 协作边界；目标 BasedPyright 0 errors、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5524 errors / 15408 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 expected pattern host contract：为 `engine_expected_patterns.py` 建立 pattern expectation 的最小宿主 Protocol，明确 annotation resolution、type-object target、静态 expected binding、pattern helper 与 vref validation 协作边界；目标 BasedPyright 0 errors / 14 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5511 errors / 15382 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 call completion host contract：为 `engine_call_completion.py` 建立参数补全的最小宿主 Protocol，明确 variadic value、dynamic kwargs、默认值推导、静态 tuple/container facts 与 annotation narrowing 协作边界；目标 BasedPyright 0 errors / 29 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5492 errors / 15371 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 callable/index host contract：为 `engine_callable_and_index.py` 建立 callable generic/index analysis 的最小宿主 Protocol，明确 type resolver、generic binding、reference/index/slice inference、assignability 与 deallocated-region 检查边界；目标 BasedPyright 0 errors / 17 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5472 errors / 15349 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 set mutation host contract：为 `engine_set_mutation.py` 建立 static set mutation 的最小宿主 Protocol，明确静态 iterable/set facts、type-overlap、element materialization、lvalue assignment 与 container ownership facts 协作边界；目标 BasedPyright 0 errors / 47 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5452 errors / 15310 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 numeric comparison host contract：为 `engine_numeric_comparisons.py` 建立 numeric comparison/promotion 与 builtin keyword 的最小宿主 Protocol，并显式收窄 set equality key 与 integer literal narrowing；目标 BasedPyright 0 errors / 68 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5435 errors / 15318 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 type-object method host contract：为 `engine_type_object_method_values.py` 建立 type-object method dispatch 的最小宿主 Protocol，明确 type-object membership、interface/class dispatch、method layer、argument completion、generic specialization 与 static summary 协作边界；目标 BasedPyright 0 errors / 18 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5418 errors / 15292 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 callable literals host contract：为 `engine_callable_literals.py` 建立 lambda/local-function materialization 的最小宿主 Protocol，明确 callable site counters、lambda definition/capture registries、annotation resolution 与 contained-object ownership 协作边界；目标 BasedPyright 0 errors / 32 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5397 errors / 15275 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 method expected-types host contract：为 `engine_method_expected_types.py` 建立 builtin method expected-type 的最小宿主 Protocol，明确参数 projection、iterable/dict source annotation、container element/storage、dict key/value 与 receiver dispatch 协作边界；目标 BasedPyright 0 errors / 29 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5374 errors / 15203 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 string methods host contract：为 `engine_string_methods.py` 建立 string method/static-result 的最小宿主 Protocol，明确 index/bool validation、container site、iterable element/static facts 与 assignability 协作边界，并显式收窄 replace/expandtabs/trim/splitlines 静态常量；目标 BasedPyright 0 errors / 54 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5350 errors / 15214 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 value coercion host contract：为 `engine_value_coercion.py` 建立 value/type-object/callable coercion 的最小宿主 Protocol，明确 annotation/type assignability、class identity/MRO、lambda registry、callable candidate、numeric literal 和 ownership coercion 协作边界；目标 BasedPyright 0 errors / 37 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5324 errors / 15165 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 container helpers host contract：为 `engine_container_helpers.py` 建立 container storage/higher-order callable 的最小宿主 Protocol，明确 dict update、iterable element/static facts、lambda registry、argument completion、generic binding 与 declared-storage coercion 协作边界；目标 BasedPyright 0 errors / 30 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录快照为 `5297 errors / 15118 warnings`。其他 engine/context、composition-root owner 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 initialization host contract：为 `engine_initialization.py` 建立初始化阶段的最小宿主 Protocol，显式声明 policy、声明索引、模块/别名解析、函数注册、继承验证和 storage-annotation validation 协作边界；不改变声明注册顺序、类型别名解析、class/interface lookup 或 storage hashability 语义。目标 BasedPyright `0 errors / 115 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5269 errors / 15166 warnings`。剩余 engine/context contract、三大 composition-root session/collaborator、PRE-010 长函数与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-09-30 重新盘点此前暂缓的 `tools/`：`basedpyright tools` 当前为 `7166 errors / 8916 warnings`，主要集中在 `tools/compiler_gate_steps/` 历史 gate 脚本族；本轮仅登记库存，不进行无证据的机械类型改写，也不将 tools 误报为完成。
2026-09-30 完成 PRE-004 builtin method facts host contract：为 `engine_builtin_method_facts.py` 建立静态 list/set/dict mutation facts 的最小宿主 Protocol，明确静态容器读取、prefix/tail ownership、storage coercion、动态 key/remove、排序和事实替换协作边界；同时收窄 list-prefix remove 与 dict dynamic-remove 局部类型。目标 BasedPyright `0 errors / 146 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5133 errors / 15014 warnings`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 sequence mutation host contract：为 `engine_sequence_mutation.py` 建立静态 sequence mutation 的最小宿主 Protocol，明确 list/prefix 事实、切片边界、sized iterable、callable sort、search 和 container replacement 协作边界；同时显式建模可比较常量与 list-prefix 四元组结果。目标 BasedPyright `0 errors / 24 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5105 errors / 14979 warnings`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 static container facts host contract：为 `engine_static_container_facts.py` 建立静态 iterable/dict/range/sequence facts 的最小宿主 Protocol，明确 child ownership facts、静态长度/迭代、dict remove/update marker、range search 与自定义 `__len__` summary 协作边界；不改变静态事实、动态 marker、长度推导或 ownership 语义。目标 BasedPyright `0 errors / 68 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5077 errors / 14949 warnings`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 iterator values host contract：为 `engine_iterator_values.py` 建立 enumerate/zip/lazy-iterator value materialization 的最小宿主 Protocol，明确 iterable/prefix/tail child facts、tuple materialization、ownership 集合和 lazy effect batch 截断协作边界；对 `LazyIteratorEffect` 的历史 object payload 做类型收窄。目标 BasedPyright `0 errors / 87 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5048 errors / 14917 warnings`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 conditional boolops host contract：为 `engine_conditional_boolops.py` 建立 conditional/short-circuit boolop 的最小宿主 Protocol，明确 condition refinement、statement inference、bool-like validation、类型可赋值判断和动态 `**kwargs` storage 协作边界；同时收窄动态 dict storage annotation。目标 BasedPyright `0 errors / 29 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5021 errors / 14836 warnings`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 pattern values host contract：为 `engine_pattern_values.py` 建立 tuple/class pattern value analysis 的最小宿主 Protocol，明确 literal/type narrowing、runtime storage candidates、class MRO/field lookup、annotation resolution、field access 和 total-pattern 判定协作边界；不改变 pattern match、field binding、常量匹配或诊断语义。目标 BasedPyright `0 errors / 59 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `4993 errors / 14821 warnings`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 analysis orchestration host contract：为 `engine_analysis.py` 建立公开分析入口、模块环境初始化和异常路由的最小宿主 Protocol，明确 modules/current-module、summary/module-env cache、CFG analysis、policy/lowering validation、StopIteration detection 与 exception surface lookup 协作边界；不改变 module initialization、CFG propagation、exception routing 或 diagnostics 语义。目标 BasedPyright `0 errors / 46 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `4959 errors / 14776 warnings`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 仍未完成。
2026-09-30 完成 PRE-004 condition effects host contract：为 `engine_condition_effects.py` 建立条件 refinement、bool-like/StopIteration effect、iterable consumption、equality/identity narrowing 与 statement inference 的最小宿主 Protocol；仅收紧宿主协作边界，不改变 branch reachability、异常 effect 或 payload/ownership 语义。目标 BasedPyright `0 errors / 41 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `4927 errors / 14738 warnings`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 仍未完成。
2026-09-30 重新启用 PRE-004 feature ownership gate：HIR/MIR/codegen ownership manifest 与 composition-root/feature import boundary 审计通过，`findings=[]`；ownership unit `2 passed`，工具 compileall/Ruff 通过。该门禁通过不代表三大 composition-root 的完整 session/collaborator 迁移已完成。
2026-09-30 完成 PRE-008 TypeFlow function-parameter model boundary：将 `FunctionParam` 下沉到 `typeflow/model.py`，保留 `typeflow.functions.FunctionParam` 兼容导出，消除 `functions ↔ model` 静态导入环；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14738 warnings`。其余 engine/context、composition-root owner 与 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-011 metadata adapter boundary：在 `typeflow/adapters/metadata.py` 集中动态属性读取边界，将 `getattr` 结果收窄为 `object`，保留跨版本 HIR 元数据兼容行为；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14737 warnings`。
2026-09-30 完成 PRE-011 HIR report selection narrowing：收紧 `reporting_hir_selection.py` 的 function-name 非空 contract，移除冗余 fallback/比较；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14736 warnings`。
2026-09-30 完成 PRE-011 dynamic dictionary marker narrowing：收紧 `engine_helpers.py` 的 dynamic-dict marker TypeGuard，移除未知 tuple 元素与冗余 cast 诊断，保持 marker 编码/识别语义；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14729 warnings`。
2026-09-30 完成 PRE-011 TypeKey resolver annotations：为 `TypeKey.__str__` 标注 `@override`，显式声明 `TypeAliasResolver.aliases`，消除隐式覆盖和未标注类属性告警；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照保持 `4926 errors / 14729 warnings`。
2026-09-30 完成 PRE-004 type-object invoke collaborator boundary：为私有 signature/call resolver 协作者增加局部 `reportPrivateUsage` 边界说明，保持 type-object 候选与构造调用语义；目标 Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14727 warnings`。
2026-09-30 完成 PRE-004 widening policy collaborator boundary：为 widening bound、variant policy 与 diagnostic append 的私有协作者调用补充局部边界说明，保持 widening/policy/lowering validation 语义；目标 Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14723 warnings`。
2026-09-30 完成 PRE-004 builtin method kwargs boundary：收紧 dict/list builtin keyword 协作者边界，补齐私有 resolver 局部说明并消除隐式字符串拼接；保持 keyword signature、动态 kwargs、sort/update 参数布局和诊断语义；目标 Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14704 warnings`。
2026-09-30 完成 PRE-004 function candidate collaborator boundary：明确 specialization、summary cache、recursive solve 与 return materialization 的私有协作者边界，保持递归 summary/seeded summary/fallback return 语义；目标 Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14692 warnings`。
2026-09-30 完成 PRE-011 tool-ignore reason closure：为本轮五个 TypeFlow collaborator Protocol 文件中的局部 `pyright` 忽略标注补充中文边界原因，TypeFlow coding-standard 子审计的 unexplained-tool-ignore 已清零；目标 Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，静态快照保持 `4926 errors / 14692 warnings`。
2026-09-30 完成 PRE-013 TypeFlow strict formatting closure：统一本轮 Protocol/adapter/fixture 文件长签名与长文案格式，补齐 host Protocol 公共契约 docstring，局部 pyright 忽略均具备中文原因；全仓 Python coding-standard strict `876 modules / 0 findings`，目标 Ruff/BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，静态快照为 `4926 errors / 14692 warnings`。该结果不等于 engine/context 类型债务、composition-root owner 或 ABI/LLJIT/native 最终长测完成。
2026-09-30 范围决定更新：用户确认此前暂缓的 `typeflow/` 与 `tools/` 重新纳入人工 Review 前收口范围。
后续按“批量可验证规范/类型边界 → composition-root session/collaborator → 最终 ABI/LLJIT/native gate”
推进；已有 coding-standard strict 全绿不等价于这些结构和最终门禁已完成。

2026-09-30 完成 PRE-002 sequence methods host contract：为 `engine_sequence_methods.py` 建立最小
`_SequenceMethodsHost` Protocol，并为 sequence builtin 分派入口显式标注宿主协作边界；不改变 dispatch、
静态容器事实、mutation、ownership 或诊断语义。目标 BasedPyright `0 errors`、Ruff/compileall 与
coding-standard strict `876 modules / 0 findings` 通过；完整 TypeFlow `2129 passed / 383 subtests`。
文件仍有 129 条 warning，主要是私有协作者访问和历史表达式告警，尚不代表全仓类型门禁完成。

2026-09-30 完成 PRE-002 control-flow host contract：为 `engine_control_flow.py` 建立 `_ControlFlowHost`
Protocol，并将 CFG `Edge` 收窄为公共模型类型；不改变 block transfer、loop widening 或 StopIteration
效果。目标 BasedPyright `0 errors / 77 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 和 TypeFlow `2129 passed / 383 subtests` 通过；两个宿主批次后 TypeFlow
静态快照为 `4715 errors / 14450 warnings`。
2026-09-30 完成 PRE-002 membership conditions host contract：为 `engine_membership_conditions.py` 建立
`_MembershipConditionsHost` Protocol，明确 access refinement、membership/issubclass/type-object identity
协作边界，不改变条件收窄和诊断行为。目标 BasedPyright `0 errors / 80 warnings`、Ruff/compileall、
coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；三批后
TypeFlow 静态快照为 `4632 errors / 14334 warnings`。
2026-09-30 完成 PRE-002 summary effects host contract：为 `engine_summary_effects.py` 建立最小宿主 Protocol，
明确 summary binding/materialization、index/field facts、delete/cleanup 协作边界；不改变 effect application
顺序、ownership 或 cleanup 语义。目标 BasedPyright `0 errors / 77 warnings`、Ruff/compileall、
coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；四批后
TypeFlow 静态快照为 `4551 errors / 14242 warnings`。
2026-09-30 完成 PRE-002 condition flow host contract：为 `engine_condition_flow.py` 建立最小宿主 Protocol，
明确 summary cache、方法特化、条件 refinement、CFG block/loop widening 协作边界；不改变分支可达性和
summary 状态语义。目标 BasedPyright `0 errors / 76 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；五批后 TypeFlow 静态快照为
`4471 errors / 14098 warnings`。
2026-09-30 完成 PRE-002 expression StopIteration host contract：为 `engine_expression_stop_iteration.py` 建立
最小宿主 Protocol，明确 type-object/operator/iterator/pattern/assignment-prefix 协作边界；保持 StopIteration
风险与 zero-cost EH effect 语义。目标 BasedPyright `0 errors / 93 warnings`、Ruff/compileall、
coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；六批后
TypeFlow 静态快照为 `4392 errors / 14002 warnings`。
2026-09-30 完成 PRE-002 numeric builtins host contract：为 `engine_numeric_builtins.py` 建立最小宿主 Protocol，
明确 round/pow/divmod、allocation、abs/hash/len/str expected-type 协作边界；不改变 overload 筛选、返回
注解或诊断。目标 BasedPyright `0 errors / 89 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；七批后 TypeFlow 静态快照为
`4313 errors / 13926 warnings`。
2026-09-30 完成 PRE-002 StopIteration prefix host contract：为 `engine_stop_iteration_prefix.py` 建立最小宿主
Protocol，明确 call/method/invoke/constructor、条件、operator、index 与 assignment prefix effect 协作边界；
保持递归顺序、StopIteration prefix effect 和 zero-cost EH 语义。目标 BasedPyright `0 errors / 113 warnings`、
Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests`
通过；八批后 TypeFlow 静态快照为 `4236 errors / 13806 warnings`。
2026-09-30 完成 PRE-002 StopIteration calls host contract：为 `engine_stop_iteration_calls.py` 建立最小宿主
Protocol，明确 builtin call、iterator next/iter、lazy batch、summary effect 与 callable dispatch 协作边界；
保持 StopIteration 风险、iterator cleanup 和 effect application 语义。目标 BasedPyright `0 errors / 83 warnings`、
Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests`
通过；九批后 TypeFlow 静态快照为 `4163 errors / 13673 warnings`。
2026-09-30 完成 PRE-002 summary solver host contract：`engine_summary_solver.py` 通过组合已有 analysis、
initialization、summary join/write 与 external-summary contract，显式声明 convergence 状态和协作者边界；保持
summary 迭代、effect merge、return metadata 和 parameter placeholder 语义。目标 BasedPyright `0 errors /
82 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与完整 TypeFlow `2129 passed /
383 subtests` 通过；TypeFlow 全目录静态快照降至 `4092 errors / 13471 warnings`。其余 TypeFlow/tools 类型债务、
三大 composition-root 完整 session/collaborator 迁移和 PRE-013 最终门禁继续登记为未完成。
2026-09-30 完成 PRE-002 expected expression host contract：`engine_expected_expression.py` 以显式宿主 Protocol
声明 expected-type 传播涉及的 lambda/local function、call/method、pattern、container literal、generic receiver
与 type-object 协作；保持表达式分派、环境 join 和诊断语义。目标 BasedPyright `0 errors / 90 warnings`、
Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与完整 TypeFlow `2129 passed / 383 subtests`
通过；TypeFlow 全目录静态快照降至 `4023 errors / 13366 warnings`。其余类型债务、composition-root owner
迁移和 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 reference assignment host contract：`engine_reference_assignment.py` 以显式宿主
Protocol 声明 ref/cref 写入、index assignability、lvalue target recovery 与 field/index mutation 协作；保持
可写性校验、payload/ownership 事实和 effect-parameter 记录语义。目标 BasedPyright `0 errors / 94 warnings`、
Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3679 errors / 12955 warnings`。`tools/`、composition-root 完整迁移和 PRE-013 最终 ABI/LLJIT/native
门禁仍未完成。
2026-09-30 完成 PRE-002 field assignment host contract：`engine_field_assignment.py` 以显式宿主 Protocol
声明字段/索引写入、静态容器事实、expected value 推导与 parameter write fact 协作；保持 storage、slice/index
assignability 和 mutation 语义。目标 BasedPyright `0 errors / 81 warnings`、Ruff/compileall 与完整 TypeFlow
`2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `3614 errors / 12882 warnings`。`tools/`、
composition-root 完整迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-09-30 完成 PRE-002 tools ownership gate closure：ownership manifest、composition-root 反向导入、
具体 feature 跨边界导入和 host-mixin 审计通过，相关单元测试 `2 passed`；全仓 coding-standard strict 保持
`876 modules / 0 findings`。`tools/` BasedPyright 仍有 `7166 errors / 8916 warnings / 96 files`，动态
脚本类型债务暂保留，不在本轮进行高风险批量重写；PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-09-30 完成 PRE-002 expression inference host contract：`engine_expression_inference.py` 以显式宿主 Protocol
声明 call/method、literal、reference/lvalue、pattern、index、star-argument、allocation 与 effect 协作；保持
表达式分派、环境传播和 ownership/异常 effect 语义。目标 BasedPyright `0 errors / 110 warnings`、Ruff/compileall、
coding-standard strict `876 modules / 0 findings` 与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow
全目录静态快照降至 `3878 errors / 13199 warnings`。其余类型债务、composition-root owner 迁移和 PRE-013
最终门禁仍未完成。

### 2026-10-05 PRE-002 MIR tuple metadata typing

为 tuple loop/subscript 的 callable-storage child ABI 列表补齐显式元素类型，消除 10 条 Unknown member/variable/argument
warning；目标 Ruff、compileall、BasedPyright error gate 通过，相关 MIR lower/EH/lvalue/assignment 回归保持
`171 passed / 21 subtests`。不改变 payload ownership、CFG 或 ABI；其余 MIR protected-use 库存、完整 composition-root/session
迁移和 PRE-013 最终门禁仍未完成。

2026-09-30 完成 PRE-004 class layout host contract：新增 `class_codegen_host` 静态 contract，明确 HIR class map、
callable-storage metadata、field layout 与 LLVM type provider；`classes.py` 不再依赖开放式 `self`，LLVM composition
root 在调用边界适配。目标 BasedPyright `0 errors / 1 warning`，Ruff/compileall、compiler coding-standard
`521 modules / 0 findings` 通过；class value/field assignment 精准集成 `26 passed`。其余大模块与 PRE-013 最终门禁仍未完成。

2026-09-30 完成 PRE-004 function body/declaration contract：补齐 `FunctionCodegenHost` 的 return/reference/receiver/
parameter layout 方法，并显式声明逐函数 builder/cache/EH 状态生命周期；MIR HIR-type 与 backend function value 仅在
消费边界收窄。body/declaration BasedPyright 均 `0 errors`，Ruff/compileall、compiler coding-standard
`521 modules / 0 findings` 与 function structure `6 passed / 7 subtests` 通过。provider 签名统一与 PRE-013 仍未完成。
2026-09-30 完成 PRE-002 iterable calls host contract：`engine_iterable_calls.py` 以显式宿主 Protocol 声明
iterable builtin、iterator、print/zip marker 与 reduction 协作；保持 sorted/next/bool/sum 的静态事实、
ownership 子事实和异常语义。目标 BasedPyright `0 errors / 86 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3811 errors / 13113 warnings`。其余类型债务、composition-root owner 迁移和 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 method effects host contract：`engine_method_effects.py` 以显式宿主 Protocol 声明
builtin mutation/read、method-layer dispatch、summary materialization、StopIteration、cleanup 与 parameter
mutation 协作；保持 receiver 分派、环境 join 和异常 effect 语义。目标 BasedPyright `0 errors / 65 warnings`、
Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与完整 TypeFlow `2129 passed / 383 subtests`
通过；TypeFlow 全目录静态快照降至 `3953 errors / 13268 warnings`。其余类型债务、composition-root owner
迁移和 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 primitive methods host contract：`engine_primitive_methods.py` 以显式宿主 Protocol 声明
primitive operator、dict type-object、container/iterator constructor 协作；保持 numeric/operator 检查、静态
dict entries、range/len 验证和 iterator child/lazy-effect 语义。目标 BasedPyright `0 errors / 76 warnings`、
Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与完整 TypeFlow `2129 passed / 383 subtests`
通过；TypeFlow 全目录静态快照降至 `3744 errors / 13025 warnings`。其余类型债务、composition-root owner
迁移和 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 method values host contract：`engine_method_values.py` 以显式宿主 Protocol 声明
receiver dispatch、builtin/type-object call、generic specialization、summary materialization 与 readonly
mutation 协作；保持 method layer 顺序、interface fallback、参数补全和 cref 语义。目标 BasedPyright
`0 errors / 60 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow
全目录静态快照降至 `3550 errors / 12789 warnings`。其余 tools/composition-root 与 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 builtin call effects host contract：`engine_builtin_call_effects.py` 以显式宿主
Protocol 声明 builtin dispatch、iterable consumption、StopIteration prefix、summary effect 与 unknown
external call 协作；保持 builtin effect 顺序、ownership 与 zero-cost EH 语义。目标 BasedPyright
`0 errors / 59 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow
全目录静态快照降至 `3487 errors / 12698 warnings`。其余 tools/composition-root 及 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 builtin method effects host contract：`engine_builtin_method_effects.py` 以显式
宿主 Protocol 声明 builtin mutation/read、method-layer dispatch、iterable consumption、summary materialization
与 dictionary type boundary 协作；保持 receiver mutation、静态 facts、StopIteration 和 ownership 语义。目标
BasedPyright `0 errors / 60 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；
TypeFlow 全目录静态快照降至 `3424 errors / 12600 warnings`。其余 tools/composition-root 及 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 callable StopIteration host contract：`engine_callable_stop_iteration.py` 以显式
宿主 Protocol 声明 method/invoke/callable value/type-object 的 StopIteration 风险协作；保持 generic
specialization、显式 raise 扫描、lambda effect 和 zero-cost EH 判定语义。目标 BasedPyright `0 errors /
71 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照
降至 `3361 errors / 12472 warnings`。其余 tools/composition-root 及 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 summary binding host contract：`summary_effect_binding_phase.py` 以显式宿主
Protocol 声明 summary binding、global/captured write、field/index delete、static fact 与 deleted-region
物化协作；保持 effect 顺序、maybe-delete、ownership 和 cleanup 语义。目标 BasedPyright `0 errors / 62 warnings`、
Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3298 errors / 12372 warnings`。其余 tools/composition-root 及 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-013 collaborator contract formatting gate：修复本轮新增 Protocol 的 6 条超长行，
恢复全仓 Python coding-standard strict `876 modules / 0 findings`；Ruff/compileall 与 ownership audit 均通过，
不改变 TypeFlow 行为或 effect/ownership 边界。
随后修复 container constructors Protocol 的 2 条超长行，coding-standard strict 继续保持 `876 modules / 0 findings`。
2026-09-30 完成 PRE-002 binding facts host contract：`engine_binding_facts.py` 以显式宿主 Protocol 声明
binding refinement、runtime type/hasattr 分支、parameter effect 与 nested field/index fact 协作；保持
TypeEnv 收窄、effect stack、delete path 和 ownership 语义。目标 BasedPyright `0 errors / 67 warnings`、
Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3236 errors / 12258 warnings`。其余 tools/composition-root 及 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 named call effects host contract：`engine_named_call_effects.py` 以显式宿主 Protocol
声明 named/external call、type-object constructor/method、callback invoke 与 deleted-region 协作；保持
keyword normalization、summary、StopIteration、escape 和 cleanup 语义。目标 BasedPyright `0 errors / 60 warnings`、
Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3175 errors / 12177 warnings`。其余 tools/composition-root 及 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 container constructors host contract：`engine_container_constructors.py` 以显式
宿主 Protocol 声明 list/set/tuple/dict constructor、静态 entries、dynamic expansion 与 ownership facts 协作；
保持类型推导、hashable 校验、常量合并和 contained-object 语义。目标 BasedPyright `0 errors / 61 warnings`、
Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3116 errors / 12088 warnings`。其余 tools/composition-root 及 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 access conditions host contract：`engine_access_conditions.py` 以显式宿主 Protocol
声明 field/index/deref 的 isinstance、type-is、hasattr 与 callable refinement 协作；保持分支收窄、static
index facts、ref/lvalue 写回和属性判定语义。目标 BasedPyright `0 errors / 77 warnings`、Ruff/compileall 与
完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `3058 errors / 11961 warnings`。
其余 tools/composition-root 及 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 binary effects host contract：`engine_binary_effects.py` 以显式宿主 Protocol 声明
binary/reflected overload、membership、sequence/iterator cursor 与 StopIteration effect 协作；保持 operator
dispatch、unknown external policy、ownership/cursor rewrite 和 zero-cost EH 语义。目标 BasedPyright
`0 errors / 51 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录
静态快照降至 `3000 errors / 11880 warnings`。其余 tools/composition-root 及 PRE-013 最终门禁仍未完成。
2026-09-30 完成 PRE-002 method surface host contract：method receiver/attribute surface、interface/class lookup、
type-object dispatch 与 summary materialization 模块改用显式宿主协作协议；保持 cref readonly mutation、builtin
attribute surface、method summary 和 ownership/异常语义。目标 BasedPyright `0 errors / 65 warnings`、Ruff/compileall
与完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `2942 errors / 11814 warnings`。
adapter/tools 类型债务、composition-root owner 迁移、长函数和最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 expected index and iterable effects host contracts：expected index/slice/constructor/call
与 iterable consumption/bool reduction 模块改用显式宿主协作协议；保持静态容器 facts、iterator cursor、callback
StopIteration、ownership 和 zero-cost EH 语义。目标模块 BasedPyright 均为 `0 errors`（`67`、`57` warnings），
完整 TypeFlow `2129 passed / 383 subtests`、coding-standard strict `876 modules / 0 findings` 通过；全目录静态
快照降至 `2774 errors / 11633 warnings`。adapter/tools/composition-root 及最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 type assignability host contract：结构化 type assignability、callable variance、interface
constraint、type-object identity 与 TypeSet narrowing 模块改用显式宿主协作协议；保持 invariant storage、
generic callable binding、interface dispatch 和 effect-subset 语义。目标 BasedPyright `0 errors / 85 warnings`、
Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 与 coding-standard strict `876 modules / 0 findings`
通过；TypeFlow 静态快照降至 `2711 errors / 11542 warnings`。adapter/tools/composition-root 及最终 ABI/LLJIT/
native 门禁仍待处理。
2026-09-30 完成 PRE-002 runtime type values host contract：runtime type query、isinstance/issubclass、callable、
hash、hasattr 与 literal-pattern value 模块改用显式宿主协作协议；保持 class/interface dispatch、classinfo 容器、
hash summary、literal matching 和 ownership 语义。目标 BasedPyright `0 errors / 53 warnings`、Ruff/compileall、
完整 TypeFlow `2129 passed / 383 subtests` 与 coding-standard strict `876 modules / 0 findings` 通过；TypeFlow
静态快照降至 `2656 errors / 11466 warnings`。StopIteration carrier、adapter/tools/composition-root 及最终
ABI/LLJIT/native 门禁仍待处理。

2026-10-01 PRE-009 MIR tuple subscript closure：tuple 的静态/动态值下标、动态 index block dispatch、动态 lvalue
address 以及 callable-storage projection 已迁入 `cyc/mir/tuple_subscripts.py`；`tuple_contract.py` 以窄 Protocol
明确 fragment 与 MirLowerer 的查询/IR 能力边界，`tuples.py` 继续负责比较与 tuple element address 基础 helper。
不改变 tuple trap、variant coercion、ref/lvalue ownership、callable-storage ABI 或 MIR block 顺序。三个模块
BasedPyright `0/0`、Ruff/compileall、coding-standard `899/0`、feature ownership passed，tuple integration `59 passed`。
其余大模块、composition-root 完整 session/collaborator 与 PRE-013 最终 ABI/LLJIT/native 门禁仍待处理。

2026-10-01 HIR expression constructor/reference closure：`builder_expressions.py` 的 constructor/type-query 与
reference/cast grammar family 已分别迁入 `builder_constructor_expressions.py`、`builder_reference_expressions.py`，主
builder 继续负责 trailer、argument、assignment 和基础运算折叠；HIR 节点与错误语义保持不变。原模块 619→477 行，
coding-standard `897/0`，Ruff/compileall、scope/container 精准回归 `102 passed / 264 deselected`、feature ownership
audit passed。其余 expression family 与最终门禁仍待处理。
2026-09-30 完成 PRE-002 allocation calls host contract：alloc/dealloc、slice、iterator protocol、named builtin
call 与 keyword normalization 模块改用显式宿主协作协议，并收紧 slice 常量边界类型；保持 allocation generation、
ownership facts、builtin dispatch 与 unknown-external policy 语义。目标 BasedPyright `0 errors / 60 warnings`、
Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests`、coding-standard strict `876 modules / 0 findings`
与 ownership audit `passed=true` 均通过；TypeFlow 静态快照降至 `2886 errors / 11783 warnings`。adapter/tools/
composition-root 及最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 variant type values host contract：variant construction、unsafe cast、type reflection、
generic annotation substitution 与 constructor-effect 模块改用显式宿主协作协议；保持 payload ownership、unsafe
cast reference checks、generic bounds、cleanup 与 type-is 语义。目标 BasedPyright `0 errors / 64 warnings`、
Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests`、coding-standard strict `876 modules / 0 findings`
与 ownership audit `passed=true` 通过；TypeFlow 静态快照降至 `2494 errors / 11273 warnings`。StopIteration
carrier、adapter/tools/composition-root 及最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 placement values host contract：placement new/array、constructor summary、lvalue target
与 generic class-value binding 模块改用显式宿主协作协议；保持 ref/lvalue ownership、allocation identity、
constructor effects、generic bounds 与 placement ABI 语义。目标 BasedPyright `0 errors / 74 warnings`、Ruff/compileall、
完整 TypeFlow `2129 passed / 383 subtests`、coding-standard strict `876 modules / 0 findings` 与 ownership audit
`passed=true` 通过；TypeFlow 静态快照降至 `2548 errors / 11317 warnings`。StopIteration carrier、adapter/tools/
composition-root 及最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 aggregate builtins host contract：filter/abs/round/min-max、lazy iterator effect、callback
与 static iterable facts 模块改用显式宿主协作协议，并收紧 round 常量类型边界；保持 builtin 结果、child facts、
callback ownership 与异常语义。目标 BasedPyright `0 errors / 58 warnings`、Ruff/compileall、完整 TypeFlow
`2129 passed / 383 subtests`、coding-standard strict `876 modules / 0 findings` 与 ownership audit `passed=true`
通过；TypeFlow 静态快照降至 `2602 errors / 11403 warnings`。StopIteration carrier、adapter/tools/composition-root
及最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 tools ownership audit contract：收紧 `tools/audit_compiler_feature_ownership.py` 的
manifest payload、AST import 行号与 CLI namespace 类型边界；不改变 ownership/import-policy 审计结果。目标
BasedPyright `0 errors / 0 warnings`、Ruff/compileall、ownership 单测 `2 passed` 与 ownership audit `passed=true`
通过。该批次只覆盖门禁脚本本身，其余 tools 类型债务、动态访问和 facade 清理仍待完成。

2026-09-30 完成 PRE-002 literal pattern host contract：literal/tuple pattern、deref/field/index refinement、静态容器 facts 与环境写回模块改用显式宿主协作协议；保持分支收窄、常量传播、ref/lvalue ownership 与异常语义。目标 BasedPyright `0 errors / 50 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `2337 errors / 11033 warnings`。adapter/StopIteration carrier、其余 tools 类型债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 call expected types host contract：constructor/method dispatch、type-object construction、iterable/container expected annotations 与 keyword normalization 模块改用显式宿主协作协议；保持 overload 选择、泛型 substitution、静态容器 facts 与 ownership 语义。目标 BasedPyright `0 errors / 55 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `2285 errors / 10966 warnings`。adapter/StopIteration carrier、其余 tools 类型债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 lazy iterator callback host contract：lazy source/callback effects、StopIteration detection、constructor/function call probing 与 argument-group ownership 模块改用显式宿主协作协议；对 value-domain object carrier 做边界转换，保持 lazy consumption、callback effects 与 zero-cost EH 语义。目标 BasedPyright `0 errors / 54 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `2233 errors / 10902 warnings`。adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 scalar builtin host contract：pow/divmod/ord/chr/print、primitive constructors、class overload 与静态常量推导模块改用显式宿主协作协议；仅收紧比较键、pow/chr 常量边界，保持数值结果、overload 选择、错误语义与 ownership。目标 BasedPyright `0 errors / 49 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `2188 errors / 10882 warnings`。adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-013 TypeFlow contract formatting gate：收口本轮三个宿主 Protocol 的 100 列规范；coding-standard strict `876 modules / 0 findings`、Ruff 与目标 BasedPyright（合计 `0 errors / 159 warnings`）保持通过，无运行时或 ABI 变化。

2026-09-30 完成 PRE-002 map/filter host contract：map/filter lazy iterator、静态 entries、prefix child facts、predicate truth 与 callback effects 模块改用显式宿主协作协议；收紧 iterable length/lazy effect 类型边界，保持 lazy consumption、contained-object ownership 与 StopIteration 语义。目标 BasedPyright `0 errors / 71 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings`、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `2137 errors / 10805 warnings`。adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 reference values host contract：ref/cref/vref/uref、field/index lvalue、deref、interface target compatibility 与 deallocated-region checks 模块改用显式宿主协作协议；保持 borrow/lvalue ownership、vref runtime compatibility、cleanup 与 ABI 语义。目标 BasedPyright `0 errors / 67 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings`、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `2087 errors / 10756 warnings`。adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 ref/iterator values host contract：reference-like read、iterator protocol、`__iter__`/`__next__` summary、StopIteration effect 与 contained-object propagation 模块改用显式宿主协作协议；保持 ref ownership、iterator cursor、cleanup 与 callback effects 语义。目标 BasedPyright `0 errors / 42 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings`、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `2031 errors / 10633 warnings`。adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 call effects host contract：参数 mutation/consume/delete/escape、callable capture borrow、user-call overload、泛型 invariant variant branches 与 summary materialization 模块改用显式宿主协作协议；修正 branch candidate 类型收窄与 current-module 状态写回，保持 ownership、cleanup、effect 与泛型 dispatch 语义。目标 BasedPyright `0 errors / 57 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings`、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `1982 errors / 10552 warnings`。adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 callable values host contract：callable invoke/storage、type-object invoke、lambda summary、generic callable binding、effect materialization 与 stop-iteration filtering 模块改用显式宿主协作协议；保持 callable ABI、summary ownership、unknown-external policy 与 constructor dispatch 语义。目标 BasedPyright `0 errors / 58 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings`、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `1934 errors / 10466 warnings`。adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 interface relation contracts：class/interface relations 与 interface validation 模块改用显式宿主协作协议，覆盖 MRO、associated type、signature/effect validation 与 soft-interface fallback；保持接口判定、泛型绑定、effects、ownership 与 zero-cost EH 语义。目标 BasedPyright 分别为 `0 errors / 90 warnings` 与 `0 errors / 83 warnings`，Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至 `2390 errors / 11153 warnings`。此前暂缓的 `typeflow/`、`tools/` 已恢复纳入范围，但 adapter/StopIteration carrier、tools 类型债务、composition-root 解耦、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 dict/index values host contract：slice/index 分派、静态 list/tuple/dict facts、
dynamic dict marker 与 popitem tuple 模块改用显式宿主协作协议；保持容器索引错误、静态 key 匹配、引用读取、
ownership 与 local-ref 语义。目标 BasedPyright `0 errors / 49 warnings`、Ruff/compileall、完整 TypeFlow
`2129 passed / 383 subtests` 与 coding-standard strict `876 modules / 0 findings` 通过；TypeFlow 全目录静态
快照降至 `1883 errors / 10380 warnings`。此前暂缓的 `typeflow/`、`tools/` 已恢复纳入范围；adapter、
StopIteration carrier、tools 其余静态债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 StopIteration carrier host contract：carrier/edge 风险传播、条件与表达式扫描、
len/next、sequence assignment 与 summary effect 应用模块改用显式宿主协作协议；保持 StopIteration 风险保守性、
prefix effect、iterator cursor、summary ownership 与 zero-cost EH 语义。目标 BasedPyright `0 errors / 116
warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 与 coding-standard strict `876 modules /
0 findings` 通过；TypeFlow 全目录静态快照降至 `1835 errors / 10405 warnings`。adapter、tools 其余静态债务、
composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 iterable builtins host contract：min/max、map/filter、zip、iter、enumerate 与 bool
reduction 的 expected annotation 推导模块改用显式宿主协作协议，并收紧 keyword expected map 类型；保持 builtin
参数布局、泛型元素推导、callable signature 与 iterable ownership 语义。目标 BasedPyright `0 errors / 38
warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 与 coding-standard strict `876 modules /
0 findings` 通过；TypeFlow 全目录静态快照降至 `1793 errors / 10264 warnings`。adapter、tools 其余静态债务、
composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 sequence values host contract：静态 tuple/list/dict entries、prefix tail child facts、
sequence `__getitem__` 推导与 StopIteration/summary effects 模块改用显式宿主协作协议，并收紧 prefix ownership
fact 的字符串边界；保持 index dispatch、容器常量、引用读取、contained-object 与 summary cleanup 语义。目标
BasedPyright `0 errors / 95 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 与
coding-standard strict `876 modules / 0 findings` 通过；TypeFlow 全目录静态快照降至 `1757 errors / 10212 warnings`。
adapter、tools 其余静态债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 收口 PRE-002 literal/pattern host contract：`typeflow/engine_literals_and_patterns.py` 增加最小
`_LiteralPatternHost` 协作协议，覆盖模式绑定、literal 构造、静态容器 facts 和 hashability 检查；运行时 MRO、
常量折叠、类型收窄、payload ownership 与 cleanup 保持不变。验证为 Ruff、目标 BasedPyright `0 errors / 65 warnings`、
TypeFlow `2129 passed / 383 subtests`；提交 `b25da5d0`。全目录 TypeFlow 静态快照为 `21 errors / 8004 warnings`，
剩余为 composition-root 协议 self 绑定、reporting 导入环与少量 object 边界，记录为后续结构债务。

2026-09-30 完成 PRE-002 engine API/reporting contract：新增 `typeflow/engine_api.py` 的
`TypeFlowEngineAPI`/`TypeFlowEngineFactory`，将 fixture、incremental session 和 HIR reporting 与具体
TypeFlow mixin MRO 解耦；reporting 结果模型迁入 `reporting_models.py`，类型关系实现迁入
`reporting_type_relation.py`，收窄 facade 与职责分片的导入边界。Ruff、compileall 与相关 TypeFlow 测试
`2163 passed / 587 subtests` 通过；全目录 BasedPyright 降至 `2 errors / 7951 warnings`，仅剩
`abstract_value`/value-domain/operations 导入环，未以 suppression 掩盖。

2026-09-30 完成 PRE-002 value metadata domain：新增 `typeflow/value_metadata.py`，集中拥有抽象值共享的
常量、`TypeCertainty` 与 `LazyIteratorEffect`；`value_domain.py` 仅保留兼容转口，解除
`abstract_value → value_operations → value_domain → abstract_value` 导入环。lazy-iterator 在进入
`AbstractValue` 消费边界时使用局部显式 `cast`，保持 payload/ownership/StopIteration/cleanup 语义。
验证：BasedPyright `typeflow` `0 errors / 7947 warnings`、Ruff、compileall、TypeFlow `2163 passed /
587 subtests`；提交 `8324724c`。

2026-09-30 完成 PRE-001 handwritten coding-standard closure：对新增/迁移的 TypeFlow adapter、engine API、
reporting contract 执行安全 Ruff format，补齐 Protocol 公开入口中文 Docstring；全仓手写 Python strict
coding-standard 已为 `881 modules / 0 findings`，提交 `5e05be23`。该结果不等价于 BasedPyright warnings、
composition-root、长函数或最终 ABI/LLJIT/native 门禁完成。

2026-09-30 完成 PRE-002 statement transfer host contract：`typeflow/engine_statement_transfer.py` 改用显式宿主协作
协议，覆盖 exception edge/payload/handler refinement、module/global declaration、invoke/return transfer 与 expected
annotation；保持 zero-cost EH handler 顺序、payload ownership、声明 storage 与 cleanup 语义。目标 BasedPyright
`0 errors / 60 warnings`、Ruff/compileall、TypeFlow `2129 passed / 383 subtests` 通过；全目录 TypeFlow 静态快照为
`518 errors / 8573 warnings`。adapter、tools 其余静态债务、composition-root、长函数与全量 ABI/LLJIT/native 回归仍待处理。

2026-09-30 完成 PRE-002 summary materialization host contract：`typeflow/engine_summary_materialization.py` 改用显式
宿主协作协议，覆盖 summary return 的 field/index/deref/contained materialization、static container fact 更新与路径
识别；补齐无值 `Return` 的安全分支，保持 summary ownership、field/index facts、deletion 与 cleanup 语义。目标
BasedPyright `0 errors / 46 warnings`、Ruff/compileall、TypeFlow `2129 passed / 383 subtests` 通过；全目录 TypeFlow
静态快照为 `561 errors / 8613 warnings`。adapter、tools 其余静态债务、composition-root、长函数与全量 ABI/LLJIT/native
回归仍待处理。

2026-09-30 完成 PRE-002 function specialization host contract：`typeflow/engine_function_specialization.py` 改用显式
宿主协作协议，覆盖 generic binding、declared metadata substitution、ref upcast、empty-dict coercion 与 dataclass
IR annotation rewrite；明确 `current_module` 边界，不改变 specialization、generic bounds、reference ownership 或
declared effect 语义。目标 BasedPyright `0 errors / 66 warnings`、Ruff/compileall、TypeFlow `2129 passed / 383 subtests`
通过；全目录 TypeFlow 静态快照为 `604 errors / 8674 warnings`。adapter、tools 其余静态债务、composition-root、
长函数与全量 ABI/LLJIT/native 回归仍待处理。

2026-09-30 完成 PRE-002 function keys host contract：`typeflow/engine_function_keys.py` 改用显式宿主协作协议，覆盖
function registration、storage/static specialization key、generic binding、cref autobind 与 declared-storage
coercion；明确 `current_module` 与 specialization state 边界，不改变 overload、generic 或 reference ownership 语义。
目标 BasedPyright `0 errors / 44 warnings`、Ruff/compileall、TypeFlow `2129 passed / 383 subtests` 通过；全目录
TypeFlow 静态快照为 `635 errors / 8671 warnings`。adapter、tools 其余静态债务、composition-root、长函数与全量
ABI/LLJIT/native 回归仍待处理。

2026-09-30 完成 PRE-002 operators host contract：`typeflow/engine_operators.py` 改用显式宿主协作协议，覆盖
identity/reference、list/tuple concat、binary overload、pointer arithmetic、lambda capture escape 与 child-delete
path；保留 `_next_container_site` 状态生命周期，不改变 operator、ownership 或 StopIteration effect 语义。目标
BasedPyright `0 errors / 54 warnings`、Ruff/compileall、TypeFlow `2129 passed / 383 subtests` 通过；全目录 TypeFlow
静态快照为 `667 errors / 8717 warnings`。adapter、tools 其余静态债务、composition-root、长函数与全量 ABI/LLJIT/native
回归仍待处理。

2026-09-30 完成 PRE-002 assignment/expected host contract：`typeflow/engine_assignment_and_expected.py` 改用显式宿主
协作协议，覆盖 assignment/tuple target、expected annotation、variant/typeof/unary/binop 反推、global/nonlocal 与
move/field 写回；补齐未解析 exception annotation 的 unknown 分支，保持 assignment、borrow/ownership、tuple facts
与 diagnostic 语义。目标 BasedPyright `0 errors / 61 warnings`、Ruff/compileall、TypeFlow `2129 passed / 383 subtests`
通过；全目录 TypeFlow 静态快照为 `705 errors / 8785 warnings`。adapter、tools 其余静态债务、composition-root、
长函数与全量 ABI/LLJIT/native 回归仍待处理。

2026-09-30 完成 PRE-002 field values host contract：`typeflow/engine_field_values.py` 改用显式宿主协作协议，覆盖
module/class field、contained field、module namespace 与 method-call surface value 推导；保持 deleted/moved/deallocated
checks、field facts、method overload 与 ownership 语义。目标 BasedPyright `0 errors / 38 warnings`、Ruff/compileall、
TypeFlow `2129 passed / 383 subtests` 通过；全目录 TypeFlow 静态快照为 `743 errors / 8842 warnings`。adapter、tools
其余静态债务、composition-root、长函数与全量 ABI/LLJIT/native 回归仍待处理。

2026-09-30 完成 PRE-002 static membership effects host contract：`typeflow/engine_static_membership_effects.py` 改用
显式宿主协作协议，覆盖 lazy iterator static membership/bool reduction consumption、pending/stop batches 与 iterator
metadata 写回；保持 StopIteration、lazy cursor、payload ownership 与 cleanup 语义。目标 BasedPyright
`0 errors / 29 warnings`、Ruff/compileall、TypeFlow `2129 passed / 383 subtests` 通过；全目录 TypeFlow 静态快照为
`780 errors / 8895 warnings`。adapter、tools 其余静态债务、composition-root、长函数与全量 ABI/LLJIT/native 回归仍待处理。

2026-09-30 完成 PRE-002 static membership host contract：`typeflow/engine_static_membership.py` 改用显式宿主协作协议，
覆盖 tuple/list/set/dict/iterator 静态 membership、动态 key marker、类型重叠和常量结果分析；保持未知值三态结果、
容器事实与 key/value ownership。目标 BasedPyright `0 errors / 60 warnings`、Ruff/compileall、TypeFlow
`2129 passed / 383 subtests` 通过；全目录 TypeFlow 静态快照为 `811 errors / 8937 warnings`。adapter、tools 其余
静态债务、composition-root、长函数与全量 ABI/LLJIT/native 回归仍待处理。

2026-09-30 完成 PRE-002 slice values host contract：`typeflow/engine_slice_values.py` 改用显式宿主协作协议，覆盖
sequence protocol effects、slice result/access、static list/tuple prefix facts 与 ref/contained-object metadata；
保持切片边界、容器 ownership、StopIteration 与 summary cleanup 语义。目标 BasedPyright `0 errors / 50 warnings`、
Ruff/compileall、TypeFlow `2129 passed / 383 subtests` 通过；全目录 TypeFlow 静态快照为 `844 errors / 8977 warnings`。
adapter、tools 其余静态债务、composition-root、长函数与全量 ABI/LLJIT/native 回归仍待处理。

2026-09-30 完成 PRE-002 sequence assignment host contract：`typeflow/engine_sequence_assignment.py` 改用显式宿主
协作协议，覆盖 sequence `__setitem__`/`__getitem__` dispatch、prepared method summary、mapped lvalue target 与
ref return 写回；保持 lvalue ownership、静态 container facts、StopIteration 与 cleanup 语义。目标 BasedPyright
`0 errors / 57 warnings`、Ruff/compileall、TypeFlow `2129 passed / 383 subtests` 通过；全目录 TypeFlow 静态快照为
`883 errors / 9028 warnings`。adapter、tools 其余静态债务、composition-root、长函数与全量 ABI/LLJIT/native 回归仍待处理。

2026-09-30 完成 PRE-002 unary/membership host contract：`typeflow/engine_unary_membership.py` 改用显式宿主协作协议，
覆盖 unary/dunder effect、class operator summary、membership type/hash/static-result 分析；保持 operator dispatch、
StopIteration、hashability 与 payload/cleanup 语义。目标 BasedPyright `0 errors / 42 warnings`、Ruff/compileall、
TypeFlow `2129 passed / 383 subtests` 通过；全目录 TypeFlow 静态快照为 `922 errors / 9084 warnings`。adapter、tools
其余静态债务、composition-root、长函数与全量 ABI/LLJIT/native 回归仍待处理。

2026-09-30 完成 PRE-013 hand-written Ruff closure：修复 `cyc/_main_dependencies.py` 与
`typeflow/engine_reference_values.py` 的导入排序；生成的 `cyc/grounding/primitive_types.py` 按约束未直接修改。
compileall 通过；排除 ANTLR 与生成 primitive registry 后 Ruff 通过；coding-standard strict `876 modules / 0 findings`、
feature ownership audit `0 findings` 与 ownership 单测 `2 passed`。tools 编号分片/类型库存、adapter 动态边界、
composition-root、长函数及全量 ABI/LLJIT/native 回归仍待完成。

2026-09-30 完成 PRE-002 tools compiler-gate CLI payload contract：为 gate summary payload 增加显式映射收窄，
消除动态 `object` 访问和静态循环导入告警；保持 CLI 参数、summary 输出、失败回传与 gate 执行顺序不变。目标
BasedPyright `0 errors / 44 warnings`、compileall、Ruff 与全仓 coding-standard strict `876 modules / 0 findings`
通过；ownership audit 通过。tools 编号分片、reader/prepare/verify 长职责、adapter 动态类型债务、composition-root
和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 iterator/unpack host contract：iterator cursor/StopIteration、star/kwstar unpack、静态
tuple/list/dict entries、lvalue 写回与 lazy iterator effects 模块改用显式宿主协作协议，并收紧 current-module、
storage type 与 keyword unpack 返回类型边界；保持 iterator ownership、参数展开、cleanup 与异常语义。目标
BasedPyright `0 errors / 57 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow
全目录静态快照降至 `1408 errors / 9663 warnings`。adapter、tools 其余静态债务、composition-root、长函数和
PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 static operators constant contract：`engine_static_operators.py` 建立显式宿主协作协议，并
将跨类型静态比较收窄到明确的 numeric/string 常量分支；保持 unary/binary overload、tuple ordering、equality 和
division/error 语义。目标 BasedPyright `0 errors / 42 warnings`、compileall/Ruff 通过，完整 TypeFlow `2129 passed /
383 subtests`；全目录静态快照降至 `962 errors / 9131 warnings`。adapter/tools 其余库存、composition-root、长函数
和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 expression/predicate/invoke host contracts：`engine_expression_dispatch.py`、
`engine_expected_predicates.py` 与 `engine_invoke.py` 改用显式宿主协作协议，覆盖表达式分派、谓词期望推导、
callable/type-object invoke、参数展开与 callable storage fallback；TypeLiteral 未解析注解改为明确 TypeFlowError。
保持正常表达式、泛型、ownership 与调用布局语义。目标 BasedPyright 均为 `0 errors`、compileall/Ruff 通过，完整
TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至 `1285 errors / 9486 warnings`。static operators 数值
常量契约、adapter/tools 其余库存、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 lazy iterator/bool reduction effects contract：明确 `LazyIteratorEffect` 的
`AbstractValue`/`Expr` 元数据边界，并为 `engine_lazy_iterator_effects.py`、`engine_bool_reduction_effects.py` 建立
显式宿主协作协议；保持 lazy cursor、StopIteration、短路 bool reduction、payload ownership 与 cleanup 语义。目标
BasedPyright 分别为 `0 errors / 39 warnings` 与 `0 errors / 41 warnings`，compileall/Ruff 通过；完整 TypeFlow
`2129 passed / 383 subtests`；全目录静态快照降至 `1167 errors / 9334 warnings`。static operators 数值常量比较、
adapter/tools 其余库存、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 call argument projection host contract：`engine_call_argument_projection.py` 改用显式宿主
协作协议，覆盖 star/kwstar 参数投影、builtin expected annotation、lvalue 参数稳定表达式与 keyword/positional
布局；保持参数展开顺序、expected propagation 和调用 ABI。目标 BasedPyright `0 errors / 51 warnings`、compileall/Ruff
通过，完整 TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至 `1090 errors / 9237 warnings`。static operators
数值常量契约、adapter/tools 其余库存、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 assignability/generic expected host contracts：`engine_assignability.py` 与
`engine_generic_expected_types.py` 改用显式宿主协作协议，覆盖 generic binding、storage assignability/coercion、
class type substitution、expected return/static argument 推导与 literal folding；明确 current-module 和 TypeLiteral
unresolved 分支，保持泛型绑定、容器/ref ownership 与调用布局。目标 BasedPyright 分别为 `0 errors / 51 warnings` 与
`0 errors / 82 warnings`，compileall/Ruff 通过；完整 TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至
`1008 errors / 9193 warnings`。static operators 数值常量契约、adapter/tools 其余库存、composition-root、长函数和
PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 declared-effects host contract：`engine_declared_effects.py` 改用显式宿主协作协议，覆盖
声明式 return/field/index/global effect metadata 解析、字段路径识别与参数索引映射；补齐 Return 无值分支，保持
effect ownership、字段路径和外部 summary 语义。目标 BasedPyright `0 errors / 50 warnings`、compileall/Ruff 通过，
完整 TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至 `1256 errors / 9456 warnings`。static operators 数值
常量契约、adapter/tools 其余库存、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 class patterns host contract：tuple/class pattern、typeof equality/identity、field/index/deref
refinement 与 type-object target narrowing 模块改用显式宿主协作协议；保持模式匹配、环境分支收窄、静态 index
facts 与 ref/lvalue ownership 语义。目标 BasedPyright `0 errors / 56 warnings`、Ruff/compileall、完整 TypeFlow
`2129 passed / 383 subtests` 与 coding-standard strict `876 modules / 0 findings` 通过；TypeFlow 全目录静态快照
降至 `1624 errors / 9980 warnings`。adapter、tools 其余静态债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 symbol resolution host contract：函数/模块查找、import alias、type alias、annotation
visibility、vref/interface bounds 与 inheritance validation 模块改用显式宿主协作协议，并收紧 wildcard import 与
current-module 状态边界；保持符号可见性、别名解析、generic class closure 与模块依赖语义。目标 BasedPyright
`0 errors / 71 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 与 coding-standard strict
`876 modules / 0 findings` 通过；TypeFlow 全目录静态快照降至 `1578 errors / 9924 warnings`。adapter、tools 其余
静态债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 builtin calls host contract：primitive/type/print/dict/container constructor expected
annotations、callable parameter projection 与 class `__bool__`/`__str__` overload 模块改用显式宿主协作协议，并
收紧 expected layout 返回类型；保持 builtin 参数布局、constructor dispatch、overload 选择与 ownership 语义。
目标 BasedPyright `0 errors / 57 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 与
coding-standard strict `876 modules / 0 findings` 通过；TypeFlow 全目录静态快照降至 `1536 errors / 9853 warnings`。
adapter、tools 其余静态债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 lvalue cleanup host contract：field/index lvalue 写回、delete/escape、for binding、
iterator element ownership 与 tuple target 分发模块改用显式宿主协作协议；保持 deleted-slot、parameter child-delete、
escape、local-ref/contained-object 与 cleanup 语义。目标 BasedPyright `0 errors / 69 warnings`、Ruff/compileall、
完整 TypeFlow `2129 passed / 383 subtests` 与 coding-standard strict `876 modules / 0 findings` 通过；TypeFlow
全目录静态快照降至 `1494 errors / 9798 warnings`。adapter、tools 其余静态债务、composition-root、长函数和
PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 method dispatch host contract：interface slot 调用、hard/soft interface annotation
substitution、field storage、slice field value 与 class MRO method lookup 模块改用显式宿主协作协议；保持接口
dispatch、generic substitution、readonly builtin method、field ABI 与 summary ownership 语义。目标 BasedPyright
`0 errors / 49 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 与 coding-standard strict
`876 modules / 0 findings` 通过；TypeFlow 全目录静态快照降至 `1452 errors / 9725 warnings`。adapter、tools 其余
静态债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 type-object builtins host contract：type-object constructor、str overload、class dispatch、
len metadata 与 iterator static facts 模块改用显式宿主协作协议；保持 primitive/class construction、interface dispatch、
静态容器长度、iterator child facts 与 summary ownership 语义。目标 BasedPyright `0 errors / 64 warnings`、
Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 与 coding-standard strict `876 modules / 0 findings`
通过；TypeFlow 全目录静态快照降至 `1716 errors / 10134 warnings`。adapter、tools 其余静态债务、composition-root、
长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 expected method call host contract：method receiver expected annotation、generic class
binding、dict/set/str builtin receiver 推导与 method-call effect application 模块改用显式宿主协作协议，并收紧
current-module 状态写回边界；保持 generic inference、method overload、container receiver 与 ownership 语义。
目标 BasedPyright `0 errors / 51 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 与
coding-standard strict `876 modules / 0 findings` 通过；TypeFlow 全目录静态快照降至 `1672 errors / 10052 warnings`。
adapter、tools 其余静态债务、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-004 vref codegen contract closure：`cyc/codegen/vref.py` 改用显式组合 host contract，补齐
IR/trap/phi/unsigned/class-pointer 能力，并通过 `mir_instruction_dest`、HIR metadata 与 MIR 参数边界收窄消除开放式
`self` 访问；同步恢复 wrapper runtime-empty host MRO。保持 vref ABI、类型检查、动态调用与 pointer adjustment 语义。
目标 compileall、Ruff、BasedPyright `0 errors / 75 warnings`、compiler coding-standard `519 modules / 0 findings` 通过；
vref 相关测试 `234 passed / 42 subtests`。全仓静态、tools gate、composition-root 和最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 PRE-002 reporting type-relation ownership closure：删除 `typeflow/reporting.py` 中重复的
`SemanticHIRTypeRelation` 实现，统一由 `typeflow/reporting_type_relation.py` 维护，`reporting.py` 仅保留兼容导出。
目标模块 compileall、Ruff、BasedPyright `0 errors / 7 warnings` 通过；相关 TypeFlow 测试 `2163 passed /
587 subtests` 通过。全量 BasedPyright、composition-root session/collaborator、长函数与 PRE-013 ABI/LLJIT/native
门禁仍待完成。

2026-10-06 PRE-013 primitive grounding gate repair：primitive grounding lookup gate 已适配 `MappingProxyType` 的多行
源码格式，消除 cached/read-only 两项假阴性；Ruff 与精准回归通过，未修改 registry、生成文件或编译行为。full unit 与最终
ABI/LLJIT gate 继续保留。

2026-10-06 PRE-004 match-pattern contract closure：补齐 control-flow facade 遗漏的 class/tuple/vref/literal pattern
condition、subpattern 与 binding callbacks；`cyc/mir` 目标 BasedPyright/Ruff `0/0`，scope semantics integration `239 passed`，
class/vref 和 web match sample 回归已通过。保持 match semantics、vref alias、payload/cleanup 与 ABI；完整 integration 和最终
ABI/LLJIT gate 仍待统一重跑。

2026-10-06 PRE-004 match-binding forwarding repair：全量 unit 在 `717 passed` 后暴露 control-flow facade 未转发
match binding/variant-subset kernel 的结构性缺口。新增显式 orchestrator/root wrappers 与 host contract，修复
`_lower_match_binding_subject_addr` 缺失；目标 `cyc/mir` BasedPyright `278 files / 0 errors / 0 warnings`，相关
codegen match/variant `38 passed / 5 subtests`，原失败用例通过。full unit、完整 session migration 与最终 ABI/LLJIT gate 仍保留。

2026-10-06 PRE-013 callable-storage gate repair：callable-storage gate 的源码证据匹配已适配 lifetime-array allocation
拆分后的多行、带窄 pyright 注释调用；先前 `passed=False`/空 errors 的假阴性已修复。Ruff 与精准 gate 通过，行为、payload
ownership、cleanup 和 ABI 未改变；full unit 与最终 ABI/LLJIT gate 继续保留。

2026-09-30 补齐 PRE-004 vref HIR metadata boundary：新增 `required_mir_var_hir_type`，将 vref container-boundary
`hir_type` 从可选值收窄为 lowering 保证存在的 `HirType`，同步 static/type-object dispatch 与动态 vref call；
`LLVMCodeGen`、vref contract/dispatch BasedPyright 均为 `0 errors`，Ruff/compileall 与 compiler coding-standard
`519 modules / 0 findings` 通过，vref 测试 `234 passed / 42 subtests`。其余 tools/static、root session、长函数和
PRE-013 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 vref 批次后手写 Python BasedPyright 重新采样（排除 ANTLR）：`883 files / 11639 errors / 27945 warnings`，
相较此前 `11840 errors / 28248 warnings` 减少 201/303；剩余主要来自 tools compiler-gate 分片与 numeric codegen，
全仓类型门禁、composition-root 完整迁移和 PRE-013 ABI/LLJIT/native 验证仍未完成。

2026-09-30 收口范围冻结：已完成并提交的核心 TypeFlow host contracts、reporting ownership 与 vref HIR metadata/codegen
 boundary 均有窄验证。为尽快交付，`tools/compiler_gate_steps/` 动态 state、numeric/adapter fragments、composition-root
session/collaborator 完整迁移、大模块/长函数拆分、PRE-011 动态访问边界和 PRE-013 全量 ABI/LLJIT/native 门禁保留为
明确未完成待办；本轮不将这些库存误报为已解决，也未触碰生成代码或 `lljit/` 子模块。

2026-09-30 完成 PRE-002 compiler gate state contract：新增 `CompilerGateState`，将 57 个 gate 分片和 facade 的共享
阶段状态从裸 `object` 收窄为显式增量状态边界；两个 ABI probe 使用窄的描述/opaque value 协议。目标 compileall、Ruff、
BasedPyright `0 errors`、coding-standard `882 modules / 0 findings` 通过；gate 单测 `92 passed / 745 subtests`，
另有 3 个既有 callable-storage source-guard 布尔证据失败（`errors=[]`）。全仓手写 BasedPyright（排除 ANTLR）降至
`884 files / 4628 errors / 27854 warnings`，剩余库存集中于 numeric、HIR/MIR fragments，PRE-013 仍未完成。

2026-09-30 完成 PRE-004 function codegen host MRO closure：将空 runtime `FunctionCodegenHost` 接入
`FunctionCodegenMixin` composition root，并在 `.pyi` 中声明 terminator helper，使静态调用边界与实际 MRO 一致；不改动
return/branch/trap/EH 发射逻辑。function codegen structure `6 passed / 7 subtests`，目标 BasedPyright `0 errors / 0 warnings`，
Ruff、compileall 与 compiler coding-standard `519 modules / 0 findings` 通过。numeric/objects/externs 静态库存和最终
ABI/LLJIT/native 门禁仍按待办保留。

2026-09-30 完成 PRE-004 EH catch field host contract：`EHCodegenHost` 补齐 caught-message value、`i8`/`i64`
能力声明，使 catch/payload 字段 fragment 与 runtime-empty host 的静态边界一致；不改变 begin/end catch、payload/message
读取或 exception-state 写入。目标 BasedPyright `0 errors / 5 warnings`、Ruff、compileall 与 EH structure `4 passed`。
zero-cost EH 全量 integration、其余 EH fragment 静态库存和 PRE-013 最终门禁仍未完成。

2026-09-30 完成 PRE-004 residual codegen host contracts：收口 `ContainerCleanupCodegenMixin` composition-root
host 标注，并补齐 dict runtime set、vref result-layout field projection 与 wrapper builder 的静态协作声明；不改变
container/vref ABI。相关 structure tests `30 passed / 64 subtests`，compiler coding-standard `519 modules / 0 findings`，
目标 BasedPyright 错误清零，compileall/Ruff 通过。numeric/objects/externs 等大库存和 PRE-013 最终门禁仍未完成。

2026-09-30 完成 PRE-004 container slice cleanup host contract：`container_slice_cleanup.py` 以显式组合协议声明
container cleanup、slice bound 与 IR builder 能力，recursive callable-storage 投影在 MIR/codegen metadata 边界做
窄类型收口；保持替换区间析构顺序、正反向/扩展切片、ownership 与 LLVM ABI。目标 compileall、Ruff、BasedPyright
`0 errors / 12 warnings`，相关 callable-storage/container integration `13 passed`。其余 composition-root、长函数、
全仓静态告警和 PRE-013 ABI/LLJIT/native 门禁仍按待办保留。

2026-09-30 完成 PRE-004 vref wrapper and array-retain boundaries：补齐 wrapper builder 的组合根字段声明，将已由
codegen 创建的 function value 在调用边界显式收窄，并修正 direct array retain 的 callable-storage ABI 参数 contract；
保持 wrapper、array ownership 与 ABI。vref wrapper structure `8 passed / 16 subtests`，目标 BasedPyright 错误清零，
Ruff、compileall 与 compiler coding-standard `519 modules / 0 findings` 通过。大模块静态库存和 PRE-013 最终门禁仍未完成。

2026-09-30 完成 PRE-004 container dispatcher host contract：`containers.py` 在 dispatcher 边界显式收窄为既有
list/dict/set/cleanup host contracts，并复用 cleanup operand/metadata 解析；不改变 metadata projection、容器顺序或
runtime ABI。目标 BasedPyright `0 errors / 3 warnings`，Ruff/compileall 通过；精准测试 `22 passed / 26 subtests`。
numeric/objects/externs 大模块和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 PRE-004 global declaration host contract：新增 `global_codegen_host` 静态 contract，明确 module
global cache、callable-storage ABI、tuple layout、initializer/linkage provider；`globals.py` 不再依赖开放式 `self`，
LLVM composition root 在调用边界显式适配。目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall、compiler
coding-standard `520 modules / 0 findings`，module global initializer/read 精准集成 `3 passed`。其余大模块和 PRE-013
最终门禁仍未完成。

2026-09-30 完成 PRE-004 dict instruction dispatch host contract：`DictContainerHost` 补齐 dict new/copy/set/lookup/
index/membership dispatch、value retain 与 value destructor 的静态协作声明，覆盖实际 fragment 调用面；不改变
dict metadata、payload ownership、cleanup 顺序或 runtime ABI。目标 BasedPyright `0 errors / 6 warnings`、Ruff、
compileall 与 dict structure `6 passed / 8 subtests` 通过。numeric/objects/externs/inline_builtins 大模块、其余
EH/vref 静态库存、composition-root 完整迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 PRE-004 EH/set/vref table host contract completion：补齐 `EHCodegenHost` 的 invoke/throw/rethrow、
personality、callable retain 与 function-cache 协作声明，补齐 `SetContainerHost` dispatch/element-retain 及
`VrefTableCodegenHost` type-object、vtable、manifest、witness-index provider 声明；保持 zero-cost EH、set ownership、
vref table ABI 与 native IR 生成。相关 7 个模块 BasedPyright `0 errors`，Ruff/compileall 通过，structure tests
`18 passed / 28 subtests`。numeric/objects/externs/inline_builtins、LLVM composition-root 签名冲突、长函数和 PRE-013
最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 PRE-004 extern declaration host contract：新增 runtime-empty `ExternDeclCodegenHost`，将 runtime
symbol、primitive type mapping、memory/container/EH extern declaration 的 LLVM type/building 能力从开放式 `self`
收窄为显式 host boundary；不改变外部符号、函数签名或 native ABI。目标 BasedPyright `0 errors / 39 warnings`、
Ruff、compileall 通过。numeric/objects/inline_builtins、LLVM composition-root 签名冲突、长函数和 PRE-013 最终
ABI/LLJIT/native 门禁仍未完成。

2026-09-30 收口快照：compiler coding-standard strict 为 `522 modules / 0 findings`；codegen BasedPyright 全目录为
`383 errors / 1275 warnings`，剩余错误集中于 `numeric.py`、`objects.py`、`inline_builtins.py` 与 `llvm_gen.py`。
本轮不再对这四个高耦合库存做大范围行为改造；TypeFlow/tools 静态债务、三大 composition-root 完整
session/collaborator 解耦、长函数拆分及 PRE-013 全量 compile/test、ABI、LLJIT/native 验证仍未完成。

2026-09-30 完成 PRE-004 function host static composition boundary：`FunctionCodegenMixin` 运行时保留空 host marker，
静态 composition root 使用空 base，function fragments 仍通过 `FunctionCodegenHost` self contract 获取 capability；
不改变 MRO、function ABI 或 terminator 行为。function structure `6 passed / 7 subtests`，LLVM root BasedPyright
错误由 40 降至 35。Vref/cleanup host protocol 冲突、numeric/objects/inline_builtins、TypeFlow/tools、长函数和
PRE-013 最终门禁仍未完成。

2026-09-30 完成 vref/root adapter 收口：`VrefCodegenMixin` 使用 runtime-empty root marker，fragment capability
通过 `VrefCodegenHost` 显式声明；`llvm_gen.py` 对 extern/function/EH/value/vref dispatcher 调用在 composition
root 边界显式收窄。vref 模块 BasedPyright `0 errors / 88 warnings`，Ruff/compileall 通过；LLVM root 仍有 25 个
多重继承签名冲突，未宣称 composition-root 全量完成或 PRE-013 门禁通过。

2026-09-30 composition-root host contract closure：numeric/object/inline dispatcher 已在 MIR opcode 边界显式收窄，
call/container/variant cleanup host 的 builder/module、callable payload、tuple/array destructor 签名与实际 IR provider
统一。`LLVMCodeGen` 以 `ABC` 明确作为动态 mixin composition root，避免 Protocol 被误判为未实现抽象类；不改变
zero-cost EH、payload ownership、cleanup 顺序或 LLJIT/native ABI。compiler strict `525/0`，codegen BasedPyright
`0 errors / 754 warnings`，精准测试 `63 passed / 57 subtests`。剩余 warnings、TypeFlow/tools、长函数和 PRE-013
全量门禁仍未完成。

2026-09-30 TypeFlow report JSON contract batch：新增共享 JSON object/array/int 收窄模块，统一 report CLI/core/summary
与 gate runtime 的容器边界；worker payload、失败报告、summary 聚合与文本渲染行为保持不变。目标 BasedPyright `0 errors`、
Ruff/compileall 通过，相关测试 `38 passed / 129 deselected`；tools 全目录剩余 71 条静态 errors，继续分批处理。

2026-09-30 tools gate JSON contract batch：新增统一 `object_map` 收窄 JSON object，并修复 compiler gate blockers、
combine、evidence、Fibonacci schema、TypeFlow report worker queue 与 MIR/HIR visitor 的静态契约；不改变 gate 判定、
timeout、错误传播或审计语义。相关目标 BasedPyright `0 errors`，Ruff/compileall 与 gate 精准回归 `31 passed / 20
subtests` 通过；全仓 coding-standard `888/0`。tools 全目录仍有 99 条 BasedPyright errors，未宣称 PRE-013 完成。

2026-09-30 PRE-013 tools/LLJIT contract closure：LLJIT producer plan/status/inventory/surface、exception ABI audit、
compiler primitive gate 与 exception/lifecycle schema 已统一 JSON object/array 和 module-lowering 的显式类型边界；
未改变 gate 判定、审计输出、MIR/LLVM ABI 或运行时行为。验证为 coding-standard strict `889/0`、`basedpyright tools
--level error` `0 errors`、tools compileall/Ruff 通过、feature ownership audit passed；精准回归 `42 passed / 25
subtests` 与 feature ownership `2 passed`。仍保留大模块拆分、三大 composition-root 完整 collaborator 解耦、长函数
及 PRE-013 全量编译器/ABI/LLJIT/native 验证待办。

2026-10-01 MIR control-flow static condition closure：`control_flow.py` 的静态条件、`isinstance` 类型关系和运行时
class-interface 查询已迁入独立 `control_flow_static_conditions.py`，通过 `ControlFlowStaticConditionHost` 明确
只读能力边界；facade 仅保留 lowering 编排与兼容包装。没有改变分支/循环 lowering、variant narrowing、MIR opcode、
zero-cost EH、payload ownership 或 ABI。新模块 BasedPyright `0/0`，coding-standard `890/0`，MIR EH `143 passed`、
exception integration `282 passed / 35 subtests`、scope 精准 `3 passed`；其余大模块与完整 composition-root session
迁移继续列为待办。

2026-10-01 MIR control-flow threshold closure：range 步长常量方向与 variant-union 预声明去重已改为静态分析
模块的无状态函数，scalar/range lowering 不再依赖 composition-root 私有查询。`control_flow.py` 现为 490 行，
只保留 branch/loop lowering 与 cleanup edge 编排；MirLowerer root BasedPyright `0/0`，range `2 passed`、scope
static-while `3 passed`、MIR EH `143 passed`，coding-standard `890/0`。该模块的 PRE-009 复核项关闭，其他大模块
与最终门禁仍未完成。

2026-10-01 HIR match builder closure：`builder_statements.py` 的 match/case 与嵌套 tuple/class pattern 构造已迁入
`builder_match_statements.py`，由 `MatchStatementBuilderHost` 提供显式 visitor/block/literal/type contract；ANTLR
optional accessor 只在新模块内收口，HIR 节点、模式绑定和 guard 行为保持不变。新模块 BasedPyright `0/0`，scope
match `130 passed / 109 deselected`，coding-standard `891/0`；原 builder 降至 421 行，其他 builder/最终门禁仍待处理。

2026-10-01 HIR module loading setup/post-analysis closure：`modules.py` 的 builtin/入口/来源/签名初始化迁入
`module_load_setup.py`，TypeFlow bootstrap、报告模块闭包和全局初始化循环检查迁入 `module_load_post_analysis.py`，错误类型
独立于编排根；`inject_builtins`、`ModuleLoadError` 与递归 import 公共入口保持兼容。模块加载顺序、cache key、import 选择、
语义分析和初始化循环诊断不变。`modules.py` 647→455 行；目标 BasedPyright `0/0`、Ruff/compileall、coding-standard
`894/0`、module/import 精准 `7 passed`、TypeFlow bridge `39 passed`、feature ownership audit passed。typed load session
及 cache/import graph 完整拆分、其他大模块和 PRE-013 最终门禁仍列为未完成。

2026-10-01 exception try callable path closure：`exception_try_callable_context.py` 的 if/match/loop/try 路径状态递归
搜索已提取到 `exception_try_callable_path.py`，通过 `ExceptionFlowHost` 读取语句级 storage 更新能力；context 初始化、
callable storage 事实更新、分支副本和异常清理语义保持不变。原模块 601→479 行；目标 BasedPyright `0/0`、Ruff、
compileall 通过，MIR EH + exception integration `425 passed / 35 subtests`。其他大模块、完整 composition-root 和最终
ABI/LLJIT/native 门禁仍待处理。

2026-10-01 最终收口快照：Goal 分支工作树干净；`compileall cyc typeflow tools`、TypeFlow/tools BasedPyright error-level、
Python coding-standard strict `894/0` 与 compiler feature ownership audit 全部通过。已有 MIR EH `143 passed`、exception
integration `282 passed / 35 subtests`、HIR match `130 passed`、module/import `7 passed`、TypeFlow bridge `39 passed` 证据
保持有效。最终 compiler/integration、容器/vref/EH、ABI、LLJIT/native 长门禁尚未执行；完整 composition-root 解耦、剩余
大模块/长函数与 PRE-011 动态边界继续保留为未完成项。

2026-10-01 PRE-009 MIR match variant subset closure：match control-flow 中 variant subset binding 的 tag dispatch、
unwrap/rebox 和 merge-case emitter 已迁入 `match_variant_subset.py`；主 facade 保留 case dispatch、narrowing、pattern
binding 与 scope restoration。variant member selection、trap path、callable metadata、ownership 和 MIR block 顺序保持
不变。新模块 BasedPyright `0/0`、Ruff/compileall、coding-standard `903/0`、feature ownership passed，match 精准回归
`132 passed / 109 deselected`。其余 match binding/condition、大型 EH、composition-root 与 PRE-013 最终门禁仍待处理。

2026-10-01 PRE-009 MIR dict-view value materialization closure：dict view 的 key/value 地址读取、items tuple
materialization 与 callable-clean target 判定已迁入 `cyc/mir/dict_view_values.py`；`dict_views.py` 保留 storage 初始化、
loop target binding、控制流 block、body/step 编排。dict view ownership flag、key/value/item tuple ABI、callable-storage
metadata、cleanup 与 MIR opcode 顺序保持不变。新模块 BasedPyright `0/0`、Ruff/compileall、coding-standard `900/0`、
feature ownership passed，dict-view/container 精准回归 `49 passed / 78 deselected`。其余大模块、完整 composition-root
解耦与 PRE-013 最终门禁仍待处理。

2026-10-01 PRE-009 MIR array allocation closure：`lifetimes.py` 的 array allocation、placement-array、array metadata
和 element-address 阶段已迁入 `lifetime_array_allocations.py`；原模块保留 zero-cost constructor cleanup landing、object
construction、`del` 和异常 payload cleanup。array storage ownership、constructor argument materialization、callable-storage
ABI、placement alias 与 MIR opcode/异常边界保持不变。新模块 BasedPyright `0/0`、Ruff/compileall、coding-standard `901/0`、
feature ownership passed，array/new/placement 精准回归 `21 passed / 22 deselected`。其余 EH cleanup、大模块、完整
composition-root 与 PRE-013 最终门禁仍待处理。

2026-10-01 PRE-009 MIR catch loop target proof closure：catch body analysis 中各类 collection/iterator loop 的
callable-storage proof registration 已迁入 `exception_catch_loop_targets.py`；原模块保留分支 context copy、common-proof
合并和语句级更新。clean callable 集合顺序、loop target ownership、zero-cost EH fast-path 与异常边界保持不变。新模块
BasedPyright `0/0`、Ruff/compileall、coding-standard `902/0`、feature ownership passed，MIR EH + exception integration
`425 passed / 35 subtests`。其余 EH 大模块、完整 composition-root 与 PRE-013 最终门禁仍待处理。

2026-10-01 PRE-009 MIR exception-record identity-call closure：identity-preserving call 的 alias/source resolution 已拆至
`cyc/mir/exception_record_identity_calls.py`，flow analyzer 保留 record/container/use-kind 编排；overload 收敛、递归
guard、payload ownership、cleanup 和 zero-cost EH 边界保持不变。新模块与 facade BasedPyright `0/0`、Ruff/compileall，
coding-standard strict `904/0`，feature ownership passed；MIR EH + exception integration `425 passed / 35 subtests`。
record/container flow、payload solver、大模块、composition-root 完整解耦和最终 ABI/LLJIT/native 门禁仍是未完成项。

2026-10-01 PRE-009 MIR payload-borrow return closure：payload ref 与 payload-ref-container 的直接返回判定已拆至
`cyc/mir/exception_payload_borrow_returns.py`，solver 保留 escape/store/call/mutation 和 alias-flow 编排。const-method
限制、递归 guard、payload ownership、zero-cost EH cleanup 与 ABI 判定保持不变。新模块与 facade BasedPyright `0/0`、
Ruff/compileall，coding-standard strict `905/0`，feature ownership passed；payload integration `6 passed / 13 subtests`、
codegen EH `23 passed / 38 subtests`、MIR EH + exception integration `425 passed / 35 subtests`。剩余 alias/container flow、
EH 大模块、composition-root 完整解耦与最终 ABI/LLJIT/native 门禁仍待处理。

2026-10-01 PRE-009/PRE-010 MIR try body/catch analysis closure：try body nested scan、cleanup/thrown-name 汇总和
catch clause fast-path 判定已拆至 `cyc/mir/exception_try_body_catch_analysis.py`，shape facade 保留 special-form 与
context orchestration。zero-cost EH handler matching、payload narrowing、callable ownership、cleanup effect 和 unwind
行为保持不变。新模块与 facade BasedPyright `0/0`、Ruff/compileall，coding-standard strict `906/0`，feature ownership
passed；MIR EH + exception integration `425 passed / 35 subtests`。剩余 payload alias/container flow、EH 大模块、
composition-root 完整解耦与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-10-01 PRE-009 MIR payload-borrow alias-flow closure：局部 payload ref/container alias 传播已拆至
`cyc/mir/exception_payload_borrow_aliases.py`；solver 保留 escape/store/call/mutation 与递归只读判断，返回闭包继续
由 `exception_payload_borrow_returns.py` 拥有。alias rebinding、container mutation、recursive guard、payload ownership
和 zero-cost EH fail-closed 语义保持不变。三个模块 BasedPyright `0/0`、Ruff/compileall，coding-standard strict
`907/0`，feature ownership passed；payload integration `6 passed / 13 subtests`、codegen EH `23 passed / 38 subtests`、
MIR EH + exception integration `425 passed / 35 subtests`。其他 EH 大模块、composition-root 完整解耦与最终门禁仍待处理。

2026-10-01 PRE-009 codegen IR backend type/module contract closure：type construction 与 module/function/global contract
已独立到 `ir_backend_type_provider.py`、`ir_backend_module_provider.py`，`ir_backend_provider.py` 仅保留 facade、builder/
constant/EH/cache 聚合和 migration manifest，并继续 re-export 原公开名称。runtime protocol、native provider surface、
cache identity 与 LLVM ABI 边界保持不变。三个模块 BasedPyright `0/0`、Ruff/compileall，coding-standard strict `909/0`、
feature ownership passed；IR factory/native provider structure `14 passed / 32 subtests`。builder contract、cleanup contract、
composition-root、PRE-010 长函数与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-10-01 PRE-002 TypeFlow HIR adapter static host contract batch：九个 `CyHIRAdapter` 分片在静态检查时继承统一
`CyHIRAdapterContract`，运行时仍以 `object` 作为空 marker；Part07 保持局部静态 host，避免 Protocol stub 进入组合根
MRO。adapter runtime-MRO 结构测试已加入，HIR 适配、导入解析、TypeFlow return gate 和诊断行为保持不变。TypeFlow unit
`2,387 passed / 587 subtests`、adapter/bridge `206 passed`；全量 TypeFlow BasedPyright `0 errors / 7,735 warnings`，较
批次前减少 205 条 warning；目标模块 Ruff/compileall、coding-standard `921/0` 通过。其余 engine/context warning、tools
类型边界、composition-root 完整迁移和 PRE-013 最终门禁仍待完成。

2026-10-01 PRE-002 compiler feature-ownership CLI contract batch：`audit_compiler_feature_ownership.py` 增加 `_Arguments`
和 `_parse_args()`，将 CLI namespace 收窄为 `Path`/`bool`，保留 manifest、violation 分类、JSON 输出和退出码行为。目标
BasedPyright `0/0`、Ruff/compileall，`test_compiler_feature_ownership.py` `2 passed`，coding-standard `921/0` 通过。

2026-10-01 PRE-002 tools ad-hoc audit CLI contract batch：`audit_cyc_adhoc_contracts.py` 已将 argparse namespace 和
JSON baseline 输入收窄为显式 `Path`、`bool` 与 `Mapping[str, object]`，保持 baseline fail-closed 校验及 CLI 兼容。目标
BasedPyright `0/0`、Ruff/compileall，`test_cyc_adhoc_audit.py` `6 passed`；tools 其余 Any/unknown 类型与最终长门禁仍待完成。

2026-10-01 PRE-009 MIR exception-record identity-flow closure：identity-preserving statement/branch/match flow、tracked
name redefine 与 view-only 判定已独立到 `exception_record_identity_flow.py`；`ExceptionRecordFlowAnalyzer` 仅保留
record use-kind 核心并通过显式 mixin 组合。递归 visiting、exception-record identity、payload ownership、cleanup 和
zero-cost EH 边界保持不变；相关 dependency/EH `164 passed / 38 subtests`，新模块与 analyzer BasedPyright `0/0`、
Ruff/compileall，coding-standard strict `920/0`，feature ownership/dependency audit（556 modules、2,091 edges、0 SCC）
通过。record use-kind 核心、EH/cleanup 大模块、完整 composition-root 与最终 compiler/ABI/LLJIT/native 门禁仍待完成。

2026-10-01 PRE-009 MIR exception-record use-kind closure：exception record 参数、表达式和调用目标的递归 use-kind
判定已迁入 `exception_record_use_kind.py`；identity-call、identity-flow、use-kind、container-flow 四个职责闭包由
显式 mixin/collaborator 组合，`ExceptionRecordFlowAnalyzer` facade 降至 179 行，仅负责装配和兼容委派。visiting guard、
dynamic payload fail-closed、payload ownership、cleanup、zero-cost EH 与 MIR/LLVM ABI 保持不变；相关 dependency/EH
`164 passed / 38 subtests`，模块 BasedPyright `0/0`、Ruff/compileall，coding-standard strict `921/0`，feature ownership/
dependency audit（557 modules、2,097 edges、0 SCC）通过。EH/cleanup、三大 composition-root 完整迁移和 PRE-013 最终长门禁仍待完成。

2026-10-01 PRE-009 MIR exception-record container-flow closure：container-view safe-use、literal/container alias 与
参数递归安全判定已迁入 `cyc/mir/exception_record_container_flow.py`；`ExceptionRecordFlowAnalyzer` 通过显式
collaborator 保留主 record-use 闭包与兼容入口，未改变 exception-record identity、payload ownership、cleanup 或
zero-cost EH fail-closed 语义。payload-borrow mixin 的静态宿主声明同步收窄并移除行级 pyright 抑制；相关 dependency/EH
精准回归 `164 passed / 38 subtests`，coding-standard `919/0`、feature ownership passed。record identity/use-kind 核心、
EH/cleanup 大模块、composition-root 完整迁移和 PRE-013 compiler/ABI/LLJIT/native 门禁仍待完成。

2026-10-01 PRE-009 finally cleanup composition-root closure：`ExceptionFinallyCleanupLoweringMixin` 与
`ExceptionFinallyCleanupRegionsMixin` 已由 `ExceptionTryFinallyFastPathAnalyzer` 组合，`cyc.mir.exceptions` 不再直接
导入 finally 实现分片；zero-cost EH cleanup region、landing-pad、resume/rethrow 与 ownership 语义保持不变。finally/
lowering/unwind/record dependency 精准回归 `40 passed / 82 subtests`，相关模块 BasedPyright `0/0`、Ruff/compileall
通过。cleanup contract、其他 composition-root 与 PRE-013 最终门禁仍待完成。

2026-10-01 当前收口快照：本轮 `3ba7d51d` 与 `cefeefb7` 已提交，工作树干净。全仓 compileall、coding-standard strict
`919/0`、TypeFlow/tools BasedPyright `0/0`、feature ownership audit 与 dependency audit（555 modules、2,085 edges、0 SCC）
通过；MIR exception dependency/EH 精准回归累计 `40 passed / 82 subtests`（另有 record-flow 批次 `164 passed / 38 subtests`）。
仍待人工 review 后继续的是真实职责闭包大模块、三大 composition-root 完整 session/collaborator、PRE-010/PRE-011 与最终
compiler/ABI/LLJIT/native 长门禁，未将未执行长测误报为全绿。

2026-10-01 PRE-004 composition-root signature and gate alignment：统一 `MirLowerer` 静态 host contract 的参数名/默认
参数，消除 8 个 BasedPyright override errors；`LLVMCodeGen._set_codegen_builder` 补齐 `@override`。constructor/
expression/attribute-call/cleanup/IR-factory 结构回归 `50 passed / 116 subtests`；测试同步确认 runtime host 不进入
lowerer MRO，并使用公开 exception ABI scanner 路径。三大 root 的单文件 BasedPyright 均为 `0/0`，但完整 session/
collaborator 迁移仍待完成。

2026-10-01 PRE-009 long-module inventory refresh：复核当前行数后确认 `dict_views.py` 496、`lifetimes.py` 442、
`tuples.py` 339、`builder_expressions.py` 463、`exception_try_callable_context.py` 482，均已有职责模块拆分证据；
计划清单已去除这些过期未完成标记。exception record flow、cleanup/EH/variables、expression-result storage 等真实大模块
及完整 session/state 迁移仍保留。

2026-10-01 PRE-009 codegen IR backend builder control-flow closure：builder 定位、block 状态与 branch/return/
invoke/landingpad/resume/switch 能力已拆至 `ir_backend_builder_control_flow.py`；原 facade 保留兼容 re-export、
memory/aggregate、arithmetic/cast 和完整 provider 聚合。zero-cost EH control-flow、terminator 状态、native provider
surface 与 LLVM ABI 边界保持不变。两个模块 BasedPyright `0/0`、Ruff/compileall，coding-standard strict `913/0`、
feature ownership passed；IR factory/native provider structure `14 passed / 32 subtests`。builder 其余 contract、cleanup
contract、composition-root、PRE-010 长函数与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-10-01 PRE-009 codegen IR backend builder family closure：memory/aggregate/call 与 arithmetic/comparison/cast
contract 已分别迁入 `ir_backend_builder_memory.py`、`ir_backend_builder_arithmetic.py`；`ir_backend_provider.py` 现仅
保留兼容聚合 protocol、完整 provider contract 和 migration manifest。builder method、zero-cost EH 控制流、native
provider surface 与 LLVM ABI 边界保持不变。三个模块 BasedPyright `0/0`、Ruff/compileall，coding-standard strict
`915/0`、feature ownership passed；IR factory/native provider structure `14 passed / 32 subtests`。facade 由 833 行降至
271 行；cleanup contract、composition-root、PRE-010 长函数与 PRE-013 最终 ABI/LLJIT/native 门禁仍待处理。

2026-10-01 PRE-013 full-suite probe record：尝试运行 `tests/unit` 与 `tests/integration` 全量套件，约两分钟无输出后
中止，未将其误报为通过。窄范围 IR factory/native provider、MIR EH、exception integration、payload/codegen EH 及
coding/ownership gate 证据保持有效；全量 compiler/integration、ABI、LLJIT/native 长门禁仍待执行。

2026-10-01 PRE-009 HIR closed-interface call contract closure：closed-interface ABI 参数检查、嵌套类型 mismatch、variant
member 选择/装箱与 runtime callable escape 已迁入 `call_closed_interface.py`；`CallExpressionInferenceMixin` 通过公开
`ClosedInterfaceCallMixin` 组合该职责，`call_expression_host.pyi` 同步声明所需协作能力。旧调用入口、诊断文本、HIR
类型/ABI 语义保持不变。新模块 BasedPyright `0/0`、Ruff/compileall，调用结构/interface ABI/scope semantics
`282 passed / 42 subtests`，coding-standard strict `916/0`，feature ownership passed；`calls.py` 由 601 行降至 362 行。
其余 call resolution、composition-root session/collaborator 与 PRE-013 最终 compiler/ABI/LLJIT/native 门禁仍待处理。

2026-10-01 PRE-009 MIR match binding contract closure：case binding、narrowed subject、tuple/class binding address、variant
subset materialization 与 callable-storage metadata 已迁入 `match_binding_lowering.py`；`match_control_flow.py` 保留
dispatch/condition/scope orchestration，并以 `_MatchBindingHost` 声明窄协作边界。MIR block/terminator、variant ABI、clean
callable metadata 与 cleanup 生命周期保持不变。新模块 BasedPyright `0/0`、Ruff/compileall，match pattern/variant/EH
`152 passed / 17 subtests`，coding-standard strict `917/0`，feature ownership passed；facade 619→298 行，新模块 451 行。
其余 EH/cleanup、composition-root 与 PRE-013 最终 compiler/ABI/LLJIT/native 门禁仍待处理。

2026-10-01 PRE-004 LLVM instruction dispatch collaborator closure：`LLVMCodeGen._translate_instr` 已迁入
`llvm_instruction_dispatch.py`，由 `LLVMInstructionDispatchHost` 与窄 `_VrefInstructionHost` 提供显式协作边界；root
仅保留 module/session 编排。dispatch 顺序、zero-cost EH、payload ownership、MIR/LLVM ABI 与 native provider surface
保持不变。新模块 BasedPyright `0/0`、Ruff/compileall，IR factory/native provider/interface ABI `55 passed / 57
subtests`，codegen EH 精准 `4 passed / 850 deselected`，feature ownership passed；`llvm_gen.py` 347 行、collaborator
210 行。完整 LLVM session/collaborator、numeric/objects/inline builtins 与 PRE-013 最终门禁仍待处理。

2026-10-01 PRE-009 codegen IR backend narrow contract closure：cache-key、constant 与 zero-cost EH provider 已分别
迁入 `ir_backend_cache_key_provider.py`、`ir_backend_constant_provider.py`、`ir_backend_eh_provider.py`；原 facade 继续
re-export 兼容名称并保留 builder/aggregate contract 与 migration manifest。cache identity、constant construction、native
provider surface 和 LLVM ABI 边界保持不变。四个模块 BasedPyright `0/0`、Ruff/compileall，coding-standard strict `912/0`、
feature ownership passed；IR factory/native provider structure `14 passed / 32 subtests`。builder contract、cleanup contract、
composition-root、PRE-010 长函数与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-10-01 PRE-002 tools MIR/HIR write-audit typing batch：`audit_mir_hir_writes.py` 的 AST visitor 已补齐显式
`module_path` 类型和 `NodeVisitor` override 标注，保持 HIR 语义写入登记、fail-closed 扫描和报告结构不变。目标模块
BasedPyright `0/0`、Ruff/compileall，结构测试 `2 passed`，coding-standard `921/0`；tools 其余 Any/unknown 类型和最终
compiler/ABI/LLJIT/native 门禁仍待完成。

2026-10-01 PRE-004 composition-root direct typing snapshot refresh：重新运行 `type_inference.py`、`lower.py` 与
`llvm_gen.py` 的直接 BasedPyright 检查，三者均为 `0 errors / 0 warnings`；该结果仅更新静态快照，不把完整
semantic/lowering/codegen session owner 解耦误报为完成。

2026-10-01 PRE-009 payload guard call-closure closure：将 exception_payload_guard_analyzer.py 的跨函数调用、解析目标和
参数递归 type-guard 传播迁入 exception_payload_guard_calls.py，主 analyzer 保留语句/分支编排与兼容委派，并以窄
_PayloadGuardOwner Protocol 回调主扫描器。主 analyzer 由 511 行降至 416 行；payload ownership、zero-cost EH fail-closed、
诊断和 MIR/LLVM ABI 未改变。新旧模块 compileall/Ruff/BasedPyright 0/0，coding-standard 922/0，MIR EH/exception
analysis 回归 176 passed / 60 subtests，dependency 558 modules / 2,103 edges / 0 SCC。全量 exception integration 长测
无输出后中止，未作为通过证据；其余大模块、composition-root 和 PRE-013 继续待办。

2026-10-01 PRE-002 tools TypeFlow gate CLI typing closure：tools/typeflow_gate.py 新增显式 _Arguments 数据模型、参数解析
helper 与 argparse 输入收窄，保持 gate/preset/category 选择及 dry-run/JSON/keep-going 语义不变。目标模块 compileall、Ruff、
BasedPyright 0/0，test_typeflow_gate 19 passed，全仓 coding-standard 922/0；tools 其他 gate reader/prepare/verify 类型
库存、完整 TypeFlow warning 收口和 PRE-013 长门禁仍未完成。

2026-10-01 PRE-002 callable-storage gate state contract：为 tools/compiler_gate_steps/callable_storage_prepare_02.py 增加
阶段专用 _CallableStoragePrepareState Protocol，显式声明 55 个 source/index/boolean/method_source 能力；运行时继续使用
既有 CompilerGateState，gate 顺序和状态字段不变。目标模块 BasedPyright 从 206 warnings 降至 0/0，Ruff/compileall 与
container cleanup structure `8 passed / 18 subtests` 通过，coding-standard `922/0`。完整 compiler runtime optimization
gate 无输出后中止，未作为通过证据；其他 gate phase state contract 和 PRE-013 继续待办。

2026-10-01 PRE-002 callable-storage gate HIR fixture contract：为 callable_storage_prepare_05.py 增加阶段专用 Protocol，
显式建模 HIR 类型构造器、源码探针、递归 callable-storage fixture 与 IR 检查结果字典；gate token、fixture 形状和 ABI 判定
保持不变。目标 BasedPyright 从 146 warnings 降至 0/0，Ruff/compileall、container cleanup structure `8 passed / 18 subtests`
及 coding-standard `922/0` 通过；其余 verify/workspace state contract 与 PRE-013 完整 runtime gate 继续待办。

2026-10-01 PRE-002 simple compiler gate phase cleanup：清理 callable_storage_prepare_01 的一处隐式字符串拼接，并为
destructor_policy_prepare_02 增加最小阶段 state Protocol，明确 checks、源码探针和错误列表类型；gate token、检查条件和
状态写入不变。两个模块 compileall/Ruff/BasedPyright 均为 0/0，coding-standard 922/0；其余 verify/workspace state contract
与 PRE-013 runtime gate 继续待办。

2026-10-01 PRE-002 external lifecycle fixture string cleanup：external_lifecycle_prepare_03/04 的 29 处隐式源码字符串拼接
已显式化，textwrap.dedent 输入、样例语义和 gate 状态字段保持不变。两个阶段 compileall/Ruff/BasedPyright 均为 0/0，
coding-standard 922/0；其他 external lifecycle workspace/verify state contract 与 PRE-013 runtime gate 继续待办。

2026-10-01 PRE-002 external lifecycle compile probe contract：external_lifecycle_prepare_09.py 增加窄 compile-file 与阶段
state Protocol，显式声明 source/root/compile 入口和生命周期探针回调，并消费文件写入返回值；编译参数、IR 函数提取和 gate
状态字段不变。目标模块 compileall/Ruff/BasedPyright 0/0，coding-standard 922/0；其他 external lifecycle state contract
与 PRE-013 runtime gate 继续待办。

2026-10-01 收口门禁复核：撤回未通过验证的 `TypeInferenceSession` 试验性改动，工作树保持干净。轻量门禁通过：全目录
`compileall`、Python coding-standard strict `921 modules / 0 findings`、feature ownership `findings=[]`、compiler dependency
`557 modules / 2,097 edges / 0 SCC`；已改 tools/TypeFlow adapter/ownership 结构窄测合计 `178 passed`。未将全量 compiler/integration、
ABI、LLJIT/native 长门禁误报为通过，三大 composition-root 完整 session/collaborator、剩余大模块、PRE-010/PRE-011 和 PRE-013
继续列为未完成。

2026-10-01 PRE-002 external lifecycle prepare-02 string cleanup：将 prepare-02 的 19 处隐式源码字符串拼接改为显式拼接，保持
`textwrap.dedent` 内容、fixture 行为、gate 状态字段与 ABI 边界不变。目标模块 BasedPyright/Ruff/compileall 0/0，coding-standard
strict `922/0`；其他 gate state contract 与 PRE-013 runtime gate 继续待办。

2026-10-01 PRE-002 external lifecycle workspace-01 message cleanup：将 workspace-01 的 26 处隐式异常消息拼接显式化，异常文本、
gate 检查语义和 ABI 边界保持不变。Ruff/compileall 通过；BasedPyright 余下 170 条均为共享 `CompilerGateState` 的 reportAny，
state Protocol 与 PRE-013 runtime gate 继续待办。

2026-10-01 PRE-002 compiler gate fixture string normalization batch：对 `tools/compiler_gate_steps/` 34 个阶段批量显式化
1,286 处隐式字符串拼接并清理 143 个无占位符 `f` 前缀；dedent fixture、异常文本、gate token、探针和 ABI 边界保持不变。
目录 BasedPyright `0 errors / 6,889 warnings` 且 implicit-concat 为 0，Ruff/compileall 及 coding-standard strict `922/0`
通过；AST dedent 字符串值比较无差异。剩余主要是共享 state `reportAny` 与 PRE-013 长门禁。

2026-10-01 PRE-002 compiler gate unused-result closure：为 9 个阶段的 46 个纯副作用调用补充 `_ =`，明确写文件、编译探针和
fixture 准备调用的返回值被有意忽略；调用顺序、异常传播、gate 判定与 ABI 边界不变。目录 BasedPyright `0 errors / 6,843 warnings`、
`reportUnusedCallResult=0`，Ruff/compileall 与 coding-standard strict `922/0` 通过。

2026-10-01 PRE-002 external lifecycle prepare-07 state contract：为 prepare-07 增加阶段专用 state Protocol，显式声明 fixture 写入、
可执行探针、externalized 编译和 8 组 IR 检查回调；回调安装顺序、source/check/error 字段、zero-cost EH 检查和 ABI 探针保持不变。
目标模块 BasedPyright 从 40 条告警降至 0/0，Ruff/compileall 与 coding-standard strict `922/0` 通过。

2026-10-01 PRE-002 external lifecycle workspace-02 state contract：为 workspace-02 增加专用 state Protocol，显式声明 fixture
source、探针回调、返回码、checks 和 errors 能力；18 组 executable probe 的顺序、stderr 边界、异常传播、检查条件与 ABI 语义不变。
目标模块 BasedPyright 从 167 条告警降至 0/0，Ruff/compileall 与 coding-standard strict `922/0` 通过。

2026-10-01 PRE-002 external lifecycle workspace-06 state contract：为 workspace-06 收窄 externalized/module-global/container 编译回调、
parameter IR 检查回调、检查字典、source/IR 字段和错误状态；variant/list/container cleanup、zero-cost EH 检查顺序与 ABI 边界不变。
目标模块 BasedPyright 从 227 条告警降至 0/0，Ruff/compileall 与 coding-standard strict `922/0` 通过。

2026-10-01 PRE-002 external lifecycle workspace-05 state contract：为 workspace-05 收窄 externalized 编译、5 组 IR 检查回调、10 组
检查字典、source/IR 字段；tuple/dict/list/variant/array 参数 cleanup、resume、异常检查顺序与 ABI 边界保持不变。目标模块
BasedPyright 从 233 条告警降至 0/0，Ruff/compileall 与 coding-standard strict `922/0` 通过。

2026-10-01 PRE-002 external lifecycle workspace-08 state contract：为 workspace-08 声明专用 state Protocol，收窄 4 个 module-global
compile callback、4 组 IR 检查字典与 IR 文本字段；tuple/set/dict/list lifecycle/rollback 探针顺序、zero-cost EH 检查和 ABI 边界不变。
目标模块 BasedPyright 从 124 条告警降至 0/0，Ruff/compileall 与 coding-standard strict `922/0` 通过。

2026-10-01 PRE-002 external lifecycle workspace-07 state contract：为 workspace-07 收窄 6 个 module-global lifecycle/rollback 编译回调、
6 组 IR 检查字典和 15 个 IR 文本字段；dict/variant/array 探针顺序、异常传播、zero-cost EH 检查和 ABI 边界保持不变。目标模块
BasedPyright 从 191 条告警降至 0/0，Ruff/compileall 与 coding-standard strict `922/0` 通过。
BasedPyright 从 233 条告警降至 0/0，Ruff/compileall 与 coding-standard strict `922/0` 通过。

2026-10-01 PRE-002 external lifecycle workspace-04 state contract：为 workspace-04 收窄 externalized 编译、5 组 IR 检查回调、10 组
检查字典、source/IR 字段；tuple/set/dict/variant 参数 cleanup、resume、异常检查顺序与 ABI 边界保持不变。目标模块 BasedPyright
从 227 条告警降至 0/0，Ruff/compileall 与 coding-standard strict `922/0` 通过。

2026-10-01 PRE-002 external lifecycle workspace-03 state contract：为 workspace-03 收窄 executable/externalized 编译回调、5 组 IR
检查回调、10 组检查字典、source/IR 字段和返回码；external declaration、cleanup landing、resume、异常探针顺序与 ABI 边界不变。
目标模块 BasedPyright 从 236 条告警降至 0/0，Ruff/compileall 与 coding-standard strict `922/0` 通过。

2026-10-01 PRE-002 external lifecycle finish state contract：finish 阶段通过专用结果 Protocol 收窄 48 组 lifecycle/IR 检查字典、
checks/errors、ABI shape 和 scanner omissions；汇总键名、检查顺序与 fail-closed 判定不变。目标模块 BasedPyright 从 198 条告警降至 0/0，
Ruff/compileall 与 coding-standard strict `922/0` 通过。

2026-10-01 PRE-002 callable-storage finish state contract：callable-storage finish 通过专用 Protocol 收窄 54 组 type-object/vref/variant
检查字典、shape、scanner/accessor 列表和错误状态；输出结构、检查顺序与 fail-closed 判定不变。目标模块 BasedPyright 从 119 条告警降至
0/0，Ruff/compileall 与 coding-standard strict `922/0` 通过。

2026-10-01 tools gate static snapshot：state-contract、fixture normalization 和 finish-result 批次后，`tools/compiler_gate_steps/`
BasedPyright 为 `58 files / 0 errors / 5,086 warnings`；Ruff/compileall 与 coding-standard strict `922/0` 通过。剩余主要是
callable-storage verify 的共享 codegen/MIR state `reportAny`，全仓静态类型、composition-root 完整迁移和 PRE-013 仍未完成。

2026-10-01 PRE-002 callable-storage prepare/verify payload typing batch：为 prepare-03/04 的 raw-check 字典、violation 列表及
verify-01/04/08 的 iterator/payload/union extraction 记录集合收窄局部类型，保持 probe 顺序、cleanup payload、所有权和 ABI 判定不变。
gate steps BasedPyright 从 `5,086` 降至 `5,042` warnings，仍为 0 errors；目标文件 Ruff/compileall 通过。剩余主要是 verify 阶段共享
codegen/MIR collaborator 的 `reportAny`，composition-root 完整迁移和 PRE-013 仍未完成。

2026-10-01 PRE-010 MIR projected callable metadata closure：将 `expression_projected_metadata.py` 的 projected callable metadata
应用逻辑拆为 ref/cref、list/dict/set、tuple 三个窄协作方法，facade 仅保留基础 ABI 写入与顺序编排；metadata 优先级、ref-inner/
tuple-inner 字段、set/list 特殊处理、payload ownership 和 MIR ABI 行为保持不变。目标模块/host stub BasedPyright、Ruff、compileall
通过；callable-storage ABI `202 passed / 3 subtests`，MIR EH `143 passed`。其余 PRE-010、composition-root session/collaborator 与
PRE-013 全量门禁仍未完成。

2026-10-01 PRE-010 MIR callable-list subscript closure：将 list subscript 的 8 组来源投影判定抽为独立协作方法，主方法保留
canonical type、协作调用和通用 slice fallback；clean callable storage 的 fail-closed、递归来源与 ABI 语义不变。目标模块/host stub
BasedPyright、Ruff、compileall 通过；callable-storage ABI 与 MIR EH 回归合计 `345 passed / 3 subtests`。其余 PRE-010、composition-root
session/collaborator 和 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-004 HIR class-method specialization orchestration closure：将 class method 调用的 generic/varargs/kwargs/class-constraint/
duck/union 单态化顺序抽为专用协作方法，主入口保留方法解析、receiver/interface 约束、参数完成和 destructor boundary；`skip_self`、owner
class、resolved function/type 与 ABI 行为保持不变。目标模块/host stub BasedPyright、Ruff、compileall 通过；call-expression structure
`10 passed / 42 subtests`。完整 TypeInferrer session/collaborator owner 迁移和 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-010 MIR try-body statement closure：将 try-body 单语句的 raise/return/nested-try/decl/del/cleanup/dynamic-call 判定与
callable context 推进抽为独立协作方法，主方法仅保留结构遍历和 fail-closed 汇总；保持 nested try 裁剪、cleanup effect、callable proof
与 zero-cost EH 语义不变。目标模块/host stub BasedPyright、Ruff、compileall 通过，MIR EH `143 passed`，exception integration
`282 passed / 35 subtests`，coding-standard strict `922/0`；其余 PRE-010/PRE-011、composition-root session/collaborator 和 PRE-013
全量门禁仍未完成。

2026-10-01 PRE-010 MIR variable redefinition closure：将变量声明 lowering 中 initialized redefinition 的目标解析、class assignment、
callable ABI、cleanup-before-store 和 metadata 同步抽为独立协作方法；普通声明、global redefinition、variant-union 初次写入、legacy
callable slot 与 match narrowing invalidation 顺序保持不变。目标模块 compileall/Ruff 通过，callable-storage ABI `202 passed / 3 subtests`、
container integration `127 passed`，coding-standard strict `922/0`；fragment 的开放式 mixin BasedPyright 诊断与基线一致。其余
PRE-010/PRE-011、composition-root session/collaborator 和 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-010 MIR catch-statement analysis closure：将 `exception_catch_statement_analysis.py` 的 payload safety、return 特殊控制流和
generic cleanup/call-effect 判定抽为窄协作方法；catch 主编排继续保持 raise、nested try、break/continue、delete、var-decl 的原有 fail-closed
顺序与 host contract。MIR EH `143 passed`、exception integration `282 passed / 35 subtests`、compileall/Ruff 与 coding-standard strict
`922/0` 通过。剩余 composition-root owner migration、PRE-010/PRE-011 特殊长函数和 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-010 MIR body-unwind analysis closure：将 `exception_body_unwind_analysis.py` 的 for-loop clean-callable 传播和单条语句后
状态更新抽为独立协作方法，body 总控由 236 行降至 127 行；保持异常集合顺序、payload alias/container、legacy callable boundary、
clean callable iterator 证明和 fail-closed 截断语义不变。compileall/Ruff、MIR EH `143 passed`、exception integration `282 passed /
35 subtests` 与 coding-standard strict `922/0` 通过。其余 PRE-010/PRE-011、composition-root owner migration 和 PRE-013 全量门禁仍待处理。

2026-10-01 PRE-010 MIR statement-unwind analysis closure：将 `exception_statement_unwind_analysis.py` 的 raise 分析与 if/match/while/for
递归分支扫描抽为独立协作方法，主方法由 290 行降至 166 行；bare raise、record-view re-raise、用户异常对象、精确异常名及共同 clean
proof 合并顺序保持不变。compileall/Ruff、MIR EH `143 passed`、exception integration `282 passed / 35 subtests` 通过；剩余
PRE-010/PRE-011、composition-root owner migration 和 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-010 HIR loop inference closure：将 for-loop iterable normalization、collection/iterator family target inference 与
protocol fallback 抽为独立协作方法，主入口保留 assigned/deleted/destructor state 生命周期和 body inference；range/enumerate、target arity、
dict-view 与 protocol dispatch 顺序保持不变。目标模块 compileall/Ruff 通过，tuple/enumerate integration `59 passed`，coding-standard
strict `922/0`；开放式 mixin BasedPyright 诊断与基线一致。其余 PRE-010/PRE-011、composition-root session/collaborator 和 PRE-013 全量
门禁仍未完成。

2026-10-01 PRE-010 HIR loop iterable-family dispatch closure：进一步将 iterable normalization 与 collection/iterator/protocol family dispatch
分为两个窄协作方法；生命周期总控继续负责 state snapshot、body inference 与 restore，原 coercion、target 顺序和错误边界保持不变。
目标模块 compileall/Ruff 通过，tuple/enumerate integration `59 passed`，coding-standard strict `922/0`；开放式 mixin BasedPyright 未新增
诊断。其余 PRE-010/PRE-011、composition-root session/collaborator 和 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-010 HIR comparison/membership closure：将 binary comparison/membership family 的容器检查、tuple comparability、sequence
protocol dispatch 与 primitive validation 抽为独立协作方法；主方法保留 overload、pointer、arithmetic 与 fallback 编排，dict/list/set/
array/tuple/dict-view coercion、membership metadata 和错误边界保持不变。目标模块 compileall/Ruff 通过，operator/tuple integration `64
passed`，coding-standard strict `922/0`；开放式 mixin BasedPyright 诊断与基线一致。其余 PRE-010/PRE-011、composition-root
session/collaborator 和 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-010 HIR return expression closure：将 return value 的 storage expression inference 与 variant boxing 抽为独立协作方法，
statement 总控继续负责 return constraint、closed ABI、protocol coercion、escape 与 numeric checks；list/dict/set storage、variant boxing 和
bare-return tracking 顺序保持不变。目标模块 compileall/Ruff 通过，cref integration `30 passed`；scope-overloader 的 3 个 const-eval
断言在反向基线复现（`3 failed / 109 deselected`），未归因于本批；coding-standard strict `922/0`。其余 PRE-010/PRE-011、composition-root
session/collaborator 和 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-010 HIR return statement closure：将 `_infer_stmt` 的 return 分支完整移入 `_infer_return_stmt`，并将 protocol/closed-ABI/
storage/escape 校验集中于 `_validate_return_value`；通用 dispatch 仅保留语句分派，inferred-return、variant boxing、vref/function escape
和 numeric conversion 顺序保持不变。`_infer_stmt` 由 166 行降至 29 行；compileall/Ruff、HIR structure `17 passed / 41 subtests` 通过，
scope-overloader `109 passed`，3 个 const-eval 失败在反向基线复现；coding-standard strict `922/0`。其余 PRE-010/PRE-011、composition-root
session/collaborator 和 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-010 HIR subscript family closure：将 subscript 的 list/array/set/dict/tuple/variant 与 resolved-getitem 分支抽为独立
协作方法，主方法保留 operand inference、narrowing、cref/ref、slice 和 index-shape 编排；dict key/kwargs、bounds、fail-closed 与 sequence
metadata 语义保持不变。`_infer_subscript_expr` 由 124 行降至 57 行；compileall/Ruff、container+tuple integration `186 passed`、
coding-standard strict `922/0` 通过，开放式 mixin BasedPyright 与基线一致。其余 PRE-010/PRE-011、composition-root session/collaborator
和 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-010 MIR finally-body cleanup analysis closure：将 finally body 扫描中的循环 target clean-context 更新、return-call
zero-cost 判定抽为窄协作方法，主扫描保留 statement walker 与 fail-closed 分支顺序；zero-cost EH、nested try、cleanup 和 clean callable
context 语义不变。目标模块/host stub BasedPyright、Ruff、compileall 通过，MIR EH `143 passed`，coding-standard strict `922/0`；其余
PRE-010/PRE-011、composition-root session/collaborator 和 PRE-013 全量门禁仍未完成。
2026-10-01 PRE-010 MIR finally-return analysis closure：将 `exception_finally_return_analysis.py` 的 if/match 分支递归与 for-loop
调用/context 传播抽为独立协作方法，主扫描由 241 行降至 179 行；保持 return-call zero-cost、nested try、loop clean proof、显式
exception ABI 和 fail-closed 顺序不变。compileall/Ruff、MIR EH `143 passed`、exception integration `282 passed / 35 subtests` 通过；
其余 PRE-010/PRE-011、composition-root owner migration 与 PRE-013 全量门禁仍待处理。

2026-10-01 PRE-010 MIR finally-loop exit analysis closure：将 `exception_finally_loop_analysis.py` 的 if/elif/else/match 分支递归与
clean-context copy 抽为窄协作方法，主扫描由 240 行降至 192 行；loop-exit 事实、nested try、cleanup/call effect 和 zero-cost EH
边界保持不变。compileall/Ruff、MIR EH `143 passed`、exception integration `282 passed / 35 subtests` 通过；剩余 PRE-010/PRE-011、
composition-root owner migration 与 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-010 MIR finally-loop leaf analysis closure：进一步将 `exception_finally_loop_analysis.py` 的 var/del/call leaf 判定与
clean/legacy callable 状态更新抽为窄协作方法，主体由 192 行降至 147 行；class-value initializer unwind、call boundary、cleanup 与
loop-exit fail-closed 语义保持不变。compileall/Ruff、MIR EH `143 passed`、exception integration `282 passed / 35 subtests` 通过；剩余
PRE-010/PRE-011、composition-root owner migration 与 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-004 TypeInferrer module-session ownership increment：新增 `TypeInferenceModuleSession` 集中拥有当前模块与 binding
索引，`infer()`/`configure_module_bindings()` 改为显式 session API；现有 mixin 私有访问通过明确属性边界兼容，声明顺序、alias/protocol
检查和 monomorphized append 行为保持不变；同时将 semantic/Cref host 的共享属性契约显式化，并用受控 replacement 取代 mixin 直接写入。目标 BasedPyright `0 errors / 0 warnings`；HIR structure `17 passed / 41 subtests`，scope-overloader
`126 passed`，3 个 const-eval 失败在既有 baseline 复现，compileall/Ruff 与 coding-standard strict `924/0` 通过。完整 TypeInferrer/MirLowerer/LLVMCodeGen
session/collaborator 迁移仍未完成。

2026-10-01 current gate snapshot：手写编译器范围 compileall 通过；排除 generated primitive/Unicode/ANTLR 后 Ruff 通过；feature ownership
 audit `0 findings`，compiler dependency `560 modules / 2108 edges / 0 SCC`。coding-standard strict 为 `924/0`，TypeInferrer/session
 目标文件 BasedPyright 为 `0/0`。全仓 BasedPyright 仍为 `4603 errors / 28114 warnings`；`tests/unit` 收集 `4556` 项，本轮长测因无输出
 中止，未作为全量通过证据。PRE-013 全量 compiler/ABI/LLJIT/native 门禁与三大 composition-root 完整迁移继续保持未完成状态。

2026-10-01 PRE-010 MIR zero-cost try catch-body closure：将 zero-cost try 的 catch binding、body lowering、消费 cleanup 与旧 binding
 恢复抽为独立协作方法；总控保留 layout、unmatched rethrow、outer cleanup 生命周期和 after-block 编排。payload ownership、catch
 cleanup、显式 exception ABI 与 zero-cost EH 顺序保持不变；目标模块 BasedPyright `0/0`，compileall/Ruff 通过，MIR EH 与 exception
 integration `425 passed / 35 subtests`。剩余特殊长函数、composition-root 完整 owner migration 与 PRE-013 全量门禁仍未完成。

2026-10-01 PRE-004 MIR declaration-session ownership increment：新增 `MirLoweringModuleSession` 集中拥有 class/protocol 声明与
class field/method ABI 索引；`MirLowerer` 通过显式 properties 提供兼容视图，函数级执行状态和 EH/cleanup 生命周期未混入 session。
结构测试 `8 passed / 11 subtests`，MIR EH 与 exception integration `434 passed / 46 subtests`，目标模块 BasedPyright/Ruff/compileall
通过。该批次只推进 MirLowerer owner migration，三大 root 完整迁移与 PRE-013 全量门禁仍未完成。

2026-10-01 post-session gate refresh：新增 session 后 coding-standard strict 为 `925 modules / 0 findings`；feature ownership `0 findings`；
compiler dependency `561 modules / 2111 edges / 0 SCC`。这些是局部门禁证据，不代表全仓 BasedPyright、完整 composition-root 迁移或 PRE-013
全量 compiler/ABI/LLJIT/native 验证完成。

2026-10-01 PRE-009 HIR module-load context closure：新增私有 `_ModuleLoadContext` 收拢 load/import recursion 的 cache、路径、module name、
TypeFlow bootstrap 与 profiler 依赖，保持 `load_semantic_hir()` 公共签名及 semantic phase 顺序不变。目标模块 compileall/Ruff/BasedPyright
`0 errors`，scope/ref-model integration `513 passed`；其他大模块、composition-root 完整 owner migration 与 PRE-013 全量门禁仍未完成。

2026-10-01 static type gate refresh：目录级 BasedPyright 为 `typeflow/ 189 files / 0 errors / 7735 warnings`、`tools/ 125 files / 0 errors /
6036 warnings`；`cyc/` 全目录为 `664 files / 4618 errors / 14428 warnings`，含 ANTLR/generated parser。该证据不替代排除生成源后的
手写 compiler 类型门禁，也不代表 PRE-002/PRE-013 完成。

2026-10-01 syntax-unit plan baseline refresh：将模块依赖快照更新为 `561 modules / 2111 edges / 0 SCC`，coding-standard 更新为
`925 modules / 0 findings`，并登记 TypeInferrer session、MIR catch-body、MirLowerer declaration session 与 HIR module-load context
四个后续结构批次；完整 composition-root migration 与 PRE-013 仍保持未完成。

2026-10-01 PRE-002 MIR builtin-call host contract closure：为 `call_builtins.py` 补齐 built-in、sequence protocol、各 iterator storage、ownership
flag、lvalue materialization 与 callable-storage metadata 的 `FunctionLoweringHost` 静态能力声明；为 `MirLowerer` class field/method session view
恢复兼容 setter。BasedPyright/Ruff/compileall 目标门禁通过，sequence iterator + callable-storage 精准回归 `264 passed / 3 subtests`；行为、zero-cost
EH 与 callable-storage ABI 保持不变。该批次不代表三大 composition-root 完整 owner migration 或 PRE-013 全量门禁完成。

2026-10-01 PRE-002 MIR variable-lowering host contract closure：为 `variables.py` 补齐变量重定义、constructor、function alias、dict-view、tuple
metadata、cleanup owner 与 callable-storage 协作的 `FunctionLoweringHost` contract；仅增加 HIR 类型/constructor call 的静态收窄。目标
BasedPyright/Ruff/compileall 通过，container + class-assign integration `153 passed`；MirLowerer 完整 session/collaborator migration 与 PRE-013
全量门禁仍未完成。

2026-10-01 PRE-002/PRE-010 MIR dict-view membership context closure：将 `dict_view_membership.py` 的宽 `dict[str, object]` block 状态收窄为命名
`_DictViewMembershipBlocks`，并登记 membership scan、dict-view key/value、tuple element 与 block-step host contract。目标
BasedPyright/Ruff/compileall 通过，dict-view/membership 精准回归 `49 passed`；不改变扫描、cleanup 或 ABI 顺序。

2026-10-01 post-MIR host-contract type snapshot：三个 MIR host-contract 批次后，`basedpyright cyc` 在排除 ANTLR/generated parser 后为
`3298 errors / 9094 warnings`（此前 `4618 / 14428`）。该下降证明局部 fragment contract 收窄有效，但开放式 mixin 级联仍存在，不能宣称
PRE-002 全仓类型门禁或 PRE-013 完成。

2026-10-01 PRE-010 TypeFlow sequence dict-operation closure：`engine_sequence_methods.py` 的 `dict.get` 与 `dict.pop` 分支已分别迁入
独立推导方法，root 只保留 union receiver 遍历、storage type 解析和结果 join；静态 key、默认值、缺失 key 与动态 disjoint 诊断顺序
保持不变。目标 compileall/Ruff/BasedPyright 通过，精准 dict get/pop `9 passed`，TypeFlow 单元全集 `2129 passed / 383 subtests`。
该批次未触碰生成代码或 `lljit/`；其余 TypeFlow 大方法、tools gate、composition-root 完整 owner migration 和 PRE-013 仍未完成。

2026-10-01 PRE-010 TypeFlow dict mutation closure：继续将 `dict.setdefault` 的静态结果与 `dict.update` 的参数验证迁出 sequence
method 总控；receiver union、key presence、默认值、hashability 与 key/value assignability 顺序保持不变。目标 compileall/Ruff/BasedPyright
通过，dict method 精准回归 `45 passed / 10 subtests`，TypeFlow 单元全集 `2129 passed / 383 subtests`。其余 TypeFlow 大方法、tools gate、
composition-root owner migration 和 PRE-013 仍未完成。

2026-10-01 PRE-010 TypeFlow set-operation closure：将单个 set 成员的 mutation/relation/binary-result 推导收口到独立方法，sequence
root 只保留 union receiver 遍历与 join；参数 arity、iterable assignability、hashability、const entries 和 object metadata 语义不变。
目标 compileall/Ruff/BasedPyright 通过，set 精准回归 `82 passed / 13 subtests`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow sequence-search closure：将 `index`/`count` 的 str、range、tuple、array、list/ilist 分支迁入单成员
analyzer，root 仅负责 union receiver 遍历与 join；bounds 校验、静态 missing 诊断和 unknown-const 语义保持不变。目标 compileall/Ruff/
BasedPyright 通过，index/count 精准回归 `246 passed / 5 subtests`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow expression-call orchestration closure：普通 call 与 method call 的 expected annotations、argument inference、
dispatch 和 effect application 已拆为窄职责方法，expression root 只保留 grammar dispatch；iterator exhaustion、readonly receiver 与
allocation metadata 顺序不变。目标 compileall/Ruff/BasedPyright 通过，调用/方法精准回归 `445 passed / 249 subtests`，TypeFlow 全集
`2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow collection-literal closure：list/array/set/tuple/dict literal 的 child traversal 与 materialization 已迁入
独立 grammar-family 方法，root 只做 collection dispatch；dict key/value 顺序、container effect 与 storage metadata 保持不变。目标
compileall/Ruff/BasedPyright 通过，literal/collection `53 passed`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow operator-expression closure：binary/unary expression 的 operand inference、ref normalization、operator
dispatch 与 effect application 已迁入独立方法；membership read、operator site key 与 effect 顺序不变。目标 compileall/Ruff/BasedPyright
通过，operator 精准回归 `43 passed / 3 subtests`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow field/index access closure：field/index 的 module namespace fallback、receiver/index inference、getitem effect
与 deallocated-region 检查已迁入独立 access 方法，expression root 只做 access dispatch。目标 compileall/Ruff/BasedPyright 通过，field/index
精准回归 `403 passed / 105 subtests`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow reference-expression closure：slice/deref/ref-of 的 bounds、deref、lvalue binding、getitem effect 与
rvalue ref coercion 已迁入独立方法，expression root 只保留语法族 dispatch。目标 compileall/Ruff/BasedPyright 通过，精准回归
`80 passed / 11 subtests`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow list-prefix pop closure：带未知尾部的 list-prefix `pop` 静态事实已迁入独立方法，保留常量正/负索引、
dynamic index、tail metadata 和 fail-closed 清理语义。目标 compileall/Ruff/BasedPyright 通过，精准回归 `37 passed / 3 subtests`，
TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-dict update closure：`dict.update` 的 source resolution、constructor/prefix fallback、dynamic update 与
entry merge 已迁入独立方法；remove/pop/popitem/setdefault 与 fail-closed 边界保持不变。目标 compileall/Ruff/BasedPyright 通过，精准回归
`52 passed / 20 subtests`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow sequence-search collection closure：tuple/array/list/ilist 的 index/count 成员分析已从 search helper 中
继续抽为 collection analyzer，保留 bounds、overlap、static missing 和 unknown-const 边界。目标 compileall/Ruff/BasedPyright 通过，
精准回归 `246 passed / 5 subtests`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-list extend closure：`list.extend` 的静态 iterable、sized iterable、prefix iterable 与未知尾部
fallback 已迁入独立协作者；元素 storage coercion、prefix tail ownership metadata、extra value 写入和 fail-closed 语义保持不变。目标
compileall/Ruff/BasedPyright 通过，list-extend/prefix 精准回归 `48 passed`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-dict mutation closure：`dict.remove`、`dict.pop`、`dict.setdefault` 的静态键/动态键事实更新已迁入
独立协作者；dynamic-key disjoint、默认值构造、fail-closed 清理和静态 entry ownership 语义保持不变。目标 compileall/Ruff/BasedPyright
通过，dict mutation 精准回归 `32 passed`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-list indexed mutation closure：静态 list 的 `insert`/`pop` 索引变更、空容器、动态 index、负索引和
越界检查已迁入独立协作者；element storage coercion、dynamic pop/insert facts 与错误边界保持不变。目标 compileall/Ruff/BasedPyright
通过，list insert/pop 精准回归 `59 passed`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-list ordered mutation closure：静态 list 的 `remove`、`reverse`、`sort`、`clear` 变更与排序
key/reverse、fail-closed 清理已迁入独立协作者；remove maybe-present、排序调用点 metadata 和静态 entries 语义保持不变。目标
compileall/Ruff/BasedPyright 通过，list mutation 精准回归 `75 passed`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-list prefix insert closure：带未知尾部 list-prefix 的 `insert` 索引、storage coercion、正/负常量、
动态 index 与 fail-closed 分支已迁入独立协作者；prefix tail metadata 和 extra value ownership 语义保持不变。目标 compileall/Ruff/BasedPyright
通过，list-prefix/insert 精准回归 `5 passed`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow method-effects receiver dispatch closure：builtin method effects 的单 receiver-type 分支与用户方法 summary
dispatch 已迁入显式协作者；kwargs normalization、interface receiver substitution、stop-iteration、sort callback、mutation facts 和
summary materialization 语义保持不变。目标 compileall/Ruff/BasedPyright 通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow positional custom-method dispatch closure：无 kwargs method-effects 的 class-layer lookup、generic
specialization、interface receiver narrowing 与 summary materialization 已迁入独立协作者；stop-iteration 过滤、layer short-circuit 和
effect join 语义保持不变。目标 compileall/Ruff/BasedPyright 通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow positional builtin-effects closure：无 kwargs method-effects 的 direct builtin receiver effects 与单一
receiver-type builtin dispatch 已迁入独立协作者；sort stop-iteration、callback effects、readonly path、mutation cleanup 和 static-facts
更新语义保持不变。目标 compileall/Ruff/BasedPyright 通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow expected-collection expression closure：期望类型驱动的 tuple/list/array/set/dict literal child inference 与
materialization 已迁入独立协作者；element annotation propagation、child evaluation order、dict key/value pairing 和 environment
threading 语义保持不变。目标 compileall/Ruff/BasedPyright 通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow builtin-call iterable effects closure：`sorted`、`min/max` 与声明式 consumed-iterable effects 已迁入独立
协作者；reverse bool-like、iterable stop-prefix、key callback、ref-like read 和 ordered environment threading 语义保持不变。目标
compileall/Ruff/BasedPyright 通过，模块无 100 行以上函数，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow summary direct-binding closure：summary global、maybe-global 与 captured binding materialization 已迁入
独立协作者；scope shadowing、storage type、variant join、initialization/version 和 materialization-site 语义保持不变。目标
compileall/Ruff/BasedPyright 通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow summary delete-effects closure：summary binding phase 的 definite field/index deletes 与 maybe-deleted
ownership facts 已分为独立协作者；field/index/container lookup、static index fallback、region deletion、maybe object IDs 和 original
lookup environment 语义保持不变。目标 compileall/Ruff/BasedPyright 通过，阶段方法低于 125 行，TypeFlow 单元全集
`2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow generic expected collection closure：静态 generic expected binding 的 tuple/array/list/set/dict literal
materialization 已迁入独立协作者；recursive static evaluation、array validation、dict pairing 与 fail-closed TypeFlowError 语义保持不变。
目标 compileall/Ruff/BasedPyright 通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow method-value receiver dispatch closure：positional method value 的单一 receiver-type builtin/custom/interface
dispatch 已迁入独立协作者；readonly receiver blocked、invalid type reporting、interface slot fallback、generic specialization 和
summary value join 语义保持不变。目标 compileall/Ruff/BasedPyright 通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow named method summary dispatch closure：named method value 的 class-layer lookup、generic specialization、
interface receiver narrowing 与 readonly summary materialization 已迁入独立协作者；builtin normalization、interface slot fallback、invalid
type reporting 和 variant join 语义保持不变。目标 compileall/Ruff/BasedPyright 通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow generic expected conditional closure：静态 generic expected binding 的 conditional refinement、constant branch
selection 与 variant join 已迁入独立协作者；bool-like guard、condition refinement、branch environment 和 unknown-constant join 语义保持
不变。目标 compileall/Ruff/BasedPyright 通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow protocol function-adapter closure：protocol method 删除重复 `FunctionDef` metadata mapping，统一复用
`adapt_function`；`HirProtocolMethod` 成为该 canonical mapper 的显式输入，并固定 protocol method `external=False`，associated-type
qualification 与 declared effect/ownership metadata 保持不变。adapter `168 passed`、TypeFlow `2129 passed / 383 subtests`，
compileall/Ruff/BasedPyright 通过，`adapt_protocol` 低于 40 行。

2026-10-01 PRE-010 TypeFlow function contract-adapter closure：canonical `adapt_function` 已按基础签名、返回所有权、写入副作用和
删除/全局副作用拆为有序阶段；普通函数与 protocol method 共用入口、method self 注解、generic metadata、`external` 判定和全部
declared effect 字段保持不变。adapter `168 passed`、TypeFlow `2129 passed / 383 subtests`，compileall/Ruff/BasedPyright 通过，
全仓 Python 规范为 `925 modules / 0 findings`。

2026-10-01 PRE-010 TypeFlow summary convergence state closure：summary solver 删除重复的 `previous_*` effect-state 镜像，下一轮
join 直接消费当前 `FunctionSummary`，同时保留 `replace`、收敛比较与 copy 状态迁移顺序；payload/ownership facts 不变。目标模块
compileall/Ruff/BasedPyright 通过，全仓 Python 规范 `925 modules / 0 findings`，TypeFlow `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow typed-index dispatch closure：index value 总控仅负责 slice 校验、单类型协作者编排、invalid 累积与
deleted-slot 收尾；slice/ref-like/container/tuple/dict/fallback 行为和 value ownership metadata 保持不变。总控由 175 行降至 41 行，
目标模块 compileall/Ruff/BasedPyright 通过，TypeFlow `2129 passed / 383 subtests`。

2026-10-01 PRE-013 targeted regression recheck：container `127 passed`、vref `207 passed / 4 subtests`、exception integration
`282 passed / 35 subtests`、MIR EH `143 passed`、callable/exception/vref ABI `229 passed / 3 subtests`。完整 codegen EH 为
`857 passed / 50 subtests`，仍有既有 `unsupported_body_or_dynamic_abi_boundary` catch-body callable 基线失败，故 PRE-013 codegen
EH 全量不计为通过。

2026-10-01 PRE-010 TypeFlow typed-index branch closure：单类型 index dispatch 已进一步分为 ref-like、sequence、tuple、dict、fallback
协作者，均低于 50 行；保留 slice-first、invalid 累积、tuple/dict 诊断和 deleted-slot/ownership 边界。compileall/Ruff/BasedPyright
通过，TypeFlow `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow summary-return materialization closure：summary return materialization 已按复杂 field/index 链和直接
field/index/deref/param 链分离；metadata priority、fallback/env、index resolution 与 ownership propagation 保持不变。主入口 24 行、
协作者 81/61 行，compileall/Ruff/BasedPyright 通过，TypeFlow `2129 passed / 383 subtests`。
2026-10-01 PRE-010 TypeFlow expression-adapter dispatch closure：`cy_hir_adapter_part_08.py::adapt_expr` 已按 fallback、基础表达式、
reference/cast、construction 和 type-query 五类职责拆分；保留 fallback-first、递归 child adaptation、节点顺序和
`UnsupportedHIRNode` fail-closed 行为。adapter `168 passed`、TypeFlow `2129 passed / 383 subtests`，目标 compileall/Ruff 通过，
BasedPyright `errorCount=0`（仅既有 implicit-override warnings）。
2026-10-01 PRE-010 HIR destructor-expression boundary closure：受限析构异常边界扫描已按 call target、operator、collection 和 wrapped
expression 协作者拆分；保留 constructor/static/instance target 判定、递归 visiting、cleanup-risk 与 fail-closed 语义。目标
compileall/Ruff/BasedPyright `0 errors / 0 warnings`，call-expression structure + exception integration `292 passed / 77 subtests`。
2026-10-01 PRE-010 HIR destructor-statement boundary closure：析构函数语句扫描已按 simple/branch/loop-match 三类职责拆分，保留
receiver proof 更新、分支隔离、cleanup/fail-closed 判定和未知语句边界。目标 compileall/Ruff/BasedPyright `0 errors / 0 warnings`，
call-expression structure + exception integration `292 passed / 77 subtests`。
2026-10-01 PRE-010 HIR type-assignability dispatch closure：`_check_assignable` 已按 variant/union、wrapper/reference、collection/callable、
nominal/primitive 和 equality/tuple 拆分；保留分支顺序、递归检查、array-size materialization、hashability 与诊断文案。TypeFlow
`2129 passed / 383 subtests`，目标 compileall/Ruff/BasedPyright `0 errors / 0 warnings`；另有既有 semantic-host 结构断言失败，未归因于本批次。
2026-10-01 PRE-010 HIR generic-substitution traversal closure：泛型函数体 type-object substitution 已按 simple/expression/reference/
collection/control 五类遍历协作者拆分；保留 metadata、generic name replacement、`**` 节点保护、AST 原地更新和 match-case 顺序。
TypeFlow `2129 passed / 383 subtests`，目标 compileall/Ruff/BasedPyright `0 errors / 0 warnings`；GenericCall MRO 既有结构断言失败单独登记。
2026-10-01 PRE-010 HIR variadic-body traversal closure：variadic body name substitution 已按 simple/call/operator/reference/
construction/control 协作者拆分；保留 replacement clone、`HirKwStarArg` 保护、原地 AST 更新和 match/try 递归顺序。TypeFlow
`2129 passed / 383 subtests`，目标 compileall/Ruff/BasedPyright `0 errors / 0 warnings`；GenericCall MRO 基线失败单独登记。
2026-10-01 PRE-010 HIR keyword-argument rewrite traversal closure：`_substitute_kwargs_access_children` 已按 simple/call/operator/
collection/special/control 协作者拆分；保留 direct kwargs replacement、runtime fallback、字符串 key 与 `HirKwStarArg` 边界。TypeFlow
`2129 passed / 383 subtests`，目标 compileall/Ruff/BasedPyright `0 errors / 0 warnings`；GenericCall MRO 基线失败单独登记。
2026-10-01 PRE-004 GenericCall runtime-host MRO closure：GenericCall runtime host 已移除对 `SemanticInferenceHostBase` 的实际继承，
静态 `.pyi` 显式声明 `_resolve_type` overload；职责组合 MRO 与静态 contract 分离。结构/rewrite/monomorphize `16 passed / 37 subtests`，
TypeFlow `2129 passed / 383 subtests`，目标 compileall/Ruff/BasedPyright 通过；GenericCall MRO 基线失败关闭。
2026-10-01 correction：复核 GenericCall/semantic host 结构门禁后确认两条断言存在设计冲突（MRO 末端要求与共享基类要求不兼容，property getter/setter
被误计入 shared methods）。已恢复原 runtime host/static stub contract；这两条失败继续登记为测试基线问题，不将其归因于本轮重构。
2026-10-01 PRE-010 MIR tuple-literal lowering closure：tuple literal lowering 已拆为 callable metadata preparation 与 element GEP/STORE
协作者；保留 clean ABI 收窄、metadata merge、address ownership、cleanup 和写入顺序。constructor/ABI `217 passed / 23 subtests`、MIR EH
`143 passed`，compileall/Ruff 通过；BasedPyright 仅保留该 mixin 的既有 3 条 self-type 错误。
2026-10-01 PRE-010 MIR call-expression lowering closure：call lowering 已拆为 special-form dispatch、direct target resolution、argument
materialization 与 final call/invoke emission；保留 constructor/grounded/builtin/deref/attribute、captured/keyword 参数、clean callable
ownership 与 zero-cost unwind。精准 call/ABI/owned-result `212 passed / 3 subtests`，MIR EH `143 passed`，compileall/Ruff 通过；直接扫描
mixin 文件的 composition-host unknown-member 诊断属于既有静态边界债务，留待最终 gate 统一处理。
2026-10-01 PRE-010 MIR hash-iterator loop closure：hash iterator loop 总控已拆为 target/index preparation、condition CFG 和 body lowering，
保留 dict/set collection/index slot、callable-storage metadata、target binding、scope cleanup 与 step/merge 顺序。主入口 128→78 行，
MIR function/EH `150 passed / 73 subtests`，compileall/Ruff/compiler coding-standard strict `561 modules / 0 findings` 通过；composition-host
unknown-member 仍作为既有静态边界债务记录。
2026-10-01 PRE-010 MIR hash-backed loop closure：dict/set occupied-slot loop 总控已拆为 target preparation、CFG/condition、body lowering
与 index advance；保留 callable-storage metadata、index/value target、scope cleanup 和 step/merge 控制流。主入口 221→94 行，MIR
function/EH `150 passed / 73 subtests`，compileall/Ruff 通过；新增 helper contract 已登记。
2026-10-01 PRE-010 MIR variable-initializer closure：变量声明的 initializer value materialization、callable ABI、STORE、ownership registration
与 class cleanup 已抽为独立协作者；constructor/alias 分支与 tuple/callable metadata 保持不变。主入口 202→130 行，目标 BasedPyright
`0 errors / 0 warnings`，MIR function/EH `150 passed / 73 subtests`，compileall/Ruff 通过。
2026-10-01 PRE-010 MIR list-iterator loop closure：list iterator loop 总控已拆为 condition CFG、target/callable metadata preparation 与
body lowering，保留 list/index slots、enumerate、nested callable metadata、LIST_GET_ADDR payload、scope cleanup 和 step/merge。主入口
291→95 行，MIR function/EH `150 passed / 73 subtests`，compileall/Ruff/compiler coding-standard strict `561 modules / 0 findings` 通过。
2026-10-01 PRE-010 MIR list-iterator body/condition refinement：list iterator lowering 已完成 condition、target metadata 与 body 协作者收口，
并保留原始 `LIST_GET_ADDR` payload 字段集合，避免 metadata 扩散。主入口 95 行，MIR function/EH `150 passed / 73 subtests`，compiler
strict `561 modules / 0 findings`。
2026-10-01 PRE-010 TypeFlow summary-return field write closure：summary solver 的 definite/maybe return-field writes 与 ownership roots 已迁入
独立协作者；global/captured/parameter roots、include_maybe 和 join 顺序保持不变。目标 BasedPyright `0 errors`，TypeFlow `2129 passed /
383 subtests`，compileall/Ruff 通过；其余 summary parameter writes/deletes 仍待后续职责批次。
2026-10-01 PRE-010 TypeFlow summary parameter-delete closure：parameter delete/maybe-delete 的 direct/field/index/field-index/index-field/
field-index-field facts 已由 `_SummaryDeleteState` 统一承载；effect inference 与 summary convergence 顺序保持不变。主求解函数 255 行，
目标 BasedPyright `0 errors`，TypeFlow `2129 passed / 383 subtests`，compileall/Ruff 通过。
2026-10-01 PRE-010 TypeFlow summary parameter-write closure：summary solver 的 global/captured、parameter path 与 contained-field
definite/maybe write 聚合已由 `_SummaryWriteState` 持有，return-field 计算改用状态对象；ownership roots、effect env 与 convergence 顺序不变。
主求解函数 255→155 行，BasedPyright `0 errors`，TypeFlow `2129 passed / 383 subtests`，compileall/Ruff 通过。
2026-10-01 收口门禁快照：全量 compileall、git diff --check、compiler coding-standard `561 modules / 0 findings`、compiler dependency
`561 modules / 2,121 edges / 0 SCC`、feature dependency 与 feature-ownership policy 通过；feature-ownership 单测 `2 passed`。仓库级
Ruff 的剩余诊断仅来自 ANTLR/registry 等生成文件，未修改生成物；composition-root 完整迁移及最终 ABI/LLJIT/native gate 继续保留为未完成项。
2026-10-01 PRE-003 全仓规范收口：修复 TypeFlow 两个模块的 4 条超长行；全仓手写 Python 严格审计 `925 modules / 0 findings`，目标
compileall/Ruff 通过，未改变 TypeFlow 推导或 summary materialization 语义。
2026-10-01 PRE-004 TypeInferrer execution-state closure：函数级可变推断状态已迁入显式 `TypeInferenceState`，root 只保留 typed property
contract 与阶段编排；同步收窄相关 `.pyi` getter/setter 边界。BasedPyright `0 errors / 0 warnings`，TypeFlow `2129 passed / 383 subtests`，
全仓严格 coding-standard `925 modules / 0 findings`；MirLowerer/LLVMCodeGen 完整 session 迁移仍未宣称完成。
2026-10-01 PRE-004 MIR exception-state ownership refinement：移除 `MirLowerer` 对 zero-cost EH region/cleanup-landing 状态的重复 root 初始化，
统一由 `ExceptionLoweringStateMixin` 持有；compileall、Ruff、MIR EH `143 passed`，未改变 zero-cost EH 行为。
2026-10-01 PRE-004 MIR analysis-cache ownership closure：exception-effect/control-flow-effect cache 已迁入 `MirLoweringAnalysisState`，root
只保留 typed property contract；BasedPyright `0/0`、MIR EH `143 passed`，未改变分析或 zero-cost EH 行为。
2026-10-01 PRE-004 MIR zero-cost eligibility state closure：`_zero_cost_support_stack` 与 effect-analysis cache 统一由
`MirLoweringAnalysisState` 持有，快照/恢复顺序保持；BasedPyright `0/0`、MIR EH `143 passed`。
2026-10-01 PRE-004 MIR finally/cleanup state ownership refinement：finally frame stack 与 cleanup entry 初始状态由
`ExceptionLoweringStateMixin` 统一初始化，lowerer 仅保留静态 contract view；BasedPyright `0/0`、MIR EH `143 passed`。
2026-10-01 PRE-004 MIR callable-storage state ownership closure：clean/legacy callable ABI context stacks 已迁入 `MirCallableStorageState`，
expression/callable fragments 通过 typed property contract 消费；BasedPyright `0/0`，MIR EH + call-expression structure `153 passed / 42 subtests`。
2026-10-01 PRE-004 MIR cleanup-scope state ownership closure：scope stack 与 active cleanup range context 统一由 exception state owner 初始化和
reset；BasedPyright `0/0`，MIR EH + MIR/HIR write structure `145 passed`。
2026-10-01 PRE-004 MIR constructor-cleanup state ownership closure：constructor initialized-field/context stacks 已纳入 exception state owner，
保持 function declaration、assignment 和 constructor cleanup 的 push/pop 顺序；BasedPyright `0/0`，相关回归 `145 passed`。
2026-10-01 PRE-004 HIR structure-gate correction：结构测试改为识别 property contract 与共享 `_replace_class_bindings`，GenericCall MRO/继承 stub
断言对齐真实层次；HIR semantic/flow/generic-call structure `23 passed / 61 subtests`。
2026-10-01 PRE-004 MIR loop-state ownership closure：`_loop_stack` 与 `_for_depth` 已迁入显式 `MirLoopState`，并删除
`_zero_cost_support_stack` 的重复 root 初始化，由单一 state owner 管理 loop cleanup/for 深度与 zero-cost 支持状态；保留 loop target、cleanup edge、step/merge 控制流与 host contract。BasedPyright `0/0`、Ruff/compileall、MIR EH +
MIR/HIR write structure `145 passed`；MirLowerer/LLVMCodeGen 完整 session 迁移及 PRE-013 最终 ABI/LLJIT/native gate 仍未完成。
2026-10-01 PRE-004 MIR module-session ownership increment：扩展 `MirLoweringModuleSession` 统一持有 module name、lowered class/nested-function
索引、外部依赖类型、module declarations、callable storage、type-object ABI table 与 vref/runtime metadata；root 只保留 typed property 和
既有 `FunctionModuleState` snapshot/restore。独立 variant probe 的无 root 模块名兼容边界保留。BasedPyright `0/0`、Ruff/compileall、MIR EH +
MIR/HIR write structure `145 passed`；function execution/global/exception state 与 LLVMCodeGen collaborator migration 仍未完成。
2026-10-01 PRE-004 MIR global-state ownership increment：`_global_var_map` 与 `_global_init_stack` 已纳入同一 module session，保留 global
registration、initializer cleanup、external-global lookup 的 key/顺序/ownership 语义；root 仅保留 typed property。Root BasedPyright `0/0`、
Ruff/compileall、MIR EH + MIR/HIR write structure `145 passed`；standalone global fragment 的既有 open-host diagnostics 未通过 suppression 隐藏。
2026-10-01 PRE-004 LLVM declaration-context and host-MRO closure：`LLVMCodeGen` 的 HIR class/protocol 索引改为直接消费
`CodegenDeclarationContext`，移除 root duplicate fields；`LLVMTypeCodegenMixin`/`LLVMValueCodegenMixin` 接入 runtime-empty host base，
静态 capability 仍由 `.pyi` contract 提供。Root BasedPyright `0/0`、Ruff/compileall，host/type/value structure `16 passed / 14 subtests`；
LLVMCodeGen 完整 session/collaborator 与 PRE-013 ABI/LLJIT/native gate 仍未完成。
2026-10-01 PRE-004 MIR function-context ownership increment：capture ownership、当前 HIR 函数/source module、grounding 与 match narrowing 已由
`MirFunctionContextState` 单一 owner 持有，root 仅提供 typed property；`FunctionExecutionState` snapshot/restore 顺序保持。BasedPyright
`0/0`、Ruff/compileall、MIR EH + MIR/HIR write structure `145 passed`；current function/block、cleanup/EH 与 LLVMCodeGen 完整迁移仍未完成。
2026-10-01 PRE-004 MIR current-function ownership increment：`_current_func` 已纳入 `MirFunctionContextState`，并将 match-control-flow host 改为
getter/setter contract，移除 exception context 的重复 concrete annotation；保持空函数视图与 snapshot/restore。BasedPyright `0/0`、Ruff、MIR EH +
MIR/HIR write structure `145 passed`；current block、cleanup/EH 和 LLVMCodeGen 完整状态迁移仍未完成。
本轮全量 `tests/unit` 与较宽 codegen integration 进程均因超过 2 分钟无输出而中止，未作为 PRE-013 通过证据；窄结构回归保持已记录结果。
2026-10-01 PRE-004 variant codegen host import closure：owned-value cleanup fragment 通过类型检查分支显式绑定公开
`variant_codegen_host`，运行时仍保持空 host；variant structure `8 passed / 16 subtests`，未改变 cleanup/ABI 顺序。standalone mixin 的既有
BasedPyright warnings 仍需后续 contract 批次处理。
2026-10-01 结构门禁复核：codegen structure `61 passed / 108 subtests`，HIR semantic/core/generic-call `19 passed / 71 subtests`，MIR/HIR write
structure `2 passed`，feature ownership `2 passed`；完整 unit/integration、ABI、LLJIT/native PRE-013 仍未通过本轮长测证明。
2026-10-01 PRE-002 BasedPyright 全仓基线复核：`cyc typeflow tools` 为 `4350 errors / 27605 warnings / 0 notes`，主要来自 open-host/mixin
contract 与 TypeFlow/tools 级联诊断；coding-standard `925 modules / 0 findings` 不作为类型门禁替代，PRE-002 继续未完成。
2026-10-01 PRE-004 LLVM module-state ownership increment：新增 `CodegenModuleState` 统一持有 generation caches、ABI/vref/type-object
descriptors、builder 与 global metadata，root 仅保留 typed property；primitive/runtime ABI 初始化顺序和 function cache reset 保持。LLVMCodeGen
目标 BasedPyright `0/0`、Ruff/compileall，全 codegen structure `61 passed / 108 subtests`；剩余 primitive/session 与 PRE-013 长门禁未完成。
2026-10-01 PRE-010 list concat clone closure：左右 source list 的 clone loop 与完整 callable-storage metadata 投影已抽为单侧协作者，
`_emit_list_concat` 112→26 行，协作者 54 行；左后右顺序、nested tuple/list/dict ABI 与目标 metadata binding 不变。BasedPyright `0/0`、
Ruff/compileall，codegen value/structure `77 passed / 124 subtests`。
2026-10-01 PRE-010 list slice assignment ownership closure：list slice assignment 语法单元已将 replaced-value destructor 与 replacement
retain/clone preparation 分离，主入口 120→49 行；保留 slice flags、destructor-before-write、clone/free 顺序与 nested metadata。目标
BasedPyright/Ruff/compileall 通过，codegen value/structure `77 passed / 124 subtests`；全仓类型、composition-root 与 PRE-013 长门禁仍未完成。
2026-10-01 PRE-002 HIR type-resolution overload closure：`TypeResolutionSupportMixin._resolve_type` 已实现与 semantic host 一致的
`HirType`/`None` overload，关闭 type-check support 的 incompatible override；目标 BasedPyright/Ruff/compileall 通过，HIR structure/semantic
host `19 passed / 49 subtests`。`typeflow/` 与 `tools/` 当前 BasedPyright 已为 `0 errors`，`cyc/` open-host/生成源库存仍未完成。
2026-10-01 PRE-002 HIR/name-resolution and global-codegen contract cleanup：NameResolver 当前函数 property、body resolver 的 function state、class
initializer `_classes` 与 variant/nonlocal scope cast 已对齐静态 contract；GlobalCodegenMixin 明确 module-state cache 为组合根提供。目标
BasedPyright/Ruff/compileall 与 HIR semantic/host/core structure `19 passed / 49 subtests` 通过，未改变绑定、global declaration 或 ABI。
2026-10-01 PRE-002 MIR constructor-expression static host closure：九个 constructor-expression fragments 使用 TYPE_CHECKING-only host base，静态
`.pyi` 能力保留而运行时 `ConstructorExpressionHost` 不进入 `MirLowerer.__mro__`；补齐 owned-vref/construct contract 与 override 标注。目标
BasedPyright/Ruff/compileall 通过，MIR EH + constructor/lowering capability `152 passed / 20 subtests`。
2026-10-01 PRE-002 small static-type residual batch：const-eval operator table、CLI NoReturn/options typing 与 MIR dynamic/vref canonical-type
narrowing 已收口；目标 BasedPyright/Ruff/compileall 通过，const-eval/LLJIT status/constructor metadata/clean-vref 精准回归 `24 passed`，未改变
CLI、常量求值或 zero-cost ABI 行为。
2026-10-01 PRE-002 LLJIT status payload typing closure：`main_status` 的 status/completion/gates/blockers/capabilities payload 已完成显式类型
收窄，保持 `--enforce-complete` 退出码和 linker/producer 展示顺序。目标 BasedPyright/Ruff 通过，`test_main_lljit_status.py` `9 passed`。
2026-10-01 PRE-002 MIR exception host residual contract closure：unwind/finally/catch statement 的 context、exception-name、return/loop 与 payload
fast-path collaborator 已补齐静态 host contract，运行时 MRO 不变。目标 BasedPyright/Ruff/compileall 通过，MIR EH + exception dependency `176
passed / 61 subtests`，zero-cost/payload/cleanup 顺序保持。
2026-10-01 PRE-002 MIR reflection static host closure：reflection 语法单元改为 TYPE_CHECKING-only `ExpressionLoweringContext` host base，静态
contract 覆盖 type/class、variant-index、exception-record 与 lvalue helper；运行时空 host 不进入 `MirLowerer.__mro__`。目标 BasedPyright/Ruff/
compileall 通过，expression dependency/helper/structure `16 passed / 28 subtests`；全仓类型、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-01 PRE-002 MIR global-variable static host closure：global lowering 语法单元改为 TYPE_CHECKING-only `FunctionLoweringHost` base，静态
contract 覆盖 module-global、constructor/cleanup/destructor 与 zero-cost landing 能力，运行时 host 不进入 lowerer MRO。目标 BasedPyright/Ruff/
compileall 通过，MIR function/expression/EH 回归 `157 passed / 83 subtests`；全仓类型与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-01 收口库存快照：本轮 reflection/global 两个静态 contract 批次分别以 `cf6e4a8e`、`4c8ec7d7` 提交；`typeflow/` 与 `tools/` 为 BasedPyright
`0 errors`（warnings 仍在），排除生成源后的手写 `cyc/` 尚有 `3,186 errors`，故 PRE-002 全仓类型门禁、composition-root 完整迁移与 PRE-013 长门禁仍未完成。
2026-10-01 PRE-002 HIR statement-inference host closure：statement inference 通过运行时空的 `StatementInferenceHost` 消费 return/assignment/
flow/variant/protocol 能力，`SemanticScopeView` 补齐 `lookup_local`。目标 BasedPyright/Ruff/compileall 通过，HIR structure `37 passed / 88 subtests`；
手写 `cyc/` 类型快照降至 `3,037 errors`，其余 HIR expression/builder 与 MIR composition-root 债务仍未完成。
2026-10-01 PRE-002 HIR expression-form host closure：expression-form inference 通过运行时空的 `ExpressionFormInferenceHost` 消费 ref/cref/vref、
subscript、array/tuple/variant 与 collection 能力；目标 BasedPyright/Ruff/compileall `0/0`，HIR structure `37 passed / 105 subtests`，保持
TypeInferrer MRO、closed-interface/variant boxing 与 sequence protocol 行为。builder/MIR composition-root 与 PRE-013 长门禁仍未完成。
2026-10-01 PRE-002 HIR builder/generated-visitor boundary closure：`HirBuilder` 类型检查分支改用最小静态 visitor contract，运行时仍保留真实
ANTLR visitor；token 文本读取通过 `_TextNode` 边界隔离生成 stub。Ruff/compileall 与 HIR core structure `7 passed / 26 subtests` 通过，生成 CST
getter 的 37 条剩余可空/窄类型诊断继续登记，未修改生成文件。
2026-10-01 PRE-002 HIR expression-inference host closure：expression inference fragment 通过运行时空的 `ExpressionInferenceHost` 消费
grounding、operator、sequence、literal 与 delegated expression capability；TypeInferrer MRO/state owner 不变。目标 BasedPyright/Ruff/compileall
通过，semantic host/expression 精准回归 `14 passed / 55 subtests`；排除生成源后的手写 `cyc/` 类型库存为 `2,707 errors`，MirLowerer、builder
CST boundary 与 PRE-013 长门禁仍未完成。
2026-10-01 PRE-002 HIR builtin-call inference host closure：builtin-call 语法单元通过运行时空的 `BuiltinCallInferenceHost` 明确名称/属性调用、
容器 iterator/view、primitive method 与 allocation capability；callee/resolved type 采用局部 narrowing，未改变 dispatch、ownership 或诊断顺序。
目标 BasedPyright/Ruff/compileall 通过，HIR semantic/iterator/typeflow adapter `176 passed / 8 subtests`；排除生成源后的手写 `cyc/` 类型库存为 `2,616 errors`。
2026-10-01 PRE-002 HIR match-flow inference host closure：match flow 语法单元通过运行时空的 `MatchFlowInferenceHost` 声明 case narrowing、flow
snapshot/intersection、destructor assignment 与 class/tuple pattern capability；optional pattern/subject type 在 assignability 前显式收窄。
目标 BasedPyright/Ruff/compileall 通过，flow/semantic/typeflow adapter `181 passed / 24 subtests`；手写 `cyc/` 排除生成源后为 `2,529 errors`。
2026-10-01 PRE-002 HIR variable-inference host closure：variable inference 语法单元通过运行时空的 `VariableInferenceHost` 明确 declaration/
redefinition、protocol/variant storage、type-object/callable alias 与 destructor receiver capability；initializer/resolved type 在 assignability、
cref binding 与 callable 检查前显式收窄。目标 BasedPyright/Ruff/compileall 通过，相关回归 `188 passed / 50 subtests`；手写 `cyc/` 为 `2,446 errors`。
2026-10-01 PRE-002 HIR constructor-inference host closure：constructor 语法单元通过运行时空的 `ConstructorInferenceHost` 明确 new/placement-new、
array construction、overload、keyword unpack 与 class-constraint specialization capability；placement/argument/array-size 类型边界显式收窄。
目标 BasedPyright/Ruff/compileall 通过，constructor/call/typeflow adapter `186 passed / 42 subtests`；手写 `cyc/` 为 `2,376 errors`。
2026-10-01 PRE-002 HIR class-inference host closure：class inference 语法单元通过运行时空的 `ClassInferenceHost` 明确 protocol normalization、
associated-type closure、field collection/conflict 与 interface default validation capability；inference sets 使用 property contract，保持递归
guard/base linearization 顺序。目标 BasedPyright/Ruff/compileall 通过，protocol/type-check/typeflow adapter `188 passed / 42 subtests`；手写 `cyc/`
为 `2,292 errors`。
2026-10-01 PRE-003 strict coding-standard residual closure：补齐 builder visitor 与 MirLowerer session properties Docstring，移除已由静态 host
覆盖的 statement ignore，收短/解释 global ignore，并以显式 backing field 替代 variant probe 的 `__dict__` 动态访问。全仓手写 strict 为
`934 modules / 0 findings`，Ruff/feature ownership 通过，相关回归 `164 passed / 42 subtests`；PRE-002 类型库存与 PRE-013 长门禁仍未完成。
2026-10-01 当前全仓静态库存复核：排除统一 generated-source manifest 后，`cyc/` 为 `2,292 errors / 7,384 warnings`；`typeflow/` 为 `0 errors /
7,772 warnings`；`tools/` 为 `0 errors / 6,036 warnings`。coding-standard strict `934 modules / 0 findings` 与 feature ownership 通过；这些静态
结果不替代 composition-root 完整迁移或 PRE-013 全量行为/ABI/LLJIT/native 门禁。
2026-10-01 PRE-002 HIR function-context host closure：函数体推断、模板延迟、参数准备、origin-module binding 与返回 ABI 状态恢复通过运行时为空的
`FunctionInferenceHost` 静态 contract 解耦；显式收窄默认值/返回 resolved type，保持协议 storage、闭包捕获与 finally 恢复顺序。目标
BasedPyright/Ruff/compileall/feature ownership 通过，semantic scope/HIR 回归 `241 passed / 8 subtests`；排除生成源后的手写 `cyc/` 为
`2,238 errors / 7,267 warnings`，其余 composition-root 与 PRE-013 长门禁仍未完成。
2026-10-01 PRE-002 HIR inference-state traversal typing cleanup：`_clear_inference_state` 使用 `Sequence[HirNode]` 作为只读遍历边界，消除
expression/statement/star-arg 子类列表的 invariant 级联诊断；递归清理行为不变。目标 BasedPyright/Ruff/compileall 通过，semantic scope/HIR
回归 `241 passed / 8 subtests`；HIR semantic package 错误由 332 降至 316，loops/variant/calls 等宿主契约仍未完成。
2026-10-01 PRE-002 HIR class-assignment host closure：class value copy-initialization/assignment 通过运行时为空的 `ClassAssignInferenceHost`
静态 contract 消费 overload lookup、assignability、参数补全与 class registry；参数 type resolution 显式收窄，保持 `__assign__` lookup 顺序与
初始化跳过规则。目标 BasedPyright/Ruff/compileall 通过，semantic scope/HIR `241 passed / 8 subtests`；HIR semantic package 错误由 316 降至
299，loops/variant/calls/operator 等职责闭包仍未完成。
2026-10-01 PRE-002 HIR name-resolution flow contract alignment：五个名称解析 flow fragment 在 TYPE_CHECKING 分支继承既有
`FlowNameResolutionContext` protocol，恢复静态条件/类型、scope marker、branch ambiguity 与 outer read/write helper 的 override 关系；运行时
base 仍为空。目标 name-resolution flow BasedPyright/Ruff/compileall 与 semantic scope/HIR `241 passed / 8 subtests` 通过；HIR semantic package
错误由 299 降至 266，loops/variant/calls 与 bindings/exprs 等职责闭包仍未完成。
2026-10-01 PRE-002 HIR name-binding/expression contract closure：顶层 binding 与 expression name-resolution 使用运行时为空的窄 host contract；
`HirResolvedImport`/`ImportSemantics` binding mode 统一为 `BindingMode`，NameResolver 的 scope state 改为显式 property/backing owner，concrete
scope view 转换集中 cast，重复 kw-unpack 遍历已移除。目标 BasedPyright/Ruff/compileall 通过，name-resolution flow/body/statement 与 scope
integration `249 passed / 20 subtests`；HIR semantic package 错误由 266 降至 235。
2026-10-01 PRE-002 HIR flow contract and tuple residual closure：四个 flow fragment 通过 TYPE_CHECKING-only `FlowInferenceContext` 对齐 state/
narrowing/fallthrough/for-try override；statement/function/tuple host 与 interface protocol state 的残余签名已修正，contract 默认值不参与
真实 TypeInferrer 初始化。目标 BasedPyright/Ruff/compileall/coding-standard/feature ownership 通过，flow/name-resolution/scope `268 passed /
51 subtests`；HIR semantic package 错误由 235 降至 196。
2026-10-01 PRE-002 HIR reference/generic/scope residual closure：`CrefTypeSupportHost` 补齐 readonly/tuple-lvalue/slice/exception-field contract，
cref inner type 显式收窄；generic class scope rebuild 使用 concrete scope owner，statement scope/tuple/host property contract 对齐。目标
BasedPyright/Ruff/compileall 通过，semantic/name-resolution `251 passed / 26 subtests`；HIR semantic package 错误由 196 降至 183，loops/variant/calls/
exceptions/operator 五个大职责闭包仍未完成。
2026-10-01 PRE-002 HIR operator overload host closure：新增运行时为空的 `OperatorInferenceHost`，明确 receiver、callable parameter、class-
constraint monomorphization、argument coercion 与 resolved expression contract；右操作数/resolved receiver 显式收窄，保持 lookup/candidate 顺序
与比较结果检查。目标 BasedPyright/Ruff/compileall/feature ownership 通过，operator integration 与 call/generic structure `25 passed / 79
subtests`；HIR semantic package 错误由 183 降至 159。
2026-10-01 PRE-002 HIR variant storage/method host closure：新增运行时为空的 `VariantTypeSupportHost`，明确 variant storage coercion、cref/
type-object binding、call argument completion 与 method lookup contract；对 variant value、selected member、array size/inferred type 显式收窄，
保持 member 顺序、静态方法筛选与 overload resolution。目标 BasedPyright/Ruff/compileall/feature ownership 通过，scope semantic `239 passed`；
HIR semantic package 错误由 154 降至 117。
2026-10-01 PRE-002 HIR exception raise host closure：新增运行时为空的 `ExceptionInferenceHost`，明确 raise 对 function context、constructor
resolution、class registry 与 deleted-ref marker 的窄依赖；built-in/user exception 判定、destructor gate 与 metadata 顺序保持不变。目标
BasedPyright/Ruff/compileall 通过，exception integration/feature `294 passed / 35 subtests`；HIR semantic package 错误由 117 降至 93。
2026-10-01 PRE-002 HIR call resolution host closure：新增运行时为空的 `CallInferenceHost`，明确 overload、runtime keyword unpack、argument
coercion、protocol/variant boxing 与 destructor boundary；generic call inference-state contract 统一为 sequence，保持 candidate 与参数补全顺序。
目标 BasedPyright/Ruff/compileall/feature ownership 通过，call/operator structure `25 passed / 79 subtests`；HIR semantic package 错误由 93 降至 70。
2026-10-01 PRE-002 HIR loop inference host closure：新增运行时为空的 `LoopInferenceHost`，明确 for-loop 对 iterator/sequence protocol、target
assignment、statement inference 与 cref coercion 的窄依赖；enumerate/iterable shape、protocol tuple 与 diagnostic display 显式收窄，保持 family
dispatch、target arity 和 loop metadata。目标 BasedPyright semantic package `0 errors`、Ruff/compileall/coding-standard strict/feature ownership
通过，loop/scope `245 passed`；HIR semantic package 错误由 70 降至 0。
2026-10-01 PRE-002 HIR host contract signature harmonization：统一 variant/call/loop/protocol 共享的 `HirClass` method lookup、constructor union 与
overload-view stub 签名，消除 TypeInferrer 多重继承的静态 override 冲突；仅改 `.pyi` contract，semantic package `0 errors` 保持。
2026-10-01 PRE-002 HIR type-alias scope-view closure：type-alias fallback 生成节点通过显式 `SemanticScopeView` boundary 写入 scope，type-
argument scope 回读仅在受控 `object` cast 后恢复 concrete `HirScope`；保持 alias lookup/fallback 顺序与 scope owner。目标
BasedPyright/Ruff/compileall 通过，name-resolution/scope `267 passed / 53 subtests`；HIR semantic package 错误由 159 降至 154。
2026-10-01 PRE-013 semantic HIR closure snapshot：HIR semantic analysis 147 modules 达到 BasedPyright `0 errors / 318 warnings`；全仓
coding-standard strict `944 modules / 0 findings`、feature ownership 通过。operator/type-alias/variant/exception/call/loop host 批次及对应回归已完成。
全仓剩余集中在 HIR builders `268 errors`、MIR `1,568`、ANTLR grammar `1,037`、grounding `43` 与少量外围模块；TypeFlow/tools 为 `0 errors` 但仍有
`7,772`/`6,036` warnings，最终全量 compiler/MIR EH/ABI/LLJIT/native gate 尚未执行。
2026-10-01 PRE-002 HIR builder core contract closure：修正 builder CST helper、top-level/parameter/generic/class-member cast 边界；新增运行时为空的
`BuilderVisitorHost`，constructor/reference/type fragments 共享静态 visitor/type/arglist contract，保持 ANTLR 顺序与 HIR 节点形状。builder core
四模块 BasedPyright `0 errors`、Ruff/compileall/coding-standard strict 通过；HIR 全包错误由 268 降至 205，全仓由 2,979 降至 2,916。
2026-10-01 PRE-002 HIR exception-effect boundary typing closure：`ExceptionEffectResolver` protocol 补齐抽象体，effect analyzer 的 body、
argument 与 optional-expression 遍历改用只读 `Sequence`/`Mapping`，消除 statement/keyword-unpack 列表 invariant 诊断；保持 effect sequence、
catch-all 与 zero-cost EH 行为。目标文件 BasedPyright `0 errors / 3 warnings`、Ruff/compileall 通过，异常 effect 精准回归 `18 passed`；HIR 全包
`205 -> 191 errors`，全仓 `cyc/` `2,916 -> 2,903 errors`。builder expression/statement、MIR 和 PRE-013 ABI/LLJIT/native 门禁仍未完成。
2026-10-01 PRE-013 latest inventory snapshot：coding-standard strict 最新为 `945 modules / 0 findings`，feature ownership/import-policy
audit 通过；HIR `191 errors / 623 warnings`，手写 `cyc/` 全包 `2,903 errors / 11,130 warnings`。剩余集中于两个 builder 大模块、MIR 与生成
边界，未宣称 composition-root、ABI、LLJIT/native 长门禁完成。
2026-10-01 PRE-002 HIR statement-builder contract closure：`StatementBuilderMixin` 采用 TYPE_CHECKING-only `BuilderVisitorHost`，通过窄
helper 处理 visitor result、required parser context、ANTLR text 和可空/多项 accessor；保持 statement/if/loop/try/match 构造顺序与 EH 形状。
目标文件 BasedPyright `0 errors / 20 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，HIR core `9 passed / 31 subtests`；HIR
全包 `191 -> 123 errors`，手写 `cyc/` `2,903 -> 2,835 errors`。expression builder、MIR 与 PRE-013 长门禁仍未完成。
2026-10-01 PRE-002 HIR expression-builder contract closure：expression fragment 的 operator folding、literal/container、lambda、argument、
slice 与 assignment 边界统一使用窄 visitor/context/text contract；修复单项 operator 规范化后仍按 list 判断造成的第二操作数丢失，基线对比与
定向 overload integration 通过。目标文件 BasedPyright `0 errors / 23 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；HIR
semantic package `0 errors / 448 warnings`，手写 `cyc/` `2,835 -> 2,712 errors`。MIR、生成边界和 PRE-013 长门禁仍未完成。
2026-10-01 PRE-002 MIR assignment-target storage contract closure：`AssignmentTargetStorageMixin` 通过 TYPE_CHECKING-only
`AssignmentLoweringHost` 明确 target type、subscript/dict store 协作；运行时 MRO 与 destructor/cleanup、callable-storage、sequence protocol、
DICT_SET 顺序保持不变。目标文件 BasedPyright `0 errors / 11 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，assignment/
expression dependency 回归 `12 passed / 10 subtests`；MIR `1,569 -> 1,560 errors`。其余 MIR 与 PRE-013 长门禁仍未完成。
2026-10-01 PRE-002 MIR ternary/subscript expression host closure：`ExpressionTernaryAndSubscriptLoweringMixin` 通过 TYPE_CHECKING-only
`ExpressionLoweringContext` 明确 current function/block、expression、narrowing、slice/tuple subscript 与 sequence getitem 能力；运行时 MRO、
branch/temp/cleanup 顺序和 ABI 保持不变。目标文件 BasedPyright `0 errors / 2 warnings`，Ruff/compileall/coding-standard/feature ownership
通过，assignment/expression dependency 与 MIR EH `155 passed / 10 subtests`；MIR `1,560 -> 1,539 errors`。
2026-10-01 PRE-002 MIR callable-child projection host closure：`ExpressionCallableChildProjectionMixin` 使用静态 `ExpressionHelperHost` base，
统一递归 child ABI 与 list/dict/set/array/tuple/variant metadata fallback；运行时 ownership 与优先级不变。目标文件 BasedPyright `0 errors /
2 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，MIR assignment/EH `148 passed`；MIR `1,539 -> 1,503 errors`。callable-
storage 全套的 `_hir_class_map` setter 失败已在基线复现，作为独立遗留项，不归因于本批。
2026-10-01 PRE-002 MIR tuple-index loop host closure：新增 `_TupleIndexLoopHost`，显式声明 loop binding/scope、tuple callable projection、
variant coercion 与 lvalue capability；enumerate source 和缺失 target type 在窄边界收敛，静态展开、metadata 与 store 顺序不变。目标文件
BasedPyright `0 errors / 41 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，tuple integration `59 passed`；MIR
`1,503 -> 1,474 errors`。
2026-10-01 PRE-002 MIR expression lowering host closure：unary/attribute、binary/operator-call 与 dispatch/value 三个 expression fragment 通过
TYPE_CHECKING-only `ExpressionLoweringContext` 收敛 lowering、callable-storage、exception-field 与 type-object capability；运行时仍为空 base，
不改变 MRO、临时值/cleanup/zero-cost EH 或 ABI。`expression_host.pyi` 补齐 active exception binding type contract，目标 BasedPyright `0 errors`，
Ruff/compileall/coding-standard/feature ownership 通过；窄回归 `157 passed / 10 subtests`、exception integration `282 passed / 35 subtests`；MIR
`1,474 -> 1,335 errors`。完整 MirLowerer/TypeInferrer/LLVMCodeGen composition-root 迁移及 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-01 PRE-002 MIR call-expression host closure：`CallExpressionLoweringMixin` 通过 `ExpressionLoweringContext` 静态 contract 收敛
constructor/builtin/grounded call、callable storage 与 zero-cost unwind capability；`unpack_temporaries` 仅增加 `HirVarDecl` narrowing，不改变
参数补全、ownership、cleanup、EH 或 ABI 顺序。目标 BasedPyright `0 errors`，Ruff/compileall/coding-standard/feature ownership 通过；窄回归
`164 passed / 30 subtests`、exception integration `282 passed / 35 subtests`；MIR `1,335 -> 1,279 errors`。剩余 MIR 和完整
MirLowerer/TypeInferrer/LLVMCodeGen composition-root 迁移及 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR dict-view iterator host closure：`DictViewIteratorLoweringMixin` 按 index-loop 模式补齐静态循环/metadata contract，
明确 target binding、dict-view value projection、loop CFG、callable storage 与 cleanup 协作；iterator metadata、enumerate source 和 type name 在
fragment 边界显式收窄，运行时仍为空 base，不改变 dispatch、store、ownership、zero-cost EH 或 ABI。目标 BasedPyright `0 errors`，
Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `212 passed / 10 subtests`、exception integration `282 passed / 35 subtests`；
MIR `1,279 -> 1,227 errors`。其余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR list-membership CFG contract closure：`ListMembershipLoweringMixin` 使用窄 lowering host contract，membership scan 的
CFG 从 `dict[str, object]` 收窄为 typed blocks；保持 index scan、短路分支、结果存储、cleanup、zero-cost EH 与 ABI。目标 BasedPyright `0 errors`，
Ruff/compileall/coding-standard/feature ownership 通过；expression/EH `150 passed / 10 subtests`、exception integration `282 passed / 35 subtests`；
MIR `1,227 -> 1,187 errors`。其余 loop/iterator、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR hash-backed loop host closure：`HashLoopLoweringMixin` 按 index-loop 模式补齐 dict/set hash-slot loop contract，明确
target binding、set callable metadata、occupied-slot CFG 与 cleanup；enumerate source 显式收窄为 `HirCall`，运行时 iteration 顺序、ownership、
zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors`，Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`、
exception integration `282 passed / 35 subtests`；MIR `1,187 -> 1,164 errors`。其余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native
长门禁仍未完成。
2026-10-02 PRE-002 MIR array-index loop host closure：`ArrayIndexLoopLoweringMixin` 通过窄 `_ArrayIndexLoopHost` contract 解耦 target binding、固定长度 CFG、callable-storage metadata 与 cleanup；`enumerate` source 显式收窄为 `HirCall`，运行时数组遍历顺序、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors`（18 warnings）、Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`。MIR 全包由 `1,164` 降至 `1,147 errors / 3,519 warnings`，剩余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR array-iterator loop host closure：`ArrayIteratorLoopLoweringMixin` 通过窄 `_ArrayIteratorLoopHost` contract 解耦保存型数组迭代器的 state slots、target binding、callable metadata、CFG 与 cleanup；`enumerate` source 显式收窄为 `HirCall`，iterator state 更新、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 60 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`，exception integration `282 passed / 35 subtests`；MIR `1,147 -> 1,118 errors / 3,438 warnings`。其余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR tuple-iterator loop host closure：`TupleIteratorLoweringMixin` 通过窄 `_TupleIteratorLoopHost` contract 解耦 tuple/index slots、case dispatch、target binding、callable ABI 与 cleanup；`enumerate` source 显式收窄为 `HirCall`，tuple case 顺序、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 72 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`，exception integration `282 passed / 35 subtests`；MIR `1,118 -> 1,085 errors / 3,328 warnings`。其余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR list-iterator loop host closure：`ListIteratorLoopLoweringMixin` 通过窄 `_ListIteratorLoopHost` contract 解耦 list/index/owned slots、target binding、元素 callable metadata、CFG 与 cleanup；`enumerate` source 显式收窄为 `HirCall`，iterator state、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 68 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`，exception integration `282 passed / 35 subtests`；MIR `1,085 -> 1,050 errors / 3,253 warnings`。其余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR range loop host closure：`RangeLoopLoweringMixin` 通过窄 `_RangeLoopHost` contract 解耦 range 参数 lowering、方向条件、target binding、CFG 与 cleanup；range source 显式收窄为 `HirCall`，step=0、正/负步进语义、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 36 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；range/typeflow `17 passed`，exception integration `282 passed / 35 subtests`；MIR `1,050 -> 1,032 errors / 3,182 warnings`。其余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR sequence-protocol loop host closure：`SequenceLoopLoweringMixin` 通过窄 `_SequenceLoopHost` contract 解耦 `__len__`/`__getitem__` receiver、method dispatch、index CFG、target binding 与 zero-cost unwind；`enumerate` source 显式收窄为 `HirCall`，sequence 调用顺序、vref clean ABI、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 54 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；sequence/EH `54 passed`，exception integration `282 passed / 35 subtests`；MIR `1,032 -> 1,004 errors / 3,071 warnings`。其余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR hash-iterator loop host closure：`HashIteratorLoopLoweringMixin` 通过窄 `_HashIteratorLoopHost` contract 解耦 dict/set iterator 的 collection/index/owned slots、target binding、set callable metadata、occupied-slot CFG 与 cleanup；`enumerate` source 显式收窄为 `HirCall`，dict/set iteration 顺序、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 73 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`，exception integration `282 passed / 35 subtests`；MIR `1,004 -> 970 errors / 3,000 warnings`。其余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR loop composition host closure：`LoopLoweringMixin` 通过窄 `_LoopHost` contract 收敛 range/container/iterator/sequence protocol dispatch、target binding、tuple unpack 与 cleanup 能力；未知 iterable type 显式走 general-loop error 边界，分派优先级、循环语义、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 68 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；container/loop/EH `69 passed`，exception integration `282 passed / 35 subtests`；MIR `970 -> 916 errors / 2,986 warnings`。其余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR dict-view storage/loop host closure：`DictViewLoweringMixin` 通过窄 `_DictViewHost` contract 解耦 view storage 初始化、borrowed source ownership、key/value projection、items tuple materialization、index CFG 与 target metadata；enumerate source 显式收窄为 `HirCall`，borrowed view 生命周期、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 95 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；dict-view/EH `19 passed`，exception integration `282 passed / 35 subtests`；MIR `916 -> 873 errors / 2,936 warnings`。其余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR iterator-protocol loop host closure：`IteratorLoopLoweringMixin` 通过窄 `_IteratorLoopHost` contract 解耦 `__iter__`/`__next__` receiver、resolved method dispatch、StopIteration zero-cost EH layout、vref clean ABI 与 loop target/cleanup；`enumerate` source 显式收窄为 `HirCall`，异常转移、ownership 与 ABI 保持不变。目标 BasedPyright `0 errors / 90 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；iterator protocol/EH `74 passed`，exception integration `282 passed / 35 subtests`；MIR `873 -> 825 errors / 2,845 warnings`。其余 iterator/loop、composition-root 与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR type-helper host contract closure：`type_helpers.py` 通过 TYPE_CHECKING-only `_TypeHelperHost` 明确类型归一化、协议/类接口判定、iterator metadata、variant index 与 primitive grounding 能力；字段规范化使用显式 cast 保留原位 mutation 语义，不改变 runtime MRO、ownership 或 ABI。目标 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；type identity/ref/variant 与 attribute/EH 窄回归 `170 passed`，exception integration `282 passed / 35 subtests`；MIR `825 -> 788 errors / 2,886 warnings`，其余 MIR、composition-root、生成边界与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-013 final inventory snapshot：提交 `6604d412` 后工作树干净；BasedPyright `cyc/` 为 703 modules、`1,931 errors / 9,242 warnings`，扩展到 `cyc + typeflow + tools` 为 1,017 modules、仍 `1,931 errors / 23,050 warnings`。typeflow/tools 未新增 error，但 warning debt、MIR 其余静态错误、完整 composition-root、长函数与最终 ABI/LLJIT/native gate 仍待处理；生成 grammar/registry 与 `lljit/` 未修改。
2026-10-02 PRE-002 MIR lifetime host contract closure：`lifetimes.py` 通过 TYPE_CHECKING-only `LifetimeLoweringHost` 明确 `new`/`del`、array constructor cleanup、constructor invocation、zero-cost unwind 与 storage/ABI capability；运行时不改变 lowerer MRO、对象/数组 ownership、cleanup 顺序或异常 payload。目标 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；heap lifecycle new/placement/del `93 passed`，MIR EH + exception integration `425 passed / 35 subtests`；MIR `788 -> 750 errors / 2,836 warnings`。
2026-10-02 PRE-002 MIR exception-state/clean-vref host closure：`exception_state_ops.py` 与 `exception_context.py` 通过静态 exception-state/clean-vref host contract 收敛 slot load/store、payload、zero-cost invoke 与 ABI strategy；`exception_lowering_host.pyi`、`exception_state_ops_host.pyi` 同步修正 Protocol、overload、TypeGuard 与参数契约，不改变 legacy compatibility boundary、zero-cost EH 或 payload ownership。目标 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；clean-vref/exception ABI 窄回归 `74 passed`，MIR EH + exception integration `445 passed / 35 subtests`；MIR `750 -> 681 errors / 2,798 warnings`。
2026-10-02 PRE-002 MIR control-flow host contract closure：`control_flow.py` 与 `match_control_flow_host.pyi` 收敛 if/while、静态条件、`isinstance` variant narrowing、break/continue cleanup 与 match binding capability；统一 host 属性和 loop cleanup 类型，保持 CFG、narrowing、finally/catch 生命周期与 ownership 语义。目标 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；heap lifecycle control-flow `43 passed`，MIR EH + exception integration `425 passed / 35 subtests`；MIR `681 -> 646 errors / 2,757 warnings`。vref associated-type class-interface 用例仍复现既有 HIR TypeInferrer 基线失败，未由本批 MIR 修改引入。
2026-10-02 PRE-002 MIR class-match pattern host contract closure：`match_pattern_class_conditions.py` 与 `match_pattern_contract.py` 通过静态 `MatchPatternLoweringContext` Protocol 收敛 class-pattern 条件、variant member selection、vref runtime type-check、class-base address adjustment 与 field/subpattern dispatch；保持 match CFG、variant tag、vref ABI、ownership 与 cleanup。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；match scope integration `132 passed / 109 deselected`，MIR EH + exception integration `425 passed / 35 subtests`；MIR `646 -> 583 errors / 2,730 warnings`。其余 MIR、完整 composition-root/session 解耦和 PRE-013 ABI/LLJIT/native 长门禁仍未完成。
2026-10-02 PRE-002 MIR callable tracking/result storage contract closure：`callable_tracking.py` 通过 TYPE_CHECKING-only `_CallableTrackingHost` 明确 clean-callable 名称证明、容器/iterator storage 分类与赋值更新；`expression_result_storage.py` 通过 `FunctionLoweringHost` 统一结果 callable-storage ABI、ref-inner ABI 与递归 metadata 传播，保持 ownership、cleanup、zero-cost EH 与 native ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；MIR EH + exception integration `425 passed / 35 subtests`；callable-storage ABI `623 passed / 38 subtests`，另有 4 个既有 `_hir_class_map` property setter 基线失败。MIR 当前 `527 errors / 2,686 warnings`，其余 composition-root/session、特殊长函数与 PRE-013 长门禁仍未完成。
2026-10-02 PRE-002 MIR attribute-call dispatch host contract closure：`attribute_call_dispatch.py` 通过 TYPE_CHECKING-only `_AttributeCallDispatchHost` 与 `AttributeCallLoweringContext` Protocol 收敛 module/static/variant/vref/primitive/collection/class dispatch 编排；保持 resolved metadata、call argument ownership、cleanup、zero-cost invoke 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；attribute-call dependency、call-expression structure 与 MIR EH `160 passed / 42 subtests`；MIR 当前 `482 errors / 2,636 warnings`。剩余 composition-root、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR scalar slot helper host closure：`scalar_slots.py` 的 primitive slot alloc/load/store helper 统一声明 `FunctionLoweringHost` 静态宿主，并补齐 `_store_var` contract；保持 MIR alloca/load/store 形状、primitive 类型、cleanup 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；MIR EH/attribute dependency `150 passed`；MIR 当前 `462 errors / 2,561 warnings`，其余 composition-root、特殊长函数与 PRE-013 长门禁仍未完成。
2026-10-02 PRE-002 MIR expression signature metadata host closure：`expression_signature_metadata.py` 与 `expression_helper_host.pyi` 将 tuple/list/dict callable ABI projection、storage type hint 与 clean callable 判定纳入 `ExpressionHelperHost` Protocol；保持递归 metadata、callable ABI、ownership 与 native layout。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；callable-storage/MIR EH `341 passed / 3 subtests`，另有 4 个既有 `_hir_class_map` property setter 基线失败；MIR 当前 `430 errors / 2,557 warnings`，其余 composition-root/session、特殊长函数与 PRE-013 长门禁仍未完成。
2026-10-02 PRE-002 MIR lvalue host contract closure：`expression_host.pyi`/`lvalue_host.pyi` 提升为可组合 Protocol，并为 `lvalues.py` 补齐 slice index/field helper contract；保持 lvalue 地址选择、narrowing、temporary ownership、cleanup、MIR GEP/SLICE ABI 与 native boundary。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；lvalue/EH/attribute/callable `348 passed / 3 subtests`，另有 4 个既有 `_hir_class_map` setter 基线失败；MIR 当前 `425 errors / 2,545 warnings`，其余 composition-root/session、特殊长函数与 PRE-013 长门禁仍未完成。
2026-10-02 PRE-002 MIR match control-flow host closure：`match_control_flow.py` 与 `match_control_flow_host.pyi` 补齐 match subject/case condition/body、pattern binding、narrowing 与 literal/tuple/class dispatch contract，并收窄 canonical tuple subject；保持 case CFG、guard 顺序、narrowing stack、binding cleanup、variant/vref ABI 与 zero-cost EH。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；match scope + MIR EH `138 passed / 246 deselected`；MIR 当前 `408 errors / 2,516 warnings`，其余 composition-root/session、特殊长函数与 PRE-013 长门禁仍未完成。
2026-10-02 PRE-002 MIR contains dispatch host contract closure：`contains_calls.py` 通过 TYPE_CHECKING-only `_ContainsCallHost` 收敛 list/array/tuple/hash membership dispatch、callable metadata projection 与 resolved result type；保持 contains opcode、容器语义、ownership、cleanup、zero-cost EH 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；attribute-call/MIR EH `150 passed`；MIR 当前 `392 errors / 2,488 warnings`，其余 composition-root/session、特殊长函数与 PRE-013 长门禁仍未完成。
2026-10-02 PRE-002 MIR assignment overwrite cleanup contract closure：`assignment_lowering_contract.py` 将覆盖赋值 tuple/array/container/callable destructor helpers 纳入 `AssignmentLoweringHost` Protocol，`assignment_overwrite_cleanup.py` 入口显式消费该 contract；保持递归 cleanup、callable metadata、variant/class destructor、zero-cost EH 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；assignment/cleanup/MIR EH `163 passed / 29 subtests`；MIR 当前 `365 errors / 2,437 warnings`，其余 composition-root/session、特殊长函数与 PRE-013 长门禁仍未完成。
2026-10-02 PRE-002 MIR cleanup host contract closure：`cleanup_contract.py` 的 TYPE_CHECKING 宿主提升为可组合 `CleanupLoweringContext` Protocol，补齐 class destructor、recursive field cleanup、iterator callable metadata 与 cleanup-kind contract；`cleanup_scope_stack.py` 初始化 range context，保持 cleanup 逆序、guard、zero-cost unwind、payload ownership 与 ABI。cleanup class/owned/ownership/scope 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；cleanup/MIR EH `158 passed / 29 subtests`；MIR 当前 `297 errors / 2,422 warnings`，其余 composition-root/session、membership/constructor、特殊长函数与 PRE-013 长门禁仍未完成。
2026-10-02 PRE-002 MIR membership host contract closure：`membership.py`、`sequence_membership.py`、`array_membership.py`、`tuple_membership.py` 与 `array_membership_host.pyi` 收敛 container/sequence/array/tuple membership dispatch、循环 slot、tuple comparison 与 callable metadata contract；保持 `in/not in` 语义、短路顺序、MIR opcode、ownership、cleanup、zero-cost EH 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；membership/attribute/cleanup/MIR EH `158 passed / 18 subtests`；MIR 当前 `256 errors / 2,276 warnings`，其余 composition-root/session、attribute/constructor、特殊长函数与 PRE-013 长门禁仍未完成。
2026-10-02 PRE-002 MIR attribute collection/constructor/class-assignment closure：`attribute_call_collections.py` 补齐 list/set/dict mutation、class owner lookup 与 parameter matching contract；`constructors.py` 统一消费 `FunctionLoweringHost` 的 constructor/owned-argument/EH 能力；`class_assign.py` 通过 TYPE_CHECKING-only `_ClassAssignHost` 收敛 global cleanup EH 与 resolved `__assign__` call。保持 method dispatch、ownership、cleanup、zero-cost invoke 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；class-assign/attribute/MIR EH `176 passed`；MIR 当前 `232 errors / 2,229 warnings`，其余 composition-root/session、EH/vref/match 特殊边界与 PRE-013 长门禁仍未完成。
2026-10-02 PRE-002 MIR vref/match/finally-loop contract closure：`attribute_call_host.pyi` 补齐 clean-vref invoke、owned-argument 与 string primitive dispatch contract；`match_pattern_contract.py` 补齐 literal/tuple 条件和 tuple/variant binding contract；`exception_finally_host.pyi` 补齐 finally-loop 分支/叶子分析能力。保持 vref clean ABI、match CFG、variant ownership、finally zero-cost EH 与 payload 生命周期。目标文件 BasedPyright `0 errors`、Ruff 通过；attribute/match/MIR EH `152 passed`；MIR 当前 `210 errors / 2,175 warnings`，剩余主要集中在 `lower.py` composition root（142）及少量 assignment/EH/iterator/expression contract；完整 session/collaborator 解耦、特殊长函数、生成边界与 PRE-013 长门禁仍未完成。
2026-10-02 PRE-002 MIR exception host signature closure：对齐 `exception_unwind_host.pyi` 与 `exception_lowering_host.pyi` 的继承契约，统一 `_complete_call_args`、exception class matching、payload binding、alias/redefine 与 exception-record helper 的参数名称、可选性和默认值；仅修正静态协作边界，不改变 zero-cost EH、payload ownership 或 runtime ABI。host contract 目标 BasedPyright `0 errors`；MIR `210 -> 202 errors / 2,175 warnings`，剩余主要集中在 `lower.py` composition root（142）、assignment orchestration、iterator/expression contracts；最终全量 gate 与长函数拆分仍未完成。
2026-10-02 PRE-002 MIR assignment/iterator/expression facade closure：assignment overwrite、iterator state/loop、cleanup context 与 constructor/expression ABC facade 完成一批静态契约收敛，并统一 attribute-call/expression callable-storage 与 zero-cost invoke 参数名；窄回归 `425 passed / 35 subtests`，compileall/Ruff 通过。MIR 当前 `141 errors / 2,133 warnings`，剩余集中在 `lower.py` composition root 的重复 Protocol 签名、属性 facade 和两组同名结构体；未宣称全量静态门禁或 ABI/LLJIT 完成。
2026-10-02 PRE-002 MIR shared-host signature harmonization：继续统一 expression/function/exception/constructor host 参数名与 callable-storage helper 类型边界；MIR composition-root `141 -> 118 errors`，compileall/Ruff 与 `425 passed / 35 subtests` 通过。剩余集中为 property facade、metadata return type、hash/dict-view duplicate protocol 与可选类型契约，未宣称全量静态门禁或 ABI/LLJIT 完成。
2026-10-02 PRE-002 MIR iterator host naming tail：清理 `exception_lowering_host.pyi` 内 iterator type helper 的参数名冲突；MIR 全量诊断仍为 `118 errors / 2,133 warnings`，全部集中于 `lower.py` composition root。
2026-10-02 PRE-002 MIR composition-root state/property closure：共享可变状态改为可写 property contract，zero-cost region stack 纳入 `MirFunctionContextState`，并统一 callable metadata/destructor/ownership 类型边界；MIR `118 -> 62 errors`，unit/integration `425 passed / 35 subtests`，Ruff/compileall 通过。初始化顺序回归已修复并验证。
2026-10-02 PRE-002 MIR shared signature tail：批量统一 lower/expression/attribute/constructor/exception/iterator/cleanup host 的私有参数名称与可选类型边界；MIR `62 -> 16 errors / 2,149 warnings`，`425 passed / 35 subtests`，Ruff/compileall 通过。剩余为重复 dict-view/hash-iterator protocol、metadata Mapping/TypedDict 与两处 module-session 类型收窄，未宣称最终静态/ABI/LLJIT 门禁完成。
2026-10-02 PRE-002 MIR shared contract extraction：将 `HashIteratorSpec` 与 `DictViewMembershipBlocks` 提取到独立 contract 模块，统一 metadata Mapping 边界与 global-init stack optional type；MIR `16 -> 0 errors / 2,149 warnings`，`425 passed / 35 subtests`，Ruff/compileall 通过。全仓 strict、长函数与 ABI/LLJIT/native gate 仍未完成。
2026-10-02 PRE-013 callable-array catch-loop 回归修复：catch body 的 `for/while` 专用分析通过后立即结束该语句处理，避免再次落入通用动态调用判定；保持 clean callable proof、zero-cost EH、payload/cleanup 与 ABI。提交 `56be2d40`；`test_codegen_eh.py` `854 passed / 50 subtests`。
2026-10-02 PRE-013 gate evidence refresh：更新 callable-storage/destructor-policy 探针以读取拆分后的 lifetime allocation、expression/codegen projection、loop/match helper；不改变 gate 条件，只修复旧 facade/stub 路径造成的误报。提交 `5b4b41cf`；callable-storage `4 passed / 2 subtests`，destructor-policy 与 runtime-optimization 组合回归通过；全仓 coding-standard `947 modules / 0 findings`。
2026-10-02 PRE-013 audit-source follow-up：LLJIT provider contract 审计改为扫描拆分后的 IR backend Protocol 文件；exception payload guard 审计聚合 borrow/alias/record 实现。对应专项审计与 payload 测试 `47 passed`，提交 `f7cbb645`、`48a090c7`；lvalue 结构测试同步到组合式 host 契约，`4 passed`，提交 `888f242c`。全量 unit 与最终 ABI/LLJIT/native 长门禁仍待完成。
2026-10-02 PRE-010 TypeFlow summary closure：将 `engine_summary_solver.py` 的下一轮 summary 快照组装提取为 `_build_next_summary`，`_solve_function_summary` 降至 93 行；TypeFlow `2,129 passed / 383 subtests`，Ruff/compileall 通过。未改变 effect、write/delete、return-field 合并顺序；剩余 TypeFlow summary/tools 长方法、composition-root 完整迁移与最终长门禁仍未完成。
2026-10-02 PRE-010 TypeFlow summary write-join closure：将 `_join_summary_writes` 的 direct 与 nested write 合并分别提取为显式状态协作者，入口降至 72 行；TypeFlow `2,129 passed / 383 subtests`，提交 `901ee497`。未改变 definite/maybe join 顺序或 summary 数据布局。
2026-10-02 PRE-013 verification refresh：unit 主回归（排除单独验证的 codegen EH）`3,703 passed / 2,081 subtests`；compileall、Ruff、coding-standard `583 modules / 0 findings`、dependency `583 modules / 2,212 edges / 0 SCC / 0 forbidden stage edges` 与 feature ownership 通过。完整 integration、BasedPyright 全仓最终快照、ABI/LLJIT/native 长门禁及 composition-root 全迁移仍未完成。
2026-10-02 PRE-013 integration verification：在正确 `cylang` PATH 下 integration 全集为 `1,718 passed / 213 subtests`、20 failures；失败集中于既有 vref associated-type/class-interface、const-eval 与 scope-overloader 基线，未涉及本轮 TypeFlow summary 变更。该结果保留为未完成风险。
2026-10-02 PRE-005 constrained class-interface vref closure：`HirVrefExpr` 保留带 associated-type bindings 的 `HirConstrainedProtocolType` target，reflection/vref `303 passed / 4 subtests`；scope-overloader 公开 `const_value` 测试契约 `112 passed`。剩余 scope-semantics dict-view resolved-type failure 独立登记。
2026-10-02 PRE-013 final verification refresh：修复 static-true `while` 在无 `break` 时错误开放 merge block 的 MIR lowering；`CleanupLoopInfo` 显式记录实际 break edge，无 edge 时以 trap 终止不可达 merge，保持动态循环、cleanup、zero-cost EH 与 break path 不变。提交 `43a947cf`；scope semantics + MIR EH `382 passed`，全量 integration `1738 passed / 213 subtests`，全量 unit `4557 passed / 2131 subtests`，LLJIT 子模块 `242 passed`，ABI/provider/native/LLJIT 窄门禁 `433 passed / 40 subtests`。compileall、Ruff、coding-standard `947 modules / 0 findings`、dependency 与 feature ownership 均通过。
2026-10-02 PRE-013 completion boundary：行为、ABI、zero-cost EH、payload ownership、cleanup、LLJIT/native 窄门禁已取得全绿证据；仍未将目标标记为架构完成，因 `TypeInferrer`/`MirLowerer`/`LLVMCodeGen` 完整 session/collaborator owner 迁移、部分 TypeFlow/tools 深层类型边界、特殊长函数/大模块实际拆分，以及全仓 BasedPyright 0 errors/0 warnings 仍未完成。生成代码与 `lljit/` 子模块继续按既定规则排除。
2026-10-02 PRE-004 MIR function-context owner closure：`MirFunctionContextState` 统一拥有 `current_block` 与函数变量表，`MirLowerer` 只提供 property contract；54 个 MIR fragment/host contract 文件同步从裸属性改为 property + setter，新增 capability 结构测试。`basedpyright cyc/mir` 达到 `0 errors`，Ruff/compileall 与 MIR EH/capability/scope `385 passed` 通过；提交 `12b57af5`。这是真实状态 owner 收敛，不代表 `MirLowerer` 全量 session/collaborator 迁移已完成。
2026-10-02 PRE-004 TypeInferrer override contract tail：为 5 个真实 host 覆盖点补齐 `@override`，目标文件 BasedPyright `0 errors / 0 warnings`，HIR contract 结构测试 `9 passed / 34 subtests`，提交 `88c8d66c`；完整 semantic session/analyzer collaborator 迁移仍未完成。

2026-10-02 MIR cleanup owner 刷新：`MirFunctionContextState` 接管 cleanup entries，`MirLowerer` 与 `ExceptionLoweringStateMixin` 通过受控 property 共享唯一列表；同步更新相关 host Protocol 与 cleanup contract，并覆盖独立 EH probe 的最小 context 初始化。coding-standard `947 modules / 0 findings`、目标 BasedPyright `0 errors`、MIR/EH/capability/scope `385 passed`；不改变 cleanup 顺序、zero-cost EH、payload ownership 或 ABI。完整 lowerer session/collaborator 迁移仍未完成。

2026-10-02 handwritten type-error boundary 刷新：全量 `basedpyright cyc typeflow tools --outputjson` 的 `1,073` 个 error
全部位于 `cyc/grammar`（1,032）与 `cyc/grounding`（41）生成/来源边界；手写目录 error-level 为 0，warning 库存仍为
`22,225`。该证据不替代 warning 清理或 composition-root 完整迁移，也不把生成文件计入人工重构债务。

2026-10-02 low-risk warning cleanup：移除无效类型忽略、修正 profiler contextmanager 的 `Generator` 标注，并收窄 primitive
symbol 的公开导入边界；针对性回归 `240 passed / 49 subtests`，BasedPyright warning `22,225 -> 22,215`，不改变 runtime/ABI。

2026-10-02 explicit diagnostic-string cleanup：build backend/linker capability/module-load/builtin-call 的安全隐式拼接改为显式
`+`，build backend `24 passed`；全量 warning `22,215 -> 22,209`，error-level 生成边界不变。

2026-10-02 HIR builtin-call override closure：`builtin_calls.py` 的 14 个真实 host override 补齐 `@override`，目标模块达到
BasedPyright `0 errors / 0 warnings`；iterator/container 回归 `195 passed`，全量 warning `22,209 -> 22,190`，不改变推导顺序或 ABI。

2026-10-02 HIR class-inference override closure：`classes.py` 的 18 个真实 `ClassInferenceHost` 覆盖点补齐 `@override`；结构/scope/
class-assign 回归 `277 passed / 35 subtests`，全量 warning `22,190 -> 22,172`，不改变 class/protocol/associated-type 语义。

2026-10-02 HIR expression/call override closure：`expressions.py` 的 9 个 expression host 与 `calls.py` 的 5 个 call host 覆盖点补齐
`@override`，两个目标模块 BasedPyright `0 errors / 0 warnings`；semantic/scope 回归 `243 passed / 13 subtests`，全量 warning
`22,172 -> 22,158`。

2026-10-02 MIR control-flow override closure：`control_flow.py` 的 17 个 `MatchControlFlowHost` 覆盖点补齐 `@override`；控制流/scope/
match/MIR EH 回归 `496 passed`，全量 warning `22,158 -> 22,141`，不改变 CFG、narrowing、cleanup 或 zero-cost EH。

2026-10-02 MIR assignment-target override closure：`assignment_target_storage.py` 的 11 个 `AssignmentLoweringHost` 覆盖点补齐
`@override`；assignment/lvalue/cleanup/class-assign 回归 `42 passed / 11 subtests`，目标模块 BasedPyright `0/0`，全量 warning
`22,141 -> 22,130`。

2026-10-02 MIR call-expression override closure：`expression_calls.py` 的 11 个 call/attribute host 覆盖点补齐 `@override`；MIR EH/
assignment/scope `387 passed`，全量 warning `22,130 -> 22,119`。剩余 6 个非 override warning 保留为独立类型/状态边界。

2026-10-02 MIR cleanup scope owner 刷新：`MirFunctionContextState` 接管 cleanup scope stack，异常 lowering state 与静态 host
contract 统一通过 property 访问；MIR/EH/capability/scope `385 passed`，提交 `a7104b83`，不改变 cleanup 顺序、zero-cost EH、payload
ownership 或 ABI。

2026-10-02 MIR iterator-loop override closure：`iterator_loops.py` 的 `_IteratorLoopHost` 补齐 9 个跨宿主 `@override` 契约，
覆盖 current function/block、class fields、zero-value/int64、scope、statement lowering 与 cleanup-unwind helper。compileall、Ruff、
目标 BasedPyright 与 iterator/EH 定向回归 `384 passed`；全量 BasedPyright 为 `1,073 errors / 22,110 warnings`，生成/来源边界
错误仍按审计规则排除。提交 `b36db854`；未改变 StopIteration zero-cost EH、payload ownership、cleanup 或 MIR/LLVM ABI，
完整 composition-root/session 迁移、特殊长函数/大模块拆分和 PRE-013 最终门禁仍是未完成项。

2026-10-02 MIR exception-host override closure：`exception_lowering_host.pyi` 的 50 个真实 `FunctionLoweringHost` 覆盖点补齐
`@override`；目标 BasedPyright `0/0`、Ruff 与异常/EH 回归 `473 passed / 119 subtests`，全量 warning
`22,110 -> 22,060`。提交 `50bb8d4c`；只改变静态 contract，不改变 runtime MRO、zero-cost EH、payload ownership、cleanup 或 ABI。
完整 composition-root/session 迁移、特殊长函数/大模块、typeflow/tools warning 与 PRE-013 最终门禁仍未完成。

2026-10-02 MIR lowerer override closure：`lower.py` 的 46 个 `MirLowerer` 静态属性、状态快照和模块会话继承点补齐
`@override`；compileall、Ruff、目标 BasedPyright `0/0` 与 lowerer/能力/EH 结构回归 `164 passed / 32 subtests`，全量 warning
`22,060 -> 22,014`。提交 `045716a0`；只收口静态继承标注，不改变 MRO、session/context owner、cleanup、zero-cost EH、payload
ownership 或 ABI，完整 composition-root collaborator 迁移及 PRE-013 最终门禁仍未完成。

2026-10-02 MIR match-control-flow override closure：`match_control_flow.py` 的 8 个 `MatchControlFlowHost` 覆盖点补齐
`@override`；compileall、Ruff、目标 BasedPyright 无 error（另有 1 个既有 class-attribute warning）与 MIR/EH/依赖回归
`151 passed / 11 subtests`，全量 warning `22,014 -> 22,006`。提交 `bebae111`；未改变 match CFG、narrowing、binding cleanup、
zero-cost EH、payload ownership 或 ABI，剩余结构迁移与最终门禁仍未完成。

2026-10-02 HIR TypeInferrer semantic-session state closure：新增 `TypeInferenceSession` 统一拥有模块级与函数级推断状态，
`TypeInferrer` 改为只直接持有该 session，并保留兼容 property contract。目标模块 compileall、Ruff、BasedPyright `0/0`；
semantic/metadata/scope 回归 `249 passed / 13 subtests`；全量静态快照保持 `1,073 errors / 22,006 warnings`。提交 `c6d94043`；
推断阶段顺序、公共 API、ownership 与 ABI 不变，完整 semantic analyzer/service collaborator 迁移仍待完成。

2026-10-02 MIR MirLoweringSession state-owner closure：新增 `lowering_session.py`，将 module、function、analysis、callable-storage、
loop 五组状态统一纳入单一 session；`MirLowerer` 仅通过兼容 property 向 fragments 暴露能力。目标静态检查 `0/0`，lowerer/能力/EH/
exception 回归 `438 passed / 46 subtests`，全量快照保持 `1,073 errors / 22,006 warnings`。提交 `f34b07df`；未改变 MRO、
初始化顺序、cleanup、zero-cost EH、payload ownership 或 ABI，完整 feature collaborator 拆分仍未完成。

2026-10-02 LLVMCodeGen session state closure：新增 `codegen_session.py`，将 module cache、HIR declaration context 与 grounding 统一纳入
显式 session；`LLVMCodeGen` 通过 property contract 保持现有 fragment API。codegen 结构/IR factory/type/EH/function/call/memory/vref
回归 `52 passed / 106 subtests`，目标静态检查 `0/0`，全量快照保持 `1,073 errors / 22,006 warnings`。提交 `510225e6`；未改变
IR builder、LLVM 类型初始化、native provider、ownership、EH 或 ABI，完整 feature collaborator 与最终门禁仍待完成。

2026-10-02 all-scope coding-standard refresh：`audit_python_coding_standard.py --scope all --strict` 覆盖 `949 modules / 0 findings`；
`compileall -q cyc typeflow tools` 与手写范围 Ruff 全绿。此前暂缓的 `typeflow/`、`tools/` Python 规范门禁已完成；剩余为 BasedPyright
warning、完整 composition-root/collaborator 解耦、长模块/长函数及最终 ABI/LLJIT/native 门禁。

2026-10-02 MIR iterator-family override closure：7 个 iterator/loop fragment 共 35 个真实 host 覆盖点补齐 `@override`；compileall、
Ruff、目标 BasedPyright 无 error，iterator metadata/MIR EH/scope/sequence 回归 `450 passed`，全量 warning `22,006 -> 21,965`。
提交 `4a5d16e9`；未改变 loop CFG、迭代顺序、callable-storage ownership、cleanup、zero-cost EH 或 ABI，剩余结构拆分与最终门禁仍待完成。

2026-10-02 exception/unwind + HIR expression host closure：`exception_unwind_host.pyi` 的 7 个异常分析覆盖点和
`expression_form_host.pyi` 的 8 个类型检查覆盖点补齐 `@override`；目标静态检查全绿，异常/语义回归 `318 passed / 122 subtests`，
全量 warning `21,965 -> 21,950`。提交 `db65fb95`；未改变 exception analysis、HIR inference、zero-cost EH、payload ownership 或 ABI。

2026-10-02 codegen vref-table host closure：`vref_table_codegen_host.pyi` 的 30 个 `VrefWrapperCodegenHost` 覆盖点补齐
`@override`；目标静态检查全绿，vref/LLVM structure 回归 `21 passed / 38 subtests`，全量 warning `21,950 -> 21,920`。提交
`97a2982c`；未改变 vref table emission、IR builder、native ABI、ownership、EH 或 descriptor layout。

2026-10-02 MIR expression/lifetime + HIR statement contract closure：6 个表达式、生命周期、match binding、numeric codegen 与 statement
host 文件补齐 23 个低风险 `@override` 契约。compileall、Ruff、目标 BasedPyright 无 error，MIR/HIR 结构回归 `161 passed / 31 subtests`；
全量快照为 `1,073 errors / 21,893 warnings`。提交 `9e3eba16`；仅收口静态契约，不改变 MRO、推导/降低顺序、cleanup、zero-cost EH、
payload ownership、MIR/LLVM ABI 或生成物。完整三大 composition-root collaborator 解耦、长模块/长函数与 PRE-013 最终门禁仍未完成。

2026-10-02 HIR module-inference orchestrator：新增 `ModuleInferenceOrchestrator`，通过 `ModuleInferenceHost` typed contract 统一驱动
模块绑定、声明推断、协议运行时缓存和单态化追加；`TypeInferrer.infer()` 仅保留 session reset 与协作者调用。目标 BasedPyright/Ruff/compileall
全绿，HIR 结构/语义/类型回归 `288 passed / 42 subtests`，提交 `9e7d43a6`。声明顺序、协议缓存时点、单态化追加、HIR 输出和公共入口保持不变；
完整 TypeInferrer semantic collaborator、其余两个 composition root、长模块/长函数及 PRE-013 最终门禁仍待完成。

2026-10-02 MIR module-lowering orchestrator：新增 `MirModuleLoweringOrchestrator`，以 `FunctionLoweringHost` typed host 拥有 module
preparation、声明 lowering、function-value 补集和 lifecycle/ABI table 收尾顺序；`lower_module()` 仅保留协作者调用。compileall/Ruff/生产模块
BasedPyright 全绿，MIR dependency/EH/scope + scope integration 回归 `391 passed / 11 subtests`，提交 `0d4547a8`。未改变 class/dependency/
lifecycle/vref metadata、函数补集、cleanup、zero-cost EH、payload ownership 或 MIR/LLVM ABI；其余 MIR feature collaborator、TypeInferrer/
LLVMCodeGen 完整迁移、长模块/长函数与 PRE-013 最终门禁仍未完成。

2026-10-02 codegen module orchestration：新增 `CodegenModuleOrchestrator` 与最小 `CodegenModuleHost` contract，将声明准备→非外部函数体→
module-level ABI index/manifest 顺序从 `LLVMCodeGen.generate()` 移出；目标 compileall/Ruff/BasedPyright 全绿，codegen/type/EH/vref/ABI
回归 `258 passed / 82 subtests`，提交 `c988c05a`。函数 emitter 仍通过 `FunctionCodegenHost`，未改变 IR builder 生命周期、descriptor/index
时点、native/provider、ownership、EH 或 MIR/LLVM ABI；完整 codegen collaborator、其余 composition root 与 PRE-013 最终门禁仍待完成。

2026-10-02 PRE-013 gate recheck：三批 module orchestrator 后重新采样，coding-standard `950/0`、compileall/Ruff、dependency `586 modules / 2,222 edges / 0 SCC`、feature ownership `0 findings`；全量 BasedPyright `1,073 errors / 21,893 warnings`（error 仍限登记生成/来源边界）。unit 全量 `4,560 passed / 2,130 subtests`，仅 1 个既有 collection warning；integration `1,685 passed / 173 subtests / 93 failed`，主要因子进程使用系统 Python 3.12 而非项目目标 3.14，导致 `typing.TypeIs` 导入失败，另有既有 LLJIT status 基线断言。PRE-013 仍未宣称完成，需正确环境重跑 integration/ABI/LLJIT/native，并继续完成三大 root 的 feature collaborator、长模块/长函数及 warning 收口。

2026-10-02 PRE-013 correct-runtime verification refresh：将 `cylang` Python 3.14 环境置于 `PATH` 首位后，全量 integration `1,738 passed / 213 subtests`；之前的 93 个失败确认是 system Python 3.12 子进程的环境误差。LLJIT 子模块 `242 passed`，ABI/native/provider/exception/vref/callable 窄回归 `784 passed / 42 subtests`，exception ABI residual `Total: 0`；LLJIT source audit 仅保留已登记 tests/tooling 的 2 条 `llvmlite_ir_import`。行为、zero-cost EH、payload ownership、cleanup、ABI 和 LLJIT 窄门禁已有正确环境证据；三大 composition-root 完整 collaborator、长模块/长函数和全仓 BasedPyright warning 清理仍未完成。

2026-10-02 MIR statement/finally collaborator：`StatementFinallyLoweringOrchestrator` 接管 statement dispatch、finally transfer 和 isolated finally scope，`StatementFinallyLoweringMixin` 仅保留兼容 façade。目标生产模块 BasedPyright/Ruff/compileall 全绿，MIR dependency/EH/exception integration `441 passed / 48 subtests`，提交 `61127f11`；未改变 statement 顺序、StopIteration break、finally stack、cleanup、zero-cost EH、payload ownership 或 ABI。其余 MIR feature collaborator、TypeInferrer/LLVMCodeGen 完整迁移、长模块/长函数和 warning 收口仍待完成。

2026-10-02 MIR return dispatch collaborator：`ReturnDispatchLoweringOrchestrator` 接管 return cleanup、值物化、copy/move 选择和递归 callable-storage ABI metadata 投影，`ReturnDispatchLoweringMixin` 仅保留兼容 façade。目标 BasedPyright/Ruff/compileall 全绿，return/callable-storage/MIR EH/exception integration `636 passed / 49 subtests`，提交 `317de73b`；未改变 return terminator、finally/exception cleanup、array copy、payload ownership 或 MIR/LLVM ABI。完整 MirLowerer feature collaborator、长模块/长函数和 warning 收口仍待完成。

2026-10-02 MIR return ownership collaborators：`ContainerReturnLoweringOrchestrator` 与 `AggregateReturnLoweringOrchestrator` 分别接管 callable/list/dict/set/tuple/variant copy-or-move、递归 callable metadata 与 return-exit cleanup，旧 mixin 仅保留兼容 façade。目标静态检查、ownership/dependency audit 全绿，return/callable-storage/MIR EH/exception integration `636 passed / 49 subtests`，提交 `1ead98e9`；未改变 cleanup 顺序、ownership、zero-cost EH、payload ownership 或 MIR/LLVM ABI。完整 MirLowerer feature collaborator、长模块/长函数和 warning 收口仍待完成。

2026-10-02 MIR function-parameter collaborator：`FunctionParamLoweringOrchestrator` 接管 method self/user parameter 登记、参数槽物化、class cleanup 槽和类型解析，`FunctionParamLoweringMixin` 仅保留兼容 façade。compileall/Ruff/结构与 MIR EH 参数回归 `150 passed / 75 subtests`，提交 `22598fe0`；未改变参数顺序、capture ownership、clean callable ABI 标记、cleanup registration 或 MIR/LLVM ABI。目标 BasedPyright 为 `0 errors`，仅保留既有 2 条 optional-contract warnings；完整 function/MirLowerer collaborator 仍待完成。

2026-10-02 MIR module-global ABI collaborator：`FunctionModuleGlobalAbiOrchestrator` 接管模块全局 initializer/class lifecycle zero-cost 查询和 call target 收集，旧 mixin 仅保留兼容 façade。目标 BasedPyright/Ruff/compileall 全绿，function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `80e380cf`；未改变 fail-closed 判定、resolved target 去重、class storage/exception ABI 或 MIR/LLVM ABI。完整 function/MirLowerer collaborator 仍待完成。

2026-10-02 MIR zero-cost cache collaborator：`FunctionZeroCostCacheOrchestrator` 接管 uncached zero-cost eligibility 的类型、生命周期、payload effect 与函数体证明汇总，旧 mixin 仅保留兼容 façade。目标 BasedPyright/Ruff/compileall 全绿，function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `71261a21`；未改变 fail-closed eligibility、execution-state 保存/恢复、payload-borrow effect、callable/vref/container ABI 或 zero-cost EH 语义。完整 function/MirLowerer collaborator 仍待完成。

2026-10-02 MIR zero-cost statement collaborator：`FunctionZeroCostStatementOrchestrator` 接管 match binding、for-loop target 与 linear statement 的 clean callable context 传播及 expression fast-path proof，旧 mixin 仅保留兼容 façade。目标 BasedPyright/Ruff/compileall 全绿，function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `f3fd2074`；未改变 loop/iterator propagation、dynamic-call/explicit exception ABI fail-closed 判定、clean callable context 或 zero-cost EH 语义。完整 function/MirLowerer collaborator 仍待完成。

2026-10-02 MIR function lifecycle collaborator：`FunctionModuleLifecycleOrchestrator` 接管 nested function lowering、capture parameter augmentation 与 open-block default return，旧入口由 façade 转发；目标 compileall/Ruff/feature ownership/dependency 全绿，function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `44fb859e`。未改变 nested naming、execution-state 保存/恢复、capture mode、默认 terminator 或 MIR/LLVM ABI；module init/fini 状态机和完整 function/MirLowerer collaborator 仍待完成。

2026-10-02 LLVM instruction dispatch collaborator：`llvm_instruction_dispatch.py` 新增 `LLVMInstructionDispatchOrchestrator`，以窄 `LLVMInstructionDispatchHost` 统一 opcode 到 memory/numeric/container/EH/call/vref/variant feature host 的分派，旧 mixin 仅保留兼容 façade。目标 compileall/Ruff/feature ownership 全绿；迁移版本 codegen/type/EH/vref/ABI 回归 `960 passed / 143 subtests`，静态修正后窄结构回归 `29 passed / 27 subtests`，BasedPyright `0 errors / 8 protected-access warnings`，提交 `e71f35a5`。未改变 opcode 顺序、BITCAST、throw/invoke、vref/type-object、container cleanup、native/provider、ownership、EH 或 MIR/LLVM ABI；其余 codegen feature collaborator、长模块/长函数和 PRE-013 最终门禁仍待完成。

2026-10-02 codegen string builtin family：将 `call_codegen_dispatch_and_string_builtins.py` 的 string literal、byte/slice、codepoint 和 grapheme length emitter 迁入 `CallCodegenStringBuiltinsMixin`，CALL/callable dispatch 留在原职责模块，facade 只做显式 MRO 组合。Ruff/compileall/feature ownership 全绿；codegen/EH/type/function 回归 `868 passed / 89 subtests`，exception/string integration `282 passed / 35 subtests`，BasedPyright `0 errors / 32 call-result warnings`，提交 `96ecdbcb`。未改变 borrowed string view、UTF-8/trap、Unicode grapheme、CALL dispatch、zero-cost EH、native/provider、ownership 或 MIR/LLVM ABI；其余 codegen family、长模块/长函数与 PRE-013 最终门禁仍待完成。

2026-10-02 codegen UTF-8 operation family：将 `call_codegen_unicode_operations.py` 的 UTF-8 codepoint 解码、byte load/range、continuation 和 lead-byte special-range 校验迁入 `CallCodegenUtf8OperationsMixin`，grapheme range/category/boundary 规则保留在 Unicode family，calls facade 只做显式 MRO 组合。compiler coding-standard `588 modules / 0 findings`、Ruff、compileall、feature ownership 全绿；exception/string 与 codegen EH/type 结构回归 `287 passed / 35 subtests`，提交 `30d782f7`。未改变 UTF-8 trap、borrowed string view、Unicode grapheme、zero-cost EH、native/provider、ownership 或 MIR/LLVM ABI；其余 codegen family、长模块/长函数和 PRE-013 最终门禁仍待完成。

2026-10-02 codegen closure capture release family：将 `call_codegen_callable_lifecycle.py` 的 closure release callback、capture resource predicate 与 slot cleanup 迁入 `CallCodegenClosureCaptureReleaseMixin`，callable copy/free/indirect call 留在原 lifecycle owner，facade 只做显式 MRO 组合。compileall/Ruff/feature ownership 全绿；callable codegen/EH/integration 精准回归 `304 passed / 5 subtests`，BasedPyright `0 errors`（保留既有 host/protected-access 与 call-result warnings），提交 `0796fe38`。未改变 closure ownership、container/variant/tuple cleanup、release callback ABI、zero-cost EH、native/provider 或 MIR/LLVM ABI；其余 codegen family、长模块/长函数和 PRE-013 最终门禁仍待完成。

2026-10-02 codegen closure metadata family：将 `call_codegen_closure_environment.py` 的 capture metadata、recursive callable ABI projection、capture type layout 与 lifecycle suffix 迁入 `CallCodegenClosureMetadataMixin`，environment allocation/store 继续由原模块拥有，facade 只做显式 MRO 组合。compileall/Ruff/feature ownership 全绿；callable codegen/EH/integration 精准回归 `304 passed / 5 subtests`，BasedPyright `0 errors / 3 call-result warnings`，提交 `e2e7e4a8`。未改变 capture ownership、by-ref/by-value、recursive callable ABI、environment layout、cleanup、zero-cost EH、native/provider 或 MIR/LLVM ABI；其余 codegen family、长模块/长函数和 PRE-013 最终门禁仍待完成。

2026-10-02 TypeFlow summary snapshot assembly：将 `SummarySolver._build_next_summary` 拆为 `build_next_summary()` 纯 helper；solver 仅保留兼容入口，write/delete state 通过只读 Protocol 注入。TypeFlow `2129 passed / 383 subtests`，coding-standard strict `955/0`，Ruff 与 compileall 全绿；提交 `24485fdc`。保持 effects、param writes/deletes、return-field facts 和收敛不变量；完整 composition-root collaborator、长函数/模块和最终 BasedPyright/ABI/LLJIT gate 仍开放。

2026-10-02 tools TypeFlow report execution：将 `typeflow_report_cli.py` 的逐路径分析与聚合状态提取到 `_execute_reports` 及 `_ReportExecution`，保留历史 CLI 参数、JSON/text 输出、异常分类和退出门禁。`168 passed`，Ruff/compileall 全绿，BasedPyright `0 errors`；提交 `2d033bdb`。剩余 Namespace/unused-result warnings 与完整 composition-root/PRE-013 仍开放。

2026-10-02 tools LLJIT support-IR checks：将 `cy_lljit_audit_cli.py` 的 support IR hot-path、cache API、file reference 扫描及门禁提取为 `_run_support_ir_checks`；`60 passed / 2 subtests`，Ruff/compileall 全绿，BasedPyright `0 errors`，提交 `bac9f4ef`。不改变 LLJIT/provider surface、JSON 输出或 fail-closed 语义。

2026-10-02 tools producer-IR audit checks：将 producer IR surface、shim、factory/provider migration allowlist 校验提取为 `_run_producer_ir_checks`；producer-IR/CLI 精准回归 `21 passed / 39 deselected`，目标 BasedPyright `0 errors`，提交 `eaeb3235`。不改变 native/provider surface、JSON 输出、allowlist 或 fail-closed 语义。

2026-10-02 producer-IR helper style follow-up：分行并显式包裹新 helper 的诊断字符串，coding-standard strict 恢复 `955/0`，提交 `98e047aa`；无运行时行为变化。

2026-10-02 tools LLJIT migration-status checks：将 migration status 输出、JSON 持久化和 completion blocker 展示提取为 `_run_migration_status_checks`；`6 passed / 54 deselected`，Ruff/compileall/coding-standard `955/0`，提交 `42138cc6`。不改变 status builder、completion gate 或 fail-closed 语义。

2026-10-02 tools LLJIT CLI typed arguments：以不可变 `_Arguments` dataclass 和 `_parse_args()` 替代协作者间的 untyped argparse Namespace 传播；保留所有 CLI 选项、输出契约和 fail-closed gate。Ruff/compileall/BasedPyright `0 errors / 37 existing warnings`，相关回归 `26 passed / 34 deselected`，提交 `024fd07b`。

2026-10-02 TypeFlow summary parameter boundary：新增 `engine_summary_parameters.py`，以 `SummaryParameterCallbacks` 明确参数占位/返回归一化所需能力；solver 兼容入口只负责回调装配。TypeFlow `2143 passed / 587 subtests`，Ruff/compileall/目标 BasedPyright `0 errors / 84 existing warnings`，提交 `8476fa5b`。

2026-10-02 codegen runtime ABI type construction：将 primitive 之后的 runtime/vref/type-object/module-manifest aggregate 类型构造迁入 `runtime_abi_types.py`，codegen root 仅保留 provider callback 装配与 session 安装。目标 BasedPyright/Ruff/compileall 全绿，type-object/vref/EH 窄回归 `29 passed / 825 deselected`，提交 `825591a3`。

2026-10-02 codegen primitive ABI type construction：将 integer/float/void/pointer 类型初始化也收口到 `runtime_abi_types.py`，root 只注入 backend factories。BasedPyright/Ruff/compileall 全绿，相关窄回归仍为 `29 passed / 825 deselected`，提交 `af7b1a22`。

补充验证：primitive/runtime ABI type split 后完整 codegen EH 回归 `854 passed / 50 subtests`。

2026-10-02 HIR TypeInferrer module-session facade：将 module/classes/class-alias/type-alias/protocol/grounding property façade 移至 `type_inference_module_facade.py`，root 继续拥有 session object 并通过现有 ModuleInferenceOrchestrator 编排。目标 BasedPyright/Ruff/compileall 全绿，HIR 窄回归 `67 passed / 102 subtests`，提交 `6a22fb1f`。

2026-10-02 HIR TypeInferrer function-session facade：将函数级 mutable inference state properties 迁入 `type_inference_state_facade.py`，root 只拥有 `TypeInferenceSession` 并保留现有 mixin MRO。目标 BasedPyright/Ruff/compileall 全绿，HIR/TypeFlow bridge/host structure 回归 `249 passed / 66 subtests`，提交 `509d9120`。

2026-10-02 codegen session facade：新增 `codegen_session_facade.py`，将 LLVMCodeGen 的 module cache、ABI metadata、vref/type-object descriptor、builder 与 HIR declaration index 属性集中到独立 façade；root 继续拥有 `CodegenSession`，仅保留 provider/type 初始化与 orchestrator 装配。Ruff、compileall、BasedPyright `0 errors / 0 warnings`，codegen type-object/vref/EH 窄回归 `29 passed / 825 deselected`，提交 `9596e02c`。未改变 session ownership、native/provider、zero-cost EH、payload ownership 或 MIR/LLVM ABI；其余 codegen/MIR collaborator、长模块/长函数、warning 与 PRE-013 最终门禁仍未完成。

2026-10-02 MIR lowering session facade：新增 `lowering_session_facade.py`，将 MirLowerer 的 module declaration、analysis cache、callable-storage、loop、函数执行快照与模块执行快照委托迁出 root；root 继续拥有 `MirLoweringSession`，并保持原有前四个 feature fragment 的 MRO 顺序。Ruff、compileall、BasedPyright `0 errors / 0 warnings`，MIR dependency/capability/function/EH 回归 `162 passed / 86 subtests`，cleanup/exception dependency 回归 `40 passed / 59 subtests`，提交 `6f6fa592`。未改变 cleanup/EH、state snapshot、ownership 或 MIR ABI；其余 lowerer collaborator、长模块/长函数、warning 与 PRE-013 最终门禁仍未完成。

2026-10-02 cleanup payload model split：新增 `cleanup_models.py`，将 cleanup entry、payload metadata、MIR type/ABI 收窄 helper 与 required-state helper 从 `cleanup_contract.py` 拆出；旧模块继续 re-export 兼容名称并保留 host Protocol。Ruff/compileall 通过，目标 BasedPyright `0 errors`（1 条既有 contract redeclaration warning），cleanup/MIR dependency 回归 `24 passed / 43 subtests`，提交 `c9c92125`。未改变 cleanup metadata、ownership、zero-cost EH、payload ABI 或公共导入路径；cleanup host contract 与其他最终门禁仍待完成。

2026-10-02 facade audit style follow-up：修复 `llvm_gen.py` 的 session façade 行宽与 pyright 说明，并补齐 lowering façade 的公共 property docstring；compiler coding-standard strict `596 modules / 0 findings`，提交 `3ac4a63b`。未改变 codegen/MIR 行为或 ABI。

2026-10-02 cleanup contract duplicate declaration：删除 `CleanupLoweringContext` 重复的 `_class_has_cleanup_effect` 方法声明，保留唯一带完整 docstring 的 contract 定义。BasedPyright `0 errors / 0 warnings`，compiler strict `596/0`，cleanup/MIR 结构回归 `16 passed / 22 subtests`，提交 `34b27ca0`。

2026-10-02 TypeFlow summary delete-slot helper：将 summary effect application 中 field/index delete 对应的屏蔽槽位计算提取为纯 `_summary_delete_write_slots`，保持 effect 应用顺序与 TypeFlow API。TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`（77 条既有 protected-access warnings），提交 `c6044c26`。

2026-10-02 TypeFlow summary field-index write helper：将 required/maybe field-index-field 单项物化、unknown-index 分支与 owner 更新抽出为 `_apply_summary_field_index_field_write`，保持 delete 屏蔽、join 和 effect 顺序。Ruff/compileall 通过，BasedPyright `0 errors / 71 existing protected-access warnings`，TypeFlow `2129 passed / 383 subtests`，提交 `fe06a21d`。

2026-10-02 TypeFlow builtin mutation effect helper：将普通可变 builtin 的 receiver mutation、sort reverse/callback、iterable consumption、静态事实清理和参数 mutation 提取为 `_apply_builtin_mutation_effects`；stop-iteration 路径保持原编排。Ruff/compileall 通过，BasedPyright `0 errors / 63 existing protected-access/call-result warnings`，TypeFlow `2129 passed / 383 subtests`，提交 `d46a7823`。

2026-10-02 MIR cleanup host contract split：将 `CleanupLoweringContext`/`CleanupRangeContext` 迁入 `cleanup_host.py`，`cleanup_contract.py` 保留 payload model 与兼容转口；compiler strict `597/0`，cleanup/runtime-gate `8 passed / 12 subtests`，MIR EH + cleanup `150 passed / 12 subtests`，feature ownership/dependency 全绿，提交 `f7c0d4c1`。

2026-10-02 MIR external dependency type analysis：将 module orchestration 中 runtime-container 外部类型来源递归分析迁入 `function_external_dependency_types.py`，用窄 `ExternalDependencyTypeHost` 传入 canonical type 与 externalization 判定；function/lowering + MIR EH `150 passed / 75 subtests`，feature ownership/dependency 全绿，提交 `d1a6d560`。

2026-10-02 tools TypeFlow report CLI arguments：将 report CLI 的 argparse 声明迁入 `typeflow_report_cli_args.py::build_parser`，保留全部 CLI contract 与 fail gate；Ruff/compileall 通过，目标 BasedPyright `0 errors`，help/summary JSON smoke test 与 TypeFlow gate `19 passed`，提交 `484c41cb`。

2026-10-02 TypeFlow summary delete effects：将 definite/maybe delete effect 的五类 field/index 路径迁入 `summary_delete_effects.py`，binding phase 只保留顺序编排；Ruff/compileall 通过，目标 BasedPyright `0 errors`，TypeFlow `2129 passed / 383 subtests`，提交 `480a5b1b`。

2026-10-02 tools TypeFlow report typed arguments：以不可变 `ReportArguments`/`parse_args()` 替代 report CLI 执行阶段的 untyped Namespace；Ruff/compileall/BasedPyright `0 errors / 0 warnings`，help/summary JSON smoke test 与 TypeFlow gate `19 passed`，提交 `865bf597`。

2026-10-02 tools exception ABI typed arguments：以不可变 `ExceptionAbiAuditArguments`/`_parse_args()` 收窄 exception audit CLI 的 Namespace 边界；Ruff/compileall/BasedPyright `0 errors / 0 warnings`，exception ABI residual audit `47 passed`，提交 `4be7b0e2`。

2026-10-03 HIR declaration-inference collaborator：新增 `type_inference_declarations.py`，由显式
`TypeInferenceDeclarationHost`/`TypeInferenceDeclarationOrchestrator` 负责函数、类、协议和变量声明分派；
`TypeInferrer` 通过 public collaborator entry points 保留既有 mixin 行为和 `_infer_decl` 兼容入口。类型别名仍在
module pre-pass 解析，未改变 semantic ordering、monomorphized function append 或 HIR/MIR metadata。结构门禁、
compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings` 与 HIR/TypeFlow bridge 回归 `173 passed / 8 subtests`
通过，提交 `15798ace`；完整 semantic session/analyzer 迁移仍是 PRE-004 未完成项。

2026-10-03 strict line-length cleanup：修复 MIR external dependency helper 与 TypeFlow report CLI 参数声明的 2 条
`line-too-long`，不改变行为、异常边界或 CLI contract。compileall、Ruff 与全仓 coding-standard strict
`967 modules / 0 findings` 通过，提交 `14adfe07`。

2026-10-03 TypeFlow summary binding writes：新增 `summary_binding_writes.py`，由显式 host contract 承担
global、maybe-global 与 captured binding materialization；binding phase 保留 effect → direct write → delete 的阶段顺序。
TypeFlow `2148 passed / 383 subtests`、Ruff、compileall 与 coding-standard strict `968 modules / 0 findings` 通过，
提交 `02f001a3`；未改变 scope、storage type、maybe join、version 或 summary convergence 语义。

2026-10-03 TypeFlow direct field writes：新增 `summary_field_writes.py`，将参数对象 definite/maybe direct field
materialization 从 `engine_summary_effects.py` 迁出；root 继续拥有 effect 阶段顺序。TypeFlow
`2148 passed / 383 subtests`、Ruff、compileall、coding-standard strict `969 modules / 0 findings` 通过，提交
`c9e367a5`；未改变 delete-slot 屏蔽、materialization、ownership 或 summary convergence。

2026-10-03 TypeFlow contained/return writes：新增 `summary_contained_return_writes.py`，将 contained-object 与
return-field definite/maybe materialization 从 `engine_summary_effects.py` 迁出；summary effect 阶段顺序保持不变。
TypeFlow `2148 passed / 383 subtests`、Ruff/compileall、coding-standard strict `970 modules / 0 findings` 通过，
提交 `d00bb53a`；未改变 object identity、maybe join、ownership 或 summary convergence。

2026-10-03 TypeFlow field-index boundary：`SummaryEffectApplication._apply_summary_field_index_writes` 的 required/maybe
路径已迁入 `summary_field_index_writes.py`，通过最小 typed host contract 复用 receiver lookup、unknown-index、静态事实更新
和 maybe join；TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors / 48 existing warnings`，coding-standard
strict `971 modules / 0 findings`，提交 `80410a4b`、`6f8fc9ce`。未改变 delete-slot、materialization-site、ownership、
TypeFlow 收敛或 HIR/MIR/LLVM ABI；summary/builtin 其余长方法、完整 composition-root collaborator 与 PRE-013 最终门禁仍未完成。

2026-10-03 TypeFlow direct-index boundary：`SummaryEffectApplication._apply_summary_index_writes` 的 required/maybe
路径已迁入 `summary_index_writes.py`，通过最小 typed host contract 复用 materialization、unknown-index、静态事实更新
和 maybe join；TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors / 49 existing warnings`，coding-standard
strict `972 modules / 0 findings`，提交 `62dd6a70`。未改变 delete-slot、receiver expression、ownership、TypeFlow 收敛
或 HIR/MIR/LLVM ABI；summary/builtin 其余长方法、完整 composition-root collaborator 与 PRE-013 最终门禁仍未完成。

2026-10-03 tools callable cleanup reader contract：cleanup reader 改为显式 `method_source`、calls source 与 container cleanup
source 参数，消除增量 state 的 Callable Protocol 不变性诊断；不改变 fail-closed clean ABI 证据。目标 BasedPyright `0 errors / 0 warnings`、
coding-standard strict `980/0`，完整 runtime optimization gate `95 passed / 746 subtests`，提交 `50d434fa`。

2026-10-03 tools destructor-policy schema checks：`destructor_policy.validate` 的三组 IR evidence 重复校验已统一到 typed
`_validate_true_fields` helper，保留缺失/失败字段错误契约；目标 BasedPyright `0 errors / 27 existing warnings`、coding-standard
strict `980/0`、destructor-policy 精准回归 `4 passed / 11 subtests`，提交 `7593e200`。其余 gate validator 仍未宣称完成。

2026-10-03 TypeFlow nested field-index-field orchestration：`SummaryEffectApplication._apply_summary_field_index_field_writes`
的 required/maybe 循环已迁入 `summary_field_index_field_writes.py`，通过最小 typed host contract 调用既有单项写入算法；
TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors / 20 existing warnings`，coding-standard strict
`974 modules / 0 findings`，提交 `a056b379`。未改变 delete-slot、field path、materialization-site、maybe join、ownership
顺序或 HIR/MIR/LLVM ABI；递归/索引单项算法、完整 composition-root collaborator 与 PRE-013 最终门禁仍未完成。

2026-10-03 TypeFlow summary orchestration boundary：`SummaryEffectApplication._apply_summary_effects` 的
binding → field/index → contained/return → delete 阶段编排及 delete-slot 集合计算已迁入
`summary_effect_orchestration.py`；TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors / 13 existing warnings`，
coding-standard strict `975 modules / 0 findings`，提交 `b82ec32b`。未改变 delete lookup snapshot、阶段顺序、ownership、
materialization-site 或 HIR/MIR/LLVM ABI；递归/索引单项 analyzer、builtin 长方法、完整 composition-root collaborator 与 PRE-013 最终门禁仍未完成。

2026-10-03 TypeFlow builtin method type-effects boundary：`BuiltinMethodEffects._apply_named_builtin_type_effects` 的单
receiver-type 分派已迁入 `builtin_method_type_effects.py`，通过窄 typed host contract 保持 kwargs normalization、sort callback、
StopIteration、mutation 与 readonly 分支顺序；TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors / 52 existing warnings`，
coding-standard strict `976 modules / 0 findings`，提交 `807e0212`。未改变 stop-iteration、ownership、TypeFlow 收敛或 HIR/MIR/LLVM ABI；
其余 builtin 长方法、完整 composition-root collaborator 与 PRE-013 最终门禁仍未完成。

2026-10-03 tools callable cleanup gate reader：`callable_storage_prepare_02.py::run` 的 callable copy/free/destructor
显式 `clean` 证据判定已迁入 `callable_storage_prepare_cleanup.py`，使用最小 reader contract，不改变 gate state、fail-closed
布尔证据或后续阶段顺序。compileall/Ruff/coding-standard `978 modules / 0 findings`、container cleanup structure
`8 passed / 18 subtests` 通过，helper check 为 true，提交 `d6a3511e`。初次全量 gate 的 `92 passed / 3 failed / 746 subtests` 已通过
parameter orchestrator reader 修正解决，完整复核现为 `95 passed / 746 subtests`。

2026-10-03 tools gate compatibility：`callable_storage_prepare_03.py` 的证据读取现在同时识别已迁移的
`FunctionParamLoweringOrchestrator.class_param_name` 公共入口与旧兼容入口，避免 gate 依赖已迁出的私有方法名；不改变 MIR 或
fail-closed 语义。此前 3 个失败测试精准重跑为 `3 passed / 92 deselected`，compileall/Ruff/coding-standard `978/0` 和
container cleanup structure `8 passed / 18 subtests` 通过，提交 `c2105ed6`；完整 gate 随后复核为 `95 passed / 746 subtests`。

2026-10-03 TypeFlow builtin keyword signature boundary：新增 `typeflow/builtin_method_signatures.py`，由窄 typed
`BuiltinMethodSignatureHost` contract 承担 type-object、字符串、序列、字典和集合 builtin keyword signature 判定；
`engine_builtin_method_kwargs.py` 仅保留兼容入口与后续 kwargs 编排。compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`、
coding-standard strict `979 modules / 0 findings`、TypeFlow `2129 passed / 383 subtests` 通过，提交 `29674b0f`；未改变参数名/必需数量、
dispatch 顺序、ownership 或 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow builtin signature family split：`builtin_method_signatures.py` 内的字符串、序列/range、字典和集合
判定已分别提取为纯 helper，入口只保留 type-object、contains/copy 优先级与 family 顺序编排；目标 BasedPyright `0 errors / 0 warnings`、
TypeFlow `2129 passed / 383 subtests`、Ruff/compileall 通过，提交 `b0d56927`。未改变 builtin 参数契约、ownership 或 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow builtin sequence dispatch split：`BuiltinSequenceMethodPhase._infer_builtin_sequence_method` 已按 copy、
字符串和 list mutation 三个职责拆成 helper，入口通过 sentinel 保留 tuple/array/range 后续 analyzer 的接管路径；中途暴露的
非字符串 receiver sentinel 回归已修复。TypeFlow `2129 passed / 383 subtests`、目标 BasedPyright `0 errors / 17 existing warnings`、
coding-standard strict `979/0`、Ruff/compileall 通过，提交 `acec7354`。

2026-10-03 TypeFlow custom method effects boundary：新增 `builtin_method_custom_effects.py`，承接用户方法 summary 的
class/method layer 遍历、泛型特化、receiver narrowing 和 summary join；engine root 仅保留兼容入口。TypeFlow
`2129 passed / 383 subtests`、目标 BasedPyright `0 errors / 41 existing warnings`、coding-standard strict `980/0`、
Ruff/compileall 通过，提交 `1c51922d`；未改变 interface receiver、stop-iteration、summary materialization 或 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow builtin attribute surface：`MethodSurface._type_has_attr` 的静态容器、字符串、切片和 iterator 白名单已迁入
`_builtin_type_has_attr` 纯 helper，class/interface/type-object 与 primitive 动态查询保持在宿主；TypeFlow `2129 passed / 383 subtests`、
目标 BasedPyright `0 errors / 65 existing warnings`、coding-standard strict `980/0`、Ruff/compileall 通过，提交 `6ecc96f3`。

2026-10-03 TypeFlow named method effect orchestration：`BuiltinMethodEffects._apply_method_call_effects_named` 的
unknown receiver、type-object、builtin normalization 与 custom fallback 编排已迁入
`builtin_method_effect_orchestration.py`，通过窄 typed host contract 保持 receiver type join 和分支顺序；TypeFlow
`2129 passed / 383 subtests`，目标 BasedPyright `0 errors / 41 existing warnings`，coding-standard strict
`977 modules / 0 findings`，提交 `5ccb8d93`。未改变 unknown external policy、stop-iteration、ownership、TypeFlow 收敛或
HIR/MIR/LLVM ABI；custom summary 递归算法、其余 builtin 长方法、完整 composition-root collaborator 与 PRE-013 最终门禁仍未完成。

2026-10-03 TypeFlow indexed-field boundary：`SummaryEffectApplication._apply_summary_index_field_writes` 的 required/maybe
路径已迁入 `summary_index_field_writes.py`，通过最小 typed host contract 复用 container restore、materialization、
unknown-index-field、owner 更新和 maybe join；TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors / 38 existing warnings`，
coding-standard strict `973 modules / 0 findings`，提交 `2cfe5542`。未改变 delete-slot、field path、ownership、TypeFlow 收敛
或 HIR/MIR/LLVM ABI；summary/builtin 其余长方法、完整 composition-root collaborator 与 PRE-013 最终门禁仍未完成。

2026-10-03 TypeFlow builtin expected annotations：`MethodExpectedTypes` 的字符串、序列/range、字典和集合 expected-type
判定已拆为纯 helper，root 只保留 contains 优先级与 receiver-kind 编排；TypeFlow `2129 passed / 383 subtests`、目标 BasedPyright
`0 errors / 29 existing warnings`、coding-standard strict `980/0`、Ruff/compileall 通过，提交 `191021a8`。

2026-10-03 TypeFlow container constructor dispatch：`ContainerConstructors` 的 tuple 与 list/set shape 分派已迁入独立 helper，
保留 dict 路径、static entries、dynamic sized iterable、set hashability 与 ownership metadata；TypeFlow `2129 passed / 383 subtests`、
目标 BasedPyright `0 errors / 61 existing warnings`、coding-standard strict `980/0`、Ruff/compileall 通过，提交 `4a61759e`。

2026-10-03 MIR lowering session identity：`MirLoweringSession` 新增显式 `reset()`，`MirLowerer` 在 capability 校验后清空同一
session owner，不再替换 session 对象；MIR dependency structure `12 passed / 11 subtests`、MIR EH `143 passed`、目标 BasedPyright
`0 errors / 0 warnings`、coding-standard strict `980/0` 通过，提交 `4aec3871`。不改变 cleanup/EH、callable ownership 或 MIR ABI。

随后新增 `test_mir_lower_dependencies.py` 结构回归，锁定 lowerer 只创建一次 session owner；`13 passed / 11 subtests`、目标
BasedPyright `0 errors / 13 existing warnings`、Ruff 通过，提交 `92b9a91f`。

2026-10-03 HIR inference session owner structure guard：新增
`test_type_inferrer_reuses_one_session_owner_across_resets`，验证 `TypeInferrer` 跨模块 reset 时保留同一
`TypeInferenceSession`、`TypeInferenceState` 与 `TypeInferenceModuleSession`，只更新当前模块输入；结构测试 `4 passed`，
Ruff 与目标 BasedPyright `0 errors / 0 warnings` 通过，提交 `efd988be`。该证据只收敛 session ownership 增量，
不宣称完整 semantic session/feature collaborator 迁移已完成。

2026-10-04 PRE-010 external lifecycle check-state boundary：将
`external_lifecycle_prepare_07.py` 的七组模块生命周期 IR 检查初始状态迁入
`external_lifecycle_prepare_07_checks.py` 的 `ExternalLifecyclePrepare07Checks` 工厂；阶段 `run` 仅安装显式状态并继续
probe 编排，fail-closed 默认值和各场景字典隔离保持不变。新增状态工厂单元回归 `2 passed / 7 subtests`，目标模块
compileall、Ruff、BasedPyright `0 errors / 0 warnings` 通过，提交 `4e17b378`；其余 gate `run`/`validate` 长方法、
其他职责闭包与 PRE-013 最终门禁仍待完成。

随后完成该批次的重型 runtime optimization gate 复核：`95 passed / 747 subtests`（508.43s），并重新执行 compiler scope
coding-standard strict：`599 modules / 0 findings`；未发现 external lifecycle 状态拆分回归。该结果仅关闭本轮 gate 证据，
不等同于所有 tools 长方法或 PRE-013 最终全仓门禁已完成。

2026-10-04 PRE-002 static baseline refresh：排除登记的 ANTLR 生成目录后，Ruff F821/F401 通过；重新运行
`basedpyright cyc typeflow tools --outputjson` 得到 `1,053 files / 1,073 errors / 21,595 warnings`。errors 全部来自
`cyc/grammar/antlr/` 与 `cyc/grounding/primitive_types.py` 的登记生成/来源边界，手写 `cyc/`、`typeflow/`、`tools/`
均为 0 errors；warning 库存仍需后续分批处理，不以 baseline suppression 掩盖。

2026-10-04 PRE-010 TypeFlow summary delete join：将 `engine_summary_solver.py` 的 parameter delete effects 提取与
definite/maybe child delete 合并迁入 `summary_delete_join.py`；solver 仅保留显式 callback 装配与 summary iteration 顺序，
不让职责模块反向导入 composition root。TypeFlow `2129 passed / 383 subtests`、Ruff/compileall 通过，目标 BasedPyright
`0 errors`（82 existing warnings），提交 `0b4e513f`；summary return-field、递归求解及其他长方法仍待后续批次。

随后将同一 summary 职责闭包的 return-field write roots 与 definite/maybe union 迁入
`summary_return_field_writes.py`，使用只读 `SummaryWriteStateView` 传递当前快照；solver 仍只装配 callbacks 并保持
convergence 顺序。TypeFlow `2129 passed / 383 subtests`、Ruff/compileall 通过，目标 BasedPyright `0 errors`
（80 existing warnings），提交 `b9ed024e`；递归求解与其他 summary/builtin 长方法仍未完成。

随后将 nested index/field-index/contained write extraction 与 union 迁入 `summary_nested_writes.py`，通过显式
extraction/join callbacks 传递协作边界；solver 仍保留 summary convergence 顺序。TypeFlow `2129 passed / 383 subtests`、
Ruff/compileall 通过，目标 BasedPyright `0 errors`（77 existing warnings），提交 `7a059a22`；递归 solver 本体、其他
TypeFlow 长方法与 PRE-013 最终门禁仍待完成。

随后将 direct global/captured/parameter field/index write 编排迁入 `summary_direct_writes.py`；root 仅组合 direct 与
nested state，保留原 callback 与 effect join 顺序。TypeFlow `2129 passed / 383 subtests`、Ruff/compileall 通过，目标
BasedPyright `0 errors`（77 existing warnings），提交 `78ba6194`；递归 solver 本体、其他 TypeFlow 长方法与 PRE-013
最终门禁仍待完成。

随后将 convergence iteration 的 `FunctionSummary` effect-state 字段复制迁入 `summary_state_copy.py`；solver 只保留
snapshot copy 调用，字段顺序、ownership 与 convergence comparison 保持不变。TypeFlow `2129 passed / 383 subtests`、
Ruff/compileall 通过，目标 BasedPyright `0 errors`（76 existing warnings），提交 `a89c07b6`；递归 solver 本体、
其他 TypeFlow 长方法与 PRE-013 最终门禁仍待完成。

随后将 `engine_summary_solver.py` 的 direct+nested summary write-state 组装迁入 `summary_write_state.py`；solver 仅保留
阶段顺序，字段布局、summary iteration 和 convergence 语义保持不变。TypeFlow `2129 passed / 383 subtests`、
Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `8bee675f`；其他 TypeFlow summary/builtin 长方法、
composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

随后将 summary iteration 的 effect contract 校验、return-field join 与下一轮 snapshot 组装迁入
`summary_iteration.py`；solver 仅保留循环、收敛判断和状态复制，并删除不再使用的 snapshot facade 包装。
TypeFlow `2129 passed / 383 subtests`、Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `4b163db1`；
其他 TypeFlow summary/builtin 长方法、composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

随后将 summary solver 的 return/parameter metadata 初始化迁入 `summary_metadata.py`，通过显式
`SummaryReturnMetadataResolvers` callback bundle 装配 direct-return resolver；声明优先级、直接返回来源解析和
参数名布局保持不变。TypeFlow `2129 passed / 383 subtests`、Ruff/compileall 通过，目标 BasedPyright `0 errors`，
提交 `d540bc74`；其他 TypeFlow summary/builtin 长方法、composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

随后将 summary solver 的 active-summary、effect-stack、return-annotation-stack 和 CFG 分析生命周期迁入
`summary_analysis.py`，通过 `SummaryAnalysisCallbacks` 显式传递参数准备、CFG 构造和分析能力；solver 不再直接
承载该状态生命周期。TypeFlow `2129 passed / 383 subtests`、Ruff/compileall 通过，目标 BasedPyright `0 errors`，
提交 `e9bc44c9`；其他 TypeFlow summary/builtin 长方法、composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

同日对 `tools/*.py` 执行 AST 复核，未发现 300–541 行的 `run` 或 `validate` 函数/方法；相关历史长方法待办关闭。
剩余 tools gate reader/schema/lifecycle 命名与全量规范门禁仍保持未完成。

随后将 `external_function_summary_phase.py` 的外部函数 return/effect/delete/write metadata 物化迁入
`external_summary_materialization.py`；phase facade 仅保留显式 `ExternalFunctionSummaryHost` 转发，保持声明字段
顺序、外部 summary 行为和 delete propagation。目标 BasedPyright `0 errors`、Ruff/compileall 通过，TypeFlow
完整 `2129 passed / 383 subtests`，提交 `67e3ac09`。

随后将 `engine_summary_values.py` 的 summary object/contained ownership ID、local-ref、ref-target 与 param-ref 映射
迁入 `summary_return_mapping.py`；保留 materialization-site、参数名映射、lvalue 合并和 const 处理顺序。TypeFlow
`2129 passed / 383 subtests`、Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `010d0fc0`。

随后为 `summary_return_field_writes.py::SummaryWriteStateView` 的 13 个 property contract 补齐中文 Google-style
docstring，并分行唯一超长 callback 签名；全仓 coding-standard strict 复核为 `994 modules / 0 findings`。
TypeFlow summary 精准测试 `158 passed / 54 subtests`、Ruff/compileall 通过，提交 `e010bc32`。

随后将 `engine_summary_values.py` 的 field/index/index-dynamic lvalue target、owner 和静态索引映射迁入
`summary_lvalue_mapping.py`；保留对象 ID、参数名、动态索引 hashability 与 nested owner 语义。TypeFlow
`2129 passed / 383 subtests`、Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `10772833`。

随后将 `engine_summary_values.py` 的递归 `AbstractValue`、tuple 与 `list_prefix` const materialization 迁入
`summary_const_mapping.py`；宿主仅注入 summary return value callback，保持 identity/UNKNOWN_CONST 语义。TypeFlow
`2129 passed / 383 subtests`、Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `4b29a4ae`。

随后将 `summary_delete_effects.py` 的 definite parameter-field delete loop 提取为独立 helper；保持 lookup environment、
deleted-slot materialization、region deletion 与后续 index/delete phase 顺序。delete-effects 精准回归 `38 passed`、
Ruff/compileall 通过，提交 `0b51e387`。

随后将 `summary_delete_effects.py` 的 definite parameter index、field-index、index-field 与
field-index-field 四组 shape loop 分别提取为独立 helper；`apply_summary_definite_deletes` 仅保留 effect family
顺序编排，保持 unknown-index、deleted-slot、ownership 与 region deletion 语义。delete-effects 精准回归 `38 passed`、
Ruff/compileall 通过，提交 `c99446eb`；maybe delete、其余 summary/builtin 长方法、composition-root 完整迁移和
PRE-013 最终门禁仍未完成。

随后将 `summary_field_index_writes.py` 与 `summary_index_field_writes.py` 的 definite/maybe 写入循环按 shape
拆为独立 helper；入口仅保留 definite → maybe 顺序，保持删除屏蔽、unknown-index、静态事实恢复、ownership 与 join
语义。TypeFlow 完整回归 `2129 passed / 383 subtests`、精准 summary 回归 `386 passed / 64 subtests`、Ruff/compileall
通过，提交 `61017964`；其他 TypeFlow 大方法、composition-root 完整迁移和 PRE-013 最终门禁仍未完成。

随后将 `builtin_method_type_effects.py` 的 StopIteration-only sort/iterable effect 分支提取为独立 helper；通用入口
仅保留参数归一化与 mutation/readonly dispatch，保持 sort reverse/key、iterable consumption 与 stop-prefix effect 顺序。
TypeFlow 完整回归 `2129 passed / 383 subtests`、精准 method/stop/effect 回归 `398 passed / 63 subtests`、Ruff/compileall
通过，提交 `c9c52b0c`；其他 TypeFlow 大方法、composition-root 完整迁移和 PRE-013 最终门禁仍未完成。

随后将 `engine_static_membership.py` 的 tuple/list/set、dict view 与 iterator membership 按 family 拆为独立 helper；
入口仅保留 unknown-const guard 和 family dispatch，保持静态事实、dynamic marker、prefix 与 overlap 判定顺序。
TypeFlow 完整回归 `2129 passed / 383 subtests`、精准 membership 回归 `168 passed / 13 subtests`、Ruff/compileall 通过，
提交 `fd8f1d9a`；其他 TypeFlow 大方法、composition-root 完整迁移和 PRE-013 最终门禁仍未完成。

随后将 `engine_method_surface.py::_builtin_type_has_attr` 的内建属性白名单按 sequence、mapping/set 与 string family
拆为独立 helper；组合入口仅合并 family 结果，保持属性白名单语义。TypeFlow 完整回归 `2129 passed / 383 subtests`、
精准 method/attr/surface 回归 `169 passed / 53 subtests`、Ruff/compileall 通过，提交 `3c0db63e`；其他 TypeFlow 大方法、
composition-root 完整迁移和 PRE-013 最终门禁仍未完成。

随后将 `builtin_method_effect_orchestration.py` 的 receiver-specific builtin/custom effect 合并循环迁入独立 dispatch
helper；入口仅保留无 kwargs、unknown receiver、type-object 和 normalized builtin fallback 顺序。TypeFlow 完整回归
`2129 passed / 383 subtests`、精准 method/effect/custom 回归 `345 passed / 63 subtests`、Ruff/compileall 通过，提交
`de9cef2e`；其他 TypeFlow 大方法、composition-root 完整迁移和 PRE-013 最终门禁仍未完成。

随后将 `engine_lazy_iterator_effects.py` 的 normal next 与 StopIteration-only next effect 分为独立 helper；入口仅按模式
选择路径，保持 pending/current/stop group、branch join 和 exhausted-prefix 语义。TypeFlow 完整回归 `2129 passed / 383 subtests`、
精准 lazy/iterator/stop_iteration 回归 `232 passed / 24 subtests`、Ruff/compileall 通过，提交 `eee77e79`；其他 TypeFlow 大方法、
composition-root 完整迁移和 PRE-013 最终门禁仍未完成。

随后将 `engine_field_assignment.py` 的 slice 与 tuple static index fact 更新迁入独立 helper；`_update_static_index_fact`
仅保留 slice → tuple → list/prefix → dict 的 family 顺序，保持 out-of-range、prefix tail 与 unknown value 语义。TypeFlow
完整回归 `2129 passed / 383 subtests`、精准 assign/index/slice 回归 `341 passed / 16 subtests`、Ruff/compileall 通过，
提交 `7f250b59`；其他 TypeFlow 大方法、composition-root 完整迁移和 PRE-013 最终门禁仍未完成。

随后为 `compiler_gate_evidence.py` 增加统一 `GateEvidence` TypedDict，明确阶段 evidence 的 guard、matrix、missing/
uncategorized 与 completion 字段；不改变 gate JSON、schema 或 fail-closed 判定。Ruff/compileall 通过，gate evidence 精准
回归 `10 passed / 30 subtests`，提交 `dde25712`；tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和
PRE-013 最终门禁仍未完成。

随后收口 `compiler_gate_evidence.py` 的 TypedDict 动态 unknown 传播，补齐 checks/category/nested summary 的显式类型收窄；
目标 BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 与 gate evidence `10 passed / 30 subtests` 通过，提交
`e464c89c`。tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。

随后收口 `compiler_gate_combine.py` 的 Fibonacci extra IR guard、completion reason 与 runtime type check 类型诊断；目标
BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 与 gate dependency structure 精准测试 `1 passed / 19 subtests`
通过，提交 `70933f32`。tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。

随后将 `compiler_gate_blockers.py` 的 stage evidence 协作边界收窄为 `Mapping[str, object]`，补齐 blocker detail、completion
blocker 列表与 evidence matrix 的显式类型；目标 BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 与 gate dependency
structure `1 passed / 19 subtests` 通过，提交 `2013c6c1`。tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和
PRE-013 最终门禁仍未完成。

随后为 `compiler_gate_schema_runtime.py` 增加动态 schema validator Protocol，收窄 Fibonacci timing/IR guard、O0 inline body、
summary ratio 与 command runner 的 JSON object 边界；目标 BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 与 schema
精准回归 `8 passed / 654 subtests` 通过，提交 `56d3422f`。tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和
PRE-013 最终门禁仍未完成。

随后收口 `compiler_gate_schema/external_lifecycle_01..04.py` 与 `external_lifecycle_final.py` 的 nested summary、checks、errors
与 dynamic IR payload 类型；五个 validator 均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 与 schema 精准回归
`8 passed / 654 subtests` 通过，提交 `b5a19dd6`。tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013
最终门禁仍未完成。

随后重跑 `basedpyright cyc typeflow tools --outputjson`：`1,064 files / 1,073 errors / 21,583 warnings`；排除登记的
ANTLR 与 primitive registry 来源边界后，手写 `cyc/`、`typeflow/`、`tools/` 为 `0 errors / 16,928 warnings`。
coding-standard strict 同期为 `994 modules / 0 findings`；warnings 仍作为后续类型边界库存，未将其误报为全量 `0/0`。

随后收口 `compiler_gate_schema/destructor_policy.py` 的 checks、各类 IR object、动态嵌套检查与 errors 数组类型；目标
BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 与 schema 精准回归 `12 passed / 665 subtests` 通过，提交 `f1ecebd7`。
未改变 gate schema、fail-closed 证据或 HIR/MIR/LLVM ABI、zero-cost EH、LLJIT/native IR 边界；tools 其他动态 payload、
reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。

随后收口 `compiler_gate_schema/fibonacci.py` 的 timing、ratio、IR guard、extra optimization guard 与 native guard payload 类型；
目标 BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 通过；Fibonacci schema/组合精准测试 `4 passed / 11 subtests`，
命令构造测试 `1 passed`，提交 `2ef717be`。未改变 gate schema、fail-closed 证据或 HIR/MIR/LLVM ABI、zero-cost EH、LLJIT/native
IR 边界；其他 tools 动态 payload、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。

随后收口 `compiler_gate_schema/primitive_support.py` 的 registry、lookup、MIR/O0、optimized residual、conversion 与 fallback
payload 类型；目标 BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 通过；primitive-support 精准回归 `2 passed / 3 subtests`，
提交 `673b602b`。未改变 gate schema、fail-closed 证据或 HIR/MIR/LLVM ABI、zero-cost EH、LLJIT/native IR 边界；其他 tools 动态
payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。

随后收口 `compiler_gate_schema/exception_abi.py` 的 legacy inventory、boundary policy、payload escape 与 Cy-source totals
payload 类型；目标 BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 通过，相关 gate/schema 行为测试 `2 passed`，提交
`84cea3fb`。未改变 exception ABI、zero-cost EH、fail-closed 证据或 HIR/MIR/LLVM、LLJIT/native IR 边界；tools reader/schema
命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。

随后重扫 `tools/compiler_gate_schema/*.py` 的 11 个手写 validator，全部达到 BasedPyright `0 errors / 0 warnings`；该证据仅覆盖
schema validator 子树，tools 其余动态 payload/reader 边界、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。

随后收口 `json_contracts.py`、`codegen_ir_helpers.py` 与 `cy_lljit_migration_inventory.py` 的低风险类型边界；三者均达到
BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，LLJIT migration 相关精准回归 `2 passed`，提交 `0c2ce596`。llvmlite
外部 stub 仅保留局部、带原因的 pyright 边界注释；未改变 native/LLJIT ABI 或 provider 行为。

随后收口 `cy_lljit_producer_plan.py`、`cy_lljit_status_blockers.py`、`typeflow_report_core.py`、`compiler_gate_primitives.py` 与
`cy_lljit_status.py` 的列表/映射构造、subprocess JSON、字符串拼接和返回值边界；五个模块均达到 BasedPyright `0 errors / 0 warnings`，
Ruff/compileall 通过，LLJIT blocker 精准回归 `1 passed`，提交 `b728c31a`。未改变语法、MIR/LLVM、native/LLJIT ABI 或 provider 行为。

随后收口 `exception_abi_cy_audit.py` 的摘要行列表与格式化边界，以及 `compiler_runtime_optimization_gate.py` 的动态 gate step
Protocol、兼容测试 seam 和调用返回值；两者均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，异常审计 batch summary
精准回归 `4 passed`，提交 `4ec972fa`。未改变 exception ABI、zero-cost EH、gate fail-closed 证据或 native/LLJIT 行为。

随后收口 `typeflow_report_embedded.py` 的 AST visitor override、类状态字段与文件写入返回值；目标 BasedPyright 达到 `0 errors / 0 warnings`，
Ruff/compileall 通过，提交 `0d2e0dec`。未改变 TypeFlow report 的提取语义、HIR/MIR/LLVM ABI 或 LLJIT/native IR 边界。

随后收口 `cy_lljit_audit_cli.py` 的 argparse Action、JSON 文件写入与多段诊断字符串返回值；目标 BasedPyright 达到
`0 errors / 0 warnings`，Ruff/compileall 通过，CLI 精准回归 `3 passed`，提交 `90ba91a6`。未改变 LLJIT audit gate、provider、
native ABI 或 producer migration 判定。

随后为 `compiler_gate_cli.py` 建立 argparse Namespace 与延迟 `run_gate` Protocol，收口 JSON payload、CLI 输出和路径写入边界；
目标 BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 通过，提交 `e3a41a14`。未改变 gate 运行顺序、schema、fail-closed
证据或 compiler/runtime ABI。

随后为 `compiler_gate_primitive_support.py` 建立 LLJIT runtime capability Protocol，收口探针 summary 与生成器返回值；目标
BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 通过，primitive-support 精准回归 `2 passed / 3 subtests`，提交
`0066dfe1`。未改变 primitive registry、LLJIT provider、gate schema 或 compiler/runtime ABI。

随后收口 `external_lifecycle_prepare_01.py` 的 root/source 边界与 `exception_abi_audit_summary.py` 的 summary mapping/格式化列表；
两个模块均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，异常审计 summary/format 精准回归 `14 passed`，提交
`5bdc2f93`。未改变 external lifecycle gate、exception ABI、zero-cost EH 或 compiler/runtime ABI。

随后收口 `compiler_gate_schema/callable_storage_abi.py` 的 checks、representative shapes、递归子访问器违例与 errors
数组类型；目标 BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 与 schema 精准回归 `11 passed / 656 subtests`
通过，提交 `ae63592a`。未改变 gate schema、fail-closed 证据或 HIR/MIR/LLVM ABI、zero-cost EH、LLJIT/native IR 边界；
tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。
2026-10-04 PRE-002 tools callable-storage prepare state typing：为 `compiler_gate_steps/callable_storage_prepare_04.py` 建立局部
`_CallableStoragePrepareState` Protocol，将源码 reader、递归 callable-storage metadata 和 evidence 容器从动态 `SimpleNamespace`
使用收窄为显式 contract；不改变 gate 扫描和 fail-closed 判定。BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，
callable-storage 结构精准回归 `2 passed / 93 deselected`，提交 `ee8526df`。
2026-10-04 PRE-002 tools callable-storage probe state typing：为 `callable_storage_prepare_07.py` 与 `callable_storage_workspace_09.py`
建立局部 Protocol，收窄编译/链接/JIT 回调、临时目录、错误列表和 IR evidence 映射；不改变 gate 探针或 fail-closed 判定。
BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `e06992e7`。
2026-10-04 PRE-002 tools callable-storage workspace state typing：为 `callable_storage_workspace_01.py` 建立局部 Protocol，收窄
type-object callable probe 的临时路径、回调、错误列表和 IR evidence 映射；BasedPyright `0 errors / 0 warnings`，Ruff/compileall
通过，精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `1b41c754`。
2026-10-04 PRE-002 tools callable-storage workspace probe typing：为 `callable_storage_workspace_02.py`、`03.py`、`04.py`、`06.py`、
`07.py`、`08.py` 建立局部 Protocol，收窄 callable/vref/variant probe 的回调、临时目录、错误列表和 IR evidence 映射；六个模块
均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 与精准回归 `1 passed / 94 deselected / 29 subtests` 通过，提交
`5a8d0c89`。
2026-10-04 PRE-002 tools callable-storage vref workspace typing：为 `callable_storage_workspace_05.py` 建立局部 Protocol，收窄
vref callable/tuple/array probe 的执行回调、临时目录、错误列表和 IR evidence 映射；BasedPyright `0 errors / 0 warnings`，
Ruff/compileall 通过，精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `4315d4f2`。
2026-10-04 PRE-002 tools Fibonacci benchmark CLI typing：为 `compare_fibonacci_perf.py` 建立 argparse Namespace Protocol，并收窄
benchmark summary、subprocess 返回值和 JSON 写入；不改变性能、IR/native guard 或 CLI 契约。BasedPyright `0 errors / 0 warnings`，
Ruff/compileall 通过，相关测试 `30 passed / 3 subtests`，提交 `af901a4f`。
2026-10-04 PRE-002 tools callable-storage prepare checks typing：为 `callable_storage_prepare_03.py` 建立局部 Protocol，收窄源码
reader、resolved-type fallback、variant-family evidence 与 clean-context scanner；BasedPyright `0 errors / 0 warnings`，Ruff/compileall
通过，精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `13f5dfc9`。
2026-10-04 PRE-002 tools callable-storage probe evidence typing：为 `callable_storage_prepare_06.py` 建立局部 Protocol，收窄
callable/vref/variant probe 回调、JIT 边界和 IR evidence 映射；BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，
精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `9edff513`。
2026-10-04 PRE-002 tools destructor policy workspace typing：为 `destructor_policy_workspace_08.py` 建立局部 Protocol，收窄临时源文件、
cleanup/active-unwind IR 和检查映射边界；BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，精准回归 `1 passed / 94 deselected /
8 subtests`，提交 `7cf83cbe`。
2026-10-04 PRE-002 tools destructor policy workspace probes typing：为 `destructor_policy_workspace_04.py` 建立局部 Protocol，收窄
本地构造器/嵌套 helper/字段 alias 探针的源文件路径、IR checks 和错误传播；BasedPyright `0 errors / 0 warnings`，Ruff/compileall
通过，精准回归 `1 passed / 94 deselected / 8 subtests`，提交 `9437631f`。
2026-10-04 PRE-002 tools callable-storage evidence typing：为 `callable_storage_verify_11.py` 建立 recursive ABI evidence 类型别名
与 state Protocol，收窄边界结果和稳定 hash 检查；BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，精准回归 `1 passed /
94 deselected / 29 subtests`，提交 `c41e5a5b`。
2026-10-04 PRE-002 tools external lifecycle probe typing：为 `external_lifecycle_prepare_08.py` 建立局部 Protocol，收窄生命周期源码、
编译回调、IR reader 和 evidence helper；BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，依赖结构精准回归 `1 passed /
19 subtests`，提交 `d2746d70`。
2026-10-04 PRE-002 tools destructor self/field probe typing：为 `destructor_policy_workspace_03.py` 建立局部 Protocol，收窄 self/ref/
cref/field/local-constructor destructor 探针的路径、IR checks 和错误传播；BasedPyright `0 errors / 0 warnings`，Ruff/compileall
通过，精准回归 `1 passed / 94 deselected / 8 subtests`，提交 `7c24125f`。
2026-10-04 PRE-002 tools destructor alias workspace typing：为 `destructor_policy_workspace_05.py` 与 `workspace_06.py` 建立局部
Protocol，收窄字段 alias、constructor、receiver shadowing 和 nested-helper 探针状态；两个模块均达到 BasedPyright `0 errors /
0 warnings`，Ruff/compileall 与精准回归 `1 passed / 94 deselected / 8 subtests` 通过，提交 `1ec633a8`。
2026-10-04 PRE-002 tools destructor hidden-boundary typing：为 `destructor_policy_workspace_07.py` 建立局部 Protocol，收窄 hidden boundary
探针路径、错误传播和 fail-closed checks；BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，精准回归 `1 passed / 94 deselected /
8 subtests`，提交 `1f29a611`。
2026-10-04 PRE-002 tools destructor source probe typing：为 `destructor_policy_workspace_01.py` 建立局部 Protocol，收窄直接 raise、user
exception、helper/staticmethod 和 nested probe 的路径、IR checks 与错误传播；BasedPyright `0 errors / 0 warnings`，Ruff/compileall
通过，精准回归 `1 passed / 94 deselected / 8 subtests`，提交 `9fd7b77d`。
2026-10-04 PRE-002 tools destructor self alias probe typing：为 `destructor_policy_workspace_02.py` 建立局部 Protocol，收窄 self/ref/cref/
branch-local/nested probe 的路径、IR checks 和错误传播；BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，精准回归
`1 passed / 94 deselected / 8 subtests`，提交 `ce4eefe3`。
2026-10-04 PRE-002 tools destructor policy summary typing：为 `destructor_policy_finish.py` 建立汇总 state Protocol，收窄全部 IR evidence
映射和 fail-closed 结果；BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，相关回归 `4 passed / 91 deselected / 11 subtests`，
提交 `40ec070c`。
2026-10-04 PRE-002 tools callable-storage union probe typing：为 `callable_storage_verify_08.py` 建立显式 ABI、LLVM helper、codegen
与 gate state contract，收窄 union extraction、cleanup、lifecycle 和 MIR matcher 的动态状态；验证 BasedPyright `0 errors / 0 warnings`、
Ruff/compileall 与 callable-storage 精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `d1eba51f`。该变更只收窄 gate probe
边界，不改变 grammar、HIR/MIR/LLVM、payload ownership、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow report summary typing：为 `tools/typeflow_report_summary.py` 的 JSON report 计数、嵌套 enforcement/validation
映射补齐显式 `cast` 与整数读取边界，移除未使用的旧文本 helper；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与 TypeFlow
summary 精准回归 `14 passed / 154 deselected`，提交 `678e4d5e`。该变更只收窄 report contract，不改变 TypeFlow/HIR/MIR/LLVM、
zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow relation/adapter override batch：为 `reporting_type_relation.py`、`cy_hir_adapter_part_03.py` 与
`cy_hir_adapter_part_10.py` 补齐类字段类型和真实 override 标注；验证三个模块 BasedPyright `0 errors / 0 warnings`、Ruff/compileall
与 adapter 精准回归 `37 passed`，提交 `52f33012`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary write extraction：收窄 `typeflow/engine_summary_writes.py` 的 protected host contract、field-path tuple
与未使用 key 边界；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与相关 TypeFlow 测试 `208 passed / 54 subtests`，提交
`8d003258`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow StopIteration boundary：明确 `typeflow/engine_stop_iteration_detection.py` 扫描器跨 host contract 的
protected callback 边界；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与相关测试 `132 passed / 5 subtests`，提交
`a5311119`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary effect host boundary：明确 `typeflow/engine_summary_effects.py` 的 summary effect/index/field
写入 protected host callback contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与相关测试 `291 passed / 10 subtests`，
提交 `0195379e`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary orchestration boundary：为 `typeflow/summary_effect_orchestration.py` 的 contained/return
field-write callback 补齐明确的跨职责访问边界；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 通过，提交 `5d88aadd`。
该变更只记录既有 collaborator contract，不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary low-warning batch：收口 `summary_nested_writes.py`、`summary_analysis.py`、`differential.py`、
`summary_effect_binding_phase.py` 与 `summary_const_mapping.py` 的类型/私有边界；验证五个模块 BasedPyright `0 errors / 0 warnings`、
Ruff/compileall 与相关 TypeFlow 测试 `624 passed / 86 subtests`，提交 `2e7e7e77`。该变更不改变 TypeFlow/HIR/MIR/LLVM、
zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage summary typing：为 `callable_storage_verify_09.py` 建立显式 state Protocol，收窄递归 ABI、
生命周期、source guard 与 raw-check summary 映射；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与 callable-storage 精准
回归 `1 passed / 94 deselected / 29 subtests`，提交 `ef1e7929`。该变更只收窄 gate summary 边界，不改变 grammar、HIR/MIR/LLVM、
payload ownership、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage continuation typing：为 `callable_storage_verify_10.py` 建立显式 state Protocol，收窄递归
child accessor、MIR/codegen metadata、type-object/vref/variant IR evidence 与 capture ABI 映射；验证 BasedPyright `0 errors / 0 warnings`、
Ruff/compileall 与 callable-storage 精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `6e22b563`。该变更只收窄 gate summary
边界，不改变 grammar、HIR/MIR/LLVM、payload ownership、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow fixture mapping boundary：为 `typeflow/fixture_runner.py` 的字符串/可选字符串 JSON mapping 建立显式
`dict[str, object]` 边界并移除未使用 helper；验证 BasedPyright、Ruff、compileall 与 `tests/unit/test_typeflow_fixtures.py`
`14 passed / 204 subtests`，提交 `ed6fb2a5`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow fixture constant tuple boundary：为 `typeflow/fixture_state.py` 的常量 tuple 分支建立显式
`tuple[object, ...]` 边界，消除未知元素类型传播；验证 BasedPyright、Ruff、compileall 与 fixture 回归 `14 passed / 204 subtests`，
提交 `af504267`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow builtin keyword host boundary：为 `typeflow/engine_call_kwargs.py` 收窄 dict/zip/sorted/print/min-max
keyword collaborator 访问，并将 5 处隐式字符串拼接改为显式拼接；验证 BasedPyright、Ruff、compileall 与 TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `7f51192a`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow builtin effect collaborator boundary：为 `typeflow/engine_builtin_method_effects.py` 显式绑定 mutation、
sort、container-fact、parameter-mutation 和 dict-pair 协作者，收窄受保护 host contract 访问；验证 BasedPyright、Ruff、compileall 与
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `1297b4b4`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow incremental replay boundary：为 `typeflow/incremental_session.py` 收窄 summary replay、generic specialization、
parameter signature 和 AST literal-eval 边界，并明确无返回值调用结果；验证 BasedPyright、Ruff、compileall 与增量回归 `21 passed`，
提交 `01a9773e`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary index host boundary：将 `typeflow/summary_index_writes.py` 的 6 处跨模块 pyright 忽略收敛到
实际属性访问行，保留 summary materialization、unknown-index 和 static-fact 更新的唯一 owner；验证 BasedPyright、Ruff、compileall 与
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `985f42d1`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 HIR adapter part one contract：为 `cy_hir_adapter_part_01.py` 补齐 module/import/class/protocol 分派的 8 个
`@override`，并将 HIR module body list 收窄为 `list[object]`；验证 BasedPyright、Ruff、compileall 与 HIR adapter 回归 `168 passed`，
提交 `1d60879d`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 HIR adapter part eight contract：为 `cy_hir_adapter_part_08.py` 补齐表达式/类型/赋值/控制流适配的 16 个
`@override`，保持 HIR 节点分派、引用种类、构造器和异常表达式映射；验证 BasedPyright、Ruff、compileall 与 HIR adapter 回归
`168 passed`，提交 `a4b037da`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 HIR adapter part two contract：为 `cy_hir_adapter_part_02.py` 补齐 function/class contract 的 8 个 `@override`，
并显式类型化 fields、methods、known_fields 容器，移除永不为真的 associated-type `None` 比较；验证 BasedPyright、Ruff、compileall 与
HIR adapter 回归 `168 passed`，提交 `26dead18`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 HIR adapter part nine contract：为 `cy_hir_adapter_part_09.py` 补齐 call/name/reference/alias/type-resolution
contract 的 20 个 `@override`，并明确 alias-scope stack pop 的无返回值调用；验证 BasedPyright、Ruff、compileall 与 HIR adapter 回归
`168 passed`，提交 `244623a3`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow expected-pattern collaborator boundary：为 `engine_expected_patterns.py` 显式绑定 annotation、type-object、
pattern subject 和 vref validation 协作者；验证 BasedPyright、Ruff、compileall 与 pattern 精准回归 `78 passed / 11 subtests`，提交
`5a5dacd7`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary lvalue mapping：为 `summary_lvalue_mapping.py` 的递归 owner/index-dynamic tuple 建立显式
`tuple[object, ...]` 边界，并明确 hash 与 lvalue-set 读取的返回值；验证 BasedPyright、Ruff、compileall 与 TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `a9784cc2`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary field-index collaborator boundary：为 `summary_field_index_writes.py` 的 definite/maybe 写入路径
显式绑定 field-path lookup、summary materialization、index fact 和 static-fact 协作者；验证 BasedPyright、Ruff、compileall 与 TypeFlow/fixture
回归 `2143 passed / 587 subtests`，提交 `741df791`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary index-field collaborator boundary：为 `summary_index_field_writes.py` 的 definite/maybe 写入路径
显式绑定 container restore、summary materialization、index fact 和 field-path assign/lookup 协作者；验证 BasedPyright、Ruff、compileall 与
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `41b80ce5`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow sequence method collaborator boundary：为 `builtin_sequence_method_phase.py` 的 copy、string 和 list mutation
helper 显式绑定 host collaborators，并将 3 处错误文案改为显式拼接；验证 BasedPyright、Ruff、compileall 与 sequence 精准回归
`414 passed / 47 subtests`，提交 `4dd43ca3`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow callable/index collaborator boundary：为 `engine_callable_and_index.py` 的 cref autobind、generic binding、type-key
substitution 与 slice/index access 显式绑定 host collaborators；验证 BasedPyright、Ruff、compileall 与 callable/index 精准回归
`457 passed / 229 subtests`，提交 `3073ac50`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary value collaborator boundary：为 `engine_summary_values.py` 显式绑定 static container/index、field-path、
summary param-ref/return/const 协作者；验证 BasedPyright、Ruff、compileall 与 TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交
`c13b4fa9`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow type-object method collaborator boundary：为 `engine_type_object_method_values.py` 显式绑定 type-object dispatch、
method lookup/specialization 和 static-summary 协作者，并将错误文案拼接显式化；验证 BasedPyright、Ruff、compileall 与 type-object 精准回归
`81 passed`，提交 `5bd11e15`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow external summary collaborator boundary：为 `external_summary_materialization.py` 显式绑定外部 return、param write、
field/index write、return-field 和 global metadata 转换器；验证 BasedPyright、Ruff、compileall 与 external summary 精准回归 `54 passed`，提交
`1e8013dc`。该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 HIR adapter part seven boundary：为 `cy_hir_adapter_part_07.py` 收窄 return/global metadata mapping，绑定语句、match、
alias-scope 协作者并明确 scope pop 返回值；验证 BasedPyright、Ruff、compileall 与 HIR adapter 回归 `168 passed`，提交 `a6b0fbf0`。
该变更不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow sequence mutation collaborator boundary：将 `engine_sequence_mutation.py` 的静态 list/prefix 读取、切片边界、
container-fact 替换、类型重叠、排序 callback 和 search result 协作者收敛为显式局部 host contract；移除已知为真的 `isinstance` 判断并明确消费
list `pop` 返回值。目标 BasedPyright、Ruff、compileall 均通过，序列/切片/搜索精准回归 `242 passed / 26 subtests`，提交 `4caecd7a`。
不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow builtin-method facts collaborator boundary：将 `engine_builtin_method_facts.py` 的 list/set/dict 静态事实更新、
prefix/ownership 和 container replacement 协作者显式绑定，移除 155 个 protected/杂项 warnings。目标 BasedPyright、Ruff、compileall 均通过，
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `859ac683`；当前 TypeFlow 快照为 `7 errors / 6,747 warnings`。
不改变静态事实更新顺序、容器 ownership、TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow StopIteration carrier collaborator boundary：将 `engine_stop_iteration_carriers.py` 的 carrier/condition/assignment、
len/next 和 summary-effect 协作者显式绑定，移除 116 个 protected/unused-result warnings。目标 BasedPyright、Ruff、compileall 均通过，
StopIteration 精准回归 `132 passed / 5 subtests`，提交 `f69e1220`；当前 TypeFlow 快照为 `7 errors / 6,631 warnings`。
不改变 StopIteration 风险判定、prefix effect、summary materialization、TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow reference-value collaborator boundary：将 `engine_reference_values.py` 的 ref/vref/deref、lvalue/addressability 和
field/index value 协作者显式绑定，移除 67 个 protected/unused-result warnings。目标 BasedPyright、Ruff、compileall 均通过，ref/vref/deref 精准回归
`421 passed / 10 subtests`，提交 `f338b85a`；当前 TypeFlow 快照为 `7 errors / 6,564 warnings`。
不改变引用所有权、borrow/lvalue target、deref 释放检查、vref 接口兼容性、TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow assignability collaborator boundary：将 `engine_type_assignability.py` 的 class/interface identity、callable variance、generic
binding 和 target expansion 协作者显式绑定，移除 85 个 protected/implicit-concat warnings。目标 BasedPyright、Ruff、compileall 均通过，
assignability/callable 精准回归 `163 passed / 229 subtests`，提交 `a584ec1e`；当前 TypeFlow 快照为 `7 errors / 6,479 warnings`。
不改变类型可赋值、接口约束、callable effect、generic variance、TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-004 TypeInferrer semantic session ownership：新增 `TypeInferenceSemanticSession`，统一拥有 `TypeInferenceSession`、模块编排器与声明
编排器；`TypeInferrer` 保留 `_session`、编排器属性和唯一 `infer/_infer_decl` 兼容入口。HIR BasedPyright、Ruff、compileall 通过，结构/HIR 回归
`21 passed / 26 subtests`，提交 `a71f1a8f`；未改变声明顺序、类型别名解析、推断行为、MIR/LLVM ABI、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow lazy iterator consumption collaborator boundary：将 `engine_lazy_iterator_consumption.py` 的 lazy-iterator batch/source/callback、
membership、builtin iterable consumption 和 stop-iteration 协作者显式绑定；目标 BasedPyright、Ruff、compileall 均通过，TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `d0b10ad0`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 当前收口快照：待办独立条目 `208 / 218`（约 `95.4%`）；TypeFlow 全量 BasedPyright 为 `7 errors / 6,940 warnings / 0 notes`。
本快照不将已登记生成/边界 errors 或 warnings 误报为完成；三大 composition root 完整迁移、特殊长函数/大模块拆分和最终 PRE-013 ABI/LLJIT/native 门禁仍待完成。
2026-10-04 PRE-002 TypeFlow value coercion collaborator boundary：将 `engine_value_coercion.py` 的 annotation/type assignability、type-object witness、
callable storage、numeric primitive 和 ref/container coercion 协作者显式绑定；目标 BasedPyright、Ruff、compileall 均通过，TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `0279fae9`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow iterable builtins collaborator boundary：将 `engine_iterable_builtins.py` 的 iterable source、expected container/callable annotations、
keyword aliases、bool reduction 和 call-layout 协作者显式绑定；目标 BasedPyright、Ruff、compileall 均通过，TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `e4c25735`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow callable literals collaborator boundary：将 `engine_callable_literals.py` 的 lambda/local-function site registry、capture analysis、
callable expected annotations、ownership 和 callable storage 协作者显式绑定；目标 BasedPyright、Ruff、compileall 均通过，TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `ef90fe23`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow invoke analysis collaborator boundary：将 `engine_invoke.py` 的 invoke 参数推导、kwargs unpack、type-object/callable dispatch、
lambda storage、expected annotations 和 generic substitution 协作者显式绑定，并清理非 callable 诊断拼接。目标 BasedPyright、Ruff、compileall 均通过，
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `f1053e4f`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow container helpers collaborator boundary：将 `engine_container_helpers.py` 的 dict update、iterable/static pair、ownership、
lambda/callable compatibility、generic binding 和 declared-storage coercion 协作者显式绑定；目标 BasedPyright、Ruff、compileall 均通过，
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `11ec8fae`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow static membership effects collaborator boundary：将 `engine_static_membership_effects.py` 的 lazy-iterator batch、
membership consumption、static truth、prefix replacement 和 ownership 协作者显式绑定；目标 BasedPyright、Ruff、compileall 均通过，
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `2b5ab971`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow method expected-types collaborator boundary：将 `engine_method_expected_types.py` 的容器元素、dict source、call layout、
method dispatch 和 expected annotation 协作者显式绑定；目标 BasedPyright、Ruff、compileall 均通过，TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `fbcd459f`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow conditional boolops collaborator boundary：将 `engine_conditional_boolops.py` 的 conditional/short-circuit refinement、
statement inference 和 dynamic `**kwargs` 协作者显式绑定，为 dict literal tuple 建立 `object` 边界并清理隐式字符串拼接。目标 BasedPyright、
Ruff、compileall 均通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `ef6109c8`。
不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow call completion collaborator boundary：将 `engine_call_completion.py` 的 variadic/default/dynamic-kwargs completion、
tuple/dict materialization、ownership metadata 和 annotation narrowing 协作者显式绑定，并清理默认参数诊断的隐式字符串拼接。目标
BasedPyright、Ruff、compileall 均通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `3bbaca97`。
不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow custom method effects collaborator boundary：将 `builtin_method_custom_effects.py` 的 method dispatch、call completion、
specialization、summary solve/apply 和 stop-iteration 协作者收敛为显式局部 host contract，并明确消费两个 summary solver 返回值。目标
BasedPyright、Ruff、compileall 均通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `7b25479d`。
不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow field-value collaborator boundary：将 `engine_field_values.py` 的 module namespace、field/contained-field lookup、
storage/type annotation 和 method-call 协作者显式绑定，移除 38 个 protected-host warnings。目标 BasedPyright、Ruff、compileall 均通过，
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `fbd13bf8`；当前 TypeFlow 快照为 `7 errors / 6,902 warnings`。
不改变字段删除/释放检查、method dispatch、payload ownership、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow StopIteration prefix collaborator boundary：为 `engine_stop_iteration_prefix.py` 的递归 dispatch、call/method/invoke/
constructor、condition/operator、index 和 subexpression 分支显式绑定 host collaborators，移除 113 个 protected-use warnings；目标 BasedPyright、Ruff、
compileall 通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交 `fd63fc70`；当前 TypeFlow 快照为 `7 errors / 6,366 warnings`。
不改变递归环境传播、StopIteration prefix effect、zero-cost EH、HIR/MIR/LLVM 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow StopIteration calls collaborator boundary：为 `engine_stop_iteration_calls.py` 的 builtin/operator、iterable consumption、iterator
protocol、method summary 和 lazy iterator effect 分支显式绑定 host collaborators，移除 83 个 protected/unused-result warnings；目标 BasedPyright、Ruff、
compileall 通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交 `f5808d52`；当前 TypeFlow 快照为 `7 errors / 6,283 warnings`。
不改变 StopIteration 风险判定、iterator cleanup、summary materialization、zero-cost EH、HIR/MIR/LLVM 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow expression StopIteration collaborator boundary：为 `engine_expression_stop_iteration.py` 的 type-object、conditional/boolop、
membership、operator、pattern 和 assignment prefix 分支显式绑定 host collaborators，移除 93 个 protected-use warnings；目标 BasedPyright、Ruff、compileall
通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交 `f749d97c`；当前 TypeFlow 快照为 `7 errors / 6,190 warnings`。
不改变 StopIteration 风险判定、assignment prefix effect、zero-cost EH、HIR/MIR/LLVM 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow iterator values collaborator boundary：为 `engine_iterator_values.py` 的 enumerate/zip 静态物化、lazy iterator effect、prefix
child facts 和 const tuple 解析显式绑定 host collaborators，移除 87 个 protected/unknown-type warnings；目标 BasedPyright、Ruff、compileall 通过，
iterator/zip/enumerate 精准回归 `477 passed / 50 subtests`，提交 `b7dd171d`；当前 TypeFlow 快照为 `7 errors / 6,103 warnings`。
不改变 iterator materialization、lazy effect、payload ownership、zero-cost EH、HIR/MIR/LLVM 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow bool-reduction collaborator boundary：为 `engine_bool_reduction_effects.py` 的 static/lazy iterator cursor、prefix stop、bool-like
effect 和 pending-group 处理显式绑定 host collaborators，移除 41 个 protected-use warnings；目标 BasedPyright、Ruff、compileall 通过，bool/lazy-iterator
精准回归 `90 passed / 10 subtests`，提交 `ec32c78a`；当前 TypeFlow 快照为 `7 errors / 6,062 warnings`。
不改变 iterator cursor、bool reduction、StopIteration effect、zero-cost EH、HIR/MIR/LLVM 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow condition-effects collaborator boundary：为 `engine_condition_effects.py` 的 condition refinement、truthiness、bool/iterable effect、
isinstance reflection 和 equality refinement 分支显式绑定 host collaborators，移除 41 个 protected-use warnings；目标 BasedPyright、Ruff、compileall 通过，
condition/isinstance/equality 精准回归 `82 passed / 4 subtests`，提交 `faa6fae4`；当前 TypeFlow 快照为 `7 errors / 6,021 warnings`。
不改变 condition refinement、truthiness、StopIteration effect、zero-cost EH、HIR/MIR/LLVM 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow ref/iterator values collaborator boundary：为 `engine_ref_and_iterator_values.py` 的 deref/cref/vref、iterable element、iterator
protocol 和 next value 分支显式绑定 host collaborators，移除 41 个 protected/implicit-concat warnings；目标 BasedPyright、Ruff、compileall 通过，
ref/iterator 精准回归 `519 passed / 29 subtests`，提交 `80200a29`；当前 TypeFlow 快照为 `7 errors / 5,980 warnings`。
不改变引用读取、iterator protocol、payload ownership、zero-cost EH、HIR/MIR/LLVM 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow static operators collaborator boundary：为 `engine_static_operators.py` 的 membership、unary overload、tuple/equality ordering
和静态数值常量协作者显式绑定 host contract，移除 42 个 protected/implicit-concat/Any warnings；验证 BasedPyright、Ruff、compileall 与
operator/unary/membership 精准回归 `121 passed / 3 subtests`，提交 `006bc906`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow unary membership collaborator boundary：为 `engine_unary_membership.py` 的 unary effect、dunder-backed builtin、class
operator method 和 membership/hashability 协作者显式绑定，移除 42 个 protected/unused warnings；验证 BasedPyright、Ruff、compileall 与
unary/membership 精准回归 `123 passed / 15 subtests`，提交 `346415e0`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow CFG builder typing boundary：为 `cfg_builder.py` 的 stop-iteration predicate、exception route 和 builder state 补齐显式类型，
并明确 cleanup/pop/build 结果的消费；验证 BasedPyright、Ruff、compileall 与 CFG/control/finally 精准回归 `100 passed`，提交 `86de9ff9`。
不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow lazy iterator effects collaborator boundary：为 `engine_lazy_iterator_effects.py` 的 current/pending/remaining group、next
normal/stop 和 batch effect 协作者显式绑定，并补齐 next host contract；验证 BasedPyright、Ruff、compileall 与 lazy iterator 精准回归 `34 passed`，
提交 `6117fe55`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow function-key collaborator boundary：为 `engine_function_keys.py` 的函数注册、泛型特化、cref 自动绑定、参数窄化和
declared-storage coercion 协作者显式绑定，移除 44 个 protected/unknown/implicit-concat warnings；验证 BasedPyright、Ruff、compileall 与
function-key/generic/cref 精准回归 `45 passed`，提交 `f6aca36d`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow expression-dispatch collaborator boundary：为 `engine_expression_dispatch.py` 的 literal/pattern/call/access/operator/
ref/type-object 分派协作者显式绑定，移除 46 个 protected-use warnings；验证 BasedPyright、Ruff、compileall 与完整 TypeFlow 单元回归
`2129 passed / 383 subtests`，提交 `5adc6f96`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow analysis orchestration collaborator boundary：为 `engine_analysis.py` 的 module initialization、CFG build/analyze、exception
route、summary seed 和 policy/lowering 协作者显式绑定，移除 46 个 protected-use warnings；验证 BasedPyright、Ruff、compileall 与完整 TypeFlow 单元回归
`2129 passed / 383 subtests`，提交 `b5bb2640`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow set mutation collaborator boundary：为 `engine_set_mutation.py` 的 static set update/binary/relation、membership、container
fact replacement 和 ownership 协作者显式绑定，移除 47 个 protected-use warnings；验证 BasedPyright、Ruff、compileall 与 set 精准回归 `82 passed / 13 subtests`，
提交 `87502401`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary materialization collaborator boundary：为 `engine_summary_materialization.py` 的 summary return/index/field、static
container fact 和 ownership 协作者显式绑定，移除 48 个 protected-use warnings；验证 BasedPyright、Ruff、compileall 与 summary 精准回归 `158 passed / 54 subtests`，
提交 `77f6c386`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow method-dispatch collaborator boundary：为 `engine_refine_method_dispatch.py` 的 interface slot、field storage、class dispatch
和 method lookup 协作者显式绑定，移除 49 个 protected/implicit-concat warnings；验证 BasedPyright、Ruff、compileall 与 interface/field/method 精准回归
`49 passed`，提交 `348773a5`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow scalar builtin collaborator boundary：为 `engine_scalar_builtins.py` 的 orderability、pow/divmod、Unicode、print 和 primitive
constructor 协作者显式绑定，移除 49 个 protected/implicit-concat warnings；验证 BasedPyright、Ruff、compileall 与 scalar builtin 精准回归
`239 passed / 59 subtests`，提交 `e85a6d0a`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow declared-effects collaborator boundary：为 `engine_declared_effects.py` 的 declared field/index/return/global metadata、
annotation value 和 direct-return path 协作者显式绑定，并收窄 nested mapping 为 `dict[str, object]`；验证 BasedPyright、Ruff、compileall 与声明 effect
精准回归 `124 passed`，提交 `40307f77`。不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
### 2026-10-04 PRE-002 TypeFlow function-specialization collaborator boundary

- `typeflow/engine_function_specialization.py` 已将泛型参数绑定、ref upcast、默认 bounds、声明 metadata 替换和 IR annotation substitution 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 generic/specialization 精准回归 `153 passed / 225 subtests`，提交 `d5025a63`。
- 本批次只收口 function-specialization 的类型/协作边界，不改变泛型绑定、默认 bounds、ref upcast、声明 metadata、IR annotation substitution、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- function-specialization 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 2,098 warnings / 0 notes`；本批次精准回归为 `153 passed / 225 subtests`。
- 该刷新只证明本轮 function-specialization 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow initialization collaborator boundary

- `typeflow/engine_initialization.py` 已将声明索引构造、类型别名初始化、函数注册和 inheritance/storage validation 装配流程收敛为显式局部 collaborators，并补齐初始化策略属性类型；目标 BasedPyright `0 errors`，Ruff、compileall 与 module-initialization/class/interface 精准回归 `292 passed / 12 subtests`，提交 `9a7e6bf2`。
- 本批次只收口 initialization 的装配/类型边界，不改变模块、类、接口、函数注册顺序、storage validation、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- initialization 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 2,087 warnings / 0 notes`；精准回归为 `292 passed / 12 subtests`。
- 该刷新只证明本轮 initialization 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow generic-expected collaborator boundary

- `typeflow/engine_generic_expected_types.py` 已将泛型 expected annotation 绑定、静态表达式求值、条件/布尔/容器 literal 物化协作者收敛为显式局部 collaborators，并消费 generic binding 返回值；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 generic/expected/static 精准回归 `578 passed / 268 subtests`，提交 `35bc940e`。
- 本批次只收口 generic expected 的类型/协作边界，不改变泛型推导、静态表达式求值、条件 refinement、容器 literal、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- generic-expected 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 2,005 warnings / 0 notes`；精准回归为 `578 passed / 268 subtests`。
- 该刷新只证明本轮 generic-expected 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow membership-conditions collaborator boundary

- `typeflow/engine_membership_conditions.py` 已将 bool/membership、issubclass、type-object identity/reflection refinement 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 membership/issubclass/type-object 精准回归 `229 passed / 14 subtests`，提交 `924122fd`。
- 本批次只收口 membership/refinement 的类型/协作边界，不改变 bool、membership、issubclass、type-object identity、环境 refinement、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- membership-conditions 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,925 warnings / 0 notes`；精准回归为 `229 passed / 14 subtests`。
- 该刷新只证明本轮 membership-conditions 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow access-conditions collaborator boundary

- `typeflow/engine_access_conditions.py` 已将 field/index/deref、isinstance/type-is、hasattr 和 callable refinement 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 access/isinstance/type-is/hasattr/callable 精准回归 `224 passed / 229 subtests`，提交 `1df74d12`。
- 本批次只收口 access refinement 的类型/协作边界，不改变 field/index/deref、isinstance/type-is、hasattr、callable、环境写回、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- access-conditions 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,848 warnings / 0 notes`；精准回归为 `224 passed / 229 subtests`。
- 该刷新只证明本轮 access-conditions 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow condition-flow collaborator boundary

- `typeflow/engine_condition_flow.py` 已将 method summary、if/while transfer、条件 refinement 和 pattern dispatch 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 condition/loop/pattern/method 精准回归 `252 passed / 56 subtests`，提交 `4868da3c`。
- 本批次只收口 condition-flow 的类型/协作边界，不改变 method summary、if/while CFG、条件 refinement、pattern dispatch、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- condition-flow 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,772 warnings / 0 notes`；精准回归为 `252 passed / 56 subtests`。
- 该刷新只证明本轮 condition-flow 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow control-flow collaborator boundary

- `typeflow/engine_control_flow.py` 已将 block/statement transfer、CFG 求解、异常边和 iterator effects 协作者收敛为显式局部 collaborators，并移除一处不可达 fallback；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 control/cfg/loop/iterator 精准回归 `391 passed / 23 subtests`，提交 `fa520c39`。
- 本批次只收口 control-flow 的类型/协作边界，不改变 block transfer、CFG 求解、异常边、iterator effects、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- control-flow 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,695 warnings / 0 notes`；精准回归为 `391 passed / 23 subtests`。
- 该刷新只证明本轮 control-flow 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow primitive-method collaborator boundary

- `typeflow/engine_primitive_methods.py` 已将 primitive operator、dict type-object、constructor、iterator/enumerate/zip 协作者收敛为显式局部 collaborators，并清理一处隐式字符串拼接；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 primitive/builtin/dict/iterator 精准回归 `566 passed / 160 subtests`，提交 `c1ef753f`。
- 本批次只收口 primitive-method 的类型/协作边界，不改变 builtin 推导、静态容器事实、iterator payload/ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- primitive-method 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,619 warnings / 0 notes`；精准回归为 `566 passed / 160 subtests`。
- 该刷新只证明本轮 primitive-method 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow placement-values collaborator boundary

- `typeflow/engine_placement_values.py` 已将 placement-new/placement-array 构造、目标 lvalue、引用/ownership 和泛型 class value 协作者收敛为显式局部 collaborators，并清理未使用参数与隐式字符串拼接；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 placement-new/placement-array 精准回归 `12 passed`，提交 `2fcff811`。
- 本批次只收口 placement-values 的类型/协作边界，不改变 placement-new/array 的目标解析、引用返回、ownership、构造器 effects、泛型 class value、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- placement-values 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,545 warnings / 0 notes`；精准回归为 `12 passed`。
- 该刷新只证明本轮 placement-values 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow expression-inference collaborator boundary

- `typeflow/engine_expression_inference.py` 已将表达式/调用/方法/容器/引用/pattern 分派、effect 传播和 star-argument 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`，提交 `7ac00706`。
- 本批次只收口 expression-inference 的类型/协作边界，不改变表达式求值、调用/方法 effect、引用与 ownership、pattern、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- expression-inference 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,434 warnings / 0 notes`；完整 TypeFlow 单元回归为 `2,129 passed / 383 subtests`。
- 该刷新只证明本轮 expression-inference 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow callable-stop-iteration collaborator boundary

- `typeflow/engine_callable_stop_iteration.py` 已将 method/invoke/callable-value/type-object StopIteration 风险分派、builtin consumption、函数 specialization 和递归保护协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 StopIteration 精准回归 `132 passed / 5 subtests`，提交 `f8901a91`。
- 本批次只收口 callable StopIteration 的类型/协作边界，不改变 StopIteration 风险判定、函数 specialization、callable storage effects、zero-cost EH、语法定义、HIR/MIR/LLVM 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- callable-stop-iteration 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,363 warnings / 0 notes`；精准回归为 `132 passed / 5 subtests`。
- 该刷新只证明本轮 callable StopIteration 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow symbol-resolution collaborator boundary

- `typeflow/engine_symbol_resolution.py` 已将函数/模块符号解析、import alias、type alias、annotation visibility、vref/class bounds 和 inheritance validation 协作者收敛为显式局部 collaborators，并消费两个纯校验返回值、清理一处隐式拼接；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 symbol/type-alias/module-visibility 精准回归 `42 passed`，提交 `d7f1e795`。
- 本批次只收口 symbol-resolution 的类型/协作边界，不改变名称绑定、模块依赖、alias visibility、vref/class bounds、inheritance validation、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- symbol-resolution 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,292 warnings / 0 notes`；精准回归为 `42 passed`。
- 该刷新只证明本轮 symbol-resolution 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow expected-index-call collaborator boundary

- `typeflow/engine_expected_index_and_call.py` 已将静态 index/slice/dict access、expected annotation、constructor/type-object call 和 call-effect 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 expected-context/index/call 精准回归 `61 passed / 32 subtests`，提交 `d8ae8698`。
- 本批次只收口 expected-index-call 的类型/协作边界，不改变静态索引/切片物化、constructor expected context、type-object call、iterator/allocation effect、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- expected-index-call 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,225 warnings / 0 notes`；精准回归为 `61 passed / 32 subtests`。
- 该刷新只证明本轮 expected-index-call 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-010 TypeFlow StopIteration call-carrier split

- `typeflow/engine_stop_iteration_carriers.py::_expr_may_raise_stop_iteration` 已将 Call、MethodCall、Invoke、NewObject 与 PlacementNew 的共同参数/kwstar carrier 和目标风险查询抽为 `_call_like_expr_may_raise_stop_iteration`，主入口由 183 行降至 103 行。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；StopIteration/placement/invoke/method 精准回归 `195 passed / 5 subtests`，完整 TypeFlow `2,129 passed / 383 subtests`。
- 本批次保留参数与 kwstar 的短路顺序、函数 lookup、type-object fallback、method/invoke 风险查询和 placement constructor/target 顺序；不改变 HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-010 TypeFlow expected-expression special-form split

- `typeflow/engine_expected_expression.py::_infer_expr_for_statement_with_expected` 已将 lambda/local function、引用/deref、typeof 和带期望类型的构造特殊形态抽为 `_infer_expected_special_form`，主入口由 175 行降至 115 行。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；expected/conditional/typeof/deref/ref/unsafe-cast 精准回归 `94 passed / 31 subtests`，完整 TypeFlow `2,129 passed / 383 subtests`。
- 本批次保留 expected annotation、递归环境、allocation-site key、typeof subject 推导与 fallback 顺序，不改变 HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-010 TypeFlow builtin method StopIteration split

- `typeflow/engine_callable_stop_iteration.py::_method_call_may_raise_stop_iteration` 已将 builtin method 的参数归一化、只读方法风险与 iterable-consumption 风险抽为 `_builtin_method_call_may_raise_stop_iteration`，主入口由 174 行降至 156 行。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；StopIteration/callable/method 精准回归 `303 passed / 234 subtests`，完整 TypeFlow `2,129 passed / 383 subtests`。
- 本批次保留 builtin fallback、TypeFlowError fail-closed、用户方法 layer 分派和 method summary 顺序，不改变 HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 tools external-lifecycle workspace state contract

- `tools/compiler_gate_steps/external_lifecycle_workspace_01.py` 不再把空的 `CompilerGateState` 作为动态服务定位器，而是声明局部 `_ExternalLifecycleWorkspaceState` Protocol，覆盖临时路径、执行回调、源码 payload、返回码、checks 与错误列表。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；`test_compiler_runtime_optimization_gate.py -k external_lifecycle` 为 `6 passed / 640 subtests`。全量 `basedpyright tools` warning 从 `2,914` 降至 `2,744`。
- 本批次只收口 gate state 的类型边界，不改变 external lifecycle fixture、执行顺序、fail-closed 证据、异常传播、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-010 TypeFlow membership protocol split

- `typeflow/engine_binary_effects.py::_apply_membership_effects` 已将 sequence protocol 与 iterator protocol 的 effects 分支抽为 `_apply_protocol_membership_effects`；facade 仅保留 lazy iterator、builtin iterable、ref-like 解包和 protocol helper 分派。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；membership/iterator/sequence 精准回归 `206 passed / 19 subtests`，提交 `613ced7f`。
- 本批次保留 sequence length/getitem、iterator `__iter__`/`__next__` 的 stop-iteration-only 分支、`TypeEnv` join 顺序和递归 ref-like 行为，不改变 TypeFlow 语义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-010 TypeFlow builtin mutation effects split

- `typeflow/engine_method_effects.py::_apply_positional_builtin_effects` 已将 builtin mutation 的 StopIteration-only 分支与普通 mutation 分支抽为 `_apply_builtin_stop_iteration_effects`、`_apply_builtin_mutation_effects`，入口只保留 builtin/readonly/mutation 分派。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；method/sort/mutation 精准回归 `193 passed / 53 subtests`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。
- 本批次保留 readonly fallback、`list.sort` reverse/key callback、iterable consumption、parameter mutation 记录与 static fact 更新顺序，不改变 TypeFlow 语义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-010 TypeFlow iterable consumption protocol split

- `typeflow/engine_iterable_consumption_effects.py::_apply_iterable_consumption_effects` 已将 sequence/iterator protocol consumption 分支抽为 `_apply_protocol_consumption_effects`；入口仅保留 top/lazy/builtin/ref-like 分派。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；iterable/StopIteration/bool/sort/min/max 精准回归 `304 passed / 49 subtests`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。
- 本批次保留 sequence length/getitem、iterator `__iter__`/`__next__`、lazy exhaustion 和 `TypeEnv` join 顺序，不改变 TypeFlow 语义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-010 TypeFlow builtin type-level StopIteration reuse

- `typeflow/engine_method_effects.py::_apply_positional_builtin_type_effects` 复用统一的 builtin StopIteration-only helper，删除 type-level builtin 路径中重复的 consumption/sort callback 分支；普通 mutation 的 static-container fact 清理仍保留原有路径。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；method/sort/mutation 精准回归 `193 passed / 53 subtests`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。

### 2026-10-04 PRE-010 TypeFlow positional method-layer dispatch split

- `typeflow/engine_method_values.py::_infer_method_call_for_type` 已将 class-layer positional method dispatch 抽为 `_infer_positional_method_layers`；入口保留 builtin/interface/no-class fallback，helper 负责 static/receiver overload narrowing、specialization、summary join 和 layer short-circuit。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；method/call/overload 精准回归 `475 passed / 249 subtests`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。
- 本批次保留 interface receiver type 修正、readonly mutation 阻断、generic specialization owner 与 interface-slot fallback 顺序，不改变 TypeFlow 语义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-010 TypeFlow named method-layer dispatch split

- `typeflow/engine_method_values.py::_infer_named_custom_method_for_type` 已将 named class-layer method dispatch 抽为 `_infer_named_method_layers`；入口保留 builtin/interface fallback，helper 负责 kwargs/positional expression 配对、overload narrowing、specialization、summary join 和 layer short-circuit。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；method/call/overload 精准回归 `475 passed / 249 subtests`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。
- 本批次保留 interface receiver type 修正、readonly mutation 阻断、generic specialization owner 与 named argument layout 语义，不改变 TypeFlow 语义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 tools callable-storage verify-06 state contract

- `tools/compiler_gate_steps/callable_storage_verify_06.py` 已将 direct call、invoke、vref、type-object 与 object-lifecycle probe 所消费的 LLVM/codegen/state 字段建模为显式 Protocol；仅保留对真实 codegen private capability 的行级 gate probe 忽略，不使用宽泛 `Any` 或全文件 suppression。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；callable-storage gate 精准回归 `8 passed / 33 subtests`。`tools` 全量 warning 从 `2,744` 降至 `2,219`。
- 本批次不改变 callable-storage ABI evidence、probe 顺序、vref/type-object/object lifecycle payload、异常传播、HIR/MIR/LLVM 或 LLJIT/native ABI 边界。

### 2026-10-04 PRE-002 tools callable-storage verify-04 state contract

- `tools/compiler_gate_steps/callable_storage_verify_04.py` 不再依赖空的动态 `CompilerGateState`，而是用局部 Protocol 明确 dict iterator fast-path、函数签名、数组返回/复制/清理所消费的 HIR/MIR/LLVM/codegen/state 能力；MIR instruction payload 也在读取前完成显式收窄。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；callable-storage gate 精准回归 `8 passed / 33 subtests`。全量 `basedpyright tools` 为 `0 errors / 1,925 warnings / 0 notes`，比上一快照减少 294 条 warning；实现提交 `31ee2b9d`。
- 本批次只收口 gate state 与 private codegen probe 的静态职责边界，不改变 callable-storage ABI evidence、探针顺序、数组 ownership/cleanup、异常传播、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 tools callable-storage verify-05 state contract

- `tools/compiler_gate_steps/callable_storage_verify_05.py` 将 vref extraction、raw memory、global/class field、closure capture 与 retain probe 消费的 HIR/MIR/LLVM/codegen/state 字段建模为显式 Protocol；`ClassCallableFieldStorageMetadata` 与 closure/retain payload 不再从动态 `CompilerGateState` 推断。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；callable-storage gate 精准回归 `8 passed / 33 subtests`。全量 `basedpyright tools` 为 `0 errors / 1,467 warnings / 0 notes`，比上一快照减少 458 条 warning；实现提交 `e3bbe6bd`。
- 本批次只收口 gate state 与 private codegen probe 的静态职责边界，不改变 callable-storage ABI evidence、closure ownership、global/class layout、retain 顺序、异常传播、HIR/MIR/LLVM 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 tools callable-storage verify-07 state contract

- `tools/compiler_gate_steps/callable_storage_verify_07.py` 将 array initializer、variant construction、selected-member 以及 source/target store fallback probe 的 HIR/MIR/LLVM/codegen/state 字段建模为显式 Protocol，并对 MIR 变量的 HIR 类型读取使用显式 cast 收窄。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；callable-storage gate 精准回归 `8 passed / 33 subtests`。全量 `basedpyright tools` 为 `0 errors / 1,016 warnings / 0 notes`，比上一快照减少 451 条 warning；实现提交 `05a5a8db`。
- 本批次只收口 gate state 与 private codegen probe 的静态职责边界，不改变 callable-storage ABI evidence、array/variant construction、store fallback、ownership/cleanup、异常传播、HIR/MIR/LLVM 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 tools callable-storage verify-02 state contract

- `tools/compiler_gate_steps/callable_storage_verify_02.py` 将 array lifecycle、iterator/read/membership、constructor assignment probe 消费的 HIR/MIR/lowering/LLVM/codegen/state 字段建模为显式 Protocol，并用局部 payload helper 收窄 optional MIR operands 与 storage ABI 描述。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；callable-storage gate 精准回归 `8 passed / 33 subtests`。全量 `basedpyright tools` 为 `0 errors / 662 warnings / 0 notes`，比上一快照减少 354 条 warning；实现提交 `3a5f2f7a`。
- 本批次只收口 gate state、lowering payload 与 private codegen probe 的静态职责边界，不改变 callable-storage ABI evidence、array lifecycle/iterator/membership/assignment 行为、ownership/cleanup、异常传播、HIR/MIR/LLVM 或 LLJIT/native ABI。

### 2026-10-05 PRE-002 HIR cref inference analyzer

- 新增 session-owned `CrefInferenceAnalyzer` 与窄 `CrefInferenceHost` Protocol，统一拥有 cref 值加载、参数绑定、lvalue/readonly、slice 和 except 状态字段保护；`TypeInferrer` 移除 `CrefTypeSupportMixin` composition-root inheritance，直接 bases 从 20 降为 19，旧 `refs.py` 保留兼容导出。
- 为消除多宿主 `_is_none_type` 的静态签名歧义，统一 runtime-shape/type-check/statement host 参数命名；不改变 cref 绑定、只读目标、异常 record 字段、HIR/MIR/LLVM 或 ABI 行为。
- 验证：compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`；HIR 结构/引用回归 `20 passed`，cref integration `5 passed`，feature ownership audit `0 findings`；提交 `27d8cfc9`。
- 完整 TypeInferrer semantic feature analyzer/session 迁移、特殊长函数、全仓 warnings 与 PRE-013 最终门禁仍未宣称完成。

### 2026-10-05 PRE-001/PRE-002 compiler analyzer contract lint closure

- 为 constructor、cref、exception、operator、tuple、variant analyzer 的公开 host Protocol 补齐中文 Docstring，并补齐 TypeInferrer exception-policy setter contract 文档。
- 清理 compiler 侧新增长行、隐式字符串拼接和既有 pyright ignore 的中文原因；析构证明集合改为通过既有 host property 原地更新，保持状态 owner 与流程顺序不变。
- 验证 compiler coding-standard strict `608 modules / 0 findings`、compileall/Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`，结构/feature 回归 `29 passed`；提交 `319b7711`。
- 该批次只收口规范与静态 contract 证据，不改变 HIR/MIR/LLVM、zero-cost EH、payload ownership、cleanup 或 LLJIT/native ABI；三大 composition root 完整迁移、特殊长函数/大模块拆分和 PRE-013 最终门禁仍未完成。

### 2026-10-05 PRE-013 handwritten BasedPyright boundary refresh

- 按 `tools/generated_source_manifest.json` 排除 ANTLR、primitive registry 与 Unicode table 后，手写 Python 共 `1003` 个源文件；BasedPyright 当前为 `0 errors / 3160 warnings / 0 notes`。
- `typeflow/` 与 `tools/` 已分别验证为 `0 errors / 0 warnings / 0 notes`；剩余 warnings 集中在 HIR/MIR/codegen mixin 的 protected-use、未消费返回值与 override contract，不能把它们误报为全仓 0/0。
- 该快照确认生成代码未进入人工错误统计；全仓 warnings、三大 composition root 完整 session/collaborator 迁移、特殊长函数/大模块拆分和 PRE-013 ABI/LLJIT/native 最终门禁仍待完成。

### 2026-10-05 PRE-002 HIR flow-state property closure

- `statements.py` 的 return-none 状态更新抽为窄 setter；`variables.py` 的析构 local/self receiver proof 改为通过既有 host property 原地 `clear/update`，避免在 mixin 中重新绑定状态 owner。
- 保持 return inference、析构 receiver proof、异常边界和 cleanup 顺序；不改变 HIR/MIR/LLVM、zero-cost EH、payload ownership 或 ABI。
- 验证 compiler coding-standard strict `608 modules / 0 findings`、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、Ruff/compileall，name-resolution/flow/semantic-host 结构回归 `21 passed / 39 subtests`；提交 `ab4693d6`。

### 2026-10-05 PRE-004 HIR function-context state owner closure

- `FunctionInferenceMixin._infer_function` 现在直接消费 `TypeInferenceState` 的函数级状态与 `TypeInferenceModuleSession` 的模块绑定/grounding 状态；host `.pyi` 显式声明 `_state`、`_module_session` contract。
- 保持原有函数推断、模板延迟、返回类型推断、模块绑定合并及 `finally` 保存/恢复顺序；不改变 HIR/MIR/LLVM、zero-cost EH、payload ownership 或 ABI。
- 验证 compiler coding-standard strict `608 modules / 0 findings`、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、compileall/Ruff，结构回归 `24 passed / 23 subtests`；提交 `87497721`。

### 2026-10-05 PRE-004 HIR class-inference state owner closure

- `ClassInferenceMixin._infer_class` 现在直接消费 `TypeInferenceState.current_class`，class host `.pyi` 显式声明 `_state` contract；associated-type binding 收窄为 `dict[str, HirType]`，class diagnostics 改为显式字符串拼接。
- 保持 class inheritance、associated-type conflict、field collection、initializer inference 和 current-class 恢复顺序；不改变 HIR/MIR/LLVM、zero-cost EH、payload ownership 或 ABI。
- 验证 compiler coding-standard strict `608 modules / 0 findings`、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、compileall/Ruff，HIR 结构回归 `11 passed / 39 subtests`；提交 `9b5f1b2f`。

### 2026-10-05 PRE-004 HIR loop/match-flow state owner closure

- `LoopInferenceMixin` 的循环期间 deleted-ref 与析构 receiver proof 状态现在直接由 `TypeInferenceState` 保存/恢复；match-flow 与 loop diagnostics 的字符串拼接改为显式 contract-safe 形式，并补齐 loop host override。
- 保持 for/match 分派、flow intersection、receiver proof、异常边界和 cleanup 顺序；不改变 HIR/MIR/LLVM、zero-cost EH、payload ownership 或 ABI。
- 验证 compiler coding-standard strict `608 modules / 0 findings`、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、compileall/Ruff，结构回归 `23 passed / 44 subtests`；提交 `99182c4f`。

### 2026-10-05 PRE-001 HIR flow contract parameter warning closure

- 曾尝试将 runtime-empty host contract 的未使用参数统一改为 `_` 前缀，但 BasedPyright 证明这些参数名属于 override/keyword 静态契约；该尝试由 `01e98794` 回退，未计入完成项。
- 当前保留原始参数名，目录级 BasedPyright 恢复为 `0 errors / 132 warnings`；后续需采用不改变签名的窄 warning 处理方式。

### 2026-10-05 PRE-004 HIR flow/name-resolution Protocol contract closure

- `FlowInferenceContext` 与 `FlowNameResolutionContext` 现在明确声明为静态 `Protocol`；真实 `TypeInferrer` 与 `NameResolver` 显式保留 `ABC`，避免 composition root 被误判为隐式 Protocol，同时不把 runtime-empty contract 放入运行时 MRO。
- 验证：compileall、Ruff、compiler coding-standard strict `608 modules / 0 findings`，四个 root/contract 文件 BasedPyright `0 errors / 0 warnings / 0 notes`；HIR flow/name-resolution 结构回归 `37 passed / 44 subtests`，feature ownership audit `0 findings`；提交 `2b54d369`。
- HIR semantic 目录 warning 从 `150` 降至 `18`；剩余 warning 位于其他职责文件，未将其误报为全目录 0/0。该批次不改变 flow/name-resolution 语义、异常 payload ownership、MIR/LLVM 或 LLJIT/native ABI。

### 2026-10-05 PRE-001 HIR semantic warning closeout

- `call_closed_interface.py`、`constructors.py`、`exceptions.py`、`inference_state.py` 与 `name_resolution_bindings.py` 收口剩余 18 条 HIR semantic warning：补齐真实 override、显式字符串拼接、通过 host setter 更新异常构造器许可、显式消费 binding 返回值并删除冗余类型分支。
- 验证：compileall、Ruff、compiler coding-standard strict `608 modules / 0 findings`；`cyc/hir/semantic_analysis` BasedPyright `0 errors / 0 warnings / 0 notes`；结构回归 `37 passed / 44 subtests`，feature ownership `0 findings`；提交 `4d37cffb`。
- 该批次保持异常构造器许可的保存/恢复、constructor/closed-interface/coercion 顺序和 name-resolution binding 行为，不改变 HIR/MIR/LLVM、zero-cost EH、payload ownership 或 LLJIT/native ABI。

### 2026-10-05 PRE-004 MIR exception state property contract

- `ExceptionLoweringStateMixin` 在静态检查分支显式声明 session-backed `_function_context`、`_current_block` 与 `_zero_cost_eh_region_stack` property contract；运行时仍由 composition root 或独立 EH probe 提供同名状态，不新增 runtime host 继承。
- 验证：compileall、Ruff、compiler coding-standard strict `608 modules / 0 findings`，目标/root BasedPyright `0 errors / 0 warnings / 0 notes`；MIR EH `143 passed`，异常 lowering dependency `15 passed / 96 subtests`；提交 `477fd246`。
- 该批次只收紧 exception state owner 的静态边界，不改变 zero-cost EH region、cleanup stack、payload ownership、异常分派或 LLJIT/native ABI。

### 2026-10-05 PRE-001 MIR exception-record/payload contract warning closeout

- `exception_payload_borrow_returns.py`、`exception_record_identity_flow.py` 与 `exception_record_use_kind.py` 的 TYPE_CHECKING contract stub 现在显式消费未使用参数，并删除重复类内 HIR import；公开参数名和运行时分析闭包保持不变。
- 验证：compileall、Ruff、compiler coding-standard strict `608 modules / 0 findings`，三个文件 BasedPyright `0 errors / 0 warnings / 0 notes`；exception analysis/EH 回归 `168 passed / 36 subtests`，feature ownership `0 findings`；提交 `fa70424a`。
- 该批次只清理静态 contract warning，不改变 exception record identity/use-kind、payload borrow、cleanup、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-05 PRE-002 HIR constructor inference analyzer

- 新增 session-owned `ConstructorInferenceAnalyzer` 与窄 `ConstructorInferenceHost` Protocol，统一拥有 `new`、class/array placement-new、构造器 overload、kw-star 展开和数组默认构造器检查；`TypeInferrer` 移除 `ConstructorInferenceMixin` composition-root inheritance，直接 bases 从 17 降为 16，保留 root 兼容委托入口。
- 保持 constructor fallback、placement lvalue/readonly 检查、array size/initializer 语义、zero-cost invoke、ownership 与 HIR/MIR/LLVM ABI；不改变构造器解析顺序。
- 验证：compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`；constructor/placement/class-assign 精准回归 `28 passed`，MIR EH constructor/placement `11 passed`，结构回归 `14 passed`，feature ownership audit `0 findings`；提交 `1eeefcb3`。
- 完整 TypeInferrer semantic feature analyzer/session 迁移、特殊长函数、全仓 warnings 与 PRE-013 最终门禁仍未宣称完成。

### 2026-10-05 PRE-002 HIR class assignment analyzer

- 新增 session-owned `ClassAssignInferenceAnalyzer` 与窄 `ClassAssignInferenceHost` Protocol，统一拥有 class-value `__assign__` 初始化、目标赋值与参数 assignment metadata；`TypeInferrer` 移除 `ClassAssignInferenceMixin` composition-root inheritance，直接 bases 从 18 降为 17，并将新模块登记到 feature ownership manifest。
- 保持 setitem 优先级、constructor fast-path、`__assign__` overload resolution、zero-cost invoke、ownership 与 HIR/MIR/LLVM ABI；root 仅保留兼容委托入口。
- 验证：compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`；结构与 class-assign integration `39 passed`，MIR EH assign 精准回归 `5 passed`，feature ownership audit `0 findings`；提交 `1248957c`。
- 完整 TypeInferrer semantic feature analyzer/session 迁移、特殊长函数、全仓 warnings 与 PRE-013 最终门禁仍未宣称完成。

### 2026-10-05 PRE-002 HIR exception inference analyzer

- 新增 session-owned `ExceptionInferenceAnalyzer` 与窄 `ExceptionInferenceHost` Protocol，统一拥有 raise 形态校验、内建/用户异常构造器、ExceptionRecord、异常对象 ref/cref/value metadata 与析构 raise 策略；`TypeInferrer` 移除 `ExceptionInferenceMixin` composition-root inheritance，直接 bases 从 19 降为 18，保留 root 兼容委托入口。
- 保持 raise 分派顺序、构造器临时许可状态的保存/恢复、异常对象引用消费和 zero-cost EH/payload ownership/ABI 边界；不改变 HIR/MIR/LLVM 语义。
- 验证：compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`；异常/层级/ABI 回归 `315 passed / 35 subtests`，MIR EH/exception effects/feature contract `155 passed`，feature ownership audit `0 findings`；提交 `31bbf0e4`。
- 完整 TypeInferrer semantic feature analyzer/session 迁移、特殊长函数、全仓 warnings 与 PRE-013 最终门禁仍未宣称完成。
### 2026-10-05 PRE-004 MIR tuple lowering host override contract

- `cyc/mir/tuple_contract.py` 为 projected callable-storage metadata 与 `_current_block` 补齐显式 `@override`，静态 contract 与 lowering host 的继承关系一致；运行时 MRO、tuple lowering 顺序、payload ownership 和 MIR/LLVM ABI 不变。
- 验证：目标 BasedPyright `0 errors / 0 warnings / 0 notes`、Ruff、compileall 通过；tuple consumer 的 protected-use warnings 仍属于未完成的 MIR composition-root contract 收口。
### 2026-10-05 PRE-001/PRE-002 MIR call and payload contract lint closure

- `constructors.py` 与 `expression_calls.py` 为 lowered argument 列表补齐明确的 `list[MirVar]` 边界并显式消费无返回值调用；`exception_payload_borrow_aliases.py` 的静态 contract stub 显式消费所有参数。
- 验证：目标 Ruff/compileall 通过，MIR constructor/exception-analysis 精准回归 `22 passed / 56 subtests`，提交 `641f1682`；未修改运行时调用顺序、zero-cost EH、payload ownership 或 ABI。
### 2026-10-05 PRE-004 HIR overload metadata preparation boundary

- `module_load_setup.predeclare_signature_scope` 不再实例化完整 `NameResolver`，而是调用共享 HIR `overload_metadata.prepare_overload_metadata()` 纯 helper；重复的函数名 mangling 算法由中性模块统一拥有，避免 module→declaration 具体实现导入。
- 验证：目标 BasedPyright、Ruff、compileall 均通过，HIR 结构/metadata 回归 `17 passed / 31 subtests`，提交 `4535b8d0`；保持 overload 命名、scope 建立顺序和名称解析行为不变。

### 2026-10-05 PRE-004 HIR overload ownership correction

- feature ownership audit 发现 module feature 直接导入 declaration implementation；已将 helper 移到 `cyc/hir/overload_metadata.py`，module/declaration 两侧只依赖共享中性模块。
- 重新验证 feature ownership `0 findings`、目标 BasedPyright/Ruff/compileall 与 HIR `17 passed / 31 subtests`，修正提交 `b807458a`。

### 2026-10-05 PRE-013 HIR binding export gate correction

- 共享 helper 迁移后恢复 `name_resolution_bindings.__all__`，避免模块公共 API 审计回归。
- compiler coding-standard `609 modules / 0 findings`、dependency `2291 edges / 0 SCC / 0 forbidden`、feature ownership `0 findings`，修正提交 `fabece51`。

### 2026-10-05 PRE-013 full unit gate status

- 已尝试运行全量 `tests/unit`；单一测试进程超过 15 分钟没有进度输出，已停止，不能作为通过证据。
- 受影响的 HIR/MIR/codegen 精准回归均已记录为通过；全量 unit、integration、ABI、LLJIT/native 最终快照仍保持未完成，不将其误报为绿。
### 2026-10-05 PRE-001 HIR exception-effect analyzer type closure

- `HirExceptionEffectAnalyzer` 显式声明 resolver owner，并将 match 分支 summary 收窄为 `list[ExceptionEffectSummary]`，不改变 exception-effect 的 sequence/join/try-region 组合规则。
- 验证：目标 BasedPyright、Ruff、compileall 通过，异常 effect 单测 `18 passed`，提交 `fd22e587`。
### 2026-10-05 PRE-001 codegen memory metadata boundary

- `memory_dispatch_and_alloca.py` 将 `SLICE_NEW` 的 metadata operand 收窄为 `MirVar`，并显式消费 `_bind_mir_var` 返回值；不改变 slice field 顺序、LLVM layout 或 ABI。
- 验证：目标 BasedPyright、Ruff、compileall 通过，memory/native structure 回归 `18 passed / 8 subtests`，提交 `59cf7d39`。
### 2026-10-05 PRE-001 codegen vref wrapper result contract

- vref wrapper emission 对 `_ret_void`、`_ret` 和 `_store` 的返回结果改为显式消费，保留 clean wrapper 的 return/coercion、slot store 顺序和 ABI。
- 验证：目标 BasedPyright、Ruff、compileall 通过，vref wrapper/table structure `16 passed / 38 subtests`，提交 `07564aa3`。
### 2026-10-05 PRE-001 codegen callable emission result contract

- closure capture 与 callable thunk 的 `_store`/`_ret` helper 返回结果已显式消费，保持 capture slot 顺序、variant return adaptation、clean callable ABI 和 native emission 顺序。
- 验证：目标 BasedPyright、Ruff、compileall 通过，call-codegen/callable-storage 回归 `210 passed / 36 subtests`，提交 `daa63236`。
### 2026-10-05 PRE-001 codegen EH catch result contract

- EH catch field/object emission 对 `_bind_mir_var` 与 `_store` 的返回结果改为显式消费，保持 caught object 字段顺序、cleanup state 与 zero-cost EH ABI。
- 验证：目标 BasedPyright、Ruff、compileall 通过，EH codegen/ABI 回归 `901 passed / 50 subtests`，提交 `ad304292`。
### 2026-10-05 PRE-001 codegen value trap result contract

- value codegen 的 null/false trap 分支显式消费 `_cbranch` 与 `_unreachable` 返回结果，保持 trap/ok block 结构和 runtime panic ABI。
- 验证：目标 BasedPyright、Ruff、compileall 通过，values 回归 `12 passed / 16 subtests`，提交 `374a2314`。
### 2026-10-05 PRE-001 codegen inline builtin contract

- inline builtin emitter 显式声明 `_builder` 静态 owner，收窄未使用 grounded 参数并消费 `_ret` 返回值；保持 grounded opcode 分派、alwaysinline 属性与 LLVM return ABI。
- 验证：目标 BasedPyright、Ruff、compileall 通过；最终 optimization gate 保留到 PRE-013 全量快照，提交 `3c8fa2ff`。

### 2026-10-05 PRE-004 MIR return/finally orchestrator boundary

- `MirLowerer` 不再继承语句/finally、return、container-return、aggregate-return 四个 facade mixin；composition root 创建四个稳定 orchestrator，并仅保留显式 `_lower_*`/`_prepare_*`/cleanup dispatch 方法。
- 旧 mixin 继续保留为兼容导出，职责模块仍以 `LoweringHost` 为窄静态边界；不改变 statement 分派、finally 顺序、返回值 copy/move、cleanup、payload ownership 或 MIR/LLVM ABI。
- 目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，feature ownership `0 findings`；MIR 全族回归 `281 passed / 247 subtests`。

### 2026-10-05 PRE-004 MIR function-parameter orchestrator boundary

- `MirLowerer` 不再继承 `FunctionParamLoweringMixin`，改为持有稳定的 `FunctionParamLoweringOrchestrator`，并通过显式 override dispatch 参数 ABI 登记、参数槽物化和声明类型查询。
- 兼容 mixin 与 `FunctionLoweringHost` contract 保留，函数参数进入 MIR 的顺序、capture/ref/cref/class-value ABI、cleanup ownership 和 native ABI 不变。
- 目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；MIR lowering dependencies/EH 精准回归 `153 passed / 11 subtests`。

### 2026-10-05 PRE-001 all-scope docstring and dynamic-access closure

- 为 optimization、artifact/support、target、gate schema 与 callable-storage gate 的 18 个公开 Protocol 方法补齐中文职责 Docstring；`lljit_loader` 的版本探测由直接 `__dict__` 访问改为等价的 `vars(module)` 显式 mapping 查询。
- 全仓 coding-standard strict 从 `5,095` 降至 `5,076` findings：`missing-public-docstring` 与 `dynamic-dunder-dict` 均清零，剩余仅 `4,787 line-too-long` 与 `289 unexplained-tool-ignore`。
- 目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，backend/target/artifact/schema 精准回归 `114 passed / 659 subtests`；不改变 LLJIT/native ABI 或 artifact 行为。

### 2026-10-05 PRE-001 TypeFlow ignore-reason closure

- 为 TypeFlow builtin-method orchestration/type-effects 与 iterator-values 中 13 条已有窄 `pyright` 忽略补齐中文跨职责/不可变默认值原因；不扩展忽略范围，也不改变 effect、StopIteration 或 iterator ownership 语义。
- 全仓 strict 的 `unexplained-tool-ignore` 从 `289` 降至 `276`；TypeFlow 单元回归 `2388 passed / 587 subtests`，目标 Ruff、BasedPyright、compileall 全绿。

### 2026-10-05 PRE-013 final unit subset correction

- 调用表达式展开临时变量计数器改由显式 `_next_unpack_temp_counter()` host contract/state facade 提供，移除 `call_dispatch.py` 的 pyright suppression；不改变临时变量命名、展开顺序或 HIR 语义。
- TypeFlow 方法依赖审计测试改为验证重构后图非空，不再固定重构前的高 self-call 边数；当前 collaborator 边界快照为 `2522 nodes / 15 edges / 104 unresolved calls / 5 cross-owner edges`。
- 目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，调用表达式结构与 TypeFlow 审计精准回归 `12 passed / 42 subtests`。完整 unit/integration/ABI/LLJIT/native 最终门禁仍未宣称完成。

### 2026-10-05 PRE-001 callable-storage gate contract-ignore closure

- 为 `callable_storage_verify_01..08.py` 与 `support_artifacts.py` 中已有的窄 `pyright` 忽略补齐中文跨对象 contract seam 原因；未扩大忽略范围，也未改变 fail-closed 判定、evidence payload、callable-storage ownership 或 ABI。
- 验证：目标 BasedPyright `0 errors / 0 warnings / 0 notes`，Ruff、compileall 与 callable-storage 精准回归 `8 passed / 33 subtests`；全手写 Python strict 快照 `1004 modules / 4889 findings`，剩余类别仅为 `line-too-long`，`unexplained-tool-ignore=0`。全量编译器、integration、ABI、LLJIT/native 最终门禁仍待 PRE-013 统一执行。

### 2026-10-05 PRE-001 TypeFlow format batch

- 对 `typeflow/` 155 个手写模块执行 Ruff `--line-length 100` 格式化，只调整括号、换行和导入排版，不改变 TypeFlow 算法、状态 owner、exception effect 或 HIR/MIR/LLVM 边界。
- 验证：compileall、Ruff 与 TypeFlow 全量单元回归 `2388 passed / 587 subtests`；全手写 strict 从 `4889` 降至 `4745`，剩余类别仍仅为 `line-too-long`。BasedPyright 保持 `0 errors`，既有 protected-use/不必要 ignore 警告仍作为后续类型契约库存记录，不在本格式批次扩大范围。

### 2026-10-05 PRE-001 tools format batch

- 对 `tools/` 中 63 个手写脚本执行 Ruff `--line-length 100` 格式化；未触及生成 registry、Unicode 数据或 `lljit/`，不改变 gate schema、fail-closed evidence、ABI probe 或报告 JSON 契约。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；compiler feature/dependency/callable-storage/gate 精准回归 `225 passed / 688 subtests`。全手写 strict 从 `4745` 降至 `4741`，剩余仍仅为 `line-too-long`；包含实际优化运行的宽筛选未作为本批次的绿灯证据。

### 2026-10-05 PRE-004 LLVM class-layout collaborator boundary

- `LLVMCodeGen` 不再继承 `ClassTypeCodegenMixin`；新增 `class_layout_codegen.py`，以显式 `ClassCodegenHost` 传递 class field layout、callable-storage metadata 和 LLVM type 能力，root 只保留窄 dispatch wrappers。
- 保持 class inheritance field 顺序、empty-class fallback、recursive callable-storage ABI 和 LLVM struct layout；目标 BasedPyright/Ruff/compileall、feature ownership/dependency audit 全绿，callable-storage/type-identity/LLVM type 结构回归 `213 passed / 15 subtests`。

### 2026-10-05 PRE-004 LLVM runtime-extern collaborator boundary

- runtime symbol declaration 已从 `LLVMCodeGen` 继承链移至 `extern_codegen.py` 的显式 `ExternDeclCodegenHost` functions；root 只保留 `_declare_externs` 与 grounded type-name dispatch，兼容 `externs.py` 导出不删除。
- 保持 grounded primitive 过滤、memory/list/dict/set/EH symbol 名称、函数签名和 declaration 顺序；目标 BasedPyright/Ruff/compileall、feature ownership/dependency audit 与 codegen/callable ABI 回归 `213 passed / 15 subtests` 通过。

### 2026-10-05 PRE-004 LLVM global-declaration collaborator boundary

- module-global declaration、callable-storage ABI 选择和 function global cache seed 已移至 `global_codegen.py` 显式 host functions；`LLVMCodeGen` 不再继承 `GlobalCodegenMixin`，只保留窄 dispatch wrappers。
- 保持 legacy callable fail-fast、external/internal linkage、null initializer、tuple/variant recursive storage metadata 和 global cache 顺序；目标 BasedPyright/Ruff/compileall、feature ownership/dependency audit 全绿，global/callable/EH codegen 回归 `218 passed / 19 subtests`。

### 2026-10-05 PRE-004 codegen host-write contract repair

发现并修复新 collaborator 对 composition root 私有属性的外部写入：extern/global fragments 改为调用
`_set_str_llvm_type`、`_reset_global_var_cache` 窄 host contract，状态所有权仍由 `LLVMCodeGen`/session 保持。
compiler strict 当前 `612 modules / 0 findings`，目标 BasedPyright `0 errors / 0 warnings / 0 notes`，codegen/callable/EH
回归 `218 passed / 19 subtests`。

### 2026-10-05 PRE-002 variant type-object alias regression repair

- variant boxing 恢复按每个 `type[Class]` member 逐一执行 class-alias coercion；此前 analyzer 只把整个 variant 作为 expected type 传入，导致 `DogAlias`/`CatAlias` 动态构造无法选中 member。
- 目标 BasedPyright/Ruff/compileall、feature ownership audit 全绿；reflection 回归目标用例 `1 passed`，相关 integration 分组 `501 passed`。不改变 variant member selection、selected-index、constructor dispatch 或 ownership。

### 2026-10-05 PRE-010 TypeFlow generic-expected dispatch closure

`typeflow/engine_generic_expected_types.py::_static_expected_binding_value_for_expr` 已按字面量/名称、谓词、字段/索引访问、
运算和特殊形态五个职责抽出 helper；总入口只负责保持原顺序的 resolver dispatch。该改动不改变静态 generic binding
的短路、递归环境或 `TypeFlowError` fail-closed 语义。目标 compileall/Ruff/BasedPyright 通过，TypeFlow unit
`2129 passed / 383 subtests`；目标文件仍仅有既有 4 条 protected-contract warning。
### 2026-10-05 PRE-013 optimization-gate state-owner refresh

全量 unit 暴露的 3 个 gate 失败来自源码证据匹配落后于 HIR loop state owner 迁移，而非编译行为回归。
`destructor_policy_prepare_01` 已检查当前 `state.destructor_local_constructor_receivers` 与
`state.destructor_self_ref_receivers`；gate 文件验证 `95 passed / 747 subtests`，zero-cost EH/cleanup 语义未变。

最终验证增量：全量 unit 的 3 个 gate 假阴性已修复；目标环境 build CLI `5 passed`、LLJIT status `5 passed`、LLJIT
backend `17 passed / 28 subtests`、optimization 关键矩阵 `32 passed / 71 subtests`、exception ABI audit `6 passed`。
完整 optimization integration（124 项）仍未作为单次全绿证据运行，保留为最终风险。

随后已补跑最终集成证明：`tests/integration` 全集 `1738 passed / 213 subtests`，optimization CLI 全集
`119 passed / 135 subtests`；此前“未跑完整 optimization integration”的风险已关闭。

随后补跑修复后的完整 unit：`4577 passed / 2151 subtests`，仅 `TestFactory` 的既有 pytest collection warning；
unit 单次全绿证据已闭合。

### 2026-10-05 PRE-001 simple line-length cleanup

清理 `cyc.support_artifacts` 与 `tools.compiler_runtime_optimization_gate` 的 3 条超长行，仅调整 compatibility
comment/error-text 排版；compiler strict 仍为 `612 modules / 0 findings`，gate 精准回归 `2 passed`，全仓 strict
由 `4755` 降至 `4753`。

### 2026-10-05 PRE-001 callable-storage gate comment cleanup

批量收短 `callable_storage_verify_01..08.py` 中 275 处重复跨对象 contract 注释，仅改变注释排版；gate evidence、fail-closed 判定、payload ownership、zero-cost EH 与 native ABI 均未改变。Ruff/compileall 通过，callable-storage/gate 精准回归 `211 passed / 86 deselected / 36 subtests`；全手写 strict 由 `4753` 降至 `4693`，剩余发现仍全部为 `line-too-long`。

### 2026-10-05 PRE-010 TypeFlow string collection dispatch

`typeflow/engine_string_methods.py::_infer_str_collection_method` 已按 split/rsplit、splitlines、partition/rpartition、join 四个真实职责拆分，入口保留原有顺序；静态常量折叠、container site、参数检查和动态 unknown 行为不变。compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes` 与精准回归 `9 passed` 通过；全手写 strict 当前为 `4684`，剩余仍为 `line-too-long`。

### 2026-10-05 PRE-010 TypeFlow builtin call effects dispatch

`typeflow/engine_builtin_call_effects.py::_apply_builtin_call_effects` 已拆为普通 builtin/dunder/bool reduction 与 iterable consumption/dealloc 两个职责 helper；保留 `env`/`None` fallback、stop-iteration-only、summary effects 和 ownership cleanup 顺序。compileall、Ruff、目标 BasedPyright `0 errors / 10 existing warnings / 0 notes` 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全手写 strict 保持 `4684`，剩余仍为 `line-too-long`。

### 2026-10-05 PRE-010 TypeFlow primitive len dispatch

`typeflow/engine_primitive_methods.py::_infer_call` 的 len 静态长度、协议长度与 variant join 已迁入 `_infer_len_call`；主入口保留 constructor/iterator/builtin 顺序及错误 fallback，top type、constant length、非法类型诊断和 unknown-call 行为不变。compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes` 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全手写 strict 保持 `4684`。

### 2026-10-05 PRE-004 MIR class-assignment collaborator boundary

`ClassAssignLoweringMixin` 的五个职责已迁为显式 host functions；`MirLowerer` 移除该 mixin 继承，仅提供窄 wrappers，旧 mixin 导出仍委托到同一实现。保持 `__assign__` overload、module-global cleanup EH、call/invoke 与 lowered symbol 顺序。compileall、Ruff、目标 BasedPyright `0/0`、compiler strict `612 modules / 0 findings`、feature ownership `0 findings`、class-assign/cleanup `43 passed / 131 deselected` 与 MIR EH `143 passed` 通过；全手写 strict 保持 `4684`。

### 2026-10-05 PRE-004 MIR array-membership collaborator boundary

数组 membership 的 lower、element、bool-or 与 constant-fold 四项职责已迁为显式 host functions；`MirLowerer`
移除 `ArrayMembershipLoweringMixin` 继承，仅保留窄 wrappers，旧 mixin 导出继续委托到同一实现。array size/
element type 解析、短路顺序、常量折叠、MIR/LLVM ABI 与 callable-storage metadata 保持不变。compileall、Ruff、
BasedPyright `0 errors / 0 warnings / 0 notes`，MIR EH `143 passed`，container integration `127 passed`；完整
composition-root/session 解耦仍未完成。

### 2026-10-05 PRE-010 TypeFlow builtin predicate dispatch

`engine_call_argument_projection.py::_builtin_call_expected_annotations` 中的 `isinstance/issubclass`
subject/type 参数投影与 expected annotation 推导已迁为独立 `_builtin_type_predicate_expected_annotations` 职责函数；
保留 positional/keyword 冲突检查、`env` 传播、subject identity 判断与 bool-return gate 顺序。目标 compileall、Ruff、
BasedPyright `0 errors / 0 warnings / 0 notes`，完整 TypeFlow `2129 passed / 383 subtests`；PRE-010 其余
summary/builtin 大方法仍未全部收口。

### 2026-10-05 PRE-010 TypeFlow builtin repr dispatch

`repr/ascii` 的 object 参数 expected annotation 分支已迁为独立 `_builtin_repr_expected_annotations` 职责函数，
builtin 总入口由 102 行降至 93 行；保持 string-return gate、单参数 layout、required-count 检查与 fallback 顺序。
目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，完整 TypeFlow `2129 passed / 383 subtests`；
summary/builtin 其余大方法仍未全部收口。

### 2026-10-05 PRE-010 TypeFlow list/set constructor materialization

`engine_container_constructors.py::_infer_list_or_set_constructor` 中的动态 sized-iterable、静态 prefix、set
unknown-entry 与 ownership-fact 装配已拆为两个职责 helper，入口由 102 行降至 54 行；保持 list/set element type、
hashability、object-id/ref-target 合并、静态 set 去重和 unknown fallback 顺序。目标 compileall、Ruff、BasedPyright
`0 errors / 0 warnings / 0 notes`，完整 TypeFlow `2129 passed / 383 subtests`；summary/builtin 其余大方法仍未全部收口。

### 2026-10-05 PRE-004 MIR tuple-membership collaborator boundary

tuple membership 的扫描、单元素比较与可比较性判断已迁为显式 `TupleMembershipLoweringHost` functions；
`MirLowerer` 移除 `TupleMembershipLoweringMixin` 继承并仅保留窄 wrappers，兼容 mixin 导出继续委托。保持异质
tuple 跳过规则、tuple element metadata、比较顺序与 MIR/LLVM ABI 不变。目标 compileall、Ruff、BasedPyright
`0 errors / 0 warnings / 0 notes`，compiler strict `612 modules / 0 findings`，tuple integration `59 passed`，
MIR EH `143 passed`；其余 lowering mixin/session 解耦仍未完成。

### 2026-10-05 PRE-004 MIR sequence-membership collaborator boundary

`__len__`/`__getitem__` sequence protocol membership 的循环 lowering 已迁为显式 host function；`MirLowerer` 移除
`SequenceMembershipLoweringMixin` 继承并保留窄 dispatch wrapper，当前 block 更新通过 root-owned setter contract，
避免 collaborator 直接写 root 私有状态。resolved method 校验、zero-cost loop CFG、索引递增、短路匹配与 MIR/LLVM
ABI 保持不变。目标静态检查全绿，sequence integration `62 passed`、container integration `127 passed`，feature
ownership `0 findings`；其余 lowering mixin/session 解耦仍未完成。

### 2026-10-05 PRE-010 TypeFlow multi-source dict state owner

多 source dict 构造器的 key/value type join、ownership 事实、静态 prefix/dynamic key 合并已迁入
`_MultiSourceDictState` 与 `_merge_multi_source_dict_source`，入口由 105 行降至 25 行；保持 source fail-closed、
hashability、dynamic-key 不可匹配判断、静态覆盖顺序与 `UNKNOWN_CONST` fallback。目标 compileall、Ruff、BasedPyright
`0 errors / 0 warnings / 0 notes`，完整 TypeFlow `2129 passed / 383 subtests`；summary/builtin 其余大方法仍未全部收口。

### 2026-10-05 PRE-010 TypeFlow iterable-to-list materialization

`engine_iterable_calls.py::_infer_iterable_to_list_call` 中的静态 entries、sized-iterable fallback、
reversed/sorted/key 排序与 ownership facts 已迁入 `_materialize_iterable_to_list_entries`，入口由 109 行降至 60 行；
保持 `sorted` 参数校验、key invoke、orderable 检查、动态长度 fallback 与 unknown const 语义。目标 compileall、Ruff、
BasedPyright `0 errors / 0 warnings / 0 notes`，完整 TypeFlow `2129 passed / 383 subtests`；summary/builtin 其余
大方法仍未全部收口。

### 2026-10-05 TypeFlow static iterable facts

`engine_static_container_facts.py::_static_iterable_entries` 已按 tuple、dict/view、range 三个真实职责提取为
显式 helper，入口只负责单一类型集检查、iter/list 快路径和有序分派。静态 entry 限额、动态 remove marker
fail-closed、tuple/runtime constant、dict item ownership metadata 与 range 边界保持不变。compileall、Ruff、目标
BasedPyright `0 errors / 0 warnings / 0 notes`，完整 TypeFlow `2129 passed / 383 subtests`；其余 summary/builtin
长方法与 composition-root/session 解耦仍未关闭。

### 2026-10-05 TypeFlow lazy iterator consumption

`engine_lazy_iterator_callbacks.py::_apply_lazy_iterator_static_consumption_effect` 已将 StopIteration-only 分支和
普通批次 effect 分别提取为显式 helper，入口只保留 callback 绑定、空 effect 判定及模式分派。pending/stop arg
groups 顺序、reachable branch join、source 传播与 stop-only 语义保持不变。compileall、Ruff、目标 BasedPyright
无新增错误，完整 TypeFlow `2129 passed / 383 subtests`；剩余 summary/builtin 长方法和 composition-root/session
解耦仍未关闭。

### 2026-10-05 TypeFlow assignability dispatch

`engine_type_assignability.py::_type_assignable_to` 已将 variant/union、直接 type shape 和 named class/interface
三类判断提取为显式 helper；identity、None/reference、ExceptionRecord、storage variance、soft interface 与
interface constraint 顺序保持不变。compileall、Ruff、目标 BasedPyright 无新增错误，完整 TypeFlow
`2129 passed / 383 subtests`；剩余 summary/builtin 长方法和 composition-root/session 解耦仍未关闭。

### 2026-10-05 MIR constructor-call collaborator boundary

constructor call 的解析、参数 lower、ABI symbol、call/invoke 与 owned-argument cleanup 已迁为显式 collaborator
functions，`MirLowerer` 移除 `ConstructorCallLoweringMixin` 继承并保留窄 wrappers。generic unwrap、class alias、
keyword 补全、unwind/cleanup 与 MIR/LLVM ABI 保持不变。compiler strict、feature ownership 全绿；scope constructor
`8 passed`、exception constructor `44 passed`，其余 lowering mixin/session 解耦仍未关闭。

### 2026-10-05 TypeFlow lazy bool-reduction plan

`engine_bool_reduction_effects.py::_apply_lazy_iterator_static_bool_reduction_effect` 的普通 plan 执行、pending
tail、cursor advancement 和 ownership facts 已提取为显式 helper；入口仍保留 effect 批次收集、StopIteration-only
分支与 plan join。bool evaluation 顺序、exhaustion/prefix、dynamic tail 和 iterator replacement 语义不变。目标
compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，完整 TypeFlow `2129 passed / 383 subtests`；其余
summary/builtin 长方法及 composition-root/session 解耦仍未关闭。

### 2026-10-05 MIR contains collaborator boundary

`ContainsCallLoweringMixin` 已拆为显式 host/functions，`MirLowerer` 移除该 mixin 继承并保留窄 wrapper；contains
的 list/array/tuple/hash 分派、callable-storage metadata、MIR opcode 与 ABI 保持不变。目标静态检查与 feature
ownership 全绿，contains 精准 `4 passed`、container integration `127 passed`；其余 lowering mixin/session 解耦仍未关闭。

### 2026-10-05 PRE-010 TypeFlow callable-id invoke seam

`_infer_invoke_with_values` 中的 callable-id/lambda specialization 已迁为 `_infer_callable_id_invoke` 协作者；
保留候选排序、call argument completion、capture env、callable-storage fallback、keyword 拒绝、invalid 参数诊断
与 mixed type-object join 顺序。目标 compileall/Ruff 通过，精准回归 `146 passed / 5 subtests`，完整 TypeFlow
`2129 passed / 383 subtests`，提交 `ee1ba92b`；该批次不代表 PRE-010 全部大方法或 composition-root 解耦已完成。

### 2026-10-05 PRE-010 TypeFlow condition refinement dispatch

condition refinement 已按短路条件、值后置判断、pattern 和 builtin-call 四个真实职责拆分，`_refine_condition` 降至
12 行；保留常量裁剪、and/or/not 环境 join、identity/equality/membership/contains 以及 pattern/call narrowing 顺序。
目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，精准回归 `217 passed / 11 subtests`，完整
TypeFlow `2129 passed / 383 subtests`，提交 `79b912d8`；summary/builtin 总项和 composition-root 解耦仍未完成。
### 2026-10-05 PRE-010 TypeFlow declared storage coercion

`_coerce_value_for_declared_storage` 已拆为 fast-path、metadata value builder 与 fallback assignment 三个职责，入口降至
11 行；保留 empty-container、numeric/type-object/ilist/ref upcast、owned/ref、callable/generic-callable、uref 与 vref
metadata/const 语义。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，精准回归 `335 passed /
232 subtests`，完整 TypeFlow `2129 passed / 383 subtests`，提交 `c18fd274`；summary/builtin 总项和 composition-root
解耦仍未完成。

### 2026-10-05 PRE-010 TypeFlow generic function specialization

generic function specialization 已将 metadata substitution/builder 从 `_specialize_function_in_current_module` 抽为
`_build_specialized_function`，入口降至 28 行；保留 type-parameter binding/default bound、IR annotation、field/index/global
write 与 return-field metadata substitution。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，精准
回归 `150 passed / 225 subtests`，完整 TypeFlow `2129 passed / 383 subtests`，提交 `c75ea0b2`；summary/builtin 总项
和 composition-root 解耦仍未完成。

### 2026-10-05 PRE-010 TypeFlow expected operator analysis

expected-expression 的 unary/binop/variant/unsafe-cast 期望类型传播已迁为 `_infer_expected_operator_or_cast`，主入口
由 129 行降至 85 行，并修正 8 处窄 pyright ignore 的行级归属；保留 cref read、unary effect、typeof comparison、
variant payload 与 cast target 顺序。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，精准回归
`44 passed / 23 subtests`，完整 TypeFlow `2129 passed / 383 subtests`，提交 `41c7e055`；summary/builtin 总项和
composition-root 解耦仍未完成。

### 2026-10-05 PRE-002 MIR iterator-state host edges

为 `iterator_state.py` 的 cursor load、temporary allocation 与 block emission 补充最小范围的跨职责 host contract 说明，
消除 6 条 protected-use 静态 warning；不改变 iterator cursor、ownership 或 MIR opcode 语义。compileall、Ruff、BasedPyright
`0 errors / 0 warnings / 0 notes` 与相关结构测试 `17 passed / 21 subtests` 通过，提交 `934c1f5b`；其余 MIR warning、
lowering session 和 composition-root 解耦仍未完成。

### 2026-10-05 PRE-011 compiler gate aggregation

`tools/compiler_gate_combine.py` 已将 gate command reader/duplicate/schema aggregation 抽为 `_prepare_gate_aggregation`，
并将 exception/Fibonacci mainline evidence verification 抽为 `_build_mainline_evidence`；`combine_gate_summary` 降至 102 行，
保持 fail-closed completion JSON 与主线证据字段。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，
combine 精准回归 `31 passed / 20 subtests`，提交 `94476b02`；tools gate fragments 仍需继续按 lifecycle 复核。

### 2026-10-05 PRE-011 compiler gate blocker evidence

`tools/compiler_gate_blockers.py` 已将 remaining-track evidence preparation 与单 track blocker materialization 分为
`_build_remaining_track_specs`、`_build_track_evidence`；公开 `build_remaining_track_evidence` 降至 23 行，保持 blocker
status/label、missing-pattern 和 completion matrix 语义。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，
combine gate 精准回归 `31 passed / 20 subtests`，提交 `35696061`；tools gate lifecycle 分层仍需继续复核。

### 2026-10-05 PRE-010 TypeFlow expression dispatch families

expression dispatch 已将 literal/pattern 与 access/name/type-literal 两组真实职责抽为
`_infer_literal_or_pattern_expression`、`_infer_access_expression`，唯一 `infer_expr` 分派入口降至 68 行；保持
unreachable、literal/pattern、new/access/ref、operator、call 分派顺序。目标 compileall、Ruff、BasedPyright
`0 errors / 0 warnings / 0 notes`，精准回归 `1123 passed / 359 subtests`，完整 TypeFlow `2129 passed / 383 subtests`，
提交 `2841974e`；summary/builtin 总项和 composition-root 解耦仍未完成。

### 2026-10-05 PRE-011 primitive support verify probes

`tools/compiler_gate_primitive_support.py` 已将 6 个 primitive verify probe 的执行与 fail-closed fallback 抽为
`_run_primitive_probe`，保留 native/export、registry、MIR/O0/optimized/conversion/fallback 证据字段；
`primitive_support_guard_summary` 降至 119 行。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，
primitive gate 精准回归 `24 passed / 5 subtests`，提交 `2e62b912`；tools gate lifecycle 分层仍需继续复核。

### 2026-10-05 PRE-010 TypeFlow primitive range/len dispatch

primitive builtin dispatcher 已将 `range` 参数校验/静态构造与 `len` 结果分派抽为 `_infer_range_or_len_call`，
`_infer_call` 降至 77 行；保持其他 builtin 顺序、unknown external fallback 和错误边界。目标 compileall、Ruff、
BasedPyright `0 errors / 0 warnings / 0 notes`，精准回归 `488 passed / 113 subtests`，完整 TypeFlow `2129 passed /
383 subtests`，提交 `af3da4a7`；summary/builtin 总项和 composition-root 解耦仍未完成。
### 2026-10-05 PRE-010 TypeFlow callable invoke effects

callable-id/lambda specialization、参数补全、summary effect 应用与缺失定义判断已迁为显式
`_apply_callable_id_invoke_effects` 协作者；通用入口继续负责 type-object、unknown external、mixed type-object join、
callable-storage fallback 与最终环境合并，未改变调用顺序或所有权语义。目标 compileall、Ruff、BasedPyright
`0 errors / 0 warnings / 0 notes`，精准回归 `295 passed / 234 subtests`，完整 TypeFlow `2129 passed / 383 subtests`，
提交 `89b7f689`；其余 summary/builtin 大方法、三大 composition root 解耦和 PRE-013 最终门禁仍未完成。
### 2026-10-05 PRE-010 TypeFlow function annotation substitution

泛型函数 annotation substitution 已拆为类型/函数体替换与声明写入元数据替换两个显式职责，入口由 101 行降至 26 行；
保持 generic bindings、IR annotation、field/index/global/return-field write metadata 的顺序和结果。目标 compileall、Ruff、
BasedPyright 无新增 warning，variant/generic 精准回归 `234 passed / 225 subtests`，完整 TypeFlow `2129 passed / 383 subtests`，
提交 `697a5e2d`；TypeFlow 其他 summary/builtin 大方法、composition root 解耦和 PRE-013 最终门禁仍未完成。
### 2026-10-05 PRE-010 TypeFlow builtin call dispatch

`_infer_call_named` 的无关键字 builtin 分派已隔离为 `_infer_builtin_call_without_kwargs`，入口保留 user function、
type-object、keyword normalization 与 unknown external 边界，检查和 fallback 顺序不变。目标 compileall、Ruff、BasedPyright
无新增 warning，builtin/named 精准回归 `429 passed / 244 subtests`，完整 TypeFlow `2129 passed / 383 subtests`，提交
`5ae6895f`；其余 TypeFlow 大方法、composition root 解耦和 PRE-013 最终门禁仍未完成。
### 2026-10-05 PRE-010 TypeFlow named call effects

named-call 的已解析函数候选、泛型特化、summary materialization 与环境 join 已迁为
`_apply_resolved_function_call_effects_named`；原入口保留 positional/builtin normalization、type-object 与 unknown
external 边界。目标 compileall、Ruff、BasedPyright 无新增 warning，call/method 精准回归 `560 passed / 259 subtests`，
完整 TypeFlow `2129 passed / 383 subtests`，提交 `143b1586`；剩余 TypeFlow 大方法、composition root 解耦和 PRE-013
最终门禁仍未完成。
### 2026-10-05 PRE-004 MIR list membership host routing correction

修复既有 list membership collaborator 迁移的递归入口回归：主扫描逻辑现在由
`lower_list_membership(host, ...)` 承担，`MirLowerer` 仅保留窄 wrapper；block helper 暂留兼容 mixin，故不宣称完整
MRO 解耦。compileall、Ruff、BasedPyright `0 errors` 与 container integration `127 passed` 通过，提交 `834d5358`。
### 2026-10-05 PRE-004 MIR dict-view membership host routing

dict.values/dict.items membership 的主入口已迁为显式 `lower_dict_view_membership(host, ...)`，root 只负责窄 wrapper；
扫描 block helper 仍由兼容 mixin 提供，完整 MRO 解耦继续保留。compileall、Ruff、BasedPyright `0 errors` 与 container
integration `127 passed` 通过，提交 `acd3caae`。
### 2026-10-05 PRE-010 HIR constructor name resolution

`_resolve_expr` 中泛型 class constructor、泛型 type-object 和 `new` 的解析已分别提取为职责 helper；scope、resolved_def、
类型参数、placement、keyword/unpack 参数顺序保持不变。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，
全部 HIR 单元 `34 passed / 36 subtests`，提交 `6e9e9376`；TypeInferrer semantic session 解耦仍未完成。
### 2026-10-05 PRE-010 HIR builtin loop inference

`_infer_for_iterable_family` 已将 builtin list/dict/set/array/tuple 及 iterator view 的 target inference 提取为显式 helper；
range、enumerate、sequence/iterator protocol 与错误 fallback 顺序保持不变。目标 compileall、Ruff、BasedPyright 全绿，
loop/HIR 精准回归 `174 passed`，提交 `f6078614`；TypeInferrer semantic session 解耦仍未完成。
### 2026-10-05 PRE-010 HIR pointer binary operator typing

`_binop_type` 的 ref/cref/vref 运算和指针错误边界已隔离为 `_pointer_binop_type`，普通 arithmetic/comparison、str/list
及 primitive overload 顺序保持不变。目标 compileall、Ruff、BasedPyright 全绿，HIR/adapter 回归 `192 passed / 31 subtests`，
提交 `2e39d928`；HIR/TypeInferrer facade/session 解耦仍未完成。
### 2026-10-05 PRE-010 HIR name reference inference

`_infer_expr` 的 name reference 分支已提取为 `_infer_name_ref_expr`，保留 generic type-object、redefined variable、`self`
fallback、函数返回类型和 undefined-name 诊断。目标 compileall、Ruff、BasedPyright 全绿，HIR/adapter 回归 `183 passed /
31 subtests`，提交 `b51d56ce`；TypeInferrer semantic session 解耦仍未完成。
### 2026-10-05 PRE-010 HIR reflection expression inference

`isinstance`、`type`、`hasattr` 的 subject、reflection metadata 和结果类型推导已隔离为 `_infer_reflection_expr`，并保持
`hasattr` 不产生 exception reflection metadata。目标 compileall、Ruff、BasedPyright 全绿，HIR/adapter 回归 `183 passed /
31 subtests`，提交 `1565c2a4`；TypeInferrer semantic session 解耦仍未完成。
### 2026-10-05 PRE-002 MIR assignment host contract edges

`assignment_lowering_orchestration.py` 的 3 个最外层 fragment contract protected-use 已加窄范围中文 pyright 原因，
不改变 assignment lowering 行为。class-assignment/tuple integration `85 passed`，提交 `71b1c59f`；文件内其余历史
protected-use warning 和全仓 BasedPyright 债务仍未完成。

### 2026-10-05 PRE-002 MIR ternary/subscript block-state contract

为 `expression_ternary_subscript.py` 的 `_current_block` 补充显式 property host contract 与 `@override` 标记，消除该
fragment 的未标注 class attribute/implicit override 静态诊断；仅补充类型边界，不改变 ternary、subscript、cleanup 或
MIR/LLVM 行为。compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes` 与 container integration `127 passed`
通过，提交 `a359412f`；其余 MIR fragment contract warning、lowering session 和 composition-root 解耦仍未完成。

### 2026-10-05 PRE-002 MIR list-membership override contract

为 `MirLowerer._lower_list_membership` 补充显式 `@override`，收口 root wrapper 对 `ListMembershipLoweringMixin` 的
静态 contract 诊断；不改变 collaborator 路由、membership 语义或 ABI。compileall、Ruff、BasedPyright `0 errors / 0 warnings /
0 notes` 与 container integration `127 passed` 通过，提交 `9122bec9`；其余 MIR fragment contract warning、lowering
session 和 composition-root 解耦仍未完成。

### 2026-10-05 PRE-002 MIR call/dependency host contracts

为 `callable_tracking.py`、`expression_calls.py` 与 `function_external_dependency_types.py` 补充窄范围 host contract
property/override 与跨职责 protected-use 原因，消除 5 条静态 warning；不改变 call/invoke、clean callable storage 或
external dependency 分析语义。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，相关结构与 container
回归 `144 passed / 117 subtests` 通过，提交 `c0384c4f`；其余 MIR warning、lowering session 和 composition-root 解耦仍未完成。

### 2026-10-05 PRE-002 MIR control-flow state contracts

为 `control_flow.py` 补充 `_current_block` contract、`failed_conditions` 精确类型和静态 lowering/loop cleanup 的显式
结果消费，移除已确定类型的冗余 `isinstance`；消除 14 条静态 warning，不改变 if/while/match narrowing、cleanup 或 EH
行为。compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，MIR/EH/control-flow 相关回归 `152 passed /
2 subtests` 通过，提交 `712af8bc`；其余 MIR warning、lowering session 和 composition-root 解耦仍未完成。

### 2026-10-05 PRE-002 MIR static-condition host edges

为 `control_flow_static_conditions.py` 的 canonicalization、runtime protocol/class interface 查询补充最小范围的跨职责
host contract 说明，消除 14 条 protected-use warning；不改变静态 `isinstance`、variant narrowing 或运行时接口判断语义。
compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，MIR/EH/control-flow 回归 `152 passed / 2 subtests` 通过，
提交 `be8cf382`；其余 MIR warning、lowering session 和 composition-root 解耦仍未完成。

### 2026-10-05 PRE-002 MIR destructure/reference host edges

为 `assignment_destructure_and_refs.py` 的 tuple temporary、target storage、store 与 ref GEP 写入补充最小范围的跨职责
host contract 说明，消除 17 条 protected-use warning；不改变 tuple ownership、引用算术或 assignment ABI。compileall、Ruff、
BasedPyright `0 errors / 0 warnings / 0 notes` 与 assignment/lvalue 结构测试 `9 passed` 通过，提交 `331e11eb`；其余 MIR
warning、lowering session 和 composition-root 解耦仍未完成。

### 2026-10-05 PRE-002 MIR array-index loop host edges

为 `array_index_loops.py` 的 target binding、loop blocks、array metadata 与 cleanup stack 操作补充最小范围的跨职责 host
contract 说明，并显式消费 metadata/cleanup 返回值，消除 19 条静态 warning；不改变 fixed-array iteration、callable-storage
metadata 或 cleanup 语义。compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，container/lowering 回归
`137 passed / 11 subtests` 通过，提交 `c35a2140`；其余 MIR warning、lowering session 和 composition-root 解耦仍未完成。

### 2026-10-05 PRE-002 MIR guarded-class cleanup host edges

为 `cleanup_guarded_class.py` 的 cleanup registry、initialized flag、destructor guard 与 block/function context 操作补充
最小范围的跨职责 host contract 说明，消除 19 条静态 warning；不改变 class cleanup ownership、覆盖写入或 zero-cost EH 语义。
compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，cleanup/EH 回归 `158 passed / 30 subtests` 通过，提交
`a4ee7713`；其余 MIR warning、lowering session 和 composition-root 解耦仍未完成。

### 2026-10-05 PRE-002 MIR host-contract audit normalization

复核 array-index loop、tuple destructure/reference、assignment orchestration、callable tracking、static-condition、exception
context、external-dependency 与 iterator-state 批次，将 pyright 原因说明统一为项目可识别的窄范围中文 contract 注释，并
修正超长行；行为、zero-cost EH、cleanup、ownership 与 ABI 不变。compiler coding-standard 对这些模块恢复为 0 findings，
BasedPyright 目标文件全绿，相关回归 `322 passed / 65 subtests`，提交 `020d9a0d`。

### 2026-10-05 PRE-002 compiler coding-standard closure

补齐 list membership 的显式 block setter contract，并拆分 HIR pointer error message 的超长字符串；compiler scope coding
standard 已恢复为 `613 modules / 0 findings`。相关 container、MIR dependency 与 HIR structure 回归 `153 passed /
55 subtests`，提交 `fe2fa0e1`；全仓 BasedPyright 与 composition-root 解耦仍未完成。

### 2026-10-05 PRE-010 TypeFlow summary iteration composition

`_solve_function_summary` 的单轮 CFG 分析、return 归一化、write/delete state join 和 next-summary 构造已隔离到
`summary_iteration.py::compose_summary_iteration`；冻结的 callback bundle 显式声明所需协作者，solver 只负责 module
scope、外部函数分派、iteration lifecycle、收敛判断和状态安装。调用顺序、effect contract、递归 active stack、summary
字段布局及收敛语义均保持不变。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，summary/effect
精准回归 `389 passed / 64 subtests`，提交 `0982a552`。TypeFlow 其余 builtin 大方法与 composition-root 解耦继续列为未完成。

### 2026-10-05 PRE-010 TypeFlow type-object method effects

`_apply_type_object_method_call_effects` 的 type-object static method layer 遍历、参数补全、泛型特化、summary materialization
与 StopIteration-only 过滤已隔离到 `_apply_type_object_static_method_layers`；入口仅保留 builtin normalization/fallback，保留
layer short-circuit、summary key 和环境 join 顺序。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，
named/type-object/summary 精准回归 `458 passed / 64 subtests`，提交 `f56f0f43`。TypeFlow 其余 builtin 大方法和
composition-root 解耦继续列为未完成。

### 2026-10-05 PRE-010 TypeFlow user method StopIteration layers

`_user_method_layers_may_raise_stop_iteration` 已将单个 receiver type 的用户 method layer 遍历、参数补全、interface
receiver 修正与 specialization 查询隔离为显式 helper；union member 的 builtin fallback、applicable 汇总和首个可抛出候选
短路顺序保持不变。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，StopIteration/method/callable/
summary 精准回归 `540 passed / 303 subtests`，提交 `6e35a66b`。TypeFlow 其余 builtin 大方法和 composition-root 解耦继续列为未完成。

### 2026-10-05 PRE-010 TypeFlow type-object identity refinement

`_refine_type_object_identity_condition` 的 FieldAccess、IndexAccess、Deref、Name 四类 subject refinement 已隔离到
`_refine_type_object_identity_subject`；入口只负责左右 operand 的静态 target 解析和 `is`/`is not` 分支交换，保留
初始化错误、字段/索引/引用写回和 type-set join 语义。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，
membership/type-object/identity 精准回归 `195 passed / 8 subtests`，提交 `4f93f22a`。TypeFlow 其余 builtin 大方法和
composition-root 解耦继续列为未完成。

### 2026-10-05 当前验证快照

本轮 TypeFlow summary、method-effect、StopIteration 和 identity 拆分后，`tests/unit/test_typeflow.py`、fixture、module
initialization 与 lvalue 回归合计 `2147 passed / 587 subtests`；tools 全量 `basedpyright tools` 为 `0 errors / 0 warnings /
0 notes`。工作树保持干净。该快照只证明当前行为与工具类型门禁，TypeInferrer/MirLowerer/LLVMCodeGen composition-root
完整迁移、`cyc/` 全仓 BasedPyright 清零和最终 PRE-013 门禁仍未完成。

### 2026-10-05 PRE-011 tools compiler runtime gate seam

保留给结构测试的 `_read_gate_source` helper 仍保持兼容 API，仅将 `reportUnusedFunction` 原因移动到定义行，避免
BasedPyright 将同一 suppression 判为 unnecessary。目标 compileall、Ruff、BasedPyright 全绿，gate seam 精准回归
`10 passed / 63 subtests`，提交 `a3f42a6d`。

### 2026-10-05 PRE-002 HIR semantic-root typing boundary

`cyc/hir/modules.py` 新增窄 factory，集中表达由 Protocol fragment 组合的 `NameResolver`/`TypeInferrer` root；这避免在
四个入口点重复触发 `reportAbstractUsage`，不改变运行时 MRO 或错误处理顺序。同时为 imported module 聚合列表补齐
`list[HirModule]` 边界并显式消费 cache cleanup 返回值。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，
compiler coding-standard `613 modules / 0 findings`，HIR/module structure 回归 `30 passed / 62 subtests`，提交 `f868f36c`。
该批次只收口 semantic root 入口，`cyc/` 全仓签名/Unknown 债务继续列为未完成。

### 2026-10-05 PRE-002 compiler semantic-root construction boundary

将 `NameResolver`/`TypeInferrer` 的 Protocol-composed root 工厂提升到
`cyc.hir.semantic_analysis`，供模块加载和 compiler post-inference 共同使用，消除重复的 abstract-class
静态 workaround。compiler composition root 新增窄 `_new_mir_lowerer`/`_new_llvm_codegen` 工厂，集中保留
运行时 MRO 的构造边界，同时保留 `cyc.compiler.MirLowerer`、`cyc.compiler.LLVMCodeGen` 的既有 patch seam。
`_attach_typeflow_report_modules` 直接消费已收窄的 `tuple[HirModule, ...]`，module class 名称集合和 provider
cache-key 输入也补齐类型边界；不改变 HIR→MIR→LLVM 顺序、provider cache 语义或 ABI。

目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`；HIR/module structure 回归
`30 passed / 62 subtests`，IR backend provider 回归 `6 passed`，提交 `91e075d5`。这只收口 root construction
和当前静态类型问题，TypeInferrer/MirLowerer/LLVMCodeGen 的完整 feature-session 解耦与全仓最终 PRE-013 门禁仍未完成。

### 2026-10-05 PRE-002 dependency artifact typing boundary

`cyc/main_dependencies.py` 的 IR reader、sidecar discovery、dependency object/source artifact 聚合、lifecycle
global 组装和 public-symbol qualification 现在显式声明 `list[str]`/`set[str]` 容器，并将 `NameResolver` root
构造切换到共享 semantic-analysis factory。该批只收口签名/Unknown 和一处重复 root construction，不改变 dependency
object/interface ABI、缓存摘要、符号改名或导入发现顺序。目标 compileall、Ruff、BasedPyright 全绿，interface ABI
回归 `40 passed / 9 subtests`，提交 `aa6c35c7`；`cyc/` 其余 feature family 类型债务仍未完成。

### 2026-10-05 PRE-011 syntax highlighting typing boundary

`cyc/tools/highlight.py` 补齐 ANTLR listener 的显式 override、parser node/name token 的 `object`/Token 边界、Symbol
listener 的可变容器属性，以及 CLI JSON payload/files 的运行时收窄；未改变 parser walk 顺序、符号索引、高亮 token
排序或错误响应格式。目标 compileall、Ruff、BasedPyright 全绿，高亮单元回归 `1 passed`，提交 `c8611fc2`。
该批只收口工具模块类型证据，tools gate lifecycle 和全仓手写 Python 门禁仍未完成。

### 2026-10-05 PRE-002 function codegen contract cast cleanup

`cyc/codegen/function_codegen_contracts.py` 删除 terminator label/callee/argument payload 上 4 处不再需要的
`cast(object, ...)`，保留 tuple/list 的运行时形状校验与最终 ABI 类型收窄。目标 compileall、Ruff、BasedPyright 全绿，
feature ownership 回归 `2 passed`，提交 `462a780b`；该批只减少静态噪声，不改变 codegen contract。

### 2026-10-05 PRE-002 memory codegen contract cast cleanup

`cyc/codegen/memory_contracts.py` 删除 MIR memory payload 上 4 处冗余 `cast(object, ...)`，保留 `dict`/typed
metadata 的运行时形状校验和 pointer/type contract。目标 compileall、Ruff、BasedPyright 全绿，feature ownership 回归
`2 passed`，提交 `92b35367`。

### 2026-10-05 PRE-002 variant tuple lifecycle host contract

`cyc/codegen/variant_codegen_tuple_lifecycle.py` 改为直接消费 `VariantCodegenHost` 已声明的 tuple/variant cleanup
contract，删除重复 `_TupleCleanupQueryHost` 局部协议；递归 cleanup 判定、tuple element 顺序、callable/owned cleanup
语义和 ABI 均不变。目标 compileall、Ruff、BasedPyright 全绿，variant/MIR 回归 `17 passed / 33 subtests`，提交
`abbb60a5`。

### 2026-10-05 PRE-002 dict runtime operations host contract

`cyc/codegen/dict_container_runtime_operations.py` 直接消费 `DictContainerHost` 已声明的 temporary-storage、global
lookup、call 和 dict-set contract，删除重复 `_DictSetHost` 局部协议；dict entry 写入顺序、临时 pointer 生命周期和
runtime ABI 均不变。目标 compileall、Ruff、BasedPyright 全绿，dict/container 回归 `14 passed / 23 subtests`，提交
`f8ef0fcd`。

### 2026-10-05 PRE-002 container cleanup free-dispatch host contract

`cyc/codegen/container_cleanup_free_dispatch.py` 直接消费 `ContainerCleanupHost` 已声明的 element destructor、global
lookup、coercion、pointer 和 call contract，删除重复 `_ContainerFreeHost` 局部协议；list/dict free 的 destructor 顺序、
runtime symbol 和 ABI 均不变。目标 compileall、Ruff、BasedPyright 全绿，cleanup/container 回归 `16 passed / 33 subtests`，
提交 `1df982ef`。

### 2026-10-05 PRE-002 cleanup destructor host contract

`cyc/codegen/container_cleanup_element_destructors.py` 直接消费 `ContainerCleanupHost` 已声明的 external dependency
metadata、function cache、LLVM type 和 function factory contract，删除重复 `_ExternalClassDestructorHost` 局部协议；
list/dict destructor loop、外部 ABI symbol 命名和 cleanup 顺序均不变。目标 compileall、Ruff、BasedPyright 全绿，
cleanup/container 回归 `16 passed / 33 subtests`，提交 `a1689687`。

### 2026-10-05 PRE-002 set codegen result-consumption boundary

`cyc/codegen/set_container_instruction_dispatch.py` 对 5 个 `_bind_mir_var` 调用显式消费返回值，消除
`reportUnusedCallResult`，不改变 set element metadata、ownership、runtime opcode 分派或 ABI。目标 compileall、Ruff、
BasedPyright 全绿，set structure 回归 `6 passed / 6 subtests`，提交 `724aef77`。

### 2026-10-05 PRE-002 dict codegen result-consumption boundary

`cyc/codegen/dict_container_instruction_dispatch.py` 对 6 个 `_bind_mir_var` 调用显式消费返回值，消除
`reportUnusedCallResult`，不改变 dict element/value metadata、ownership、runtime opcode 分派或 ABI。目标 compileall、
Ruff、BasedPyright 全绿，dict structure 回归 `6 passed / 8 subtests`，提交 `33202d12`。

### 2026-10-05 PRE-011 compiler gate completion assembly

`tools/compiler_gate_combine.py` 将输入 aggregation、mainline evidence verification、completion assessment 和 command
payload serialization 拆为独立 helper；`combine_gate_summary` 只保留 orchestration，保持 fail-closed 缺失/重复/schema
判定、remaining-track evidence、full-goal 字段和 JSON 结构不变。目标 compileall、Ruff、BasedPyright 全绿，combine gate
精准回归 `31 passed / 20 subtests`，提交 `4ea4e315`。tools gate 其他 reader/prepare/verify/schema/workspace lifecycle
分片仍需继续审计。

2026-10-05 PRE-002 vref type-object helper typing：type-object constructor/drop helper 使用显式 builder 属性类型，
并显式消费 store/return builder 结果；constructor/drop ABI、table entry 顺序和 result layout 语义保持不变。目标
compileall、Ruff、BasedPyright `0/0/0`，vref table structure `8 passed / 22 subtests`。该批不等同于 vref 全 family
或 codegen facade 解耦完成。

2026-10-05 PRE-002 runtime extern declaration result boundary：`externs.py` 对 runtime declaration helper 返回值统一显式
消费；不改变 runtime symbol、声明顺序、参数/返回 ABI 或 EH extern 集合。目标 compileall、Ruff、BasedPyright `0/0/0`，
LLVM type/EH/IR factory/vref structure 回归 `27 passed / 66 subtests`。该批为局部静态清理，不等同于 codegen facade 完整解耦。

2026-10-05 PRE-002 vref dispatch builder-result boundary：static/constructor/result-layout dispatch 的 36 个 IR
builder 与 var-binding 返回值已显式消费；扫描顺序、trap/unwind、owned-result lifecycle、table layout 和 ABI 不变。
目标 compileall、Ruff、BasedPyright `0/0/0`，vref table structure `8 passed / 22 subtests`。完整 codegen facade/session
解耦仍列为未完成。

2026-10-05 PRE-002 string builtin builder-result boundary：string length/codepoint/grapheme scanning 中的 store/branch/
cbranch 返回值已显式消费；UTF-8、UAX grapheme 状态机、range trap 和 string ABI 保持不变。目标 compileall、Ruff、
BasedPyright `0/0/0`，exception integration string 精准回归 `76 passed / 22 subtests`。codegen facade/session 解耦仍未完成。

2026-10-05 PRE-002 numeric codegen typing boundary：numeric opcode sets 使用 `frozenset[Opcode]`，bind/branch/store
builder 返回值显式消费； arithmetic/compare/bitwise 语义、string concat 与 ABI 保持不变。目标 compileall、Ruff、
BasedPyright `0/0/0`，codegen values/structure 回归 `16 passed / 18 subtests`。numeric facade 解耦仍未完成。

2026-10-05 PRE-004 TypeInferrer semantic session closure：确认 semantic session 统一拥有 inference state、module/
declaration orchestrator 和 feature analyzers；root 保留兼容包装，唯一表达式/语句 dispatch 分别位于 `_infer_expr`/
`_infer_stmt`。目标 compileall、Ruff、BasedPyright `0/0/0`，semantic declaration/host/call structure `26 passed /
50 subtests`；该 root 项关闭，MirLowerer/LLVMCodeGen 与全仓类型债务仍列为未完成。

2026-10-05 PRE-011 tools gate lifecycle closure：reader、prepare/verify/workspace/finish steps、schema runtime/schema
modules 与 combine facade 的职责边界已复核；facade 只显式编排，缺失/重复/schema/evidence 仍 fail-closed。tools
compileall、Ruff、BasedPyright `0/0/0`，gate lifecycle 结构 `9 passed / 74 subtests`；最终全量 compiler gate 仍未执行。

2026-10-05 PRE-002 container slice cleanup result boundary：list slice destructor 的 branch/cbranch/store/call 返回值
已显式消费；slice normalization、step direction、destructor 顺序和 callable-storage ABI 保持不变。目标 compileall、Ruff、
BasedPyright `0/0/0`，container cleanup structure `8 passed / 18 subtests`。

### 2026-10-05 PRE-010 TypeFlow summary/builtin long-method closure

对 `typeflow` 中 summary/builtin/method/call/StopIteration 相关路径重新执行 AST 长函数审计；超过 100 行的剩余函数仅为
已有单一职责的 method-layer 或 carrier helper，summary solver、named/type-object effect、StopIteration dispatch 和
identity refinement 的多职责总控均已拆分。当前 TypeFlow 全量回归 `2147 passed / 587 subtests`，该宏观待办可关闭；
composition-root 完整迁移与全仓 BasedPyright 仍未完成。

### 2026-10-05 PRE-002 object lifecycle metadata/result boundary

`cyc/codegen/objects.py` 将 MIR metadata 与变量序列在单一入口显式收窄，并显式消费 object/array lifecycle 的
store、bind、constructor/destructor 和 deallocation builder 结果。对象复制、构造/析构顺序、array element cleanup、
callable-storage ABI 与 runtime ABI 均保持不变；目标 compileall、Ruff、BasedPyright 均为 `0/0/0`，value codegen
structure 回归 `16 passed / 18 subtests`。该批仅收口对象生命周期 feature 的类型边界，MirLowerer/LLVMCodeGen 完整
session 与 facade 解耦仍列为未完成。

### 2026-10-05 PRE-002 vref host contract/result boundary

`cyc/codegen/vref.py` 让 vref collaborator 在静态检查期直接消费 `_VrefCodegenHost` contract，补齐 override 与
参数协变边界；vref MIR metadata/argument payload 显式收窄，并显式消费 witness lookup、branch/store/call/bind 等
builder 返回值。vref construction、type check/extract、dynamic clean ABI call、witness table lookup 与 pointer
adjustment 语义保持不变；目标 compileall、Ruff、BasedPyright `0/0/0`，vref/callable-storage 精准回归 `210 passed /
25 subtests`。该批未宣称 LLVMCodeGen 完整 facade/session 解耦完成。

2026-10-05 PRE-002 vref payload contract cast cleanup：`vref_table_codegen_contracts.py` 删除 MIR operand 已明确为
`object` 边界上的冗余转换，保留 mapping/type contract 的运行时校验与 payload cast；type-object dispatch/static/
constructor payload 形状、vref ABI 和 table layout 不变。目标 compileall、Ruff、BasedPyright `0/0/0`，vref table
structure `8 passed / 22 subtests`。

2026-10-05 PRE-002 EH terminator result boundary：`eh_terminator_dispatch.py` 显式消费 invoke/bind/unreachable/resume
builder 返回值，删除已由 `MirOperand.value` 保证的冗余 cast，并保留 invoke normal-edge builder 的显式生命周期注释。
zero-cost EH terminator、catch dispatch、throw/rethrow、landing resume 和 runtime ABI 均保持不变；目标 compileall、Ruff、
BasedPyright `0/0/0`，EH structure `4 passed`，完整 codegen EH 回归 `854 passed / 50 subtests`。

2026-10-05 PRE-002 function body state boundary：`function_codegen_body.py` 为逐 function builder/cache/unsigned 状态
补充显式类型并显式消费 parameter binding 返回值，保留 entry 初始化、landing-block 映射、MIR 参数绑定与 block 翻译顺序。
目标 compileall、Ruff、BasedPyright `0/0/0`，function structure `6 passed / 7 subtests`；function facade 与 MirLowerer
完整 session 解耦仍列为未完成。

### 2026-10-05 PRE-004 container runtime storage host contract

`container_runtime_storage_and_metadata.py` 删除重复的局部 storage/callback Protocol，改为直接消费公开
`ContainerRuntimeHost` 静态契约，并补齐 override 与 optional destructor contract 的真实边界。container storage ABI、
callable-storage projection、hash/equality callback 选择、cleanup callback 与 class index 查询行为保持不变；目标
compileall、Ruff、BasedPyright `0/0/0`，container runtime/cleanup/list/dict/set structure `36 passed / 65 subtests`。
该批收口一个完整 container runtime feature boundary，但三大 facade/session 仍未全部完成。

### 2026-10-05 PRE-004 variant destruction host contract

`variant_codegen_destruction.py` 删除重复的 tag/member/owned-cleanup 局部 Protocol，直接消费公开
`VariantCodegenHost`，并补齐三个析构职责的 override 标注。variant tag dispatch、class destructor 调用、recursive
owned cleanup、callable-storage metadata 与 zero-cost cleanup 顺序保持不变；目标 compileall、Ruff、BasedPyright
`0/0/0`，variant/container structure `16 passed / 31 subtests`。

### 2026-10-05 PRE-004 dict retain/copy host contract

`dict_container_retain_and_copy.py` 删除重复的 retain/copy 局部 Protocol，直接消费公开 `DictContainerHost`，并
补齐 retained-boundary 与 copy-loop 两个职责的 override。dict ownership move、per-entry key/value retain、callable-
storage metadata、runtime iteration 与 dict ABI 均保持不变；目标 compileall、Ruff、BasedPyright `0/0/0`，dict/runtime
structure `14 passed / 23 subtests`。

### 2026-10-05 PRE-004 set retain/copy host contract

`set_container_retain_and_copy.py` 删除重复的 retain/copy 局部 Protocol，直接消费公开 `SetContainerHost`，并补齐
retained-boundary 与 copy-loop 两个职责的 override。set ownership move、per-element retain、callable-storage metadata、
runtime iteration 与 set ABI 均保持不变；目标 compileall、Ruff、BasedPyright `0/0/0`，set/runtime structure `14 passed /
21 subtests`。

### 2026-10-05 PRE-004 callable lifecycle host contract

`call_codegen_callable_lifecycle.py` 删除重复的 clean-callable copy 局部 Protocol，直接消费公开 `CallCodegenHost`，并
补齐 callable copy/free、间接调用及 closure environment 生命周期职责的 override。clean callable ABI、环境 copy/release、
MIR ownership 标记与间接调用参数适配保持不变；目标 compileall、Ruff、BasedPyright `0/0/0`，calls/callable ABI tests
`210 passed / 36 subtests`。

### 2026-10-05 PRE-004 memory load/pointer host contract

`memory_load_and_pointers.py` 删除 aggregate store coercion 的重复局部 Protocol，直接消费公开 `MemoryCodegenMixinBase`，
并补齐 load、pointer arithmetic、raw allocation、GEP 与 class-base-address 职责的 override；pointer metadata、null trap、
raw allocation/deallocation 与 class layout adjustment 行为保持不变。目标 compileall、Ruff、BasedPyright `0/0/0`，
memory/storage structure `12 passed / 8 subtests`。

### 2026-10-05 PRE-004 variant owned-value cleanup host contract

`variant_codegen_owned_value_cleanup.py` 删除递归 cleanup 查询、lifecycle、metadata wrapper 与 dict cleanup 的重复局部
Protocol，直接消费公开 `VariantCodegenHost`，并补齐五个 cleanup 职责的 override。variant/class/container/tuple/array
递归 ownership cleanup、callable metadata 投影与 destructor 调用顺序保持不变；目标 compileall、Ruff、BasedPyright
`0/0/0`，variant/MIR cleanup structure `25 passed / 51 subtests`。

### 2026-10-05 PRE-004 container runtime variant lifecycle host contract

`container_runtime_variant_lifecycle.py` 删除 variant destructor wrapper 构造所需的重复局部 Protocol，直接消费公开
`ContainerRuntimeHost`，并补齐 dtor wrapper、tag/member pointer、hash/equality fallback 与 FNV byte-loop 职责的 override。
variant callback、byte fallback、ABI storage projection 与 builder restoration 行为保持不变；目标 compileall、Ruff、
BasedPyright `0/0/0`，container/variant structure `17 passed / 31 subtests`。

### 2026-10-05 PRE-004 variant address/copy host contract

`variant_codegen_address_and_copy.py` 删除 value-boundary retain 与 recursive callable-storage 查询的重复局部 Protocol，
直接消费公开 `VariantCodegenHost`，并补齐 member address/destroy/copy、retain、ABI query 与 copy-loop 职责的 override。
variant storage metadata、ownership move、recursive copy 与 ABI projection 保持不变；目标 compileall、Ruff、BasedPyright
`0/0/0`，variant/MIR contract structure `17 passed / 33 subtests`。

### 2026-10-05 PRE-004 class callback host contract

`container_runtime_class_callbacks.py` 删除 class destructor symbol 查询的重复局部 Protocol，直接消费公开
`ContainerRuntimeHost`，并补齐 bytes equality、hash/eq/dtor wrapper、overload 查询与 destructor lookup 的 override。
class callback ABI、zero-cost callback 参数检查、外部 symbol qualification 与 builder restoration 行为保持不变；目标
compileall、Ruff、BasedPyright `0/0/0`，container runtime structure `9 passed / 15 subtests`。

### 2026-10-05 PRE-004 callable union thunk host contract

`call_codegen_union_thunk_dispatch.py` 将 union thunk tag dispatch、case call、argument coercion 与 payload extraction
直接绑定到公开 `CallCodegenHost`，补齐四个 callable-union 职责的 override，并显式消费 branch/return/store builder 结果。
callable union tag decision、capture layout、class-value address adaptation 与 clean callable ABI 保持不变；目标 compileall、
Ruff、BasedPyright `0/0/0`，calls/callable ABI tests `210 passed / 36 subtests`。

### 2026-10-05 PRE-004 LLVM instruction dispatch host boundary

`llvm_instruction_dispatch.py` 保留显式 `LLVMInstructionDispatchOrchestrator(host, instr)` 入口，并将 protected capability
访问限制在最小的 dispatch contract 忽略点；不引入动态字段探测或 facade 自调用。MIR opcode 顺序、feature host 分派、
TRAP/THROW/BITCAST 与 vref fallback 行为保持不变；目标 compileall、Ruff、BasedPyright `0/0/0`，EH dispatch structure
`4 passed`。

### 2026-10-05 PRE-004 composition state property contracts

各 codegen host stub 对 `_class_types`、cache、HIR maps、vref/type-object descriptor 与 grounding 等共享 session 状态统一
改为只读 property contract，使 `CodegenSessionFacade` 的 session-owned property 与 feature host 兼容；`llvm_gen.py` 保留
composition root 对 function-entry per-function state 的单一、带中文原因的兼容忽略。目标 compileall、Ruff、BasedPyright
`0/0/0`，codegen structure `65 passed / 129 subtests`。
全量 codegen scan 仅剩生成的 `unicode_grapheme_data.py` 两条未知数据类型提示，按仓库约束不修改生成文件；手写 codegen
模块为 `0 errors / 0 warnings`。

### 2026-10-05 PRE-004 function-entry 与 cleanup property contract 收尾

`FunctionCodegenBodyMixin` 以静态 property contract 表达逐 function 的 var/MIR-var/block cache 与 unsigned 状态，运行时仍由
`CodegenSessionFacade` 写入唯一 `CodegenModuleState`；因此删除 composition root 已不需要的 variable-override ignore，仅保留
feature host 方法交集的窄 method-override 边界。MIR cleanup range 写回同时改为显式 setter contract，避免 fragment 直接依赖
facade property 实现细节。未修改 block 顺序、zero-cost EH、payload ownership、cleanup 或 LLVM ABI。compiler coding-standard
strict 为 `613 modules / 0 findings`，目标 codegen BasedPyright `0 errors / 0 warnings / 0 notes`，codegen/MIR cleanup/EH 回归
`1022 passed / 90 subtests`。完整三大 composition root collaborator 迁移仍保留为未完成项。

### 2026-10-05 PRE-004 list membership composition-root dispatch

`ListMembershipLoweringMixin` 已从 `MirLowerer` 的直接继承链移出，改由稳定的
`ListMembershipLoweringOrchestrator(host)` 持有 list scan 实现；兼容 mixin 仅作为 collaborator 的实现承载，root 只保留
`_lower_list_membership` 显式 dispatch。list CFG、元素比较、cleanup/ownership 和 ABI metadata 行为保持不变；目标
compileall、Ruff 通过，MIR lower dependency/EH/expression 回归 `160 passed / 21 subtests`；目标文件 BasedPyright
`0 errors / 0 warnings / 0 notes`。其他 lowering family 仍待迁移，全量手写 Python warning 门禁仍未完成。

### 2026-10-05 PRE-004 dict-view membership composition-root dispatch

`DictViewMembershipLoweringMixin` 已从 `MirLowerer` 的直接继承链移出，改由
`DictViewMembershipLoweringOrchestrator(host)` 持有 values/items scan；root 仅保留窄 wrapper，并新增 owner/MRO 结构门禁。
dict view 的 block CFG、key/value comparison、tuple address materialization、cleanup 与 ABI metadata 行为保持不变。目标
compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，membership/TypeFlow 精准回归 `86 passed`。dict-view
loop/lifecycle 与其他 lowering family 仍列为未完成。

### 2026-10-05 PRE-004 LLVM instruction-dispatch direct-MRO closure

`LLVMInstructionDispatchOrchestrator` 现在由 `LLVMCodeGen` 显式持有，root 仅保留窄的 `_translate_instr` wrapper，
并移除 `LLVMInstructionDispatchMixin` 直接继承。这样 instruction dispatch 的状态/行为边界由显式 collaborator 表达，
不改变 MIR opcode 分派顺序、TRAP/THROW/BITCAST、vref fallback、zero-cost EH、container 或 native ABI。
验证：目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；相关 codegen/EH/ABI 回归
`212 passed / 3 subtests`。其余 LLVMCodeGen session/collaborator 迁移仍列为未完成。

### 2026-10-05 PRE-004 tuple lowering direct-MRO closure

`TupleLoweringMixin` 已从 `MirLowerer` 的直接继承链移出，改由显式 `TupleLoweringOrchestrator(host)` 持有 tuple
comparison/subscript 实现；root 仅保留 comparison、value/dynamic-lvalue subscript 与 tuple-element address 的窄
wrapper。未修改 tuple comparison CFG、dynamic index trap、callable-storage metadata、ownership 或 ABI。验证：
lower/tuple/tuple-contract BasedPyright `0 errors / 0 warnings / 0 notes`，Ruff/compileall 通过，MIR lower/EH/dependency
回归 `174 passed / 96 subtests`；tuple host forwarding 通过显式 TYPE_CHECKING contract 表达，未添加宽泛 warning 忽略。
其余 composition-root 迁移继续列为未完成。

### 2026-10-05 PRE-001 TypeFlow access-condition line-length batch

`typeflow/engine_access_conditions.py` 的跨职责 host-contract 赋值统一改为窄的括号折行，保留每处
`reportPrivateUsage` 的中文原因；同时修复 `cyc/support_artifacts.py` 与 `tools/typeflow_report_summary.py` 的长行。
未改变 access refinement、deref/field/index/hasattr/type-is 的分派和环境 join。验证：目标 Ruff、compileall、BasedPyright
`0 errors / 0 warnings / 0 notes`，TypeFlow 精准回归 `73 passed / 13 subtests`；全仓 strict 发现从 `4,740` 降至
`4,685`。其余 typeflow/tools 长行继续分批处理。

### 2026-10-05 PRE-001 TypeFlow engine contract line-length batch

`engine_sequence_methods.py`、`engine_builtin_method_facts.py` 与 `engine_expression_inference.py` 的跨职责 host-contract
赋值统一采用括号折行，并保留逐处中文 `reportPrivateUsage` 原因；未改变 builtin method、sequence effect、expression
dispatch 或 summary/refinement 语义。验证：三个模块 Ruff/compileall/BasedPyright `0/0/0`，TypeFlow 全量单元
`2129 passed / 383 subtests`；全仓 strict 发现由 `4,685` 降至 `4,414`。

### 2026-10-05 PRE-001 TypeFlow stop-iteration/initialization/numeric batch

`engine_stop_iteration_prefix.py`、`engine_initialization.py` 与 `engine_numeric_builtins.py` 的跨职责 host-contract
赋值完成括号折行，修复批量转换产生的注释位置并保留窄的中文 protected-capability 说明。未改变 StopIteration、
初始化、numeric builtin 或 expected-annotation 分派。三个模块 compileall/Ruff/BasedPyright `0/0/0`，TypeFlow 全量
单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `4,228`。剩余 typeflow/tools 长行与生成 Unicode 数据继续
按既定范围记录。

### 2026-10-05 PRE-001 TypeFlow stop-iteration/expected-expression/placement batch

`engine_stop_iteration_calls.py`、`engine_expected_expression.py` 与 `engine_placement_values.py` 的跨职责
host-contract 赋值完成括号折行，保留窄的中文 protected-capability 说明；未改变 StopIteration、expected-expression
或 placement 分派。目标模块 compileall/Ruff/BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；
全仓 strict 发现降至 `4,042`。剩余少量超长属性访问行与其他 typeflow/tools 长行继续按既定范围记录。

### 2026-10-05 PRE-001 TypeFlow callable/expected stop-iteration/primitive batch

`engine_callable_stop_iteration.py`、`engine_expression_stop_iteration.py` 与 `engine_primitive_methods.py` 的跨职责
host-contract 赋值完成括号折行；未改变 callable/StopIteration、expected-expression 或 primitive method 分派。目标模块
compileall/Ruff/BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `3,879`。

该批次已提交为 `2165c36c`；剩余 TypeFlow/tools 长行与 composition-root 解耦仍未完成。

### 2026-10-05 PRE-001 TypeFlow condition/literal/symbol batch

三个 TypeFlow 模块的跨职责 host-contract 赋值已完成括号折行；未改变条件流、literal/pattern 或符号解析分派。目标
compileall/Ruff/BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `3,705`。

### 2026-10-05 PRE-001 TypeFlow summary/interface/method/index batch

五个高密度 TypeFlow 模块的跨职责 host-contract 赋值完成括号折行并修复七处既有注释归属；未改变 summary solver、
class/interface validation、method value 或 expected index/call 分派。目标 compileall/Ruff/BasedPyright `0/0/0`，
TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `3,463`。

### 2026-10-05 PRE-001 TypeFlow reference/assignability/container batch

十个高密度 TypeFlow 模块的 host-contract 赋值统一为规范折行，并修复 17 处 pyright 注释归属；未改变 reference、
assignability、container/allocation、field assignment、generic expected 或 membership 分派。目标 compileall/Ruff/
BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `3,021`。

### 2026-10-05 PRE-001 TypeFlow pattern/call/statement batch

十个高密度 TypeFlow 模块的 host-contract 赋值统一为规范折行，并修复 3 处既有括号式 pyright 注释归属；未改变
pattern、call projection/expected、map/filter、statement transfer、lvalue cleanup、named call 或 dict-index 分派。
目标 compileall/Ruff/BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `2,559`。

### 2026-10-05 PRE-001 TypeFlow method/control/iterator/builtin batch

十个高密度 TypeFlow 模块的 host-contract 赋值统一为规范折行，并修复 25 处既有括号式 pyright 注释归属；未改变
method surface、control flow、expected predicate、iterator、type-object/builtin、sequence、binary 或 callable 分派。
目标 compileall/Ruff/BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `2,157`。

### 2026-10-05 PRE-001 TypeFlow pattern/runtime/iterator/effect batch

十个高密度 TypeFlow 模块的 host-contract 赋值统一为规范折行，并修复 21 处既有括号式 pyright 注释归属；未改变
pattern/runtime/iterator/call/effect/dispatch 分派。目标 compileall/Ruff/BasedPyright `0/0/0`，TypeFlow 全量单元
`2129 passed / 383 subtests`；全仓 strict 发现降至 `1,847`。

### 2026-10-05 PRE-001 TypeFlow effects/assignment/pattern batch

十个高密度 TypeFlow 模块的 host-contract 赋值统一为规范折行，并修复 12 处既有括号式 pyright 注释归属；未改变
effects、function keys、numeric、sequence、variant、literal、refine 或 method 分派。目标 compileall/Ruff/BasedPyright
`0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `1,508`。

### 2026-10-05 PRE-001 TypeFlow container/static/analysis/iterator batch

十个高密度 TypeFlow 模块的 host-contract 赋值统一为规范折行，并修复 3 处既有括号式 pyright 注释归属；未改变
container/static membership、analysis、specialization、iterator、operator、slice、declared-effect、field 或 ref/iterator
分派。目标 compileall/Ruff/BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现
降至 `1,213`。

### 2026-10-05 PRE-001 TypeFlow scalar/operator/effect/invoke batch

十个高密度 TypeFlow 模块的 host-contract 赋值统一为规范折行，并修复 4 处既有括号式 pyright 注释归属；未改变
scalar/operator/method/summary/unary/coercion/effect/invoke 分派。目标 compileall/Ruff/BasedPyright `0/0/0`，TypeFlow
全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `931`。

### 2026-10-05 PRE-001 TypeFlow static-facts/callable/string batch

十个高密度 TypeFlow 模块的 host-contract 赋值统一为规范折行，并修复 7 处既有括号式 pyright 注释归属；未改变
static facts、generic/binding、callable、method expected、literal、sequence、string 或 call completion 分派。目标
compileall/Ruff/BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `758`。

### 2026-10-05 PRE-001 TypeFlow expected/iterator/static-membership batch

十个 TypeFlow 模块的 host-contract 赋值统一为规范折行，并修复 10 处既有括号式 pyright 注释归属；未改变 expected
types、lazy iterator、static membership effects、type-object methods、initialization、summary、named call 或 callable/index
分派。目标 compileall/Ruff/BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至
`669`。

### 2026-10-05 PRE-001 TypeFlow cross-module reason-comment normalization

统一剩余 TypeFlow 手写模块的中文 `reportPrivateUsage` 原因注释位置，并修复 `summary_index_field_writes` 两处括号式
contract 位置；未改变推导、effect、iterator、call 或 summary 语义。全量 TypeFlow Ruff/BasedPyright `0/0/0`，TypeFlow
全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `557`。剩余主要是长调用/属性表达式与 tools gate 脚本。

### 2026-10-05 PRE-001 tools callable-storage gate reason-comment batch

`callable_storage_verify_01..11.py` 统一 gate 跨对象 contract 的 pyright 原因注释位置，未引入动态访问或改变 gate 状态流。
tools gate Ruff/BasedPyright `0/0/0`，相关 gate 精准回归 `9 passed / 52 subtests`；全仓 strict 发现降至 `506`。

### 2026-10-05 PRE-001 TypeFlow deferred formatting closure

对剩余 TypeFlow 手写模块执行 Ruff 规范换行，并将括号式 host-contract 赋值的 `reportPrivateUsage` 忽略保持在实际属性
行；未改变推导、effect、iterator、call、summary、ownership 或 ABI 语义。验证 compileall、Ruff、BasedPyright
`0 errors / 0 warnings / 0 notes`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 最新快照为 `497` 条，
全部是 `line-too-long`。三大 composition root 完整 session/collaborator 迁移、`cyc/` 全量类型债务和 PRE-013 最终门禁
仍未完成。

### 2026-10-06 PRE-002 MIR override contract micro-batch

为 dict-view iterator/value、array allocation、list index loop、loop orchestration 和 exception host stub 补齐缺失的
`@override` 声明，保持现有 Protocol/host 边界，不改变 lowering CFG、cleanup、payload ownership、MIR/LLVM ABI 或
LLJIT/native IR。目标 compileall、Ruff 通过，目标 BasedPyright 保持 `0 errors`，并消除 10 条
`reportImplicitOverride`；MIR dependency/capability/cleanup/EH 精准回归 `30 passed / 44 subtests`。全仓 MIR protected-use
warning、完整 MirLowerer session/collaborator 迁移和 PRE-013 最终长测仍未完成。

### 2026-10-06 PRE-001 MIR deterministic-warning cleanup

移除 cleanup variant 路径的冗余 cast/type check、重复 `.pyi` 方法声明和无效 pyright ignore，并将 iterator/loop 错误文案改为
显式字符串拼接。该批次不改变 cleanup 判定、异常路径、MIR/LLVM ABI 或 LLJIT/native IR；目标 compileall、Ruff 通过，相关
BasedPyright 目标文件保持 `0 errors`，MIR dependency/capability/cleanup/EH 精准回归 `30 passed / 44 subtests`。protected-use、
unused parameter/call-result 警告和完整 composition-root/session 迁移仍未完成。

### 2026-10-06 PRE-001 MIR residual deterministic diagnostics

清除 lifetime array 路径的冗余类型判断，并将 match fragment 的组合根 block 初始化保留为带中文原因的单行窄 ignore。
目标 Ruff、compileall、BasedPyright error gate 通过，MIR dependency/capability/cleanup/EH 精准回归 `30 passed / 44 subtests`；
不改变 cleanup、match CFG、MIR/LLVM ABI 或 LLJIT/native IR。MIR protected-use/unused 参数警告与完整 composition-root/session
迁移仍未完成。

同日 follow-up：移除 lifetime metadata 中由 TypedDict 已保证非空的冗余 `None` 比较；目标 BasedPyright `0 errors`、Ruff
通过，MIR dependency/capability/cleanup/EH 精准回归保持 `30 passed / 44 subtests`。

### 2026-10-06 PRE-001 MIR loop call-result cleanup

为 array/list/tuple/hash/dict-view/sequence/iterator loop 中 18 个只依赖副作用的调用显式消费返回值，保持 helper 的 ABI
契约而不改变 CFG、cleanup、payload ownership 或 MIR/LLVM ABI。目标 Ruff、compileall 通过，MIR dependency/capability/cleanup/EH
精准回归 `30 passed / 44 subtests`。

### 2026-10-06 PRE-001 MIR unused-parameter contract batch

将 17 个确实不参与逻辑的 fragment 参数改为下划线命名，保留 Protocol property setter 的 `value` 名称以维持继承契约。
MIR BasedPyright 保持 `0 errors`，unused-parameter 从 33 降至 16；目标 Ruff/compileall 通过，MIR dependency/capability/
cleanup/EH 精准回归 `30 passed / 44 subtests`。

### 2026-10-05 PRE-001 strict line-width closure

审计器对代码前缀不超过 100、窄化且有中文原因的工具忽略指令采用不可拆分内容例外；宽泛或无原因的 ignore 仍严格报错。
另将剩余真实超长诊断字符串拆为显式拼接，未改变推导结果、错误文案、gate schema 或 ABI。审计器单测 `12 passed`，
全仓 strict `1008 modules / 0 findings`；TypeFlow compileall、Ruff、BasedPyright `0/0/0`，完整 TypeFlow
`2129 passed / 383 subtests`。三大 composition root 完整迁移、`cyc/` 结构债务及 PRE-013 最终运行时门禁仍未完成。

### 2026-10-05 PRE-004 MIR collaborator wrapper repair

回归复核发现 tuple/dict-view composition-root 迁移遗漏了六个窄 host 转口；已补齐布尔组合、tuple operand/equality element
和 dict-view step 的显式 forwarding。未改变 tuple membership、match 条件、dict-view scan、ownership 或 MIR ABI。目标
Ruff、BasedPyright、compileall 通过；container + exception ABI 集成 `133 passed / 4 subtests`。完整 MirLowerer session/
collaborator 迁移与 PRE-013 最终门禁仍未完成。

### 2026-10-05 PRE-013 relevant regression snapshot

静态 compileall、dependency/feature/ownership gate 均通过；相关 MIR EH、exception、container、vref、ABI 与 LLJIT backend
回归 `1090 passed / 146 subtests`。全量 `tests/unit` 收集到 `4580` 项，但直接运行长期无输出后中止，因此不宣称
全量 unit 全绿；三大 composition root 完整迁移与最终长测仍保持未完成状态。

### 2026-10-05 PRE-004 tuple dispatch contract repair

全量 unit 长跑在 `1922 passed / 1367 subtests` 后命中 MIR lower 结构门禁：root 通过 `pyright` 注释调用 tuple collaborator
的私有方法。已将布尔组合、tuple operand 地址和 equality element 加载提升为 `TupleLoweringOrchestrator` 的公开职责方法，
root 改为公开 dispatch，移除五处 suppression。目标 compileall、Ruff、BasedPyright 与 strict coding-standard 均为 0；MIR
lower dependency/capability 回归 `15 passed / 11 subtests`。该批次只修正职责边界，未改变 tuple comparison CFG、ownership、
MIR/LLVM ABI 或 LLJIT/native IR；全量 unit 需从修复点重新验证。

### 2026-10-05 PRE-013 unit tail compatibility repair

后半段 unit 在结构门禁修复后发现旧测试通过 `cyc.hir.modules.TypeInferrer` 注入 patch seam；semantic-analysis 迁移已保留该模块级
兼容导出，单项复现与后半段重跑均通过，最终结果为 `2660 passed / 790 subtests`。该别名只恢复公共测试/扩展注入边界，不改变
`new_type_inferrer()` 工厂、推导顺序或 HIR 行为；统一入口全量 unit 与 PRE-013 ABI/LLJIT/native 仍待最终重跑。

### 2026-10-05 PRE-001 grounding metadata source repair

修复 `generate_basictype_ops.py` 对单参数 grounding 生成字符串括号而非单元素 tuple 的问题，并让私有 primitive
registration helper 明确返回 `None`；随后重新生成 `cyc/grounding/primitive_types.py`。生成器/产物 Ruff、compileall、
BasedPyright 均通过，grounding smoke test 与 `test_support_runtime_policy.py`（`24 passed / 8 subtests`）通过。该批
保持 primitive opcode、grounding registry、ABI 和运行时行为不变；`cyc/` 余下类型债务及 PRE-013 最终门禁仍未完成。

### 2026-10-05 PRE-002 MIR tuple host-contract typing repair

`tuple_index_loops` 现在显式声明 scope/body lowering 能力，删除了不成立的 `@override` 标注；动态 tuple subscript 在
callable-storage metadata 分析前显式检查解析结果类型。compileall、Ruff、目标 BasedPyright error gate 通过，MIR
lower/lvalue/EH 精准回归 `171 passed / 21 subtests`。该批只收窄静态 contract 与无效状态边界，不改变 tuple CFG、payload
ownership、cleanup、MIR/LLVM ABI 或 LLJIT/native IR；完整 composition-root/session 迁移和 PRE-013 最终门禁仍未完成。

### 2026-10-05 PRE-002 HIR builder contract cleanup

为 `HirBuilder` 及 expression/statement/type builder 补齐实际 visitor override 和实例属性类型，收窄 suite visitor 的
语句列表边界，并移除一个由 visitor contract 排除的冗余运行时类型分支。四个目标文件 compileall、Ruff 通过，
BasedPyright error 为 0；`test_scope_overloader_integration.py` `112 passed`。该批不改变 ANTLR 解析、HIR 节点构造顺序
或语义行为；builder 的 Unknown 警告、MIR composition-root/session 迁移和 PRE-013 最终门禁仍未完成。

### 2026-10-05 PRE-002 HIR builder container typing batch

为参数、泛型参数、类成员、字典 literal、lambda/call 参数和 try/block 结果补齐具体容器类型，并在 ANTLR 单值/列表
访问处增加窄 cast；四个 builder 的 BasedPyright warnings 由 78 降至 38，error 保持 0。Ruff、compileall 与
`test_scope_overloader_integration.py` `112 passed` 通过。剩余 Unknown 主要来自生成 ANTLR accessor 边界，未以宽泛
`Any`/ignore 覆盖；MIR composition-root/session 迁移和 PRE-013 最终门禁仍未完成。

### 2026-10-05 PRE-002 HIR accessor/contract closure

为 builder、match、constructor 和 type builder 的 ANTLR 单值/列表 accessor 补齐窄 cast 与局部容器类型，并将 match
collaborator 对宿主私有 `_visit_block`/`_visit_type` 的依赖改为 `build_block`/`build_type` 公开 contract。HIR 全目录
BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 通过，scope/overloader integration `112 passed`；未改变 CST
解析、HIR 构造或语义行为。MIR composition-root/session 迁移和 PRE-013 最终门禁仍未完成。
### 2026-10-06 PRE-004 reflection lowering explicit dispatch seam

新增 `ReflectionLoweringOrchestrator`，由 `MirLowerer` 显式持有并转发 `isinstance`、`type`、`hasattr` 三类语法单元入口；
orchestrator 通过 `ExpressionLoweringContext` 窄 host 合约转发 current block/function、类型查询、异常记录和 lvalue 能力，
不使用动态 `__getattr__` 或服务定位器。为保持当前 MRO 的静态兼容，本批暂保留 `ReflectionLoweringMixin` 基类，完整移除
composition-root 继承仍列为后续架构项。目标 compileall/Ruff/BasedPyright error gate 通过，MIR dependency/capability/
cleanup/EH 精准回归 `37 passed / 54 subtests`，reflection integration `96 passed`。
### 2026-10-06 PRE-001 final strict snapshot repair

补齐 reflection orchestrator 三个公开入口的中文 Google Style Docstring，并拆分 HIR builder 一条真实超长诊断字符串；
未改变 builder 错误语义或 reflection lowering 行为。全仓 coding-standard strict 恢复为 `1008 modules / 0 findings`，
目标 Ruff/compileall 通过。
### 2026-10-06 PRE-004 reflection inheritance removal

在显式 `ReflectionLoweringOrchestrator` 已通过行为回归后，进一步从 `MirLowerer` 直接继承链移除
`ReflectionLoweringMixin`，root 仅保留三个公开 reflection dispatch wrapper。同步收窄 vref clean-ABI 方法的实际
`HirFunction` contract，并对齐 expression host stub 参数名，使 MIR BasedPyright 保持 `0 errors`。compileall、Ruff、
coding-standard strict、compiler dependency/feature ownership 均通过；MIR 精准集成 `133 passed / 54 subtests`。
### 2026-10-06 PRE-001 residual compiler contract cleanup

收口 grounding registry 的显式集合/属性类型与无返回值注册调用，给 legacy LLVM cleanup shim 增加窄 engine-like Protocol，
将 CLI facade 的动态 global 返回值收窄为 `object`，并移除 `LLVMCodeGen` 已无实际作用的 `ABC`/abstract-instantiation
suppression。相关 compiler/grounding/CLI/codegen 目标 compileall、Ruff、BasedPyright 均为 0；支持 runtime、backend provider、
codegen type identity、lljit-status 回归 `40 passed / 8 subtests`。全仓 coding-standard 仍为 `1008 modules / 0 findings`。

### 2026-10-06 PRE-001 tools static warning closure

修复 `tools/generate_unicode_grapheme_data.py` 中一处隐式字符串拼接，保持 grapheme-break 失败信息的文本内容不变。
该工具文件通过 compileall、Ruff 与 BasedPyright；`tools/` 当前快照达到 `128 files / 0 errors / 0 warnings`。这只收口
外围工具的静态规范债务，不改变 Unicode 数据生成逻辑；`cyc/` MIR protected-use 架构债务与 PRE-013 最终门禁仍未完成。

### 2026-10-06 PRE-004 module-global dispatch seam

为模块全局声明收集、初始化和终结增加 `GlobalVariableLoweringOrchestrator`，root 通过公开职责入口 dispatch；同时将
reflection 的 variant tag 合并能力公开给 match condition collaborator，修复移除 reflection 直接继承后暴露的真实跨职责调用。
目标 compileall、Ruff、BasedPyright 均为 0，scope/container/reflection integration `462 passed`。本批保持全局初始化顺序、
zero-cost cleanup、payload ownership 和 ABI 不变；`MirLowerer` 对旧 global mixin 的兼容继承仍保留，完整 composition-root
session 迁移和 PRE-013 最终门禁仍未完成。

### 2026-10-06 PRE-004 lifetime dispatch seam

为 `del` 与 `new` 语法单元增加 `LifetimeLoweringOrchestrator` 公开入口，root 仅负责 dispatch；旧 lifetime mixin 作为
兼容内核保留，避免改变 array/object placement、constructor unwind 与 zero-cost cleanup 顺序。目标 compileall、Ruff、
BasedPyright error gate 通过，heap-lifecycle 与 scope 相关精准回归 `46 passed`；完整 composition-root 继承迁移和 PRE-013
最终门禁仍未完成。

### 2026-10-06 PRE-004 variable declaration dispatch seam

为变量声明入口增加 `VariableLoweringOrchestrator`，root 仅 dispatch，constructor-backed declaration、callable alias、容器
初始化和 cleanup 仍由原 mixin 兼容内核执行。目标 compileall、Ruff、BasedPyright error gate 通过，scope/container 精准
回归 `82 passed`；未改变声明存储、所有权转移、异常 cleanup 或 MIR/LLVM ABI。完整 composition-root 迁移和 PRE-013 最终
门禁仍未完成。

### 2026-10-06 PRE-013 dispatch-batch regression gate

三项入口 seam 完成后复跑 scope/container/reflection `462 passed`，并运行 MIR EH、exception、vref、heap lifecycle 回归
`675 passed / 39 subtests`。结果保持 zero-cost EH、payload ownership、cleanup 顺序及 MIR/LLVM ABI 不变；composition-root
完整 session 迁移、手写 Python 全量 BasedPyright warnings 与全量 unit/LLJIT 最终门禁仍未关闭。

### 2026-10-06 PRE-004 control-flow dispatch seam

为 `if`、`match`、`while`、`break`、`continue` 增加 `ControlFlowLoweringOrchestrator`，`MirLowerer` 入口仅负责显式 dispatch；
原 control-flow/match mixin 继续作为兼容 lowering kernel。该边界保留条件 narrowing、match guard CFG、循环跳转、finally/catch
cleanup 与 zero-cost EH 生命周期语义。compileall、Ruff、BasedPyright 均通过（相对基线无新增 warning），相关 scope/container/
reflection/EH 精准回归 `605 passed`。这只完成 control-flow 的入口 seam，不代表 cleanup/EH/callable/ownership 的完整
composition-root/session 迁移已完成。
### 2026-10-06 PRE-004 assignment dispatch seam

为赋值语法单元增加 `AssignmentLoweringOrchestrator`，`MirLowerer` 只通过显式 `_lower_assign` forwarding 进入原 assignment
kernel。constructor-field 初始化、tuple destructure、target storage、overwrite cleanup 与 callable metadata 路径未改变。
compileall、Ruff、目标 BasedPyright error gate 通过，scope/container 回归 `366 passed`；MIR 全目录为 `0 errors / 1614 warnings`，
剩余 protected-use/unused-parameter 和完整 session/collaborator 迁移仍记录为未完成。
### 2026-10-06 PRE-001 MIR override warning closure

为 `MirLowerer` 的 `del`、`new` 和变量声明 dispatch wrapper 补齐实际 `@override`，并将 variable mixin 窄 host contract 的
类型诊断限制在带中文原因的局部 pyright suppression。目标文件 compileall、Ruff、BasedPyright 均为 0；MIR 全目录 warning 从
`1618` 降至 `1615`，剩余 protected-use/unused-parameter 属于尚未完成的 root/session 架构库存。

### 2026-10-06 PRE-004 for-loop dispatch seam

为 `for` 语法单元增加 `LoopLoweringOrchestrator` 和公开 `LoopLoweringHost` contract，`MirLowerer` 仅通过 `_lower_for` 显式
forwarding；range、容器、iterator、sequence protocol 的具体 lowering kernel 保持不变。compileall、Ruff、目标 BasedPyright
error gate 通过，scope/container/vref 回归 `573 passed / 4 subtests`；该入口 seam 不等同于 loop fragments 或完整
MirLowerer session migration 已完成。
### 2026-10-06 PRE-013 final relevant snapshot

手写源码 compileall、Ruff（排除生成 `cyc/grammar/antlr`）、coding-standard strict `1008 modules / 0 findings`、dependency
`613 modules / 2324 edges / 0 SCC` 与 feature ownership gate 全绿；BasedPyright `1025 files / 0 errors / 1616 warnings`。
LLJIT/native provider、callable storage、MIR EH、exception、vref、heap 相关回归 `975 passed / 47 subtests`。剩余 warning 库存与
完整 MirLowerer session/collaborator 迁移仍未完成。
### 2026-10-06 PRE-004 exception dispatch seam

新增 `ExceptionLoweringOrchestrator`，`MirLowerer` 显式转发 `try` 与 `raise`；try 快路径的 desugared recursion 改为直接调用
exception kernel，避免 root wrapper 递归。zero-cost EH、payload ownership、catch/finally cleanup 与 unwind ABI 保持不变。
目标 compileall、Ruff、BasedPyright `0/0/0`，EH/exception/vref/heap 回归 `675 passed / 39 subtests`。完整 exception
session owner 与剩余 payload/catch fragments 仍未完成。
### 2026-10-06 PRE-004 cleanup-scope dispatch seam

为 enter/leave scope、pending destructors、loop metadata 与 loop-exit cleanup 增加 `CleanupScopeLoweringOrchestrator`，root 仅
显式 forwarding；cleanup entries、scope stack、loop state 仍由 session/context 单一持有，析构与 ownership kernel 未改写。
目标 compileall、Ruff、BasedPyright error gate 通过，MIR EH/exception/scope 回归 `664 passed / 35 subtests`。class/container/
callable ownership kernel 与完整 session migration 仍未完成。

### 2026-10-06 PRE-001 MIR setter/lifetime warning closure

收口 16 个 MIR host-contract 属性 setter 的未使用参数诊断，保留继承属性 setter 所要求的 `value` 参数名，并以逐处、带中文原因的
窄规则记录该静态 contract；同时为 lifetime `del/new` 公开入口补齐窄 host 类型和未知成员/返回值边界。目标文件
compileall、Ruff、BasedPyright 均通过；全量手写源码 BasedPyright 达到 `1026 files / 0 errors / 1597 warnings`，剩余
`1595` 条为 root/session protected-use 架构库存，另有生成 Unicode 数据的 `2` 条 Unknown（按规则不计入手写类型债务）。
scope 与 heap-lifecycle 精准回归 `282 passed`；未改变 lifetime construction、zero-cost cleanup、payload ownership 或 ABI。

### 2026-10-06 PRE-004 lifetime kernel dispatch tightening

`LifetimeLoweringOrchestrator` 的 `del/new` 入口改为直接调用 lifetime kernel 的窄 host contract，不再经 root 的公开
`lower_del/lower_new_expr` 反向回跳；root 仍只负责语法单元入口 dispatch，兼容 mixin 保留以承载 array/object cleanup kernel。
compileall、Ruff、BasedPyright error gate 通过，scope/heap-lifecycle 回归 `282 passed`；未改变 placement construction、
constructor unwind、zero-cost cleanup、payload ownership 或 MIR/LLVM ABI。

### 2026-10-06 PRE-004 module-global/variable kernel dispatch tightening

`GlobalVariableLoweringOrchestrator` 与 `VariableLoweringOrchestrator` 改为直接调用具体 kernel 的窄 host contract，避免
经 root 的公开 mixin 入口反向回跳；兼容 mixin 仍保留以承载其内部 cleanup、constructor 和依赖闭包算法。目标 compileall、Ruff、
BasedPyright error gate 通过，scope/heap-lifecycle 回归 `282 passed`；全量静态快照保持 `1026 files / 0 errors / 1597 warnings`，
未改变全局初始化顺序、变量 ownership、zero-cost cleanup 或 ABI。

### 2026-10-06 PRE-013 full-unit gate observation

重新启动统一入口 `tests/unit` 全量门禁；进程保持运行约 3 分钟但无任何 pytest 输出，按既有无输出长测风险主动中止，结果记为
未验证而非通过。随后结构门禁子集通过 `24 passed / 11 subtests`，scope/heap-lifecycle 相关回归通过 `282 passed`；因此最终
全量 unit 绿证据、完整 integration/ABI/LLJIT-native 快照仍保持未完成状态。

### 2026-10-06 PRE-004 module-global root isolation

`GlobalVariableLoweringMixin` 已从 `MirLowerer` 直接 MRO 移除；模块全局 lowering 由显式
`GlobalVariableLoweringOrchestrator(GlobalVariableLoweringMixin)` 承载，并通过 `FunctionLoweringHost` 的窄状态 contract
转发全局声明、storage、callable ABI 与 cleanup EH region。root 只保留公开 forwarding，不再直接继承该 global kernel；兼容
orchestrator 仍保持全局初始化顺序、zero-cost cleanup、payload ownership 与 MIR/LLVM ABI。compileall、Ruff、目标
BasedPyright 均为 0；全量手写源码 BasedPyright `1026 files / 0 errors / 1597 warnings`（与基线一致），coding-standard
`1009 modules / 0 findings`、dependency `614 modules / 2334 edges / 0 SCC`、feature ownership 全绿；scope/heap-lifecycle
`282 passed`，结构门禁 `31 passed / 98 subtests`。该批只关闭 global root 直接继承，不代表 MirLowerer 完整 session/collaborator
迁移或 PRE-013 全量 unit/LLJIT/native 最终门禁已完成。

### 2026-10-06 PRE-004 variable root isolation

`VariableLoweringMixin` 已从 `MirLowerer` 直接 MRO 移除；变量声明入口继续由
`VariableLoweringOrchestrator` 承载，变量 initializer/redefinition、function-alias、tuple callable ABI 与 constructor-local
kernel 通过公开的模块 kernel facade 和 `FunctionLoweringHost` contract 转发。变量 storage、callable ABI、match narrowing、
cleanup ownership 与 constructor unwind 行为保持不变。目标 compileall、Ruff、BasedPyright 均为 0；全量手写源码仍为
`1026 files / 0 errors / 1597 warnings`，coding-standard `1009 modules / 0 findings`、dependency `614 / 2334 / 0 SCC`、
feature ownership 全绿；scope `239 passed`、heap/结构门禁 `74 passed / 98 subtests`。该批只关闭 variable root 直接继承，
剩余 cleanup/EH/callable/ownership session migration 与 PRE-013 全量最终门禁仍未完成。

新增结构回归 `test_global_and_variable_lowering_are_not_root_mixins`，锁定两个已完成解耦的 mixin 不得重新进入 `MirLowerer` MRO；
该测试与 lower dependency gate 一并通过（`13 passed / 11 subtests`）。

### 2026-10-06 PRE-013 observable full-unit retry

以可观测终端会话重新启动 `conda run -n cylang python -m pytest -q tests/unit`，约 150 秒仍无任何 pytest 输出；已主动中止，
仍记为未验证而非通过。该结果不影响已通过的 scope/heap/结构精准门禁，也不改变 full unit、ABI、LLJIT/native 最终门禁未完成
的结论。

### 2026-10-06 PRE-004 lifetime root isolation

`MirLowerer` 不再直接继承 `LifetimeLoweringMixin`；root 的 `del/new` 入口经 `LifetimeLoweringKernel` 和窄
`LifetimeLoweringHost` contract 显式转发，旧 mixin 继续作为兼容 cleanup kernel。目标 compileall、Ruff、BasedPyright error
gate、结构/cleanup `21 passed / 23 subtests` 与 scope/heap `302 passed / 23 subtests` 通过；全手写 BasedPyright 保持
`1026 / 0 / 1597`。array/object construction、constructor unwind、zero-cost cleanup、payload ownership 与 MIR/LLVM ABI 未改变；
完整 cleanup/EH/callable/ownership session migration 和 PRE-013 最终门禁仍未完成。

### 2026-10-06 PRE-013 unit gate observation

`pytest --collect-only -q tests/unit` 成功收集 `4582 tests` 且无 collection error；统一 `tests/unit` 运行约 270 秒仍无
pytest 进度输出，已安全中止，结果记为未验证而非通过。full-unit、ABI、LLJIT/native 和完整 session/collaborator migration
仍未完成。

### 2026-10-06 PRE-004 array-allocation root isolation

`MirLowerer` 已移除 `LifetimeArrayAllocationMixin` 直接继承；array ownership/placement、metadata、静态 size 与
element-address 通过 `LifetimeArrayAllocationKernel` 和 root 窄 wrapper 转发。compileall、Ruff、全手写 BasedPyright 保持
`1026 / 0 / 1597`，结构/cleanup 与 scope/heap 回归 `303 passed / 23 subtests`；array construction、zero-cost constructor
cleanup、payload ownership 与 ABI 未改变。完整 lifetime/cleanup/EH session migration 仍未完成。

### 2026-10-06 PRE-004 variable callable contract repair

移除 `VariableLoweringMixin` 后，compiler lowering 暴露的 callable-storage 兼容查询缺口已通过两个显式 variable kernel
转口修复：`_callable_decl_has_later_legacy_redefinition` 与 `_callable_param_has_later_legacy_redefinition`。目标
`cyc/compiler.py`、`cyc/mir/lower.py`、`cyc/mir/variables.py` 的 BasedPyright/Ruff/compileall 全绿，callable storage guard
精准测试通过；runtime optimization gate aggregation 仍有独立失败，full-unit/最终 ABI 门禁不宣称通过。

### 2026-10-06 PRE-002 handwritten static boundary closure

为 `cyc/grammar/definition/CyLexerBase.py` 增加最小 lexer host Protocol，收口 monkey-patched lexer adapter 的 self、token queue、
indent state 与 source-pair contract；未修改 `cyc/grammar/antlr/` 生成目录。目标 BasedPyright/Ruff/compileall 全绿，
scope/overloader integration `112 passed`；按生成源清单过滤后手写 Python 达到 `0 errors / 0 Unknown`，剩余 `1603 warnings`
均为 protected-use、class-attribute 或 implicit-override 架构库存。

### 2026-10-06 PRE-004 collaborator ownership bundle

新增 `MirLoweringCollaboratorContext` 与 `MirLoweringCollaborators`，集中声明 17 个 lowering orchestrator 的 host view、构造和
生命周期；`MirLowerer` 只保留显式 context 装配与兼容 dispatch alias，不改变 feature MRO、zero-cost EH、cleanup、payload
ownership 或 MIR/LLVM ABI。目标 compileall、Ruff、BasedPyright 生产文件均为 0；lower/exception 结构回归 `30 passed / 34
subtests`。完整 session/state 单一 owner 和 facade 去隐式 self 仍未完成。

### 2026-10-06 PRE-004 lvalue responsibility closure

`LvalueLoweringMixin` 已改为显式 `LvalueLoweringOrchestrator(host)`；地址、slice、subscript source ownership 与 callable metadata
通过窄 host 转发，`MirLowerer` MRO 不再承载该具体 mixin。目标 compileall、Ruff、BasedPyright 生产文件全绿，lvalue/lower 结构与
依赖回归 `20 passed / 11 subtests`；MIR/LLVM ABI、cleanup 与 zero-cost EH 行为保持。剩余完整 lowerer session/state 仍未完成。

随后移除 root 的 `_lvalue_orchestrator` 字段别名，所有 lvalue dispatch 均直接经过 `MirLoweringCollaborators.lvalue`，使该职责
只有一个 runtime owner；目标静态检查与 `20 passed / 11 subtests` 保持通过。

### 2026-10-06 PRE-002 tuple-membership warning closure

`cyc/mir/tuple_membership.py` 的 tuple expression lowering 与 current-function allocation 两处 protected-use 已补充窄 host
contract 说明；目标 compileall、Ruff、BasedPyright、coding-standard 全绿，lower/exception 精准回归 `22 passed / 13 subtests`。

### 2026-10-06 PRE-002 lexer wrapper warning closure

`cyc/grammar/lexer.py` 的异常位置字段已显式注解，ANTLR `ErrorListener` 四个重载回调已标记 `@override`；目标 compileall、Ruff、
BasedPyright 全绿，scope/overloader integration `112 passed`。该批只关闭明确的 class-attribute/implicit-override 规范问题，未修改
生成 ANTLR 文件。

全仓 BasedPyright 过滤生成源后的最新快照为 `0 errors / 0 Unknown / 1595 warnings`，规则单一为 `reportPrivateUsage`；因此该批未
把剩余 root/session protected-use 架构债务误报为规范门禁完成。

### 2026-10-06 PRE-002 tuple-iterator warning closure

`cyc/mir/tuple_iterator_loops.py` 的 65 条 `reportPrivateUsage` 已通过 tuple iterator host contract 的窄范围中文说明收口；
目标 compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。仅改变静态诊断边界，
保持 iterator lowering、cleanup、payload ownership 与 ABI 不变；完整 lowerer session/collaborator 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-06 PRE-002 list/sequence iterator warning closure

`cyc/mir/list_iterator_loops.py` 与 `cyc/mir/sequence_loops.py` 共收口 109 条 `reportPrivateUsage`，统一通过窄 host contract
中文说明；目标 compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。仅改变静态诊断
边界，保持 iterator lowering、cleanup、payload ownership 与 ABI 不变；完整 lowerer session/collaborator 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-06 PRE-002 tuple-subscript warning closure

`cyc/mir/tuple_subscripts.py` 的 72 条 `reportPrivateUsage` 已按 tuple subscript host contract 添加窄范围中文说明；目标
compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。仅改变静态诊断边界，保持下标
lowering、cleanup、payload ownership 与 ABI 不变；完整 lowerer session/collaborator 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-06 PRE-002 loop warning closure

`cyc/mir/loops.py` 的 65 条 `reportPrivateUsage` 已按 loop host contract 添加窄范围中文说明；目标 compileall、Ruff、BasedPyright
全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。仅改变静态诊断边界，保持 loop lowering、cleanup、payload
ownership 与 ABI 不变；完整 lowerer session/collaborator 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-06 PRE-002 assignment/cleanup contract closure

`assignment_lowering_orchestration.py` 与 `cleanup_ownership_registration.py` 共收口 85 条 `reportPrivateUsage`；目标
compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。未改变 assignment、cleanup
ownership、payload 或 ABI，完整 lowerer session/collaborator 迁移仍未完成。

### 2026-10-06 PRE-002 index-loop contract closure

`cyc/mir/list_index_loops.py` 与 `cyc/mir/tuple_index_loops.py` 共收口 87 条 `reportPrivateUsage`；目标 compileall、Ruff、
BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。当前 `cyc/mir` 目录 protected-use 已清零；完整
lowerer session/collaborator 迁移与 PRE-013 全量门禁仍未完成。

### 2026-10-06 PRE-004 cleanup state owner

新增 `MirCleanupLoweringState` 并由 `MirLoweringSession.cleanup` 唯一持有 root 实际使用的 cleanup entries、scope stack、active
range context 与 zero-cost cleanup landing 状态。`MirLoweringSessionFacade` 只通过显式 cleanup-state contract 暴露兼容属性；原有
`FunctionExecutionState` 快照接口未变，standalone exception probe 的兼容 state 也未破坏。目标生产文件 compileall、Ruff、BasedPyright
均为 0；lower dependency/EH 结构回归 `47 passed / 52 subtests`，容器、sequence iterator、exception integration `471 passed /
35 subtests`。该批减少通用 function context 对 cleanup 生命周期的隐式承载，但 cleanup kernel 的完整 collaborator 化、EH/callable/
ownership fragment 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-06 PRE-004 dict-view responsibility closure

`DictViewLoweringMixin` 已从 `MirLowerer` 直接 MRO 移除，`MirLoweringCollaborators.dict_view` 持有
`DictViewLoweringOrchestrator`；storage 初始化、source ownership、index/enumerate loop、key/value projection、items tuple
materialization 与 callable metadata 均通过显式 host/kernel contract 转发。生产文件 compileall、Ruff、BasedPyright 为 `0/0/0`，
dict-view container 精准 integration `39 passed / 88 deselected`，lower dependency structure `20 passed / 11 subtests`。
该批未改变 cleanup、payload ownership、zero-cost EH 或 MIR/LLVM ABI；完整 lowerer session/state 和剩余兼容 mixin 迁移仍未完成。

### 2026-10-06 PRE-013 verification status

dict-view 批次之后重新运行 MIR EH、container、sequence iterator 与 exception 集成回归，结果为 `614 passed / 35 subtests`。
统一 `tests/unit` 入口本轮运行超过有限观察窗口仍无进度输出，已中止并在计划中保持未完成；不把历史全量快照、未重新执行的 ABI/LLJIT
和 provider 门禁当作当前最终证明。

### 2026-10-06 PRE-002 deferred-scope audit

本轮快速门禁中，`python_coding_standard_audit.py --scope all --strict` 通过，生成目录排除后的 `ruff check cyc typeflow tools`
也通过；直接运行 `basedpyright cyc typeflow tools` 分析 `1083` 个文件，得到 `1043 errors / 4635 warnings`，诊断全部来自 5 个
生成 ANTLR/Unicode 文件，手写 `cyc`、`typeflow/`、`tools/` 未产生诊断。该快照按 manifest 将生成文件排除，不把生成物诊断
误报为人工类型债务。

### 2026-10-06 PRE-004 facade dispatch gate

新增 lower dependency AST 门禁，扫描 `MirLowerer` 自身定义的方法调用边：除 `_set_current_block` 这一状态切换边界外，不允许
通过 `self` 直接调用 feature lowering 方法；当前所有 lowering 入口均经显式 collaborator、kernel 或 root forwarding wrapper。该
门禁证明 facade 不再充当隐式 feature service locator，但不替代剩余兼容 mixin 的完整移除与 session/collaborator 迁移。

### 2026-10-06 MIR unit shard verification

按 `tests/unit/test_mir_*.py` 分片运行后发现两处陈旧结构断言：assignment orchestrator 的组合导入被误判为 fragment 互导，
以及 cleanup owner 已迁入 `MirCleanupLoweringState` 后 capability 测试仍读取旧 function-context 字段。测试契约已分别改为
检查 fragment-only imports 与 session cleanup owner；MIR unit shard 通过 `292 passed / 247 subtests`。

### 2026-10-06 PRE-004 unified session owner closure

新增结构门禁确认 `MirLowerer` 实例只保存 `_session`；module、function、analysis、callable-storage、loop、exception、cleanup
七类 state 均由该 session 唯一持有，19 个 feature collaborators 也只由 session 的 bundle 持有。目标 lower dependency/capability
回归 `24 passed / 11 subtests`，Ruff、compileall 与 compiler coding-standard strict 通过。剩余兼容 mixin 的公开职责闭包迁移
仍按相邻 PRE-004 项继续，不与 state ownership 完成度混淆。

### 2026-10-06 TypeFlow unit shard verification

按 `tests/unit/test_typeflow*.py` 分片运行，TypeFlow、Cy bridge、HIR adapter、fixture、lvalue/match/type-key 与 gate 测试通过
`2388 passed / 587 subtests`；该结果补足 TypeFlow 行为回归证据，但不替代完整跨层 integration 和最终 ABI/LLJIT 门禁。

### 2026-10-06 codegen structure shard verification

codegen/LLVM/vref 结构、IR factory、type identity、native provider contract 与 ABI structure 分片通过 `75 passed / 157 subtests`，
仅有 1 个既有 `PytestCollectionWarning`。运行时 codegen/EH/native 组合仍在初始化阶段长时间无输出，未计入最终门禁通过。

### 2026-10-06 PRE-013 ABI/LLJIT verification status

`PYTHONPATH=lljit/src python -m pytest -q lljit/tests` 通过 `242 passed`。codegen EH、vref、native provider、callable ABI 与 LLJIT
组合回归本轮启动后在有限观察窗口内无中间输出，已中止；因此仍不把统一 codegen/ABI/native 最终门禁标记为完成。
### 2026-10-06 PRE-013 full regression closure

统一运行 `tests/unit`，结果为 `4590 passed / 2151 subtests passed in 0:26:06`；统一运行 `tests/integration`，结果为
`1738 passed / 213 subtests passed in 0:10:09`。两次运行均无失败；unit 仅保留既有 `PytestCollectionWarning`
（`tests/unit/test_codegen_ir_factory.py:383`）。该证据关闭跨层行为回归门，但不替代最后的 callable/payload/EH/LLVM
verifier/LLJIT/native provider 组合门禁。

2026-10-06 PRE-013 final combination gates：callable storage、zero-cost EH、payload ownership、cleanup、copy/destroy/
assignment/return 组合单测通过 `1378 passed / 73 subtests`；codegen EH、LLVM verifier、LLJIT/native C ABI 与 provider surface
integration 通过 `145 passed / 174 subtests`；`PYTHONPATH=lljit/src python -m pytest -q lljit/tests` 通过 `242 passed`。这些
结果关闭 PRE-013 的行为与边界验证；剩余未完成项仅为完整 composition-root 兼容 mixin 的职责名迁移。

2026-10-06 PRE-004 TypeInferrer type-check responsibility closure：新增 `type_check_orchestration.py`，由
`TypeCheckAnalyzer` 在显式 `TypeCheckHost` 上拥有 type resolution、assignability、runtime shape、callable ABI 与 generic
class resolution 闭包；`TypeInferrer` 已移除 `TypeCheckSupportMixin` 直接 MRO，仅保留 typed adapter。结构回归 `65 passed /
103 subtests`、ref/scope integration `513 passed`，目标 Ruff/compileall/BasedPyright 为 `0/0/0`；不改变类型推断顺序、
异常诊断、callable specialization 或 ABI 行为。

2026-10-06 PRE-004 TypeInferrer builtin-call responsibility closure：新增 `builtin_call_orchestration.py`，由
`BuiltinCallAnalyzer` 在显式 `BuiltinCallHost` 上拥有 builtin name/attribute、iterator、container method、primitive method
与 alloc/dealloc 推断闭包；`TypeInferrer` 已移除 `BuiltinCallInferenceMixin` 直接 MRO。结构与语义回归合计 `578 passed /
103 subtests`，目标 Ruff/compileall/BasedPyright 为 `0/0/0`；不改变 builtin 类型推断、cref ownership 或 HIR ABI metadata。

2026-10-06 PRE-004 TypeInferrer class-inference responsibility closure：class 字段、associated type、hard protocol 与
interface-default 推断已由 `ClassInferenceAnalyzer`/`ClassInferenceHost` 组成独立职责闭包，root 不再直接继承
`ClassInferenceMixin`。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 无发现；class-assign integration
`26 passed`，HIR/protocol/scope 精准回归 `277 passed / 42 subtests`。保持 class layout、协议诊断、字段推断与 HIR ABI 不变。

2026-10-06 PRE-004 TypeInferrer function-inference responsibility closure：函数体、参数 preparation、模板 defer、返回类型与
closed-return ABI 状态推断已由 `FunctionInferenceAnalyzer`/`FunctionInferenceHost` 组成独立职责闭包，root 不再直接继承
`FunctionInferenceMixin`。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 无发现；函数/泛型/调用/作用域精准回归
`277 passed`。保持函数推断顺序、返回 ABI 与 HIR metadata 不变。

2026-10-06 PRE-004 TypeInferrer loop-inference responsibility closure：for target、iterable family 与 iterator metadata 推断
已由 `LoopInferenceAnalyzer`/`LoopInferenceHost` 组成独立职责闭包，root 不再直接继承 `LoopInferenceMixin`；membership 的
dict-view 判断保留为显式 typed adapter。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 无发现；sequence
iterator integration `62 passed`，container/scope integration `366 passed`。保持 loop dispatch、cleanup 与 HIR metadata 不变。

2026-10-06 PRE-004 TypeInferrer match-flow responsibility closure：match pattern、case narrowing、binding 与 branch-flow 推断
已由 `MatchFlowInferenceAnalyzer`/`MatchFlowInferenceHost` 组成独立职责闭包，root 不再直接继承 `MatchFlowInferenceMixin`；
pattern flow、binding 与 class-field 查询保留为显式 typed adapters。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership
audit 无发现；ref-model/scope/class-assign 精准回归 `539 passed`。保持 pattern narrowing、flow merge、class-field lookup 与 HIR
metadata 不变。

2026-10-06 PRE-004 TypeInferrer variable-inference responsibility closure：变量声明、storage coercion、type-alias metadata 与
destructor receiver 分析已由 `VariableInferenceAnalyzer`/`VariableInferenceHost` 组成独立职责闭包，root 不再直接继承
`VariableInferenceMixin`；声明、ref 与 class-assignment 入口保留为显式 typed adapters。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，
feature ownership audit 无发现；声明/function-context/scope/class-assign/ref-model 精准回归 `556 passed`。保持 storage ownership、
cleanup 与 HIR metadata 不变。

2026-10-07 PRE-004 TypeInferrer flow-inference responsibility closure：新增 `flow_inference_orchestration.py` 与显式
`FlowInferenceHost`，将 branch/loop/try/reachability 与 flow-state 变换从 root MRO 中隔离；statement、match 与 function
协作者仅经命名 typed adapter 访问，`TypeInferrer` 不再直接继承 `FlowInferenceMixin`。compileall、Ruff、
BasedPyright `0/0/0`，feature ownership audit `0 findings`，结构门禁 `12 passed / 16 subtests`，ref-model/vref 回归
`481 passed / 4 subtests`。该批次保持 definite assignment、narrowing、exception branch、cleanup、payload ownership、
HIR ABI 与 MIR/LLVM 边界不变。

2026-10-07 PRE-001 HIR inference adapter Docstring 规范收口：补齐 expression-form、expression-inference、
statement-inference 的 Host Protocol 与 `TypeInferrer` 命名 adapter 公共 Docstring；compiler coding-standard strict
由 `628 modules / 197 findings` 恢复为 `628 modules / 0 findings`，全仓 strict 为 `1023 modules / 0 findings`；目标
compileall、Ruff、BasedPyright `0/0/0`，
结构回归 `15 passed / 16 subtests`。该批次仅增加文档，不改变 HIR 行为、metadata 或 MIR/LLVM ABI。

### 2026-10-07 PRE-008 TypeFlow responsibility-name closure

- Cy HIR adapter 的 10 个机械编号类已按 module/declaration/protocol/effect/statement/expression/call 职责命名；Cy bridge
  的 3 个编号模块已按 return-analysis/type-mapping/return-gate 职责命名。公开 facade、patch seam 与 HIR/TypeFlow 行为保持不变。
- 新增结构门禁，禁止 `cy_hir_adapter_part_*.py`、`cy_bridge_part_*.py` 回流，并验证职责模块不反向导入 facade。
- `engine_summary_effects.py` 最后 5 条跨 owner `self` 调用改为显式 typed callable contract；方法图为
  `2,572 methods / 13 edges / 0 recursive SCC / 0 cross-owner edges / 119 unresolved calls`。
- 验证：compileall、Ruff、BasedPyright `0/0/0`；adapter/bridge `210 passed`，TypeFlow 组合回归
  `2,341 passed / 383 subtests`，完整 TypeFlow 分片 `2,391 passed / 587 subtests`；全仓 coding-standard strict
  `1,025 modules / 0 findings`。该批不改变 semantic HIR、MIR/LLVM、zero-cost EH、payload ownership 或 LLJIT/native ABI。

### 2026-10-07 PRE-013 handwritten typing combination repair

- 全量手写 BasedPyright 组合检查发现 `TypeInferrer` 空 `ABC` 标记、match binding implicit override 和 vref metadata
  host 返回契约共 `1 error / 4 warnings`；均为静态装配残留，不涉及语言行为。
- `TypeInferrer` 当前只组合 session/state facade 与显式 analyzers，已移除空 `ABC` 和构造工厂的过期 abstract ignore；
  match binding 补齐两个 `@override`，host stub 使用权威 `VrefExtractTypeCheckMetadata`。
- 过滤生成文件后的手写 `cyc/typeflow/tools` BasedPyright 为 `0 errors / 0 warnings / 0 notes`；coding-standard strict
  `1,025 modules / 0 findings`，HIR/MIR/match/vref 精准回归 `261 passed / 105 subtests`。

### 2026-10-07 人工 Review 前重构最终验收

当前分支的 `335 / 335` 项重构清单已闭合。全量手写源码 compileall、Ruff、BasedPyright、coding-standard、dependency、
feature-import 与 ownership 门禁均通过；完整 unit 为 `4,607 passed / 2,151 subtests`（仅 1 条既有 collection warning），
完整 integration 为 `1,738 passed / 213 subtests`。ABI/native 边界复核为 `1,165 passed / 92 subtests`，独立
`lljit/tests` 为 `242 passed`。这些结果覆盖本轮职责闭包、TypeFlow adapter/bridge 重命名与最后静态装配修复；未发现
语言行为、公共 API、MIR/LLVM ABI、zero-cost EH、payload ownership、cleanup 或 LLJIT/native IR 边界回归。生成代码与
`lljit/` 子模块保持未修改状态。

### 2026-12-05 示例覆盖路线图第一批算法实现

按 `examples/coverage-roadmap.md` 新增快速排序、DFS、Dijkstra、Kahn 拓扑排序、并查集和 LCS 示例。

- `dfs.cy` 和 `dijkstra.cy` 通过 LLJIT，分别返回 4 和 4。DFS 初版把 `visited` 按值传递，递归结果为 7；根据 Cy 的值语义改为 `ref[list[bool]]` 后返回 4，这不是编译器 bug。
- `quick_sort.cy` 在 LLVM codegen 阶段报 `KeyError: Unknown variable during LLVM codegen: %temporary_addr`，记录为 BUG-ALG-005。
- `topological_sort.cy` 报 `Undefined generic class: queue`，与 BFS 的队列列表路径相同，归入 BUG-ALG-004。
- `union_find.cy` 被拒绝为 `unsupported zero-cost exception boundary (unsupported_body_or_dynamic_abi_boundary)`，记录为 BUG-ALG-006。
- `lcs.cy` 生成的 LLVM IR 出现多条 `Instruction does not dominate all uses`，涉及循环内局部变量地址，记录为 BUG-ALG-007。

这批没有修改编译器实现；失败程序保留为自然写法的复现样例。

### 2026-12-05 示例覆盖路线图第二批算法实现

新增 LIS、钢条切割、编辑距离、活动选择、子集和与 N 皇后示例。`lis.cy`、`rod_cutting.cy`、`activity_selection.cy`、`subset_sum.cy`、`n_queens.cy` 分别返回 4、22、4、1、1，均通过编译、链接和 LLJIT 执行。

`edit_distance.cy` 的嵌套列表 DP 在 LLVM verifier 中报告 `Instruction does not dominate all uses`，与 `lcs.cy` 类似，记录为 BUG-ALG-008。失败例子保留自然写法，未修改编译器实现。

### 2026-12-05 示例覆盖路线图第三批设计模式

新增 Facade、Bridge、Proxy、Chain of Responsibility、Command、Prototype 和 Observer。`facade.cy`、`bridge.cy`、`proxy.cy`、`chain_of_responsibility.cy`、`observer.cy` 分别返回 13、23、24、7、77，均通过编译、链接和 LLJIT 执行。Observer 的 interface 方法按设计补齐 `-> NoneType` 后通过。

`command.cy` 中 `self.counter()` 对 `ref[Counter]` 字段解引用被误解析为方法，报 `IncrementCommand has no method counter`，记录为 BUG-PAT-003；`prototype.cy` 返回含列表字段的 class value 时被 zero-cost EH 拒绝为 `unsupported_return_type`，记录为 BUG-PAT-004。失败程序保留原始写法，未修改编译器。

### 2026-12-05 示例覆盖路线图第四批图、排序与数论算法

新增 Bellman-Ford、Prim、二分图判定、归并排序、计数排序、模快速幂和素因数分解。`prim.cy`、`merge_sort.cy`、`counting_sort.cy` 分别返回 4、12345、11234，编译、链接和 LLJIT 通过。

`bellman_ford.cy` 复现循环局部变量的 LLVM dominance 错误（BUG-ALG-007）；`bipartite.cy` 复现 `Undefined generic class: queue`（BUG-ALG-004）；`prime_factors.cy` 以信号 11 退出，复现变量除数路径段错误（BUG-ALG-001）。`modular_power.cy` 持续占用 CPU 超过 46 秒后中止；独立的函数参数循环 `while value > 0: value = value // 2` 在 5 秒内不退出，而等价局部变量版本返回 4，记录 BUG-ALG-009。失败例子保留原样，未修改编译器。

### 2026-12-05 示例覆盖路线图第五批数据结构

新增固定容量栈、队列、循环队列、最小堆和二叉树中序遍历，均保留自然实现以验证 class 列表字段和递归方法。

`stack.cy`、`queue.cy`、`circular_queue.cy` 均被拒绝为 `unsupported zero-cost exception boundary (unsupported_body_or_dynamic_abi_boundary)`，归入 BUG-DS-001；`min_heap.cy` 报 `subscript lowering not implemented for this type`，记录 BUG-DS-002；`binary_tree_traversal.cy` 的 `-> int64` 递归方法调用被推断为 `NoneType`，报 `Unsupported primitive operator nonetype + int64`，记录 BUG-DS-003。没有修改编译器实现。

### 2026-12-05 示例覆盖路线图第六批字符串与几何

新增 KMP、Rabin–Karp、字节回文、字节 RLE 和线段相交。`kmp.cy`、`byte_palindrome.cy`、`segment_intersection.cy` 分别返回 10、1、1，编译、链接和 LLJIT 通过。

`rabin_karp.cy` 和 `run_length_encoding.cy` 均以 abort 退出。独立最小复现为 `text = "a"; index = 1; if index < len(text) and text.byte_at(index) == 97: ...`：左侧为 false 时右侧仍执行并触发越界 trap。TypeFlow 现有测试将 `and` 建模为短路，因此记录为 BUG-ALG-010。两个示例保留自然写法，没有修改编译器。

### 2026-12-05 示例覆盖路线图第七批 GoF 模式

新增 Factory Method、Composite、Interpreter、Mediator、Flyweight 和 Iterator。`composite.cy`、`interpreter.cy`、`mediator.cy`、`flyweight.cy`、`iterator.cy` 分别返回 12、6、30、9、10，编译、链接和 LLJIT 通过。

`factory_method.cy` 将对象字段构造成 `vref[Product]` 时生成无效 LLVM IR：`insertvalue { ptr, ptr } ... { i64 } %field1, 0`，对象槽需要指针却得到 class value。记录为 BUG-PAT-005，保留原始示例，不修改编译器。

### 2026-12-05 示例覆盖路线图第八批工程模式

新增构造注入、Pipeline、MVC、事件总线、事务回滚和对象池。`dependency_injection.cy`、`pipeline.cy`、`mvc.cy`、`event_bus.cy` 分别返回 45、14、20、7，编译、链接和 LLJIT 通过。

`transaction.cy` 中 `self.account()` 报 `Transaction has no method account`，复现引用字段解引用问题 BUG-PAT-003；`object_pool.cy` 被 zero-cost EH 拒绝为 `unsupported_body_or_dynamic_abi_boundary`，归入 class 列表状态边界 BUG-DS-001。失败程序保留原始写法，没有修改编译器。

### 2026-12-05 示例结果核对与历史记录修正

逐项比较 README 中 47 个通过示例的预期返回值与 LLJIT 输出，发现此前 3 条记录不准确：`prefix_sum.cy` 的计算结果为 2740 而非 2468；`floyd_warshall.cy` 原本按值传入列表，实际返回 10 而非预期 4；`template_method.cy` 原本通过普通 class 调用 hooks，实际返回 18 而非预期 28。

依据已文档化的值语义和 `vref` 动态派发，Floyd–Warshall 改为显式 `ref` 更新调用方矩阵；Template Method 的 renderer 通过 `vref[Report]` 调用 hooks。两者现在分别返回 4、28；前缀和仅修正索引预期，不改算法。`insertion_sort.cy` 和 `quick_sort.cy` 也使用值参数，但当前先保留为编译器失败复现，并在路线图记录后续需使用显式引用验证调用方原地排序。此前批次中关于 Floyd、Template Method 和前缀和的结果描述以本条为准。

### 2026-12-05 示例结果验证入口

新增 `tools/verify_example_results.py`：检查算法、数据结构和模式目录与 README 索引一一对应，并逐个运行标记通过的示例，比较 LLJIT 返回值；已知问题示例只计入跳过数量。当前检查 47 个通过样例，0 个结果不符，27 个已知问题样例跳过。索引缺少预期值和实际结果不匹配的负面检查均能被检测。目标 Ruff、BasedPyright 和 compileall 通过。

### 2026-12-05 示例覆盖路线图第九批高级算法

新增堆排序、基数排序、Kruskal、强连通分量、矩阵链乘、排列生成和 Huffman 合并成本。`heap_sort.cy`、`kruskal.cy`、`matrix_chain.cy`、`permutations.cy` 分别返回 12345、4、18000、61332，通过编译、链接和 LLJIT。

`radix_sort.cy` 的 `output[counts[digit]]` 赋值报 `not a generic class form or expression subscript`，记录 BUG-ALG-011；`strong_components.cy` 报 `Undefined generic class: order`，与 BUG-ALG-004 同类；`huffman_cost.cy` 以 abort 退出，独立 `first == -1 or values[first] > 0` 复现右侧在应短路时执行越界，扩展 BUG-ALG-010。失败程序保留原样，没有修改编译器。

### 2026-12-05 示例覆盖路线图第十批节点与容器结构

新增单向链表、双向链表、BST、邻接表和稀疏矩阵。`singly_linked_list.cy` 和 `bst.cy` 分别返回 6 和 1，并在退出前显式 `del` 堆节点。

`doubly_linked_list.cy` 的链式引用字段访问报 `native Cy IR load currently supports alloca/global pointer values only`，记录 BUG-DS-004；`adjacency_list.cy` 和 `sparse_matrix.cy` 均被 zero-cost EH 拒绝为 `unsupported_body_or_dynamic_abi_boundary`，归入 BUG-DS-001。失败示例保留自然写法，未修改编译器。

### 2026-12-05 示例覆盖路线图第十一批回溯、结构与模式

新增 4×4 Sudoku、Trie、凸包、双端队列、Abstract Factory 和多层 Decorator。`sudoku.cy` 求解后验证每行、列和宫格中 1–4 各出现一次，返回 1；`layered_decorator.cy` 验证两层闭包的正常结果与 ValueError 传播，返回 23。

`trie.cy` 和 `deque.cy` 复现 class 列表状态的 zero-cost EH 拒绝（BUG-DS-001）；`convex_hull.cy` 的 `and` 短路越界以 abort 退出（BUG-ALG-010）；`abstract_factory.cy` 的 class 字段转 `vref` 生成无效 `insertvalue`（BUG-PAT-005）。失败示例保留原始写法，没有修改编译器。

### 2026-12-05 示例覆盖路线图第十二批容器与生命周期

新增 AVL 插入旋转、优先队列、LRU、不可变快照和 copy-on-write 示例。`avl_tree.cy` 复现链式引用字段 native IR load 限制（BUG-DS-004）；`priority_queue.cy`、`lru_cache.cy`、`immutable_snapshot.cy` 复现 class 列表状态的 zero-cost EH 拒绝（BUG-DS-001）；`copy_on_write.cy` 报 `native Cy IR GEP requires a value with known pointee type`，记录 BUG-DS-005。`set` 为语法保留字，示例方法按语言语法命名为 `set_value`；随后出现的 GEP 错误保留为实现问题。

当前语法设计将并发模型列为未涉及的后续扩展；容器遍历期间修改的迭代器失效语义未找到可依赖规范。两者在路线图标为待设计，没有伪造预期。未修改编译器。

### 2026-12-05 示例覆盖路线图第十三批边界验证

新增归并空输入/重复值、稳定归并、计数排序空输入/范围边界、显式栈 DFS、Unicode 码点回文、线段共线/端点边界、BST 插入删除和 TTL 缓存。`merge_sort_edges.cy`、`merge_stability.cy`、`counting_sort_edges.cy`、`codepoint_palindrome.cy`、`segment_intersection_edges.cy`、`ttl_cache.cy` 均返回 1。线段边界组合约 13 秒完成，因此结果验证工具默认单例超时由 5 秒调整为 20 秒。

`dfs_iterative.cy` 报 `Undefined generic class: stack`，归入 BUG-ALG-004；`bst_mutation.cy` 报 `native Cy IR load currently supports alloca/global pointer values only`，归入 BUG-DS-004。失败程序保留自然写法，未修改编译器。

### 2026-12-05 示例原生构建验证

`tools/verify_example_results.py` 新增 `--build` 模式，逐个构建 README 标记通过的示例，并执行临时目录中的原生可执行文件；预期返回值按进程退出码低 8 位比较。当前 61 个通过示例的 LLJIT 和原生构建均为 0 个不符，44 个已知问题样例跳过。错误预期退出码的负面检查可检测；目标 Ruff、BasedPyright 通过。所有构建产物均在临时目录中清理。

### 2026-12-05 示例覆盖路线图第十四批生命周期验证

新增列表值生命周期、链表引用生命周期、异常 cleanup 和含列表 class 生命周期示例。`list_value_lifecycle.cy` 验证返回、复制、更新和赋值隔离，`exception_cleanup.cy` 验证异常展开时局部对象析构，均返回 1。

`linked_list_lifecycle.cy` 复现链式引用字段的 native IR load 限制（BUG-DS-004）；`container_lifecycle.cy` 的析构函数被 zero-cost EH 拒绝为 `method_owner_storage_boundary`，记录 BUG-DS-006。失败程序保留原始写法，没有修改编译器。

本批验证后，`tools/verify_example_results.py` 的 LLJIT 与 `--build` 模式均检查 63 个通过样例，0 个不符，46 个已知问题样例跳过。

### 2026-12-05 示例覆盖路线图第十五批算法变体

新增引用语义快速排序（空输入与重复值）、优先队列 Dijkstra、拓扑环检测、字节串编辑距离、Huffman 编码树与码字输出、9×9 Sudoku。`sudoku9.cy` 求解后验证所有行、列和宫格，返回 1。

`quick_sort_ref.cy` 仍报 `Unknown variable during LLVM codegen: %temporary_addr`（BUG-ALG-005）；`dijkstra_priority_queue.cy` 被 zero-cost EH 边界拒绝（BUG-DS-001）；`topological_cycle.cy` 被导入的 `queue` 名称诊断阻塞，`huffman_tree.cy` 报 `Undefined generic class: nodes`（BUG-ALG-004 同类诊断，是否同根待确认）；`edit_distance_string.cy` 复现 LLVM dominance 错误（BUG-ALG-008）。原有失败例子保留，未修改编译器。

### 2026-12-05 示例覆盖路线图第十六批模式边界与生命周期清单

新增缓存 Proxy、对象池借还/资源析构、Command 撤销与重放。`caching_proxy.cy` 返回 1，验证相同请求只调用底层服务一次；`command_replay.cy` 被原 Command 的引用字段误解析（BUG-PAT-003）阻塞。

`object_pool_lifecycle.cy` 的 `-> ref[Resource]` 分支返回对象或 `None` 时误报 `Cannot mix bare return and value return in an inferred-return function`。独立 `maybe(flag: bool) -> ref[Resource]` 最小例子具有相同诊断，记录 BUG-PAT-006。路线图新增逐结构生命周期证据表，明确已通过与被阻塞的复制、返回、删除和异常 cleanup 路径；未修改编译器。

### 2026-12-05 GoF Singleton 与插入排序诊断复核

新增 `singleton.cy`，以全局可空 `ref[Service]` 懒创建共享实例并显式释放；LLJIT 与原生构建均返回 42。

复核发现此前对 `insertion_sort.cy` 的直接诊断描述不精确：原文件当前报 `Undefined generic class: xs`；单独缩减的循环下标写入片段才以 abort 退出。缩减复现和两种观察已写入路线图 BUG-ALG-003，此条更正此前将 abort 直接归于原文件的表述。未修改编译器。

### 2026-12-05 迭代器修改观察

新增 `iterator_mutation_probe.cy`：保存 `iter(values)` 后，在第一次迭代时向原列表追加元素，并以最多 5 次迭代保护探针。当前 LLJIT 返回 203，原生构建退出码也为 203，即观察到 2 个元素、和为 3。由于当前设计未规定迭代期间修改容器的失效语义，这只是实现观察，不判断为编译器 bug 或稳定语言保证；路线图保留待设计状态。

### 2026-12-05 示例覆盖路线图交付审计

逐项核对 `examples/coverage-roadmap.md`：具体算法、数据结构、GoF 和工程模式条目均已有示例或观察程序；并发模型按路线图要求记录为待设计，迭代器修改语义保留观察结果而不设定规范预期。当前目录共 120 个程序，66 个有验证通过的预期值、53 个失败/超时并在索引和路线图记录、1 个观察项。66 个通过程序均经 LLJIT 与原生构建验证；失败程序按用户要求保留，不修改编译器。受问题阻塞的生命周期和算法路径需在独立编译器修复后复测。

### 2026-12-05 示例失败根因修复路线

新目标从 `codex/goal-language-examples` 创建 `codex/goal-compiler-example-bugs`。53 个失败及根因修复顺序见 `../plans/example-bug-root-causes.md`；保留用户现有 `web/` 改动。第一条纵向切片为 `and`/`or` 短路：基线 `run_length_encoding.cy` 以 abort 退出，MIR 二元表达式入口无条件 lowering 两侧；下一步验证表达式 CFG 和条件临时资源 cleanup。

### 2026-12-05 参数存储一致性修复

`gcd`、`prime_factors` 与 `modular_power` 的共同根因是 MIR 名称读取绕过已物化的形参局部槽，始终返回入口 SSA 值；形参重新赋值因而对后续读取不可见，循环不退出或最终产生零除数。将已物化形参的读取改为加载当前绑定，保留入口变量直绑、引用和方法接收者路径；没有改动示例或异常 ABI。新增参数赋值、引用重绑定、闭包及接收者回归；三个原示例 LLJIT/原生结果为 6、2237、24，完整示例复测为 69 个预期通过、50 个失败、1 个观察。

### 2026-12-05 名称解析语句替换传播

`while` 体和 `match` case 原先丢弃 `_resolve_stmt` 的返回值，使已经消歧为值下标声明的节点未进入后续 HIR；类型推导随后误将原始语句当泛型别名，报 `Undefined generic class`。这两个语句体改为写回替换节点，与其他控制流体保持相同契约。独立回归覆盖 `while`、`match` 的值下标及真实泛型别名；二分查找、BFS、二分图、迭代 DFS、强连通分量分别返回 3、2、1、4、2。插入排序现 abort，拓扑排序现报 LLVM dominance，Huffman 树现报递归深度错误，仍须继续分析。

### 2026-12-05 显式返回约束下的 None

普通函数的显式返回类型作为推断约束处理，而推断阶段对 `None` 的混合返回检查没有排除显式约束，导致合法的可空 `ref` 返回被误拒。将有约束的 `None` 交给原有类型与存储规则，保持无约束混合返回、裸返回及非空约束的拒绝；未改变 ref ABI。双分支顺序回归覆盖空/非空返回，并验证 `cref`、整数和推断返回负例；`object_pool_lifecycle.cy` 的 LLJIT 与原生构建返回 1。`statements.py` 的 Ruff 格式检查在修改前已有相同失败，本次避免无关格式化。

### 2026-12-05 递归方法返回约束传播

普通方法推断过程中实际返回类型尚未确定，声明类型保存在返回约束；实例和静态方法调用此前仅查询 `return_type`，把递归调用错误标为 `NoneType`。两条调用路径统一使用已有有效返回类型查询，保持约束、已推断类型与 ABI 的既有优先级。实例及静态递归通过运行回归，互递归通过 HIR 类型检查；原二叉树示例越过类型推断后受 zero-cost EH 边界拒绝，仍记录为未通过。

### 2026-12-05 项目 gate 验证入口

项目 gate 原有 external lifecycle 探针在编译 imported dependency 的调用处传入 `externalize_imported_dependencies=True`，但带测试 provider 的共享编译包装函数没有该参数，导致 TypeError，未执行实际检查。包装函数现按编译器公开接口转发该选项，不改变编译器默认行为。独立生命周期 gate 现可完成运行，两个源码形状检查仍失败：`external_dependency_value_type_origin_is_runtime_container_only`、`external_dependency_value_type_origin_reaches_codegen_cleanup`；检查定位仍指向重构前的 facade 和旧字符串，代码职责已拆分到 `function_external_dependency_types.py`、`function_module_orchestration.py`、`container_cleanup_element_destructors.py` 和 `_prepare_module_declarations`。运行期和 IR 探针结果及两个失败项保留在临时报告中，不能将 gate 标为通过。目标 Ruff lint 与 BasedPyright 通过；格式检查的其余差异在本次修改前已存在。

### 2026-12-05 引用字段解引用与地址传播

属性调用先推断 receiver，未推断字段，因此 `self.counter()` 被误判为不存在的方法；修正分派后还发现 class 解引用作为成员访问的 receiver 时被复制到临时槽，写入无法作用于原对象。HIR 在方法解析失败后按字段类型分派 ref/cref 解引用，MIR 则识别引用 callee 并保留实际地址，也区分返回引用的普通调用。覆盖整数和 class 字段读写、cref 可读不可写；330 个引用及 class 集成测试通过，Command、重放、事务 LLJIT/原生分别返回 10、15、100。

### 2026-12-05 局部栈槽支配关系

局部变量首次声明位于循环内时，MIR 在该块执行 `alloca`；名称后续重定义却复用该槽，循环不执行路径不被分配点支配，LLVM verifier 因而拒绝。普通、构造器和 callable 局部槽统一在函数入口分配；初始化、构造与 cleanup 留在原位置，保持逐次循环生命周期。零次/多次循环与 class 构造析构（含 continue）回归通过；93 个循环和 cleanup 集成测试通过。LCS、整数/字符串编辑距离、Bellman–Ford、拓扑排序/环检测 LLJIT 与原生分别返回 3、2、3、5、4、1。

### 2026-12-05 快速排序复测

局部栈槽修复也消除了快速排序临时变量 codegen 错误；`quick_sort_ref.cy` LLJIT 和原生返回 1。`quick_sort.cy` 返回 51423，因其按值传入列表，调用方保持原值；这与原地排序示例的预期不符，但不是可通过编译器改变值语义来修复的问题。保持示例不变，记录为待修正。

### 2026-12-05 参数存储修复后的全量单元测试复核

全量 `tests/unit` 首次结果为 4603 passed、4 failed、2151 subtests passed；独立基线工作树中这 4 项均通过。逐项对照后，失败均是 IR 断言把调用参数固定为入口 SSA 名称；参数存储修复正确改为读取局部槽后，调用签名和行为保持不变，但 SSA 临时名发生变化。断言改为检查同样的调用类型、目标、参数类型和异常 invoke，不依赖临时名；4 项复测通过，原有 IR verifier、返回值、异常 cleanup 和禁止旧状态断言继续执行。完整单元测试仍需在最终状态重跑。

### 2026-12-05 递归引用链的类型与地址传播

递归 class 的字段声明可能保留前向占位 pointee，已有 native pointer 校准只检查元数据是否存在而未检查与 MIR 布局一致性；另外写入后 HIR 收窄跳过地址链子节点推断，MIR 对重新绑定引用的收窄槽直接执行字段投影。分别按已解析 MIR 类型校准 pointee、补齐收窄节点的地址链类型，并在引用投影前读取槽内指针；不修改 LLJIT 子模块。新增递归引用读写及重新绑定回归；双向链表、AVL、BST 修改、链表生命周期、写时复制的 LLJIT 和原生结果为 444、213、1、1、19。

### 2026-12-05 嵌套下标的语义消歧

`Name[...]` 可被解析成类型别名或泛型类型对象，两条原有回退分别支持简单下标，但都无法将内层 `Name[...]` 递归还原为值表达式。提取共享 HIR 转换，按词法绑定重建名称、字段和嵌套泛型形式，交由现有语义解析继续区分类型对象与下标；保持真正的泛型别名路径。嵌套读写、字段下标与泛型别名回归通过，基数排序 LLJIT/原生返回 1。

### 2026-12-05 容器字段边界复核

原 `min_heap.cy` 的下标 lowering 报错未再出现，目前与其他含列表字段 class 一样被 zero-cost EH 边界拒绝，示例索引已更新。分析发现 `_class_field_supports_zero_cost_fast_path` 明确拒绝普通 list/dict/set 字段；隔离探针若仅放宽此判断，栈和队列可运行，但含容器字段的 class 复制及析构程序结果错误，变体甚至段错误，说明不能简单移除边界。后续需先完成字段值复制、赋值、返回、析构和异常 cleanup 的系统契约，再验证允许的类型及调用 effect；不得启用旧 hidden-state fallback。

### 2026-12-05 class 子对象的 vref 地址

原 vref 构造只对名称保留 storage 地址，对字段等 class 子对象先加载值，导致将 aggregate 写入 vref 指针槽的无效 LLVM IR。按已解析 class 类型和统一 lvalue 能力借用字段或容器元素地址，保留普通表达式和 owned constructor 的原有生命周期路径。新增字段和列表元素动态写回回归；Factory Method、Abstract Factory LLJIT/原生分别返回 42、12。

### 2026-12-05 递归类型的动态异常 ABI 分析

动态异常 ABI 查询沿 class 引用字段递归展开时没有循环检测，`list[ref[Node]]` 等自引用或互引用会触发 Python 递归深度错误。改为记录当前遍历路径上的 class，跳过回边但继续检查其他字段；字典 callable-value 边界的 key 也使用同一遍历上下文，避免遗漏动态字段或递归重入。自引用、互引用、动态 callable 负例和递归字典 key 回归通过；146 项 MIR EH 单元及 36 项动态派发/异常测试通过。Huffman 树现越过编译分析但运行时 abort，仍未计为通过。

### 2026-12-05 函数退出路径 cleanup 状态

分支内 return 或未捕获 raise 原先清空全函数共享 cleanup 栈，导致后续生成的兄弟路径遗漏外层值析构；应保留词法栈并通过基本块记录该路径已清理范围。入口函数的 module fini 在局部清理之后执行，其调用和 unwind 不能再次清理相同值，同时 invoke 的后继块须继承已清理状态。新增多分支、嵌套值与 raise/return 析构回归；异常、循环和对象生命周期套件 333 项、35 个子测试通过。该问题独立于尚未完成的布尔短路。

### 2026-12-05 短路隔离探针与剩余所有权设计

在临时工作树验证按左操作数分支求值：Rabin–Karp、游程编码、Huffman cost、凸包和 Huffman tree 不再 abort，分别返回 6、632、224、4、224；插入排序运行后仍因列表值传参保留调用方原序。探针并未合入：右侧构造的 vref 临时对象在词法作用域末尾清理时，其分支内栈槽不支配清理点；循环条件还可能多次构造，单个 flag/slot 无法保存所有实例与析构顺序。后续需要跨条件路径和重复求值的运行时 ownership 登记，覆盖构造失败和后续调用 unwind，不得以提前析构或无条件 cleanup 绕过。

### 2026-12-05 工厂示例的同名绑定复核

`factory.cy` 中 `if` 分支先定义 `shape = Circle(size)` 并返回，后续又写入 `shape = Square(size)`。当前名称解析把它们视为同一个局部绑定，按首次推断类型拒绝 Square；语言文档禁止为同一存储自动合成 variant。隔离探针只将两个名字分别改为 `circle`、`square` 后返回 50，但这不足以确定提前返回分支是否应允许独立绑定；因此保留原例失败并标记语义待核实，不将它确定为编译器类型合并 bug。

### 2026-12-05 class 容器字段的值边界与清理回归

class 返回路径 `materialize_direct_value` 先加载结构体，再清理源对象；含 owned 容器字段时加载会保留浅拷贝指针，源对象 cleanup 后返回字段失效。局部复制、参数、赋值与嵌套 class 同样需要一致的递归 owned-field 复制和异常清理，不能只修改函数返回或放开 EH 白名单。新增待修复的独立回归覆盖局部复制、从函数返回与嵌套 class；当前均被 zero-cost EH 正确拒绝。此前函数退出 cleanup 修复又经引用、vref、class 赋值与作用域集成测试验证：746 项、4 个子测试通过；93 个已标记通过的示例在 LLJIT 和原生两种执行方式复测全部通过。

### 2026-12-05 外部生命周期 gate 的行为验证

外部来源的两项 gate 曾因源码拆分和格式变化而误报：旧检查读取 façade 方法并匹配硬编码的源码文本。改为直接验证 HIR 类型来源的正负边界，并以两组不同的模块/类型名编译外部容器，检查析构符号的声明和调用，保留既有运行、IR 和禁止旧 ABI 检查。探针单测 3 项、schema 测试 4 项及 640 个子测试通过，完整 external lifecycle guard 通过且 errors 为空；Ruff 和类型检查通过。完整项目 gate 仍需在目标结束时运行。

### 2026-12-05 while 条件与循环体 cleanup 边界

循环控制 cleanup 起点原先在条件 lowering 前捕获，条件创建的 scoped temporary 因此被 break/continue 提前清理，离开外围作用域时再次清理。将动态与静态 while 的 loop info 建立推迟到条件 lowering 后，循环体内局部值仍按原规则清理。新增动态/静态条件临时对象与 break 回归，隔离基线分别返回 23、12，修复后为 12、1；46 项循环/生命周期测试、10 项 cleanup 单元测试和 12 个子测试通过。条件多次求值只登记一次的独立问题仍未解决，不能把该修复视为完整短路或重复临时对象修复。

异常、作用域和动态派发扩大验证：729 项集成测试、39 个子测试通过。

### 2026-12-05 class 构造槽和返回值类型传播

直接构造局部 class 槽只携带 layout hint 而没有已解析 HIR 类型，class 返回物化出的 MIR 值也未携带返回类型；这阻碍后续所有权与 ABI 按明确类型工作。构造槽现沿构造表达式传播实际类型，返回物化值使用函数实际返回类型；覆盖无注解、显式注解、基类约束的子类、泛型特化与 class 返回的类型和运行回归。该变更不放宽容器字段 EH 边界；局部槽、class 赋值、可空返回相关 36 项测试、5 个子测试通过。

扩大验证：构造槽类型改动后引用、vref、作用域和异常套件 1002 项、39 个子测试通过；加入返回值类型后，相关 return/constructor/class 场景 279 项、13 个子测试通过。

### 2026-12-05 class 所有权递归与自赋值隔离验证

仅在 class store/return 的直接字段做递归复制，三个最小例子通过，但包含 `list[Class]` 的容器内 class 字段仍共享 owned 列表，证明复制能力须贯穿 aggregate/container 的元素值边界。普通重赋值探针返回 42；加入 `original = original` 后 abort，因为旧目标 cleanup 发生在从源地址完成安全复制之前。须统一处理源目标别名、递归字段及异常清理；实验只在临时工作树，不放宽主分支 EH 边界。

### 2026-12-05 引用解引用地址的 callable ABI 回归

引用字段地址修复后，`ref`/`cref` 解引用可作为左值直接投影，但引用内部 callable 或嵌套存储的 ABI 元数据没有投影到所借用的 pointee 地址，导致原本有效的 tuple 内 callable 调用被 zero-cost EH 拒绝。现以独立的 MIR 地址元数据视图保留相同 SSA 地址，并传播 pointee 类型和内部 callable ABI，避免污染引用值本身。新增引用重新绑定和重复只读访问的运行回归；相关 clean ABI、动态派发和 LLVM verifier 测试通过，两个动态派发测试移除对临时 SSA 名称的依赖，保留调用、异常清理和运行结果检查。

### 2026-12-05 析构异常与词法异常区域

嵌套作用域抛异常时原 cleanup 只覆盖最内层，遗漏同一个 try 内更外层的局部值；退出作用域的析构若抛异常，又可能重复析构或被已经退出的 try 捕获。异常区域现记录其局部清理边界，根据正在析构的值选择仍有效的接收区域，先清理剩余值再传播；已在传播异常的 cleanup 保持既有直接调用行为，避免重新进入相同 catch。新增嵌套块、局部 catch、return 被中断及外层对象生命周期回归；异常、堆生命周期和作用域集成测试 572 项、35 个子测试及 MIR EH 单元测试 160 项、12 个子测试通过，Ruff 与 BasedPyright 通过。class 自身析构抛异常时的字段清理仍需单独解决。

### 2026-12-05 class 字段析构异常传播

class 自身析构方法先于字段执行；原来方法抛异常时直接进入外围 cleanup，跳过自身字段。同样，嵌套字段析构抛异常会跳过尚未析构的兄弟字段。按字段逆序构造嵌套的 zero-cost cleanup landing，使每一层先清理未完成字段，再将同一异常传播给外围 cleanup/catch；已在异常传播中时保持既有析构调用规则。新增局部捕获、跨函数传播和多层字段/兄弟字段回归；异常与生命周期集成测试 575 项、35 个子测试，MIR EH 测试 160 项、12 个子测试通过，Ruff 与 BasedPyright 通过。

覆盖写入仍有独立的存储状态问题：新旧对象各自的字段已按预期清理，但旧值析构抛异常后，其局部 storage 没有标记为未初始化，作用域退出时会再次析构；独立失败回归已保留，需统一初始化 guard 的生命周期，而不能隐藏异常或忽略第二次析构。

### 2026-12-05 class 局部存储的初始化状态

class 局部值在覆盖清理的析构过程中抛异常时，旧 storage 已结束生命周期，但原 cleanup 登记没有失效状态，catch 之后离开作用域会再次析构。局部值及 class value 参数现在在成功初始化后登记带运行时 guard 的 cleanup；guard 在函数入口建立，在析构开始前置为 false，在重新初始化成功后置为 true。保留替换值构造失败时原对象仍有效的行为；guard 分支改变当前基本块，因此异常传播与循环控制也改为在 cleanup 的实际后继块记录终止和清理状态。新回归覆盖嵌套字段析构失败、替换构造失败和未执行赋值的分支；异常集成 283 项、35 个子测试，生命周期与作用域 296 项，class/cleanup codegen 155 项、4 个子测试通过。两项循环测试改用原有运行结果验证清理顺序，避免依赖析构恰好位于同一 IR 块。

### 2026-12-05 析构异常 gate 控制流检查

全量单元快照中的两项 gate 测试在基线通过、当前版本失败：析构探针依赖 `call_exception_cleanup` 和 `invoke_normal_1` 的固定块名，不能识别显式 raise 或带初始化 guard 的实际 cleanup。探针改用可能抛异常的函数调用形成真实 unwind，从该调用的 unwind 目标沿基本块分支遍历至 rethrow，分别验证 landing、析构 call、禁止析构 invoke 和旧 ABI 标记。新增带 guarded cleanup 和正常路径 invoke 的正负控制；两项 gate 汇总测试及两个控制流探针测试通过，Ruff 与 BasedPyright 通过。固定快照的另外七项 codegen 失败已在引用 ABI 修复后复测通过，callable gate 也已复测通过；完整单元测试仍需在最终状态重跑。

### 2026-12-05 逻辑运算短路与临时值边界

MIR 的 `and`/`or` 先前无条件求值两个操作数，改为依据左值选择右侧基本块，合流槽在函数入口分配以支配循环和零次执行路径；`&`/`|` 的求值保持不变。新增动态左右值、副作用、越界跳过、异常传播、嵌套条件和按位运算回归。右侧若登记了需要在外围作用域清理的临时值，当前尚缺条件路径及循环重复构造的运行时所有权栈，MIR 明确诊断并拒绝，不生成无效 IR 或提前析构；对应三项期望运行的回归仍保留待实现。

Rabin–Karp、RLE、Huffman cost、凸包、Huffman tree 的 LLJIT/原生返回 6、632、224、4、224。插入排序不再 abort，但值参数保持调用方 `[5, 2, 4, 1, 3]`，返回 52413，示例仍需修正。逻辑运算、重载、异常和作用域集成 530 项、35 个子测试通过；表达式规范检查、Ruff、BasedPyright 与 compileall 通过。

### 2026-12-05 嵌套容器切片覆盖与异常边界

切片替换此前先析构目标中的旧元素，再 retain 右侧；`values[:] = values` 的元素为 list 等 owned 值时，右侧引用已被析构的元素并 abort。将右侧元素的 retained copy 提前到旧元素 cleanup 之前，保持原有切片写入和临时容器的转移规则。新增整段及反向扩展切片的嵌套 list 自赋值回归，LLJIT 和原生均返回 42；相关切片测试、Ruff 和 BasedPyright 通过。

额外复现：被替换的嵌套元素若包含会抛异常的 class 析构，当前容器 cleanup 发出的调用没有将异常传播至外围 try，LLJIT 报未捕获异常。该路径还须确保准备好的替换副本在异常中被清理；当前切片别名修复并不解决这一异常生命周期问题。

### 2026-12-05 owned 赋值与来源别名

普通 list、dict、set、含资源 tuple/array/variant 和带环境 callable 的重新赋值，在旧目标 cleanup 后才复制来源；自赋值、`ref` 别名及嵌套元素因此访问已释放资源。MIR 在局部名称、字段/下标或引用覆盖前先通过已有 retain/move 规则把右值放入入口分配的临时 owner 槽；该槽在目标 cleanup 期间登记到 MIR 异常清理栈，写入成功后转移给目标；容器内部析构异常尚未完整接入该异常路径。字典元素写入已有 retain-before-destroy 路径，不重复包装。新增多类型自赋值、别名、循环、非别名复制和右侧抛异常回归；11 组 JIT/原生最小例子及 967 项集成测试、44 个子测试通过。class value 的递归 owned 字段复制仍不包含在该暂存支持中；容器内抛异常析构也仍需完善独立异常 cleanup。

示例索引重新验证：98 个通过案例的 LLJIT 和原生返回值均正确，其余 22 个包括受限/语义待核实案例、两个排序示例和一个观察项，未计为通过。

### 2026-12-05 容器中的借用引用不能析构目标

容器元素 cleanup 的 class destructor 查询调用 `_type_name`，该辅助函数会解包 `ref[T]` 和 `vref[T]`，把借用引用误认成拥有的 class value。显式区分 ref、cref、uref 和 vref 后再查询 class destructor；不改变真实 class value 的析构。`list[ref[Item]]`、`dict[int64, ref[Item]]` 和 `list[vref[Item]]` 的 JIT 与原生回归确认退出容器不触发目标析构，显式 `del` 只析构一次；引用/vref/生命周期集成 274 项、6 个子测试及 cleanup 结构单元 10 项、20 个子测试通过。

另发现容器、tuple 和 array 内的 class value cleanup 只调用 class 自己的 `__del__`，遗漏其 owned 字段；即使 class 没有自身析构，也可能有需清理的字段。隔离探针生成 class 字段递归清理 wrapper 后通过 list、dict、tuple 和 array 的最小复现，但字段异常传播和跨模块 ABI 尚需完成，不能凭此解除 class 容器字段的 EH 保护。

### 2026-12-05 class 递归复制与析构隔离复核

固定提交 `5585fe551` 的完整 `tests/unit` 结果为 4616 项、2151 个子测试通过。后续隔离探针把 class 默认字段复制、赋值暂存与递归析构 wrapper 联合验证：局部复制、返回、嵌套容器、引用自赋值、带 callable 字段和析构计数的最小场景通过；单独引入析构 wrapper 会使 tuple 中含 callable 字段的 class 浅拷贝重复释放，因此主工作树没有合入该不完整实现。

进一步发现 class 含 `list[自身类型]` 时，放宽字段边界会使 zero-cost 资格分析递归；探针加循环检测后，非空递归树复制可运行。容器元素析构抛异常时，wrapper 能清理当前元素字段，但现有 `CONTAINER_FREE` 是普通 MIR 指令，异常会绕过剩余容器元素及外围局部值 cleanup；这仍阻止解除 class owned 字段的 EH 边界。后续必须同时闭合递归 copy、跨模块 callable ABI、元素/容器 cleanup unwind 和 partially initialized 值的回滚。

### 2026-12-05 正向空切片的 owned 元素清理

切片运行时在归一化的 `stop < start` 时将范围视为空并从 `start` 插入；旧 cleanup 将两个端点交换，错误析构未被移除的 owned 元素，随后发生重复释放或访问已释放内存。改为直接按 `[start, stop)` 的有序边界迭代；对已有非空、扩展和反向切片的行为不变。新增嵌套 list 的插入和空替换回归，旧快照两例均 abort，新版本 LLJIT 通过且原生插入返回 42；切片相关集成 15 项和 2 个子测试、Ruff、BasedPyright 通过。

容器异常的后续隔离试验：按运行时槽撤销所有权并通过 MIR invoke 进入外围 cleanup，可以在一个 list 析构异常中继续逆序清理剩余元素及局部对象，并在覆盖赋值中避免重复释放；但切片替换异常仍绕过外围 catch。扩大验证还发现 class wrapper 的 typed pointer ABI 和既有调用位置依赖，不能将该试验视为可合入实现。

当前主工作树重新核对示例：LLJIT 与原生构建各检查 98 个通过示例，均为 0 失败，22 项未核对预期。隔离原型在此之外可执行 18 个此前 EH 限制示例，但生命周期示例结果与原预期仍有差异，且原型未合入主工作树。

隔离探针继续确认异常边界：list 中 tuple/array 成员析构抛异常时须先清理聚合剩余成员，再释放容器并清理外层局部；tuple/array 局部对象本身也须通过 MIR unwind 边。测试性 wrapper 已分别验证这四种情况。字典值替换、值删除及列表 class 元素覆盖还需在析构前安全转移原值、保持容器存储一致并向外围传播异常；基于所有权转移的试验通过最小探针，但会改变析构时观察到的存储状态，需明确语义并完成更广泛的验证。字典 key 与 set 元素由 C++ runtime 回调管理，其删除和释放中的异常安全尚未解决，不得据此宣称完整实现。

后续针对共享 owned 赋值边界的基线核对发现，一项 codegen 单元测试仍要求函数返回的 SSA 值直接写入目标；赋值暂存修复后该值先写入独立 owner，再由暂存槽加载，原断言因此失败。调整为查找实际目标槽的写入，并继续验证 list、dict、tuple 的旧值 cleanup 发生在目标写入之前；该单元测试及 owned 赋值集成共 4 项、11 个子测试通过。整个历史大文件的 Ruff 基线及修改后均有 8 条既有告警，本次未新增。


### 2026-12-05 容器析构异常与整体赋值

list 元素和 dict 值析构可能抛异常时，以 MIR 显式 invoke 将 cleanup 连到外围异常区域；owner wrapper 先清空槽，避免同一资源在异常回退时再次释放。元素析构循环先推进位置，异常发生后继续逆序清理剩余元素、释放底层容器并传播原异常；无抛异常的 effect 摘要保持原直接调用路径。整体容器覆盖先安装已取得所有权的新值，将旧值转移到独立槽清理，因此 catch 中目标保持有效，析构期间可观察到新值。模块全局初始化回滚在活动 cleanup 块设置 resume，并保留异常清理状态，避免新控制流产生未终止块。

真实外部模块 gate 改为追踪实际可达的内部 cleanup wrapper，并以无关函数、同名前缀和递归 wrapper 检查避免误判。隔离快照相关单元 1005 项、68 个子测试和集成 718 项、53 个子测试通过；list、dict、嵌套 list、赋值恢复和跨模块析构同时验证 LLJIT 与原生；全局初始化单元 30 项和外部生命周期 gate 通过。仍未覆盖切片及单元素替换的析构异常、dict key/set runtime 异常、聚合成员析构异常、class owned 字段复制和跨模块生命周期 ABI。


### 2026-12-05 list 切片覆盖的析构异常

旧路径在原存储中直接析构被替换元素，异常既绕过外围 catch，也可能留下已析构但仍可访问的元素。MIR 对可能抛异常的切片操作表示正常/异常边；codegen 先保留替换值，将被移除元素转移到临时 owner，再完成切片写入并按原切片次序清理旧元素。无本地异常处理边时也使用安全替换，使调用方捕获异常后共享目标保持有效。无抛异常的元素保持既有路径。

正向、逆向、扩展步长、空选区、保存的 slice、自赋值、嵌套容器、调用方捕获和析构回调观察目标均有 LLJIT 回归；其中部分、正向步长、反向步长和跨函数全局目标 4 个场景经原生运行验证。容器、异常、引用及作用域集成 930 项和 42 个子测试通过，另两项旧 IR 位置断言调整为追踪实际调用的清理函数后通过；codegen 单元 852 项和 50 个子测试通过，另两项同类旧断言调整并复测通过。切片涉及的 tuple/array/variant 内部析构异常仍受聚合 cleanup 未完成边界限制。


### 2026-12-05 容器内聚合成员析构

容器元素为 tuple 或 array 时，旧析构 wrapper 对成员逐个发出普通调用；某一成员抛异常后其余成员被跳过。wrapper 将各成员清理建模为带共同异常保存槽的控制流：发生异常后从下一成员继续逆序调用，恢复最初异常，再由容器 cleanup 释放剩余元素与外层值。异常路径的指令数量随成员数线性增长；二次异常仍不承诺恢复。原 tuple owned 判断与统一 variant 判断重复，遗漏 array 成员和外部 class，已改为复用统一递归判断。

list 中 tuple、array、tuple 内 array，以及三成员中间析构失败的顺序回归在 LLJIT 与原生均通过；容器、引用和异常集成 690 项与 40 个子测试通过，另一个旧 IR 名称断言保留名称后复测通过。相关 codegen 单元 141 项通过，另一项沿 tuple 到 set 的实际清理链复测通过；五项 tuple/array/set 组合单元通过。外部生命周期 gate 通过，检查从拥有者函数沿实际可达 cleanup 路径接受外部析构的 call 或 invoke。局部 tuple/array 的异常控制流和 variant 活动成员的递归异常清理仍未完成。


### 2026-12-05 variant 活动聚合成员 cleanup

variant 活动成员为 tuple 或 array 时，原路径在调用方内联逐个析构；首个异常会跳过剩余成员，即使外围容器能够继续清理也无法补救。改为按已解析类型及 recursive callable ABI 复用聚合析构 wrapper，确保成员逆序清理后再传播异常；callable-only 的局部规则保持原路径。list 中分别持有 tuple 和 array 的 variant 两个反例在 LLJIT 与原生均通过，旧快照均失败。相关集成 689 项、35 个子测试及外部生命周期 gate 通过；codegen 单元 161 项、5 个子测试通过，三项旧调用位置断言追踪可达 wrapper 后复测通过。局部 aggregate cleanup 的异常边、所有权 guard 和覆盖赋值仍待闭合。


### 2026-12-05 局部 tuple 与 array 的异常所有权

局部聚合原有析构是普通 MIR 指令，成员异常绕过外围作用域清理；覆盖时还会先销毁旧目标，导致 catch 观察失效存储。对可能抛异常的 tuple/array，cleanup entry 复用 class owner 的入口初始化标记：析构开始前撤销所有权，并通过 MIR 显式 unwind 边继续清理；整体覆盖先将旧值转移到独立槽并安装已取得所有权的新值，再清理旧槽。无抛异常的类型保持原有路径。名称、引用目标、自赋值、异常退出和析构次数比较均有回归；四种覆盖和引用目标在原生运行中通过。

作用域、异常、tuple 与引用集成 853 项和 35 个子测试通过，另一项追踪实际可达 wrapper 后复测通过；tuple/array codegen 单元 142 项，MIR/cleanup 单元 158 项、30 个子测试，补充所有权测试 17 项、31 个子测试及外部生命周期 gate 通过。class 共享初始化标记提取后相关 27 项通过；Ruff 与 BasedPyright 通过。局部 variant 和单个元素覆盖/删除的异常所有权仍待完成。


### 2026-12-05 收窄绑定下的参数 cleanup

match 分支收窄使当前名称映射不再具有原 variant 类型时，cleanup 回退查找在参数 SSA 和物化存储均匹配时按 locals 顺序选择前者。参数重新赋值后，入口 SSA 可能仍引用已经释放的旧容器，退出时重复析构并 abort。回退查找改为先匹配实际 `_addr` 槽，再回退到入口值；无槽时保留原有行为。重赋值后 match 的 LLJIT 和原生回归验证清理当前 owner，旧快照会 abort。


### 2026-12-05 局部 variant 异常所有权与首次写入

局部 variant 复用聚合 owner 标记、MIR unwind 和事务式覆盖，根据运行时 tag 销毁活动成员；覆盖时先安装新值再清理旧值。分支合流预分配在首个实际写入前不能持有 owner，因此共享 flag 允许初始为 false，首次写入后再标记已初始化，适用于可抛与不可抛析构；循环每轮离开作用域后再次建立有效状态。聚合清理同时兼容已有地址和需要物化的 SSA 值，保持 callable match 等既有 ABI 路径。

局部清理、活动成员切换、自赋值、引用覆盖、析构计数、未初始化分支、循环以及失败 return 共 10 个场景在 LLJIT 与原生通过；作用域、异常、tuple 和引用集成 854 项、35 个子测试及外部生命周期 gate 通过；相关 codegen 单元 163 项通过，另一个 SSA 值路径修正后复测通过。此前 match 重赋值导致的重复释放已独立修复并覆盖原生与 LLJIT。


### 2026-12-05 外部 class 析构声明与签名依赖

原容器清理根据外部类型来源无条件构造 `__del__` 符号，无析构的 class 因此在原生链接时出现未定义符号。进一步复现发现 class 有时仅存在于外部函数的嵌套参数或返回类型，HIR 依赖扫描未将其保留，后端无法可靠判断生命周期。依赖扫描现在递归收集函数签名引用的 class；codegen 根据已解析 class 声明决定是否生成析构调用，缺失声明时拒绝生成。该修复不放宽 class 自有容器字段的 zero-cost EH 边界。

无析构外部 class 的 list、dict、嵌套 tuple/variant 和 array 五种原生构建与执行通过；既有嵌套数组外部 class 的正常和异常析构通过，64 项导入集成测试通过。三个依赖聚合 wrapper 的旧 IR 断言已改为检查调用方可达 cleanup 中的 call 或 invoke，并通过 5 个子测试。


### 2026-12-05 聚合内 class 字段的递归析构

列表元素、字典值和 tuple/array/variant 成员的 class 值原来只调用用户 `__del__`，没有执行字段清理；没有用户析构的外层 class 甚至会直接跳过。共享 class destructor wrapper 使用已解析的有序字段和 callable ABI，在自身析构后逆序调用字段清理，并复用聚合 unwind 路径继续处理剩余字段。函数壳先缓存以允许递归类型，引用字段仍不拥有目标。外部 class 的 wrapper 基于已解析声明，并引用依赖模块实际存在的析构函数。

LLJIT 覆盖 list/dict/tuple/array/variant、外层有无析构、析构失败和字段失败；独立原生回归覆盖外部 class 与析构异常。相关集成 76 项和 23 个子测试、codegen 单元 235 项和 36 个子测试、外部生命周期 gate 通过。测试夹具先前缺少 EH 初始化、旧断言固定内联清理位置，已另提交并在无本次改动的快照验证。扩展集成中的示例异常 ABI 审计仍报告已知 19 个编译失败，不视为本次回归。

未纳入本步骤：显式 `del` 当前的析构异常不会可靠进入外围 catch 且堆存储释放不完整；set 与 dict key 的 runtime 析构回调也未能在异常时安全释放底层存储，因此不提前接入新增字段清理。class 自有容器字段的深复制、所有权移动和跨模块 ABI 仍受 zero-cost EH 边界约束。


### 2026-12-05 显式堆删除的异常出口

`del` 原为普通 MIR 指令，析构抛异常既绕过外围 catch 和局部 cleanup，也跳过堆存储释放；对象删除还只调用自身析构，遗漏可清理字段。针对可能抛异常的析构建立显式 MIR 正常及 unwind 边，后端堆删除 wrapper 先执行完整 class 或 array 析构，再释放存储并恢复异常；array 复用聚合逆序 cleanup 继续析构其余元素。名称绑定在析构期间保持可观察，销毁后在正常与异常路径均被清空，其他别名仍遵守原引用语义。

局部与跨函数 catch、调用栈 cleanup、对象嵌套字段、数组、循环和析构期间引用可见性均经 LLJIT 与原生验证，并检查析构异常边能够到达堆释放。相关堆、借用和 class 集成 59 项、8 个子测试通过；set 元素和 dict key 的 runtime 析构异常仍独立待修。


### 2026-12-05 type-object owned result 字段清理待修

复现动态类型构造 `vref[Speaker](t())`：具体 class 未定义 `__del__`、但持有带析构的嵌套 class 字段时，退出作用域只返回 1，预期 11（对象方法结果正确，字段析构未发生）。原因是 type-object owned-result drop helper 只查询具体 class 自身的析构函数，没有递归字段 cleanup。最小复现如下，当前返回 1，预期 11。

```python
destroyed: int64 = 0
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Child:
    def __init__(self):
        pass
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
class Dog:
    child: Child
    def __init__(self):
        self.child = Child()
    def speak(self) -> int64:
        return 42
def exercise() -> int64:
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    return item.speak()
def main() -> int64:
    value = exercise()
    return destroyed * 10 + (value == 42)
```

不能仅替换 drop helper 的调用目标：字段析构可能抛异常，还须核对 owned-result runtime 在回调异常后的头部与存储释放，以及 MIR/调用方如何传播异常。这一边界需与 runtime 一起闭合后才能安全启用。


### 2026-12-05 class owned 字段复制与析构回归

全量 unit 在 callable ABI gate 中以信号 6 中止：`variant[A, B]` 的 A 含 callable list/dict 字段，variant 复制目前浅拷贝这些字段，新递归析构使多个值释放相同存储。修复前相同探针返回 42；修复后独立复现 abort。已先以字段递归所有权分析限制新增 wrapper：若任意字段需要 owned-value 复制，则保持此前仅调用用户析构的行为；无 owned 字段的嵌套 class 仍使用新 wrapper。引用不拥有目标，array/tuple/variant 和嵌套 class 递归分析；缺少类型信息时保守视为需要复制。

这是避免新回归的临时边界，不代表含 owned 字段的 class 已正确清理；class value 复制、转移、异常回滚和跨模块 ABI 仍须作为整体修复。最小 variant callable 容器程序在 LLJIT 和原生均返回 42，相关嵌套字段及异常 cleanup 回归继续通过。


### 2026-12-05 显式删除全局引用

删除名称时旧路径仅通过局部 `_var_map` 查找原槽；`global` 引用在正常或异常删除后仍指向已释放存储。复用赋值目标的解析规则寻找局部或 module/global 槽，并在正常删除后或异常传播前清空实际槽。无需修改其它别名。新增可抛与不可抛析构的全局引用用例，分别经 LLJIT 与原生执行；堆生命周期与借用测试共 53 项、2 个子测试通过。


### 2026-12-05 callable ABI gate 的 cleanup 取证

修正 class 析构回归后，callable gate 不再崩溃，但三个检查仍因聚合 cleanup 改为 MIR 异常终结符、数组析构复用递归 wrapper 及 list 指令拆分 handler 而误报。gate 现同时读取普通数组 cleanup 和异常终结符的 ABI metadata，在数组 wrapper 实际选择元素析构时记录递归 ABI，并用 AST 检查被分派的 list handler 确实调用统一元素布局投影。对取证入口增加正向和负向单测；不修改被检查的编译器语义。


### 2026-12-05 动态 owned result 的析构异常

新增独立回归：函数先创建 `Guard`，再通过 `t: type[Speaker] = Dog` 与 `vref[Speaker](t())` 持有动态对象；`Dog.__del__` 抛出 `ValueError`。外层 catch 能捕获，但 `Guard.__del__` 未执行，实际为 10 而预期为 11。该测试和字段清理测试目前分别失败，不能视为完成。MIR 当前对 owned-result destroy 发射普通指令，缺少外围 cleanup 的异常边；runtime drop callback 失败时的释放也需同批解决。待补正常与异常路径、字段析构和跨模块验证。


### 2026-12-05 自定义复制方法的聚合析构回归

新增独立最小程序：`Child` 的 `__assign__` 复制堆对象，`__del__` 释放对象，`Parent` 按值持有 `Child` 并进入 list。`0cb146dba` 隔离版本返回 42，本轮递归析构版本以信号 6 中止。原因是 class 字段类型仅显示 `ref`，已有临时边界误认为浅拷贝后递归析构安全，未考虑用户复制方法定义的资源语义。临时边界现检查自身和继承链的 `__assign__`；缺失声明时仍保守处理。修复后最小程序经 LLJIT 和原生执行，复制和字段清理尚须完整实现，当前边界只是避免新增崩溃。

相关 class 赋值与嵌套清理测试共 36 项、19 个子测试通过；callable ABI gate 与异常清理回归共 22 项、6 个子测试通过。Ruff、BasedPyright 检查通过。


### 2026-12-05 动态 owned result 的外围异常清理

前述析构异常复现的 MIR 根因已修复：销毁动态 owned result 时，按当前 cleanup 范围建立 invoke 正常边和 unwind 边，使前序局部对象按逆序清理后传播原异常；异常传播过程中保持既有二次异常约定。局部与跨函数 catch 回归通过，跨函数场景经 LLJIT 和原生运行验证；动态派发及 class 字段异常相关集成共 211 项、4 个子测试通过。runtime 在析构回调失败后的存储释放，以及具体 class 嵌套字段清理仍待解决，不能视为整个动态所有权生命周期闭合。

验证补充：17 项 type-object MIR 单元、8 项 cleanup/ABI gate 单元及 12 个子测试通过；较大专项测试因长期卡在 Python 垃圾回收而中断，中断前 428 项、12 个子测试通过，不能算作该专项完整通过。独立快照全量单元测试仍在运行。


### 2026-12-05 class 递归复制的阶段边界

核对 `class_assign.py`：局部声明、显式赋值和按值参数已有前端选择的 `class_assign_function`，但聚合中递归 class 复制缺少对应 resolved metadata。后续应在语义层确定复制方法及嵌套字段 ABI，MIR 按值边界处理 move、部分构造与异常回滚；不能由 codegen 单凭方法名选择 overload。具体验证矩阵与放开 EH 边界的前提见实现计划。

补充多个动态 owner 的异常回归：后构造对象的析构写入 2 后抛异常，前一个对象仍析构写入 1，最终结果为 21；相关 3 项集成测试通过。


### 2026-12-05 当前示例与待修探针复核

在 `b59e50bf6` 上重新执行索引中未核对预期值的 22 个示例：18 个由 zero-cost EH/类值生命周期边界拒绝，`patterns/factory.cy` 仍报 `Cannot assign Square to Circle`；`algorithms/insertion_sort.cy`、`quick_sort.cy` 分别运行返回 52413、51423，仍待核对示例按值传参意图；迭代器观察项返回 203、语义未规定。另行执行 12 个待修探针，其中动态对象析构异常的外围局部 cleanup 已通过，其余 11 个仍失败。`03deb2da3` 提交后的 98 个标记通过示例在 LLJIT 和原生构建均通过；后续 MIR 修改后的动态派发相关三个示例也已复跑通过。全量单元测试在 `6d989bc41` 隔离快照运行，不能作为后续提交的全量通过证明。

循环条件临时值的重复构造复现也已通过原生构建确认：循环执行三次，作用域退出时只观察到一次析构，实际返回 1、预期 3，与 LLJIT 一致。


### 2026-12-05 全量 unit 与 callable ABI 测试修正

`6d989bc41` 隔离快照全量 unit 完成：4612 通过、2151 个子测试通过、9 失败。九项均集中于 `test_callable_storage_abi.py`，并在更早的 `0cb146dba` 快照逐项复现；其断言仍只查找旧的普通 MIR 清理指令，或在缺少函数上下文时登记聚合 owner。更新测试以同时检查带异常边的 aggregate/container/slice 清理 metadata，并在真实函数入口校验 variant owner flag；保留原有递归 callable ABI 和清理数量断言。

修改后该文件 202 项、3 个子测试通过；相关 callable gate、聚合异常和动态 owner 回归 10 项通过。Ruff 对该旧测试文件仍有原基线的 6 条告警，本批未增加告警；完整测试需在最终提交版本重跑。


### 2026-12-05 class 元素替换的构造失败

独立 LLJIT 复现：`list[Item]` 原元素 `value = 1`，执行 `values[0] = Item(2)`；构造器写入 `value` 后抛出 `ValueError`，catch 读到 2 而非旧值 1。原因是赋值目标的直接构造路径先销毁旧元素、再在原地址执行可能失败的构造；普通局部重定义先求值右侧，因此同一赋值形态的失败行为不一致。新增待修复测试，目前失败。须同时处理可能抛异常的旧析构、部分初始化、外部可观察对象地址以及 list/array/ref/field 目标，不能仅把构造搬到临时槽而假设 `self` 地址不可观察。

同一构造失败程序经原生构建后也返回 2（预期 1）；动态 owned result 的嵌套字段析构复现经原生构建返回 1（预期 11）。两者均不局限于 LLJIT。

扩展同一构造失败矩阵后，class 字段、`ref` 解引用和 array 下标目标均与 list 下标一样返回 2 而非 1；四种目标共享直接构造路径。该问题应按赋值目标生命周期契约整体处理，不单独修补 list 下标。

地址约束已通过实际程序验证：类元素构造器将 `ref(self)` 保存在字段内，替换后再修改目标字段，通过保存的引用读取应观察到新值 99；当前路径通过。已加入通过的回归，防止后续异常修复把对象构造在临时地址后直接搬移，留下指向临时槽的自引用。

`ref(self)` 元素替换的地址约束也经原生构建验证，修改目标字段后通过自引用读取的返回值为 99。

循环临时值的 LLVM 取证：`evaluate` 的 `Item_ctor2` 是 `while_cond` 内的 `alloca`，每次条件求值产生新地址；作用域 cleanup 却仅引用该静态 SSA 名称对应的最后一次执行值，故三个实例只析构一次。运行时登记必须保存每次成功构造的地址并在所属作用域按实际构造顺序清理；不能通过将单个栈槽提升到入口来解决，因为 vref 和 `ref(self)` 可能持有这些地址。


### 2026-12-05 owned-result 单元夹具补齐

当前生产代码快照的全量 unit 在 `test_mir_owned_result.py` 发现一个由本轮 MIR invoke 改动暴露的夹具失败：该隔离 cleanup host 未实现 `_uses_zero_cost_exceptions`。夹具现明确返回 false，继续验证无异常后继时的普通销毁指令；真实 zero-cost 异常边仍由局部/跨函数 catch 与多个动态 owner 的集成测试验证。该单元文件及相关集成共 6 项通过；全量快照其余结果仍待结束，快照中此项失败不能算作通过。

`436a736bf` 隔离快照全量 unit 最终结果为 4621 通过、2164 个子测试通过、1 失败；唯一失败为上述已修复的 owned-result 隔离夹具，复测通过。当前 `14747bd32` 快照全量 unit 已重新启动，结果未出。后续仅有 review 文档和独立集成回归增加，不改变生产代码。

`14747bd32` 隔离快照完整 unit 重跑通过：4622 passed、2164 subtests passed、1 条既有 pytest 收集警告，耗时 1229.26 秒。此快照包含目前生产代码，之后的提交仅为 review 记录和额外独立集成回归；未跟踪的待修复 integration 探针不属于本次 `tests/unit`。`436a736bf` 的唯一失败夹具已在此版本得到修复。


### 2026-12-05 综合项目 gate

已执行 `python -m tools.compiler_runtime_optimization_gate`。首次运行缺少预构建 Fibonacci C++ 基准；在 `/private/tmp` 构建对照后重跑，callable ABI、析构策略、外部生命周期和 primitive 检查通过，异常 ABI 扫描覆盖 204 个 Cy 源文件，其中 19 个报错文件恰为当前 19 个失败示例，因此总体 gate 仍失败。重跑时临时 C++ 对照使用 `-O3`，另按报告所标示的 `-O2` 在临时目录重建并单独执行相同 Fibonacci 三次/IR/原生 guard：通过，Cy/C++ 最佳时间比为 0.977（阈值 1.25）。这些结果不改变示例和独立回归仍待修的状态。`python -m compileall -q cyc typeflow tools` 通过。


### 2026-12-05 函数退出分支的名称绑定

`factory.cy` 的提前返回分支首次创建 `shape`，名称解析仍把声明留在函数后续路径，使后续 Square 被误判为给 Circle 赋值。对能证明离开函数的分支，名称解析保存独立绑定及 HIR 元数据，MIR 在该分支 cleanup 后恢复名称映射，并为不同声明分配不同的入口槽；分支前绑定继续共享。不引入自动 variant 合流。`break` / `continue`、局部函数与本函数异常区域可能抵达其它路径，当前分析对未完整建模的结构保守保留原有规则。

对象正常和抛异常析构、嵌套/elif、已有绑定、循环 break、闭包捕获和 try/finally 增加回归；`factory.cy` 的 LLJIT 与原生执行均返回 50。独立快照的作用域、引用和 variant 集成 523 项通过；新增场景及其原生路径 7 项通过。当前工作区的作用域、引用、variant 及新增回归集成共 530 项通过；相关单元与新增集成共 92 项、155 个子测试通过；Ruff、BasedPyright 和 compileall 通过。全量 unit 和示例复核仍在运行。


### 2026-12-05 分支合流对象的生命周期缺口

独立探针在 if 的落通分支中构造 A，另一分支 return，if 后再次访问 A。当前分支 scope cleanup 在合流前已析构 A，返回 112；若对象保持至外围作用域退出应为 102。相同类型的两分支在 `3d295dcaa` 前后均返回 112；不同类型的退出分支是本次绑定修复新允许到达的情况。待修回归 `tests/integration/test_branch_fallthrough_lifetime_integration.py` 的两个子测试均失败。需要让语义绑定的可见范围与 MIR 资源所有权范围一致，处理条件构造标志、异常和循环出口，不能仅延迟全部分支清理或按示例名称修补。

`3d295dcaa` 上的示例核验：99 个索引通过项 LLJIT 与原生均通过，21 个未核对；异常 ABI 审计 166 个示例源，18 个报错，全部属于仍待处理边界。全量 unit 测试尚在运行。


### 2026-12-05 动态 cleanup 顺序与异常 class 字段复制

循环条件两处依次构造 A1、B2、A3、B4，退出时应逆序析构为 4321，当前只清理最后两个得到 43。普通局部对象与两段循环临时值交错、第三次构造失败、第三次析构失败的探针也均失败；原生构建与 LLJIT 一致。运行时登记必须与普通 owner 共用顺序：scope 水位在首次构造前进入 unwind 范围，构造成功后登记，析构前弹出，异常期间继续清理剩余实例并恢复原异常。静态构造点分别维护栈会破坏交错顺序。

`Problem(Exception)` 含 `list[int64]` 字段时，现有异常 class 资格豁免允许按值浅复制。局部复制、按值参数和字段复制改变原对象或释放共享存储，实际分别为 4、0、4，预期均为 42；三个反例在 LLJIT 与原生均复现，待修测试 `tests/integration/test_exception_class_owned_fields_integration.py` 三个子测试失败。堆删除时直接放开字段递归析构会令已有浅复制副本悬空并 abort，隔离原型因此未合入。需要先解决递归复制、别名、异常回滚及 payload 与 by-value storage 的资格边界。


### 2026-12-05 class 原位替换的失败语义冲突

list/array 文档要求覆盖时先析构旧元素；实测旧析构可通过别名观察旧地址和旧值，新构造器又可保存最终 `self` 地址。构造失败时已执行的旧析构副作用不能撤销，先在临时槽构造再搬移则会破坏 self 引用。构造失败后旧槽内容、外部别名和 self 引用都观察到新写入的 2；旧析构自身抛异常的字段案例还会在外围清理时再次析构同一字段。以上 LLJIT 和原生一致。现有强回滚期望、最终地址可观察性和析构副作用之间需要明确失败契约，用户选择待答复；不能未经确认改变 ABI 或仅靠临时槽绕过地址约束。


### 2026-12-05 已证明短路路径的不可达右侧

布尔表达式即使左侧静态证明会短路，旧 MIR 仍 lowering 右侧并错误触发条件临时值的所有权边界。先完整求值左侧并保留副作用与异常，再在结果可安全证明时跳过右侧；证明仅覆盖布尔字面量、静态类型反射和布尔组合，不使用 Python 无限精度推断固定宽度算术，也不静态折叠异常动态类型。不可证明的右侧仍遵守现有动态 CFG 和生命周期限制。

隔离快照 11 项新集成与 3 个子测试通过，其中 4 项同时原生验证；扩大集成 817 项、38 个子测试，反射 96 项，MIR 单元 153 项、10 个子测试通过；99 个通过项 LLJIT 示例无失败。当前工作区的短路与反射集成 112 项、3 个子测试通过，Ruff 与 BasedPyright 通过。对分支绑定提交的全量单元测试在 Python 垃圾回收耗时后中断，中断前 1282 项和 903 个子测试通过；这不是全量通过，须在后续修复稳定后重跑。


### 2026-12-05 HIR 运行时语法子节点遍历

通用 HIR walker 漏掉 ref/cref 目标以及删除、slice、反射和数组/泛型构造中的运行时语法子表达式；仅通过 `ref(imported_global)` 使用外部全局变量时，依赖收集漏掉该变量，MIR 报 Unknown lvalue。遍历补齐这些子节点，保留函数默认参数与 match 的既有结构，并禁止沿 resolved_def、scope 等反向链接递归。变参克隆和实例化对新增节点分别验证绑定身份保留与重新绑定。

隔离快照中异常、动态 ABI、泛型、变参和引用集成 1235 项、42 个子测试通过；相关单元 227 项、66 个子测试通过；9 组跨模块场景在 LLJIT 与原生分离构建通过。泛型构造的 resolved_call/fallback 默认依赖和 split object 对未调用嵌套默认值的过度依赖仍未完成。


### 2026-12-05 HIR 遍历修复后示例与字典边界复核

`b6715c036` 的 99 个索引通过示例在 LLJIT 与原生构建均无失败；异常 ABI 审计 166 个示例源，18 个文件仍报错。此前将 `repository.cy` 描述为动态字典访问问题的判断不够准确：独立字典的动态 key 读写及 class 通过 `ref[dict]` 借用访问均可运行，原示例的拒绝路径涉及自身持有 dict 字段的 class 值及其生命周期；已修正示例索引，不将绕过类值边界的借用探针误认为该示例已修复。


### 2026-12-05 动态 owned result 的异常后释放

动态对象析构回调抛异常时，runtime destroy 中的后续 data 释放和 header 清零被异常跳过。codegen 生成异常安全 wrapper：正常路径调用一次原 destroy；异常路径将 type id 置零、再次调用原 destroy 只释放 data 并清空 header，再恢复原异常。真实 runtime 探针覆盖 null、未初始化、部分构造、析构异常和重复销毁，跨模块对象析构异常及外围 owner 清理在 LLJIT 与原生均验证。隔离快照相关集成和单元 321 项、23 个子测试通过；当前工作区相关集成和单元 214 项、7 个子测试及跨模块原生回归通过，Ruff、BasedPyright 和 compileall 通过。本批没有放开内嵌 owned 字段的复制与析构限制，二次异常恢复仍不承诺。


### 2026-12-05 手动释放 ref 与 class 值复制复核

复现中 Child 的 `__del__` 手动删除 ref 目标，而默认 class 复制只是逐字段复制；两份值随后析构可能删除同一目标。语言文档明确 ref 不自动拥有目标，需要资源独立复制时由类提供对应复制逻辑，当前文档未承诺将 ref 自动深复制。此前只凭旧版本返回 42 将此案例判为必须阻止的编译器回归过于武断：旧版本同时漏掉了字段析构。按析构体效果保守跳过递归 cleanup 的原型又让合法的内嵌标量方法析构从 2 次降为 0 次，构成可观察行为回归，因此没有合入。后续须遵循明确的复制与析构契约解决真正的 owned 字段问题。

### 2026-12-05 原位替换异常契约的用户决定

用户确认：`boxes[0] = Box(2)` 先析构旧元素，再在原地址构造新元素；异常时保留已发生的状态，不回滚。此前要求构造失败后恢复旧值及等待用户决定的记录仅为历史讨论，以本决定为准。已改正目标探针：list、array、字段与引用目标在构造器先写 2 再抛异常时观察到 2；另一个 list 探针证明当前作用域清理仍会对未构造完成的元素调用完整 `__del__`，实际 1 次、预期 0 次，尚未修复。不同地址别名与容器各元素需要一致的构造状态；不能通过取消整个容器清理来丢弃其他有效元素。隔离快照 `9720711c1` 完整单元测试 4622 项、2164 个子测试通过，1 条既有 collection warning；该结果不覆盖之后提交。

### 2026-12-06 构造器中字段覆盖的异常控制流

构造器二次写入已初始化的 class 字段时，旧字段析构可能发出 invoke 并切换到正常后继，原实现却覆盖原 cleanup 块的终结指令并遗漏后继终结指令，导致 LLVM IR 验证失败。修复在析构开始前清除字段初始化标记，避免 unwind 重复清理，并将后续跳转写到实际当前块。构造参数仍在旧字段析构前求值；新构造成功后重新登记字段。定向回归覆盖旧析构失败、新构造失败、参数求值失败、字段自赋值、条件初始化、嵌套字段及跨模块调用，LLJIT/native 均验证；隔离快照相关宽回归 984 项及 38 个子测试通过。该修复不解决一般引用别名和容器元素的失败状态，也未放宽 owned class 的 EH 限制。

### 2026-12-06 堆对象分配的目标布局

`new` class 和固定数组此前用字段大小简单求和来申请内存，忽略内部及尾部 padding；例如 `{bool, int64}` 申请 9 字节，而目标 LLVM 布局占 16 字节，数组会进一步放大差异。改为对目标类型的空指针做非 inbounds 单元素 GEP，再转换为字节数，由目标 LLVM DataLayout 决定存储跨度。该修复保留现有对象布局与分配 ABI；回归在 O0/O2 的 LLJIT 和原生构建覆盖带 padding 的 class/数组、空 class、自引用和构造异常释放。隔离快照相关回归 494 项、3 个子测试通过；不代表 list/dict 的 stride、variant payload、基类偏移及旧对象布局兼容已经解决。

### 2026-12-06 分离对象 result-layout 析构符号

多个 source dependency 的独立对象中，result-layout 指向的 drop helper 会被内部化；主对象克隆 descriptor 后引用同名外部符号，native 链接报 undefined。依赖对象增加 provider 专属转发符号并保留原内部 helper，物化 descriptor 时从 dependency IR 或 sidecar 解析对应提供者，避免同名实现被别的对象抢占。旧式外部 canonical 符号保持优先；必须克隆且多个新 provider 无法判别时报告歧义。回归覆盖真实多依赖原生与 LLJIT、同名不同实现、仅 dependency IR、旧 sidecar、优化和不可导出 linkage；隔离快照相关集 259 项、18 个子测试通过。本修复不解决不同 sidecar 对相同 i64 类型标识的 signed/unsigned 写法规范化。

### 2026-12-06 指针差值和原始分配的目标跨度

引用差值与 `alloc(T, n)` 原来依赖忽略 padding 的 `_abi_sizeof`；带 `bool` 和 `int64` 的 tuple 相距两个元素时得到 3，带同类字段的 class 原始缓冲也分配不足。提取目标布局跨度生成 helper，与 `new` 共用非 inbounds GEP 和 ptrtoint，再分别用于指针差值除数与原始分配每元素大小。回归覆盖差值为正、负和零，以及记录实际字节数与释放次数的原始分配；O0/O2、LLJIT 和原生均通过。相关集成 72 项、单元 210 项及 15 个子测试通过。容器 stride、variant payload、基类偏移与混合对象 ABI 仍待修复。

### 2026-12-06 容器创建和复制的目标跨度

list、dict、set 创建及其复制/切片创建原先按字段大小之和设置元素大小，导致有 padding 的 tuple 值被截断。复用目标 LLVM GEP 的跨度生成器，在各容器创建边界传入真实大小；既有容器句柄和 runtime ABI 保持不变。回归覆盖跨模块嵌套 list 返回、复制、切片和拼接、dict 值独立复制，以及带 padding 的 class key 和 set；基线中前两类失败，修复后 O0/O2、LLJIT 和原生均通过。容器及异常集成 150 项、15 个子测试与结构单元 22 项、32 个子测试通过。variant 的静态 payload 和字节 hash/比较、跨版本对象兼容及基类偏移仍待修。

### 2026-12-06 多重继承地址与跨模块 class 布局

base-view 调整原先将前置字段大小相加，忽略后续字段的对齐；改为对完整派生类 LLVM struct 的对应字段生成 GEP，由目标布局决定偏移，末尾无字段基类使用 struct 末端。进一步发现导入派生类时 HIR 依赖闭包未包含未显式引用的基类与字段类型，导致调用方与依赖独立编译出不同字段顺序；现在从 class 基类和字段类型递归收集布局依赖。回归覆盖次基类前的 padding、跨两层模块的基类、空末尾基类，以及 O0/O2 的 LLJIT/native；相关集成 213 项、13 个子测试，单元 228 项、41 个子测试通过。已修改的旧单元测试文件本身的 6 条 Ruff 诊断在基线上同样存在，本次未对无关内容重新格式化。

### 2026-12-06 闭包环境的目标跨度

闭包环境创建和 copy callback 以前按字段大小求和计算单项 size，含 bool 与 int64 捕获时遗漏 padding。两条路径均复用目标 LLVM 布局跨度生成器，并保持已有 `cy_alloc(size, 8)` count 不变；此前 count 导致过量分配，不能据此将此例误报为内存不足。回归记录每次实际 size/count，验证闭包创建、复制和调用，基线失败而修复后 O0/O2 的 LLJIT/native 通过；相关集成和单元 332 项、3 个子测试及静态检查通过。

### 2026-12-06 固定快照示例与异常 ABI 复核

在隔离快照 `13d0fdd4d` 中，示例索引已有预期值的 99 个程序分别以 LLJIT 与原生构建全部通过；另有 21 个未核对预期值。166 个 Cy 示例的 exception ABI 审计中仍有 18 个编译错误，审计以非零状态结束，不是完整通过。该结果不覆盖之后的闭包布局提交，也不包含待修的独立集成探针；完整单元测试仍在该快照上运行。

### 2026-12-06 HIR 完整遍历后的异常类型检查回归

固定快照完整单元测试发现，扩展 `HirIsinstance` 子节点遍历后，已有异常记录容器的类型检查被误判为 payload 逃逸：类型检查只观察记录，不读取 payload，不能因当前尚未允许 payload 字段访问就递归到容器引用并拒绝。安全视图判断现在直接识别常量下标上的类型检查；异常 guard 的匹配与未受保护 payload 拒绝仍由原分析负责。原失败案例和 20 项相关 guard 测试通过，HIR 运行时遍历集成及单元 9 项、19 个子测试通过；完整单元测试还发现其他待定位失败，不能据此声明全套通过。

异常类型检查修复后的完整 `tests/unit/test_codegen_eh.py` 专项回归：854 项、50 个子测试通过。该结果不替代完整 `tests/unit`。

### 2026-12-06 HIR class 方法的声明身份

class 方法此前到 MIR 才补写 owner；语义阶段跨模块依赖收集可能把不同 class 的同名方法误认为顶层同名函数。名称绑定时登记方法的声明 class，泛型 class 具体化时将模板 owner 更新为实例 class；继承接口错误诊断继续显示用户调用时的接收者。HIR 单测覆盖普通类和泛型实例，隔离快照相关回归 641 项、19 个子测试，索引 99 个已标记示例的 LLJIT/native 均通过。该前置修复不包含默认参数作用域、跨模块模板特化和 owned class 复制的后续工作。

### 2026-12-06 基类布局 gate 和 ABI 测试替身修正

完整单元测试发现基类地址重构后 callable ABI gate 仍调用已删除的 `_class_field_byte_offset`，触发多项连锁失败。gate 现通过真实 class 布局声明检查递归字段 callable metadata，删除旧宿主声明及旧审计豁免。dependency drop provider 新逻辑读取既有 `result_layout_headers`，相关 mock 增补真实集合已有的该字段；后端单元与依赖析构集成共 51 项、10 个子测试通过。另一个快照的 native runtime 文件检查失败是快照仅链接 lljit/src、缺少 lljit 根文件所致，重跑须链接完整子模块；不得当成生产回归。

### 2026-12-06 Python 编码规范审计

默认编译器范围审计发现本目标先前修改遗留的长行、公开方法文档与布局 helper 的忽略说明；已只修正这些问题，不改变语义。`tools.audit_python_coding_standard` 通过，634 个模块、0 项新增 finding；对应 Ruff、BasedPyright 与 compileall 通过。

### 2026-12-06 动态构造的最终地址与递归字段清理

旧 boxed helper 在临时槽构造后整值搬迁，动态 owned result 中构造器保存的 `self` 地址会失效；直接改旧 helper 又会破坏其参数别名和构造失败时的外部 ABI 行为。新增可选 provider 能力，将在最终地址构造的 helper 与目标布局及其 drop 成对选择；旧 provider/caller 和 variant 路径保持旧 ABI。新 drop 复用现有递归 class cleanup 与 owned-field 保护。回归覆盖字段析构、借用复制、构造异常、自引用地址、独立 object、O0/O2 及 macOS 符号替换回退；主树定向 26 项、19 个子测试及静态检查通过，隔离快照相关宽回归 300 项、57 个子测试通过。ELF/COFF 仅验证对象重定位，尚未做相应系统运行时验证；普通 variant、owned 字段复制与旧版描述符布局问题仍待修。另在此批之前的主树上完整 compiler gate 单元通过 95 项、747 个子测试。

动态构造候选在主工作区进一步通过 vref、跨模块析构、继承布局、HIR 依赖与 ABI 的联合回归 252 项、44 个子测试；compiler 范围编码规范审计通过。

### 2026-12-06 动态构造提交的固定快照复核

固定快照 `85832eb71` 中，已有预期值的 99 个索引示例在 LLJIT 和原生构建均通过，另有 21 个未核对预期值。对 166 个 Cy 示例的异常 ABI 审计仍有 18 个编译错误，审计以非零状态结束；不能把通过的 99 个示例视为全部问题已修复。完整单元测试正在较早的 `6358cbc7e` 快照上运行，不能用于证明本提交全量通过。

返回值 cleanup 的隔离原型修复多类泄漏，但 `variant` 包含自定义复制 class 时新增重复释放；tuple 包含同类资源的重复释放则在主树已有。聚合成员的复制必须携带语义阶段确定的递归复制计划及部分构造失败清理，不能直接合入该原型。普通 variant 的静态 payload 仍按字段大小求和，带 padding 成员按值传递可能截断；旧对象与修改布局的对象混合链接也可能静默产生错误，修复须同时解决目标布局查询及版本兼容。

跨模块约束参数函数的实例当前错误地外部化为模板原符号，单纯改由调用方生成后又会丢失依赖模块私有 helper 的链接能力；隔离实验仅用于定位，尚未形成安全修复。默认参数定义域原型也因导入声明身份、缓存共享与 TypeFlow 元数据契约尚未解决而未合入。

### 2026-12-06 未完成生命周期探针复核

在 `b0f4cdc35` 主树运行七组待修集成探针，结果为 24 项失败、4 项通过及 3 个子测试通过。失败覆盖条件及循环临时 owner 的动态 cleanup、class 拥有字段的递归复制、异常 class 值复制，以及 list 元素原位替换后对未完成对象的错误析构；这些是目标未完成的证据，未计入索引示例通过数。返回值 cleanup 原型不仅在 `variant[Box, int64]`，也在 `list[Box]` 的 finally 覆盖中引入重复释放，LLJIT/native 均复现；复制 hook 与成员级异常 cleanup 必须共同解决。

跨模块模板隔离原型中，导出私有函数后可解决私有 helper 的链接，但依赖私有全局变量仍缺失符号；额外导出变量只验证了该简单路径，不代表完整方案。另一个 imported generic method 实例仍以 `_add_int64` 未定义失败，不能将普通函数特化的局部改动当作完整的实例归属方案。

### 2026-12-06 导入绑定与缓存身份的兼容性测试

同一函数通过 namespace 和 direct import 同时使用时，源声明身份与每个绑定的外部符号不能混为一谈；直接在共享声明上统一改名会污染循环加载并破坏 TypeFlow 报告。新增行为回归覆盖两种导入顺序、直接调用和函数值的 LLJIT 与分离对象构建，并检查约定的模块限定导出以及重复语义加载的缓存入口身份。主树 4 项、8 个子测试通过，Ruff 和 BasedPyright 通过。默认参数定义域和共享导入图的正式修复尚未完成。

### 2026-12-06 数组赋值暂存的所有权转移

异常安全赋值将右值和待析构旧值暂存为已拥有的 array SSA，但 STORE 边界始终递归复制数组，暂存 owner 因而被丢弃，嵌套 list 产生泄漏。现在 STORE 只对拥有且未转移的数组消费其所有权；借用源、普通 ARRAY_COPY、递归复制及 CALL/INVOKE 保持复制语义。现有两个 array owned 标记产生点均只有一个静态 STORE 消费者；若未来允许同一 owned SSA 跨分支多次消费，必须强化 MIR 的路径敏感所有权契约。

行为回归计数非空 list 分配与释放，并覆盖嵌套数组、借用值独立性、循环分支、自赋值、旧元素析构异常及数组按值调用/返回；LLJIT O0/O2 和 native O0 通过。隔离快照宽回归 930 项、52 个子测试通过；主树新测试与导入契约联合 6 项、12 个子测试，Ruff、BasedPyright 和 compileall 通过。本修复不解决 class 成员递归复制、pending return 清理或原位替换失败后的元素状态。

### 2026-12-06 数组修复后的固定快照复核

在修复前的 `6358cbc7e` 固定快照，完整 `tests/unit` 为 4630 项和 2174 个子测试通过，1 条既有测试类收集警告；该结论不覆盖后续语义变更。数组修复提交 `012e6192e` 的固定快照中，99 个已有预期值的索引示例在 LLJIT 和原生构建均通过，另有 21 个未核对预期值。166 个示例源的异常 ABI 审计仍有 18 个编译错误并以非零状态结束。该新快照完整单元测试已启动，结果未出。

### 2026-12-06 namespace import 别名的 HIR 构造

`import dep as local` 的模块名属于 CST 的 `dotted_name` 子节点，而直接 NAME token 是可选 alias；旧 builder 将它当作包含模块名和别名的列表，导致 alias 丢失。现在根据 `AS` 读取实际 token，同时兼容普通与 decorated 两种 CST，未带别名的行为不变。回归覆盖普通和点分模块、同一模块的两个别名、循环导入调用、TypeFlow audit 和分离对象构建；隔离快照导入与重载集成 120 项、18 个子测试通过，主树定向 10 项、26 个子测试与 Ruff、BasedPyright 通过。点分模块分离对象链接及更复杂循环的 TypeFlow 错误在无 alias 基线也存在，尚未解决。

为避免重复运行，将 `012e6192e` 的完整单元测试中断；中断前 1261 项和 899 个子测试通过、1 条既有 collection warning。包含该提交及本次 alias 修复的固定快照单元测试仍在运行，不将中断结果称为全量通过。

上段的 120 项隔离集成结果来自仅链接 lljit/src 的快照，不作为完整环境验证。重新使用完整 lljit 子模块链接并将 cylang/bin 前置于 PATH，在 `0f15dad59` 固定快照运行 alias、import identity 和 scope overloader 的单元/集成集合，122 项、26 个子测试通过；主树定向结果不受快照配置影响。

### 2026-12-06 分离对象的 class 方法导出

名称解析允许跨模块调用 class 的下划线方法，运算符、索引、迭代和复制也会隐式调用特殊方法；源码依赖的导出扫描却只保留少数特殊名称，导致 LLJIT 可执行而 native 独立对象链接缺符号。导出扫描现统一包含语义可访问的所有 class 方法，并沿用语义准备阶段生成的重载符号；顶层私有函数规则不变。定向测试覆盖普通及双下划线方法、重载 `__assign__`、索引、完整算术和比较、迭代、跨模块继承和私有 helper，LLJIT/native O0/O2 共 2 项、25 个子测试通过；完整环境下相关宽回归 37 项、53 个子测试，Ruff 和 BasedPyright 通过。泛型方法实例归属、不同模块同名 class/符号碰撞，以及 O2 依赖全局变量在导出前被优化消除仍是独立问题。

### 2026-12-06 依赖结果析构 provider 的旧测试断言

先前 `4e15a24cc` 将跨对象 result-layout 的 drop 改为 provider 专属转发，两个 CLI 集成测试仍硬编码原 helper 名，导致本目标遗留失败。现从依赖 sidecar 取得实际 type id，检查主模块索引中的对应已物化布局和可链接 drop 声明，不再依赖旧 helper 拼写；provider 配对及旧 sidecar 的真实行为由既有集成测试覆盖。主树两项定向通过，完整环境相关测试 10 项、5 个子测试通过。该旧测试文件的 Ruff 导入排序等诊断在基线也存在，本次未进行无关格式化。

### 2026-12-06 方法导出提交的固定快照复核

`a90d3dabd` 固定快照的 99 个已核对示例在 native 全部通过。LLJIT 首次默认 20 秒运行有一个 `segment_intersection_edges.cy` 超时；单独复测返回预期 1，随后以每阶段 60 秒限制重跑 99 个已核对示例全部通过。超时原因尚未确定，不能将第一次结果直接抹去。另有 21 个索引示例未核对预期值；166 个示例源的异常 ABI 审计仍有 18 个编译错误。该快照全量单元测试仍在运行。

### 2026-12-06 泛型模板来源身份

跨模块泛型调用方的 HIR 深复制使同一模板出现不同 Python 对象，`type[Box[int64]] = Box` 因对象身份比较而错误拒绝。模块加载保留源路径、解析文本摘要及声明位置，语义阶段只在两个值均为泛型模板且来源身份完整一致时认定同源；具体实例与来源未知情况不按此身份合并，内部 key 不参与外部 ABI。回归覆盖同一源模板的 clone、不同源路径及源码版本、同名不同模块、不同类型实参和缺失来源；LLJIT/TypeFlow 定向通过。隔离快照相关宽回归 470 项、47 个子测试，主树定向 15 项、12 个子测试及 Ruff/BasedPyright 通过。分离对象的泛型实例链接及递归复制图尚未解决。

### 2026-12-06 依赖 ABI 准备与优化顺序

分离依赖对象的全局变量原先在公开导出前经 LLVM 优化，未被依赖模块自身读取的值可能被消除，调用方在 O2 链接报 undefined。依赖编译现使用独立 HIR/IR 图，在目标等级的唯一一次优化前完成公开函数/全局、生命周期和 drop provider 准备，优化后再绑定 fresh constructor alias；普通 `compile_file` 签名及共享缓存保持原样。回归覆盖 O0–O3 全局初始化与依赖内修改、正常及失败准备的缓存隔离、真实 provider/旧 sidecar 和 macOS 符号替换。完整环境隔离快照优化 CLI 119 项、135 个子测试，编译/构建/ABI 相关 131 项、66 个子测试通过；主树定向 14 项、11 个子测试、Ruff/BasedPyright 通过。跨模块 const 引用和调用方直接写入导入全局仍有独立失败；ELF/COFF 的动态符号替换尚未运行时验证。

### 2026-12-06 局部 class 直接构造重赋值

HIR 将已绑定局部变量的 `item = Item(...)` 标记为原变量重赋值，但旧 MIR 在临时地址构造并按值写入，破坏构造器保存的 self 地址，也无法遵守旧值析构/新构造异常的状态契约。现复用已解析的原位 assignment 降低：先求值参数，按 guard 析构旧值，在原地址构造并仅在成功后登记；未初始化局部声明使用初始 false 的 guard。保留已解析 `__assign__` 的优先级，普通浅值写入恢复此前的 owner 状态，避免把既有复制缺口变成重复释放。

隔离快照在完整 lljit/cylang 环境的 LLJIT/native O0/O2 定向 1 项、50 个子测试与相关宽回归 404 项、17 个子测试通过；与基线对照的普通浅复制、hook、异常及分支案例未见新增析构。主树联合局部测试及待修容器探针为 3 项、53 个子测试通过，容器未完成对象重复析构和旧析构失败重复调用两项仍失败；Ruff 和 BasedPyright 通过。该修复不覆盖 ref 别名、字段或容器元素的共享地址状态，也不解决普通 copy-initialization 的所有权和泄漏。

### 2026-12-06 局部原位修复后的固定快照复核

`a90d3dabd` 固定快照的完整 `tests/unit` 通过 4645 项、2186 个子测试，1 条既有 collection warning；此结果不覆盖后续模板身份、依赖优化顺序和局部原位语义修改。最新 `e33ec10a1` 固定快照的 99 个已核对示例在 LLJIT/native 均通过，另有 21 个未核对预期值；166 个示例源的异常 ABI 审计仍有 18 个编译错误。该最新快照的完整单元测试已启动。

原位失败的共享地址状态仍未闭合：真实跨模块裸 ref 示例在 LLJIT/native O0/O2 均重复析构；旧 O2 依赖可能内联析构和构造，不能通过链接时拦截方法调用补状态。对象及首字段或首基类可能共用地址，状态身份还须区分子对象；list 扩容、切片、复制与删除须同步迁移或清理状态。不能仅给新对象附加进程表而假定旧对象能参与协议。

`e33ec10a1` 主树再次运行七组待修生命周期探针，仍为 24 项失败、4 项通过及 3 个子测试通过；局部直接构造修复没有解决动态 scope owner、class owned-field 复制或容器元素失败状态。完整测试失败列表保留在本地验证日志，不作为索引示例通过的证据。

### 2026-12-06 泛型实例默认表达式的类型替换

泛型实例化此前只替换参数类型及函数体，漏掉参数默认表达式内的 `T()`，导致本应成立的调用报未定义 T。普通函数、泛型 class、interface 槽和后置单态化现在对独立实例的默认表达式复用类型对象替换，并补齐泛型构造、反射与数组等语法子节点；模板及不同实例互不修改。隔离完整环境相关 unit 22 项、37 个子测试，新增/导入集成 7 项、8 个子测试，vref 集成 53 项及 scope/container 373 项、8 个子测试通过；主树定向 10 项、6 个子测试，相关生产代码和新增集成 Ruff/BasedPyright 通过。旧 `test_monomorphize.py` 的 Ruff 和 BasedPyright 诊断与基线一致。定义域默认绑定、泛型+变参、`T(args)` 和 interface wrapper 非字面默认参数仍是独立限制。

### 2026-12-06 局部原位修复后的全量单元差异

`e33ec10a1` 固定快照完整 `tests/unit` 为 4650 项、2186 个子测试通过，2 项失败，1 条既有 collection warning。旧构造赋值测试仍要求临时对象的三次析构，违背用户确认的原位契约；现改为验证旧对象 7 先析构、新对象 9 在作用域结束析构，且继续验证 LLVM IR 与 zero-cost EH。主树目标及相邻测试 3 项通过。另一个失败是局部重定义复用 assignment 时写入合成 HIR 的 `resolved_type`，触发 MIR/HIR 结构门禁；正在改为跨 lowering 接口显式传递类型，尚未解决。

MIR/HIR 结构门禁的另一项失败已修复：局部重定义复用构造赋值时不再修改合成 HIR 的 `resolved_type`，而是将已解析目标类型作为 lowering 参数显式传递，不扩展审计白名单。主树结构门禁、局部生命周期和更新后的 EH 行为测试共 4 项、50 个子测试通过；Ruff 通过，BasedPyright 无错误，`lower.py` 的一条 override 警告与基线一致。`e33ec10a1` 全量测试中的两项失败均已分别处理，仍需在最新代码重新运行完整套件验证。

### 2026-12-06 class 参数复制的异常效果

class 按值参数的 `__assign__` 在进入函数体前执行，旧异常摘要只分析函数体，导致调用者及已完成参数的 owner 在 hook 抛异常时可能漏清理。函数体分析与参数复制 hook 的效果现由共享入口汇总，递归 callable 调用也消费该结果；仅有声明的未知目标保守传播 unknown，函数体内 catch 不吞掉入口复制异常。隔离完整环境中异常/class 宽回归 173 项、90 个子测试，vref/owned cleanup 210 项、4 个子测试通过；主树新增及结构测试 11 项、30 个子测试、Ruff/BasedPyright 通过。hook 默认实参的补全和效果、class 深复制及部分初始化清理仍未完成。

### 2026-12-06 TypeFlow 泛型类型对象的解析优先级

HIR 已解析 `generic_type_object_type`，但 TypeFlow adapter 先把同名调用方变量当作运行时类型对象，导致 `T()` 在 audit 模式下被错误遮蔽。adapter 现优先消费语义阶段确定的泛型类型，再保留普通运行时类型对象变量的动态行为。完整环境隔离回归 adapter 168 项、bridge 39 项及定向测试通过；主树定向 7 项、8 个子测试，Ruff/BasedPyright 通过。apply 模式的更早 bootstrap 仍缺实例化信息，不属于本次修复。

### 2026-12-06 撤回未闭合的 TypeFlow 类型对象优先级

`ca3a7bf13` 虽让 audit 采用泛型类型 metadata，但当调用方同名 T 是 `type[Box]` 时，MIR 仍可能按错误的 `resolved_def` 构造 Box；audit 因而从拒绝变为接受错误执行。现撤回该 adapter 修改及其新增通过测试，保留本记录与隔离反例，避免把错误程序标为通过。复测该反例 audit 再次拒绝；off 模式仍会执行错误，apply 仍失败，三者均待根因修复。主树 TypeFlow adapter 与 bridge 回归 207 项通过。修复须同时约束泛型绑定、重新推断时 metadata 的失效、MIR zero-call 与类型对象值，不得仅调换 adapter 判断顺序。

### 2026-12-06 当前编译器代码的完整单元验证

完整 lljit 子模块及 cylang 环境下，`b5144fa7c` 固定快照的 `tests/unit` 通过 4657 项、2188 个子测试，1 条既有 collection warning。撤回 `ca3a7bf13` 后，已核对当前 HEAD 相对该快照在 `cyc/`、`typeflow/`、`tests/` 和 `tools/` 无差异；本结果覆盖当前已提交代码，不覆盖隔离原型或尚未跟踪的失败探针。同一固定快照 99 个已核对示例在 LLJIT/native 均通过，另有 21 个未核对预期值；166 个示例源的异常 ABI 审计仍有 18 个编译错误。

### 2026-12-06 TypeFlow 参数入口与效果分析的剩余缺口

当前主树独立复核五项行为契约探针均失败：已解析的参数复制 hook 对全局值的写入未进入报告；普通函数抛异常后分析仍可能沿正常路径产生确定值；同名局部/参数可吞掉或误接全局写入；默认表达式的副作用未逐次执行；依赖可变全局的摘要可能复用过期常量。探针允许安全的 unknown，失败表明存在错误的确定结果。进一步有跨模块同名全局和 variant 收窄反例，说明不能仅清除标量常量或只改 adapter；需要声明身份、调用入口求值顺序、正常/异常出口和摘要缓存共同闭合。隔离实验未合入。

### 2026-12-06 泛型类型形参的词法身份

泛型实例默认表达式中的类型对象以前按名称替换，调用者、类成员或局部声明的同名变量可能错误覆盖泛型形参，或反过来被错误替换；仅在 TypeFlow adapter 提前采用 metadata 会让 audit 接受 MIR 仍会错误执行的程序。现为函数和 class 的泛型形参建立词法作用域及来源身份，在实例化中绑定当前副本的形参；仅对已解析为相应泛型形参的表达式使用具体类型，并同步修正重新推断失效、MIR 类型对象和 zero-call 的消费。来源身份用于识别同一词法声明的副本，具体类型映射仍属于各实例上下文。

完整 lljit/cylang 环境的隔离候选完整 unit 通过 4665 项、2188 个子测试，1 条既有 collection warning；最终补丁和测试快照的 26 个文件逐字节一致，期间仅发生无语义格式整理与测试函数重命名。全新快照的词法绑定端到端 11 项、152 个子测试，scope/container 366 项，TypeFlow 定向 16 项、98 个子测试，bridge/apply 39 项通过；99 个有期望值的示例在 LLJIT 和 native 均通过，另有 21 个未核对。独立审查覆盖同模板不同类型实例、同名 class/method 泛型、局部 alias 和三轮重解析，未发现已测案例新增 audit 错误放行。

缺失类型作用域或 lookup 无结果时仍沿用原有按名回退，尚未证明不存在碰撞；循环导入、跨模块泛型实例及缓存跨源码版本失效、定义域默认表达式的绑定和副作用、动态关键字参数与泛型变参仍需独立修复，不能据此宣称泛型绑定全面完成。

### 2026-12-06 泛型词法绑定修复后的综合 gate

与 `b3e515273` 编译器代码一致的完整 lljit/cylang 隔离快照执行 `tools.compiler_runtime_optimization_gate`：callable storage ABI、析构策略、外部生命周期和 primitive support 通过，Fibonacci Cy/C++ 最佳耗时比为 0.975；整体仍因异常 ABI 扫描 204 个源文件中 18 个编译错误而失败。逐文件与 `b5144fa7c` 的示例审计比较，18 个错误集合完全相同，没有新增或减少。主树 `python -m compileall -q cyc typeflow tools` 通过；综合 gate 结果不代表已有 class owned-field、构造失败状态及动态作用域生命周期问题已解决。

### 2026-12-06 关键字收集参数的 TypeFlow 初始值

当前 HEAD `c27d26ff` 的真实程序 `def f(**kw: int64) -> int64: return kw["a"]` 及调用 `f(a=42)`，off/audit/enforce 在完整 LLJIT 返回 42，apply 预分析将 kw 错当 int64 并拒绝索引。HIR 的 `HirParam.is_kwargs` 指明收集参数，注解 T 是字典的元素类型；reporting 的初始参数环境现对该参数构造 `dict[str, T]`，其他参数和无注解路径保持不变。普通引用的 param target 不变；嵌套 dict/list、泛型、type-object 和引用元素的参数初始状态及未知键/未知长度均有单元验证。真实嵌套 dict 的四种 gate 均返回 42。

`*args` 不属于本候选：HIR 根据每个调用的实际 arity 和实参类型生成固定参数实例，当前并不强制实参匹配 `*args: T` 注解；`f(*xs: int64)` 实际可以接受 str，因此在未建立调用点专门化结果前以注解推断 tuple 元素或固定长度不 sound。对应迭代程序 off/audit/enforce 返回 6，apply 在 bootstrap 仍将形参错误视为 int64。另 `**kw: type[Box]` 的类型对象调用 off/audit/enforce 运行成功而 apply 仍因调用表达式被误识别为 deref 失败；初始存储类型修复不解决该独立缺口。初始环境的唯一生产调用方为 `analyze_semantic_hir_function_with_typeflow`，作用范围为独立函数报告和 return bootstrap，不修改 HIR/MIR、ABI 或运行时。

隔离候选定向测试 33 项通过；TypeFlow 主单元、HIR adapter、bridge、gate 和 fixture 共 2369 项及 587 个子测试通过，Ruff 与 BasedPyright 通过。补丁以 `git apply --check` 核对当前 HEAD，仍须评估后按目标分支规则处理。

`**kw: int64` 的显式 str 实参与动态 `dict[str, str]` 均经 off/audit/enforce 的语义检查拒绝、apply 的预分析拒绝；显式 int64 和动态 `dict[str, int64]` 在候选的四种 gate 均经完整 LLJIT 返回 42。对应类型检查分别由 `_kwargs_replacements` 和动态来源 `_check_assignable` 完成，与 `*args` 的现行特殊化不同。

验证：完整 lljit/cylang 隔离快照 TypeFlow 核心、adapter、bridge、gate 与 fixture 宽回归 2369 项、587 个子测试通过；新增定向 33 项及 Ruff/BasedPyright 通过。显式关键字和动态字典分别验证匹配与不匹配元素类型，四种 gate 均与参数约束一致。

### 2026-12-06 分支变量生命周期的用户决定

用户确认：在分支中新建的用户变量属于函数作用域，分支后可以使用，并在所属函数结束时析构；此前期待这些变量在分支块结束时析构的测试应按这一契约核对。读取前仍需满足 definite assignment；仅在某些路径成功构造的值必须记录实际初始化状态，不能在未构造、已销毁或构造失败时调用完整析构。该决定不直接规定编译器求值临时值的生命周期。动态 owner、交错构造顺序、异常和 finally 路径仍在隔离原型中，尚未实现，不把用户决定误记为现有编译器行为。

### 2026-12-06 关键字参数修复后的完整单元验证

完整 lljit 子模块与 cylang 环境下，`1315e898b` 固定快照的 `tests/unit` 通过 4678 项、2188 个子测试，1 条既有 collection warning（耗时 1589.42 秒）。该结果覆盖 `6f82b8e8e` 的 TypeFlow 关键字参数初始存储修复，不覆盖仍在隔离目录中的动态 owner、默认实参和 class 身份原型，也不覆盖尚未跟踪的失败探针。

### 2026-12-06 分支变量与调用身份的后续隔离审查

用户确认分支中新建的用户变量归函数作用域后，动态 owner 隔离原型发现循环内同槽重赋值、异常离开 try/catch/finally、与普通局部及临时值交错构造必须使用一致的运行时所有权状态；动态节点若在循环中直接 alloca 会栈溢出，故试验可回收节点、入口固定槽节点复用、动态临时构造前预约与异常范围清理。独立探针覆盖百万次重赋值、50,001 个同时存活的条件临时、内外层异常传播、用户异常 payload 和分配失败；这些仅适用于对应冻结版本。旧版完整 unit 为 4545 通过、134 失败，其中已确认 finally 路径有真实漏析构，另有 ABI 和静态结构检查，不能将失败简单归因于断言变化。后续区域帧试验修复已知最小反例并通过定向回归，但完整套件、所有 owner 产生点、数组部分构造及性能仍未闭合，未合入。

`match` 多 case 同名变量的 HIR 共享预声明没有接收推断类型，MIR 跳过槽；非 variant 的 class、容器与 callable 还缺预声明首次初始化和重执行的 owner 协议。隔离组合原型已覆盖部分案例，但初步类型回填使带 guard 的 wildcard 从基线拒绝变为接受未初始化读取；须先补足覆盖分析与 definite assignment、多变量合流和类型兼容，再结合生命周期验证，不能单独合入。

跨模块泛型 class 的同名类型及方法当前会按裸名混淆布局、基类、字段或目标，私有全局读写与默认表达式也可能绑定调用者的同名声明。隔离实验分别验证结构化来源与实例身份、provider 依赖和内部布局映射，但仍存在 vref 错误放行、未知身份、私有依赖导出范围、profile 内部名称泄漏和跨对象 ABI 未闭合；临时护栏可能过度拒绝，均未合入。动态 `**` 的当前实现还会忽略有默认值的调用参数，或多次求值/重算源字典；共享调用准备原型的 apply bootstrap、默认定义域、variant 分派与异常清理尚未闭合，也未合入。

已独立确认的既有资源缺口包括 pending list return 被 finally 覆盖时泄漏、返回捕获环境的 callable 未释放，以及普通数组表达式部分构造失败时嵌套 list 前缀的资源计数不平衡；它们均与现有主树对照，不能当作隔离原型新增回归或当作已修复。

### 2026-12-06：数组 iterator 来源单次求值（隔离验证）

`iter(array_source)` 曾在通用分派中先求值来源，再在数组 iterator 的地址/临时槽路径重复求值；带副作用的函数、下标及引用来源会执行两次，第二次求值还可能额外抛异常。数组与 tuple 的 iterator 都保存原地址或将右值物化到栈槽，故数组应与 tuple 一样在通用值求值前分派，让专用途径选择借用地址或物化且只求值一次；list、hash 及 class 协议仍消费通用路径的结果。回归应覆盖来源副作用、保存后借用别名、异常前缀、循环重入和 callable ABI，比较 LLJIT/native O0/O2。

现存独立限制：返回的 array/tuple 包含 list 等资源时，临时 aggregate 的 owner、复制及 cleanup 尚不完整；直接给物化槽登记 cleanup 无法证明地址没有已有 owner，也无法保证循环与异常路径正确。本调整不声称修复此问题。

基线 `ce71809036` 实测：返回数组、带副作用的嵌套数组下标、引用来源与 callable 数组各执行两次；第二次调用抛异常的对照意外进入 catch。隔离修复采用生产 IR provider 和完整 LLJIT 支持库，11 个样例在 LLJIT/native 各 O0/O2 得到期望结果，三个非 iterable 标量/引用类型仍与基线相同地拒绝。相邻 iterator、容器及异常路径 147 项通过；callable storage ABI gate、Ruff、BasedPyright 和 compileall 通过。定向样例覆盖已保存 iterator 的左值别名、ref/cref、返回临时值、循环、异常及 callable 闭包。完整 unit 在代码哈希一致的冻结快照中串行通过：4686 项、2188 个子测试，退出码为 0，1 个既有收集警告；完整日志见 `/private/tmp/cy-iter-freeze-v4-unit.log`。原始反例在 TypeFlow off/audit/enforce/apply 的 LLJIT O0/O2 也均只调用一次来源。

对含 list 的返回来源做创建/释放动态计数：array 路径基线为 6/0，本修复后为 4/0；tuple 对照均为 2/0。计数包含返回、物化和读取时的复制，不能把本次去除多次求值视作 aggregate 资源清理闭环。
不遍历 iterator 的最小反例 `/private/tmp/cy-iter-owned-minimal.py` 在 O0/O2 中进一步得到 array 基线 5/0、修复后 3/0，tuple 均 1/0，排除了元素读取复制才导致泄漏的解释。

### 2026-12-06 LLJIT 加载路径的验证更正

复核发现，在仓库及仅链接完整子模块的隔离快照中，`PYTHONPATH=.` 下 `import lljit` 实际加载 cylang 环境的 site-packages，只有明确设置 `PYTHONPATH=.:lljit/src` 才加载仓库子模块的 Python 包；项目子模块 native dylib 已核实导出 `lljit_cy_ir_type_element_count`。因此此前将仅用 `PYTHONPATH=.` 的完整 unit、示例及隔离探针称作“完整 lljit 子模块环境”的记录不准确；这些数字仅证明当时安装版环境的结果，不能证明仓库子模块版本已通过。包括 `b3e515273`、`6f82b8e8e`、`ce7180903` 与 `4b7bb3370` 的验证，均须用明确子模块路径重新确认。

已用 `PYTHONPATH=.:lljit/src` 在最新主树复跑关键定向测试，正在对 `4b7bb3370` 固定快照执行完整 unit；结果未完成时不得将其记为通过。隔离反射 alias、异源同名判断及结构接口缺方法的反例经明确子模块路径复测仍算错；checked vref cast 的 off JIT 仍错误通过，其余 gate 先拒绝、native 仍缺符号。此前使用安装版库的其他隔离实验必须逐项重测，不能自动继承这些结果。

`4b7bb3370` 固定快照以 `PYTHONPATH=.:lljit/src` 明确加载仓库 LLJIT 后，完整 `tests/unit` 通过 4686 项、2188 个子测试，1 条既有 collection warning（1265.80 秒）。最新主树对数组 iterator、泛型会话、`**kwargs` 初始类型的相关单元/集成，以及泛型合流、词法遮蔽和 kwargs 集成，分别通过 23 项/58 子测试和 28 项/140 子测试；`722418a27` 的显式引用调用复验 29 项通过。以上均使用仓库子模块路径；`722418a27` 固定快照的完整 unit 已启动，结束前不得报告为通过。

`722418a27` 固定快照明确使用仓库 `lljit/src` 的完整 `tests/unit` 已通过 4690 项、2188 个子测试，1 条既有 collection warning（1272.60 秒）。同一代码的示例核验在 LLJIT 和 native 两种模式各检查 99 个有期望值的程序，均 0 失败，另有 21 个未核对。该结果不包括未跟踪的生命周期失败探针；其中动态 scope、循环及短路临时 8 项仍失败，分支落通测试为 3 项失败、1 项通过，且与隔离身份原型的失败集合一致。

### 2026-12-06 仓库 LLJIT 综合 gate 与待修探针对照

与 `722418a27` 编译器代码一致的固定快照使用 `PATH=/opt/homebrew/Caskroom/miniforge/base/envs/cylang/bin:$PATH PYTHONPATH=.:lljit/src` 运行 `tools.compiler_runtime_optimization_gate`。异常 ABI 审计覆盖 204 个 Cy 源文件，仍有 18 个编译错误；逐文件与 `b5144fa7c` 的示例审计比较，失败集合完全一致。callable storage ABI、析构策略、外部生命周期和 primitive support 检查通过，Fibonacci Cy/C++ 最佳耗时比为 0.973；测试期间有并行测试，性能数字只记录该次运行。综合 gate 因上述异常 ABI 错误退出码为 1，日志与 JSON 分别为 `/private/tmp/cy-722-explicit-gate.log` 和 `/private/tmp/cy-722-explicit-gate.json`。

当前主树的七个未跟踪生命周期探针以仓库 LLJIT 对照：分支生命周期 3 项失败、1 项通过；动态 scope、循环临时与短路临时共 8 项失败；class owned-field、下标构造失败及 exception owned-field 共 13 项失败、3 项和 3 个子测试通过。计数为 pytest 和 subtest 结果，并非独立根因数。class owned-field 包含 zero-cost EH 不支持边界导致的编译拒绝；下标构造失败涉及未完成对象或旧值的重复析构；exception owned-field 既有错误结果也有进程异常退出。这些失败不属于 99 个已核对索引示例的统计范围。

### 2026-12-06 构造、赋值与异常清理的隔离审查

局部 `Alias = Box; box = Alias(42)` 的语义 HIR 可能记录复制 hook，而 MIR 首次声明实际直接调用构造器；含默认表达式的 hook 未执行时，不应把该表达式计入实际调用效果。局部重定义、普通赋值、全局初始化、泛型构造和已解析 setitem 的执行优先级并不相同。单纯扩大前端的构造器识别会产生新错误：模块全局 alias 原先被拒绝，隔离原型放行后在临时地址构造并浅拷贝，构造器保存的 `ref(self)` 随后观察到旧值。该原型未合入。应由语义阶段记录具体的构造、复制、setitem 或普通存储操作及已解析目标，让 lowering 和效果分析消费一致计划，并分别验证最终地址、初始化状态和异常 cleanup；不能仅以语法形状决定所有路径。

finally 内 catch 同名后重赋 list 的隔离反例表明，HIR 的 `redefined_target` 已指向外层 list 声明，但 MIR 在 catch-return 的 finally 副本按裸名找到异常记录槽，导致以异常记录布局读取 list 并写入错误槽。独立静态 cleanup 身份修复不足以解决赋值及 TypeFlow 同名状态；声明身份、实际槽与清理必须一致。组合原型对正常复制和原位别名有定向通过结果，但 finally 右值抛异常时会让原本被 TypeFlow 拒绝的程序开始执行并泄漏，因此未合入。

异常区域研究发现，finally 中新增 owner 后调用抛异常、嵌套 catch 的 payload 清理、以及替代异常构造失败涉及不同的 cleanup 水位与已消费状态。分别给 unmatched 或 catch 出口增加函数级 fallback 会遗漏对象或重复释放 payload；有序帧隔离原型仍在验证直接 raise、裸重抛、finally 和 pending return。既有 pending list return 被 finally 覆盖时泄漏仍未解决，不能以局部异常反例通过宣称生命周期闭合。

### 2026-12-06 class 复制 metadata 的重推断失效

class 参数、声明和赋值携带语义阶段解析的复制 hook 与已补全实参。此前重新推断、泛型和变参实例复制后，旧 hook 及实参可能保留；新类型没有匹配方法时解析器直接跳过，旧结果因此可能被 MIR 错误消费。现集中清除该 metadata，在重推断与后置实例复制时清除实例上的旧结果，并在两个解析入口重新绑定前清除旧值；替换实参列表而不原位清空，避免污染共享节点。后置 `Monomorphizer.process` 的编译流程已有随后重新名称绑定和类型推断的契约。定向测试覆盖共享实参列表、嵌套函数、实例与模板隔离，以及真实参数、局部复制和默认实参的重新绑定。

固定快照使用 `PYTHONPATH=.:lljit/src`：完整 `tests/unit` 4697 项、2188 个子测试通过，1 条既有 collection warning；相关泛型/class 宽回归 68 项、164 子测试，定向 9 项、4 子测试通过；两个真实程序经四种 TypeFlow 模式、LLJIT/native、O0/O2 共 32 个配置通过。99 个已有期望的示例在 LLJIT 和 native 均通过，另有 21 个未核对；204 源异常 ABI 审计与主树逐项一致，仍有 18 个既有编译错误。三组未跟踪 class 探针仍为 13 失败、3 通过及 3 个子测试通过。泛型 class 值参数和泛型嵌套函数的真实探针在基线与候选均拒绝，不能从 HIR 层实例隔离结论推断其已支持。复制 hook 异常效果、构造器别名语义和动态 owner 清理尚未解决。

### 2026-12-06 全局初始化实际求值的异常清理

模块初始化此前仅在源码子树包含显式 `HirCall` 时为全局 initializer 建立 rollback 区域，构造器 lowering 补入的默认参数以及已解析运算符、下标和转换等隐式调用可能漏过该判断。只要此前已有需清理的全局对象，现在把实际的普通 initializer 与构造器实参求值放入既有 zero-cost cleanup 区域，不重复求值或重新补全实参；异常传播到调用者 handler 时按逆序清理已完成的全局，未完成的目标不析构。原测试对整个初始化函数禁止目标析构的断言收窄到复制失败的实际 unwind 块，并以可执行顺序测试保留行为保障。无异常路径可能产生无前驱的 cleanup landing，O0/O2 正常执行已验证。

仓库 LLJIT 固定快照完整 `tests/unit` 为 4697 项、2188 个子测试通过，1 条既有 collection warning；全局初始化和 EH 宽回归 201 项、51 个子测试通过，最终定向 11 项、40 个子测试通过。默认参数、隐式运算符、临时实参、构造失败、依赖模块及赋值失败均有 JIT/native O0/O2 行为对照；无 `global` 诊断干扰的析构顺序反例在四种 TypeFlow 模式的 16 种配置通过。99 个已有期望示例在 JIT/native 均通过，另有 21 个未核对；204 源异常 ABI 审计逐项与基线一致，仍有 18 个既有错误。已有三组 class 探针失败集合未变。

此修复只覆盖异常可传播至处理器的初始化路径。依赖模块真实 `llvm.global_ctors` 自动启动时若没有外层 handler，主树与候选均直接终止，独立插桩未观察到 rollback 或 fini；其原因尚未从运行时实现证实。回滚中析构函数再抛异常时，较早的全局对象仍可能漏析构，也属于未解决的异常清理边界。

### 2026-12-06 从引用构造 vref 的目标地址

`vref[Item](item)` 的来源若为 `ref[Item]`，旧 MIR 对名称来源取引用变量自己的地址槽，并只把 witness 实际类型改成 `Item`；函数返回后该栈槽失效，所得 vref 不指向原对象。字段、调用结果和下标等非名称引用来源还可能将 `ref[T]` 本身作为 witness 类型。现对所有静态引用来源先按正常表达式语义求值一次，再以引用值和其内层类型构造 vref；普通 class value 仍借用自身地址，type-object owned result 保留既有专用路径。

含全局初始化修复的固定快照以 `PYTHONPATH=.:lljit/src` 运行完整 `tests/unit`：4697 项、2188 个子测试通过，1 条既有 collection warning。引用来源与全局初始化联合定向 13 项、108 子测试通过；引用来源单测 3 项、68 子测试，vref/引用/owned result 相关集成 511 项、16 子测试，相关单元 67 项、47 子测试通过。参数、函数返回、字段、下标、引用重绑定和类型别名的对象地址与析构行为有 JIT/native O0/O2 对照；多重继承和 owned type-object 路径也经独立验证。99 个已有期望示例在 JIT/native 均通过，另有 21 个未核对；对应候选的 204 源异常 ABI 审计与原基线逐文件一致，仍有 18 个错误。

空 `ref` 转 vref 后在 off 模式调用会按现有规则 trap；audit/enforce/apply 在主树与候选均因既有 TypeFlow `NoneType` 诊断提前拒绝。vref 与 `None` 比较的 LLVM 类型错误、不同来源同名 class 的 type id 碰撞、class owned-field 复制及部分初始化状态仍未解决。

### 2026-12-06 原位构造部分状态与 pending return 继续审查

引用目标的 `Item(2)` 原位构造先写入 list 字段后抛异常时，构造器的局部字段 cleanup 已释放新 list，但目标仍留有该指针；捕获异常后读取得到错误值，再次原位构造会重复释放并使 JIT/native 异常退出。引用与字段目标的失败读取及重试、list 元素的同类路径均已在仓库 LLJIT 环境复现。构造器栈上的字段标志无法在跨函数引用、别名和容器移动后继续管理目标；整体对象状态及每个完成的成员须随真实目标存续。关闭构造器失败 cleanup 的隔离反证虽让这些原位探针表面通过，却泄漏普通新生临时对象的已构造成员，因此不可合入。用户的原位失败状态契约与技术报告中普通构造失败立即清理成员的规则必须在两种调用之间明确区分；旧对象析构开始、未完成对象的完整析构以及失败后重试也须有可观察状态。

pending return 隔离原型在部分 list/tuple/array 路径改善资源计数，但 tuple 由直接或 callable 间接 `invoke` 返回时新增泄漏：正常 CALL 与 INVOKE 对 ownership 标记处理不一致。新的编译期令牌实验使该反例平衡，但合成 MIR 互斥分支证实同一 `MirVar.moved` 会跨分支污染，可能错误省略 cleanup；真实源码对照生成两个独立 COPY，尚未复现该特定污染。两种实验均未合入，完整方案需让实际 owner 的槽、可达路径的初始化 guard、正常/异常边和返回转移一致，并同时保留未知 class、callable、vref 等尚无复制证明的边界。

### 2026-12-06 零参数调用与捕获摘要的后续审查

在 TypeFlow apply 的前置分析中，尚未解析类型的非名称零参数调用默认被转换为引用解引用。真实程序中 `make()()` 的 `make` 返回 `callable[[], int64]`，以及 `kw["a"]()` 从 `dict[str, type[Box]]` 读取类型对象后构造，off/audit/enforce 均返回 42，而 apply 错误报告不能解引用 callable 或 type-object。仓库 LLJIT 对照脚本为 `/private/tmp/cy-zero-call-probes.py` 和 `/private/tmp/cy-kwargs-nested-c27.py`。

将该回退统一改成 Invoke 的隔离反证使上述两例通过，却令原本四种 gate 正常运行的 `list[ref[int64]]`、`dict[str, ref[int64]]` 读取以及函数返回引用的零参数调用在 apply 中错误拒绝。进一步引入待解析标记并按抽象值区分引用与调用，虽然这些源码探针均通过，但原模型 `isinstance(refs[0](), int64)` 在可变引用目标为 `int64 | str` 时能够在分支内安全收窄，候选模型因节点不再是 Deref 而错误拒绝 `+ 1`；最小模型探针 `/private/tmp/cy-zero-model-refine.py` 已复现。因此该候选不能合入：既要保留调用及构造的异常和副作用，也要让引用别名、分支收窄、匹配及调用参数效果消费统一的已解析操作，而非仅改表达式求值。

另有闭包摘要的既有缺口：连续两次调用修改同一个 `nonlocal count` 的闭包，真实返回 212，TypeFlow 使用创建时捕获环境推断为 111；以此值选择 `float64` 分支的有注解程序，仓库 LLJIT 与 native 的 off/audit 在 O0/O2 均返回 42，enforce/apply 均错误拒绝。调用结果与效果回写分开求摘要，摘要键和回写目前未携带真实捕获槽身份；只刷新裸名或删除常量会分别破坏遮蔽语义或扩大错误拒绝。隔离身份原型仍缺闭包及容器持有、递归/增量缓存和跨作用域别名的完整模型，尚未合入。

### 2026-12-06 动态清理事件与调用参数异常的隔离验证

按用户确认的 if/match 分支变量函数作用域，隔离试验使用声明 site、运行时活动事件及槽地址，而非裸名称，记录对象完成构造的顺序；真实源码的互斥分支首次初始化、两分支不同构造顺序、循环原位重建，以及分支对象在块外使用的反例在仓库 LLJIT O0/O2 得到预期结果。构造实参求值必须在旧对象析构前执行；读取旧值、有副作用和实参抛异常的真实对照均已覆盖。短 class 临时、`list[Item]` 和函数局部混合的提前返回探针用同一事件链得到预期 3211；百万轮短临时的直接分配实验未观察到随轮数线性增长的峰值内存。这些均是显式选择单个函数的诊断原型，未接入默认编译器，也不证明构造/析构异常、条件未执行、复杂循环及跨对象 ABI 已闭合。

不能把原有静态清理栈与新事件链分别排空：短临时 Item(1) 与函数局部 Item(2) 的提前 return，单独排空会得到 12 或重复析构，而真实逆构造顺序为 21。`try/finally` 的真实源码正常路径在 finally 前清理 try 作用域内 vref 临时，析构顺序为 34；异常路径主树却为 43，现有诊断接线还会遗漏活跃事件。函数局部、作用域临时和短期实参需要各自清晰的生命周期域与统一活动状态；进入 finally 时仅清理实际离开的域，避免同一事件被再清理一次。`/private/tmp/cy-owner-vref-temp-finally.cy` 证明仅按表达式栈整数水位清理会重复析构（主树 12、试验 212），该原型不可合入。条件分支未执行 `make()[0]` 时，异常路径仍清理其未初始化槽，主树 JIT 在 `/private/tmp/cy-owner-branch-temp-exception.cy` 崩溃；运行时活动标志不能省略。

新生 list 实参所有权隔离候选还发现真实 `try: return use([10], fail()) finally: cleanup([20])` 回归：主树可执行但资源计数 3 创建/1 释放，候选被 verifier 拒绝，单独绕过 verifier 后为 3/2，证明仍有实际泄漏而非误报。finally 的语句级清理快照无法捕获表达式期间登记后移除的 owner；必须同时处理正常边转移与异常边的活动临时，而不是关闭验证器。候选中 verifier 对无 owner 的 provider Constant 错误访问字段且对 16 个独立条件分支编译超过 25 秒；隔离修正用变量类型判断和未来 guard SSA 活跃性将该压力例降到约 0.8 秒，并通过常量/跨块守卫定向验证，但合成 MIR 同时拥有多个可选活跃 owner 仍有指数状态空间，尚未证明该形态可由当前源码路径生成。该候选及所有隔离性能修正尚未合入。

### 2026-12-06 重复显式关键字的 HIR 构建诊断

同一调用写入两个同名显式关键字时，HIR builder 曾直接覆盖先前的字典项，导致程序继续编译且先前实参表达式被丢弃。现在在写入前报告结构化重复关键字错误，模块加载边界把它转换为与已有重复展开参数一致的类型错误；检查适用于共用 arglist 的普通调用、方法、泛型构造与 `new`，不改变普通字典字面量的重复键语义。单个 `**` 字典字面量内部重复键目前仍被已有展开分析错误拒绝，动态展开与显式参数的源码求值顺序也未解决；本次不宣称修复这两个问题。

使用仓库 `lljit/src` 的固定快照完整 `tests/unit` 通过 4697 项、2188 个子测试，1 条既有 collection warning（1352.70 秒）；主树重复关键字与 kwargs 定向集成 52 项通过。另有 parser/HIR 和 kwargs/unpack 回归、独立嵌套调用、循环导入、并行独立 builder 和 native dependency 构建对照通过；冻结补丁四个文件与主树逐字节一致。

### 2026-12-06 调用参数求值顺序的用户决定

用户确认：先按源码顺序求值所有显式实参，再求需要补入的默认值。对带副作用的默认值与倒序显式关键字，此决定会改变现有执行顺序，也会改变异常发生前哪些表达式已经执行；这是为修复显式实参顺序而明确接受的行为变化。该决定已记入语法设计，当前尚未实现，不把目标规则写成现有编译器行为。

统一实现须保留调用目标及 receiver 的实际身份，保存位置/关键字/`*`/`**` 的来源顺序和单次求值，处理空展开、副作用、异常及展开源的时点快照，再按已解析形参绑定并求默认值。已确认普通调用、方法、容器方法、variant、type-object、泛型构造与 `new` 会共享此问题；实现还必须贯通 TypeFlow、克隆和所有权/EH。容器扩容后显式 `ref` 与隐式 receiver 的有效性目前没有明确设计，不能从已有不稳定结果推断新的借用契约。

### 2026-12-06 变参循环展开的绑定与控制流审查

静态展开变参循环原先按裸名称替换，导致内层同名循环或 match 绑定可能错误读取外层实参，部分语法子节点中的循环变量遗漏替换，且外层 break/continue 不遵循普通循环的控制目标。隔离候选将重写依据改为循环目标声明身份，并共享既有 HIR 遍历所暴露的有序语法边；该范围不包含函数参数默认值及类型节点中的表达式，不能称作完整源码语法遍历。

独立审查发现候选将循环变量重新赋值写入展开后的参数槽：先对 `item` 赋值、随后再次遍历 `xs` 的程序，主树返回 42，而候选返回 2；引用目标重新绑定也有同样回归。循环目标应具有独立的存储和正确的复制或借用语义，写入引用指向的对象与重绑定引用变量也须区分。另有待证明的控制流边界：若 finally 抛出的异常取消待执行的 break，再被循环体内的 handler 捕获，提前写入的循环停止标记可能错误跳过后续迭代；该源码目前在主树和候选均被 zero-cost EH 边界拒绝，不能记为已支持程序的回归，但设计不能假设 pending break 永远成功完成。

冻结候选的相关定向测试为 135 项、47 个子测试通过；完整 unit 发现上述回归后主动停止，终止前 552 项、93 个子测试通过，不能算完整验证。候选未合入；独立存储、class 复制与析构、ref/cref、异常和控制流需要重新设计及验证。

### 2026-12-06 调用绑定和生成名称的补充审查

调用的原始语法、名称绑定结果和推断后实参目前可能共享或缓存不同代的声明引用。真实 post 名称解析中，重新创建函数参数及循环目标后，来源表达式已绑定新声明，缓存的派生表达式仍指向旧声明。复用函数参数声明只能修正部分路径；清除整个模块的推断状态又使接口默认方法、type-object 和多继承 receiver 的 12 个定向对照由通过变为失败。这两种隔离实验均未合入；需要对完整绑定图和派生依赖进行实例级失效或重建，不能逐个绑定种类打补丁。

仓库 LLJIT 下，单个 `**` 字典字面量内重复键被当成重复实参拒绝；普通字典则按顺序求值两个键值并保留最后值。引用字典作为 `**` 来源时，调用前修改字典后仍可能使用声明时的 initializer，得到旧值。HIR 两处展开及 TypeFlow 展开均须遵循调用时字典内容和源码求值顺序；去重或只改一处会丢失副作用或造成阶段不一致。

变参和关键字特化的生成参数名还可能与固定形参、局部、global、静态关键字或动态字典参数相撞；调用 unpack 的临时名称也有同类既有问题。重复特化实例的关键字重映射目前可能漏做；但仅在缓存命中时重映射或丢弃后置参数，会把首次调用内联到实例的表达式错误用于后续调用。此外，后置实参会随展开循环重复执行，空循环甚至完全不执行。其正确实现需要调用点一次求值和实例参数绑定。名称分配的隔离修复正在验证，不把缓存及调用顺序问题记为已修复。

### 2026-12-06 循环退出被析构异常取消的可执行反例

变参循环隔离候选的提前停止标记已发现真实回归，而不仅是当前不支持的 finally 形态：`break` 离开 try 局部作用域时，局部对象的 `__del__` 抛异常并被同一循环内的 handler 捕获，原来的 break 因异常而取消，后续迭代应继续。普通 list 循环及主树变参程序均返回 42，候选返回 37，仅处理第一项；仓库 LLJIT 对照见 `/private/tmp/cy-varargs-break-destructor-caught.cy`。候选在 cleanup 前写入停止标记，不能表示最终生效的控制流，因此继续禁止合入。

### 2026-12-06 变参特化生成参数的名称冲突

变参、静态关键字及动态关键字字典特化曾使用固定名称，可能覆盖用户固定形参、局部变量、全局或其他生成参数；静态关键字重写还通过剥除名称前缀猜测来源键。现在按函数语法和声明记录已占名称，使用同一分配器为一次特化中的生成参数避让，并以显式来源键到生成形参的对应关系重写关键字。语义期和后置实例化均采用该分配方式；保留未冲突时原有名称，缓存命中路径维持现有行为。它不修复变参循环控制、特化缓存、参数求值顺序或调用处 unpack 临时名称冲突。

仓库 LLJIT 固定生产快照的完整 `tests/unit` 为 4699 项、2188 个子测试通过，1 条既有 collection warning；相关定向为 304 项、43 个子测试通过，另有 JIT/native O0/O2 的默认值、泛型及跨模块合并 IR 对照。独立审阅核查固定形参、global、match/except、类名、默认值、跨模块以及已有后缀等名称，未发现新可运行源码回归；嵌套捕获及 nonlocal 例子在基线即被拒绝。99 个有期望值的示例在 JIT 与 native 均通过，21 个未核对；204 源异常 ABI 审计仍为 18 个既有错误，逐文件与基线一致。独立编译依赖对象时的外部符号缺失在基线和候选均存在；合并 IR 的 native 通过不能代表该模式已支持。

原位替换的 owner、部分构造状态、引用传播、容器迁移与 ABI 缺口已归入 `.codex/plans/inplace-replacement-owner.md` 和 UR-007，仍待设计与实现；失败后的未完成对象可读性尚未规定。

### 2026-12-06 调用入口资源与 active unwind 隔离审查

调用方已移交的 callable、tuple 或 variant 参数此前可能直到按参数顺序物化时才登记 cleanup；若更早的 class 值参数复制抛异常，后续传入资源被遗漏。主树真实程序的闭包分配/释放为 2/1，list 资源可为 2/1；隔离原型预先持有这些入口资源后分别为 2/2。普通 list/dict/set 入口仍按借用并复制处理；一律将其改为接管会让外部调用方再次使用并释放自己的 list 时 abort，JIT/native O0/O2 均已复现。

早期入口原型提前登记后改变正常析构顺序，并因槽身份不一致漏清 tuple、variant 和 callable 的重绑定旧值；后续诊断版按原有 owner 身份和正式参数生命周期调整，已在定向程序中恢复既有顺序与资源计数。后续源序显式实参、部分默认值求值及 caller/callee 之间的所有权转移仍需统一状态协议。不同生命周期域在异常时的顺序不能仅按总分配时间猜测。

独立审阅还发现，新增的后续 tuple 清理使 active unwind 中成员析构再次抛异常的路径变得可达：旧异常为 ValueError，析构抛 RuntimeError 后，候选在 JIT/native O0/O2 错误地让外层捕获 RuntimeError；语法设计规定此时应 terminate。普通局部 aggregate 的同类主树程序也有该既存缺口，但新增清理不能因此视为符合契约。递归 cleanup 必须在活动异常模式下于第二异常发生时立即终止，而不能在执行其余析构后才处理；用户 finally 主动替代异常需保持独立语义。候选未合入。

### 2026-12-06 match guard 覆盖与异常准入

此前 HIR 把带 guard 的 wildcard 当作无条件覆盖，既可能允许读取未初始化值，也可能忽略后续实际可达的 fallback；MIR 的 bool 穷尽检查同样忽略 guard，可绕过原有多异常 payload 准入限制。现以共享覆盖规则处理名称合流、fallthrough、循环 break 和异常分析：只在正常返回的布尔结果可证明、或相邻无绑定 guard 纯读取同一已解析 bool 声明且互补时判定穷尽。证明只分析 bool 字面量和布尔组合，不执行条件或用户函数。

独立审阅发现通用常量求值会提前触发未命中的除零 guard，并以 Python 整数语义误判 Cy 溢出；另有 `const[bool]` 能通过 ref 修改的既有缺口，不能以声明 initializer 证明当前条件。最终方案不采用这些假设：不支持可靠证明的名称、算术和函数调用 guard 按未知处理，可能保守拒绝实际恒真的合法程序；该限制已写入语言设计。引用只读能力、if 常量分析、class 分支值的函数作用域和 TypeFlow 对部分指针调用的 apply 限制仍未解决。

仓库 LLJIT 固定快照的完整 `tests/unit` 为 4699 项、2188 个子测试通过，1 条既有 collection warning；定向及相邻单元 74 项、149 子测试，相关 match/payload 集成 189 项、13 子测试通过。独立复核覆盖 false guard、后续 fallback、循环、异常准入、短路副作用/抛异常、溢出和未执行除零、可变 const 引用、泛型多实例、跨模块同名声明；部分指针及 payload 程序的 apply 有基线拒绝，不能称该路径已支持。99 个已有期望示例在 JIT/native 均通过，21 个未核对；204 源异常 ABI 审计仍为 18 个既有错误，逐文件与基线一致。

### 2026-12-06 引用目标、赋值顺序与作用域的后续审查

TypeFlow 将显式引用写入的预分析左值误当成不支持的调用；仅放开该入口不安全：真实 HIR 程序中右侧重绑定引用后再写入，运行得到 42，分析却因先求旧目标而推断常量 4200。不同 resolved 操作当前的求值步骤不同：普通值和用户 setitem 对照为右侧先执行，普通 class 原位构造及已解析 `__assign__` 对照为目标先执行，泛型 class 现有路径又与普通 class 不同。分析、异常前缀重放及 lowering 应消费具体赋值计划，不能按 `RefAssign` 一律猜一种顺序。

跨函数引用重绑定的摘要目前仅记录参数可能被修改，不能恢复写入的新引用目标；正常与异常出口效果还合并在一起。隔离实验单纯交换顺序后会把可运行程序误拒为目标未知；按 primitive/literal 限制的补丁又只覆盖无可观察顺序的特例，均未合入。需要按声明与实例身份记录正常及异常前缀中的强/可能写和别名关系，同时保留 bootstrap 与上下文类型推断。

用户确认的 if/match 函数作用域不适用于 try 局部。历史活动事件原型将所有 class 放入函数域会让 try 局部延迟析构；静态清理栈的异常 fast path、短路及暂存水位也不能在动态链有资源时当作空。非局部闭包重定义即使不在分支中也会临时构造、遗漏旧析构及重复新析构，保存 `ref(self)` 时还改变最终地址。真实程序的实参先抛、旧析构抛和新构造抛后重试均须与目标 owner 共享状态；计划见 `.codex/plans/function-scope-owner-cleanup.md`。

### 2026-12-06 捕获 ABI 与位置身份的隔离审查

同一语义 HIR 被多次 lowering 时，现有 capture 参数拼接会改写原函数的参数列表；第二次 lowering 可因此丢失引用传递模式并产生不匹配的 LLVM 调用。隔离草稿改为每次构造共享的调用/被调参数计划，但现有 HIR 还会把内部循环或 except 绑定误判为同名外层捕获；让这些原本 LLVM 拒绝的程序开始执行后，整数例子不足以证明 class、引用和异常 cleanup 安全。按真实局部声明分类的另一个草稿使三个已有 callable 特化测试新增失败：特化深复制了外层局部声明，副本缺少指向当前活跃声明的可靠实例映射，旧代码仅靠裸名查槽碰巧成功。两个草稿均未合入，修复需要将特化克隆的声明重绑定和调用、定义两端的 capture ABI 一起验证；纯透传的多层捕获仍是既有未支持路径。

特化克隆的后续隔离审查表明，子树内部声明应映射到新实例，子树外捕获应关联当前真实外层实例；参数、循环、except 和 match 的重解析还会产生新声明。仅对 callable union/duck 入口保留外部声明的 deepcopy memo 可使所测重复 capture 消失并保留若干普通正反例，但 generic、union、constraint、variadic/kwargs、monomorphizer 和 protocol 的多个入口还会分别复制函数、参数或语句；单次 memo 不能贯穿这些步骤。统一保留所有 resolved_def 或统一深复制都无法满足内外声明的不同要求。实验尚未闭合全部克隆、跨模块与资源 ABI，未合入。

TypeFlow 的字段写入对多个可能对象执行强更新，真实引用可能指向两个对象之一时，程序运行返回 40，分析却推断为 1。简单改为弱更新也不完整：原字段 API 同时承担运行时写入和条件收窄，弱化全部操作会错误拒绝对同一 receiver 的安全 guard，而强收窄又会错误收窄另一个可能对象。隔离研究还发现独立分析实例从相同对象编号开始，跨模块合并摘要可能把不同对象当成别名；同一分配点的多次执行也不保证仅有一个活跃对象。应区分存储写、路径条件、分配实例及摘要参数的 copy/borrow，并统一记录可能别名写和有序效果；相关草稿未合入。固定验收 `/private/tmp/cy-location-acceptance-v9` 仅作研究记录，包含受既有 module lifecycle 限制而无法运行的源码，不能全部称为运行期回归。

捕获遍历还遗漏 `elif` 条件：外层 `flag` 只在嵌套函数的该条件中出现时，主树错误报告使用前未赋值；直接调用与返回闭包的隔离探针在补扫条件后均返回 42。但这不是可独立合入的完整修复：嵌套函数在循环内以 `elif value == 2` 读取循环目标的程序，主树返回 42，补扫后由于循环目标被误当外层捕获而报告 MIR 变量不存在。该反例要求先按实际声明身份区分局部绑定与捕获，并连同特化重绑定、函数捕获 ABI 一起覆盖，不能单纯扩大遍历或按名字跳过。

对 TypeFlow 摘要物化对象统一弱更新的隔离实验虽修复部分多实例误判，但旧格式的外部函数摘要仍可在同一调用位点的两次返回之间错误假定唯一对象；完整 TypeFlow 测试还出现 13 项失败（2116 项和 394 个子测试通过），涉及 iterator/filter 收窄及已释放区域诊断。该实验未合入；结构化和旧摘要身份须通过同一多实例模型，并同时保留条件精度及生命周期状态。

### 2026-12-06 跨模块构造默认值定义域

`dep.Box[T].__init__(value=get())` 的默认 `get` 定义在 dep，调用模块导入 `Box[int64]()`。仓库 LLJIT 与 native 的 O0/O2 对照：调用模块无同名函数时四种配置均报 `Unknown invoke callee: get`；有同名函数时四种配置均调用错误的调用方函数并返回 7，定义模块的预期结果为 42。进一步对照中，两次构造的默认副作用应为 23、实际为 14；默认值抛异常应进入 handler 返回 42、实际为 0；两个依赖各有同名函数时应为 42、实际为 14。显式给出参数的对照四配置均返回 42。泛型构造的 resolved call 中缺失实参，当前 MIR 补默认值，单纯在前端补依赖扫描仍会错误绑定同名符号；应按 UR-006 在已解析调用计划中保留定义域声明身份、缺省选择和求值/异常顺序。

### 2026-12-06 异常 payload 动态类型与清理

子异常按父类捕获时，现有 cleanup 依据 catch 写出的静态 class 删除 payload，可能调用父析构而漏掉实际子析构。隔离实验使用运行时类型分派后可调用子析构，但也暴露原已存在的清理缺口：析构抛异常可能绕过同函数外层 handler，异常对象成员的递归析构还受 exception 基类无法确认 owned-copy 布局的保守边界约束。局部 class 成员析构顺序对照为 23，精确异常捕获和堆删除对照仅为 2；不能删除保护浅复制的边界后直接释放成员。动态派发、payload 所有权与异常 cleanup 须作为一致的修复验证；草稿未合入。

### 2026-12-06 examples 语法审查

审查覆盖 `examples/` 全部 166 个 `.cy`：根目录 30、`overload_model/` 16、算法 58、数据结构 23、设计模式 39。每个文件均通过生产 lexer 的完整 token 化、以 EOF 为终点的 parser 和 HIR builder；非法字符、不完整表达式和文件尾多余字符的负对照均报错。独立使用 Python tokenization 检查缩进栈和前导 Tab，166 个文件均无异常；该步骤只核对缩进，不以 Python 语法替代 Cy 语法。

解析器本身有一个与上述示例无关的待修缺陷：`CyLexerBase.onNewLine` 遇到退缩进只弹出较深层级，未确认新列数等于剩余栈顶。例如函数体缩进 4 空格后，下一行缩进 2 空格仍可被解析，不匹配的缩进被误接受。本次额外的缩进交叉检查没有在任何示例中发现这一形态；解析成功本身不能证明解析器对所有无效源码都会拒绝。

当前主树以 `tools/audit_exception_abi_residuals.py --cy-glob 'examples/**/*.cy' --keep-going --summary-only` 扫描全部 166 个源码，18 个因现有 zero-cost exception boundary 而在后续编译阶段失败，与语法错误区分；JSON 明细为 `/private/tmp/cy-examples-syntax-abi-audit.json`。本次未重新运行示例的预期结果，不能由语法通过推断算法、所有权或运行结果正确。

### 2026-12-06 保存的 iterator 别名与逃逸

`first = iter(make_list()); second = first` 在退出作用域时对同一临时来源重复释放；list、set、dict key/values/items 的复制、自赋值、旧别名再用及异常路径在仓库 LLJIT/native O0/O2 独立进程中均异常退出。借用现有容器的对照正常，且两个别名共享 cursor：一个遍历并 break 后另一个从下一项继续。返回临时来源 iterator 的对照在 O0 偶然返回 42，O2 因 iterator 本体仍指向栈存储而异常退出。LLJIT 中，iterator 复制进入 tuple 也重复释放；直接将 `iter([40,2])` 传给函数时容器创建/释放计数为 1/0，具名 iterator 对照为 1/1。聚合和临时实参尚未完成 native 资源计数对照，不能扩大该结论。`owned` 标志、共享游标及 iterator 栈存储需要贯穿复制、参数、返回、聚合与 cleanup 的统一表示，不能只在赋值处额外 retain。计划和验收矩阵见 `.codex/plans/shared-iterator-ownership.md`。

保存的临时 list iterator 最后清理所拥有的元素时，若元素析构抛异常，外围 handler 在 LLJIT O0/O2 未捕获、native O0/O2 异常退出；直接持有同一 list 的对照在 LLJIT O0/O2 返回预期 42。当前 `ITERATOR_FREE` 是普通指令，内部可调用抛异常的元素 cleanup；修复需要与活动异常模式、迭代器最终 owner 及可抛析构路径共同处理。隔离地在首次释放后清除 `owned` 标志虽使简单别名不再重复释放，但自赋值和提前清理后继续使用别名均出现错误或进程退出，未合入。

### 2026-12-06 关键字展开的实际字典身份和求值次数

字典字面量内重复键的普通字典对照会按顺序执行两次值表达式并保留最后一个值，而相同字面量作为 `**` 时被误判为重复实参。隔离实验简单改为覆盖会漏执行第一次值表达式，还会错误放行显式实参与 `**` 或两个 `**` 来源之间的重复，故未合入。运行时来源 `target(**make())` 在目标需要多个键时会多次执行 `make()`；若第二次调用抛异常，主树错误进入 handler，而语义上只应调用一次。`**items` 还可能重放变量的原初始化式：它不仅重复副作用、忽略此前字典写入，也可使字典内保存的引用从原目标错误变为后来重绑定的目标。上述关键反例在四种 TypeFlow gate 的仓库 LLJIT O0 验证，部分同时验证 off 的 LLJIT/native O0/O2；不同矩阵的覆盖不可合并夸大。动态键在同一字典中产生重复时，off/audit/enforce 的实际字典行为正确，但 apply 仍误判重复参数。应按 UR-006 对每个来源仅求值一次、保留求值时的字典和引用身份，再区分单一字典内部覆盖与跨来源参数冲突。

### 2026-12-06 历史示例的 class owned 字段与可达浅复制

`repository.cy` 的拒绝来自 class 自有 dict 字段，独立动态 dict 与 `ref[dict]` 借用对照可运行。已有 callable 特例却允许部分同类 class 值路径：`dict[str, callable]` 字段的单对象读取和 ref 形参对照在仓库 LLJIT/native O0/O2 均返回 42，而局部复制、赋值、自赋值、值形参、局部返回及嵌套 class 复制均异常退出。局部复制在四种 TypeFlow gate 的 LLJIT O0 同样失败；直接 callable、tuple[callable] 和 list[callable] 字段的复制也在 LLJIT O0/O2 失败。IR 显示字段指针被浅复制，两个独立初始化状态随后各自释放同一资源。

`binary_tree_traversal.cy` 可缩减为自有 list 字段的 class 构造被 EH 拒绝，而借用 ref、固定数组、primitive 或独立 list 对照可运行。更隐蔽的是 class 字段为 `tuple[list[int64], int64]` 或 `array[list[int64], 1]` 时可越过现有资格检查：只构造与读取在 LLJIT/native O0/O2 返回 42，加上 class 复制即使不读取副本也在四种配置异常退出。现有容器值 retain 对 class 仍直接返回原值，不能递归处理已解析的复制 hook；dict 复制缺少逐项失败回滚，用户 key 的 hash 抛异常在普通复制和普通下标访问中均绕过外围 handler。须统一 class、递归聚合和容器的 resolved copy/destroy、别名、异常前缀与活动 unwind，不能简单放宽守卫、扩大拒绝或只叠加现有容器复制指令。

### 2026-12-06 插入排序示例状态复核

仓库 LLJIT 下直接运行 `insertion_sort.cy` 返回 52413、`quick_sort.cy` 返回 51423，进程均正常；两个示例将列表按值传参，调用方没有得到原地排序。示例索引已标记这两个程序待修正，但覆盖路线图仍将插入排序记为运行时 abort，现已修正为实际状态。Huffman 树复测正常返回 224，路线图中其运行时 abort 的记录也已更新。本次还在当前 LLJIT 复测工厂返回 50、Huffman cost 返回 224、Rabin-Karp 返回 6、RLE 返回 632、凸包返回 4、插入排序缩减片段返回 21，以及 and/or 越界对照按短路规则返回 42；路线图的工厂、短路和 Huffman 旧状态已同步修正，汇总使用此前完整固定快照的 99 个已验证、18 个 EH 受限、2 个排序语义待修和 1 个观察项。本次没有重跑全量示例，也没有把未排序返回值标为算法通过或更改语言值语义。

### 2026-12-06 哈希容器回调与异常状态

用户 `__hash__` 或 `__eq__` 抛异常时，仓库 LLJIT O0/O2 下 dict 的读取、membership、插入、删除和复制，以及 set 的 membership、add、remove 和复制，均未进入外围 `ValueError` handler；直接调用同一 hash 方法的对照可捕获并返回 42。代表性的 dict/set 操作在 native O0/O2 也复现异常退出，代表性 LLJIT O0 案例在四种 TypeFlow gate 均未捕获。生成的 dict copy IR 在创建副本后以普通 call 写入各项，尚无完整部分 owner 回滚。

另用临时独立 C++ harness 直接编译当前 `support/hash_table.cpp` 做运行时源码对照：扩容期间重算 hash 的第二次回调抛异常后，dict 和 set 原有五项只保留一项；删除期间元素析构抛异常后，后续 free 会再次调用同一析构。这是 runtime 源码的独立观察，不代表 Cy 当前已能捕获这些回调异常。修复须同时建立 zero-cost 异常边、扩容失败后的容器不变量、删除期间的实际析构状态以及复制部分结果的 cleanup；单独给 MIR 操作增加 invoke 不能证明运行时状态安全。本轮未修改 runtime 或 lljit 子模块。

### 2026-12-07 match 主体的 callable ABI 传播

真实 HIR 到 MIR 对照发现，variant 与 tuple match 主体槽具有递归 callable storage ABI，但普通绑定、tuple 绑定和收窄主体的加载结果丢失该 metadata。右值主体 `match make(value)` 在将函数调用结果写入临时槽时即丢失 ABI，补齐后又暴露 tuple 模式绑定槽的同类缺口。现改为从实际来源槽或值复制 ABI，未改变 owner 或 cleanup；不根据不完整类型推断 clean/legacy ABI。新增真实 HIR→MIR 的 variant、tuple 和右值回归，右值槽修复前回归失败；修复后匹配 runtime 的相关 match、callable、EH 和作用域测试为 606 项及 78 个子测试通过，字符串字段和既有 callable variant EH 窄测试组为 31 项通过。Ruff、BasedPyright 和 diff whitespace 检查通过；宿主 pyi 有原有格式差异，未作无关全文件格式化。

后续真实 HIR→MIR 回归分别证明 variant 的 tuple 模式条件加载和 class 模式 tag 加载也会丢失主体槽的递归 callable ABI；现已在这三处同类型加载传播来源 metadata。两种新增回归在对应修改前失败，修改后相关 match、callable、EH 和作用域测试为 608 项及 78 个子测试通过；Ruff、BasedPyright 和 diff whitespace 检查通过。class 条件文件存在此前已有的 Ruff 格式差异，未为此重排无关代码。

本次不声称已闭合所有 match ABI：tuple pattern 中实际调用 callable 的既有 lowering 缺口与 legacy 执行路径尚未解决。最新模式条件补丁的快照中 JIT/native 示例各检查 99 项、失败 0、21 项未核对，不能代表全部示例通过。hash 查询的四个双重 unwind 失败与 18 项异常 ABI 编译限制仍未解决；当前 provider 缺少经验证的隔离 terminate 入口，不能用普通 abort 或可被拦截的标准符号冒充完整的活动异常语义。

活动异常复核：当前匹配 runtime 快照中 hash 查询二次析构异常的 JIT/native O0/O2 回归仍全部返回外围 RuntimeError handler 的 100；析构内部自行捕获异常的四个对照通过。现有仅检查 SIGABRT 的验收不能排除析构前意外 abort；用 `print` 记录析构事件被前端可能传播异常的调用限制拒绝，直接 `_print` 不在用户源码可见的 grounding 域，尝试已撤回。递归 class 复制仍缺少已解析字段复制、部分 owner 状态及容器复制前缀异常回滚，不能通过放宽现有 EH 限制或孤立添加一次容器复制解决。

### 2026-12-07 继承复制 hook 的基类地址

`Child(Left, Right)` 继承 `Right.__assign__` 时，原 MIR 将完整 Child 地址直接传作 Right 的接收者，覆盖赋值错误写入 Left 的首字段：JIT/native O0/O2 返回 165（完整结果 421），预期 112。值参数物化还丢弃了已解析 hook 来源形参的基类引用转换，错误读取 Left 字段，返回 9 而非 42。现在复制调用依据已解析声明 owner 调整接收者，值参数复制源按已解析的引用形参调整；普通赋值来源继续消费既有 HIR coercion。两者复用 `CLASS_BASE_ADDR`，保持真实布局、对齐及末尾空基类处理，不改变实参求值与异常调用路径。

初版复用普通方法的 struct GEP，独立复核发现末尾空基类引入越界 GEP；引用目标也未识别内层 class，两个反例均先失败后通过。回归覆盖首、非首、多层继承，普通赋值、复制初始化、引用与字段目标、值参数、缺省实参、空基类以及跨模块独立构建；复制 hook 写字段后抛异常并保留外围清理的 JIT/native O0/O2 对照通过。匹配 runtime 的复制、引用与异常效果测试组为 184 项、12 个子测试通过；Ruff、BasedPyright 与 diff whitespace 检查通过。最新源码快照的 JIT/native 示例各检查 99 项、失败 0，另 21 项未核对预期值。泛型派生类探针在 HIR 因 `cref parameter requires an addressable lvalue` 被拒绝，未验证该路径；本修复不解除 18 项 EH 限制，也不完成递归 owned 字段复制和活动异常清理。

### 2026-12-08 退缩进的词法层级校验

词法器原先弹出所有大于目标列数的缩进层级后，没有验证目标是否等于剩余栈顶，导致例如从 4 空格退到 2 空格时被静默接受。现在在生成 DEDENT 之前，要求有实际代码的退缩进落在已有层级；错误通过现有 ANTLR listener 分发，正常 lex/parse 会产生 ParseError，收集型 listener 保留最近的合法层级继续分析。错误位置按 CR、LF、CRLF、FF 建立惰性行首索引，reset 时清除；空行、注释、括号续行和显式续行保留原行为。独立复核确认首次报错才建立 O(源码长度) 的索引；连续错误的实验规模内未发现超线性退化。

当前工作树的缩进、高亮与 HIR 语法集成测试为 31 项及 9 个子测试通过，Ruff、BasedPyright 和 compileall 通过；冻结候选和干净基线的 166 个示例均完成词法化、EOF 解析和 HIR 构建，token 与解析树逐文件一致；异常 ABI 扫描的 18 个既有错误和完整诊断逐文件不变。独立生成的 320 组缩进对照中基线接受的 304 组 token 均一致。CR/FF 下其他 token 的 ANTLR 行列和部分中间空行仍有既有问题，不能据此声称所有换行行为已修复。

### 2026-12-08 引用索引参数来源复核

跨摘要传递动态引用索引时按参数裸名匹配，会将不同函数的同名参数混淆，真实程序的 TypeFlow 与运行值可分别为 1 和 7。隔离候选为参数来源增加函数和位置身份，可修正该对照，且完整 TypeFlow 测试为 2129 项及 384 子测试通过，但公开 AbstractValue 的 dataclass 字段及 asdict 结果由 16 项变为 17 项；多层 identity 转发仍丢失来源，数值窄化后错误沿用原参数值还可导致错误的越界诊断。该候选未合入；后续方案须同时保持公开接口、按转换后的值建模来源并贯通摘要、递归和增量缓存。

### 2026-12-08 退缩进修复的完整单元验证

冻结候选在匹配 runtime 的隔离快照中执行完整 tests/unit，结果为 4749 项、2188 个子测试通过，1 个已有 collection warning；另有 1 项因快照缺少 `lljit/CMakeLists.txt` 而失败。将工作区对应文件复制到临时快照后，该失败项单独复测通过；该项在当前工作区也通过。原始全量运行的退出状态为失败，不能将分开复测误记为一次完整通过。整个过程未修改仓库 LLJIT 子模块。

### 2026-12-08 旧摘要的索引来源信息缺失

独立对照中 `proxy(i, j)` 分别转发 `i` 和 `j` 时生成逐字段相同的旧公开摘要，调用参数 `(0, 1)` 的实际结果却分别为 1 和 7。因此仅凭旧摘要中的裸 `Name` 无法恢复正确来源；无可验证内部来源信息时须保守处理。现有 seed 契约允许复用与当前函数体不同的已求解摘要，直接重新分析当前函数体也会改变该契约。把数值来源塞进公开诊断字段或既有引用身份并不安全：实测整数从 257 窄化为 1 后仍保留原引用身份；单纯使用内部子类也在 `dataclasses.replace` 和 join 后丢失来源。可行设计仍须闭合正常与异常 CFG、循环固定点、摘要变更和增量缓存同步，本轮没有合入实现。

### 2026-12-08 调用来源失效与异常出口

调用来源隔离原型在嵌套调用上因重复递归清理而接近二次增长；与精确父快照及当前 HEAD 对照时，原型还引入 4 项跨模块 overload/cycle 重复符号失败。恢复旧名称解析能让这 4 项通过，但会失去必要的来源重绑定。TypeFlow 的异常前缀又只返回首个可能抛出点；单纯继续分析会将必抛之后的不可达状态混入。相关 CFG、摘要和递归边界及验证范围记录于 `.codex/plans/call-evaluation-order.md`。这些均为独立实验和待修问题，未合入原型。

### 2026-12-08 直接 StopIteration 的控制转移一致性

`for` 内嵌套 `while` 时直接 `raise StopIteration()` 按当前 MIR 行为会退出最近的 while，但 TypeFlow 错误跳出外层 for；含 `try/finally` 时，finally 快路径把同一语句按异常分类，而语句 lowering 把它按 break 执行，导致 finally 遗漏。真实 JIT/native O0/O2 对照：同结构直接 raise 返回 7、普通 break 返回 8；语言设计规定 finally 和 for 内直接 raise 的 break 行为。隔离原型统一一部分分类并同步 CFG 后，两种形式均返回 8，相关 TypeFlow 单元 2129 项及 383 子测试、MIR 定向 13 项通过，但仍未完整统一其他异常预扫描。

独立审查发现原型对每条 raise 都遍历整个所属函数，100/200/400/800 条时约 0.05/0.20/0.81/3.30 秒；需要一次事务内可失效的词法 occurrence 索引。合成、深复制及同一节点出现在不同词法位置时，按节点身份无法无歧义恢复上下文。当前前端和 TypeFlow 还按名称而非已解析声明识别 StopIteration，用户同名声明会误判为内建异常；修复须贯通内建声明、名称绑定、语义校验、适配及 MIR/CFG，不能靠单一字符串判断。上述原型未合入，未完成所有 EH 入口、资源清理和已支持构造的验证。

本轮也纠正调用来源旧原型的回归结论：叠加随后已合入的 overload 归属修复后，旧有的 4 项跨模块失败在隔离对照中均通过；因此不能把这 4 项作为当前接入必然失败。但来源原型重推断后，原先指向模块声明的变参/kwargs 特化目标仍可能漂移到未入模块的同名对象；实例身份事务尚未闭合。

### 2026-12-08 控制转移适配及兼容性补充

隔离探针在完整函数入口建立词法事务索引，并将已证明的内建无参 StopIteration 转换为现有 TypeFlow `Break`，原模型结果 3 改为 7，整函数 deepcopy 后仍为 7，公开 `Raise`/`Call` dataclass 字段未变化。但真实 `reporting_hir_selection` 也会直接适配语句列表；只在函数适配器建立索引会遗漏该入口。无 scope 或 resolved_def 的合成节点无法区分未解析名称与内建，同一语法节点处于不同词法位置也可能使按对象身份的索引冲突。前端仍按名称接受同名声明，HIR、TypeFlow 和 MIR 的预分析亦未共享完整已解析语义；上述探针没有合入。

### 2026-12-08 循环导入与失败缓存

循环导入在被引用模块仅完成签名预声明时深拷贝声明，普通参数的函数体副本缺少已解析绑定；namespace、named alias 和 wildcard 路径均有独立复现。失败加载会在共享 `compiled` 中留下本次完成但依赖失败图的模块：修复依赖源码后用同一缓存重试，仍可能执行旧依赖。已有缓存模块的 TypeFlow 报告和惰性 overload scope 也可能被失败调用原位修改。

隔离实验中，完整 deepcopy 用户缓存会破坏对象身份并拒绝不可复制的合法值；记录现有 HIR 图并回滚的候选在外部重入时又可能撤销已成功提交事务的改动。必须设计模块加载事务的依赖图、可变状态隔离、已有对象身份及并发/重入提交规则；简单删除当前缓存项或复制整个字典不构成完整修复。实验未合入。

### 2026-12-08 控制转移事务候选复核

隔离候选把词法 occurrence 索引接到 TypeFlow 适配、MIR lowering 和一处 finally 预扫描，适配器测试 168 项及 24 个 JIT/native O0/O2 控制通过；另有 4 项仍受既有 zero-cost EH 边界拒绝。独立审查发现有效源码中用户自定义同名异常类可被同类 handler 捕获，而候选异常退出；同结构不同名类为对照。候选因此不可合入，不能以旧实现错误跳出循环的结果作为正确基线。

同一名称的已解析绑定由内建改为用户声明后，适配后的公开 TypeFlow ModuleDef 仍相等，现有增量 session revision 不变且重用旧摘要；声明身份和 occurrence 必须随内部分析事务、预扫描与增量失效一起传播。索引按节点遍历虽可线性构建，但每次沿深层 scope 向根查询仍有近二次复杂度；未解析 synthetic、共享节点不同词法位置及部分异常预扫描尚未闭合。原型均未合入。

### 2026-12-08 调用来源顺序与目标 owner 复核

隔离原型让所测直接/动态调用及部分方法按源码顺序物化来源；但动态 callable 目标若被后续 `*` 来源重绑定，仅提前保存 SSA 会引用已释放并被重用的闭包环境。真实程序的冻结原型在四种 TypeFlow gate、JIT/native O0/O2 均返回 130，预期为旧目标的 42。后续实验复制并登记目标后改善了重绑定和部分普通异常/循环计数，但 `try/finally` 的来源异常仍为 1 次分配、0 次释放。该实验不能合入。

来源侧表的真实 parser/builder 对照可区分分组后相等的源码，并在整体复制 `(module, ledger)` 时保留所测声明引用；实际流水线仍会单独复制语句/函数及缓存裸模块。重解析须重新绑定权威来源并失效派生绑定；手工共享调用节点于两个不同词法作用域时，节点身份表仍会把第一个作用域绑定覆盖为第二个。特化实例身份、MIR/TypeFlow 贯通及增量失效均未完成，不能以侧表单独消除问题。

### 2026-12-08 调用来源侧表与 TypeFlow 真实入口

隔离实验通过 parser/HIR 的来源记录、适配器及 TypeFlow 正常效果路径区分 `**` 来源与显式关键字的源码顺序；释放后读取的模型在正确顺序下从错误接受变为报错，反序仍接受。真实 loader 报告入口中，空动态来源与显式关键字换序的所测状态分别为 2 和 1；实验性接线的无 ledger 适配器单测 168 项通过，较早快照的 call/method/invoke/constructor 定向组为 544 项及 249 个子测试通过，不能把不同版本的测试数合并。

生产 loader/builder 仍依赖实验性 subclass 注入 ledger，导入 clone 与缓存命中丢失来源；现有特化投影和外部声明身份亦未完整重建。固定形参默认值的局部试验只修复一个正常效果反例，多个默认值、必抛实参、动态 `**`、正常/异常出口和旧摘要均未闭合。缺来源时严格拒绝仅用于诊断，不能作为扩大拒绝的生产方案。上述实验不构成可合入修复。

### 2026-12-08 默认值定义域与静态异常探测

真实跨模块源码中，定义模块 `dep.value=42`、调用模块 `value=9`、dep 中的 `def target(n=value)` 默认值在 HIR 首次语义分析后绑定正确，却在 post-inference 重解析时被调用方同名声明覆盖；当前 off/audit/enforce 的 JIT O0/O2 返回 9，预期为 42，apply 在 bootstrap 报未初始化。不同类型同名全局进一步触发类型或 LLVM 参数错误。隔离实验按函数 owner 及签名层重解析改善所测 HIR 路径，但 TypeFlow 仍使用调用方裸名称环境；与来源事务组合后，一个原本通过的同模块默认值对照被误报未初始化，故未合入。

另有无运行态环境的 StopIteration 探测误把默认全局视为未初始化，使合法的普通/kwargs 默认值调用在 apply 下被拒。仅在 env=None 的候选中保守返回 may-raise 可解除部分拒绝，156 项定向单元及 59 子测试与基线均通过，但独立真实对照发现该候选会放行一条已有分析欠近似路径：被调用 wrapper 的参数在另一人工空 TypeEnv 中无法推断，静态分析错误认为必抛的嵌套调用不会抛，遗漏实际执行的 except 返回点。两版均存在漏判，候选使它从拒绝变为可达，故不可独立合入。简单将所有人工空环境改为未知导致 6 项递归/增量摘要测试回归；需把推测查询的签名定义域、候选适用性、正常/异常出口及 SCC/seed 作为统一契约处理，不以宽捕获或增加拒绝掩盖。

### 2026-12-08 默认值定义域的跨模块运行对照

对当前 HEAD 做独立 JIT/native O0/O2 对照：定义模块和调用方有同名全局时默认值读取调用方（9，预期 42）；调用前修改定义模块全局后仍误读调用方。两个来源模块各持有同名默认全局时返回 18 而非 42，多个不同默认值返回 98 而非 42，跨模块泛型默认也返回 9 而非 42。显式传参和同模块先前参数同名对照均为 42；嵌套捕获默认值被既有 definite-assignment 限制拒绝，不计入通过。抽测 enforce/apply 的具体错误见 `/private/tmp/cy-default-scope-independent-head.log`。

这扩大了已知定义域缺陷的运行覆盖，没有产生新修复候选。默认来源、重推断、TypeFlow 与已确认的显式参数顺序仍须统一；隔离原型不符合完整契约，未合入。

### 2026-12-09 编译器生命周期、活动异常清理与调用求值修复合并记录

主仓库 `codex/goal-fix-compiler-bugs`（14 个提交：`d1a63b563`..`44b730d49`）与 `lljit/` 子模块（3 个提交：`bcd3093`、`eb33c24`、`f2ed053`）已完成系统性根因修复、验证并快进合并回 `codex/goal-compiler-unwind-lifecycle`：

- **活动异常清理与运行时支撑**（`d1a63b563`、`d5ca6cddf`、`dcfb4abd2`、`lljit bcd3093`）：区分正常清理与活动异常模式，析构在活动异常传播期间再次抛出时立即通过受控 terminate 入口终止；补齐 native personality 集合初始化与非 unwind 路径 `ITERATOR_FREE`。
- **递归 `class` 自有字段与统一动态清理栈**（`c80b957a5`、`5ae040956`、`08b01140e`、`cf6528fde`、`lljit eb33c24`）：闭合嵌套自有字段的递归复制/移动返回/清理，以及分支变量、短路临时、循环临时、动态槽重激活与作用域水位清理。
- **原位替换与保存迭代器所有权**（`c0e0f450c`、`081a978cd`、`9e3bb87bb`、`lljit f2ed053`）：建立 `list`、局部 `array`、局部 `class` 字段与同函数已知归属 `ref` 别名的初始化状态追踪；保存的容器迭代器切换为引用计数堆控制块。
- **调用求值顺序与按值 `class` 实参求值点快照**（`813a8b0bf`、`0332afa3f`、`ea3cd84c2`、`44b730d49`）：通过 `HirCallSourceEntry` 保持源码求值顺序、展开快照、运行时 `**dict`（含 `HirNewExpr`）与默认值定义域；通过 `CallClassSnapshotGuard` 在实参求值点完成按值 `class` 实参快照并向 callee 幂等移交所有权，同时根治 `borrowed_capture` 闭包冗余复制与匿名右值返回提前析构。

**验证结论**：
- `tools/audit_exception_abi_residuals.py --cy-glob 'examples/**/*.cy'`：`166` 个示例 `0` 编译错误、`0` 残留（原 18 个编译错误全部清零）。
- `tools/verify_example_results.py`（LLJIT 与 `--build` native）：均 `99/99` 通过；原 18 个阻塞示例在 LLJIT 逐一实跑 `18/18` 正常执行返回。
- 8 组基线生命周期与哈希异常清理集成测试：`140 passed, 14 subtests passed`（原基线共 28 项失败）。
- `lljit/tests`：`242 passed`；全量单元测试（TypeFlow 与非 TypeFlow）及新增/相关 O0/O2 集成测试均通过。

**明确保留的边界**：`examples/algorithms/insertion_sort.cy` 与 `quick_sort.cy` 按用户决定未改；跨函数/外部未知归属 `ref[T]` 原位替换按用户决定维持外部 ABI 不变、保留受控边界；3 份 TypeFlow 独立计划（UR-005 跨模块全局绑定身份、UR-010、UR-012）按用户指示暂不实施。
