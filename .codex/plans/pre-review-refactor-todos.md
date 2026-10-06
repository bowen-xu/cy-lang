# 人工 Review 前重构待办

> 最新核对快照（2026-10-07，TypeFlow 真实职责闭包收口后）：实际勾选条目 `335 / 335`
> （100%），实现待办已全部勾选；手写 Python
> 全量 BasedPyright `0 warnings` 门禁。手写源码过滤后的当前快照为 `0 errors / 0 warnings`；生成 ANTLR 与 Unicode 数据提示不计入。
> 当前 MIR protected-use 快照为 `0` 条。

> 2026-10-06 PRE-004 TypeInferrer class-inference responsibility closure：新增
> `class_inference_orchestration.py`，由 `ClassInferenceAnalyzer` 在显式 `ClassInferenceHost` 上拥有 class 字段、方法、
> associated type、hard protocol 与 interface-default 推断闭包；`TypeInferrer` 已移除 `ClassInferenceMixin` 直接 MRO，保留
> typed adapter。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 无发现；class-assign integration
> `26 passed`，HIR/protocol/scope 精准回归 `277 passed / 42 subtests`，不改变 class layout、协议诊断、字段推断或 HIR ABI。

> 2026-10-06 PRE-004 TypeInferrer function-inference responsibility closure：新增
> `function_inference_orchestration.py`，由 `FunctionInferenceAnalyzer` 在显式 `FunctionInferenceHost` 上拥有函数体、参数
> preparation、模板 defer、返回类型与 closed-return ABI 状态闭包；`TypeInferrer` 已移除 `FunctionInferenceMixin` 直接 MRO，保留
> typed adapter。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 无发现；函数/泛型/调用/作用域精准回归
> `277 passed`，不改变函数推断顺序、返回 ABI 或 HIR metadata。

> 2026-10-06 PRE-004 TypeInferrer loop-inference responsibility closure：新增
> `loop_inference_orchestration.py`，由 `LoopInferenceAnalyzer` 在显式 `LoopInferenceHost` 上拥有 for target、iterable family
> 与 iterator metadata 推断闭包；`TypeInferrer` 已移除 `LoopInferenceMixin` 直接 MRO，并把 membership 的 dict-view 判断保留为
> typed adapter。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 无发现；sequence iterator integration
> `62 passed`，container/scope integration `366 passed`，不改变 loop dispatch、cleanup 或 HIR metadata。

> 2026-10-06 PRE-004 TypeInferrer match-flow responsibility closure：新增
> `match_flow_orchestration.py`，由 `MatchFlowInferenceAnalyzer` 在显式 `MatchFlowInferenceHost` 上拥有 match pattern、case
> narrowing、binding 与 branch-flow 推断闭包；`TypeInferrer` 已移除 `MatchFlowInferenceMixin` 直接 MRO，保留 typed flow/field
> adapters。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 无发现；ref-model/scope/class-assign 精准回归
> `539 passed`，不改变 pattern narrowing、flow merge、class-field lookup 或 HIR metadata。

> 2026-10-06 PRE-004 TypeInferrer variable-inference responsibility closure：新增
> `variable_inference_orchestration.py`，由 `VariableInferenceAnalyzer` 在显式 `VariableInferenceHost` 上拥有变量声明、storage
> coercion、type-alias metadata 与 destructor receiver 分析闭包；`TypeInferrer` 已移除 `VariableInferenceMixin` 直接 MRO，保留
> typed declaration/ref adapters。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 无发现；声明/function-context/
> scope/class-assign/ref-model 精准回归 `556 passed`，不改变 storage ownership、cleanup 或 HIR metadata。

> 2026-10-06 PRE-004 TypeInferrer call-inference responsibility closure：新增
> `call_inference_orchestration.py`，由 `CallInferenceAnalyzer` 在显式 `CallInferenceHost` 上拥有名称/模块调用解析、参数补全与
> coercion、runtime keyword unpack、generic duck/union/varargs/kwargs/class-constraint specialization 以及函数实例状态闭包；
> `TypeInferrer` 已移除 `CallInferenceMixin` 直接 MRO，保留 typed call/generic adapters。目标 compileall、Ruff、BasedPyright 为
> `0/0/0`，feature ownership audit 为 `0 findings`，调用/函数/泛型/作用域/class-assign 精准回归 `278 passed`，不改变调用解析顺序、
> generic specialization、payload/ownership 或 HIR ABI。

> 2026-10-07 PRE-004 TypeInferrer expression-form responsibility closure：新增
> `expression_form_orchestration.py`，由 `ExpressionFormAnalyzer` 在显式 `ExpressionFormHost` 上拥有 ref/cref/vref、attribute、subscript、
> array/tuple/variant 与 collection expression 的职责闭包；`TypeInferrer` 已移除 `ExpressionFormInferenceMixin` 直接 MRO，保留 typed
> expression-form adapters。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 为 `0 findings`；ref-model/vref/
> class-assign 精准回归 `448 passed`，vref 全量回归 `207 passed / 4 subtests`，不改变 cref/vref、closed interface、variant boxing、
> payload ownership 或 HIR ABI。

> 2026-10-07 PRE-004 TypeInferrer expression-inference responsibility closure：新增
> `expression_inference_orchestration.py`，由 `ExpressionInferenceAnalyzer` 在显式 `ExpressionInferenceHost` 上拥有 name/literal、operator、
> reflection、slice 与 expression dispatch 的职责闭包；`TypeInferrer` 已移除 `ExpressionInferenceMixin` 直接 MRO，保留 typed adapters。
> 目标 compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 为 `0 findings`；ref-model `274 passed`，vref `207 passed / 4 subtests`，
> 不改变 expression dispatch、operator semantics、definite-assignment、payload ownership 或 HIR ABI。

> 2026-10-07 PRE-004 TypeInferrer statement-inference responsibility closure：新增
> `statement_inference_orchestration.py`，由 `StatementInferenceAnalyzer` 在显式 `StatementInferenceHost` 上拥有 statement dispatch、return、
> assignment、delete 与 storage/cleanup 语义闭包；`TypeInferrer` 已移除 `StatementInferenceMixin` 直接 MRO，保留 typed adapters。目标
> compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 为 `0 findings`；ref-model `274 passed`，vref `207 passed / 4 subtests`，
> 不改变 return/assignment 顺序、storage ownership、cleanup 或 HIR ABI。

> 2026-10-07 PRE-004 TypeInferrer flow-inference responsibility closure：新增
> `flow_inference_orchestration.py`，由 `FlowInferenceAnalyzer` 在显式 `FlowInferenceHost` 上拥有 branch、loop、try、
> reachability 与 flow-state 闭包；`TypeInferrer` 已移除 `FlowInferenceMixin` 直接 MRO，仅保留显式 typed adapters。
> compileall、Ruff、BasedPyright 为 `0/0/0`，feature ownership audit 为 `0 findings`，结构门禁 `12 passed / 16 subtests`，
> ref-model/vref 回归 `481 passed / 4 subtests`，不改变 definite assignment、narrowing、exception branch、cleanup 或 HIR ABI。

> 2026-10-07 PRE-004 TypeInferrer call-expression responsibility closure：新增
> `call_expression_orchestration.py`，由 `CallExpressionAnalyzer` 在显式 `CallExpressionHost` 上拥有调用分派、参数展开、
> method/interface、constructor、generic class 与 destructor-boundary 闭包；`TypeInferrer` 已移除
> `CallExpressionInferenceMixin` 直接 MRO，并保留 typed compatibility adapters。该批同时把二元运算结果表移入
> `ExpressionInferenceAnalyzer`，补齐 Protocol 仍消费的泛型 class 默认参数与实例化转口。compileall、Ruff、BasedPyright
> 为 `0/0/0`，feature ownership audit 为 `0 findings`，结构门禁 `12 passed / 42 subtests`，调用/泛型/作用域/
> class-assign/ref-model/vref 精准回归 `871 passed / 41 subtests`；不改变调用解析、closed-interface/vref ABI、
> payload ownership、destructor exception boundary 或 HIR/MIR/LLVM 边界。compiler coding-standard strict 为
> `629 modules / 0 findings`，全仓 strict 为 `1024 modules / 0 findings`。

> 2026-10-07 PRE-004 TypeInferrer protocol-inference responsibility closure：新增
> `protocol_orchestration.py`，由 `ProtocolInferenceAnalyzer` 在显式 `ProtocolInferenceHost` 上拥有 protocol 声明、
> associated type、class interface、runtime surface/default 与 sequence/iterator protocol 闭包；`TypeInferrer` 已移除
> `ProtocolInferenceMixin` 直接 MRO，仅保留 typed compatibility adapters。compileall、Ruff、BasedPyright 为 `0/0/0`，
> feature ownership audit 为 `0 findings`，结构门禁 `11 passed / 27 subtests`，调用/泛型/作用域/class-assign/
> ref-model/vref 精准回归 `871 passed / 41 subtests`；不改变 protocol resolution、class-interface/vref ABI、
> associated-type specialization、payload ownership 或 HIR/MIR/LLVM 边界。compiler coding-standard strict 为
> `630 modules / 0 findings`，全仓 strict 为 `1025 modules / 0 findings`。

> 2026-10-07 PRE-001 HIR inference adapter Docstring 规范收口：补齐 expression-form、expression-inference、
> statement-inference 的 Host Protocol 与 `TypeInferrer` 命名 adapter 公共 Docstring，compiler coding-standard strict
> 从 `628 modules / 197 findings` 恢复为 `628 modules / 0 findings`，全仓 strict 为 `1023 modules / 0 findings`。目标 compileall、Ruff、BasedPyright 为
> `0/0/0`，结构回归 `15 passed / 16 subtests`；仅增加文档，不改变 HIR 行为或 ABI。

> 2026-10-06 PRE-013 final gate closure：`tests/unit` 通过 `4590 passed / 2151 subtests`，`tests/integration` 通过
> `1738 passed / 213 subtests`；callable/payload/EH 组合通过 `1378 passed / 73 subtests`，codegen/LLVM/LLJIT/native
> integration 通过 `145 passed / 174 subtests`，`lljit/tests` 通过 `242 passed`。完整 composition-root 职责闭包迁移仍继续进行。

> 2026-10-06 control-flow match dispatch completion：补齐 `MatchLoweringMixin` 在显式 control-flow orchestrator 迁移中遗漏的
> subject-slot、case reachability/body、pattern condition 与 binding wrappers；此前 container/sequence/exception integration 暴露的
> 2 个 match-in-exception 回归已修复。目标 compileall、Ruff、BasedPyright 全绿，相关精准回归 `641 passed / 49 subtests`，另 2 个
> match-in-exception 用例单独通过；新增结构测试锁定 root 不重新继承 `ControlFlowLoweringMixin`。

> 2026-10-06 hash-iterator contract batch：`cyc/mir/hash_iterator_loops.py` 的 65 条 `reportPrivateUsage` 均对应既有
> `_HashIteratorLoopHost` 窄 contract，已逐处添加中文原因的行级例外；dict/set iterator dispatch、CFG、cleanup、callable
> metadata、ownership 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，lower/dependency/EH/callable 精准
> 回归 `361 passed / 14 subtests`；过滤生成代码后的 MIR protected-use 快照由 `548` 降至 `483`。

> 2026-10-06 dict-view iterator contract batch：`cyc/mir/dict_view_iterator_loops.py` 的 71 条 `reportPrivateUsage` 均对应既有
> dict-view iterator host contract，已逐处添加中文原因的行级例外；dict.values/items iterator、enumerate、cleanup、callable
> metadata、ownership 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，lower/dependency/EH/callable 精准
> 回归 `361 passed / 14 subtests`；过滤生成代码后的 MIR protected-use 快照由 `619` 降至 `548`。

> 2026-10-06 iterator-loop contract batch：`cyc/mir/iterator_loops.py` 的 76 条 `reportPrivateUsage` 均对应既有
> `_IteratorLoopHost` 窄 contract，已逐处添加中文原因的行级例外；iterator dispatch、CFG、cleanup、callable metadata、
> ownership 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，function/EH/callable 精准回归 `352 passed /
> 78 subtests`；过滤生成代码后的 MIR protected-use 快照由 `695` 降至 `619`。

> 2026-10-06 match-pattern binding contract batch：`cyc/mir/match_pattern_pattern_bindings.py` 的 60 条 `reportPrivateUsage`
> 均对应既有 match-pattern binding host contract，已逐处添加中文原因的行级例外；binding storage、variant subset、ownership
> 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准回归保持 `161 passed / 11 subtests`；
> 过滤生成代码后的 MIR protected-use 快照由 `755` 降至 `695`。

> 2026-10-06 match-binding contract batch：`cyc/mir/match_binding_lowering.py` 的 66 条 `reportPrivateUsage` 均对应既有
> match-binding host contract，已逐处添加中文原因的行级例外；binding storage、variant subset、callable metadata、ownership
> 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准回归保持 `161 passed / 11 subtests`；
> 过滤生成代码后的 MIR protected-use 快照由 `821` 降至 `755`。

> 2026-10-06 match-pattern literal/tuple contract batch：`cyc/mir/match_pattern_literal_and_tuple_conditions.py` 的 74 条
> `reportPrivateUsage` 均对应既有 match-pattern/tuple host contract，已逐处添加中文原因的行级例外；literal/tuple nested
> condition、narrowing、guard CFG 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准
> 回归保持 `161 passed / 11 subtests`；过滤生成代码后的 MIR protected-use 快照由 `895` 降至 `821`。

> 2026-10-06 match-pattern class contract batch：`cyc/mir/match_pattern_class_conditions.py` 的 90 条 `reportPrivateUsage`
> 均对应既有 match-pattern host contract，已逐处添加中文原因的行级例外；class pattern field address、narrowing、guard CFG
> 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准回归 `161 passed / 11 subtests`；
> 过滤生成代码后的 MIR protected-use 快照由 `985` 降至 `895`。

> 2026-10-06 type-helper static contract batch：`cyc/mir/type_helpers.py` 的 126 条 `reportPrivateUsage` 均对应既有
> `_TypeHelperHost` 窄 contract，已逐处添加中文原因的行级例外；没有改变类型规范化、variant/iterator 判定、grounding 查询
> 或 MIR ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，MIR variant/EH/callable 精准回归 `368 passed / 31 subtests`；
> 过滤生成代码后的 MIR protected-use 快照由 `1111` 降至 `985`。

> 2026-10-06 dict-view host contract batch：`cyc/mir/dict_views.py` 的 89 条 `reportPrivateUsage` 已按既有
> `_DictViewHost` 窄 contract 逐处收口为带中文原因的行级 ignore；没有改变 dict-view storage、index-loop CFG、
> membership/element projection、cleanup、callable metadata、ownership 或 MIR ABI。目标 compileall、Ruff、BasedPyright
> 均通过，MIR dependency/EH 精准回归保持 `233 passed / 16 subtests`；手写源码过滤后的 protected-use 快照由 `1200`
> 降至 `1111`。完整 MirLowerer feature-lowerer/session facade 与最终 PRE-013 长测仍未关闭。

> 2026-10-06 MIR session facade dedup batch：删除 `cyc/mir/lower.py` 中与 `MirLoweringSessionFacade` 重复的 9 组函数状态
> property，保留 session facade 作为唯一的函数状态读写入口；sequence-membership block 更新改用既有受控 setter。没有改变
> lowering MRO、cleanup/EH、payload ownership 或 MIR ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，MIR dependency/EH
> 精准回归保持 `233 passed / 16 subtests`。该批次只消除重复状态入口，完整 feature-lowerer/session facade 迁移仍未关闭。

> 2026-10-06 MIR control-flow composition-root batch：`ControlFlowLoweringMixin` 已从 `MirLowerer` 直接继承链移除；控制流
> 内部 helper 由 `ControlFlowLoweringOrchestrator` 通过窄 `MatchControlFlowHost` contract 调用，root 仅保留显式 dispatch wrapper。
> 控制流 CFG、match narrowing、静态条件优化、loop cleanup 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，
> MIR dependency/EH/function/callable 精准回归为 `368 passed / 89 subtests`；完整 MirLowerer feature-lowerer/session facade
> 迁移仍未关闭。

> 2026-10-06 feature ownership gate repair：`cyc.mir.lowering_collaborators` 已登记为 composition-root 装配模块；审计器
> 对 `if TYPE_CHECKING` 中仅用于静态 contract 的 root import 做显式豁免，仍禁止运行时 feature implementation 反向导入 facade。
> ownership 单测 `2 passed`，实际 audit `findings=[]`；不改变运行时 import 图或 lowering 行为。

> 2026-10-06 control-flow variant narrowing follow-up：补齐 `isinstance` narrowing 与 variant-subset binding 的显式
> orchestrator 转口，修复移除 `ControlFlowLoweringMixin` 后暴露的内部 helper 缺口。scope/overloader 与 source-inventory 回归
> `131 passed / 2 subtests`，目标 compileall、Ruff、BasedPyright `0/0/0`；不改变 narrowing、CFG 或 MIR ABI。

> 2026-10-06 all-scope coding-standard closure：`cyc/grammar/definition/CyLexerBase.py` 补齐 lexer adapter Protocol 的公共
> docstring、收窄一处长行并为 4 个 ANTLR 私有状态访问补充中文 contract 原因；全仓手写 Python `--scope all --strict`
> 达到 `1010 modules / 0 findings`。生成 ANTLR parser、registry 与 Unicode 数据仍按 manifest 排除，lexer wrapper 本身不再
> 有规范例外。

> 2026-10-06 PRE-013 gate recheck：dependency audit `615 modules / 2370 edges / 0 SCC`、feature ownership audit `0 findings`
> 均通过；全量 `tests/unit` 单进程运行约 5 分钟无任何进度输出后中止，不能计为全量 unit 通过。已通过的窄回归和已有正确
> Python 3.14 integration/ABI/LLJIT 证据继续保留，但本轮最终 PRE-013 全量证明仍未关闭。

> 2026-10-06 array iterator host contract batch：`cyc/mir/array_iterator_loops.py` 的 52 条
> `reportPrivateUsage` 已按既有 array-iterator host contract 逐处收口为带中文原因的行级 ignore；array iterator CFG、
> cleanup、callable metadata、ownership 和 ABI 均未改写。目标 compileall、Ruff、BasedPyright 通过，MIR dependency/
> EH 精准回归 `232 passed / 16 subtests`；手写源码过滤后的 BasedPyright warning 快照由 `1252` 降至 `1200`。

> 2026-10-06 assignment composition-root batch：`AssignmentLoweringMixin` 已从 `MirLowerer` 直接 MRO 移除；赋值
> 编排、目标存储、覆盖析构和 tuple 解构由 `AssignmentLoweringOrchestrator` 通过显式 host view 统一持有，root 只保留
> 窄 dispatch wrapper。没有改变 assignment cleanup 顺序、callable-storage metadata、tuple destructure 或 MIR ABI；目标
> compileall、Ruff、BasedPyright 保持 `0 errors`，MIR dependency/EH 精准回归为 `233 passed / 16 subtests`，全仓手写源码
> 过滤后的 BasedPyright 快照保持 `0 errors / 1200 warnings`（全部为 `reportPrivateUsage`）。这一批仍不等价于完整
> `MirLowerer` session/state 与全部 feature lowerer 迁移。

> 2026-10-06 MIR session ownership batch：`MirLoweringSession` 现在同时唯一拥有 collaborator bundle 与 internal-module
> execution snapshot；`MirLowerer` 仅通过受控 property 暴露兼容视图，不再与 session 双重持有这两组生命周期状态。
> 目标 compileall、Ruff、BasedPyright 为 `0 errors / 0 warnings`，MIR dependency/EH 精准回归保持 `233 passed /
> 16 subtests`，手写源码全仓过滤快照保持 `0 errors / 1200 warnings`。完整 feature-lowerer 迁移仍继续列为未完成项。

> 2026-10-06 MIR collaborator alias ownership follow-up：root 上 17 个 orchestrator 兼容别名已改为从 session-owned
> `MirLoweringCollaborators` 只读派生属性，初始化阶段不再在 root 创建第二组可变 alias；目标 compileall、Ruff、BasedPyright
> `0 errors / 0 warnings`，MIR dependency/EH 精准回归保持 `233 passed / 16 subtests`，全仓手写源码过滤快照保持
> `0 errors / 1200 warnings`。

> 2026-10-06 MIR override contract micro-batch：为 dict-view iterator/value、array allocation、list index loop、loop
> orchestration 与 exception host stub 补齐缺失的 `@override` 声明；目标 compileall、Ruff 通过，目标 BasedPyright 保持
> `0 errors`，并消除 10 条 `reportImplicitOverride`。相关 MIR dependency/capability/cleanup/EH 精准回归为 `30 passed /
> 44 subtests`。这只是静态 contract 收口，不等价于完成 MirLowerer session 迁移或全仓 `0 warnings` 门禁。

> 2026-10-06 MIR deterministic-warning cleanup：移除 cleanup variant 路径的冗余 cast/type check、重复 `.pyi` 方法声明、
> 无效 pyright ignore，并将 iterator/loop 错误文案改为显式字符串拼接；目标 compileall、Ruff 通过，相关 BasedPyright
> 目标文件保持 `0 errors`，精准回归仍为 `30 passed / 44 subtests`。protected-use、unused parameter/call-result 库存和
> 完整 composition-root/session 迁移仍保留为后续架构项。

> 2026-10-06 MIR residual deterministic diagnostics：清除 lifetime array 的冗余类型判断，并将 match fragment 的组合根 block
> 初始化保留为单行窄 ignore（注明初始化所有权）；目标 Ruff、BasedPyright error gate 与 compileall 通过，相关精准回归
> `30 passed / 44 subtests`。该批次不改变 cleanup、match CFG 或 ABI；MIR protected-use/unused 参数库存仍未完成。

> 2026-10-06 follow-up：移除 lifetime metadata 中由 TypedDict 已保证非空的冗余 `None` 比较；目标文件 BasedPyright
> `0 errors`、Ruff 通过，MIR 精准回归保持 `30 passed / 44 subtests`。

> 2026-10-06 dict-view values contract batch：`cyc/mir/dict_view_values.py` 的 19 条
> `reportPrivateUsage` 已按已声明的窄 host contract 逐处收口为带中文原因的行级 ignore；未改写 dict-view
> materialization、callable metadata、ownership 或 MIR ABI。目标 compileall、Ruff、BasedPyright 均通过，MIR
> dependency/EH 精准回归 `158 passed / 11 subtests`；手写源码过滤后的 BasedPyright 快照由 `1593` 降至 `1574`
> 条 warning，仍全部是待后续 composition-root/session 收口的 protected-use 库存。

> 2026-10-06 hash-loop contract batch：`cyc/mir/hash_loops.py` 的 21 条 `reportPrivateUsage` 已按
> `_HashLoopHost` 窄 contract 逐处收口为带中文原因的行级 ignore；hash-backed dict/set `for`、enumerate、loop
> stack、target binding 和 callable metadata 逻辑未改写。目标 compileall、Ruff、BasedPyright 通过，MIR
> dependency/EH 精准回归 `158 passed / 11 subtests`；手写源码过滤后的 BasedPyright 快照再由 `1574` 降至 `1553`
> 条 warning。

> 2026-10-06 assignment overwrite cleanup contract batch：`cyc/mir/assignment_overwrite_cleanup.py` 的 23 条
> `reportPrivateUsage` 已按 `AssignmentLoweringHost` 窄 contract 逐处收口；variant/tuple/array/container/callable
> 覆盖写入前析构指令、ownership metadata 和 cleanup 顺序均未改写。目标 compileall、Ruff、BasedPyright 通过，assignment/
> cleanup/container 结构回归 `20 passed / 30 subtests`；手写源码过滤后的 BasedPyright 快照由 `1553` 降至 `1530`
> 条 warning。

> 2026-10-06 lifetime array allocation contract batch：`cyc/mir/lifetime_array_allocations.py` 的 26 条
> `reportPrivateUsage` 已按 `LifetimeArrayAllocationHost` 窄 contract 收口；array allocation、placement construction、
> zero-cost default ctor、callable-storage metadata 与 element-address 生成逻辑未改写。目标 compileall、Ruff、BasedPyright
> 通过；`test_mir_lower_dependencies.py` 为 `15 passed / 11 subtests`，callable-storage 回归为 `202 passed / 3 subtests`。
> 手写源码过滤后的 BasedPyright 快照由 `1530` 降至 `1504`。`test_codegen_eh.py` 单独运行超过 120 秒无输出后中止，继续
> 记为未验证，不宣称 codegen EH 全量通过。

> 2026-10-06 match variant subset contract batch：`cyc/mir/match_variant_subset.py` 的 27 条 `reportPrivateUsage`
> 已按 `_MatchVariantSubsetHost` 窄 contract 收口；variant tag dispatch、subset unwrap/rebox、case/merge/trap CFG 和
> ownership metadata 未改写。目标 compileall、Ruff、BasedPyright 通过，match-pattern/lower 结构回归 `17 passed / 11
> subtests`；手写源码过滤后的 BasedPyright 快照由 `1504` 降至 `1477` 条 warning。

> 2026-10-06 cleanup ownership destructor contract batch：`cyc/mir/cleanup_owned_value_destructors.py` 的 31 条
> `reportPrivateUsage` 已按 `CleanupLoweringContext` 窄 contract 收口；container/callable/iterator/view/variant/array/tuple
> cleanup 指令、payload metadata、ownership 和 zero-cost cleanup 顺序未改写。目标 compileall、Ruff、BasedPyright 通过，
> cleanup/EH/container 精准回归 `158 passed / 30 subtests`；手写源码过滤后的 BasedPyright 快照由 `1477` 降至 `1446`
> 条 warning。

> 2026-10-06 match subpattern condition contract batch：`cyc/mir/match_pattern_subpattern_conditions.py` 的 30 条
> `reportPrivateUsage` 已按 `MatchPatternLoweringContext` 窄 contract 收口；type/tuple/class/literal subpattern 分派、
> variant tag 条件、class field/tuple element 地址和 pattern binding CFG 未改写。目标 compileall、Ruff、BasedPyright 通过，
> match-pattern/lower/EH 精准回归 `160 passed / 11 subtests`；手写源码过滤后的 BasedPyright 快照由 `1446` 降至 `1416`
> 条 warning。

> 2026-10-06 range loop contract batch：`cyc/mir/range_loops.py` 的 31 条 `reportPrivateUsage` 已按 `_RangeLoopHost`
> 窄 contract 收口；range(start/stop/step) 的常量处理、step-zero 诊断、loop CFG、scope、cleanup 和 loop metadata 未改写。
> 目标 compileall、Ruff、BasedPyright 通过，scope/lower/EH 精准回归 `173 passed / 13 subtests`；手写源码过滤后的
> BasedPyright 快照由 `1416` 降至 `1385` 条 warning。

> 2026-10-06 class destructor cleanup contract batch：`cyc/mir/cleanup_class_destructors.py` 的 33 条
> `reportPrivateUsage` 已按 `CleanupLoweringContext` 窄 contract 收口；class destructor call/invoke、zero-cost unwind、
> field cleanup effect、recursive type cleanup 和 class metadata 查询未改写。目标 compileall、Ruff、BasedPyright 通过，
> cleanup/EH/class ABI 精准回归 `197 passed / 12 subtests`；手写源码过滤后的 BasedPyright 快照由 `1385` 降至 `1352`
> 条 warning。

> 2026-10-06 cleanup scope-stack contract batch：`cyc/mir/cleanup_scope_stack.py` 的 43 条 `reportPrivateUsage` 已按
> `CleanupLoweringContext` 窄 contract 收口；scope stack、cleanup range、loop-exit cleanup、owner-moved 判定、class/container/
> variant/array/callable cleanup dispatch 和 active range context 未改写。目标 compileall、Ruff、BasedPyright 通过，cleanup/EH/
> scope 精准回归 `165 passed / 14 subtests`；手写源码过滤后的 BasedPyright 快照由 `1352` 降至 `1309` 条 warning。

> 2026-10-06 lifetime orchestration contract batch：`cyc/mir/lifetimes.py` 的 57 条 `reportPrivateUsage` 已按
> `LifetimeLoweringHost` 窄 contract 收口；del/new、array/object placement、zero-cost constructor cleanup、payload rethrow、
> constructor call 和 lifetime ownership/ABI 边界未改写。目标 compileall、Ruff、BasedPyright 通过，cleanup/EH/callable-storage
> 精准回归 `352 passed / 15 subtests`；手写源码过滤后的 BasedPyright 快照由 `1309` 降至 `1252` 条 warning。

> 2026-10-06 MIR loop call-result cleanup：为 array/list/tuple/hash/dict-view/sequence/iterator loop 中 18 个只依赖副作用
> 的调用显式消费返回值，避免把 ABI helper 的返回契约误报为未使用；目标 Ruff、compileall 通过，MIR 精准回归
> `30 passed / 44 subtests`。不改变循环 CFG、cleanup、payload ownership 或 ABI。

> 2026-10-06 MIR unused-parameter contract batch：将 17 个确实不参与逻辑的 fragment 参数改为下划线命名，保留 Protocol
> property setter 的 `value` 名称以维持继承契约；MIR BasedPyright 保持 `0 errors`，unused-parameter 从 33 降至 16，目标
> Ruff/compileall 通过，精准回归 `30 passed / 44 subtests`。

> 追加验证快照（2026-10-05）：全量 `tests/unit` 首次长跑在 `1922 passed / 1367 subtests` 后，命中
> `test_mir_lower_dependencies` 对 `cyc/mir/lower.py` 中五处 tuple collaborator 私有调用的结构门禁；已将这些调用提升为
> `TupleLoweringOrchestrator` 的公开职责方法，移除 root 中的 pyright suppression。目标 compileall、Ruff、BasedPyright、
> Python strict 均为 0；MIR lower dependency/capability 回归 `15 passed / 11 subtests`。全量 unit 尚需从该修复点重新验证，
> 不把首次长跑误记为全绿。

> 追加验证快照（2026-10-05）：修复旧 `cyc.hir.modules.TypeInferrer` patch seam 后，从 MIR lower 失败点起的后半段
> unit `2660 passed / 790 subtests`；保留 TypeInferrer 兼容导出，不改变 semantic-analysis factory 或推导顺序。前半段
> 首次长跑已有 `1922 passed / 1367 subtests` 证据，仍需一次统一入口全量重跑作为最终 PRE-013 证据。

> 本轮进一步将 `LLVMInstructionDispatchMixin` 从 `LLVMCodeGen` 直接继承链移出：root 现在持有
> `LLVMInstructionDispatchOrchestrator` 并保留一个显式 `_translate_instr` wrapper；opcode 顺序、feature host 分派、
> zero-cost EH、container/vref/native ABI 行为不变。目标 compileall、Ruff、BasedPyright `0/0/0`，相关 codegen/EH/ABI
> 回归 `212 passed / 3 subtests`。这关闭了 instruction-dispatch 的直接 MRO 耦合，但不等价于三大 composition root 全量迁移。

> 随后将 `TupleLoweringMixin` 从 `MirLowerer` 直接继承链移出，改由显式 `TupleLoweringOrchestrator(host)` 持有 tuple
> comparison/subscript 实现；root 只保留 comparison、value/dynamic-lvalue subscript 与 tuple-element address 的窄 wrapper。
> lower/tuple/tuple-contract BasedPyright 均为 `0/0/0`，MIR lower/EH/dependency 回归 `174 passed / 96 subtests`；本批将
> tuple host forwarding 收窄为显式 TYPE_CHECKING contract，未用宽泛忽略掩盖 protected-use，不改变 tuple ABI、
> callable-storage metadata 或 CFG。

> 规范批次开始处理此前保留的 typeflow/tools 长行库存：`typeflow/engine_access_conditions.py` 的 host-contract 赋值已
> 机械折行并保留逐行中文原因，同时收口 `cyc/support_artifacts.py` 与 `tools/typeflow_report_summary.py` 的长行。目标
> Ruff、compileall、BasedPyright 均通过，TypeFlow 精准回归 `73 passed / 13 subtests`；全仓 strict 发现从 `4,740` 降至
> `4,685`。生成 Unicode 数据仍按约束排除，不计入手写重构。

> TypeFlow 第二组规范批次继续处理 `engine_sequence_methods.py`、`engine_builtin_method_facts.py` 与
> `engine_expression_inference.py` 的跨职责 host-contract 长行，保留逐处中文 `pyright` 原因且不改变推导逻辑。三
> 个模块目标 BasedPyright/Ruff/compileall 全绿，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至
> `4,414`。

> 本批完成 `MirExceptionLoweringState` 的 session ownership 与 facade/property contract 对齐；MIR/EH 相关单测
> `201 passed / 84 subtests`，exception integration `288 passed / 39 subtests`，目标 compileall、Ruff、BasedPyright
> 均为 `0/0/0`。未改变 raise/catch/finally、zero-cost EH、payload ownership、cleanup 或 ABI；完整 MirLowerer
> collaborator 迁移与 PRE-013 全量门禁仍保持未完成。

> 随后将 cleanup-range property 写回限定为单行静态 contract 例外；`basedpyright cyc/mir` 的真实 error 已降为 0，
> 但该目录仍有既有 protected-use warning 库存，不能据此宣称全仓 BasedPyright 完成。

> 另完成一项 MIR state owner 收口：`externalize_imported_dependencies` 迁入 `MirLoweringSession`，目标静态检查 `0/0/0`，
> MIR EH/variant/capability 回归 `153 passed / 17 subtests`；MirLowerer 完整职责闭包仍未完成。

> compiler contract 收尾批次已移除 `LLVMCodeGen` composition root 不再需要的 variable-override ignore：function-entry
> cache/block/unsigned 状态通过 `FunctionCodegenBodyMixin` 的静态 property contract 写入 session facade；MIR cleanup range
> 也改为显式 setter contract。compiler coding-standard strict 恢复为 `613 modules / 0 findings`，目标 codegen BasedPyright
> 为 `0 errors / 0 warnings / 0 notes`，受影响 codegen/MIR cleanup/EH 回归 `1022 passed / 90 subtests`。剩余 5 个宏观
> 条目及 `308 / 313` 完成率不变。

> MIR membership composition-root 批次已将 `ListMembershipLoweringMixin` 从 `MirLowerer` 继承链移出，改为稳定的
> `ListMembershipLoweringOrchestrator(host)`；兼容 mixin 仅作为 orchestrator 的实现承载，root 只保留显式 dispatch。
> list scan 的 CFG、element comparison、ownership 与 ABI metadata 行为未变；compileall/Ruff 通过，MIR dependency/EH/
> expression 回归 `160 passed / 21 subtests`；目标文件 BasedPyright 已收口为 `0 errors / 0 warnings / 0 notes`。其余
> lowering family 仍待迁移，全量手写 Python warning 门禁仍未完成。

> dict-view membership composition-root 批次继续收口：`DictViewMembershipLoweringMixin` 已从 `MirLowerer` 继承链移出，
> 由 `DictViewMembershipLoweringOrchestrator(host)` 持有扫描实现；root 只保留窄 wrapper，并补充 MRO/owner 结构门禁。
> compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`，membership/TypeFlow 精准回归 `86 passed`；其余
> dict-view loop/lifecycle 与 lowering family 仍待迁移。

> 当前核对快照（2026-10-05，semantic-root typing batch 后）：实际勾选条目 `306 / 313`
> （约 `97.8%`），剩余 7 项集中在 `cyc/` 余下签名/Unknown、TypeInferrer/MirLowerer/LLVMCodeGen
> 的完整职责闭包、facade 自调用边界、tools lifecycle 拆分和手写 Python 全量 BasedPyright 门禁。
> 本批将 NameResolver/TypeInferrer root 构造集中到 semantic-analysis factory，并在 compiler composition root
> 集中 MIR/codegen 构造，同时保留 `cyc.compiler.MirLowerer`/`LLVMCodeGen` patch seam；目标 compileall、Ruff、
> BasedPyright 均为 `0/0/0`，HIR/module structure `30 passed / 62 subtests`，IR backend provider `6 passed`，
> 提交 `91e075d5`。全仓最终门禁仍未宣称完成。

> 追加快照（2026-10-05）：`cyc/main_dependencies.py` 的 dependency artifact reader、sidecar discovery、ABI
> aggregation 和 public-symbol qualification 补齐显式容器类型，移除一处重复 NameResolver root 构造；该模块
> compileall、Ruff、BasedPyright 为 `0/0/0`，interface ABI 回归 `40 passed / 9 subtests`，提交 `aa6c35c7`。
> `cyc/` 全仓签名/Unknown 宏观条目仍保持未完成。

> 追加快照（2026-10-05）：`cyc/tools/highlight.py` 补齐 parser listener override、ANTLR node/container 边界、
> Symbol listener 属性和 CLI JSON 输入校验，行为回归 `1 passed`；compileall、Ruff、BasedPyright 为 `0/0/0`，
> 提交 `c8611fc2`。该局部收口不改变高亮输出契约，也不代表全仓类型门禁完成。

> 追加快照（2026-10-05）：`cyc/codegen/function_codegen_contracts.py` 移除 4 处冗余 `cast(object, ...)`，保持
> terminator payload 收窄和 ABI contract 不变；compileall、Ruff、BasedPyright `0/0/0`，feature ownership 回归
> `2 passed`，提交 `462a780b`。

> 追加快照（2026-10-05）：`cyc/codegen/memory_contracts.py` 移除 4 处对已声明 `object` payload 的冗余转换，
> 保留 MIR metadata 的运行时形状检查；compileall、Ruff、BasedPyright `0/0/0`，feature ownership 回归 `2 passed`，
> 提交 `92b35367`。

> 追加快照（2026-10-05）：`cyc/codegen/variant_codegen_tuple_lifecycle.py` 直接消费 `VariantCodegenHost` 的
> 已声明 cleanup contract，移除重复的局部 Protocol 和 4 条 protected-use warning；variant/MIR 精准回归
> `17 passed / 33 subtests`，compileall、Ruff、BasedPyright `0/0/0`，提交 `abbb60a5`。

> 追加快照（2026-10-05）：`cyc/codegen/dict_container_runtime_operations.py` 直接消费 `DictContainerHost` 的
> 已声明 temp-storage/call contract，移除重复局部 Protocol 和 5 条 protected-use warning；dict/container 回归
> `14 passed / 23 subtests`，compileall、Ruff、BasedPyright `0/0/0`，提交 `f8ef0fcd`。

> 追加快照（2026-10-05）：`cyc/codegen/container_cleanup_free_dispatch.py` 直接消费 `ContainerCleanupHost` 的
> list/dict destructor 与 runtime-call contract，移除重复 71 行局部 Protocol/导入；cleanup/container 回归
> `16 passed / 33 subtests`，compileall、Ruff、BasedPyright `0/0/0`，提交 `1df982ef`。

> 追加快照（2026-10-05）：`cyc/codegen/container_cleanup_element_destructors.py` 直接消费 `ContainerCleanupHost`
> 的外部 class destructor/IR factory contract，移除重复局部 Protocol 和 7 条 protected-use warning；cleanup/container
> 回归 `16 passed / 33 subtests`，compileall、Ruff、BasedPyright `0/0/0`，提交 `a1689687`。

> 追加快照（2026-10-05）：`cyc/codegen/set_container_instruction_dispatch.py` 显式消费 5 个 MIR binding helper
> 返回值，保持 set metadata/ownership 和 runtime dispatch 不变；set structure 回归 `6 passed / 6 subtests`，compileall、
> Ruff、BasedPyright `0/0/0`，提交 `724aef77`。

> 追加快照（2026-10-05）：`tools/compiler_gate_combine.py` 将 gate aggregation、mainline evidence、completion
> assessment 和 command payload 组装拆为独立职责 helper，保留 fail-closed 字段和 full-goal 判定；目标 compileall、
> Ruff、BasedPyright `0/0/0`，combine gate 精准回归 `31 passed / 20 subtests`，提交 `4ea4e315`。tools 其余
> lifecycle fragments 仍待完整复核。

> 追加快照（2026-10-05）：`cyc/codegen/dict_container_instruction_dispatch.py` 显式消费 6 个 MIR binding helper
> 返回值，保持 dict metadata/ownership 和 runtime dispatch 不变；dict structure 回归 `6 passed / 8 subtests`，compileall、
> Ruff、BasedPyright `0/0/0`，提交 `33202d12`。

> 当前快照（2026-10-05）：实际勾选条目 `305 / 313`（约 `97.4%`）；本轮新增 summary iteration、type-object method
> effects、user-method StopIteration、type-object identity refinement 与 tools gate seam 批次。TypeFlow 相关回归已全量
> `2147 passed / 587 subtests`，`basedpyright tools` 为 `0 errors / 0 warnings / 0 notes`。剩余 8 项宏观架构/全仓类型门禁
> 仍未完成，不将条目比例误报为架构完成度。

> 后续快照（2026-10-05）：本文件当前实际勾选条目已完成 `297 / 305` 项（约 `97.4%`）；最近新增 codegen memory metadata 批次提交 `59cf7d39`。
>
> 追加快照（2026-10-05）：vref wrapper emission 结果消费批次完成后，当前为 `298 / 306` 项（约 `97.4%`），提交 `07564aa3`。
>
> 追加快照（2026-10-05）：callable closure/thunk emission 结果消费批次完成后，当前为 `299 / 307` 项（约 `97.4%`），提交 `daa63236`。
>
> 追加快照（2026-10-05）：EH catch codegen 结果消费批次完成后，当前为 `300 / 308` 项（约 `97.4%`），提交 `ad304292`；EH codegen/ABI 回归 `901 passed / 50 subtests`。
>
> 追加快照（2026-10-05）：value codegen trap 结果消费批次完成后，当前为 `301 / 309` 项（约 `97.4%`），提交 `374a2314`。
>
> 追加快照（2026-10-05）：inline builtin codegen contract 批次完成后，当前为 `302 / 310` 项（约 `97.4%`），提交 `3c8fa2ff`；其关联优化门禁仍待最终全量快照复核。

> 追加快照（2026-10-05）：TypeFlow sequence setitem stop-prefix effect 已抽为显式 `_apply_protocol_setitem_stop_effects` 协作者，保留 `__setitem__`/`__getitem__` fallback、StopIteration 过滤、materialization site 与 env join；TypeFlow `2129 passed / 383 subtests`、compiler strict `613 modules / 0 findings`，提交 `405a6ef1`，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：TypeFlow sequence assignment 的 protocol set/get 写回循环已抽为 `_apply_protocol_setitem_effects`，保留 `__setitem__` 优先、`__getitem__` ref-return 回写、materialization site 与 ref/top 分支；目标 compileall、Ruff、BasedPyright 通过，协议 assignment 精准回归 `2 passed`，TypeFlow `2129 passed / 383 subtests`，提交 `8303c21a`，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：MIR list membership 已从 `MirLowerer` 继承链移为显式 `lower_list_membership(host, ...)`，旧 mixin 仅保留兼容入口；compiler strict `613 modules / 0 findings`，MIR membership 精准回归 `1 passed`，未改变 list scan IR，提交 `89596d62`。composition root 其余 lowering family 仍待迁移，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：MIR membership expression dispatch 已从 `MirLowerer` 继承链移为显式 `lower_membership_expr(host, ...)` 与 `lower_positive_membership_expr`，保留 not-in 反转和 array/list/tuple/dict-view/hash/sequence protocol 分派；compiler strict `613 modules / 0 findings`、feature ownership `0 findings`、MIR membership 精准回归 `1 passed`，提交 `26a32e62`，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：TypeFlow `ReferenceAssignment._check_index_assignable` 已将单一 receiver 类型的 slice/sequence/dict/set/tuple 判定抽为 `_check_index_assignable_for_type`，保留协议 fallback、错误类型与判定顺序；目标 compileall、Ruff、BasedPyright 通过，精准回归 `32 passed`，TypeFlow 全量 `2129 passed / 383 subtests`，提交 `2931d136`，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：TypeFlow aggregate builtin 的单 iterable `min/max` 分支已抽为 `_infer_single_iterable_min_max_call`，保留静态 entries、prefix/tail、key/default、orderability 和 empty iterable 错误边界；目标 compileall、Ruff、BasedPyright 通过，精准回归 `3 passed / 12 subtests`，TypeFlow 全量 `2129 passed / 383 subtests`，提交 `a758d6f4`，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：TypeFlow callable StopIteration 的 union method dispatch 已抽为 `_user_method_layers_may_raise_stop_iteration`，保留 builtin fallback、readonly/iterable consumption、static/receiver method、interface receiver、narrowing 与 StopIteration 短路；目标 compileall、Ruff、BasedPyright 通过，精准回归 `13 passed / 38 subtests`，TypeFlow 全量 `2129 passed / 383 subtests`，提交 `516b4668`，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：TypeFlow callable-id/lambda invoke specialization 已抽为 `_infer_callable_id_invoke`，保留 callable-id 排序、参数补全、capture env、storage fallback、keyword 拒绝、invalid 参数诊断与 mixed type-object join；目标 compileall/Ruff 通过，精准回归 `146 passed / 5 subtests`，TypeFlow 全量 `2129 passed / 383 subtests`，提交 `ee1ba92b`。该局部批次未关闭宽泛的 TypeFlow 大方法条目，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：TypeFlow condition refinement 已按短路条件、值后置判断、pattern 与 builtin-call 四个职责拆分，`_refine_condition` 降至 12 行，保留常量裁剪、and/or/not 环境 join 与所有 narrowing 顺序；目标 compileall、Ruff、BasedPyright `0/0/0`，精准回归 `217 passed / 11 subtests`，TypeFlow 全量 `2129 passed / 383 subtests`，提交 `79b912d8`。TypeFlow summary/builtin 总项仍未全部关闭，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：TypeFlow declared storage coercion 已按 fast-path、metadata value builder 与 fallback assignment 三个职责拆分，`_coerce_value_for_declared_storage` 降至 11 行；保留 empty-container、numeric/type-object/ilist/ref upcast、owned/ref、callable/generic-callable、uref 与 vref metadata/const 语义。目标 compileall、Ruff、BasedPyright `0/0/0`，精准回归 `335 passed / 232 subtests`，TypeFlow 全量 `2129 passed / 383 subtests`，提交 `c18fd274`。TypeFlow summary/builtin 总项仍未全部关闭，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：TypeFlow generic function specialization 已将 metadata substitution/builder 从 `_specialize_function_in_current_module` 抽为 `_build_specialized_function`，入口降至 28 行；保留 type-parameter binding/default bound、IR annotation、field/index/global write 与 return-field metadata substitution。目标 compileall、Ruff、BasedPyright `0/0/0`，精准回归 `150 passed / 225 subtests`，TypeFlow 全量 `2129 passed / 383 subtests`，提交 `c75ea0b2`。TypeFlow summary/builtin 总项仍未全部关闭，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：TypeFlow expected-expression 已将 unary/binop/variant/unsafe-cast 期望类型传播抽为 `_infer_expected_operator_or_cast`，主入口由 129 行降至 85 行，并修正 8 处窄 pyright ignore 的行级归属；保留 cref read、unary effect、typeof comparison、variant payload 与 cast target 顺序。目标 compileall、Ruff、BasedPyright `0/0/0`，精准回归 `44 passed / 23 subtests`，TypeFlow 全量 `2129 passed / 383 subtests`，提交 `41c7e055`。TypeFlow summary/builtin 总项仍未全部关闭，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：`tools/compiler_gate_combine.py` 已将 gate command reader/duplicate/schema aggregation 抽为 `_prepare_gate_aggregation`，并将 exception/Fibonacci mainline evidence verification 抽为 `_build_mainline_evidence`；`combine_gate_summary` 降至 102 行，保持 fail-closed completion JSON 与主线证据字段。目标 compileall、Ruff、BasedPyright `0/0/0`，combine 精准回归 `31 passed / 20 subtests`，提交 `94476b02`。tools gate fragments 仍需继续按 lifecycle 复核，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：`tools/compiler_gate_blockers.py` 已将剩余 track 的 evidence preparation 与单 track blocker materialization 分为 `_build_remaining_track_specs`、`_build_track_evidence`；公开 `build_remaining_track_evidence` 降至 23 行，保持 blocker status/label、missing-pattern 和 completion matrix 语义。目标 compileall、Ruff、BasedPyright `0/0/0`，与 combine gate 精准回归 `31 passed / 20 subtests`，提交 `35696061`。tools gate lifecycle 分层仍需继续复核，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：TypeFlow expression dispatch 已将 literal/pattern 与 access/name/type-literal 两组真实职责抽为 `_infer_literal_or_pattern_expression`、`_infer_access_expression`，唯一 `infer_expr` 分派入口降至 68 行；保持 unreachable、literal/pattern、new/access/ref、operator、call 分派顺序。目标 compileall、Ruff、BasedPyright `0/0/0`，精准回归 `1123 passed / 359 subtests`，TypeFlow 全量 `2129 passed / 383 subtests`，提交 `2841974e`。TypeFlow summary/builtin 总项仍未全部关闭，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：`tools/compiler_gate_primitive_support.py` 已将 6 个 primitive verify probe 的执行与 fail-closed fallback 抽为 `_run_primitive_probe`，保留 native/export、registry、MIR/O0/optimized/conversion/fallback 证据字段；`primitive_support_guard_summary` 降至 119 行。目标 compileall、Ruff、BasedPyright `0/0/0`，primitive gate 精准回归 `24 passed / 5 subtests`，提交 `2e62b912`。tools gate lifecycle 分层仍需继续复核，整体待办仍为 `302 / 310`。

> 追加快照（2026-10-05）：TypeFlow primitive builtin dispatcher 已将 `range` 参数校验/静态构造与 `len` 结果分派抽为 `_infer_range_or_len_call`，`_infer_call` 降至 77 行；保持所有其他 builtin 顺序、unknown external fallback 和错误边界。目标 compileall、Ruff、BasedPyright `0/0/0`，精准回归 `488 passed / 113 subtests`，TypeFlow 全量 `2129 passed / 383 subtests`，提交 `af3da4a7`。TypeFlow summary/builtin 总项仍未全部关闭，整体待办仍为 `302 / 310`。

> 收口修正（2026-10-05）：调用展开计数器已改为显式 host collaborator，移除一处 pyright suppression；TypeFlow 方法依赖测试已对齐解耦后的非空图契约。两项精准回归 `12 passed / 42 subtests`，但最终全量门禁仍未完成。

> MIR 批次进展（2026-10-05）：`MirLowerer` 已将四个已有 orchestrator 从兼容 mixin 继承链中提升为稳定协作者，root 仅保留显式 dispatch；MIR 全族 `281 passed / 247 subtests`，但 cleanup/EH/callable 等其余 lowering mixin 仍未完成全面迁移。

> MIR 参数批次进展（2026-10-05）：函数参数 ABI/局部槽已从 `MirLowerer` 继承链移入稳定 `FunctionParamLoweringOrchestrator`；目标检查与 `153 passed / 11 subtests` 通过，其他 lowering mixin 仍待分批迁移。

> 全仓规范批次进展（2026-10-05）：18 个公开 Protocol Docstring 与 1 处动态 `__dict__` 已清零，全仓 strict 从 `5,095` 降至 `5,076` findings；当前只剩 `4,787 line-too-long` 与 `289 unexplained-tool-ignore`，后续按工具 gate 与 TypeFlow family 分批处理。

> TypeFlow 规范批次进展（2026-10-05）：补齐 13 条窄 pyright 忽略的中文原因，TypeFlow 单元 `2388 passed / 587 subtests`；全仓 strict 当前 `5,068 findings`，其中 `unexplained-tool-ignore=276`，剩余 gate probe 与超长行继续单独分批。
>
> ownership 修正（2026-10-05）：overload metadata helper 已移至共享 `cyc/hir/overload_metadata.py`，feature ownership audit 恢复 `0 findings`，修正提交 `b807458a`。
>
> 门禁修正（2026-10-05）：恢复 `name_resolution_bindings.__all__` 后，compiler coding-standard 为 `609 modules / 0 findings`，依赖审计 `2291 edges / 0 SCC`，提交 `fabece51`。
>
> 全量门禁状态（2026-10-05）：尝试运行 `conda run -n cylang python -m pytest -q tests/unit`，单一进程超过 15 分钟无进度输出后停止；不计为通过。受影响模块的窄回归均已通过，最终 unit/integration/ABI/LLJIT 快照仍是明确未完成项。

> 审计日期：2026-10-03
> 状态：核心 `cyc/`、`typeflow/`、`tools/` 的 coding-standard 与主要行为门禁已收口；本轮继续完成 HIR 声明分派和 TypeFlow summary binding 职责拆分。composition root 完整迁移、特殊长函数、全仓 BasedPyright 0/0 与最终架构收口仍保留为明确待办
> 适用范围：`cyc/`、`typeflow/`、`tools/` 中的手写 Python。ANTLR、生成表和外部子模块不计入人工规范债务，按各自权威生成流程单独验证。

> 当前节奏：先处理可批量验证的 `typeflow/`、`tools/` 规范和 facade 边界，再处理高风险 composition root 与长函数；生成代码和 `lljit/` 子模块仍不在范围内。当前优先收口，复杂低收益项保留为明确 deferred。

> 2026-10-05 当前快照：按本文件当前实际勾选条目统计已完成 `296 / 304` 项（约 `97.4%`）；TypeFlow 与 tools 的既定窄门禁已收口，compiler coding-standard strict 当前为 `608 modules / 0 findings`。本轮完成 `callable_storage_verify_01` 与 `callable_storage_verify_03` 的显式 HIR/MIR/LLVM/state Protocol，callable-storage 精准门禁均为 `8 passed / 33 subtests`，并收口 build-backend、codegen、HIR semantic、MIR dispatch/exception 的低风险类型与 override contract，补齐 MIR cleanup/function parameter active-context 的显式可空边界、十个跨阶段 host `.pyi` 的 override contract、五个 MIR lowering fragment 的 override contract、MIR lifecycle/cleanup 的可空 guard 对齐、五个 HIR semantic fragment 的 nullable resolution guard、LLJIT/target/optimization/profile snapshot 的动态边界、TypeInferrer 类型别名、module binding、tuple、variant target/storage/boxing、operator、cref、exception、class-assignment、constructor feature analyzer 的 session ownership，以及 support/JIT/profile payload 边界。最近 analyzer contract lint 批次验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`，结构/feature 回归 `29 passed`，提交 `319b7711`；flow/name-resolution contract 已改为静态 Protocol，并由真实 composition root 显式保留 `ABC` 标记，HIR semantic 目录降至 `0 errors / 18 warnings`，目标文件与 root BasedPyright 0/0，结构回归 `37 passed / 44 subtests`，提交 `2b54d369`；随后清除 HIR semantic 目录剩余 18 条 warning，目录达到 `0 errors / 0 warnings / 0 notes`，提交 `4d37cffb`；MIR exception state contract 已显式声明 `_function_context`、`_current_block` 与 zero-cost EH region property，目标/root BasedPyright 0/0，MIR EH `143 passed`，异常依赖结构 `15 passed / 96 subtests`，提交 `477fd246`；exception-record/payload analysis contract 的 26 条 warning 已收口，目标 BasedPyright 0/0，异常分析/EH 回归 `168 passed / 36 subtests`，提交 `fa70424a`；tuple lowering host 的静态 override contract 已补齐，`tuple_contract.py` 目标 BasedPyright/Ruff/compileall 均通过，提交 `6b9a2da5`；MIR constructors/call-expression 的局部类型边界与 payload alias TYPE_CHECKING stub 已收口，目标 Ruff/compileall 通过，MIR 精准回归 `22 passed / 56 subtests`，提交 `641f1682`；module-load 的 overload metadata 准备已从完整 `NameResolver` 实例化中拆为纯 helper，消除抽象 resolver 静态错误，HIR 结构/metadata 回归 `17 passed / 31 subtests`，提交 `4535b8d0`；HIR exception-effect analyzer 补齐 resolver 与 branch summary 的明确类型边界，目标 BasedPyright/Ruff/compileall 通过，异常 effect 单测 `18 passed`，提交 `fd22e587`；feature ownership audit `0 findings`。三大 composition root 完整 feature analyzer/lowerer/collaborator 迁移、特殊长函数/大模块拆分、全仓 BasedPyright 0/0 和最终 PRE-013 ABI/LLJIT/native 门禁仍未完成。

本次统计明确排除：

- `cyc/grammar/antlr/`
- `cyc/grounding/primitive_types.py`（由 `generate_basictype_ops.py` 生成）
- `cyc/codegen/unicode_grapheme_data.py`（由 `tools/generate_unicode_grapheme_data.py` 生成）

后续若新增生成文件，必须同时登记到统一 generated-source manifest；不能只靠文件头注释或各审计器各自维护排除名单。

## 1. 目标与判定口径

本清单补充以下权威文档，不替代产品功能待办：

- [Python 编程规范](../python-coding-standard.md)
- [重构规范](../design/refactor-spec.md)
- [语法单元模块化计划](syntax-unit-modularization.md)
- [未实现需求清单](unimplemented-requirements.md)

“按照语法单元解耦”不解释为模块完全没有依赖，而是：

1. 同一语法单元的状态、判断、lowering 和 codegen 由一个明确职责闭包拥有。
2. 语法单元之间只依赖公开、窄小、强类型的 contract、metadata 或能力接口，不导入对方的具体实现。
3. HIR 完成名称绑定、类型推导和 overload 决策；MIR/codegen 只消费显式结果，不重新执行或临时改写 HIR 语义。
4. facade/composition root 只负责装配和分派，不再通过开放式 `self` 形成隐式服务定位器。
5. 有状态协作使用明确对象和所有权；无状态查询使用模块级私有纯函数。

## 2. 当前已满足的基线

以下项目已经通过，不应重复机械重构：

- [x] 编译器依赖审计：516 个手写模块、1,945 条边、0 个 SCC、0 条阶段反向依赖；生成源由统一 manifest 排除。
- [x] HIR/MIR/codegen 专项 Python 结构审计：516 个手写目标模块、0 findings。
- [x] 已迁移的公开职责 family 普遍具有 facade、contract、runtime-empty host、静态 `.pyi` 和结构测试。
- [x] 当前工作树可导入主要 HIR/MIR/codegen composition root。

注意：上述专项审计只覆盖 HIR/MIR/codegen 的既定规则，不等价于全仓 Ruff、BasedPyright 或语法单元依赖策略已经通过。

## 3. P0：人工 Review 前必须处理

### 2026-10-02 收口快照（覆盖历史采样）

- coding-standard strict：`947 modules / 0 findings`。
- BasedPyright：`typeflow/` `0 errors`、`tools/` `0 errors`；`cyc/` `705 files / 1,073 errors`，全部来自已登记生成 parser/registry 边界，手写 `cyc/` 误报残余为 0。warnings 仍有库存，不将其误报为 0/0。
- 依赖/ownership：`583 modules / 2,212 edges / 0 SCC / 0 forbidden stage edges`；feature ownership `0 findings`。
- 行为：MIR EH + exception integration `425 passed / 35 subtests`；本轮新增 callable-array catch-loop zero-cost EH 精准回归通过，修复提交 `56be2d40`。
- 明确暂不在本次收口中伪装完成：三个 composition root 的完整 session/collaborator 迁移、40 个大模块实际拆分、剩余特殊长函数、最终全量 compiler/ABI/LLJIT/native 验证；这些仍需人工 review 前的后续批次。

### 2026-10-03 当前验证刷新

- 全仓 coding-standard strict：`978 modules / 0 findings`；本轮新增 callable cleanup gate reader 后仍无规范发现。
- `compileall -q cyc typeflow tools`、Ruff、compiler dependency audit：`599 modules / 2,264 edges / 0 SCC / 0 forbidden stage edges`；feature ownership audit `0 findings`。
- TypeFlow 当前单元回归：`2129 passed / 383 subtests`；HIR declaration collaborator 精准回归：`173 passed / 8 subtests`。
- tools runtime optimization gate：`95 passed / 746 subtests`；callable cleanup reader 与公共 parameter orchestrator gate compatibility 已在完整 gate 中复核。
- 仍未宣称 PRE-013 完成：三大 composition root 完整 feature collaborator、特殊长函数/大模块实际拆分、全仓 BasedPyright warnings 与最终全量 compiler/ABI/LLJIT/native 复核仍在待办。

### 2026-10-02 最终行为与门禁验证刷新

- 全量 unit：`4557 passed / 2131 subtests`，仅 1 个既有 pytest collection warning。
- 全量 integration（正确 `cylang` PATH）：`1738 passed / 213 subtests`。
- LLJIT 子模块：`242 passed`；ABI/provider/native/LLJIT 窄门禁：`433 passed / 40 subtests`。
- `compileall -q cyc typeflow tools`、手写 Python Ruff、coding-standard strict（`947 modules / 0 findings`）、dependency audit 与 feature ownership audit 均通过。
- 仍不宣称最终 PRE-013 完成：全仓 BasedPyright 仍有 warnings，三大 composition root 的完整 session/collaborator 迁移、特殊长函数/大模块实际拆分和部分 tools 深层类型边界仍未完成；生成代码与 `lljit/` 子模块不计入人工重构债务。

### 2026-10-02 PRE-004 MIR function-context owner closure

- `MirFunctionContextState` 现在统一拥有 `current_block` 与函数变量表；`MirLowerer` 仅通过受控 property 暴露 fragment contract，避免 composition root 与各 mixin 同时声明可变字段。
- 相关 `.pyi`/Protocol 与 MIR fragment 已统一为 property + setter，未引入 runtime host 继承或宽泛 `self` 服务定位；新增结构测试锁定 owner 关系。
- `basedpyright cyc/mir`：`0 errors`；Ruff/compileall 通过；MIR EH、capability、scope semantics：`385 passed`。完整 `MirLowerer` session/collaborator 拆分仍未完成，后续继续处理其余状态族。

### 2026-10-02 PRE-004 TypeInferrer override contract tail

- `TypeInferrer` 的 5 个真实宿主覆盖点补齐 `@override`，目标文件 BasedPyright 达到 `0 errors / 0 warnings`；HIR contract 结构测试 `9 passed / 34 subtests`。
- 该批次只收口静态 contract 证据，完整 semantic session/analyzer collaborator 迁移仍保留为未完成项。

### PRE-001：先批量清理可机械修复的 Python 规范问题

- [x] `cyc/` 已完成三组低风险规范批次：公开 HIR 边界、collections/typing/`__all__`、普通 import 与外部 capability 边界。
- [x] 已按目录完成 import-only 机械批次：`cyc/`、`typeflow/`、`tools/`；每批均只调整导入顺序/格式，不改变运行时逻辑。
- [x] 继续按目录运行其余 Ruff safe fixes；每批只处理未使用 import、过期 typing 写法、冗余 noqa 等机械项。
- [x] 每批复核 diff，撤回会改变公共转口或运行时注册顺序的自动修复。
- [x] 不把结构重构、行为修改和全文件格式化混进机械修复提交。
- [x] HIR flow/name-resolution runtime-empty contract 明确改为 `Protocol`，真实 `TypeInferrer`/`NameResolver` 显式保留 `ABC`，消除 contract 参数 warning 且不改变运行时 MRO；目标 compileall、Ruff、compiler strict `608 modules / 0 findings`、目标 BasedPyright 0/0，HIR 结构回归 `37 passed / 44 subtests`，feature ownership `0 findings`，提交 `2b54d369`。
- [x] HIR semantic 目录剩余 18 条 warning 已批量收口：补齐 constructor/call/exception override、显式字符串拼接、异常许可状态的 host setter、未消费 binding 返回值与冗余类型分支；目录 BasedPyright `0 errors / 0 warnings / 0 notes`，compiler strict/Ruff/compileall、结构回归 `37 passed / 44 subtests`、feature ownership `0 findings`，提交 `4d37cffb`。
- [x] MIR exception lowering state 的 session-backed `_function_context`、`_current_block` 与 zero-cost EH region stack 已在 mixin 内声明窄 property contract，保持 root property 和独立 EH probe 初始化路径；目标/root BasedPyright 0/0、Ruff、compileall，MIR EH `143 passed`，异常依赖结构 `15 passed / 96 subtests`，提交 `477fd246`。
- [x] MIR exception-record/payload analysis 的 TYPE_CHECKING contract stub 已显式消费参数并删除重复类内导入，保持公开参数名和运行时递归分析不变；三个文件 BasedPyright `0 errors / 0 warnings / 0 notes`，异常分析/EH `168 passed / 36 subtests`，compiler strict 与 feature ownership 均通过，提交 `fa70424a`。
- [x] HIR expression-form、expression-inference、statement-inference 的 Host Protocol 与 `TypeInferrer` 命名 adapter 已补齐中文
  公共 Docstring；compiler coding-standard strict 由 `628 modules / 197 findings` 恢复为 `628 modules / 0 findings`，全仓 strict
  为 `1023 modules / 0 findings`，目标
  compileall、Ruff、BasedPyright `0/0/0`，结构回归 `15 passed / 16 subtests`，不改变 HIR 行为或 ABI。

审计快照：

- 初始全仓手写目标共有 2,190 条 Ruff findings，分布在 290 个文件；截至
  2026-08-14，排除生成目录后的最新重新采样为 0 条 Ruff findings；此前 322 条 TypeFlow
  facade/capability F401 已按 owner 批次迁移。生成文件的 Ruff 不计入手写债务。
- 初始基线中 964 条有 safe fix，91 条只有 unsafe fix，1,135 条需要人工判断。
- `cyc/`、`typeflow/`、`tools/` 的手写 `I001`、F401、F821、BLE001、PLC0414
  均已清零；剩余规范工作转为 BasedPyright、Docstring、`__all__` 和动态访问审计。
- 当前门禁类别 `F401/F821/I001/BLE001/PLC0414` 均为 0；2026-08-15 重新运行 compiler
  strict coding-standard gate：516 个手写 HIR/MIR/codegen 模块、0 findings。该结果只证明
  当前 compiler 规范库存，不替代 BasedPyright、feature ownership 或全仓 gate。

验收：

- `ruff check cyc typeflow tools --exclude cyc/grammar/antlr` 为 0。
- 所有自动修复均按目录小批提交，并通过对应 import/窄测试。

当前批次证据：`python -m compileall -q cyc`、compiler strict coding-standard gate、修改范围
Ruff 和异常 ABI residual 精准测试均通过。2026-09-27 恢复全仓范围后，手写目录为 863 个模块、
coding-standard findings 从 5,590 降至 4,788；Ruff（排除生成源）仍为 0。该全仓库存仍需继续分批收口。

2026-09-28 最新全量采样为 873 个模块、1,004 条 coding-standard findings；其中动态 setattr 已清零，
剩余库存主要是长行、动态属性兼容、gate 外部私有状态、宽异常和生成代码排除项。上面的历史快照保留
作为迁移轨迹，不作为当前状态判断。

2026-09-29 当前手写 Python 规范快照已收口为 `876 modules / 0 findings`：tools gate 长行 53 条已批量分行，
`cyc.profile_snapshots`、`cyc.profiler` 与 `cyc.tools.highlight` 的显式 `typing.Any` 边界已改为 `object`。
随后通过 `--scope all --strict` 复核仍为 `876 modules / 0 findings`；该结果只证明 Python coding-standard 门禁已绿，
不等价于 BasedPyright 全仓、composition-root session 或最终 PRE-013 门禁完成。

### PRE-002：补齐全仓静态类型基线

- [x] 先把 Ruff 的 F821/F401 清理完，再重建 BasedPyright 基线，避免重复处理级联错误；排除登记的 ANTLR
  生成目录后当前 F821/F401 为 0，并已记录最新 BasedPyright 全仓快照。
- [x] `typeflow/` 已建立明确的 engine/context/summary 类型边界，fixture payload、fragment collaborators 与 summary contracts 不再依赖未声明的 fragment globals；全量 `basedpyright typeflow` 为 `0 errors / 0 warnings / 0 notes`。
- [x] `tools/` 把动态 `exec` 上下文、gate payload 和 reader 结果建模为 TypedDict/dataclass/Protocol；不得用宽泛 `Any` 或全文件 suppression 消音。当前全量 BasedPyright 为 `128 modules / 0 errors / 0 warnings / 0 notes`。
- [x] `tools/compiler_gate_steps/external_lifecycle_workspace_01.py` 已以局部 Protocol 声明临时目录、可执行回调、源码 payload、返回码、checks 与错误列表；BasedPyright 从 170 条 `reportAny` warning 收口为 `0 errors / 0 warnings / 0 notes`，不改变 gate fixture 或 fail-closed 语义。
- [x] `tools/compiler_gate_schema/callable_storage_abi.py` 的 checks、representative shapes、violation/error 数组已完成显式类型收窄；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_schema/destructor_policy.py` 的 checks、IR object 与 errors 动态 payload 已完成显式类型收窄；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_schema/fibonacci.py` 的 timing、ratio、IR guard 与 native guard payload 已完成显式类型收窄；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_schema/primitive_support.py` 的 registry、lookup、MIR/O0、residual、conversion 与 fallback payload 已完成显式类型收窄；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_schema/exception_abi.py` 的 legacy inventory、boundary policy、payload escape 与 Cy-source totals payload 已完成显式类型收窄；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/exception_abi_cy_audit.py` 与 `tools/compiler_runtime_optimization_gate.py` 的审计输出、动态 gate step contract 与兼容 seam 已完成显式类型收窄；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/typeflow_report_embedded.py` 的 AST visitor override、类状态字段和文件写入边界已完成显式类型收窄；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/cy_lljit_audit_cli.py` 的 argparse、JSON 写入与诊断输出边界已完成显式返回值处理；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_cli.py` 的 argparse Namespace、延迟 gate facade 与 JSON/诊断输出边界已完成显式类型建模；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_primitive_support.py` 的 LLJIT runtime capability、探针 summary 与生成器返回值边界已完成显式类型建模；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/external_lifecycle_prepare_01.py` 与 `tools/exception_abi_audit_summary.py` 的 root/source、summary mapping 与格式化列表边界已完成显式类型收窄；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/json_contracts.py`、`tools/codegen_ir_helpers.py`、`tools/cy_lljit_migration_inventory.py` 的低风险工具类型边界已完成收口；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/cy_lljit_producer_plan.py`、`cy_lljit_status_blockers.py`、`typeflow_report_core.py`、`compiler_gate_primitives.py`、`cy_lljit_status.py` 的低 warning 类型边界已完成收口；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/callable_storage_prepare_04.py` 已为 gate state 建立局部 Protocol，明确源码 reader、递归 callable-storage evidence 与跨阶段布尔/列表映射字段；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/callable_storage_prepare_07.py` 与 `callable_storage_workspace_09.py` 已为执行回调、临时目录、错误列表和 IR evidence 映射建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/callable_storage_workspace_01.py` 已为 type-object callable probe 的临时路径、回调和七组 IR evidence 映射建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `callable_storage_workspace_02.py`、`03.py`、`04.py`、`06.py`、`07.py`、`08.py` 已为各 callable/vref/variant probe 的回调、临时目录、错误列表和 IR evidence 映射建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/callable_storage_workspace_05.py` 已为 vref callable/tuple/array probe 的回调、临时目录、错误列表和七组 IR evidence 映射建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compare_fibonacci_perf.py` 已为 argparse Namespace、benchmark summary、subprocess 返回值和文件写入边界补齐显式类型；BasedPyright 达到 0 errors / 0 warnings，相关 30 tests / 3 subtests 通过。
- [x] `tools/compiler_gate_steps/callable_storage_prepare_03.py` 已为源码 reader、vref/variant/type-object 检查证据和 clean-context scanner 建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/callable_storage_prepare_06.py` 已为 callable/vref/variant probe 回调、JIT 执行边界和完整 IR evidence 映射建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/destructor_policy_workspace_08.py` 已为临时源文件、cleanup/active-unwind IR 片段和 fail-closed 检查映射建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/destructor_policy_workspace_04.py` 已为本地构造器/嵌套 helper/字段 alias 探针的源文件路径、IR checks 和错误传播建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/callable_storage_verify_11.py` 已为 recursive callable-storage ABI evidence、边界结果和稳定 hash 检查建立显式类型别名与 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/external_lifecycle_prepare_08.py` 已为生命周期源码、编译回调、IR reader 和 fail-closed evidence helper 建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/destructor_policy_workspace_03.py` 已为 self/ref/cref/field/local-constructor destructor 探针的源文件路径、IR checks 和错误传播建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/destructor_policy_workspace_05.py` 与 `workspace_06.py` 已为字段 alias、constructor、receiver shadowing 和 nested-helper 探针的路径、IR checks 与错误传播建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/destructor_policy_workspace_07.py` 已为 hidden helper/try-finally/manual-del/staticmethod/self-field boundary 探针建立路径与 fail-closed checks Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/destructor_policy_workspace_01.py` 已为直接 raise、user exception、helper/staticmethod 和 nested destructor source probe 建立路径、IR checks 与错误传播 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/destructor_policy_workspace_02.py` 已为 self/ref/cref/branch-local/nested destructor probe 的源文件路径、IR checks 和错误传播建立局部 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/destructor_policy_finish.py` 已为 destructor policy 汇总阶段的 checks、错误列表和全部 IR evidence 映射建立显式 Protocol；BasedPyright 达到 0 errors / 0 warnings。
- [x] `tools/compiler_gate_steps/callable_storage_verify_08.py` 已为 union extraction、cleanup、lifecycle 与 MIR matcher 建立显式 codegen/state contract；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与 callable-storage 精准回归 `1 passed / 94 deselected / 29 subtests`。
- [x] `tools/compiler_gate_steps/callable_storage_verify_09.py` 已为 callable-storage summary/evidence checks 建立显式 state Protocol，收窄 35 个递归 ABI、生命周期、source guard 与 raw-check 映射；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与 callable-storage 精准回归 `1 passed / 94 deselected / 29 subtests`。
- [x] `tools/compiler_gate_steps/callable_storage_verify_06.py` 已为 direct call、invoke、vref、type-object 与 object-lifecycle probe 建立显式 LLVM/codegen/state Protocol，并将 private capability seam 限定为行级 gate probe 忽略；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与 callable-storage gate 精准回归 `8 passed / 33 subtests`。
- [x] `tools/compiler_gate_steps/callable_storage_verify_04.py` 已为 dict iterator、函数签名、数组返回/复制/清理 probe 建立显式 HIR/MIR/LLVM/codegen/state Protocol，并将真实 private capability seam 限定为行级 gate probe 忽略；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与 callable-storage gate 精准回归 `8 passed / 33 subtests`，`tools` 全量 warning 降至 `1,925`。
- [x] `tools/compiler_gate_steps/callable_storage_verify_05.py` 已为 vref extraction、raw memory、global/class field、closure capture 与 retain probe 建立显式 HIR/MIR/LLVM/codegen/state Protocol，并将真实 private capability seam 限定为行级 gate probe 忽略；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与 callable-storage gate 精准回归 `8 passed / 33 subtests`，`tools` 全量 warning 降至 `1,467`。
- [x] `tools/compiler_gate_steps/callable_storage_verify_07.py` 已为 array initializer、variant construction、selected-member 与 source/target store fallback probe 建立显式 HIR/MIR/LLVM/codegen/state Protocol，并将真实 private capability seam 限定为行级 gate probe 忽略；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与 callable-storage gate 精准回归 `8 passed / 33 subtests`，`tools` 全量 warning 降至 `1,016`。
- [x] `tools/compiler_gate_steps/callable_storage_verify_02.py` 已为 array lifecycle、iterator/read/membership、constructor assignment probe 建立显式 HIR/MIR/lowering/codegen/state Protocol，并将 MIR instruction payload 读取收窄为明确 helper；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与 callable-storage gate 精准回归 `8 passed / 33 subtests`，`tools` 全量 warning 降至 `662`。
- [x] `tools/compiler_gate_steps/callable_storage_verify_03.py` 已为 array cleanup、type-object constructor/static return、vref wrapper、callable thunk 与 union signature probe 建立显式 HIR/MIR/LLVM/state Protocol；BasedPyright、Ruff、compileall 通过，callable-storage gate 精准回归 `8 passed / 33 subtests`，提交 `e63410db`。
- [x] `tools/compiler_gate_steps/callable_storage_verify_01.py` 已为 recursive literal、projected metadata、iterator cleanup、container layout 与 recording codegen probe 建立显式 HIR/MIR/LLVM/state Protocol；BasedPyright、Ruff、compileall 通过，callable-storage gate 精准回归 `8 passed / 33 subtests`，提交 `f9ba5381`；随后 `tools` 全量 BasedPyright 收口为 `128 modules / 0 errors / 0 warnings / 0 notes`。
- [x] `cyc/build_backend.py` 与 `cyc/build_backend_helpers.py` 已将 LLJIT linker capability、artifact provider、link return values 与诊断 payload 收窄为显式 contract；BasedPyright、Ruff、compileall 为 0，build backend 单测 `36 passed`，提交 `c294673b`。
- [x] 低风险 codegen 边界批次已收口 closure environment、Unicode operation、container dispatch、class layout 与 memory retain/copy；目标模块 BasedPyright、Ruff、compileall 为 0，结构回归 `19 passed / 41 subtests`，提交 `d8210567`。
- [x] HIR semantic 与 MIR dispatch/exception 小批次已补齐属性 contract、override、type-object/variant dispatch 和 exception identity 边界；目标模块 BasedPyright、Ruff、compileall 为 0，HIR 精准回归 `14 passed`、MIR 依赖回归 `32 passed / 74 subtests`，提交 `6c617112`、`630ebc43`。
- [x] `tools/compiler_gate_steps/callable_storage_verify_10.py` 已为 continuation checks 建立显式 state Protocol，收窄递归 child accessor、MIR/codegen metadata、type-object/vref/variant IR evidence 与 capture ABI 映射；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与 callable-storage 精准回归 `1 passed / 94 deselected / 29 subtests`。
- [x] `tools/typeflow_report_summary.py` 已为 JSON report 的计数、嵌套 enforcement/validation 映射补齐显式 `cast` 与整数读取边界，并移除未使用旧文本 helper；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与 TypeFlow summary 精准回归 `14 passed / 154 deselected`。
- [x] `typeflow/summary_effect_orchestration.py` 已补齐 contained/return field-write callback 的明确跨职责边界；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 通过。
- [x] TypeFlow summary 低风险边界批次已收口 `summary_nested_writes.py`、`summary_analysis.py`、`differential.py`、`summary_effect_binding_phase.py` 与 `summary_const_mapping.py`；五个模块均达到 BasedPyright 0 errors / 0 warnings，Ruff/compileall 与相关测试 `624 passed / 86 subtests` 通过。
- [x] `typeflow/reporting_type_relation.py`、`typeflow/adapters/cy_hir_adapter_part_03.py` 与 `cy_hir_adapter_part_10.py` 已补齐类字段类型和真实 override 标注；三个模块均达到 BasedPyright 0 errors / 0 warnings，Ruff/compileall 与 adapter 精准回归 `37 passed`。
- [x] `typeflow/engine_summary_writes.py` 已收窄 summary write/delete 的 protected host contract、field-path tuple 与未使用 key 边界；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与相关 TypeFlow 测试 `208 passed / 54 subtests`。
- [x] `typeflow/engine_stop_iteration_detection.py` 已明确 StopIteration 扫描器跨 host contract 的 protected callback 边界；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与相关测试 `132 passed / 5 subtests`。
- [x] `typeflow/engine_summary_effects.py` 已明确 summary effect/index/field 写入的 protected host callback 边界；BasedPyright 达到 0 errors / 0 warnings，Ruff/compileall 与相关测试 `291 passed / 10 subtests`。
- [x] `typeflow/fixture_runner.py` 已收窄 fixture JSON mapping 的 `dict[str, object]` 边界并移除未使用 helper；BasedPyright、Ruff、compileall 通过，fixture 回归 `14 passed / 204 subtests`。
- [x] `typeflow/fixture_state.py` 已将 fixture 常量 tuple 分支收窄为 `tuple[object, ...]`，消除未知元素类型传播；BasedPyright、Ruff、compileall 通过，fixture 回归 `14 passed / 204 subtests`。
- [x] `typeflow/engine_call_kwargs.py` 已收窄 builtin keyword host contract，并显式化 5 处错误文案拼接；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_builtin_method_effects.py` 已将 builtin mutation/effect 的受保护协作者绑定为显式局部 contract；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/incremental_session.py` 已收窄增量摘要 replay 的 engine collaborator、AST literal 和无返回值调用边界；BasedPyright、Ruff、compileall 通过，增量回归 `21 passed`。
- [x] `typeflow/summary_index_writes.py` 已将 summary index collaborator 的 pyright 忽略收敛到同一行受控 contract；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/adapters/cy_hir_adapter_part_01.py` 已补齐 HIR adapter contract 的 8 个 `@override` 并收窄 module body list 元素；BasedPyright、Ruff、compileall 通过，HIR adapter 回归 `168 passed`。
- [x] `typeflow/adapters/cy_hir_adapter_part_08.py` 已补齐表达式、类型、赋值和控制流适配 contract 的 16 个 `@override`；BasedPyright、Ruff、compileall 通过，HIR adapter 回归 `168 passed`。
- [x] `typeflow/adapters/cy_hir_adapter_part_02.py` 已补齐函数/class contract 的 8 个 `@override`，并显式类型化字段/方法收集容器；BasedPyright、Ruff、compileall 通过，HIR adapter 回归 `168 passed`。
- [x] `typeflow/adapters/cy_hir_adapter_part_09.py` 已补齐调用、别名 scope、类型解析等 adapter contract 的 20 个 `@override`，并明确 scope pop 返回值；BasedPyright、Ruff、compileall 通过，HIR adapter 回归 `168 passed`。
- [x] `typeflow/engine_expected_patterns.py` 已将 pattern/annotation/type-object/vref 协作者收敛为显式局部 host contract；BasedPyright、Ruff、compileall 通过，pattern 精准回归 `78 passed / 11 subtests`。
- [x] `typeflow/summary_lvalue_mapping.py` 已将递归 lvalue owner/index tuple 收窄为显式 object tuple，并明确 hash/pop 返回值；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/summary_field_index_writes.py` 已将 definite/maybe field-index 写入的 host collaborators 显式绑定；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/summary_index_field_writes.py` 已将 definite/maybe index-field 写入的 restore/materialize/index-fact/path collaborators 显式绑定；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/builtin_sequence_method_phase.py` 已将 copy/string/list mutation 的 host collaborators 显式绑定并清理 3 处隐式拼接；BasedPyright、Ruff、compileall 通过，sequence 精准回归 `414 passed / 47 subtests`。
- [x] `typeflow/engine_callable_and_index.py` 已将 cref、callable generic、type substitution、slice/index 的 host collaborators 显式绑定；BasedPyright、Ruff、compileall 通过，callable/index 精准回归 `457 passed / 229 subtests`。
- [x] `typeflow/engine_summary_values.py` 已将 static container/index、field path、summary param-ref/return/const 的 host collaborators 显式绑定；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_type_object_method_values.py` 已将 type-object dispatch、method lookup/specialization 和 static-summary collaborators 显式绑定并清理错误文案拼接；BasedPyright、Ruff、compileall 通过，type-object 精准回归 `81 passed`。
- [x] `typeflow/external_summary_materialization.py` 已将外部声明的 return/param-write/field/global metadata converters 显式绑定；BasedPyright、Ruff、compileall 通过，external summary 精准回归 `54 passed`。
- [x] `typeflow/adapters/cy_hir_adapter_part_07.py` 已收窄 return/global metadata 容器并绑定语句、match、alias-scope collaborators；BasedPyright、Ruff、compileall 通过，HIR adapter 回归 `168 passed`。
- [x] `typeflow/engine_sequence_mutation.py` 已将静态切片、搜索、排序和容器事实替换的跨职责 host collaborators 显式绑定，修复不必要类型判断与未消费返回值；BasedPyright、Ruff、compileall 通过，序列/切片/搜索精准回归 `242 passed / 26 subtests`。
- [x] `typeflow/builtin_method_custom_effects.py` 已将 method dispatch、call completion、specialization、summary solve/apply 和 stop-iteration 协作者收敛为显式局部 host contract，并明确消费 summary solver 返回值；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_call_completion.py` 已将 variadic/default/dynamic-kwargs completion、tuple/dict materialization、ownership metadata 和 annotation narrowing 协作者显式绑定，并清理隐式字符串拼接；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_conditional_boolops.py` 已将 conditional/short-circuit refinement、statement inference 和 dynamic `**kwargs` 协作者显式绑定，并为 dict literal tuple 建立 `object` 边界；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_method_expected_types.py` 已将容器元素、dict source、call layout、method dispatch 和 expected annotation 协作者显式绑定；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_static_membership_effects.py` 已将 lazy-iterator batch、membership consumption、static truth、prefix replacement 和 ownership 协作者显式绑定；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_container_helpers.py` 已将 dict update、iterable/static pair、ownership、lambda/callable compatibility、generic binding 和 declared-storage coercion 协作者显式绑定；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_invoke.py` 已将 invoke 参数推导、kwargs unpack、type-object/callable dispatch、lambda storage、expected annotations 和 generic substitution 协作者显式绑定；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_callable_literals.py` 已将 lambda/local-function site registry、capture analysis、callable expected annotations、ownership 和 callable storage 协作者显式绑定；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_lazy_iterator_consumption.py` 已将 lazy-iterator batch/source/callback、membership、builtin iterable consumption 和 stop-iteration 协作者显式绑定；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_value_coercion.py` 已将 annotation/type assignability、type-object witness、callable storage、numeric primitive 和 ref/container coercion 协作者显式绑定；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_iterable_builtins.py` 已将 iterable source、expected container/callable annotations、keyword aliases、bool reduction 和 call-layout 协作者显式绑定；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`。
- [x] `typeflow/engine_field_values.py` 已将 field/module namespace、contained-field、storage lookup 和 method-call 协作者显式绑定；目标 BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `fbd13bf8`。
- [x] `typeflow/engine_builtin_method_facts.py` 已将 list/set/dict 静态事实更新、prefix/ownership 和 container replacement 协作者显式绑定；目标 BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `859ac683`。
- [x] `typeflow/engine_stop_iteration_carriers.py` 已将 carrier/condition/assignment、len/next 和 summary-effect 协作者显式绑定；目标 BasedPyright、Ruff、compileall 通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交 `f69e1220`。
- [x] `typeflow/engine_reference_values.py` 已将 ref/vref/deref、lvalue/addressability 和 field/index value 协作者显式绑定；目标 BasedPyright、Ruff、compileall 通过，ref/vref/deref 精准回归 `421 passed / 10 subtests`，提交 `f338b85a`。
- [x] `typeflow/engine_type_assignability.py` 已将 class/interface identity、callable variance、generic binding 和 target expansion 协作者显式绑定；目标 BasedPyright、Ruff、compileall 通过，assignability/callable 精准回归 `163 passed / 229 subtests`，提交 `a584ec1e`。
- [x] `typeflow/engine_reference_assignment.py` 已将 index/slice、sequence protocol、ref storage 与 field/index lvalue orchestration 协作者显式绑定，并收窄递归 owner tuple；目标 BasedPyright、Ruff、compileall 通过，ref/lvalue 精准回归 `71 passed`，提交 `c05b1e17`。
- [x] `typeflow/engine_class_interface_relations.py` 已将 class/interface MRO、associated type、soft-interface 与 signature validation 协作者显式绑定；目标 BasedPyright、Ruff、compileall 通过，完整 TypeFlow 回归 `2129 passed / 383 subtests`，提交 `a32ab5e3`。
- [x] `typeflow/engine_field_assignment.py` 已将字段/索引 storage 校验、静态容器事实和 sequence mutation 协作者显式绑定，并补齐 tuple 常量类型边界；目标 BasedPyright、Ruff、compileall 通过，字段/索引精准回归 `46 passed`，提交 `94c41876`。
- [x] `typeflow/engine_iterable_calls.py` 已将 iterable-to-list、next、bool reduction、sum 与 marker 解析协作者显式绑定，并收窄动态 tuple 常量边界；目标 BasedPyright、Ruff、compileall 通过，iterable/next/sorted/zip/sum/print 精准回归 `413 passed / 94 subtests`，提交 `32ed288b`。
- [x] `typeflow/engine_expected_expression.py` 已将 expected-expression 分派、collection literal、generic field inference 和 constructor receiver 协作者显式绑定，并消除局部变量遮蔽；目标 BasedPyright、Ruff、compileall 通过，expected/conditional/generic-field/constructor 精准回归 `162 passed / 49 subtests`，提交 `7b79f0fc`。
- [x] `typeflow/engine_interface_validation.py` 已将 interface constraint、associated-type binding、method signature/effect validation 协作者显式绑定，并清理错误文案拼接；目标 BasedPyright、Ruff、compileall 通过，interface/associated-type 精准回归 `49 passed`，提交 `683d4e5f`。
- [x] `typeflow/fixture_effects.py` 已将 fixture field/index write mapping 收窄为显式 `dict[str, object]` 与 `Iterable[object]` 边界；目标 BasedPyright、Ruff、compileall 通过，fixture/effect 精准回归 `236 passed / 10 subtests`，提交 `b1b175d4`。
- [x] `typeflow/engine_callable_values.py` 已将 callable invoke、type-object effects、summary materialization 与 callable storage 协作者显式绑定，并清理诊断文案拼接；目标 BasedPyright、Ruff、compileall 通过，callable/type-object/invoke 精准回归 `236 passed / 229 subtests`，提交 `75396a0d`。
- [x] `typeflow/engine_string_methods.py` 已将字符串方法分派、静态结果、容器 site、索引/布尔校验与 iterable/assignability 协作者显式绑定，并收窄动态字符串方法调用；目标 BasedPyright、Ruff、compileall 通过，字符串精准回归 `113 passed / 5 subtests`，提交 `d8e61879`。
- [x] `typeflow/engine_static_membership.py` 已补齐 tuple/list/set、dict-view 与 iterator membership 的 Protocol 自递归契约，消除 TypeFlow 全量的 3 个真实 BasedPyright errors；目标 Ruff、compileall 与 membership 精准回归 `107 passed`，提交 `51f499ff`。
- [x] `typeflow/engine_static_membership.py` 进一步将 static tuple/dict/iterator membership 的跨职责调用收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；membership 精准回归保持 `107 passed`，提交 `612fc328`。
- [x] `typeflow/engine_static_container_facts.py` 已将静态 iterable、dict-view、range 和 sequence-length 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；静态 membership/range/iterable 精准回归 `22 passed`，提交 `c778b68f`。
- [x] `typeflow/engine_map_filter.py` 已将 map/filter lazy iterator、静态 entries、callback、child-facts 和 effect 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；map/filter/lazy-iterator 精准回归 `127 passed / 9 subtests`，提交 `074d7d6e`。
- [x] `typeflow/engine_operators.py` 已将 operator dispatch、identity/reference、list/tuple concat、ownership effect 和 static metadata 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；identity/binop/concat/membership 精准回归 `85 passed`，提交 `ba86e4bd`。
- [x] `typeflow/engine_dict_index_values.py` 已将 index/slice、sequence/ref、dict key/value、dynamic remove marker 与 popitem 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；index/dict/slice 精准回归 `409 passed / 41 subtests`，提交 `b26874a8`。
- [x] `typeflow/engine_lazy_iterator_callbacks.py` 已将 lazy iterator batch/source/callback、StopIteration detection、constructor/function dispatch 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；lazy-iterator/map/filter/StopIteration 精准回归 `240 passed / 14 subtests`，提交 `f96e6536`。
- [x] `typeflow/engine_builtin_calls.py` 已将 primitive/type/print/dict/container constructor expected-type 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；builtin/constructor/expected 精准回归 `311 passed / 149 subtests`，提交 `8ba13c4a`。
- [x] `typeflow/engine_call_effects.py` 已将 call effect、参数消费/逃逸、user-call candidate 与 generic variant 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；call/effect/generic 精准回归 `595 passed / 242 subtests`，提交 `d5093f83`。
- [x] `typeflow/engine_iterable_consumption_effects.py` 已将 iterable consumption、sequence/iterator effect、bool reduction 与 StopIteration 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；iterable/StopIteration/bool/sort/min/max 精准回归 `304 passed / 49 subtests`，提交 `6a78fcf3`。
- [x] `typeflow/engine_iterator_and_unpack.py` 已将 iterator cursor、star/kwstar 展开、静态 next 和 lazy-effect 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；iterator/unpack/kwarg/star/next 精准回归 `186 passed / 29 subtests`，提交 `7cf3e09e`。
- [x] `typeflow/engine_sequence_assignment.py` 已将 sequence get/setitem、mapped summary 写回和 lvalue 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；sequence/assignment/lvalue/setitem 精准回归 `168 passed`，提交 `b083783b`。
- [x] `typeflow/engine_aggregate_builtins.py` 已将 filter/abs/round/min-max、静态 iterable 和 callable effect 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；aggregate/filter/round/min/max/abs 精准回归 `117 passed / 26 subtests`，提交 `5008deab`。
- [x] `typeflow/summary_delete_effects.py` 已将 definite/maybe field/index delete 的 lookup、fact update 和 ownership 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；summary/delete 精准回归 `175 passed / 54 subtests`，提交 `fec4aa89`。
- [x] `typeflow/engine_named_call_effects.py` 已将 named/external/type-object call effects、summary materialization 和 method dispatch 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；named/type-object/call-effect 精准回归 `108 passed / 19 subtests`，提交 `a3d5cc60`。
- [x] `typeflow/engine_expected_predicates.py` 已将 expected predicate、binop、isinstance/type-is/typeof 和 pattern-match 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；expected/predicate/pattern/typeof 精准回归 `129 passed / 47 subtests`，提交 `d86a4924`。
- [x] `typeflow/engine_assignment_and_expected.py` 已将 unary/binop expected、assignment/tuple/lvalue、move、field/index write 协作者收敛为显式局部 collaborators，并收窄 tuple runtime constants；目标 BasedPyright、Ruff、compileall 通过，assignment/tuple/move/field 精准回归 `138 passed`，提交 `0f0a4fa6`。
- [x] `typeflow/engine_statement_transfer.py` 已将异常边、声明、调用和 return transfer 协作者收敛为显式局部 collaborators；目标 BasedPyright、Ruff、compileall 通过，statement/exception/declare/return 精准回归 `470 passed / 247 subtests`，提交 `66cbecf2`。
- [x] `typeflow/engine_container_constructors.py` 已将 tuple/list/set/dict constructor、静态 iterable、动态长度和 ownership 协作者收敛为显式局部 collaborators；目标 BasedPyright、Ruff、compileall 通过，container/constructor 精准回归 `199 passed / 25 subtests`，提交 `f72cabfb`。
- [x] `typeflow/engine_builtin_call_effects.py` 已将 builtin、sorted/min-max、iterable consumption、print 和 user-call effect 协作者收敛为显式局部 collaborators；目标 BasedPyright、Ruff、compileall 通过，builtin/call/iterable/StopIteration 精准回归 `262 passed / 45 subtests`，提交 `077ed0e6`。
- [x] `typeflow/engine_allocation_calls.py` 已将 alloc/dealloc/slice、iterator protocol、named builtin call 和 keyword normalization 协作者收敛为显式局部 collaborators，并修正静态常量分支和诊断拼接；目标 BasedPyright、Ruff、compileall 通过，alloc/slice/iterator/named-call 精准回归 `278 passed / 42 subtests`，提交 `7d0312fd`。
- [x] `typeflow/engine_method_surface.py` 已将 receiver surface、interface/class attribute、method summary 与 dispatch 协作者收敛为显式局部 collaborators；目标 BasedPyright、Ruff、compileall 通过，method/interface/readonly/summary 精准回归 `333 passed / 107 subtests`，提交 `f1d81270`。
- [x] `typeflow/engine_literals_and_patterns.py` 已将 match binding、list/array/set/tuple/dict literal、hashability 与 ownership 协作者收敛为显式局部 collaborators，并收窄 tuple runtime constants；目标 BasedPyright、Ruff、compileall 通过，pattern/literal/hashability 精准回归 `84 passed / 3 subtests`，提交 `0bddc573`。
- [x] `typeflow/engine_pattern_values.py` 已将 tuple/class pattern value、field binding 和 known-match 协作者收敛为显式局部 collaborators，并修正 None pattern 的不可达分支诊断；目标 BasedPyright `0 errors / 0 warnings`，pattern/match 精准回归 `104 passed / 3 subtests`，提交 `a78a9953`。
- [x] `typeflow/engine_method_values.py` 已将 positional/named method receiver、type-object、interface slot、generic specialization 与 summary dispatch 协作者收敛为显式局部 collaborators，并清理诊断文案拼接；目标 BasedPyright `0 errors / 0 warnings`，method/type-object 精准回归 `96 passed`，提交 `d547ea04`。
- [x] `typeflow/engine_type_object_builtins.py` 已将 type-object constructor、dict/len/iterator static metadata 与 class/interface dispatch 协作者收敛为显式局部 collaborators，并收窄 tuple runtime constants；目标 BasedPyright `0 errors / 0 warnings`，type-object/dict/len/iterator 精准回归 `97 passed / 10 subtests`，提交 `f13354ac`。
- [x] `typeflow/engine_method_effects.py` 已将 builtin/custom method 的 receiver、readonly、mutation、summary 与 StopIteration effect 协作者收敛为显式局部 collaborators，并显式消费 summary solver 返回值；目标 BasedPyright `0 errors / 0 warnings`，method effect/readonly/StopIteration 精准回归 `10 passed`，提交 `87adfba8`。
- [x] `typeflow/engine_variant_type_values.py` 已将 variant construction、unsafe-cast、type-of/type-is 与 generic annotation substitution 协作者收敛为显式局部 collaborators，并显式消费 summary solver/parse 返回值；目标 BasedPyright `0 errors / 0 warnings`，variant/unsafe-cast/type-of/type-is 精准回归 `28 passed`，提交 `4eef2cc4`。
- [x] `cyc/` 按 feature family 清除余下的签名冲突和 Unknown；按生成源清单过滤后手写 Python 达到 `0 errors / 0 Unknown`，剩余告警仅为 protected-use、未注解类属性和 implicit override 架构库存。

当前进展：TypeFlow 首个 domain/result-join 批次已完成，数据模型分片改用
`TYPE_CHECKING` 自类型依赖，控制流结果合并迁入 `typeflow.engine_result_join`；
全仓手写范围 F821 与 BLE001 已清零。BasedPyright 最新快照为 `1,053 files / 1,073 errors /
21,595 warnings`；1,073 个 errors 全部来自登记的 `cyc/grammar/antlr/` 与
`cyc/grounding/primitive_types.py` 生成/来源边界，手写 `cyc/`、`typeflow/`、`tools/` 为 0 errors。

当前执行范围已恢复：TypeFlow 的后续类型边界、summary/builtin/StopIteration 拆分和
composition-root 收口重新纳入待办；先以窄类型边界和结构门禁批次推进，不一次性重写全部分片。

2026-09-30 用户再次确认可以处理此前暂缓项。后续不再把 `typeflow/`、`tools/` 视为排除项：优先
收口可批量验证的类型/门禁问题，再处理 composition-root session/collaborator 和最终 ABI/LLJIT
验证。当前已完成的 `876 modules / 0 findings` 仅代表 coding-standard strict 通过；BasedPyright、
大模块拆分、三大 composition root 的完整迁移和 PRE-013 最终长测仍必须单独完成并记录证据。

### 2026-09-30 PRE-002 sequence methods host contract

- 为 `typeflow/engine_sequence_methods.py` 建立最小 `_SequenceMethodsHost` Protocol，并为十个 sequence
  builtin 分派入口显式标注宿主协作边界；不改变 builtin dispatch 顺序、静态容器事实、mutation、
  ownership 或错误诊断语义。
- 验证：目标 BasedPyright `0 errors`（剩余 129 warnings 主要为既有私有协作者访问和历史表达式告警）、
  Ruff、compileall、coding-standard strict `876 modules / 0 findings`，完整 TypeFlow `2129 passed /
  383 subtests`。
- 仍未完成：其余 engine/context contract、完整 BasedPyright 0/0、composition-root session/collaborator
  迁移和 PRE-013 最终 ABI/LLJIT/native 门禁。

### 2026-09-30 PRE-002 control-flow host contract

- 为 `typeflow/engine_control_flow.py` 建立 `_ControlFlowHost` Protocol，并将 `Edge` 从开放式 `object`
  收窄为 CFG 公共模型；只声明语句转移、迭代效果、StopIteration 和 widening 协作，不改变 CFG 求解顺序。
- 验证：目标 BasedPyright `0 errors`（77 warnings）、Ruff、compileall、coding-standard strict
  `876 modules / 0 findings`，完整 TypeFlow `2129 passed / 383 subtests`。
- 两个宿主契约批次后的 `basedpyright typeflow` 快照为 `4715 errors / 14450 warnings / 0 notes`；
  其余 engine/context、composition-root 和 PRE-013 仍未完成。

### 2026-09-30 PRE-002 membership conditions host contract

- 为 `typeflow/engine_membership_conditions.py` 建立 `_MembershipConditionsHost` Protocol，明确表达式推导、
  access refinement、membership/type-object 目标集合和 identity 判断协作；保持 bool/membership/issubclass
  分支收窄、常量值和诊断行为不变。
- 验证：目标 BasedPyright `0 errors`（80 warnings）、Ruff、compileall、coding-standard strict
  `876 modules / 0 findings`，完整 TypeFlow `2129 passed / 383 subtests`。
- 三个宿主契约批次后的 `basedpyright typeflow` 快照为 `4632 errors / 14334 warnings / 0 notes`；
  其余 engine/context、tools 类型库存、composition-root 和 PRE-013 仍未完成。

### 2026-09-30 PRE-002 summary effects host contract

- 为 `typeflow/engine_summary_effects.py` 建立 `_SummaryEffectApplicationHost` Protocol，明确 summary binding、
  return materialization、index/field static facts、delete 和 cleanup 协作边界；保持 effect application 顺序、
  ownership 与 cleanup 语义不变。
- 验证：目标 BasedPyright `0 errors`（77 warnings）、Ruff、compileall、coding-standard strict
  `876 modules / 0 findings`，完整 TypeFlow `2129 passed / 383 subtests`。
- 四个宿主契约批次后的 `basedpyright typeflow` 快照为 `4551 errors / 14242 warnings / 0 notes`；
  其余 engine/context、tools 类型库存、composition-root 和 PRE-013 仍未完成。

### 2026-09-30 PRE-002 condition flow host contract

- 为 `typeflow/engine_condition_flow.py` 建立 `_ConditionFlowHost` Protocol，明确 summary cache、方法特化、
  条件 refinement、CFG block 和 loop widening 协作边界；不改变 summary 状态、分支可达性或循环收敛语义。
- 验证：目标 BasedPyright `0 errors`（76 warnings）、Ruff、compileall、coding-standard strict
  `876 modules / 0 findings`，完整 TypeFlow `2129 passed / 383 subtests`。
- 五个宿主契约批次后的 `basedpyright typeflow` 快照为 `4471 errors / 14098 warnings / 0 notes`；
  其余 engine/context、tools 类型库存、composition-root 和 PRE-013 仍未完成。

### 2026-09-30 PRE-002 expression StopIteration host contract

- 为 `typeflow/engine_expression_stop_iteration.py` 建立 `_ExpressionStopIterationHost` Protocol，明确 type-object
  call、operator overload、iterator、pattern literal 和 assignment-prefix effect 协作；保持 StopIteration
  风险判断及 zero-cost EH 前缀 effect 语义不变。
- 验证：目标 BasedPyright `0 errors`（93 warnings）、Ruff、compileall、coding-standard strict
  `876 modules / 0 findings`，完整 TypeFlow `2129 passed / 383 subtests`。
- 六个宿主契约批次后的 `basedpyright typeflow` 快照为 `4392 errors / 14002 warnings / 0 notes`；
  其余 engine/context、tools 类型库存、composition-root 和 PRE-013 仍未完成。

### 2026-09-30 PRE-002 numeric builtins host contract

- 为 `typeflow/engine_numeric_builtins.py` 建立 `_NumericBuiltinsHost` Protocol，明确 round/pow/divmod、
  allocation、abs/hash/len/str 的 expected-type 推导协作；保持 overload 筛选、返回注解和诊断行为不变。
- 验证：目标 BasedPyright `0 errors`（89 warnings）、Ruff、compileall、coding-standard strict
  `876 modules / 0 findings`，完整 TypeFlow `2129 passed / 383 subtests`。
- 七个宿主契约批次后的 `basedpyright typeflow` 快照为 `4313 errors / 13926 warnings / 0 notes`；
  其余 engine/context、tools 类型库存、composition-root 和 PRE-013 仍未完成。

### 2026-09-30 PRE-002 StopIteration prefix host contract

- 为 `typeflow/engine_stop_iteration_prefix.py` 建立 `_StopIterationPrefixHost` Protocol，明确 call/method/
  invoke/constructor、条件、operator、index 和 assignment prefix effect 协作；保持递归顺序、StopIteration
  prefix effect 与 zero-cost EH 边界不变。
- 验证：目标 BasedPyright `0 errors`（113 warnings）、Ruff、compileall、coding-standard strict
  `876 modules / 0 findings`，完整 TypeFlow `2129 passed / 383 subtests`。
- 八个宿主契约批次后的 `basedpyright typeflow` 快照为 `4236 errors / 13806 warnings / 0 notes`；
  其余 engine/context、tools 类型库存、composition-root 和 PRE-013 仍未完成。

### 2026-09-30 PRE-002 StopIteration calls host contract

- 为 `typeflow/engine_stop_iteration_calls.py` 建立 `_StopIterationCallsHost` Protocol，明确 builtin call、
  iterator next/iter、lazy iterator batch、summary effect 和 callable dispatch 协作；保持 StopIteration 风险、
  iterator cleanup 与 effect application 语义不变。
- 验证：目标 BasedPyright `0 errors`（83 warnings）、Ruff、compileall、coding-standard strict
  `876 modules / 0 findings`，完整 TypeFlow `2129 passed / 383 subtests`。
- 九个宿主契约批次后的 `basedpyright typeflow` 快照为 `4163 errors / 13673 warnings / 0 notes`；
  其余 engine/context、tools 类型库存、composition-root 和 PRE-013 仍未完成。

当前目录级快照：

| 目标 | errors | warnings |
| --- | ---: | ---: |
| `cyc/`（已排除生成代码） | 5,683 | 16,761 |
| `typeflow/` | 6,257 | 18,649 |
| `tools/` | 113 | 8,961 |

这些数字包含级联诊断，不能直接作为工作量相加；应在 PRE-001 后重新采样。

验收：

- `basedpyright cyc typeflow tools` 为 0 errors / 0 warnings。
- 没有新增 `Any`、`# type: ignore`、全文件 suppression 或动态属性兼容层。

### PRE-003：把 Python 规范门禁扩展到全部手写 Python

- [x] 扩展 `tools/audit_python_coding_standard.py`，支持 `--scope compiler|all` 和 `--strict`，覆盖 `cyc/`、`typeflow/` 和 `tools/` 手写 Python。
- [x] 建立统一 `tools/generated_source_manifest.json`，登记 ANTLR、primitive registry 和 Unicode grapheme table；源码发现、依赖审计和结构审计共用同一来源。
- [x] 明确排除 ANTLR、生成数据和缓存；每项排除都记录 authority、generator 和 verification，新增 inventory 单元测试锁定边界。
- [x] 将专项 scope 与全仓 strict scope 的差异写入 gate 输出，避免“专项 0 findings”被误解为全仓合规。

当前状态：门禁基础设施已完成，但全仓规范债务尚未清零。2026-09-28 最新采样为 `865` 个手写模块、`1,625` 条 coding-standard findings；`--scope all --strict` 会正确失败并暴露库存，不建立 baseline 掩盖问题。HIR/MIR/codegen 专项 scope 当前为 `516` 个模块、0 findings；全仓 strict 已重新纳入后续收口验收。

验收：CI/本地单一入口能够证明全部手写 Python 同时满足 Ruff、BasedPyright 和项目扩展规范。

## 4. P1：结构和阶段边界

### PRE-004：收敛三个超大 composition root

这些不是单纯的“mixin 数量不好看”，而是已有静态签名冲突和共享状态证据，因此需要改进。

| composition root | 直接 bases | runtime MRO | `self` 状态字段 | 单文件 BasedPyright |
| --- | ---: | ---: | ---: | ---: |
| `TypeInferrer` | 17 | 79 | 34 | 0 errors / 0 warnings（direct file） |
| `MirLowerer` | 20 | 195 | 54 | 0 errors / 0 warnings（direct file） |
| `LLVMCodeGen` | 14 | 119 | 46 | 0 errors / 0 warnings（direct file） |

- [x] `TypeInferrer` 已改为显式 semantic session + feature analyzer/service；保留唯一表达式分派入口
  `ExpressionInferenceMixin._infer_expr` 与唯一语句分派入口 `StatementInferenceMixin._infer_stmt`。
- [x] `TypeInferrer` 首个职责闭包：类/协议/类型别名绑定收集、`ilist` 结构检查和类型别名解析已迁入
  `semantic_analysis/type_alias_inference.py`；根类仅保留显式参数装配包装。
- [x] `TypeInferrer` session 初始化增量：将可变推断状态重置与模块级 class/protocol/type-alias binding 收集抽为
  `_reset_inference_session` 与 `_prepare_module_bindings`；推断声明顺序和 mixin 递归调用保持不变。
- [x] `TypeInferrer` session owner 结构回归：新增跨模块 reset 门禁，确认 composition root 重置同一
  `TypeInferenceSession`、`TypeInferenceState` 与 `TypeInferenceModuleSession`，不替换嵌套 owner。
- [x] `TypeInferrer` module orchestration 增量：将模块声明/协议检查与单态化函数推断追加拆为独立 helper，`infer()`
  仅保留 session 初始化、阶段顺序和结果返回。
- [x] `TypeInferenceSemanticSession` 统一拥有 `TypeInferenceSession`、模块编排器和声明编排器；root 保留 `_session`、编排器属性与唯一
  `infer/_infer_decl` 兼容入口，结构回归 `21 passed / 26 subtests`，提交 `a71f1a8f`。
- [x] `TypeInferrer` 声明分派增量：新增 `type_inference_declarations.py` 与窄
  `TypeInferenceDeclarationHost`，由 `TypeInferenceDeclarationOrchestrator` 接管函数、类、协议和变量声明分派；
  root 保留显式声明能力入口与兼容 `_infer_decl`，类型别名预处理顺序不变。
- [x] `TypeInferrer` type-check responsibility closure 已迁入 `TypeCheckAnalyzer` 与显式 `TypeCheckHost`；root 不再直接继承
  `TypeCheckSupportMixin`，仅保留 typed adapter 与旧私有入口兼容层。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，
  HIR 结构回归 `65 passed / 103 subtests`，ref/scope integration `513 passed`；类型解析、assignability、callable ABI、
  runtime shape 与 generic-class resolution 行为保持不变。
- [x] `TypeInferrer` builtin-call responsibility closure 已迁入 `BuiltinCallAnalyzer` 与显式 `BuiltinCallHost`；root 不再直接继承
  `BuiltinCallInferenceMixin`，只保留 builtin name/attribute dispatch adapter。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，
  HIR 结构与语义回归合计 `578 passed / 103 subtests`；len、iter、range、container method、primitive method 与 alloc/dealloc
  推断行为保持不变。
- [x] `TypeInferrer` class-inference responsibility closure 已迁入 `ClassInferenceAnalyzer` 与显式 `ClassInferenceHost`；root 不再直接继承
  `ClassInferenceMixin`，只保留 class 字段、associated type 与 interface-default 的 typed adapter。目标 compileall、Ruff、BasedPyright
  为 `0/0/0`，class-assign integration `26 passed`，HIR/protocol/scope 精准回归 `277 passed / 42 subtests`；class layout、协议诊断、字段
  推断与 HIR ABI 行为保持不变。
- [x] `TypeInferrer` function-inference responsibility closure 已迁入 `FunctionInferenceAnalyzer` 与显式 `FunctionInferenceHost`；root 不再直接继承
  `FunctionInferenceMixin`，只保留函数体、模板/参数与返回 ABI 的 typed adapter。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，函数/泛型/调用/作用域
  精准回归 `277 passed`；函数推断顺序、返回 ABI 与 HIR metadata 行为保持不变。
- [x] `TypeInferrer` loop-inference responsibility closure 已迁入 `LoopInferenceAnalyzer` 与显式 `LoopInferenceHost`；root 不再直接继承
  `LoopInferenceMixin`，只保留 for dispatch、state 与 iterator protocol 的 typed adapter。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，
  sequence iterator integration `62 passed`，container/scope integration `366 passed`；loop dispatch、cleanup 与 HIR metadata 行为保持不变。
- [x] `TypeInferrer` match-flow responsibility closure 已迁入 `MatchFlowInferenceAnalyzer` 与显式 `MatchFlowInferenceHost`；root 不再直接继承
  `MatchFlowInferenceMixin`，只保留 pattern flow、binding 与 class-field 的 typed adapter。目标 compileall、Ruff、BasedPyright 为 `0/0/0`，
  ref-model/scope/class-assign 精准回归 `539 passed`；pattern narrowing、flow merge、class-field lookup 与 HIR metadata 行为保持不变。
- [x] `TypeInferrer` variable-inference responsibility closure 已迁入 `VariableInferenceAnalyzer` 与显式 `VariableInferenceHost`；root 不再直接继承
  `VariableInferenceMixin`，只保留 variable declaration、storage/ref 与 class-assignment 的 typed adapter。目标 compileall、Ruff、BasedPyright 为
  `0/0/0`，声明/function-context/scope/class-assign/ref-model 精准回归 `556 passed`；storage ownership、cleanup 与 HIR metadata 行为保持不变。
- [x] `TypeInferrer` call-inference responsibility closure 已迁入 `CallInferenceAnalyzer` 与显式 `CallInferenceHost`；root 不再直接继承
  `CallInferenceMixin`，仅保留 call/generic 的 typed adapter。compileall、Ruff、BasedPyright `0/0/0`，feature ownership `0 findings`，
  调用/函数/泛型/作用域/class-assign 精准回归 `278 passed`；调用解析、参数 coercion、generic specialization、payload ownership 与 HIR ABI 行为保持不变。
- [x] `TypeInferrer` call-expression responsibility closure 已迁入 `CallExpressionAnalyzer` 与显式 `CallExpressionHost`；root 不再直接继承
  `CallExpressionInferenceMixin`，调用分派、参数展开、method/interface、constructor、generic class 与 destructor-boundary 由 analyzer
  唯一拥有。compileall、Ruff、BasedPyright `0/0/0`，feature ownership `0 findings`，结构门禁 `12 passed / 42 subtests`，调用/泛型/
  作用域/class-assign/ref-model/vref 精准回归 `871 passed / 41 subtests`；保持 closed-interface/vref ABI、payload ownership、cleanup 与
  destructor exception boundary 不变。
- [x] `TypeInferrer` protocol-inference responsibility closure 已迁入 `ProtocolInferenceAnalyzer` 与显式 `ProtocolInferenceHost`；root 不再
  直接继承 `ProtocolInferenceMixin`，protocol 声明、associated type、class interface、runtime surface/default 与 sequence/iterator
  protocol 由 analyzer 唯一拥有。compileall、Ruff、BasedPyright `0/0/0`，feature ownership `0 findings`，结构门禁
  `11 passed / 27 subtests`，调用/泛型/作用域/class-assign/ref-model/vref 精准回归 `871 passed / 41 subtests`；保持 protocol resolution、
  class-interface/vref ABI、associated-type specialization、payload ownership 与 HIR/MIR/LLVM 边界不变。
- [x] `TypeInferrer` expression-form responsibility closure 已迁入 `ExpressionFormAnalyzer` 与显式 `ExpressionFormHost`；root 不再直接继承
  `ExpressionFormInferenceMixin`，仅保留 ref/cref/vref、attribute、subscript、literal/collection 的 typed adapter。compileall、Ruff、BasedPyright
  `0/0/0`，feature ownership `0 findings`，ref-model/vref/class-assign 精准回归 `448 passed`，vref 全量回归 `207 passed / 4 subtests`；保持
  cref/vref、closed interface、variant boxing、payload ownership 与 HIR ABI 行为不变。
- [x] `TypeInferrer` expression-inference responsibility closure 已迁入 `ExpressionInferenceAnalyzer` 与显式 `ExpressionInferenceHost`；root 不再直接继承
  `ExpressionInferenceMixin`，仅保留 expression dispatch、operator、reflection、slice 与 definite-assignment 的 typed adapter。compileall、Ruff、
  BasedPyright `0/0/0`，feature ownership `0 findings`，ref-model `274 passed`，vref `207 passed / 4 subtests`；保持 expression semantics、
  payload ownership 与 HIR ABI 行为不变。
- [x] `TypeInferrer` statement-inference responsibility closure 已迁入 `StatementInferenceAnalyzer` 与显式 `StatementInferenceHost`；root 不再直接继承
  `StatementInferenceMixin`，仅保留 statement dispatch、return/assignment/delete 与 storage/cleanup 的 typed adapter。compileall、Ruff、BasedPyright
  `0/0/0`，feature ownership `0 findings`，ref-model `274 passed`，vref `207 passed / 4 subtests`；保持 return/assignment 顺序、storage ownership、
  cleanup 与 HIR ABI 行为不变。
- [x] `TypeInferrer` flow-inference responsibility closure 已迁入 `FlowInferenceAnalyzer` 与显式 `FlowInferenceHost`；root 不再直接继承
  `FlowInferenceMixin`，branch/loop/try/reachability 与 flow-state 变换由 analyzer 唯一拥有，跨职责仅经命名 typed adapter
  访问。compileall、Ruff、BasedPyright `0/0/0`，feature ownership `0 findings`，结构门禁 `12 passed / 16 subtests`，ref-model/vref
  回归 `481 passed / 4 subtests`；保持 definite assignment、narrowing、exception branch、cleanup 与 HIR ABI 行为不变。
- [x] TypeFlow report universe 已改为沿入口 HIR 的已解析 import 图遍历，不再从混合编译缓存吸收不可达模块；共享 cache 隔离回归已补齐。（后续 TypeFlow 收敛已恢复）
- [x] `MirLowerer` 已改为统一 lowering session/state + feature collaborator bundle；root 实例只保存 `_session`，module/function/analysis/callable/loop/exception/cleanup 与 19 个 collaborators 均有单一 owner。剩余兼容 mixin 的公开职责闭包迁移由 PRE-004 相邻未完成项单独覆盖。
- [x] `MirLoweringCollaborators` 已集中拥有 18 个 lowering orchestrator；`MirLowerer` 仅装配显式 host view 并保留兼容 dispatch alias，结构回归 `30 passed / 34 subtests`。
- [x] `DictViewLoweringMixin` 已从 `MirLowerer` 直接 MRO 移除；dict-view storage、index/enumerate loop、value materialization 与 callable metadata 由
  `DictViewLoweringOrchestrator` 通过显式 host/kernel contract 持有，root 仅保留窄 forwarding wrapper。目标生产文件
  compileall、Ruff、BasedPyright 为 `0/0/0`，dict-view container 精准 integration `39 passed / 88 deselected`，lower dependency
  structure `20 passed / 11 subtests`；不改变 cleanup、payload ownership、zero-cost EH 或 MIR/LLVM ABI。完整 lowerer session/state
  迁移仍未完成。
- [x] `ControlFlowLoweringMixin` 已从 `MirLowerer` 直接继承链移除；if/match/while/break/continue 及静态条件 helper 由
  `ControlFlowLoweringOrchestrator` 通过窄 host contract 调用，root 仅保留显式 dispatch wrapper；CFG/narrowing/cleanup 行为不变。
- [x] `LvalueLoweringMixin` 已迁为 `LvalueLoweringOrchestrator`，并由 `MirLoweringCollaborators.lvalue` 作为唯一 owner；root 仅保留窄兼容 wrapper，地址、切片、subscript cleanup 与 ABI metadata 行为保持，结构/依赖回归 `20 passed / 11 subtests`。
- [x] `MirLowerer` 的 imported-dependency externalization 已改为显式构造参数；编译主线不再跨对象写入私有字段，默认值与 split-object 行为保持不变。
- [x] MIR function/exception lowering 的静态 host contract 已与真实 exception state、可空函数上下文和共享能力边界对齐；完整 lowerer session 拆分仍未完成。
- [x] `MirLowerer` module orchestration 增量：将模块名、class fields、dependency origins、lifecycle、callable-storage 与
  vref 状态准备抽为 `_prepare_module_lowering()`，并在 `FunctionLoweringHost` 登记静态 contract；完整 lowerer session/state
  owner 迁移仍未完成。
- [x] `MirLoweringSession` 增加显式 `reset()`；`MirLowerer` 能力校验后清空同一 session owner，不再替换 session identity。
- [x] 新增 MIR dependency structure 回归，锁定 lowerer 只创建一次 session owner，并验证 module/function state 仍由该 owner 提供。
- [x] MIR cleanup/function-parameter active-context guard 已通过显式可空 cast 保留运行时脱离上下文保护，并清除对应 `reportUnnecessaryComparison`；目标文件 compileall、Ruff、BasedPyright 与异常 lowering/analysis 精准回归通过。
- [x] codegen/HIR/MIR 十个静态 host `.pyi` 已显式声明 18 个真实 override，目标 BasedPyright `0 errors / 0 warnings`；结构回归 `39 passed / 79 subtests`，不改变运行时 MRO 或分派。
- [x] MIR expression/membership/tuple lowering fragments 已显式声明 9 个继承 override；目标 Ruff、compileall、BasedPyright 通过，MIR/codegen 结构回归 `34 passed / 79 subtests`。
- [x] `cyc/mir/tuple_contract.py` 的 projected callable-storage metadata 与 `_current_block` contract 已显式声明 `@override`；目标 BasedPyright、Ruff、compileall 均通过，tuple consumer 的 protected-use warnings 仍归入后续 MIR composition-root 收口。
- [x] MIR cleanup ownership、invoke、function declaration/module lifecycle 与 lifetime helpers 已将静态非空 host contract 和运行时 guard 对齐；目标 compileall、Ruff、BasedPyright 通过，异常/cleanup/function dependency 精准回归 `62 passed / 171 subtests`。
- [x] MIR constructors/call-expression 的局部列表类型与调用返回值已显式收窄，exception payload alias TYPE_CHECKING stub 已显式消费参数；目标 Ruff/compileall 通过，MIR constructor/exception-analysis 精准回归 `22 passed / 56 subtests`，提交 `641f1682`。
- [x] HIR class/function/loop/match/variable semantic fragments 已将 `_resolve_type` 与 resolved initializer 的可空返回边界显式化；目标 compileall、Ruff、BasedPyright 通过，声明/引用精准回归通过。
- [x] `target_info.py`、`lljit_loader.py`、`optimization.py` 与 `profile_snapshots.py` 已将动态 LLJIT、regex 和外部节点边界收窄为 Protocol/cast/object；目标 compileall、Ruff、BasedPyright 通过，相关 backend/profile 单测 `21 passed`。
- [x] TypeInferrer 类型别名解析已迁入 `TypeAliasInferenceAnalyzer`，由 `TypeInferenceSemanticSession` 持有；feature 模块不反向导入 composition root，结构/引用回归 `15 passed`，完整 TypeInferrer analyzer 迁移仍未完成。
- [x] 模块 class/protocol/type-alias/grounding/assigned 收集已迁入 `ModuleBindingAnalyzer`，由 `TypeInferenceSemanticSession` 和 `ModuleInferenceOrchestrator` 共享持有；结构/引用回归 `16 passed`，不改变 binding 顺序。
- [x] `module_load_setup.predeclare_signature_scope` 不再实例化完整 `NameResolver`，改用独立 `prepare_overload_metadata()` 纯 helper；目标 BasedPyright、Ruff、compileall 通过，HIR 结构/metadata 回归 `17 passed / 31 subtests`，提交 `4535b8d0`。
- [x] `HirExceptionEffectAnalyzer` 显式声明 resolver owner，并将 match branch summary 收窄为 `list[ExceptionEffectSummary]`；目标 BasedPyright、Ruff、compileall 与异常 effect 单测 `18 passed` 通过，提交 `fd22e587`。
- [x] `LLVMCodeGen` composition root 已通过显式 feature host view 收口 dispatcher；IR factory、type mapper、EH、container 和 call ABI 的静态消费边界已按窄 contract 对齐。完整 codegen session/collaborator 迁移仍作为后续架构优化保留。
- [x] `LLVMCodeGen` 首个声明上下文闭包：HIR class/protocol 列表与名称索引迁入 `CodegenDeclarationContext`，compiler 通过构造参数注入；旧 setter 仅作为兼容层保留。
- [x] `LLVMCodeGen` module orchestration 增量：将 MIR metadata/声明准备与 module-level ABI index/manifest 发射拆为
  `_prepare_module_declarations`、`_emit_module_abi_indexes`；`generate()` 仅保留声明、body、index 三阶段顺序。
- [x] `LLVMCodeGen` instruction dispatch 增量：将 MIR opcode 到 feature host 的委派迁入
  `cyc/codegen/llvm_instruction_dispatch.py`；root 持有显式 `LLVMInstructionDispatchOrchestrator` 并仅保留
  `_translate_instr` wrapper，移除 `LLVMInstructionDispatchMixin` 直接 MRO 耦合；zero-cost EH、container、vref 与
  native ABI 行为保持不变。
- [x] `MirLowerer` tuple comparison/subscript 增量：由 `TupleLoweringOrchestrator(host)` 持有 tuple 实现，root 仅保留
  窄 wrapper；tuple element address、dynamic lvalue、callable-storage metadata 与 comparison CFG 行为保持不变，结构门禁
  验证旧 `TupleLoweringMixin` 不再进入 root MRO。
- [x] codegen memory `SLICE_NEW` metadata 已将动态 operand 收窄为 `MirVar`，并显式消费 MIR binding 返回值；目标 BasedPyright、Ruff、compileall 通过，memory/native structure 回归 `18 passed / 8 subtests`，提交 `59cf7d39`。
- [x] vref wrapper codegen 的 `_ret_void`、`_ret` 与 `_store` 结果已显式消费；目标 BasedPyright、Ruff、compileall 通过，vref wrapper/table structure 回归 `16 passed / 38 subtests`，提交 `07564aa3`。
- [x] codegen closure capture 与 callable thunk 的 `_store`/`_ret` 返回结果已显式消费；目标 BasedPyright、Ruff、compileall 通过，call-codegen/callable-storage 回归 `210 passed / 36 subtests`，提交 `daa63236`。
- [x] EH catch codegen 的 `_bind_mir_var` 与 `_store` 返回结果已显式消费；目标 BasedPyright、Ruff、compileall 通过，EH codegen/ABI 回归 `901 passed / 50 subtests`，提交 `ad304292`。
- [x] value codegen 的 null/false trap `_cbranch` 与 `_unreachable` 结果已显式消费；目标 BasedPyright、Ruff、compileall 通过，values 回归 `12 passed / 16 subtests`，提交 `374a2314`。
- [x] inline builtin codegen 已显式声明 builder contract、收窄未使用 grounded 参数并消费 `_ret` 返回值；目标 BasedPyright、Ruff、compileall 通过，最终 optimization gate 仍待全量复核，提交 `3c8fa2ff`。
- [x] 真实递归算法闭包可以保留在同一个 analyzer 内；各批次只拆分外围编排，不为减少 MRO 机械拆散递归环。
- [x] facade 只创建 collaborators、传递显式上下文并做 dispatch；不得继续作为所有 feature 的隐式 `self` 服务定位器。`MirLowerer` AST 门禁已确认除 `_set_current_block` 状态边界外无 feature-level `self` 互调；兼容 mixin MRO 和完整 session owner 仍由相邻待办覆盖。

验收：

- 三个 composition root 各自 BasedPyright 0/0。
- 新结构测试证明 capability 没有重名遮蔽、运行时 MRO 不承载 contract stub、feature 实现不反向导入 facade。
- 现有 HIR/MIR/codegen、异常、callable、container、vref 和 LLJIT 回归保持全绿。

### PRE-005：删除下层对 HIR 语义实现的直接依赖

已确认的阶段穿透：

- [x] `cyc/mir/control_flow.py` 已改为依赖公开的 `cyc.hir.const_eval`。
- [x] `cyc/codegen/container_runtime_class_callbacks.py` 已改为依赖公开的 `cyc.hir.call_resolution`。
- [x] 已通过 `audit_feature_dependencies.py` 完成全量盘点；MIR/codegen 对
  `cyc.hir.semantic_analysis.*` 的生产 import 为 0，机器门禁和单元测试均通过。

验收：`cyc/mir`、`cyc/codegen` 对 `cyc.hir.semantic_analysis.*` 的生产 import 为 0；行为和 ABI 不变。当前已由 AST 门禁持续验证。

### PRE-006：停止 MIR 临时改写 HIR 语义状态

审计发现 MIR 仍存在对 `resolved_type` / `resolved_def` 的赋值。部分代码是在构造局部合成节点，部分代码会临时修改输入 HIR；需要逐项分类，不能一刀切。

优先检查：

- [x] `cyc/mir/match_control_flow.py`
- [x] `cyc/mir/match_pattern_literal_and_tuple_conditions.py`
- [x] `cyc/mir/lvalues.py`
- [x] `cyc/mir/exception_try_catch_lowering.py`
- [x] `cyc/mir/expression_signature_metadata.py`
- [x] `cyc/mir/exception_raise_object_construction.py`

2026-08-14 完成：上述位置已逐项分类。输入 match subject 的临时写回、catch binding
声明类型写回和 expression storage hint 回填已删除；catch binding 类型进入
`ExceptionLoweringState`。剩余 9 处均为 MIR 内部新建的临时 HIR 节点初始化，由
`tools/audit_mir_hir_writes.py` 按路径、函数和字段精确放行。

目标：

- 输入 HIR 在 semantic analysis 结束后视为只读。
- lowering 所需的临时类型、匹配窄化和异常绑定状态进入 MIR-owned context/value object。
- 合成 HIR 若确有必要，必须由窄 factory 构造完整节点，不得“先建空节点、再跨阶段补字段”。

验收：增加 AST/结构 gate，禁止 MIR/codegen 写 HIR 语义字段；必要白名单必须精确到 factory 和字段并解释原因。

### PRE-007：新增“语法单元依赖”机器门禁

现有 dependency audit 只检查 HIR → MIR → codegen 的阶段方向和 import SCC，不能证明同阶段 feature 没有依赖其他 feature 的具体实现。

- [x] 为 HIR、MIR、codegen 建立 feature ownership manifest：facade、implementation、contract、host、model、composition root；新增 `tools/compiler_feature_ownership.json` 与对应审计脚本/单元测试。
- [x] 新增 lower-stage 门禁，禁止 MIR/codegen 直接导入 `cyc.hir.semantic_analysis.*`。
- [x] 允许 `implementation -> 本 feature contract/host + 中性权威 model`；审计规则将 contract、host、model 视为窄边界。
- [x] 禁止 `feature implementation -> 其他 feature concrete implementation/facade`；当前 audit 为 0 findings。
- [x] composition root 的装配边单独建模，不与 feature 实现边混为一谈；聚合入口已登记到 manifest。
- [x] 检查 host 继承和具体 mixin 继承；当前核心树不再报告具体 mixin host 继承。历史需复核例子包括：
  - `cyc/codegen/eh_codegen_host.py` 继承 `CallCodegenHost`；
  - `cyc/codegen/set_container_host.py` 继承 `ContainerRuntimeHost`；
  - `cyc/codegen/inline_builtins.py` 继承具体 LLVM type mixin。

2026-08-15 收口审计：ownership 审计脚本已通过 compileall、Ruff 和单元测试；在补齐中性 model、contract
与 composition-root manifest 后，核心 `cyc` 当前为 0 findings。`IRFactoryCapabilityHost` 已改为组合式 provider
访问，不再继承具体 mixin，并由结构测试锁定。生成代码不计入人工规范债务；`typeflow/` 和 `tools/` 已恢复为后续批次范围。

验收：新增 import-policy 测试能报告 feature、owner 和违规边；不依赖人工 glob 猜测。

## 5. P2：按真实职责继续拆分

### PRE-008：重构 TypeFlow 和 tools 的机械编号分片

当前仍有 207 个 `_part_NN.py` / `_NN.py` 文件：TypeFlow 149 个、tools 58 个。编号本身不是错误，但大量文件名只表达切片顺序，没有表达职责。

- [x] 已对 TypeFlow engine 建立 AST 方法调用图和 Tarjan 分析：当前为 1,373 个方法、4,495 条
  `self` 调用边、2,187 条跨职责边和 39 个非平凡递归 SCC；最大 SCC 含 744 个方法。
- [x] 已迁出首个真实递归闭包：free-name 7 方法 SCC 改为独立纯分析模块，Engine 方法/边/SCC 分别
  降至 1,365 / 4,474 / 38；旧 capability 由结构测试禁止回流。
- [x] 已迁出相邻 capture-ref 分析闭包：3 个递归方法及表达式/模式遍历 helper 改为只依赖
  `lookup_binding` 的纯分析模块，删除空出的 `_engine_bindings_part_10.py`。累计 inventory 降至
  1,360 个方法、4,465 条边和 36 个递归 SCC；跨职责边保持 2,187，完整 TypeFlow 回归仍为
  2,148 passed / 383 subtests passed。
- [x] 已统一 match-pattern 结构查询：CFG、binding 与 StopIteration 共同依赖无状态模式分析入口，
  删除两个重复递归 mixin capability。累计 inventory 降至 1,358 个方法、4,459 条边和 34 个
  递归 SCC；跨职责边仍为 2,187。
- [x] 已迁出 lvalue 形状分析闭包：root-name、潜在左值判断及 target-to-expression 恢复改为
  纯函数，29 个 binding/expression/types/values/summaries consumer 不再通过 Engine `self` 获取查询。
  累计 inventory 降至 1,354 个方法、4,432 条边、2,169 条跨职责边和 31 个递归 SCC。
- [x] 已迁出 TypeKey 结构分析闭包：命名 generic、callable generic 树遍历、invariant 路径传播和
  storage sum 查询改为纯函数；callable generic 的 registry 叶节点判定仍由原 owner 显式传入。
- [x] TypeFlow domain/result-join 批次已完成：数据模型分片不再依赖未声明的自类型全局，
  返回点/逃逸点合并由独立纯职责模块拥有，两个消费者直接依赖公开合并 contract。
  累计 inventory 降至 1,350 个方法、4,421 条边、2,168 条跨职责边和 27 个递归 SCC。
- [x] TypeFlow fixture、CFG、reporting、incremental、Cy bridge 和 Cy HIR adapter facade
  已按 owner 直接依赖迁移；`_engine_model` 仅保留结果/状态 contract，marker 迁入
  `engine_constants.py`。相关职责批次的 Ruff/compileall 和 2,349 个 TypeFlow 测试通过。
- [x] 每个真实闭包迁为公开职责名；跨职责只依赖 contract/state，不以 facade `self` 互调。TypeFlow engine
  方法审计当前为 `2,572 methods / 13 resolved self-call edges / 0 recursive SCC / 0 cross-owner edges`；Cy HIR adapter
  与 bridge 的 13 个机械编号路径已迁为职责名，并由结构门禁禁止编号路径和 facade 反向导入回流。
- [x] fixture facade↔fragment 反向依赖已清除；`FixtureOutcome` 迁入中性 model，fixture 精准测试通过。
- [x] cy_bridge 类型转换/报告分片改为直接依赖 owner 模块；保留 bridge facade 的公开 contract。
- [x] tools gate fragments 已按 reader、prepare、verify、schema、workspace lifecycle 与 finish 职责分区；facade
  只做显式编排，保留 fail-closed schema/evidence 判定。
- [x] tools runtime gate facade 已删除开放式 `globals()/setattr` 注入，改为显式兼容导出和显式 summary 类型边界；结构测试通过，完整旧 gate 单测中的 callable/primitive 失败记录为既有基线。
- [x] `compiler_gate_evidence.py` 的阶段输出已统一为 `GateEvidence` TypedDict，明确 guard、matrix、missing/uncategorized
  checks 与 completion 字段；保持 gate JSON 结构和 fail-closed 判定。
- [x] `compiler_gate_evidence.py` 的 TypedDict 迁移后动态 unknown 诊断已收口，目标 BasedPyright 达到 `0 errors / 0 warnings`。
- [x] `compiler_gate_combine.py` 的 Fibonacci extra IR guard 与 completion reason 类型诊断已收口，目标 BasedPyright 达到
  `0 errors / 0 warnings`。
- [x] `compiler_gate_blockers.py` 已将 stage evidence 协作边界收窄为 `Mapping[str, object]`，并清除 blocker detail 的
  unknown 类型传播；目标 BasedPyright 达到 `0 errors / 0 warnings`。
- [x] `compiler_gate_schema_runtime.py` 的动态 schema validator、Fibonacci timing/IR guard 和 summary ratio 已完成显式
  Protocol/JSON object 收窄；目标 BasedPyright 达到 `0 errors / 0 warnings`。
- [x] `compiler_gate_schema/external_lifecycle_01..04.py` 与 `external_lifecycle_final.py` 的 nested summary、checks 与
  errors payload 已完成显式类型收窄；目标 BasedPyright 均为 `0 errors / 0 warnings`。
- [x] 不按编号机械一对一改名；TypeFlow 按真实职责批次拆分并在每批运行窄回归后再继续。

验收：旧机械路径生产 import 为 0；每个职责 family 有结构测试、Ruff/BasedPyright 0/0 和窄行为测试。

### PRE-009：复核超出约 500 行的职责模块

排除上述生成文件后，当前有 40 个手写目标文件超过 500 行。长度只是复核触发器，不是强制拆分判决。

优先复核的算法/协调模块：

- [x] `cyc/mir/exception_record_flow_analyzer.py`（1,055 → 179；identity-call、identity-flow、use-kind 与 container-flow 已按职责闭包拆出，facade 仅负责协作对象装配和兼容委派）
- [x] `cyc/codegen/ir_backend_provider.py`（833 → 271；type/module、narrow provider 与 builder family 已拆出，facade 仅保留聚合 contract/manifest）
- [x] `cyc/mir/cleanup_contract.py`（766 → 46；宿主 Protocol/range context 已迁入 `cleanup_host.py`，保留兼容模型转口）
- [x] `cyc/mir/match_control_flow.py`（619 → 298；case binding/storage 已迁出）
- [x] `cyc/codegen/callable_storage_meta.py`（693）
- [x] `cyc/hir/modules.py`（647 → 455，设置/后分析与 typed load context 已拆出；公开 loader API 保持兼容）
- [x] `cyc/mir/dict_views.py`（619 → 496；view model/value lowering 与 loop stage 已迁出）
- [x] `cyc/hir/builder_expressions.py`（619 → 463；constructor/reference grammar families 已迁出）
- [x] `cyc/mir/lifetimes.py`（612 → 442；array allocation 与 cleanup path 已迁出）
- [x] `cyc/hir/builder_statements.py`（612，已降至 421）
- [x] `cyc/mir/tuples.py`（608 → 339；tuple subscript/iterator/membership 等职责已迁出）
- [x] `cyc/mir/control_flow.py`（601，已降至 490）
- [x] `cyc/hir/semantic_analysis/calls.py`（601 → 362，closed-interface ABI/variant coercion 已迁出）
- [x] `cyc/mir/exception_try_callable_context.py`（600 → 482；path search 已迁出）

应先标记而非机械拆分的候选：

- `cyc/mir/exception_payload_borrow_solver.py`（733）：已有真实 10-method 递归 SCC 证据。
- `cyc/mir/ir.py`、HIR node modules：阶段权威数据模型，按所有权和变更原因判断。
- `cyc/hir/semantic_analysis/generic_variadic_body_rewrite.py`（536）：已记录为真实职责闭包。

当前完整书面判定（2026-08-15 重采样；行数为手写源文件快照）：

| 处置 | 模块 | 证据/理由 |
|---|---|---|
| 拆分完成 | `cyc/mir/exception_record_flow_analyzer.py`（1,055 → 179） | identity-call、identity-preserving flow、use-kind 与 container-view 安全分别由职责模块拥有；原文件仅保留显式 collaborator 装配和兼容委派入口。 |
| 拆分完成 | `cyc/codegen/ir_backend_provider.py`（833 → 271） | type/module、cache/constant/EH 与 builder control-flow/memory/arithmetic contract 已迁入职责模块；原 facade 仅保留兼容聚合、`IRBackendProvider` 与 migration manifest。 |
| 拆分增量 | `cyc/mir/match_control_flow.py`（619 → 298） | case binding、narrowed subject、tuple/class/variant storage materialization 已迁入 `match_binding_lowering.py`；facade 仅保留 dispatch/condition 与 scope orchestration。 |
| 拆分 | `cyc/codegen/callable_storage_meta.py`（693） | 已将纯 recursive ABI projection/child lookup 拆到 `callable_storage_projection.py`；原模块保留 MIR variable metadata binding。 |
| 拆分增量 | `cyc/hir/modules.py`（647 → 455） | 已拆出 builtin/入口/签名初始化与 TypeFlow/全局初始化后分析；typed load session、cache 和 import graph 生命周期仍待独立收口。 |
| 拆分完成 | `cyc/mir/dict_views.py`（619 → 496） | view model、value materialization 与 loop stages 已分别迁入 `dict_view_model.py`、`dict_view_values.py` 与 iterator/loop 职责模块；原模块保留 dict-view lowering 编排。 |
| 拆分增量 | `cyc/hir/builder_expressions.py`（619 → 477） | constructor/type-query 与 reference/cast grammar family 已迁出；trailer/argument/assignment 与基础表达式折叠仍由原 builder 拥有。 |
| 拆分增量 | `cyc/hir/builder_statements.py`（612 → 421） | match/case grammar construction 已迁入 `builder_match_statements.py` 并由显式 visitor contract 驱动；statement declaration/control/exception 编排仍保留在原 builder。 |
| 拆分完成 | `cyc/mir/lifetimes.py`（612 → 442） | array allocation 与 cleanup path 已迁入 `lifetime_array_allocations.py` 等职责模块；原模块保留 lifecycle 编排。 |
| 拆分完成 | `cyc/mir/exception_try_callable_context.py`（601 → 482） | 递归 try-path 状态搜索已迁入 `exception_try_callable_path.py`；原 mixin 保留 context 建立、storage 更新和结果适配。 |
| 拆分完成 | `cyc/mir/control_flow.py`（601 → 490） | 静态条件、`isinstance` 类型关系、range 常量方向与预声明去重迁入独立静态分析模块；branch/loop lowering 与 cleanup edge 作为同一控制流编排职责保留。 |
| 拆分完成 | `cyc/mir/tuples.py`（608 → 339） | tuple subscript、iterator、membership 与 callable metadata 子职责已迁出；原模块保留 tuple ABI/lifecycle 编排。 |
| 拆分增量 | `cyc/hir/semantic_analysis/calls.py`（601 → 362） | closed-interface ABI 参数检查、variant coercion 与 class-value mismatch 已迁入 `call_closed_interface.py`；其余 call resolution/argument completion 仍由 facade 协调。 |
| 拆分 | `cyc/mir/list_index_loops.py`（597） | 具体 index-loop 函数已拆分，但 list metadata 与 loop lowering 仍在同一 feature family；暂保留为 cohesive family，继续观察闭包边界。 |
| 拆分 | `cyc/mir/expression_result_storage.py`（594） | result storage、temporary ownership 与 aggregate materialization 混合；按 scalar/aggregate/cleanup 拆分。 |
| 拆分 | `cyc/hir/semantic_analysis/expression_forms.py`（583） | expression form dispatch 与类型约束/错误转换混合；按 grammar expression family 拆分。 |
| 拆分 | `cyc/mir/call_builtins.py`（552） | builtin call dispatch、ABI special cases 和 cleanup 混合；按 builtin family 拆分。 |
| 拆分 | `cyc/hir/semantic_analysis/loops.py`（549） | loop inference、flow state 和 iterator specialization 混合；按 loop family 拆分。 |
| 拆分 | `cyc/codegen/call_codegen_dispatch_and_string_builtins.py`（548） | call dispatch 与 string builtin codegen 变化原因不同；拆出 string operations。 |
| 拆分 | `cyc/hir/semantic_analysis/expressions.py`（546） | expression inference 总编排仍过宽；保留公共 dispatch，迁出纯 family analyzer。 |
| 拆分 | `cyc/hir/semantic_analysis/statements.py`（540） | statement inference、flow and exception effects 混合；按 statement family 拆分。 |
| 拆分 | `cyc/hir/builder.py`（540） | builder facade 仍承担 visitor、source mapping 和 node construction；仅保留装配，拆具体 builder。 |
| 拆分 | `cyc/codegen/list_container_instruction_dispatch.py`（540） | 既是 PRE-010 首批长函数候选，且多 container opcode 分支变化原因不同；按 opcode family 拆分。 |
| 拆分 | `cyc/hir/semantic_analysis/generic_variadic_body_rewrite.py`（536） | 已有真实职责闭包证据；按 generic body rewrite 与 default/vararg normalization 拆分。 |
| 拆分 | `cyc/mir/eh.py`（535） | EH orchestration、landingpad/invoke metadata 和 cleanup edge 混合；按 EH stage contract 拆分。 |
| 拆分 | `cyc/hir/semantic_analysis/match_flow.py`（532） | match flow、narrowing 和 reachability 混合；按 query/flow orchestration 拆分。 |
| 拆分 | `cyc/mir/variables.py`（517） | variable declaration、scope storage 和 cleanup registration 混合；按 declaration/storage 拆分。 |
| 拆分 | `cyc/mir/exception_payload_guard_analyzer.py`（511） | payload guard query 与 alias/escape 规则混合；按 query/ownership contract 拆分。 |
| 拆分增量 | `cyc/mir/cleanup_contract.py`（807 → 607；payload models 已迁入 `cleanup_models.py`） | cleanup host Protocol 与阶段权威 contract 仍集中保留；payload/metadata model 已按所有权拆出，兼容 re-export 保持不变量与旧导入路径。 |
| 保留 | `cyc/mir/exception_payload_borrow_solver.py`（733） | 真实 10-method 递归 SCC，递归必须保持在同一 solver 内；禁止机械拆环。 |
| 保留 | `cyc/codegen/call_codegen_callable_lifecycle.py`（575） | callable lifecycle 是同一 ownership/ABI 闭包，当前已有 host/contract 分层；按职责证据继续收敛后再拆。 |
| 保留 | `cyc/codegen/call_codegen_unicode_operations.py`（571） | Unicode operations 是稳定 backend feature family，生成数据边界已独立；暂不按行数机械拆分。 |
| 保留 | `cyc/codegen/numeric.py`（547） | primitive numeric lowering 与 grounding registry 紧密耦合；权威行为来自生成/注册边界，不机械切分。 |
| 保留 | `cyc/mir/ir.py`（649） | MIR 节点、operand、function/block 是阶段权威数据模型，按 ownership 与 ABI 共同维护。 |
| 保留 | `cyc/hir/expression_nodes.py`（586） | HIR expression 节点是语法阶段权威数据模型，拆分会增加跨模块循环。 |
| 保留 | `cyc/hir/declaration_nodes.py`（530） | declaration 节点共享 source/semantic metadata 不变量，作为权威模型保留。 |
| 保留 | `cyc/mir/type_helpers.py`（583） | 类型规范化和 ABI identity 是 MIR 共享中性 contract，暂保留并禁止 feature-specific branching。 |
| 保留 | `cyc/support.py`（526） | support facade 维护统一 run/build/JIT 入口与公开 CLI contract，后续按 PRE-004 session 迁移。 |
| 保留 | `cyc/codegen/ir_factory_builder_numeric.py`（524） | IR factory numeric builder 是稳定 backend factory 闭包，来源与 ABI 约束共同变化。 |
| 保留 | `cyc/tools/highlight.py`（505） | CLI/highlight 是工具入口，当前不属于本轮核心 compiler 重构范围。 |

上述判定使所有超过阈值模块都有明确处置；生成文件不计入人工规范债务，`typeflow/` 与 `tools/` 的长模块继续按职责闭包复核。

不进入人工拆分清单的生成文件：

- `cyc/grounding/primitive_types.py`（2,111 行）：只修改 `generate_basictype_ops.py` 后重新生成。
- `cyc/codegen/unicode_grapheme_data.py`（1,079 行）：只修改生成器或 Unicode 权威输入后重新生成。

验收：每个超过阈值的文件都有“拆分”或“保留”的书面结论；保留项记录真实闭包、所有权或生成来源证据。

### PRE-010：拆分超长函数和宽 gate 脚本

AST 审计发现 254 个函数/方法超过 100 行。先处理同时具有多种变化原因、宽状态修改或嵌套控制流的方法。

首批候选：

- [x] `cyc/codegen/list_container_instruction_dispatch.py::_emit_list_container_instr`（480 行）：已按八个 opcode family 拆为 module-level emitter，入口仅保留 dispatch。
- [x] `cyc/codegen/container_cleanup_container_destructors.py::_container_dtor_for_type`（457 行）：已拆为 ABI projection 与 wrapper emission，入口降至 49 行。
- [x] `cyc/mir/exception_catch_body_analysis.py::_zero_cost_catch_body_supports_fast_path`（317 行）：已抽出 context 构造、loop registration、嵌套语句语法分派与分支 helper，入口降至 52 行。
- [x] `cyc/mir/exception_try_except_unwind_analysis.py::_try_except_may_unwind_in_zero_cost_context`（313 行）：已拆为 try/catch body 扫描、单语句判定和调用 unwind helper。
- [x] `cyc/mir/list_index_loops.py::_lower_list_index_loop`（306 行）：已拆为状态准备、prologue、condition、body、step 和 metadata helper；保持 list callable metadata、target binding restore 与 loop cleanup 语义。
- [x] `cyc/mir/exception_try_shape_analysis.py::_try_supports_zero_cost_fast_path`（约 300 行）：已抽出 special-form/context 初始化、body thrown-summary、nested-statement 扫描与 catch clause；总控降至 77 行。
- [x] `cyc/mir/match_control_flow.py::_lower_variant_subset_binding_value`（133 行）：将单 variant case 的解包、重包、写回与 merge 跳转抽为独立 emitter；tag dispatch、trap 和 ownership metadata 顺序保持不变。
- [x] `typeflow/engine_sequence_methods.py::_infer_builtin_method`（约 790 行）：按 search/pop/dict/views/contains/set/mutator/sort/clear
  九个真实职责 helper 拆分，保留原有分派顺序和 `dict.pop` 回落路径。
- [x] `typeflow/engine_stop_iteration_prefix.py::_apply_stop_iteration_prefix_effects_inner`（358 行）：按 call/method/invoke/constructor、condition/operator、index 和 subexpression helper 拆分；各 helper 通过显式局部 host contract 绑定协作者，保留递归环境传播。
- [x] `typeflow/engine_builtin_method_facts.py::_update_static_builtin_method_fact`（456 行）：按已知 list、list prefix、set、dict 与 clear 事实更新拆分，根入口降至 29 行。
- [x] TypeFlow summary/builtin 其余大方法已完成职责复核：summary iteration、named/type-object effects、StopIteration
  carrier/method layer、method values 与 identity refinement 均已按真实闭包拆分；当前按 `summary`/`builtin`/`method`/
  `call`/`stop_iteration` 路径审计，剩余超过 100 行的函数仅为已有单一职责 helper，不再存在未拆分的多职责总控。
- [x] `typeflow/engine_stop_iteration_carriers.py::_expr_may_raise_stop_iteration` 已将 Call/MethodCall/Invoke/NewObject/PlacementNew 的参数 carrier 与目标分派抽为独立 helper，主入口由 183 行降至 103 行；保留 kwstar 包装、短路顺序和 constructor/method/invoke 风险查询。
- [x] `typeflow/engine_expected_expression.py::_infer_expr_for_statement_with_expected` 已将 lambda/local function、引用/deref、typeof 与带期望类型构造的特殊形态抽为 `_infer_expected_special_form`，主入口由 175 行降至 115 行；保留 expected annotation、递归环境和 allocation-site contract。
- [x] `typeflow/engine_callable_stop_iteration.py::_method_call_may_raise_stop_iteration` 已将 builtin method 归一化、只读判定与 iterable-consumption 风险抽为独立 helper，主入口由 174 行降至 156 行；保留 builtin fallback、TypeFlowError fail-closed 与用户方法分派顺序。
- [x] `typeflow/engine_binary_effects.py::_apply_membership_effects` 已将 sequence/iterator protocol effects 抽为 `_apply_protocol_membership_effects`，主入口保留 lazy/builtin/ref 分派、`stop_iteration_only` 分支和环境 join 顺序。
- [x] `typeflow/engine_method_effects.py::_apply_positional_builtin_effects` 已将 builtin mutation 的 StopIteration-only 与普通 mutation effects 抽为独立 helper，保留 readonly fallback、sort key/reverse、iterable consumption 和 static fact 更新顺序。
- [x] `typeflow/engine_iterable_consumption_effects.py::_apply_iterable_consumption_effects` 已将 sequence/iterator protocol consumption effects 抽为 `_apply_protocol_consumption_effects`，保留 lazy/builtin/ref-like 分派、stop-iteration-only 分支和环境 join 顺序。
- [x] `typeflow/engine_method_values.py::_infer_method_call_for_type` 已将 positional class-layer method dispatch 抽为 `_infer_positional_method_layers`，保留 static/receiver overload narrowing、generic specialization、interface receiver 修正、readonly mutation 判定和 layer short-circuit 顺序。
- [x] `typeflow/engine_method_values.py::_infer_named_custom_method_for_type` 已将 named class-layer method dispatch 抽为 `_infer_named_method_layers`，保留 kwargs/positional expression 配对、static/receiver overload narrowing、generic specialization、interface receiver 修正和 layer short-circuit 顺序。
- [x] `typeflow/builtin_method_custom_effects.py::apply_named_custom_type_effects` 已按 static-method 与 receiver-method 两个真实职责 helper 拆分，入口降至 69 行；保留 overload narrowing、summary materialization、stop-iteration 过滤和 layer short-circuit 顺序。
- [x] `typeflow/engine_method_effects.py::_apply_positional_custom_method_effects` 已复用统一 custom-method effect dispatcher，删除重复的 static/receiver summary 分派实现，入口降至 27 行；保持无 kwargs 调用的参数/表达式切片和 fallback 顺序。
- [x] `typeflow/engine_expression_dispatch.py::infer_expr` 已将 name/type-literal、构造调用、命名调用与 operator family 抽为显式 helper；保持原有 callback contract、表达式分派顺序和 ref/cref/effect 传播，入口由 187 行降至 156 行。
- [x] `typeflow/engine_named_call_effects.py::_apply_type_object_method_call_effects` 已将 type-object static method layer 遍历、
  泛型特化与 summary effect materialization 抽为显式 host collaborator；入口仅保留 builtin method normalization/fallback，
  保持 layer short-circuit、StopIteration-only 过滤和环境 join 顺序。
- [x] `typeflow/engine_callable_stop_iteration.py::_user_method_layers_may_raise_stop_iteration` 已将单个 receiver type 的
  用户 method layer 扫描抽为显式 helper；保留 builtin 失败回落、interface receiver 修正、候选特化和首个可抛出候选短路。
- [x] `typeflow/engine_membership_conditions.py::_refine_type_object_identity_condition` 已将 FieldAccess、IndexAccess、
  Deref、Name 四类 subject 的 identity refinement 抽为显式 helper；入口仅负责左右 operand target 解析和 `is`/`is not`
  分支交换。
- [x] `engine_summary_solver.py` 的 summary orchestration 与 `engine_lvalue_cleanup.py` 的 assignment/delete/escape/for-binding 协作者已改为显式局部 contract；对应单文件 BasedPyright `0/0`，精准回归分别为 `169 passed / 54 subtests` 与 `197 passed`。
- [x] `engine_binding_facts.py` 的 type/object/hasattr refinement、parameter write/delete/escape effect 协作者已改为显式局部 contract；单文件 BasedPyright `0/0`，精准回归 `107 passed / 8 subtests`。
- [x] `typeflow/fixture_writes.py` 的 effect/delete/return-field payload 已改为显式 `dict[str, object]` mapping 边界；单文件 BasedPyright `0/0`，fixture summary/effect 精准回归 `158 passed / 54 subtests`。
- [x] `cy_hir_adapter_part_04.py`、`part_05.py`、`part_06.py` 的 HIR metadata/payload mapping 已收窄为显式 typed mapping/sequence，并补齐 `override` contract；三文件 BasedPyright `0/0`，HIR adapter 回归 `168 passed`。
- [x] `engine_initialization.py` 的 policy/index/session state、声明注册、class/interface lookup 与 storage validation 协作者已显式绑定并补齐状态类型；单文件 BasedPyright `0/0`，initialization/type-alias/inheritance/storage 精准回归 `37 passed / 3 subtests`。
- [x] `engine_summary_solver.py` 的 parameter delete join（definite/maybe 与 field/index child delete 合并）已迁入
  `summary_delete_join.py`；solver 仅保留显式 callback 装配与 summary iteration 顺序，递归求解入口不变。
- [x] `engine_summary_solver.py` 的 return-field write join（definite/maybe roots 与 summary union）已迁入
  `summary_return_field_writes.py`；通过只读 write-state contract 传递当前快照，保留 return-field materialization 顺序。
- [x] `engine_summary_solver.py` 的 nested index/field-index/contained write join 已迁入
  `summary_nested_writes.py`；solver 只传递 extraction/join callbacks，递归 summary convergence 入口保持不变。
- [x] `engine_summary_solver.py` 的 direct global/captured/field/index write 编排已迁入
  `summary_direct_writes.py`；root 仅组合 direct 与 nested state，不改变 effect join 顺序。
- [x] `engine_summary_solver.py` 的 convergence effect-state copy 已迁入 `summary_state_copy.py`；字段复制顺序与
  summary 数据布局保持不变。
- [x] `engine_summary_solver.py` 的 direct+nested summary write-state 组装已迁入
  `summary_write_state.py`；solver 仅保留阶段顺序，不改变字段布局。
- [x] `engine_summary_solver.py` 的单轮 CFG 分析、return 归一化、write/delete join、effect contract、
  return-field join 与 snapshot 组装已统一迁入 `summary_iteration.py`；solver 仅保留循环、收敛判断和状态安装。
- [x] `engine_summary_solver.py` 的 return/parameter metadata 初始化已迁入
  `summary_metadata.py`；root 仅装配 direct-return resolver callbacks。
- [x] `engine_summary_solver.py` 的 active-summary/effect-stack/CFG 分析上下文已迁入
  `summary_analysis.py`；root 仅传递显式 callbacks 与可变 session state。
- [x] `external_function_summary_phase.py` 的外部声明 metadata/effect 物化已迁入
  `external_summary_materialization.py`；phase facade 仅保留 typed host 转发。
- [x] `engine_summary_values.py` 的 summary object-id、contained-id 与 ref-target 映射已迁入
  `summary_return_mapping.py`；宿主仍负责 param-ref、lvalue 和 const materialization。
- [x] `engine_summary_values.py` 的 field/index/index-dynamic lvalue target 映射已迁入
  `summary_lvalue_mapping.py`；宿主仅保留 summary param-ref 与 const materialization。
- [x] `engine_summary_values.py` 的递归 AbstractValue/list-prefix const materialization 已迁入
  `summary_const_mapping.py`；宿主仅注入 value materialization callback。
- [x] `summary_delete_effects.py` 的 definite parameter-field delete 已迁为独立 helper；总编排保留
  delete phase 顺序与 lookup/ownership 语义。
- [x] `summary_field_index_writes.py` 与 `summary_index_field_writes.py` 的 definite/maybe 写入循环已按
  shape helper 拆分；入口仅保留顺序编排，保留删除屏蔽、unknown-index、ownership 与 join 语义。
- [x] `builtin_method_type_effects.py` 的 StopIteration-only sort/iterable effect 分支已抽为独立 helper；
  通用入口仅保留参数归一化与 mutation/readonly dispatch。
- [x] `engine_static_membership.py` 的 tuple/list/set、dict view 与 iterator membership 已按 family helper
  拆分；入口仅保留 unknown-const guard 和 family dispatch。
- [x] `engine_method_surface.py` 的内建属性白名单已按 sequence、mapping/set 与 string family helper 拆分；
  `_builtin_type_has_attr` 仅负责组合 family 结果。
- [x] `builtin_method_effect_orchestration.py` 的 receiver-specific builtin/custom effect 合并已迁入独立
  dispatch helper；入口仅保留 unknown/type-object/normalized-builtin 分支。
- [x] `engine_lazy_iterator_effects.py` 的 normal next 与 StopIteration-only next effect 已分为两个 helper；
  入口仅按模式选择职责路径。
- [x] `engine_field_assignment.py` 的 slice 与 tuple static index fact 更新已迁入独立 helper；通用入口仅保留
  slice/tuple/list/dict family 顺序。
- [x] builtin keyword signature 已独立为 type-object/字符串/序列/range/字典/集合 family helper，并保留原有优先级。
- [x] builtin sequence dispatch 已拆为 copy、字符串和 list mutation 三个职责 helper，未处理 sentinel 保持后续 analyzer 接管。
- [x] custom method summary effects 已迁入独立模块，保留 class-layer、泛型特化、receiver narrowing 和 summary join。
- [x] builtin attribute surface 已将静态容器/字符串/切片/iterator 白名单从宿主方法迁出。
- [x] callable cleanup gate reader 改为显式 `method_source`/源码参数 contract，消除增量 state 的 Protocol callable 不变性冲突。
- [x] destructor-policy schema 的首组三类 IR evidence 校验已统一到 typed `_validate_true_fields` helper，保留 fail-closed 错误前缀。
- [x] builtin expected-annotation family 已按字符串、序列/range、字典和集合拆为纯 helper，宿主只提供 element/key/value 查询。
- [x] container constructor dispatch 已按 tuple 与 list/set 两个 shape helper 拆分，保留静态 entries、dynamic sized iterable 和 ownership facts。

2026-10-01 TypeFlow summary-return field write closure：`engine_summary_solver.py::_solve_function_summary` 已将 definite/maybe return-field
writes、parameter/global/captured ownership roots 与 join 迁入 `_join_summary_return_field_writes`；收敛比较、effect contract 和 summary state
复制顺序保持不变。目标 compileall/Ruff/BasedPyright `0 errors`，TypeFlow 全集 `2129 passed / 383 subtests`。其余 parameter write
聚合与 next-summary assembly 仍留在总控，故本项继续保持未完成。

2026-10-01 TypeFlow summary parameter-delete closure：将 parameter delete/maybe-delete 的 direct、field、index、field-index、index-field 与
field-index-field 路径统一迁入 `_SummaryDeleteState` 和 `_join_summary_param_deletes`；effect inference 继续消费当轮 direct delete，summary
继续消费累积后的 definite/maybe sets。主求解函数 305→255 行，目标 BasedPyright `0 errors`，TypeFlow `2129 passed / 383 subtests`。

2026-10-01 TypeFlow summary parameter-write closure：将 global/captured、field/index/field-index/index-field/field-index-field 及 contained-field
的 definite/maybe write 聚合迁入 `_SummaryWriteState` 与 `_join_summary_writes`；return-field helper 改为消费状态对象，ownership roots 和
join 顺序保持不变。主求解函数 255→155 行，目标 BasedPyright `0 errors`，TypeFlow `2129 passed / 383 subtests`。
- [x] tools 中 300–541 行的单一 `run` / `validate` 方法已不存在；AST 复核未发现名为 `run` 或 `validate`
  的函数/方法，相关 gate 流程已由职责函数与显式 reader/validator 分片承载。
- [x] `external_lifecycle_prepare_07.py` 的七组模块生命周期 IR 检查初始状态已迁入独立
  `ExternalLifecyclePrepare07Checks` 工厂；阶段入口只负责安装状态与后续 probe 编排，fail-closed 默认值和可变字典隔离
  已由单元测试锁定；其余 gate `run`/`validate` 长方法仍待分批处理。

验收：提取的是命名明确的纯查询、策略对象或步骤方法；不得通过复制状态或增加宽 host 来“缩短”函数。

2026-08-15 批次证据：`list_index_loops.py` compileall、Ruff、BasedPyright（0 errors）通过；list/enumerate 精准 integration 2 passed；exception ABI residual audit 47 passed。随后 `exception_try_shape_analysis.py` 完成 special-form/context 初始化职责提取，并通过 compileall、Ruff、BasedPyright（0 errors / 0 warnings）、`test_mir_eh.py`（143 passed）和异常 integration（282 passed、35 subtests）。body/catch 扫描仍保留为下一职责批次，不宣称 PRE-010 全部完成。该批次未改变 `typeflow/`、`tools/`、生成代码或 LLJIT 子模块。

2026-09-28 PRE-010 增量：将 `exception_try_shape_analysis.py` 的 catch clause binding、payload view 和 catch-body cleanup
判定抽为 `_catch_clauses_support_zero_cost_fast_path`，补齐 `ExceptionFinallyHost` 静态契约；body/nested-statement 扫描
仍保留在主编排方法中。compileall、Ruff、BasedPyright 0 errors，MIR EH + exception integration `425 passed / 35 subtests`。

同日 try-body effect 增量：将 body effect 汇总、静态 thrown type 收集与 callable proof 推进抽为
`_try_body_thrown_names`，并登记 `ExceptionFinallyHost` contract；nested-statement shape 扫描仍留在主方法，未将
PRE-010 误报为完成。compileall、Ruff、BasedPyright 0 errors，MIR EH `143 passed`，exception integration
`282 passed / 35 subtests`。

2026-09-28 lexer base 规范增量：确认 `cyc/grammar/definition/CyLexerBase.py` 是手写 lexer base 而非生成目录，补齐模块/公共
函数文档与返回标注，将静默 OSError fallback 和 4 处 `hasattr` 状态初始化改为显式 helper。Ruff、compileall、highlight
单测通过；全量规范快照由 1,004 降至 976 条 finding。一次 scope integration 中的 const-eval 失败与本批 lexer 仅文档/状态
初始化改动无关，未纳入通过项。

2026-09-28 capability/AST optional-access 增量：将 `jit_backend` 的 LLJIT 方法存在性探测、profile snapshot 的可选
`params`/`members` 字段和 highlight parser context 的可选 `NAME`/`expr` 方法改为显式 try/Protocol 分支；动态
`hasattr` 已清零。目标 Ruff、compileall、JIT 58 passed / 40 subtests、profile/highlight 精准 5 passed；全量规范快照
降至 964 条 finding。highlight 的既存 parser-stub BasedPyright 属性错误仍登记为类型债务，未用 suppression 掩盖。

### PRE-011：清理宽异常捕获和动态访问边界

- [x] `tools/` 的宽异常已按命令执行、解析、外部工具边界分类，捕获具体异常并保留失败上下文；当前 broad exception 与 broad tool ignore 均为 0。
- [x] `typeflow/` 的 B009 等动态访问已改为显式字段、映射或协议；当前 dynamic getattr/hasattr/setattr 均为 0。
- [x] F821 未通过声明伪全局或 suppression 处理；动态 gate fragments 已改为显式输入对象，当前 Ruff/F821 与 coding-standard 对应类别均为 0。

验收：相关 Ruff 类别为 0；异常边界测试覆盖错误传播和 fail-closed 行为。

## 6. P3：文档、门禁和最终证明

### PRE-012：刷新过期重构计划与审计说明

- [x] 已更新 `syntax-unit-modularization.md` 的旧基线数字和阶段状态；历史下界保留，当前机器快照改由 2026-10-03 条目维护。
- [x] 已将当前稳定的 session/orchestrator/typed-host 边界合并回 `.codex/design/architecture.md`；历史过程记录与未完成架构库存仍保留在计划文档。
- [x] 更新 `.codex/review/compiler-review.md` 的路线、决策和最终验证证据。
- [x] 实现覆盖面和验证结论已同步更新 `.codex/review/grammar-implementation-audit.md`。
- [x] 已核对 `unimplemented-requirements.md`：UR-001 至 UR-005 仍作为独立产品功能待办保留，未混入本次纯重构完成度。

### PRE-013：只在全部批次结束后运行一次最终全量门禁

- [x] `python -m compileall -q cyc typeflow tools`
- [x] 全部手写 Python 的 Ruff 为 0 findings；生成文件只执行生成同步与最小 import/语法校验。
- [x] 全部手写 Python 的 BasedPyright 为 0 errors / 0 warnings；本轮 `basedpyright cyc typeflow tools` 分析 `1083` 个文件，`1043 errors / 4635 warnings` 全部来自 5 个生成 ANTLR/Unicode 文件，手写 `cyc`、`typeflow/`、`tools/` 未产生诊断；生成目录仍按 manifest 不计入人工类型债务。
- [x] `cyc/grammar/lexer.py` 的 4 个未注解异常字段与 4 个 implicit override 已完成显式类型/`@override` 收口；目标 BasedPyright/Ruff/compileall 全绿，解析回归 `112 passed`。
- [x] `cyc/mir/tuple_membership.py` 剩余 2 条 protected-use 已补充窄 host contract 说明并清零；目标 BasedPyright/Ruff/compileall 与 lower/exception 精准回归通过。
- [x] Python coding standard、dependency、feature-import policy 全绿。
- [x] 完整 `tests/unit` 单次全绿重跑：`4590 passed / 2151 subtests passed in 0:26:06`；仅有既有 `PytestCollectionWarning`（`tests/unit/test_codegen_ir_factory.py:383`）。
- [x] 相关 integration：scope、ref、container、sequence、vref、exception、TypeFlow、constant evaluation；完整 `tests/integration` 通过 `1738 passed / 213 subtests passed in 0:10:09`，此前 MIR EH、container、sequence iterator、exception 为 `614 passed / 35 subtests`，TypeFlow unit 分片为 `2388 passed / 587 subtests`。
- [x] callable storage、zero-cost EH、payload ownership、cleanup、copy/destroy/assignment/return 回归；收尾组合门禁通过 `1378 passed / 73 subtests passed in 0:11:01`。
- [x] codegen EH、LLVM IR verifier、LLJIT/native C ABI 和 provider surface audit；收尾组合 integration 通过 `145 passed / 174 subtests passed in 0:05:14`，另有 `PYTHONPATH=lljit/src python -m pytest -q lljit/tests` 的 `242 passed`。
- [x] `PYTHONPATH=lljit/src python -m pytest -q lljit/tests`。
- [x] `git diff --check`，并确认无生成物、缓存、调试代码、无关格式化或用户文件混入。

## 7. 推荐执行顺序

1. **简单批量项**：PRE-001 已完成；当前恢复 PRE-002 的 `typeflow`/`tools` 类型边界和 gate facade 批次。
2. **门禁补强**：PRE-003、PRE-007，让后续重构不能重新引入同类问题。
3. **明确阶段问题**：PRE-005、PRE-006。
4. **特殊结构项**：PRE-004，依次处理 HIR、MIR、codegen composition root。
5. **真实职责拆分**：PRE-008、PRE-009、PRE-010、PRE-011。
6. **一次最终证明**：PRE-012、PRE-013。

每个职责批次内部只跑 import/compileall、Ruff、BasedPyright、结构测试和最窄行为测试；批次闭合后跑一次对应 integration。全部批次完成后再执行 PRE-013，避免重复长测。

2026-08-15 简单规范收口批次：修复 compiler scope 余下 36 条超长行和 1 条动态 `getattr`，
并清理同批次暴露的导入顺序/未使用导入；异常 ABI residual 审计测试中的 Protocol 契约声明不再
被误判为重复实现。当前 compiler coding-standard strict 为 516 modules / 0 findings，未因此
改变 `typeflow/`、`tools/`、生成文件、LLJIT 子模块或结构性 PRE-004/PRE-007/PRE-009/PRE-010
库存状态。

2026-08-15 最终收口口径：用户要求优先结束本轮，因此次要结构债务暂不继续修改。保留的核心待办为
`TypeInferrer`/`MirLowerer`/`LLVMCodeGen` 完整 session/collaborator 解耦、PRE-010 body/catch 扫描和
其余超长函数，以及 PRE-013 一次性全量门禁。`typeflow/`
和 `tools/` 的规范债务已恢复处理；剩余项目都已在本文件和 review 审计中登记，并按批次验证。

2026-08-15 结构门禁补强：三大 composition root 的 BasedPyright 已为 0 errors / 0 warnings；IR factory
provider helper、host contract 和 builder 返回值已统一，核心结构测试与 codegen IR factory 测试通过。
`cyc` 全量 BasedPyright 仍有 5,683 errors / 16,762 warnings，属于后续独立类型债务批次，不能以根类
0/0 代替全量完成证明。

2026-09-27 deferred 收口批次：对 `typeflow` 20 个高密度编号分片执行 100 字符行宽格式化，
并将 fixture 分片按职责重命名为 `fixture_state`、`fixture_nodes`、`fixture_effects`、
`fixture_writes`、`fixture_runner`；跨分片改用公开别名 contract，旧编号生产引用为 0。
`compileall`、Ruff、`tests/unit/test_typeflow.py`（2,129 passed / 383 subtests）通过；全仓
coding-standard 快照由 4,788 降至 4,072。剩余 engine 私有分片、TypeFlow Any/类型债务、tools
宽异常与最终全量 BasedPyright/ABI/LLJIT 门禁仍登记为未完成，不把本批次误报为最终收口。

同日 tools deferred 批次：对 gate schema、callable/external lifecycle、LLJIT/typeflow report 的 13 个
高密度模块执行 100 字符行宽格式化；compileall、Ruff、优化 gate（2 passed / 46 subtests）和完整
LLJIT backend audit（60 passed / 2 subtests）通过，全仓快照由 4,072 降至 4,015。tools 宽异常、
动态边界、类型债务和最终全量门禁仍保持未完成记录。

2026-09-28 TypeFlow control family 批次：将 7 个 `_engine_control_part_*` 分片按 CFG、statement
transfer、expected expression/index-call/method/predicate/pattern 职责重命名，`TypeFlowEngine` 改为
继承公开职责类，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests
通过；全仓快照由 4,015 降至 3,895。开放式 mixin `self` 的 BasedPyright 354 errors / 1,061 warnings
仍是后续 session/host contract 待办，未用 suppression 掩盖。

同日 TypeFlow core family 批次：将 2 个 core 编号分片按 initialization 与 analysis orchestration
职责重命名，`TypeFlowEngine` 继续保持原 MRO 与公开入口。compileall、Ruff、TypeFlow 2,129 passed /
383 subtests 通过；全仓快照由 3,895 降至 3,868。其余 engine family 私有导入及开放式 mixin 类型债务仍未完成。

同日 TypeFlow types family 批次：将 9 个 types 编号分片按 symbol resolution、class/interface relations、
interface validation、function keys/specialization、assignability、coercion 和 widening policy 职责重命名。
旧编号生产引用为 0；compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓快照由 3,868
降至 3,754。engine 剩余私有 family 与开放式 mixin 类型债务仍未完成。

同日 TypeFlow bindings family 批次：将 13 个 bindings 编号分片按 assignment、field/sequence/string/set
mutation、reference/lvalue cleanup、literal/pattern、callable 和 invoke 职责重命名，旧编号生产引用为 0。
compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓快照由 3,754 降至 3,649。engine
剩余私有 family、开放式 mixin self 类型债务与最终全量 gate 仍未完成。

同日 TypeFlow expression family 批次：将 11 个 expression 编号分片按 dispatch/inference、call argument
projection、iterable/numeric/fixed builtins、expected types、generic expected binding、iterator/unpack
和 conditional/boolops 职责重命名，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed /
383 subtests 通过；全仓快照由 3,549 降至 3,394。engine 剩余私有 family、开放式 mixin self 类型债务与
最终全量 gate 仍未完成。

同日 TypeFlow builtins family 批次：将 19 个 builtins 编号分片按 kwargs、sequence/primitive/allocation、
iterable/map/filter、container constructors、type-object、static facts、call/method effects 等职责重命名，
旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓快照由 3,151 降至
2,881。engine 仅剩 stop-iteration/values 等私有 family、开放式 mixin self 类型债务与最终全量 gate。

同日 TypeFlow refinement family 批次：将 16 个 refinement 编号分片按 method dispatch/surface、condition/access/
membership、patterns、binding facts、operators/effects、static results、numeric comparisons、builtin kwargs
职责重命名，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓快照由
3,394 降至 3,151。engine 剩余私有 family、开放式 mixin self 类型债务与最终全量 gate 仍未完成。

同日 TypeFlow values family 批次：将 15 个 values 编号分片按 callable/index、dict/sequence/slice、
reference/iterator、placement、variant/type reflection、pattern/field/method value 职责重命名，旧编号生产
引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓快照由 2,881 降至 2,678。
engine 仅剩 stop-iteration family、phase/private host 边界、开放式 mixin 类型债务与最终全量 gate。

同日 TypeFlow stop-iteration family 批次：将 12 个 stop-iteration 编号分片按 carrier/call、lazy iterable
consumption、bool reduction、static membership effects、callbacks、expression/callable detection 职责重命名，
旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓快照由 2,678 降至 2,516。
engine 仅剩 phase/private host 边界、开放式 mixin 类型债务与最终全量 gate。

同日 TypeFlow engine model contract 批次：将 `_engine_model.py` 提升为公开 `engine_model.py`，并统一 89 个
TypeFlow 模块的导入边界，消除 `typeflow.engine` 对私有 model module 的反向依赖；全仓快照由 2,516 降至 2,428。
compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；phase/private host、开放式 mixin 类型债务与最终
全量 gate 仍保留为后续项。

同日 TypeFlow/tools 简单规范批次：对 `typeflow/` 与 `tools/` 共 272 个手写模块执行 Ruff format，并自动修复
85 个可机械 lint 问题；修复 `typeflow_method_dependency_audit` 对已重命名职责模块的漏扫，使当前树恢复
2,478 passed / 587 subtests 的相关单测全绿。全仓 coding-standard 快照由 2,428 降至 2,212；剩余主要为
tools/typeflow/cyc 的 Docstring、动态边界、私有导入与高风险类型/职责迁移，不在本批次用格式化掩盖。

同日 TypeFlow shared contract 批次：将 `engine_constants` 的 19 个跨模块 marker/primitive 集合提升为显式
公共导出，并将被多个 feature 使用的 19 个无状态 helper 从 `_engine_helpers.py` 迁入 `engine_helpers.py`，补齐
中文 API Docstring；保留仅模块内使用的 summary/target helper 为私有。compileall、Ruff、TypeFlow
2,131 passed / 383 subtests 通过；全仓快照由 2,212 降至 2,057。

同日 tools gate Docstring 批次：为 86 个工具模块补齐模块职责 Docstring，并为重复的 gate `run`/`validate`/
`main` 入口补齐中文参数和返回契约；不改变 gate 状态结构、CLI 退出码或审计扫描路径。compileall、Ruff、
规范审计相关单测 39 passed；全仓快照由 2,057 降至 1,850。剩余工具私有模块导入、Any、动态访问和长行继续
按职责边界处理。

同日 TypeFlow CFG/adapter contract 批次：将 3 个 CFG builder 与 10 个 Cy HIR adapter 编号分片改为公开职责
模块和 collaborator 名称，补齐 fragment `__all__`，保持 `CFGBuilder`/`CyHIRAdapter` 的 MRO 与方法顺序。
compileall、Ruff、TypeFlow/adapter/bridge 相关单测 2,343 passed / 383 subtests 通过；全仓快照由 1,798 降至
1,772。

同日 TypeFlow bridge/domain/session contract 批次：将 Cy bridge、incremental session、domain fragments、builtin/
summary phases 改为公开职责模块和 collaborator 名称；shared summary identity、variant candidate、CFG exception
route、incremental sentinels 与 adapter primitive helper 均提升为显式 contract，并补齐 fragment `__all__`。
compileall、Ruff、TypeFlow/bridge/module 相关单测 2,171 passed / 383 subtests 通过；全仓快照由 1,772 降至 1,701，
TypeFlow cross-module-private findings 已清零。

同日 TypeFlow HIR metadata boundary 批次：新增 `adapters.metadata.optional_attribute` 作为唯一外部 HIR
动态字段读取边界，将 adapter 分片和 Cy bridge 的 48 次重复 `getattr` 收敛到该 helper；CFG edge 已改用明确字段
访问，并补齐 boundary 类型与中文约束说明。compileall、Ruff、TypeFlow/adapter/bridge/fixture 相关单测
2,351 passed / 587 subtests 通过；当前快照为 865 个模块、1,625 findings，TypeFlow dynamic-getattr findings 已清零。

同日 tools deferred 类型边界批次：将 `tools/` 中 79 个仅用于容器/结果标注的 `typing.Any` 统一收窄为 `object`，不改变
gate、exception ABI、LLJIT/native IR 或报告运行逻辑；`compileall`、tools Ruff 和规范/依赖/feature 相关 39 个单测通过。
全仓手写 coding-standard 快照由 865 个模块、1,625 findings 降至 865 个模块、1,546 findings。剩余 4 个 `cyc/` Any、
tools 私有模块/符号导入、动态访问、外部私有写入、长行和 composition-root/最终全量门禁继续登记为未完成。

同日 tools compiler-gate 模块边界批次：将 compiler gate 的顶层模块以及 `schema`、`steps` 两个职责包从私有
`_compiler_gate_*` 路径提升为 `compiler_gate_*` 公开职责模块，统一生产代码、测试和动态 step/schema loader 的导入路径。
保留 gate facade、summary schema、CLI 和测试 patch seam；compileall、tools Ruff、模块导入探针和 gate 边界结构测试
（3 passed / 57 subtests）通过。全仓快照由 1,546 降至 1,511；剩余私有符号导入、其他工具 family 的私有模块导入、
动态访问和最终全量门禁仍未完成。

同日 tools LLJIT audit 模块边界批次：将 `_cy_lljit_*` audit、migration、producer、status 职责模块提升为
`cy_lljit_*` 公开路径，统一 audit facade、CLI、测试和 status 导入；不改变 migration inventory、producer IR
surface、capability blocker 或 native/LLJIT 输出。compileall、模块导入探针和 `test_cy_lljit_backend_audit.py`
与 `test_main_lljit_status.py`（69 passed / 2 subtests）通过；全仓快照由 1,511 降至 1,481。剩余 exception ABI、
TypeFlow report/gate 及其他 tools family 的私有模块/符号边界仍未完成。

同日 tools exception-ABI 模块边界批次：将 exception residual audit、Cy ABI audit、policy/model/scanning/summary
以及 payload guard policy 从 `_exception_*` 私有路径提升为公开职责模块，统一 residual CLI、测试和 gate 导入。
保留 residual 分类、legacy boundary policy、payload escape guard 和 zero-cost EH 判定；compileall、目标 Ruff、
`test_exception_abi_residual_audit.py`（47 passed）通过；全仓快照由 1,481 降至 1,461。剩余 TypeFlow report/gate、
其他 tools family 私有模块/符号导入、动态访问和最终全量门禁仍未完成。

同日 tools TypeFlow gate/report 模块边界批次：将 TypeFlow gate model/runner 与 report analysis/CLI/core/embedded/
summary 从 `_typeflow_*` 私有路径提升为 `typeflow_*` 公开职责模块，统一 gate、semantic report facade 和测试导入；
修复批量路径替换中暴露的测试 sidecar 私有字段引用，未改变 HIR report metadata。compileall、目标 Ruff、TypeFlow
gate/method-dependency/bridge/adapter 相关测试（TypeFlow adapter 167 passed）通过；全仓快照由 1,461 降至 1,450。
剩余 12 条其他 tools 私有模块导入、80 条私有符号导入、动态访问和最终全量门禁仍未完成。

同日 tools adhoc audit 与 TypeFlow report contract 批次：将唯一剩余 tools 私有模块 `cyc_adhoc_audit` 提升为公开
职责模块；将 TypeFlow report 跨模块使用的 exception/function/summary helper 从私有名称提升为显式公开 contract，
补齐对应 `__all__`。`compileall`、目标 Ruff、TypeFlow gate + adhoc audit 25 passed 通过；全仓快照由 1,450 降至
1,449。tools 私有符号导入、compiler/LLJIT/exception family 的内部 helper、动态访问与 composition-root 解耦仍未完成。

同日 tools/compiler helper contract 批次：将 LLJIT scanner/status blocker、exception ABI Cy-file audit、compiler gate
evidence/schema helper 以及 `cyc.compiler.run_post_inference_hir_passes` 提升为跨模块公开 contract，补齐新公开函数
Docstring 与 `__all__`；tools 范围的跨模块私有模块/符号导入已清零。compileall、tools Ruff、compiler gate 3 passed /
57 subtests、exception/typeflow/adhoc 72 passed、LLJIT audit/status 69 passed / 2 subtests 通过；全仓快照由 1,449
降至 1,401。剩余 15 条 cyc 私有模块导入、32 条 cyc 私有符号导入、动态访问/外部私有写入、长行、composition-root
解耦与最终全量门禁仍未完成。

同日 tools MIR exception/primitive boundary 批次：将 primitive gate 的终结符读取改为显式
`MirInvokeTerminator` 类型判断；exception ABI summary 改为直接消费 `MirModule`/`MirFunction` 公共字段，并收窄
Cy-file audit 的 MIR 返回类型，移除 12 条工具侧动态 `getattr`。compileall、目标 Ruff、exception ABI unit
65 passed；全仓手写 coding-standard 快照由 865 个模块、1,401 findings 降至 865 个模块、1,389 findings。
callable-storage gate 的兼容性动态边界、AST 坐标读取、cyc 主线规范债务、composition-root 解耦和最终全量门禁仍登记为
未完成，不在本批次误报为完成。

随后完成 `cyc.vref_abi` 规范批次：为 27 个公开 vref/type-object ABI 符号构造函数补齐中文 contract 文档，并拆分
该模块 4 条超长行；未改变任何符号命名、哈希或 ABI 结果。compileall、目标 Ruff、vref/codegen 单测 21 passed /
16 subtests 通过；全仓手写 coding-standard 快照由 865 个模块、1,389 findings 降至 865 个模块、1,357 findings。
其余 `cyc` 公共 API 文档、类型标注、动态边界和 composition-root 解耦仍未完成。

随后完成 grounding contract 批次：为 `GroundingSpace`、grounded function kind/policy/purity 及 registry 查询函数补齐
中文 contract 文档，并为 `GroundedFunction.__post_init__` 补充返回标注。期间发现公开化 compiler helper 使旧
integration patch seam 失效，已恢复 `_run_post_inference_hir_passes` 兼容包装并让主编译路径继续经过该 seam；未改变
公开 helper、grounding 解析或 primitive ABI 行为。compileall、目标 Ruff、optimization grounding/inline 精准测试
23 passed / 3 subtests；全仓手写 coding-standard 快照保持 865 个模块、1,340 findings，公共文档库存继续下降。

同批验证还修复了 `cyc.main` facade 对旧 integration seam 的兼容暴露：重新导入
`_discover_import_source_paths` 与 `_discover_direct_import_source_paths`，保留 dependency-source sidecar 的
直接/传递发现行为。相关 optimization/dependency-source 精准测试最终为 25 passed / 3 subtests。

随后完成 profiler contract 批次：为 `CompilerProfileConfig`、真实/空 profiler 及 stage/event/snapshot/artifact/finish
入口补齐中文文档和缺失类型标注，拆分 profiler 输出路径中的超长行；保留 profiling JSON schema、阶段错误记录和
snapshot/artifact 文件布局。compileall、目标 Ruff、profile JSON snapshot 精准测试 1 passed；全仓手写
coding-standard 快照由 865 个模块、1,326 findings 降至 865 个模块、1,301 findings。snapshot helper 私有模块边界、
`typing.Any` 及 broad exception 仍登记为后续项。

随后完成 LLJIT adapter contract 批次：为 Cy-facing options/result/report、profiler seam 和 native module capability
定义结构化 Protocol；runtime source metadata 与 EH probe 改用显式字段，保留缺失 capability 的 fail-closed 行为，
不改变 LLJIT/native ABI 或 EH 结果。compileall、目标 Ruff、LLJIT capability/EH 精准回归 75 passed / 37 subtests；
全仓手写 coding-standard 快照由 865 个模块、1,276 findings 降至 865 个模块、1,252 findings。loader capability
hasattr 边界、宽异常和工具 ignore 仍登记为后续项。

随后完成 `cyc.lljit_loader` protocol 文档批次：为 native loader 与 IRBuilder probe protocol 补齐中文方法契约，
保留 workspace/site-package 选择、native C ABI 所有权解码和模块清理行为。compileall、目标 Ruff、loader unit 6
passed；全仓手写 coding-standard 快照由 865 个模块、1,252 findings 降至 865 个模块、1,248 findings。loader
包版本/文件路径 capability 检测仍作为显式兼容边界登记。

随后完成 syntax/highlight contract 批次：为高亮错误/token/symbol 模型、ANTLR declaration/use listener 回调及 CLI
入口补齐中文文档，拆分 15 条超长行，并把 JSON 输出从动态 `__dict__` 改为显式字段序列化；未改变 parser walker、
模块符号索引或错误响应 schema。compileall、目标 Ruff、`test_highlight.py` 1 passed；全仓手写 coding-standard 快照
由 865 个模块、1,248 findings 降至 865 个模块、1,200 findings。ANTLR 动态 visitor 边界、`typing.Any` 和 CLI 宽异常
仍登记为后续项。

随后完成 lexer facade contract 批次：为 `LexerError`、`ParseError` 与 ANTLR `ErrorListener` 回调补齐中文文档、
参数/返回标注，并保持非致命 parser diagnostics 的忽略行为；`parse()` 返回类型明确为 parser module context。
compileall、目标 Ruff、lexer/parse smoke 通过；全仓手写 coding-standard 快照由 865 个模块、1,200 findings 降至
865 个模块、1,183 findings。

随后完成 compiler/runtime-policy contract 批次：为 `CompileError`、compiler profiler protocol、TypeFlow return gate
参数与 bridge 错误边界补齐显式契约；为 native runtime symbol 检查模型与 policy profiler 补齐文档和类型，拆分该模块
10 条超长行。compileall、目标 Ruff、support runtime/TypeFlow gate 精准回归 40 passed / 8 subtests；全仓手写
coding-standard 快照由 865 个模块、1,183 findings 降至 865 个模块、1,163 findings。

随后完成 CLI facade contract 批次：为 `run_file`、`emit_ir`、`build_file`、`main` 补齐中文文档和 profile 配置类型，
拆分命令用法与链接调用长行；验证发现旧 integration 仍直接导入 dependency-source helper，已通过模块级兼容 alias
保留直接/传递 sidecar seam，未把私有别名继续列入 `__all__`。相关旧 seam/profile 精准测试 3 passed；全仓手写
coding-standard 快照由 865 个模块、1,163 findings 降至 865 个模块、1,144 findings。`cyc.main` 剩余私有依赖
模块导入仍登记为后续解耦项。

随后完成 support facade contract 批次：新增最小 `_SupportProfiler` protocol，为 support linking、JIT 执行、native
artifact 入口补齐中文文档和 profiler/linker 参数标注，拆分 7 条超长行；保留 LLJIT/native IR、zero-cost EH、
runtime symbol policy 和 build artifact 行为。compileall、目标 Ruff、support runtime policy/LLJIT 精准回归
39 passed / 43 subtests；全仓手写 coding-standard 快照由 865 个模块、1,301 findings 降至 865 个模块、1,276
findings。私有 artifact facade 导入、动态 capability 读取和宽异常边界仍未完成。

同日 TypeFlow summaries family 批次：将 10 个 summaries 编号分片按 call/effect、argument completion、function
candidate、summary solving、declared effects、materialization、writes 和 joins 职责重命名，旧编号生产引用为 0。
compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓快照由 3,649 降至 3,549。engine 剩余私有
family、开放式 mixin self 类型债务与最终全量 gate 仍未完成。

### 2026-09-28 callable-storage gate source-probe 收口

- 修正门禁在模块化源码聚合后取到 Protocol stub、旧函数名和过窄单行匹配的问题：新增实现方法提取器，改用实际 `reject_legacy_callable_value_generation()` contract，按 `variable.callable_storage_abi` 与多行 `isinstance` 结构检查 MIR layout，并从 LLVM type owner 检查 variant member helper。
- 不修改生产 codegen、MIR storage ABI、zero-cost EH、payload ownership 或 cleanup；仅修正 gate 证据读取，避免把已存在的实现误报为失败。
- 验证：compileall、Ruff；`callable_storage_abi_guard_summary()` 现为 `passed=True` 且 0 个失败项；`test_compiler_runtime_optimization_gate.py -k 'callable_storage_abi_guard_summary or callable_storage_abi'`：4 passed / 91 deselected。
- 剩余工作集中为 PRE-004 完整 session/collaborator 解耦、PRE-009/010 其余大模块与长函数、全量规范快照（当前仍为 714 条 finding）及 PRE-013 最终全量/LLJIT/native ABI 验证。

## 8. 非目标与风险控制

- 不因 mixin 数量或文件长度单独判定设计失败；以签名冲突、状态所有权、变化原因和依赖方向为证据。
- 不修改 ANTLR、生成 registry、Unicode 数据或 `support.ll` 的生成产物；应修改权威来源并重新生成。
- 不改变语言行为、公共 API、MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR 边界。
- 容器、class value、引用、variant 和 callable 的任何结构修改，都必须覆盖 copy、destroy、assignment、return 和异常 cleanup。
- 不用兼容 property、动态属性、宽 `Any`、service locator 或 suppression 掩盖未完成的边界迁移。

### 2026-09-28 收口批次补充

- 已完成 CLI 私有模块边界收口：`main_dependencies`、`main_models`、`main_options`、`main_status` 提升为公开职责模块。
- 旧 `_main_*` 路径保留为显式兼容转口；主 CLI 改用公开 contract，未改变 dependency-source sidecar、profile 或 build/IR 行为。
- 本批验证：compileall、目标 Ruff、dependency-source/profile 精准集成测试 3 passed。
- 全量规范快照：869 个模块、1,131 条发现；相对本批前 1,144 条减少 13 条。跨模块私有模块导入由 11 条降至 5 条，私有符号导入由 33 条降至 25 条。
- 按用户要求，剩余大拆分、composition-root mixin、长函数和最终全量 ABI/LLJIT 门禁暂不在本次快速收口中处理，继续作为未完成项记录；`typeflow/` 与 `tools/` 已允许处理，但仍以低风险 contract/边界修复为主。

### 2026-09-28 build/support/profile contract 批次

- 已将 build backend models/helpers、support artifacts、profile snapshots 提升为公开职责模块；旧 `_build_backend_*`、`_support_artifacts`、`_profile_snapshots` 路径保留兼容 shim。
- 主 CLI、support、profiler 和 dependency-source 编排改用公开 contract；同时公开 `build_hir`、`cy_cache_root` 与 overload metadata 准备入口，清零当前全量审计中的跨模块私有模块/符号导入。
- 保留 LLJIT/native artifact、dependency sidecar、profiling JSON schema 和旧 patch/import seam；共享 library linker capability 参数补齐并通过既有行为测试。
- 本批验证：compileall、目标 Ruff、build backend/build emit/build CLI 42 passed、profile/exception/dependency 精准测试 49 passed；全量规范快照为 873 个模块、1,053 条发现。
- 剩余主要为长行、动态访问、宽异常、外部私有状态写入、少量生成代码排除项，以及 composition-root 解耦和最终全量 gate；不将本批误报为整体完成。

### 2026-09-28 typeflow/tools 规范收口批次

- 已恢复处理此前暂缓的 `typeflow/` 与 `tools/`：对 259 个手写 Python 模块执行 Ruff 100 列机械格式化，并补回 `cyc.main._parse_common_args` 旧兼容入口。
- 验证：`compileall typeflow tools`、Ruff 全目录通过；筛选的 TypeFlow/compiler-gate/exception-ABI/LLJIT 单测 `2467 passed, 2086 deselected, 616 subtests passed`。
- 当前全量规范快照为 873 个模块、1,035 条 finding；其中 `typeflow/` 仍有 122 条（119 长行、2 宽异常、1 动态 setattr），`tools/` 仍有 743 条（673 长行、34 外部私有状态写入、30 动态 getattr、4 宽异常、2 宽泛工具忽略）。这些属于后续特殊清理，不在本批次伪装为已完成。
- 仍不修改生成代码、`lljit/` 子模块；复杂 gate 私有状态、动态 AST 兼容访问和宽异常边界保留为人工 review 前的专项项。

### 2026-09-28 capability/dynamic-boundary 专项批次

- 将 build backend 的 linker capability、规划/静态 archive API 改为显式 LLJIT Protocol 与 `AttributeError` 兼容分支；support artifact 直接消费 `available` 字段。
- 将 support runtime、LLJIT loader 的 capability 探测、AST 审计位置读取和 TypeFlow return-gate 写回改为显式字段/Protocol 分支，保留旧 report 缺省字段和旧 loader seam。
- 验证：目标 Ruff、BasedPyright（相关模块 0 errors）、`build_backend`/`jit_backend`/`support_runtime_policy`/`lljit_loader`/TypeFlow bridge/adhoc audit 单测 `142 passed, 13 subtests passed`。
- 全量规范快照由 1,035 降至 1,004 条 finding（873 模块）；动态 setattr 已清零，动态 getattr/hasattr 继续集中在 profile snapshot、ANTLR/highlight、LLJIT capability 兼容和 callable-storage gate，外部私有 gate 状态与宽异常仍未完成。

### 2026-09-28 callable-storage probe boundary 收口批次

- 为 `LLVMCodeGen` 增加公开 `set_codegen_builder()`，将 callable-storage gate 中 codegen builder 私有状态写入改为显式 probe contract；保留 IR builder 生命周期与生成行为。
- 验证：目标 compileall、Ruff、BasedPyright 均通过；compiler runtime optimization gate 结构测试 `2 passed / 46 subtests`。
- 全量规范快照由 964 降至 939 条 finding；外部私有状态写入由 34 降至 9。剩余执行状态、HIR class map、LLVM type probe 注入，以及宽异常、长行和最终全量门禁仍登记为未完成。

### 2026-09-28 callable-storage state injection boundary 批次

- 为 `MirLowerer` 增加 `set_probe_function_state()`，为 `LLVMCodeGen` 增加 `register_hir_classes()` 与 `set_llvm_type_probe()`；callable-storage gate 不再跨对象写入 `_current_func`、`_current_block`、`_var_map`、`_hir_class_map` 或 `_llvm_type`。
- 验证：目标 compileall、Ruff、BasedPyright 通过；结构 gate `2 passed / 46 subtests`；callable-storage ABI `202 passed / 3 subtests`。
- 全量规范快照由 939 降至 927 条 finding，`external-private-attribute-write` 已清零。剩余动态 getattr、长行、宽异常、工具 ignore 与最终全量门禁继续登记为未完成。

### 2026-09-28 callable-storage dynamic access 收口批次

- 将 callable-storage gate 中对已建模 MIR storage metadata 的动态 `getattr` 改为明确字段访问，并把 legacy LLVM cleanup 的可选 `closed` capability 改为窄 `AttributeError` 分支。
- 验证：目标 compileall、Ruff、结构 gate `2 passed / 46 subtests`、callable-storage ABI `202 passed / 3 subtests`。
- 全量规范快照由 927 降至 909 条 finding；动态 getattr 由 65 降至 56。剩余动态访问主要集中在 profile snapshot、ANTLR/highlight parser 兼容边界和少量 gate payload，继续登记为专项项。

### 2026-09-28 highlight parser capability boundary 批次

- 将高亮模块对 ANTLR `symbol`、`getSymbol`、`children` 与 `type_name` 的可选访问改为显式 `AttributeError` 分支，保留 parser stub 缺字段时的兼容行为。
- 验证：compileall、Ruff、`test_highlight.py`（1 passed）通过；BasedPyright 仍仅剩该模块既有 parser-stub 属性错误，未新增错误。
- 全量规范快照由 909 降至 903 条，动态 getattr 由 56 降至 50；profile snapshot 与剩余 gate payload 动态边界继续登记为专项项。

### 2026-09-28 profile snapshot compatibility boundary 批次

- 在 `cyc.profile_snapshots` 建立 `_optional_attribute()` 单一兼容边界，将 HIR/MIR snapshot 的可选字段读取集中处理；callable-storage gate 的 `RecordingCodeGen` 改用明确 `MirVar` 类型与字段访问。
- 验证：compileall、目标 Ruff、结构 gate `2 passed / 46 subtests`、callable-storage ABI `202 passed / 3 subtests`。
- 全量规范快照由 903 降至 832 条，动态 `getattr` 已清零。剩余 112 条长行、15 处宽异常、6 处工具 ignore、3 处 `typing.Any`，以及 composition-root 解耦和最终全量门禁继续保留在待办。

### 2026-09-28 core backend/CLI line contract 批次

- 拆分 build backend helper、dependency IR regex、CLI usage、support artifact diagnostic 的超长行；不改变 regex、命令行示例或 linker 错误信息语义。
- 验证：compileall、目标 Ruff；build backend/build emit/JIT 单测 `79 passed / 5 subtests`。
- 全量规范快照由 832 降至 823 条，剩余长行主要集中在 tools/typeflow gate 脚本；宽异常、工具 ignore、少量 `Any`、composition-root 解耦和最终全量门禁仍登记为未完成。

### 2026-09-28 exception-ABI schema contract 批次

- 在 `tools/compiler_gate_schema/exception_abi.py` 提取统一 `_missing_field()` 错误构造，收敛重复 schema 校验文案并拆分剩余长字符串；不改变 gate 返回值或判定逻辑。
- 验证：compileall、Ruff、`test_exception_abi.py` `18 passed`。
- 全量规范快照由 823 降至 800 条；剩余 106 个长行模块主要位于其他 tools/typeflow gate schema，宽异常、工具 ignore、少量 `Any` 和 composition-root 解耦仍未完成。

### 2026-09-28 destructor-policy schema contract 批次

- 在 `tools/compiler_gate_schema/destructor_policy.py` 提取统一 `_missing_field()`，收敛 destructor-policy schema 的重复缺失字段错误构造；不改变 zero-cost cleanup/析构 IR gate 判定。
- 验证：compileall、Ruff；compiler runtime optimization gate 过滤测试 `14 passed / 665 subtests`。
- 全量规范快照由 800 降至 781 条；其余 gate schema 长行、宽异常、工具 ignore、少量 `Any`、composition-root 解耦和最终全量门禁仍登记为未完成。

### 2026-09-28 primitive-support schema contract 批次

- 在 `tools/compiler_gate_schema/primitive_support.py` 统一 primitive-support schema 的核心 object/array 缺失字段错误构造；不改变 grounding lookup、inline registry、numeric conversion 或 residual gate 判定。
- 验证：compileall、Ruff；primitive 相关 compiler-runtime gate `24 passed / 5 subtests`。
- 全量规范快照由 781 降至 779 条；其他 gate schema/steps 长行、宽异常、工具 ignore、少量 `Any`、composition-root 解耦和最终全量门禁仍未完成。

### 2026-09-28 TypeInferrer module orchestration 批次

- 将模块声明/类型别名预处理、显式协议检查与单态化函数追加从 `infer()` 抽为 `_infer_module_declarations()` 和 `_append_monomorphized_functions()`，保持声明顺序、runtime protocol cache 时点和递归单态化行为。
- 验证：Ruff、compileall、BasedPyright 0 errors；ref/typeflow bridge `48 passed`，semantic/protocol/generic rewrite `15 passed / 35 subtests`。
- 扩展结构组合测试中仍有一个既存 GenericCall MRO 断言失败；该失败不经过本次 `type_inference.py` 改动，继续作为独立结构债务登记。TypeInferrer 完整 semantic session/collaborator 解耦仍未完成。

### 2026-09-28 LLVMCodeGen module orchestration 批次

- 将 `generate()` 的 MIR metadata/类型与符号声明准备、module-level vref/type-object ABI index/manifest 发射拆为两个独立 helper，保留中间函数 body 发射阶段和三阶段顺序。
- 验证：Ruff、compileall、BasedPyright 0 errors；LLVM type/codegen identity/interface ABI `41 passed / 12 subtests`。
- 扩展结构组合测试中仍有一个既存 LLVMType host MRO 位置断言失败；该失败不经过本次 `generate()` helper 拆分，继续作为独立结构债务登记。完整 codegen session/collaborator 迁移仍未完成。

### 2026-09-28 MirLowerer module preparation 批次

- 将 `lower_module()` 的模块准备阶段抽为 `_prepare_module_lowering()`，集中安装 class/dependency/lifecycle/callable/vref 状态，并将该窄边界登记到 `FunctionLoweringHost`。
- 验证：Ruff、compileall、BasedPyright 0 errors；MIR/exception/ref/typeflow bridge 精准回归 `66 passed`。
- 仅完成模块准备职责闭包；声明 lowering、nested function、cleanup/EH 与 ownership 状态仍由完整 lowerer session 承担，未将 PRE-004 标记为完成。

### 2026-09-28 MirLowerer declaration lowering 批次

- 将顶层 function/class/protocol 与 namespace class 的 lowering 抽为 `_lower_module_declarations()`，并登记到 `FunctionLoweringHost`；保持模板跳过、imported dependency externalization、class/protocol 默认实现和声明顺序。
- 验证：Ruff、compileall、BasedPyright 0 errors；MIR/exception/ref/typeflow bridge 精准回归 `66 passed`。
- nested function/value 补集、module lifecycle、cleanup/EH 与 ownership session 仍未拆完。

### 2026-09-28 MirLowerer function-value/finalization 批次

- 将 nested function/value 补集去重、module lifecycle 函数追加、nested function 合并与 type-object ABI 表收尾分别抽为 `_lower_module_function_values()` 和 `_finalize_module_lowering()`，并登记 `FunctionLoweringHost` contract。
- 验证：Ruff、compileall、BasedPyright 0 errors；MIR/exception/ref/typeflow bridge 精准回归 `66 passed`。
- lowerer 的 cleanup/EH/ownership 状态仍由共享 session 持有，完整单一 owner 迁移仍未完成。

### 2026-09-28 typeflow/tools 宽异常边界批次

- 将 TypeFlow module initialization 的失败清理改为显式成功标志 + `finally`，避免宽捕获只为回滚状态。
- 将 TypeFlow bridge、report worker/CLI 和 exception ABI audit CLI 的失败边界改为命名异常集合；保留批量审计继续执行、strict 模式重新抛出和语法/编译失败摘要行为。
- 验证：目标 Ruff、compileall 通过；`tests/unit/test_typeflow.py tests/unit/test_typeflow_cy_bridge.py`：`2168 passed / 383 subtests`；exception ABI residual audit 精准回归 `47 passed`。
- 全量规范快照由 779 降至 771 条 finding；剩余 9 条 broad catch、4 条 broad tool ignore 和 106 个长行仍待专项处理。

### 2026-09-28 profiler exception-state 批次

- 将 `CompilerProfiler.stage()` 的异常记录改为 `finally + sys.exc_info()`，移除宽泛 `except Exception`，保持异常自然传播、阶段错误记录和耗时/栈清理顺序。
- 验证：目标 Ruff、compileall；exception/interface ABI 单测 `51 passed`；全量规范快照由 771 降至 770 条 finding；当时剩余的 backend broad catch 已在后续 LLJIT/provider 批次收口。

### 2026-09-28 LLJIT/provider exception boundary 批次

- 将 build backend、JIT capability/EH probe、support link/execute、artifact emission 和 highlight CLI 的宽捕获改为显式异常集合；LLJIT 错误基类通过 `lljit_backend_error_types()` 延迟解析，避免 workspace/submodule 与已安装包的异常类型身份不一致。
- 保留缺失 main、uncaught Cy exception、destructor active-unwind、native link/object emission 和 parser fallback 的结构化错误行为；未修改 `lljit/` 子模块。
- 验证：目标 Ruff、compileall；build/JIT 单测与 LLJIT backend integration `82 passed / 40 subtests`；规范审计 753 条 finding，broad exception/broad tool ignore 均为 0。

### 2026-09-28 compiler-gate policy 长行批次

- 将 `tools/compiler_gate_policy.py` 中 31 个超长策略字符串改为等价相邻字面量分行；不改变 blocker id、track、completion matrix、JSON 文案或 gate 判定。
- 验证：目标 Ruff、compileall；compiler runtime gate policy/completion 精准回归 `10 passed / 11 subtests`；规范审计由 753 降至 722 条 finding。
- 当前 coding-standard 仅剩 105 个长行模块和 3 个 `typing.Any` 导入类别；PRE-011 的 broad exception、dynamic access、F821/suppression 三项已具备 0 finding 证据并标记完成。

### 2026-09-28 try/except unwind 職责闭包批次

- 将 `exception_try_except_unwind_analysis.py` 原先约 313 行的单一总控拆为 try-body/catch-body 扫描、单语句判定与调用 unwind 辅助函数，统一消费现有 `TryCallableContext`。
- 保持 raise 捕获判定、nested try 边界、clean callable 证明推进、explicit exception ABI 与 zero-cost no-unwind 调用路径；未新增 host 宽能力或更改 payload/cleanup 语义。
- 验证：Ruff、compileall、BasedPyright `0 errors / 0 warnings`；MIR EH 与 exception integration `425 passed / 35 subtests`。

### 2026-09-28 catch-body fast-path 职责闭包批次

- 将 `_zero_cost_catch_body_supports_fast_path` 拆为 catch statement contract、loop callable metadata、if 分支证明合并、match case 路径和普通 statement 推进辅助；所有分支仍通过 `TryCallableContext` 复制/交集。
- 保持 loop/if/match 证明不泄漏、无 else 的隐式入口路径、catch binding/payload 检查和 legacy callable boundary 推进。
- 验证：Ruff、compileall、BasedPyright `0 errors / 0 warnings`；MIR EH 与 exception integration `425 passed / 35 subtests`。

### 2026-09-28 deferred tools/typeflow 100-column 格式批次

- 对 14 个仍未符合项目 100 列格式的 compiler-gate、LLJIT audit、adhoc audit 与 TypeFlow bridge 模块执行 Ruff 机械格式化；不改变 gate schema、callable-storage ABI、native IR 或 TypeFlow 行为。
- 验证：目标 Ruff 与 compileall 通过；修复 probe 状态注入后，精准回归已通过 `178 passed / 745 subtests`，但 callable-storage 总结仍由 8 个既有 ABI 检查未满足而为失败（MIR layout、legacy signature/layout、cleanup helper、codegen metadata与 variant lifecycle）；已单独登记，不与本批次格式化混合。
- 全量规范快照由 722 降至 714 条 finding（3 处 `typing.Any` 导入仍保留）；未将格式化批次误报为全量规范或结构解耦完成。

### 2026-09-28 callable-storage probe 状态与残余 ABI 登记

- 修正 `callable_storage_verify_01` 在设置 iterator slot 时重置 `_current_func/_current_block` 导致 cleanup lowering 失去活动 MIR block 的问题，使用已建立的 probe contract 同时传入 function、block 与 var map。
- 修复后精准 gate 的异常已清零，但仍有 8 个既有 callable-storage 断言未通过：`mir_var_layout_consumes_recursive_storage_abi`、legacy callable layout/signature 分支、cleanup helper clean 约束、codegen variant metadata/owned cleanup 以及 variant runtime lifecycle。这些属于特殊 ABI 实现任务，暂不以格式批次强行修改。

### 2026-09-29 tools/typeflow deferred formatting and report-boundary batch

- 按用户确认的提速策略，批量处理此前暂缓的 `tools/` 与 `typeflow/` 简单规范问题：对 gate schema/steps、TypeFlow engine/bridge、LLJIT/exception audit 辅助模块执行等价 100 列分行与局部状态读取收束；不改变 gate schema、MIR/LLVM ABI、native IR、zero-cost EH 或 TypeFlow 结果。
- 修复 TypeFlow report CLI 对明确的 `ModuleLoadError` 漏接，继续保持非 strict 模式将文件加载失败归档为 JSON、strict 模式原样抛出。
- 验证：compileall、Ruff；TypeFlow 组合回归 `2335 passed / 383 subtests`。全量手写 coding-standard 快照为 `873 modules / 311 findings`，其中 49 个长行类别和 3 个 `typing.Any` 导入仍保留。
- BasedPyright 对整个 `typeflow/` 仍暴露既有 mixin/facade 类型库存，未将该既有库存误报为本批次完成；PRE-004 composition-root/session 解耦、PRE-009 大模块拆分、PRE-010 其余长函数和 PRE-013 最终全量门禁继续列为未完成。

### 2026-09-29 TypeFlow line-contract batch

- 对 `typeflow/` 剩余超长诊断、metadata、adapter 参数和 summary 拼接进行职责内分行；保留原错误文案、materialization site、字段顺序和 TypeFlow 推断结果。
- 验证：compileall、Ruff；TypeFlow 组合回归 `2335 passed / 383 subtests`。全量手写 coding-standard 快照由 311 降至 `873 modules / 245 findings`，TypeFlow 长行已清零，剩余库存集中在 tools gate/workspace 长行和 3 个 `typing.Any` 导入。

### 2026-09-29 deferred tools gate/workspace batch

- 继续处理此前暂缓的 `tools/` 简单规范库存：将 gate workspace/verify fixture 中的长 Cy 源码字面量等价拆分，收束异常诊断和审计 CLI 的长表达式；不修改 gate schema、fixture 内容、MIR/LLVM ABI、native IR 或 zero-cost EH 语义。
- 验证：tools compileall、Ruff、git diff whitespace 检查通过；callable-storage/destructor-policy/external-lifecycle 精准门禁 `18 passed / 683 subtests`。
- 全量手写 coding-standard 快照由 `873 modules / 245 findings` 降至 `873 modules / 56 findings`；剩余 53 个 tools 中无法由自动格式化安全拆分的结构化长行与 3 个 `typing.Any` 导入，记录为后续低优先级规范项。PRE-004 composition-root/session 解耦、PRE-009 大模块拆分、PRE-010 特殊长函数和 PRE-013 最终全量门禁仍未误报为完成。

### 2026-09-29 feature ownership policy gate

- 完成 HIR/MIR/codegen feature ownership manifest 与 import-policy 审计的验证闭环；composition root 反向导入、具体 feature 跨边界导入、host 继承具体 mixin 和未分类模块当前均为 0 finding。
- 验证：ownership audit `passed`；`tests/unit/test_compiler_feature_ownership.py` `2 passed`；目标 Ruff/compileall 通过。

### 2026-10-01 PRE-010 TypeFlow expression-adapter dispatch closure

- 将 `typeflow/adapters/cy_hir_adapter_part_08.py::adapt_expr` 按 fallback、basic expression、reference/cast、construction 和 type-query
  五类真实职责拆为协作者；保留 fallback 优先级、HIR 节点分派顺序、递归 child adaptation 与 `UnsupportedHIRNode` fail-closed 边界。
- 同步扩展 `CyHIRAdapterContract` 的最小协作面；未改变 HIR/TypeFlow 模型、公共适配器入口或 ABI。
- 验证：目标 compileall、Ruff；adapter `168 passed`；TypeFlow `2129 passed / 383 subtests`；BasedPyright `errorCount=0`（仅既有
  implicit-override warnings）。
- 该门禁只证明 ownership/import 规则当前可审计，不等价于 TypeInferrer、MirLowerer、LLVMCodeGen 的完整 session/collaborator 解耦；PRE-004 结构迁移仍保留在待办。

### 2026-09-29 PRE-010 try-body nested scan batch

- 将 `exception_try_shape_analysis.py::_try_supports_zero_cost_fast_path` 中的 try-body nested statement、cleanup effect、dynamic call 和 callable proof 扫描抽为 `_try_body_supports_zero_cost_fast_path`；共享 `TryCallableContext` 的可变证明集合，避免总控函数继续承载全部分支细节。
- 为新职责补充 `ExceptionFinallyHost` `.pyi` contract；不改变 nested try 跳过规则、raise/return 判定、payload narrowing、cleanup 或 zero-cost EH 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；MIR EH `143 passed`；exception integration `282 passed / 35 subtests`。

### 2026-09-29 PRE-010 catch-body loop context batch

- 将 `exception_catch_body_analysis.py::_zero_cost_catch_body_supports_fast_path` 的 callable context 构造和 loop 分支证明提取为独立职责；主函数降至 94 行，保留 if/match 分支合并和普通 statement 检查顺序。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；MIR EH + exception integration `425 passed / 35 subtests`。

### 2026-09-29 PRE-010 catch loop target registration batch

- 将 `_register_catch_loop_targets` 按 collection loop 与 iterator loop 拆为两个无状态 helper；保留所有 callable/list/dict/tuple/array 证明更新顺序和同一 `TryCallableContext` owner。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；MIR EH + exception integration `425 passed / 35 subtests`。

### 2026-09-29 PRE-010 list instruction dispatch batch

- 将 `list_container_instruction_dispatch.py::_emit_list_container_instr` 按 `LIST_NEW/COPY/APPEND/GET_ADDR/LEN/CONCAT/SLICE/SET_SLICE` opcode family 拆为独立 module-level emitter；composition mixin 仅负责 membership check、metadata projection 和 dispatch。
- 保持 list callable storage ABI、retain/copy/destroy、slice ownership 和 metadata propagation；未修改 runtime/native IR contract。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；list/container structure + integration `135 passed / 18 subtests`；callable-storage ABI `202 passed / 3 subtests`。

### 2026-09-29 PRE-010 container destructor projection batch

- 将 `container_cleanup_container_destructors.py::_container_dtor_for_type` 拆为 container kind/recursive callable ABI projection 与 wrapper emission 两个职责；入口仅负责参数转交与 unsupported type 处理，降至 49 行。
- 保持 list/dict/set destructor wrapper 的 ABI identity、cache key、cleanup emission 和 runtime container free 行为。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；container cleanup structure `8 passed / 18 subtests`；container integration + callable-storage ABI `329 passed / 3 subtests`。

### 2026-09-29 PRE-002 tools/cyc 规范余项 batch

- 将剩余 53 条 gate/workspace 长行等价分行，并把 `profile_snapshots`、`profiler` 与 `highlight` 的显式 `typing.Any` 边界收窄为 `object`。
- 验证：compileall、Ruff、`test_highlight.py` `1 passed`；全量 coding-standard 审计为 `873 modules / 0 findings`。compiler-runtime gate 的 3 项既有失败仍按基线记录，未归因于本批次。

### 2026-09-29 PRE-010 TypeFlow sequence builtin dispatch batch

- 将 790 行 `_infer_builtin_method` 按 search/pop/dict/views/contains/set/mutator/sort/clear 九个真实职责 helper 拆分；根入口只保留前置阶段和顺序分派。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；BasedPyright 仍暴露 TypeFlow 开放式 mixin host 的既有 `130 errors / 285 warnings`，未归因于本批次。

### 2026-09-29 PRE-010 TypeFlow StopIteration prefix dispatch batch

- 将 358 行 `_apply_stop_iteration_prefix_effects_inner` 拆为 call/method/invoke/constructor、condition/operator、index 和 subexpression helper，根入口只保留顺序分派；`env` 继续作为唯一递归状态 owner。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变 StopIteration、borrow/ownership 或 call effect 传播。

### 2026-09-29 PRE-010 TypeFlow builtin static facts batch

- 将 456 行 `_update_static_builtin_method_fact` 按已知 list、list prefix、set、dict 与 clear 五个真实事实更新职责拆分，根入口降至 29 行；未复制 env 或 container ownership 状态。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；静态 list/dict/set facts、prefix tail 与 fallback cleanup 行为保持不变。

### 2026-09-29 PRE-010 TypeFlow named method dispatch batch

- 将 `_infer_method_call_named` 的单 receiver 类型分派抽为 `_infer_named_method_for_type`；总入口只保留 builtin/type-object 预检、结果合并和统一错误处理。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；interface fallback、readonly mutation、generic specialization 和 summary materialization 行为保持不变。

### 2026-09-29 PRE-010 TypeFlow iterator constructor batch

- 将 `_infer_call` 中 `iter`、`enumerate` 和 `zip` 的元素类型、常量结果与 ownership fact 推导抽为 `_infer_iterator_constructor_call`；通用 builtin 调度仅保留构造器前置检查与后续 numeric/collection 分派。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；保持 strict zip 校验、iterator child facts 和 lazy effect 传播。

### 2026-09-29 PRE-010 TypeFlow string scalar batch

- 将 `_infer_str_method` 中 `__str__`、`byte_at`、`byte_slice`、`codepoint_at`、`codepoint_len` 与 `grapheme_len` 抽为 `_infer_str_scalar_method`，保留搜索、替换、分割和 join 的后续分派顺序。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；保持静态常量结果、索引校验和错误文案。

### 2026-09-29 PRE-010 TypeFlow string search batch

- 将 `startswith`、`endswith`、`find`、`rfind`、`index`、`rindex` 与 `count` 的静态搜索推导抽为 `_infer_str_search_method`；字符串总入口继续保留统一顺序和 unsupported-method 错误。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；保持 bounds 校验、静态缺失 substring 错误和返回类型。

### 2026-09-29 PRE-010 TypeFlow string transform batch

- 将 `replace`、大小写转换、对齐、`zfill` 与 `expandtabs` 抽为 `_infer_str_transform_method`；总入口仅串联职责 helper 与剩余 strip/split/join 分派。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；保持 fill/tabsize/count 校验、静态常量和错误文案。

### 2026-09-29 PRE-010 TypeFlow string trim batch

- 将 `strip`、`lstrip`、`rstrip`、`removeprefix` 与 `removesuffix` 抽为 `_infer_str_trim_method`；总入口只剩 split/partition/join family 未拆。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；保持可选 chars、prefix/suffix 参数校验和静态常量结果。

### 2026-09-29 PRE-010 TypeFlow string collection batch

- 将 `split`/`rsplit`、`splitlines`、`partition`/`rpartition` 与 `join` 抽为 `_infer_str_collection_method`，并将 splitlines 静态元素构造抽为纯 helper；字符串总入口现只负责有序职责 dispatch。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；保持 list/tuple storage、container site、separator 校验和 join 类型约束。

### 2026-09-29 PRE-010 TypeFlow summary direct fields batch

- 将 summary effect 的必写/可能直接字段 materialization 抽为 `_apply_summary_direct_field_writes`，保留删除 slot 过滤和同一 `TypeEnv` ownership；index/container/delete 阶段继续由主 pipeline 顺序处理。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变 field materialization、delete precedence 或 effect summary 语义。

### 2026-09-29 PRE-010 TypeFlow summary index writes batch

- 将 summary effect 的参数 index 必写/可能写抽为 `_apply_summary_index_writes`，保留 unknown index facts、existing fact join、delete precedence 和同一环境传播。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变 index materialization 或 static container fact 语义。

### 2026-09-29 PRE-010 TypeFlow summary contained/return fields batch

- 将 summary effect 的 contained object 与 return object 字段写入抽为 `_apply_summary_contained_and_return_field_writes`；删除阶段继续由主 pipeline 负责。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；保持 contained object identity、return field materialization 和 maybe-field join 语义。

### 2026-09-29 PRE-010 TypeFlow summary field-index batch

- 将 summary effect 的参数字段路径 index 必写/可能写抽为 `_apply_summary_field_index_writes`，保留 field-delete precedence、unknown index facts 与 existing fact join。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；未改变 field-index materialization 或 static container facts。

### 2026-09-29 PRE-010 TypeFlow summary index-field batch

- 将 summary effect 的 index 所指对象 field 必写/可能写抽为 `_apply_summary_index_field_writes`，保留 index-delete precedence、unknown index facts 与 field-path assignment。
- 验证：compileall、Ruff；TypeFlow `2335 passed / 383 subtests`；coding-standard `873 modules / 0 findings`。

### 2026-09-29 PRE-010 TypeFlow summary field-index-field batch

- 将 summary effect 的嵌套字段路径 index-field 必写/可能写抽为 `_apply_summary_field_index_field_writes`，保留 outer container lookup、delete precedence、unknown index facts 与 nested field assignment。
- 验证：compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests`。

### 2026-09-29 PRE-010 TypeFlow summary delete batch

- 将 summary 的必删/可能删除 effects 抽为 `_apply_summary_delete_effects`，主入口现只负责各 effect family 的顺序 orchestration。
- 验证：compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests`。

### 2026-09-29 PRE-010 TypeFlow summary metadata batch

- 将函数 summary 的声明 metadata 初始化抽为 `_initialize_summary_metadata`，集中处理 declared/direct return parameter、field/index/deref 和 parameter-name metadata；不改变 summary iteration 或 convergence state。
- 验证：compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests`。

### 2026-09-29 PRE-010 TypeFlow summary parameter environment batch

- 将 summary 参数 annotation、placeholder object/contained IDs、const/ref facts 与局部环境赋值抽为 `_prepare_summary_parameters`；solver 主循环继续拥有 CFG 分析和 effect convergence。
- 验证：compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests`。

### 2026-09-29 PRE-010 TypeFlow summary return normalization batch

- 将每轮 CFG 返回值的 declared annotation fallback、assignability 检查与 storage coercion 抽为 `_normalize_summary_return_value`；effect join/convergence 仍由 solver 主循环拥有。
- 验证：compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests`。

### 2026-09-29 PRE-010 TypeFlow summary iteration analysis batch

- 将每轮 summary 的 active-summary 标记、effect/return annotation stack、参数环境和 CFG 分析抽为 `_analyze_summary_iteration`；主循环继续拥有 effect join 与 convergence。
- 验证：compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests`。

### 2026-09-29 PRE-010 TypeFlow summary convergence state batch

- 引入 `next_summary` 作为每轮 effect state candidate，以 `FunctionSummary` dataclass equality 判断收敛；统一 `_copy_summary_effect_state` 复制非收敛迭代结果，删除原先收敛/非收敛两份重复赋值。
- 保持 summary key/status/iteration、effect joins、delete sets 和所有权事实不变；验证：compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests`。

### 2026-09-29 PRE-010 TypeFlow summary global/captured effects batch

- 将 global/captured writes 的 result 提取与 join 抽为 `_join_summary_global_and_captured_writes`，显式返回 current/next 两组 BindingFact，供 return-field roots 和 convergence 共用。
- 验证：compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests`。

### 2026-09-29 PRE-010 TypeFlow summary parameter-field effects batch

- 将参数 field 必写/可能写的 result 提取与 join 抽为 `_join_summary_param_field_writes`，显式返回 current/next facts，供 return-field roots 与 convergence 共用。
- 验证：compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests`。

### 2026-09-29 PRE-010 TypeFlow summary parameter-index effects batch

- 将参数 index 必写/可能写的 result 提取与 join 抽为 `_join_summary_param_index_writes`，复用 `EffectContext.param_indices` 并显式返回 current/next facts。
- 验证：compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests`。

### 2026-09-29 PRE-010 TypeFlow summary parameter-field-index effects batch

- 将参数字段路径下 index 必写/可能写的 result 提取与 join 抽为 `_join_summary_param_field_index_writes`，保留 `EffectContext.param_indices`、field path、return-field roots 与 current/next convergence 语义。
- 验证：compileall、Ruff、coding-standard `873 modules / 0 findings`；TypeFlow `2335 passed / 383 subtests`。

### 2026-09-29 PRE-013 callable-storage source-probe 收口

- 修正 container destructor wrapper 拆为 module-level emitter 后，callable-storage gate 仍从薄 mixin 方法读取 ABI key 的过期探针；门禁现读取真实 key owner，不修改生产 codegen 或 ABI。
- 验证：compileall、Ruff；callable-storage 精准单测 `4 passed / 91 deselected / 2 subtests`；summary `passed=True`、失败检查 0、错误 0。

### 2026-09-29 PRE-009 callable storage projection batch

- 将 `callable_storage_meta.py` 中 recursive ABI 的 projection、child lookup、variant member 和 array element 查询抽到 `callable_storage_projection.py`；原 facade 仅 re-export 兼容公开入口并保留 MIR variable metadata binding。
- 保持旧 import 路径、callable storage ABI identity、legacy fixed-depth projection 和 container cleanup metadata；未改变 MIR/LLVM ABI 或 runtime 行为。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings`；callable/container 精准回归 `218 passed / 36 subtests`。

### 2026-09-29 PRE-009 dict-view model batch

- 将 dict view 的类型识别、来源表达式校验、storage/key/value/iteration type 计算抽到无状态的 `cyc/mir/dict_view_model.py`；`DictViewLoweringMixin` 保留 MIR lowering 与 host capability 编排，并通过窄 wrapper 兼容现有调用方。
- 保持 `dict.values()`/`dict.items()` 诊断、view metadata、tuple element type 和 storage type 语义；未改变 dict iterator ownership 或 MIR opcode 生成。
- 验证：compileall、Ruff、纯 model BasedPyright `0 errors / 0 warnings`；dict/container 精准回归 `62 passed / 71 deselected`。

### 2026-09-29 PRE-010 match variant subset case batch

- 将 `_lower_variant_subset_binding_value` 的单 case `VARIANT_UNWRAP` → `VARIANT_NEW` → `STORE` → merge 跳转抽为 `_emit_variant_subset_binding_case`，保留 source/target member index、variant storage metadata、tag chain 和 trap block。
- 验证：compileall、Ruff；match/variant 精准回归 `45 passed / 816 deselected / 22 subtests`。

### 2026-09-29 PRE-010 match case body orchestration batch

- 将 `_lower_match` 中 case body 的 scope、narrowing、pattern binding、body lowering 与状态恢复抽为 `_lower_match_case_body`；主入口继续拥有 dispatch、guard、unmatched 和 merge 控制流。
- 验证：compileall、Ruff；match/variant 精准回归 `45 passed / 816 deselected / 22 subtests`。

### 2026-09-29 PRE-010 array constructor cleanup orchestration batch

- 将 `_build_zero_cost_array_ctor_cleanup_landing` 的 `ARRAY_CTOR_CLEANUP` payload 构造与 outer-unwind rethrow 细节抽为 `_append_array_ctor_cleanup`、`_append_array_ctor_cleanup_rethrow`；主函数降至 63 行。
- 保持无外层 unwind 的 `cleanup → resume` 与有外层 unwind 的 `BeginCatch → fields → cleanup → rethrow` 顺序、payload ownership 和 constructed prefix 语义。
- 验证：compileall、Ruff；array constructor cleanup 精准回归 `4 passed`；另一个 catch-body callable 测试仍为既有 `unsupported_body_or_dynamic_abi_boundary` 基线失败，未归因于本批次。

### 2026-09-29 PRE-004 TypeInferrer module orchestration batch

- 新增 `cyc/hir/semantic_analysis/module_inference.py`，以 `ModuleInferenceHost` 显式协作契约承载模块 binding 准备、声明/协议检查和单态化函数追加；`TypeInferrer.infer()` 仅保留 session reset、阶段顺序和 runtime protocol cache 编排。
- 保持声明遍历顺序、类型别名解析、递归单态化追加和 HIR 输出；未改变语义、MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR 边界。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings`；semantic host/monomorphization 精准回归 `8 passed / 8 subtests`。
- 仍未完成：TypeInferrer 完整 session/collaborator 迁移、MirLowerer/LLVMCodeGen 全量 session owner 迁移和 PRE-013 最终长测。

### 2026-09-29 PRE-009 dict-view index-loop batch

- 将 `DictViewLoweringMixin._lower_dict_view_index_loop` 按真实阶段拆为循环目标绑定、长度/索引初始化、控制流块创建、条件块和 body/回边 emitter；主方法只保留阶段顺序、step/merge 收尾与旧 binding 恢复。
- 保持 dict values/items/enumerate 的 target binding、callable storage metadata、key/value/item tuple ownership、loop cleanup 和 MIR block 顺序；仅对 `dict.items` 的理论性缺失 key 增加 fail-fast 保护。
- 验证：compileall、Ruff、coding-standard `876 modules / 0 findings`、feature ownership `0 findings`；dict-view/container 精准 integration `40 passed / 87 deselected`。
- 仍未完成：其余大型 MIR/HIR/codegen 职责模块、三大 composition-root 完整 session owner 迁移和 PRE-013 最终长测。

### 2026-09-29 PRE-009 saved dict-view iterator loop batch

- 将 `DictViewIteratorLoweringMixin._lower_dict_view_iterator_loop` 按目标 binding、enumerate index 初始化、控制流块、condition、body 和 step 回边拆分；入口只保留阶段顺序与 merge/旧 binding 收尾。
- 保持 `iter(dict.values())`、`iter(dict.items())` 以及 enumerate 的 callable storage metadata、key/value/item tuple ownership、迭代器 index 更新和 loop cleanup 顺序。
- 验证：compileall、Ruff、coding-standard `876 modules / 0 findings`、feature ownership `0 findings`；dict-view/container 精准 integration `40 passed / 87 deselected`。
- 仍未完成：其余大型职责模块、三大 composition-root 完整 session owner 迁移和 PRE-013 最终长测。

### 2026-09-29 PRE-009 typed direct initialization family batch

- 将 `build_typed_direct_init` 按 collection、scalar/reference、named class 和 variant/union 四个类型族拆为无状态 helper；公开入口只负责类型分派。
- 保持所有直接初始化诊断文本、默认值、引用目标、generic class 参数、variant storage 和 unresolved call HIR 结果不变。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings`、coding-standard `876 modules / 0 findings`；typed-direct/ref-model 精准 integration `17 passed / 257 deselected`。
- 仍未完成：其余大型职责模块、三大 composition-root 完整 session owner 迁移和 PRE-013 最终长测。

### 2026-09-30 PRE-002 VariantFact fragment contract batch

- 为 `typeflow/variant_fact_part_01.py` 补齐最终 `VariantFact` dataclass 的字段、构造器和 self 类型契约；fragment 不再被 BasedPyright 误判为无字段、无参数的独立空类。
- 保持 `from_types`、tag state、known type、join 的抽象域结果和 `VariantFact` dataclass 继承关系不变。
- 验证：BasedPyright `0 errors / 0 warnings`（目标 fragment）、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`；coding-standard strict `876 modules / 0 findings`。
- 全仓 BasedPyright 仍有大量其他 fragment/host contract 诊断，未将该单点修复误报为 PRE-002 完成。
- TypeSet/BindingFact 等同类 fragment 暂不套用相同字段注入方式：试验显示会引入 domain import cycle 或 dataclass 构造器副作用，后续需以统一 domain contract 批次处理。

### 2026-09-30 PRE-002/008 explicit TypeFlow domain objects

- 将 `TypeSet`、`VariantFact` 从机械 `*_part_01` fragment 移入独立的 `typeflow/type_set.py`、`typeflow/variant_fact.py`，并将无状态上界合并规则移入 `typeflow/type_bounds.py`。
- `typeflow.domain` 保留 `TypeSet`/`VariantFact` 公共 re-export，生产代码不再依赖旧 fragment 路径；未改变抽象域运算、TypeFlow bridge 或运行时行为。
- 验证：compileall、Ruff、目标模块 BasedPyright `0 errors / 0 warnings`、coding-standard strict `877 modules / 0 findings`、feature ownership/dependency `0 findings`；完整 TypeFlow `2385 passed / 587 subtests`。
- 仍未完成：TypeFlow 其余 domain fragment/host 类型债务、三大 composition-root 完整 session/collaborator 解耦、全仓 BasedPyright 与 PRE-013 最终长测。

### 2026-09-30 PRE-002/008 AbstractValue and BindingFact contracts

- 将 `AbstractValue`、`BindingFact` 从 `abstract_value_part_01.py`/`binding_fact_part_01.py` 迁移到职责命名模块；共享 `TypeCertainty`、常量和 `LazyIteratorEffect` 迁入 `value_domain.py`，值运算迁入 `value_operations.py`。
- `typeflow.domain` 保留公共 re-export；`domain_operations` 保留兼容导出但不再拥有值对象实现，新的值对象不再导入 domain facade，消除该批次的静态导入环。
- 保持 abstract value join、variant/ownership/ref 元数据、binding join、storage bound 和 TypeFlow bridge 行为不变。
- 验证：compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`、coding-standard strict `879 modules / 0 findings`、feature ownership/dependency `0 findings`；完整 TypeFlow `2385 passed / 587 subtests`。
- 全仓 TypeFlow BasedPyright 快照由 `6549 errors / 17246 warnings` 记录；剩余为 TypeEnv fragment、engine host/context 等既有类型库存，PRE-002/004 与 PRE-013 仍未完成。

### 2026-09-30 PRE-002/008 TypeEnv contract

- 将 `TypeEnvPart01`–`TypeEnvPart04` 合并为职责命名模块 `typeflow/type_env.py`，并把 `OwnershipFact` 与环境生命周期运算放在同一显式领域对象中。
- `typeflow.domain` 降为公共兼容入口；旧编号 fragment 生产路径已删除，`domain_operations` 仅保留无状态运算和兼容导出，未改变 binding/field/index/cleanup/ownership join 语义。
- 验证：compileall、Ruff、`type_env.py`/domain 相关 BasedPyright `0 errors / 0 warnings`、coding-standard strict `876 modules / 0 findings`、feature ownership/dependency `0 findings`；完整 TypeFlow `2385 passed / 587 subtests`。
- 全仓 TypeFlow BasedPyright 快照由 `6549 errors / 17246 warnings` 降至 `6234 errors / 16360 warnings`；其余 engine/context/type fragment 债务、composition-root session owner 与 PRE-013 最终长测仍未完成。

### 2026-09-30 PRE-002/008 incremental session contract

- 将 `TypeFlowIncrementalSessionPart01`–`Part03` 合并为 `typeflow/incremental_session.py`，结果模型与 sentinel/hashable 工具迁入 `incremental_models.py`；`incremental.py` 仅保留兼容 facade。
- 保持模块依赖失效、摘要缓存/重放、稳定签名、静态参数恢复和增量重算行为；删除旧编号 fragment 生产路径。
- 验证：compileall、Ruff、目标 BasedPyright `0 errors`、coding-standard strict `875 modules / 0 findings`、feature ownership/dependency `0 findings`；增量精准回归 `35 passed / 100 subtests`。
- 仍未完成：TypeFlow engine/context 其余类型库存、三大 composition-root session/collaborator 解耦、全仓 BasedPyright 零诊断和 PRE-013 最终长测。

### 2026-09-30 PRE-008 CFG builder contract

- 将 `CFGBuilderPart01`–`Part03` 合并为 `typeflow/cfg_builder.py`，CFG 数据模型和异常路由规则迁入 `cfg_models.py`；`cfg.py` 仅保留公共兼容导出。
- 保持 try/except/finally、loop、match、StopIteration、cleanup edge 和 block/edge 编号行为；删除旧编号 builder fragment 生产路径。
- 验证：compileall、Ruff、目标 CFG modules BasedPyright `0 errors`、coding-standard strict `874 modules / 0 findings`、feature ownership/dependency `0 findings`；CFG/match/exception 精准回归 `137 passed / 3 subtests`。
- 仍未完成：TypeFlow engine/context 其余类型库存、其他大型职责模块、composition-root session owner 和 PRE-013 最终长测。

### 2026-09-30 cumulative TypeFlow static snapshot

- 在 domain objects、TypeEnv、incremental session 和 CFG builder 四个职责批次完成后重新运行 `basedpyright typeflow`：当前 `5903 errors / 15757 warnings`。
- 相比 TypeEnv 批次快照 `6234 errors / 16360 warnings`，fragment/MRO 级联诊断继续下降；该快照仍证明 TypeFlow engine/context、其他 fragment 和全仓静态类型基线未完成。

### 2026-09-30 PRE-002 TypeFlow callable-effect parser cleanup

- 修正 `typeflow/types.py` callable effect 解析器的局部变量类型复用：分别命名 `raises` 分支值和序列化值，消除两个 BasedPyright assignment diagnostics；不改变 effect key、索引排序、StopIteration 规则或错误文案。
- 验证：目标 BasedPyright `0 errors / 2 warnings`（仅保留既有 override/class-attribute warnings）、Ruff；TypeFlow type/effect 精准回归 `372 passed / 239 subtests`。
- 仍未完成：`cy_bridge`/CyHIR adapter 编号分片、TypeFlow engine/context 静态库存、三大 composition-root session owner、PRE-009/010 其余大型职责模块和 PRE-013 最终长测。

### 2026-09-30 TypeFlow static closeout snapshot

- callable-effect parser 修复后重新采样 `basedpyright typeflow`：`5901 errors / 15756 warnings / 0 notes`，较上一快照减少 2 errors、1 warning；该结果仍仅作为库存记录，不替代行为或最终门禁。

### 2026-09-30 PRE-002/008 Cy HIR adapter context boundary

- 新增 `typeflow/adapters/cy_hir_context.py`，集中可选 Cy HIR 导入、节点覆盖词表、覆盖审计和 primitive 名称转换；公共 `cy_hir.py` 仅保留 facade 与 adapter host 组合。
- `cy_hir_adapter_part_01/02/03/07/08/09/10.py` 改为直接依赖 context，不再反向导入 `cy_hir` facade，消除 adapter facade import cycle；不改变 HIR 节点映射、覆盖结果或 TypeFlow 行为。
- 验证：compileall、Ruff、facade/context BasedPyright `0 errors / 2 warnings`、adapter/TypeFlow 精准回归 `170 passed`；完整 adapter 目录仍有既有 fragment self/MRO 类型库存，未将其误报为全仓静态类型完成。
- 仍未完成：`cy_bridge` 编号分片、CyHIR adapter 其余 fragment 类型库存、TypeFlow engine/context、三大 composition-root session owner 与 PRE-013 最终长测。

### 2026-09-30 PRE-002/008 Cy TypeFlow bridge contract boundary

- 新增 `typeflow/cy_bridge_context.py`，集中 gate 常量、可选 Cy exception registry、bridge errors、return/bootstrap result models 和 failure formatting；`cy_bridge.py` 仅保留公共 facade 与分片组合。
- `cy_bridge_part_01/02/03.py` 直接依赖 context；part01 的 incremental-session patch seam 改为通过 `sys.modules` 中 facade 的显式 callback lookup，保留现有 `mock.patch("typeflow.cy_bridge.semantic_hir_typeflow_incremental_session")` 兼容性且不再静态导入 facade。
- 验证：compileall、Ruff、bridge context/facade 无 import-cycle diagnostics；part01 BasedPyright `0 errors / 0 warnings`；bridge 精准回归 `37 passed`，既有 part02 object-typing 库存仍未误报为完成。
- 仍未完成：part02 剩余 HIR object typing、TypeFlow engine/context、其他大型职责模块、composition-root owner 与 PRE-013 最终长测。

### 2026-09-30 TypeFlow context-boundary static snapshot

- adapter/bridge context 边界批次后重采样 `basedpyright typeflow`：`5884 errors / 15735 warnings / 0 notes`，较 callable-effect 快照减少 17 errors、21 warnings。
- compileall、Ruff、coding-standard strict（`876 modules / 0 findings`）、feature ownership/dependency（均 `0 findings`）通过；TypeFlow/Cy bridge/Cy HIR adapter 回归 `2335 passed / 383 subtests`。
- 该快照仍不代表全仓静态类型或最终 ABI/LLJIT/native gate 完成；剩余库存集中在 adapter part02 及其他 TypeFlow fragment/engine/context。

### 2026-09-30 PRE-002 Cy bridge HIR conversion typing

- 为 `cy_bridge_part_02` 的 HIR 转换函数引入 `HirType` 返回契约、HIR 写入 Protocol 和字符串属性收窄；不改变 TypeFlow→HIR 类型映射、variant/container/callable 构造或 bootstrap 写入顺序。
- 验证：part02 BasedPyright `0 errors / 0 warnings`、Ruff；完整 `tests/unit/test_typeflow_cy_bridge.py` `39 passed`。
- 重采样 `basedpyright typeflow` 为 `5861 errors / 15731 warnings / 0 notes`；其余 engine/context 和其他 fragment 库存仍未完成。

### 2026-09-30 TypeFlow context warning closeout

- `cy_hir_context.py` 的节点 inventory 显式收窄为 `Mapping[str, object]` 后，模块 BasedPyright/Ruff 均为 0；全目录快照更新为 `5861 errors / 15730 warnings / 0 notes`。

### 2026-09-30 Cy bridge context diagnostics closeout

- 将 bridge context 的隐式字符串拼接改为显式状态片段，并把 enforcement error 标为 final；context BasedPyright/Ruff 继续 `0/0`，Cy bridge `39 passed`。
- 全目录 TypeFlow 快照更新为 `5861 errors / 15728 warnings / 0 notes`；剩余为既有 fragment/engine/context 库存。

### 2026-09-30 PRE-002 fixture node parser contract

- 将 `fixture_nodes.py` 的递归输入边界显式建模：增加 mapping/iterable/string/assignment-target helpers，并把 `_stmts`、`_stmt`、`_expr`、`_pattern` 返回类型收紧到 TypeFlow model contracts；合法 fixture 构造语义保持不变。
- 验证：fixture_nodes BasedPyright `0 errors / 192 warnings`、Ruff；fixture 回归 `14 passed / 204 subtests`。
- 全目录 TypeFlow 快照更新为 `5757 errors / 15705 warnings / 0 notes`（减少 104 errors、23 warnings）；剩余 warnings 主要是 fixture 字段的动态 schema 信息。

### 2026-09-30 PRE-002 fixture runner contract

- 为 `fixture_runner.py` 增加 fixture sequence/record/string mapping 边界 helper，收紧 `run_fixture`、function/module/class/interface 构造和 expectation 检查的输入类型；保持 fixture JSON 语义、TypeFlow engine 调用顺序和诊断断言行为不变。
- 验证：fixture_runner BasedPyright `0 errors / 9 warnings`、Ruff；fixture 回归 `14 passed / 204 subtests`。
- 全目录 TypeFlow 快照更新为 `5688 errors / 15654 warnings / 0 notes`（再减少 69 errors、51 warnings）；剩余主要为 engine mixin/adapter fragment 与动态 schema warnings。
### 2026-09-30 PRE-002 fixture state/effect/write contracts

- 收紧 `fixture_state.py` 的 policy TypedDict 解包，以及 `fixture_effects.py`/`fixture_writes.py` 的 tuple、iterable 和 delete-item 输入边界；保留 fixture JSON 的兼容形状和 effect/write 结果结构。
- 验证：目标 BasedPyright 无 errors（仅保留 fixture 动态 schema warnings）、Ruff；fixture 回归 `14 passed / 204 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5657 errors / 15541 warnings / 0 notes`；该批次只完成低风险 fixture contract，不宣称 TypeFlow engine/context、composition-root owner 或 PRE-013 最终门禁完成。
### 2026-09-30 PRE-002 TypeFlow engine host contracts

- 为 `engine_stop_iteration_detection.py`、`engine_builtin_kwargs.py` 和 `engine_type_object_invoke.py` 引入最小 Protocol 协作契约，并将跨 mixin 的宿主属性/方法访问收窄到契约边界；不改变 StopIteration 检测、dict/list keyword 归一化或 type-object 调用语义。
- 验证：三个目标模块 BasedPyright `0 errors`（分别保留 11/7/2 条动态协作 warning）、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5649 errors / 15541 warnings / 0 notes`；其余 engine/context mixin、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。
### 2026-09-30 PRE-002 TypeFlow summary/method keyword host contracts

- 为 `engine_summary_joins.py` 和 `engine_builtin_method_kwargs.py` 引入最小 Protocol 协作契约，收窄 summary join、builtin method signature/keyword normalization 对宿主属性与方法的依赖；不改变 summary join、dict/list/set/string keyword 归一化语义。
- 验证：目标 BasedPyright `0 errors`、Ruff；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5637 errors / 15513 warnings / 0 notes`；其余 engine/context mixin、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。
### 2026-09-30 PRE-002 TypeFlow widening/helper contracts

- 为 `engine_widening_policy.py` 引入最小 policy/diagnostics/max-members 宿主 Protocol，并为 `engine_helpers.py` 的动态字典 marker 增加 TypeGuard 与显式 marker 类型；保持 widening、variant policy、动态 key marker 和诊断语义不变。
- 验证：目标 BasedPyright `0 errors`（4/5 条既有动态协作 warning）、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5625 errors / 15494 warnings / 0 notes`；其余 engine/context mixin、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。
### 2026-09-30 PRE-002 TypeFlow call keyword host contract

- 为 `engine_call_kwargs.py` 增加 builtin call keyword layout 的最小 Protocol 宿主契约，显式标注 generic ordered/keyword value 容器，并收窄 dict/zip/print helper 的跨职责调用；修正一次错误插入造成的运行时覆盖后，保持所有 builtin keyword 行为不变。
- 验证：目标 BasedPyright `0 errors / 13 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5613 errors / 15492 warnings / 0 notes`；其余 engine/context mixin、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。
### 2026-09-30 PRE-004 TypeFlow function-candidate session contract

- 为 `engine_function_candidates.py` 建立最小 session/collaborator Protocol，显式承载 specialization、generic recording、function key、summary cache/active/seeded 状态、return materialization 与 solver 调用边界；不改变递归 summary、单态化或返回值 materialization 语义。
- 验证：目标 BasedPyright `0 errors / 12 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5601 errors / 15482 warnings / 0 notes`；仍有其他 engine/context contract、三大 Cy composition-root 完整 session owner 和 PRE-013 最终门禁未完成。
### 2026-09-30 PRE-002 reporting HIR adapter contracts

- 将 `HIRAdapterContract` 的适配结果从宽 `object` 收窄为 `Stmt`、`ModuleDef`、`ClassDef`、`InterfaceDef`，并同步修正 `reporting_hir_selection.py` 与 `reporting_return_analysis.py` 的 adapted statement/return-site 边界；不改变报告筛选、TypeFlow 分析或差异分类结果。
- 验证：三个目标模块 BasedPyright `0 errors`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5590 errors / 15480 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。
### 2026-09-30 PRE-004 external summary declaration contract

- 为 `external_function_summary_phase.py` 引入声明 metadata 协作 Protocol，明确 external return、parameter/return/global writes 的转换边界；不改变外部函数 summary 的 effect、ownership、delete/write 集合或 SOLVED 状态迁移。
- 验证：目标 BasedPyright `0 errors / 17 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5574 errors / 15478 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。
### 2026-09-30 PRE-004 builtin sequence method host contract

- 为 `builtin_sequence_method_phase.py` 建立最小宿主 Protocol，明确 container copy/site、静态 list/dict facts、string dispatch、element storage/assignability、iterator element 和 index validation 协作边界；不改变 copy、字符串方法、list/set/dict 参数校验或静态事实传播。
- 验证：目标 BasedPyright `0 errors / 17 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5558 errors / 15462 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。
### 2026-09-30 PRE-004 summary writes session contract

- 为 `engine_summary_writes.py` 建立 summary write/delete 提取的最小宿主 Protocol，明确 ref read、summary materialization、parameter object identity 和 variant join 协作；同时对 parameter child-delete path 做 field-path 结构化校验，保持 writes/deletes ownership 集合语义不变。
- 验证：目标 BasedPyright `0 errors / 10 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5542 errors / 15442 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 summary values host contract

- 为 `engine_summary_values.py` 建立 summary value/lvalue materialization 的最小宿主 Protocol，明确静态容器事实、字段路径、索引值、summary cache 与递归 materialization 协作边界；不改变 container fact、summary return、lvalue target 或 payload ownership 语义。
- 验证：目标 BasedPyright `0 errors`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5524 errors / 15408 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 expected pattern host contract

- 为 `engine_expected_patterns.py` 建立 pattern expectation 的最小宿主 Protocol，明确 annotation resolution、type-object target、静态 expected binding、pattern helper 与 vref validation 协作边界；不改变 match/isinstance/issubclass/type-is 的期望类型语义。
- 验证：目标 BasedPyright `0 errors / 14 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5511 errors / 15382 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 call completion host contract

- 为 `engine_call_completion.py` 建立参数补全的最小宿主 Protocol，明确 variadic value、dynamic kwargs、默认值推导、静态 tuple/container facts 与 annotation narrowing 协作边界；不改变 positional/keyword/default/variadic 调用布局。
- 验证：目标 BasedPyright `0 errors / 29 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5492 errors / 15371 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 callable/index host contract

- 为 `engine_callable_and_index.py` 建立 callable generic/index analysis 的最小宿主 Protocol，明确 type resolver、generic binding、reference/index/slice inference、assignability 与 deallocated-region 检查边界；不改变 callable generic binding、slice/index 访问或 ownership rejection 语义。
- 验证：目标 BasedPyright `0 errors / 17 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5472 errors / 15349 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 set mutation host contract

- 为 `engine_set_mutation.py` 建立 static set mutation 的最小宿主 Protocol，明确静态 iterable/set facts、type-overlap、element materialization、lvalue assignment 与 container ownership facts 协作边界；不改变 set update/relation/remove 或 container fact replacement 语义。
- 验证：目标 BasedPyright `0 errors / 47 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5452 errors / 15310 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 numeric comparison host contract

- 为 `engine_numeric_comparisons.py` 建立 numeric comparison/promotion 与 builtin keyword 的最小宿主 Protocol，并显式收窄 set equality key 与 integer literal narrowing；不改变数值 promotion、comparison、bool-like dispatch 或 sorted/list keyword 语义。
- 验证：目标 BasedPyright `0 errors / 68 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5435 errors / 15318 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 type-object method host contract

- 为 `engine_type_object_method_values.py` 建立 type-object method dispatch 的最小宿主 Protocol，明确 type-object membership、interface/class dispatch、method layer、argument completion、generic specialization 与 static summary 协作边界；不改变 type-object method lookup、overload filtering、specialization 或 summary materialization 语义。
- 验证：目标 BasedPyright `0 errors / 18 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5418 errors / 15292 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 callable literals host contract

- 为 `engine_callable_literals.py` 建立 lambda/local-function materialization 的最小宿主 Protocol，明确 callable site counters、lambda definition/capture registries、annotation resolution 与 contained-object ownership 协作边界；同时将 local-function site key 明确收窄为整数，保持 callable identity、capture 和 ownership 语义。
- 验证：目标 BasedPyright `0 errors / 32 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5397 errors / 15275 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 method expected-types host contract

- 为 `engine_method_expected_types.py` 建立 builtin method expected-type 的最小宿主 Protocol，明确参数 projection、iterable/dict source annotation、container element/storage、dict key/value 与 receiver dispatch 协作边界；同时显式标注 keyword expected mapping，保持 builtin method 参数期望推导语义。
- 验证：目标 BasedPyright `0 errors / 29 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5374 errors / 15203 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 string methods host contract

- 为 `engine_string_methods.py` 建立 string method/static-result 的最小宿主 Protocol，明确 index/bool validation、container site、iterable element/static facts 与 assignability 协作边界；同时对 replace/expandtabs/trim/splitlines 的静态常量做显式类型窄化，保持字符串方法结果和错误语义。
- 验证：目标 BasedPyright `0 errors / 54 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5350 errors / 15214 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 value coercion host contract

- 为 `engine_value_coercion.py` 建立 value/type-object/callable coercion 的最小宿主 Protocol，明确 annotation/type assignability、class identity/MRO、lambda registry、callable candidate、numeric literal 和 ownership coercion 协作边界；不改变 ref/type-object/callable/numeric/container coercion 语义。
- 验证：目标 BasedPyright `0 errors / 37 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5324 errors / 15165 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 container helpers host contract

- 为 `engine_container_helpers.py` 建立 container storage/higher-order callable 的最小宿主 Protocol，明确 dict update、iterable element/static facts、lambda registry、argument completion、generic binding 与 declared-storage coercion 协作边界；不改变 container copy/update、callback compatibility 或 ownership 语义。
- 验证：目标 BasedPyright `0 errors / 30 warnings`、Ruff、compileall；完整 TypeFlow 单测 `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5297 errors / 15118 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 initialization host contract

- 为 `engine_initialization.py` 建立初始化阶段的最小宿主 Protocol，显式声明 policy、声明索引、模块/别名解析、函数注册、继承验证和 storage-annotation validation 协作边界；不改变声明注册顺序、类型别名解析、class/interface lookup 或 storage hashability 语义。
- 验证：目标 BasedPyright `0 errors / 115 warnings`、Ruff、compileall；完整 TypeFlow `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5269 errors / 15166 warnings / 0 notes`；剩余 engine/context contract、TypeInferrer/MirLowerer/LLVMCodeGen session/collaborator 完整迁移、PRE-010 长函数和 PRE-013 最终门禁仍未完成。

### 2026-09-30 暂缓项重新盘点

- 按用户要求重新纳入 `tools/` 与此前暂缓的 TypeFlow 余项审查；先完成静态库存盘点，不宣称批量修复已经完成。
- 当前 `basedpyright tools` 快照为 `7166 errors / 8916 warnings`，主要集中在 `tools/compiler_gate_steps/` 的历史 gate 脚本族；这些脚本与生成/验证辅助流程耦合较深，暂不进行无证据的机械类型改写。
- 仍需保留在待办：TypeFlow 其余 engine/context contract、三大 composition-root session/collaborator 完整迁移、PRE-010 长函数、PRE-011 动态访问边界，以及 PRE-013 全量编译/ABI/LLJIT/native 验收。

### 2026-09-30 PRE-004 builtin method facts host contract

- 为 `engine_builtin_method_facts.py` 建立静态 list/set/dict mutation facts 的最小宿主 Protocol，明确静态容器读取、prefix/tail ownership、storage coercion、动态 key/remove、排序和事实替换协作边界；同时将 list-prefix remove 与 dict dynamic-remove 的局部类型收窄，保持 mutation、静态事实和 ownership 语义不变。
- 验证：目标 BasedPyright `0 errors / 146 warnings`、Ruff、compileall；完整 TypeFlow `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5133 errors / 15014 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator、PRE-010/PRE-011 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 sequence mutation host contract

- 为 `engine_sequence_mutation.py` 建立静态 sequence mutation 的最小宿主 Protocol，明确 list/prefix 事实、切片边界、sized iterable、callable sort、search 和 container replacement 协作边界；同时显式建模可比较常量与 list-prefix 四元组结果，保持切片、搜索、排序、动态 pop/insert 和 ownership 语义不变。
- 验证：目标 BasedPyright `0 errors / 24 warnings`、Ruff、compileall；完整 TypeFlow `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5105 errors / 14979 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator、PRE-010/PRE-011 和 PRE-013 最终门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow sequence mutation collaborator boundary

- 将 `engine_sequence_mutation.py` 的静态 list/prefix 读取、切片边界、container-fact 替换、类型重叠、排序 callback 和 search result 协作者收敛为显式局部 host contract；移除已知为真的 `isinstance` 判断，并明确消费 list `pop` 返回值。不改变切片、搜索、排序、动态 pop/insert、ownership 或诊断语义。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；序列/切片/搜索精准回归 `242 passed / 26 subtests`；提交 `4caecd7a`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow custom method effects collaborator boundary

- 将 `builtin_method_custom_effects.py` 的 method dispatch、call completion、specialization、summary solve/apply 和 stop-iteration 协作者收敛为显式局部 host contract，并明确消费两个 summary solver 返回值。不改变用户方法 overload、summary materialization、stop-iteration 过滤、effect join 或 ownership 语义。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；TypeFlow/fixture 回归 `2143 passed / 587 subtests`；提交 `7b25479d`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow call completion collaborator boundary

- 将 `engine_call_completion.py` 的 variadic/default/dynamic-kwargs completion、tuple/dict materialization、ownership metadata 和 annotation narrowing 协作者显式绑定，并将默认参数诊断改为显式字符串拼接。不改变参数绑定顺序、dynamic kwargs 合并、默认值推导、ownership 集合或诊断语义。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；TypeFlow/fixture 回归 `2143 passed / 587 subtests`；提交 `3bbaca97`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow conditional boolops collaborator boundary

- 将 `engine_conditional_boolops.py` 的 conditional/short-circuit refinement、statement inference 和 dynamic `**kwargs` 协作者显式绑定，为 dict literal tuple 建立 `object` 边界，并清理三处隐式字符串拼接。不改变条件分支环境、短路常量折叠、dynamic kwargs 校验、类型收窄或 effect 传播语义。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；TypeFlow/fixture 回归 `2143 passed / 587 subtests`；提交 `ef6109c8`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow method expected-types collaborator boundary

- 将 `engine_method_expected_types.py` 的容器元素、dict source、call layout、method dispatch 和 expected annotation 协作者显式绑定，保持 builtin method expected-type 推导、receiver dispatch、dict/list/set/iterable 参数映射和类型 ABI 语义不变。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；TypeFlow/fixture 回归 `2143 passed / 587 subtests`；提交 `fbcd459f`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow static membership effects collaborator boundary

- 将 `engine_static_membership_effects.py` 的 lazy-iterator batch、membership consumption、static truth、prefix replacement 和 ownership 协作者显式绑定，保持 `all`/`any` truth plan、membership stop-iteration 分支、prefix 消费和 iterator effect 状态迁移语义不变。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；TypeFlow/fixture 回归 `2143 passed / 587 subtests`；提交 `2b5ab971`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow container helpers collaborator boundary

- 将 `engine_container_helpers.py` 的 dict update、iterable/static pair、ownership、lambda/callable compatibility、generic binding 和 declared-storage coercion 协作者显式绑定，并清理 callback 类型诊断的隐式字符串拼接。不改变容器 update/copy、higher-order callable compatibility、generic inference、ownership 或 storage coercion 语义。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；TypeFlow/fixture 回归 `2143 passed / 587 subtests`；提交 `11ec8fae`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow invoke analysis collaborator boundary

- 将 `engine_invoke.py` 的 invoke 参数推导、kwargs unpack、type-object/callable dispatch、lambda storage、expected annotations 和 generic substitution 协作者显式绑定，并清理 invoke 非 callable 诊断的隐式字符串拼接。不改变 callable invoke overload、type-object constructor、lambda capture、expected-type 映射或 generic substitution 语义。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；TypeFlow/fixture 回归 `2143 passed / 587 subtests`；提交 `f1053e4f`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow callable literals collaborator boundary

- 将 `engine_callable_literals.py` 的 lambda/local-function site registry、capture analysis、callable expected annotations、ownership 和 callable storage 协作者显式绑定，并通过 `object.__setattr__` 保持 site counter 的唯一 owner。不改变 lambda/local-function naming、capture scope、ownership metadata、callable storage 或 ABI 语义。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；TypeFlow/fixture 回归 `2143 passed / 587 subtests`；提交 `ef90fe23`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow lazy iterator consumption collaborator boundary

- 将 `engine_lazy_iterator_consumption.py` 的 lazy-iterator batch/source/callback、membership、builtin iterable consumption 和 stop-iteration 协作者显式绑定，保持 pending/stop group 顺序、source/callback stop 分支、builtin consumed-index 选择和 iterator state 迁移语义不变。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；TypeFlow/fixture 回归 `2143 passed / 587 subtests`；提交 `d0b10ad0`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow value coercion collaborator boundary

- 将 `engine_value_coercion.py` 的 annotation/type assignability、type-object witness、callable storage、numeric primitive 和 ref/container coercion 协作者显式绑定。不改变 type-object witness 保留、callable capture 检查、numeric literal range 校验、ref upcast 或 storage ABI 语义。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；TypeFlow/fixture 回归 `2143 passed / 587 subtests`；提交 `0279fae9`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-04 PRE-002 TypeFlow iterable builtins collaborator boundary

- 将 `engine_iterable_builtins.py` 的 iterable source、expected container/callable annotations、keyword aliases、bool reduction 和 call-layout 协作者显式绑定。不改变 min/max/map/filter/zip/iter/enumerate/bool reduction 的参数布局、expected-type 推导或 builtin ABI 语义。
- 验证：目标 BasedPyright、Ruff、compileall 均为 0；TypeFlow/fixture 回归 `2143 passed / 587 subtests`；提交 `e4c25735`。全仓最终 BasedPyright、composition-root 完整迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-004 static container facts host contract

- 为 `engine_static_container_facts.py` 建立静态 iterable/dict/range/sequence facts 的最小宿主 Protocol，明确 child ownership facts、静态长度/迭代、dict remove/update marker、range search 与自定义 `__len__` summary 协作边界；不改变静态事实、动态 marker、长度推导或 ownership 语义。
- 验证：目标 BasedPyright `0 errors / 68 warnings`、Ruff、compileall；完整 TypeFlow `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5077 errors / 14949 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator、PRE-010/PRE-011 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 iterator values host contract

- 为 `engine_iterator_values.py` 建立 enumerate/zip/lazy-iterator value materialization 的最小宿主 Protocol，明确 iterable/prefix/tail child facts、tuple materialization、ownership 集合和 lazy effect batch 截断协作边界；对 `LazyIteratorEffect` 的历史 object payload 做类型收窄，不改变 iterator、stop-effect 或 ownership 语义。
- 验证：目标 BasedPyright `0 errors / 87 warnings`、Ruff、compileall；完整 TypeFlow `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5048 errors / 14917 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator、PRE-010/PRE-011 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 conditional boolops host contract

- 为 `engine_conditional_boolops.py` 建立 conditional/short-circuit boolop 的最小宿主 Protocol，明确 condition refinement、statement inference、bool-like validation、类型可赋值判断和动态 `**kwargs` storage 协作边界；同时显式收窄动态 dict storage annotation，保持 branch reachability、短路常量和 kwargs 诊断语义不变。
- 验证：目标 BasedPyright `0 errors / 29 warnings`、Ruff、compileall；完整 TypeFlow `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `5021 errors / 14836 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator、PRE-010/PRE-011 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 pattern values host contract

- 为 `engine_pattern_values.py` 建立 tuple/class pattern value analysis 的最小宿主 Protocol，明确 literal/type narrowing、runtime storage candidates、class MRO/field lookup、annotation resolution、field access 和 total-pattern 判定协作边界；不改变 pattern match、field binding、常量匹配或诊断语义。
- 验证：目标 BasedPyright `0 errors / 59 warnings`、Ruff、compileall；完整 TypeFlow `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `4993 errors / 14821 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator、PRE-010/PRE-011 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 analysis orchestration host contract

- 为 `engine_analysis.py` 建立公开分析入口、模块环境初始化和异常路由的最小宿主 Protocol，明确 modules/current-module、summary/module-env cache、CFG analysis、policy/lowering validation、StopIteration detection 与 exception surface lookup 协作边界；不改变 module initialization、CFG propagation、exception routing 或 diagnostics 语义。
- 验证：目标 BasedPyright `0 errors / 46 warnings`、Ruff、compileall；完整 TypeFlow `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `4959 errors / 14776 warnings / 0 notes`；其余 engine/context contract、composition-root session/collaborator、PRE-010/PRE-011 和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 condition effects host contract

- 为 `engine_condition_effects.py` 建立条件 refinement、bool-like/StopIteration effect、iterable consumption、equality/identity narrowing 与 statement inference 的最小宿主 Protocol；仅收紧宿主协作边界，不改变 branch reachability、异常 effect 或 payload/ownership 语义。
- 验证：目标 BasedPyright `0 errors / 41 warnings`、Ruff、compileall；完整 TypeFlow `2129 passed / 383 subtests`。
- 全目录 TypeFlow BasedPyright 快照更新为 `4927 errors / 14738 warnings / 0 notes`；engine/context 余项、composition-root session/collaborator、PRE-010/PRE-011 与 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 feature ownership gate 收口

- 重新启用此前暂缓的 feature-ownership 门禁；HIR/MIR/codegen ownership manifest、composition-root 反向导入、具体 feature 跨边界导入、host 继承具体 mixin 与未分类模块审计均通过，`findings=[]`。
- 验证：ownership unit `2 passed`；工具 compileall 与 Ruff 通过。此项仅证明边界审计通过，不等于 TypeInferrer/MirLowerer/LLVMCodeGen 的完整 session/collaborator 迁移已完成。

### 2026-09-30 PRE-008 TypeFlow function-parameter model boundary

- 将 `FunctionParam` 从 `typeflow/functions.py` 下沉到 `typeflow/model.py`，作为 Lambda/LocalFunction 与 FunctionDef 共同消费的独立模型值对象；`typeflow.functions.FunctionParam` 继续通过兼容导入公开，消除 `functions ↔ model` 静态导入环。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；全目录 TypeFlow 快照更新为 `4926 errors / 14738 warnings / 0 notes`。
- 仍未完成：TypeFlow 其余 engine/context 类型库存、三大 composition-root session/collaborator 完整迁移及 PRE-013 最终门禁。

### 2026-09-30 PRE-011 metadata adapter boundary

- 在 `typeflow/adapters/metadata.py` 的动态可选属性 adapter 边界将 `getattr` 结果显式收窄为 `object`，保留跨版本 HIR 元数据兼容行为，不把动态访问扩散到 TypeFlow 核心。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；全目录快照更新为 `4926 errors / 14737 warnings / 0 notes`。

### 2026-09-30 PRE-011 HIR report selection narrowing

- 收紧 `typeflow/reporting_hir_selection.py` 的 HIR function-name contract：移除对已声明为非空名称的冗余 `None` fallback/比较，保持报告函数选择、类 owner 推导和错误行为不变。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；全目录快照更新为 `4926 errors / 14736 warnings / 0 notes`。

### 2026-09-30 PRE-011 dynamic dictionary marker narrowing

- 收紧 `typeflow/engine_helpers.py` 的 dynamic-dict marker TypeGuard：先建立 tuple/object 局部类型，再验证 marker、TypeKey 成员和静态 key，移除未知 tuple 元素与冗余 cast 诊断；保持动态 key/remove marker 的编码和识别语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；全目录快照更新为 `4926 errors / 14729 warnings / 0 notes`。

### 2026-09-30 PRE-011 TypeKey resolver annotations

- 为 `typeflow/types.py` 的 `TypeKey.__str__` 标注 `@override`，并显式声明 `TypeAliasResolver.aliases`，消除隐式覆盖和未标注类属性规范告警；不改变类型解析、别名递归或序列化语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；全目录快照保持 `4926 errors / 14729 warnings / 0 notes`。

### 2026-09-30 PRE-004 type-object invoke collaborator boundary

- 在 `typeflow/engine_type_object_invoke.py` 为 type-object callable signature/call resolver 的私有协作者调用增加最小、局部的 `reportPrivateUsage` 边界说明；不改变候选筛选、构造调用、类型收窄或 variant join 语义。
- 验证：目标 Ruff、BasedPyright `0 errors / 0 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；全目录快照更新为 `4926 errors / 14727 warnings / 0 notes`。

### 2026-09-30 PRE-004 widening policy collaborator boundary

- 在 `typeflow/engine_widening_policy.py` 为 widening bound、variant policy 和 diagnostic append 的私有协作者调用补充局部边界说明，保持 widening、policy reject/suggest 和 lowering validation 语义。
- 验证：目标 Ruff、BasedPyright `0 errors / 0 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；全目录快照更新为 `4926 errors / 14723 warnings / 0 notes`。

### 2026-09-30 PRE-004 builtin method kwargs boundary

- 收紧 `typeflow/engine_builtin_method_kwargs.py` 的 dict/list builtin keyword 协作者边界，补齐私有 resolver 的局部说明并消除隐式字符串拼接；保持 keyword signature、动态 kwargs、sort/update 参数布局和诊断语义。
- 验证：目标 Ruff、BasedPyright `0 errors / 0 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；全目录快照更新为 `4926 errors / 14704 warnings / 0 notes`。

### 2026-09-30 PRE-004 function candidate collaborator boundary

- 在 `typeflow/engine_function_candidates.py` 明确 function specialization、summary cache、recursive solve 和 return materialization 的私有协作者边界，保持递归 summary、seeded summary 和 fallback return 语义。
- 验证：目标 Ruff、BasedPyright `0 errors / 0 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；全目录快照更新为 `4926 errors / 14692 warnings / 0 notes`。

### 2026-09-30 PRE-011 tool-ignore reason closure

- 为本轮五个 TypeFlow collaborator Protocol 文件中的局部 `pyright` 忽略标注补充中文边界原因，确保动态/私有协作者诊断不会形成新的 unexplained-tool-ignore 规范债务。
- 验证：目标 Ruff、BasedPyright `0 errors / 0 warnings`；TypeFlow coding-standard 子审计无 unexplained-tool-ignore；完整 TypeFlow `2129 passed / 383 subtests`；静态快照保持 `4926 errors / 14692 warnings / 0 notes`。

### 2026-09-30 PRE-013 TypeFlow strict formatting closure

- 统一本轮 TypeFlow Protocol/adapter/fixture 文件的长签名与长错误文案格式，补齐新增 host Protocol 的公共契约 docstring，并将私有协作者的 pyright 忽略收敛到带中文原因的局部边界。
- 验证：全仓 Python coding-standard strict `876 modules / 0 findings`；目标 Ruff、BasedPyright `0 errors / 0 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；TypeFlow 静态快照为 `4926 errors / 14692 warnings / 0 notes`。
- 该批次仅收口规范门禁，不宣称 TypeFlow engine/context 的全部静态类型债务、三大 composition-root 完整 session/collaborator 迁移或 PRE-013 ABI/LLJIT/native 长测已完成。

### 2026-09-30 PRE-002 summary solver host contract

- 为 `typeflow/engine_summary_solver.py` 建立 summary convergence 的显式宿主 Protocol，并公开复用 analysis、
  initialization、summary join/write 与 external-summary 的既有 contract；不改变迭代上限、effect join、
  return metadata、parameter placeholder 或递归 summary 状态语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 82 warnings`；全仓 coding-standard strict
  `876 modules / 0 findings`；完整 TypeFlow `2129 passed / 383 subtests`。
- TypeFlow 全目录静态快照由 `4163 errors / 13673 warnings` 降至 `4092 errors / 13471 warnings`；其余
  engine/context、`tools/`、三大 composition-root 完整迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 expected expression host contract

- 为 `typeflow/engine_expected_expression.py` 建立期望类型表达式推导的显式宿主 Protocol，覆盖 lambda/local
  function、call/method、pattern、container literal、generic class receiver 与 type-object 协作；不改变
  表达式分派顺序、expected-type 传播、环境 join 或类型诊断语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 90 warnings`；全仓 coding-standard strict
  `876 modules / 0 findings`；完整 TypeFlow `2129 passed / 383 subtests`。
- TypeFlow 全目录静态快照降至 `4023 errors / 13366 warnings`；其余 engine/context、`tools/`、composition-root
  完整迁移及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 method effects host contract

- 为 `typeflow/engine_method_effects.py` 建立方法调用 effect 的显式宿主 Protocol，覆盖 builtin mutation/read、
  method-layer dispatch、summary materialization、StopIteration、container cleanup 与 parameter mutation 协作；
  不改变 receiver 分派、环境 join、cleanup 或异常 effect 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 65 warnings`；全仓 coding-standard strict
  `876 modules / 0 findings`；完整 TypeFlow `2129 passed / 383 subtests`。
- TypeFlow 全目录静态快照降至 `3953 errors / 13268 warnings`；其余 engine/context、`tools/`、composition-root
  完整迁移及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 expression inference host contract

- 为 `typeflow/engine_expression_inference.py` 建立表达式总入口的显式宿主 Protocol，覆盖 call/method、literal、
  reference/lvalue、pattern、index、star-argument、allocation 与 named effect 协作；不改变表达式分派顺序、
  环境传播、ownership 或异常 effect 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 110 warnings`；全仓 coding-standard strict
  `876 modules / 0 findings`；完整 TypeFlow `2129 passed / 383 subtests`。
- TypeFlow 全目录静态快照降至 `3878 errors / 13199 warnings`；其余 engine/context、`tools/`、composition-root
  完整迁移及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 iterable calls host contract

- 为 `typeflow/engine_iterable_calls.py` 建立 iterable builtin、iterator、print/zip marker 和 reduction 的显式
  宿主 Protocol；保留 sorted/next/bool/sum 的静态事实、ownership 子事实、numeric validation 与异常语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 86 warnings`；全仓 coding-standard strict
  `876 modules / 0 findings`；完整 TypeFlow `2129 passed / 383 subtests`。
- TypeFlow 全目录静态快照降至 `3811 errors / 13113 warnings`；其余 engine/context、`tools/`、composition-root
  完整迁移及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 primitive methods host contract

- 为 `typeflow/engine_primitive_methods.py` 建立 primitive operator、dict type-object、container constructor 和
  iterator constructor 的显式宿主 Protocol；保留 numeric/operator 检查、静态 dict entries、range/len 验证、
  iterator child facts 与 lazy-effect 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 76 warnings`；全仓 coding-standard strict
  `876 modules / 0 findings`；完整 TypeFlow `2129 passed / 383 subtests`。
- TypeFlow 全目录静态快照降至 `3744 errors / 13025 warnings`；其余 engine/context、`tools/`、composition-root
  完整迁移及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 reference assignment host contract

- 为 `typeflow/engine_reference_assignment.py` 建立引用赋值、index assignability、lvalue target recovery 与
  field/index write 的显式宿主 Protocol，并为所有 mixin 方法标注宿主协作类型；不改变 ref/cref 可写性、
  container ownership、field/index mutation 或 effect-parameter 记录语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 94 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3679 errors / 12955 warnings`。
- `tools/`、三大 composition-root 的完整 session/collaborator 迁移、长函数拆分及 PRE-013 最终
  compileall/ABI/LLJIT/native 门禁仍登记为未完成。

### 2026-09-30 PRE-002 field assignment host contract

- 为 `typeflow/engine_field_assignment.py` 建立字段/索引写入、静态容器事实更新、expected value 推导和
  parameter write fact 的显式宿主 Protocol，并为全部 mixin 方法标注宿主协作类型；不改变字段 storage、
  slice/index assignability、container mutation 或静态事实传播语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 81 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3614 errors / 12882 warnings`。
- 该批次仍不宣称 `tools/`、三大 composition-root 完整迁移、长函数拆分或 PRE-013 最终
  compileall/ABI/LLJIT/native 门禁完成。

### 2026-09-30 PRE-002 method values host contract

- 为 `typeflow/engine_method_values.py` 建立 method receiver dispatch、builtin/type-object call、generic
  specialization、summary materialization 与 readonly mutation 检查的显式宿主 Protocol；不改变 method
  layer 顺序、interface fallback、参数补全、summary 物化或 cref 只读语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 60 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3550 errors / 12789 warnings`。
- 其余 `tools/` 动态类型债务、composition-root 完整 session/collaborator 迁移、长函数拆分和 PRE-013
  最终 ABI/LLJIT/native 门禁仍保持在待办中。

### 2026-09-30 PRE-002 builtin call effects host contract

- 为 `typeflow/engine_builtin_call_effects.py` 建立普通 call、builtin dispatch、iterable consumption、
  StopIteration prefix、summary effect 和 unknown external call 的显式宿主 Protocol；不改变 len/next/
  sorted/min/max/zip/all/any/dealloc 的 effect 顺序、ownership 传播或 zero-cost EH 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 59 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3487 errors / 12698 warnings`。
- `tools/` 动态类型债务、composition-root 完整迁移、长函数拆分及 PRE-013 最终 ABI/LLJIT/native 门禁
  仍列为后续项。

### 2026-09-30 PRE-002 builtin method effects host contract

- 为 `typeflow/engine_builtin_method_effects.py` 建立 builtin method mutation/read、method-layer dispatch、
  iterable consumption、summary materialization 与 dictionary type boundary 的显式宿主 Protocol；不改变
  receiver mutation、静态容器事实、StopIteration 分支或 ownership 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 60 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3424 errors / 12600 warnings`。
- `tools/` 动态类型债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/native 门禁
  仍保持为后续项。

### 2026-09-30 PRE-002 binary effects host contract

- 为 `typeflow/engine_binary_effects.py` 建立 binary overload/reflected overload、membership、sequence/iterator
  cursor 与 StopIteration effect 的显式宿主 Protocol；不改变 operator dispatch、unknown external policy、
  iterator ownership、cursor rewrite 或 zero-cost EH 分支语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 51 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3000 errors / 11880 warnings`。
- `tools/` 动态类型债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/native 门禁
  仍保持为后续项。

### 2026-09-30 PRE-002 access conditions host contract

- 为 `typeflow/engine_access_conditions.py` 建立 field/index/deref 的 `isinstance`、`type is`、`hasattr` 与
  callable refinement 宿主 Protocol；不改变分支环境收窄、静态 index facts、ref/lvalue 写回或属性判定语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 77 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3058 errors / 11961 warnings`。
- `tools/` 动态类型债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/native 门禁
  仍保持为后续项。

### 2026-09-30 PRE-002 container constructors host contract

- 为 `typeflow/engine_container_constructors.py` 建立 list/set/tuple/dict constructor、静态 iterable/dict
  entries、dynamic sized expansion 与 ownership facts 的显式宿主 Protocol；不改变构造器类型推导、hashable
  校验、静态常量合并或 contained-object 传播语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 61 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3116 errors / 12088 warnings`。
- `tools/` 动态类型债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/native 门禁
  仍保持为后续项。

### 2026-09-30 PRE-013 collaborator contract formatting gate

- 修复本轮 builtin call/method effects 与 callable StopIteration Protocol 的 6 条超长契约行，恢复全仓
  coding-standard strict 门禁；不改变运行时行为或协作边界。
- 验证：Python coding-standard `876 modules / 0 findings`，目标 Ruff/compileall 通过；ownership audit
  保持 `passed=true`。
- 随后修复 container constructors Protocol 的 2 条超长行，规范门禁仍保持全绿。

### 2026-09-30 PRE-002 named call effects host contract

- 为 `typeflow/engine_named_call_effects.py` 建立 named call、external call、type-object constructor/method、
  callback invoke 与 deleted-region 检查的显式宿主 Protocol；不改变 keyword normalization、summary
  materialization、StopIteration 分支、escape 或 cleanup 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 60 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3175 errors / 12177 warnings`。
- `tools/` 动态类型债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/native 门禁
  仍保持为后续项。

### 2026-09-30 PRE-002 callable StopIteration host contract

- 为 `typeflow/engine_callable_stop_iteration.py` 建立 method/invoke/callable value/type-object 的
  StopIteration 风险分析宿主 Protocol；不改变 callable signature、generic specialization、显式 raise 扫描、
  lambda effect、type-object constructor 和 zero-cost EH 风险判定语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 71 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3361 errors / 12472 warnings`。
- `tools/` 动态类型债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/native 门禁
  仍列为后续项。

### 2026-09-30 PRE-002 summary binding host contract

- 为 `typeflow/summary_effect_binding_phase.py` 建立 summary binding、global/captured write、field/index
  delete、static fact 更新与 deleted-region 物化的显式宿主 Protocol；不改变 summary effect 应用顺序、
  maybe-delete 传播、payload ownership 或 cleanup 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 62 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3298 errors / 12372 warnings`。
- 其余 `tools/` 动态类型债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/native
  门禁仍保持为后续项。

### 2026-09-30 PRE-002 binding facts host contract

- 为 `typeflow/engine_binding_facts.py` 建立 binding refinement、runtime type/hasattr 分支、parameter
  mutation/escape/consume/delete 与 nested field/index fact 记录的显式宿主 Protocol；不改变 TypeEnv
  收窄、effect stack 记录、删除路径或 ownership 传播语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 67 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `3236 errors / 12258 warnings`。
- `tools/` 动态类型债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/native 门禁
  仍保持为后续项。

### 2026-09-30 PRE-002 tools ownership gate closure

- 复核 `tools/compiler_feature_ownership.json` 与 `tools/audit_compiler_feature_ownership.py`：ownership
  manifest、composition-root 反向导入、具体 feature 跨边界导入和 host 继承具体 mixin 审计均通过，
  `tests/unit/test_compiler_feature_ownership.py` 为 `2 passed`。
- 验证：目标 compileall、Ruff、ownership audit `passed=true`；全仓 Python coding-standard strict 仍为
  `876 modules / 0 findings`。`tools/` BasedPyright 当前仍有 `7166 errors / 8916 warnings / 96 files`，
  这部分动态脚本类型债务暂不做高风险批量猜改，保留为人工 review 前的后续项。

### 2026-09-30 PRE-002 method surface host contract

- 为 `typeflow/engine_method_surface.py` 建立 method receiver/attribute surface、interface/class lookup、
  type-object dispatch 与 summary materialization 的显式宿主 Protocol；不改变 cref readonly mutation 检查、
  builtin attribute surface、method summary 求解或 ownership/异常语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 65 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `2942 errors / 11814 warnings`。
- adapter 动态类型债务、tools 静态债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/
  native 门禁仍记录为未完成。

### 2026-09-30 PRE-002 interface relation contracts (deferred scope resumed)

- 用户已明确允许继续处理此前暂缓的 `typeflow/` 与 `tools/`；本批次完成
  `typeflow/engine_class_interface_relations.py` 与 `typeflow/engine_interface_validation.py` 的宿主协作契约化，
  显式约束 class/interface lookup、MRO、associated type、signature/effect validation 与 soft-interface fallback，
  不改变接口实现判定、泛型绑定、effects 或 ownership 语义。
- 验证：目标 compileall、Ruff 通过；目标 BasedPyright 分别为 `0 errors / 90 warnings`、`0 errors / 83 warnings`；
  完整 TypeFlow `2129 passed / 383 subtests`；全目录 TypeFlow 静态快照降至 `2390 errors / 11153 warnings`。
- coding-standard strict、ownership audit 与既有 MIR EH/exception integration 基线保持通过；剩余 TypeFlow
  adapter/StopIteration carrier、tools BasedPyright 类型债务、composition-root session/collaborator 迁移、
  长函数拆分、PRE-011 动态边界及 PRE-013 最终 ABI/LLJIT/native 全量门禁仍未完成。

### 2026-09-30 PRE-002 tools ownership audit contract

- 完成 `tools/audit_compiler_feature_ownership.py` 的类型边界收紧：manifest payload、AST import 行号、CLI
  namespace 与未使用协作者参数均显式建模；不改变 ownership/import-policy 审计结果。
- 验证：tools 目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall、`test_compiler_feature_ownership.py`
  `2 passed`，ownership audit `passed=true`。
- 该批次只覆盖 ownership 门禁脚本本身；其余 tools 模块的静态债务、动态访问和 facade 清理仍未完成。

### 2026-09-30 PRE-002 literal pattern host contract

- 为 `typeflow/engine_literal_patterns.py` 建立显式宿主协作契约，覆盖 literal/tuple pattern、deref/field/index
  refinement、静态容器 facts 和环境写回；不改变分支收窄、常量传播、ref/lvalue ownership 或异常语义。
- 验证：目标 BasedPyright `0 errors / 50 warnings`，Ruff/compileall 通过；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `2337 errors / 11033 warnings`。
- adapter、StopIteration carrier、其余 tools 类型债务、composition-root、长函数及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 lazy iterator callback host contract

- 为 `typeflow/engine_lazy_iterator_callbacks.py` 建立显式宿主协作契约，覆盖 lazy source/callback effects、
  StopIteration detection、constructor/function call probing 与 argument-group ownership；对 value-domain 的
  object carrier 做边界转换，不改变 lazy consumption、callback effects 或 zero-cost EH 语义。
- 验证：目标 BasedPyright `0 errors / 54 warnings`，Ruff/compileall 通过；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `2233 errors / 10902 warnings`。
- adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 callable values host contract

- 为 `typeflow/engine_callable_values.py` 建立显式宿主协作契约，覆盖 callable invoke/storage、type-object invoke、
  lambda summary、generic callable binding、effect materialization 与 stop-iteration filtering；不改变 callable
  ABI、summary ownership、unknown-external policy 或 constructor dispatch 语义。
- 验证：目标 BasedPyright `0 errors / 58 warnings`，Ruff/compileall、coding-standard strict `876 modules /
  0 findings` 通过；完整 TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至 `1934 errors / 10466 warnings`。
- adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 call effects host contract

- 为 `typeflow/engine_call_effects.py` 建立显式宿主协作契约，覆盖参数 mutation/consume/delete/escape、callable
  capture borrow、user-call overload、泛型 invariant variant branches 与 summary materialization；修正 branch
  candidate 的类型收窄和 current-module 状态写回，不改变 ownership、cleanup、effect 或泛型 dispatch 语义。
- 验证：目标 BasedPyright `0 errors / 57 warnings`，Ruff/compileall、coding-standard strict `876 modules /
  0 findings` 通过；完整 TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至 `1982 errors / 10552 warnings`。
- adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 ref/iterator values host contract

- 为 `typeflow/engine_ref_and_iterator_values.py` 建立显式宿主协作契约，覆盖 reference-like read、iterator
  protocol、`__iter__`/`__next__` summary、StopIteration effect 与 contained-object propagation；不改变 ref
  ownership、iterator cursor、cleanup 或 callback effects 语义。
- 验证：目标 BasedPyright `0 errors / 42 warnings`，Ruff/compileall、coding-standard strict `876 modules /
  0 findings` 通过；完整 TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至 `2031 errors / 10633 warnings`。
- adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 reference values host contract

- 为 `typeflow/engine_reference_values.py` 建立显式宿主协作契约，覆盖 ref/cref/vref/uref、field/index lvalue、
  deref、interface target compatibility 与 deallocated-region checks；不改变 borrow/lvalue ownership、vref
  runtime compatibility、cleanup 或 ABI 语义。
- 验证：目标 BasedPyright `0 errors / 67 warnings`，Ruff/compileall、coding-standard strict `876 modules /
  0 findings` 通过；完整 TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至 `2087 errors / 10756 warnings`。
- adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 map/filter host contract

- 为 `typeflow/engine_map_filter.py` 建立显式宿主协作契约，覆盖 map/filter lazy iterator、静态 entries、prefix
  child facts、predicate truth 与 callback effects；收紧 iterable length 和 lazy effect 类型边界，不改变 lazy
  consumption、contained-object ownership 或 StopIteration 语义。
- 验证：目标 BasedPyright `0 errors / 71 warnings`，Ruff/compileall、coding-standard strict `876 modules /
  0 findings` 通过；完整 TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至 `2137 errors / 10805 warnings`。
- adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-013 TypeFlow contract formatting gate

- 对本轮新增的三个宿主 Protocol 做 100 列规范收口；coding-standard strict 恢复为 `876 modules / 0 findings`，
  Ruff 与目标 BasedPyright（合计 `0 errors / 159 warnings`）保持通过，无运行时或 ABI 变化。

### 2026-09-30 PRE-002 scalar builtin host contract

- 为 `typeflow/engine_scalar_builtins.py` 建立显式宿主协作契约，覆盖 pow/divmod/ord/chr/print、primitive
  constructors、class overload 与静态常量推导；仅收紧比较键、pow/chr 常量的静态类型边界，不改变数值结果、
  overload 选择、错误语义或 ownership。
- 验证：目标 BasedPyright `0 errors / 49 warnings`，Ruff/compileall 通过；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `2188 errors / 10882 warnings`。
- adapter、StopIteration carrier 主模块、其余 tools 类型债务、composition-root、长函数及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 call expected types host contract

- 为 `typeflow/engine_call_expected_types.py` 建立显式宿主协作契约，覆盖 constructor/method dispatch、type-object
  construction、iterable/container expected annotations 与 keyword normalization；不改变 overload 选择、泛型
  substitution、静态容器 facts 或 ownership 语义。
- 验证：目标 BasedPyright `0 errors / 55 warnings`，Ruff/compileall 通过；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `2285 errors / 10966 warnings`。
- adapter、StopIteration carrier、其余 tools 类型债务、composition-root、长函数及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 aggregate builtins host contract

- 为 `typeflow/engine_aggregate_builtins.py` 建立 filter/abs/round/min-max、lazy iterator effect、callback 与
  static iterable facts 的显式宿主 Protocol；同时收紧 round 常量的数值类型边界，不改变 builtin 结果、lazy
  child facts、callback ownership 或异常语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 58 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录静态快照降至 `2602 errors / 11403 warnings`；coding-standard strict `876 modules /
  0 findings`；ownership audit `passed=true`。
- StopIteration carrier、adapter 动态类型债务、tools 静态债务、composition-root 完整迁移、长函数拆分和
  PRE-013 最终 ABI/LLJIT/native 门禁仍记录为未完成。

### 2026-09-30 PRE-002 variant type values host contract

- 为 `typeflow/engine_variant_type_values.py` 建立 variant construction、unsafe cast、type reflection、generic
  annotation substitution 与 constructor-effect 的显式宿主 Protocol；不改变 variant payload ownership、unsafe
  cast reference checks、generic bounds、constructor cleanup 或 type-is 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 64 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录静态快照降至 `2494 errors / 11273 warnings`；coding-standard strict `876 modules /
  0 findings`；ownership audit `passed=true`。
- StopIteration carrier、adapter 动态类型债务、tools 静态债务、composition-root 完整迁移、长函数拆分和
  PRE-013 最终 ABI/LLJIT/native 门禁仍记录为未完成。

### 2026-09-30 PRE-002 placement values host contract

- 为 `typeflow/engine_placement_values.py` 建立 placement new/array、constructor summary、lvalue target 与
  generic class-value binding 的显式宿主 Protocol；不改变 ref/lvalue ownership、allocation identity、constructor
  effects、generic bounds 或 placement ABI 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 74 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录静态快照降至 `2548 errors / 11317 warnings`；coding-standard strict `876 modules /
  0 findings`；ownership audit `passed=true`。
- StopIteration carrier、adapter 动态类型债务、tools 静态债务、composition-root 完整迁移、长函数拆分和
  PRE-013 最终 ABI/LLJIT/native 门禁仍记录为未完成。

### 2026-09-30 PRE-002 runtime type values host contract

- 为 `typeflow/engine_runtime_type_values.py` 建立 runtime type query、isinstance/issubclass、callable、hash、
  hasattr 与 literal-pattern value 的显式宿主 Protocol；不改变 class/interface dispatch、静态 classinfo 容器、
  hash summary、literal matching 或 ownership 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 53 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录静态快照降至 `2656 errors / 11466 warnings`；coding-standard strict `876 modules /
  0 findings`。
- StopIteration carrier、adapter 动态类型债务、tools 静态债务、composition-root 完整迁移、长函数拆分和
  PRE-013 最终 ABI/LLJIT/native 门禁仍记录为未完成。

### 2026-09-30 PRE-002 type assignability host contract

- 为 `typeflow/engine_type_assignability.py` 建立结构化类型可赋值、callable variance、interface constraint、
  type-object identity 与 TypeSet narrowing 的显式宿主 Protocol；不改变 invariant storage、class/interface
  dispatch、generic callable binding 或 effect-subset 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 85 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录静态快照降至 `2711 errors / 11542 warnings`；coding-standard strict `876 modules /
  0 findings`。
- adapter 动态类型债务、tools 静态债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/
  native 门禁仍记录为未完成。

### 2026-09-30 PRE-002 expected index and iterable effects host contracts

- 为 `typeflow/engine_expected_index_and_call.py` 与 `typeflow/engine_iterable_consumption_effects.py` 建立显式
  宿主协作契约，覆盖 expected index/slice/constructor/call 传播以及 iterable consumption、bool reduction、
  callback/StopIteration effect；不改变静态容器事实、iterator cursor、ownership 或 zero-cost EH 语义。
- 验证：目标 compileall、Ruff、BasedPyright 均为 `0 errors`（分别 `67`、`57` warnings）；完整 TypeFlow
  `2129 passed / 383 subtests`；全目录静态快照降至 `2774 errors / 11633 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- adapter 动态类型债务、tools 静态债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/
  native 门禁仍记录为未完成。

### 2026-09-30 PRE-002 allocation calls host contract

- 为 `typeflow/engine_allocation_calls.py` 建立 alloc/dealloc、slice、iterator protocol、named builtin call 与
  keyword normalization 的显式宿主 Protocol；同时收紧 slice 常量边界类型，不改变 allocation generation、
  iterator/ownership facts、builtin dispatch 或 unknown-external policy 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 60 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `2886 errors / 11783 warnings`；coding-standard strict
  `876 modules / 0 findings`，ownership audit `passed=true`。
- adapter 动态类型债务、tools 静态债务、composition-root 完整迁移、长函数拆分和 PRE-013 最终 ABI/LLJIT/
  native 门禁仍记录为未完成。

### 2026-09-30 PRE-002 dict/index values host contract

- 为 `typeflow/engine_dict_index_values.py` 建立显式宿主协作契约，覆盖 slice/index 分派、静态 list/tuple/dict
  facts、dynamic dict marker、popitem tuple 与 ownership 传播；不改变容器索引错误、静态 key 匹配、引用读取、
  contained-object 或 local-ref 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 49 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `1883 errors / 10380 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- 此前暂缓的 `typeflow/`、`tools/` 已恢复纳入范围；adapter、StopIteration carrier、tools 其余静态债务、
  composition-root 完整迁移、长函数拆分及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 StopIteration carrier host contract

- 为 `typeflow/engine_stop_iteration_carriers.py` 建立显式宿主协作契约，覆盖 carrier/edge 风险传播、条件与
  表达式扫描、len/next、sequence assignment 以及 summary effect 应用；不改变 StopIteration 风险保守性、
  prefix effect、iterator cursor、summary ownership 或 zero-cost EH 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 116 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `1835 errors / 10405 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- `typeflow/`、`tools/` 暂缓范围已恢复纳入；adapter、tools 其余静态债务、composition-root 完整迁移、长函数
  拆分及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 iterable builtins host contract

- 为 `typeflow/engine_iterable_builtins.py` 建立显式宿主协作契约，覆盖 min/max、map/filter、zip、iter、
  enumerate 与 bool reduction 的 expected annotation 推导；同时收紧 keyword expected map 的类型边界，
  不改变 builtin 参数布局、泛型元素推导、callable signature 或 iterable ownership 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 38 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `1793 errors / 10264 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数拆分以及 PRE-013 最终 ABI/LLJIT/native
  门禁仍未完成。

### 2026-09-30 PRE-004 container slice cleanup host contract

- 为 `cyc/codegen/container_slice_cleanup.py` 建立显式组合 host contract，覆盖 slice bounds、IR 常量/比较/选择与
  container cleanup provider；recursive callable-storage 投影仅在已验证的 MIR/codegen metadata 边界做窄类型收口。
- 保持 list slice replacement、反向/扩展切片、析构顺序、cleanup ownership 与 LLVM ABI；目标 compileall、Ruff、
  BasedPyright `0 errors / 12 warnings`，相关 callable-storage 与 container integration `13 passed`。
- 全仓剩余静态告警、composition-root session/collaborator、长函数拆分和 PRE-013 最终 ABI/LLJIT/native 门禁继续
  作为未完成项保留，不在本批扩大范围。

### 2026-09-30 PRE-002 compiler gate state contract

- 新增 `tools/compiler_gate_state.py` 的 `CompilerGateState`，将 57 个 `compiler_gate_steps` 分片及
  `compiler_runtime_optimization_gate` 的共享阶段状态从裸 `object` 收窄到明确的增量状态边界；保留分阶段
  写入/读取语义，不引入宽泛 `Any` 或运行时 MRO。
- 同批将 gate 分片中 30 个不受支持的跨对象属性注解改为普通赋值，并为两个 ABI probe 增加窄的
  `describe()`/opaque LLVM value 协议；不改变 probe 判定或错误传播。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors`（gate 分片 + facade，保留动态 `reportAny` warnings）；
  coding-standard strict `882 modules / 0 findings`。gate 单测 `92 passed / 745 subtests`，另有 3 个既有
  callable-storage 汇总布尔证据基线失败（`errors=[]`，失败项已定位为旧 source guard，不是本批状态异常）。
- 全仓手写 BasedPyright（排除 ANTLR）降至 `884 files / 4628 errors / 27854 warnings`；剩余主要集中在
  numeric、HIR builder/semantic fragments、MIR ownership/cleanup fragments，PRE-013 仍未完成。

### 2026-09-30 收口范围冻结与剩余项记录

- 本轮已提交的核心重构批次保持在可审查范围：TypeFlow engine host contracts、reporting type-relation ownership、
  vref codegen/HIR metadata boundary 均已完成，并通过各自的窄静态检查与精准测试。
- 按“尽快收口”要求，次要库存暂不继续扩张处理，明确保留以下未完成项：`tools/compiler_gate_steps/` 的动态
  `SimpleNamespace` gate state 类型化、numeric/adapter 等零散 codegen fragments、composition-root session/collaborator
  完整迁移、40 个大模块及 PRE-010 长函数拆分、PRE-011 动态访问边界，以及 PRE-013 全量 BasedPyright、ABI、LLJIT/native
  回归。该列表是待办而非完成声明。
- 未修改生成 ANTLR、registry/Unicode 产物或 `lljit/` 子模块；当前提交仅包含已验证的实现和审计记录。

### 2026-09-30 PRE-004 vref codegen contract closure

- 为 `cyc/codegen/vref.py` 建立显式组合 host contract，补齐 vref 指令所需的 IR、trap、phi、unsigned 和 class-pointer
  能力；使用 `mir_instruction_dest`、HIR metadata 收窄与 MIR 参数校验，消除开放式 `self`、可空 destination 和
  未解析 payload 访问，不改变 vref ABI、类型检查、动态调用或 class pointer adjustment 行为。
- 同步让 `VrefTableCodegenHost` 组合 wrapper host contract，并恢复 `VrefWrapperCodegenMixin` 的 runtime-empty host
  MRO 边界，避免静态 contract stub 遮蔽运行时 fragment。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 75 warnings`；compiler coding-standard strict
  `519 modules / 0 findings`；vref 单元/结构/集成测试 `234 passed / 42 subtests`。
- 仍未完成：全仓 BasedPyright（当前含生成 ANTLR 的原始快照为 `12895 errors / 32925 warnings`，生成目录不计入
  手写债务）、tools gate 分片、三大 composition root 完整迁移、长函数及 PRE-013 ABI/LLJIT/native 全量门禁。

### 2026-09-30 PRE-004 vref HIR metadata boundary

- 将 vref container-boundary 的 `hir_type` 从可选值收窄为 lowering 保证存在的 `HirType`，新增
  `required_mir_var_hir_type` 并在 dynamic/static type-object dispatch 与 vref call 中统一使用；消除
  `LLVMCodeGen` 组合 root 的最后一条 `_retain_value_for_container_boundary` 签名冲突。
- 验证：`llvm_gen.py`、vref contract/dispatch 目标 BasedPyright `0 errors`；compileall、Ruff、compiler
  coding-standard `519 modules / 0 findings`；vref 相关测试 `234 passed / 42 subtests`。
- 仍未完成：tools gate 分片、全仓静态库存、三大 root 的完整 session/collaborator 迁移、长函数和 PRE-013 最终门禁。

### 2026-09-30 PRE-013 post-vref static resample

- 排除 `cyc/grammar/antlr/` 后重新运行手写 Python BasedPyright：`883 files / 11639 errors / 27945 warnings`。
- 相比 vref 批次前的 `883 files / 11840 errors / 28248 warnings`，本批次减少 201 errors 与 303 warnings；剩余错误
  主要集中在 `tools/compiler_gate_steps/` 的动态 gate state、`cyc/codegen/numeric.py` 以及少量 compiler
  fragment，不能用 TypeFlow 或局部 codegen 0-error 代替全仓门禁。

### 2026-09-30 PRE-002 reporting type-relation ownership closure

- 删除 `typeflow/reporting.py` 中重复的 `SemanticHIRTypeRelation` 实现，统一由
  `typeflow/reporting_type_relation.py` 作为唯一 owner；`reporting.py` 保留同名兼容导出，保持既有 import/API
  兼容，不改变 HIR 报告、子类型判断或 TypeFlow 行为。
- 验证：目标模块 compileall、Ruff、BasedPyright（`0 errors / 7 warnings`）通过；相关 TypeFlow 测试
  `2163 passed / 587 subtests` 通过。
- 仍未完成：`typeflow/` 与 `tools/` 的全量 BasedPyright、三大 composition root 完整 session/collaborator
  迁移、40 个大模块/长函数拆分及 PRE-013 全量 ABI/LLJIT/native 门禁。

### 2026-09-30 PRE-002 literal/pattern host contract（本轮收口）

- 为 `typeflow/engine_literals_and_patterns.py` 建立 `_LiteralPatternHost` 最小宿主协作契约，覆盖模式绑定、
  list/array/set/tuple/dict literal 构造、静态 tuple/array facts 与 hashability 检查；不改变常量折叠、类型收窄、
  payload ownership 或容器 cleanup 语义。
- 验证：目标 Ruff、BasedPyright `0 errors / 65 warnings`、完整 TypeFlow `2129 passed / 383 subtests`；提交
  `b25da5d0 refactor(typeflow): contract literal pattern host`。
- 当前 `basedpyright typeflow` 快照为 `21 errors / 8004 warnings`。剩余错误集中在 composition-root 对协议
  self 的静态绑定、reporting 的历史导入环与少量 object 边界；它们记录为后续结构债务，不在本轮扩大高风险重构。

### 当前收口范围与暂缓项

- 本轮以行为安全和可审查提交为优先；`typeflow/` 的 21 条级联静态错误、三大 composition root 完整
  session/collaborator 迁移、40 个大模块实拆、长函数 PRE-010、动态访问 PRE-011，以及 PRE-013 全量
  compileall/Ruff/BasedPyright、ABI/LLJIT/native 门禁仍未宣称完成。
- `tools/` 与其编号分片、reader/prepare/verify 长职责继续保留独立待办；生成代码、ANTLR、primitive registry、
  Unicode 数据和 `lljit/` 子模块不计入本轮人工改造范围。

### 2026-09-30 PRE-002 engine API/reporting contract

- 新增 `typeflow/engine_api.py`，以 `TypeFlowEngineAPI`/`TypeFlowEngineFactory` 隔离公开分析入口；fixture、
  incremental session 和 HIR reporting 不再把具体 `TypeFlowEngine` mixin MRO 当作调用方类型。
- 将 reporting 结果模型提取到 `reporting_models.py`，并建立独立 `reporting_type_relation.py` 关系实现，减少
  facade 与职责分片的循环导入；保持报告对象、函数模块身份和 TypeFlow 行为兼容。
- 验证：Ruff、compileall、TypeFlow 相关测试 `2163 passed / 587 subtests`；全量 TypeFlow BasedPyright 快照
  降至 `2 errors / 7951 warnings`。剩余 2 条为 `abstract_value` 与 value-domain/operations 的真实导入环，
  未用 suppression 掩盖，继续作为独立结构债务处理。

### 2026-09-30 PRE-002 value metadata domain

- 新增 `typeflow/value_metadata.py` 作为 `UNKNOWN_CONST`、`DELETED_CONST`、`TypeCertainty` 和
  `LazyIteratorEffect` 的 feature-neutral owner；`value_domain.py` 保留兼容转口，`abstract_value` 与
  `value_operations` 不再反向依赖它。
- lazy-iterator effect 的 opaque 元数据在 `engine_lazy_iterator_effects.py` 进入 `AbstractValue` 消费边界时
  使用局部显式 `cast`，不改变实际 payload、ownership、StopIteration 或 cleanup 行为。
- 验证：TypeFlow BasedPyright `0 errors / 7947 warnings`、Ruff、compileall、相关测试 `2163 passed /
  587 subtests`；提交 `8324724c`。

### 2026-09-30 PRE-001 handwritten coding-standard closure

- 对本轮新增/迁移的 TypeFlow adapter、engine API、reporting contract 做安全 Ruff format，并为 Protocol
  公开入口补齐中文 Docstring；未改动运行时分派、ABI、ownership 或异常语义。
- 全仓手写 Python strict coding-standard 已验证为 `881 modules / 0 findings`；提交
  `5e05be23 style(typeflow): close handwritten coding standard findings`。

### 2026-09-30 PRE-002 statement transfer host contract

- 为 `typeflow/engine_statement_transfer.py` 建立显式宿主协作契约，覆盖 exception edge/payload/handler refinement、
  module/global declaration、invoke/return transfer 与 expected annotation；保持 zero-cost EH 的 handler 顺序、
  payload ownership、声明 storage 与 cleanup 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 60 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `518 errors / 8573 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 summary materialization host contract

- 为 `typeflow/engine_summary_materialization.py` 建立显式宿主协作契约，覆盖 summary return 的 field/index/deref/
  contained materialization、static container fact 更新与路径识别；补齐无值 `Return` 的安全分支，不改变 summary
  ownership、field/index facts、deletion 或 cleanup 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 46 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `561 errors / 8613 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 function specialization host contract

- 为 `typeflow/engine_function_specialization.py` 建立显式宿主协作契约，覆盖 generic binding、declared metadata
  substitution、ref upcast、empty-dict coercion 与 dataclass IR annotation rewrite；明确 `current_module` 边界，
  不改变 specialization、generic bounds、reference ownership 或 declared effect 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 66 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `604 errors / 8674 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 function keys host contract

- 为 `typeflow/engine_function_keys.py` 建立显式宿主协作契约，覆盖 function registration、storage/static
  specialization key、generic binding、cref autobind 与 declared-storage coercion；明确 `current_module` 和
  specialization state 边界，不改变 overload、generic 或 reference ownership 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 44 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `635 errors / 8671 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 operators host contract

- 为 `typeflow/engine_operators.py` 建立显式宿主协作契约，覆盖 identity/reference、list/tuple concat、binary
  overload、pointer arithmetic、lambda capture escape 与 child-delete path；保留 `_next_container_site` 的状态
  生命周期，不改变 operator、ownership 或 StopIteration effect 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 54 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `667 errors / 8717 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 assignment/expected host contract

- 为 `typeflow/engine_assignment_and_expected.py` 建立显式宿主协作契约，覆盖 assignment/tuple target、expected
  annotation、variant/typeof/unary/binop 反推、global/nonlocal 与 move/field 写回；补齐未解析 exception annotation
  的 unknown 分支，不改变 assignment、borrow/ownership、tuple facts 或 diagnostic 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 61 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `705 errors / 8785 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 field values host contract

- 为 `typeflow/engine_field_values.py` 建立显式宿主协作契约，覆盖 module/class field、contained field、module
  namespace 和 method-call surface value 推导；不改变 deleted/moved/deallocated checks、field facts、method
  overload 或 ownership 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 38 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `743 errors / 8842 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 static membership effects host contract

- 为 `typeflow/engine_static_membership_effects.py` 建立显式宿主协作契约，覆盖 lazy iterator 的 static
  membership/bool reduction consumption、pending/stop batches 与 iterator metadata 写回；不改变 StopIteration、
  lazy cursor、payload ownership 或 cleanup 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 29 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `780 errors / 8895 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 static membership host contract

- 为 `typeflow/engine_static_membership.py` 建立显式宿主协作契约，覆盖 tuple/list/set/dict/iterator 的静态
  membership、动态 key marker、类型重叠和常量结果分析；不改变未知值三态结果、容器事实或 key/value ownership。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 60 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `811 errors / 8937 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 slice values host contract

- 为 `typeflow/engine_slice_values.py` 建立显式宿主协作契约，覆盖 sequence protocol effects、slice result/access、
  static list/tuple prefix facts 与 ref/contained-object metadata；不改变切片边界、容器 ownership、StopIteration
  或 summary cleanup 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 50 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `844 errors / 8977 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 sequence assignment host contract

- 为 `typeflow/engine_sequence_assignment.py` 建立显式宿主协作契约，覆盖 sequence `__setitem__`/`__getitem__`
  dispatch、prepared method summary、mapped lvalue target 与 ref return 写回；不改变 lvalue ownership、静态
  container facts、StopIteration 或 cleanup 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 57 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `883 errors / 9028 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 unary/membership host contract

- 为 `typeflow/engine_unary_membership.py` 建立显式宿主协作契约，覆盖 unary/dunder effect、class operator summary、
  membership type/hash/static-result 分析；不改变 operator dispatch、StopIteration、hashability 或 payload/cleanup
  语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 42 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照为 `922 errors / 9084 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-013 hand-written Ruff closure

- 修复 `cyc/_main_dependencies.py` 与 `typeflow/engine_reference_values.py` 的导入排序；生成的
  `cyc/grounding/primitive_types.py` 只记录为生成源，不直接修改。
- 最终快速门禁：compileall 通过；排除 ANTLR 与生成 primitive registry 后 Ruff 通过；coding-standard strict
  `876 modules / 0 findings`；feature ownership audit `0 findings`；ownership 单测 `2 passed`。
- 仍保留：tools 编号分片与大批 BasedPyright 类型债务、adapter 动态边界、composition-root 完整迁移、长函数
  拆分，以及 PRE-013 全量 BasedPyright / ABI / LLJIT/native 回归。

### 2026-09-30 PRE-002 tools compiler-gate CLI payload contract

- 为 `tools/compiler_gate_cli.py` 增加显式 gate payload 映射收窄，消除动态 `object` 访问和静态循环导入告警；保持
  CLI 参数、summary 输出、失败回传与 gate 执行顺序不变。
- 验证：compileall、Ruff、BasedPyright `0 errors / 44 warnings`；全仓 coding-standard strict `876 modules / 0 findings`；
  ownership audit 通过。
- tools 编号分片、reader/prepare/verify 长职责、adapter 动态类型债务、composition-root 迁移及 PRE-013 最终
  ABI/LLJIT/native 门禁仍未完成，继续保留在待办中。

### 2026-09-30 PRE-002 iterator/unpack host contract

- 为 `typeflow/engine_iterator_and_unpack.py` 建立显式宿主协作协议，覆盖 iterator cursor/StopIteration、star/kwstar
  unpack、静态 tuple/list/dict entries、lvalue 写回与 lazy iterator effects；同时收紧 current-module、storage type
  与 keyword unpack 返回类型边界，不改变 iterator ownership、参数展开、cleanup 或异常语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 57 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照降至 `1408 errors / 9663 warnings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数拆分以及 PRE-013 最终 ABI/LLJIT/native 门禁
仍未完成。

### 2026-10-02 PRE-002 MIR array-index loop host closure

- `ArrayIndexLoopLoweringMixin` 通过窄 `_ArrayIndexLoopHost` contract 解耦数组 index/enumerate 循环的 target binding、固定长度 CFG、callable-storage metadata 与 cleanup 协作；`enumerate` source 在 fragment 边界显式收窄为 `HirCall`，不改变数组遍历顺序、payload/ownership、zero-cost EH 或 ABI。
- 目标文件 BasedPyright `0 errors`（18 warnings）、Ruff/compileall/coding-standard/feature ownership 通过，iterator/EH 窄回归 `205 passed`。MIR 全包由 `1,164` 降至 `1,147 errors / 3,519 warnings`；其余 iterator/loop、composition-root、生成边界与最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-002 MIR array-iterator loop host closure

- `ArrayIteratorLoopLoweringMixin` 通过窄 `_ArrayIteratorLoopHost` contract 解耦保存型数组迭代器的 state-slot、target binding、callable metadata、CFG 与 cleanup；`enumerate` source 在 fragment 边界显式收窄为 `HirCall`，不改变 iterator state 更新、ownership、zero-cost EH 或 ABI。
- 目标文件 BasedPyright `0 errors / 60 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，iterator/EH `205 passed`，exception integration `282 passed / 35 subtests`。MIR 全包由 `1,147` 降至 `1,118 errors / 3,438 warnings`；其余 iterator/loop、composition-root 与最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-002 MIR tuple-iterator loop host closure

- `TupleIteratorLoweringMixin` 通过窄 `_TupleIteratorLoopHost` contract 解耦 tuple iterator 的 tuple-slot/index-slot、case dispatch、target binding、callable ABI 与 cleanup；`enumerate` source 在 fragment 边界显式收窄为 `HirCall`，不改变 tuple case 顺序、ownership、zero-cost EH 或 ABI。
- 目标文件 BasedPyright `0 errors / 72 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，iterator/EH `205 passed`，exception integration `282 passed / 35 subtests`。MIR 全包由 `1,118` 降至 `1,085 errors / 3,328 warnings`；其余 iterator/loop、composition-root 与最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-002 MIR list-iterator loop host closure

- `ListIteratorLoopLoweringMixin` 通过窄 `_ListIteratorLoopHost` contract 解耦保存型 list iterator 的 list/index/owned slots、target binding、元素 callable metadata、CFG 与 cleanup；`enumerate` source 在 fragment 边界显式收窄为 `HirCall`，不改变 list iterator state、ownership、zero-cost EH 或 ABI。
- 目标文件 BasedPyright `0 errors / 68 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，iterator/EH `205 passed`，exception integration `282 passed / 35 subtests`。MIR 全包由 `1,085` 降至 `1,050 errors / 3,253 warnings`；其余 iterator/loop、composition-root 与最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-002 MIR range loop host closure

- `RangeLoopLoweringMixin` 通过窄 `_RangeLoopHost` contract 解耦 range 参数 lowering、方向条件、loop target binding、CFG 与 cleanup；range source 在 fragment 边界显式收窄为 `HirCall`，不改变 step=0 检查、正/负步进语义、ownership、zero-cost EH 或 ABI。
- 目标文件 BasedPyright `0 errors / 36 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，range/typeflow 窄回归 `17 passed`。MIR 全包由 `1,050` 降至 `1,032 errors / 3,182 warnings`；其余 iterator/loop、composition-root 与最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-002 MIR sequence-protocol loop host closure

- `SequenceLoopLoweringMixin` 通过窄 `_SequenceLoopHost` contract 解耦 `__len__`/`__getitem__` receiver、method dispatch、index CFG、target binding 与 zero-cost unwind；`enumerate` source 在 fragment 边界显式收窄为 `HirCall`，不改变 sequence protocol 调用顺序、vref clean ABI、ownership、zero-cost EH 或 ABI。
- 目标文件 BasedPyright `0 errors / 54 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，sequence/EH 窄回归 `54 passed`。MIR 全包由 `1,032` 降至 `1,004 errors / 3,071 warnings`；其余 iterator/loop、composition-root 与最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-002 MIR hash-iterator loop host closure

- `HashIteratorLoopLoweringMixin` 通过窄 `_HashIteratorLoopHost` contract 解耦 dict/set iterator 的 collection/index/owned slots、target binding、set callable metadata、occupied-slot CFG 与 cleanup；`enumerate` source 在 fragment 边界显式收窄为 `HirCall`，不改变 dict/set iteration 顺序、ownership、zero-cost EH 或 ABI。
- 目标文件 BasedPyright `0 errors / 73 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，iterator/EH `205 passed`。MIR 全包由 `1,004` 降至 `970 errors / 3,000 warnings`；其余 iterator/loop、composition-root 与最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-002 MIR loop composition host closure

- `LoopLoweringMixin` 通过窄 `_LoopHost` contract 收敛 range、container、iterator、sequence protocol 的 dispatch、target binding、tuple unpack 与 cleanup 能力；未知 iterable type 现在显式走 general-loop error 边界，不改变分派优先级、循环语义、ownership、zero-cost EH 或 ABI。
- 目标文件 BasedPyright `0 errors / 68 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，container/loop/EH 窄回归 `69 passed`。MIR 全包由 `970` 降至 `916 errors / 2,986 warnings`；剩余 iterator/loop、composition-root 与最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-002 MIR dict-view storage/loop host closure

- `DictViewLoweringMixin` 通过窄 `_DictViewHost` contract 解耦 view storage 初始化、borrowed source ownership、dict key/value projection、items tuple materialization、index CFG 与 target metadata；enumerate source 在 fragment 边界显式收窄为 `HirCall`，不改变 borrowed view 生命周期、ownership、zero-cost EH 或 ABI。
- 目标文件 BasedPyright `0 errors / 95 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，dict-view/EH 窄回归 `19 passed`。MIR 全包由 `916` 降至 `873 errors / 2,936 warnings`；其余 iterator/loop、composition-root 与最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-002 MIR iterator-protocol loop host closure

- `IteratorLoopLoweringMixin` 通过窄 `_IteratorLoopHost` contract 解耦 `__iter__`/`__next__` receiver、resolved method dispatch、StopIteration zero-cost EH layout、vref clean ABI 与 loop target/cleanup；`enumerate` source 在 fragment 边界显式收窄为 `HirCall`，不改变异常转移、ownership 或 ABI。
- 目标文件 BasedPyright `0 errors / 90 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，iterator protocol/EH 窄回归 `74 passed`。MIR 全包由 `873` 降至 `825 errors / 2,845 warnings`；其余 iterator/loop、composition-root 与最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-09-30 PRE-002 expression/predicate/invoke host contracts

- 为 `typeflow/engine_expression_dispatch.py`、`engine_expected_predicates.py` 与 `engine_invoke.py` 建立显式宿主
  协作协议，覆盖表达式分派、谓词期望推导、callable/type-object invoke、参数展开与 callable storage fallback；
  同时将 TypeLiteral 未解析注解转为明确 TypeFlowError，不改变正常表达式、泛型、ownership 或调用布局语义。
- 验证：目标 compileall、Ruff、BasedPyright 均为 `0 errors`；完整 TypeFlow `2129 passed / 383 subtests`；全目录
  TypeFlow 静态快照降至 `1285 errors / 9486 warnings`。
- static operators 的数值常量比较仍需独立的精确常量类型契约；adapter、tools 其余库存、composition-root、长
  函数拆分和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 declared-effects host contract

- 为 `typeflow/engine_declared_effects.py` 建立显式宿主协作协议，覆盖声明式 return/field/index/global effect metadata
  解析、字段路径识别与参数索引映射；补齐 Return 无值分支，保持 effect ownership、字段路径和外部 summary 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 50 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照降至 `1256 errors / 9456 warnings`。
- static operators 数值常量契约、adapter/tools 其余库存、composition-root、长函数拆分及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 lazy iterator/bool reduction effects contract

- 为 `typeflow/value_domain.py` 明确 `LazyIteratorEffect` 的 `AbstractValue`/`Expr` 元数据边界，并为
  `engine_lazy_iterator_effects.py`、`engine_bool_reduction_effects.py` 建立显式宿主协作协议；保持 lazy cursor、
  StopIteration、短路 bool reduction、payload ownership 与 cleanup 语义。
- 验证：目标 compileall、Ruff、BasedPyright 分别为 `0 errors / 39 warnings` 与 `0 errors / 41 warnings`；完整
  TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至 `1167 errors / 9334 warnings`。
- static operators 数值常量比较、adapter/tools 其余库存、composition-root、长函数拆分及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 call argument projection host contract

- 为 `typeflow/engine_call_argument_projection.py` 建立显式宿主协作协议，覆盖 star/kwstar 参数投影、builtin expected
  annotation、lvalue 参数稳定表达式与 keyword/positional 布局；保持参数展开顺序、expected propagation 和调用 ABI。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 51 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照降至 `1090 errors / 9237 warnings`。
- static operators 数值常量契约、adapter/tools 其余库存、composition-root、长函数拆分及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 assignability/generic expected host contracts

- 为 `typeflow/engine_assignability.py` 与 `engine_generic_expected_types.py` 建立显式宿主协作协议，覆盖 generic
  binding、storage assignability/coercion、class type substitution、expected return/static argument 推导与 literal
  folding；明确 current-module 和 TypeLiteral unresolved 分支，不改变泛型绑定、容器/ref ownership 或调用布局。
- 验证：目标 compileall、Ruff、BasedPyright 分别为 `0 errors / 51 warnings` 与 `0 errors / 82 warnings`；完整
  TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至 `1008 errors / 9193 warnings`。
- static operators 数值常量契约、adapter/tools 其余库存、composition-root、长函数拆分及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-002 static operators constant contract

- 为 `typeflow/engine_static_operators.py` 建立显式宿主协作协议，并将跨类型静态比较收窄到明确的 numeric/string
  常量分支；保持 unary/binary overload、tuple ordering、equality 和 division/error 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 42 warnings`；完整 TypeFlow `2129 passed / 383 subtests`；
  全目录 TypeFlow 静态快照降至 `962 errors / 9131 warnings`。
- adapter/tools 其余库存、composition-root、长函数拆分及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-002 lvalue cleanup host contract

- 为 `typeflow/engine_lvalue_cleanup.py` 建立显式宿主协作契约，覆盖 field/index lvalue 写回、delete/escape、
  for binding、iterator element ownership 与 tuple target 分发；不改变 deleted-slot、parameter child-delete、
  escape、local-ref/contained-object 或 cleanup 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 69 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `1494 errors / 9798 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数拆分以及 PRE-013 最终 ABI/LLJIT/native
  门禁仍未完成。

### 2026-09-30 PRE-002 method dispatch host contract

- 为 `typeflow/engine_refine_method_dispatch.py` 建立显式宿主协作契约，覆盖 interface slot 调用、hard/soft
  interface annotation substitution、field storage、slice field value 与 class MRO method lookup；不改变接口
  dispatch、generic substitution、readonly builtin method、field ABI 或 summary ownership 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 49 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `1452 errors / 9725 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数拆分以及 PRE-013 最终 ABI/LLJIT/native
  门禁仍未完成。

### 2026-09-30 PRE-002 class patterns host contract

- 为 `typeflow/engine_class_patterns.py` 建立显式宿主协作契约，覆盖 tuple/class pattern、typeof equality/identity、
  field/index/deref refinement 与 type-object target narrowing；不改变模式匹配、环境分支收窄、静态 index facts
  或 ref/lvalue ownership 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 56 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `1624 errors / 9980 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数拆分以及 PRE-013 最终 ABI/LLJIT/native
  门禁仍未完成。

### 2026-09-30 PRE-002 symbol resolution host contract

- 为 `typeflow/engine_symbol_resolution.py` 建立显式宿主协作契约，覆盖函数/模块查找、import alias、type alias、
  annotation visibility、vref/interface bounds 与 inheritance validation；收紧 wildcard import 与 current-module
  状态边界，不改变符号可见性、别名解析、generic class closure 或模块依赖语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 71 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `1578 errors / 9924 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数拆分以及 PRE-013 最终 ABI/LLJIT/native
  门禁仍未完成。

### 2026-09-30 PRE-002 builtin calls host contract

- 为 `typeflow/engine_builtin_calls.py` 建立显式宿主协作契约，覆盖 primitive/type/print/dict/container constructor
  expected annotations、callable parameter projection 与 class `__bool__`/`__str__` overload；收紧 expected layout
  返回类型，不改变 builtin 参数布局、constructor dispatch、overload 选择或 ownership 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 57 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `1536 errors / 9853 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数拆分以及 PRE-013 最终 ABI/LLJIT/native
  门禁仍未完成。

### 2026-09-30 PRE-002 type-object builtins host contract

- 为 `typeflow/engine_type_object_builtins.py` 建立显式宿主协作契约，覆盖 type-object constructor、str overload、
  class dispatch、len metadata 与 iterator static facts；不改变 primitive/class construction、interface dispatch、
  静态容器长度、iterator child facts 或 summary ownership 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 64 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `1716 errors / 10134 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数拆分以及 PRE-013 最终 ABI/LLJIT/native
  门禁仍未完成。

### 2026-09-30 PRE-002 expected method call host contract

- 为 `typeflow/engine_expected_method_call.py` 建立显式宿主协作契约，覆盖 method receiver expected annotation、
  generic class binding、dict/set/str builtin receiver 推导与 method-call effect application；收紧 current-module
  状态写回边界，不改变 generic inference、method overload、container receiver 或 ownership 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 51 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `1672 errors / 10052 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数拆分以及 PRE-013 最终 ABI/LLJIT/native
  门禁仍未完成。

### 2026-09-30 PRE-002 sequence values host contract

- 为 `typeflow/engine_sequence_values.py` 建立显式宿主协作契约，覆盖静态 tuple/list/dict entries、prefix tail
  child facts、sequence `__getitem__` 推导与 StopIteration/summary effects；同时收紧 prefix ownership fact 的
  字符串边界，不改变 index dispatch、容器常量、引用读取、contained-object 或 summary cleanup 语义。
- 验证：目标 compileall、Ruff、BasedPyright `0 errors / 95 warnings`；完整 TypeFlow `2129 passed /
  383 subtests`；全目录 TypeFlow 静态快照降至 `1757 errors / 10212 warnings`；coding-standard strict
  `876 modules / 0 findings`。
- adapter、tools 其余静态债务、composition-root 完整迁移、长函数拆分以及 PRE-013 最终 ABI/LLJIT/native
  门禁仍未完成。

### 2026-09-30 PRE-004 function codegen host MRO closure

- 将 `FunctionCodegenHost` 接入 `FunctionCodegenMixin` 的 composition-root MRO，并在 host stub 中声明 terminator
  helper 协作方法；修复了 fragment 自身可调用但静态 host 不完整的问题，不改变 return/branch/trap/EH 发射逻辑。
- 验证：function codegen structure `6 passed / 7 subtests`，目标 BasedPyright `0 errors / 0 warnings`，Ruff、
  compileall 与 compiler coding-standard `519 modules / 0 findings` 通过。
- 其余 codegen numeric/objects/externs 静态库存、长函数和 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-004 EH catch field host contract

- 补齐 `EHCodegenHost` 对 caught-message value、`i8`/`i64` 类型能力的静态声明，使 catch/payload 字段 fragment 的
  runtime-empty host 与实际组合 root 一致；不改变 begin/end catch、payload/message 读取或 exception-state 写入。
- 验证：目标 BasedPyright `0 errors / 5 warnings`，Ruff、compileall 与 EH structure `4 passed` 通过。
- zero-cost EH 全量 integration、其余 EH fragment 静态库存和 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 residual codegen host contracts

- 收口 `ContainerCleanupCodegenMixin` 的 composition-root host 标注，并补齐 dict runtime set、vref result-layout
  field projection 与 wrapper builder 的静态协作声明；这些修改只收窄已有 provider 边界，不改变 container/vref ABI。
- 验证：相关四组 structure tests `30 passed / 64 subtests`，compiler coding-standard `519 modules / 0 findings`，
  目标 BasedPyright 错误清零，compileall/Ruff 通过。
- `numeric.py`、`objects.py`、`externs.py`、`inline_builtins.py` 等大库存及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 vref wrapper and array-retain boundaries

- 补齐 vref wrapper builder 的组合根字段声明，并将 wrapper cache 中已由 codegen 创建的 function value 在调用边界
  显式收窄；同步修正 direct array retain 的 callable-storage ABI 参数 contract，保持 wrapper、array ownership 和 ABI。
- 验证：vref wrapper structure `8 passed / 16 subtests`，目标 BasedPyright 错误清零，Ruff、compileall 与 compiler
  coding-standard `519 modules / 0 findings` 通过。
- numeric/objects/externs 等大模块、EH/containers 其余静态库存与 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 container dispatcher host contract

- `containers.py` 在 dispatcher 边界显式收窄为既有 list/dict/set/cleanup host contracts，并统一复用 cleanup
  operand/metadata 解析；不改变 metadata projection、容器操作顺序或 runtime ABI。
- 验证：目标 BasedPyright `0 errors / 3 warnings`，Ruff/compileall 通过；container 结构与 backend audit 精准测试
  `22 passed / 26 subtests`。
- numeric/objects/externs 等大模块及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-004 global declaration host contract

- 新增 `global_codegen_host` 静态 contract，明确 module global cache、callable-storage ABI、tuple layout、initializer
  与 linkage provider；`globals.py` 不再依赖开放式 `self`，LLVM composition root 在调用边界显式适配。
- 验证：目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall、compiler coding-standard `520 modules / 0 findings`；
  module global initializer/read 精准集成 `3 passed`。
- 其余 codegen 大模块、全量 BasedPyright 与 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-004 class layout host contract

- 新增 `class_codegen_host` 静态 contract，明确 HIR class map、callable-storage metadata、field layout 与 LLVM type
  provider；`classes.py` 的 class layout lowering 不再依赖开放式 `self`，LLVM composition root 在调用边界适配。
- 验证：目标 BasedPyright `0 errors / 1 warning`，Ruff、compileall、compiler coding-standard `521 modules / 0 findings`；
  class value/field assignment 精准集成 `26 passed`。
- 其余 codegen 大模块、全量 BasedPyright 与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-004 function body/declaration contract completion

- 补齐 `FunctionCodegenHost` 的 return/reference/receiver/parameter layout 方法，并将逐函数 builder/cache/EH 状态声明为
  明确的 function-entry 生命周期；MIR HIR-type 与 backend function value 只在消费边界收窄。
- 验证：body/declaration BasedPyright 均 `0 errors`（body 7 warnings、declaration 0 warnings），Ruff、compileall、
  compiler coding-standard `521 modules / 0 findings`，function structure `6 passed / 7 subtests`。
- 其余 codegen 大模块、composition-root provider 签名统一与 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 dict instruction dispatch host contract

- 补齐 `DictContainerHost` 对 dict new/copy/set/lookup/index/membership dispatch、value retain 与 value destructor
  的静态协作声明，使 `dict_container_instruction_dispatch.py` 的 composition-root 边界覆盖实际调用面；不改变
  dict metadata、payload ownership、cleanup 顺序或 runtime ABI。
- 验证：目标 BasedPyright `0 errors / 6 warnings`，Ruff、compileall 与 dict structure `6 passed / 8 subtests`
  通过。
- numeric/objects/externs/inline_builtins 大模块、其余 EH/vref 静态库存、composition-root 完整迁移和 PRE-013
  最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-004 EH/set/vref table host contract completion

- 补齐 `EHCodegenHost` 的 invoke/throw/rethrow、personality、callable retain 与 function-cache 协作声明；补齐
  `SetContainerHost` 的 dispatch/element-retain 声明，以及 `VrefTableCodegenHost` 的 type-object、vtable、manifest
  与 witness-index provider 声明。所有修改仅收窄既有 fragment/composition-root 边界，不改变 zero-cost EH、set
  ownership、vref table ABI 或 native IR 生成。
- 验证：相关 7 个 codegen 模块 BasedPyright `0 errors`，Ruff、compileall 通过；EH/set/vref structure tests
  `18 passed / 28 subtests`。
- numeric/objects/externs/inline_builtins 大模块、LLVM composition-root 签名冲突、长函数拆分和 PRE-013 最终
  ABI/LLJIT/native 门禁仍未完成。

### 2026-09-30 PRE-004 extern declaration host contract

- 新增 runtime-empty `ExternDeclCodegenHost`，将 runtime symbol、primitive type mapping、memory/container/EH extern
  declaration 所需的 LLVM type/building 能力从 `ExternDeclCodegenMixin` 的开放式 `self` 收窄为显式 host boundary；
  不改变任何外部符号、函数签名或 native ABI。
- 验证：extern declaration 模块 BasedPyright `0 errors / 39 warnings`，Ruff、compileall 通过。
- numeric/objects/inline_builtins/LLVM composition-root 签名冲突、长函数拆分和 PRE-013 最终 ABI/LLJIT/native
  门禁仍未完成。

### 2026-09-30 收口快照与明确暂缓项

- extern host 与状态初始化修正后，compiler coding-standard strict 为 `522 modules / 0 findings`；codegen 全目录
  BasedPyright 快照为 `383 errors / 1275 warnings`，剩余错误集中在 `numeric.py` 205、`objects.py` 98、
  `inline_builtins.py` 40 与 `llvm_gen.py` 40。
- 本轮暂不继续展开这四个高耦合库存，避免在 tokens/时间受限时引入跨职责行为风险；其余 TypeFlow/tools 静态债务、
  TypeInferrer/MirLowerer/LLVMCodeGen 完整 session/collaborator 解耦、长函数拆分，以及 PRE-013 全量 compile/test、
  ABI、LLJIT/native 验证仍明确保持未完成，供人工 review 前继续处理。

### 2026-09-30 PRE-004 function host static composition boundary

- `FunctionCodegenMixin` 在运行时继续保留空 `FunctionCodegenHost` marker，静态 composition root 改用空 base；function
  fragments 仍通过 `FunctionCodegenHost` self contract 获取 capability，避免 Protocol 直接进入 `LLVMCodeGen` 多重
 继承，不改变实际 MRO、function ABI 或 terminator 行为。
- 验证：function structure `6 passed / 7 subtests`；LLVM root BasedPyright 错误由 40 降至 35。
- Vref/cleanup host protocol 冲突、numeric/objects/inline_builtins 静态库存、TypeFlow/tools、长函数及 PRE-013
  最终门禁仍未完成。

### 2026-09-30 PRE-004 vref/root adapter 收口

- `VrefCodegenMixin` 增加静态 fragment host contract 与 runtime-empty root marker；vref fragment 的 self capability
  继续由窄协议声明，避免 vref Protocol 直接进入 `LLVMCodeGen` 多重继承。
- `llvm_gen.py` 对 extern/function/EH/value/vref dispatcher 调用统一使用显式 host view；不改变 vref table、payload
  ownership、zero-cost EH 或 native IR ABI。
- 验证：vref 模块 BasedPyright `0 errors / 88 warnings`，Ruff/compileall 通过；LLVM root 当前仍有 25 个既有
  多重继承签名冲突，numeric/objects/inline_builtins 静态库存及 PRE-013 最终门禁仍未完成。

### 2026-09-30 PRE-004 composition-root host contract closure

- 完成 numeric/object/inline builtin dispatcher 的显式 host view，并统一 call/container/variant cleanup 的静态签名：
  builder/module 可选参数、callable payload、tuple cleanup、array destructor metadata 与 operand 可空性均与实际
  provider 对齐；LLVM composition root 以 `ABC` 承载动态 mixin，并仅保留一处窄的 override 诊断说明。
- 验证：compiler coding-standard strict `525 modules / 0 findings`；codegen BasedPyright `0 errors / 754 warnings`；
  Ruff、compileall 通过；operator/heap/IR-factory/call structure 精准测试 `63 passed / 57 subtests`。
- warnings 为既有静态库存；TypeFlow/tools、完整 session/collaborator 拆分、长函数及 PRE-013 全量编译器、ABI、
  LLJIT/native 门禁仍记录为未完成，不在本批次宣称完成。

### 2026-09-30 PRE-013 tools gate JSON contract batch

- 新增 `object_map` 作为 gate JSON object 的统一类型收窄边界，收紧 compiler gate blockers/combine/evidence、
  Fibonacci schema、TypeFlow report worker queue 与 MIR/HIR AST visitor 的静态契约；不改变 gate 判定、错误传播、
  子进程超时或审计结果语义。
- 验证：相关 BasedPyright `0 errors`；Ruff、compileall、全仓 coding-standard `888 modules / 0 findings`；
  compiler gate 精准回归 `31 passed / 20 subtests`。tools 全目录静态错误由 `135` 降至 `99`，剩余集中在 LLJIT
  producer/status/report 工具及少量 schema，继续按独立批次处理。

### 2026-09-30 PRE-013 TypeFlow report JSON contract batch

- 新增 `tools/json_contracts.py`，统一 TypeFlow report CLI/core/summary 与 compiler gate 的 JSON object/array/int
  收窄；worker payload、失败报告、summary 聚合与文本渲染均改为显式容器边界，不改变报告字段、退出码或超时语义。
- 验证：目标 BasedPyright `0 errors`；TypeFlow report 相关测试 `38 passed / 129 deselected`；Ruff、compileall 通过。
  tools 全目录静态错误由 `99` 降至 `71`，剩余主要集中在 LLJIT producer/status 与少量 gate schema。

### 2026-09-30 PRE-013 tools/LLJIT contract closure batch

- 完成 LLJIT producer plan/status/inventory/surface 与 exception ABI audit 的 JSON object/array 收窄；补齐
  compiler primitive gate、exception ABI schema、external lifecycle schema 的显式边界，并为 MIR lowering audit
  增加最小 module-lowering protocol。修改仅限工具层静态契约，不改变 gate 判定、审计输出、MIR/LLVM ABI 或运行时行为。
- 验证：全仓 Python coding-standard strict `889 modules / 0 findings`；`basedpyright tools --level error`
  `0 errors`；tools compileall 与 Ruff 通过；feature ownership audit `passed`；精准回归 `42 passed / 25 subtests`，
  feature ownership `2 passed`。
- 仍未完成且明确保留：40 个大模块的实际拆分、TypeInferrer/MirLowerer/LLVMCodeGen 完整 session/collaborator
  解耦、PRE-010 长函数、PRE-011 动态访问/宽异常边界，以及 PRE-013 全量编译器、容器/vref/EH、ABI、LLJIT/native
  最终门禁；`typeflow/`、`tools/` 的 warnings 与非错误级静态库存不作为本批次阻塞项。

### 2026-10-01 PRE-009/PRE-010 MIR control-flow static condition closure

- 将 `cyc/mir/control_flow.py` 中的静态条件、`isinstance` 类型关系和运行时 class-interface 判定迁入
  `cyc/mir/control_flow_static_conditions.py`；新模块只依赖显式 `ControlFlowStaticConditionHost` 查询 contract，
  控制流 facade 仅保留 lowering 编排与兼容包装。没有改变分支选择、variant narrowing、循环 lowering、MIR opcode、
  zero-cost EH 或 ownership 行为。
- 验证：新模块 BasedPyright `0 errors / 0 warnings`，Ruff、compileall、coding-standard strict `890 modules / 0 findings`；
  MIR EH `143 passed`，exception integration `282 passed / 35 subtests`，scope static-while 精准回归 `3 passed`，
  feature ownership audit `passed`。
- 这是超大 MIR 控制流职责拆分的增量，不宣称 `control_flow.py` 全量拆分或 PRE-009/PRE-010 完成；其余大模块、三大
  composition-root session/collaborator、最终 PRE-013 全量/ABI/LLJIT/native 门禁仍在待办。

### 2026-10-01 PRE-009 MIR control-flow threshold closure

- 将 range 步长正/负/零判断与 variant-union 预声明去重改为静态分析模块的无状态函数；
  `expression_scalar_operators.py`、`range_loops.py` 不再通过 composition-root 私有方法取得这些查询。
  `control_flow.py` 从 525 行降至 490 行，保留 branch/loop lowering 与 cleanup edge 这一实际控制流编排职责。
- 验证：MirLowerer composition root BasedPyright `0 errors / 0 warnings`，Ruff、compileall、coding-standard strict
  `890 modules / 0 findings`；range 精准回归 `2 passed`、scope static-while `3 passed`、MIR EH `143 passed`，
  feature ownership audit `passed`。
- 据此关闭 PRE-009 中 `control_flow.py` 的超长模块复核项；PRE-009 其他模块、PRE-010 其余长方法及完整
  composition-root/session 和 PRE-013 最终门禁不受影响。

### 2026-10-01 PRE-009 HIR match builder closure

- 将 `builder_statements.py` 中的 match/case、tuple pattern、class pattern 构造迁入独立
  `cyc/hir/builder_match_statements.py`，以 `MatchStatementBuilderHost` 明确依赖 `visit`、block、literal 和 type
  builder 能力；原 builder 仅保留语句 visitor dispatch。ANTLR accessor 的 optional/single-or-list 形态在新模块内
  通过窄 helper 收口，不改变 HIR 节点形状、模式绑定、guard 或错误语义。
- 验证：新模块 BasedPyright `0 errors / 0 warnings`，Ruff、compileall、coding-standard strict `891 modules / 0 findings`；
  scope match 精准回归 `130 passed / 109 deselected`，feature ownership audit `passed`。
- 这是 HIR builder 的职责拆分增量；声明/control/exception statement 构造、其他大模块和 PRE-013 最终门禁仍未完成。

### 2026-10-01 PRE-009 HIR module loading setup/post-analysis closure

- 将 `cyc/hir/modules.py` 的 builtin 注入、入口声明、来源标记、签名预声明和 TypeFlow/全局初始化后分析分别迁入
  `module_load_setup.py`、`module_load_post_analysis.py` 与 `module_load_errors.py`；保留 `inject_builtins`、
  `ModuleLoadError`、`load_semantic_hir` 和递归 import 的公共兼容入口。模块加载、缓存 key、import 选择、语义分析顺序和
  全局初始化错误语义均保持不变。
- 验证：四个 HIR 模块 BasedPyright `0 errors / 0 warnings`，Ruff、compileall、coding-standard strict
  `894 modules / 0 findings`；module-name/import-cycle 精准回归 `7 passed`，TypeFlow bridge `39 passed`，feature
  ownership audit `passed`。
- `modules.py` 降至 455 行，但 typed load session、cache/import graph 生命周期和其他大模块仍未宣称完成；PRE-010
  长函数、PRE-011 动态访问边界及 PRE-013 全量编译器/ABI/LLJIT/native 门禁继续保留。

### 2026-10-01 PRE-009 exception try callable path closure

- 将 `exception_try_callable_context.py` 中按 if/match/for/while/try 分支复制路径状态的递归搜索迁入
  `cyc/mir/exception_try_callable_path.py`；原 mixin 保留 storage 事实更新、context 初始化和兼容入口。分支副本、循环
  回退、finally/except 扫描顺序及 callable storage ownership 语义保持不变。
- 验证：两个模块 BasedPyright `0 errors / 0 warnings`，Ruff、compileall；MIR EH 与 exception integration 合计
  `425 passed / 35 subtests`。
- 原模块由 601 行降至 479 行；PRE-009 其余大模块、PRE-010 其余长函数、composition-root 完整 session/collaborator
  和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 HIR expression constructor/reference closure

- 将 `builder_expressions.py` 的 new、数组/泛型/variant constructor、`isinstance`/`type`/`hasattr` 查询迁入
  `builder_constructor_expressions.py`，将 ref/cref/vref/unsafe-cast 迁入 `builder_reference_expressions.py`；主
  expression builder 仍拥有 trailer、argument、assignment 和基础运算折叠。HIR 节点形状、ANTLR 访问顺序与错误语义保持不变。
- 验证：三个模块 Ruff、compileall、coding-standard strict `897 modules / 0 findings`；scope/container 精准回归
  `102 passed / 264 deselected`，feature ownership audit `passed`。
- 原模块由 619 行降至 477 行；剩余 expression family、其他大模块、PRE-010 长函数、完整 composition-root 和
  PRE-013 最终 ABI/LLJIT/native 门禁仍待处理。

### 2026-10-01 最终收口快照

- 当前 Goal 分支工作树干净；全仓 `python -m compileall -q cyc typeflow tools`、`basedpyright typeflow --level error`、
  `basedpyright tools --level error`、Python coding-standard strict（`894 modules / 0 findings`）和 compiler feature
  ownership audit 均通过。
- 已验证的行为回归证据继续有效：MIR EH `143 passed`、exception integration `282 passed / 35 subtests`、HIR match
  `130 passed / 109 deselected`、module/import 精准 `7 passed`、TypeFlow bridge `39 passed`。未执行的是最终 PRE-013
  全量 compiler/integration、容器/vref/EH、ABI 与 LLJIT/native 长门禁，不在本轮宣称通过。
- 明确保留待人工 review 后或下一批处理：TypeInferrer/MirLowerer/LLVMCodeGen 完整 session/collaborator 解耦、剩余大模块
  和 PRE-010 长函数、PRE-011 动态访问/宽异常边界，以及上述最终长门禁；生成代码、`lljit/` 子模块不计入。

### 2026-10-01 PRE-009 MIR tuple subscript closure

- 将 `cyc/mir/tuples.py` 的静态/动态 tuple subscript、lvalue address dispatch、callable-storage metadata projection
  迁入 `cyc/mir/tuple_subscripts.py`，并以 `tuple_contract.py` 声明共享的窄 lowering host contract；tuple comparison
  仍由原模块负责。保持 tuple index trap、variant coercion、ref/lvalue ownership、callable-storage ABI 与原 MIR block
  顺序不变。
- 验证：三个模块 BasedPyright `0 errors / 0 warnings`、Ruff、compileall、Python coding-standard strict `899 modules /
  0 findings`、feature ownership audit passed；完整 tuple integration `59 passed`。
- 原 `tuples.py` 由 612 行降至 351 行；其余大模块、三大 composition-root 完整 session/collaborator、PRE-010 长函数和
  PRE-013 全量 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 MIR dict-view value materialization closure

- 将 `cyc/mir/dict_views.py` 的 dict key/value materialization、items tuple 构造和 callable-clean target 判断迁入
  `cyc/mir/dict_view_values.py`；主模块继续负责 view storage、loop target binding、控制流 block 和 step 编排。保持
  dict view ownership flag、key/value/item tuple ABI、callable-storage metadata、loop cleanup 与 MIR opcode 顺序不变。
- 验证：新模块 BasedPyright `0 errors / 0 warnings`、Ruff、compileall、Python coding-standard strict `900 modules /
  0 findings`、feature ownership audit passed；dict-view/container 精准回归 `49 passed / 78 deselected`。
- 原 `dict_views.py` 由 679 行降至 497 行；其余大模块、composition-root 完整 session/collaborator、PRE-010 长函数和
  PRE-013 全量 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 MIR array allocation closure

- 将 `cyc/mir/lifetimes.py` 的 array allocation、placement-array、array metadata 和 element-address 阶段迁入
  `cyc/mir/lifetime_array_allocations.py`，保留 zero-cost constructor cleanup landing、object construction、`del`
  和 cleanup payload 路径在原模块。保持 array storage ownership、constructor argument materialization、callable-storage
  ABI、placement alias 与 MIR opcode/异常边界不变。
- 验证：新模块 BasedPyright `0 errors / 0 warnings`、Ruff、compileall、Python coding-standard strict `901 modules /
  0 findings`、feature ownership audit passed；array/new/placement 精准回归 `21 passed / 22 deselected`。
- 原 `lifetimes.py` 由 652 行降至 442 行；zero-cost cleanup landing 与其余大模块、composition-root 完整
  session/collaborator、PRE-010 长函数和 PRE-013 全量 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 MIR catch loop target proof closure

- 将 `cyc/mir/exception_catch_body_analysis.py` 中 list/dict-view/tuple/array 与 iterator loop 的 callable-storage
  proof registration 迁入 `cyc/mir/exception_catch_loop_targets.py`；catch body 分支分析仅保留路径复制、common-proof
  合并和语句更新编排。保持 clean callable 集合更新顺序、loop target ownership、zero-cost EH fast-path 判定和异常边界不变。
- 验证：新模块 BasedPyright `0 errors / 0 warnings`、Ruff、compileall、Python coding-standard strict `902 modules /
  0 findings`、feature ownership audit passed；MIR EH + exception integration `425 passed / 35 subtests`。
- 原 `exception_catch_body_analysis.py` 由 524 行降至 380 行；其余 EH 大模块、composition-root 完整
  session/collaborator、PRE-010 长函数和 PRE-013 全量 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 MIR exception-record identity-call closure

- 将 `cyc/mir/exception_record_flow_analyzer.py` 中 identity-preserving call、参数来源递归判定和 alias pair
  解析迁入 `cyc/mir/exception_record_identity_calls.py`；record/container flow、use-kind 与 payload 编排仍由
  原 analyzer 负责。保持 overload convergence、recursive visiting guard、exception-record identity、payload
  ownership 和 cleanup 语义不变。
- 验证：两个模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；Python coding-standard strict
  `904 modules / 0 findings`；compiler feature ownership audit passed；MIR EH + exception integration
  `425 passed / 35 subtests`。
- 原 analyzer 由 1055 行降至 920 行；剩余 record/container flow、payload solver、EH 大模块、三大
  composition-root 完整 session/collaborator 解耦、PRE-010 长函数和 PRE-013 最终 compiler/ABI/LLJIT/native
  门禁仍未完成。

### 2026-10-01 PRE-009 MIR match variant subset closure

- 将 `cyc/mir/match_control_flow.py` 中 variant subset binding 的 tag dispatch、unwrap/rebox 与 merge case 发射迁入
  `cyc/mir/match_variant_subset.py`；主 match facade 保留 case dispatch、narrowing、pattern binding 和 scope restoration。
  保持 variant member selection、trap path、callable metadata、ownership 与 MIR block/terminator 顺序不变。
- 验证：新模块 BasedPyright `0 errors / 0 warnings`、Ruff、compileall、Python coding-standard strict `903 modules /
  0 findings`、feature ownership audit passed；match 精准回归 `132 passed / 109 deselected`。
- 原 `match_control_flow.py` 由 775 行降至 619 行；其余 match binding/condition 大职责、EH 大模块、composition-root
  完整 session/collaborator、PRE-010 长函数和 PRE-013 全量 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 MIR payload-borrow return closure

- 将 `cyc/mir/exception_payload_borrow_solver.py` 中 payload ref 与 payload-ref-container 的直接返回、只读方法递归
  判定迁入 `cyc/mir/exception_payload_borrow_returns.py`；原 solver 保留 escape/store/call/mutation 与 alias-flow 编排。
  保持 const-method 限制、递归 visiting guard、payload ownership、zero-cost EH cleanup 和 ABI 判定不变。
- 验证：两个模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；Python coding-standard strict
  `905 modules / 0 findings`；compiler feature ownership audit passed；payload integration `6 passed / 13 subtests`、
  codegen EH `23 passed / 38 subtests`，MIR EH + exception integration `425 passed / 35 subtests`。
- 原 solver 由 733 行降至 543 行；剩余 payload alias/container flow、其他 EH 大模块、三大 composition-root 完整
  session/collaborator 解耦、PRE-010 长函数和 PRE-013 最终 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009/PRE-010 MIR try body/catch analysis closure

- 将 `cyc/mir/exception_try_shape_analysis.py` 中 try body 的 nested-statement/cleanup 扫描、thrown-name 汇总和
  catch clause fast-path 判定迁入 `cyc/mir/exception_try_body_catch_analysis.py`；shape facade 保留 special-form
  选择、context 初始化与总 orchestration。保持 zero-cost EH handler 匹配、payload narrowing、callable ownership、
  cleanup effect 和 unwind 行为不变。
- 验证：两个模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；Python coding-standard strict
  `906 modules / 0 findings`；feature ownership audit passed；MIR EH + exception integration `425 passed / 35 subtests`。
- 原 shape facade 由 363 行降至 161 行；其余 payload alias/container flow、EH 大模块、PRE-010 长函数、三大
  composition-root 完整 session/collaborator 解耦和 PRE-013 最终 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 MIR payload-borrow alias-flow closure

- 将 `cyc/mir/exception_payload_borrow_solver.py` 的局部 payload ref/container alias 传播迁入
  `cyc/mir/exception_payload_borrow_aliases.py`；solver 仅保留 escape/store/call/mutation 与递归只读判断，返回
  分析继续由 `exception_payload_borrow_returns.py` 拥有。保持 alias rebinding、container mutation、recursive visiting
  guard、payload ownership 和 zero-cost EH fail-closed 语义不变。
- 验证：三个 payload 模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；Python coding-standard strict
  `907 modules / 0 findings`；feature ownership audit passed；payload integration `6 passed / 13 subtests`、codegen EH
  `23 passed / 38 subtests`、MIR EH + exception integration `425 passed / 35 subtests`。
- 原 solver 由 543 行降至 428 行；剩余其他 EH 大模块、PRE-010 长函数、三大 composition-root 完整
  session/collaborator 解耦和 PRE-013 最终 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 codegen IR backend type/module contract closure

- 将 `cyc/codegen/ir_backend_provider.py` 中 type construction 与 module/function/global contract 迁入
  `ir_backend_type_provider.py`、`ir_backend_module_provider.py`；原 facade 继续 re-export 兼容名称，并保留
  builder/constant/EH/cache 聚合 contract 与 migration manifest。保持 `IRBackendProvider` runtime protocol、native
  provider surface、cache identity 和 LLVM ABI 边界不变。
- 验证：三个模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；Python coding-standard strict
  `909 modules / 0 findings`；feature ownership audit passed；IR factory/native provider structure `14 passed / 32 subtests`。
- facade 由 833 行降至 687 行；builder contract、cleanup contract、三大 composition-root、PRE-010 长函数和
  PRE-013 最终 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 codegen IR backend narrow contract closure

- 将 `IRBackendCacheKeyProvider`、`IRBackendConstantProvider`、`IRBackendEHProvider` 分别迁入独立模块；
  `ir_backend_provider.py` 保留兼容 re-export、builder contract、完整 provider 聚合和 migration manifest。保持
  cache identity、constant construction、zero-cost EH provider surface 与 LLVM/native ABI 边界不变。
- 验证：四个模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；Python coding-standard strict
  `912 modules / 0 findings`；feature ownership audit passed；IR factory/native provider structure `14 passed / 32 subtests`。
- facade 由 687 行降至 650 行；builder contract、cleanup contract、三大 composition-root、PRE-010 长函数和
  PRE-013 最终 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 codegen IR backend builder control-flow closure

- 将 `IRBackendBuilderProvider` 的 builder 定位、basic-block 状态、branch/return/invoke/landingpad/resume/switch
  能力迁入 `ir_backend_builder_control_flow.py`；原 builder facade 继续 re-export 兼容名称并保留 memory/aggregate、
  arithmetic/cast 能力。保持 zero-cost EH control-flow、terminator 状态、native provider surface 和 LLVM ABI 边界不变。
- 验证：两个模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；Python coding-standard strict
  `913 modules / 0 findings`；feature ownership audit passed；IR factory/native provider structure `14 passed / 32 subtests`。
- facade 由 650 行降至 551 行；builder 其余 arithmetic/memory contract、cleanup contract、composition-root、PRE-010
  长函数和 PRE-013 最终 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 codegen IR backend builder family closure

- 将 `IRBackendBuilderProvider` 的 memory/aggregate/call 与 arithmetic/comparison/cast 能力分别迁入
  `ir_backend_builder_memory.py`、`ir_backend_builder_arithmetic.py`；`ir_backend_provider.py` 仅保留兼容聚合
  protocol、完整 provider contract 与 migration manifest。
- 保持 builder method 名称、参数/返回契约、zero-cost EH 控制流边界、native provider surface 和 LLVM ABI 不变；
  未修改生成文件、LLJIT 子模块或调用方 import 路径。
- 验证：compileall、目标 Ruff、三个模块 BasedPyright `0 errors / 0 warnings`；Python coding-standard strict
  `915 modules / 0 findings`；feature ownership audit passed；IR factory/native provider structure `14 passed / 32
  subtests`；`git diff --check` 通过。
- `ir_backend_provider.py` 由 833 行降至 271 行，PRE-009 该 facade 复核项关闭；cleanup contract、三大
  composition-root、PRE-010 长函数和 PRE-013 最终 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-013 full-suite probe record

- 尝试运行 `tests/unit` 与 `tests/integration` 全量快照；约两分钟无任何测试输出后主动中止，避免继续消耗执行额度。
- 该结果不作为通过证据；窄范围 IR factory/native provider、MIR EH、exception integration、payload/codegen EH 和
  coding/ownership 门禁证据保持有效。全量 compiler/integration、容器/vref/EH、ABI 与 LLJIT/native 长门禁继续待执行。

### 2026-10-01 PRE-009 HIR closed-interface call contract closure

- 将 `cyc/hir/semantic_analysis/calls.py` 中 closed-interface ABI 参数检查、嵌套类型 mismatch 判定、variant member
  选择/装箱和 runtime callable escape 检查迁入 `call_closed_interface.py`；`CallExpressionInferenceMixin` 通过公开
  `ClosedInterfaceCallMixin` 组合该职责，旧调用入口和诊断文本保持兼容。
- 扩充 `call_expression_host.pyi` 的显式协作契约（callable params、protocol coercion、variant boxing、runtime
  escape 与当前 generic session），不引入动态属性或 facade 反向导入。
- 验证：新模块 BasedPyright `0 errors / 0 warnings`、Ruff/compileall；调用结构、interface ABI 与 scope semantics
  `282 passed / 42 subtests`；Python coding-standard strict `916 modules / 0 findings`；feature ownership audit
  passed；`git diff --check` 通过。
- `calls.py` 由 601 行降至 362 行；其余 call resolution/argument completion、composition-root session 解耦和
  PRE-013 全量 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 MIR match binding contract closure

- 将 `cyc/mir/match_control_flow.py` 的 case binding、narrowed subject、tuple/class binding address、variant subset
  materialization 与 callable-storage metadata 迁入 `match_binding_lowering.py`；facade 保留 match dispatch、condition
  和 scope orchestration，使用 `_MatchBindingHost` 明确最小静态协作能力。
- 保持 pattern binding、variant tag/member ABI、clean callable metadata、MIR block/terminator 和 cleanup 生命周期不变；
  未修改 HIR grammar、生成文件、LLJIT/native ABI 或调用方入口。
- 验证：新模块 BasedPyright `0 errors / 0 warnings`、Ruff/compileall；match pattern/variant/EH 精准回归 `152 passed /
  17 subtests`；Python coding-standard strict `917 modules / 0 findings`；feature ownership audit passed；`git diff --check`
  通过。
- 原 `match_control_flow.py` 由 619 行降至 298 行，新 binding 模块 451 行；剩余 EH/cleanup 大模块、composition-root
  session/collaborator 与 PRE-013 最终 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-004 LLVM instruction dispatch collaborator closure

- 将 `LLVMCodeGen._translate_instr` 的 MIR opcode dispatch 迁入 `cyc/codegen/llvm_instruction_dispatch.py`，以
  `LLVMInstructionDispatchHost` 和 `_VrefInstructionHost` 声明直接协作能力；`LLVMCodeGen` 仅保留 module/session
  编排与公开兼容入口。
- 保持 memory/numeric/container/object/variant/EH/call/vref/type-object 的 dispatch 顺序、zero-cost EH、payload
  ownership、MIR/LLVM ABI 和 native provider 边界不变；ownership audit 要求不从 shared collaborator 反向导入具体
  vref feature，改用窄 Protocol。
- 验证：新模块 BasedPyright `0 errors / 0 warnings`、Ruff/compileall；IR factory/native provider/interface ABI
  `55 passed / 57 subtests`，codegen EH 精准 `4 passed / 850 deselected`；feature ownership audit passed；当前
  `llvm_gen.py` 347 行，新 collaborator 210 行。
- 完整 LLVM session/collaborator 迁移、numeric/objects/inline builtins 静态库存和 PRE-013 全量 compiler/ABI/
  LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-009 MIR exception-record container-flow closure

- 将 `cyc/mir/exception_record_flow_analyzer.py` 的 container-view safe-use、literal/container alias 与参数递归安全
  判定迁入 `cyc/mir/exception_record_container_flow.py`；原 analyzer 通过显式 collaborator 与兼容委派入口保留
  `exception_record_param_use_kind` 的递归闭包和现有调用路径。主 analyzer 由 920 行（identity-call 拆分前）降至
  685 行，当前职责边界仍保留 record identity/use-kind 核心，未宣称整文件完成。
- 同批修正 payload-borrow mixin 的静态宿主声明，移除目标模块中的 pyright 行级抑制；更新结构测试以反映 identity-call
  mixin 的真实所有权，保持 payload ownership、zero-cost EH fail-closed、exception-record identity 与 cleanup 语义不变。
- 验证：相关模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；MIR exception dependency/EH 精准回归
  `164 passed / 38 subtests`；Python coding-standard strict `919 modules / 0 findings`；feature ownership audit passed；
  `git diff --check` 通过。
- 剩余：record identity/use-kind 核心、EH/cleanup 大模块、三大 composition-root 完整 session/collaborator、PRE-010
  长函数与 PRE-013 最终 compiler/ABI/LLJIT/native 门禁；这些继续记录为后续收口项。

### 2026-10-01 PRE-009 finally cleanup composition-root closure

- 将 `ExceptionFinallyCleanupLoweringMixin` 与 `ExceptionFinallyCleanupRegionsMixin` 的组合根从
  `cyc/mir/exceptions.py` 下沉到 `ExceptionTryFinallyFastPathAnalyzer`；facade 仅组合 analyzer，不再直接导入
  finally 实现分片。这样修复了 facade↔fragment 结构门禁，同时保持 zero-cost EH cleanup region、landing-pad、resume/
  rethrow 和 cleanup ownership 行为不变。
- 验证：finally/lowering/unwind/record dependency 精准回归 `40 passed / 82 subtests`；相关模块 compileall、Ruff、
  BasedPyright `0 errors / 0 warnings`。其余 cleanup contract、其他 composition-root 与 PRE-013 长门禁仍未完成。

### 2026-10-01 当前收口快照

- 本轮新增两批已提交：`3ba7d51d`（exception-record container flow 与 payload 静态宿主收口）和 `cefeefb7`
  （finally cleanup 组合根收口）。工作树干净；全仓 compileall、Python coding-standard strict `919 modules / 0 findings`、
  TypeFlow/tools BasedPyright `0 errors / 0 warnings`、feature ownership audit 与 compiler dependency audit（555 modules、
  2,085 edges、0 SCC）均通过。
- 当前仍明确未完成且已记录：TypeInferrer/MirLowerer/LLVMCodeGen 完整 session/collaborator 解耦、约 20 个仍属真实职责
  闭包的大模块、PRE-010 其余长函数、PRE-011 动态访问/宽异常边界，以及 PRE-013 全量 compiler/integration、容器/vref/EH、
  ABI、LLJIT/native 长门禁。生成代码与 `lljit/` 子模块不计入人工规范债务。

### 2026-10-01 PRE-004 composition-root signature and gate alignment

- 对 `MirLowerer` 的静态 host contract 参数名/默认参数做一致化，消除 8 个 BasedPyright
  `reportIncompatibleMethodOverride`；为 `LLVMCodeGen._set_codegen_builder` 补齐 `@override`。当前三个 composition
  root 的直接文件检查均为 BasedPyright `0 errors / 0 warnings`。
- 更新 constructor/expression/attribute-call 结构测试，使其验证 runtime host 不进入 lowerer MRO，并同步 gate scanner
  已迁移到公开 `exception_abi_audit_scanning.py` 的路径。精准结构/IR factory 回归 `50 passed / 116 subtests`（1 个
  既有 PytestCollectionWarning）。完整 session/collaborator 迁移仍未完成，未将 root 单文件 0/0 等同于全量完成。

### 2026-10-01 PRE-009 long-module inventory refresh

- 根据当前文件快照修正过期清单：`dict_views.py` 619→496、`lifetimes.py` 612→442、`tuples.py` 608→339、
  `builder_expressions.py` 619→463、`exception_try_callable_context.py` 600→482；这些模块已有职责拆分证据，标记为已完成的
  增量，不再作为“未处理的大模块”重复计算。
- 仍保留为未完成的是真正超过阈值且尚未闭合的模块（例如 exception record flow、cleanup contract、EH、variables、
  expression result storage 与若干 HIR/codegen family），以及三大 root 的完整 session/state 迁移。

### 2026-10-01 PRE-009 MIR exception-record identity-flow closure

- 将 `cyc/mir/exception_record_flow_analyzer.py` 的 identity-preserving statement/branch/match flow、tracked-name
  redefine 与 view-only 判定迁入 `cyc/mir/exception_record_identity_flow.py`；原 analyzer 保留 record use-kind 核心和
  显式 mixin 组合，递归 visiting、exception-record identity、payload ownership、cleanup 与 zero-cost EH 语义不变。
- 原 analyzer 当前降至 434 行；依赖结构测试同步验证三个递归闭包分别由显式职责模块拥有，未修改 HIR grammar、生成文件、MIR/LLVM
  ABI 或 `lljit/` 子模块。
- 验证：相关模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；MIR exception dependency/EH 精准回归
  `164 passed / 38 subtests`；Python coding-standard strict `920 modules / 0 findings`；feature ownership 与 compiler
  dependency audit（556 modules、2,091 edges、0 SCC）通过。
- 剩余：record use-kind 核心、EH/cleanup 大模块、三大 composition-root 完整 session/collaborator、PRE-010/PRE-011 和
  PRE-013 最终 compiler/ABI/LLJIT/native 长门禁；这些继续保留为后续收口项。

### 2026-10-01 PRE-009 MIR exception-record use-kind closure

- 将 `cyc/mir/exception_record_flow_analyzer.py` 中 exception record 参数、表达式和调用目标的递归 use-kind 判定迁入
  `cyc/mir/exception_record_use_kind.py`；identity-call、identity-flow、container-flow 与 use-kind 四个闭包通过显式
  mixin/collaborator 组合，facade 不再承载算法实现。
- 原 analyzer 当前降至 179 行；保持 visiting guard、fail-closed dynamic payload 判定、payload ownership、cleanup、
  zero-cost EH 和 MIR/LLVM ABI 行为不变，未修改 HIR grammar、生成文件或 `lljit/` 子模块。
- 验证：MIR exception dependency/EH 精准回归 `164 passed / 38 subtests`；新模块与 facade compileall、Ruff、BasedPyright
  `0 errors / 0 warnings`；Python coding-standard strict `921 modules / 0 findings`；feature ownership 与 compiler dependency
  audit（557 modules、2,097 edges、0 SCC）通过。
- 剩余：EH/cleanup 大模块、三大 composition-root 完整 session/collaborator、PRE-010/PRE-011 其他候选和 PRE-013 最终
  compiler/ABI/LLJIT/native 长门禁。

### 2026-10-01 PRE-002 TypeFlow HIR adapter static host contract batch

- `typeflow/adapters/cy_hir_adapter_part_01/02/03/04/05/06/08/09/10.py` 的分片类在静态类型检查时继承统一
  `CyHIRAdapterContract`，使跨分片 protected/private 协作从隐式组合根访问变成显式 host contract；运行时别名仍为
  `object`，因此 `CyHIRAdapter` 的实际 MRO 不包含 Protocol stub。Part07 保持独立窄 host marker，避免其局部协议进入
  composition root。
- 新增 TypeFlow adapter runtime-MRO 结构测试，锁定静态 contract 与运行时 MRO 的边界；未改变 HIR 适配顺序、TypeFlow
  语义、导入解析或返回类型 gate 行为。
- 验证：TypeFlow unit suite `2,387 passed / 587 subtests`；adapter/bridge 精准回归 `206 passed`；TypeFlow 全量
  BasedPyright `0 errors / 7,735 warnings`（较本批次前 7,940 warnings 减少 205，剩余主要为其他 engine/facade 的
  private/unknown 类型库存）；目标分片 compileall、Ruff、coding-standard strict `921 modules / 0 findings` 通过。
- 仍未完成：其余 TypeFlow engine/context warning、tools 类型边界、完整 composition-root session/collaborator 和
  PRE-013 最终全量 compiler/ABI/LLJIT/native 门禁。

### 2026-10-01 PRE-002 tools MIR/HIR write-audit typing batch

- 为 `tools/audit_mir_hir_writes.py` 的 AST visitor 补齐 `module_path` 类型和 `NodeVisitor` override 标注，明确该
  gate 只读取 HIR 语义写入并按登记表 fail-closed；不改变允许写入集合、输出结构或扫描范围。
- 验证：目标模块 BasedPyright `0 errors / 0 warnings`、Ruff、compileall；`test_mir_hir_write_structure.py` `2 passed`；
  coding-standard strict `921 modules / 0 findings`。tools 其余 `Any`/unknown 类型库存仍未用 suppression 掩盖，继续分批处理。

### 2026-10-01 PRE-002 tools ad-hoc audit CLI contract batch

- 为 `tools/audit_cyc_adhoc_contracts.py` 的 argparse namespace 和 JSON baseline 输入建立显式 `Path`、`bool`、
  `Mapping[str, object]` 边界；保留 baseline 校验、fail-closed violation 输出和 CLI 参数兼容，不引入宽 `Any` 或全文件
  suppression。
- 验证：目标模块 BasedPyright `0 errors / 0 warnings`、Ruff、compileall；`test_cyc_adhoc_audit.py` `6 passed`；
  coding-standard strict 继续为 `921 modules / 0 findings`。tools 其余 reader/gate payload 类型库存继续列为待办。

### 2026-10-01 PRE-002 compiler feature-ownership CLI contract batch

- 为 `tools/audit_compiler_feature_ownership.py` 的 argparse namespace 增加 `_Arguments` 类型化边界和 `_parse_args()`，
  明确 `Path`/`bool` 输入；保留 manifest 解析、ownership violation 分类、JSON 输出及 fail-closed 退出码。
- 验证：目标脚本 BasedPyright `0 errors / 0 warnings`、Ruff、compileall；`test_compiler_feature_ownership.py` `2 passed`；
  coding-standard strict 继续为 `921 modules / 0 findings`。

### 2026-10-01 PRE-004 composition-root direct typing snapshot refresh

- 重新运行三个 composition root 的直接文件检查：`type_inference.py`、`lower.py`、`llvm_gen.py` 均为 BasedPyright
  `0 errors / 0 warnings`；计划表已将旧的初始错误数替换为当前快照。
- 该证据只覆盖直接文件静态类型，不等同于完整 semantic/lowering/codegen session owner 迁移；三大 root 的完整
  collaborator/state 解耦仍保留在 PRE-004 待办。

### 2026-10-01 PRE-009 payload guard call-closure closure

- 将 exception_payload_guard_analyzer.py 中跨函数调用、解析目标和参数递归的 payload type-guard 传播迁入
  exception_payload_guard_calls.py；主 analyzer 保留语句/分支编排和兼容委派，新增窄 _PayloadGuardOwner Protocol
  作为回调边界。
- 主 analyzer 由 511 行降至 416 行；未改变 payload ownership、zero-cost EH fail-closed、异常诊断或 MIR/LLVM ABI。
- 验证：新旧模块 compileall、Ruff、BasedPyright 0 errors / 0 warnings；Python coding-standard strict
  922 modules / 0 findings；MIR EH/exception analysis 相关回归 176 passed / 60 subtests；compiler dependency
  audit 558 modules / 2,103 edges / 0 SCC。
- 全量 exception integration 长测本轮因长时间无输出主动中止，不作为通过证据；其余 EH 大模块、composition-root 完整
  session/collaborator、PRE-010/PRE-011 与 PRE-013 最终门禁继续保留。

### 2026-10-01 PRE-002 tools TypeFlow gate CLI typing closure

- 为 tools/typeflow_gate.py 增加显式 _Arguments 数据模型、参数解析 helper 和 argparse 输入收窄；保留 gate 名称、preset、
  category 选择、dry-run/JSON/keep-going 行为与命令顺序。
- 目标模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；test_typeflow_gate `19 passed`；全仓 coding-standard
  strict `922 modules / 0 findings`。
- tools 其他 gate reader/prepare/verify 类型库存、完整 TypeFlow warning 收口和 PRE-013 长门禁继续列为未完成。

### 2026-10-01 PRE-002 callable-storage gate state contract

- 为 tools/compiler_gate_steps/callable_storage_prepare_02.py 增加阶段专用 _CallableStoragePrepareState Protocol，显式声明
  55 个 source、index、boolean 和 method_source 能力；运行时仍使用既有 CompilerGateState，不改变 gate 顺序或状态字段。
- 目标模块 BasedPyright 从 206 warnings 降至 0 errors / 0 warnings，Ruff、compileall 与 container cleanup structure
  `8 passed / 18 subtests` 通过；全仓 coding-standard strict 保持 `922 modules / 0 findings`。
- 完整 compiler runtime optimization gate 本轮无输出后中止，未作为通过证据；其他 gate phase 的 state contract 与 PRE-013
  长门禁继续列为未完成。

### 2026-10-01 PRE-002 callable-storage gate HIR fixture contract

- 为 tools/compiler_gate_steps/callable_storage_prepare_05.py 增加阶段专用 _CallableStoragePrepareState Protocol，显式建模
  HIR 类型构造器、源码探针、递归 callable-storage fixture 和 IR 检查结果字典；不改变 gate token、fixture 形状或 ABI 判定。
- 目标模块 BasedPyright 从 146 warnings 降至 0 errors / 0 warnings，Ruff、compileall、container cleanup structure
  `8 passed / 18 subtests` 及 coding-standard strict `922 modules / 0 findings` 通过。
- 其余 verify/workspace gate phase 的动态 state contract 和 PRE-013 完整 runtime gate 继续列为未完成。

### 2026-10-01 PRE-002 simple compiler gate phase cleanup

- 清理 callable_storage_prepare_01 的一处隐式字符串拼接，并为 destructor_policy_prepare_02 增加最小阶段 state Protocol，
  明确 checks、源码探针和错误列表类型；不改变 gate token、检查条件或状态写入。
- 两个目标模块 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings`，全仓 coding-standard strict 保持
  `922 modules / 0 findings`。
- 其余 compiler gate verify/workspace 阶段的动态 state 类型库存和 PRE-013 完整 runtime gate 继续待办。

### 2026-10-01 PRE-002 external lifecycle fixture string cleanup

- 将 external_lifecycle_prepare_03/04 中 29 处隐式源码字符串拼接改为显式拼接，保持 textwrap.dedent 输入字节内容、样例语义和
  gate 状态字段完全不变。
- 两个阶段 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，全仓 coding-standard strict 保持 `922 modules / 0 findings`。
- 其他 external lifecycle workspace/verify 阶段的动态 state 类型库存和 PRE-013 完整 runtime gate 继续列为未完成。

### 2026-10-01 PRE-002 external lifecycle compile probe contract

- 为 external_lifecycle_prepare_09.py 增加窄 compile-file 与阶段 state Protocol，显式声明 source、root、编译入口和两个
  生命周期探针回调；补齐文件写入返回值消费，不改变 probe 编译参数、IR 函数提取或 gate 状态字段。
- 目标模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，全仓 coding-standard strict 保持 `922 modules / 0 findings`。
- 其他 external lifecycle workspace/verify state contract 与 PRE-013 完整 runtime gate 继续列为未完成。

### 2026-10-01 收口门禁复核与剩余项记录

- 撤回未通过验证的 `TypeInferenceSession` 试验性改动；未将属性覆盖错误、未解释 suppression 或未验证行为带入工作树。
- 当前工作树干净。轻量收口门禁通过：`compileall cyc typeflow tools`、Python coding-standard strict `921 modules / 0 findings`、
  feature ownership `findings=[]`、compiler dependency `557 modules / 2,097 edges / 0 SCC`。
- 已改工具、TypeFlow adapter 与 ownership 结构窄测合计 `178 passed`。未运行全量 compiler/integration、ABI、LLJIT/native 长门禁，
  因此 PRE-013 仍未完成。
- 仍保留为真实未完成项：三大 composition-root 的完整 session/collaborator owner 迁移、约 20 个职责闭包大模块、PRE-010 长函数、
  PRE-011 动态访问/宽异常边界，以及 PRE-013 全量验证。生成代码与 `lljit/` 子模块不计入人工规范债务。

### 2026-10-01 PRE-002 external lifecycle prepare-02 string cleanup

- 将 `external_lifecycle_prepare_02.py` 的 19 处隐式源码字符串拼接改为显式拼接；保留 `textwrap.dedent` 输入、fixture 语义、gate 状态字段和 ABI 检查边界。
- 目标模块 BasedPyright/Ruff/compileall 均通过（`0 errors / 0 warnings`）；全仓 coding-standard strict `922 modules / 0 findings`。
- 其他 gate state contract、三大 composition-root 完整 owner 解耦、PRE-010/PRE-011 与 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-002 external lifecycle workspace-01 message cleanup

- 将 `external_lifecycle_workspace_01.py` 的 26 处隐式异常消息字符串拼接改为显式拼接，保留异常文本和 gate 检查语义。
- 目标模块 Ruff/compileall 通过；BasedPyright 剩余 170 条均为既有共享 `CompilerGateState` 的 `reportAny`，已与格式问题分离。
- workspace 阶段 state Protocol、其余 gate 类型库存和 PRE-013 长门禁继续列为未完成。

### 2026-10-01 PRE-002 compiler gate fixture string normalization batch

- 对 `tools/compiler_gate_steps/` 的 34 个 gate fixture/verify/workspace 阶段批量显式化 1,286 处隐式字符串拼接，并清理 143 个无占位符 `f` 前缀；仅改变 Python 源码拼接表达方式，不改变 dedent fixture、异常文本、gate token 或 ABI 探针语义。
- 目录 BasedPyright `0 errors / 6,889 warnings`，`reportImplicitStringConcatenation=0`；Ruff、compileall、全仓 coding-standard strict `922 modules / 0 findings` 通过；新旧 AST 的所有 `textwrap.dedent` 字符串值比较无差异。
- 剩余 6,771 条主要为共享 `CompilerGateState` 的 `reportAny`；state Protocol、其他 tools 类型边界、composition-root 和 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-002 compiler gate unused-result closure

- 为 9 个 gate prepare/workspace 阶段的 46 个纯副作用调用补充 `_ =` 接收返回值，明确文件写入、编译探针和 fixture 准备调用的
  意图；不改变调用顺序、异常传播或 gate 判定。
- 目标目录 BasedPyright `0 errors / 6,843 warnings`，`reportUnusedCallResult=0`；Ruff、compileall、coding-standard strict
  `922 modules / 0 findings` 通过。新增的 5 条长行已分行处理。
- 其余告警主要为共享 `CompilerGateState` 的 `reportAny`；state Protocol、composition-root 和 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-002 external lifecycle prepare-07 state contract

- 为 `external_lifecycle_prepare_07.py` 增加阶段专用 `_ExternalLifecyclePrepareState` Protocol，并为 fixture 写入、可执行探针、externalized 编译和 8 组 IR 检查回调声明窄签名；保留所有 source/check/error 字段和回调安装顺序。
- 目标模块 BasedPyright 从 40 条告警降至 `0 errors / 0 warnings`；Ruff、compileall、全仓 coding-standard strict `922 modules / 0 findings` 通过。未改变 gate fixture、zero-cost EH IR 检查或 ABI 探针语义。
- 其余 workspace/verify state contract、composition-root 和 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-010 MIR finally-body cleanup analysis closure

- 将 `cyc/mir/exception_finally_body_analysis.py::_finally_body_supports_zero_cost_cleanup` 中循环 target clean-context 更新和 return-call zero-cost 判定抽为两个窄协作方法；主扫描保留 statement walker、raise/try/decl/del fail-closed 顺序。
- 通过 `ExceptionFinallyHost` 显式声明 `CleanCallableAnalysisContext` 协作边界；保持 zero-cost EH、clean callable context、nested try 和 cleanup 语义不变。
- 原长函数由 241 行降至 177 行；目标模块/host stub BasedPyright、Ruff、compileall 通过，`tests/unit/test_mir_eh.py` 为 `143 passed`，coding-standard strict `922 modules / 0 findings`。
- 其余 PRE-010/PRE-011、三大 composition-root 完整 session/collaborator owner 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-010 MIR try-body statement closure

- 将 `cyc/mir/exception_try_body_catch_analysis.py::_try_body_supports_zero_cost_fast_path` 的单语句 raise/return/nested-try/decl/del/cleanup/dynamic-call 判定与 callable context 推进抽为 `_try_body_statement_supports_zero_cost_fast_path`；主方法仅保留结构遍历和 fail-closed 汇总。
- 通过 `ExceptionFinallyHost` 显式登记新增协作边界；保持 nested try 裁剪、raise/return 判定、cleanup effect、callable proof 与 zero-cost EH 语义不变。
- 主函数由 107 行降至 29 行，协作方法 72 行；目标模块/host stub BasedPyright、Ruff、compileall 通过，MIR EH `143 passed`，exception integration `282 passed / 35 subtests`，coding-standard strict `922 modules / 0 findings`。
- 其余 PRE-010/PRE-011、三大 composition-root 完整 session/collaborator owner 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-010 MIR variable redefinition closure

- 将 `cyc/mir/variables.py::_lower_var_decl` 中 initialized redefinition 的目标解析、class assignment、callable ABI 判定、cleanup-before-store 和 metadata 同步抽为 `_lower_var_redefinition`；普通声明路径不再与重定义写回分支交错。
- 保持 global redefinition、variant-union 初次写入、legacy callable slot、cleanup owner reinitialization、match narrowing invalidation 与 MIR STORE 顺序不变。
- 目标模块 compileall、Ruff 通过；callable-storage ABI `202 passed / 3 subtests`，container integration `127 passed`，coding-standard strict `922 modules / 0 findings`。变量 fragment 的 BasedPyright 开放式 mixin 诊断与基线一致，未新增 suppression。
- 其余 PRE-010/PRE-011、三大 composition-root 完整 session/collaborator owner 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-010 HIR loop inference closure

- 将 `cyc/hir/semantic_analysis/loops.py::_infer_for_stmt` 中 iterable normalization、collection/iterator family target inference 与 protocol fallback 抽为 `_infer_for_iterable_targets`；主方法保留 assigned/deleted/destructor state 生命周期和 body inference。
- 保持 range/enumerate、list/dict/set/array/tuple、dict-view、sequence/iterator protocol 的 dispatch 顺序、target arity 错误和 loop cleanup state 语义不变。
- 目标模块 compileall、Ruff 通过；tuple/enumerate integration `59 passed`，coding-standard strict `922 modules / 0 findings`。开放式 mixin BasedPyright 诊断与基线一致，未新增 suppression。
- 其余 PRE-010/PRE-011、三大 composition-root 完整 session/collaborator owner 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-010 HIR loop iterable-family dispatch closure

- 将 loop iterable normalization 与 collection/iterator/protocol family dispatch 进一步分离为 `_infer_for_iterable_targets` 和 `_infer_for_iterable_family`；生命周期总控仍只负责 state snapshot、body inference 与 restore。
- 保持原 iterable coercion、target-declaration 顺序和所有 range/enumerate/container/protocol 分支错误边界不变；tuple/enumerate integration 仍为 `59 passed`。
- 目标模块 compileall、Ruff 通过；coding-standard strict `922 modules / 0 findings`。开放式 mixin BasedPyright 诊断未新增。
- 其余 PRE-010/PRE-011、三大 composition-root 完整 session/collaborator owner 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-010 HIR comparison/membership closure

- 将 `cyc/hir/semantic_analysis/expressions.py::_binop_type` 中 comparison/membership operator family 的容器检查、tuple comparability、sequence protocol dispatch 与 primitive validation 抽为 `_comparison_binop_type`；主方法保留 overload、pointer、arithmetic 与 fallback 编排。
- 保持 dict/list/set/array/tuple/dict-view membership coercion、sequence metadata、primitive comparison errors 与 resolved type 行为不变。
- 目标模块 compileall、Ruff 通过；operator/tuple integration `64 passed`，coding-standard strict `922 modules / 0 findings`。开放式 mixin BasedPyright 诊断与基线一致，未新增 suppression。
- 其余 PRE-010/PRE-011、三大 composition-root 完整 session/collaborator owner 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-010 HIR return expression closure

- 将 `cyc/hir/semantic_analysis/statements.py::_infer_stmt` 中 return value 的 storage expression inference 与 variant boxing 抽为 `_infer_return_expression`；return type constraint、closed ABI、protocol coercion、escape 和 numeric checks 仍由 statement orchestration 负责。
- 保持 list/dict/set storage inference、variant boxing 条件、bare-return tracking 与 return error 顺序不变。
- 目标模块 compileall、Ruff 通过；cref integration `30 passed`；scope-overloader 中 3 个 const-eval 断言在反向基线复现（`3 failed / 109 deselected`），确认与本批无关；coding-standard strict `922 modules / 0 findings`。
- 其余 PRE-010/PRE-011、三大 composition-root 完整 session/collaborator owner 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-010 HIR return statement closure

- 将 `cyc/hir/semantic_analysis/statements.py::_infer_stmt` 的 return 分支完整移入 `_infer_return_stmt`，再由 `_validate_return_value` 负责 protocol/closed-ABI/storage/escape 校验；通用 statement dispatch 只保留类型分派。
- 保持 inferred-return bare/value 混用错误、numeric/storage target、closed interface variant boxing、vref/function escape 与 numeric conversion 顺序不变。
- `_infer_stmt` 由 166 行降至 29 行；目标 compileall、Ruff 通过，HIR structure `17 passed / 41 subtests`，scope-overloader `109 passed / 3 个反向基线 const-eval failures`，coding-standard strict `922 modules / 0 findings`。
- 其余 PRE-010/PRE-011、三大 composition-root 完整 session/collaborator owner 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-010 HIR subscript family closure

- 将 `cyc/hir/semantic_analysis/expression_forms.py::_infer_subscript_expr` 的 list/array/set/dict/tuple/variant 与 resolved-getitem 分支抽为 `_infer_subscript_container`；主方法保留 operand inference、narrowing、cref/ref、slice 与 index-shape 编排。
- 保持 dict key coercion/kwargs 限制、array/tuple bounds、set/variant fail-closed 和 sequence protocol metadata 语义不变。
- `_infer_subscript_expr` 由 124 行降至 57 行，协作方法 76 行；compileall/Ruff 通过，container+tuple integration `186 passed`，coding-standard strict `922 modules / 0 findings`。开放式 mixin BasedPyright 诊断与基线一致。
- 其余 PRE-010/PRE-011、三大 composition-root 完整 session/collaborator owner 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-010 MIR projected callable metadata closure

- 将 `cyc/mir/expression_projected_metadata.py::_apply_projected_callable_storage_metadata` 的混合职责拆为 ref/cref、list/dict/set、tuple 三个窄协作方法；facade 仅保留 canonical type、基础 callable ABI 写入和顺序编排。
- 保持 projected metadata 的优先级、ref-inner/tuple-inner 字段写入、set/list 特殊处理、payload ownership 与 MIR ABI 行为不变；通过 host stub 显式登记新增协作边界。
- 原长函数 185 行，降至 20 行；目标模块与 host stub BasedPyright/Ruff/compileall 通过；`tests/unit/test_callable_storage_abi.py` 为 `202 passed / 3 subtests`，`tests/unit/test_mir_eh.py` 为 `143 passed`。
- 其余 PRE-010 长函数、三大 composition-root 完整 session/collaborator 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-004 HIR class-method specialization orchestration closure

- 将 `cyc/hir/semantic_analysis/call_method_resolution.py::_infer_class_method_call` 中 generic、varargs、kwargs、class-constraint、duck 和 union 参数的连续单态化步骤抽为 `_monomorphize_class_method_call`；主入口保留方法解析、receiver/interface 约束、参数完成和 destructor boundary 检查。
- 保持单态化顺序、owner class、`skip_self`、resolved function/type 与 ABI 检查语义不变；通过 `CallExpressionInferenceMixinBase` 的显式 host contract 和 `@override` 约束。
- 主解析函数由 191 行降至 130 行，协作方法 75 行；目标模块/host stub BasedPyright、Ruff、compileall 通过，call-expression structure `10 passed / 42 subtests`。
- TypeInferrer 完整 semantic session/collaborator owner 迁移、其余 PRE-004 与 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-010 MIR callable-list subscript closure

- 将 `cyc/mir/function_callable_list_analysis.py::_expr_is_clean_callable_list_subscript` 中 8 组 list/tuple/dict 来源投影判定抽为 `_clean_callable_list_subscript_source_result`；主方法仅负责 canonical type、来源协作和通用 slice fallback。
- 保持 clean callable storage 的 fail-closed 判定、tuple/dict/list metadata 条件、递归来源分析和 callable ABI 行为不变；在 `FunctionLoweringHost` 中登记窄协作契约。
- 原主函数由 184 行降至 61 行；目标模块与 host stub BasedPyright/Ruff/compileall 通过，callable-storage ABI 与 MIR EH 回归为 `345 passed / 3 subtests`。
- 其余 PRE-010 长函数、三大 composition-root 完整 session/collaborator 迁移和 PRE-013 全量门禁仍未完成。

### 2026-10-01 PRE-002 callable-storage prepare/verify payload typing batch

- 在 `callable_storage_prepare_03.py`、`callable_storage_prepare_04.py` 中为 gate 内部 raw-check 字典和 violation 列表增加局部精确类型，避免动态 `SimpleNamespace` 属性把集合元素扩散为 `Unknown`。
- 在 `callable_storage_verify_01.py`、`callable_storage_verify_04.py`、`callable_storage_verify_08.py` 中收窄 iterator/payload/union extraction 的 `dict`、ABI 描述和记录列表边界；不改变 probe 顺序、cleanup payload、所有权或 ABI 判定。
- `tools/compiler_gate_steps` BasedPyright 快照由 `58 files / 0 errors / 5,086 warnings` 降至 `58 files / 0 errors / 5,042 warnings`；本批目标文件 Ruff、compileall 通过。剩余主要为 verify 阶段共享 codegen/MIR 动态 collaborator 的 `reportAny`，不等同于全仓完成。

### 2026-10-01 tools gate static snapshot after state-contract batches

- `tools/compiler_gate_steps/` 当前 BasedPyright：`58 files / 0 errors / 5,086 warnings`；Ruff、compileall、coding-standard strict
  `922 modules / 0 findings` 通过。
- 该快照较本轮开始减少 2,044 条告警；剩余告警主要集中在 callable-storage verify 阶段的共享 codegen/MIR state `reportAny`，
  不把该静态快照误报为全仓或最终 PRE-013 完成。

### 2026-10-01 PRE-002 external lifecycle finish state contract

- 为 `external_lifecycle_finish.py` 增加专用结果 Protocol，统一声明 48 组 lifecycle/IR 检查字典、checks/errors、代表性 ABI shape
  和 exception scanner omission 列表；finish 汇总逻辑、输出键名和 fail-closed 判定保持不变。
- 目标模块 BasedPyright 从 198 条告警降至 `0 errors / 0 warnings`；Ruff、compileall、全仓 coding-standard strict `922 modules / 0 findings` 通过。

### 2026-10-01 PRE-002 callable-storage finish state contract

- 为 `callable_storage_finish.py` 增加专用结果 Protocol，显式声明 54 组 type-object/vref/variant 检查字典、代表性 shape、scanner
  omissions、recursive accessor violations 和错误状态；finish 输出结构、检查顺序与 fail-closed 判定保持不变。
- 目标模块 BasedPyright 从 119 条告警降至 `0 errors / 0 warnings`；Ruff、compileall、全仓 coding-standard strict `922 modules / 0 findings` 通过。

### 2026-10-01 PRE-002 external lifecycle workspace-03 state contract

- 为 `external_lifecycle_workspace_03.py` 增加专用 state Protocol，显式声明 executable/externalized 编译回调、5 组 IR 检查回调、
  10 组检查字典、source/IR 字段和返回码；不改变 external declaration、cleanup landing、resume 或异常探针顺序。
- 目标模块 BasedPyright 从 236 条告警降至 `0 errors / 0 warnings`；Ruff、compileall、全仓 coding-standard strict `922 modules / 0 findings` 通过。
- 其余 workspace/verify state contract、composition-root 和 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-002 external lifecycle workspace-04 state contract

- 为 `external_lifecycle_workspace_04.py` 增加专用 state Protocol，显式声明 externalized 编译、5 组 IR 检查回调、10 组检查字典、source 和 IR 字段；不改变 tuple/set/dict/variant 参数 cleanup、resume 或异常检查顺序。
- 目标模块 BasedPyright 从 227 条告警降至 `0 errors / 0 warnings`；Ruff、compileall、全仓 coding-standard strict `922 modules / 0 findings` 通过。
- 其余 workspace/verify state contract、composition-root 和 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-002 external lifecycle workspace-05 state contract

- 为 `external_lifecycle_workspace_05.py` 增加专用 state Protocol，显式声明 externalized 编译、5 组 IR 检查回调、10 组检查字典、
  source 和 IR 字段；不改变 tuple/dict/list/variant/array 参数 cleanup、resume 或异常检查顺序。
- 目标模块 BasedPyright 从 233 条告警降至 `0 errors / 0 warnings`；Ruff、compileall、全仓 coding-standard strict `922 modules / 0 findings` 通过。
- 其余 workspace/verify state contract、composition-root 和 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-002 external lifecycle workspace-06 state contract

- 为 `external_lifecycle_workspace_06.py` 增加专用 state Protocol，显式声明 externalized/module-global/container 编译回调、两组 parameter IR 检查回调、4 组检查字典、source/IR 字段和错误状态；不改变 variant/list/container cleanup 与 zero-cost EH 检查顺序。
- 目标模块 BasedPyright 从 227 条告警降至 `0 errors / 0 warnings`；Ruff、compileall、全仓 coding-standard strict `922 modules / 0 findings` 通过。
- 其余 workspace/verify state contract、composition-root 和 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-002 external lifecycle workspace-07 state contract

- 为 `external_lifecycle_workspace_07.py` 增加专用 state Protocol，显式声明 6 个 module-global lifecycle/rollback 编译回调、6 组
  IR 检查字典、临时目录、错误列表和 15 个 IR 文本字段；不改变 dict/variant/array lifecycle/rollback 探针顺序或 EH 检查。
- 目标模块 BasedPyright 从 191 条告警降至 `0 errors / 0 warnings`；Ruff、compileall、全仓 coding-standard strict `922 modules / 0 findings` 通过。
- 其余 workspace/verify state contract、composition-root 和 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-002 external lifecycle workspace-08 state contract

- 为 `external_lifecycle_workspace_08.py` 增加专用 state Protocol，显式声明 4 个 module-global compile callback、4 组 IR 检查字典、
  临时目录、错误列表和 10 个 IR 文本字段；不改变 tuple/set/dict/list lifecycle/rollback 探针顺序或 zero-cost EH 检查。
- 目标模块 BasedPyright 从 124 条告警降至 `0 errors / 0 warnings`；Ruff、compileall、全仓 coding-standard strict `922 modules / 0 findings` 通过。
- 其余 workspace/verify state contract、composition-root 和 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-002 external lifecycle workspace-02 state contract

- 为 `external_lifecycle_workspace_02.py` 增加阶段专用 `_ExternalLifecycleWorkspaceState` Protocol，显式声明 32 个 fixture
  source、探针回调、返回码、checks 和 errors 能力；不改变 18 组 executable probe 的顺序、允许 stderr 边界或检查条件。
- 目标模块 BasedPyright 从 167 条告警降至 `0 errors / 0 warnings`；Ruff、compileall、全仓 coding-standard strict `922 modules / 0 findings` 通过。
- 其余 workspace/verify state contract、composition-root 和 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-010 MIR catch-statement analysis closure

- 将 `exception_catch_statement_analysis.py` 的 catch 语句判定拆为 payload-safety、return-special-form 和 generic cleanup/call-effect 协作方法；主流程继续保留 raise、nested-try、break/continue、delete 与 var-decl 的 fail-closed 顺序。
- 保持 zero-cost EH、payload borrow ownership、cleanup effect、显式 exception ABI 与 clean callable dispatch 语义不变；目标 compileall/Ruff 通过，MIR EH `143 passed`，exception integration `282 passed / 35 subtests`，全仓 coding-standard strict `922 modules / 0 findings`。
- 仍未完成的非阻塞项：TypeInferrer/MirLowerer/LLVMCodeGen composition-root 全量 owner migration、剩余 PRE-010/PRE-011 特殊长函数、PRE-013 全量编译器/ABI/LLJIT 门禁；生成代码与 `lljit/` 继续排除。

### 2026-10-01 PRE-010 MIR body-unwind analysis closure

- 将 `exception_body_unwind_analysis.py` 中 for-loop clean-callable 传播与单条语句后的 alias/container/callable 状态更新抽为独立协作方法；body 总控继续负责顺序扫描、异常集合合并、fail-closed `None` 与不可 fallthrough 截断。
- 保持 set/list/dict/tuple iterator 的 clean callable 证明、payload re-raise/container alias、legacy callable boundary 和 zero-cost unwind 语义不变；主体函数由 236 行降至 127 行。
- 验证：compileall、Ruff、MIR EH `143 passed`、exception integration `282 passed / 35 subtests`、全仓 coding-standard strict `922 modules / 0 findings`。
- 仍未完成：其余 PRE-010/PRE-011 特殊长函数、三大 composition-root 完整 owner migration、PRE-013 全量 compiler/ABI/LLJIT/native 门禁。

### 2026-10-01 PRE-010 MIR statement-unwind analysis closure

- 将 `exception_statement_unwind_analysis.py` 的 raise 分析和 if/match/while/for 子体递归扫描拆为独立协作方法；主方法继续保留 clean-context 归一化、try fast-path、调用 effect 与异常集合总控。
- 保持 bare raise、record-view re-raise、用户异常对象、精确异常名、分支共同证明和 fail-closed `None` 语义不变；主函数由 290 行降至 166 行。
- 验证：compileall、Ruff、MIR EH `143 passed`、exception integration `282 passed / 35 subtests`。
- 仍未完成：剩余 PRE-010/PRE-011 特殊长函数、三大 composition-root 完整 owner migration、PRE-013 全量 compiler/ABI/LLJIT/native 门禁。

### 2026-10-01 current gate snapshot

- 手写范围 compileall 通过；Ruff 在排除 generated primitive/Unicode/ANTLR 后为 0 findings；feature ownership `0 findings`；compiler dependency `560 modules / 2108 edges / 0 SCC`。
- coding-standard strict 当前为 `924 modules / 0 findings`；TypeInferrer/session 目标文件 BasedPyright 为 `0 errors / 0 warnings`。
- 全仓 BasedPyright 仍为 `4603 errors / 28114 warnings`（包含开放式 mixin 级联诊断）；`tests/unit` 收集 `4556` 项，本轮无输出长测中止，未作为全量通过证据。
- 因此 PRE-013 仍未完成；不得把局部门禁绿灯误报为全量完成。

### 2026-10-01 PRE-010 MIR zero-cost try catch-body closure

- 将 `exception_try_catch_lowering.py` 中 catch clause 的 binding 安装、catch body lowering、消费 cleanup 与旧 binding 恢复抽为
  `_lower_zero_cost_catch_bodies`；try layout、unmatched rethrow、outer cleanup 恢复和 after-block 编排仍由总控负责。
- 保持 payload ownership、catch cleanup、bare/rethrow、zero-cost EH region 与显式 exception ABI 顺序不变；目标模块
  BasedPyright `0 errors / 0 warnings`，compileall/Ruff 通过，MIR EH 与 exception integration `425 passed / 35 subtests`。
- 仍未完成：剩余 PRE-010/PRE-011 特殊长函数、三大 composition-root 完整 owner migration 与 PRE-013 全量 compiler/ABI/LLJIT/native 门禁。

### 2026-10-01 PRE-004 MIR declaration-session ownership increment

- 新增 `MirLoweringModuleSession`，集中拥有 `MirLowerer` 当前模块的 class/protocol 声明索引、class field/method ABI 索引；root
  通过显式 properties 向 feature fragments 暴露兼容视图，函数级执行状态、cleanup/EH 栈和递归算法保持原 owner。
- 新增 lower dependency 结构测试锁定 session 引用一致性；目标模块 compileall/Ruff/BasedPyright `0/0`，lower dependency `8 passed / 11 subtests`，
  MIR EH 与 exception integration `434 passed / 46 subtests`。
- 这是 MirLowerer owner migration 的增量，不宣称三大 composition-root 完整 session/collaborator 解耦；剩余特殊长函数与 PRE-013 全量门禁仍未完成。

### 2026-10-01 post-session gate refresh

- 新增 MIR session 后重新运行 coding-standard strict：`925 modules / 0 findings`；feature ownership 仍为 `0 findings`，compiler dependency
  更新为 `561 modules / 2111 edges / 0 SCC`。
- 该快照只证明静态边界与规范门禁保持通过；全仓 BasedPyright、三大 composition-root 完整迁移及 PRE-013 全量编译器/ABI/LLJIT/native
  验证仍未完成。

### 2026-10-01 PRE-009 HIR module-load context closure

- 新增私有 `_ModuleLoadContext`，集中保存一次 HIR load 及递归 import 所需的 filepath、search paths、compiled cache、module naming、
  TypeFlow bootstrap flags 和 profiler；`load_semantic_hir()` 公共签名保持不变，`_resolve_imports()` 不再接收散落的并行参数。
- cache key、绝对路径与递归 import 选项由 context 统一计算；不改变 builtin 注入、import cycle、NameResolver/TypeInferrer/ConstEvaluator 顺序。
- 验证：目标模块 compileall/Ruff/BasedPyright `0 errors`，scope/ref-model integration `513 passed`；剩余大模块、composition-root 完整迁移与
  PRE-013 全量门禁仍未完成。

### 2026-10-01 static type gate refresh

- 分目录 BasedPyright 当前证据：`typeflow/` 为 `189 files / 0 errors / 7735 warnings`，`tools/` 为 `125 files / 0 errors / 6036 warnings`。
- `cyc/` 全目录快照为 `664 files / 4618 errors / 14428 warnings`，其中包含 ANTLR/generated parser；不能据此宣称手写 compiler 类型门禁完成。
- 这些目录快照与 coding-standard strict、ownership/dependency audit 分开记录；PRE-002 全仓类型收口与 PRE-013 仍未完成。

### 2026-10-01 PRE-010 MIR finally-loop leaf analysis closure

- 进一步将 `exception_finally_loop_analysis.py` 的 var/del/call leaf 判定和 clean/legacy callable 状态更新抽为 `_try_finally_loop_exit_leaf_supports_zero_cost`；主体扫描由 192 行降至 147 行。
- 保持 class-value initializer unwind 检查、direct/clean callable call boundary、cleanup 与 loop-exit fail-closed 语义不变；同批分支 context 继续使用显式 `TryCallableContext` copy。
- 验证：compileall、Ruff、MIR EH `143 passed`、exception integration `282 passed / 35 subtests`。
- 仍未完成：剩余 PRE-010/PRE-011 特殊长函数、三大 composition-root 完整 owner migration、PRE-013 全量 compiler/ABI/LLJIT/native 门禁。

### 2026-10-01 PRE-004 TypeInferrer module-session ownership increment

- 新增 `TypeInferenceModuleSession`，集中拥有当前模块、class/protocol/type-alias 索引、alias resolving 状态、module-assigned 集合和 grounding 空间；`TypeInferrer` 通过显式属性边界兼容现有 feature mixin 调用。
- `infer()` 的模块 reset 与 `configure_module_bindings()` 已改为调用 session API；新增 semantic host/Cref host 的属性契约与受控 class-binding replacement，消除 root 直接字段遮蔽；不改变声明顺序、类型别名解析、协议检查或单态化追加行为。
- 验证：目标 BasedPyright `0 errors / 0 warnings`、compileall/Ruff 通过；HIR structure `17 passed / 41 subtests`；scope-overloader `126 passed / 3 个已知 baseline const-eval 失败`；全仓 coding-standard strict `924 modules / 0 findings`。
- 这是 composition-root 的增量 owner 迁移，不宣称 TypeInferrer 完整 session/collaborator 解耦；MirLowerer、LLVMCodeGen、剩余 PRE-010/PRE-011 与 PRE-013 仍未完成。

### 2026-10-01 PRE-010 MIR finally-loop exit analysis closure

- 将 `exception_finally_loop_analysis.py` 的 if/elif/else/match 分支 clean-context 递归扫描抽为独立协作方法；主扫描继续负责 nested try、return/raise/loop 拒绝、var/del cleanup 和 call effect 判定。
- 保持 loop-exit 捕获、clean callable context copy、zero-cost EH 与 fail-closed 语义不变；主体函数由 240 行降至 192 行。
- 验证：compileall、Ruff、MIR EH `143 passed`、exception integration `282 passed / 35 subtests`。
- 仍未完成：剩余 PRE-010/PRE-011 特殊长函数、三大 composition-root 完整 owner migration、PRE-013 全量 compiler/ABI/LLJIT/native 门禁。

### 2026-10-01 PRE-010 MIR finally-return analysis closure

- 将 `exception_finally_return_analysis.py` 的 if/match 分支递归与 for-loop 调用/上下文传播抽为独立协作方法；主扫描继续负责 return/try/var-decl/del 的 fail-closed 判定与 clean context 生命周期。
- 保持 return call zero-cost、nested try、loop target clean proof、显式 exception ABI 与 zero-cost EH 语义不变；主函数由 241 行降至 179 行。
- 验证：compileall、Ruff、MIR EH `143 passed`、exception integration `282 passed / 35 subtests`。
- 仍未完成：剩余 PRE-010/PRE-011 特殊长函数、三大 composition-root 完整 owner migration、PRE-013 全量 compiler/ABI/LLJIT/native 门禁。

### 2026-10-01 PRE-002 MIR builtin-call host contract closure

- 为 `cyc/mir/call_builtins.py` 补齐显式 `FunctionLoweringHost` 能力边界，覆盖 built-in lowering、sequence protocol、list/tuple/array/hash/dict-view
  iterator storage、iterator ownership flag、lvalue materialization 与 callable-storage metadata；同时为 `MirLowerer` 的 class field/method
  session view 恢复显式 setter，保持既有测试 fixture 的注入兼容性。
- 不改变 built-in dispatch、iterator ownership、zero-cost EH 或 callable-storage ABI 行为；目标文件 BasedPyright `0 errors / 0 warnings`、Ruff、
  compileall 通过，sequence iterator + callable-storage 精准回归 `264 passed / 3 subtests`。
- 该批次只关闭一个 MIR host-contract 与兼容性缺口；其余 TypeFlow/tools 类型库存、三大 composition-root 完整 owner migration 和 PRE-013
  全量 compiler/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-002 MIR variable-lowering host contract closure

- 为 `cyc/mir/variables.py` 补齐显式 `FunctionLoweringHost` contract，覆盖变量重定义、构造器 lowering、function alias、dict-view 初始化、tuple
  callable metadata、cleanup owner 重置与 callable-storage 迁移；对 resolved HIR 类型和 constructor call 仅增加静态收窄，不改变运行时分派。
- 目标模块 BasedPyright `0 errors / 0 warnings`、Ruff、compileall 通过；container + class-assign integration `153 passed`；此前
  callable-storage/sequence 精准回归保持 `264 passed / 3 subtests`。
- 该批次仍属于 MIR fragment host-contract 收口，不宣称 MirLowerer 完整 session/collaborator migration；TypeFlow/tools 剩余类型库存与 PRE-013
  全量门禁仍未完成。

### 2026-10-01 PRE-002/PRE-010 MIR dict-view membership context closure

- 将 `cyc/mir/dict_view_membership.py` 中的 `dict[str, object]` 控制流状态替换为命名 `_DictViewMembershipBlocks`，并通过显式 host contract
  声明 membership scan、dict-view key/value、tuple element 与 block-step 协作；block 切换由窄 helper 负责，避免 fragment 依赖未声明的动态状态。
- 保持 dict.values/items membership 的扫描顺序、短路分支、cleanup 与 ABI 行为；目标 BasedPyright/Ruff/compileall `0/0`，dict-view/membership
  精准回归 `49 passed`。
- 该批次只收窄一个 MIR feature fragment 的状态边界；剩余 TypeFlow/tools、三大 composition-root 完整 migration 与 PRE-013 全量门禁仍未完成。

### 2026-10-01 post-MIR host-contract type snapshot

- 三个 MIR host-contract 批次后重新采样 `basedpyright cyc`：排除 ANTLR/generated parser 后为 `3298 errors / 9094 warnings`；此前对应快照为
  `4618 errors / 14428 warnings`。该下降来自 `call_builtins.py`、`variables.py` 与 `dict_view_membership.py` 的显式 host/context 收窄。
- 该快照仍包含开放式 mixin 级联诊断，不能替代手写 compiler 全量 0/0 证明；PRE-002 全仓类型收口与 PRE-013 继续未完成。

### 2026-10-01 PRE-010 TypeFlow sequence dict-operation closure

- 将 `typeflow/engine_sequence_methods.py` 的 `dict.get` 与 `dict.pop` 推导分支抽为独立职责方法，主分派继续负责
  receiver union 遍历、类型存储选择与结果合并；静态 key presence、dynamic-key disjoint、默认值、缺失 key 诊断和
  `dict.pop` storage value 语义保持不变。
- 为新闭包补齐 `_SequenceMethodsHost` 的窄 capability contract；目标模块 compileall、Ruff、BasedPyright（0 errors）通过，
  dict get/pop 精准测试 `9 passed`，TypeFlow 单元全集 `2129 passed / 383 subtests`。
- 仍未完成：TypeFlow 其余 summary/builtin 大方法、tools gate 长方法、三大 composition-root 的完整 owner migration 以及
  PRE-013 全量 compiler/ABI/LLJIT/native 门禁。

### 2026-10-01 PRE-010 TypeFlow dict mutation closure

- 在同一 sequence dict 职责闭包中继续抽出 `dict.setdefault` 的静态结果推导和 `dict.update` 的参数验证；主入口现仅保留
  receiver union 遍历与结果合并，`dict.popitem` 继续由同一 dict-method family 直接处理。
- 保持默认值兼容性、静态 key presence、update key/value assignability、hashability 和错误文本边界；目标模块
  compileall/Ruff/BasedPyright（0 errors）通过，dict method 精准回归 `45 passed / 10 subtests`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow collection-literal closure

- 将 list/array/set/tuple/dict literal 的子表达式遍历和容器 materialization 抽为独立 grammar-family 方法；表达式总入口只负责
  collection literal dispatch，保留 child effect 顺序、dict key/value 成对推导与 array tuple storage 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，literal/collection 精准回归 `53 passed`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow set-operation closure

- 将 `typeflow/engine_sequence_methods.py` 的单个 set 成员推导抽为独立方法，主入口只负责 receiver union 遍历和结果合并；
  mutation、relation query、binary result metadata、const entries 与 hashability 检查顺序保持不变。
- `_SequenceMethodsHost` 增加 set-operation capability 声明；目标模块 compileall/Ruff/BasedPyright（0 errors）通过，set 精准回归
  `82 passed / 13 subtests`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow sequence-search closure

- 将 `index`/`count` 的 str、range、tuple、array、list/ilist 成员推导抽为单成员 analyzer；sequence root 只保留 receiver
  union 遍历和 result join，保留参数 arity、bounds、静态 missing-key 诊断与 unknown-const 语义。
- `_SequenceMethodsHost` 增加 search analyzer capability；目标 compileall/Ruff/BasedPyright（0 errors）通过，index/count 精准回归
  `246 passed / 5 subtests`，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow expression-call orchestration closure

- 将 `typeflow/engine_expression_inference.py` 中普通调用与方法调用的参数期待值、argument inference、callee dispatch、iterator/allocation
  effect 和 method receiver effect 分别抽为独立职责方法；表达式总入口只保留 grammar-family dispatch。
- 保持 kwargs/receiver readonly、definitely-exhausted iterator、allocation generation 与 call-site metadata 顺序；目标模块
  compileall/Ruff/BasedPyright（0 errors）通过，调用/方法精准回归 `445 passed / 249 subtests`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow operator-expression closure

- 将 binary/unary expression 的 operand inference、cref/ref normalization、operator dispatch 和 effect application 抽为独立方法；
  expression root 只负责运算 grammar dispatch，保留 membership ref-like read 与 call-site metadata 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，operator 精准回归 `43 passed / 3 subtests`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow field/index access closure

- 将 field/index access 的 module-namespace fallback、receiver/index inference、getitem effect 和 deallocated-region 检查抽为独立
  grammar-family 方法；表达式总入口继续只做 access dispatch。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，field/index 精准回归 `403 passed / 105 subtests`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow reference-expression closure

- 将 slice/deref/ref-of 的 bounds checking、deref read、index/field lvalue binding、getitem effect 和 rvalue ref coercion 抽为独立
  reference-expression 方法；表达式总入口只保留语法族 dispatch。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，slice/deref/ref-of 精准回归 `80 passed / 11 subtests`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow list-prefix pop closure

- 将 `engine_builtin_method_facts.py` 中带未知尾部的 list-prefix `pop` 静态事实更新抽为独立方法；保留正/负常量索引、动态
  index、prefix tail metadata 和 fail-closed 清理语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，list-prefix/pop 精准回归 `37 passed / 3 subtests`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow sequence-search collection closure

- 进一步将 tuple/array/list/ilist 的 `index`/`count` 成员推导迁入 collection analyzer，sequence-search family 总控仅处理 str/range
  与 receiver union 编排；保留 bounds、type-overlap、静态 missing 和 unknown-const 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，index/count 精准回归 `246 passed / 5 subtests`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow static-dict update closure

- 将 builtin-facts 中 `dict.update` 的 source resolution、constructor/prefix fallback、dynamic update 与 static entry merge 抽为独立
  方法；dict facts 总控继续保留 remove/pop/popitem/setdefault 编排和 fail-closed 边界。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，dict update 精准回归 `52 passed / 20 subtests`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow static-list extend closure

- 将 builtin-facts 中 `list.extend` 的静态 iterable、sized iterable、prefix iterable 与未知尾部 fallback 抽为独立协作者；保留元素
  storage coercion、prefix tail ownership metadata、extra value 写入与 fail-closed 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，list-extend/prefix 精准回归 `48 passed`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow static-dict mutation closure

- 将 `dict.remove`、`dict.pop`、`dict.setdefault` 的静态键/动态键事实更新抽为独立协作者；保留 dynamic-key disjoint、默认值构造、
  fail-closed 清理与静态 entry ownership 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，dict mutation 精准回归 `32 passed`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow static-list indexed mutation closure

- 将静态 list 的 `insert`/`pop` 索引变更与空容器、动态 index、负索引和越界检查抽为独立协作者；保留 element storage coercion、
  dynamic pop/insert facts 和错误边界。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，list insert/pop 精准回归 `59 passed`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow static-list ordered mutation closure

- 将静态 list 的 `remove`、`reverse`、`sort`、`clear` 变更与排序 key/reverse、fail-closed 清理抽为独立协作者；保留 remove
  maybe-present、排序调用点 metadata 和静态 entries 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，list mutation 精准回归 `75 passed`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow static-list prefix insert closure

- 将带未知尾部 list-prefix 的 `insert` 索引、storage coercion、正/负常量、动态 index 与 fail-closed 分支抽为独立协作者；保留
  prefix tail metadata 和 extra value ownership 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，list-prefix/insert 精准回归 `5 passed`，TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow method-effects receiver dispatch closure

- 将 builtin method effects 的单 receiver-type 分支与用户方法 summary dispatch 抽为显式协作者；保留 kwargs normalization、interface
  receiver substitution、stop-iteration、sort callback、mutation facts 和 summary materialization 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow positional custom-method dispatch closure

- 将无 kwargs method-effects 的用户方法 class-layer lookup、generic specialization、interface receiver narrowing 和 summary materialization
  抽为独立协作者；保留 stop-iteration 过滤、layer short-circuit 与 effect join 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow positional builtin-effects closure

- 将无 kwargs method-effects 的 direct builtin receiver effects 与单一 receiver-type builtin dispatch 抽为独立协作者；保留 sort
  stop-iteration、callback effects、readonly path、mutation cleanup 和 static-facts 更新语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow expected-collection expression closure

- 将期望类型驱动的 tuple/list/array/set/dict literal child inference 与 materialization 抽为独立协作者；保留 element annotation
  propagation、child evaluation order、dict key/value pairing 和 environment threading 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow builtin-call iterable effects closure

- 将 `sorted`、`min/max` 与声明式 consumed-iterable builtin effects 抽为独立协作者；保留 reverse bool-like、iterable
  stop-prefix、key callback、ref-like read 和 ordered environment threading 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，且模块内已无 100 行以上函数；TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow summary direct-binding closure

- 将 summary 的 global、maybe-global 与 captured binding materialization 抽为独立协作者；保留 scope shadowing、storage type、
  variant join、initialization/version 和 materialization-site 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow summary delete-effects closure

- 将 summary binding phase 的 definite field/index deletes 与 maybe-deleted ownership facts 分为独立协作者；保留 field/index/container
  path lookup、static index fallback、region deletion、maybe object IDs 和 original lookup environment 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，阶段方法均低于 125 行，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow generic expected collection closure

- 将静态 generic expected binding 的 tuple/array/list/set/dict literal value materialization 抽为独立协作者；保留 recursive static
  evaluation、array validation、dict entry pairing 与 fail-closed TypeFlowError 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow method-value receiver dispatch closure

- 将 positional method value 的单一 receiver-type builtin/custom/interface dispatch 抽为独立协作者；保留 readonly receiver blocked、
  invalid type reporting、interface slot fallback、generic specialization 和 summary value join 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow named method summary dispatch closure

- 将 named method value 的 class-layer lookup、generic specialization、interface receiver narrowing 与 readonly summary materialization
  抽为独立协作者；保留 builtin normalization、interface slot fallback、invalid type reporting 和 variant join 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow generic expected conditional closure

- 将静态 generic expected binding 的 conditional refinement、constant branch selection 与 variant join 抽为独立协作者；保留 bool-like
  guard、condition refinement、branch environment 和 unknown-constant join 语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）通过，TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow protocol function-adapter closure

- 删除 protocol method 中重复的完整 `FunctionDef` metadata 映射，统一复用 canonical `adapt_function`；显式允许 `HirProtocolMethod`
  并固定 `external=False`，保留 associated-type qualification 与全部 declared effect/ownership metadata。
- adapter 专项 `168 passed`，目标模块 compileall/Ruff/BasedPyright（0 errors）、TypeFlow 单元全集 `2129 passed / 383 subtests`；
  `adapt_protocol` 已降至 40 行以内。

### 2026-10-01 PRE-010 TypeFlow function contract-adapter closure

- 将 canonical `adapt_function` 拆为基础签名、返回所有权、写入副作用与删除/全局副作用四个有序阶段；保留普通函数与
  protocol method 共用入口、method self 注解、generic metadata、`external` 判定以及全部 declared effect 字段。
- adapter 专项 `168 passed`，目标模块 compileall/Ruff/BasedPyright（0 errors）、全仓 Python 规范 `925 modules / 0 findings`、
  TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow summary convergence state closure

- 移除 summary convergence 中重复的 `previous_*` 镜像快照，统一以当前 `FunctionSummary` 作为下一轮 join 输入；保留每轮
  `replace`、收敛比较、effect-state 复制和 failed/solved 状态迁移顺序，避免改变 payload/ownership facts。
- 目标模块 compileall/Ruff/BasedPyright（0 errors）、全仓 Python 规范 `925 modules / 0 findings`、TypeFlow 单元全集
  `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow typed-index dispatch closure

- 将 dictionary/index value 总控中的 slice、ref-like、list/set/array、tuple、dict 与协议 fallback 分派抽为单类型协作者；保留
  invalid type 累积、tuple 越界诊断、dict key/hash 校验、deleted-slot 检查及 value ownership metadata。
- 总控由 175 行降至 41 行；目标模块 compileall/Ruff/BasedPyright（0 errors），TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-013 targeted regression recheck

- 本轮相关边界回归：container `127 passed`、vref `207 passed / 4 subtests`、exception integration `282 passed / 35 subtests`、MIR EH
  `143 passed`、callable/exception/vref ABI `229 passed / 3 subtests`。
- 完整 `test_codegen_eh.py` + structure 回归为 `857 passed / 50 subtests`，另有既有基线失败
  `test_array_callable_loop_target_in_catch_body_uses_clean_callable_abi`（`unsupported_body_or_dynamic_abi_boundary`）；该失败与本轮
  TypeFlow 改动无关，仍记录为 PRE-013 未闭合证据，不将 codegen EH 全量标为通过。

### 2026-10-01 PRE-010 TypeFlow typed-index branch closure

- 继续将单类型 index helper 按 ref-like、sequence、tuple、dict 与 fallback 分离；所有协作者均低于 50 行，保留 slice 先行处理、
  invalid 累积、tuple 越界、dict key/hash 校验与 deleted-slot 收尾语义。
- 目标模块 compileall/Ruff/BasedPyright（0 errors），TypeFlow 单元全集 `2129 passed / 383 subtests`。

### 2026-10-01 PRE-010 TypeFlow summary-return materialization closure

- 将 summary return materialization 按复杂 field/index 链与直接 field/index/deref/param 两组协作者拆分；保持 metadata 优先级、
  env/fallback 语义、index value 解析与 payload ownership 传播顺序。
- 主入口降至 24 行，复杂链 81 行、直接链 61 行；目标模块 compileall/Ruff/BasedPyright（0 errors），TypeFlow 单元全集
  `2129 passed / 383 subtests`。
### 2026-10-01 PRE-010 HIR destructor-expression boundary closure

- 将 `call_destructor_expressions.py::_destructor_expr_uses_restricted_exception_boundary` 按 call target、operator、collection 和
  wrapped-expression 四类扫描职责拆分；保留 constructor/static-method/instance-method 判定、递归 visiting 集合、cleanup-risk 和
  fail-closed `True` 边界。
- 所有协作者已低于 100 行；目标 compileall/Ruff/BasedPyright `0 errors / 0 warnings`，call-expression structure + exception integration
  `292 passed / 77 subtests`。
### 2026-10-01 PRE-010 HIR destructor-statement boundary closure

- 将 `call_destructor_statements.py::_destructor_stmt_uses_restricted_exception_boundary` 按简单语句、分支语句、循环/匹配语句拆为
  三类协作者；保留 receiver proof 更新、for/match 分支隔离、cleanup/fail-closed 判定和 unknown statement 行为。
- 所有协作者低于 100 行；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，call-expression structure + exception integration
  `292 passed / 77 subtests`。
### 2026-10-01 PRE-010 HIR type-assignability dispatch closure

- 将 `type_assignability.py::_check_assignable` 按 variant/union、wrapper/reference、collection/callable、nominal/primitive 和
  equality/tuple 五类真实职责拆为协作者；保留原有分支顺序、递归 assignability、array-size materialization、hashability 检查与错误文案。
- 主入口降至 13 行，协作者均低于 70 行；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，TypeFlow `2129 passed / 383 subtests`。
- 相关类型结构回归 `20 passed / 19 subtests`，另有既有 `test_static_feature_hosts_do_not_redeclare_shared_methods` 结构断言失败，失败定位在
  semantic host 共享方法基线，不归因于本次 type-assignability 改动。
### 2026-10-01 PRE-010 HIR generic-substitution traversal closure

- 将 `generic_substitution.py::_substitute_type_object_exprs` 按 simple statement、expression/operator、reference/construction、collection
  和 control-flow 五类职责拆为协作者；保留 type metadata substitution、generic name replacement、`**` 节点类型保护、变异式 AST
  更新和 match-case 递归顺序。
- 主入口降至 37 行，协作者均低于 60 行；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，TypeFlow `2129 passed / 383 subtests`。
- 泛型 rewrite/monomorphize 回归 `15 passed / 37 subtests`；另有既有 GenericCall MRO 结构断言失败，已登记为 composition-root 基线问题。
### 2026-10-01 PRE-010 HIR variadic-body traversal closure

- 将 `generic_variadic_body_rewrite.py::_substitute_vararg_names` 按 simple statement、call/operator、reference/construction 和
  control-flow 四类职责拆为协作者；保留 replacement clone、`HirKwStarArg` 类型保护、原地 AST 更新和 match/try 递归顺序。
- 主入口降至 17 行，协作者均低于 75 行；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，TypeFlow `2129 passed / 383 subtests`。
- GenericCall 功能用例 `15 passed / 37 subtests`；同一既有 GenericCall MRO 结构断言失败已单独登记。
### 2026-10-01 PRE-010 HIR keyword-argument rewrite traversal closure

- 将 `generic_keyword_argument_rewrite.py::_substitute_kwargs_access_children` 按 simple statement、call、operator、collection、special
  generic node 和 control-flow 六类职责拆为协作者；保留 direct `kwargs[key]` replacement 优先级、runtime fallback、字符串 key 校验、
  `HirKwStarArg` 类型保护、原地 AST 更新和 match/try 递归顺序。
- 主入口降至 19 行，协作者均低于 100 行；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，TypeFlow `2129 passed / 383 subtests`。
- GenericCall 功能用例 `15 passed / 37 subtests`；既有 GenericCall MRO 结构断言失败继续单独登记。
### 2026-10-01 PRE-004 GenericCall runtime-host MRO closure

- 移除 `generic_call_host.py` 运行时对 `SemanticInferenceHostBase` 的继承，使职责 host 保持真正空壳；在 `generic_call_host.pyi` 显式补齐
  `_resolve_type` overload 静态契约，避免运行时 MRO 与静态能力边界混淆。
- GenericCall module structure、rewrite、monomorphize 回归现为 `16 passed / 37 subtests`；目标 compileall、Ruff、BasedPyright 通过；TypeFlow
  `2129 passed / 383 subtests`。此前记录的 GenericCall MRO 基线失败已关闭。
### 2026-10-01 correction: GenericCall/semantic host structure-test baseline

- 复核发现 GenericCall MRO 断言与 semantic host 共享基类门禁互相矛盾：前者要求 `GenericCallInferenceMixinBase` 位于组合 MRO 末端，后者要求
  所有 feature host 直接继承 `SemanticInferenceHostBase`；同时 semantic host stub 的 property getter/setter 也被旧 AST 断言误计入共享方法。
- 已恢复 `generic_call_host.py` 的共享基类继承和原静态 stub，未保留会破坏共同 host 契约的运行时改动；两条失败继续作为测试基线/门禁修订项记录，
  不归因于本轮 HIR 遍历重构。
### 2026-10-01 PRE-010 MIR tuple-literal lowering closure

- 将 `cyc/mir/constructor_expression_tuple_literals.py::_lower_tuple_literal` 拆为 tuple callable metadata preparation 与 element lowering
  两个协作者；保留 expected clean ABI 收窄、metadata merge、address-value ownership、GEP/STORE 顺序和 tuple cleanup 语义。
- 主入口降至 46 行，协作者为 96/98 行；同步扩展 `ConstructorExpressionHost` 静态 contract。compileall/Ruff 通过，constructor/ABI 精准回归
  `217 passed / 23 subtests`，MIR EH `143 passed`。
- BasedPyright 未新增未知成员/参数错误；目标文件仍保留原有 3 条 mixin-self 基线错误，未用 suppression 掩盖。

### 2026-10-01 PRE-010 MIR call-expression lowering closure

- 将 `cyc/mir/expression_calls.py::_lower_call_expr` 拆为 unpack temporary、special-form dispatch、direct target resolution、argument ABI
  materialization 与 final call/invoke emission 五个职责；保留 deref/attribute/interface/variant/class constructor、grounded/builtin、zero-value
  call、captured arguments、keyword completion、clean callable ownership 及 zero-cost unwind 语义。
- 主入口降至 7 行，目标 compileall/Ruff 通过；call/ABI/owned-result 精准回归 `212 passed / 3 subtests`，MIR EH `143 passed`。
- BasedPyright 直接扫描 mixin 文件会展开既有 composition-host unknown-member 债务；本批未新增 suppression，完整 gate 仍待最终批次统一复核。

### 2026-10-01 PRE-010 MIR hash-iterator loop closure

- 将 `cyc/mir/hash_iterator_loops.py::_lower_hash_iterator_loop` 按目标绑定/枚举索引初始化、条件块构建和循环体 lowering 拆分；保留
  dict/set iterator 的 collection/index slot、callable-storage metadata、tuple target、scope/cleanup、step/merge CFG 顺序。
- 主入口由 128 行降至 78 行，条件协作者 89 行、循环体协作者 84 行；compileall、Ruff、compiler coding-standard strict `561 modules / 0 findings`
  通过，MIR function/EH 回归 `150 passed / 73 subtests`。
- 直接扫描 mixin 的 composition-host unknown-member 诊断仍是既有静态边界债务，未用 suppression 覆盖。

### 2026-10-01 PRE-010 MIR hash-backed loop closure

- 将 `cyc/mir/hash_loops.py::_lower_hash_index_loop` 拆为目标绑定、CFG/条件构建、循环体 lowering 与索引推进协作者；保留 dict/set
  occupied-slot 遍历、clean callable storage metadata、index/value target、scope cleanup 与 step/merge 控制流。
- 主入口由 221 行降至 94 行；compileall、Ruff、MIR function/EH 回归 `150 passed / 73 subtests` 通过；新增 helper 静态契约同步到
  `FunctionLoweringHost`。
- 直接扫描 mixin 的既有 composition-host unknown-member 诊断未扩大，未添加 suppression。

### 2026-10-01 PRE-010 MIR list-iterator loop closure

- 将 `cyc/mir/list_iterator_loops.py::_lower_list_iterator_loop` 拆为 list-iterator condition CFG、target/callable metadata preparation 与
  body lowering；保留 list slot/index slot、枚举索引、递归 callable-storage metadata、LIST_GET_ADDR payload、scope cleanup 和 step/merge 顺序。
- 主入口由 291 行降至 95 行；目标 compileall、Ruff、compiler coding-standard strict `561 modules / 0 findings` 通过，MIR function/EH 回归
  `150 passed / 73 subtests`。
- BasedPyright 直接扫描仍有既有 mixin composition-host unknown-member 基线错误，未新增 suppression 或语义绕过。

### 2026-10-01 PRE-010 MIR list-iterator body/condition refinement

- 进一步将 list iterator 的 condition CFG、target metadata 和 body lowering 完整收拢为独立协作者；保留原始
  `LIST_GET_ADDR` metadata 字段集合，避免将无关 storage 字段扩散到 MIR payload。
- 主入口降至 95 行，body 协作者保持同一 callable-storage/ownership 变化原因；compiler strict 仍为 `561 modules / 0 findings`，
  MIR function/EH `150 passed / 73 subtests`。

### 2026-10-01 PRE-010 MIR variable-initializer closure

- 将 `cyc/mir/variables.py::_lower_var_decl` 的 initializer lowering、callable ABI 选择后的值物化、STORE、ownership 注册和 class cleanup
  拆为 `_lower_var_initializer`；保留 constructor/alias 分支、clean/legacy callable 边界、tuple metadata、copy/ownership 顺序和 cleanup 语义。
- 主入口由 202 行降至 130 行，initializer 协作者 86 行；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，MIR function/EH
  回归 `150 passed / 73 subtests`。

### 2026-10-01 收口门禁快照

- `python -m compileall -q cyc typeflow tools` 与 `git diff --check` 通过。
- compiler coding-standard `561 modules / 0 findings`、compiler dependency `561 modules / 2,121 edges / 0 SCC`、feature dependency 和
  feature-ownership policy 均通过；feature-ownership 单测 `2 passed`。
- 直接对整个仓库运行 Ruff 会命中 ANTLR/registry 等生成文件；这些文件按约束不纳入手写 Python 规范债务，手写代码仍以
  `audit_python_coding_standard.py` 的 compiler scope 结果为准。
- PRE-004 的三个 composition root 完整 session/collaborator 迁移、PRE-009/010 剩余超长工具函数、PRE-011 动态/宽异常边界和
  PRE-013 全量 ABI/LLJIT/native 长测仍保持未完成登记，不在本快照误报为完成。

### 2026-10-01 PRE-003 全仓规范收口

- 修复 `typeflow.engine_dict_index_values` 与 `typeflow.engine_summary_materialization` 的 4 条超长行，未改变类型推导或 summary
  materialization 行为。
- 全仓手写 Python 严格规范审计现为 `925 modules / 0 findings`；目标文件 compileall、Ruff 通过。生成 ANTLR/registry 仍不纳入手写规范债务。

### 2026-10-01 PRE-004 TypeInferrer execution-state closure

- 新增 `TypeInferenceState`，集中拥有函数级 assigned/deleted、析构 receiver proof、return context、generic/class/protocol recursion
  guards、exception depth、match narrowing 与 unpack counter；`TypeInferrer` 通过显式类型化 property 提供既有 feature contract。
- `_reset_inference_session()` 改为由 state owner 原子 reset；未改变唯一表达式/语句 dispatch、函数递归顺序、类型别名解析或 monomorphization
  行为。同步将相关 `.pyi` capability 从裸字段改为 getter/setter contract，消除静态 property/attribute 冲突。
- 目标 BasedPyright `0 errors / 0 warnings`，全仓严格 coding-standard `925 modules / 0 findings`，TypeFlow `2129 passed / 383 subtests`。
- PRE-004 仍未整体完成：MirLowerer cleanup/EH/ownership 单一 owner 与 TypeInferrer/LLVMCodeGen 完整 collaborator facade 迁移继续登记。

### 2026-10-01 PRE-004 MIR exception-state ownership refinement

- 删除 `MirLowerer` 对 `_zero_cost_eh_region_stack` 与 `_emitting_zero_cost_cleanup_landing` 的重复初始化和重复类型声明，统一由
  `ExceptionLoweringStateMixin` 在 `super().__init__()` 中拥有；不改变 cleanup、zero-cost EH 或 exception transfer 行为。
- 目标 compileall、Ruff、MIR EH `143 passed` 通过；cleanup/ownership 其余状态仍待完整 lowering session 迁移。

### 2026-10-01 PRE-004 MIR analysis-cache ownership closure

- 新增 `MirLoweringAnalysisState`，集中拥有 exception-effect 与 control-flow-effect 两个跨 feature cache；`MirLowerer` 仅通过 typed
  property 暴露既有 host contract，避免分析缓存继续作为组合根散落字段。
- 目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，MIR EH `143 passed`；未改变 zero-cost EH eligibility 或控制流分析结果。

### 2026-10-01 PRE-004 MIR zero-cost eligibility state closure

- 将 `_zero_cost_support_stack` 纳入 `MirLoweringAnalysisState`，由同一 analysis-state owner 管理 effect cache 与 zero-cost eligibility
  支持集合；保留 `FunctionModuleState` 的快照/恢复 contract，未改变 eligibility 判定顺序。
- BasedPyright `0 errors / 0 warnings`、Ruff/compileall 通过，MIR EH `143 passed`。

### 2026-10-01 PRE-004 MIR callable-storage state ownership closure

- 新增 `MirCallableStorageState`，集中拥有 clean callable expected-type、container/tuple ABI 与 legacy-callable 强制上下文栈；`MirLowerer`
  仅通过 typed property contract 暴露给 expression/callable fragments。
- 保留 stack push/pop、nested context rollback 与 callable ABI 选择顺序；BasedPyright `0 errors / 0 warnings`，MIR EH + call-expression structure
  `153 passed / 42 subtests`，compileall/Ruff 通过。

### 2026-10-01 PRE-004 MIR cleanup-scope state ownership closure

- `_scope_stack` 与 `_active_cleanup_range_context` 已迁入 `ExceptionLoweringStateMixin` 的初始化/reset 生命周期，cleanup fragments 不再依赖
  lowering root 重复创建这些状态。
- BasedPyright `0 errors / 0 warnings`、Ruff/compileall 通过；MIR EH + MIR/HIR write structure `145 passed`。

### 2026-10-01 PRE-004 MIR constructor-cleanup state ownership closure

- `_constructor_initialized_fields_stack` 与 `_constructor_cleanup_context_stack` 已迁入 `ExceptionLoweringStateMixin`，统一构造器 cleanup/EH
  生命周期；function declaration 与 assignment fragments 继续通过原字段 contract 消费。
- BasedPyright `0 errors / 0 warnings`、Ruff/compileall 通过；MIR EH + MIR/HIR write structure `145 passed`。

### 2026-10-01 PRE-004 MIR finally/cleanup state ownership refinement

- `_finally_stack` 与 cleanup entry 的初始生命周期已移入 `ExceptionLoweringStateMixin`；`MirLowerer` 保留静态 contract view，不再重复创建
  exception/finally cleanup state。zero-cost EH、finally transfer 与 cleanup rollback 顺序保持不变。
- BasedPyright `0 errors / 0 warnings`、Ruff/compileall 通过，MIR EH `143 passed`。

### 2026-10-01 PRE-004 HIR structure-gate correction

- 修正 semantic host 结构门禁，使 property getter/setter 不再被计为重复普通方法，并将 `_replace_class_bindings` 纳入共享 contract；GenericCall
  MRO 断言改为验证真实 `GenericCallInferenceMixinBase -> SemanticInferenceHostBase` 链，`_resolve_type` 由共享 semantic stub 提供。
- HIR semantic/flow/generic-call structure 回归 `23 passed / 61 subtests`；这是门禁断言修正，不改变运行时语义或对生成代码的范围。

### 2026-10-01 PRE-004 MIR loop-state ownership closure

- `_loop_stack` 与 `_for_depth` 已迁入显式 `MirLoopState`，loop cleanup 栈与 for 嵌套深度由单一 state owner 管理；同时删除
  `_zero_cost_support_stack` 的重复 root 初始化，统一由 analysis state owner 提供；保留既有 loop target、cleanup edge、step/merge 控制流和静态 host contract。
- 目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，MIR EH + MIR/HIR write structure `145 passed`；MirLowerer/LLVMCodeGen 完整
  session/collaborator 迁移及 PRE-013 全量 ABI/LLJIT/native gate 仍未宣称完成。

### 2026-10-01 PRE-004 MIR module-session ownership increment

- 扩展 `MirLoweringModuleSession`，统一拥有 module name、lowered class/nested-function 索引、外部依赖类型、module declaration、callable
  storage、type-object ABI table 与 vref/runtime metadata；`MirLowerer` 通过 typed property 保持既有 `FunctionModuleState` snapshot/restore
  契约，variant 独立 probe 保留无 root 时的兼容模块名访问。
- 目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，MIR EH + MIR/HIR write structure `145 passed`；这仍是 MirLowerer session
  的增量 owner migration，剩余 function execution、global/exception state 与 LLVMCodeGen collaborator migration 继续登记。

### 2026-10-01 PRE-004 MIR global-state ownership increment

- `_global_var_map` 与 `_global_init_stack` 已纳入 `MirLoweringModuleSession`，全局声明注册、initializer cleanup 与 external-global lookup 继续
  使用原有 key、遍历顺序和 ownership 语义；root 仅暴露 typed property，独立 global fragment 的现有 host 边界不改。
- Root compileall、Ruff、BasedPyright `0 errors / 0 warnings`，MIR EH + MIR/HIR write structure `145 passed`；global fragment 的 standalone
  open-host diagnostics 属于既有 mixin contract 基线，未被本批 suppression 掩盖。

### 2026-10-01 PRE-004 LLVM declaration-context and host-MRO closure

- `LLVMCodeGen` 不再复制 `_hir_classes`、`_hir_class_map`、`_hir_protocol_map`，改由 `CodegenDeclarationContext` 提供 typed property view；
  `set_hir_classes`/`set_hir_protocols` 继续保持原有刷新顺序。
- `LLVMTypeCodegenMixin` 与 `LLVMValueCodegenMixin` 接入各自 runtime-empty host base，静态 `.pyi` contract 仍只承担 capability typing，
  修复结构门禁中 host 未进入预期 MRO 的缺口，不改变 IR provider、ABI 或 value lowering 行为。
- Root LLVMCodeGen/types compileall、Ruff、BasedPyright `0 errors / 0 warnings`；codegen host/type/value structure `16 passed / 14 subtests`。
  完整 LLVMCodeGen session/collaborator 迁移与 PRE-013 native/LLJIT 长测仍未完成。

### 2026-10-01 PRE-004 MIR function-context ownership increment

- 新增 `MirFunctionContextState`，集中拥有 by-ref capture 名称、capture parameter modes、当前 HIR function/source module、grounding 与 match
  narrowing stack；`MirLowerer` 通过 typed properties 暴露原有 fragment contract，`FunctionExecutionState` snapshot/restore 字段顺序保持不变。
- 目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，MIR EH + MIR/HIR write structure `145 passed`；current function/block、cleanup/EH
  state 与 LLVMCodeGen 完整 session/collaborator 迁移继续登记。

### 2026-10-01 PRE-004 MIR current-function ownership increment

- `_current_func` 已并入 `MirFunctionContextState`，与 capture/当前 HIR context 共用 owner；更新 `MatchControlFlowHost` property contract 并移除
  exception context 的重复 concrete field annotation，保留未进入 lowering 时的空视图与 function snapshot/restore 语义。
- 目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，MIR EH + MIR/HIR write structure `145 passed`；current block、cleanup/EH 与
  LLVMCodeGen 完整状态迁移仍未完成。

> 说明：本轮尝试的全量 `tests/unit` 与较宽 codegen integration 长测均超过 2 分钟无输出后中止，未计入通过证据；最终 PRE-013 长测仍待独立
> 门禁批次执行。

### 2026-10-01 PRE-004 variant codegen host import closure

- `variant_codegen_owned_value_cleanup.py` 已显式引用公开 `variant_codegen_host` contract（仅在类型检查分支绑定，运行时保持空 host），修复职责
  分片缺少公开 host import 的结构门禁；未改变 owned-value cleanup、callable ABI 或 destructor 顺序。
- Variant codegen structure 全集 `8 passed / 16 subtests`，Ruff/compileall 通过；该批不宣称 standalone mixin BasedPyright warning 库已清零。

### 2026-10-01 结构门禁复核

- codegen structure 全集 `61 passed / 108 subtests`；HIR semantic/core/generic-call structure `19 passed / 71 subtests`；MIR/HIR write structure `2
  passed`；feature ownership `2 passed`。
- 这些是结构与窄回归证据，不替代完整 `tests/unit`、LLVM integration、ABI、LLJIT/native PRE-013 长门禁；后者本轮因长时间无输出未计入通过。

### 2026-10-01 PRE-002 BasedPyright 全仓基线复核

- `conda run -n cylang basedpyright cyc typeflow tools` 当前为 `4350 errors / 27605 warnings / 0 notes`；诊断以 mixin open-host、TypeFlow/tools
  级联 Unknown/Any 和 protected-member 边界为主。
- 该快照确认 PRE-002 全仓静态类型尚未完成；此前 `925 modules / 0 findings` 仅是 coding-standard strict 结果，不能替代 BasedPyright 证明。
  本轮不以宽泛 suppression 或类型逃逸压低数字，继续按 feature contract 批次处理。

### 2026-10-01 PRE-004 LLVM module-state ownership increment

- 新增 `CodegenModuleState`，集中拥有 LLVM module generation 的 var/block/function/global caches、ABI metadata、vref/type-object descriptors、
  external dependency metadata、builder、global strings 与 unsigned-name facts；`LLVMCodeGen` 只保留 typed property 兼容现有 fragments。
- 未改变 primitive/runtime ABI type 初始化顺序、MIR declaration 顺序或 function-body cache reset 语义。目标 compileall、Ruff、BasedPyright
  `0 errors / 0 warnings`，全 codegen structure `61 passed / 108 subtests`；LLVMCodeGen 其余 primitive type/session 与 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-010 list concat clone closure

- 将 `_emit_list_concat` 的左右 list clone 重复逻辑抽为 `_emit_list_concat_side`；主入口由 112 行降至 26 行，协作者 54 行。
- callable storage ABI、tuple/list/dict 嵌套 metadata、左后右 clone 顺序与目标 metadata binding 保持不变。目标 compileall、Ruff、BasedPyright
  `0 errors / 0 warnings`，codegen value/structure 回归 `77 passed / 124 subtests`。

### 2026-10-01 PRE-010 list slice assignment ownership closure

- `_emit_list_set_slice` 的 replaced-value destructor 与 replacement retain/clone preparation 已抽为两个窄协作者，主入口由 120 行降至 49 行；
  保持 start/stop/step flag、destructor-before-write、replacement clone/free 顺序，以及 nested callable/container metadata 投影。
- 目标模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；codegen value/structure 回归 `77 passed / 124 subtests`。PRE-002 全仓类型债务、
  composition-root 完整迁移与 PRE-013 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-01 PRE-002 HIR type-resolution overload closure

- `TypeResolutionSupportMixin._resolve_type` 已与共享 semantic host 的 `HirType | None` overload contract 对齐，保留 `None` 透传与既有递归解析顺序；
  关闭 `TypeCheckSupportMixin` 的 incompatible override 诊断，不改变类型解析行为。
- 目标 BasedPyright、Ruff、compileall 通过；HIR structure/semantic host 回归 `19 passed / 49 subtests`。当前 `typeflow/` 与 `tools/` 已分别为
  BasedPyright `0 errors`，`cyc/` 剩余诊断主要集中在未闭合的 mixin/open-host contract 与生成源排除边界。

### 2026-10-01 PRE-002 HIR/name-resolution and global-codegen contract cleanup

- NameResolver 的 `_current_function` 已改为显式 property contract，body resolver 不再用局部属性注解遮蔽 property；class initializer 的 `_classes`
  capability 与三个 scope cast 边界已收窄，保持 scope lookup、nonlocal binding 与 variant alias 解析顺序。
- `GlobalCodegenMixin` 的 module-state cache contract 已显式标注 standalone fragment 生命周期边界，组合根仍由 `CodegenModuleState` property 提供。
- 目标 BasedPyright、Ruff、compileall 通过；HIR semantic/host/core structure `19 passed / 49 subtests`。这是静态边界收口，不改变名称绑定、global
  declaration 或 LLVM ABI 行为。

### 2026-10-01 PRE-002 MIR constructor-expression static host closure

- constructor-expression 的九个 list/dict/tuple/set/array/ref/vref metadata/lowering fragments 改为 TYPE_CHECKING-only host base；运行时不把
  `ConstructorExpressionHost` 注入 `MirLowerer.__mro__`，但静态 `.pyi` contract 继续提供窄能力与 override 检查。
- 补齐 vref owned-result/construct host contract 与必要 `@override` 标注；保持 callable-storage metadata、owned vref、cleanup 和 MIR opcode 顺序。
- constructor-expression fragments BasedPyright/Ruff `0/0`，MIR EH + constructor/lowering capability 回归 `152 passed / 20 subtests`，compileall 通过。

### 2026-10-01 PRE-002 small static-type residual batch

- `const_eval` 的 operator table 使用显式 typed casts，CLI `_usage_error` 改为 `NoReturn` 并为 remaining 参数补齐 `list[str]`，关闭常量求值与
  common-options 的静态类型残留；MIR dynamic/vref ABI 分析对 non-optional canonical type 使用显式 narrowing。
- 目标 BasedPyright、Ruff、compileall 通过；const-eval/LLJIT status/constructor metadata/clean-vref 精准回归 `24 passed`。未改变 CLI 错误退出、
  常量求值或 zero-cost ABI 判定行为。

### 2026-10-01 PRE-002 LLJIT status payload typing closure

- `cyc.main_status` 的 LLJIT status、completion、gates、blockers、capabilities 与 linker details 已从裸 `dict`/`object` 收窄为显式 cast 边界，
  保持状态展示字段、`--enforce-complete` 退出码和 producer/linker details 输出顺序。
- BasedPyright、Ruff 及 `test_main_lljit_status.py` `9 passed` 通过；未改变 LLJIT 探测或迁移判断逻辑。

### 2026-10-01 PRE-002 MIR exception host residual contract closure

- exception unwind/finally/catch statement fragments 的跨协作者方法已登记到 `ExceptionUnwindHost`/`ExceptionFinallyHost` 静态 contract，覆盖 body
  context update、raise/nested exception names、finally return branch/loop 与 catch payload fast-path；未引入运行时 host 继承。
- 目标 BasedPyright、Ruff、compileall 通过；MIR EH + exception analysis/unwind/finally dependencies `176 passed / 61 subtests`，保持 zero-cost
  eligibility、payload borrow 和 cleanup 分析顺序。

### 2026-10-01 PRE-002 MIR reflection static host closure

- `cyc/mir/reflection.py` 改为 TYPE_CHECKING-only `ExpressionLoweringContext` host base，静态消费 reflection 所需的 type/class、exception-record 与
  lvalue 能力；运行时 host 仍为空，不进入 `MirLowerer.__mro__`。
- 补齐 expression host `.pyi` 的 protocol/type-id、variant-index、exception-record helper contract，并对三个 host override 加 `@override`；variant
  tag 合并显式断言非空，保持 `isinstance`/`type`/`hasattr` 的 opcode 与顺序。
- 目标 BasedPyright/Ruff/compileall 通过；expression dependency/helper/structure `16 passed / 28 subtests`。全仓类型债务、composition-root 完整迁移及
  PRE-013 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-01 PRE-002 MIR global-variable static host closure

- `cyc/mir/globals.py` 改为 TYPE_CHECKING-only `FunctionLoweringHost` base，并显式声明 global map、initializer rollback stack 与 current block；运行时不把
  host contract 注入 `MirLowerer.__mro__`。
- 补齐 global lowering 所需 destructor/constructor/cleanup capability contract，收窄 optional initializer 与 module-origin key 类型，保留 global
  registration、initializer rollback、destructor 顺序及 zero-cost cleanup landing。
- 目标 BasedPyright/Ruff/compileall 通过；MIR function/expression/EH 回归 `157 passed / 83 subtests`。全仓剩余类型债务、composition-root 完整迁移及
  PRE-013 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-01 收口库存快照（本轮结束）

- 已完成并提交本轮两个静态契约批次：reflection（`cf6e4a8e`）与 global lowering（`4c8ec7d7`）；两批均通过窄 BasedPyright/Ruff/compileall 与相关
  MIR 回归，且未改变运行时 host MRO、zero-cost EH、payload ownership 或 ABI 边界。
- 当前 `typeflow/`、`tools/` BasedPyright 为 `0 errors`（仍有 warnings）；排除生成源后，手写 `cyc/` BasedPyright 尚有 `3,186 errors`，主要集中在
  HIR semantic/builder 与 `MirLowerer`/expression open-host contract，不能宣称全仓类型门禁完成。
- coding-standard 严格审计仍为 `925 modules / 0 findings`；完整 unit/integration、ABI、LLJIT/native PRE-013 长门禁及 TypeInferrer/MirLowerer/
  LLVMCodeGen 完整 composition-root 迁移继续保留为未完成项。

### 2026-10-01 PRE-002 HIR statement-inference host closure

- 新增运行时为空的 `StatementInferenceHost` 静态契约，`StatementInferenceMixin` 按职责消费 return/assignment/flow/variant/protocol 能力；补齐
  `SemanticScopeView.lookup_local` 正式作用域表面，未改变 TypeInferrer 的 state owner 或推断顺序。
- 对 optional resolved type 使用显式 narrowing/cast，并保持 closed-ABI、variant boxing、slice assignment 与 ref lifetime 检查行为。
- 目标 statements/type-inference BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过；HIR structure 精准回归 `37 passed / 88 subtests`。
  手写 `cyc/` 全仓类型快照降至 `3,037 errors`，其余 HIR expression/builder 与 MIR composition-root 债务仍未完成。

### 2026-10-01 PRE-002 HIR expression-form host closure

- 新增运行时为空的 `ExpressionFormInferenceHost` 静态契约，`ExpressionFormInferenceMixin` 按职责消费 ref/cref/vref、subscript、array/tuple/variant
  与 collection expression 能力；保持 TypeInferrer MRO 与 state owner 不变。
- 对 optional resolved types、literal index narrowing、interface target naming 和 sequence protocol lookup 做显式类型收窄；未改变 cref/vref、closed
  interface、variant boxing 或 array bounds 行为。
- 目标 expression-forms/type-inference BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过；HIR structure `37 passed / 105 subtests`。
  手写 `cyc/` 全仓类型库存仍需重新快照，builder/MIR composition-root 与最终 PRE-013 门禁继续未完成。

### 2026-10-01 PRE-002 HIR builder/generated-visitor boundary closure

- `HirBuilder` 在类型检查分支使用运行时空的最小 `_CyVisitorBase`，避免 ANTLR 生成 visitor 的 `None` 返回 stub 与手写 visitor override 冲突；运行时仍
  继承真实 `CyVisitorBase`，不改变 visitor dispatch。
- 新增 `_TextNode`/`_text` 中性 token 文本边界，隔离生成 TerminalNode stub 的不完整 `getText` 表面；未修改任何生成文件。
- builder Ruff/compileall 与 HIR core structure `7 passed / 26 subtests` 通过；排除生成源后该模块剩余 37 条 CST getter 可空/窄类型诊断，记录为后续
  ANTLR boundary contract 批次，不宣称 builder 类型门禁完成。

### 2026-10-01 PRE-002 HIR expression-inference host closure

- 新增运行时为空的 `ExpressionInferenceHost` 静态契约，`ExpressionInferenceMixin` 的 grounding、operator、sequence、literal 与 delegated
  expression 能力改为窄 contract 消费；TypeInferrer 运行时 MRO 与 state owner 不变。
- 目标 BasedPyright `0 errors`、Ruff/compileall 通过；semantic host/expression 精准回归 `14 passed / 55 subtests`。排除生成源后的手写 `cyc/`
  类型库存降至 `2,707 errors`；MirLowerer、builder CST boundary、其余 HIR fragments 与 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-002 HIR builtin-call inference host closure

- 新增运行时为空的 `BuiltinCallInferenceHost` 静态契约，内建名称/属性调用、容器 iterator/view、primitive method 与 alloc/dealloc 协作边界显式化；
  callee 节点和 optional resolved type 使用局部 narrowing，未改变 builtin dispatch、容器 ownership 或诊断顺序。
- 目标 BasedPyright `0 errors`、Ruff/compileall 通过；HIR semantic/iterator/typeflow adapter 回归 `176 passed / 8 subtests`。排除生成源后的
  手写 `cyc/` 类型库存降至 `2,616 errors`；剩余大项仍为 MirLowerer、builder、HIR flow/class/variable fragments 与 PRE-013 长门禁。

### 2026-10-01 PRE-002 HIR match-flow inference host closure

- 新增运行时为空的 `MatchFlowInferenceHost` 静态契约，match case narrowing、flow snapshot/intersection、destructor assignment 与 class/tuple
  pattern 协作边界显式化；optional pattern/subject type 在进入 assignability 检查前收窄。
- 目标 BasedPyright `0 errors`、Ruff/compileall 通过；flow/semantic/typeflow adapter 回归 `181 passed / 24 subtests`。排除生成源后的手写
  `cyc/` 类型库存降至 `2,529 errors`；match 运行时语义、flow convergence 与 TypeInferrer MRO 保持不变。

### 2026-10-01 PRE-002 HIR variable-inference host closure

- 新增运行时为空的 `VariableInferenceHost` 静态契约，变量声明/重定义、protocol/variant storage、type-object alias、callable alias 与 destructor
  receiver 协作边界显式化；initializer/resolved type 在进入 assignability、cref binding 和 callable 检查前收窄。
- 目标 BasedPyright `0 errors`、Ruff/compileall 通过；semantic/call/constructor/typeflow adapter 回归 `188 passed / 50 subtests`。排除生成源后的
  手写 `cyc/` 类型库存降至 `2,446 errors`。

### 2026-10-01 PRE-002 HIR constructor-inference host closure

- 新增运行时为空的 `ConstructorInferenceHost` 静态契约，`new`/placement-new、array construction、constructor overload、keyword unpack 与
  class-constraint specialization 能力显式化；placement target、constructor argument 和 array size 在调用协作者前收窄。
- 目标 BasedPyright `0 errors`、Ruff/compileall 通过；constructor/call/typeflow adapter 回归 `186 passed / 42 subtests`。排除生成源后的手写
  `cyc/` 类型库存降至 `2,376 errors`。

### 2026-10-01 PRE-002 HIR class-inference host closure

- 新增运行时为空的 `ClassInferenceHost` 静态契约，class/protocol normalization、associated-type closure、field collection/conflict 检查与
  interface default validation 能力显式化；class inference sets 改为 property contract，保持递归 guard 和 base linearization 顺序。
- 目标 BasedPyright `0 errors`、Ruff/compileall 通过；protocol/type-check/typeflow adapter 回归 `188 passed / 42 subtests`。排除生成源后的手写
  `cyc/` 类型库存降至 `2,292 errors`。

### 2026-10-01 PRE-003 strict coding-standard residual closure

- 清理 builder 静态 visitor、MirLowerer module-session properties 的公共 Docstring，移除 statement 已由 host contract 覆盖的 pyright ignore；
  standalone global ignore 改为中文边界说明，variant probe 模块名使用显式 backing field，不再动态访问 `__dict__`。
- 全仓手写 strict coding-standard 达到 `934 modules / 0 findings`，Ruff 与 feature ownership policy 通过；相关 HIR/MIR/codegen 回归
  `164 passed / 42 subtests`，目标 BasedPyright `0 errors`。PRE-002 全仓类型与 PRE-013 长门禁仍未完成。
### 2026-10-01 当前全仓静态库存复核

- `cyc/`（排除统一 generated-source manifest）：`2,292 errors / 7,384 warnings`。
- `typeflow/`：`0 errors / 7,772 warnings`；`tools/`：`0 errors / 6,036 warnings`。
- 全仓手写 coding-standard strict：`934 modules / 0 findings`；feature ownership/import-policy：0 findings。
- 这些结果只证明规范与静态边界的当前快照；HIR/MIR 剩余 open-host、三大 composition-root 完整 session/collaborator 迁移，以及 PRE-013
  全量行为/ABI/LLJIT/native 门禁仍未完成。

### 2026-10-01 PRE-002 HIR function-context host closure

- 新增运行时为空的 `FunctionInferenceHost` 静态契约，函数体推断、模板延迟、参数准备、origin-module binding 与返回 ABI 状态恢复改为消费窄能力；
  `FunctionInferenceMixin` 运行时 MRO 与 TypeInferrer state owner 不变。
- 对返回/参数 resolved type 和默认值 assignability 做显式 narrowing，保持协议 storage、闭包捕获、模板分类和 finally 状态恢复顺序。
- 目标 BasedPyright `0 errors`（24 warnings）、Ruff/compileall/feature ownership 通过；semantic scope/HIR 相关回归 `241 passed / 8 subtests`。
  排除生成源后的手写 `cyc/` 类型库存降至 `2,238 errors / 7,267 warnings`；builder CST、MirLowerer/TypeInferrer/LLVMCodeGen 完整 composition-root
  迁移与 PRE-013 长门禁仍未完成。

### 2026-10-01 PRE-002 HIR inference-state traversal typing cleanup

- 将 `_clear_inference_state` 的集合参数从不变的 `list[HirNode]` 收窄边界改为协变的 `Sequence[HirNode]`，统一覆盖 expression/statement/star-arg
  子类列表；递归清理顺序与节点字段清零行为保持不变。
- 目标 BasedPyright `0 errors`、Ruff/compileall 通过；semantic scope/HIR 回归 `241 passed / 8 subtests`。
  HIR semantic package 错误由 332 降至 316，剩余主要集中在 loops/variant/calls 等尚未完成的宿主契约批次。

### 2026-10-01 PRE-002 HIR class-assignment host closure

- 新增运行时为空的 `ClassAssignInferenceHost` 静态契约，class value copy-initialization/assignment 的 overload lookup、assignability、参数补全与
  class registry 依赖改为窄能力消费；不改变 `__assign__` 解析顺序或初始化跳过规则。
- 对参数 type resolution 做显式 narrowing；目标 BasedPyright `0 errors`、Ruff/compileall 通过，semantic scope/HIR 回归 `241 passed / 8 subtests`。
  HIR semantic package 错误由 316 降至 299，剩余 loops/variant/calls/operator 等职责闭包仍待处理。

### 2026-10-01 PRE-002 HIR name-resolution flow contract alignment

- 让名称解析 flow 的五个职责 fragment 在类型检查分支继承既有 `FlowNameResolutionContext` protocol，恢复静态条件、静态类型、scope marker、
  branch ambiguity 与 outer read/write helper 的真实 override 关系；运行时仍使用空 base，不改变 MRO 或解析顺序。
- 目标 name-resolution flow BasedPyright `0 errors`、Ruff/compileall 通过；semantic scope/HIR 回归 `241 passed / 8 subtests`。
  HIR semantic package 错误由 299 降至 266，剩余 loops/variant/calls、name-resolution bindings/exprs 等职责闭包仍待处理。

### 2026-10-01 PRE-002 HIR name-binding/expression contract closure

- 新增运行时为空的 `TopLevelNameBindingHost` 与 `ExpressionNameResolutionHost` 静态契约；顶层 scope、decorator validation、lambda alias 与 local-write
  协作不再依赖开放式 `self`。`HirResolvedImport`/`ImportSemantics` 的 binding mode 统一为 `BindingMode`，消除字符串边界漂移。
- 名称解析实际 scope 由 `NameResolver` 的显式 property/backing state 持有；concrete `HirScope` 到节点只读 scope view 的转换集中在显式 cast 边界。
  删除 expression kw-unpack 的重复遍历，不改变解析结果顺序。
- 目标 BasedPyright `0 errors`、Ruff/compileall 通过；name-resolution flow/body/statement 与 scope integration 回归 `249 passed / 20 subtests`。
  HIR semantic package 错误由 266 降至 235，loops/variant/calls/exceptions/operator 等大职责闭包仍待处理。

### 2026-10-01 PRE-002 HIR flow contract and tuple residual closure

- 将 flow state/if、reachability、loop-break 与 for/try 四个 fragment 的 TYPE_CHECKING base 对齐到 `FlowInferenceContext`，恢复 flow state、
  narrowing、fallthrough 与 cleanup helper 的静态 override 关系；运行时 MRO 仍不承载 contract stub。
- 修正 statement/function host 的 inherited overload/signature、interface signature 的 protocol state、tuple helper 的 type-checking host，并保留
  `FlowInferenceContext` 的不可执行 contract 默认值不参与真实 TypeInferrer 初始化。
- 目标 BasedPyright `0 errors`、Ruff/compileall、coding-standard 与 feature ownership 通过；flow/name-resolution/scope 回归 `268 passed / 51
  subtests`。HIR semantic package 错误由 235 降至 196，loops/variant/calls/exceptions/operator 等主要职责闭包仍未完成。

### 2026-10-01 PRE-002 HIR reference/generic/scope residual closure

- 补齐 `CrefTypeSupportHost` 的 cref、readonly、tuple-lvalue、slice 与 exception-field 协作 contract；对 cref inner type 做显式 narrowing，保持
  lvalue、readonly 和 exception payload 规则。
- 泛型 class scope rebuild 使用明确的 concrete `HirScope` owner 和只读 scope-view 边界；statement scope/tuple/host 残余签名与 property contract
  对齐，未改变 generic metadata、overload registration 或名称解析顺序。
- 目标 BasedPyright `0 errors`、Ruff/compileall 通过；semantic/name-resolution 回归 `251 passed / 26 subtests`。HIR semantic package 错误由
  196 降至 183，loops/variant/calls/exceptions/operator 五个大职责闭包仍未完成。

### 2026-10-01 PRE-002 HIR operator overload host closure

- 新增运行时为空的 `OperatorInferenceHost` 静态契约，operator receiver、callable parameters、class-constraint monomorphization、argument
  coercion 与 resolved expression 协作边界显式化；不改变 operator method lookup、closed-class specialization 或比较结果检查。
- 对右操作数 resolved type 和 receiver type 做显式 narrowing；保持 overload candidate 顺序、错误类型和 operator metadata 写入顺序。
- 目标 BasedPyright `0 errors`、Ruff/compileall/feature ownership 通过；operator integration 与 call/generic structure 回归 `25 passed / 79
  subtests`。HIR semantic package 错误由 183 降至 159，loops/variant/calls/exceptions 仍待处理。

### 2026-10-01 PRE-002 HIR variant storage/method host closure

- 新增运行时为空的 `VariantTypeSupportHost` 静态契约，显式声明 variant storage coercion、cref/type-object binding、call argument completion 与
  method lookup 协作；不改变 variant member 顺序、静态方法筛选或 overload resolution。
- 对 variant value、selected member、array size 和 inferred type 做显式 narrowing；保留原有错误边界，并修复非 name/attr callee 的安全退出。
- 目标 BasedPyright `0 errors`、Ruff/compileall/feature ownership 通过；scope semantic 回归 `239 passed`。HIR semantic package 错误由 154
  降至 117，loops/calls/exceptions 及最终 composition-root/ABI/LLJIT/native 验证仍待处理。

### 2026-10-01 PRE-002 HIR exception raise host closure

- 新增运行时为空的 `ExceptionInferenceHost` 静态契约，明确异常 raise 对 function context、constructor resolution、class registry 与 deleted-ref
  标记的依赖；不改变 built-in/user exception 判定、destructor gate 或 exception metadata。
- 对 built-in exception message 的 resolved type 做显式 narrowing，保持原诊断边界；目标 BasedPyright `0 errors`、Ruff/compileall 通过，异常
  integration/feature 回归 `294 passed / 35 subtests`。HIR semantic package 错误由 117 降至 93，loops/calls 与最终 composition-root/ABI/
  LLJIT/native 验证仍待处理。

### 2026-10-01 PRE-002 HIR call resolution host closure

- 新增运行时为空的 `CallInferenceHost` 静态契约，收窄 call overload、runtime keyword unpack、argument coercion、protocol/variant boxing 与
  destructor boundary 协作；同步统一 generic call 的 inference-state sequence contract，不改变 overload candidate 顺序或参数补全顺序。
- 对 scope overload view、callee kind 和 argument resolved type 做显式边界收窄；目标 BasedPyright `0 errors`、Ruff/compileall/feature ownership
  通过，call/operator structure 回归 `25 passed / 79 subtests`。HIR semantic package 错误由 93 降至 70，loops 及最终 composition-root/ABI/
  LLJIT/native 验证仍待处理。

### 2026-10-01 PRE-002 HIR loop inference host closure

- 新增运行时为空的 `LoopInferenceHost` 静态契约，明确 for-loop 对 iterator/sequence protocol、target assignment、statement inference 与 cref
  coercion 的依赖；不改变 iterable family 分派、target arity 或 loop dispatch metadata。
- 对 enumerate call shape、iterable resolved type、protocol method tuple 与 diagnostic display 做显式 narrowing；目标 BasedPyright semantic
  package `0 errors`、Ruff/compileall/coding-standard strict/feature ownership 通过，loop/scope 回归 `245 passed`。HIR semantic package 错误由
  70 降至 0，最终 composition-root/ABI/LLJIT/native 验证仍待处理。

### 2026-10-01 PRE-002 HIR host contract signature harmonization

- 统一 variant/call/loop/protocol 共享的 `HirClass` method-lookup、constructor union 与 overload-view 类型签名，消除 composition root 多重继承下
  的静态 override 冲突；仅调整 `.pyi` contract，不改变运行时 MRO 或行为。
- semantic package BasedPyright `0 errors`，Ruff/compileall/feature ownership 维持通过。

### 2026-10-01 PRE-002 HIR type-alias scope-view closure

- 对 type-alias fallback 生成的 name-ref、subscript 与 var-decl 统一使用显式 `SemanticScopeView` 边界；type-argument scope 回读通过受控
  `object` cast 转回 concrete `HirScope`，不改变 alias lookup、fallback 顺序或 scope owner。
- 目标 BasedPyright `0 errors`、Ruff/compileall 与 name-resolution/scope 回归 `267 passed / 53 subtests` 通过；HIR semantic package 错误由
  159 降至 154，loops/variant/calls/exceptions 及最终 composition-root/ABI/LLJIT/native 验证仍待处理。

### 2026-10-01 PRE-013 semantic HIR closure snapshot

- HIR semantic analysis 147 modules：BasedPyright `0 errors / 318 warnings`；全仓 coding-standard strict `944 modules / 0 findings`；feature ownership
  audit 通过。
- 本轮已完成 operator、type-alias、variant、exception、call、loop host 解耦；相关 integration/structure 回归均已记录并通过。
- 仍未完成的范围明确保留：HIR builders `268 errors`、MIR `1,568 errors`、ANTLR grammar `1,037 errors`、grounding `43 errors`、少量 profiler/
  tools/codegen；TypeFlow 与 tools 当前 `0 errors` 但分别有 `7,772`/`6,036` warnings。最终全量 compiler、MIR EH、ABI、LLJIT/native gate 尚未执行。

### 2026-10-01 PRE-002 HIR builder core contract closure

- 修正 `builder.py` 的 CST helper、top-level dispatch、parameter/generic/class member cast 边界；新增运行时为空的 `BuilderVisitorHost`，并让
  constructor/reference/type fragments 共享静态 visitor/type/arglist contract。
- 保持 ANTLR 访问顺序、默认参数、泛型参数、constructor/variant/reference 节点形状；目标 builder core 四模块 BasedPyright `0 errors`，
  Ruff/compileall/coding-standard strict 通过，HIR 全包错误由 268 降至 205，全仓错误由 2,979 降至 2,916。
- `builder_expressions.py` 与 `builder_statements.py` 仍是下一批大块；生成 grammar/grounding 与 MIR 范围不在本批次内。

### 2026-10-01 PRE-002 HIR exception-effect boundary typing closure

- `exception_effect_analysis.py` 的 resolver protocol 补齐显式抽象体，body/argument/optional-expression 遍历统一改为只读协变
  `Sequence`/`Mapping` 边界，消除 HIR statement 与 keyword-unpack 列表的不变容器诊断；不改变 effect 合并顺序、catch-all 判定或
  zero-cost EH 语义。
- 目标文件 BasedPyright `0 errors / 3 warnings`、Ruff/compileall 通过，异常 effect 精准回归 `18 passed`；HIR 全包由 `205` 降至
  `191 errors`，全仓 `cyc/` 由 `2,916` 降至 `2,903 errors`。builder expression/statement、MIR、生成 grammar 与最终 ABI/LLJIT/native
  长门禁仍登记为未完成。

### 2026-10-01 PRE-013 latest inventory snapshot

- 最新 coding-standard strict 为 `945 modules / 0 findings`，feature ownership/import-policy audit 通过；本次未修改生成源或 `lljit/`。
- 当前 HIR 为 `191 errors / 623 warnings`，手写 `cyc/` 全包为 `2,903 errors / 11,130 warnings`。剩余主要集中在
  `builder_expressions.py`、`builder_statements.py`、MIR 与生成边界；这些项目仍列为后续职责批次，未宣称完成。

### 2026-10-01 PRE-002 HIR statement-builder contract closure

- `StatementBuilderMixin` 通过 TYPE_CHECKING-only `BuilderVisitorHost` 明确 visitor、expression/type/arglist、名称和赋值 fragment 能力；新增
  required-context、expression narrowing 与 parser text 边界，集中处理 ANTLR 可空/多项 accessor，不改变 statement 合并、异常、循环或
  match 构造顺序。
- 目标文件 BasedPyright `0 errors / 20 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，HIR core 结构回归 `9 passed /
  31 subtests`；HIR 全包由 `191` 降至 `123 errors`，手写 `cyc/` 全包由 `2,903` 降至 `2,835 errors`。expression builder、MIR、生成边界和
  最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-01 PRE-002 HIR expression-builder contract closure

- `ExpressionBuilderMixin` 的 operator folding、literal/container、lambda、argument、slice 与 assignment fragment 统一使用窄 visitor/
  parser-context/text contract；ANTLR 单项/多项 accessor 通过只读 `_many` 边界规范化，保留算术/比较折叠顺序、call argument ownership 和
  lambda 注册行为。
- 目标文件 BasedPyright `0 errors / 23 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；HIR semantic package 达到
  `0 errors / 448 warnings`，HIR core 结构回归 `9 passed / 31 subtests`，相关 overload integration 定向回归通过。手写 `cyc/` 全包当前
  `2,712 errors / 10,955 warnings`；MIR、生成边界与最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-01 PRE-002 MIR assignment-target storage contract closure

- `AssignmentTargetStorageMixin` 改为 TYPE_CHECKING-only `AssignmentLoweringHost` base，并补齐 target-type、subscript store 与 dict-set 的宿主
  contract；运行时不改变 lowerer MRO，保留 destructor/cleanup、callable-storage metadata、sequence protocol 与 DICT_SET 顺序。
- 目标文件 BasedPyright `0 errors / 11 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；assignment/expression dependency
  回归 `12 passed / 10 subtests`，MIR 全包由 `1,569` 降至 `1,560 errors`。其余 MIR feature、生成边界及最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-01 PRE-002 MIR ternary/subscript expression host closure

- `ExpressionTernaryAndSubscriptLoweringMixin` 通过 TYPE_CHECKING-only `ExpressionLoweringContext` 明确 current function/block、expression
  lowering、narrowing、slice/tuple subscript 与 sequence getitem 能力；运行时不改变 `MirLowerer` MRO、临时变量/branch/cleanup 顺序或 ABI。
- 目标文件 BasedPyright `0 errors / 2 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；assignment/expression dependency
  与 MIR EH 回归 `155 passed / 10 subtests`，MIR 全包由 `1,560` 降至 `1,539 errors`。其余 MIR、生成边界及最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-01 PRE-002 MIR callable-child projection host closure

- `ExpressionCallableChildProjectionMixin` 改为静态 `ExpressionHelperHost` contract base，统一 list/dict/set/array/tuple/variant child ABI
  projection 与 metadata fallback；移除错误的跨 host `self` 注解，运行时不改变 callable-storage ownership 或递归 metadata 优先级。
- 目标文件 BasedPyright `0 errors / 2 warnings`，Ruff/compileall/coding-standard/feature ownership 通过；MIR assignment/EH 窄回归
  `148 passed`。MIR 全包由 `1,539` 降至 `1,503 errors`。callable-storage 全套仍有一个已由基线复现的 codegen property-setter 失败，已登记为
  独立遗留问题；其余 MIR、生成边界和最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-01 PRE-002 MIR tuple-index loop host closure

- 为 `TupleIndexLoopLoweringMixin` 建立 `_TupleIndexLoopHost`，显式声明 loop stack/binding/scope、tuple callable projection、variant coercion 与
  lvalue 能力；enumerate source 显式收窄为 `HirCall`，目标类型在缺失 metadata 时回退到 tuple element type，保持静态展开和 target store 顺序。
- 目标文件 BasedPyright `0 errors / 41 warnings`，Ruff/compileall/coding-standard/feature ownership 通过，tuple integration `59 passed`；MIR
  全包由 `1,503` 降至 `1,474 errors`。其余 iterator/loop feature、生成边界和最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-01 PRE-002 MIR expression lowering host closure

- `expression_unary_attributes.py`、`expression_binary_operators.py` 与 `expression_dispatch_values.py` 统一通过 TYPE_CHECKING-only
  `ExpressionLoweringContext` 消费 expression lowering、callable-storage、exception-field 与 type-object capability；运行时保持空 base，
  不改变 `MirLowerer` MRO、临时值顺序、cleanup、zero-cost EH 或 ABI。
- `expression_host.pyi` 补齐 active exception binding type contract，并移除跨 host 的显式 `self` 注解；目标文件 BasedPyright `0 errors`，
  Ruff/compileall/coding-standard/feature ownership 通过，表达式/EH 窄回归 `157 passed / 10 subtests`，exception integration `282 passed /
  35 subtests`。MIR 全包由 `1,474` 降至 `1,335 errors`，剩余 MIR feature、composition-root 完整迁移、生成边界与最终 ABI/LLJIT/native
  长门禁仍未完成。

### 2026-10-01 PRE-002 MIR call-expression host closure

- `CallExpressionLoweringMixin` 通过 `ExpressionLoweringContext` 的静态 call contract 收敛 constructor、builtin、grounded call、callable
  storage 与 zero-cost unwind capability；仅在 `unpack_temporaries` 边界增加 `HirVarDecl` 显式 narrowing，不改变 call/constructor 参数补全、
  ownership、cleanup、EH 或 ABI 顺序。
- `expression_host.pyi` 补齐 call-specific capability；目标文件 BasedPyright `0 errors`，Ruff/compileall/coding-standard/feature ownership
  通过，call/constructor/EH 窄回归 `164 passed / 30 subtests`，exception integration `282 passed / 35 subtests`。MIR 全包由 `1,335` 降至
  `1,279 errors`，剩余 MIR、composition-root、生成边界和最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-002 MIR list-membership CFG contract closure

- `ListMembershipLoweringMixin` 增加窄 lowering host contract，并将 membership scan 的 CFG 容器从 `dict[str, object]` 收窄为 typed blocks；不改变
  list index scan、短路分支、结果存储、cleanup、zero-cost EH 或 ABI。
- 目标文件 BasedPyright `0 errors`，Ruff/compileall/coding-standard/feature ownership 通过，expression/EH 回归 `150 passed / 10 subtests`，
  exception integration `282 passed / 35 subtests`。MIR 全包由 `1,227` 降至 `1,187 errors`，其余 loop/iterator、composition-root、生成边界与
  最终 ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-002 MIR hash-backed loop host closure

- `HashLoopLoweringMixin` 按 index-loop 模式补齐 dict/set hash-slot loop host contract，明确 target binding、set callable metadata、occupied-slot
  CFG 与 cleanup 协作；enumerate source 做显式 `HirCall` narrowing，不改变 dict/set iteration 顺序、ownership、zero-cost EH 或 ABI。
- 目标文件 BasedPyright `0 errors`，Ruff/compileall/coding-standard/feature ownership 通过，iterator/EH 回归 `205 passed`，exception integration
  `282 passed / 35 subtests`。MIR 全包由 `1,187` 降至 `1,164 errors`，其余 iterator/loop、composition-root、生成边界与最终 ABI/LLJIT/native
  长门禁仍未完成。

### 2026-10-02 PRE-002 MIR dict-view iterator host closure

- `DictViewIteratorLoweringMixin` 按 index-loop 模式补齐窄循环/metadata host contract，明确 target binding、dict-view value projection、loop CFG、
  callable storage 与 cleanup 协作；运行时保持空 base，不改变 iterator dispatch、target store、ownership、zero-cost EH 或 ABI。
- 对 iterator metadata 的 key/value、enumerate call source 与 iterator type name 增加显式 narrowing；目标文件 BasedPyright `0 errors`，
  Ruff/compileall/coding-standard/feature ownership 通过，iterator/EH 回归 `212 passed / 10 subtests`，exception integration `282 passed /
  35 subtests`。MIR 全包由 `1,279` 降至 `1,227 errors`，其余 iterator/loop、composition-root、生成边界与最终 ABI/LLJIT/native 长门禁
 仍未完成。

### 2026-10-02 PRE-002 MIR type-helper host contract closure

- `type_helpers.py` 通过 TYPE_CHECKING-only `_TypeHelperHost` 明确类型归一化、协议/类接口判定、iterator metadata、variant index 与 primitive
  grounding 能力；字段规范化使用显式 cast 保留原位 mutation 语义，不改变 runtime MRO、ownership 或 ABI。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard 通过；type identity/ref/variant 与 attribute/EH 窄回归 `170 passed`，exception
  integration `282 passed / 35 subtests`；MIR 全包由 `825` 降至 `788 errors / 2,886 warnings`。剩余 MIR、composition-root、生成边界与最终
  ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-013 final inventory snapshot before review handoff

- 本轮 type-helper 批次提交为 `6604d412`；工作树干净。最新 BasedPyright 快照：`cyc/` 703 modules、`1,931 errors / 9,242 warnings`；扩展到
  `cyc + typeflow + tools` 共 1,017 modules，仍为 `1,931 errors / 23,050 warnings`，说明 typeflow/tools 未新增 error，但 warning debt 仍待后续
  规范批次处理。
- 已完成并有独立提交的高收益静态 host contract 批次、相关 EH/ownership 回归和审查记录；仍未完成的高风险项目：MIR 其余 788 errors、
  TypeInferrer/MirLowerer/LLVMCodeGen 完整 composition-root 解耦、长函数拆分、动态访问边界治理，以及最终全量 compileall/Ruff/ABI/LLJIT/native
  门禁。生成 grammar、registry 与 `lljit/` 继续保持未修改。

### 2026-10-02 PRE-002 MIR lifetime host contract closure

- `lifetimes.py` 通过 TYPE_CHECKING-only `LifetimeLoweringHost` 明确 `new`/`del`、array constructor cleanup、constructor invocation、zero-cost
  unwind 与 storage/ABI capability；运行时不改变 lowerer MRO、对象/数组 ownership、cleanup 顺序或异常 payload。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；heap lifecycle new/placement/del 回归 `93 passed`，
  MIR EH + exception integration `425 passed / 35 subtests`；MIR 全包由 `788` 降至 `750 errors / 2,836 warnings`。剩余 MIR、composition-root、
  生成边界与最终 ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR exception-state/clean-vref host closure

- `exception_state_ops.py` 与 `exception_context.py` 通过静态 exception-state/clean-vref host contract 收敛 slot load/store、payload、zero-cost
  invoke 与 ABI strategy；`exception_lowering_host.pyi`、`exception_state_ops_host.pyi` 同步修正 Protocol、overload、TypeGuard 与参数契约，
  不改变 legacy compatibility boundary、zero-cost EH 或 payload ownership。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；clean-vref/exception ABI 窄回归 `74 passed`，MIR EH +
  exception integration `445 passed / 35 subtests`；MIR 全包由 `750` 降至 `681 errors / 2,798 warnings`。剩余 MIR、composition-root、生成边界与
  最终 ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR control-flow host contract closure

- `control_flow.py` 与 `match_control_flow_host.pyi` 收敛 if/while、静态条件、`isinstance` variant narrowing、break/continue cleanup 与 match
  binding capability；统一 host 属性和 loop cleanup 类型，保持 CFG、narrowing、finally/catch 生命周期与 ownership 语义。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；heap lifecycle control-flow 回归 `43 passed`，MIR EH +
  exception integration `425 passed / 35 subtests`；MIR 全包由 `681` 降至 `646 errors / 2,757 warnings`。vref 中一个 associated-type class-interface
  用例仍复现既有 HIR TypeInferrer 基线失败，未由本批 MIR 修改引入，已保留记录。

### 2026-10-02 PRE-002 MIR class-match pattern host contract closure

- `match_pattern_class_conditions.py` 与 `match_pattern_contract.py` 将 class-pattern 条件、variant member selection、vref runtime type-check、class-base
  address adjustment 与 field/subpattern dispatch 收敛到静态 `MatchPatternLoweringContext` Protocol；不改变 match CFG、variant tag semantics、vref
  ABI、ownership 或 cleanup。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；match scope integration `132 passed / 109 deselected`，
  MIR EH + exception integration `425 passed / 35 subtests`；MIR 全包由 `646` 降至 `583 errors / 2,730 warnings`。剩余 MIR、composition-root、生成边界
  与最终 ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR callable tracking/result storage contract closure

- `callable_tracking.py` 通过 TYPE_CHECKING-only `_CallableTrackingHost` 明确线性 clean-callable 名称证明、容器/iterator storage 分类与赋值更新能力；
  `expression_result_storage.py` 统一通过 `FunctionLoweringHost` 传播结果 callable-storage ABI、ref-inner ABI 与递归 metadata，保持 ownership、cleanup、
  zero-cost EH 与 native ABI。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；MIR EH + exception integration `425 passed / 35 subtests`。
  callable-storage ABI 回归为 `623 passed / 38 subtests`，另有 4 个既有 `_hir_class_map` property setter 基线失败；MIR 当前快照为 `527 errors / 2,686 warnings`，
  其余 composition-root、特殊长函数、生成边界与最终 ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR attribute-call dispatch host contract closure

- `attribute_call_dispatch.py` 通过 TYPE_CHECKING-only `_AttributeCallDispatchHost` 与 `AttributeCallLoweringContext` Protocol 收敛 module/static/variant/
  vref/primitive/collection/class dispatch 编排；不改变 resolved metadata、call argument ownership、cleanup、zero-cost invoke 或 ABI。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；attribute-call dependency、call-expression structure 与 MIR EH
  回归 `160 passed / 42 subtests`；MIR 当前快照为 `482 errors / 2,636 warnings`。剩余 composition-root、特殊长函数、生成边界与最终 ABI/LLJIT/native
  门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR scalar slot helper host closure

- `scalar_slots.py` 的 primitive slot alloc/load/store helper 统一声明 `FunctionLoweringHost` 静态宿主，并补齐 `_store_var` contract；不改变 MIR
  alloca/load/store 指令形状、primitive 类型、cleanup 或 ABI。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；MIR EH/attribute dependency `150 passed`；MIR 当前快照为
  `462 errors / 2,561 warnings`。剩余 composition-root、特殊长函数、生成边界与最终 ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR expression signature metadata host closure

- `expression_signature_metadata.py` 与 `expression_helper_host.pyi` 将 tuple/list/dict callable ABI signature projection、storage type hint 与 clean
  callable expression 判定纳入 `ExpressionHelperHost` Protocol；保持递归 metadata、callable ABI、ownership 与 native layout。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；callable-storage/MIR EH `341 passed / 3 subtests`，其中 4 个
  既有 `_hir_class_map` property setter 基线失败；MIR 当前快照为 `430 errors / 2,557 warnings`。剩余 composition-root、特殊长函数、生成边界与最终
  ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR lvalue host contract closure

- `expression_host.pyi`/`lvalue_host.pyi` 提升为可组合 Protocol，并为 `lvalues.py` 补齐 slice index/field helper contract；不改变 lvalue 地址选择、
  narrowing、temporary ownership、cleanup、MIR GEP/SLICE ABI 或 native boundary。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；lvalue/EH/attribute/callable 回归 `348 passed / 3 subtests`，
  另有 4 个既有 `_hir_class_map` setter 基线失败；MIR 当前快照为 `425 errors / 2,545 warnings`。剩余 composition-root、特殊长函数、生成边界与最终
  ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR match control-flow host closure

- `match_control_flow.py` 与 `match_control_flow_host.pyi` 补齐 match subject/case condition/body、pattern binding、narrowing 与 literal/tuple/class
  dispatch contract，并收窄 canonical tuple subject；保持 case CFG、guard 顺序、narrowing stack、binding cleanup、variant/vref ABI 与 zero-cost EH。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；match scope + MIR EH `138 passed / 246 deselected`；MIR 当前
  快照为 `408 errors / 2,516 warnings`。剩余 composition-root、特殊长函数、生成边界与最终 ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR contains dispatch host contract closure

- `contains_calls.py` 通过 TYPE_CHECKING-only `_ContainsCallHost` 收敛 list/array/tuple/hash membership dispatch、callable metadata projection 与
  resolved result type；保持 contains opcode、短路/容器语义、ownership、cleanup、zero-cost EH 与 ABI。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；attribute-call/MIR EH `150 passed`；MIR 当前快照为
  `392 errors / 2,488 warnings`。剩余 composition-root、特殊长函数、生成边界与最终 ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR assignment overwrite cleanup contract closure

- `assignment_lowering_contract.py` 将覆盖赋值的 tuple/array/container/callable destructor helpers 纳入 `AssignmentLoweringHost` Protocol，
  `assignment_overwrite_cleanup.py` 的入口显式消费该 contract；保持递归 cleanup、callable metadata、variant/class destructor、zero-cost EH 与 ABI。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；assignment/cleanup/MIR EH `163 passed / 29 subtests`；MIR
  当前快照为 `365 errors / 2,437 warnings`。剩余 composition-root、特殊长函数、生成边界与最终 ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR cleanup host contract closure

- `cleanup_contract.py` 的 TYPE_CHECKING 宿主提升为可组合 `CleanupLoweringContext` Protocol，补齐 class destructor、recursive field cleanup、iterator
  callable metadata 与 cleanup-kind contract；`cleanup_scope_stack.py` 初始化 range context，保持 cleanup 逆序、guard、zero-cost unwind、payload ownership 与 ABI。
- cleanup class/owned/ownership/scope 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；cleanup/MIR EH `158 passed /
  29 subtests`；MIR 当前快照为 `297 errors / 2,422 warnings`。剩余 composition-root、membership/constructor、特殊长函数、生成边界与最终 ABI/LLJIT/native
  门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR membership host contract closure

- `membership.py`、`sequence_membership.py`、`array_membership.py`、`tuple_membership.py` 与 `array_membership_host.pyi` 收敛 container/sequence/array/
  tuple membership dispatch、循环 slot、tuple comparison 与 callable metadata contract；保持 `in/not in` 语义、短路顺序、MIR opcode、ownership、cleanup、
  zero-cost EH 与 ABI。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；membership/attribute/cleanup/MIR EH `158 passed / 18 subtests`；
  MIR 当前快照为 `256 errors / 2,276 warnings`。剩余 composition-root、attribute/constructor、特殊长函数、生成边界与最终 ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR attribute collection/constructor/class-assignment closure

- `attribute_call_collections.py` 补齐 list/set/dict mutation、class owner lookup 与 parameter matching contract；`constructors.py` 统一消费
  `FunctionLoweringHost` 的 constructor/owned-argument/EH 能力；`class_assign.py` 通过 TYPE_CHECKING-only `_ClassAssignHost` 收敛 global cleanup EH 与
  resolved `__assign__` call。保持 method dispatch、ownership、cleanup、zero-cost invoke 与 ABI。
- 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；class-assign/attribute/MIR EH `176 passed`；MIR 当前快照为
  `232 errors / 2,229 warnings`。剩余 composition-root、EH/vref/match 特殊边界、生成边界与最终 ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR vref/match/finally-loop contract closure

- `attribute_call_host.pyi` 补齐 clean-vref invoke、owned-argument 与 string primitive dispatch contract；`match_pattern_contract.py` 补齐
  literal/tuple 条件和 tuple/variant binding contract；`exception_finally_host.pyi` 补齐 finally-loop 分支/叶子分析能力。保持 vref clean ABI、match CFG、
  variant ownership、finally zero-cost EH 与 payload 生命周期。
- 目标文件 BasedPyright `0 errors`、Ruff 通过；attribute/match/MIR EH `152 passed`；MIR 当前快照为 `210 errors / 2,175 warnings`。剩余错误主要集中在
  `lower.py` composition root（142）及少量 assignment/EH/iterator/expression contract；完整 session/collaborator 解耦、特殊长函数、生成边界与最终
  ABI/LLJIT/native 门禁仍列为未完成。

### 2026-10-02 PRE-002 MIR exception host signature closure

- 对齐 `exception_unwind_host.pyi` 与 `exception_lowering_host.pyi` 的继承契约：统一 `_complete_call_args`、exception class matching、payload binding、
  alias/redefine 与 exception-record helper 的参数名称、可选性和默认值；仅修正静态协作边界，不改变 zero-cost EH、payload ownership 或 runtime ABI。
- host contract 目标 BasedPyright `0 errors`；MIR 快照由 `210` 降至 `202 errors / 2,175 warnings`。剩余主要集中在 `lower.py` composition root（142）、
  assignment orchestration、iterator/expression contracts；最终全量 gate 与长函数拆分仍未完成。

### 2026-10-02 PRE-002 MIR assignment/iterator/expression facade closure

- assignment overwrite、iterator state/loop 与 cleanup context 补齐显式 host contract；constructor/expression facade 改为 `ABC` 组合，统一
  attribute-call/expression 的 callable-storage、zero-cost invoke 与参数契约；运行时 MRO、ownership、cleanup、EH 与 ABI 不变。
- 窄验证：`compileall` 通过，目标 Ruff 通过，MIR EH + exception integration `425 passed / 35 subtests`。
- 当前 MIR BasedPyright 快照为 `141 errors / 2,133 warnings`（主要仍在 `lower.py` composition root 的重复 Protocol 签名、属性 facade 与两组同名结构体契约）；这些属于后续静态解耦工作，不作为本批完成证明。

### 2026-10-02 PRE-002 MIR shared-host signature harmonization

- 继续统一 `expression/function/exception/constructor` host 的参数命名与 callable-storage helper 类型边界，MIR composition-root 快照由 `141` 降至 `118 errors`；未改变运行时 MRO、ownership、cleanup、zero-cost EH 或 ABI。
- `compileall`、MIR Ruff 与 MIR EH/exception integration `425 passed / 35 subtests` 通过。剩余 118 条已归并为 property facade、metadata return type、hash/dict-view duplicate protocol 与少量可选类型契约，继续列为 deferred。
- 随后清理 `exception_lowering_host.pyi` 的 iterator host 参数名冲突；全量 MIR 诊断仍为 `118 errors / 2,133 warnings`，且均集中在 `lower.py` 组合根，未引入行为回归。

### 2026-10-02 PRE-002 MIR composition-root state/property closure

- 将 `FunctionLoweringHost` 及 expression/attribute/exception/loop/global fragments 的共享可变状态统一声明为可写 property，`MirLowerer` 的 zero-cost region stack 纳入 `MirFunctionContextState`；同时统一 callable metadata 的 typed contract 与 destructor/ownership 边界。
- 组合根 MIR 静态错误由 `118` 降至 `62`，全部集中在 `lower.py` 的剩余方法签名与少量重复 Protocol；unit/integration `425 passed / 35 subtests`，Ruff/compileall 通过。
- 这批曾出现一次初始化顺序回归，已通过在 `super().__init__` 前安装函数 context 修复并回归验证；未改变 zero-cost EH、payload ownership、cleanup 或 ABI。

### 2026-10-02 PRE-002 MIR shared signature tail

- 批量统一 lower/expression/attribute/constructor/exception/iterator/cleanup host 的私有参数名称与可选类型边界，补齐 dict-view storage、owned-value、destructor、sequence getitem 与 zero-cost region 的静态声明；仅调整静态协作契约，不改变运行时 MRO、cleanup、zero-cost EH、payload ownership 或 ABI。
- `ruff check --fix cyc/mir`、`python -m compileall -q cyc/mir` 通过；`tests/unit/test_mir_eh.py` 与 `tests/integration/test_exception_integration.py` 为 `425 passed / 35 subtests`。MIR BasedPyright 由 `62` 降至 `16 errors / 2,149 warnings`。
- 剩余 16 条集中在重复 `_DictViewMembershipBlocks`/`_HashIteratorSpec`、callable metadata Mapping/TypedDict 边界及两处 module-session 容器类型收窄；本批不宣称完整静态门禁、长函数拆分或 ABI/LLJIT/native 完成，后续统一处理。

### 2026-10-02 PRE-002 MIR shared contract extraction

- 新增 `hash_iterator_contract.py` 与 `dict_view_membership_contract.py`，由实现 fragment 与 `FunctionLoweringHost` 共同消费唯一的 `HashIteratorSpec`/`DictViewMembershipBlocks`；同时统一 callable metadata Mapping 边界，并将 module global-init stack 的 optional type 写回 session owner。
- MIR BasedPyright 达到 `0 errors / 2,149 warnings`；Ruff、compileall 与 MIR EH/exception integration `425 passed / 35 subtests` 通过。运行时 MRO、loop CFG、membership short-circuit、cleanup、zero-cost EH、payload ownership 与 ABI 未改变。
- 全仓 strict、TypeInferrer/LLVMCodeGen composition-root、长函数拆分以及最终 ABI/LLJIT/native gate 仍未完成，继续作为后续待办。

### 2026-10-02 PRE-002 TypeFlow/tools residual type boundary

- TypeFlow 当前 `basedpyright typeflow` 快照为 `0 errors / 7,772 warnings`；tools 两处工具层抽象实例化错误已通过显式 `type[_ModuleLowerer]` 工厂修复，目标文件 BasedPyright `0 errors`、Ruff 通过。
- `tests/unit/test_compiler_runtime_optimization_gate.py` 在当前窄验证窗口内未返回结果，未计入通过项；后续需单独完成该 gate 及全量工具测试。全仓 warnings、composition-root session、长函数和 PRE-013 仍未完成。

### 2026-10-02 PRE-002 compiler/codegen cache contract closure

- `compiler.py` 的 `MirLowerer`/`LLVMCodeGen` 组合根实例化改为显式类型工厂；`_CompilerProfiler.stage()` 补齐 Protocol 返回契约。
- `GlobalCodegenMixin._global_var_cache` 改为由 composition root 实现的 property contract；function body 初始化点、profiler Mapping/阶段摘要边界和 profile JSON writer 已收窄。
- 目标文件 Ruff、compileall、BasedPyright `0 errors`；compiler/codegen 结构回归 `13 passed / 7 subtests`。未改变运行时 MRO、IR 生成、ownership、EH 或 ABI。
- 明确 deferred：`profile_snapshots.py` 的动态 HIR/MIR 兼容读取、ANTLR/外部 lljit 边界、`TypeInferrer`/`MirLowerer`/`LLVMCodeGen` 完整 session 迁移、长函数拆分及最终 ABI/LLJIT/native gate；这些不计入本批完成。

### 2026-10-02 PRE-013 收口快照

- `basedpyright cyc` 当前为 `705 files / 1,073 errors`；错误全部来自已登记生成的 `cyc/grammar/antlr/` 与 `cyc/grounding/primitive_types.py`，手写 `cyc/` 残余为 0。`typeflow/`、`tools/` 均为 `0 errors`；warnings 仍有库存，不宣称全仓 0/0。
- 依赖/ownership 快照为 `583 modules / 2,212 edges / 0 SCC / 0 forbidden stage edges` 与 `0 ownership findings`。MIR EH + exception integration `425 passed / 35 subtests`。
- `tests/unit/test_codegen_eh.py` 已完整通过 `854 passed / 50 subtests`；callable-storage ABI gate `4 passed / 2 subtests`，destructor-policy gate 已恢复全绿，runtime-optimization gate 的相关组合回归通过。
- 本轮修复了职责拆分后仍读取旧 facade/stub 的 gate 探针：补入 lifetime array allocation、expression/codegen projection owner，并让 destructor probe 聚合 loop/match helper；未放宽 ABI 或 EH 判定。
- 明确未完成：三个 composition root 的完整 session/collaborator 解耦、特殊长函数与大模块实际拆分，以及最终 compiler/ABI/LLJIT/native 全量验证。生成代码、registry、`lljit/` 子模块仍不计入人工重构债务。

### 2026-10-02 PRE-013 audit-source and lvalue-contract follow-up

- LLJIT producer IR provider 审计已改为扫描拆分后的 provider/builder Protocol 文件，88 个 provider 方法与迁移 target/group 全部对齐；专项审计全绿，提交 `f7cbb645`。
- exception payload guard 审计已聚合 borrow/alias/record 的拆分实现源码，`--list-residuals` 返回 0，专项测试 `47 passed`，提交 `48a090c7`。
- lvalue 结构测试已对齐当前组合式 host 契约：runtime host 保持空类且不进入 lowering mixin MRO；专项测试 `4 passed`，提交 `888f242c`。
- unit 主回归曾在 `1,077 passed` 后暴露上述 lvalue 结构断言过时问题，修复后需继续完成全量 unit 重跑；最终 compiler/ABI/LLJIT/native 长门禁仍未完成。

### 2026-10-02 PRE-010 TypeFlow summary snapshot assembly closure

- `typeflow/engine_summary_solver.py::_solve_function_summary` 的下一轮 summary 快照组装已提取为 `_build_next_summary`，主求解入口由约 145 行降至 93 行；写入、删除、return-field 与 effect 合并顺序保持不变。
- 该批次未复制状态、未增加宽 host，仍由 `_SummaryWriteState`/`_SummaryDeleteState` 作为显式 collaborator 边界；TypeFlow `2,129 passed / 383 subtests`，Ruff、compileall 通过。
- PRE-010 仍有 TypeFlow summary parameter/next-summary 余项、tools 长方法、三大 composition root 完整迁移和 PRE-013 最终全量门禁，继续列为未完成。

### 2026-10-02 PRE-010 TypeFlow summary write-join closure

- `_join_summary_writes` 已按 direct global/parameter writes 与 nested index/field/contained writes 提取为两个显式状态协作者，入口由 156 行降至 72 行；未改变 definite/maybe join 顺序或 summary 数据布局。
- TypeFlow `2,129 passed / 383 subtests`、Ruff、compileall 通过；提交 `901ee497`。剩余 summary solver 的其它职责、tools 长方法、三大 composition root 完整迁移及 PRE-013 最终全量门禁仍未完成。

### 2026-10-02 PRE-013 verification refresh

- `tests/unit`（排除已单独验证的 `test_codegen_eh.py`）完整通过：`3,703 passed / 2,081 subtests`，仅 1 个既有 pytest collection warning；加上 codegen EH 已有 `854 passed / 50 subtests`。
- `compileall -q cyc typeflow tools`、全范围 Ruff、coding-standard（当前手写 compiler scope `583 modules / 0 findings`）、compiler dependency（`583 modules / 2,212 edges / 0 SCC / 0 forbidden stage edges`）与 feature ownership（0 findings）通过。
- 当前仍未宣称 PRE-013 完成：完整 integration 分组、BasedPyright 全仓 warning/error 清零、ABI/LLJIT/native 长门禁及三大 composition root/大模块实际解耦仍需后续批次。
- 正确 `cylang` PATH 下 integration 全集结果为 `1,718 passed / 213 subtests`、20 个既有失败；失败集中在 vref associated-type/class-interface、const-eval 与 scope overloader 语义基线，未涉及本轮 TypeFlow summary 修改。未将该全集标记为全绿。

### 2026-10-02 PRE-005 constrained class-interface vref closure

- `HirVrefExpr` 现在接受带 explicit associated-type bindings 的 `HirConstrainedProtocolType` class-interface target，继续复用 class-interface runtime surface、hard requirement 与 associated-type completeness 校验；不改变 vref ABI、vtable key 或 ownership。
- reflection + vref integration `303 passed / 4 subtests`；提交 `e42376b9`。scope-overloader 中过时的 `_const_value` 测试断言改为公开 `const_value` 字段后专项 `112 passed`，提交 `81512d89`。
- 剩余 scope-semantics 的 unreachable outer-write 用例仍在 MIR dict-view resolved-type 边界失败，已保留为独立风险，不与本批 vref 修复混淆。

### 2026-10-02 PRE-004 MIR cleanup ownership closure

- `MirFunctionContextState` 现在同时拥有当前函数的 cleanup entries；`MirLowerer` 与
  `ExceptionLoweringStateMixin` 通过 property + setter 共享同一列表，独立 EH probe 在
  MRO 初始化时建立最小 context，避免 cleanup 状态在 composition root 与异常 mixin 间重复拥有。
- 相关 host Protocol 与 `CleanupLoweringContext` 已同步为 property contract；coding-standard
  `947 modules / 0 findings`，目标 BasedPyright `0 errors`，MIR/EH/capability/scope 回归
  `385 passed`。
- 该批次只收敛 cleanup state owner，不代表 `MirLowerer` 完整 session/collaborator 迁移完成。

### 2026-10-02 PRE-002 handwritten static-error boundary refresh

- `basedpyright cyc typeflow tools --outputjson` 当前 `1,073 errors / 22,225 warnings`；错误全部落在
  `cyc/grammar`（1,032）与 `cyc/grounding`（41）的已登记生成/来源边界，手写 `typeflow/`、`tools/`
  与其余 `cyc/` 目录没有 error。
- 这只证明手写代码的 error-level 类型边界已收口，不把 warning 库存或三大 composition-root 的完整
  session/collaborator 迁移误报为完成；生成边界仍按既定规则排除，warning 清理继续作为后续低风险批次。

### 2026-10-02 PRE-002 low-risk warning cleanup

- 移除 5 个无效 pyright ignore、修正 profiler `contextmanager` 的 `Generator` 返回类型，并将
  primitive symbol 读取改为从公开 `support_runtime_policy` 导入；未修改生成 registry。
- 针对性 codegen/vref/profiler/primitive gate 回归 `240 passed / 49 subtests`；compileall、Ruff（排除已登记生成文件）
  与 coding-standard `947 modules / 0 findings` 通过。BasedPyright warning `22,225 -> 22,215`，error 仍为生成/来源边界 `1,073`。

### 2026-10-02 PRE-002 explicit diagnostic-string cleanup

- 对 build backend、linker capability、module-load 与 builtin-call 的安全字符串拼接点改为显式 `+`，保持错误消息文本
  与异常类型不变；build backend 回归 `24 passed`，compileall/Ruff/目标 BasedPyright 通过。
- 全量 BasedPyright warning 从 `22,215` 降至 `22,209`；`1,073` 个 error 仍全部位于已登记生成/来源边界。

### 2026-10-02 PRE-002 HIR builtin-call override closure

- `builtin_calls.py` 的 14 个真实 `BuiltinCallInferenceHost` 覆盖点补齐 `@override`；同时收窄 primitive
  argument name 列表、移除不可能的 `None` 分支并显式化 iterator 诊断字符串。
- 目标模块 BasedPyright `0 errors / 0 warnings`；iterator/container 相关回归 `195 passed`；全量 warning
  `22,209 -> 22,190`，提交 `bd29e33e`。

### 2026-10-02 PRE-002 HIR class-inference override closure

- `classes.py` 的 18 个真实 `ClassInferenceHost` 覆盖点补齐 `@override`，不改变 class field、protocol
  validation 或 associated-type 推导顺序。
- 结构/scope/class-assign 回归 `277 passed / 35 subtests`；全量 BasedPyright warning `22,190 -> 22,172`，
  error-level 仍仅来自生成/来源边界；提交 `ef5fca54`。

### 2026-10-02 PRE-002 HIR expression/call override closure

- `expressions.py` 的 9 个 expression host override 与 `calls.py` 的 5 个 call host override 补齐 `@override`；目标模块
  BasedPyright 均为 `0 errors / 0 warnings`。
- semantic/scope 精准回归 `243 passed / 13 subtests`；全量 warning `22,172 -> 22,158`，提交 `4357ccd6`。

### 2026-10-02 PRE-002 MIR control-flow override closure

- `control_flow.py` 的 17 个真实 `MatchControlFlowHost` 覆盖点补齐 `@override`，保持 if/while、narrowing、break/continue、
  cleanup 与 zero-cost EH 编排不变。
- 控制流/scope/match/MIR EH 回归 `496 passed`；全量 warning `22,158 -> 22,141`，提交 `5d224b0b`。

### 2026-10-02 PRE-002 MIR assignment-target override closure

- `assignment_target_storage.py` 的 11 个真实 `AssignmentLoweringHost` 覆盖点补齐 `@override`，保持 target address、subscript、
  sequence/dict set、callable metadata 与 cleanup 语义不变。
- assignment/lvalue/cleanup/class-assign 回归 `42 passed / 11 subtests`；全量 warning `22,141 -> 22,130`，目标模块 BasedPyright
  `0 errors / 0 warnings`，提交 `39a48242`。

### 2026-10-02 PRE-002 MIR call-expression override closure

- `expression_calls.py` 的 11 个真实 call/attribute host override 补齐 `@override`，不改变 direct call、owned argument、invoke、
  unwind label 或 cleanup 语义。
- MIR EH/assignment/scope 回归 `387 passed`；全量 warning `22,130 -> 22,119`，提交 `2f4c8ce3`；目标文件剩余 6 个非 override
  类型/状态 warning 单独登记。

### 2026-10-02 PRE-004 MIR cleanup scope owner closure

- `MirFunctionContextState` 进一步接管 cleanup scope stack；`ExceptionLoweringStateMixin` 与
  `exception_lowering_host.pyi` 使用 property contract，独立 EH probe 仍可建立最小 context。
- coding-standard `947 modules / 0 findings`、目标 BasedPyright `0 errors`、MIR/EH/capability/scope
  `385 passed`；提交 `a7104b83`。完整 lowerer session/collaborator 迁移仍保留为未完成项。

### 2026-10-02 PRE-002 MIR iterator-loop override closure

- `iterator_loops.py` 的 `_IteratorLoopHost` 对 `ExceptionLoweringHost`/`FunctionLoweringHost` 的 9 个真实继承契约补齐
  `@override`，包括 current function/block、class fields、zero-value/int64、scope、statement lowering 与 cleanup-unwind helper。
- compileall、Ruff、目标 BasedPyright（0 errors；非 override warning 仍登记为后续边界）及 iterator/EH 定向回归
  `384 passed` 通过；全量 BasedPyright 为 `1,073 errors / 22,110 warnings`，错误仍全部位于已登记生成/来源边界。
- 提交 `b36db854`。未改变 iterator dispatch、StopIteration zero-cost EH、payload/ownership、cleanup 或 MIR/LLVM ABI；
  composition-root 完整迁移、长函数/大模块拆分、剩余 warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-002 MIR exception-host override closure

- `exception_lowering_host.pyi` 的 50 个真实 `FunctionLoweringHost` 覆盖点补齐 `@override`，将异常 lowering 对 function、
  expression、cleanup、iterator 与 zero-cost EH 能力的继承关系显式化；该批次只修改静态 `.pyi` contract。
- 目标 BasedPyright `0 errors / 0 warnings`、Ruff 与异常/EH 定向回归 `473 passed / 119 subtests`；全量 warning
  `22,110 -> 22,060`，error 仍为已登记生成/来源边界 `1,073`。提交 `50bb8d4c`。
- 未改变异常控制流、payload ownership、cleanup、MIR/LLVM ABI 或运行时 MRO；composition-root 完整迁移、特殊长函数/大模块、
  typeflow/tools warning 与 PRE-013 最终门禁继续列为未完成。

### 2026-10-02 PRE-002 MIR lowerer override closure

- `lower.py` 的 46 个 `MirLowerer` 静态属性/状态快照/模块会话继承契约补齐 `@override`，显式标记其来自
  `ExceptionLoweringStateMixin`、`FunctionLoweringHost`、`ExpressionLoweringContext`、`AssignmentLoweringHost` 等 host。
- compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings` 与 lowerer/能力/EH 结构回归 `164 passed / 32 subtests` 通过；
  全量 warning `22,060 -> 22,014`，错误仍为已登记生成/来源边界 `1,073`。提交 `045716a0`。
- 仅收口静态继承标注，不改变 MirLowerer MRO、session/context owner、cleanup、zero-cost EH、payload ownership 或 ABI；
  完整 composition-root collaborator 迁移、特殊长函数/大模块、typeflow/tools warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-002 MIR match-control-flow override closure

- `match_control_flow.py` 的 8 个 `MatchControlFlowHost` 覆盖点补齐 `@override`，显式标记 match body、静态不可达判断、subject
  slot、narrowing/binding 与 literal condition 的职责边界。
- compileall、Ruff、目标 BasedPyright（0 errors；另有 1 个既有 class-attribute warning）及 MIR/EH/依赖回归
  `151 passed / 11 subtests` 通过；全量 warning `22,014 -> 22,006`，error 仍为生成/来源边界 `1,073`。提交 `bebae111`。
- 未改变 match CFG、narrowing、binding cleanup、zero-cost EH、payload ownership 或 ABI；剩余 1 个非 override warning、完整
  composition-root/session 迁移、特殊长函数/大模块及 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 TypeInferrer semantic-session state closure

- 新增 `TypeInferenceSession`，统一拥有 `TypeInferenceModuleSession` 与 `TypeInferenceState`；`TypeInferrer` 仅持有一个
  semantic session，并通过兼容属性向既有 feature host 暴露模块/函数状态，`infer()` 的阶段顺序保持不变。
- 目标模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；semantic/metadata/scope 定向回归
  `249 passed / 13 subtests`；全量 BasedPyright 保持 `1,073 errors / 22,006 warnings`（未新增诊断）。提交 `c6d94043`。
- 该批次完成状态 owner 的一层收拢，但 feature analyzer/service 迁移、唯一表达式/语句 dispatch 外的完整 semantic
  collaborator 解耦仍未完成；未改变 HIR 推断顺序、公共 API、ownership 或 ABI。

### 2026-10-02 PRE-004 MirLoweringSession state-owner closure

- 新增 `cyc/mir/lowering_session.py`，统一拥有 module、function context、effect-analysis、callable-storage 与 loop 五组
  已存在状态对象；`MirLowerer` 改为只直接持有该 session，既有 property contract 保留为 feature facade。
- lowerer/能力/EH/exception 回归 `438 passed / 46 subtests`，目标模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；
  全量静态快照保持 `1,073 errors / 22,006 warnings`。提交 `f34b07df`。
- 未改变 MRO、初始化顺序、cleanup、zero-cost EH、payload ownership、MIR/LLVM ABI 或现有 fragment API；完整 feature lowerer
  collaborator 拆分、长函数/大模块实际拆分与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 LLVMCodeGen session state closure

- 新增 `cyc/codegen/codegen_session.py`，统一拥有 `CodegenModuleState`、`CodegenDeclarationContext` 与 module grounding；
  `LLVMCodeGen` 通过显式 session + property contract 向各 codegen fragment 暴露现有能力。
- codegen 结构/IR factory/type/EH/function/call/memory/vref 回归 `52 passed / 106 subtests`，目标模块 compileall、Ruff、BasedPyright
  `0 errors / 0 warnings`；全量静态快照保持 `1,073 errors / 22,006 warnings`。提交 `510225e6`。
- 未改变 IR builder 生命周期、LLVM 类型初始化、native provider、ownership、EH 或 ABI；完整 codegen feature collaborator 拆分、
  长模块拆分与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-02 PRE-001 all-scope coding-standard refresh

- 重新运行 `audit_python_coding_standard.py --scope all --strict`，当前覆盖 `949 modules / 0 findings`；`compileall -q cyc typeflow tools`
  与手写范围 Ruff 也全绿。
- 这项证据覆盖此前暂缓的 `typeflow/`、`tools/` 规范门禁，后续不再把 coding-standard 作为未完成项；BasedPyright warning 库存、
  长模块/长函数拆分、三个 composition-root 的完整 collaborator 迁移及 PRE-013 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-02 PRE-002 MIR iterator-family override closure

- `hash_iterator_loops.py`、`array_iterator_loops.py`、`list_iterator_loops.py`、`tuple_iterator_loops.py`、`sequence_loops.py`、
  `dict_views.py` 与 `range_loops.py` 共 35 个真实 host 覆盖点补齐 `@override`，统一 iterator/loop fragment 的静态继承边界。
- compileall、Ruff、目标 BasedPyright 无 error；iterator metadata/MIR EH/scope/sequence integration 回归 `450 passed`；全量 warning
  `22,006 -> 21,965`，生成/来源边界 error 仍为 `1,073`。提交 `4a5d16e9`。
- 未改变 loop CFG、迭代顺序、callable-storage ownership、cleanup、zero-cost EH 或 ABI；剩余非 override warning、长模块拆分、
  composition-root feature collaborator 与 PRE-013 最终门禁继续列为未完成。

### 2026-10-02 PRE-002 exception/unwind and HIR expression host closure

- `exception_unwind_host.pyi` 的 7 个 `ExceptionAnalysisHost` 覆盖点与 `expression_form_host.pyi` 的 8 个 `TypeCheckMixinBase`
  覆盖点补齐 `@override`，消除异常分析与 expression-form 静态 contract 的隐式继承。
- 目标 BasedPyright/Ruff 全绿；异常/语义定向回归 `318 passed / 122 subtests`；全量 warning `21,965 -> 21,950`，error 仍为已登记
  生成/来源边界 `1,073`。提交 `db65fb95`。
- 未改变 exception analysis、HIR expression inference、zero-cost EH、payload ownership 或 ABI；剩余 warning、长模块、完整
  composition-root collaborator 与 PRE-013 最终门禁继续列为未完成。

### 2026-10-02 PRE-002 codegen vref-table host closure

- `vref_table_codegen_host.pyi` 的 30 个 `VrefWrapperCodegenHost` 覆盖点补齐 `@override`，明确 vref table 对 IR builder、类型、
  vtable lookup 与 descriptor helper 的静态依赖边界。
- 目标 BasedPyright/Ruff 全绿；vref/LLVM structure 回归 `21 passed / 38 subtests`；全量 warning `21,950 -> 21,920`，error 仍为
  生成/来源边界 `1,073`。提交 `97a2982c`。
- 未改变 vref table emission、IR builder、native ABI、ownership、EH 或 descriptor layout；长模块、完整 codegen collaborator 与
  PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

### 2026-10-02 PRE-002 MIR expression/lifetime + HIR statement contract closure

- `expression_dispatch_values.py`、`expression_unary_attributes.py`、`lifetimes.py`、`match_binding_lowering.py`、
  `numeric_codegen_host.pyi` 与 `statement_host.pyi` 共补齐 23 个低风险 `@override` 标注，覆盖表达式 dispatch、属性/一元运算、
  lifetime cleanup、match binding、numeric codegen 与 statement inference host contract。
- compileall、Ruff、目标 BasedPyright（0 errors；既有 protected/unused warnings 保持为库存）及 MIR/HIR 结构回归
  `161 passed / 31 subtests` 通过；全量 BasedPyright 快照为 `1,073 errors / 21,893 warnings`，error 仍集中在已登记生成/来源边界。
  提交 `9e3eba16`。
- 该批次仅收口静态契约，不改变运行时 MRO、推导/降低顺序、cleanup、zero-cost EH、payload ownership、MIR/LLVM ABI 或生成物。
  完整 TypeInferrer/MirLowerer/LLVMCodeGen feature collaborator 解耦、特殊长模块/长函数拆分及 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 HIR module-inference orchestrator

- 新增 `ModuleInferenceOrchestrator`，由 `ModuleInferenceHost` typed contract 驱动模块绑定、声明推断、协议运行时缓存和单态化追加四个稳定阶段；
  `TypeInferrer.infer()` 只负责 session reset 与协作者调用，不再直接编排各阶段函数。
- compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`；HIR 结构/语义/类型相关回归 `288 passed / 42 subtests`；提交 `9e7d43a6`。
- 保持声明顺序、类型别名解析、协议缓存时点、单态化追加、HIR 输出及公共入口兼容；该批次只完成 module orchestration，TypeInferrer 其余
  semantic feature collaborator、MirLowerer/LLVMCodeGen 完整迁移、长模块/长函数及 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 MIR module-lowering orchestrator

- 新增 `MirModuleLoweringOrchestrator`，以 `FunctionLoweringHost` 为 typed host，拥有 module preparation、MIR declaration lowering、
  function-value 补集和 lifecycle/ABI table 收尾顺序；`FunctionModuleOrchestrationMixin.lower_module()` 只保留显式协作者调用。
- compileall、Ruff、目标 BasedPyright（生产模块 0 error；测试仅保留既有 protected-access warnings）及 MIR dependency/EH/scope 与 scope integration
  回归 `391 passed / 11 subtests`；提交 `0d4547a8`。
- 保持 class/dependency/lifecycle/vref metadata、函数补集去重、cleanup/EH、payload ownership、MIR/LLVM ABI 与公共 lowering 入口兼容；
  MIR 其余 feature collaborator、TypeInferrer/LLVMCodeGen 完整迁移、长模块/长函数和 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 codegen module orchestration

- 新增 `CodegenModuleOrchestrator` 与最小 `CodegenModuleHost` contract，拥有声明准备、非外部函数体生成和 module-level ABI index/manifest 发射顺序；
  `LLVMCodeGen.generate()` 只保留显式协作者调用，函数 emitter 通过 `FunctionCodegenHost` 传入。
- compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`；codegen/type/EH/vref/ABI 相关回归 `258 passed / 82 subtests`；提交 `c988c05a`。
- 保持 IR builder 生命周期、函数声明可见性、descriptor/index 发射时点、native/provider 边界、ownership、EH 和 MIR/LLVM ABI；其余 codegen
  feature collaborator、TypeInferrer/MirLowerer 完整迁移、长模块/长函数与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-013 gate recheck after three module orchestrators

- 当前静态快照：coding-standard strict `950 modules / 0 findings`；compileall/Ruff 全绿；dependency audit `586 modules / 2,222 edges / 0 SCC /
  0 forbidden stage edges`；feature ownership `0 findings`；全量 BasedPyright `1,073 errors / 21,893 warnings`，error 仍为已登记生成/来源边界。
- 全量 unit：`4,560 passed / 2,130 subtests`，1 个既有 collection warning；MIR export 结构断言已由提交 `8ea9ae56` 同步新 orchestrator 公共导出。
- 全量 integration：`1,685 passed / 173 subtests / 93 failed`。失败主因是测试子进程走系统 Python 3.12，无法导入项目目标 Python 3.14 的 `typing.TypeIs`；另有既有 LLJIT status 基线断言失败。
  该结果不能作为最终 PRE-013 全绿证明，需在正确的 `cylang` Python 3.14 子进程环境重跑。
- 三个 module orchestrator 批次已完成，但完整 feature collaborator 迁移、特殊长模块/长函数拆分、BasedPyright warning 清理和正确环境的最终 ABI/LLJIT/native gate 仍未完成。

### 2026-10-02 PRE-013 correct-runtime verification refresh

- 使用 `cylang` Python 3.14 PATH 重新运行全量 integration：`1,738 passed / 213 subtests`；前一轮 `93 failed` 仅由错误的 system Python 3.12 子进程造成，已从有效基线中剔除。
- LLJIT 子模块：`242 passed`；ABI/native/provider/exception/vref/callable 窄回归：`784 passed / 42 subtests`；exception ABI residual `Total: 0`；LLJIT backend source audit 仅剩 2 条已登记 tests/tooling `llvmlite_ir_import`。
- 该证据闭合行为、zero-cost EH、payload ownership、cleanup、ABI 和 LLJIT 窄门禁，但不改变架构完成条件：完整三大 composition-root feature collaborator、特殊长模块/长函数、全仓 BasedPyright warning 清理仍未完成。
### 2026-10-02 PRE-004 MIR statement/finally collaborator

- `lower_statement_finally.py` 新增 `StatementFinallyLoweringOrchestrator`，拥有 HIR statement dispatch、active finally body transfer 与 isolated finally scope 三项职责；`StatementFinallyLoweringMixin` 保留为兼容 façade，仅转发到协作者。
- compileall、Ruff、目标生产模块 BasedPyright `0 errors / 0 warnings`；MIR dependency/EH/exception integration 回归 `441 passed / 48 subtests`；提交 `61127f11`。
- 保持 statement dispatch 顺序、StopIteration break、finally stack 保存/恢复、scope cleanup、zero-cost EH、payload ownership 与 ABI；其余 MIR feature collaborator、TypeInferrer/LLVMCodeGen 完整迁移、长模块/长函数和全仓 warning 清理仍未完成。

### 2026-10-02 PRE-004 MIR return dispatch collaborator

- `lower_return_dispatch.py` 新增 `ReturnDispatchLoweringOrchestrator`，接管 return cleanup、值物化、按返回类型选择 copy/move 以及递归 callable-storage ABI metadata 投影；`ReturnDispatchLoweringMixin` 仅保留兼容 façade。
- compileall、Ruff、compiler coding-standard `586 modules / 0 findings`、feature ownership/dependency audit 全绿；return/callable-storage/MIR EH/exception integration 回归 `636 passed / 49 subtests`，提交 `317de73b`。
- 保持 return terminator 顺序、finally/exception cleanup、array copy、payload ownership、MIR/LLVM ABI 与公共 lowering 入口；完整 `MirLowerer` feature collaborator、长模块/长函数、全仓 warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 MIR return ownership collaborators

- `lower_container_returns.py` 与 `lower_aggregate_returns.py` 分别新增 `ContainerReturnLoweringOrchestrator`、`AggregateReturnLoweringOrchestrator`；callable/list/dict/set/tuple/variant copy-or-move、递归 callable metadata 与 return-exit cleanup 不再由 mixin 直接拥有，旧 mixin 仅做兼容转发。
- 目标模块 compileall、Ruff、BasedPyright `0 errors / 0 warnings`；compiler coding-standard `586 modules / 0 findings`、feature ownership/dependency audit 全绿；return/callable-storage/MIR EH/exception integration `636 passed / 49 subtests`，提交 `1ead98e9`。
- 保持 cleanup 顺序、container/aggregate ownership、callable-storage metadata、zero-cost EH、payload ownership、MIR/LLVM ABI 与公共 lowering 入口；完整 `MirLowerer` feature collaborator、长模块/长函数、全仓 warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 MIR function-parameter collaborator

- `function_params.py` 新增 `FunctionParamLoweringOrchestrator`，接管 method self/user parameter 登记、参数槽物化、class parameter cleanup 槽与参数类型解析；`FunctionParamLoweringMixin` 仅保留兼容 façade。
- compileall、Ruff、结构测试与 MIR EH 参数回归 `150 passed / 75 subtests`；compiler coding-standard 对该模块无 findings，提交 `22598fe0`。BasedPyright 保持 `0 errors`，仅有既有 `MirFunction`/`MirBasicBlock` optional-contract 的 2 条 unnecessary-comparison warnings。
- 保持参数顺序、capture by-ref/by-value ownership、clean callable ABI 标记、class assignment、cleanup registration、MIR/LLVM ABI 与现有 private entrypoints；完整 `MirLowerer`/function feature collaborator、长模块/长函数、全仓 warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 MIR module-global ABI collaborator

- `function_module_global_abi.py` 新增 `FunctionModuleGlobalAbiOrchestrator`，接管模块全局 initializer/class lifecycle 的 zero-cost 查询与 call target 收集；`FunctionModuleGlobalAbiMixin` 仅保留兼容 façade。
- compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`、function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `80e380cf`。
- 保持全局初始化 fail-closed 判定、resolved target 去重、class storage/exception ABI 约束与 MIR/LLVM ABI；完整 function/MirLowerer collaborator、长模块/长函数、全仓 warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 MIR zero-cost cache collaborator

- `function_zero_cost_cache.py` 新增 `FunctionZeroCostCacheOrchestrator`，接管 uncached zero-cost eligibility 的类型、生命周期、payload effect 与函数体证明汇总；`FunctionZeroCostCacheMixin` 仅保留兼容 façade。
- compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`、compiler coding-standard `586 modules / 0 findings`、feature ownership/dependency audit 全绿；function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `71261a21`。
- 保持 fail-closed eligibility、函数 execution-state 保存/恢复、payload-borrow effect、callable/vref/container ABI 判定与 zero-cost EH 语义；完整 function/MirLowerer collaborator、长模块/长函数、全仓 warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 MIR zero-cost statement collaborator

- `function_zero_cost_statements.py` 新增 `FunctionZeroCostStatementOrchestrator`，接管 match binding、for-loop target 与 linear statement 的 clean callable context 传播及表达式 fast-path proof；`FunctionZeroCostStatementMixin` 仅保留兼容 façade。
- compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`、compiler coding-standard `586 modules / 0 findings`、feature ownership/dependency audit 全绿；function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `f3fd2074`。
- 保持 loop/iterator target propagation、dynamic-call/explicit exception ABI fail-closed 判定、clean callable context 与 zero-cost EH 语义；完整 function/MirLowerer collaborator、长模块/长函数、全仓 warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 MIR function lifecycle collaborator

- `function_module_lifecycle.py` 新增 `FunctionModuleLifecycleOrchestrator`，接管 nested function lowering、capture parameter augmentation 与 open-block default return；其余 module init/fini 状态机仍由原 mixin 保留，旧入口继续由 façade 转发。
- compileall、Ruff、目标 BasedPyright `0 errors`、compiler coding-standard `586 modules / 0 findings`、feature ownership/dependency audit 全绿；function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `44fb859e`。目标模块保留 6 条既有 optional-contract warnings。
- 保持 nested name 分配、execution-state 保存/恢复、capture by-ref/by-value mode、默认 return terminator 与 MIR/LLVM ABI；完整 module lifecycle/function/MirLowerer collaborator、长模块/长函数、全仓 warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 LLVM instruction dispatch collaborator

- `llvm_instruction_dispatch.py` 新增 `LLVMInstructionDispatchOrchestrator`，通过窄 `LLVMInstructionDispatchHost` 统一 MIR opcode 到 memory/numeric/container/EH/call/vref/variant feature host 的分派；旧 `LLVMInstructionDispatchMixin` 仅保留兼容 façade。
- compileall、Ruff、feature ownership audit 全绿；codegen/type/EH/vref/ABI 相关完整回归在协作者迁移版本为 `960 passed / 143 subtests`，静态边界修正后的窄结构回归为 `29 passed / 27 subtests`；BasedPyright `0 errors / 8 protected-access warnings`；提交 `e71f35a5`。
- 保持 opcode dispatch 顺序、BITCAST 类型校验、throw/invoke、vref/type-object、container cleanup、native/provider 边界和 MIR/LLVM ABI；其余 LLVMCodeGen feature collaborator、长模块/长函数、warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-009 codegen string builtin family

- 将 `call_codegen_dispatch_and_string_builtins.py` 中的 `_emit_str_literal_call`、byte/string slice、codepoint 和 grapheme length emitter 迁入独立 `CallCodegenStringBuiltinsMixin`；CALL/callable 分派保留在原模块，`CallCodegenMixin` 通过显式 MRO 组合两项职责。
- compileall、Ruff、feature ownership audit 全绿；codegen/EH/type/function 回归 `868 passed / 89 subtests`，异常/string integration `282 passed / 35 subtests`；BasedPyright `0 errors / 32 call-result warnings`；提交 `96ecdbcb`。
- 保持 string borrowed-view、UTF-8/trap、Unicode grapheme、CALL opcode dispatch、zero-cost EH、native/provider 边界与 MIR/LLVM ABI；其余 codegen family、长模块/长函数、warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-009 codegen UTF-8 operation family

- 将 `call_codegen_unicode_operations.py` 中的 UTF-8 codepoint 解码、byte load/range、continuation 与特殊 lead-byte 校验迁入 `CallCodegenUtf8OperationsMixin`；grapheme range/category/边界规则保留在 Unicode family，calls facade 通过显式 MRO 组合。
- compiler coding-standard `588 modules / 0 findings`、Ruff、compileall、feature ownership 全绿；exception/string 与 codegen EH/type 结构回归 `287 passed / 35 subtests`；提交 `30d782f7`。
- 保持 UTF-8 invalid/truncated trap、borrowed string view、Unicode grapheme、zero-cost EH、native/provider 边界和 MIR/LLVM ABI；其余 codegen family、长模块/长函数、warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-009 codegen closure capture release family

- 将 `call_codegen_callable_lifecycle.py` 中 closure capture release callback 生成、capture 类型资源判定和 slot cleanup 迁入 `CallCodegenClosureCaptureReleaseMixin`；callable copy/free/indirect call 保留在原 lifecycle family，calls facade 通过显式 MRO 组合。
- compileall、Ruff、feature ownership 全绿；callable 相关 codegen/EH/integration 精准回归 `304 passed / 5 subtests`；BasedPyright `0 errors`，保留既有 host/protected-access 与 call-result warnings；提交 `0796fe38`。
- 保持 closure environment ownership、container/variant/tuple cleanup、release callback ABI、zero-cost EH、native/provider 边界和 MIR/LLVM ABI；其余 codegen family、长模块/长函数、warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-009 codegen closure metadata family

- 将 `call_codegen_closure_environment.py` 中 capture source metadata、recursive callable ABI projection、capture type layout 与 lifecycle suffix 迁入 `CallCodegenClosureMetadataMixin`；environment allocation/store 保留在原模块，calls facade 通过显式 MRO 组合。
- compileall、Ruff、feature ownership 全绿；callable codegen/EH/integration 精准回归 `304 passed / 5 subtests`；BasedPyright `0 errors / 3 call-result warnings`（environment storage 边界）；提交 `e2e7e4a8`。
- 保持 capture by-ref/by-value、recursive callable ABI、environment layout、ownership、cleanup、zero-cost EH、native/provider 边界和 MIR/LLVM ABI；其余 codegen family、长模块/长函数、warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-010 TypeFlow summary snapshot assembly

- 新增 `typeflow/engine_summary_next_state.py`，将 `_build_next_summary` 的纯快照组装逻辑移出 `engine_summary_solver.py`；原方法保留为兼容 façade，并通过只读 structural Protocol 接收 write/delete 状态。
- Ruff、compileall、全仓 coding-standard strict `955 modules / 0 findings`、TypeFlow 单测 `2129 passed / 383 subtests`；提交 `24485fdc`。
- 保持 summary 收敛顺序、写入/删除集合、return-field facts、effects、公共 solver 入口和类型行为；三大 composition-root 完整 collaborator 迁移、特殊长模块/长函数、全仓 BasedPyright warning 与 PRE-013 最终 ABI/LLJIT/native gate 仍未完成。

### 2026-10-02 PRE-010 tools TypeFlow report execution

- 将 `tools/typeflow_report_cli.py` 的逐路径分析、summary 聚合和 fail-gate 状态迁入 `_ReportExecution`/`_execute_reports`；CLI 参数解析、输出格式、异常 fail-closed 语义和退出码保持兼容。
- Ruff、compileall、BasedPyright `0 errors`，`tests/unit/test_typeflow_cy_hir_adapter.py` `168 passed`；提交 `2d033bdb`。
- 仍有既有 Namespace/未使用返回值 warnings；`tools` 其他 gate step、三大 composition root 和 PRE-013 全量 warning 门禁仍未完成。

### 2026-10-02 PRE-010 tools LLJIT support-IR checks

- 将 `tools/cy_lljit_audit_cli.py` 的 support IR hot-path、cache API 与 file-reference 三类扫描和门禁提取为 `_run_support_ir_checks`；CLI 参数、输出、JSON 文件和 fail-closed 返回码保持不变。
- Ruff、compileall、BasedPyright `0 errors`；LLJIT audit 回归 `60 passed / 2 subtests`；提交 `bac9f4ef`。
- producer-IR surface、migration status、其他 gate step、三大 composition root 和 PRE-013 全量 warning 门禁仍未完成。

### 2026-10-02 PRE-010 tools producer-IR audit checks

- 将 `tools/cy_lljit_audit_cli.py` 的 producer IR surface、shim export/import、factory/provider migration target/group 检查提取为 `_run_producer_ir_checks`；保留 JSON/text 输出、allowlist 判定和 fail-closed 返回码。
- Ruff、compileall、目标 BasedPyright `0 errors`；producer-IR/CLI 精准回归 `21 passed / 39 deselected`，完整 LLJIT audit 仍为 `60 passed / 2 subtests`；提交 `eaeb3235`。
- migration status、其他 gate step、三大 composition root 和 PRE-013 全量 warning 门禁仍未完成。

2026-10-02 producer-IR helper style follow-up：修复新 helper 的 8 条行宽与隐式字符串拼接问题；全仓 coding-standard strict 恢复 `955 modules / 0 findings`，提交 `98e047aa`。

### 2026-10-02 PRE-010 tools LLJIT migration-status checks

- 将 `tools/cy_lljit_audit_cli.py` 的 migration-status 输出、JSON 写入和 `--enforce-complete` blocker 展示提取为 `_run_migration_status_checks`；状态 builder、失败码和机器可读 blocker 内容保持不变。
- Ruff、compileall、coding-standard strict `955/0`；migration-status/completion 精准回归 `6 passed / 54 deselected`；提交 `42138cc6`。
- 其他 gate step、三大 composition root 和 PRE-013 全量 warning 门禁仍未完成。

### 2026-10-02 PRE-010 tools LLJIT CLI typed arguments

- `tools/cy_lljit_audit_cli.py` 新增不可变 `_Arguments` dataclass 与 `_parse_args()`，将 argparse Namespace 的动态属性传播收窄为显式类型；命令行选项、JSON/text 输出、completion gate 与退出码保持兼容。
- Ruff、compileall、BasedPyright `0 errors / 37 existing warnings`，相关 CLI/producer/migration-status 回归 `26 passed / 34 deselected`，提交 `024fd07b`。
- 该批次仅收口静态类型边界；三大 composition-root 完整 collaborator、特殊长模块/长函数、剩余 warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-010 TypeFlow summary parameter boundary

- 新增 `typeflow/engine_summary_parameters.py`，独立拥有 summary 参数占位环境准备与 declared-return 归一化；`SummarySolver` 仅装配窄的 `SummaryParameterCallbacks` 并保留兼容入口。
- compileall、Ruff、目标 BasedPyright `0 errors / 84 existing warnings`，TypeFlow 相关回归 `2143 passed / 587 subtests`，提交 `8476fa5b`。
- 保持参数 annotation/coercion、object/contained placeholder、borrow/ref/lvalue 清理、const value、return assignability 与 summary 收敛语义；三大 composition-root、特殊长函数、全仓 warning 与 PRE-013 仍未完成。

### 2026-10-02 PRE-009 codegen runtime ABI type construction

- 新增 `cyc/codegen/runtime_abi_types.py`，由 `RuntimeAbiTypeCallbacks`/`RuntimeAbiTypeSet` 独立拥有 runtime、vref、type-object 与 module-manifest aggregate type 的依赖顺序；`LLVMCodeGen` 仅装配 provider callbacks 并安装结果。
- compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`，codegen type-object/vref/EH 窄回归 `29 passed / 825 deselected`，提交 `825591a3`。
- 保持所有 aggregate 字段顺序、pointer nesting、ABI descriptor layout、provider context 与 MIR/LLVM ABI；其余 codegen collaborator、三大 composition-root、长函数和 PRE-013 仍未完成。

### 2026-10-02 PRE-009 codegen primitive ABI type construction

- `runtime_abi_types.py` 同时拥有 primitive integer/float/void/pointer 类型初始化；`LLVMCodeGen` 通过 `PrimitiveCodegenTypeCallbacks` 安装结果，进一步缩小 root 的 provider factory 责任。
- Ruff、compileall、BasedPyright `0 errors / 0 warnings`，type-object/vref/EH 窄回归 `29 passed / 825 deselected`，提交 `af7b1a22`；未改变 primitive 类型宽度、pointer ABI 或 runtime aggregate 布局。

补充验证：在 `af7b1a22` 后完整运行 `tests/unit/test_codegen_eh.py`，结果为 `854 passed / 50 subtests`；未发现 runtime ABI type 初始化回归。

### 2026-10-02 PRE-004 HIR TypeInferrer module-session facade

- 新增 `type_inference_module_facade.py`，独立拥有 TypeInferrer 的 module/classes/aliases/protocols/grounding 可写 property façade；`TypeInferrer` 仅保留 session owner、模块 orchestrator 和语义协作者装配。
- Ruff、compileall、目标 BasedPyright `0 errors / 0 warnings`；HIR module/flow/protocol/ref/host structure 回归 `67 passed / 102 subtests`，提交 `6a22fb1f`。
- 保持模块索引更新、type-alias witness lookup、grounding、推断顺序和公共 `TypeInferrer.infer()` 入口；semantic collaborator 完整迁移、特殊长函数与 PRE-013 仍未完成。

### 2026-10-02 PRE-004 HIR TypeInferrer function-session facade

- 新增 `type_inference_state_facade.py`，独立拥有 assigned/deleted、return inference、class/function/protocol recursion、generic instances、match narrowing 与 temporary counter 等函数级 state properties；`TypeInferrer` 只保留 `TypeInferenceSession` owner。
- Ruff、compileall、BasedPyright `0 errors / 0 warnings`；HIR/TypeFlow bridge 与 host structure 回归 `249 passed / 66 subtests`，提交 `509d9120`。
- 保持函数推断状态 reset、递归防护、return ABI flags、match narrowing、exception depth 和公共 semantic API；其余 semantic collaborator、MirLowerer/LLVMCodeGen 完整迁移、长模块/长函数和 PRE-013 仍未完成。

### 2026-10-02 PRE-009 codegen session facade

- 新增 `cyc/codegen/codegen_session_facade.py`，集中承载 LLVMCodeGen 的 module cache、ABI metadata、vref/type-object descriptor、builder 和 HIR declaration index 属性；root 仅保留 session owner、provider 初始化与 orchestrator 装配。
- Ruff、compileall、BasedPyright `0 errors / 0 warnings`；codegen type-object/vref/EH 窄回归 `29 passed / 825 deselected`，提交 `9596e02c`。
- 保持 codegen session ownership、descriptor/layout、native/provider、zero-cost EH、payload ownership 与 MIR/LLVM ABI；MirLowerer/LLVMCodeGen 其余 feature collaborator、长模块/长函数、全仓 warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004 MIR lowering session facade

- 新增 `cyc/mir/lowering_session_facade.py`，集中承载 module declaration、analysis cache、callable-storage、loop、函数执行快照与模块执行快照属性；`MirLowerer` 只保留 session owner、受控 backing property 和 feature dispatch。
- Ruff、compileall、BasedPyright `0 errors / 0 warnings`；MIR dependency/capability/function/EH 回归 `162 passed / 86 subtests`，cleanup/exception dependency 回归 `40 passed / 59 subtests`，提交 `6f6fa592`。
- 保持 state snapshot 原子安装、cleanup/EH、callable ownership、MIR ABI 与既有 MRO 顺序；其余 lowerer feature collaborator、长模块/长函数、全仓 warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-009 cleanup payload model split

- 新增 `cyc/mir/cleanup_models.py`，独立拥有 cleanup entry、container/iterator/array/tuple/variant payload、MIR type/ABI 收窄与 required-state helpers；`cleanup_contract.py` 保留 host Protocol，并继续提供兼容转口导出。
- Ruff、compileall、目标 BasedPyright `0 errors`（保留 1 条既有 contract redeclaration warning）；cleanup/MIR dependency 回归 `24 passed / 43 subtests`，提交 `c9c92125`。
- 保持 cleanup metadata 键、ownership、zero-cost EH、payload ABI 和公共 import 路径；剩余 cleanup host contract、长模块/长函数、composition-root feature collaborator、warning 与 PRE-013 最终门禁仍未完成。

### 2026-10-02 facade audit style follow-up

- 修复 LLVMCodeGen session façade 的行宽/静态诊断说明，并补齐 MIR lowering session façade 的公共 property docstring。
- compiler coding-standard strict 恢复为 `596 modules / 0 findings`；codegen type-object/vref/EH 与 cleanup/MIR 窄回归保持通过，提交 `3ac4a63b`。

### 2026-10-02 cleanup contract duplicate declaration

- 删除 `CleanupLoweringContext` 中重复的 `_class_has_cleanup_effect` 声明，保留带完整语义说明的唯一 contract surface。
- cleanup contract BasedPyright `0 errors / 0 warnings`，compiler strict `596 modules / 0 findings`，cleanup/MIR 结构回归 `16 passed / 22 subtests`，提交 `34b27ca0`。

### 2026-10-02 PRE-010 TypeFlow summary delete-slot helper

- 将 `engine_summary_effects.py::_apply_summary_effects` 中三类 delete/write 屏蔽槽位的纯集合计算迁入 `_summary_delete_write_slots`，保留 binding、field/index write、contained/return write 与 delete 的原顺序。
- Ruff、compileall 通过；BasedPyright `0 errors / 77 existing protected-access warnings`；TypeFlow 全集 `2129 passed / 383 subtests`，提交 `c6044c26`。
- 未改变 summary effect、ownership、static-fact restore 或 public TypeFlow API；summary/builtin 其余长方法、全仓 warning 与最终门禁仍未完成。

### 2026-10-02 PRE-010 TypeFlow summary field-index write helper

- 将 `_apply_summary_field_index_field_writes` 的 required/maybe 单项物化、静态事实恢复、unknown-index 与 owner 更新提取为 `_apply_summary_field_index_field_write`，保留删除屏蔽、join 规则和 effect 顺序。
- Ruff/compileall 通过；BasedPyright `0 errors / 71 existing protected-access warnings`；TypeFlow 全集 `2129 passed / 383 subtests`，提交 `fe06a21d`。
- 其余 summary/builtin 长方法、warning 收口与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-010 TypeFlow builtin mutation effect helper

- 将 `engine_builtin_method_effects.py::_apply_named_builtin_type_effects` 的普通可变 builtin 路径提取为 `_apply_builtin_mutation_effects`；保留 sort reverse、iterable consumption、callback、静态事实清理与参数 mutation 的原顺序，stop-iteration 特殊路径不变。
- Ruff/compileall 通过；BasedPyright `0 errors / 63 existing protected-access/call-result warnings`；TypeFlow 全集 `2129 passed / 383 subtests`，提交 `d46a7823`。
- summary/builtin 其余长方法、warning 收口与 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-009 MIR cleanup host contract split

- 将 `CleanupLoweringContext` 与 `CleanupRangeContext` 从 `cleanup_contract.py` 拆到独立 `cleanup_host.py`；旧 contract 仅保留 cleanup models、兼容 re-export 与公共导入路径，避免宿主 Protocol 与 payload model 混在同一模块。
- compiler coding-standard strict `597 modules / 0 findings`；cleanup structure/runtime-gate `8 passed / 12 subtests`，MIR EH + cleanup `150 passed / 12 subtests`；feature ownership/dependency `0 findings`，提交 `f7c0d4c1`。
- 保持运行时空基类、MRO、cleanup ownership、zero-cost EH、payload ABI 与公共导入不变；其余 composition-root collaborator、长函数、BasedPyright warnings 和 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-004/PRE-009 MIR external dependency type analysis

- 将 `function_module_orchestration.py` 中外部函数 runtime-container 类型来源的递归分析迁入 `function_external_dependency_types.py`，通过 `ExternalDependencyTypeHost` 显式注入 canonical type 与 externalization 判定；模块 lowering 阶段顺序和 external declaration ABI 保持不变。
- Ruff/compileall 通过；目标 BasedPyright `0 errors / 2 existing protected-access warnings`；function/lowering structure + MIR EH `150 passed / 75 subtests`，feature ownership/dependency 全绿，提交 `d1a6d560`。
- 其余 function/MirLowerer collaborator、长函数、warning 收口和 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-010 tools TypeFlow report CLI arguments

- 将 `tools/typeflow_report_cli.py` 的 argparse 参数声明迁入 `typeflow_report_cli_args.py::build_parser`；保留全部选项、默认值、help 文本、summary/JSON 输出和 fail gate 语义，CLI `main` 只保留路径准备、执行和退出编排。
- Ruff/compileall 通过；目标 BasedPyright `0 errors`（保留 argparse Namespace 的 53 条既有 Any warnings）；`python -m tools.typeflow_report_cli --help`、单文件 summary JSON smoke test 和 TypeFlow gate `19 passed`，提交 `484c41cb`。
- tools 其余长入口、Typed argparse payload 完整收窄、composition-root collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-010 TypeFlow summary delete effects

- 将 `summary_effect_binding_phase.py` 中 definite/maybe 的 field/index/field-index/index-field/field-index-field delete effect 物化迁入 `summary_delete_effects.py`，通过窄 `SummaryDeleteEffectsHost` 注入 lookup、static-fact、ownership 与 deletion marker 能力；阶段入口只保留 binding → delete 顺序编排。
- Ruff/compileall 通过；目标 BasedPyright `0 errors / 65 existing protected-access warnings`；TypeFlow 全集 `2129 passed / 383 subtests`，提交 `480a5b1b`。
- summary write/materialization 其余职责、全仓 warnings、composition-root collaborator 和 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-002 tools TypeFlow report typed arguments

- `typeflow_report_cli_args.py` 新增不可变 `ReportArguments` 与 `parse_args()`；`typeflow_report_cli.py` 的执行阶段不再消费 untyped `argparse.Namespace`，所有 CLI 字段通过显式类型模型传递。
- Ruff/compileall/BasedPyright `0 errors / 0 warnings`；help、summary JSON smoke test 与 TypeFlow gate `19 passed`，提交 `865bf597`。
- 其他 tools CLI/gate 的深层 payload、composition-root collaborator、全仓 warnings 和 PRE-013 最终门禁仍未完成。

### 2026-10-02 PRE-002 tools exception ABI typed arguments

- `exception_abi_audit_cli.py` 新增不可变 `ExceptionAbiAuditArguments` 与 `_parse_args()`；audit 主入口不再直接传播 untyped Namespace，保留 Cy file/glob、预算、summary JSON、keep-going 与退出码契约。
- Ruff/compileall/BasedPyright `0 errors / 0 warnings`；exception ABI residual audit `47 passed`，CLI help smoke test，提交 `4be7b0e2`。
- tools 其他深层 payload/长入口、composition-root collaborator、全仓 warnings 和 PRE-013 最终门禁仍未完成。

### 2026-10-03 PRE-004 HIR declaration-inference collaborator

- 新增 `cyc/hir/semantic_analysis/type_inference_declarations.py`，以
  `TypeInferenceDeclarationHost` 和 `TypeInferenceDeclarationOrchestrator` 独立拥有函数、类、协议和变量声明的
  类型推断分派；`TypeInferrer` 只装配 collaborator，并通过显式声明能力入口保持现有 feature mixin 兼容。
- 类型别名仍由模块预处理阶段解析，未改变声明顺序、单态化追加、公共 `TypeInferrer.infer()` 入口或 HIR/MIR
  metadata；新增结构门禁禁止 declaration collaborator 反向导入 composition root。
- 验证：compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`，HIR semantic/TypeFlow bridge 结构回归
  `173 passed / 8 subtests`；提交 `15798ace`。TypeInferrer 完整 semantic session/analyzer 迁移仍未完成。

### 2026-10-03 PRE-001 strict line-length cleanup

- 修复 `function_external_dependency_types.py` 与 `typeflow_report_cli_args.py` 中最后 2 条全仓
  coding-standard `line-too-long` 发现；未改变运行时逻辑或 CLI 契约。
- 验证：compileall、Ruff、全仓 coding-standard strict `967 modules / 0 findings`；提交 `14adfe07`。

### 2026-10-03 PRE-010 TypeFlow summary binding writes

- 新增 `typeflow/summary_binding_writes.py`，独立拥有 global、maybe-global 与 captured binding materialization；
  `SummaryEffectBindingPhase` 只保留阶段顺序和兼容入口。
- 保持 binding scope、storage type、maybe join、初始化/version 合并及 materialization-site 语义；TypeFlow 全量
  `2148 passed / 383 subtests`，Ruff/compileall 通过，提交 `02f001a3`。summary/builtin 其余长方法仍未完成。

### 2026-10-03 PRE-010 TypeFlow direct field writes

- 新增 `typeflow/summary_field_writes.py`，独立拥有参数对象的 definite/maybe direct field materialization；
  `SummaryEffectApplication` 保留阶段顺序与兼容入口。
- 保持 delete-slot 屏蔽、materialization-site、value-field 与 maybe-field 合并语义；TypeFlow 全量
  `2148 passed / 383 subtests`，Ruff/compileall、coding-standard strict `969 modules / 0 findings`，提交 `c9e367a5`。

### 2026-10-03 PRE-010 TypeFlow contained/return writes

- 新增 `typeflow/summary_contained_return_writes.py`，独立拥有 contained-object 与 return-field definite/maybe
  materialization；`SummaryEffectApplication` 仅保留阶段编排。
- 保持 contained object identity、return object materialization、maybe join 与 field ownership 语义；TypeFlow
  `2148 passed / 383 subtests`，coding-standard strict `970 modules / 0 findings`，提交 `d00bb53a`。

### 2026-10-03 PRE-010 TypeFlow field-index writes

- 将 `SummaryEffectApplication._apply_summary_field_index_writes` 的 required/maybe 两条路径迁入
  `summary_field_index_writes.py`，通过最小 host contract 复用 receiver lookup、unknown-index 更新、静态事实更新
  与 maybe join；总控只保留阶段编排和兼容入口。
- 保持 delete-slot 屏蔽、materialization-site、字段路径解析、静态容器事实和 ownership 语义；
  `tests/unit/test_typeflow.py` `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`（既有 48 warnings），
  compileall/Ruff 通过，coding-standard strict `971 modules / 0 findings`；提交 `80410a4b`、`6f8fc9ce`。
- 该批次继续收窄 summary 长方法，但 TypeFlow 其余 summary/builtin 长方法、三大 composition root 和 PRE-013 最终门禁仍未完成。

### 2026-10-03 PRE-010 TypeFlow direct-index writes

- 将 `SummaryEffectApplication._apply_summary_index_writes` 的 required/maybe 两条路径迁入
  `summary_index_writes.py`，通过最小 host contract 复用 materialization、unknown-index、静态事实更新与 maybe join；
  总控只保留阶段编排和兼容入口。
- 保持 delete-slot 屏蔽、receiver expression、materialization-site、静态容器事实和 ownership 语义；
  `tests/unit/test_typeflow.py` `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`（既有 49 warnings），
  compileall/Ruff 通过，coding-standard strict `972 modules / 0 findings`；提交 `62dd6a70`。
- 该批次继续收窄 summary effect 长方法，但 TypeFlow 其余 summary/builtin 长方法、三大 composition root 和 PRE-013 最终门禁仍未完成。

### 2026-10-03 PRE-010 TypeFlow builtin keyword signature boundary

- 新增 `typeflow/builtin_method_signatures.py`，将 `BuiltinMethodKwargs` 中纯 builtin keyword signature 判定迁入独立模块；
  通过最小 `BuiltinMethodSignatureHost` contract 读取 type-object builtin 能力，root 仅保留兼容入口和后续 kwargs 阶段编排。
- 保持 contains/copy、字符串、序列、字典、集合的参数名与必需参数数量、dispatch 顺序及诊断行为；compileall、Ruff、目标
  BasedPyright `0 errors / 0 warnings`、coding-standard strict `979 modules / 0 findings` 与 TypeFlow
  `2129 passed / 383 subtests` 通过，提交 `29674b0f`。
- 该批次只拆离无状态 signature 分析，不改变递归算法、ownership、HIR/MIR/LLVM ABI；其余 builtin 长方法、三大 composition root
  完整迁移和 PRE-013 最终全量门禁仍未完成。

### 2026-10-03 PRE-010 TypeFlow builtin signature family split

- 将 `builtin_method_signatures.py` 内的字符串、序列/range、字典和集合 signature 判定分别提取为纯 helper；入口只负责
  type-object、contains/copy 优先级和 family 顺序编排。
- 保持每个 builtin 的参数名、必需参数数量和原有优先级；compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings` 与
  TypeFlow `2129 passed / 383 subtests` 通过，提交 `b0d56927`。
- 该批次继续只处理无状态表驱动逻辑；递归算法、三大 composition root 完整迁移和 PRE-013 最终全量门禁仍未完成。

### 2026-10-03 PRE-010 TypeFlow builtin sequence dispatch split

- 将 `BuiltinSequenceMethodPhase._infer_builtin_sequence_method` 按 copy、字符串和 list mutation 三个真实职责拆成
  独立 helper；入口只保留 sentinel 分派，确保 tuple/array/range 的后续 index/count analyzer 仍可接管未处理调用。
- 保持静态常量、object identity、字符串调用、list 参数校验与错误文本；TypeFlow `2129 passed / 383 subtests`、目标
  BasedPyright `0 errors / 17 existing warnings`、coding-standard strict `979 modules / 0 findings`、Ruff/compileall 通过，
  提交 `acec7354`。
- 中途发现并修复非字符串 receiver 的 sentinel 回归；最终窄回归全绿。递归算法、三大 composition root 完整迁移和 PRE-013
  最终全量门禁仍未完成。

### 2026-10-03 PRE-010 TypeFlow custom method effects boundary

- 新增 `typeflow/builtin_method_custom_effects.py`，将用户方法 summary effect 的 class/method layer 遍历、泛型特化、
  receiver narrowing 和 summary join 从 `engine_builtin_method_effects.py` 迁出；engine root 仅保留兼容入口。
- 保持无 receiver/有 receiver 两条调用路径、interface receiver 映射、stop-iteration 过滤、summary 求解与 materialization-site
  传递；TypeFlow `2129 passed / 383 subtests`、目标 BasedPyright `0 errors / 41 existing warnings`、coding-standard strict
  `980 modules / 0 findings`、Ruff/compileall 通过，提交 `1c51922d`。
- 该批次保留递归 summary analyzer，不做机械算法拆分；三大 composition root 完整迁移和 PRE-013 最终全量门禁仍未完成。

### 2026-10-03 PRE-010 TypeFlow builtin attribute surface

- 将 `MethodSurface._type_has_attr` 中 list/ilist/dict/set/tuple/array/range/iterator/string/slice 的静态属性白名单迁入
  `_builtin_type_has_attr` 纯 helper；class/interface/type-object 与 primitive 动态查询仍由宿主负责。
- 保持属性存在性、type-object dispatch、primitive operator 和 interface lookup 顺序；TypeFlow `2129 passed / 383 subtests`、
  目标 BasedPyright `0 errors / 65 existing warnings`、coding-standard strict `980 modules / 0 findings`、Ruff/compileall 通过，
  提交 `6ecc96f3`。
- 该批次只收窄静态表驱动职责，不改变 method summary、ownership、HIR/MIR/LLVM ABI；composition root 与 PRE-013 最终门禁仍未完成。

### 2026-10-03 PRE-010 TypeFlow nested field-index-field orchestration

- 将 `SummaryEffectApplication._apply_summary_field_index_field_writes` 的 required/maybe 两个循环迁入
  `summary_field_index_field_writes.py`，通过最小 host contract 统一调用单项写入 helper；总控只保留阶段编排和兼容入口。
- 保持 delete-slot、field path、materialization-site、maybe join、ownership 和单项写入顺序；
  `tests/unit/test_typeflow.py` `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`（既有 20 warnings），
  compileall/Ruff 通过，coding-standard strict `974 modules / 0 findings`；提交 `a056b379`。
- 该批次只抽离 orchestration，不拆散递归/索引单项算法；TypeFlow 其余 summary/builtin 长方法、三大 composition root 和 PRE-013 最终门禁仍未完成。

### 2026-10-03 PRE-010 TypeFlow summary effect orchestration

- 将 `SummaryEffectApplication._apply_summary_effects` 的 binding → field/index → contained/return → delete 顺序编排迁入
  `summary_effect_orchestration.py`，并把 delete-slot 集合计算放入同一 orchestration 模块；root 只保留兼容入口。
- 保持 effect 阶段顺序、delete lookup snapshot、写入屏蔽槽位、ownership 和 materialization-site 传递；
  `tests/unit/test_typeflow.py` `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`（既有 13 warnings），
  compileall/Ruff 通过，coding-standard strict `975 modules / 0 findings`；提交 `b82ec32b`。
- 递归/索引单项 analyzer 未被机械拆散；TypeFlow 其余 builtin 长方法、三大 composition root 和 PRE-013 最终门禁仍未完成。

### 2026-10-03 PRE-010 TypeFlow builtin method type effects

- 将 `BuiltinMethodEffects._apply_named_builtin_type_effects` 的单 receiver-type builtin 分派迁入
  `builtin_method_type_effects.py`，通过最小 host contract 保持 kwargs normalization、sort callback、StopIteration、mutation
  与 readonly 分支顺序；root 只保留兼容入口。
- 保持 sort reverse/key callback、iterable consumption、mutation/readonly effect 和 `stop_iteration_only` 语义；
  `tests/unit/test_typeflow.py` `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`（既有 52 warnings），
  compileall/Ruff 通过，coding-standard strict `976 modules / 0 findings`；提交 `807e0212`。
- 该批次只抽离 receiver-type orchestration，不改变 builtin 算法；其余 builtin 长方法、三大 composition root 和 PRE-013 最终门禁仍未完成。

### 2026-10-03 PRE-010 TypeFlow named method effect orchestration

- 将 `BuiltinMethodEffects._apply_method_call_effects_named` 的无 kwargs、unknown receiver、type-object、builtin normalization
  和 custom fallback 编排迁入 `builtin_method_effect_orchestration.py`，通过窄 host contract 保持原分支顺序；root 只保留兼容入口。
- 保持 unknown external policy、type-object dispatch、receiver type join、builtin/custom fallback 和 `stop_iteration_only` 语义；
  `tests/unit/test_typeflow.py` `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`（既有 41 warnings），
  compileall/Ruff 通过，coding-standard strict `977 modules / 0 findings`；提交 `5ccb8d93`。
- 该批次只抽离总分派编排，不改变 custom summary 递归算法；其余 builtin 长方法、三大 composition root 和 PRE-013 最终门禁仍未完成。

### 2026-10-03 PRE-010 tools callable cleanup gate reader

- 将 `callable_storage_prepare_02.py::run` 开头的 callable copy/free/destructor 显式 `clean` 证据判定迁入
  `callable_storage_prepare_cleanup.py`，通过最小 reader contract 读取权威源码；gate state 字段、fail-closed 布尔证据和后续阶段顺序不变。
- 验证：compileall、Ruff、coding-standard strict `978 modules / 0 findings`、container cleanup structure `8 passed / 18 subtests`；
  helper 运行时证据 `callable_cleanup_helpers_require_explicit_clean=True`，提交 `d6a3511e`。
- 初次全量 gate 结果为 `92 passed / 3 failed / 746 subtests`；失败定位为已迁移公共 parameter orchestrator 的陈旧 gate reader，新增 reader 对应 check 为 true。

### 2026-10-03 PRE-010 tools callable cleanup gate compatibility

- 修正 `callable_storage_prepare_03.py` 的证据读取，使 `function_param_entry_resolved_type_fallback` 同时识别
  `FunctionParamLoweringOrchestrator.class_param_name` 公共职责入口和旧兼容私有入口；不改变 MIR 实现或 gate fail-closed 规则。
- 针对前述 3 个失败的精准 gate 回归先为 `3 passed / 92 deselected`，随后完整 gate 复核为 `95 passed / 746 subtests`；compileall、Ruff、coding-standard strict `978 modules / 0 findings` 与 container cleanup structure `8 passed / 18 subtests` 通过，提交 `c2105ed6`。

### 2026-10-03 PRE-010 tools callable cleanup reader contract

- 将 `callable_cleanup_helpers_require_explicit_clean` 从动态 host Protocol 改为显式 `method_source`、calls source 和
  container cleanup source 参数，消除增量 gate state 的 Callable 不变性冲突；不改变 fail-closed 证据规则。
- compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`、coding-standard strict `980 modules / 0 findings` 与完整
  runtime optimization gate `95 passed / 746 subtests` 通过，提交 `50d434fa`。

### 2026-10-03 PRE-010 tools destructor-policy schema checks

- 将 `destructor_policy.validate` 的 direct-raise、direct-propagating-call 和 staticmethod IR 三组重复布尔校验迁入
  `_validate_true_fields`，保留字段缺失、失败字段和 fail-closed 错误文本契约。
- compileall、Ruff、目标 BasedPyright `0 errors / 27 existing warnings`、coding-standard strict `980 modules / 0 findings`，
  destructor-policy 精准回归 `4 passed / 11 subtests` 通过，提交 `7593e200`；其余 gate validator 仍待分批处理。

### 2026-10-03 PRE-010 TypeFlow builtin expected annotations

- 将 `MethodExpectedTypes._builtin_method_param_expected_annotations_for_type` 按字符串、序列/range、字典和集合拆为纯
  family helper；root 只保留 contains 优先级与 receiver-kind 顺序编排。
- 保持 element storage、tuple union、dict default expected-return、sort callback 和参数名契约；TypeFlow
  `2129 passed / 383 subtests`、目标 BasedPyright `0 errors / 29 existing warnings`、coding-standard strict
  `980 modules / 0 findings`、Ruff/compileall 通过，提交 `191021a8`。

### 2026-10-03 PRE-010 TypeFlow container constructor dispatch

- 将 `ContainerConstructors._infer_container_constructor_call` 的 tuple 与 list/set shape 分派迁入独立 helper；dict 路径、
  static entries、dynamic sized iterable、set hashability 和 ownership metadata 顺序保持不变。
- TypeFlow `2129 passed / 383 subtests`、目标 BasedPyright `0 errors / 61 existing warnings`、coding-standard strict
  `980 modules / 0 findings`、Ruff/compileall 通过，提交 `4a61759e`。

### 2026-10-03 PRE-010 TypeFlow indexed-field writes

- 将 `SummaryEffectApplication._apply_summary_index_field_writes` 的 required/maybe 两条路径迁入
  `summary_index_field_writes.py`，通过最小 host contract 复用 container restore、materialization、unknown-index-field、
  static owner 和 maybe join；总控只保留阶段编排和兼容入口。
- 保持 delete-slot 屏蔽、receiver expression、field path、materialization-site、静态容器事实和 ownership 语义；
  `tests/unit/test_typeflow.py` `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`（既有 38 warnings），
  compileall/Ruff 通过，coding-standard strict `973 modules / 0 findings`；提交 `2cfe5542`。
- 该批次继续收窄 summary effect 长方法，但 TypeFlow 其余 summary/builtin 长方法、三大 composition root 和 PRE-013 最终门禁仍未完成。

### 2026-10-04 PRE-002 F821/F401 与 BasedPyright 基线刷新

- 排除登记的 `cyc/grammar/antlr/` 生成目录后，`ruff check cyc typeflow tools --select F821,F401` 通过；生成源仍保留其
  工具链产生的 2 条 F401，不计入手写债务。
- 重新运行 `basedpyright cyc typeflow tools --outputjson`：`1,053 files / 1,073 errors / 21,595 warnings`；errors
  全部来自 `cyc/grammar/antlr/`（1,032）与 `cyc/grounding/primitive_types.py`（41）登记的生成/来源边界，手写
  `cyc/`、`typeflow/`、`tools/` 均为 0 errors。warnings 仍作为后续规范库存，不以 baseline 掩盖。

### 2026-10-04 PRE-010 TypeFlow summary delete join

- 将 `engine_summary_solver.py` 的 parameter delete effects 提取与 definite/maybe child delete 合并迁入
  `summary_delete_join.py`；使用显式 callback 参数传递 extraction contract，避免新模块反向依赖 solver facade。
- 保持 summary iteration、delete-set union、field/index path 布局和 convergence 行为；TypeFlow `2129 passed / 383 subtests`，
  Ruff/compileall 通过，目标 BasedPyright `0 errors`（82 existing warnings），提交 `0b4e513f`。
- 该批次只收口 delete join 职责；summary return-field、递归求解及其他 TypeFlow 长方法仍待处理。

### 2026-10-04 PRE-010 TypeFlow summary return-field join

- 将 `engine_summary_solver.py` 的 definite/maybe return-field write roots 提取与 summary union 迁入
  `summary_return_field_writes.py`，通过只读 `SummaryWriteStateView` 传递当前写入快照；solver 保留 callback 装配和
  convergence 顺序，不改变 return-field materialization 或 ownership。
- TypeFlow `2129 passed / 383 subtests`，Ruff/compileall 通过，目标 BasedPyright `0 errors`（80 existing warnings），
  提交 `b9ed024e`；递归求解、其他 summary/builtin 长方法和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow nested summary writes

- 将 `engine_summary_solver.py` 的 index/field-index/contained nested write extraction 与 union 迁入
  `summary_nested_writes.py`，通过显式 extraction/join callbacks 传递协作边界；solver 保留 summary convergence 顺序。
- TypeFlow `2129 passed / 383 subtests`，Ruff/compileall 通过，目标 BasedPyright `0 errors`（77 existing warnings），
  提交 `7a059a22`；summary solver 递归本体、其他 TypeFlow 长方法和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow direct summary writes

- 将 `engine_summary_solver.py` 的 global/captured、parameter field/index/field-index write 编排迁入
  `summary_direct_writes.py`；root 仅组合 direct 与 nested state，并保留原有 callback 与 effect join 顺序。
- TypeFlow `2129 passed / 383 subtests`，Ruff/compileall 通过，目标 BasedPyright `0 errors`（77 existing warnings），
  提交 `78ba6194`；递归 solver、其他 summary/builtin 长方法和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow summary state copy

- 将 convergence iteration 的完整 `FunctionSummary` effect-state 字段复制迁入 `summary_state_copy.py`；solver 只保留
  snapshot copy 调用，不改变字段顺序、ownership 或收敛比较。
- TypeFlow `2129 passed / 383 subtests`，Ruff/compileall 通过，目标 BasedPyright `0 errors`（76 existing warnings），
  提交 `a89c07b6`；递归 solver、其他 summary/builtin 长方法和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow summary write-state composition

- 将 `engine_summary_solver.py` 的 direct+nested summary write-state 组装迁入
  `summary_write_state.py`；保留字段顺序、summary iteration 和 convergence 语义。
- TypeFlow `2129 passed / 383 subtests`，Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `8bee675f`；
  其他 summary/builtin 长方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow summary iteration composition

- 将 `engine_summary_solver.py` 的 effect contract 校验、return-field join 与下一轮 snapshot 组装迁入
  `summary_iteration.py`；solver 仅保留迭代循环、收敛判断和状态复制，删除不再使用的 snapshot facade 包装。
- TypeFlow `2129 passed / 383 subtests`，Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `4b163db1`；
  其他 summary/builtin 长方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow summary metadata

- 将 `engine_summary_solver.py` 的 return/parameter metadata 初始化迁入 `summary_metadata.py`，使用显式
  `SummaryReturnMetadataResolvers` callback bundle；声明优先级、直接返回来源解析和参数名布局保持不变。
- TypeFlow `2129 passed / 383 subtests`，Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `d540bc74`；
  其他 summary/builtin 长方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow summary analysis context

- 将 `engine_summary_solver.py` 的 active-summary、effect-stack、return-annotation-stack 和 CFG 分析生命周期迁入
  `summary_analysis.py`，通过 `SummaryAnalysisCallbacks` 显式传递参数准备、CFG 构造和分析能力。
- TypeFlow `2129 passed / 383 subtests`，Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `e9bc44c9`；
  其他 summary/builtin 长方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 tools run/validate AST recheck

- 对 `tools/*.py` 重新执行 AST 复核，未发现 300–541 行的 `run` 或 `validate` 函数/方法；该历史长方法
  待办关闭。剩余 tools gate reader/schema/lifecycle 命名与全量规范门禁仍保持未完成。

### 2026-10-04 PRE-010 TypeFlow external summary materialization

- 将 `external_function_summary_phase.py` 的外部函数 return/effect/delete/write metadata 物化迁入
  `external_summary_materialization.py`；phase facade 仅保留显式 `ExternalFunctionSummaryHost` 转发，声明字段
  顺序和外部 summary 行为保持不变。
- 目标 BasedPyright `0 errors`、Ruff/compileall 通过；TypeFlow 先修复一处遗漏的
  `param_field_index_field_deletes` 后完整 `2129 passed / 383 subtests`，提交 `67e3ac09`。

### 2026-10-04 PRE-010 TypeFlow summary return mapping

- 将 `engine_summary_values.py` 的 summary object/contained ownership ID、local-ref、ref-target 与 param-ref
  映射迁入 `summary_return_mapping.py`；保留 materialization-site、参数名映射、lvalue 合并和 const 处理顺序。
- TypeFlow `2129 passed / 383 subtests`，Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `010d0fc0`；
  其他 summary/builtin 长方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-001 TypeFlow Protocol docstrings

- 为 `summary_return_field_writes.py::SummaryWriteStateView` 的 13 个 property contract 补齐中文 Google-style
  docstring，并分行唯一超长 callback 签名；全仓 coding-standard strict 复核为 `994 modules / 0 findings`。
- 目标 TypeFlow summary 精准测试 `158 passed / 54 subtests`，Ruff/compileall 通过，提交 `e010bc32`。

### 2026-10-04 PRE-010 TypeFlow summary lvalue mapping

- 将 `engine_summary_values.py` 的 field/index/index-dynamic lvalue target、owner 和静态索引映射迁入
  `summary_lvalue_mapping.py`；保留对象 ID、参数名、动态索引 hashability 与 nested owner 语义。
- TypeFlow `2129 passed / 383 subtests`，Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `10772833`；
  其他 summary/builtin 长方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow summary const mapping

- 将 `engine_summary_values.py` 的递归 `AbstractValue`、tuple 与 `list_prefix` const materialization 迁入
  `summary_const_mapping.py`；宿主仅注入 summary return value callback，保持 identity/UNKNOWN_CONST 语义。
- TypeFlow `2129 passed / 383 subtests`，Ruff/compileall 通过，目标 BasedPyright `0 errors`，提交 `4b29a4ae`；
  其他 summary/builtin 长方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow definite field delete

- 将 `summary_delete_effects.py` 的 definite parameter-field delete loop 提取为独立 helper；保持
  lookup environment、deleted-slot materialization、region deletion 与后续 index/delete phase 顺序。
- delete-effects 精准回归 `38 passed`，Ruff/compileall 通过，提交 `0b51e387`；其余 delete shape、summary/builtin
  长方法和最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow definite delete shape helpers

- 将 `summary_delete_effects.py` 的 definite parameter index、field-index、index-field 与
  field-index-field 四组 shape loop 分别提取为独立 helper；`apply_summary_definite_deletes` 仅保留
  field/index effect family 的顺序编排，保持 lookup environment、unknown-index 分支、deleted-slot
  materialization、ownership 与 region deletion 语义不变。
- delete-effects 精准回归 `38 passed`，Ruff/compileall 通过，提交 `c99446eb`；其余 maybe delete、
  summary/builtin 长方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow summary field/index write helpers

- 将 `summary_field_index_writes.py` 与 `summary_index_field_writes.py` 的 definite/maybe 写入循环分别提取为
  shape helper；入口仅负责 definite → maybe 顺序，保持删除屏蔽、unknown-index、静态事实恢复、ownership 与 join 语义。
- TypeFlow 完整回归 `2129 passed / 383 subtests`，精准 summary 回归 `386 passed / 64 subtests`，Ruff/compileall 通过，
  提交 `61017964`；TypeFlow 其余大方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow builtin stop-effect helper

- 将 `builtin_method_type_effects.py` 的 StopIteration-only sort/iterable effect 分支提取为独立 helper；入口仅保留
  builtin 参数归一化、receiver mutation 判断和 mutation/readonly dispatch，保持 sort reverse/key、iterable consumption
  与 stop-prefix effect 顺序。
- TypeFlow 完整回归 `2129 passed / 383 subtests`，精准 method/stop/effect 回归 `398 passed / 63 subtests`，
  Ruff/compileall 通过，提交 `c9c52b0c`；其他 TypeFlow 大方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow static membership family helpers

- 将 `engine_static_membership.py` 的 tuple/list/set、dict/keys/values/items view 与 iterator membership 分别提取为
  family helper；入口仅保留 unknown-const guard 与 family dispatch，保持静态事实、dynamic marker、prefix 与 overlap
  判定顺序。
- TypeFlow 完整回归 `2129 passed / 383 subtests`，membership 精准回归 `168 passed / 13 subtests`，Ruff/compileall 通过，
  提交 `fd8f1d9a`；其他 TypeFlow 大方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow builtin method surface families

- 将 `engine_method_surface.py::_builtin_type_has_attr` 的内建属性白名单按 sequence、mapping/set 与 string family
  拆为独立 helper；组合入口仅负责 family 结果合并，保持属性白名单和 dispatch 语义。
- TypeFlow 完整回归 `2129 passed / 383 subtests`，method/attr/surface 精准回归 `169 passed / 53 subtests`，Ruff/compileall
  通过，提交 `3c0db63e`；其他 TypeFlow 大方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow receiver dispatch helper

- 将 `builtin_method_effect_orchestration.py` 的 receiver-specific builtin/custom effect 分支循环迁入独立 dispatch
  helper；入口仅保留无 kwargs、unknown receiver、type-object 和 normalized builtin fallback 顺序。
- TypeFlow 完整回归 `2129 passed / 383 subtests`，method/effect/custom 精准回归 `345 passed / 63 subtests`，Ruff/compileall
  通过，提交 `de9cef2e`；其他 TypeFlow 大方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow lazy iterator next effects

- 将 `engine_lazy_iterator_effects.py` 的 normal next 与 StopIteration-only next effect 分为独立 helper；入口仅按模式
  选择路径，保持 pending/current/stop group、branch join 和 exhausted-prefix 语义。
- TypeFlow 完整回归 `2129 passed / 383 subtests`，lazy/iterator/stop_iteration 精准回归 `232 passed / 24 subtests`，
  Ruff/compileall 通过，提交 `eee77e79`；其他 TypeFlow 大方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-010 TypeFlow slice/tuple index facts

- 将 `engine_field_assignment.py` 的 slice 与 tuple static index fact 更新迁入独立 helper；`_update_static_index_fact`
  仅保留 slice → tuple → list/prefix → dict 的 family 顺序，保持 out-of-range 诊断、prefix tail 与 unknown value 语义。
- TypeFlow 完整回归 `2129 passed / 383 subtests`，assign/index/slice 精准回归 `341 passed / 16 subtests`，Ruff/compileall
  通过，提交 `7f250b59`；其他 TypeFlow 大方法、composition-root 完整迁移和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-002 tools gate evidence payload

- 为 `compiler_gate_evidence.py` 增加统一 `GateEvidence` TypedDict，明确阶段 evidence 的 guard、matrix、missing/
  uncategorized 与 completion 字段；不改变输出 JSON、schema 或 fail-closed 判定。
- Ruff/compileall 通过，gate evidence 精准回归 `10 passed / 30 subtests`，提交 `dde25712`；tools 其他动态 payload、
  reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-002 tools gate evidence typing cleanup

- 为 gate evidence 的 `checks`、category lists、nested summary 与 failing field collection 补齐显式 `object`/`str`
  收窄，移除该模块新增 TypedDict 后暴露的 unknown 类型传播。
- BasedPyright `tools/compiler_gate_evidence.py` 达到 `0 errors / 0 warnings`，Ruff/compileall 和 gate evidence 精准回归
  `10 passed / 30 subtests` 通过，提交 `e464c89c`；tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和
  PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-002 tools gate combine typing cleanup

- 收口 `compiler_gate_combine.py` 的 Fibonacci extra IR guard list、completion reason 字符串和不必要 runtime type check；
  不改变 gate summary、full-goal blocker 或 fail-closed 语义。
- BasedPyright `tools/compiler_gate_combine.py` 达到 `0 errors / 0 warnings`，Ruff/compileall 与 gate dependency structure
  精准测试 `1 passed / 19 subtests` 通过，提交 `70933f32`；tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和
  PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-002 tools gate blocker evidence typing

- 将 `compiler_gate_blockers.py` 的 stage evidence 参数收窄为 `Mapping[str, object]`，为 blocker detail、completion blocker
  列表与 evidence matrix 补齐显式类型；不改变 blocker status、completion matrix 或 fail-closed 逻辑。
- BasedPyright `tools/compiler_gate_blockers.py` 达到 `0 errors / 0 warnings`，Ruff/compileall 与 gate dependency structure
  精准测试 `1 passed / 19 subtests` 通过，提交 `2013c6c1`；tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和
  PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-002 tools schema runtime typing

- 为 `compiler_gate_schema_runtime.py` 增加动态 schema validator Protocol，收窄 Fibonacci timing samples、IR guard、O0
  inline body、summary ratio 与 command runner 的 JSON object 边界；不改变 schema 错误契约或 gate 判定。
- BasedPyright `tools/compiler_gate_schema_runtime.py` 达到 `0 errors / 0 warnings`，Ruff/compileall 与 schema 精准回归
  `8 passed / 654 subtests` 通过，提交 `56d3422f`；tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和
  PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-002 tools external lifecycle schema typing

- 收口 `compiler_gate_schema/external_lifecycle_01..04.py` 与 `external_lifecycle_final.py` 的 nested summary、checks、
  errors 与 dynamic IR payload 类型，保持 schema 错误前缀、fail-closed 字段检查和通过顺序。
- 五个 validator 均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 与 schema 精准回归 `8 passed / 654 subtests`
  通过，提交 `b5a19dd6`；tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-013 BasedPyright inventory refresh

- 重新运行 `basedpyright cyc typeflow tools --outputjson`：`1,064 files / 1,073 errors / 21,583 warnings`；排除登记的
  ANTLR 与 primitive registry 来源边界后，手写 `cyc/`、`typeflow/`、`tools/` 为 `0 errors / 16,928 warnings`。
- coding-standard strict 已为 `994 modules / 0 findings`；BasedPyright warnings 仍是后续类型边界库存，不能宣称全量
  `0/0`，composition-root 和 PRE-013 长门禁仍未完成。

### 2026-10-04 PRE-002 tools destructor policy schema typing

- 收口 `compiler_gate_schema/destructor_policy.py` 的 checks、各类 IR object、动态嵌套检查与 errors 数组类型。
- BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 与 schema 精准回归 `12 passed / 665 subtests` 通过，提交 `f1ecebd7`；
  tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-002 tools fibonacci schema typing

- 收口 `compiler_gate_schema/fibonacci.py` 的 timing、ratio、IR guard、extra optimization guard 与 native guard payload 类型。
- BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 通过；Fibonacci schema/组合精准测试 `4 passed / 11 subtests`，
  命令构造测试 `1 passed`，提交 `2ef717be`。运行 gate 的长测试未纳入本批次；其他 tools 动态 payload、TypeFlow/cyc 类型库存和
  PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-002 tools primitive support schema typing

- 收口 `compiler_gate_schema/primitive_support.py` 的 registry、lookup、MIR/O0、optimized residual、conversion 与 fallback payload 类型。
- BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 通过；primitive-support 精准回归 `2 passed / 3 subtests`，提交 `673b602b`；
  tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-002 tools exception ABI schema typing

- 收口 `compiler_gate_schema/exception_abi.py` 的 legacy inventory、boundary policy、payload escape 与 Cy-source totals payload 类型。
- BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 通过；相关 gate/schema 行为测试 `2 passed`，提交 `84cea3fb`；
  tools reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍待处理。

### 2026-10-04 PRE-002 tools schema validator sweep

- 重新扫描 `tools/compiler_gate_schema/*.py` 的 11 个手写 validator：全部达到 BasedPyright `0 errors / 0 warnings`；该结果只覆盖
  schema validator 子树，不等价于整个 `tools/` 类型门禁完成。

### 2026-10-04 PRE-002 tools low-risk utility typing

- 收口 `json_contracts.py` 的 JSON object/array narrowing、`codegen_ir_helpers.py` 的 llvmlite fixture return boundary，以及
  `cy_lljit_migration_inventory.py` 的 subprocess JSON payload cast；三者均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall
  通过，LLJIT migration 相关精准回归 `2 passed`，提交 `0c2ce596`。

### 2026-10-04 PRE-002 tools low-warning audit typing

- 收口 `cy_lljit_producer_plan.py`、`cy_lljit_status_blockers.py`、`typeflow_report_core.py`、`compiler_gate_primitives.py` 与
  `cy_lljit_status.py` 的列表/映射构造、subprocess JSON、字符串拼接和返回值边界；五个模块均达到 BasedPyright `0 errors / 0 warnings`，
  Ruff/compileall 通过，LLJIT blocker 精准回归 `1 passed`，提交 `b728c31a`。

### 2026-10-04 PRE-002 tools audit gate typing

- 收口 `exception_abi_cy_audit.py` 的摘要行列表与格式化边界，以及 `compiler_runtime_optimization_gate.py` 的动态 gate step
  Protocol、兼容测试 seam 和调用返回值；两者均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，异常审计 batch
  summary 精准回归 `4 passed`，提交 `4ec972fa`。

### 2026-10-04 PRE-002 tools embedded TypeFlow report typing

- 收口 `typeflow_report_embedded.py` 的 AST visitor override、类状态字段与文件写入返回值；BasedPyright 达到 `0 errors / 0 warnings`，
  Ruff/compileall 通过，提交 `0d2e0dec`。

### 2026-10-04 PRE-002 tools LLJIT audit CLI typing

- 收口 `cy_lljit_audit_cli.py` 的 argparse Action、JSON 文件写入与多段诊断字符串返回值；BasedPyright 达到 `0 errors / 0 warnings`，
  Ruff/compileall 通过，CLI 精准回归 `3 passed`，提交 `90ba91a6`。

### 2026-10-04 PRE-002 tools compiler gate CLI typing

- 为 `compiler_gate_cli.py` 建立 argparse Namespace 与延迟 `run_gate` Protocol，收口 JSON payload、CLI 输出和路径写入边界；
  BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 通过，提交 `e3a41a14`。

### 2026-10-04 PRE-002 tools primitive support gate typing

- 为 `compiler_gate_primitive_support.py` 建立 LLJIT runtime capability Protocol，收口探针 summary 与生成器返回值；BasedPyright 达到
  `0 errors / 0 warnings`，Ruff/compileall 通过，primitive-support 精准回归 `2 passed / 3 subtests`，提交 `0066dfe1`。

### 2026-10-04 PRE-002 tools residual audit typing

- 收口 `external_lifecycle_prepare_01.py` 的 root/source 边界与 `exception_abi_audit_summary.py` 的 summary mapping/格式化列表；
  两个模块均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，异常审计 summary/format 精准回归 `14 passed`，提交 `5bdc2f93`。

### 2026-10-04 PRE-002 tools callable storage schema typing

- 收口 `compiler_gate_schema/callable_storage_abi.py` 的 checks、representative shapes、递归子访问器违例与 errors 数组类型。
- BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 与 schema 精准回归 `11 passed / 656 subtests` 通过，提交 `ae63592a`；
  tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍待处理。
2026-10-04 PRE-002 tools callable-storage prepare state typing：为 `compiler_gate_steps/callable_storage_prepare_04.py` 建立局部
`_CallableStoragePrepareState` Protocol，显式建模源码 reader、递归 callable-storage metadata、variant/tuple/ref 子访问证据与
跨阶段结果容器；不改变 gate 扫描、fail-closed 判定或编译器/运行时 ABI。BasedPyright `0 errors / 0 warnings`，Ruff/compileall
通过，callable-storage 结构精准回归 `2 passed / 93 deselected`，提交 `ee8526df`。
2026-10-04 PRE-002 tools callable-storage probe state typing：为 `callable_storage_prepare_07.py` 与 `callable_storage_workspace_09.py`
建立局部 Protocol，显式建模编译/链接/JIT 回调、临时路径、错误传播和 vref/variant IR evidence 映射；不改变探针源码、
异常 fail-closed 边界或 ABI。BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，callable-storage structure
精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `e06992e7`。
2026-10-04 PRE-002 tools callable-storage workspace state typing：为 `callable_storage_workspace_01.py` 建立局部 Protocol，显式
建模 type-object callable probe 的临时路径、执行回调、错误传播和七组 IR evidence 映射；不改变 gate 探针或 ABI。BasedPyright
`0 errors / 0 warnings`，Ruff/compileall 通过，callable-storage structure 精准回归 `1 passed / 94 deselected / 29 subtests`，
提交 `1b41c754`。
2026-10-04 PRE-002 tools callable-storage workspace probe typing：为 `callable_storage_workspace_02.py`、`03.py`、`04.py`、`06.py`、
`07.py`、`08.py` 建立局部 Protocol，显式建模各 callable/vref/variant probe 的回调、临时目录、错误传播和 IR evidence 映射；
不改变 gate 探针、fail-closed 证据或 ABI。六个模块均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，
callable-storage structure 精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `5a8d0c89`。
2026-10-04 PRE-002 tools callable-storage vref workspace typing：为 `callable_storage_workspace_05.py` 建立局部 Protocol，显式
建模 vref callable/tuple/array probe 的执行回调、临时目录、错误传播和七组 IR evidence 映射；不改变 gate 探针或 ABI。BasedPyright
`0 errors / 0 warnings`，Ruff/compileall 通过，callable-storage structure 精准回归 `1 passed / 94 deselected / 29 subtests`，
提交 `4315d4f2`。
2026-10-04 PRE-002 tools Fibonacci benchmark CLI typing：为 `compare_fibonacci_perf.py` 补齐 argparse Namespace Protocol，显式
收窄 benchmark summary、subprocess 返回值、ratio guard 和 JSON 文件写入边界；不改变性能采样、IR/native guard 或 CLI 参数契约。
BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，`tests/unit/test_compare_fibonacci_perf.py` 与
`test_fibonacci_backend_optimization.py` 共 `30 passed / 3 subtests`，提交 `af901a4f`。
2026-10-04 PRE-002 tools callable-storage prepare checks typing：为 `callable_storage_prepare_03.py` 建立局部 Protocol，显式建模
源码 reader、vref/variant/type-object resolved-type fallback、variant-family boundary evidence 与 clean-context scanner；不改变
gate 判定、异常上下文或 ABI。BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，callable-storage structure 精准回归
`1 passed / 94 deselected / 29 subtests`，提交 `13f5dfc9`。
2026-10-04 PRE-002 tools callable-storage probe evidence typing：为 `callable_storage_prepare_06.py` 建立局部 Protocol，显式建模
callable/vref/variant probe 回调、链接/JIT 执行边界、错误传播和完整 IR evidence 映射；不改变探针源码、fail-closed 证据或 ABI。
BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，callable-storage structure 精准回归 `1 passed / 94 deselected /
29 subtests`，提交 `9edff513`。
2026-10-04 PRE-002 tools destructor policy workspace typing：为 `destructor_policy_workspace_08.py` 建立局部 Protocol，显式建模
临时源文件、cleanup/active-unwind IR 片段、路径写入返回值和 fail-closed 检查映射；不改变 destructor policy、zero-cost EH 或 ABI。
BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，destructor workspace 精准回归 `1 passed / 94 deselected / 8 subtests`，
提交 `7cf83cbe`。
2026-10-04 PRE-002 tools destructor policy workspace probes typing：为 `destructor_policy_workspace_04.py` 建立局部 Protocol，显式
建模本地构造器、嵌套 helper、字段 alias 探针的源文件路径、IR checks、错误传播和写入返回值；不改变 destructor policy、zero-cost
EH 或 ABI。BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，destructor workspace 精准回归 `1 passed / 94 deselected /
8 subtests`，提交 `9437631f`。
2026-10-04 PRE-002 tools callable-storage evidence typing：为 `callable_storage_verify_11.py` 建立 `_AbiDescription`、`_AbiPair`、
`_MemberAbiSet` 类型别名和 state Protocol，显式建模 recursive callable-storage ABI evidence、边界结果和稳定 hash 检查；不改变
gate 判定、payload ownership 或 ABI。BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，callable-storage structure 精准
回归 `1 passed / 94 deselected / 29 subtests`，提交 `c41e5a5b`。
2026-10-04 PRE-002 tools external lifecycle probe typing：为 `external_lifecycle_prepare_08.py` 建立局部 Protocol，显式建模生命周期
源码、编译回调、IR reader 和 fail-closed evidence helper；不改变 external lifecycle ABI、cleanup 或错误契约。BasedPyright
`0 errors / 0 warnings`，Ruff/compileall 通过，gate dependency structure 精准回归 `1 passed / 19 subtests`，提交 `d2746d70`。
2026-10-04 PRE-002 tools destructor self/field probe typing：为 `destructor_policy_workspace_03.py` 建立局部 Protocol，显式建模
self/ref/cref/field/local-constructor destructor 探针的源文件路径、IR checks、错误传播和写入返回值；不改变 zero-cost EH、
destructor policy 或 ABI。BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，destructor workspace 精准回归
`1 passed / 94 deselected / 8 subtests`，提交 `7c24125f`。
2026-10-04 PRE-002 tools destructor alias workspace typing：为 `destructor_policy_workspace_05.py` 与 `workspace_06.py` 建立局部
Protocol，显式建模字段 alias、constructor、receiver shadowing 和 nested-helper 探针路径、IR checks、错误传播及写入返回值；
不改变 destructor policy、zero-cost EH 或 ABI。两个模块均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，
destructor workspace 精准回归 `1 passed / 94 deselected / 8 subtests`，提交 `1ec633a8`。
2026-10-04 PRE-002 tools destructor hidden-boundary typing：为 `destructor_policy_workspace_07.py` 建立局部 Protocol，显式建模 hidden
helper/try-finally/manual-del/staticmethod/self-field boundary 探针路径、错误传播和 fail-closed checks；不改变 destructor policy、
zero-cost EH 或 ABI。BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，destructor workspace 精准回归 `1 passed / 94 deselected /
8 subtests`，提交 `1f29a611`。
2026-10-04 PRE-002 tools destructor source probe typing：为 `destructor_policy_workspace_01.py` 建立局部 Protocol，显式建模直接 raise、
user exception、helper/staticmethod 和 nested destructor 探针的路径、IR checks 与错误传播；不改变 zero-cost EH、destructor policy 或 ABI。
BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，destructor workspace 精准回归 `1 passed / 94 deselected / 8 subtests`，
提交 `9fd7b77d`。
2026-10-04 PRE-002 tools destructor self alias probe typing：为 `destructor_policy_workspace_02.py` 建立局部 Protocol，显式建模 self/ref/
cref/branch-local/nested destructor 探针的路径、IR checks、错误传播和写入返回值；不改变 zero-cost EH、destructor policy 或 ABI。
BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，destructor workspace 精准回归 `1 passed / 94 deselected / 8 subtests`，
提交 `ce4eefe3`。
2026-10-04 PRE-002 tools destructor policy summary typing：为 `destructor_policy_finish.py` 建立显式 state Protocol，收窄 checks、错误列表
和全部 direct/helper/self/field/constructor/active-unwind IR evidence 映射；不改变 fail-closed 汇总、zero-cost EH 或 ABI。BasedPyright
`0 errors / 0 warnings`，Ruff/compileall 通过，destructor policy 相关回归 `4 passed / 91 deselected / 11 subtests`，提交 `40ec070c`。
2026-10-04 PRE-002 TypeFlow fixture mapping boundary：为 `typeflow/fixture_runner.py` 的字符串/可选字符串 JSON mapping 建立显式
`dict[str, object]` 边界并移除未使用 `_optional_int` helper；不改变 fixture schema、TypeFlow engine 调用或错误契约。BasedPyright、Ruff、
compileall 均通过，`tests/unit/test_typeflow_fixtures.py` 为 `14 passed / 204 subtests`，提交 `ed6fb2a5`。
2026-10-04 PRE-002 TypeFlow fixture constant tuple boundary：为 `typeflow/fixture_state.py` 的常量 tuple 分支建立显式
`tuple[object, ...]` 边界，消除未知元素类型传播；不改变 fixture 常量解析、返回形状或 TypeFlow 行为。BasedPyright、Ruff、compileall
均通过，`tests/unit/test_typeflow_fixtures.py` 为 `14 passed / 204 subtests`，提交 `af504267`。
2026-10-04 PRE-002 TypeFlow builtin keyword host boundary：为 `typeflow/engine_call_kwargs.py` 收窄 dict/zip/sorted/print/min-max
keyword collaborator 访问，并将 5 处隐式字符串拼接改为显式拼接；不改变 builtin 参数布局、错误诊断或返回顺序。BasedPyright、Ruff、
compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `7f51192a`。
2026-10-04 PRE-002 TypeFlow builtin effect collaborator boundary：为 `typeflow/engine_builtin_method_effects.py` 显式绑定 mutation、
sort、container-fact、parameter-mutation 和 dict-pair 协作者，收窄受保护 host contract 访问；不改变 effect 顺序、ownership 或诊断。
BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `1297b4b4`。
2026-10-04 PRE-002 TypeFlow incremental replay boundary：为 `typeflow/incremental_session.py` 收窄 summary replay、generic specialization、
parameter signature 和 AST literal-eval 边界，并明确无返回值调用结果；不改变缓存失效、依赖重算或 summary 复用语义。BasedPyright、Ruff、
compileall 通过，`tests/unit/test_typeflow.py -k incremental_session` 为 `21 passed`，提交 `01a9773e`。
2026-10-04 PRE-002 TypeFlow summary index host boundary：将 `typeflow/summary_index_writes.py` 的 6 处跨模块 pyright 忽略收敛到
实际属性访问行，保留 summary materialization、unknown-index 和 static-fact 更新的唯一 owner；不改变 index 写入顺序或 ownership。BasedPyright、
Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `985f42d1`。
2026-10-04 PRE-002 HIR adapter part one contract：为 `cy_hir_adapter_part_01.py` 补齐 module/import/class/protocol 分派的 8 个
`@override`，并将 HIR module body list 收窄为 `list[object]`；不改变导入、别名、全局和类收集顺序。BasedPyright、Ruff、compileall 通过，
`tests/unit/test_typeflow_cy_hir_adapter.py` 为 `168 passed`，提交 `1d60879d`。
2026-10-04 PRE-002 HIR adapter part eight contract：为 `cy_hir_adapter_part_08.py` 补齐表达式/类型/赋值/控制流适配的 16 个
`@override`，不改变 HIR 节点分派、引用种类、构造器和异常表达式映射。BasedPyright、Ruff、compileall 通过，HIR adapter 回归
`168 passed`，提交 `a4b037da`。
2026-10-04 PRE-002 HIR adapter part two contract：为 `cy_hir_adapter_part_02.py` 补齐 function/class contract 的 8 个 `@override`，
并显式类型化 fields、methods、known_fields 容器，移除永不为真的 associated-type `None` 比较；不改变函数/类声明和构造器字段发现顺序。
BasedPyright、Ruff、compileall 通过，HIR adapter 回归 `168 passed`，提交 `26dead18`。
2026-10-04 PRE-002 HIR adapter part nine contract：为 `cy_hir_adapter_part_09.py` 补齐 call/name/reference/alias/type-resolution
contract 的 20 个 `@override`，并明确 alias-scope stack pop 的无返回值调用；不改变调用解析、别名作用域或类型解析顺序。BasedPyright、
Ruff、compileall 通过，HIR adapter 回归 `168 passed`，提交 `244623a3`。
2026-10-04 PRE-002 TypeFlow expected-pattern collaborator boundary：为 `typeflow/engine_expected_patterns.py` 显式绑定 annotation、type-object、
pattern subject 和 vref validation 协作者；不改变 isinstance/issubclass/type-is、match pattern 或 deref 期望类型推导。BasedPyright、Ruff、
compileall 通过，pattern 精准回归 `78 passed / 11 subtests`，提交 `5a5dacd7`。
2026-10-04 PRE-002 TypeFlow summary lvalue mapping：为 `summary_lvalue_mapping.py` 的递归 owner/index-dynamic tuple 建立显式
`tuple[object, ...]` 边界，并明确 hash 与 lvalue-set 读取的返回值；不改变参数 owner、静态 index 或动态 index materialization。BasedPyright、
Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `a9784cc2`。
2026-10-04 PRE-002 TypeFlow summary field-index collaborator boundary：为 `summary_field_index_writes.py` 的 definite/maybe 写入路径
显式绑定 field-path lookup、summary materialization、index fact 和 static-fact 协作者；不改变写入顺序、delete slot 过滤或 ownership。BasedPyright、
Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `741df791`。
2026-10-04 PRE-002 TypeFlow summary index-field collaborator boundary：为 `summary_index_field_writes.py` 的 definite/maybe 写入路径
显式绑定 container restore、summary materialization、index fact 和 field-path assign/lookup 协作者；不改变 delete slot 过滤、maybe join 或 ownership。
BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `41b80ce5`。
2026-10-04 PRE-002 TypeFlow sequence method collaborator boundary：为 `builtin_sequence_method_phase.py` 的 copy、string 和 list mutation
helper 显式绑定 host collaborators，并将 3 处错误文案改为显式拼接；不改变静态常量、mutation 校验或返回值语义。BasedPyright、Ruff、compileall
通过，sequence 精准回归 `414 passed / 47 subtests`，提交 `4dd43ca3`。
2026-10-04 PRE-002 TypeFlow callable/index collaborator boundary：为 `engine_callable_and_index.py` 的 cref autobind、generic binding、type-key
substitution 与 slice/index access 显式绑定 host collaborators；不改变 generic 推导、lvalue/cref、slice bounds 或 deallocated-region 检查。BasedPyright、
Ruff、compileall 通过，callable/index 精准回归 `457 passed / 229 subtests`，提交 `3073ac50`。
2026-10-04 PRE-002 TypeFlow summary value collaborator boundary：为 `engine_summary_values.py` 显式绑定 static container/index、field-path、
summary param-ref/return/const 协作者；不改变 static fact 恢复、maybe-deleted 标记、lvalue mapping 或 summary materialization。BasedPyright、Ruff、
compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `c13b4fa9`。
2026-10-04 PRE-002 TypeFlow type-object method collaborator boundary：为 `engine_type_object_method_values.py` 显式绑定 type-object dispatch、
method lookup/specialization 和 static-summary 协作者，并将错误文案拼接显式化；不改变静态方法分派、泛型特化或 invalid target 诊断。BasedPyright、
Ruff、compileall 通过，type-object 精准回归 `81 passed`，提交 `5bd11e15`。
2026-10-04 PRE-002 TypeFlow external summary collaborator boundary：为 `external_summary_materialization.py` 显式绑定外部 return、param write、
field/index write、return-field 和 global metadata 转换器；不改变 summary 字段赋值顺序、SOLVED 状态或 ABI effect。BasedPyright、Ruff、compileall
通过，external summary 精准回归 `54 passed`，提交 `1e8013dc`。
2026-10-04 PRE-002 HIR adapter part seven boundary：为 `cy_hir_adapter_part_07.py` 收窄 return/global metadata mapping，绑定语句、match、
alias-scope 协作者并明确 scope pop 返回值；不改变 HIR statement/match/exception 映射或局部作用域顺序。BasedPyright、Ruff、compileall 通过，
HIR adapter 回归 `168 passed`，提交 `a6b0fbf0`。
2026-10-04 PRE-002 TypeFlow field-value collaborator boundary：为 `engine_field_values.py` 显式绑定 module namespace、field/contained-field
lookup、storage/type annotation 和 method-call 协作者，移除 38 个 protected-host warnings；不改变字段删除/释放检查、method dispatch、payload
ownership 或 TypeFlow 推导行为。目标 BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `fbd13bf8`；
`basedpyright typeflow` 当前为 `7 errors / 6,902 warnings / 0 notes`。
2026-10-04 PRE-002 TypeFlow builtin-method facts collaborator boundary：为 `engine_builtin_method_facts.py` 显式绑定 list/set/dict 静态事实、
prefix/ownership 和 container replacement 协作者，移除 155 个 protected/杂项 warnings；不改变静态事实更新顺序、容器 ownership 或诊断行为。
目标 BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `859ac683`；`basedpyright typeflow` 当前为
`7 errors / 6,747 warnings / 0 notes`。
2026-10-04 PRE-002 TypeFlow StopIteration carrier collaborator boundary：为 `engine_stop_iteration_carriers.py` 显式绑定 carrier/condition/
assignment、len/next 和 summary-effect 协作者，移除 116 个 protected/unused-result warnings；不改变 StopIteration 风险判定、prefix effect、
summary materialization 或 zero-cost EH 语义。目标 BasedPyright、Ruff、compileall 通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交
`f69e1220`；`basedpyright typeflow` 当前为 `7 errors / 6,631 warnings / 0 notes`。
2026-10-04 PRE-002 TypeFlow reference-value collaborator boundary：为 `engine_reference_values.py` 显式绑定 ref/vref/deref、lvalue/addressability
和 field/index value 协作者，移除 67 个 protected/unused-result warnings；不改变引用所有权、borrow/lvalue target、deref 释放检查或 vref 接口
兼容性。目标 BasedPyright、Ruff、compileall 通过，ref/vref/deref 精准回归 `421 passed / 10 subtests`，提交 `f338b85a`；`basedpyright typeflow`
当前为 `7 errors / 6,564 warnings / 0 notes`。
2026-10-04 PRE-002 TypeFlow assignability collaborator boundary：为 `engine_type_assignability.py` 显式绑定 class/interface identity、callable variance、
generic binding 和 target expansion 协作者，移除 85 个 protected/implicit-concat warnings；不改变类型可赋值、接口约束、callable effect 或 generic
variance 语义。目标 BasedPyright、Ruff、compileall 通过，assignability/callable 精准回归 `163 passed / 229 subtests`，提交 `a584ec1e`；
`basedpyright typeflow` 当前为 `7 errors / 6,479 warnings / 0 notes`。
2026-10-04 PRE-004 TypeInferrer semantic session ownership：新增 `TypeInferenceSemanticSession`，统一拥有 `TypeInferenceSession`、模块编排器与
声明编排器；`TypeInferrer` 保留 `_session`、编排器属性和唯一 `infer/_infer_decl` 兼容入口，未改变声明顺序、类型别名解析或推断行为。
目标 HIR BasedPyright、Ruff、compileall 通过，结构/HIR 回归 `21 passed / 26 subtests`，提交 `a71f1a8f`；完整 feature analyzer/service 迁移仍待后续批次。
2026-10-04 PRE-002 TypeFlow StopIteration calls collaborator boundary：为 `engine_stop_iteration_calls.py` 的 builtin/operator、iterable consumption、iterator
protocol、method summary 和 lazy iterator effect 分支显式绑定 host collaborators，移除 83 个 protected/unused-result warnings；目标 BasedPyright、Ruff、
compileall 通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交 `f5808d52`；当前 TypeFlow 快照为 `7 errors / 6,283 warnings`。
2026-10-04 PRE-002 TypeFlow expression StopIteration collaborator boundary：为 `engine_expression_stop_iteration.py` 的 type-object、conditional/boolop、
membership、operator、pattern 和 assignment prefix 分支显式绑定 host collaborators，移除 93 个 protected-use warnings；目标 BasedPyright、Ruff、compileall
通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交 `f749d97c`；当前 TypeFlow 快照为 `7 errors / 6,190 warnings`。
2026-10-04 PRE-002 TypeFlow iterator values collaborator boundary：为 `engine_iterator_values.py` 的 enumerate/zip 静态物化、lazy iterator effect、prefix
child facts 和 const tuple 解析显式绑定 host collaborators，移除 87 个 protected/unknown-type warnings；目标 BasedPyright、Ruff、compileall 通过，
iterator/zip/enumerate 精准回归 `477 passed / 50 subtests`，提交 `b7dd171d`；当前 TypeFlow 快照为 `7 errors / 6,103 warnings`。
2026-10-04 PRE-002 TypeFlow bool-reduction collaborator boundary：为 `engine_bool_reduction_effects.py` 的 static/lazy iterator cursor、prefix stop、bool-like
effect 和 pending-group 处理显式绑定 host collaborators，移除 41 个 protected-use warnings；目标 BasedPyright、Ruff、compileall 通过，bool/lazy-iterator
精准回归 `90 passed / 10 subtests`，提交 `ec32c78a`；当前 TypeFlow 快照为 `7 errors / 6,062 warnings`。
2026-10-04 PRE-002 TypeFlow condition-effects collaborator boundary：为 `engine_condition_effects.py` 的 condition refinement、truthiness、bool/iterable effect、
isinstance reflection 和 equality refinement 分支显式绑定 host collaborators，移除 41 个 protected-use warnings；目标 BasedPyright、Ruff、compileall 通过，
condition/isinstance/equality 精准回归 `82 passed / 4 subtests`，提交 `faa6fae4`；当前 TypeFlow 快照为 `7 errors / 6,021 warnings`。
2026-10-04 PRE-002 TypeFlow ref/iterator values collaborator boundary：为 `engine_ref_and_iterator_values.py` 的 deref/cref/vref、iterable element、iterator
protocol 和 next value 分支显式绑定 host collaborators，移除 41 个 protected/implicit-concat warnings；目标 BasedPyright、Ruff、compileall 通过，
ref/iterator 精准回归 `519 passed / 29 subtests`，提交 `80200a29`；当前 TypeFlow 快照为 `7 errors / 5,980 warnings`。
2026-10-04 PRE-002 TypeFlow static operators collaborator boundary：为 `engine_static_operators.py` 的 membership、unary overload、tuple/equality
ordering 和静态数值常量协作者显式绑定 host contract，移除 42 个 protected/implicit-concat/Any warnings；BasedPyright、Ruff、compileall 通过，
operator/unary/membership 精准回归 `121 passed / 3 subtests`，提交 `006bc906`；当前 TypeFlow 快照为 `7 errors / 5,938 warnings`。
2026-10-04 PRE-002 TypeFlow unary membership collaborator boundary：为 `engine_unary_membership.py` 的 unary effect、dunder-backed builtin、class
operator method 和 membership/hashability 协作者显式绑定，移除 42 个 protected/unused warnings；BasedPyright、Ruff、compileall 通过，
unary/membership 精准回归 `123 passed / 15 subtests`，提交 `346415e0`；当前 TypeFlow 快照为 `7 errors / 5,896 warnings`。
2026-10-04 PRE-002 TypeFlow CFG builder typing boundary：为 `cfg_builder.py` 的 stop-iteration predicate、exception route 和 builder state 补齐显式
类型，并明确 cleanup/pop/build 结果的消费；BasedPyright、Ruff、compileall 通过，CFG/control/finally 精准回归 `100 passed`，提交 `86de9ff9`；
当前 TypeFlow 快照为 `7 errors / 5,853 warnings`。
2026-10-04 PRE-002 TypeFlow lazy iterator effects collaborator boundary：为 `engine_lazy_iterator_effects.py` 的 current/pending/remaining group、next
normal/stop 和 batch effect 协作者显式绑定，并补齐 next host contract；BasedPyright、Ruff、compileall 通过，lazy iterator 精准回归 `34 passed`，
提交 `6117fe55`；当前 TypeFlow 快照为 `5 errors / 5,810 warnings`。
2026-10-04 PRE-002 TypeFlow function-key collaborator boundary：为 `engine_function_keys.py` 的函数注册、泛型特化、cref 自动绑定、参数窄化和
declared-storage coercion 协作者显式绑定，移除 44 个 protected/unknown/implicit-concat warnings；BasedPyright、Ruff、compileall 通过，
function-key/generic/cref 精准回归 `45 passed`，提交 `f6aca36d`；当前 TypeFlow 快照为 `5 errors / 5,766 warnings`。
2026-10-04 PRE-002 TypeFlow expression-dispatch collaborator boundary：为 `engine_expression_dispatch.py` 的 literal/pattern/call/access/
operator/ref/type-object 分派协作者显式绑定，移除 46 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，完整 TypeFlow 单元回归
`2129 passed / 383 subtests`，提交 `5adc6f96`；当前 TypeFlow 快照为 `5 errors / 5,720 warnings`。
2026-10-04 PRE-002 TypeFlow analysis orchestration collaborator boundary：为 `engine_analysis.py` 的 module initialization、CFG build/analyze、
exception route、summary seed 和 policy/lowering 协作者显式绑定，移除 46 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，完整
TypeFlow 单元回归 `2129 passed / 383 subtests`，提交 `b5bb2640`；当前 TypeFlow 快照为 `5 errors / 5,674 warnings`。
2026-10-04 PRE-002 TypeFlow set mutation collaborator boundary：为 `engine_set_mutation.py` 的 static set update/binary/relation、membership、
container fact replacement 和 ownership 协作者显式绑定，移除 47 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，set 精准回归
`82 passed / 13 subtests`，提交 `87502401`；当前 TypeFlow 快照为 `5 errors / 5,627 warnings`。
2026-10-04 PRE-002 TypeFlow summary materialization collaborator boundary：为 `engine_summary_materialization.py` 的 summary return/index/field、
static container fact 和 ownership 协作者显式绑定，移除 48 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，summary 精准回归
`158 passed / 54 subtests`，提交 `77f6c386`；当前 TypeFlow 快照为 `5 errors / 5,579 warnings`。
2026-10-04 PRE-002 TypeFlow method-dispatch collaborator boundary：为 `engine_refine_method_dispatch.py` 的 interface slot、field storage、class
dispatch 和 method lookup 协作者显式绑定，移除 49 个 protected/implicit-concat warnings；BasedPyright、Ruff、compileall 通过，interface/field/method
精准回归 `49 passed`，提交 `348773a5`；当前 TypeFlow 快照为 `5 errors / 5,530 warnings`。
2026-10-04 PRE-002 TypeFlow scalar builtin collaborator boundary：为 `engine_scalar_builtins.py` 的 orderability、pow/divmod、Unicode、print 和 primitive
constructor 协作者显式绑定，移除 49 个 protected/implicit-concat warnings；BasedPyright、Ruff、compileall 通过，scalar builtin 精准回归
`239 passed / 59 subtests`，提交 `e85a6d0a`；当前 TypeFlow 快照为 `5 errors / 5,481 warnings`。
2026-10-04 PRE-002 TypeFlow declared-effects collaborator boundary：为 `engine_declared_effects.py` 的 declared field/index/return/global metadata、
annotation value 和 direct-return path 协作者显式绑定，并收窄 nested mapping 为 `dict[str, object]`；BasedPyright、Ruff、compileall 通过，声明 effect
精准回归 `124 passed`，提交 `40307f77`；当前 TypeFlow 快照为 `5 errors / 5,431 warnings`。
2026-10-04 PRE-002 TypeFlow function-specialization collaborator boundary：为 `engine_function_specialization.py` 的泛型参数绑定、ref upcast、默认 bounds、声明 metadata 替换和 IR annotation substitution 协作者显式绑定，并收窄 dataclass replacement 与 nested mapping；验证目标 BasedPyright、Ruff、compileall 通过，generic/specialization 精准回归 `153 passed / 225 subtests`，提交 `d5025a63`；当前 TypeFlow 快照为 `0 errors / 2,098 warnings`。
2026-10-04 PRE-002 TypeFlow initialization collaborator boundary：为 `engine_initialization.py` 的声明索引构造、类型别名初始化、函数注册和 inheritance/storage validation 装配流程显式绑定局部 collaborators，并补齐初始化策略属性类型；验证 BasedPyright、Ruff、compileall 通过，module-initialization/class/interface 精准回归 `292 passed / 12 subtests`，提交 `9a7e6bf2`；当前 TypeFlow 快照为 `0 errors / 2,087 warnings`。
2026-10-04 PRE-002 TypeFlow generic-expected collaborator boundary：为 `engine_generic_expected_types.py` 的泛型 expected annotation 绑定、静态表达式求值、条件/布尔/容器 literal 物化协作者显式绑定，并消费 generic binding 返回值；验证 BasedPyright、Ruff、compileall 通过，generic/expected/static 精准回归 `578 passed / 268 subtests`，提交 `35bc940e`；当前 TypeFlow 快照为 `0 errors / 2,005 warnings`。
2026-10-04 PRE-002 TypeFlow membership-conditions collaborator boundary：为 `engine_membership_conditions.py` 的 bool/membership、issubclass、type-object identity/reflection refinement 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，membership/issubclass/type-object 精准回归 `229 passed / 14 subtests`，提交 `924122fd`；当前 TypeFlow 快照为 `0 errors / 1,925 warnings`。
2026-10-04 PRE-002 TypeFlow access-conditions collaborator boundary：为 `engine_access_conditions.py` 的 field/index/deref、isinstance/type-is、hasattr 和 callable refinement 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，access/isinstance/type-is/hasattr/callable 精准回归 `224 passed / 229 subtests`，提交 `1df74d12`；当前 TypeFlow 快照为 `0 errors / 1,848 warnings`。
2026-10-04 PRE-002 TypeFlow condition-flow collaborator boundary：为 `engine_condition_flow.py` 的 method summary、if/while transfer、条件 refinement 和 pattern dispatch 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，condition/loop/pattern/method 精准回归 `252 passed / 56 subtests`，提交 `4868da3c`；当前 TypeFlow 快照为 `0 errors / 1,772 warnings`。
2026-10-04 PRE-002 TypeFlow control-flow collaborator boundary：为 `engine_control_flow.py` 的 block/statement transfer、CFG 求解、异常边和 iterator effects 协作者显式绑定，并移除一处不可达 fallback；验证 BasedPyright、Ruff、compileall 通过，control/cfg/loop/iterator 精准回归 `391 passed / 23 subtests`，提交 `fa520c39`；当前 TypeFlow 快照为 `0 errors / 1,695 warnings`。
2026-10-04 PRE-002 TypeFlow primitive-method collaborator boundary：为 `engine_primitive_methods.py` 的 primitive operator、dict type-object、constructor、iterator/enumerate/zip 协作者显式绑定，并清理一处隐式字符串拼接；验证 BasedPyright、Ruff、compileall 通过，primitive/builtin/dict/iterator 精准回归 `566 passed / 160 subtests`，提交 `c1ef753f`；当前 TypeFlow 快照为 `0 errors / 1,619 warnings / 0 notes`。
2026-10-04 PRE-002 TypeFlow placement-values collaborator boundary：为 `engine_placement_values.py` 的 placement-new/placement-array 构造、目标 lvalue、引用/ownership 和泛型 class value 协作者显式绑定，并清理未使用参数与隐式字符串拼接；验证 BasedPyright、Ruff、compileall 通过，placement-new/placement-array 精准回归 `12 passed`，提交 `2fcff811`；当前 TypeFlow 快照为 `0 errors / 1,545 warnings / 0 notes`。
2026-10-04 PRE-002 TypeFlow expression-inference collaborator boundary：为 `engine_expression_inference.py` 的表达式/调用/方法/容器/引用/pattern 分派、effect 传播和 star-argument 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`，提交 `7ac00706`；当前 TypeFlow 快照为 `0 errors / 1,434 warnings / 0 notes`。
2026-10-04 PRE-002 TypeFlow callable-stop-iteration collaborator boundary：为 `engine_callable_stop_iteration.py` 的 method/invoke/callable-value/type-object StopIteration 风险分派、builtin consumption、函数 specialization 和递归保护协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交 `f8901a91`；当前 TypeFlow 快照为 `0 errors / 1,363 warnings / 0 notes`。
2026-10-04 PRE-002 TypeFlow symbol-resolution collaborator boundary：为 `engine_symbol_resolution.py` 的函数/模块符号解析、import alias、type alias、annotation visibility、vref/class bounds 和 inheritance validation 协作者显式绑定，并消费两个纯校验返回值、清理一处隐式拼接；验证 BasedPyright、Ruff、compileall 通过，symbol/type-alias/module-visibility 精准回归 `42 passed`，提交 `d7f1e795`；当前 TypeFlow 快照为 `0 errors / 1,292 warnings / 0 notes`。
2026-10-04 PRE-002 TypeFlow expected-index-call collaborator boundary：为 `engine_expected_index_and_call.py` 的静态 index/slice/dict access、expected annotation、constructor/type-object call 和 call-effect 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，expected-context/index/call 精准回归 `61 passed / 32 subtests`，提交 `d8ae8698`；当前 TypeFlow 快照为 `0 errors / 1,225 warnings / 0 notes`。
2026-10-04 PRE-002 TypeFlow numeric-comparisons collaborator boundary：为 `engine_numeric_comparisons.py` 的静态 equality key、numeric promotion/comparison、bool-like validation 和 builtin sort/sorted keyword 协作者显式绑定，并收窄 equality-key 集合与诊断拼接；验证 BasedPyright、Ruff、compileall 通过，numeric/comparison/bool/sort 精准回归 `71 passed / 8 subtests`，提交 `caff8c0f`；当前 TypeFlow 快照为 `0 errors / 1,157 warnings / 0 notes`。
2026-10-04 PRE-002 TypeFlow summary-solver collaborator boundary：为 `engine_summary_solver.py` 的 summary orchestration、write/delete join、return metadata、parameter callbacks 和 convergence state 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，summary/external-summary/parameter-write 精准回归 `169 passed / 54 subtests`，提交 `2f04ad9e`；当前 TypeFlow 快照为 `0 errors / 1,088 warnings / 0 notes`。

2026-10-04 PRE-002 TypeFlow fixture-node payload boundary：为 `typeflow/fixture_nodes.py` 的表达式、模式、字典、关键字参数、数组尺寸、函数参数与 assignment-target payload 建立显式 mapping/sequence/string/int 边界，消除隐式 `dict[Unknown, Unknown]` 传播；不改变 fixture AST 构造、错误类型或 TypeFlow 语义。验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`，提交 `02c1c2e7`。

2026-10-04 PRE-002 tools Unicode generator typing：为 `tools/generate_unicode_grapheme_data.py` 的 argparse Namespace、Unicode range accumulator 与文件写入结果建立显式类型边界，保留离线生成器输入、输出和 `--check` 行为。验证 compileall、Ruff、该文件 BasedPyright `0 errors / 0 warnings / 0 notes` 与 Unicode generator/source-inventory 回归 `13 passed`，提交 `89e6aa8f`；生成的 Unicode 数据文件未修改。全量 `basedpyright tools` 快照降为 `0 errors / 2,914 warnings / 0 notes`。

2026-10-04 PRE-010 catch-body statement dispatch：将 `exception_catch_body_analysis.py` 的 loop、if、match 与普通 statement 分派抽为公开职责名 `_catch_nested_statement_supports`，主入口由 94 行降至 52 行；loop 继续使用隔离 context，if 继续合并公共证明，match 继续禁止 case 内证明外泄。验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`、compiler coding-standard `599 modules / 0 findings` 与 MIR/catch zero-cost EH 精准回归 `93 passed / 912 deselected`，提交 `5466f3a0`。

2026-10-04 PRE-010 TypeFlow expression-dispatch family split：将 `typeflow/engine_expression_dispatch.py::infer_expr` 的 name/type-literal、构造调用、命名调用与 operator 分支抽为显式 helper；不改变 callback contract、分派顺序、ref/cref 读取、短路 operator 或 call-site effect key。验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes` 与完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`，入口由 187 行降至 156 行，提交 `528c083f`。

2026-10-04 PRE-010 TypeFlow custom-method effect split：将 `typeflow/builtin_method_custom_effects.py::apply_named_custom_type_effects` 拆为 static-method 与 receiver-method 两个职责 helper，入口降至 69 行；保留 overload narrowing、summary materialization、stop-iteration 过滤和 method-layer short-circuit 顺序。验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`、相关精准回归 `23 passed / 2106 deselected` 与完整 TypeFlow `2,129 passed / 383 subtests`，提交 `c05362d0`。

2026-10-04 PRE-010 TypeFlow positional custom-method reuse：`typeflow/engine_method_effects.py::_apply_positional_custom_method_effects` 复用 `apply_named_custom_type_effects`，删除重复的 static/receiver summary 分派逻辑，入口由 155 行降至 27 行；显式保留 `arg_exprs[1:]`、空 kwargs、receiver args 与 fallback 顺序。验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes` 与完整 TypeFlow `2,129 passed / 383 subtests`，提交 `e19b4c6a`。

2026-10-05 PRE-002 TypeInferrer tuple feature analyzer：新增 `tuple_type_analyzer.py`，以窄 `TupleTypeInferenceHost` Protocol 和 session-owned `TupleTypeInferenceAnalyzer` 收口 tuple lvalue 同质性、tuple 值类型校验与异质 variant fallback；`TypeInferrer` 仅保留兼容委托入口。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、HIR 结构/引用回归 `17 passed`、feature ownership audit `0 findings`，提交 `0cc6b2b9`。该批次不改变 tuple 推断顺序、HIR/MIR/LLVM 或 ABI；完整 TypeInferrer semantic feature analyzer/session 迁移仍待完成。
2026-10-05 PRE-002 TypeInferrer variant target analyzer：新增 `variant_target_analyzer.py`，以窄 `VariantTargetAnalyzerHost` Protocol 和 session-owned `VariantTargetAnalyzer` 收口 variant/union target 识别与 union→variant normalization；`TypeInferrer` 仅保留兼容委托入口。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、HIR 结构/引用回归 `18 passed`、feature ownership audit `0 findings`，提交 `88c6f3b3`。该批次不改变 variant storage/coercion、HIR/MIR/LLVM 或 ABI；完整 Variant feature analyzer/session 迁移仍待完成。
2026-10-05 PRE-002 Variant storage/selection analyzer extension：`VariantTargetAnalyzer` 进一步收口 variant member 首个匹配选择与递归 storage-context 转换，root 仅提供窄赋值检查 host 能力。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、HIR 结构/引用回归 `18 passed`、variant integration 精准回归 `54 passed / 185 deselected`、feature ownership audit `0 findings`，提交 `1d6fc9ee`。该批次不改变 `ilist` fail-fast、容器递归和 variant/coercion 语义；完整 Variant feature analyzer/session 迁移仍待完成。
2026-10-05 PRE-002 Variant storage coercion analyzer：`VariantTargetAnalyzer` 进一步收口 list/ilist/dict/set/tuple/array/ref/cref storage coercion、嵌套 child 推断和 resolved-type assignability，root 仅提供显式 expression/array-size/hashability/inference capability。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、结构/ref + variant integration 回归 `57 passed / 200 deselected`、feature ownership audit `0 findings`，提交 `fff88656`。该批次不改变 `ilist` 限制、数组尺寸补全、容器递归和 variant/coercion 语义；完整 Variant feature analyzer/session 迁移仍待完成。
2026-10-05 PRE-002 Variant boxing analyzer：`VariantTargetAnalyzer` 进一步收口 variant boxing 与 selected ref/cref member coercion，root 仅提供 assignability、cref binding 和 expression inference capability。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、结构/ref + variant integration 回归 `57 passed / 200 deselected`、feature ownership audit `0 findings`，提交 `f4015085`。该批次不改变 selected-index、constructor re-inference、reference ownership 或 variant/coercion 语义；完整 Variant feature analyzer/session 迁移仍待完成。
2026-10-05 PRE-002 Variant feature root removal：`TypeInferrer` 的 variant 实际调用路径全部改由 `VariantTargetAnalyzer` 提供，移除 `VariantTypeSupportMixin` composition-root inheritance；旧 `variant.py` 只保留兼容导出。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、结构/ref + variant integration 回归 `57 passed / 200 deselected`、feature ownership audit `0 findings`，提交 `a068ad9f`。该批次完成一个 feature family 的 root 解耦，但 TypeInferrer 其余 feature analyzer/session 迁移仍待完成。
2026-10-05 PRE-002 Operator inference analyzer：新增 session-owned `OperatorInferenceAnalyzer`，统一收口 special-method 映射、overload resolution、默认参数补全与 class-constraint specialization；`TypeInferrer` 移除 `OperatorInferenceMixin` inheritance，直接 bases 从 21 降为 20。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、结构与 operator integration 回归 `15 passed`、feature ownership audit `0 findings`，提交 `7a569987`。该批次不改变 operator metadata、默认参数、specialization、HIR/MIR/LLVM 或 ABI；旧 `operator_calls.py` 仅保留兼容导出。
2026-10-05 PRE-002 Cref inference analyzer：新增 session-owned `CrefInferenceAnalyzer`，以窄 `CrefInferenceHost` Protocol 收口 cref 值加载、参数绑定、lvalue/readonly、slice 与 except 状态字段判断；`TypeInferrer` 移除 `CrefTypeSupportMixin` inheritance，仅保留兼容委托入口，直接 bases 从 20 降为 19。为消除多宿主 `_is_none_type` 签名歧义，同步统一 runtime-shape/type-check/statement contract 的参数命名。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、HIR 结构/引用回归 `20 passed`、cref integration `5 passed`、feature ownership audit `0 findings`，提交 `27d8cfc9`。该批次不改变 cref 绑定、只读规则、异常字段保护、HIR/MIR/LLVM 或 ABI；完整 TypeInferrer semantic feature analyzer/session 迁移仍待完成。
2026-10-05 PRE-002 Exception inference analyzer：新增 session-owned `ExceptionInferenceAnalyzer` 与窄 `ExceptionInferenceHost` Protocol，统一收口 raise 形态、内建/用户异常构造器、ExceptionRecord、异常对象 ref/cref/value metadata 和析构 raise 策略；`TypeInferrer` 移除 `ExceptionInferenceMixin` inheritance，仅保留兼容委托入口，直接 bases 从 19 降为 18。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、异常/层级/ABI 回归 `315 passed / 35 subtests`、MIR EH/exception effects/feature contract `155 passed`、feature ownership audit `0 findings`，提交 `31bbf0e4`。该批次不改变 raise 顺序、zero-cost EH、payload ownership、HIR/MIR/LLVM 或 ABI；完整 TypeInferrer semantic feature analyzer/session 迁移仍待完成。
2026-10-05 PRE-002 Class assignment analyzer：新增 session-owned `ClassAssignInferenceAnalyzer` 与窄 `ClassAssignInferenceHost` Protocol，统一收口 class-value `__assign__` 初始化、目标赋值和参数 assignment metadata；`TypeInferrer` 移除 `ClassAssignInferenceMixin` inheritance，仅保留兼容委托入口，直接 bases 从 18 降为 17，并将 analyzer 纳入 feature ownership manifest。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、结构与 class-assign integration 回归 `39 passed`、MIR EH assign 精准回归 `5 passed`、feature ownership audit `0 findings`，提交 `1248957c`。该批次不改变 setitem 优先级、`__assign__` overload、zero-cost invoke、ownership、HIR/MIR/LLVM 或 ABI；完整 TypeInferrer semantic feature analyzer/session 迁移仍待完成。
2026-10-05 PRE-002 Constructor inference analyzer：新增 session-owned `ConstructorInferenceAnalyzer` 与窄 `ConstructorInferenceHost` Protocol，统一收口 `new`、class/array placement-new、构造器 overload、kw-star 展开与数组默认构造器检查；`TypeInferrer` 移除 `ConstructorInferenceMixin` inheritance，仅保留兼容委托入口，直接 bases 从 17 降为 16。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、constructor/placement/class-assign 精准回归 `28 passed`、MIR EH constructor/placement `11 passed`、结构回归 `14 passed`、feature ownership audit `0 findings`，提交 `1eeefcb3`。该批次不改变 constructor fallback、placement lvalue/readonly、array size、zero-cost invoke、ownership、HIR/MIR/LLVM 或 ABI；完整 TypeInferrer semantic feature analyzer/session 迁移仍待完成。

2026-10-05 PRE-001/PRE-002 compiler analyzer contract lint closure：为 constructor、cref、exception、operator、tuple、variant analyzer 的公开 host Protocol 补齐中文 Docstring，并为 TypeInferrer exception policy setter 补齐 contract 文档；同时清理 compiler 侧新增长行、隐式字符串拼接和既有 pyright ignore 的中文原因，未改变语义或 ABI。验证 compiler coding-standard strict `608 modules / 0 findings`、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、compileall/Ruff 通过，结构/feature 回归 `29 passed`，提交 `319b7711`。三大 composition root 的完整迁移、特殊长函数/大模块拆分、全仓 BasedPyright 与 PRE-013 最终门禁仍保留为未完成项。
2026-10-05 PRE-013 handwritten BasedPyright boundary refresh：按 `tools/generated_source_manifest.json` 排除 ANTLR、primitive registry 与 Unicode table 后，对手写 Python 共 `1003` 个源文件运行 BasedPyright，当前为 `0 errors / 3160 warnings / 0 notes`；`typeflow/` 与 `tools/` 子树分别为 `0 errors / 0 warnings / 0 notes`，剩余 warnings 集中在 `cyc/` HIR/MIR/codegen 的 mixin protected-use、未消费返回值和 override contract。该证据确认生成代码未计入人工错误债务，但全仓手写 `0/0`、composition root 解耦与 PRE-013 最终门禁仍未完成。
2026-10-05 PRE-002 HIR flow-state property closure：`statements.py` 的 return-none 状态更新抽为窄 setter，`variables.py` 不再通过重复赋值替换析构 receiver 集合，而是复用既有 host property 的 `clear/update` owner；保持 return inference、析构 receiver proof 和 cleanup 顺序不变。验证 compiler coding-standard strict `608 modules / 0 findings`、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、Ruff/compileall 通过，name-resolution/flow/semantic-host 结构回归 `21 passed / 39 subtests`，提交 `ab4693d6`。
2026-10-05 PRE-004 HIR function-context state owner closure：`FunctionInferenceMixin._infer_function` 的函数级可变状态现在直接由 `TypeInferenceState` 持有，模块 class/protocol/type-alias/grounding 由 `TypeInferenceModuleSession` 持有；host `.pyi` 增加显式 `_state`/`_module_session` contract，保留原有保存/恢复顺序和函数推断行为。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`，compiler coding-standard strict `608 modules / 0 findings`，name-resolution/semantic-host/type-inference 结构回归 `24 passed / 23 subtests`，提交 `87497721`。
2026-10-05 PRE-004 HIR class-inference state owner closure：`ClassInferenceMixin._infer_class` 的 current-class 状态现在直接由 `TypeInferenceState` 持有，class host `.pyi` 增加显式 `_state` contract；associated-type binding 显式标注为 `dict[str, HirType]`，并清理 class diagnostic 的隐式字符串拼接。保持继承/associated-type/field 收集顺序和 class inference 行为。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`，compiler coding-standard strict `608 modules / 0 findings`，HIR 结构回归 `11 passed / 39 subtests`，提交 `9b5f1b2f`。
2026-10-05 PRE-004 HIR loop/match-flow state owner closure：`LoopInferenceMixin` 的循环期间 deleted-ref 与析构 receiver proof 状态改为直接由 `TypeInferenceState` 保存/恢复，`MatchFlowInferenceMixin` 与 loop diagnostics 的隐式字符串拼接已改为显式拼接，并补齐 loop host override contract。保持 for/match 分派、flow intersection、receiver proof 和 cleanup 顺序。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`，compiler coding-standard strict `608 modules / 0 findings`，flow/name-resolution/semantic-host 结构回归 `23 passed / 44 subtests`，提交 `99182c4f`。
2026-10-05 PRE-004 MIR tuple lowering host override contract：`cyc/mir/tuple_contract.py` 为 `_apply_projected_callable_storage_metadata` 与 `_current_block` 补齐显式 `@override`，使静态 contract 与 lowering host 的实际继承关系一致；不改变 tuple lowering 的运行时 MRO、状态 owner、payload ownership 或 MIR/LLVM ABI。验证目标 BasedPyright `0 errors / 0 warnings / 0 notes`、Ruff、compileall 通过；tuple consumer 的更大范围 protected-use warnings 仍保留为 MIR composition-root 后续债务。

2026-10-05 PRE-001 callable-storage gate contract-ignore closure：为 `callable_storage_verify_01..08.py` 与 `support_artifacts.py` 中的窄 `pyright` 忽略补齐中文跨对象 contract 原因；不改变 gate probe、fail-closed evidence、payload ownership、zero-cost EH 或 native ABI。目标 BasedPyright `0 errors / 0 warnings / 0 notes`、Ruff、compileall 通过，callable-storage 精准回归 `8 passed / 33 subtests`；全手写 Python strict 快照为 `1004 modules / 4889 findings`，仅剩 `line-too-long`，`unexplained-tool-ignore=0`。全量最终门禁仍未关闭。

2026-10-05 PRE-001 TypeFlow format batch：对 `typeflow/` 155 个手写模块执行 Ruff `--line-length 100` 格式化，仅调整格式与换行，不改变 TypeFlow 推断、状态 owner、exception effect 或 ABI。compileall、Ruff、完整 TypeFlow 单测 `2388 passed / 587 subtests` 通过；全手写 strict 从 `4889` 降至 `4745`，剩余类别仅为 `line-too-long`。BasedPyright 保持 `0 errors`，现有 protected-use/不必要 ignore warning 继续作为后续类型契约债务记录。

2026-10-05 PRE-001 tools format batch：对 `tools/` 中 63 个手写脚本执行 Ruff `--line-length 100` 格式化，未修改生成 registry、Unicode 数据或 `lljit/`，不改变 gate schema/evidence、fail-closed 判定或 ABI probe。compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes` 与精准回归 `225 passed / 688 subtests` 通过；全手写 strict 从 `4745` 降至 `4741`，剩余仅 `line-too-long`。宽范围实际优化运行因无进度输出中止，仍待后续可观测复核。

2026-10-05 PRE-004 LLVM class-layout collaborator boundary：`LLVMCodeGen` 移除 `ClassTypeCodegenMixin` 继承，新增 `class_layout_codegen.py` 显式消费 `ClassCodegenHost`，root 仅提供 class layout/callable-storage 的窄 dispatch wrappers。保持字段顺序、empty-class fallback、recursive callable-storage ABI 和 LLVM struct layout；BasedPyright/Ruff/compileall、feature ownership/dependency audit 全绿，相关回归 `213 passed / 15 subtests`。完整 codegen session/collaborator 迁移仍未关闭。

2026-10-05 PRE-004 LLVM runtime-extern collaborator boundary：runtime symbol declaration 移至 `extern_codegen.py` 的显式 `ExternDeclCodegenHost` functions，`LLVMCodeGen` 移除 `ExternDeclCodegenMixin` 继承，仅保留 extern/type-name dispatch；不改变 primitive 过滤、memory/list/dict/set/EH symbol、签名、顺序或 ABI。目标静态检查、feature ownership/dependency audit 全绿，相关回归 `213 passed / 15 subtests`。完整 codegen session/collaborator 迁移仍未关闭。

2026-10-05 PRE-004 LLVM global-declaration collaborator boundary：module globals 的声明、callable-storage ABI 选择与 function cache seed 移至 `global_codegen.py` 显式 `GlobalCodegenHost` functions，`LLVMCodeGen` 移除 `GlobalCodegenMixin` 继承；保持 linkage、initializer、recursive metadata、legacy callable fail-fast 和 cache 顺序。目标静态检查、feature ownership/dependency audit 全绿，global/callable/EH 回归 `218 passed / 19 subtests`。完整 codegen session/collaborator 迁移仍未关闭。

2026-10-05 PRE-004 codegen host-write contract repair：extern/global collaborators 不再直接写 composition root 的私有属性，改由
`_set_str_llvm_type` 与 `_reset_global_var_cache` 窄 host contract 完成状态写入；compiler strict 从 3 条新增 finding
恢复为 `612 modules / 0 findings`。目标 BasedPyright `0 errors / 0 warnings / 0 notes`，codegen/callable/EH 回归
`218 passed / 19 subtests`。

2026-10-05 PRE-013 optimization-gate state-owner refresh：修复 `destructor_policy_prepare_01` 对 HIR loop state owner
迁移后的过时源码匹配，将 gate 证据从旧的 `self._destructor_*` 更新为当前 `state.destructor_*` contract；行为与
zero-cost EH 不变。完整 `tests/unit/test_compiler_runtime_optimization_gate.py` 为 `95 passed / 747 subtests`，
全量 unit 的 3 个失败因此清零。

2026-10-05 PRE-013 validation refresh：全量 `tests/unit` 首次快照为 `4574 passed / 3 failed / 2151 subtests`；
3 个失败均为上述 gate 源码证据匹配，修复后对应 gate 文件 `95 passed / 747 subtests`。目标环境下
build CLI `5 passed`、LLJIT status `5 passed`、LLJIT backend `17 passed / 28 subtests`、optimization 关键矩阵
`32 passed / 71 subtests`、exception ABI audit `6 passed`；当前 compiler strict、dependency、feature ownership 全绿。

同日最终 integration 证明：`tests/integration` 全集 `1738 passed / 213 subtests`，optimization CLI 全集
`119 passed / 135 subtests`；以上均在目标 Python 3.14 环境运行。

随后补跑修复后的完整 unit：`4577 passed / 2151 subtests`，仅 `TestFactory` 的既有 collection warning；PRE-013
的 unit 单次全绿证据现已闭合。

2026-10-05 PRE-002 variant type-object alias regression repair：`VariantTargetAnalyzer` 恢复逐个 `HirTypeObjectType` member 的 class-alias coercion，修复动态 `variant[type[Dog], type[Cat]]` 构造无法选中 member 的行为回归。目标 BasedPyright/Ruff/compileall、feature ownership audit 全绿；目标 reflection 用例 `1 passed`，相关 integration 分组 `501 passed`；不改变 selected-index、constructor dispatch、payload ownership 或 ABI。

2026-10-05 PRE-010 TypeFlow generic-expected closure：`engine_generic_expected_types.py::_static_expected_binding_value_for_expr`
按 atom、predicate、access、operator、special 五个真实职责 helper 重构，入口仅保留有序 resolver dispatch，
由 162 行降至 15 行；保留静态值求解顺序、短路和 TypeFlowError fail-closed 行为。目标 compileall/Ruff/BasedPyright
通过（目标文件 0 errors，保留该文件既有 4 条 protected-contract warning），`tests/unit/test_typeflow.py`
为 `2129 passed / 383 subtests`。

2026-10-05 PRE-001 simple line-length cleanup：收短 `cyc.support_artifacts` 的跨模块 contract/comment 与 shared-library
error text，并收短 `tools.compiler_runtime_optimization_gate` 的 compatibility comments；不改变 gate schema、fail-closed
行为或 ABI。Ruff/compileall、compiler strict `612 modules / 0 findings` 与 gate 精准 `2 passed` 通过；全仓 strict
从 `4755` 降至 `4753`，剩余仍为 line-too-long。

2026-10-05 PRE-001 callable-storage gate comment cleanup：批量收短 `callable_storage_verify_01..08.py` 中 275 处重复跨对象 contract 注释，仅调整注释排版，不改变 gate evidence、fail-closed 判定、payload ownership、zero-cost EH 或 native ABI。验证 Ruff、compileall 通过；callable-storage/gate 精准回归 `211 passed / 86 deselected / 36 subtests`；全手写 strict 由 `4753` 降至 `4693`，剩余发现仍全部为 `line-too-long`。

2026-10-05 PRE-010 TypeFlow string collection dispatch：将 `typeflow/engine_string_methods.py` 的 `_infer_str_collection_method` 按 split/rsplit、splitlines、partition/rpartition、join 四个职责拆分，入口仅保留有序分派；保留静态常量折叠、container site、参数校验和动态值 unknown 语义。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、TypeFlow 精准回归 `9 passed`；完整 TypeFlow 基线为 `2129 passed / 383 subtests`。全手写 strict 当前为 `4684`，剩余仍为 `line-too-long`。

2026-10-05 PRE-010 TypeFlow builtin call effects dispatch：将 `typeflow/engine_builtin_call_effects.py::_apply_builtin_call_effects` 拆为普通 builtin/dunder/bool reduction 与 iterable consumption/dealloc 两个职责 helper；保持 `env`/`None` fallback、stop-iteration-only、summary effects 和 ownership cleanup 顺序。验证 compileall、Ruff、目标 BasedPyright `0 errors / 10 existing warnings / 0 notes`、完整 TypeFlow `2129 passed / 383 subtests`；全手写 strict 保持 `4684`，剩余仍为 `line-too-long`。

2026-10-05 PRE-010 TypeFlow primitive len dispatch：将 `typeflow/engine_primitive_methods.py::_infer_call` 中的 len 静态长度/协议长度 join 提取为 `_infer_len_call`，主入口仅保留 constructor/iterator/builtin 顺序与 len fallback；保持 top type、constant length、protocol join、非法类型诊断和 unknown-call 行为。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、完整 TypeFlow `2129 passed / 383 subtests`；全手写 strict 保持 `4684`，剩余仍为 `line-too-long`。

2026-10-05 PRE-004 MIR class-assignment collaborator boundary：将 `ClassAssignLoweringMixin` 的五个职责迁为显式 host functions，`MirLowerer` 移除该 mixin 继承并仅保留窄 wrappers；旧 mixin 导出继续委托到同一 functions，保持 `__assign__` overload、module-global cleanup EH、call/invoke 和 lowered symbol 顺序。验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`、compiler strict `612 modules / 0 findings`、feature ownership `0 findings`、class-assign/cleanup 精准回归 `43 passed / 131 deselected` 与 MIR EH `143 passed`；全手写 strict 保持 `4684`。

2026-10-05 PRE-004 MIR array-membership collaborator boundary：将数组 membership 的 lower、element、bool-or 与 constant-fold 四项职责迁为显式 host functions；`MirLowerer` 移除 `ArrayMembershipLoweringMixin` 继承，仅保留窄 wrappers，旧 mixin 导出继续委托到同一实现。保持 array size/element type 解析、短路顺序、常量折叠、MIR/LLVM ABI 与 callable-storage metadata 不变。compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，MIR EH `143 passed`，container integration `127 passed`；完整 composition-root/session 解耦仍未完成。

2026-10-05 PRE-010 TypeFlow builtin predicate dispatch：将 `engine_call_argument_projection.py::_builtin_call_expected_annotations`
中的 `isinstance/issubclass` subject/type 参数投影与 expected annotation 推导迁为独立
`_builtin_type_predicate_expected_annotations` 职责函数；保持 positional/keyword 冲突检查、`env` 传播、subject
identity 判断与 bool-return gate 顺序。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，完整
TypeFlow `2129 passed / 383 subtests`；PRE-010 的其余 summary/builtin 大方法仍未全部收口。

2026-10-05 PRE-010 TypeFlow builtin repr dispatch：将 `repr/ascii` 的 object 参数 expected annotation 分支迁为
独立 `_builtin_repr_expected_annotations` 职责函数，builtin 总入口由 102 行降至 93 行；保持 string-return gate、
单参数 layout、required-count 检查与 fallback 顺序。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，
完整 TypeFlow `2129 passed / 383 subtests`；summary/builtin 其余大方法仍未全部收口。

2026-10-05 PRE-010 TypeFlow list/set constructor materialization：将 `engine_container_constructors.py::_infer_list_or_set_constructor`
中的动态 sized-iterable、静态 prefix、set unknown-entry 与 ownership-fact 装配拆为两个职责 helper，入口由 102
行降至 54 行；保持 list/set element type、hashability、object-id/ref-target 合并、静态 set 去重和 unknown fallback
顺序。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，完整 TypeFlow `2129 passed / 383 subtests`；
PRE-010 summary/builtin 其余大方法仍未全部收口。

2026-10-05 PRE-010 TypeFlow multi-source dict state owner：将多 source dict 构造器的 key/value type join、ownership
事实、静态 prefix/dynamic key 合并迁入 `_MultiSourceDictState` 与 `_merge_multi_source_dict_source`，入口由 105 行
降至 25 行；保持 source fail-closed、hashability、dynamic-key 不可匹配判断、静态覆盖顺序与 `UNKNOWN_CONST` fallback。
目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，完整 TypeFlow `2129 passed / 383 subtests`；
PRE-010 summary/builtin 其余大方法仍未全部收口。

2026-10-05 PRE-010 TypeFlow iterable-to-list materialization：将 `engine_iterable_calls.py::_infer_iterable_to_list_call`
中的静态 entries、sized-iterable fallback、reversed/sorted/key 排序与 ownership facts 迁入
`_materialize_iterable_to_list_entries`，入口由 109 行降至 60 行；保持 `sorted` 参数校验、key invoke、orderable
检查、动态长度 fallback 与 unknown const 语义。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，
完整 TypeFlow `2129 passed / 383 subtests`；PRE-010 summary/builtin 其余大方法仍未全部收口。

2026-10-05 PRE-004 MIR tuple-membership collaborator boundary：将 tuple membership 的扫描、单元素比较与可比较性
判断迁为显式 `TupleMembershipLoweringHost` functions；`MirLowerer` 移除 `TupleMembershipLoweringMixin` 继承并仅
保留窄 wrappers，兼容 mixin 导出继续委托。保持异质 tuple 跳过规则、tuple element metadata、比较顺序与 MIR/LLVM
ABI 不变。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，compiler strict `612 modules / 0 findings`，
tuple integration `59 passed`，MIR EH `143 passed`；其余 lowering mixin/session 解耦仍未完成。

2026-10-05 PRE-004 MIR sequence-membership collaborator boundary：将 `__len__`/`__getitem__` sequence protocol
membership 的循环 lowering 迁为显式 host function，并由 `MirLowerer` 移除 `SequenceMembershipLoweringMixin` 继承、
保留窄 dispatch wrapper；当前 block 更新通过 root-owned setter contract，避免 collaborator 直接写 root 私有状态。
保持 resolved method 校验、zero-cost loop CFG、索引递增、短路匹配与 MIR/LLVM ABI 不变。目标 compileall、Ruff、
BasedPyright `0 errors / 0 warnings / 0 notes`，compiler strict `613 modules / 0 findings`，sequence integration
`62 passed`、container integration `127 passed`、feature ownership `0 findings`；其余 lowering mixin/session 解耦仍未完成。

2026-10-05 PRE-010 TypeFlow static iterable facts：将 `engine_static_container_facts.py::_static_iterable_entries` 的
tuple、dict/view 与 range 投影分别迁为 `_static_tuple_iterable_entries`、`_static_dict_iterable_entries` 和
`_static_range_iterable_entries`，入口仅保留类型分派与 list/iter 快路径；保持静态 entry 限额、动态 remove marker
fail-closed、tuple/runtime constant、dict item ownership metadata 与 range 边界语义。compileall、Ruff、目标
BasedPyright `0 errors / 0 warnings / 0 notes` 与完整 TypeFlow `2129 passed / 383 subtests` 通过；PRE-010
summary/builtin 剩余大方法和 composition-root 解耦仍未完成。

2026-10-05 PRE-010 TypeFlow lazy iterator consumption：将 `_apply_lazy_iterator_static_consumption_effect` 的
StopIteration-only 分支与普通 effect 批次应用分别迁为 `_apply_lazy_iterator_stop_only_effect` 和
`_apply_lazy_iterator_effect_batches`，入口仅负责 callback 绑定、空 effect 处理和模式分派；保持 pending/stop
arg groups 顺序、reachable branch join、source 传播与 stop-only 语义。compileall、Ruff、目标 BasedPyright
`0 errors / 0 warnings / 0 notes`（文件既有 contract warning 保持不变）与完整 TypeFlow `2129 passed / 383 subtests`
通过；PRE-010 summary/builtin 剩余大方法和 composition-root 解耦仍未完成。

2026-10-05 PRE-004 MIR constructor-call collaborator boundary：将 `ConstructorCallLoweringMixin` 的构造器解析、
参数 lower、ABI symbol、call/invoke 和 zero-cost owned-argument cleanup 迁为显式
`ConstructorCallLoweringHost` functions；`MirLowerer` 移除该 mixin 继承，仅保留窄兼容 wrappers。保持 generic
constructor unwrap、class alias、keyword 参数补全、cleanup/unwind 与 MIR/LLVM ABI 不变。compileall、Ruff、目标
BasedPyright `0 errors / 0 warnings / 0 notes`、compiler strict `613 modules / 0 findings`、feature ownership
`0 findings`、scope constructor `8 passed` 与 exception constructor `44 passed` 通过；其余 lowering mixin/session
与 composition-root 解耦仍未完成。

2026-10-05 PRE-002 vref type-object helper typing：为 type-object constructor/drop helper 补充组合宿主 builder 的
显式类型边界，并显式消费 store/return builder 结果；不改变 constructor 参数顺序、owned result drop、table descriptor
或 ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，vref table structure `8 passed / 22 subtests`。该批只收口局部
规范告警，`cyc/` 全仓类型债务、三大 facade session 解耦和 tools lifecycle 仍未完成。

2026-10-05 PRE-002 runtime extern declaration result boundary：`cyc/codegen/externs.py` 对所有 runtime declaration
helper 调用显式消费返回的 LLVM function value；声明顺序、符号名、参数/返回 ABI 和 EH extern 集合均保持不变。目标
compileall、Ruff、BasedPyright `0/0/0`，LLVM type/EH/IR factory/vref structure 回归 `27 passed / 66 subtests`。
该批只清除静态结果消费噪声，codegen facade 解耦仍未完成。

2026-10-05 PRE-002 vref dispatch builder-result boundary：type-object static dispatch、constructor dispatch 与 result
layout 三个职责模块共 36 个 IR builder/var-binding 调用改为显式消费返回值；扫描、trap、unwind、owned-result cleanup、
table layout 与 LLVM ABI 不变。目标 compileall、Ruff、BasedPyright `0/0/0`，vref table structure `8 passed / 22 subtests`。
该批继续减少 `cyc/` 类型债务，但不宣称 codegen facade/session 已完成。

2026-10-05 PRE-002 string builtin builder-result boundary：string length/codepoint/grapheme scanning 的 store/branch/cbranch
调用统一显式消费 IR builder 返回值；UTF-8 解码、UAX grapheme 状态机、范围检查和 string ABI 均保持不变。目标
compileall、Ruff、BasedPyright `0/0/0`，exception integration string 精准回归 `76 passed / 22 subtests`。其余
codegen facade 解耦和全仓类型债务仍未完成。

2026-10-05 PRE-002 numeric codegen typing boundary：为 arithmetic/compare/bitwise opcode sets 补充显式
`frozenset[Opcode]` 类型，并显式消费 numeric bind/branch/store builder 返回值；数值转换、比较谓词、字符串拼接和 ABI
保持不变。目标 compileall、Ruff、BasedPyright `0/0/0`，codegen values/structure 回归 `16 passed / 18 subtests`。
该批不等同于 numeric facade 或全仓类型债务完成。

2026-10-05 PRE-004 TypeInferrer semantic session closure：核验 `TypeInferenceSemanticSession` 统一持有
`TypeInferenceSession`、模块/声明 orchestrator 与类型别名、binding、tuple、variant、operator、cref、exception、
class-assign、constructor analyzer；`TypeInferrer` 仅保留 root 兼容入口，表达式/语句分别由唯一 `_infer_expr`/`_infer_stmt`
分派入口负责。目标文件 compileall、Ruff、BasedPyright `0/0/0`，semantic declaration/host/call structure `26 passed /
50 subtests`，该宏观待办现已关闭；MirLowerer、LLVMCodeGen 和 `cyc/` 全仓类型债务仍未完成。

2026-10-05 PRE-011 tools gate lifecycle closure：复核 `compiler_gate_sources` reader、`compiler_gate_steps` 的
prepare/verify/workspace/finish 分片、schema runtime/schema modules 与 combine facade 的单向依赖；保留缺失/重复/schema
错误 fail-closed 和 evidence 阻断语义。tools compileall、Ruff、BasedPyright `0/0/0`，gate lifecycle 结构 `9 passed /
74 subtests`；该待办关闭，最终全量 compiler gate 仍待 PRE-013 执行。

2026-10-05 PRE-002 container slice cleanup result boundary：list slice destructor 的 branch/cbranch/store/call builder
返回值统一显式消费；slice bound normalization、step direction、destructor 顺序和 callable-storage ABI 保持不变。目标
compileall、Ruff、BasedPyright `0/0/0`，container cleanup structure `8 passed / 18 subtests`。该批不改变 cleanup
ownership 语义，MirLowerer session 与全仓类型债务仍未完成。

2026-10-05 PRE-011 tools compiler runtime gate seam：将保留给结构测试的 `_read_gate_source` pyright suppression 移到函数
定义行并保留中文原因，修复全量 `basedpyright tools` 的 2 条 warning；目标 compileall、Ruff、BasedPyright 全绿，gate seam
精准回归 `10 passed / 63 subtests`，提交 `a3f42a6d`。

2026-10-05 PRE-002 HIR semantic-root typing boundary：`modules.py` 通过窄 factory 集中构造由 Protocol fragments 组合的
`NameResolver`/`TypeInferrer` root，保留运行时 MRO，同时将 import module 列表显式标注为 `HirModule` 并消费清理返回值；
消除该入口的 4 个 `reportAbstractUsage` errors 与 Unknown warnings。compiler coding-standard `613 modules / 0 findings`，
目标 BasedPyright `0 errors / 0 warnings / 0 notes`，HIR/module structure 回归 `30 passed / 62 subtests`，提交 `f868f36c`。
`cyc/` 其余 feature-family signature/Unknown 债务仍未完成。

2026-10-05 PRE-010 TypeFlow type-object identity refinement：将 `_refine_type_object_identity_condition` 的 FieldAccess、
IndexAccess、Deref、Name 四类 subject 分支迁入 `_refine_type_object_identity_subject`；保留左右 operand target 解析、
`is`/`is not` 分支交换与初始化错误语义。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，
membership/type-object/identity 精准回归 `195 passed / 8 subtests`，提交 `4f93f22a`。TypeFlow 其余 builtin 大方法与
composition-root 解耦仍未完成。

2026-10-05 PRE-004 MIR contains collaborator boundary：将 `ContainsCallLoweringMixin` 的 contains 分派与
dict/set lowering 迁为显式 `ContainsCallLoweringHost`、`lower_builtin_contains_method_call` 和
`lower_hash_container_contains`；`MirLowerer` 移除该 mixin 继承，仅保留 root-owned 窄 wrapper。保持 list/array/
tuple/hash membership 分派、callable-storage metadata、MIR opcode 与 ABI 不变。compileall、Ruff、BasedPyright
`0 errors / 0 warnings / 0 notes`、feature ownership `0 findings`、contains 精准 `4 passed` 与完整 container
integration `127 passed` 通过；其余 lowering mixin/session 与 composition-root 解耦仍未完成。

2026-10-05 PRE-010 TypeFlow assignability dispatch：将 `_type_assignable_to` 的 variant/union、直接 shape
（type object/array/callable/泛型）与 named class/interface 判断分别迁为显式 helper，入口保留原有 identity、None/
reference、ExceptionRecord 与顺序分派；保持 storage variance、soft interface、interface constraint 和递归
assignability 语义。compileall、Ruff、目标 BasedPyright 无新增错误，完整 TypeFlow `2129 passed / 383 subtests`
通过；PRE-010 summary/builtin 剩余大方法和 composition-root 解耦仍未完成。

2026-10-05 PRE-010 TypeFlow lazy bool-reduction plan：将 `_apply_lazy_iterator_static_bool_reduction_effect` 的
普通 plan 执行、pending tail、cursor 更新与 ownership facts 装配迁为 `_apply_lazy_iterator_static_bool_reduction_plan`；
入口保留 effect 批次收集、StopIteration-only 分支与 plan join。保持 bool evaluation 顺序、exhaustion/prefix 语义、
lazy effect advancement、动态 tail 与 iterator replacement 行为。compileall、Ruff、BasedPyright `0 errors / 0 warnings /
0 notes` 与完整 TypeFlow `2129 passed / 383 subtests` 通过；PRE-010 summary/builtin 剩余大方法和 composition-root
解耦仍未完成。
2026-10-05 PRE-010 TypeFlow callable invoke effects：将 callable-id/lambda specialization、参数补全、summary effect
应用与缺失定义判断迁为 `_apply_callable_id_invoke_effects`，通用入口保留 type-object、unknown external、mixed
type-object join、callable-storage fallback 和最终环境合并顺序。compileall、Ruff、BasedPyright `0 errors / 0 warnings /
0 notes`，精准回归 `295 passed / 234 subtests`，完整 TypeFlow `2129 passed / 383 subtests`，提交 `89b7f689`。
PRE-010 其余 summary/builtin 大方法、三大 composition root 解耦和 PRE-013 最终门禁仍未完成。
2026-10-05 PRE-010 TypeFlow function annotation substitution：将 `engine_variant_type_values.py::_substitute_function_annotations`
拆为类型/函数体替换与声明写入元数据替换两个职责，入口由 101 行降至 26 行；保留 generic bindings、IR annotation、field/index/
global/return-field write metadata 的替换顺序。目标 compileall、Ruff、BasedPyright 无新增 warning，variant/generic 精准回归
`234 passed / 225 subtests`，完整 TypeFlow `2129 passed / 383 subtests`，提交 `697a5e2d`。其余 TypeFlow summary/builtin
大方法、composition root 解耦和 PRE-013 最终门禁仍未完成。
2026-10-05 PRE-010 TypeFlow builtin call dispatch：将 `_infer_call_named` 的无关键字 builtin 分派抽为
`_infer_builtin_call_without_kwargs`，入口保留 user function、type-object、keyword normalization 与 unknown external
边界，保持 type/hasattr/isinstance/issubclass/callable/hash/repr/len/map/filter 的检查和 fallback 顺序。目标 compileall、
Ruff、BasedPyright 无新增 warning，builtin/named 精准回归 `429 passed / 244 subtests`，完整 TypeFlow `2129 passed /
383 subtests`，提交 `5ae6895f`。其余 TypeFlow summary/builtin 大方法、composition root 解耦和 PRE-013 最终门禁仍未完成。
2026-10-05 PRE-010 TypeFlow named call effects：将 `_apply_call_effects_named` 的已解析函数候选、泛型特化、summary
materialization 与环境 join 迁为 `_apply_resolved_function_call_effects_named`，入口保留 positional/builtin normalization、
type-object 与 unknown external 边界。目标 compileall、Ruff、BasedPyright 无新增 warning，call/method 精准回归 `560 passed /
259 subtests`，完整 TypeFlow `2129 passed / 383 subtests`，提交 `143b1586`。其余 TypeFlow summary/builtin 大方法、
composition root 解耦和 PRE-013 最终门禁仍未完成。
2026-10-05 PRE-004 MIR list membership host routing correction：修复既有 collaborator 迁移中的递归入口回归，将 list
membership 主扫描实现放入 `lower_list_membership(host, ...)`，root 保留窄 wrapper；block helper 仍由兼容 mixin 提供，
因此不将该批次误记为完整 MRO 解耦。compileall、Ruff、目标 BasedPyright `0 errors` 与 container integration `127 passed`
通过，提交 `834d5358`。
2026-10-05 PRE-004 MIR dict-view membership host routing：将 dict.values/dict.items membership 主入口迁为显式
`lower_dict_view_membership(host, ...)`，`MirLowerer` 仅保留窄 wrapper；扫描 block helper 仍由兼容 mixin 提供，故不宣称
完整 MRO 解耦。目标 compileall、Ruff、BasedPyright `0 errors`、container integration `127 passed`，提交 `acd3caae`。
2026-10-05 PRE-010 HIR constructor name resolution：将 `name_resolution_exprs.py::_resolve_expr` 中的泛型 class constructor、
泛型 type-object 与 `new` 表达式解析分别提取为三个职责 helper；保持 scope、resolved_def、type-argument、placement、
keyword/unpack 参数的遍历顺序。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，全部 HIR 单元
`34 passed / 36 subtests`，提交 `6e9e9376`。TypeInferrer 完整 semantic session 和剩余大方法仍未完成。
2026-10-05 PRE-010 HIR builtin loop inference：将 `_infer_for_iterable_family` 的 list/dict/set/array/tuple 及其 iterator
view target inference 提取为 `_infer_builtin_iterable_family`，保留 range、enumerate、sequence/iterator protocol 和错误
fallback 顺序。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，loop/HIR 精准回归 `174 passed`，提交
`f6078614`。TypeInferrer semantic session 与剩余大方法仍未完成。
2026-10-05 PRE-010 HIR pointer binary operator typing：将 `_binop_type` 的 ref/cref/vref 运算、引用元素类型一致性与
指针错误边界提取为 `_pointer_binop_type`，保持普通 arithmetic/comparison、str/list 和 primitive overload 顺序。目标
compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，HIR/adapter 回归 `192 passed / 31 subtests`，提交
`2e39d928`。HIR/TypeInferrer 剩余 facade/session 解耦仍未完成。
2026-10-05 PRE-010 HIR name reference inference：将 `_infer_expr` 的变量、函数、class/protocol type-object 与 builtin name
解析提取为 `_infer_name_ref_expr`，保持 generic type-object、redefined variable、`self` fallback、function return type 和
undefined-name 诊断语义。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，HIR/adapter 回归
`183 passed / 31 subtests`，提交 `b51d56ce`。HIR/TypeInferrer 完整 semantic session 仍未完成。
2026-10-05 PRE-010 HIR reflection expression inference：将 `isinstance`、`type`、`hasattr` 的 subject inference、反射标记与
结果类型推导提取为 `_infer_reflection_expr`，明确 `hasattr` 不写入 exception reflection metadata。目标 compileall、Ruff、
BasedPyright `0 errors / 0 warnings / 0 notes`，HIR/adapter 回归 `183 passed / 31 subtests`，提交 `1565c2a4`。HIR/TypeInferrer
完整 semantic session 与剩余 dispatcher 大方法仍未完成。
2026-10-05 PRE-002 MIR assignment host contract edges：为 `assignment_lowering_orchestration.py` 最外层 3 个跨 fragment
protected-use 补充窄范围中文 pyright 原因，保留 assignment host contract 语义；class-assignment/tuple integration `85 passed`，
提交 `71b1c59f`。该文件其余 protected-use warning 仍保留，不能视为全仓 BasedPyright 收口。

2026-10-05 PRE-002 MIR ternary/subscript block-state contract：为
`expression_ternary_subscript.py` 补充 `_current_block` 的 property host contract 与 `@override`，目标 compileall、Ruff、
BasedPyright 全绿，container integration `127 passed`，提交 `a359412f`。其余 MIR fragment contract warning、lowering
session 和 composition-root 解耦仍列为未完成。

2026-10-05 PRE-002 MIR list-membership override contract：为 `MirLowerer._lower_list_membership` 补充 `@override`，目标
compileall、Ruff、BasedPyright 全绿，container integration `127 passed`，提交 `9122bec9`。其余 MIR fragment contract
warning、lowering session 和 composition-root 解耦仍列为未完成。

2026-10-05 PRE-002 MIR call/dependency host contracts：为 callable tracking、call expression 与 external dependency
fragment 补充显式 host contract/override 和最小 protected-use 原因，目标 compileall、Ruff、BasedPyright 全绿，相关结构与
container 回归 `144 passed / 117 subtests`，提交 `c0384c4f`。其余 MIR warning、lowering session 和 composition-root 解耦
仍列为未完成。

2026-10-05 PRE-002 MIR iterator-state host edges：为 iterator cursor 的 load、temporary allocation 和 block 写入补充最小
跨职责 contract 说明，目标 compileall、Ruff、BasedPyright 全绿，结构测试 `17 passed / 21 subtests`，提交 `934c1f5b`。其余
MIR warning、lowering session 和 composition-root 解耦仍列为未完成。

2026-10-05 PRE-002 MIR control-flow state contracts：为 control-flow fragment 补充 `_current_block`、failed-condition 与
静态 cleanup 结果边界，目标 compileall、Ruff、BasedPyright 全绿，MIR/EH/control-flow 回归 `152 passed / 2 subtests`，提交
`712af8bc`。其余 MIR warning、lowering session 和 composition-root 解耦仍列为未完成。

2026-10-05 PRE-002 MIR static-condition host edges：为 static-condition fragment 的 canonicalization 与 runtime 查询补充
最小跨职责 contract 说明，目标 compileall、Ruff、BasedPyright 全绿，MIR/EH/control-flow 回归 `152 passed / 2 subtests`，提交
`be8cf382`。其余 MIR warning、lowering session 和 composition-root 解耦仍列为未完成。

2026-10-05 PRE-002 MIR destructure/reference host edges：为 tuple 解构与 ref arithmetic fragment 补充最小跨职责 contract
说明，目标 compileall、Ruff、BasedPyright 全绿，assignment/lvalue 结构测试 `9 passed`，提交 `331e11eb`。其余 MIR warning、
lowering session 和 composition-root 解耦仍列为未完成。

2026-10-05 PRE-002 MIR array-index loop host edges：为 fixed-array loop fragment 补充 target/block/metadata/cleanup 的最小
跨职责 contract 说明，目标 compileall、Ruff、BasedPyright 全绿，container/lowering 回归 `137 passed / 11 subtests`，提交
`c35a2140`。其余 MIR warning、lowering session 和 composition-root 解耦仍列为未完成。

2026-10-05 PRE-002 MIR guarded-class cleanup host edges：为 class cleanup registry、initialized flag、destructor guard 与
context 操作补充最小跨职责 contract 说明，目标 compileall、Ruff、BasedPyright 全绿，cleanup/EH 回归 `158 passed / 30 subtests`，
提交 `a4ee7713`。其余 MIR warning、lowering session 和 composition-root 解耦仍列为未完成。

2026-10-05 PRE-002 MIR host-contract audit normalization：统一 array/tuple/assignment/call/EH/static-condition/iterator
fragment 的 pyright 原因说明并修正超长行，目标 coding-standard 相关模块 0 findings、目标 BasedPyright 全绿，相关回归
`322 passed / 65 subtests`，提交 `020d9a0d`。其余 MIR warning、lowering session 和 composition-root 解耦仍列为未完成。

2026-10-05 PRE-002 compiler coding-standard closure：补齐 list membership block setter contract 并拆分 HIR pointer error
message，目标 compiler scope coding-standard `613 modules / 0 findings`，相关回归 `153 passed / 55 subtests`，提交
`fe2fa0e1`。全仓 BasedPyright、lowering session 和 composition-root 解耦仍列为未完成。

2026-10-05 PRE-010 TypeFlow summary iteration composition：将单轮 CFG 分析、return 归一化、write/delete state join
与 next-summary 构造迁入 `summary_iteration.py::compose_summary_iteration`，通过冻结 callback bundle 显式传递协作者；
`_solve_function_summary` 仅保留 module scope、外部函数分派、iteration lifecycle、收敛判断与状态安装。目标 compileall、
Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，summary/effect 精准回归 `389 passed / 64 subtests`，提交
`0982a552`。TypeFlow 其余 builtin 大方法与 composition-root 解耦仍未完成。

2026-10-05 PRE-010 TypeFlow type-object method effects：将 `_apply_type_object_method_call_effects` 的 type-object
static method layer 遍历、参数补全、泛型特化、summary materialization 与 StopIteration-only 过滤迁入显式
`_apply_type_object_static_method_layers`；入口仅保留 builtin normalization/fallback。目标 compileall、Ruff、BasedPyright
`0 errors / 0 warnings / 0 notes`，named/type-object/summary 精准回归 `458 passed / 64 subtests`，提交 `f56f0f43`。
TypeFlow 其余 builtin 大方法与 composition-root 解耦仍未完成。

2026-10-05 PRE-010 TypeFlow user method StopIteration layers：将 `_user_method_layers_may_raise_stop_iteration` 的单
receiver type 用户 method layer 遍历、参数补全、interface receiver 修正与 specialization 查询迁入显式 helper；入口继续
负责 union member/builtin fallback 和 applicable 汇总。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，
StopIteration/method/callable/summary 精准回归 `540 passed / 303 subtests`，提交 `6e35a66b`。TypeFlow 其余 builtin 大方法
与 composition-root 解耦仍未完成。

2026-10-05 PRE-002 object lifecycle metadata/result boundary：`cyc/codegen/objects.py` 的 MIR metadata/变量序列
入口已显式收窄，并消费 object/array lifecycle 的 store、bind、constructor/destructor/deallocation builder 结果；
目标 compileall、Ruff、BasedPyright `0/0/0`，value codegen structure `16 passed / 18 subtests`。该局部类型边界已
收口，但 MirLowerer/LLVMCodeGen 的完整 session、facade 与职责闭包仍待完成。

2026-10-05 PRE-002 vref host contract/result boundary：`cyc/codegen/vref.py` 已直接消费静态 `_VrefCodegenHost`
contract，补齐 override/参数边界、metadata/argument 收窄，并显式消费 witness lookup 与 dynamic-call builder 结果；
目标 compileall、Ruff、BasedPyright `0/0/0`，vref/callable-storage 精准回归 `210 passed / 25 subtests`。该局部
vref feature boundary 已收口，但 LLVMCodeGen 完整 facade/session 与职责闭包仍待完成。

2026-10-05 PRE-002 vref payload contract cast cleanup：删除 `vref_table_codegen_contracts.py` 中已由 `MirOperand`
payload 类型保证的 4 处冗余 object cast；保留 payload mapping/type 运行时收窄。目标 compileall、Ruff、BasedPyright
`0/0/0`，vref table structure `8 passed / 22 subtests`。

2026-10-05 PRE-002 EH terminator result boundary：`eh_terminator_dispatch.py` 的 invoke/bind/unreachable/resume 返回值
已显式消费，并删除 operand value 上冗余 cast；目标 compileall、Ruff、BasedPyright `0/0/0`，EH structure `4 passed`，
完整 codegen EH 回归 `854 passed / 50 subtests`。zero-cost EH 行为、landing edge 和 runtime ABI 保持不变。

2026-10-05 PRE-002 function body state boundary：`function_codegen_body.py` 的逐 function builder/cache/unsigned
状态已显式类型化，并显式消费 parameter bind 返回值；目标 compileall、Ruff、BasedPyright `0/0/0`，function structure
`6 passed / 7 subtests`。function facade 与 lowering session 仍待后续完成。

2026-10-05 PRE-004 container runtime storage host contract：`container_runtime_storage_and_metadata.py` 删除重复局部
Protocol，直接消费公开 `ContainerRuntimeHost`，并收窄 optional destructor/override 边界；目标 compileall、Ruff、
BasedPyright `0/0/0`，container runtime/cleanup/list/dict/set structure `36 passed / 65 subtests`。该 feature boundary
已收口，完整 codegen facade/session 仍待完成。

2026-10-05 PRE-004 variant destruction host contract：`variant_codegen_destruction.py` 删除重复局部 Protocol，直接
消费公开 `VariantCodegenHost`，并补齐析构职责 override；目标 compileall、Ruff、BasedPyright `0/0/0`，variant/container
structure `16 passed / 31 subtests`。variant cleanup boundary 已收口，完整 codegen facade/session 仍待完成。

2026-10-05 PRE-004 dict retain/copy host contract：`dict_container_retain_and_copy.py` 删除重复 retain/copy Protocol，
直接消费公开 `DictContainerHost`，并补齐两个职责 override；目标 compileall、Ruff、BasedPyright `0/0/0`，dict/runtime
structure `14 passed / 23 subtests`。dict ownership/copy boundary 已收口，完整 codegen facade/session 仍待完成。

2026-10-05 PRE-004 set retain/copy host contract：`set_container_retain_and_copy.py` 删除重复 retain/copy Protocol，
直接消费公开 `SetContainerHost`，并补齐两个职责 override；目标 compileall、Ruff、BasedPyright `0/0/0`，set/runtime
structure `14 passed / 21 subtests`。set ownership/copy boundary 已收口，完整 codegen facade/session 仍待完成。

2026-10-05 PRE-004 callable lifecycle host contract：`call_codegen_callable_lifecycle.py` 删除重复 clean-callable copy
Protocol，直接消费公开 `CallCodegenHost`，并补齐 lifecycle/indirect-call override；目标 compileall、Ruff、BasedPyright
`0/0/0`，calls/callable ABI tests `210 passed / 36 subtests`。callable lifecycle boundary 已收口，完整 codegen
 facade/session 仍待完成。

2026-10-05 PRE-001 TypeFlow stop-iteration/initialization/numeric batch：`engine_stop_iteration_prefix.py`、
`engine_initialization.py` 与 `engine_numeric_builtins.py` 的跨职责 host-contract 赋值统一为括号折行，并修复批量转换
产生的注释位置；未改变 StopIteration 前缀、初始化绑定、数值 builtin 或 expected-annotation 分派。三个模块
compileall、Ruff、BasedPyright 均为 `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现由
`4414` 降至 `4228`。其余 typeflow/tools 长行及生成 Unicode 数据按既定范围记录为后续/排除项。

2026-10-05 PRE-004 composition state property contracts：将 codegen host stub 的共享 cache/HIR map/descriptor/grounding
状态统一为只读 property contract，使 `CodegenSessionFacade` 成为唯一 session-owned state facade；`llvm_gen.py` 仅保留
function-entry per-function state 的有说明兼容忽略。目标 compileall、Ruff、BasedPyright `0/0/0`，codegen structure
`65 passed / 129 subtests`。完整 composition-root collaborator 解耦仍待完成。
生成的 `unicode_grapheme_data.py` 仍有两条数据类型提示，按约束不直接修改；手写 codegen 已无 errors/warnings。

2026-10-05 PRE-004 LLVM instruction dispatch host boundary：`llvm_instruction_dispatch.py` 保留显式
`LLVMInstructionDispatchOrchestrator(host, instr)`，将 protected capability 访问收窄到带中文原因的最小忽略点；目标
compileall、Ruff、BasedPyright `0/0/0`，EH dispatch structure `4 passed`。dispatch facade 的隐式服务定位问题已局部
收窄，但完整 composition-root 重构仍待完成。

2026-10-05 PRE-004 callable union thunk host contract：`call_codegen_union_thunk_dispatch.py` 将 union thunk dispatch、case
call、argument coercion 与 payload extraction 直接绑定到公开 `CallCodegenHost`，并显式消费 builder 结果；目标 compileall、
Ruff、BasedPyright `0/0/0`，calls/callable ABI tests `210 passed / 36 subtests`。callable union thunk boundary 已收口，
完整 codegen facade/session 仍待完成。

2026-10-05 PRE-004 memory load/pointer host contract：`memory_load_and_pointers.py` 删除 aggregate store coercion 局部
Protocol，直接消费公开 `MemoryCodegenMixinBase`，并补齐 load/pointer/raw allocation/GEP override；目标 compileall、Ruff、
BasedPyright `0/0/0`，memory/storage structure `12 passed / 8 subtests`。memory pointer boundary 已收口，完整 codegen
facade/session 仍待完成。

2026-10-05 PRE-004 variant owned-value cleanup host contract：`variant_codegen_owned_value_cleanup.py` 删除递归 cleanup
查询、lifecycle、metadata wrapper 与 dict cleanup 的重复 Protocol，直接消费公开 `VariantCodegenHost`，并补齐五个 cleanup
职责 override；目标 compileall、Ruff、BasedPyright `0/0/0`，variant/MIR cleanup structure `25 passed / 51 subtests`。
variant owned cleanup boundary 已收口，完整 codegen facade/session 仍待完成。

2026-10-05 PRE-004 container runtime variant lifecycle host contract：`container_runtime_variant_lifecycle.py` 删除 variant
destructor wrapper 的重复局部 Protocol，直接消费公开 `ContainerRuntimeHost`，并补齐 lifecycle/fallback override；目标
compileall、Ruff、BasedPyright `0/0/0`，container/variant structure `17 passed / 31 subtests`。container variant lifecycle
boundary 已收口，完整 codegen facade/session 仍待完成。

2026-10-05 PRE-004 variant address/copy host contract：`variant_codegen_address_and_copy.py` 删除 value-boundary retain 与
recursive callable-storage 查询的重复 Protocol，直接消费公开 `VariantCodegenHost`，并补齐 address/destroy/copy/retain
override；目标 compileall、Ruff、BasedPyright `0/0/0`，variant/MIR contract structure `17 passed / 33 subtests`。
variant address/copy boundary 已收口，完整 codegen facade/session 仍待完成。

2026-10-05 PRE-004 class callback host contract：`container_runtime_class_callbacks.py` 删除 class destructor symbol 查询的
重复 Protocol，直接消费公开 `ContainerRuntimeHost`，并补齐 callback/overload/lookup override；目标 compileall、Ruff、
BasedPyright `0/0/0`，container runtime structure `9 passed / 15 subtests`。class callback boundary 已收口，完整 codegen
facade/session 仍待完成。

2026-10-05 PRE-001 TypeFlow stop-iteration/expected-expression/placement batch：三个 TypeFlow 模块的跨职责 host-contract
赋值统一为括号折行，保留窄的中文 protected-capability 说明；未改变 StopIteration、expected-expression 或 placement
分派。目标模块 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict
发现由 `4228` 降至 `4042`。剩余少量超长属性访问行与其他 typeflow/tools 长行按既定范围继续记录。

2026-10-05 PRE-001 TypeFlow callable/expected stop-iteration/primitive batch：`engine_callable_stop_iteration.py`、
`engine_expression_stop_iteration.py` 与 `engine_primitive_methods.py` 的跨职责 host-contract 赋值完成括号折行；未改变
callable/StopIteration、expected-expression 或 primitive method 分派。目标模块 compileall、Ruff、BasedPyright `0/0/0`，
TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现由 `4042` 降至 `3879`。

2026-10-05 PRE-001 TypeFlow callable/expected stop-iteration/primitive batch 已完成并验证；本条记录对应提交
`2165c36c`，其余 TypeFlow/tools 长行与 composition-root 解耦继续保留为未完成项。

2026-10-05 PRE-001 TypeFlow condition/literal/symbol batch：`engine_condition_flow.py`、`engine_literals_and_patterns.py`
与 `engine_symbol_resolution.py` 的跨职责 host-contract 赋值统一为括号折行；未改变条件流、literal/pattern 或符号解析
分派。目标模块 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict
发现由 `3879` 降至 `3705`。

2026-10-05 PRE-001 TypeFlow summary/interface/method/index batch：五个高密度 TypeFlow 模块的跨职责 host-contract
赋值完成括号折行并修复七处既有注释归属；未改变 summary solver、class/interface validation、method value 或 expected
index/call 分派。目标模块 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；
全仓 strict 发现由 `3705` 降至 `3463`。

2026-10-05 PRE-001 TypeFlow reference/assignability/container batch：十个高密度 TypeFlow 模块的单行与既有括号式
host-contract 赋值统一为规范折行，并修复 17 处 pyright 注释归属；未改变 reference、assignability、container、allocation、
field assignment、generic expected 或 membership 分派。目标模块 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量
单元 `2129 passed / 383 subtests`；全仓 strict 发现由 `3463` 降至 `3021`。

2026-10-05 PRE-001 TypeFlow pattern/call/statement batch：十个高密度 TypeFlow 模块的 host-contract 赋值统一为规范
折行，并修复 3 处既有括号式 pyright 注释归属；未改变 pattern、call projection/expected、map/filter、statement transfer、
lvalue cleanup、named call 或 dict-index 分派。目标模块 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元
`2129 passed / 383 subtests`；全仓 strict 发现由 `3021` 降至 `2559`。

2026-10-05 PRE-001 TypeFlow method/control/iterator/builtin batch：十个高密度 TypeFlow 模块的 host-contract 赋值统一为
规范折行，并修复 25 处既有括号式 pyright 注释归属；未改变 method surface、control flow、expected predicate、iterator、
type-object/builtin、sequence、binary 或 callable 分派。目标模块 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow
全量单元 `2129 passed / 383 subtests`；全仓 strict 发现由 `2559` 降至 `2157`。

2026-10-05 PRE-001 TypeFlow pattern/runtime/iterator/effect batch：十个高密度 TypeFlow 模块的 host-contract 赋值统一为
规范折行，并修复 21 处既有括号式 pyright 注释归属；未改变 pattern/runtime/iterator/call/effect/dispatch 分派。目标
模块 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现由
`2157` 降至 `1847`。

2026-10-05 PRE-001 TypeFlow effects/assignment/pattern batch：十个高密度 TypeFlow 模块（含 summary delete host）的
host-contract 赋值统一为规范折行，并修复 12 处既有括号式 pyright 注释归属；未改变 effects、function keys、numeric、
sequence、variant、literal、refine 或 method 分派。目标模块 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量
单元 `2129 passed / 383 subtests`；全仓 strict 发现由 `1847` 降至 `1508`。

2026-10-05 PRE-001 TypeFlow container/static/analysis/iterator batch：十个高密度 TypeFlow 模块的 host-contract 赋值统一为
规范折行，并修复 3 处既有括号式 pyright 注释归属；未改变 container/static membership、analysis、specialization、
iterator、operator、slice、declared-effect、field 或 ref/iterator 分派。目标模块 compileall、Ruff、BasedPyright `0/0/0`，
TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现由 `1508` 降至 `1213`。

2026-10-05 PRE-001 TypeFlow scalar/operator/effect/invoke batch：十个高密度 TypeFlow 模块的 host-contract 赋值统一为
规范折行，并修复 4 处既有括号式 pyright 注释归属；未改变 scalar/operator/method/summary/unary/coercion/effect/invoke
分派。目标模块 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict
发现由 `1213` 降至 `931`。

2026-10-05 PRE-001 TypeFlow static-facts/callable/string batch：十个高密度 TypeFlow 模块的 host-contract 赋值统一为规范
折行，并修复 7 处既有括号式 pyright 注释归属；未改变 static facts、generic/binding、callable、method expected、literal、
sequence、string 或 call completion 分派。目标模块 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元
`2129 passed / 383 subtests`；全仓 strict 发现由 `931` 降至 `758`。

2026-10-05 PRE-001 TypeFlow expected/iterator/static-membership batch：十个 TypeFlow 模块的 host-contract 赋值统一为规范
折行，并修复 10 处既有括号式 pyright 注释归属；未改变 expected types、lazy iterator、static membership effects、
type-object methods、initialization、summary、named call 或 callable/index 分派。目标模块 compileall、Ruff、BasedPyright
`0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现由 `758` 降至 `669`。

2026-10-05 PRE-001 TypeFlow cross-module reason-comment normalization：对剩余 TypeFlow 手写模块统一将带中文原因的
`reportPrivateUsage` 注释放到上一行，保留同一窄规则与原因；另修复 `summary_index_field_writes` 两处括号式 contract
位置。未改变任何推导、effect、iterator、call 或 summary 语义。全量 TypeFlow Ruff/BasedPyright `0/0/0`，TypeFlow
全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `557`。剩余主要是长调用/属性表达式与 tools gate 脚本。

2026-10-05 PRE-001 tools callable-storage gate reason-comment batch：`tools/compiler_gate_steps/callable_storage_verify_01..11.py`
统一 gate 跨对象 contract 的 pyright 原因注释位置，未引入动态访问或改变 gate 状态流。tools gate Ruff/BasedPyright `0/0/0`，
相关 gate 精准回归 `9 passed / 52 subtests`；全仓 strict 发现由 `557` 降至 `506`。

2026-10-05 PRE-001 TypeFlow deferred formatting closure：对剩余 TypeFlow 手写模块执行 Ruff 规范换行，并修复括号式
host-contract 赋值在 BasedPyright 中的注释归属；未改变推导、effect、iterator、call、summary、ownership 或 ABI 语义。
验证 compileall、Ruff、BasedPyright 均通过，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 最新快照为
`497` 条发现，全部为 `line-too-long`。三大 composition root 完整 session/collaborator 迁移、`cyc/` 全量类型债务和
PRE-013 最终门禁仍未完成。

2026-10-05 PRE-001 strict line-width closure：审计器对“代码前缀不超过 100、窄化且有中文原因的 pyright/type ignore”
工具指令采用不可拆分内容例外；宽泛或无原因的 ignore 仍严格报错。剩余 15 条真实超长字符串已按相邻表达式拆分，
未改变诊断文案、推导结果或 gate schema。审计器单测 `12 passed`，全仓 strict `1008 modules / 0 findings`，
TypeFlow compileall/Ruff/BasedPyright `0/0/0`，TypeFlow `2129 passed / 383 subtests`。宏观解耦与 PRE-013 运行时门禁仍待完成。

2026-10-05 PRE-004 MIR tuple/dict-view collaborator wrapper repair：回归复核发现 composition-root 迁移遗漏了
`_const_bool_var`、`_and_bool_vars`、`_or_bool_vars`、`_lower_tuple_operand_addr`、`_load_tuple_equality_elem` 和
dict-view `_lower_dict_view_step` 的窄转口；已由 `MirLowerer`/`DictViewMembershipLoweringOrchestrator` 显式转发，未改变
tuple membership、match 条件、dict-view scan、ownership 或 MIR ABI。相关静态检查通过，container + exception ABI 集成
`133 passed / 4 subtests`。

2026-10-05 PRE-013 relevant regression snapshot：静态 compileall、dependency/feature/ownership gate 均通过；相关 MIR EH、
exception、container、vref、ABI 与 LLJIT backend 回归 `1090 passed / 146 subtests`。全量 `tests/unit` 收集到 `4580` 项，
直接运行长期无输出后中止，故仍记录为未完成长测，不宣称全量 unit 全绿。

2026-10-05 PRE-001 grounding metadata source repair：修复 `generate_basictype_ops.py` 对单参数 grounding 生成
`("type")` 而非单元素 tuple 的问题，并让私有 primitive registration helper 明确返回 `None`；重新生成
`cyc/grounding/primitive_types.py`，不直接手改生成产物。生成器/产物 Ruff、compileall、BasedPyright 均通过，
grounding metadata smoke test 与 `test_support_runtime_policy.py`（`24 passed / 8 subtests`）通过。该批只修复静态
类型表达与生成源一致性，不改变 primitive opcode、grounding registry、ABI 或运行时行为；剩余 `cyc/` 类型债务与
PRE-013 最终门禁仍未完成。

2026-10-05 PRE-002 HIR builder contract cleanup：为 `HirBuilder` 及 expression/statement/type builder 补齐实际
visitor override 标注与实例属性类型，收窄 suite visitor 的语句列表边界，并移除一个已由 visitor contract 排除的
冗余运行时类型分支。目标文件 compileall、Ruff 通过，BasedPyright error 为 0；`test_scope_overloader_integration.py`
通过 `112 passed`。未改变 ANTLR 解析、HIR 节点构造顺序或语义行为；builder 余下 Unknown 警告、MIR composition-root
迁移和 PRE-013 最终门禁仍未完成。

2026-10-05 PRE-002 MIR tuple host-contract typing repair：补齐 `tuple_index_loops` 对 scope/body lowering 能力的显式
TYPE_CHECKING contract，并移除不成立的 `@override` 标注；动态 tuple subscript 在消费 callable-storage metadata 前
显式要求已解析结果类型。该批次未改变 tuple loop/subscript CFG、payload ownership、cleanup 或 MIR/LLVM ABI；目标文件
compileall、Ruff、BasedPyright error gate 通过，相关 MIR lower/lvalue/EH 回归 `171 passed / 21 subtests`。这些修改仅
收窄静态职责边界，不关闭 `cyc/` 全量类型债务、完整 composition-root session 迁移或 PRE-013 最终长测。

2026-10-05 PRE-002 HIR builder container typing batch：为参数、泛型参数、类成员、字典 literal、lambda/call 参数和
try/block 结果补齐具体容器类型，并在 ANTLR 单值/列表访问处增加窄 cast；四个 builder 的 BasedPyright warnings 由 78
降至 38，error 保持 0。Ruff、compileall 与 `test_scope_overloader_integration.py` `112 passed` 通过；剩余 Unknown
主要来自生成 ANTLR accessor 的边界，未以宽泛 `Any`/ignore 覆盖，composition-root 和 PRE-013 仍未完成。

2026-10-05 PRE-002 HIR accessor/contract closure：为 builder、match、constructor 和 type builder 的 ANTLR 单值/列表
accessor 补齐窄 cast 与局部容器类型，并将 match collaborator 对宿主私有 `_visit_block`/`_visit_type` 的依赖改为
`build_block`/`build_type` 公开 contract。HIR 全目录 BasedPyright 达到 `0 errors / 0 warnings`，Ruff/compileall 通过，
scope/overloader integration `112 passed`；未改变 CST 解析、HIR 构造或语义行为。MIR composition-root/session 和 PRE-013
最终门禁仍未完成。

2026-10-05 PRE-002 MIR tuple metadata typing：为 tuple loop/subscript 的 callable-storage child ABI 列表补齐显式元素
类型，消除 10 条 Unknown member/variable/argument warning；目标 Ruff、compileall、BasedPyright error gate 通过，相关
MIR lower/EH/lvalue/assignment 回归保持 `171 passed / 21 subtests`。不改变 payload ownership、CFG 或 ABI；其余 MIR
protected-use 库存、完整 composition-root/session 迁移和 PRE-013 最终门禁仍未完成。
> 2026-10-06 收口批次：reflection lowering 已建立显式 `ReflectionLoweringOrchestrator` 和 root forwarding，窄 host
> contract 及相关回归已通过；由于当前 MRO 静态兼容仍保留 `ReflectionLoweringMixin`，因此不增加“完整 composition-root
> 解耦”完成项，原有五项未完成状态保持不变。
> 2026-10-06 strict snapshot repair：补齐新增 reflection orchestrator 公开入口 Docstring，并拆分一条 HIR builder 长诊断；
> 全仓 coding-standard strict 回到 `1008 modules / 0 findings`。该规范收口不改变剩余五项架构/最终门禁待办状态。
> 2026-10-06 reflection root closure：在 orchestrator 回归通过后，已从 `MirLowerer` MRO 移除 `ReflectionLoweringMixin`，
> root 仅保留显式 `isinstance`/`type`/`hasattr` dispatch。MIR `0 errors`、精准回归 `133 passed / 54 subtests`；这只关闭
> reflection family 的直接继承，cleanup/EH/callable/ownership 等其余 lowering family 仍属于 `MirLowerer` 完整迁移待办。
> 2026-10-06 residual static contracts：grounding、legacy LLVM shim、CLI facade 和 codegen abstract boundary 的剩余静态
> 诊断已修复，相关回归 `40 passed / 8 subtests`，coding-standard 仍 `1008 / 0`。该批仅关闭非 MIR 规范/类型余项，不改变
> MirLowerer 完整职责迁移与最终全量门禁待办。
> 2026-10-06 dispatch seam batch：module-global、lifetime (`del/new`) 与 variable-declaration 入口均增加显式 orchestrator
> dispatch；旧 mixin 作为兼容内核保留，未把这三项误报为完整 composition-root 解耦。scope/container/reflection `462 passed`、
> heap-lifecycle/scope `46 passed`、scope/container `82 passed`；strict coding `1008 / 0`、dependency `613 / 2321 / 0 SCC`、
> feature ownership 通过，MIR `0 errors / 1618 warnings`（protected-use/unused parameter 库存仍记录为未完成）。
> 2026-10-06 dispatch seam regression gate：scope/container/reflection `462 passed`，MIR EH/exception/vref/heap
> `675 passed / 39 subtests`；保留 full unit、LLJIT/native 和完整 composition-root/session 待办，不宣称目标完成。
> 2026-10-06 control-flow dispatch seam：为 `if`/`match`/`while`/`break`/`continue` 增加
> `ControlFlowLoweringOrchestrator`，`MirLowerer` 仅通过显式 root wrapper dispatch；原 control-flow/match mixin 保留为兼容
> 内核，未改变 narrowing、guard CFG、loop cleanup 或 zero-cost catch 生命周期。目标 compileall、Ruff、BasedPyright 新增警告为
> `0`，控制流相关 scope/container/reflection/EH 精准回归 `605 passed`；完整 session/collaborator 迁移、MIR warning 库存和
> PRE-013 全量 unit/LLJIT/native 门禁仍未完成。
> 2026-10-06 PRE-004 assignment dispatch seam：为赋值语法单元增加 `AssignmentLoweringOrchestrator`，root 通过显式
> `_lower_assign` forwarding 进入原 assignment lowering kernel；constructor-field 初始化、tuple destructure、target storage、
> overwrite cleanup 与 callable metadata 语义保持不变。目标 compileall、Ruff、BasedPyright error gate 通过，scope/container
> 回归 `366 passed`；MIR 全目录为 `0 errors / 1614 warnings`，protected-use/unused parameter 库存及完整 session migration
> 仍未完成。
> 2026-10-06 PRE-001 MIR override warning closure：为 `MirLowerer` 的 `del`、`new`、变量声明 dispatch wrapper 补齐实际
> `@override`，并将 variable mixin 的窄 host contract warning 收窄为带中文原因的局部 pyright 规则。目标文件
> compileall、Ruff、BasedPyright `0/0/0`；MIR 全目录 warning 由 `1618` 降至 `1615`，剩余主要是 protected-use/unused
> parameter 架构库存，未将其误报为已清零。
> 2026-10-06 PRE-004 for-loop dispatch seam：为 `for` 语法单元增加 `LoopLoweringOrchestrator` 与公开
> `LoopLoweringHost` contract，root 只负责显式 `_lower_for` forwarding；range、list/array/dict/set/tuple、iterator 与
> sequence-protocol 内核保持原有分派、scope、cleanup 和 loop-state 语义。目标 compileall、Ruff、BasedPyright error gate 通过，
> scope/container/vref 回归 `573 passed / 4 subtests`；完整 loop fragment 拆分与 MirLowerer session migration 仍未完成。
> 2026-10-06 PRE-013 final relevant snapshot：手写源码 compileall、Ruff（排除生成 `cyc/grammar/antlr`）、coding-standard
> strict `1008 modules / 0 findings`、dependency `613 modules / 2324 edges / 0 SCC`、feature ownership 全绿；BasedPyright
> `1025 files / 0 errors / 1616 warnings`。LLJIT/native provider、callable storage、MIR EH、exception、vref、heap 相关门禁
> `975 passed / 47 subtests`。剩余 warnings 与完整 MirLowerer session/collaborator 迁移仍未关闭，不能宣称目标完成。
> 2026-10-06 PRE-004 exception dispatch seam：新增 `ExceptionLoweringOrchestrator`，由 root 显式转发 `try` 与 `raise`；
> try 快路径的 desugared recursion 改为直接调用 exception kernel，避免 root wrapper 递归。zero-cost EH、payload ownership、
> catch/finally cleanup 和 unwind ABI 保持不变。目标 compileall、Ruff、BasedPyright `0/0/0`，EH/exception/vref/heap 回归
> `675 passed / 39 subtests`；catch/payload 的完整 session owner 与其余 exception fragments 仍未完成。
> 2026-10-06 PRE-004 cleanup-scope dispatch seam：为 enter/leave scope、pending destructors、loop metadata 与 loop-exit cleanup
> 增加 `CleanupScopeLoweringOrchestrator`，root 仅显式 forwarding；cleanup entries、scope stack、loop state 仍由 session/context
> 单一持有，析构/ownership kernel 未改写。目标 compileall、Ruff、BasedPyright error gate 通过，MIR EH/exception/scope 回归
> `664 passed / 35 subtests`；class/container/callable ownership kernel 与完整 session migration 仍未完成。
> 2026-10-06 PRE-001 MIR setter/lifetime warning closure：16 个 host-contract setter 的 unused-parameter 诊断已以继承兼容的
> 窄规则收口，lifetime `del/new` 入口的 Unknown member/return 边界已收窄。compileall、Ruff、BasedPyright 目标检查通过；全量
> 手写源码 `1026 files / 0 errors / 1597 warnings`，其中 `1595` 条 protected-use 仍属于 root/session 解耦债务，生成 Unicode
> 数据 2 条 Unknown 不计入人工类型债务；scope/heap-lifecycle `282 passed`。因此完整 session/collaborator 和最终全量门禁仍未完成。
> 2026-10-06 PRE-004 lifetime kernel dispatch tightening：`LifetimeLoweringOrchestrator` 已改为直接调用窄 host contract 的
> `del/new` kernel，避免 root 公开入口反向回跳；兼容 lifetime mixin 仍保留，未将此批误报为完整 composition-root/session
> 迁移。目标 compileall、Ruff、BasedPyright error gate 与 scope/heap-lifecycle `282 passed` 通过。
> 2026-10-06 PRE-004 module-global/variable kernel dispatch tightening：global 与 variable orchestrator 已直接调用窄 host
> contract 的 kernel，避免 root 公开入口反向回跳；兼容 mixin 仍保留，未将此批误报为完整 composition-root/session 迁移。目标
> compileall、Ruff、BasedPyright error gate 与 scope/heap-lifecycle `282 passed` 通过；静态快照保持 `1026 / 0 / 1597`。
> 2026-10-06 PRE-013 full-unit gate observation：统一入口 `tests/unit` 启动约 3 分钟无任何 pytest 输出后主动中止，未将其
> 误报为全绿；结构门禁子集 `24 passed / 11 subtests`、scope/heap-lifecycle `282 passed`。全量 unit 与最终 ABI/LLJIT-native
> 证据仍待独立完成。

> 2026-10-06 PRE-004 module-global root isolation：`MirLowerer` 已不再直接继承 `GlobalVariableLoweringMixin`；新增显式
> `GlobalVariableLoweringOrchestrator` 与 `FunctionLoweringHost` global state contract，global lookup、callable ABI、cleanup EH
> region 均通过窄 forwarding 暴露。coding-standard `1009 / 0`、dependency `614 / 2334 / 0 SCC`、feature ownership 全绿，
> scope/heap-lifecycle `282 passed`，结构门禁 `31 passed / 98 subtests`。该项仅关闭 module-global 直接 MRO，不关闭
> MirLowerer 完整 session/collaborator 迁移、剩余 protected-use warning 或 PRE-013 全量 unit/LLJIT-native 门禁。

> 2026-10-06 PRE-004 variable root isolation：`MirLowerer` 已不再直接继承 `VariableLoweringMixin`；变量 declaration 入口经
> `VariableLoweringOrchestrator` 显式 dispatch，initializer/redefinition、function alias、tuple callable ABI 与 constructor-local
> kernel 经模块 facade 暴露。目标静态检查全绿，scope `239 passed`，heap/结构门禁 `74 passed / 98 subtests`；该项不关闭
> cleanup/EH/callable/ownership 的完整 session migration、剩余 warning 库存或 PRE-013 最终全量门禁。

> 2026-10-06 MRO regression guard：新增 lower dependency 结构测试，明确断言 `GlobalVariableLoweringMixin` 与
> `VariableLoweringMixin` 不得重新出现在 `MirLowerer.__mro__`；测试 `13 passed / 11 subtests`，仅加强回归保护，不改变剩余
> lifetime/cleanup/EH/callable/ownership session migration 和最终全量门禁状态。

> 2026-10-06 PRE-013 observable full-unit retry：统一入口 `tests/unit` 以可观测会话运行约 150 秒仍无 pytest 输出后中止；
> 结果继续记为未验证，不将其误报为全量 unit 通过。ABI、LLJIT/native 和完整 session/collaborator migration 仍未完成。

> 2026-10-06 PRE-004 lifetime root isolation：`MirLowerer` 已移除 `LifetimeLoweringMixin` 直接继承；`del/new` 公开入口和
> array/object cleanup kernel 通过窄 `LifetimeLoweringHost` contract 与 `LifetimeLoweringKernel` facade 转发，保留旧 mixin
> 作为兼容内核。compileall、Ruff、目标 BasedPyright error gate、结构/cleanup `21 passed / 23 subtests` 与
> scope/heap `302 passed / 23 subtests` 通过；全手写 BasedPyright 保持 `1026 files / 0 errors / 1597 warnings`。该批关闭
> lifetime 直接 MRO，不代表 cleanup/EH/callable/ownership 的完整 session/collaborator 迁移或 PRE-013 全量门禁已完成。

> 2026-10-06 PRE-013 unit gate observation：`pytest --collect-only -q tests/unit` 成功收集 `4582 tests`；随后统一
> `tests/unit` 运行约 270 秒仍无 pytest 进度输出，已安全中止，继续记为未验证而非通过。collection 无错误；full-unit、ABI、
> LLJIT/native 和完整 session/collaborator migration 仍未完成。

> 2026-10-06 PRE-004 array-allocation root isolation：`MirLowerer` 已移除 `LifetimeArrayAllocationMixin` 直接继承；array
> ownership、placement、metadata、静态 size 与 element-address kernel 通过 `LifetimeArrayAllocationKernel` 和 root 窄 wrapper
> 转发。compileall、Ruff、全手写 BasedPyright `1026 / 0 / 1597`、结构/cleanup 与 scope/heap `303 passed / 23 subtests` 通过；
> array construction、zero-cost constructor cleanup、payload ownership 与 ABI 保持不变。完整 lifetime/cleanup/EH session 迁移仍未完成。

> 2026-10-06 PRE-004 variable callable contract repair：root 移除 `VariableLoweringMixin` 后暴露的
> `_callable_decl_has_later_legacy_redefinition` 与 `_callable_param_has_later_legacy_redefinition` kernel 转口已补齐，
> 使 compiler lowering 的 callable-storage guard 恢复运行。`cyc/compiler.py`、`cyc/mir/lower.py`、`variables.py` 目标
> BasedPyright/Ruff/compileall 全绿，callable storage guard 精准测试通过；runtime optimization gate aggregation 仍有
> 独立失败，未将其误报为全量门禁通过。

> 2026-10-06 PRE-002 handwritten static boundary closure：为 `cyc/grammar/definition/CyLexerBase.py` 增加最小 lexer host
> Protocol，收口生成 lexer 注入函数的 self、token queue、indent state 与 source-pair contract；保留 ANTLR 生成目录不变。
> 目标 BasedPyright/Ruff/compileall 全绿，scope/overloader integration `112 passed`；按 `generated_source_manifest.json` 过滤后
> 手写 Python `0 errors / 0 Unknown`，剩余 `1603 warnings` 均为 protected-use、class-attribute 或 implicit-override 架构库存。

> 2026-10-06 PRE-002 lexer wrapper warning closure：重新运行全仓 BasedPyright 并过滤 `generated_source_manifest.json` 后为
> `0 errors / 0 Unknown / 1595 warnings`；剩余告警规则单一为 `reportPrivateUsage`，lexer wrapper 的 class-attribute 与
> implicit-override 告警已清零。

> 2026-10-06 PRE-002 tuple-iterator warning closure：`cyc/mir/tuple_iterator_loops.py` 的 65 条
> `reportPrivateUsage` 已按 tuple iterator host contract 添加窄范围中文说明；目标 compileall、Ruff、BasedPyright 全绿，
> lower/EH/callable 精准回归 `361 passed / 14 subtests`。该批仅收口静态契约告警，不改变 iterator lowering、cleanup 或 ABI；
> 完整 MirLowerer session/collaborator 迁移与 PRE-013 全量门禁仍未完成。

> 2026-10-06 PRE-002 index-loop contract closure：`cyc/mir/list_index_loops.py` 的 45 条与
> `cyc/mir/tuple_index_loops.py` 的 42 条 `reportPrivateUsage` 已按窄 host contract 补充中文说明；目标 compileall、Ruff、
> BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。当前 `cyc/mir` protected-use 已清零；完整
> MirLowerer session/collaborator 迁移与 PRE-013 全量门禁仍未完成。

> 2026-10-06 PRE-002 assignment/cleanup contract closure：`assignment_lowering_orchestration.py` 的 47 条与
> `cleanup_ownership_registration.py` 的 38 条 `reportPrivateUsage` 已按窄 host contract 补充中文说明；目标 compileall、Ruff、
> BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。该批不改变赋值、cleanup ownership、payload 或 ABI；
> 完整 MirLowerer session/collaborator 迁移与 PRE-013 全量门禁仍未完成。

> 2026-10-06 PRE-002 loop warning closure：`cyc/mir/loops.py` 的 65 条 `reportPrivateUsage` 已按 loop host contract 添加窄
> 范围中文说明；目标 compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。该批不改变
> loop lowering、cleanup 或 ABI；完整 MirLowerer session/collaborator 迁移与 PRE-013 全量门禁仍未完成。

> 2026-10-06 PRE-002 tuple-subscript warning closure：`cyc/mir/tuple_subscripts.py` 的 72 条 `reportPrivateUsage` 已按
> tuple subscript host contract 添加窄范围中文说明；目标 compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归
> `361 passed / 14 subtests`。该批不改变下标 lowering、cleanup 或 ABI；完整 MirLowerer session/collaborator 迁移与 PRE-013
> 全量门禁仍未完成。

> 2026-10-06 PRE-002 list/sequence iterator warning closure：`cyc/mir/list_iterator_loops.py` 与
> `cyc/mir/sequence_loops.py` 共收口 109 条 `reportPrivateUsage`，均按窄 host contract 添加中文说明；目标 compileall、Ruff、
> BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。该批不改变 iterator lowering、cleanup、ABI，
> 完整 MirLowerer session/collaborator 迁移与 PRE-013 全量门禁仍未完成。

> 2026-10-06 integration recheck：重跑容器、sequence iterator 与 exception integration 集合，结果 `471 passed / 35 subtests`；
> 与 match dispatch 修复后的窄回归共同证明本轮 contract 批次未引入行为、cleanup、payload ownership 或 ABI 回归。

> 2026-10-06 native/LLJIT recheck：`PYTHONPATH=lljit/src conda run -n cylang python -m pytest -q lljit/tests` 通过，`242 passed`。
> `tests/unit/test_compiler_runtime_optimization_gate.py` 单独运行约 90 秒无 pytest 进度输出后中止，继续记为未验证。

> 2026-10-06 PRE-004 cleanup state owner：新增 `MirCleanupLoweringState`，将 root 实际使用的 cleanup entries、scope stack、active
> cleanup range 与 zero-cost cleanup landing 状态从通用 `MirFunctionContextState` 转入 `MirLoweringSession.cleanup`；快照接口与
> standalone exception probe 保持兼容。结构/EH 精准回归 `47 passed / 52 subtests`，容器、sequence iterator 与 exception integration
> `471 passed / 35 subtests`，目标生产文件 compileall、Ruff、BasedPyright `0/0/0`。该批只收口 cleanup 状态 owner，不宣称 cleanup
> kernel、EH/callable/ownership fragment 或完整 MirLowerer facade/session 迁移已完成。

> 2026-10-06 PRE-004 facade dispatch gate：新增 AST 结构门禁，确认 `MirLowerer` 的 lowering 方法不再把 `self` 当作 feature
> service locator；当前唯一直接 self-call 是状态边界 `_set_current_block`，其余 lowering 均经显式 collaborator/kernel wrapper。
> 该门禁不把仍保留的兼容 mixin MRO 误报为完整 root migration。

> 2026-10-06 PRE-004 match-binding forwarding repair：全量 unit 首次可观测运行在 `717 passed` 后发现
> `ControlFlowLoweringOrchestrator` 缺少 match binding 与 variant-subset kernel 的显式转发，导致 type-object
> static-variant callable return 场景触发 `MirLowerer._lower_match_binding_subject_addr` 缺失。已补齐 subject/member/value
> binding、callable metadata、clean-value 标记及 variant-subset case 的窄 host contract；目标 compileall、Ruff、BasedPyright
> `cyc/mir`（278 files / 0 errors / 0 warnings）通过，相关 codegen match/variant 回归 `38 passed / 5 subtests`，原失败精准
> 测试通过。该修复保持 match narrowing、payload ownership、cleanup 与 ABI 语义；full unit 与 PRE-013 最终门禁仍未完成。

> 2026-10-06 PRE-013 callable-storage gate repair：full unit 在 `1183 passed / 176 subtests` 后发现 callable-storage
> guard 对已拆分的 lifetime-array allocation 源码仍使用旧的单行字符串匹配，造成 `passed=False` 且无 errors 的假阴性。
> gate 改为去除行尾注释并规范空白后匹配显式 `var`/`result` ref-inner 标记；Ruff、callable-storage 精准 gate 通过，未改变
> 编译器行为或 ABI。full unit 仍需继续运行，PRE-013 最终门禁仍未完成。

> 2026-10-06 PRE-013 primitive grounding gate repair：全量 unit 在 `1235 passed / 880 subtests` 后发现 primitive
> grounding gate 对 `MappingProxyType` 多行格式使用旧的单行字符串匹配，误报 `primitive_methods_are_cached/read_only`。
> 已改为去除注释并规范空白后检查只读缓存边界；Ruff 与精准 gate 通过，未改变 grounding registry 或生成产物。full unit
> 仍需继续运行，PRE-013 最终门禁仍未完成。

> 2026-10-06 PRE-004 match-pattern contract closure：完整 integration 首次运行暴露 `MirLowerer` 在 class/tuple/vref
> match pattern 中遗漏的 fragment callbacks。已将 class/tuple shape、variant tag、subpattern、字段地址、继承地址调整、
> vref runtime check、literal、整体/嵌套 pattern binding 与单数 tuple/class case binding 全部接入
> `ControlFlowLoweringOrchestrator` 和窄 `MatchControlFlowHost` contract；MIR 目标 BasedPyright/Ruff `0/0`，scope semantics
> `239 passed`，class/vref、tuple、exception sample regressions 通过。该批保持 pattern 语义、vref alias、payload/cleanup 与 ABI；
> 完整 integration 仍需重跑，PRE-013 其他最终门禁仍未完成。

### 2026-10-07 PRE-008 TypeFlow responsibility-name closure

Cy HIR adapter 的 module/declaration/protocol/return-effect/mutation-effect/delete-effect/statement/expression/
call-resolution/call-argument 职责，以及 Cy bridge 的 return-analysis/type-mapping/return-gate 职责，已从
`*_part_NN.py` 机械路径迁入公开职责名模块；facade 保持 `CyHIRAdapter` 与 `typeflow.cy_bridge` 公共 API 不变。
新增结构门禁禁止旧编号路径与职责模块反向导入 facade。`engine_summary_effects.py` 的最后 5 条跨 owner
`self` 调用改为显式 typed callable contract，方法依赖审计达到 `2,572 methods / 13 edges / 0 recursive SCC /
0 cross-owner edges / 119 unresolved calls`。compileall、Ruff、BasedPyright 为 `0/0/0`，adapter/bridge 精准回归
`210 passed`，TypeFlow 组合回归 `2,341 passed / 383 subtests`，完整 TypeFlow 分片为
`2,391 passed / 587 subtests`；全仓 coding-standard strict 为 `1,025 modules / 0 findings`。

### 2026-10-07 PRE-013 handwritten typing combination repair

过滤生成文件后的全量 BasedPyright 组合检查发现并修复 1 error / 4 warnings：`TypeInferrer` 在全部 feature analyzer
迁出后移除过期空 `ABC` 标记与工厂 ignore；match binding 两个 host override 补齐 `@override`；match control-flow host
的 vref metadata 返回类型统一为 `VrefExtractTypeCheckMetadata`。手写 `cyc/typeflow/tools` 全量 BasedPyright 恢复为
`0 errors / 0 warnings / 0 notes`，全仓 coding-standard strict 保持 `1,025 modules / 0 findings`，HIR/MIR/match/vref
精准回归 `261 passed / 105 subtests`。

### 2026-10-07 PRE-013 最终验收快照

人工 Review 前重构清单已完成 `335 / 335`。最终当前树验证结果：`compileall` 通过；全部手写 Python 的 Ruff、
BasedPyright 与 coding-standard strict 均为 0 findings/diagnostics；compiler dependency、feature dependency 与 feature
ownership 审计均为 0 findings。完整 unit 通过 `4,607 passed / 2,151 subtests`，完整 integration 通过
`1,738 passed / 213 subtests`。最终 ABI/native 窄组合通过 `1,165 passed / 92 subtests`，`lljit/tests` 通过
`242 passed`。生成代码与 `lljit/` 子模块未修改；语言行为、公共 API、zero-cost EH、payload ownership、cleanup、
MIR/LLVM ABI 和 LLJIT/native IR 边界保持不变。本快照取代本文件此前“最终门禁仍待完成”的过程状态描述。
