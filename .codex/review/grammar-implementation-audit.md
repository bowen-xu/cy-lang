# Cy 语法设计实现审计

> 2026-10-06 最新快照：`cyc/mir` BasedPyright `277 files / 0 errors / 0 warnings`，全仓手写 Python coding-standard strict
> `1010 modules / 0 findings`。unit/integration 全量行为门已关闭；剩余 protected-use 与 ABI/LLJIT/native 组合仍记录为
> composition-root/session 解耦待办；ABI/LLJIT/native 最终门禁已闭合。

> 2026-10-06 全仓 BasedPyright 复核：`cyc typeflow tools` 共 1082 个文件的诊断全部落在 ANTLR/Unicode 生成源；按生成源清单过滤后
> 手写 Python 为 `0 errors / 0 warnings`。因此 PRE-013 的手写类型门禁与最终行为长测均已关闭，剩余仅为兼容 mixin 职责名迁移。

> 2026-10-06 PRE-013 unit gate closure：`tests/unit` 统一通过 `4590 passed / 2151 subtests`；仅有既有
> `PytestCollectionWarning`。ABI、LLJIT/native 门禁已闭合，完整 MirLowerer session/collaborator 迁移继续列为未完成。

2026-10-06 control-flow match dispatch completion：显式 control-flow collaborator 现覆盖 match subject slot、case reachability/body、
pattern condition 和 binding wrappers；container/sequence/exception integration 暴露的 2 个回归已修复。目标 compileall、Ruff、
BasedPyright 全绿，相关精准回归 `641 passed / 49 subtests`，MRO 结构测试锁定 `ControlFlowLoweringMixin` 不回到 root。

2026-10-06 integration recheck：容器、sequence iterator、exception integration 集合 `471 passed / 35 subtests`；未发现本轮
contract 批次引入的行为、cleanup、payload ownership 或 ABI 回归。

2026-10-06 native/LLJIT recheck：`lljit/tests` 通过 `242 passed`；runtime optimization gate 无进度输出后安全中止，未将其误报为通过。

2026-10-06 PRE-002 index-loop contract closure：list/tuple index loop fragment 共 87 条 protected-use 已按窄 host contract
补充中文说明；目标 compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`，当前 `cyc/mir`
protected-use 清零。完整 root session/collaborator 迁移和 PRE-013 全量门禁继续列为未完成。

### 2026-10-06 PRE-002 array iterator host contract

- `cyc/mir/array_iterator_loops.py` 的 52 条 protected-use 诊断均对应既有 array-iterator host contract，已逐处添加带中文
  原因的行级 `reportPrivateUsage` 例外；没有改变 array iterator CFG、cleanup、callable metadata、ownership 或 MIR ABI。
- 目标 compileall、Ruff、BasedPyright 通过；MIR dependency/EH 精准回归 `232 passed / 16 subtests`。手写源码过滤后的
  BasedPyright warnings 从 `1252` 降至 `1200`，剩余 warning 继续登记为 composition-root/session 解耦库存。

### 2026-10-06 PRE-004 assignment composition-root

- `AssignmentLoweringMixin` 已从 `MirLowerer` 直接 MRO 移除；赋值编排、目标存储、覆盖析构和 tuple 解构由
  `AssignmentLoweringOrchestrator` 通过显式 `AssignmentLoweringHost` 视图持有，root 只保留窄 dispatch wrapper。
- assignment cleanup 顺序、callable-storage metadata、tuple destructure 和 MIR ABI 未改变；compileall、Ruff、目标
  BasedPyright `0 errors` 通过，MIR dependency/EH 精准回归 `233 passed / 16 subtests`，手写源码过滤后的全仓快照为
  `0 errors / 1200 warnings`，剩余 warning 仍是后续组合根职责闭包库存。

### 2026-10-06 PRE-004 MIR session ownership

- `MirLoweringSession` 现在唯一拥有 collaborator bundle 和 internal-module execution snapshot；`MirLowerer` 只通过受控
  property 暴露兼容视图，不再与 session 双重持有生命周期状态。
- 目标 compileall、Ruff、BasedPyright 为 `0 errors / 0 warnings`，MIR dependency/EH 精准回归保持 `233 passed /
  16 subtests`，手写源码全仓过滤快照保持 `0 errors / 1200 warnings`；完整 feature-lowerer 迁移仍保留为结构待办。

### 2026-10-06 PRE-004 collaborator alias ownership

- root 上 17 个 orchestrator 兼容别名已改为从 session-owned `MirLoweringCollaborators` 派生的只读属性，root 初始化
  不再持有可替换 alias；collaborator 生命周期继续由单一 session owner 管理。
- 目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，MIR dependency/EH 精准回归保持 `233 passed / 16 subtests`，
  手写源码全仓过滤快照保持 `0 errors / 1200 warnings`。

### 2026-10-06 PRE-002 dict-view host contract

- `cyc/mir/dict_views.py` 的 89 条 protected-use 诊断均对应既有 `_DictViewHost` 窄 contract，已逐处添加带中文原因的
  行级 `reportPrivateUsage` 例外；没有改变 dict-view storage、index-loop CFG、membership/element projection、cleanup、
  callable metadata、ownership 或 MIR ABI。
- 目标 compileall、Ruff、BasedPyright 均通过，MIR dependency/EH 精准回归保持 `233 passed / 16 subtests`；手写源码过滤后的
  protected-use 快照由 `1200` 降至 `1111`。完整 MirLowerer feature-lowerer/session facade 与最终 PRE-013 长测仍保留为待办。

### 2026-10-06 PRE-004 MIR session facade dedup

- 删除 `cyc/mir/lower.py` 中与 `MirLoweringSessionFacade` 重复的 9 组函数状态 property，保留 session facade 作为唯一的函数
  状态读写入口；sequence-membership block 更新改用既有受控 setter。
- 没有改变 lowering MRO、cleanup/EH、payload ownership 或 MIR ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，MIR
  dependency/EH 精准回归保持 `233 passed / 16 subtests`；完整 feature-lowerer/session facade 迁移仍保留为待办。

### 2026-10-06 PRE-004 MIR control-flow composition root

- `ControlFlowLoweringMixin` 已从 `MirLowerer` 直接继承链移除；控制流内部 helper 由 `ControlFlowLoweringOrchestrator` 通过
  窄 `MatchControlFlowHost` contract 调用，root 仅保留显式 dispatch wrapper。
- 控制流 CFG、match narrowing、静态条件优化、loop cleanup 和 MIR ABI 未改变。目标 compileall、Ruff、BasedPyright `0/0/0`，
  MIR dependency/EH/function/callable 精准回归为 `368 passed / 89 subtests`；完整 MirLowerer feature-lowerer/session facade
  迁移仍保留为待办。

### 2026-10-06 PRE-007 feature ownership gate repair

- `cyc.mir.lowering_collaborators` 已登记为 composition-root 装配模块；审计器对 `if TYPE_CHECKING` 中仅用于静态 contract 的
  root import 做显式豁免，仍禁止运行时 feature implementation 反向导入 facade。
- ownership 单测 `2 passed`，实际 audit `findings=[]`；不改变运行时 import 图或 lowering 行为。

### 2026-10-06 PRE-004 control-flow variant narrowing follow-up

- 补齐 `isinstance` narrowing 与 variant-subset binding 的显式 orchestrator 转口，修复移除 `ControlFlowLoweringMixin` 后暴露的
  内部 helper 缺口。
- scope/overloader 与 source-inventory 回归 `131 passed / 2 subtests`，目标 compileall、Ruff、BasedPyright `0/0/0`；不改变
  narrowing、CFG 或 MIR ABI。

### 2026-10-06 PRE-001 all-scope coding-standard closure

- `cyc/grammar/definition/CyLexerBase.py` 已补齐 lexer adapter Protocol 的公共 docstring、收窄一处长行，并为 4 个 ANTLR
  私有状态访问补充中文 contract 原因；全仓手写 Python `--scope all --strict` 达到 `1010 modules / 0 findings`。
- 生成 ANTLR parser、registry 与 Unicode 数据仍按 manifest 排除，lexer wrapper 本身不再有规范例外。

### 2026-10-06 PRE-002 type-helper static contract

- `cyc/mir/type_helpers.py` 的 126 条 protected-use 诊断均对应既有 `_TypeHelperHost` 窄 contract，已逐处添加中文原因的
  行级 `reportPrivateUsage` 例外；没有改变类型规范化、variant/iterator 判定、grounding 查询或 MIR ABI。
- 目标 compileall、Ruff、BasedPyright `0/0/0`，MIR variant/EH/callable 精准回归 `368 passed / 31 subtests`；过滤生成代码后的
  MIR protected-use 快照由 `1111` 降至 `985`。

### 2026-10-06 PRE-002 match-pattern class contract

- `cyc/mir/match_pattern_class_conditions.py` 的 90 条 protected-use 诊断均对应既有 match-pattern host contract，已逐处添加
  中文原因的行级 `reportPrivateUsage` 例外；class pattern field address、narrowing、guard CFG 和 MIR ABI 未改变。
- 目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准回归 `161 passed / 11 subtests`；过滤生成代码后的 MIR
  protected-use 快照由 `985` 降至 `895`。

### 2026-10-06 PRE-002 match-pattern literal/tuple contract

- `cyc/mir/match_pattern_literal_and_tuple_conditions.py` 的 74 条 protected-use 诊断均对应既有 match-pattern/tuple host
  contract，已逐处添加中文原因的行级 `reportPrivateUsage` 例外；literal/tuple nested condition、narrowing、guard CFG 和
  MIR ABI 未改变。
- 目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准回归保持 `161 passed / 11 subtests`；过滤生成代码后的
  MIR protected-use 快照由 `895` 降至 `821`。

### 2026-10-06 PRE-002 match-binding contract

- `cyc/mir/match_binding_lowering.py` 的 66 条 protected-use 诊断均对应既有 match-binding host contract，已逐处添加中文原因的
  行级 `reportPrivateUsage` 例外；binding storage、variant subset、callable metadata、ownership 和 MIR ABI 未改变。
- 目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准回归保持 `161 passed / 11 subtests`；过滤生成代码后的
  MIR protected-use 快照由 `821` 降至 `755`。

### 2026-10-06 PRE-002 match-pattern binding contract

- `cyc/mir/match_pattern_pattern_bindings.py` 的 60 条 protected-use 诊断均对应既有 match-pattern binding host contract，已逐处
  添加中文原因的行级 `reportPrivateUsage` 例外；binding storage、variant subset、ownership 和 MIR ABI 未改变。
- 目标 compileall、Ruff、BasedPyright `0/0/0`，match/dependency/EH 精准回归保持 `161 passed / 11 subtests`；过滤生成代码后的
  MIR protected-use 快照由 `755` 降至 `695`。

### 2026-10-06 PRE-002 iterator-loop contract

- `cyc/mir/iterator_loops.py` 的 76 条 protected-use 诊断均对应既有 `_IteratorLoopHost` 窄 contract，已逐处添加中文原因的
  行级 `reportPrivateUsage` 例外；iterator dispatch、CFG、cleanup、callable metadata、ownership 和 MIR ABI 未改变。
- 目标 compileall、Ruff、BasedPyright `0/0/0`，function/EH/callable 精准回归 `352 passed / 78 subtests`；过滤生成代码后的
  MIR protected-use 快照由 `695` 降至 `619`。

### 2026-10-06 PRE-002 dict-view iterator contract

- `cyc/mir/dict_view_iterator_loops.py` 的 71 条 protected-use 诊断均对应既有 dict-view iterator host contract，已逐处添加中文
  原因的行级 `reportPrivateUsage` 例外；dict.values/items iterator、enumerate、cleanup、callable metadata、ownership 和
  MIR ABI 未改变。
- 目标 compileall、Ruff、BasedPyright `0/0/0`，lower/dependency/EH/callable 精准回归 `361 passed / 14 subtests`；过滤生成代码后的
  MIR protected-use 快照由 `619` 降至 `548`。

### 2026-10-06 PRE-002 hash-iterator contract

- `cyc/mir/hash_iterator_loops.py` 的 65 条 protected-use 诊断均对应既有 `_HashIteratorLoopHost` 窄 contract，已逐处添加中文
  原因的行级 `reportPrivateUsage` 例外；dict/set iterator dispatch、CFG、cleanup、callable metadata、ownership 和 MIR ABI 未改变。
- 目标 compileall、Ruff、BasedPyright `0/0/0`，lower/dependency/EH/callable 精准回归 `361 passed / 14 subtests`；过滤生成代码后的
  MIR protected-use 快照由 `548` 降至 `483`。

### 2026-10-06 PRE-013 gate recheck

- dependency audit `615 modules / 2370 edges / 0 SCC`、feature ownership audit `0 findings` 均通过。
- 全量 `tests/unit` 单进程运行约 5 分钟无任何进度输出后中止，不能计为全量 unit 通过；最终 PRE-013 全量证明仍未关闭。

### 2026-10-06 PRE-002 dict-view values host contract

- `cyc/mir/dict_view_values.py` 的 19 条 protected-use 诊断均对应既有 `DictViewValueLoweringHost` 窄 contract，已逐处
  添加带中文原因的行级 `reportPrivateUsage` 例外；没有扩大 host 接口或改变 dict-view value/item materialization、
  callable metadata、ownership 和 MIR ABI。
- 目标 compileall、Ruff、BasedPyright 通过，MIR dependency/EH 精准回归 `158 passed / 11 subtests`；手写源码过滤后的
  BasedPyright warnings 从 `1593` 降至 `1574`，剩余 warning 仍记录为 composition-root/session 解耦库存。

### 2026-10-06 PRE-002 hash-loop host contract

- `cyc/mir/hash_loops.py` 的 21 条 protected-use 诊断均对应 `_HashLoopHost` 已声明的循环、target、cleanup 和 callable
  能力，已逐处添加带中文原因的行级 `reportPrivateUsage` 例外；没有改变 hash-backed dict/set `for`/`enumerate` 的
  CFG、loop stack、target binding、callable metadata 或容器 ABI。
- 目标 compileall、Ruff、BasedPyright 通过，MIR dependency/EH 精准回归 `158 passed / 11 subtests`；手写源码过滤后的
  BasedPyright warnings 从 `1574` 降至 `1553`，剩余 warning 仍登记为 composition-root/session 解耦库存。

### 2026-10-06 PRE-002 assignment overwrite cleanup host contract

- `cyc/mir/assignment_overwrite_cleanup.py` 的 23 条 protected-use 诊断均对应 `AssignmentLoweringHost` 已声明的
  canonicalization、destructor、callable metadata、current block/function 能力，已逐处添加带中文原因的行级
  `reportPrivateUsage` 例外；没有改变覆盖写入前的 variant/tuple/array/container/callable cleanup 指令、ownership
  metadata 或析构顺序。
- 目标 compileall、Ruff、BasedPyright 通过，assignment/cleanup/container 结构回归 `20 passed / 30 subtests`；手写源码
  过滤后的 BasedPyright warnings 从 `1553` 降至 `1530`，剩余 warning 继续登记为 composition-root/session 库存。

### 2026-10-06 PRE-002 lifetime array allocation host contract

- `cyc/mir/lifetime_array_allocations.py` 的 26 条 protected-use 诊断均对应 `LifetimeArrayAllocationHost` 已声明的
  allocation、placement、zero-cost constructor、callable metadata 和 current block 能力，已逐处添加带中文原因的行级
  `reportPrivateUsage` 例外；没有改变 array allocation、placement construction、element address、ownership 或 ABI。
- 目标 compileall、Ruff、BasedPyright 通过；`test_mir_lower_dependencies.py` 为 `15 passed / 11 subtests`，callable-storage
  回归 `202 passed / 3 subtests`。手写源码过滤后的 BasedPyright warnings 从 `1530` 降至 `1504`；`test_codegen_eh.py`
  超过 120 秒无输出后中止，仍记录为未验证。

### 2026-10-06 PRE-002 match variant subset host contract

- `cyc/mir/match_variant_subset.py` 的 27 条 protected-use 诊断均对应 `_MatchVariantSubsetHost` 已声明的
  variant member lookup、current function/block 和 subset binding case 能力，已逐处添加带中文原因的行级
  `reportPrivateUsage` 例外；没有改变 variant tag dispatch、subset unwrap/rebox、case/merge/trap CFG、ownership 或 ABI。
- 目标 compileall、Ruff、BasedPyright 通过，match-pattern/lower 结构回归 `17 passed / 11 subtests`；手写源码过滤后的
  BasedPyright warnings 从 `1504` 降至 `1477`，剩余 warning 继续登记为 composition-root/session 库存。

### 2026-10-06 PRE-002 cleanup ownership destructor host contract

- `cyc/mir/cleanup_owned_value_destructors.py` 的 31 条 protected-use 诊断均对应 `CleanupLoweringContext` 已声明的
  cleanup allocation、current function/block、callable metadata、iterator classification 和 destructor 能力，已逐处添加
  带中文原因的行级 `reportPrivateUsage` 例外；没有改变 container/callable/iterator/view/variant/array/tuple cleanup 指令、
  payload metadata、ownership 或 zero-cost cleanup 顺序。
- 目标 compileall、Ruff、BasedPyright 通过，cleanup/EH/container 回归 `158 passed / 30 subtests`；手写源码过滤后的
  BasedPyright warnings 从 `1477` 降至 `1446`，剩余 warning 继续登记为 composition-root/session 库存。

### 2026-10-06 PRE-002 match subpattern condition host contract

- `cyc/mir/match_pattern_subpattern_conditions.py` 的 30 条 protected-use 诊断均对应 `MatchPatternLoweringContext` 已声明
  的 subpattern dispatch、variant/type matching、class/tuple address 和 binding 能力，已逐处添加带中文原因的行级
  `reportPrivateUsage` 例外；没有改变 type/tuple/class/literal subpattern 分派、variant tag 条件、field/tuple address、
  pattern binding CFG 或 ABI。
- 目标 compileall、Ruff、BasedPyright 通过，match-pattern/lower/EH 回归 `160 passed / 11 subtests`；手写源码过滤后的
  BasedPyright warnings 从 `1446` 降至 `1416`，剩余 warning 继续登记为 composition-root/session 库存。

### 2026-10-06 PRE-002 range loop host contract

- `cyc/mir/range_loops.py` 的 31 条 protected-use 诊断均对应 `_RangeLoopHost` 已声明的 current function/block、常量、
  expression、loop stack、scope 和 target 能力，已逐处添加带中文原因的行级 `reportPrivateUsage` 例外；没有改变
  range(start/stop/step) 常量处理、step-zero 诊断、loop CFG、scope、cleanup、loop metadata 或 ABI。
- 目标 compileall、Ruff、BasedPyright 通过，scope/lower/EH 回归 `173 passed / 13 subtests`；手写源码过滤后的
  BasedPyright warnings 从 `1416` 降至 `1385`，剩余 warning 继续登记为 composition-root/session 库存。

### 2026-10-06 PRE-002 class destructor cleanup host contract

- `cyc/mir/cleanup_class_destructors.py` 的 33 条 protected-use 诊断均对应 `CleanupLoweringContext` 已声明的 class
  destructor call/invoke、zero-cost unwind、field cleanup effect、recursive type cleanup 和 class metadata 能力，已逐处添加
  带中文原因的行级 `reportPrivateUsage` 例外；没有改变 destructor ABI、cleanup ownership、unwind 或字段递归判定。
- 目标 compileall、Ruff、BasedPyright 通过，cleanup/EH/class ABI 回归 `197 passed / 12 subtests`；手写源码过滤后的
  BasedPyright warnings 从 `1385` 降至 `1352`，剩余 warning 继续登记为 composition-root/session 库存。

### 2026-10-06 PRE-002 cleanup scope-stack host contract

- `cyc/mir/cleanup_scope_stack.py` 的 43 条 protected-use 诊断均对应 `CleanupLoweringContext` 已声明的 scope stack、cleanup
  range、loop-exit、owner-moved、cleanup dispatch 与 active range context 能力，已逐处添加带中文原因的行级
  `reportPrivateUsage` 例外；没有改变 scope stack、cleanup ordering、zero-cost range/unwind、ownership 或 cleanup ABI。
- 目标 compileall、Ruff、BasedPyright 通过，cleanup/EH/scope 回归 `165 passed / 14 subtests`；手写源码过滤后的
  BasedPyright warnings 从 `1352` 降至 `1309`，剩余 warning 继续登记为 composition-root/session 库存。

### 2026-10-06 PRE-002 lifetime orchestration host contract

- `cyc/mir/lifetimes.py` 的 57 条 protected-use 诊断均对应 `LifetimeLoweringHost` 已声明的 del/new、array/object placement、
  zero-cost constructor cleanup、payload rethrow、constructor call 和 current function/block 能力，已逐处添加带中文原因的
  行级 `reportPrivateUsage` 例外；没有改变 lifetime ownership、cleanup ordering、zero-cost EH 或 ABI。
- 目标 compileall、Ruff、BasedPyright 通过，cleanup/EH/callable-storage 回归 `352 passed / 15 subtests`；手写源码过滤后的
  BasedPyright warnings 从 `1309` 降至 `1252`，剩余 warning 继续登记为 composition-root/session 库存。

### 2026-10-05 PRE-002 MIR exception lowering session state

- `MirLoweringSession` 新增 session-owned `MirExceptionLoweringState`，统一拥有 exception binding slots、try/catch/finally、constructor cleanup、zero-cost catch 与 builtin throw helper 状态；`MirLoweringSessionFacade` 仅通过显式 property/setter 暴露兼容字段名。
- `ExceptionLoweringStateMixin` 为独立 EH probe 保留同一状态代理；exception/cleanup/assignment/function host `.pyi` 与 Protocol 将重复可变字段改为 property contract，避免 composition root 与 fragment 同时声明状态。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`；MIR/EH 相关单测 `201 passed / 84 subtests`，exception integration `288 passed / 39 subtests`。本批次不改变 raise/catch/finally、zero-cost EH、payload ownership、cleanup 或 ABI；完整 MirLowerer session/collaborator 迁移仍未完成。

### 2026-10-05 PRE-002 MIR cleanup-range property contract

- `cleanup_scope_stack.py` 对 session facade 的 active cleanup-range 写回保留窄行级 contract ignore，避免把 property-backed state 退回 fragment 本地字段；`basedpyright cyc/mir` 的 error 数为 0，现存仅为既有 protected-use warning 库存。
- MIR EH `143 passed` 与 exception integration `288 passed / 39 subtests` 未受影响。

### 2026-10-05 PRE-002 MIR externalization policy session state

- `externalize_imported_dependencies` 由 `MirLoweringSession` 单一拥有，`MirLowerer` 只暴露 property；variant 独立 probe 保留局部 property-backed 默认值，不把 root 配置重新写成公开 feature 字段。
- 目标 compileall、Ruff、BasedPyright `0/0/0`，MIR EH/variant/capability 回归 `153 passed / 17 subtests`；模块外部依赖筛选与 ABI 行为不变。

### 2026-10-05 PRE-010 TypeFlow sequence setitem stop-prefix seam

- `typeflow/engine_slice_values.py` 将 sequence setitem 的用户协议处理抽为显式 `_apply_protocol_setitem_stop_effects` 协作者；保留 `__setitem__` 命中、`__getitem__` fallback、StopIteration 过滤、materialization site 字符串与环境合并顺序。
- 目标 compileall、Ruff、BasedPyright 均通过，TypeFlow 单元回归 `2129 passed / 383 subtests`，compiler coding-standard strict `613 modules / 0 findings`；本批次不改变 sequence assignment、协议分派或 effect 传播语义，提交 `405a6ef1`。

### 2026-10-05 PRE-010 TypeFlow sequence assignment protocol seam

- `typeflow/engine_sequence_assignment.py` 将用户定义 `__setitem__`/`__getitem__` 的协议写回循环抽为 `_apply_protocol_setitem_effects`；facade 保留 builtin、top、ref-like 分支与协作者装配，保留 `__setitem__` 优先、getitem 返回引用的 summary 回写和 materialization site。
- 目标 compileall、Ruff、BasedPyright 均通过，协议 assignment 精准回归 `2 passed`，TypeFlow 单元回归 `2129 passed / 383 subtests`；本批次不改变 sequence assignment、lvalue summary 或 TypeFlow effect 语义，提交 `8303c21a`。

### 2026-10-05 PRE-002 MIR list membership collaborator seam

- `cyc/mir/list_membership.py` 新增显式 `ListMembershipLoweringHost` 与 `lower_list_membership(host, ...)`，`MirLowerer` 移除 `ListMembershipLoweringMixin` 继承并保留窄 wrapper；旧 mixin 只作为兼容入口，不再参与 composition-root MRO。
- 目标 compileall、Ruff 与 compiler strict `613 modules / 0 findings` 通过，MIR membership 精准回归 `1 passed`，提交 `89596d62`；list scan 的 block、operand、terminator 和 list element compare 顺序保持不变。其余 lowering family 的完整迁移仍未完成。

### 2026-10-05 PRE-002 MIR membership dispatch collaborator seam

- `cyc/mir/membership.py` 新增显式 `MembershipExpressionLoweringHost`、`lower_membership_expr` 与 `lower_positive_membership_expr`；`MirLowerer` 移除 `MembershipExpressionLoweringMixin` 继承并保留窄 wrapper，兼容 mixin 不再参与 root MRO。
- 目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`、compiler strict `613 modules / 0 findings`、feature ownership `0 findings`，MIR membership 精准回归 `1 passed`；not-in 反转及所有容器分派顺序保持不变，提交 `26a32e62`。

### 2026-10-05 PRE-010 TypeFlow index assignability seam

- `typeflow/engine_reference_assignment.py` 将 `_check_index_assignable` 的单一 receiver 类型分支抽为 `_check_index_assignable_for_type`；保留 slice、list/array/ref-like、cref、dict、set、tuple 与用户协议 fallback 的错误边界和顺序。
- 目标 compileall、Ruff、BasedPyright 均通过，index/slice/tuple assignment 精准回归 `32 passed`，TypeFlow 全量 `2129 passed / 383 subtests`；本批次不改变 assignment、hashability 或 lvalue summary 语义，提交 `2931d136`。

### 2026-10-05 PRE-010 TypeFlow aggregate min/max seam

- `typeflow/engine_aggregate_builtins.py` 将单 iterable `min/max` 的静态 entries、prefix/tail、key/default 与 orderability 处理抽为 `_infer_single_iterable_min_max_call`；外层只保留参数解析、default 约束和多候选分派。
- 目标 compileall、Ruff、BasedPyright 均通过，min/max 精准回归 `3 passed / 12 subtests`，TypeFlow 全量 `2129 passed / 383 subtests`；本批次不改变 aggregate builtin 结果与错误边界，提交 `a758d6f4`。

### 2026-10-05 PRE-010 TypeFlow callable StopIteration method seam

- `typeflow/engine_callable_stop_iteration.py` 将 union receiver 上的 builtin fallback 与用户 method-layer dispatch 抽为 `_user_method_layers_may_raise_stop_iteration`；外层保留表达式/参数推导、type-object fast path 和统一结果判定。
- 目标 compileall、Ruff、BasedPyright 均通过，method/type-object StopIteration 精准回归 `13 passed / 38 subtests`，TypeFlow 全量 `2129 passed / 383 subtests`；本批次不改变 overload applicability、interface receiver 或 StopIteration effect 传播，提交 `516b4668`。

### 2026-10-05 PRE-004 dict-view cleanup seam

- `cyc/mir/dict_views.py` 将循环栈 cleanup 返回值显式消费，并用命名区分不参与 lowering 的 view type 参数；保留 dict view 借用、ownership、callable metadata 与 loop merge 顺序。
- 目标 compileall、Ruff 通过，callable-storage/MIR EH 精准回归 `345 passed / 3 subtests`；本批次不改变 dict view/MIR ABI，文件剩余的 private host contract 警告仍登记为 composition-root 边界库存。

### 2026-10-05 PRE-002 profiler state boundary

- `cyc/profiler.py` 为 NullCompilerProfiler 的兼容空操作参数、CompilerProfiler 的状态字段和文件写入返回值补齐显式类型；保留 stage/event/snapshot/artifact/finish 的原有副作用与 JSON 输出顺序。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，build backend/build emit 相关回归 `36 passed`；全量 `cyc` warnings 从 `7,854` 降至 `7,819`。本批次不改变 profiler schema、输出目录或 native/LLJIT 行为。

### 2026-10-05 PRE-002 snapshot payload boundary

- `cyc/profile_snapshots.py` 将 HIR/MIR 外部节点集合、索引节点、JSON mapping/sequence 递归和 artifact writer 返回值建模为显式 `dict`/`Iterable`/`Mapping` 边界，保留兼容字段缺失与 cycle 处理。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，异常 ABI 相关精准回归 `18 passed`；全量 `cyc` warnings 从 `7,870` 降至 `7,854`。本批次不改变 snapshot schema、HIR/MIR summary 或 LLVM artifact 内容。

### 2026-10-05 PRE-002 LLJIT capability and optimization boundary

- `cyc/jit_backend.py` 复用显式 LLJIT module/runtime metadata/EH probe Protocol，`cyc/optimization.py` 收窄 optimization level 与 inline primitive 诊断 payload，消除动态 `Any` 和隐式字符串拼接。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，JIT/optimization 精准回归 `47 passed / 5 subtests`；全量 `cyc` warnings 从 `7,889` 降至 `7,870`。本批次不改变 LLJIT run/link、zero-cost EH 探测或优化级别行为。

### 2026-10-05 PRE-002 support runtime policy boundary

- `cyc/support.py` 新增 `_SupportLLJIT` 并显式建模 runtime symbol table、IR linking 与 linker capability；`cyc/support_runtime_policy.py` 将 preview payload 收窄为 `list[str]`，同时清理 policy 诊断字符串的隐式拼接。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，support policy `24 passed / 8 subtests`、build emit `12 passed`；全量 `cyc` warnings 从 `7,917` 降至 `7,889`。本批次不改变 Tier A/B/C 分类、native runtime symbol ownership、LLJIT linking 或 ABI。

### 2026-10-05 PRE-002 support artifact facade boundary

- `cyc/support_artifacts.py` 新增 `_SupportFacade`、`_LinkerCapability` 与 `_LLJITArtifactModule`，将动态 support facade、in-process linker capability、ABI materialization 输入和 LLJIT object emission 收窄为显式 Protocol；兼容 monkeypatch 与公开 artifact 编排入口保持不变。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，build/backend/native artifact 窄回归 `57 passed`；feature ownership audit `0 findings`。本批次不改变静态 archive、object、shared-library/executable linking、LLJIT/native C ABI 或生成文件边界。
- 后续仍需完成三大 composition root 的完整 session/collaborator 迁移、剩余大函数/大模块拆分、全仓 `cyc/` 类型债务和 PRE-013 最终全量门禁。

### 2026-10-05 PRE-002 TypeInferrer module binding analyzer

- 新增 `module_binding_analyzer.py` 与 `ModuleBindingSnapshot`，集中拥有 class/protocol/type-alias/grounding/assigned 收集；`TypeInferenceSemanticSession` 创建唯一 analyzer，`ModuleInferenceOrchestrator` 只消费该 snapshot。
- 结构/引用回归 `16 passed`，feature ownership audit `0 findings`；不改变模块 binding 顺序、类型别名解析、HIR/MIR/LLVM 或 ABI。完整 TypeInferrer semantic analyzer 迁移仍列为未完成。

### 2026-10-05 PRE-002 TypeInferrer type-alias feature analyzer

- 新增 `type_alias_analyzer.py`，以 `TypeAliasInferenceHost` Protocol 和 `TypeAliasInferenceAnalyzer` dataclass 承担类型别名解析；`TypeInferenceSemanticSession` 统一拥有该 analyzer，root 只保留兼容入口。
- 新增结构门禁确认 analyzer 不反向导入 `TypeInferrer`；类型推断声明/引用精准回归 `15 passed`，不改变类型别名解析、generic constructor metadata、HIR/MIR/LLVM 或 ABI。完整 semantic feature analyzer 迁移仍列为未完成。

### 2026-10-05 PRE-002 TypeInferrer tuple feature analyzer

- 新增 `tuple_type_analyzer.py`，以 `TupleTypeInferenceHost` Protocol 和 `TupleTypeInferenceAnalyzer` dataclass 承担 tuple lvalue 同质性、tuple 值类型校验和异质 tuple 的 variant fallback；`TypeInferenceSemanticSession` 统一拥有 analyzer，`TypeInferrer` 仅保留窄宿主 contract 与兼容入口。
- 结构/引用回归 `17 passed`，目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，feature ownership audit `0 findings`，提交 `0cc6b2b9`。
- 本批次保留空 tuple 的 `NoneType`、首元素赋值兼容检查、异质 iterator 的 variant fallback 与原有分派顺序，不改变 HIR/MIR/LLVM、zero-cost EH、payload ownership、LLJIT/native ABI。完整 TypeInferrer semantic feature analyzer/session 迁移仍未完成。

### 2026-10-05 PRE-002 TypeInferrer variant target analyzer

- 新增 `variant_target_analyzer.py`，以 `VariantTargetAnalyzerHost` Protocol 和 session-owned `VariantTargetAnalyzer` 承担 variant/union target 识别与 union→variant 规范化；`TypeInferrer` 仅保留兼容委托入口，职责模块不反向依赖 composition root。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，HIR 结构/引用回归 `18 passed`，feature ownership audit `0 findings`，提交 `88c6f3b3`。
- 本批次保留 `normalize_variant_type` 的成员顺序、未解析类型的 fail-fast 诊断与现有 target dispatch，不改变 variant storage/coercion、HIR/MIR/LLVM、zero-cost EH、payload ownership、LLJIT/native ABI。完整 Variant feature analyzer 和 TypeInferrer session 迁移仍未完成。

### 2026-10-05 PRE-002 Variant storage/selection analyzer extension

- `VariantTargetAnalyzer` 进一步拥有 variant member 首个可赋值选择和递归 storage-context 转换；`TypeInferrer` 只提供 `check_variant_member_assignable` 这一窄 host 能力并保留兼容入口。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，HIR 结构/引用回归 `18 passed`，variant integration 精准回归 `54 passed / 185 deselected`，feature ownership audit `0 findings`，提交 `1d6fc9ee`。
- 本批次保留 `ilist` fail-fast、容器/引用/函数返回类型递归顺序、首个可赋值 member 规则和现有诊断，不改变 variant coercion、HIR/MIR/LLVM、zero-cost EH、payload ownership 或 LLJIT/native ABI。

### 2026-10-05 PRE-002 Variant storage coercion analyzer

- `VariantTargetAnalyzer` 进一步拥有 list/ilist/dict/set/tuple/array/ref/cref storage coercion、嵌套 child 推断和 resolved-type assignability 校验；root 仅提供显式 expression、array-size、hashability 与 inference capability。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，结构/ref + variant integration 回归 `57 passed / 200 deselected`，feature ownership audit `0 findings`，提交 `fff88656`。
- 本批次保留 `ilist` 限制、数组 `...` 尺寸补全、容器递归顺序、引用 expected type 设置和 child resolved-type 校验，不改变 variant coercion、HIR/MIR/LLVM、zero-cost EH、payload ownership 或 LLJIT/native ABI。

### 2026-10-05 PRE-002 Variant boxing analyzer

- `VariantTargetAnalyzer` 进一步拥有 variant boxing 与 selected ref/cref member coercion；`TypeInferrer` 仅提供完整 assignability、cref binding 和 expression inference capability。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，结构/ref + variant integration 回归 `57 passed / 200 deselected`，feature ownership audit `0 findings`，提交 `f4015085`。
- 本批次保留 selected-index、variant constructor re-inference、expected reference type 设置和 cref binding 顺序，不改变 variant ownership、HIR/MIR/LLVM、zero-cost EH、payload ownership 或 LLJIT/native ABI。

### 2026-10-05 PRE-002 Variant feature root removal

- `TypeInferrer` 的 variant 实际调用路径已全部委托到 `VariantTargetAnalyzer`，移除 `VariantTypeSupportMixin` composition-root inheritance；旧 `variant.py` 仅作为兼容导出保留，不再参与 root MRO。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，结构/ref + variant integration 回归 `57 passed / 200 deselected`，feature ownership audit `0 findings`，提交 `a068ad9f`。
- 本批次保持 variant target/storage/boxing/member dispatch 的既有顺序和诊断，不改变 HIR/MIR/LLVM、zero-cost EH、payload ownership、LLJIT/native ABI。TypeInferrer 其余 feature family 的 session/collaborator 迁移仍未完成。

### 2026-10-05 PRE-002 Operator inference analyzer

- 新增 session-owned `OperatorInferenceAnalyzer`，统一拥有 special-method 映射、overload resolution、默认参数补全、closed class-constraint 判定和 specialization 编排；`TypeInferrer` 移除 `OperatorInferenceMixin` inheritance，直接 bases 从 21 降为 20。
- 目标 compileall、Ruff、BasedPyright 均为 `0 errors / 0 warnings / 0 notes`，结构与 operator integration 回归 `15 passed`，feature ownership audit `0 findings`，提交 `7a569987`。
- 本批次保留 overload lookup、right operand 推断、默认参数 coercion、comparison bool return 约束和 specialization 顺序，不改变 HIR/MIR/LLVM、zero-cost EH、payload ownership 或 LLJIT/native ABI。旧 `operator_calls.py` 仅保留兼容导出。

### 2026-10-05 PRE-002 backend and snapshot dynamic boundaries

- `target_info.py`、`lljit_loader.py`、`optimization.py` 与 `profile_snapshots.py` 已把 LLJIT 动态模块、regex 结果和外部 snapshot 节点收窄为局部 Protocol、`cast(object, ...)` 或显式字符串序列。
- 目标 compileall、Ruff、BasedPyright 通过，target/loader/optimization/main 状态单测 `21 passed`；全量手写 `cyc` warnings 从 `7,957` 降至 `7,949`。不改变 LLJIT/native C ABI、优化级别语义或 snapshot JSON 结构。

### 2026-10-05 PRE-002 HIR nullable resolution guards

- `classes.py`、`function_context.py`、`loops.py`、`match_flow.py` 与 `variables.py` 已将 `_resolve_type`、resolved initializer 和 narrowing payload 的可空返回显式建模，保留 unresolved 时的既有诊断和分支行为。
- 目标 compileall、Ruff、BasedPyright 通过，声明/引用精准回归通过；全量手写 `cyc` warnings 从 `7,965` 降至 `7,957`。本批次不改变 HIR 解析顺序、类型诊断、MIR/LLVM 或 ABI。

### 2026-10-05 PRE-002 MIR lifecycle nullable guard alignment

- `cleanup_ownership_registration.py`、`expression_calls.py`、`function_declaration_lowering.py`、`function_module_lifecycle.py` 与 `lifetimes.py` 已用显式局部可空类型对齐 host contract，同时保留脱离函数/block 上下文时的运行时异常与 cleanup guard。
- 目标 compileall、Ruff、BasedPyright 通过，异常/cleanup/function dependency 精准回归 `62 passed / 171 subtests`；全量手写 `cyc` warnings 从 `7,979` 降至 `7,965`。本批次不改变 invoke、module lifecycle、ownership 或 lifetime ABI。

### 2026-10-05 PRE-002 MIR lowering fragment override contracts

- `expression_callable_child_projection.py`、`expression_ternary_subscript.py`、`membership.py`、`sequence_membership.py` 与 `tuple_index_loops.py` 已为 9 个跨 host 继承方法补齐显式 `@override`。
- 目标 compileall、Ruff、BasedPyright 通过，相关结构回归 `34 passed / 79 subtests`；全量手写 `cyc` warnings 从 `7,988` 降至 `7,979`。本批次不改变 expression dispatch、callable-storage、tuple loop、cleanup 或 zero-cost EH 语义。

### 2026-10-05 PRE-002 cross-stage host override contracts

- codegen/HIR/MIR 十个静态 host `.pyi` 已为继承自 container runtime、semantic/type-check、function inference 与 expression helper 的 18 个能力补齐显式 `@override`；目标 BasedPyright `0 errors / 0 warnings`。
- 相关结构回归 `39 passed / 79 subtests`；全量 `cyc` warnings 从 `8,006` 降至 `7,988`。本批次不改变运行时 MRO、表达式/声明分派、cleanup、zero-cost EH、callable-storage 或 native ABI。

### 2026-10-05 PRE-002 MIR cleanup active-context typing

- `cyc/mir/cleanup_scope_stack.py`、`function_params.py` 与 `exception_constructor_cleanup.py` 将 `_current_func`、`_current_block` 的静态非空 host contract 与运行时可脱离上下文保护显式对齐；使用局部可空 cast，不改变 cleanup、参数 ABI 或异常构造行为。
- 三个目标文件均通过 compileall、Ruff、BasedPyright；异常 lowering/analysis 精准回归通过。该批次只清除不必要可空比较，不宣称 MIR lowerer session 或 composition-root facade 已完成。

### 2026-10-05 PRE-002 tools callable-storage verify contract closure

- `tools/compiler_gate_steps/callable_storage_verify_03.py` 已将 array cleanup、type-object constructor/static return、vref wrapper、callable thunk 和 union signature 的 gate state/codegen/lowering 协作边界收窄为显式 Protocol；`callable_storage_verify_01.py` 已将 recursive literal、projected metadata、iterator cleanup、container layout 和 recording codegen 边界收窄为显式 Protocol。
- 两个目标文件均通过 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`；callable-storage 精准回归均为 `8 passed / 33 subtests`，提交 `e63410db`、`f9ba5381`。
- tools 全量 BasedPyright 当前为 `128 modules / 0 errors / 0 warnings / 0 notes`。本批次只建模 gate probe 的局部能力接口，不改变 callable-storage ABI、payload ownership、cleanup、MIR/LLVM 边界或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow numeric-comparisons collaborator typing

- `typeflow/engine_numeric_comparisons.py` 已将静态 equality key、numeric promotion/comparison、bool-like validation 和 builtin sort/sorted keyword 协作者收敛为显式局部 collaborators，并收窄 equality-key 集合与诊断拼接；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 numeric/comparison/bool/sort 精准回归 `71 passed / 8 subtests`，提交 `caff8c0f`。
- 本批次只收口 numeric-comparisons 的类型/协作边界，不改变数值 promotion、比较语义、bool-like overload、静态常量 equality、sort/sorted 参数解析、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- numeric-comparisons 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,157 warnings / 0 notes`；精准回归为 `71 passed / 8 subtests`。
- 该刷新只证明本轮 numeric-comparisons 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow summary-solver collaborator typing

- `typeflow/engine_summary_solver.py` 已将 summary orchestration、write/delete join、return metadata、parameter callbacks 和 convergence state 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 summary/external-summary/parameter-write 精准回归 `169 passed / 54 subtests`，提交 `2f04ad9e`。
- 本批次只收口 summary-solver 的类型/协作边界，不改变 summary fixed-point 收敛、effects、write/delete facts、return metadata、参数占位对象、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- summary-solver 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,088 warnings / 0 notes`；精准回归为 `169 passed / 54 subtests`。
- 该刷新只证明本轮 summary-solver 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow lvalue-cleanup collaborator typing

- `typeflow/engine_lvalue_cleanup.py` 已将 assignment、delete、escape、for-binding、tuple target 和 iterator element 协作者收敛为显式局部 collaborators，并收窄 lvalue owner tuple 与诊断拼接；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 delete/escape/for-loop/tuple-target/lvalue 精准回归 `197 passed`，提交 `171a69f3`。
- 本批次只收口 lvalue-cleanup 的类型/协作边界，不改变删除可用性、region cleanup、escape/ownership、for 迭代静态事实、tuple destructuring、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- lvalue-cleanup 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,019 warnings / 0 notes`；精准回归为 `197 passed`。
- 该刷新只证明本轮 lvalue-cleanup 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow binding-facts collaborator typing

- `typeflow/engine_binding_facts.py` 已将 type/object/hasattr refinement、parameter write/delete/escape effect 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 binding/refinement/summary-effect 精准回归 `107 passed / 8 subtests`，提交 `6cf92390`。
- 本批次只收口 binding-facts 的类型/协作边界，不改变 type-object/hasattr refinement、parameter write/delete/escape facts、静态 index marker、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- binding-facts 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 952 warnings / 0 notes`；精准回归为 `107 passed / 8 subtests`。
- 该刷新只证明本轮 binding-facts 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow fixture effect payload typing

- `typeflow/fixture_writes.py` 已将 effect/delete/return-field payload 的动态字典边界收窄为显式 `dict[str, object]`，保留 compact index marker 和兼容 payload 形状；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 fixture summary/effect 精准回归 `158 passed / 54 subtests`，提交 `b6a513d6`。
- 本批次只收口 fixture payload 的类型边界，不改变测试 fixture 的输入兼容性、summary effect/delete facts、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- fixture effect payload 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 791 warnings / 0 notes`；精准回归为 `158 passed / 54 subtests`。
- 该刷新只证明本轮 fixture payload 类型收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow HIR adapter payload typing

- `typeflow/adapters/cy_hir_adapter_part_04.py`、`part_05.py`、`part_06.py` 已将 HIR metadata/payload mapping 与 sequence 边界收窄为显式 typed mapping/sequence，并补齐 `override` contract；目标三文件 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 HIR adapter 回归 `168 passed`，提交 `1c4bb3db`。
- 本批次只收口 HIR metadata 适配器的类型边界，不改变 declared effects、generic bindings、return/write/delete facts、index marker、HIR→TypeFlow 兼容性、语法定义、MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- HIR adapter payload 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 290 warnings / 0 notes`；精准回归为 `168 passed`。
- 该刷新只证明本轮 HIR adapter payload 类型收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow initialization collaborator typing

- `typeflow/engine_initialization.py` 已将 policy/index/session state、声明注册、class/interface lookup 与 storage validation 协作者显式绑定并补齐状态类型；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 initialization/type-alias/inheritance/storage 精准回归 `37 passed / 3 subtests`，提交 `4aa64d25`。
- 本批次只收口 TypeFlow initialization 的类型/协作边界，不改变声明注册顺序、type alias、class/interface lookup、storage hashability、模块上下文、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- initialization 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 186 warnings / 0 notes`；精准回归为 `37 passed / 3 subtests`。
- 该刷新只证明本轮 initialization 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow literals-and-patterns collaborator typing

- `typeflow/engine_literals_and_patterns.py` 已将 match binding、list/array/set/tuple/dict literal、hashability 与 ownership 协作者收敛为显式局部 collaborators，并收窄 tuple runtime constants；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 pattern/literal/hashability 精准回归 `84 passed / 3 subtests`，提交 `0bddc573`。
- 本批次只收口 literals-and-patterns 的类型/协作边界，不改变 match binding、容器 literal、hashability、ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- literals-and-patterns 批次完成后复跑完整 TypeFlow 单元回归，结果保持 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,163 warnings / 0 notes`。
- 该刷新只证明本轮 literals-and-patterns 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow method-surface collaborator typing

- `typeflow/engine_method_surface.py` 已将 receiver surface、interface/class attribute、method summary 与 dispatch 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 method/interface/readonly/summary 精准回归 `333 passed / 107 subtests`，提交 `f1d81270`。
- 本批次只收口 method-surface 的类型/协作边界，不改变 receiver surface、interface/class attribute、method summary、dispatch、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- method-surface 批次完成后，完整 TypeFlow 单元回归的最新已验证快照仍为 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,228 warnings / 0 notes`。
- 该刷新只证明本轮 method-surface 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow allocation-calls collaborator typing

- `typeflow/engine_allocation_calls.py` 已将 alloc/dealloc/slice、iterator protocol、named builtin call 和 keyword normalization 协作者收敛为显式局部 collaborators，并修正静态常量分支和诊断拼接；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 alloc/slice/iterator/named-call 精准回归 `278 passed / 42 subtests`，提交 `7d0312fd`。
- 本批次只收口 allocation-calls 的类型/协作边界，不改变 alloc/dealloc/slice、iterator protocol、named builtin call、keyword normalization、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- allocation-calls 批次完成后，完整 TypeFlow 单元回归的最新已验证快照仍为 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,293 warnings / 0 notes`。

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
- 该刷新只证明本轮 allocation-calls 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow builtin-call-effects collaborator typing

- `typeflow/engine_builtin_call_effects.py` 已将 builtin、sorted/min-max、iterable consumption、print 和 user-call effect 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 builtin/call/iterable/StopIteration 精准回归 `262 passed / 45 subtests`，提交 `077ed0e6`。
- 本批次只收口 builtin-call-effects 的类型/协作边界，不改变 builtin/user call effects、sorted/min-max、iterable consumption、print、StopIteration、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- builtin-call-effects 批次完成后，完整 TypeFlow 单元回归的最新已验证快照仍为 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,353 warnings / 0 notes`。
- 该刷新只证明本轮 builtin-call-effects 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow container-constructors collaborator typing

- `typeflow/engine_container_constructors.py` 已将 tuple/list/set/dict constructor、静态 iterable、动态长度和 ownership 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 container/constructor 精准回归 `199 passed / 25 subtests`，提交 `f72cabfb`。
- 本批次只收口 container-constructor 的类型/协作边界，不改变 tuple/list/set/dict 构造、静态常量、动态长度、ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- container-constructors 批次完成后，完整 TypeFlow 单元回归的最新已验证快照仍为 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,414 warnings / 0 notes`。
- 该刷新只证明本轮 container-constructor 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow statement-transfer collaborator typing

- `typeflow/engine_statement_transfer.py` 已将异常边、声明、调用和 return transfer 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 statement/exception/declare/return 精准回归 `470 passed / 247 subtests`，提交 `66cbecf2`。
- 本批次只收口 statement-transfer 的类型/协作边界，不改变异常 handler/refinement、声明初始化、invoke/constructor effects、return annotation、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- statement-transfer 批次完成后，完整 TypeFlow 单元回归的最新已验证快照仍为 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,475 warnings / 0 notes`。
- 该刷新只证明本轮 statement-transfer 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow assignment-expected collaborator typing

- `typeflow/engine_assignment_and_expected.py` 已将 unary/binop expected、assignment/tuple/lvalue、move、field/index write 协作者收敛为显式局部 collaborators，并收窄 tuple runtime constants；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 assignment/tuple/move/field 精准回归 `138 passed`，提交 `0f0a4fa6`。
- 本批次只收口 assignment/expected 的类型/协作边界，不改变 assignment、tuple destructure、move/borrow、field/index write、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- assignment-expected 批次完成后，完整 TypeFlow 单元回归仍保持 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,535 warnings / 0 notes`。
- 该刷新只证明本轮 assignment-expected 职责边界收口未引入行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow method-values collaborator typing

- `typeflow/engine_method_values.py` 已将 positional/named method receiver、type-object、interface slot、generic specialization 与 summary dispatch 协作者收敛为显式局部 collaborators，并清理诊断文案拼接；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 method/type-object 精准回归 `96 passed`，提交 `d547ea04`。
- 本批次只收口 method value 的类型/协作边界，不改变 method dispatch、readonly receiver、generic specialization、summary materialization、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- method-values 批次完成后，完整 TypeFlow 单元回归仍保持 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,792 warnings / 0 notes`。
- 该刷新只证明本轮 method-values 职责边界收口未引入行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow type-object-builtins collaborator typing

- `typeflow/engine_type_object_builtins.py` 已将 type-object constructor、dict/len/iterator static metadata 与 class/interface dispatch 协作者收敛为显式局部 collaborators，并收窄 tuple runtime constants；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 type-object/dict/len/iterator 精准回归 `97 passed / 10 subtests`，提交 `f13354ac`。
- 本批次只收口 type-object builtin 的类型/协作边界，不改变 constructor、dict/len/iterator static metadata、class/interface dispatch、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- type-object-builtins 批次完成后，完整 TypeFlow 单元回归仍保持 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,728 warnings / 0 notes`。
- 该刷新只证明本轮 type-object-builtins 职责边界收口未引入行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow method-effects collaborator typing

- `typeflow/engine_method_effects.py` 已将 builtin/custom method 的 receiver、readonly、mutation、summary 与 StopIteration effect 协作者收敛为显式局部 collaborators，并显式消费 summary solver 返回值；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 method effect/readonly/StopIteration 精准回归 `10 passed`，提交 `87adfba8`。
- 本批次只收口 method effect 的类型/协作边界，不改变 builtin/custom dispatch、readonly receiver、mutation、summary materialization、StopIteration、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- method-effects 批次完成后，完整 TypeFlow 单元回归仍保持 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,660 warnings / 0 notes`。
- 该刷新只证明本轮 method-effects 职责边界收口未引入行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow variant-type-values collaborator typing

- `typeflow/engine_variant_type_values.py` 已将 variant construction、unsafe-cast、type-of/type-is 与 generic annotation substitution 协作者收敛为显式局部 collaborators，并显式消费 summary solver/parse 返回值；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 variant/unsafe-cast/type-of/type-is 精准回归 `28 passed`，提交 `4eef2cc4`。
- 本批次只收口 variant/type reflection 的类型/协作边界，不改变 variant construction、unsafe-cast、type-of/type-is、generic annotation substitution、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- variant-type-values 批次完成后，完整 TypeFlow 单元回归仍保持 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,596 warnings / 0 notes`。
- 该刷新只证明本轮 variant-type-values 职责边界收口未引入行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow pattern-values collaborator typing

- `typeflow/engine_pattern_values.py` 已将 tuple/class pattern value、field binding 和 known-match 协作者收敛为显式局部 collaborators，并修正 None pattern 的不可达分支诊断；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 pattern/match 精准回归 `104 passed / 3 subtests`，提交 `a78a9953`。
- 本批次只收口 pattern-values 的类型/协作边界，不改变 tuple/class pattern matching、field binding、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow expected-predicate collaborator typing

- `typeflow/engine_expected_predicates.py` 已将 expected predicate、binop、isinstance/type-is/typeof 和 pattern-match 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 expected/predicate/pattern/typeof 精准回归 `129 passed / 47 subtests`，提交 `d86a4924`。
- 本批次只收口 expected-predicate 的类型/协作边界，不改变 predicate/binop/pattern matching 推导、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow named-call-effect collaborator typing

- `typeflow/engine_named_call_effects.py` 已将 named/external/type-object call effects、summary materialization 和 method dispatch 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 named/type-object/call-effect 精准回归 `108 passed / 19 subtests`，提交 `a3d5cc60`。
- 本批次只收口 named-call-effect 的类型/协作边界，不改变 named/external/type-object 调用、summary materialization、method dispatch、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- builtin-call、call-effect、iterable-consumption、iterator/unpack、sequence-assignment、aggregate-builtin、summary-delete、named-call 与 expected-predicate 十个职责批次完成后，完整 TypeFlow 单元回归保持 `2,129 passed / 383 subtests`；全量 BasedPyright 当前为 `0 errors / 2,913 warnings / 0 notes`。
- 该刷新只证明本轮 TypeFlow 职责边界收口未引入行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow summary-delete collaborator typing

- `typeflow/summary_delete_effects.py` 已将 definite/maybe field/index delete 的 lookup、fact update 和 ownership 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 summary/delete 精准回归 `175 passed / 54 subtests`，提交 `fec4aa89`。
- 本批次只收口 summary-delete 的类型/协作边界，不改变 field/index delete、maybe facts、ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow aggregate-builtin collaborator typing

- `typeflow/engine_aggregate_builtins.py` 已将 filter/abs/round/min-max、静态 iterable 和 callable effect 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 aggregate/filter/round/min/max/abs 精准回归 `117 passed / 26 subtests`，提交 `5008deab`。
- 本批次只收口 aggregate-builtin 的类型/协作边界，不改变 filter/abs/round/min-max、静态 iterable/callable effect、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow sequence-assignment collaborator typing

- `typeflow/engine_sequence_assignment.py` 已将 sequence get/setitem、mapped summary 写回和 lvalue 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 sequence/assignment/lvalue/setitem 精准回归 `168 passed`，提交 `b083783b`。
- 本批次只收口 sequence-assignment 的类型/协作边界，不改变 get/setitem、mapped summary、lvalue/ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow iterator/unpack collaborator typing

- `typeflow/engine_iterator_and_unpack.py` 已将 iterator cursor、star/kwstar 展开、静态 next 和 lazy-effect 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 iterator/unpack/kwarg/star/next 精准回归 `186 passed / 29 subtests`，提交 `7cf3e09e`。
- 本批次只收口 iterator/unpack 的类型/协作边界，不改变静态 cursor、star/kwstar 展开、lazy effect、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow iterable-consumption collaborator typing

- `typeflow/engine_iterable_consumption_effects.py` 已将 iterable consumption、sequence/iterator effect、bool reduction 与 StopIteration 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 iterable/StopIteration/bool/sort/min/max 精准回归 `304 passed / 49 subtests`，提交 `6a78fcf3`。
- 本批次只收口 iterable-consumption 的类型/协作边界，不改变 sequence/iterator 消费、bool reduction、StopIteration、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow call-effect collaborator typing

- `typeflow/engine_call_effects.py` 已将 call effect、参数消费/逃逸、user-call candidate 与 generic variant 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 call/effect/generic 精准回归 `595 passed / 242 subtests`，提交 `d5093f83`。
- 本批次只收口 call-effect 的类型/协作边界，不改变参数消费、逃逸、borrow、overload/generic variant 推导、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow builtin-call collaborator typing

- `typeflow/engine_builtin_calls.py` 已将 primitive/type/print/dict/container constructor expected-type 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 builtin/constructor/expected 精准回归 `311 passed / 149 subtests`，提交 `8ba13c4a`。
- 本批次只收口 builtin-call 的类型/协作边界，不改变 primitive/type/print/dict/container constructor 推导、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batches full regression

- string/static-membership/static-container/map-filter/operator/dict-index-value 六个职责批次完成后，完整 TypeFlow 单元回归保持 `2,129 passed / 383 subtests`；该验证覆盖本轮静态类型/显式 collaborator 收口的统一行为边界。
- 当前 TypeFlow 全量 BasedPyright 快照为 `0 errors / 3,377 warnings / 0 notes`；warnings 仍按职责闭包继续收口，未将全量 0/0 误报为完成。

### 2026-10-04 PRE-002 TypeFlow static-membership protocol closure

- `typeflow/engine_static_membership.py` 已补齐 tuple/list/set、dict-view 与 iterator membership 的 Protocol 自递归契约，消除 TypeFlow 全量的 3 个真实 BasedPyright errors；Ruff、compileall 与 membership 精准回归 `107 passed`，提交 `51f499ff`。
- 本批次只修复静态 membership host contract 的声明缺口，不改变 membership 判定、容器/迭代器常量语义、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow static-membership collaborator typing

- `typeflow/engine_static_membership.py` 进一步将 static tuple/dict/iterator membership 的跨职责调用收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 membership 精准回归保持 `107 passed`，提交 `612fc328`。
- 本批次只收口 static membership 的类型/协作边界，不改变 membership 判定、容器/迭代器常量语义、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow static-container-facts collaborator typing

- `typeflow/engine_static_container_facts.py` 已将静态 iterable、dict-view、range 和 sequence-length 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与静态 membership/range/iterable 精准回归 `22 passed`，提交 `c778b68f`。
- 本批次只收口 static container facts 的类型/协作边界，不改变容器常量、dict view、range、ownership metadata 或 HIR/MIR/LLVM、zero-cost EH、LLJIT/native ABI 语义。

### 2026-10-04 PRE-002 TypeFlow map-filter collaborator typing

- `typeflow/engine_map_filter.py` 已将 map/filter lazy iterator、静态 entries、callback、child-facts 和 effect 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 map/filter/lazy-iterator 精准回归 `127 passed / 9 subtests`，提交 `074d7d6e`。
- 本批次只收口 map/filter 的类型/协作边界，不改变 lazy iterator、callback effects、静态 entries、ownership metadata 或 HIR/MIR/LLVM、zero-cost EH、LLJIT/native ABI 语义。

### 2026-10-04 PRE-002 TypeFlow operator collaborator typing

- `typeflow/engine_operators.py` 已将 operator dispatch、identity/reference、list/tuple concat、ownership effect 和 static metadata 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 identity/binop/concat/membership 精准回归 `85 passed`，提交 `ba86e4bd`。
- 本批次只收口 operator 的类型/协作边界，不改变 operator dispatch、identity/reference、concat、ownership effects 或 HIR/MIR/LLVM、zero-cost EH、LLJIT/native ABI 语义。

### 2026-10-04 PRE-002 TypeFlow dict-index-value collaborator typing

- `typeflow/engine_dict_index_values.py` 已将 index/slice、sequence/ref、dict key/value、dynamic remove marker 与 popitem 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 index/dict/slice 精准回归 `409 passed / 41 subtests`，提交 `b26874a8`。
- 本批次只收口 dict/index value 的类型/协作边界，不改变索引、slice、dict key/value、dynamic remove marker、popitem 或 HIR/MIR/LLVM、zero-cost EH、LLJIT/native ABI 语义。

### 2026-10-04 PRE-002 TypeFlow lazy-iterator callback collaborator typing

- `typeflow/engine_lazy_iterator_callbacks.py` 已将 lazy iterator batch/source/callback、StopIteration detection、constructor/function dispatch 协作者收敛为显式局部 collaborators，并将目标文件 BasedPyright 收口至 `0 errors / 0 warnings`；Ruff、compileall 与 lazy-iterator/map/filter/StopIteration 精准回归 `240 passed / 14 subtests`，提交 `f96e6536`。
- 本批次只收口 lazy iterator callback 的类型/协作边界，不改变 source/callback effects、StopIteration、constructor dispatch 或 HIR/MIR/LLVM、zero-cost EH、LLJIT/native ABI 语义。

### 2026-10-04 PRE-002 TypeFlow string-method collaborator boundary

- `typeflow/engine_string_methods.py` 的字符串方法分派、静态结果、容器 site、索引/布尔校验与 iterable/assignability 协作者已显式绑定，并对动态字符串方法调用建立精确 callable 类型边界；BasedPyright、Ruff、compileall 通过，字符串精准回归 `113 passed / 5 subtests`，提交 `d8e61879`。
- 本批次只收口 string-method host collaborator 与动态调用类型边界，不改变字符串方法行为、错误语义、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow callable-values collaborator boundary

- `typeflow/engine_callable_values.py` 的 callable invoke、type-object effects、summary materialization 与 callable storage 协作者已显式绑定，并清理诊断文案拼接；BasedPyright、Ruff、compileall 通过，callable/type-object/invoke 精准回归 `236 passed / 229 subtests`，提交 `75396a0d`。
- 本批次只收口 callable/type-object value 的 host collaborator 和诊断文案边界，不改变 callable ABI、summary effects、ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow fixture-effects mapping boundary

- `typeflow/fixture_effects.py` 的 fixture field/index write mapping 已收窄为显式 `dict[str, object]` 与 `Iterable[object]` 边界；BasedPyright、Ruff、compileall 通过，fixture/effect 精准回归 `236 passed / 10 subtests`，提交 `b1b175d4`。
- 本批次只收口测试 fixture 的 mapping 类型边界，不改变 TypeFlow 运行时、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow interface-validation collaborator boundary

- `typeflow/engine_interface_validation.py` 的 interface constraint、associated-type binding、method signature/effect validation 协作者已显式绑定，并清理错误文案拼接；BasedPyright、Ruff、compileall 通过，interface/associated-type 精准回归 `49 passed`，提交 `683d4e5f`。
- 本批次只收口 interface implementation validation 的 host collaborator 与诊断文案边界，不改变接口兼容性、associated types、effects、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow expected-expression collaborator boundary

- `typeflow/engine_expected_expression.py` 的 expected-expression 分派、collection literal、generic field inference 和 constructor receiver 协作者已显式绑定，并消除局部变量遮蔽；BasedPyright、Ruff、compileall 通过，expected/conditional/generic-field/constructor 精准回归 `162 passed / 49 subtests`，提交 `7b79f0fc`。
- 本批次只收口 expected-expression 的 host collaborator 和局部类型边界，不改变表达式推导、泛型字段绑定、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow iterable-call collaborator boundary

- `typeflow/engine_iterable_calls.py` 的 iterable-to-list、next、bool reduction、sum 与 marker 解析协作者已显式绑定，并将动态 tuple 常量收窄为显式 object tuple；BasedPyright、Ruff、compileall 通过，iterable/next/sorted/zip/sum/print 精准回归 `413 passed / 94 subtests`，提交 `32ed288b`。
- 本批次只收口 iterable aggregate builtin 的 host collaborator 与 marker 常量边界，不改变迭代器、StopIteration、ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow field-assignment collaborator boundary

- `typeflow/engine_field_assignment.py` 的字段/索引 storage 校验、静态容器事实和 sequence mutation 协作者已显式绑定，并补齐 tuple 常量类型边界；BasedPyright、Ruff、compileall 通过，字段/索引精准回归 `46 passed`，提交 `94c41876`。
- 本批次只收口 field/index assignment 的 host collaborator 与 tuple 常量边界，不改变写入事实、ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow class-interface relations collaborator boundary

- `typeflow/engine_class_interface_relations.py` 的 class/interface MRO、associated type、soft-interface 与 signature validation 协作者已显式绑定，移除 89 个跨职责静态告警；BasedPyright、Ruff、compileall 通过，完整 TypeFlow 回归 `2129 passed / 383 subtests`，提交 `a32ab5e3`。
- 本批次只收口 class/interface relation 的 host collaborator 边界，不改变类型关系、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow reference-assignment lvalue closure

- `typeflow/engine_reference_assignment.py` 的 index/slice、sequence protocol、ref storage 与 field/index lvalue orchestration 协作者已显式绑定，并将递归 owner tuple 收窄为 `tuple[object, ...]`；BasedPyright、Ruff、compileall 通过，ref/lvalue 精准回归 `71 passed`，提交 `c05b1e17`。
- 本批次只收口 reference assignment 的 lvalue 协作边界，不改变 ownership、cleanup、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow reference-assignment collaborator boundary

- `typeflow/engine_reference_assignment.py` 的 sequence protocol index assignment、writable ref validation、ref assignment 与 known-ref storage 协作者已显式绑定，额外移除 28 个跨职责静态告警；BasedPyright、Ruff、compileall 通过，ref/lvalue 精准回归 `71 passed`，提交 `1c513630`。
- 本批次只收窄 reference assignment 的 index/ref storage 协作边界；field/index lvalue orchestration 的剩余协作者仍待处理，不改变 ownership、cleanup、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow reference-assignment index boundary

- `typeflow/engine_reference_assignment.py` 的 `_check_index_assignable` 已显式绑定 slice/list/array/ref/dict/set/tuple index 协作者，移除 19 个跨职责静态告警；BasedPyright、Ruff、compileall 通过，index/slice/ref assignment 精准回归 `49 passed`，提交 `7e5486ff`。
- 本批次只收窄 index/slice assignability 的跨职责调用边界；reference lvalue field/index orchestration 仍继续处理，不改变 ownership、cleanup、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow sequence-value collaborator boundary

- `typeflow/engine_sequence_values.py` 的 tuple/list/set 静态值、prefix facts、dict entries、getitem dispatch 与 StopIteration effect 协作者已显式绑定，并收窄动态常量容器类型；BasedPyright、Ruff、compileall 通过，getitem/pop/sequence protocol 精准回归 `78 passed / 3 subtests`，提交 `05ab75da`。
- 本批次只收窄 sequence value 的跨职责调用和静态常量边界，不改变 tuple/list/set value、getitem、StopIteration effect、ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow numeric-builtin collaborator boundary

- `typeflow/engine_numeric_builtins.py` 的 round/pow/divmod/alloc/dealloc/abs/hash/len/str expected-annotation 协作者已显式绑定，移除 89 个跨职责静态告警；BasedPyright、Ruff、compileall 通过，numeric/allocation 精准回归 `240 passed / 24 subtests`，提交 `c20cb79b`。
- 本批次只收窄 numeric/allocation builtin 的跨职责调用边界，不改变数值推导、allocation/deallocation effect、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow fixture mapping boundary

- `typeflow/fixture_effects.py`、`fixture_nodes.py` 与 `fixture_writes.py` 的动态 fixture mapping 分支统一收窄为 `dict[str, object]`，移除约 183 个未知 mapping 类型传播告警；BasedPyright 目标文件 0 errors，compileall 与 fixture 回归 `14 passed / 204 subtests` 通过，提交 `a1f3dd74`。
- 本批次只收窄测试 fixture 的输入类型边界，不改变 TypeFlow 运行时、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow sequence-method collaborator boundary

- `typeflow/engine_sequence_methods.py` 的 builtin sequence、dict、set、view、mutation、search、sort 和 clear 协作者已显式绑定，移除 130 个跨职责静态告警并消除隐式字符串拼接；BasedPyright、Ruff、compileall 通过，sequence/dict/set 精准回归 `128 passed / 13 subtests`，提交 `dda6cb4f`。
- 本批次只收窄 sequence method 的跨职责调用边界，不改变容器 search、dict classinfo、set relation、mutation effects、ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow runtime type-value collaborator boundary

- `typeflow/engine_runtime_type_values.py` 的 runtime type query、`isinstance`/`issubclass`、`callable`、`hash`、`hasattr` 与 literal-pattern value 协作者已显式绑定，收窄 tuple classinfo 常量边界并移除 53 个跨职责静态告警；BasedPyright、Ruff、compileall 通过，精准回归 `284 passed / 229 subtests`，提交 `1b037dd5`。
- 本批次只收窄 runtime type-value 的跨职责调用边界，不改变 class/interface dispatch、classinfo、hash summary、literal matching、ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow declared-effects collaborator boundary

- `typeflow/engine_declared_effects.py` 的 declared field/index/return/global metadata、annotation value 和 direct-return path 协作者已显式绑定，并收窄 nested mapping 为 `dict[str, object]`；BasedPyright、Ruff、compileall 通过，声明 effect 精准回归 `124 passed`，提交 `40307f77`。
- 本批次只收窄 declared effect metadata 的跨职责调用和 mapping 类型边界，不改变 field/index/return/global effect、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow scalar builtin collaborator boundary

- `typeflow/engine_scalar_builtins.py` 的 orderability、pow/divmod、Unicode、print 和 primitive constructor 协作者已显式绑定，移除 49 个 protected/implicit-concat warnings；BasedPyright、Ruff、compileall 通过，scalar builtin 精准回归 `239 passed / 59 subtests`，提交 `e85a6d0a`。
- 本批次只收窄 scalar builtin 的跨职责调用边界，不改变 pow/divmod、Unicode、print、primitive constructor、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow method-dispatch collaborator boundary

- `typeflow/engine_refine_method_dispatch.py` 的 interface slot、field storage、class dispatch 和 method lookup 协作者已显式绑定，移除 49 个 protected/implicit-concat warnings；BasedPyright、Ruff、compileall 通过，interface/field/method 精准回归 `49 passed`，提交 `348773a5`。
- 本批次只收窄 method dispatch 的跨职责调用边界，不改变 interface slot、field storage、method lookup、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow summary materialization collaborator boundary

- `typeflow/engine_summary_materialization.py` 的 summary return/index/field、static container fact 和 ownership 协作者已显式绑定，移除 48 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，summary 精准回归 `158 passed / 54 subtests`，提交 `77f6c386`。
- 本批次只收窄 summary materialization 的跨职责调用边界，不改变 summary return/index/field、ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow set mutation collaborator boundary

- `typeflow/engine_set_mutation.py` 的 static set update/binary/relation、membership、container fact replacement 和 ownership 协作者已显式绑定，移除 47 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，set 精准回归 `82 passed / 13 subtests`，提交 `87502401`。
- 本批次只收窄 set mutation 的跨职责调用边界，不改变静态 set facts、membership、ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow analysis orchestration collaborator boundary

- `typeflow/engine_analysis.py` 的 module initialization、CFG build/analyze、exception route、summary seed 和 policy/lowering 协作者已显式绑定，移除 46 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，完整 TypeFlow 单元回归 `2129 passed / 383 subtests`，提交 `b5bb2640`。
- 本批次只收窄分析编排的跨职责调用边界，不改变 module initialization、CFG/exception route、summary seed、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow expression-dispatch collaborator boundary

- `typeflow/engine_expression_dispatch.py` 的 literal/pattern/call/access/operator/ref/type-object 分派协作者已显式绑定，移除 46 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，完整 TypeFlow 单元回归 `2129 passed / 383 subtests`，提交 `5adc6f96`。
- 本批次只收窄表达式总分派的跨职责调用边界，不改变表达式推导、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow function-key collaborator boundary

- `typeflow/engine_function_keys.py` 的函数注册、泛型特化、cref 自动绑定、参数窄化和 declared-storage coercion 协作者已显式绑定，移除 44 个 protected/unknown/implicit-concat warnings；BasedPyright、Ruff、compileall 通过，function-key/generic/cref 精准回归 `45 passed`，提交 `f6aca36d`。
- 本批次只收窄函数 key 与参数窄化的跨职责调用边界，不改变泛型特化、cref/ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow lazy iterator effects collaborator boundary

- `typeflow/engine_lazy_iterator_effects.py` 的 current/pending/remaining group、next normal/stop 和 batch effect 协作者已显式绑定，并补齐 next host contract；BasedPyright、Ruff、compileall 通过，lazy iterator 精准回归 `34 passed`，提交 `6117fe55`。
- 本批次只收窄 lazy iterator effect 的跨职责调用边界，不改变 iterator cursor、StopIteration effect、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow CFG builder typing boundary

- `typeflow/cfg_builder.py` 的 stop-iteration predicate、exception route 和 builder state 已补齐显式类型，并明确 cleanup/pop/build 结果的消费；BasedPyright、Ruff、compileall 通过，CFG/control/finally 精准回归 `100 passed`，提交 `86de9ff9`。
- 本批次只收窄 CFG builder 的类型边界与无返回值调用契约，不改变控制流、finally/exception route、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow unary membership collaborator boundary

- `typeflow/engine_unary_membership.py` 的 unary effect、dunder-backed builtin、class operator method 和 membership/hashability 协作者已显式绑定，移除 42 个 protected/unused warnings；BasedPyright、Ruff、compileall 通过，unary/membership 精准回归 `123 passed / 15 subtests`，提交 `346415e0`。
- 本批次只收窄 unary/membership effect 的跨职责调用边界，不改变 membership、hashability、StopIteration、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow static operators collaborator boundary

- `typeflow/engine_static_operators.py` 的 membership、unary overload、tuple/equality ordering 和静态数值常量协作者已显式绑定，移除 42 个 protected/implicit-concat/Any warnings；BasedPyright、Ruff、compileall 通过，operator/unary/membership 精准回归 `121 passed / 3 subtests`，提交 `006bc906`。
- 本批次只收窄 static operator result 的跨职责调用边界，不改变静态常量结果、operator overload、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow ref/iterator values collaborator boundary

- `typeflow/engine_ref_and_iterator_values.py` 的 deref/cref/vref、iterable element、iterator protocol 和 next value 分支已显式绑定 host collaborators，移除 41 个 protected/implicit-concat warnings；BasedPyright、Ruff、compileall 通过，ref/iterator 精准回归 `519 passed / 29 subtests`，提交 `80200a29`。
- 本批次只收窄 ref/iterator value 读取与 iterator protocol 的跨职责调用边界，不改变引用读取、iterator protocol、payload ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow condition-effects collaborator boundary

- `typeflow/engine_condition_effects.py` 的 condition refinement、truthiness、bool/iterable effect、isinstance reflection 和 equality refinement 分支已显式绑定 host collaborators，移除 41 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，condition/isinstance/equality 精准回归 `82 passed / 4 subtests`，提交 `faa6fae4`。
- 本批次只收窄条件 effect/refinement 的跨职责调用边界，不改变 condition refinement、truthiness、StopIteration effect、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow bool-reduction collaborator boundary

- `typeflow/engine_bool_reduction_effects.py` 的 static/lazy iterator cursor、prefix stop、bool-like effect 和 pending-group 处理已显式绑定 host collaborators，移除 41 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，bool/lazy-iterator 精准回归 `90 passed / 10 subtests`，提交 `ec32c78a`。
- 本批次只收窄 bool-reduction effect 的跨职责调用边界，不改变 iterator cursor、bool reduction、StopIteration effect、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow iterator values collaborator boundary

- `typeflow/engine_iterator_values.py` 的 enumerate/zip 静态物化、lazy iterator effect、prefix child facts 和 const tuple 解析已显式绑定 host collaborators，移除 87 个 protected/unknown-type warnings；BasedPyright、Ruff、compileall 通过，iterator/zip/enumerate 精准回归 `477 passed / 50 subtests`，提交 `b7dd171d`。
- 本批次只收窄 iterator value materialization 的跨职责调用和 const tuple 类型边界，不改变 iterator materialization、lazy effect、payload ownership、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow expression StopIteration collaborator boundary

- `typeflow/engine_expression_stop_iteration.py` 的 type-object、conditional/boolop、membership、operator、pattern 和 assignment prefix 分支已显式绑定 host collaborators，移除 93 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交 `f749d97c`。
- 本批次只收窄表达式 StopIteration 与 assignment prefix 的跨职责调用边界，不改变 StopIteration 风险判定、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow StopIteration calls collaborator boundary

- `typeflow/engine_stop_iteration_calls.py` 的 builtin/operator、iterable consumption、iterator protocol、method summary 和 lazy iterator effect 分支已显式绑定 host collaborators，移除 83 个 protected/unused-result warnings；BasedPyright、Ruff、compileall 通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交 `f5808d52`。
- 本批次只收窄 StopIteration call/effect 的跨职责调用边界，不改变 StopIteration 风险判定、iterator cleanup、summary materialization、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow StopIteration prefix collaborator boundary

- `typeflow/engine_stop_iteration_prefix.py` 的递归 dispatch、call/method/invoke/constructor、condition/operator、index 和 subexpression 分支已显式绑定 host collaborators，移除 113 个 protected-use warnings；BasedPyright、Ruff、compileall 通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交 `fd63fc70`。
- 本批次只收窄 StopIteration prefix 的跨职责调用边界，不改变递归环境传播、StopIteration effect、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-004 TypeInferrer semantic session ownership

- 新增 `TypeInferenceSemanticSession`，统一拥有 `TypeInferenceSession`、模块编排器与声明编排器；`TypeInferrer` 保留兼容入口，HIR BasedPyright、
  Ruff、compileall 通过，结构/HIR 回归 `21 passed / 26 subtests`，提交 `a71f1a8f`。
- 本批次只调整 HIR 语义编排 ownership，不改变语法定义、声明顺序、类型别名解析、推断行为、MIR/LLVM ABI、zero-cost EH 或 LLJIT/native ABI；
  完整 feature analyzer/service 迁移仍待后续批次。

### 2026-10-04 PRE-002 TypeFlow assignability collaborator boundary

- `typeflow/engine_type_assignability.py` 已将 class/interface identity、callable variance、generic binding 和 target expansion 协作者显式绑定，
  移除 85 个 protected/implicit-concat warnings；BasedPyright、Ruff、compileall 通过，assignability/callable 精准回归 `163 passed / 229 subtests`，提交 `a584ec1e`。
- 本批次只收窄 TypeFlow 类型可赋值边界，不改变语法定义、HIR/MIR/LLVM、接口约束、callable effect、generic variance、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow reference-value collaborator boundary

- `typeflow/engine_reference_values.py` 已将 ref/vref/deref、lvalue/addressability 和 field/index value 协作者显式绑定，移除 67 个
  protected/unused-result warnings；BasedPyright、Ruff、compileall 通过，ref/vref/deref 精准回归 `421 passed / 10 subtests`，提交 `f338b85a`。
- 本批次只收窄 TypeFlow 引用值与 lvalue 边界，不改变语法定义、HIR/MIR/LLVM、引用所有权、borrow/deref 释放检查、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow StopIteration carrier collaborator boundary

- `typeflow/engine_stop_iteration_carriers.py` 已将 carrier/condition/assignment、len/next 和 summary-effect 协作者显式绑定，移除 116 个
  protected/unused-result warnings；BasedPyright、Ruff、compileall 通过，StopIteration 精准回归 `132 passed / 5 subtests`，提交 `f69e1220`。
- 本批次只收窄 TypeFlow StopIteration 载体与边缘 effect 边界，不改变语法定义、HIR/MIR/LLVM、prefix/summary 语义、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow builtin-method facts collaborator boundary

- `typeflow/engine_builtin_method_facts.py` 已将 list/set/dict 静态事实更新、prefix/ownership 和 container replacement 协作者显式绑定，
  移除 155 个 protected/杂项 warnings；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `859ac683`。
- 本批次只收窄 TypeFlow 静态容器事实更新边界，不改变语法定义、HIR/MIR/LLVM、mutation/ownership、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow field-value collaborator boundary

- `typeflow/engine_field_values.py` 已将 module namespace、field/contained-field lookup、storage/type annotation 和 method-call 协作者显式绑定，
  移除 38 个 protected-host warnings；BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `fbd13bf8`。
- 本批次只收窄 TypeFlow 的语法单元值读取边界，不改变语法定义、HIR/MIR/LLVM、字段删除/释放检查、payload ownership、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 tools callable storage schema typing

- `tools/compiler_gate_schema/callable_storage_abi.py` 的 checks、representative shapes、递归子访问器违例与 errors 数组已完成显式类型收窄；
  BasedPyright `0 errors / 0 warnings`，Ruff/compileall 与 schema 精准回归 `11 passed / 656 subtests`，提交 `ae63592a`。
- 本批次只涉及 gate schema validator 的静态类型边界；未修改语法定义、生成 parser、HIR/MIR/LLVM ABI、zero-cost EH、LLJIT 或 native IR。

### 2026-10-04 PRE-002 tools exception ABI schema typing

- `tools/compiler_gate_schema/exception_abi.py` 的 legacy inventory、boundary policy、payload escape 与 Cy-source totals payload 已完成显式类型收窄；
  BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，相关 gate/schema 测试 `2 passed`，提交 `84cea3fb`。
- 本批次只涉及 schema validator 的静态类型边界；未修改语法定义、生成 parser、exception ABI、MIR/LLVM、zero-cost EH、LLJIT 或 native IR。

### 2026-10-04 PRE-002 tools schema validator sweep

- `tools/compiler_gate_schema/*.py` 的 11 个手写 validator 全部通过 BasedPyright `0 errors / 0 warnings`；该扫描未修改语法定义、生成 parser、
  exception ABI、MIR/LLVM、zero-cost EH、LLJIT 或 native IR，也不代表整个 tools 类型门禁完成。

### 2026-10-04 PRE-002 tools low-risk utility typing

- `json_contracts.py`、`codegen_ir_helpers.py` 与 `cy_lljit_migration_inventory.py` 均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall
  通过，LLJIT migration 相关精准回归 `2 passed`，提交 `0c2ce596`；未改变语法定义、生成 parser、native/LLJIT ABI 或 provider 行为。

### 2026-10-04 PRE-002 tools low-warning audit typing

- 五个工具审计/报告模块达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，LLJIT blocker 精准回归 `1 passed`，提交 `b728c31a`；
  未改变语法定义、生成 parser、MIR/LLVM、native/LLJIT ABI 或 provider 行为。

### 2026-10-04 PRE-002 tools audit gate typing

- 两个审计/gate 模块达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，异常审计 batch summary 精准回归 `4 passed`，提交
  `4ec972fa`；未改变语法定义、生成 parser、exception ABI、zero-cost EH 或 native/LLJIT 行为。

### 2026-10-04 PRE-002 tools embedded TypeFlow report typing

- `typeflow_report_embedded.py` 达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，提交 `0d2e0dec`；未改变语法定义、
  TypeFlow report 提取语义、HIR/MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR。

### 2026-10-04 PRE-002 tools LLJIT audit CLI typing

- `cy_lljit_audit_cli.py` 达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，CLI 精准回归 `3 passed`，提交 `90ba91a6`；
  未改变语法定义、生成 parser、LLJIT audit gate、provider、native ABI 或 producer migration 判定。

### 2026-10-04 PRE-002 tools compiler gate CLI typing

- `compiler_gate_cli.py` 达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，提交 `e3a41a14`；未改变语法定义、生成 parser、
  gate 顺序、schema、compiler/runtime ABI、zero-cost EH 或 LLJIT/native IR。

### 2026-10-04 PRE-002 tools primitive support gate typing

- `compiler_gate_primitive_support.py` 达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，精准回归 `2 passed / 3 subtests`，
  提交 `0066dfe1`；未改变语法定义、生成 parser、primitive registry、zero-cost EH 或 LLJIT/native IR。

### 2026-10-04 PRE-002 tools residual audit typing

- 两个 external lifecycle/exception audit 模块达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，异常审计 summary/format
  精准回归 `14 passed`，提交 `5bdc2f93`；未改变语法定义、生成 parser、exception ABI、zero-cost EH 或 LLJIT/native IR。

### 2026-10-04 PRE-002 tools primitive support schema typing

- `tools/compiler_gate_schema/primitive_support.py` 的 registry、lookup、MIR/O0、optimized residual、conversion 与 fallback payload 已完成显式类型收窄；
  BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，精准回归 `2 passed / 3 subtests`，提交 `673b602b`。
- 本批次只涉及 gate schema validator 的静态类型边界；未修改语法定义、生成 parser、HIR/MIR/LLVM ABI、zero-cost EH、LLJIT 或 native IR。

### 2026-10-04 PRE-002 tools fibonacci schema typing

- `tools/compiler_gate_schema/fibonacci.py` 的 timing、ratio、IR guard、extra optimization guard 与 native guard payload 已完成显式类型收窄；
  BasedPyright `0 errors / 0 warnings`，Ruff/compileall 通过，精准测试 `4 passed / 11 subtests` + `1 passed`，提交 `2ef717be`。
- 本批次只涉及 gate schema validator 的静态类型边界；未修改语法定义、生成 parser、HIR/MIR/LLVM ABI、zero-cost EH、LLJIT 或 native IR。

### 2026-10-04 PRE-002 tools destructor policy schema typing

- `tools/compiler_gate_schema/destructor_policy.py` 的 checks、IR object、动态嵌套检查与 errors 数组已完成显式类型收窄；
  BasedPyright `0 errors / 0 warnings`，Ruff/compileall 与 schema 精准回归 `12 passed / 665 subtests`，提交 `f1ecebd7`。
- 本批次只涉及 gate schema validator 的静态类型边界；未修改语法定义、生成 parser、HIR/MIR/LLVM ABI、zero-cost EH、LLJIT 或 native IR。

> 审计日期：2026-08-15
> 重构后更新：2026-08-14
> 设计基线：`.codex/design/grammar.md`
> 审计范围：语法定义、HIR/语义分析、MIR、LLVM/LLJIT、运行时、例子与测试。
> 本报告判断的是“设计文档中的语义是否有稳定实现”，不以 ANTLR 能否接受某个写法作为唯一标准。

## 1. 结论摘要

### 2026-10-02 收口批次补记

- compiler/codegen 的缓存与组合根类型契约已收窄：lowerer/codegen 使用显式 factory cast，global cache 由 composition root property 提供，profiler/profile writer 使用 Mapping 边界；相关结构回归 `13 passed / 7 subtests`。
- 该批次只修复静态职责边界，不改变语法行为、MIR/LLVM ABI、zero-cost EH、payload ownership、生成 grammar 或 `lljit/` 子模块。
- callable-array catch-loop 的 zero-cost EH 误判已修复（提交 `56be2d40`）；精准回归通过，MIR EH + exception integration 保持 `425 passed / 35 subtests`。
- 收口快照：`basedpyright cyc` `705 files / 1,073 errors` 全部来自已登记生成 parser/registry 边界，手写残余为 0；`typeflow/` 与 `tools/` 均为 `0 errors`。callable-storage/destructor-policy gate 已通过探针刷新恢复全绿；warnings、composition-root 完整迁移、特殊长函数拆分及最终 compiler/ABI/LLJIT/native 验证仍未完成。

### 2026-10-02 重构进度补记

- assignment/iterator/cleanup 与 expression/attribute facade 的静态职责边界已补齐，未修改生成语法文件、`lljit/` 或 native ABI；MIR EH/exception integration `425 passed / 35 subtests`。
- provider/payload 审计已跟随职责拆分：LLJIT provider 88 项迁移映射、exception payload guard 与 lvalue host 结构测试均通过；这些是审计与契约校正，不改变语法行为或 ABI。最终全量 unit、compiler/ABI/LLJIT/native 门禁，以及三大 composition root 的完整迁移仍未完成。
- TypeFlow summary solver 的下一轮状态组装已从主求解函数中提取，保持 summary effect/write/delete 与返回字段合并语义；该项属于实现结构收敛，不改变语法或 HIR 语义。
- TypeFlow summary 的 direct/nested write join 已按职责闭包拆分，仍保持 definite/maybe effect 传播与返回字段合并顺序；该项不改变语法行为、MIR/LLVM ABI 或异常语义。
- 当前 unit 主回归已达 `3,703 passed / 2,081 subtests`，codegen EH 另有 `854 passed / 50 subtests`；这证明现有语法实现回归稳定，但不替代尚未完成的 ABI/LLJIT/native 与 composition-root 全量验收。
- 正确运行环境下 integration 全集为 `1,718 passed / 213 subtests`，20 个失败集中在既有 vref associated-type/class-interface 与 const-eval/scope-overloader 语义基线；这些仍需人工 review 前单独处理。
- class-interface vref 的 constrained target 现已保留 explicit associated-type bindings 并通过 runtime surface 校验；reflection/vref `303 passed`，const evaluator 契约测试 `112 passed`。语法语义未改变，剩余 scope-semantics dict-view 边界另行处理。
- 未完成项明确保留：`lower.py` composition-root 的重复 Protocol 签名与 property facade、TypeInferrer/MirLowerer/LLVMCodeGen 的完整 session/collaborator 解耦、特殊长函数、最终全量编译器及 LLJIT/native ABI 门禁。
- 本轮继续收敛共享 host 参数与 callable-storage 类型边界；MIR 静态快照 `141 -> 118 errors`，行为回归保持 `425 passed / 35 subtests`。剩余静态契约已记录为 deferred，不视为语法实现或 ABI 已完成。
- composition-root state/property closure 后，MIR 静态快照进一步为 `62 errors`，均集中于 `lower.py`；zero-cost region state 已纳入函数 context，行为回归保持 `425 passed / 35 subtests`。

Cy 的语法表面已经相当完整：基础类型、容器、引用、类、泛型、闭包、模式匹配、异常和模块都能进入完整编译流水线，其中大量主路径已有集成测试。当前实现不能简单归类为“尚未实现”，更准确的结论是：

本轮重构进一步确认：TypeFlow fixture 与 Cy bridge 的职责分片已移除对 facade 的反向实现依赖，保留窄小公开 contract；这是结构收敛，不改变语法支持范围或生成代码边界。

2026-09-29 的后续批次又完成了 tools/cyc 规范余项清零，并将 TypeFlow sequence builtin 总分派按九个语法职责 helper
拆分；TypeFlow 组合回归保持 `2335 passed / 383 subtests`。这些变化只改善模块边界和静态可读性，不扩大语法支持范围，
也不计入生成代码或 `lljit/` 子模块。

同日又将 StopIteration prefix 的总控按调用、构造、条件/运算、索引和子表达式职责拆开；递归仍通过显式 `TypeEnv`
传递，未引入隐藏状态或改变语义传播。

随后将 builtin static fact 总控按 list/list-prefix/set/dict/clear 事实更新拆开；静态容器 metadata 与 fallback cleanup
仍由原有 TypeEnv/AbstractValue 路径传播。

本次门禁基础设施批次又统一了手写 Python 的源码发现和生成文件排除边界：当前清单覆盖 `cyc/`、`typeflow/`、`tools/`，生成源不计入人工债务。编译器依赖专项统计为 516 个手写模块、1,945 条边；历史全仓规范 strict 扫描曾发现 862 个手写模块中的 5,595 条债务，因此专项 gate 的历史全绿不能解读为全仓规范已完成。此前暂缓的 `typeflow/` 与 `tools/` 已恢复处理，当前快照为 864 模块、2,212 findings。

本轮结束前补充了 feature ownership 静态门禁：manifest、审计脚本和测试均已建立并通过窄验证。初始粗分类曾
报告 120 条具体 feature 交叉依赖与 1 条 host 继承具体 mixin；随后已按中性 model、contract 和
composition-root 边界校准，历史结果保留用于说明门禁收敛过程。

随后校准 manifest 的中性 model、contract 和 composition-root 边界，并将 IR factory provider 访问从具体 host
继承改为显式组合 helper；当前核心 ownership audit 已为 0 findings，三大 composition root BasedPyright 为
0 errors / 0 warnings。该门禁绿灯证明 import/host 边界已可机器验证，不等价于三个根类的完整 session 迁移或
`cyc` 全量 BasedPyright 完成。

TypeFlow report universe 已修正为只沿入口 HIR 的已解析 import 闭包收集模块，不再从混合编译缓存吸收不可达 HIR；该修复不改变语言语义或生成代码边界。

MIR imported-dependency externalization 也已进入 `MirLowerer` 的显式构造配置；编译器主线不再从外部写入该私有状态。相关手工 mixin fixture 已补齐最小组合状态，完整 `test_mir_eh.py` 当前 143 项通过。

`LLVMCodeGen` 的 HIR class/protocol 声明输入也已迁入独立的 `CodegenDeclarationContext`，compiler 通过构造参数注入，旧 setter 仅保留兼容测试和外部调用方。IR factory、type mapper、EH、container 与 call ABI 的完整 session/emitter 拆分仍是 PRE-004 后续工作。

随后完成的 TypeFlow facade owner migration 又关闭了 CFG、domain、reporting、incremental、Cy HIR
adapter 和 engine aggregate 的反向转口；`_engine_model` 现在只承载结果/状态 contract，常量由
`engine_constants.py` 持有。该变化仍不涉及 ANTLR 或任何生成代码。按当前执行范围，TypeFlow
后续高阶 summary、借用/生命周期关系和 composition-root 收敛暂缓，不作为本轮核心编译器完成条件。

- 基础表达式、控制流、数值/布尔/字符串、元组、直接联合、入口语义等主路径已经稳定实现。
- 引用、容器、类生命周期、反射、异常、接口和模块具备可工作的纵向切片；其中异常 lowering 已在本轮重构后从旧 fragment/facade SCC 收敛为公开职责模块。
- 泛型/约束特化、闭包特化和部分 ABI 适配仍有需要持续收敛的阶段契约，但本轮已清理大量跨阶段动态 metadata 与 MIR/codegen 反向依赖。
- `.codex/design/grammar.md` 同时混合了目标设计、当前行为和迁移历史。异常一节尤其已经过时：代码已采用 zero-cost EH，旧的显式异常状态协议与 `_exception_lowering_*` 编号 fragment 均已清除。
- 真正未完成的主要边界不是 ANTLR 语法，而是跨对象接口/类型对象 ABI、完整包命名空间、TypeFlow 高阶关系和若干组合形状。

### 1.1 状态口径

| 状态 | 含义 |
|---|---|
| 完整 | 解析、语义、后端/运行时主路径均存在，并有正反测试；未发现与设计相冲突的已知缺口。 |
| 基本完整 | 文档中的核心行为已实现并测试，但存在明确、受控且会快速失败的范围限制。 |
| 部分实现 | 只实现了第一阶段、闭世界子集，或重要组合/ABI/生命周期语义仍缺失。 |
| 未实现 | 设计语义没有可用的纵向实现。 |

“实现性质”另行区分：

- **结构化**：语义在 HIR 阶段解析，并通过明确元数据传递到 MIR/codegen。
- **特化实现**：针对类型或形状分别 lowering；属于可维护的工程策略，但扩展成本较高。
- **ad-hoc/迁移态**：依赖动态属性、深拷贝模板、字符串/形状探测或跨阶段补猜语义。

## 2. 逐节实现矩阵

### 2.1 类型系统（设计文档第 1 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 1.1 基础类型 | 完整 | 结构化 | `int*`、`uint*`、浮点、`bool`、`str`、`bytes`、`None` 等具备 HIR 类型、操作注册与后端 lowering。 |
| 1.2 容器类型 | 基本完整 | 特化实现 | `list`、`ilist`、`dict`、`set`、`tuple`、`array`、`slice` 均有实现；容器 ABI/生命周期主要按具体类型分别实现，`ilist` 不是完全独立的底层容器。 |
| 1.3 引用类型 | 基本完整 | 结构化为主 | `ref`、`cref`、`uref`、`vref` 及转换、赋值、生命周期测试覆盖广；`vref` 与跨对象未知布局仍受 ABI 限制。 |
| 1.4 复合类型 | 部分实现 | 混合 | `const`、数组、直接联合、variant、函数类型均存在；按值 class callable、类型对象和跨对象布局没有完全闭合。 |
| 1.5 类型即约束 | 基本完整 | 结构化+特化 | 泛型、duck/class/union 参数和单态化可用，特化身份已迁为显式 HIR metadata；TypeFlow 高阶关系仍在未实现清单。 |
| 1.6 联合与存储 | 基本完整 | 结构化+特化 | 直接联合、variant/tagged storage、赋值与分支收窄有测试；callable-union 和若干 ABI 路径仍为专项实现。 |
| 1.7 `None` | 完整 | 结构化 | 字面量、类型、联合和分支收窄均进入正式语义链路。 |
| 1.8 反射 | 部分实现 | 闭世界特化 | 反射集成测试覆盖广；运行时类型对象与动态构造依赖已知类型枚举，跨对象未知具体布局结果尚未实现。 |
| 1.9 引用转换与生命周期 | 基本完整 | 结构化+特化 | 转换、临时值所有权、容器元素引用和 heap lifecycle 有系统测试；借用安全仍按设计由程序员承担，部分临时值处理散布在专项 lowering 中。 |

#### 关键证据

- HIR 类型节点集中在 `cyc/hir/type_nodes.py`，覆盖 primitive、引用、函数、容器、variant/union、约束协议和类型对象。
- `HirArrayType.size` 仍以 `Any` 表示，说明数组长度常量尚未形成严格的类型阶段契约。
- `cyc/hir/function_specialization.py` 已承载 varargs、kwargs、duck、class-constraint、union 等函数特化 metadata；旧的函数特化动态 marker 已迁为显式模型。
- `.codex/plans/unimplemented-requirements.md` 明确记录：跨对象 interface/type-object ABI 和 TypeFlow 高阶/生命周期关系仍是部分实现。

### 2.2 内置数据类型（设计文档第 2 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 2.1 数值类型 | 完整 | 结构化 | 字面量、算术、比较、转换、溢出相关 lowering 和基础类型操作注册完整。 |
| 2.2 布尔类型 | 完整 | 结构化 | 条件语义、逻辑运算和短路控制流均为正式 lowering。 |
| 2.3 字符串 | 基本完整 | 特化实现 | UTF-8 字符串、常用操作和运行时支持可用；Unicode 表已生成，grapheme 相关能力仍是第一阶段而非完整文本引擎。 |
| 2.4 列表/不可变列表 | 基本完整 | 特化实现 | 构造、索引、切片、迭代、赋值和生命周期路径成熟；底层 raw-buffer cleanup 较多，`ilist` 的独立不可变存储语义有限。 |
| 2.5 元组 | 完整 | 结构化+特化 | 构造、解包、索引、比较、返回和生命周期有大量集成测试。 |
| 2.6 字典 | 基本完整 | 特化实现 | 构造、读写、成员关系和生命周期可用；哈希/键 ABI 依赖运行时专项实现。 |
| 2.7 集合 | 基本完整 | 特化实现 | 常规构造、成员与集合操作存在；同样依赖专用运行时布局。 |
| 2.8 数组 | 基本完整 | 特化实现 | 固定长度类型、索引、赋值与生命周期存在；`builder_expressions.py` 中构造器只接受零参数或单个 list literal，关键字参数会显式拒绝。 |
| 2.9 切片 | 部分实现 | 特化实现 | `a[start:stop:step]` 和显式 `slice(...)` 可用，list 与自定义 `__getitem__/__setitem__` 路径有实现；文档所写“独立的 `a:b` 表达式”不是当前 ANTLR 表达式语法，通用容器切片也未统一。 |

#### 文档偏差

`Cy.g4` 只在下标语法中接受冒号切片；`slice(...)` 是普通构造表达式。因而设计文档第 2.9 节应改写为“下标中的切片语法产生 `slice` 值”，不应暗示 `1:5` 可以作为独立表达式。

### 2.3 变量与常量（设计文档第 3 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 3.1 变量、声明与常量 | 部分实现 | 结构化 | 作用域、声明、赋值、类型检查和 definite-assignment 主路径存在；常量求值仅覆盖字面量、名称、二元/一元表达式等纯子集，结果通过 `HirVarDecl.const_value/has_const_value` 显式缓存。完整编译期解释器尚不存在。 |

`cyc/hir/semantic_analysis/const_eval.py` 是保守的有限 evaluator，这与“常量表达式第一阶段”相符，但设计文档需要明确可求值表达式集合，避免把语法可写误解为均可编译期执行。

### 2.4 函数（设计文档第 4 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 4.1 函数语法、参数与泛型 | 基本完整 | 结构化+特化 | 普通参数、默认值、`*args`、`**kwargs`、重载和泛型调用均有主路径；泛型/varargs/constraint/union 实例身份已迁入显式 `FunctionSpecializationMetadata`，部分重载场景仍显式不支持运行时 `**dict`。 |
| 4.2 返回语义 | 基本完整 | 结构化 | 标量、聚合、引用、联合和异常 cleanup 的返回路径均有实现；复杂按值 ABI 仍受 class/type-object 边界限制。 |
| 4.3 闭包与 lambda | 基本完整 | 结构化+特化 | capture、lambda、运行时 callable 和调用 lowering 可用；clean callable ABI、capture metadata、vref clean 参数与 class callable 字段已迁为显式 MIR/codegen metadata，复杂跨对象 ABI 仍需持续回归覆盖。 |

#### ad-hoc 判定依据

此前这部分被判为 ad-hoc，不是因为“代码分散”，而是因为同一个语义事实没有稳定的数据模型。2026-08-12 重构后主要动态 marker 已迁为显式模型：

1. 函数特化归入 `cyc/hir/function_specialization.py`。
2. callable capture、vref clean 参数与 class callable 字段归入 MIR/codegen 明确 ABI metadata。
3. iterator、dict-view、loop/membership dispatch 等原动态字段已归入 HIR 显式 metadata。
4. 当前仍应继续用 coding/dependency gate 防止重新引入未声明节点属性。

后续建议不是再建立这些模型，而是扩大审计规则覆盖面，确保新语义事实必须先进入显式节点字段或阶段 metadata，再由 MIR/codegen 消费。

### 2.5 类与面向对象（设计文档第 5 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 5.1 类与 RAII | 基本完整 | 结构化+特化 | 构造、字段、方法、复制/销毁、返回和异常 cleanup 已形成纵向链路；布局为扁平化实现，少数路径仍有 raw-copy fallback，抛异常析构等复杂组合受限。 |
| 5.2 复制与引用 | 基本完整 | 结构化 | 值复制、引用赋值、容器/字段生命周期有广泛测试；按值 class ABI 仍需关注复制/销毁与跨对象一致性。 |
| 5.3 运算符重载 | 基本完整 | 结构化 | 支持的运算符集合、候选解析和 resolved metadata 路径存在；未支持目标会在语义或 lowering 阶段快速失败。 |
| 5.4 继承 | 部分实现 | 受控特化 | 单继承和受限多继承可用；`class_layout.py` 明确拒绝重复基类、菱形继承和字段冲突，不是任意 C++ 式多继承。 |
| 5.5 约束、接口与 `vref` | 部分实现 | 第一阶段/特化 | constraint、结构化匹配、witness 和 `vref` 调用已有大量测试；静态方法/构造 witness、未知 concrete layout 与跨对象接口 ABI 未完全闭合。 |
| 5.6 一等类型 | 部分实现 | 闭世界特化 | 类型别名、类型对象、反射和部分动态构造可用；动态结果仍依赖编译期已知类型集合，跨产物类型身份和布局尚未完成。 |

#### 多继承防御规则

设计文档强调的“拒绝歧义”已经落实：布局线性化阶段会拒绝重复/菱形结构和字段冲突。因此这里的“部分实现”不是静默错误，而是实现范围比文档可能暗示的通用多继承更窄。

### 2.6 控制流（设计文档第 6 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 6.1 条件语句 | 完整 | 结构化 | `if/elif/else`、布尔转换、短路和分支类型收窄进入 CFG/MIR 正式路径。 |
| 6.2 循环 | 基本完整 | 结构化+特化 | `while`、`for`、`break`、`continue`、`else`、序列迭代和 iterator protocol 可用；内置容器迭代器按类型分别实现，未知协议会显式失败。 |
| 6.5 模式匹配 | 基本完整 | 结构化+形状分派 | 常量、捕获、序列/类等模式与 guard 有实现和测试；未发现完整 exhaustiveness 分析要求，若文档将其视为保证则尚未实现。 |

设计文档编号从 6.2 跳到 6.5，建议修正编号或补充缺失章节，避免把目录空洞误解为尚未实现的语法项。

### 2.7 异常（设计文档第 7 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 7.1 异常语法与执行模型 | 基本完整 | zero-cost EH + 公开职责模块 | `raise`、`try/except/else/finally` 主路径走 LLVM zero-cost EH；旧显式状态协议和 `_exception_lowering_*` 编号 fragment 已清除，MIR exception lowering 已拆为公开职责模块、显式 host/state 与 source-reader 覆盖。仍建议继续用组合矩阵扩展覆盖，而不是把当前测试视为语法穷举证明。 |
| 7.2 异常层次 | 基本完整 | 结构化 | 内建层次、用户异常继承、匹配和传播有实现与大量集成测试。 |
| 7.3 `StopIteration` | 基本完整 | 结构化+特化 | `for` 与 iterator protocol 的终止路径已接入；内置序列和用户迭代器仍分别 lowering。 |

#### 严重文档过时

设计文档第 7 章仍描述 legacy explicit-state 异常协议及其 marker。当前实现和审计证据与之相反：

- `tools/audit_exception_abi_residuals.py` 报告 exception ABI residual 为 0。
- 82 个 Cy 源文件中显式异常状态函数、marker 与 legacy callable target 均为 0。
- MIR exception lowering 已迁到 `cyc/mir/exception_*` 公开职责模块、`exception_lowering_state.py`、`exception_finally_*`、`exception_try_*`、`exception_raise_*`、`exception_payload_*` 和 `exception_record_*` 等显式边界；旧 `_exception_lowering_*.py` reader/glob 已移除。

因此该段不能继续作为“当前语法语义”保留。应改为 zero-cost EH 契约，并单列仍需持续证明的 `try/except/else/finally` 组合测试矩阵。

### 2.8 模块系统（设计文档第 8 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 8.1 导入 | 部分实现 | 第一阶段 | 文件模块、名称绑定和常用导入写法可用；完整 package namespace、相对导入与模块产物身份拆分仍在未实现清单。 |
| 8.2 导出 | 基本完整 | 约定式 | 下划线私有规则和导出过滤存在；当前策略较直接，主要依赖源名称前缀，尚非完整显式导出系统。 |
| 8.3 模块文件结构 | 部分实现 | 第一阶段 | dotted lookup 和模块加载主路径存在；package、namespace、artifact/cache identity 尚未完全分离。 |
| 8.4 程序入口 | 基本完整 | 结构化 | 顶层执行、`__name__` 与入口合成已有 scope/entry 测试；未发现阻断设计示例的缺口。 |

`.codex/plans/unimplemented-requirements.md` 的 UR-003 是这里的权威未完成项；语法文档应链接该边界，而不是只描述目标行为。

### 2.9 完整示例（设计文档第 9 章）

| 项目 | 状态 | 结论 |
|---|---|---|
| 文档内完整示例 | 基本完整 | 将原样代码提取为临时 `.cy` 文件后可以编译到 LLVM IR。该示例没有作为稳定 fixture 纳入测试，本次运行探针也未形成可重复的程序输出断言，因此不能单凭“可编译”证明所有运行时行为。 |

仓库中的 `examples/hello.cy` 已通过 `./cy run` 实际执行并输出 `Hello, Cy!`。建议把第 9 章示例迁移为 integration fixture，并同时断言 stdout、退出码和异常 cleanup。

### 2.10 开放问题（设计文档第 10 章）

| 开放项 | 当前状态 | 结论 |
|---|---|---|
| 并发/异步 | 未实现 | 未发现与设计目标相当的语言级并发/async 纵向实现。 |
| 接口与 ABI 扩展 | 部分实现 | `vref`/witness 已有第一阶段；跨对象未知 concrete layout、类型对象身份和按值结果仍未闭合。 |
| 泛型与类型流深化 | 部分实现 | 单态化可用，但 TypeFlow 高阶、parity 和生命周期关系仍未完成，当前特化 metadata 也需要结构化。 |

## 3. 设计防御规则审计

| 规则 | 判定 | 说明 |
|---|---|---|
| 多继承歧义必须拒绝 | 已落实 | 布局阶段显式拒绝重复基类、菱形结构和字段冲突。 |
| 逃逸引用捕获的安全由用户承担 | 已落实 | 编译器不声称提供完整 borrow checker；引用/临时值生命周期仍有 cleanup 保护。 |
| 分支不会自动合成为 variant | 已落实 | union/variant 转换是显式类型语义，分支合流不静默创造 tagged storage。 |
| 前端解析成功不等于后端支持 | 仍需文档化 | 数组构造、复杂异常组合、接口调度等路径仍需通过组合矩阵持续证明；不支持路径应保持明确语义拒绝。 |

## 4. 横向架构发现

### 4.1 已经收敛的边界

- 编译主线基本遵守“ANTLR CST → HIR → 语义分析 → MIR → LLVM IR → LLJIT”。
- overload、名称绑定和主要类型推导在 HIR 语义阶段完成，MIR 大多消费 resolved metadata。
- 异常 ABI 已从 legacy explicit-state 迁移到 zero-cost EH，残留审计为零。
- 2026-08-12 重构后，compiler dependency audit 报告 import SCC 为 0；原 HIR/MIR/codegen facade-fragment SCC 与 exception 旧 fragment SCC 已清除。
- HIR、MIR 与 codegen 的大型 facade 已按真实职责闭包拆为公开实现模块；组合根只负责确定顺序，运行时空 host 与同名 `.pyi` 分离运行时 MRO 和静态 capability 契约。
- 跨阶段语义事实已优先落入 HIR/MIR 显式字段、slots metadata、TypedDict 或阶段中性 contract；source reader 采用 fail-closed 的显式实现清单或公开 family glob，并排除 contract、host 与 `.pyi`。
- MIR 已停止写回输入 HIR 的 `resolved_type/resolved_def`；catch binding 的 lowering 类型由 MIR state 持有，剩余字段赋值仅用于 MIR 内部新建临时 HIR 节点，并由结构门禁精确登记。
- 旧的字符串化 ABI/语义探测、静默 capability fallback 等已被 ad-hoc baseline 标记为清除。
- 大量 unsupported 路径采取显式快速失败，而不是静默生成错误代码。

### 4.2 尚未收敛的边界

1. **常量值边界已经显式化。** 常量缓存已进入 `HirVarDecl.const_value/has_const_value`，常量求值不再动态注入私有属性；剩余限制是 evaluator 支持的表达式集合仍较保守。
2. **异常 zero-cost EH 已模块化，但仍需要组合矩阵持续覆盖。** 当前主路径和回归测试通过；下一步应扩展 `try/except/else/finally`、payload ownership、cleanup override 与 rethrow 的组合 fixture。
3. **容器实现高度专项化。** 这不是临时 fallback，但会造成复制/销毁/异常 cleanup 逻辑分散；任何 ABI 修改必须成组验证。
4. **模块与跨对象 ABI 仍是第一阶段。** package namespace、artifact identity、interface/type-object 跨对象布局是明确缺口。
5. **TypeFlow 仍处于高阶关系收敛期。** 本轮已将 domain 分片的自类型依赖和返回点/逃逸点合并迁入显式职责模块，但编号分片、facade 转口和高阶 summary 关系仍未全部收敛。
6. **语法文档缺少“实现范围”标签。** 目标设计、已实现子集和迁移历史混写，使读者无法仅凭文档判断可用性。
7. **编译缓存与 TypeFlow 分析范围已完成一次边界收口。** `compile_file()` 不再以共享 cache 推断 report universe；完整 compilation context/cache 建模仍待后续结构批次。

### 4.3 ad-hoc 审计工具的盲区

`tools/audit_cyc_adhoc_contracts.py --json` 本次通过，只有 6 个允许的 findings、0 violations：

- raw ABI symbol namespace boundary：2
- `repr(type)` 诊断/键用途：3
- reserved source-name policy：1

但该工具不能替代 compiler dependency gate 与 Python coding-standard gate。后续应继续保持规则：禁止对 HIR/MIR 节点写入数据类未声明的语义属性；确需例外时必须进入显式 allowlist 并附带清理计划。

## 5. 验证记录

### 5.1 已执行

| 检查 | 结果 |
|---|---|
| `conda run -n cylang python tools/audit_cyc_adhoc_contracts.py --json` | 通过；0 violations，6 个已登记 findings。 |
| `conda run -n cylang python tools/audit_exception_abi_residuals.py --enforce-source-budget --summary-only --keep-going --cy-glob 'examples/**/*.cy' --cy-glob 'web/examples/**/*.cy' --cy-glob 'builtins/*.cy'` | 通过；exception ABI residual、marker、显式状态函数、legacy callable target 均为 0。 |
| `conda run -n cylang python -m pytest -q tests/integration` | 通过；1,737 个测试。 |
| `conda run -n cylang python -m pytest -q tests/unit` | 最终收口前完整执行 4,515 个测试；首轮有 24 failures / 4 errors，均集中于公开模块迁名后的 source-reader 证据与 typed fixture 漂移。修复后按约定批次策略定向复跑失败 family，没有再次消耗约 17 分钟重复全套。 |
| 第 9 章完整示例提取后调用 `compile_file` | 成功生成 LLVM IR。 |
| `conda run --no-capture-output -n cylang ./cy run examples/hello.cy` | 通过；输出 `Hello, Cy!`。 |
| `conda run --no-capture-output -n cylang python -m compileall -q cyc typeflow tools` | 通过；2026-08-12 重构后复核。 |
| `conda run -n cylang python tools/audit_compiler_dependencies.py --json` | 通过；516 个手写 modules / 1,945 edges / SCC 0 / forbidden stage edges 0；生成源由统一 manifest 排除。 |
| `conda run -n cylang python tools/audit_feature_dependencies.py --json` | 通过；MIR/codegen 对 `cyc.hir.semantic_analysis.*` 的生产 import 为 0。 |
| `conda run -n cylang python tools/audit_python_coding_standard.py --scope compiler --strict` | 通过；516 个手写 HIR/MIR/codegen 模块、0 findings。该专项结果不代表全仓 scope 合规。 |
| `conda run -n cylang python tools/audit_python_coding_standard.py --scope all --strict --json` | 按预期失败并暴露真实库存；当前 864 个手写模块、2,212 条 findings。当前未建立全仓 debt baseline；剩余债务集中于 Docstring、动态边界、私有导入、类型标注与 composition-root 解耦。 |
| PRE-003 审计基础设施相关单元测试 | 通过；`test_python_source_inventory`、coding/dependency/feature/adhoc audit 共 30 tests。 |
| `type_alias_inference` 职责闭包 | 通过；类型别名绑定收集、`ilist` 结构检查和解析已从 `TypeInferrer` 根类迁入独立模块；新模块 BasedPyright 0/0，`test_ref_types` 9/9，scope integration 239/239。 |
| TypeFlow report scope | 通过；入口 report universe 仅包含入口及递归可达 resolved imports，不包含共享 cache 中的不可达 HIR 或 LLVM 产物。 |
| MIR externalization configuration | 通过；`MirLowerer` 显式接收 imported-dependency 策略，compiler/provider 6 项、EH/capability 精准 11 项及完整 `test_mir_eh.py` 143 项通过。 |
| LLVM declaration context | 通过；`CodegenDeclarationContext` 显式承载 class/protocol 声明和名称索引，compiler/codegen 精准回归 220 tests、19 subtests，依赖 SCC 仍为 0。 |
| post-inference 常量求值 | 通过；`load_semantic_hir()` 保留唯一首轮 `ConstEvaluator`，单态化前不再重复遍历未变化 HIR；单态化后的名称绑定和类型推导仍保留，精准回归 1 项通过。 |
| MIR/LLVM 静态 host contract | 通过；exception/function lowering `.pyi` 已声明实际异常状态和可空函数上下文，LLVMCodeGen dispatcher 已改用显式 feature host view；相关 BasedPyright 0/0，MIR EH 与 codegen 结构门禁通过。 |
| `conda run --no-capture-output -n cylang python -m unittest -q tests.unit.test_callable_storage_abi tests.unit.test_codegen_eh tests.unit.test_native_ir_provider tests.unit.test_native_ir_provider_structure tests.unit.test_compiler_ir_backend_provider tests.unit.test_jit_backend tests.unit.test_lljit_loader tests.unit.test_build_backend` | 通过；1,171 个测试，覆盖 callable/EH/native provider/JIT/LLJIT loader/build backend。 |
| `conda run --no-capture-output -n cylang python -m unittest -q tests.integration.test_container_integration tests.integration.test_vref_integration tests.integration.test_lljit_backend_integration` | 通过；349 个测试。 |
| `PYTHONPATH=lljit/src conda run --no-capture-output -n cylang python -m unittest discover -s lljit/tests -q` | 通过；242 个 LLJIT 子模块测试。 |
| `tests.integration.test_exception_integration` | 通过；282 个测试，35 个 subtests；用于重构后 exception 主路径回归。 |
| `tests.unit.test_callable_storage_abi` | 通过；202 个测试，3 个 subtests；callable storage guard summary 同时为全 True。 |
| 公开 codegen family 结构测试与 typed constructor fixture | 通过；79 个结构/行为测试、154 个 subtests，另有 type-object owned-result 点名回归。 |
| `tests.unit.test_exception_abi_residual_audit` | 通过；47 个测试；exception ABI residual 为 0，payload escape guard 24 个职责证据全部命中。 |
| `tests.unit.test_compiler_feature_ownership` | 通过；2 个测试；ownership 审计当前为 0 findings，初始粗分类的 120/1 条结果已通过 manifest 边界校准消除误报。 |
| `tests.unit.test_ir_factory_structure` 与 `tests.unit.test_codegen_ir_factory` | 通过；14 个测试、50 个 subtests；锁定 provider/host 单向边界、runtime-empty host 和 builder provider 返回值兼容性。 |
| destructor/numeric source boundary 定向 gate | 通过；2 个此前失败的 source-reader 用例均已恢复。 |
| 常量/TypeFlow/callable/codegen EH 合并回归 | 通过；1,267 个测试、53 个 subtests。 |
| sequence/vref/exception 合并 integration | 通过；551 个测试、39 个 subtests。 |
| `tests/unit/test_cy_lljit_backend_audit.py` | 通过；59 个测试。 |
| `PYTHONPATH=lljit/src ... unittest discover -s lljit/tests` | 通过；242 个测试。 |

2026-08-12 重构后补充了 dependency/coding gate、完整 integration、异常主路径、callable/EH/native/JIT、container/vref/LLJIT 和 LLJIT 子模块回归；这些是行为与阶段边界证据。2026-08-14 的 PRE-003 批次曾报告 5,605 条规范债务；2026-08-15 最新全仓 strict 快照为 862 个模块、5,595 条 findings，仍不能把专项绿灯表述为最终全仓收口。测试数量用于说明现有行为覆盖面，不等价于每个设计组合均已证明。

2026-08-15 核心 `cyc/` 收尾批次完成：`type_inference.py`、`lower.py`、`llvm_gen.py` BasedPyright 均为 0 errors / 0 warnings；`cyc` compileall、修改范围 Ruff、codegen host/feature 结构门禁均通过；组合结构测试为 60 passed / 128 subtests，异常 ABI 精准测试为 18 passed，container/EH/vref/callable integration 批次为 631 passed / 74 subtests。随后完成简单规范余项批次：compiler strict coding-standard 为 516 modules / 0 findings，`test_exception_abi_residual_audit` 为 47 passed，相关结构回归为 26 tests / 73 subtests。`typeflow/` 与 `tools/` 仍按用户确认暂缓，全仓 strict 历史规范债务不计入本轮完成条件。

补充实现审计：MIR list/enumerate list lowering 已按真实职责闭包拆分为状态、循环块编排和 callable metadata helper；list/enumerate 精准 integration 2 passed，未改变循环语法支持范围、payload/cleanup、MIR/LLVM ABI 或 LLJIT/native IR 边界。该项属于实现结构收敛，不代表 PRE-004 全部 composition root 或 PRE-013 全量门禁已完成。

2026-08-15 异常职责批次补充：`exception_try_shape_analysis.py` 已将 special-form 判定和 try callable context 初始化提取为独立 helper；body/catch 扫描仍留在主编排方法，作为下一批次的明确待办。当前模块 compileall、Ruff、BasedPyright（0 errors / 0 warnings）、`test_mir_eh.py`（143 passed）和异常 integration（282 passed、35 subtests）均通过，未改变 zero-cost EH、payload ownership、cleanup 或 MIR/LLVM ABI 边界。

2026-08-15 收尾回归补充：全仓 `compileall -q cyc typeflow tools`、dependency/feature/ownership gate 均通过；
本批次 callable/EH/native/provider 回归为 1,069 passed / 53 subtests，exception integration 为 282 passed /
35 subtests，container/vref integration 为 334 passed / 4 subtests。全量 `cyc` BasedPyright 仍为 5,683
errors / 16,762 warnings，未用 suppression 掩盖，继续作为后续类型债务批次。

2026-09-27 tools/typeflow 恢复批次补充：producer/support IR scanner 已完成 AST 坐标显式化，exception ABI summary 同步完成公共摘要函数文档和格式收口；producer factory inventory 随后排除 `@staticmethod` 内部转换 helper，恢复边界映射一致性；callable storage gate probe 补齐嵌套 codegen hook 的签名与文档；tooling-only LLVM IR helper 补齐 llvmlite 类型边界；primitive lowering gate 补齐 fixture 与 summary 文档；coding-standard AST visitor 补齐访问器职责文档；Cy HIR adapter 的 return-param、effect write/delete、call/function/type-object/ref 元数据读取均收敛至单一动态边界 helper；TypeFlow exception control fragment 改为直接消费公开 CFG Edge contract。目标 compileall、Ruff、producer/support scanner 精准 10 项、exception residual 精准 47 项、显式依赖/ABI gate 精准 2 项、primitive gate 精准 4 项、coding-standard audit 精准 11 项、HIR adapter 167 项、TypeFlow 2,129 项和完整 LLJIT backend audit（60 passed、2 subtests）均通过。全仓手写 coding-standard 快照为 864 模块、4,788 findings，生成代码与 `lljit/` 子模块仍排除。
2026-09-27 deferred 收口补充：TypeFlow 20 个高密度编号分片完成 100 字符行宽格式化；5 个 fixture 分片按真实职责重命名为 `fixture_state`、`fixture_nodes`、`fixture_effects`、`fixture_writes`、`fixture_runner`，跨分片改用公开别名 contract，旧编号生产引用为 0。compileall、Ruff 和 TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、4,072 findings。剩余 engine 编号私有边界、Any/类型债务、tools 宽异常及最终全量 gate 仍未完成。
2026-09-27 tools deferred 收口补充：gate schema、callable/external lifecycle、LLJIT/typeflow report 的 13 个高密度模块完成 100 字符行宽格式化；compileall、Ruff、优化 gate 2 passed / 46 subtests 和完整 LLJIT backend audit 60 passed / 2 subtests 通过。全仓手写 coding-standard 快照更新为 864 模块、4,015 findings；tools 宽异常、动态边界、类型债务及最终全量 gate 仍未完成。
2026-09-28 TypeFlow control family 收口补充：7 个 `_engine_control_part_*` 分片已按 CFG、statement transfer、expected expression/index-call/method/predicate/pattern 职责重命名，`TypeFlowEngine` 改为公开职责类组合，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、3,895 findings。开放式 mixin self 的 BasedPyright 354 errors / 1,061 warnings、其余 engine 私有分片与最终全量 gate 仍未完成。
2026-09-28 TypeFlow core family 收口补充：2 个 core 编号分片已按 initialization 与 analysis orchestration 职责重命名，`TypeFlowEngine` 保持原 MRO 与公开入口。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、3,868 findings。engine 剩余私有 family、开放式 mixin self 类型债务和最终全量 gate 仍未完成。
2026-09-28 TypeFlow types family 收口补充：9 个 types 编号分片已按 symbol resolution、class/interface relations、interface validation、function keys/specialization、assignability、coercion、widening policy 职责重命名，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、3,754 findings。engine 剩余私有 family、开放式 mixin self 类型债务和最终全量 gate 仍未完成。
2026-09-28 TypeFlow bindings family 收口补充：13 个 bindings 编号分片已按 assignment、field/sequence/string/set mutation、reference/lvalue cleanup、literal/pattern、callable 和 invoke 职责重命名，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、3,649 findings。engine 剩余私有 family、开放式 mixin self 类型债务和最终全量 gate 仍未完成。
2026-09-28 TypeFlow summaries family 收口补充：10 个 summaries 编号分片已按 call/effect、argument completion、function candidate、summary solving、declared effects、materialization、writes 和 joins 职责重命名，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、3,549 findings。engine 剩余私有 family、开放式 mixin self 类型债务和最终全量 gate 仍未完成。
2026-09-28 TypeFlow expression family 收口补充：11 个 expression 编号分片已按 dispatch/inference、call argument projection、iterable/numeric/fixed builtins、expected types、generic expected binding、iterator/unpack、conditional/boolops 职责重命名，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、3,394 findings。engine 剩余私有 family、开放式 mixin self 类型债务和最终全量 gate 仍未完成。
2026-09-28 TypeFlow refinement family 收口补充：16 个 refinement 编号分片已按 method dispatch/surface、condition/access/membership、patterns、binding facts、operators/effects、static results、numeric comparisons、builtin kwargs 职责重命名，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、3,151 findings。engine 剩余私有 family、开放式 mixin self 类型债务和最终全量 gate 仍未完成。
2026-09-28 TypeFlow builtins family 收口补充：19 个 builtins 编号分片已按 kwargs、sequence/primitive/allocation、iterable/map/filter、container constructors、type-object、static facts、call/method effects 职责重命名，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、2,881 findings。engine 仅剩 stop-iteration/values family、开放式 mixin self 类型债务和最终全量 gate 仍未完成。
2026-09-28 TypeFlow values family 收口补充：15 个 values 编号分片已按 callable/index、dict/sequence/slice、reference/iterator、placement、variant/type reflection、pattern/field/method value 职责重命名，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、2,678 findings。engine 仅剩 stop-iteration/phase family、开放式 mixin self 类型债务和最终全量 gate 仍未完成。
2026-09-28 TypeFlow stop-iteration family 收口补充：12 个 stop-iteration 编号分片已按 carrier/call、lazy iterable consumption、bool reduction、static membership effects、callbacks、expression/callable detection 职责重命名，旧编号生产引用为 0。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、2,516 findings。engine 仅剩 phase/private host 边界、开放式 mixin self 类型债务和最终全量 gate 仍未完成。
2026-09-28 TypeFlow engine model contract 收口补充：`_engine_model.py` 已提升为公开 `engine_model.py`，89 个 TypeFlow 模块统一改用公开 model contract，`typeflow.engine` 的 cross-module-private findings 已清零。compileall、Ruff、TypeFlow 2,129 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、2,428 findings。phase/private host 边界、开放式 mixin self 类型债务和最终全量 gate 仍未完成。
2026-09-28 TypeFlow/tools 简单规范收口补充：`typeflow/` 与 `tools/` 共 272 个手写模块已执行 Ruff format，并自动修复 85 个可机械 lint 问题；方法依赖审计器已兼容职责重命名后的 `engine_*.py` 文件。相关单测 2,478 passed / 587 subtests；全仓手写 coding-standard 快照更新为 864 模块、2,212 findings。剩余 Docstring、动态边界、私有导入和 composition-root 解耦债务仍未完成。
2026-09-28 TypeFlow shared contract 收口补充：`engine_constants` 的 19 个跨模块 marker/primitive 集合已提升为显式公共导出；19 个跨 feature helper 已从 `_engine_helpers.py` 迁入 `engine_helpers.py` 并补齐中文 API Docstring，保留 summary/target 等模块内 helper 为私有。compileall、Ruff、TypeFlow 2,131 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、2,057 findings。剩余 phase/private host 边界、动态属性和 composition-root 解耦债务仍未完成。
2026-09-28 tools gate Docstring 收口补充：86 个工具模块已补齐模块职责 Docstring，重复的 gate `run`/`validate`/`main` 入口已补齐中文参数和返回契约。compileall、Ruff、规范审计相关单测 39 passed；全仓手写 coding-standard 快照更新为 864 模块、1,850 findings。工具私有模块导入、Any、动态访问和长行债务仍未完成。
2026-09-28 TypeFlow CFG/adapter contract 收口补充：3 个 CFG builder 与 10 个 Cy HIR adapter 编号分片已改为公开职责模块和 collaborator 名称，fragment `__all__` 已补齐；`CFGBuilder`/`CyHIRAdapter` MRO 与方法顺序保持不变。compileall、Ruff、TypeFlow/adapter/bridge 相关单测 2,343 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、1,772 findings。剩余 phase/private host、动态属性和工具私有导入债务仍未完成。
2026-09-28 TypeFlow bridge/domain/session contract 收口补充：Cy bridge、incremental session、domain fragments、builtin/summary phases 已改为公开职责模块和 collaborator 名称；shared summary identity、variant candidate、CFG exception route、incremental sentinels 与 adapter primitive helper 已提升为显式 contract，TypeFlow cross-module-private findings 清零。compileall、Ruff、TypeFlow/bridge/module 相关单测 2,171 passed / 383 subtests 通过；全仓手写 coding-standard 快照更新为 864 模块、1,701 findings。剩余动态属性、类型标注、tools 私有导入和 composition-root 解耦债务仍未完成。
2026-09-28 TypeFlow HIR metadata boundary 收口补充：新增 `adapters.metadata.optional_attribute` 作为唯一外部 HIR 动态字段读取边界，adapter/Cy bridge 的 48 次重复 `getattr` 已收敛，CFG edge 已改为明确字段访问；TypeFlow dynamic-getattr findings 清零。compileall、Ruff、TypeFlow/adapter/bridge/fixture 相关单测 2,351 passed / 587 subtests 通过；全仓手写 coding-standard 快照更新为 865 模块、1,625 findings。剩余 broad exception、dynamic setattr、tools 私有导入/Any/长行和 composition-root 解耦债务仍未完成。

2026-09-28 tools deferred 类型边界收口补充：tools 中 79 个 `typing.Any` 标注已统一收窄为 `object`，未改变 gate、exception ABI、LLJIT/native IR 或审计报告运行逻辑；compileall、tools Ruff 和规范/依赖/feature 相关 39 个单测通过。全仓手写 coding-standard 快照更新为 865 模块、1,546 findings。仍未完成的是 tools 的私有模块/符号导入、动态访问/外部私有写入、长行，以及 composition-root 解耦和最终全量门禁；该批次不将这些库存误报为已完成。

2026-09-28 tools compiler-gate 模块边界收口补充：compiler gate 顶层模块及 `schema`、`steps` 职责包已从 `_compiler_gate_*`
私有路径提升为 `compiler_gate_*` 公开路径，生产代码、测试和动态 loader 已统一；gate facade、summary schema、CLI、
exception ABI 和 LLJIT/native IR 行为保持不变。compileall、tools Ruff、模块导入探针和 gate 边界结构测试 3 passed /
57 subtests 通过；全仓手写 coding-standard 快照为 865 模块、1,511 findings。其他工具 family 私有模块/符号导入、
动态访问、外部私有写入、composition-root 解耦和最终全量门禁仍未完成。

2026-09-28 tools LLJIT audit 模块边界收口补充：`_cy_lljit_*` audit、migration、producer、status 模块已提升为
`cy_lljit_*` 公开路径，facade、CLI、测试和 status 导入统一；migration inventory、producer IR surface、capability
blocker 与 native/LLJIT 输出保持不变。compileall、模块导入探针以及 LLJIT audit/status 69 passed / 2 subtests 通过；
全仓手写 coding-standard 快照为 865 模块、1,481 findings。exception ABI、TypeFlow report/gate 和其他 tools family
私有模块/符号边界、动态访问、composition-root 解耦及最终全量门禁仍未完成。

2026-09-28 tools exception-ABI 模块边界收口补充：exception residual/Cy ABI audit、policy/model/scanning/summary
和 payload guard policy 已从 `_exception_*` 私有路径提升为公开职责模块，residual 分类、legacy boundary policy、
payload escape guard 与 zero-cost EH 判定保持不变。compileall、目标 Ruff、exception residual audit 47 passed 通过；
全仓手写 coding-standard 快照为 865 模块、1,461 findings。TypeFlow report/gate、其他 tools family 私有符号导入、
动态访问、composition-root 解耦和最终全量门禁仍未完成。

2026-09-28 tools TypeFlow gate/report 模块边界收口补充：TypeFlow gate model/runner 与 report analysis/CLI/core/
embedded/summary 已从 `_typeflow_*` 私有路径提升为 `typeflow_*` 公开职责模块，gate、semantic report facade 和测试
导入统一；HIR report metadata 与 sidecar 字段语义保持不变。compileall、目标 Ruff、TypeFlow adapter 167 passed；
全仓手写 coding-standard 快照为 865 模块、1,450 findings。剩余其他 tools 私有模块/符号导入、动态访问、外部私有
写入、composition-root 解耦和最终全量门禁仍未完成。

2026-09-28 tools adhoc/report contract 收口补充：唯一剩余 tools 私有模块 `cyc_adhoc_audit` 已提升为公开职责模块；
TypeFlow report 跨模块使用的 exception/function/summary helper 已改为公开 contract 并补齐 `__all__`，audit 输出、
report schema、HIR metadata 与 CLI 行为保持不变。compileall、目标 Ruff、TypeFlow gate + adhoc audit 25 passed；
全仓手写 coding-standard 快照为 865 模块、1,449 findings。剩余私有符号导入、动态访问、外部私有写入、
composition-root 解耦和最终全量门禁仍未完成。

2026-09-28 tools/compiler helper contract 收口补充：LLJIT scanner/status blocker、exception ABI Cy-file audit、compiler
gate evidence/schema helper 及 `cyc.compiler.run_post_inference_hir_passes` 已提升为公开 contract，并补齐新公开
函数 Docstring 与 `__all__`；tools 跨模块私有模块/符号导入清零。compileall、tools Ruff、compiler gate 3 passed /
57 subtests、exception/typeflow/adhoc 72 passed、LLJIT audit/status 69 passed / 2 subtests 通过；全仓手写
coding-standard 快照为 865 模块、1,401 findings。剩余 cyc 私有模块/符号导入、动态访问、外部私有写入、长行、
composition-root 解耦和最终全量门禁仍未完成。

2026-09-28 tools MIR exception/primitive boundary 收口补充：primitive gate 终结符读取改用显式
`MirInvokeTerminator` 判断；exception ABI summary/Cy-file audit 改为直接消费 `MirModule`/`MirFunction` 公共字段，
移除 12 条工具侧动态 `getattr`。compileall、目标 Ruff、exception ABI unit 65 passed；全仓手写 coding-standard 快照为
865 个模块、1,389 findings。callable-storage gate 的兼容性动态边界、AST 坐标读取、cyc 主线规范债务、composition-root
解耦和最终全量门禁仍未完成。

2026-09-28 grounding contract 收口补充：`GroundingSpace`、grounded enums/policy 和 registry 查询函数已补齐中文
contract，`GroundedFunction.__post_init__` 已补充返回标注；同时恢复公开化 compiler helper 遗漏的旧 integration
patch seam `_run_post_inference_hir_passes`，主编译路径继续经过兼容包装。compileall、目标 Ruff、optimization
grounding/inline 精准测试 23 passed / 3 subtests 通过；全仓手写 coding-standard 快照为 865 个模块、1,340 findings。
剩余动态边界、类型标注、cyc 私有导入和 composition-root 解耦仍未完成。

同批补充：CLI model、EH/cache/optimization 公共 API 文档与优化类型边界已收口；验证发现并恢复了
`cyc.main` facade 的两个旧 dependency-source 发现函数导入 seam，直接/传递 sidecar 行为保持不变。
optimization/dependency-source 精准测试 25 passed / 3 subtests；全仓手写 coding-standard 快照为 865 个模块、
1,326 findings。

2026-09-28 profiler contract 收口补充：真实/空 profiler、配置及 stage/event/snapshot/artifact/finish 入口已补齐中文
文档和类型标注，保持 profiling JSON schema、阶段错误记录与文件布局；profile JSON snapshot 精准测试 1 passed。
全仓手写 coding-standard 快照为 865 个模块、1,301 findings。snapshot helper 私有模块边界、`typing.Any` 与 broad
exception 仍未完成。

2026-09-28 support facade 收口补充：新增最小 `_SupportProfiler` protocol，linking/JIT/build artifact 入口已补齐中文
文档与参数标注并拆除 7 条超长行；support runtime policy/LLJIT 精准回归 39 passed / 43 subtests。全仓手写
coding-standard 快照为 865 个模块、1,276 findings。私有 artifact facade 导入、动态 runtime capability、宽异常和
后续 composition-root 解耦仍未完成。

2026-09-28 LLJIT adapter contract 收口补充：Cy-facing options/result/report、profiler seam 与 native module capability
已建立 Protocol；runtime source metadata/EH probe 已改用显式字段，同时保留缺失 capability 的 fail-closed 行为。
LLJIT capability/EH 精准回归 75 passed / 37 subtests；全仓手写 coding-standard 快照为 865 个模块、1,252 findings。
loader `hasattr` 兼容边界、宽异常、工具 ignore 和 composition-root 解耦仍未完成。

2026-09-28 LLJIT loader protocol 收口补充：native loader 与 IRBuilder probe protocol 已补齐中文方法契约，保持
workspace/site-package 选择、native C ABI 所有权解码和模块清理行为；`test_lljit_loader.py` 6 passed。全仓手写
coding-standard 快照为 865 个模块、1,248 findings，包版本/文件路径 capability 检测仍登记为兼容边界。

2026-09-28 syntax/highlight 收口补充：高亮错误/token/symbol 模型、ANTLR listener 回调和 CLI 入口已补齐中文文档，
拆分 15 条超长行，JSON 输出改为显式字段序列化；`test_highlight.py` 1 passed。全仓手写 coding-standard 快照为
865 个模块、1,200 findings。ANTLR 动态 visitor、`typing.Any` 与 CLI 宽异常仍未完成。

2026-09-28 lexer facade 收口补充：`LexerError`、`ParseError` 与 ANTLR `ErrorListener` 回调已补齐中文文档、参数/返回
标注，`parse()` 返回类型明确为 parser module context；保留非致命 diagnostics 忽略行为。compileall、目标 Ruff 与
lexer/parse smoke 通过；全仓手写 coding-standard 快照为 865 个模块、1,183 findings。

2026-09-28 compiler/runtime-policy contract 收口补充：`CompileError`、compiler profiler protocol、TypeFlow return
gate、native runtime policy report 与 profiler seam 已补齐显式文档和类型；support runtime/TypeFlow gate 精准回归
40 passed / 8 subtests。全仓手写 coding-standard 快照为 865 个模块、1,163 findings。

2026-09-28 CLI facade 收口补充：run/ir/build/main 入口已补齐中文文档与 profile 类型，命令/链接长行已拆分；旧
dependency-source helper 通过模块级兼容 alias 暴露，直接/传递 sidecar 行为保持不变。旧 seam/profile 精准测试
3 passed；全仓手写 coding-standard 快照为 865 个模块、1,144 findings。`cyc.main` 私有依赖导入仍未完全解耦。

2026-09-28 build/support/profile contract 收口补充：build backend、support artifact、profile snapshot 已按职责提升为
公开模块，旧私有路径仅作为兼容 shim；dependency HIR/cache/overload 查询也改用公开入口。该批不改变 HIR/MIR/LLVM
ABI、zero-cost EH、LLJIT/native artifact 或 profiling schema。build/backend/CLI 42 passed，profile/exception/dependency
精准测试 49 passed；全量规范快照为 873 个模块、1,053 findings，跨模块私有导入清零。剩余动态访问、宽异常、长行、
composition-root 解耦与最终全量门禁仍明确登记为未完成。

2026-09-28 `cyc.vref_abi` 规范收口补充：27 个公开 vref/type-object ABI 符号构造函数已补齐中文 contract 文档，
并拆分 4 条超长行；compileall、目标 Ruff、vref/codegen 单测 21 passed / 16 subtests 通过。全仓手写
coding-standard 快照为 865 个模块、1,357 findings。其余 `cyc` 公共 API 文档、类型标注、动态边界、composition-root
解耦和最终全量门禁仍未完成。

### 5.2 验证限制

- `cylang` Conda 环境当前已安装 `pytest`；本轮使用 pytest 执行完整 integration 和定向 unit。为遵守已确认的批次提速策略，修复 source-reader/fixture 漂移后没有再次重复完整 unit。
- Codex 外层单次命令窗口会在约 26 秒处截断长输出；长门禁因此采用职责批次测试、真实 summary API、失败用例和独立完整 integration/LLJIT 结果组合取证。
- 第 9 章示例只建立了编译证据，未建立稳定的 stdout/退出码回归证据。
- 本报告是静态设计—实现映射和现有测试审计，没有对每个语法组合做穷举生成测试。

## 6. 建议的后续顺序

1. 修订 `.codex/design/grammar.md` 第 7 章，删除 legacy explicit-state 当前态描述，改写为 zero-cost EH、公开职责模块和已支持组合矩阵。
2. 为第 9 章完整示例建立持久 integration fixture，断言编译、执行、输出和清理行为。
3. 在每个设计小节增加“当前实现范围/已知限制/对应测试”链接；目标设计和实现状态分栏维护。
4. 继续完成 UR-003、UR-004、UR-005，即模块产物拆分、跨对象 interface/type-object ABI 和 TypeFlow 高阶关系。
5. 持续扩大 coding/dependency gate 对新增阶段 metadata 的覆盖，防止回退到动态节点属性或 facade-fragment SCC。
6. 在上述边界稳定后，再统一容器/类值的 copy、destroy、assignment、return 和 exception-cleanup 复用，减少按类型重复 lowering。

## 7. 最终判定

当前 Cy 不是“只有语法壳、后端靠临时拼接”的状态。多数常用语言能力已经有真实的 HIR—MIR—LLVM/LLJIT 纵向实现和大规模测试。与此同时，也不能把 `.codex/design/grammar.md` 全文视作已经兑现的语言规范：

- **完整或基本完整**：基础类型、数值/布尔/字符串主路径、列表/元组/字典/集合主路径、直接联合、条件与循环、返回、基础类生命周期、运算符重载、入口语义、异常 zero-cost EH 主路径。
- **部分实现且需明确标注**：多继承、接口/`vref` 跨对象 ABI、一等类型跨产物身份、通用切片、模块/package、TypeFlow 高阶关系。
- **仍需持续审计的迁移风险**：容器/类值按类型重复 lowering、异常和 ABI 组合形状的测试矩阵覆盖；常量缓存已完成显式字段迁移。
- **未实现或尚未形成纵向能力**：语言级并发/异步、完整 package namespace、跨对象未知布局的 interface/type-object ABI、完整 TypeFlow 高阶与生命周期关系。

因此，下一阶段工作的重点不应继续扩张 ANTLR 表面，而应把已经能工作的特化路径收敛成显式阶段契约，并让设计文档准确地区分“目标语义”“当前支持子集”和“迁移历史”。

2026-09-28 重构收口记录：CLI 入口的 dependency-source、option、status 与共享模型已按职责单元拆为公开模块，
旧私有路径仅作为兼容转口保留；该结构变化不涉及语法树、HIR/MIR/LLVM ABI 或生成代码。compileall、目标 Ruff 及
相关 integration 3 passed。当前审计仍将剩余 composition-root mixin、长函数、动态兼容访问和最终全量门禁标为未完成，
因此本记录不把“公开模块边界”误报为整体解耦完成。

2026-09-28 callable-storage gate 复核：此前登记的 8 个失败项均定位为模块化源码聚合后的证据误报（Protocol stub、旧
函数名、单行匹配和错误 owner）；门禁读取逻辑已按真实实现边界修正，`callable_storage_abi_guard_summary()` 现为全绿。
该修正不改变生产 codegen/MIR/LLVM ABI、zero-cost EH、payload ownership 或 cleanup；剩余解耦、长函数和最终全量门禁仍保持未完成状态。

随后恢复处理此前暂缓的 `typeflow/` 与 `tools/`：对 259 个手写模块执行 Ruff 100 列机械格式化，并修复一个旧 CLI
兼容入口。TypeFlow/compiler-gate/exception-ABI/LLJIT 窄回归共 `2467 passed`；当前规范审计为 873 个模块、1,035
条 finding。剩余主要是工具 gate 私有状态写入、动态 AST/兼容访问、宽异常和难以机械拆分的长行，已列为人工 review
前专项清理项。

随后完成 capability/dynamic-boundary 专项：build/support/LLJIT capability、TypeFlow return-gate 写回和 AST 审计位置
读取改用显式 Protocol/字段分支，同时保留旧 LLJIT report 缺省字段和 loader fallback。相关窄回归 `142 passed`；
规范审计降至 873 个模块、1,004 条 finding，动态 setattr 已清零。profile snapshot、ANTLR/highlight、callable-storage
gate 的动态兼容访问以及外部私有状态写入仍作为专项库存保留。

同日又完成 MIR try-shape 的一个职责闭包：catch clause 的 binding、payload view 与 cleanup 判定已由独立 helper
消费 `TryCallableContext`，并在 `ExceptionFinallyHost` 中登记静态契约。MIR EH 与 exception integration 共 `425 passed`；
try body/nested-statement 扫描仍留在主编排方法，未将 PRE-010 整体标记为完成。

随后完成 TypeInferrer 的 session 初始化增量：可变推断状态重置与模块级 class/protocol/type-alias binding 收集已从
`infer()` 抽为显式 helper，保留原声明顺序和递归推断行为。对应语义单测/集成 `243 passed`；完整 semantic
session/collaborator 解耦仍未完成。

另完成手写 `CyLexerBase` 的规范增量：补齐公共 API 文档/返回标注，显式化 lexer 状态初始化并保留 token、缩进、括号
行为；未修改 `cyc/grammar/antlr/` 生成目录。highlight 单测通过，全量规范审计降至 873 个模块、976 条 finding。

随后将 LLJIT capability、profile snapshot 可选字段和 highlight parser context 的可选方法改为显式 try/Protocol
分支，动态 `hasattr` 已清零。JIT 与 profile/highlight 精准回归通过，全量审计降至 964 条；highlight 的 parser-stub
BasedPyright 属性错误仍作为专项类型债务登记。

随后完成 callable-storage probe boundary 收口：`LLVMCodeGen` 新增公开 `set_codegen_builder()`，gate 脚本不再直接
写入 `_builder`。目标 compileall、Ruff、BasedPyright 均通过，结构 gate `2 passed / 46 subtests`；全量规范审计降至
939 条，剩余私有状态注入（MirLowerer 执行状态、HIR class map、LLVM type probe）与宽异常/长行仍明确列为未完成项。

随后完成 callable-storage state injection boundary：通过 `MirLowerer.set_probe_function_state()`、`LLVMCodeGen.register_hir_classes()`
和 `set_llvm_type_probe()` 收敛 gate 的最小装配需求，`external-private-attribute-write` 已清零。结构 gate 与 callable-storage
ABI 回归通过，全量规范审计降至 927 条；动态兼容访问、宽异常、长行和最终全量验证仍未完成。

随后完成 callable-storage dynamic access 收口：gate 对已建模 MIR storage metadata 改用明确字段访问，legacy LLVM cleanup
改用显式 `AttributeError` capability 分支。相关结构与 ABI 回归通过，全量规范审计降至 909 条；剩余动态访问集中在
profile snapshot、ANTLR/highlight parser 兼容和少量 gate payload，仍未将 PRE-011 整体标记为完成。

随后完成 highlight parser capability boundary：对 ANTLR 节点的可选字段访问改用显式 `AttributeError` 分支，保留
缺字段 fallback。highlight 精准测试通过，全量规范审计降至 903 条，动态 getattr 降至 50；profile snapshot 与剩余
gate payload 动态边界仍列为未完成项。

随后完成 profile snapshot compatibility boundary：HIR/MIR 快照的可选字段读取集中到 `_optional_attribute()`，并清理
callable-storage gate 中最后的动态 MIR var 读取。相关结构与 ABI 回归通过，全量规范审计降至 832 条，动态 `getattr`
清零；剩余问题已收敛为长行、宽异常、工具 ignore、少量 `Any`、composition-root 解耦和最终门禁。

随后完成 core backend/CLI line contract：build backend helper、依赖 IR 正则、CLI usage 与 support artifact diagnostic
的超长行已拆分，相关 build/JIT 回归通过；全量规范审计降至 823 条。剩余长行集中在 tools/typeflow gate 脚本，未把
格式批次误报为整体规范完成。

随后完成 exception-ABI schema contract：缺失字段错误由 `_missing_field()` 统一构造，并拆分 schema 长字符串；exception
ABI 精准测试 `18 passed`，全量规范审计降至 800 条。剩余长行集中在其他 gate schema/steps，未改变 exception ABI 与
zero-cost EH 判定边界。

随后完成 destructor-policy schema contract：重复缺失字段错误由 `_missing_field()` 统一构造，zero-cost cleanup 与析构
传播 gate 过滤测试通过；全量规范审计降至 781 条，未改变异常 ABI、cleanup 或 active-unwind 判定。

随后完成 primitive-support schema contract：核心 object/array 缺失字段错误由统一 helper 构造，primitive grounding、
inline registry 与 numeric conversion gate 回归通过；全量规范审计降至 779 条。

随后完成 TypeInferrer module orchestration 增量：模块声明/协议检查和单态化追加由两个独立 helper 承担，`infer()`
仅保留稳定阶段顺序。相关语义测试 `63 passed / 35 subtests`，BasedPyright 0 errors；完整 semantic session/collaborator
迁移仍未完成。

随后完成 LLVMCodeGen module orchestration 增量：MIR metadata/声明准备和 module-level ABI index/manifest 发射分别
迁入独立 helper，`generate()` 保留声明、body、index 三阶段顺序。相关 LLVM type/codegen/interface ABI 测试
`41 passed / 12 subtests`，BasedPyright 0 errors；完整 codegen session/collaborator 迁移仍未完成。

随后完成 MirLowerer module preparation 增量：模块级 class/dependency/lifecycle/callable/vref 状态准备集中到
`_prepare_module_lowering()`，并登记到 `FunctionLoweringHost` 静态 contract。相关 MIR/exception/ref/typeflow bridge
回归 `66 passed`；完整 lowerer session/state owner 迁移仍未完成。

随后完成 MirLowerer declaration lowering 增量：顶层 function/class/protocol 与 namespace class lowering 集中到
`_lower_module_declarations()`，保留模板过滤、dependency externalization 和声明顺序；同一 MIR/exception/ref/typeflow
bridge 回归 `66 passed`，nested function/lifecycle/cleanup session 仍未完成。

随后完成 MirLowerer function-value/finalization 增量：nested function/value 补集去重与 lifecycle/ABI 表收尾由独立 helper
负责，保持 function-value 去重和 type-object 表顺序；MIR/exception/ref/typeflow bridge 仍 `66 passed`，cleanup/EH/
ownership session 单一 owner 迁移仍未完成。

随后完成 MIR try-body effect 增量：body effect 汇总、静态 thrown type 收集和 callable proof 推进集中到
`_try_body_thrown_names()`，并补齐 host 静态契约。MIR EH `143 passed`、exception integration `282 passed / 35 subtests`；
nested-statement shape 扫描仍保留在主方法，PRE-010 未整体完成。

随后完成 TypeFlow/tools 异常边界批次：module initialization 使用成功标志 + `finally` 回滚，TypeFlow bridge/report
worker 与 exception ABI audit CLI 使用显式异常集合，保留 strict/keep-going、fail-closed 和错误摘要行为。
TypeFlow `2168 passed / 383 subtests`、exception ABI residual `47 passed`；规范审计由 779 降至 771 条 finding。
剩余 LLJIT/provider 外部边界宽捕获、长行和 composition-root/session 解耦仍登记为未完成。

随后完成 profiler exception-state 批次：`CompilerProfiler.stage()` 使用 `finally + sys.exc_info()` 记录活动异常并自然
传播，不再捕获宽泛 `Exception`。exception/interface ABI `51 passed`，规范审计由 771 降至 770 条 finding；剩余
LLJIT/provider/CLI 外部边界宽捕获、长行和 composition-root/session 解耦仍未完成。

随后完成 LLJIT/provider exception boundary 批次：build/JIT/support/artifact/highlight 的外部错误改为显式异常集合，
`lljit_backend_error_types()` 在 loader 边界延迟解析 workspace LLJIT 错误基类，避免异常类型身份漂移。LLJIT backend
集成及 build/JIT 单测 `82 passed / 40 subtests`；规范审计 753 条，broad exception/broad tool ignore 均已清零，
剩余长行、`typing.Any` 和 composition-root/session 解耦仍登记为未完成。

随后完成 compiler-gate policy 长行批次：31 个超长策略字符串已改为等价相邻字面量分行，保持 blocker、track、
completion matrix、JSON 文案和 gate 判定。policy/completion 精准回归 `10 passed / 11 subtests`，规范审计由 753
降至 722 条 finding；当前只剩长行与 3 个 `typing.Any` 导入类别，PRE-011 的 broad exception、dynamic access、
F821/suppression 三项均以 0 finding 证据收口。

随后对此前暂缓的 `tools/` 与 `typeflow/` 进行 100 列机械格式批次，共调整 14 个
compiler-gate、audit 和 TypeFlow bridge 模块，不改变 schema、callable-storage ABI、native IR 或
TypeFlow 语义。目标 Ruff/compileall 通过，规范快照由 722 降至 714 条 finding；联合回归
通过 178 项与 745 个 subtest；状态 probe 修复后异常已清零，但 callable-storage 总结仍有 8 个既有 ABI 断言未满足，包括 MIR layout、legacy signature/layout、cleanup helper clean 约束、codegen variant metadata/owned cleanup 与 variant runtime lifecycle。这些已单独登记，不将格式批次误报为全量门禁通过。

另完成 `exception_try_except_unwind_analysis.py` 的 PRE-010 职责闭包拆分：原超长总控改为 try/catch body 扫描、单语句判定和调用 unwind 辅助，共享现有 `TryCallableContext`。Ruff、compileall、BasedPyright 0/0，MIR EH 与 exception integration 共 425 passed / 35 subtests；zero-cost EH、payload ownership 与 cleanup 语义保持不变。

随后将 catch-body fast-path 总控拆为 statement contract、loop callable metadata、if/match 分支合并和普通 statement 推进，使用 `TryCallableContext` 保持各路径证明隔离。Ruff、compileall、BasedPyright 0/0，MIR EH 与 exception integration 仍为 425 passed / 35 subtests。

随后按提速策略处理此前暂缓的 `tools/`、`typeflow/` 简单规范项：批量对 gate schema/steps、TypeFlow engine/bridge 及审计辅助模块做等价 100 列分行和局部状态别名收束，并修复 report CLI 对 `ModuleLoadError` 的显式加载失败归档。compileall、Ruff 和 TypeFlow 组合回归 `2335 passed / 383 subtests` 通过；全量手写规范快照为 `873 modules / 311 findings`，仍有 49 个长行类别和 3 个 `typing.Any` 导入。此处只记录增量收口，不把 tools/typeflow 简单格式化误报为 composition-root 解耦、特殊 ABI 或全量门禁完成。

随后完成 TypeFlow line-contract 批次：对剩余诊断、metadata、adapter 参数和 summary 拼接进行职责内分行，保留原错误文案、字段顺序、materialization site 与推断结果。compileall、Ruff 和 TypeFlow `2335 passed / 383 subtests` 通过；全量手写规范快照由 311 降至 `873 modules / 245 findings`，TypeFlow 长行已清零，剩余集中在 tools gate/workspace 长行和 3 个 `typing.Any` 导入。

随后完成此前暂缓的 `tools/` gate/workspace 简单规范批次：将长 Cy 源码 fixture 字面量、异常诊断和审计 CLI 表达式等价分行，保持 gate schema、fixture 值、MIR/LLVM ABI、native IR 与 zero-cost EH 边界。tools compileall、Ruff、diff whitespace 通过；callable-storage/destructor-policy/external-lifecycle 精准门禁 `18 passed / 683 subtests`。规范快照由 `873 modules / 245 findings` 降至 `873 modules / 56 findings`；剩余 53 个结构化 tools 长行与 3 个 `typing.Any` 已登记为低优先级，composition-root/session、大模块/特殊长函数及最终全量门禁仍未完成。

随后验证 feature ownership policy gate：HIR/MIR/codegen ownership manifest 对 composition root 反向导入、具体 feature 跨边界导入、host 继承具体 mixin 与未分类模块均报告 0 finding；ownership audit、feature ownership unit `2 passed`、目标 Ruff/compileall 全部通过。该静态门禁不等价于 TypeInferrer、MirLowerer、LLVMCodeGen 的完整 session/collaborator 解耦，PRE-004 仍保留。

随后完成 PRE-010 try-body nested scan 批次：将 `exception_try_shape_analysis.py` 总控中的 nested statement、cleanup effect、dynamic call 和 callable proof 扫描抽为独立 helper，使用 `TryCallableContext` 传递可变证明集合，并补齐 `ExceptionFinallyHost` 静态 contract。compileall、Ruff、BasedPyright 0/0、MIR EH `143 passed`、exception integration `282 passed / 35 subtests`；其余特殊长函数与 PRE-004/009、PRE-013 仍未完成。

随后完成 PRE-010 catch-body loop context 批次：将 catch callable context 构造和 loop 分支证明抽为独立 helper，主函数降至 94 行；保留 if/match 分支合并、普通 statement 顺序、payload/cleanup 与 zero-cost EH 语义。compileall、Ruff、BasedPyright 0/0，MIR EH + exception integration `425 passed / 35 subtests`；其余特殊长函数、PRE-004/009 与 PRE-013 仍未完成。

随后完成 PRE-010 catch loop target registration 批次：将 loop target registration 按 collection 与 iterator 两类无状态 helper 拆分，保持 callable/list/dict/tuple/array 证明更新顺序与 `TryCallableContext` 单一 owner。compileall、Ruff、BasedPyright 0/0，MIR EH + exception integration `425 passed / 35 subtests`；其余特殊长函数、PRE-004/009 与 PRE-013 仍未完成。

随后完成 PRE-010 list instruction dispatch 批次：将 `list_container_instruction_dispatch.py` 按八个 list opcode family 拆为独立 module-level emitter，facade 仅保留 membership、metadata projection 和 dispatch。compileall、Ruff、BasedPyright 0/0；list/container structure + integration `135 passed / 18 subtests`，callable-storage ABI `202 passed / 3 subtests`。concat/set-slice helper 仍偏长，其他 container destructor、PRE-004/009 与 PRE-013 仍未完成。

随后完成 PRE-010 container destructor projection 批次：将 `container_cleanup_container_destructors.py` 的 type/recursive callable ABI projection 与 wrapper emission 分离，入口降至 49 行；保持 list/dict/set destructor ABI identity、cache key、cleanup emission 与 runtime free。compileall、Ruff、BasedPyright 0/0；cleanup structure `8 passed / 18 subtests`，container integration + callable-storage ABI `329 passed / 3 subtests`；内部 projection/wrapper、PRE-004/009 与 PRE-013 仍未完成。

随后完成 PRE-010 TypeFlow named method dispatch 批次：将 `_infer_method_call_named` 的单 receiver 类型分派抽为
`_infer_named_method_for_type`，总入口仅保留 builtin/type-object 预检、结果合并和统一错误处理。compileall、Ruff、
TypeFlow `2335 passed / 383 subtests`；interface fallback、readonly mutation、generic specialization、summary
materialization 与错误语义保持不变。TypeFlow summary/builtin 其余大方法、PRE-004 composition-root/session 解耦和
PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow iterator constructor 批次：将 `_infer_call` 中 `iter`、`enumerate`、`zip` 的元素类型、
常量结果与 ownership fact 推导抽为 `_infer_iterator_constructor_call`，保留 strict zip 长度校验、iterator child facts
和 lazy effect 传播。compileall、Ruff、TypeFlow `2335 passed / 383 subtests`；summary/builtin 其余大方法、
PRE-004 composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow string scalar 批次：将 `_infer_str_method` 的 `__str__`、字节/码点/长度查询抽为
`_infer_str_scalar_method`，保留静态常量结果、索引检查和错误文案。compileall、Ruff、TypeFlow `2335 passed /
383 subtests`；string 其余方法、summary/builtin 大方法、PRE-004 composition-root/session 解耦和 PRE-013 最终全量
门禁仍未完成。

随后完成 PRE-010 TypeFlow string search 批次：将 `startswith`、`endswith`、`find`、`rfind`、`index`、`rindex` 与
`count` 的静态搜索推导抽为 `_infer_str_search_method`，保持 bounds 校验、静态缺失 substring 错误和返回类型。
compileall、Ruff、TypeFlow `2335 passed / 383 subtests`；string 替换/分割/join、summary/builtin 大方法、PRE-004
composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow string transform 批次：将 `replace`、大小写转换、对齐、`zfill` 与 `expandtabs` 抽为
`_infer_str_transform_method`，保持 fill/tabsize/count 校验、静态常量和错误文案。compileall、Ruff、TypeFlow
`2335 passed / 383 subtests`；string strip/split/join、summary 大方法、PRE-004 composition-root/session 解耦和
PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow string trim 批次：将 `strip`、`lstrip`、`rstrip`、`removeprefix` 与 `removesuffix` 抽为
`_infer_str_trim_method`，保持可选 chars、prefix/suffix 参数校验和静态常量结果。compileall、Ruff、TypeFlow
`2335 passed / 383 subtests`；string split/partition/join、summary 大方法、PRE-004 composition-root/session 解耦和
PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow string collection 批次：将 `split`/`rsplit`、`splitlines`、`partition`/`rpartition` 与 `join`
抽为 `_infer_str_collection_method`，并将 splitlines 静态元素构造抽为纯 helper。compileall、Ruff、TypeFlow
`2335 passed / 383 subtests`；保持 list/tuple storage、container site、separator 校验和 join 类型约束；summary/builtin
大方法、PRE-004 composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary direct fields 批次：将 summary effect 的直接字段必写/可能写 materialization 抽为
`_apply_summary_direct_field_writes`，保留 delete slot 过滤和同一 `TypeEnv` ownership。compileall、Ruff、TypeFlow
`2335 passed / 383 subtests`；summary index/container/delete 阶段、PRE-004 composition-root/session 解耦和 PRE-013
最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary index writes 批次：将 summary effect 的参数 index 必写/可能写抽为
`_apply_summary_index_writes`，保留 unknown index facts、existing fact join、delete precedence 和同一环境传播。
compileall、Ruff、TypeFlow `2335 passed / 383 subtests`；summary field-index/container/delete 阶段、PRE-004
composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary contained/return fields 批次：将 contained object 与 return object 字段写入抽为
`_apply_summary_contained_and_return_field_writes`，保持 contained object identity、return field materialization 与
maybe-field join。compileall、Ruff、TypeFlow `2335 passed / 383 subtests`；summary field-index/container/delete 阶段、
PRE-004 composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary field-index 批次：将参数字段路径 index 必写/可能写抽为
`_apply_summary_field_index_writes`，保留 field-delete precedence、unknown index facts 与 existing fact join。
compileall、Ruff、TypeFlow `2335 passed / 383 subtests`；summary index-field/container/delete 阶段、PRE-004
composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary index-field 批次：将 index 所指对象 field 必写/可能写抽为
`_apply_summary_index_field_writes`，保留 index-delete precedence、unknown index facts 与 field-path assignment。
compileall、Ruff、TypeFlow `2335 passed / 383 subtests`；coding-standard `873 modules / 0 findings`；summary
field-index-field/container/delete 阶段、PRE-004 composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary field-index-field 批次：将嵌套字段路径 index-field 必写/可能写抽为
`_apply_summary_field_index_field_writes`，保留 outer container lookup、delete precedence、unknown index facts 与
nested field assignment。compileall、Ruff、coding-standard `873 modules / 0 findings`、TypeFlow `2335 passed /
383 subtests`；summary container/delete 阶段、PRE-004 composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary delete 批次：将 summary 必删/可能删除 effects 抽为
`_apply_summary_delete_effects`，主入口只负责各 effect family 的顺序 orchestration。compileall、Ruff、
coding-standard `873 modules / 0 findings`、TypeFlow `2335 passed / 383 subtests`；summary container 周边门禁、
PRE-004 composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary metadata 批次：将函数 summary 的声明 metadata 初始化抽为
`_initialize_summary_metadata`，集中处理 declared/direct return parameter、field/index/deref 与 parameter-name
metadata；compileall、Ruff、coding-standard `873 modules / 0 findings`、TypeFlow `2335 passed / 383 subtests`；
summary iteration/convergence、PRE-004 composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary parameter environment 批次：将 summary 参数 annotation、placeholder IDs、const/ref
facts 与局部环境赋值抽为 `_prepare_summary_parameters`，保持参数 coercion、object/contained ownership 与 local
storage type。compileall、Ruff、coding-standard `873 modules / 0 findings`、TypeFlow `2335 passed / 383 subtests`；
summary iteration/convergence、PRE-004 composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary return normalization 批次：将每轮 CFG 返回值的 declared annotation fallback、
assignability 检查与 storage coercion 抽为 `_normalize_summary_return_value`，保持 bottom fallback、return annotation
和 storage type 语义。compileall、Ruff、coding-standard `873 modules / 0 findings`、TypeFlow `2335 passed /
383 subtests`；summary effect convergence、PRE-004 composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary iteration analysis 批次：将每轮 active-summary 标记、effect/return stack、参数
环境与 CFG 分析抽为 `_analyze_summary_iteration`，保持 recursion guard、stack cleanup、CFG result 与异常传播。
compileall、Ruff、coding-standard `873 modules / 0 findings`、TypeFlow `2335 passed / 383 subtests`；summary effect
convergence、PRE-004 composition-root/session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary convergence state 批次：以 `next_summary` candidate 和 `FunctionSummary` equality
统一 convergence 判断，并以 `_copy_summary_effect_state` 消除收敛/非收敛重复赋值；保持 summary key/status/iteration、
effect joins、delete sets 和 ownership facts。compileall、Ruff、coding-standard `873 modules / 0 findings`、TypeFlow
`2335 passed / 383 subtests`；summary effect extraction、PRE-004 composition-root/session 解耦和 PRE-013 最终全量门禁
仍未完成。

2026-10-06 PRE-002 MIR override contract micro-batch：为 dict-view iterator/value、array allocation、list index loop、loop
orchestration 和 exception host stub 补齐 `@override`，消除 10 条 implicit-override 静态警告。该批次仅强化语法单元间的
host Protocol 继承声明，compileall/Ruff 通过，目标 BasedPyright 保持 0 errors，MIR dependency/capability/cleanup/EH
精准回归 `30 passed / 44 subtests`；不改变 lowering CFG、cleanup、payload ownership、MIR/LLVM ABI 或 LLJIT/native IR。

2026-10-06 PRE-001 MIR deterministic-warning cleanup：移除 cleanup variant 路径的冗余 cast/type check、重复 `.pyi` 方法声明
和无效 pyright ignore，并将 iterator/loop 错误文案改为显式字符串拼接。目标 compileall/Ruff 通过，相关 BasedPyright 目标文件
保持 0 errors，精准回归 `30 passed / 44 subtests`；不改变 cleanup、异常路径、MIR/LLVM ABI 或 LLJIT/native IR。

2026-10-06 PRE-001 MIR residual deterministic diagnostics：清除 lifetime array 路径的冗余类型判断，并将 match fragment 的
组合根 block 初始化保留为带中文原因的单行窄 ignore。目标 Ruff/compileall/BasedPyright error gate 通过，精准回归
`30 passed / 44 subtests`；不改变 cleanup、match CFG、MIR/LLVM ABI 或 LLJIT/native IR。

同日 follow-up：移除 lifetime metadata 中由 TypedDict 已保证非空的冗余 `None` 比较；目标 BasedPyright/Ruff 通过，精准回归
保持 `30 passed / 44 subtests`。

2026-10-06 PRE-001 MIR loop call-result cleanup：为 array/list/tuple/hash/dict-view/sequence/iterator loop 中 18 个只依赖
副作用的调用显式消费返回值；目标 Ruff/compileall 通过，精准回归 `30 passed / 44 subtests`，不改变循环 CFG、cleanup、payload
ownership 或 MIR/LLVM ABI。

2026-10-06 PRE-001 MIR unused-parameter contract batch：将 17 个确实不参与逻辑的 fragment 参数改为下划线命名，保留
Protocol property setter 的 `value` 名称以维持继承契约；目标 BasedPyright `0 errors`、Ruff/compileall 通过，精准回归
`30 passed / 44 subtests`。

2026-10-05 PRE-002 MIR tuple metadata typing：tuple loop/subscript 的 callable-storage child ABI 列表已声明显式元素类型，
消除 10 条 Unknown 类型诊断；compileall、Ruff、目标 BasedPyright error gate 与 `171 passed / 21 subtests` 的 MIR 精准
回归通过。payload ownership、CFG、MIR/LLVM ABI 保持不变；其余 MIR protected-use、composition-root/session 与 PRE-013
最终门禁仍未完成。

2026-10-05 PRE-002 HIR builder container typing batch：为参数、泛型参数、类成员、字典 literal、lambda/call 参数和
try/block 结果补齐具体容器类型，并在 ANTLR 单值/列表访问处增加窄 cast；四个 builder 的 BasedPyright warnings 由 78
降至 38，error 保持 0。Ruff、compileall 与 `112 passed` 的 scope/overloader integration 通过；剩余 Unknown 主要来自
生成 ANTLR accessor 边界，未以宽泛 `Any`/ignore 覆盖，composition-root/session 与 PRE-013 最终门禁仍未完成。

2026-10-05 PRE-002 HIR accessor/contract closure：补齐 builder/match/constructor/type builder 的 ANTLR accessor 窄 cast 与
局部容器类型，并将 match collaborator 改用 `build_block`/`build_type` 公开宿主 contract。HIR 全目录 BasedPyright 为
`0 errors / 0 warnings`，Ruff/compileall 与 `112 passed` 的 scope/overloader integration 通过；CST/HIR 语义和节点构造
顺序保持不变，MIR composition-root/session 与 PRE-013 最终门禁仍未完成。

随后完成 PRE-010 TypeFlow summary global/captured effects 批次：将 global/captured writes 的 result 提取与 join
抽为 `_join_summary_global_and_captured_writes`，显式返回 current/next BindingFact，保持 global/captured ownership
roots、return-field materialization 与 convergence 语义。compileall、Ruff、coding-standard `873 modules / 0 findings`、
TypeFlow `2335 passed / 383 subtests`；summary effect extraction、PRE-004 composition-root/session 解耦和 PRE-013
最终全量门禁仍未完成。

随后收口 PRE-013 callable-storage source probe：container destructor wrapper 已抽为 module-level emitter，旧探针仍
读取薄 mixin 方法体，因而误报 recursive ABI key 缺失；现改为读取真实 key owner，仅修正门禁证据定位，不修改生产
codegen、cleanup、recursive storage ABI 或 native IR。compileall、Ruff、精准单测 `4 passed / 91 deselected /
2 subtests`；callable-storage summary `passed=True`、失败检查 0、错误 0。PRE-004 session/collaborator 与其余
PRE-013 全量门禁仍未完成。

随后完成 PRE-009 callable storage projection 批次：将 `callable_storage_meta.py` 中 recursive ABI 的 projection、
child lookup、variant member 与 array element 查询抽到 `callable_storage_projection.py`；旧 facade 继续 re-export
公开入口并保留 MIR variable metadata binding。compileall、Ruff、BasedPyright `0 errors / 0 warnings`、callable/
container 精准回归 `218 passed / 36 subtests`；保持旧 import 路径、ABI identity、legacy projection 与 cleanup metadata，
其余 PRE-004/009/010 和 PRE-013 全量门禁仍未完成。

随后完成 PRE-009 dict-view model 批次：将 dict view 类型识别、来源表达式校验、storage/key/value/iteration type
计算抽到无状态 `cyc/mir/dict_view_model.py`；`DictViewLoweringMixin` 保留 MIR lowering 与 host capability 编排，
并以 wrapper 兼容既有调用方。compileall、Ruff、model BasedPyright `0 errors / 0 warnings`、dict/container 精准
回归 `62 passed / 71 deselected`；保持 view metadata、诊断、tuple element type、ownership 与 MIR opcode 语义，
index-loop lowering 仍列为后续 PRE-009 复核项。

随后完成 PRE-010 match variant subset case 批次：将 `_lower_variant_subset_binding_value` 的单 case
`VARIANT_UNWRAP`、`VARIANT_NEW`、`STORE` 与 merge 跳转抽为 `_emit_variant_subset_binding_case`，保留 source/target
member index、tag chain、trap block 和 variant storage metadata。compileall、Ruff、match/variant 精准回归
`45 passed / 816 deselected / 22 subtests`；其余 match orchestration 仍列为 PRE-009/010 后续复核项。

随后完成 PRE-010 match case body orchestration 批次：将 `_lower_match` 中 case body 的 scope、narrowing、pattern
binding、body lowering 与状态恢复抽为 `_lower_match_case_body`；根入口继续拥有 dispatch、guard、unmatched 与
merge 控制流。compileall、Ruff、match/variant 精准回归 `45 passed / 816 deselected / 22 subtests`；保持
binding 恢复、narrowing stack、异常安全 finally 和 case body 顺序。

随后完成 PRE-010 array constructor cleanup orchestration 批次：将 `_build_zero_cost_array_ctor_cleanup_landing` 的
`ARRAY_CTOR_CLEANUP` payload 构造与 outer-unwind rethrow 细节抽为 `_append_array_ctor_cleanup`、
`_append_array_ctor_cleanup_rethrow`，根函数降至 63 行。保持无外层 unwind 的 `cleanup → resume` 与有外层 unwind
的 `BeginCatch → fields → cleanup → rethrow` 顺序、payload ownership 和 constructed prefix 语义；compileall、
Ruff、array constructor cleanup 精准回归 `4 passed`。另一个 catch-body callable 测试仍为既有
`unsupported_body_or_dynamic_abi_boundary` 基线失败，未归因于本批次。

随后完成 PRE-004 TypeInferrer module orchestration 批次：新增 `cyc/hir/semantic_analysis/module_inference.py` 与
`ModuleInferenceHost` 协作契约，将模块 binding 准备、声明/协议检查和单态化追加从 `TypeInferrer.infer()` 中隔离；
入口保留 session reset、阶段顺序和 runtime protocol cache。compileall、Ruff、BasedPyright `0 errors / 0 warnings`、
semantic host/monomorphization 精准回归 `8 passed / 8 subtests`；完整 TypeInferrer session/collaborator 迁移和
PRE-013 最终长测仍未完成。

随后完成 PRE-009 dict-view index-loop 批次：将 `DictViewLoweringMixin._lower_dict_view_index_loop` 按目标绑定、
长度/索引初始化、控制流块、条件和 body/回边 emitter 拆分，主方法保留阶段编排与 merge/旧 binding 收尾；保持
values/items/enumerate 的 callable storage metadata、ownership、cleanup 和 MIR block 顺序。compileall、Ruff、coding-
standard `876 modules / 0 findings`、feature ownership `0 findings`、dict-view/container 精准 integration
`40 passed / 87 deselected`；其余大型职责模块、composition-root session owner 和 PRE-013 最终长测仍未完成。

随后完成 PRE-009 saved dict-view iterator loop 批次：将 `DictViewIteratorLoweringMixin._lower_dict_view_iterator_loop`
按 target binding、enumerate index 初始化、控制流块、condition、body 和 step 回边拆分，入口保留阶段编排与
merge/旧 binding 收尾；保持 `iter(dict.values())`、`iter(dict.items())`、enumerate 的 callable storage metadata、
ownership、index 更新、cleanup 与 MIR block 顺序。compileall、Ruff、coding-standard `876 modules / 0 findings`、
feature ownership `0 findings`、dict-view/container 精准 integration `40 passed / 87 deselected`；其余大型职责模块、
composition-root session owner 和 PRE-013 最终长测仍未完成。

随后完成 PRE-009 typed direct initialization family 批次：将 `build_typed_direct_init` 按 collection、scalar/reference、
named class 与 variant/union 类型族拆为无状态 helper，公开入口仅负责类型分派；保持直接初始化诊断、默认值、引用
目标、generic class 参数、variant storage 与 unresolved call HIR 结果。compileall、Ruff、BasedPyright `0 errors / 0 warnings`、
coding-standard `876 modules / 0 findings`、typed-direct/ref-model 精准 integration `17 passed / 257 deselected`；其余
大型职责模块、composition-root session owner 和 PRE-013 最终长测仍未完成。

当前全手写 Python 规范复核：`python tools/audit_python_coding_standard.py --scope all --strict --json` 报告
`876 modules / 0 findings`；同时 compileall、feature ownership 和 feature dependency audits 均通过。该证据只覆盖
Python 规范与依赖边界，不替代全仓 BasedPyright、完整 integration、ABI/LLJIT/native 和三大 composition-root session
owner 的最终验收。

2026-09-30 完成 PRE-002 VariantFact fragment contract 批次：为 `typeflow/variant_fact_part_01.py` 补齐最终
`VariantFact` dataclass 的字段、构造器和 self 类型契约，目标 BasedPyright 达到 `0 errors / 0 warnings`；保持
`from_types`、tag state、known type、join 与抽象域结果不变。Ruff、compileall、完整 TypeFlow 单测
`2129 passed / 383 subtests`、coding-standard strict `876 modules / 0 findings` 通过；其他 fragment/host contract
与全仓 BasedPyright 仍未完成。

同批次复核 TypeSet/BindingFact 的 fragment 字段契约时，直接注入字段会触发 domain import cycle 或 dataclass
构造器副作用；试验改动已撤回，未进入提交，后续需以统一 domain contract 方案处理。

随后完成 PRE-010 TypeFlow summary parameter-field effects 批次：将参数 field 必写/可能写的 result 提取与 join
抽为 `_join_summary_param_field_writes`，显式返回 current/next facts，保持 parameter field ownership roots、
return-field materialization 与 convergence 语义。compileall、Ruff、coding-standard `873 modules / 0 findings`、
TypeFlow `2335 passed / 383 subtests`；summary effect extraction、PRE-004 composition-root/session 解耦和 PRE-013
最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary parameter-index effects 批次：将参数 index 必写/可能写的 result 提取与 join
抽为 `_join_summary_param_index_writes`，复用 `EffectContext.param_indices` 并显式返回 current/next facts；保持 index
metadata、ownership roots、return-field materialization 与 convergence 语义。compileall、Ruff、coding-standard `873
modules / 0 findings`、TypeFlow `2335 passed / 383 subtests`；summary effect extraction、PRE-004 composition-root/
session 解耦和 PRE-013 最终全量门禁仍未完成。

随后完成 PRE-010 TypeFlow summary parameter-field-index effects 批次：将参数字段路径下 index 必写/可能写的
result 提取与 join 抽为 `_join_summary_param_field_index_writes`，保留 `EffectContext.param_indices`、field path、
return-field roots 与 current/next convergence 语义。compileall、Ruff、coding-standard `873 modules / 0 findings`、
TypeFlow `2335 passed / 383 subtests`；summary effect extraction、PRE-004 composition-root/session 解耦和 PRE-013
最终全量门禁仍未完成。

2026-09-30 完成 PRE-002/008 TypeFlow 显式域对象批次：将 `TypeSet`、`VariantFact` 从 `*_part_01` 机械分片迁移到独立模块，并将 `join_top_bounds` 提取为无状态规则模块；`typeflow.domain` 继续 re-export 公共入口，旧 fragment 生产引用已清理。compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`、coding-standard strict `877 modules / 0 findings`、feature ownership/dependency `0 findings` 与完整 TypeFlow `2385 passed / 587 subtests` 通过。该批次不宣称全仓 BasedPyright、三大 composition-root session/collaborator 或 PRE-013 最终 ABI/LLJIT/native 验收完成。

2026-09-30 完成 PRE-002/008 AbstractValue/BindingFact contract 批次：将两个值对象从机械分片迁移到职责命名模块，共享值域元数据和无状态值运算分别迁入 `value_domain.py` 与 `value_operations.py`；`typeflow.domain` 和 `domain_operations` 保留兼容公开入口，新的值对象不再反向导入 domain facade。compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`、coding-standard strict `879 modules / 0 findings`、feature ownership/dependency `0 findings` 与完整 TypeFlow `2385 passed / 587 subtests` 通过。完整 TypeFlow BasedPyright 当前仍为 `6549 errors / 17246 warnings`，不宣称 PRE-002/004 或 PRE-013 已完成。

2026-09-30 完成 PRE-002/008 TypeEnv contract 批次：将 `TypeEnvPart01`–`TypeEnvPart04` 合并为 `type_env.py`，`OwnershipFact` 与环境生命周期运算归入显式领域对象；`typeflow.domain` 降为兼容 facade，旧编号 fragment 生产引用清零。compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings`、coding-standard strict `876 modules / 0 findings`、feature ownership/dependency `0 findings` 与完整 TypeFlow `2385 passed / 587 subtests` 通过。完整 TypeFlow BasedPyright 当前为 `6234 errors / 16360 warnings`，其余 engine/context/type fragment 与最终 PRE-013 门禁仍未完成。

2026-09-30 完成 PRE-002/008 incremental session contract 批次：将 `TypeFlowIncrementalSessionPart01`–`Part03` 合并为 `incremental_session.py`，结果模型和 sentinel/hashable 工具迁入 `incremental_models.py`，`incremental.py` 仅保留公共兼容 facade；旧编号 fragment 生产引用清零。compileall、Ruff、目标 BasedPyright `0 errors`、coding-standard strict `875 modules / 0 findings`、feature ownership/dependency `0 findings` 与增量精准回归 `35 passed / 100 subtests` 通过。其余 engine/context 类型库存、composition-root session 解耦和 PRE-013 最终门禁仍未完成。

2026-09-30 完成 PRE-008 CFG builder contract 批次：将 `CFGBuilderPart01`–`Part03` 合并到 `cfg_builder.py`，CFG 数据模型和异常路由迁入 `cfg_models.py`，`cfg.py` 降为兼容 facade，旧 fragment 生产引用清零。compileall、Ruff、目标 CFG modules BasedPyright `0 errors`、coding-standard strict `874 modules / 0 findings`、feature ownership/dependency `0 findings` 与 CFG/match/exception 精准回归 `137 passed / 3 subtests` 通过。其他 TypeFlow engine/context、composition-root 解耦和 PRE-013 最终门禁仍未完成。

四个职责批次完成后重新采样 `basedpyright typeflow`：当前 `5903 errors / 15757 warnings`；完整 TypeFlow 单测保持 `2385 passed / 587 subtests`。该快照记录级联诊断下降，但不宣称 TypeFlow 全仓静态类型、composition-root session/collaborator 或 PRE-013 最终门禁完成。

2026-09-30 规范余项收口：`typeflow/types.py` callable effect parser 的局部变量类型复用已修正，目标 BasedPyright 报告 `0 errors / 2 warnings`，Ruff 与 `372 passed / 239 subtests` 精准回归通过。剩余 `cy_bridge`/CyHIR adapter 编号分片、TypeFlow engine/context 类型库存、composition-root owner 迁移及最终 ABI/LLJIT/native 长测仍列为未完成。

随后重采样全目录 TypeFlow 静态门禁：`5901 errors / 15756 warnings / 0 notes`；相较上一快照减少 2 errors、1 warning，仍不宣称全仓静态类型或最终 ABI/LLJIT/native 验收完成。

2026-09-30 完成 Cy HIR adapter context boundary：可选 Cy HIR 导入、覆盖词表和 primitive 转换迁入 `cy_hir_context.py`，adapter fragments 不再反向依赖 `cy_hir` facade，原 facade import-cycle diagnostics 已清零。目标 compileall/Ruff、facade/context BasedPyright（0 errors / 2 warnings）及 `170 passed` 精准回归通过；其余 fragment 类型库存和最终门禁仍未完成。

随后完成 Cy TypeFlow bridge contract boundary：gate 常量、exception registry、errors/result models 和 failure formatting 迁入 `cy_bridge_context.py`；三个实现分片不再导入 facade，incremental-session patch seam 改为动态 callback lookup 以保留现有测试兼容性。compileall、Ruff、facade/context import-cycle 检查、part01 BasedPyright `0/0` 和 bridge 精准 `37 passed` 通过；part02 object typing 与最终静态/ABI 门禁仍未完成。

随后重采样 context-boundary 批次：`basedpyright typeflow` 为 `5884 errors / 15735 warnings / 0 notes`，较前一快照减少 17 errors、21 warnings；compileall、Ruff、coding-standard `876 modules / 0 findings`、feature ownership/dependency `0 findings` 和 TypeFlow/Cy bridge/Cy HIR adapter `2335 passed / 383 subtests` 通过。其余 fragment/engine/context 类型库存及最终 ABI/LLJIT/native 门禁仍未完成。

随后完成 bridge part02 HIR conversion typing：统一 `HirType` 返回契约并对 bootstrap 写入目标做 Protocol 收窄，目标 BasedPyright/ruff 全绿，Cy bridge 全量 `39 passed`；全目录静态快照更新为 `5861 errors / 15731 warnings / 0 notes`，其余 TypeFlow 库存和最终 ABI/LLJIT/native 门禁仍未完成。

随后收口 `cy_hir_context.py` 节点 inventory 的 Any warning：改用 `Mapping[str, object]` 显式收窄，模块 BasedPyright/Ruff 0/0；全目录快照为 `5861 errors / 15730 warnings / 0 notes`。

随后收口 `cy_bridge_context.py` 的隐式拼接和 enforcement error 属性 warning；context BasedPyright/Ruff 0/0，Cy bridge `39 passed`，全目录快照更新为 `5861 errors / 15728 warnings / 0 notes`。

随后完成 fixture node parser contract：递归 fixture 输入和 model 输出类型显式化，fixture_nodes 降为 `0 errors / 192 warnings`，Ruff 与 `14 passed / 204 subtests` 通过；全目录 TypeFlow 快照更新为 `5757 errors / 15705 warnings / 0 notes`。

随后完成 fixture runner contract：run/function/module/class/interface 的 JSON 输入与 expectation checks 显式收窄，fixture_runner 降为 `0 errors / 9 warnings`，Ruff 与 `14 passed / 204 subtests` 通过；全目录 TypeFlow 快照更新为 `5688 errors / 15654 warnings / 0 notes`。
随后完成 fixture state/effect/write contract：为 policy 配置、effect/write tuple 解包、delete-item iterable 和 return-field effects 增加显式边界类型，保持 fixture schema、effect ownership 与 TypeFlow 结果不变。目标 BasedPyright 无 errors（仅动态 schema warnings）、Ruff 与 `14 passed / 204 subtests` 通过；全目录 TypeFlow 快照更新为 `5657 errors / 15541 warnings / 0 notes`。TypeFlow engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 TypeFlow engine host-contract 小批次：为 StopIteration detection、builtin keyword normalization 和 type-object invoke 增加最小 Protocol 协作边界，消除三个开放式 mixin 的宿主属性/方法误诊断；目标 BasedPyright 均为 0 errors、Ruff/compileall 通过，完整 TypeFlow `2129 passed / 383 subtests`，全目录静态快照更新为 `5649 errors / 15541 warnings / 0 notes`。其他 engine/context mixin、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 TypeFlow summary/method keyword host-contract 批次：为 summary joins 与 builtin method keyword normalization 引入最小 Protocol 协作边界，目标 BasedPyright 均为 0 errors，Ruff/TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5637 errors / 15513 warnings / 0 notes`；其他 engine/context、composition-root owner 迁移和 PRE-013 最终门禁仍未完成。
随后完成 TypeFlow widening/helper contract 批次：为 widening policy 宿主状态和动态字典 marker 增加显式 Protocol/TypeGuard 边界，目标 BasedPyright 均为 0 errors，Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5625 errors / 15494 warnings / 0 notes`；其他 engine/context、composition-root owner 迁移和 PRE-013 最终门禁仍未完成。
随后完成 TypeFlow call-keyword host-contract 批次：为 builtin call keyword layout 增加最小 Protocol 和 generic 容器类型，保持 dict/zip/print/min-max 关键字布局语义不变；目标 BasedPyright `0 errors / 13 warnings`，Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5613 errors / 15492 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终门禁仍未完成。
随后完成 PRE-004 TypeFlow function-candidate session contract：将 specialization、function key、summary cache/active/seeded、return materialization 和 solver 依赖收窄到最小 Protocol，目标 BasedPyright 0 errors，Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5601 errors / 15482 warnings / 0 notes`；其他 engine/context、Cy composition-root owner 迁移和 PRE-013 最终门禁仍未完成。
随后完成 reporting HIR adapter contract 批次：将 HIR→TypeFlow 适配结果从宽 object 收窄为 Stmt/ModuleDef/ClassDef/InterfaceDef，并同步修正 return-site 分析边界；目标 BasedPyright 0 errors，Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5590 errors / 15480 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终门禁仍未完成。
随后完成 PRE-004 external summary declaration contract：为 external return 与 parameter/return/global write metadata 转换引入显式 Protocol，保持 summary effects、ownership 和状态迁移；目标 BasedPyright 0 errors，Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5574 errors / 15478 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终门禁仍未完成。
随后完成 PRE-004 builtin sequence method host contract：为 copy/string/list/set/dict 早期 builtin dispatch 建立最小 Protocol 协作边界，目标 BasedPyright 0 errors，Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5558 errors / 15462 warnings / 0 notes`；其他 engine/context、composition-root owner 迁移和 PRE-013 最终门禁仍未完成。
随后完成 PRE-004 summary writes session contract：为 summary write/delete 提取建立最小 Protocol，并校验 child-delete field paths 的结构类型，目标 BasedPyright 0 errors，Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5542 errors / 15442 warnings / 0 notes`；其他 engine/context、composition-root owner 迁移和 PRE-013 最终门禁仍未完成。
随后完成 PRE-004 summary values host contract：为 `engine_summary_values.py` 的静态容器事实、字段路径、索引值、summary cache 与递归 materialization 建立最小 Protocol，保持 summary return、lvalue target 与 payload ownership 语义不变；目标 BasedPyright 0 errors、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5524 errors / 15408 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 expected pattern host contract：为 `engine_expected_patterns.py` 的 annotation resolution、type-object target、静态 expected binding、pattern helper 与 vref validation 建立最小 Protocol，保持 match/isinstance/issubclass/type-is 期望类型语义不变；目标 BasedPyright 0 errors / 14 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5511 errors / 15382 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 call completion host contract：为 `engine_call_completion.py` 的 variadic value、dynamic kwargs、默认值推导、静态 tuple/container facts 与 annotation narrowing 建立最小 Protocol，保持 positional/keyword/default/variadic 调用布局不变；目标 BasedPyright 0 errors / 29 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5492 errors / 15371 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 callable/index host contract：为 `engine_callable_and_index.py` 的 type resolver、generic binding、reference/index/slice inference、assignability 与 deallocated-region 检查建立最小 Protocol，保持 callable generic binding、slice/index 访问和 ownership rejection 语义不变；目标 BasedPyright 0 errors / 17 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5472 errors / 15349 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 set mutation host contract：为 `engine_set_mutation.py` 的静态 iterable/set facts、type-overlap、element materialization、lvalue assignment 与 container ownership facts 建立最小 Protocol，保持 set update/relation/remove 与 container fact replacement 语义不变；目标 BasedPyright 0 errors / 47 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5452 errors / 15310 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 numeric comparison host contract：为 `engine_numeric_comparisons.py` 的 numeric comparison/promotion 与 builtin keyword 协作建立最小 Protocol，并显式收窄 set equality key 与 integer literal narrowing，保持数值 promotion、comparison、bool-like dispatch 及 sorted/list keyword 语义不变；目标 BasedPyright 0 errors / 68 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5435 errors / 15318 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 type-object method host contract：为 `engine_type_object_method_values.py` 的 type-object membership、interface/class dispatch、method layer、argument completion、generic specialization 与 static summary 建立最小 Protocol，保持 type-object method lookup、overload filtering、specialization 与 summary materialization 语义不变；目标 BasedPyright 0 errors / 18 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5418 errors / 15292 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 callable literals host contract：为 `engine_callable_literals.py` 的 callable site counters、lambda definition/capture registries、annotation resolution 与 contained-object ownership 建立最小 Protocol，并将 local-function site key 收窄为整数；保持 callable identity、capture 与 ownership 语义不变。目标 BasedPyright 0 errors / 32 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5397 errors / 15275 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 method expected-types host contract：为 `engine_method_expected_types.py` 的参数 projection、iterable/dict source annotation、container element/storage、dict key/value 与 receiver dispatch 建立最小 Protocol，并显式标注 keyword expected mapping；保持 builtin method 参数期望推导语义不变。目标 BasedPyright 0 errors / 29 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5374 errors / 15203 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 string methods host contract：为 `engine_string_methods.py` 的 index/bool validation、container site、iterable element/static facts 与 assignability 建立最小 Protocol，并显式收窄 replace/expandtabs/trim/splitlines 静态常量，保持字符串方法结果与错误语义不变。目标 BasedPyright 0 errors / 54 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5350 errors / 15214 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 value coercion host contract：为 `engine_value_coercion.py` 的 annotation/type assignability、class identity/MRO、lambda registry、callable candidate、numeric literal 与 ownership coercion 建立最小 Protocol，保持 ref/type-object/callable/numeric/container coercion 语义不变；目标 BasedPyright 0 errors / 37 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5324 errors / 15165 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 container helpers host contract：为 `engine_container_helpers.py` 的 dict update、iterable element/static facts、lambda registry、argument completion、generic binding 与 declared-storage coercion 建立最小 Protocol，保持 container copy/update、callback compatibility 与 ownership 语义不变；目标 BasedPyright 0 errors / 30 warnings、Ruff/compileall 与 TypeFlow `2129 passed / 383 subtests` 通过，全目录静态快照更新为 `5297 errors / 15118 warnings / 0 notes`。其他 engine/context、composition-root owner 迁移和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后完成 PRE-004 initialization host contract：为 `engine_initialization.py` 建立初始化阶段的最小宿主 Protocol，显式声明 policy、声明索引、模块/别名解析、函数注册、继承验证和 storage-annotation validation 协作边界；不改变声明注册顺序、类型别名解析、class/interface lookup 或 storage hashability 语义。目标 BasedPyright `0 errors / 115 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5269 errors / 15166 warnings / 0 notes`。剩余 engine/context contract、三大 composition-root session/collaborator、PRE-010 长函数与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
随后重新盘点此前暂缓的 `tools/`：`basedpyright tools` 当前为 `7166 errors / 8916 warnings`，主要集中在 `tools/compiler_gate_steps/` 历史 gate 脚本族；本轮仅登记库存，不进行无证据的机械类型改写，也不将 tools 误报为完成。
随后完成 PRE-004 builtin method facts host contract：为 `engine_builtin_method_facts.py` 建立静态 list/set/dict mutation facts 的最小宿主 Protocol，明确静态容器读取、prefix/tail ownership、storage coercion、动态 key/remove、排序和事实替换协作边界；同时收窄 list-prefix remove 与 dict dynamic-remove 局部类型。目标 BasedPyright `0 errors / 146 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5133 errors / 15014 warnings / 0 notes`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 仍未完成。
随后完成 PRE-004 sequence mutation host contract：为 `engine_sequence_mutation.py` 建立静态 sequence mutation 的最小宿主 Protocol，明确 list/prefix 事实、切片边界、sized iterable、callable sort、search 和 container replacement 协作边界；同时显式建模可比较常量与 list-prefix 四元组结果。目标 BasedPyright `0 errors / 24 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5105 errors / 14979 warnings / 0 notes`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 最终门禁仍未完成。
随后完成 PRE-004 static container facts host contract：为 `engine_static_container_facts.py` 建立静态 iterable/dict/range/sequence facts 的最小宿主 Protocol，明确 child ownership facts、静态长度/迭代、dict remove/update marker、range search 与自定义 `__len__` summary 协作边界；不改变静态事实、动态 marker、长度推导或 ownership 语义。目标 BasedPyright `0 errors / 68 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5077 errors / 14949 warnings / 0 notes`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 最终门禁仍未完成。
随后完成 PRE-004 iterator values host contract：为 `engine_iterator_values.py` 建立 enumerate/zip/lazy-iterator value materialization 的最小宿主 Protocol，明确 iterable/prefix/tail child facts、tuple materialization、ownership 集合和 lazy effect batch 截断协作边界；对 `LazyIteratorEffect` 的历史 object payload 做类型收窄。目标 BasedPyright `0 errors / 87 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5048 errors / 14917 warnings / 0 notes`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 最终门禁仍未完成。
随后完成 PRE-004 conditional boolops host contract：为 `engine_conditional_boolops.py` 建立 conditional/short-circuit boolop 的最小宿主 Protocol，明确 condition refinement、statement inference、bool-like validation、类型可赋值判断和动态 `**kwargs` storage 协作边界；同时收窄动态 dict storage annotation。目标 BasedPyright `0 errors / 29 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `5021 errors / 14836 warnings / 0 notes`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 最终门禁仍未完成。
随后完成 PRE-004 pattern values host contract：为 `engine_pattern_values.py` 建立 tuple/class pattern value analysis 的最小宿主 Protocol，明确 literal/type narrowing、runtime storage candidates、class MRO/field lookup、annotation resolution、field access 和 total-pattern 判定协作边界；不改变 pattern match、field binding、常量匹配或诊断语义。目标 BasedPyright `0 errors / 59 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `4993 errors / 14821 warnings / 0 notes`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 最终门禁仍未完成。
随后完成 PRE-004 analysis orchestration host contract：为 `engine_analysis.py` 建立公开分析入口、模块环境初始化和异常路由的最小宿主 Protocol，明确 modules/current-module、summary/module-env cache、CFG analysis、policy/lowering validation、StopIteration detection 与 exception surface lookup 协作边界；不改变 module initialization、CFG propagation、exception routing 或 diagnostics 语义。目标 BasedPyright `0 errors / 46 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `4959 errors / 14776 warnings / 0 notes`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 最终门禁仍未完成。
随后完成 PRE-004 condition effects host contract：为 `engine_condition_effects.py` 建立条件 refinement、bool-like/StopIteration effect、iterable consumption、equality/identity narrowing 与 statement inference 的最小宿主 Protocol；仅收紧宿主协作边界，不改变 branch reachability、异常 effect 或 payload/ownership 语义。目标 BasedPyright `0 errors / 41 warnings`、Ruff/compileall 与完整 TypeFlow `2129 passed / 383 subtests` 通过；全目录快照为 `4927 errors / 14738 warnings / 0 notes`。其余 engine/context、composition-root owner、PRE-010/PRE-011 与 PRE-013 最终门禁仍未完成。
随后重新启用 PRE-004 feature ownership gate：HIR/MIR/codegen ownership manifest 与 composition-root/feature import boundary 审计通过，`findings=[]`；ownership unit `2 passed`，工具 compileall/Ruff 通过。该门禁通过不代表三大 composition-root 的完整 session/collaborator 迁移已完成。
随后完成 PRE-008 TypeFlow function-parameter model boundary：将 `FunctionParam` 下沉到 `typeflow/model.py`，保留 `typeflow.functions.FunctionParam` 兼容导出，消除 `functions ↔ model` 静态导入环；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14738 warnings / 0 notes`。其余 engine/context、composition-root owner 与 PRE-013 最终门禁仍未完成。
随后完成 PRE-011 metadata adapter boundary：在 `typeflow/adapters/metadata.py` 集中动态属性读取边界，将 `getattr` 结果收窄为 `object`，保留跨版本 HIR 元数据兼容行为；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14737 warnings / 0 notes`。
随后完成 PRE-011 HIR report selection narrowing：收紧 `reporting_hir_selection.py` 的 function-name 非空 contract，移除冗余 fallback/比较；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14736 warnings / 0 notes`。
随后完成 PRE-011 dynamic dictionary marker narrowing：收紧 `engine_helpers.py` 的 dynamic-dict marker TypeGuard，移除未知 tuple 元素与冗余 cast 诊断，保持 marker 编码/识别语义；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14729 warnings / 0 notes`。
随后完成 PRE-011 TypeKey resolver annotations：为 `TypeKey.__str__` 标注 `@override`，显式声明 `TypeAliasResolver.aliases`，消除隐式覆盖和未标注类属性告警；目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照保持 `4926 errors / 14729 warnings / 0 notes`。
随后完成 PRE-004 type-object invoke collaborator boundary：为私有 signature/call resolver 协作者增加局部 `reportPrivateUsage` 边界说明，保持 type-object 候选与构造调用语义；目标 Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14727 warnings / 0 notes`。
随后完成 PRE-004 widening policy collaborator boundary：为 widening bound、variant policy 与 diagnostic append 的私有协作者调用补充局部边界说明，保持 widening/policy/lowering validation 语义；目标 Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14723 warnings / 0 notes`。
随后完成 PRE-004 builtin method kwargs boundary：收紧 dict/list builtin keyword 协作者边界，补齐私有 resolver 局部说明并消除隐式字符串拼接；保持 keyword signature、动态 kwargs、sort/update 参数布局和诊断语义；目标 Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14704 warnings / 0 notes`。
随后完成 PRE-004 function candidate collaborator boundary：明确 specialization、summary cache、recursive solve 与 return materialization 的私有协作者边界，保持递归 summary/seeded summary/fallback return 语义；目标 Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，全目录快照为 `4926 errors / 14692 warnings / 0 notes`。
随后完成 PRE-011 tool-ignore reason closure：为本轮五个 TypeFlow collaborator Protocol 文件中的局部 `pyright` 忽略标注补充中文边界原因，TypeFlow coding-standard 子审计的 unexplained-tool-ignore 已清零；目标 Ruff、BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，静态快照保持 `4926 errors / 14692 warnings / 0 notes`。
随后完成 PRE-013 TypeFlow strict formatting closure：统一本轮 Protocol/adapter/fixture 文件长签名与长文案格式，补齐 host Protocol 公共契约 docstring，局部 pyright 忽略均具备中文原因；全仓 Python coding-standard strict `876 modules / 0 findings`，目标 Ruff/BasedPyright `0 errors / 0 warnings`，完整 TypeFlow `2129 passed / 383 subtests`，静态快照为 `4926 errors / 14692 warnings / 0 notes`。该结果不等于 engine/context 类型债务、composition-root owner 或 ABI/LLJIT/native 最终长测完成。
2026-09-30 范围决定更新：用户确认可以继续处理此前暂缓的 `typeflow/` 与 `tools/`。本记录将其视为
当前审计范围的一部分；生成代码、`lljit/` 子模块仍按既定规则排除。后续完成度以实际类型、结构、
行为和 ABI/LLJIT 证据为准，不以 coding-standard 单项全绿替代未完成项。

2026-09-30 完成 PRE-002 sequence methods host contract：`engine_sequence_methods.py` 由开放式
`self` 协作改为显式 `_SequenceMethodsHost` Protocol，保留原有分派顺序和容器/ownership 语义。
目标 BasedPyright `0 errors`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与
TypeFlow `2129 passed / 383 subtests` 通过；剩余 warning 和其他 engine/context、composition-root、
PRE-013 项继续登记为未完成。

2026-09-30 完成 PRE-002 control-flow host contract：控制流模块使用显式 `_ControlFlowHost` 协作契约，
`Edge` 参数改用 CFG 公共模型，保留原有 block/loop/StopIteration 处理顺序。目标 BasedPyright `0 errors`、
Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests`
通过；TypeFlow 全目录快照降至 `4715 errors / 14450 warnings`，不宣称全仓类型门禁完成。
2026-09-30 完成 PRE-002 membership conditions host contract：条件收窄模块改用显式
`_MembershipConditionsHost` 协作契约，保留 bool/membership/issubclass/type-object identity 语义。
目标 BasedPyright `0 errors`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与
TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照降至 `4632 errors / 14334 warnings`，其余
类型、composition-root 和最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 summary effects host contract：summary effect 物化模块改用显式宿主协作协议，
保留 binding、index/field write、delete 和 cleanup 的原有顺序与 ownership 语义。目标 BasedPyright `0 errors`、
Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests`
通过；全目录静态快照为 `4551 errors / 14242 warnings`，其余类型/架构/最终 gate 继续登记。
2026-09-30 完成 PRE-002 condition flow host contract：条件/循环模块改用显式 `_ConditionFlowHost` 协作契约，
保留 summary cache、条件分支、CFG block 和 loop widening 语义。目标 BasedPyright `0 errors`、Ruff/compileall、
coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；全目录
静态快照为 `4471 errors / 14098 warnings`，其余类型、架构和最终 gate 仍待处理。
2026-09-30 完成 PRE-002 expression StopIteration host contract：表达式 StopIteration 模块改用显式宿主协作协议，
保留 operator、iterator、pattern literal 和 assignment-prefix effect 行为及 zero-cost EH 边界。目标 BasedPyright
`0 errors`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed /
383 subtests` 通过；全目录静态快照为 `4392 errors / 14002 warnings`，其余类型/架构/最终 gate 仍待处理。
2026-09-30 完成 PRE-002 numeric builtins host contract：numeric/allocation builtin 模块改用显式宿主协议，
保留 round/pow/divmod、allocation、abs/hash/len/str 的 expected-type 语义。目标 BasedPyright `0 errors`、
Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests`
通过；全目录静态快照为 `4313 errors / 13926 warnings`，其余类型/架构/最终 gate 仍待处理。
2026-09-30 完成 PRE-002 StopIteration prefix host contract：prefix orchestration 模块改用显式宿主协议，
保留 call/method/invoke/constructor、条件、operator、index、assignment 递归及 zero-cost EH effect 边界。
目标 BasedPyright `0 errors`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow
`2129 passed / 383 subtests` 通过；全目录静态快照为 `4236 errors / 13806 warnings`，其余类型/架构/最终 gate
仍待处理。
2026-09-30 完成 PRE-002 StopIteration calls host contract：builtin/iterator call 风险模块改用显式宿主协议，
保留 iterator next/iter、lazy batch、summary effect、cleanup 和 StopIteration 判定边界。目标 BasedPyright
`0 errors`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed /
383 subtests` 通过；全目录静态快照为 `4163 errors / 13673 warnings`，其余类型/架构/最终 gate 仍待处理。
2026-09-30 完成 PRE-002 summary solver host contract：summary convergence 模块改用显式宿主 Protocol，
公开复用 analysis/initialization/join/write/external-summary contract，保留迭代、effect、return metadata、
placeholder 与递归状态语义。目标 BasedPyright `0 errors / 82 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为
`4092 errors / 13471 warnings`。其余 TypeFlow/tools 类型、composition-root 和 PRE-013 ABI/LLJIT/native
最终门禁仍未完成。

2026-09-30 完成 function body/declaration contract：`FunctionCodegenHost` 补齐 return/reference/receiver/parameter
layout 方法，逐函数 builder/cache/EH 状态具有显式 function-entry 生命周期；MIR type 与 backend function value 只在
消费边界收窄。body/declaration BasedPyright 均 `0 errors`，Ruff/compileall、compiler coding-standard
`521 modules / 0 findings` 与 function structure `6 passed / 7 subtests` 通过。provider 签名统一及 PRE-013 仍未完成。
2026-09-30 完成 PRE-002 expected expression host contract：期望类型表达式模块改用显式宿主协作契约，覆盖
call/method、pattern、container literal、generic receiver 和 type-object 边界；保持 expected-type 传播与
环境 join 行为。目标 BasedPyright `0 errors / 90 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为
`4023 errors / 13366 warnings`，其余 TypeFlow/tools/composition-root 及最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 method effects host contract：方法调用 effect 模块改用显式宿主协作契约，覆盖
builtin、method-layer、summary、StopIteration、cleanup 与 mutation 边界；保持 receiver 分派和环境 join 行为。
目标 BasedPyright `0 errors / 65 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings`
与 TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为 `3953 errors / 13268 warnings`，其余
TypeFlow/tools/composition-root 及最终 ABI/LLJIT/native 门禁仍待处理。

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
2026-09-30 完成 PRE-002 variant type values host contract：variant construction、unsafe cast、type reflection、
generic substitution 与 constructor-effect 模块改用显式宿主协作协议；保持 payload ownership、reference checks、
generic bounds、cleanup 和 type-is 边界。目标 BasedPyright `0 errors / 64 warnings`、Ruff/compileall、完整 TypeFlow
`2129 passed / 383 subtests`、coding-standard strict `876 modules / 0 findings` 与 ownership audit `passed=true`
通过；TypeFlow 静态快照为 `2494 errors / 11273 warnings`。StopIteration carrier、adapter/tools/composition-root
及最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 placement values host contract：placement new/array、constructor/lvalue target 与 generic
class-value binding 模块改用显式宿主协作协议；保持 ref/lvalue ownership、allocation identity、constructor effects、
generic bounds 和 placement ABI 边界。目标 BasedPyright `0 errors / 74 warnings`、Ruff/compileall、完整 TypeFlow
`2129 passed / 383 subtests`、coding-standard strict `876 modules / 0 findings` 与 ownership audit `passed=true`
通过；TypeFlow 静态快照为 `2548 errors / 11317 warnings`。StopIteration carrier、adapter/tools/composition-root
及最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 aggregate builtins host contract：aggregate builtin、lazy iterator effect、callback 与
static iterable facts 模块改用显式宿主协作协议，并收紧 round 常量边界；保持结果、child facts、ownership 与异常
语义。目标 BasedPyright `0 errors / 58 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests`、
coding-standard strict `876 modules / 0 findings` 与 ownership audit `passed=true` 通过；TypeFlow 静态快照为
`2602 errors / 11403 warnings`。StopIteration carrier、adapter/tools/composition-root 及最终 ABI/LLJIT/native
门禁仍待处理。
2026-09-30 完成 PRE-002 method surface host contract：method surface 模块改用显式宿主协作协议，覆盖
receiver/attribute surface、interface/class lookup、type-object dispatch 与 summary materialization；保持 cref
readonly mutation、builtin attribute、method summary、ownership 和异常边界。目标 BasedPyright `0 errors /
65 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照为
`2942 errors / 11814 warnings`。adapter/tools 类型债务、composition-root 和最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 allocation calls host contract：allocation/slice/iterator/named-call 模块改用显式宿主
协作协议，并收紧 slice 常量类型；保持 allocation generation、ownership、builtin keyword normalization 与异常
边界。目标 BasedPyright `0 errors / 60 warnings`、Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests`、
coding-standard strict `876 modules / 0 findings` 与 ownership audit `passed=true` 均通过；TypeFlow 静态快照为
`2886 errors / 11783 warnings`。adapter/tools/composition-root 及最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 expected index and iterable effects host contracts：expected index/slice/call 与 iterable
consumption/bool-reduction 模块改用显式宿主协作协议；保持 iterator cursor、ownership、callback StopIteration
和 zero-cost EH 边界。目标模块 BasedPyright 均为 `0 errors`（`67`、`57` warnings），完整 TypeFlow
`2129 passed / 383 subtests` 与 coding-standard strict `876 modules / 0 findings` 通过；TypeFlow 静态快照为
`2774 errors / 11633 warnings`。adapter/tools/composition-root 及最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 type assignability host contract：type assignability、callable variance、interface
constraint、type-object identity 与 TypeSet narrowing 模块改用显式宿主协作协议；保持 invariant storage、
generic binding、interface dispatch、effect-subset 和 ABI 边界。目标 BasedPyright `0 errors / 85 warnings`、
Ruff/compileall、完整 TypeFlow `2129 passed / 383 subtests` 与 coding-standard strict `876 modules / 0 findings`
通过；TypeFlow 静态快照为 `2711 errors / 11542 warnings`。adapter/tools/composition-root 及最终 ABI/LLJIT/
native 门禁仍待处理。
2026-09-30 完成 PRE-002 runtime type values host contract：runtime type query、isinstance/issubclass、callable、
hash、hasattr 与 literal-pattern value 模块改用显式宿主协作协议；保持 class/interface dispatch、classinfo、hash
summary、literal matching 和 ownership 边界。目标 BasedPyright `0 errors / 53 warnings`、Ruff/compileall、完整
TypeFlow `2129 passed / 383 subtests` 与 coding-standard strict `876 modules / 0 findings` 通过；TypeFlow 静态
快照为 `2656 errors / 11466 warnings`。StopIteration carrier、adapter/tools/composition-root 及最终 ABI/LLJIT/
native 门禁仍待处理。
2026-09-30 完成 PRE-002 expression inference host contract：表达式总入口改用显式宿主协作契约，覆盖
call/method、literal、reference/lvalue、pattern、index、star-argument 和 allocation 边界；保持表达式分派与
环境传播行为。目标 BasedPyright `0 errors / 110 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为
`3878 errors / 13199 warnings`，其余 TypeFlow/tools/composition-root 及最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 iterable calls host contract：iterable builtin/iterator/reduction 模块改用显式宿主
协作契约，保留 marker、静态事实、ownership 子事实和异常边界。目标 BasedPyright `0 errors / 86 warnings`、
Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；
全目录静态快照为 `3811 errors / 13113 warnings`，其余 TypeFlow/tools/composition-root 及最终 ABI/LLJIT/native
门禁仍待处理。
2026-09-30 完成 PRE-002 tools ownership gate closure：ownership manifest 与 compiler feature ownership 审计
通过，`tests/unit/test_compiler_feature_ownership.py` 为 `2 passed`，composition-root/feature boundary
规则当前无 findings。全仓 coding-standard strict 保持 `876 modules / 0 findings`；但 `tools/` BasedPyright
仍有 `7166 errors / 8916 warnings / 96 files`，该动态脚本类型债务记录为后续人工 review 项，PRE-013
最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 reference assignment host contract：引用赋值模块改用显式宿主协作协议，覆盖
ref/cref 写入、index assignability、lvalue target recovery 与 field/index mutation；保持 ownership、可写性和
effect-parameter 语义。目标 BasedPyright `0 errors / 94 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3679 errors / 12955 warnings`。其余 TypeFlow/tools 类型债务、composition-root owner 迁移和 PRE-013
最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 field assignment host contract：字段/索引赋值模块改用显式宿主协作协议，覆盖
storage、expected value、静态容器事实和 parameter write fact 边界；保持 slice/index assignability 与
mutation 语义。目标 BasedPyright `0 errors / 81 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3614 errors / 12882 warnings`。其余 TypeFlow/tools/composition-root 与 PRE-013 最终 ABI/LLJIT/native
门禁仍待处理。
2026-09-30 完成 PRE-002 method values host contract：method receiver/type-object/generic dispatch 模块改用
显式宿主协作协议，覆盖 summary、参数补全和 readonly mutation 边界；保持 method layer 与 interface fallback
语义。目标 BasedPyright `0 errors / 60 warnings`、Ruff/compileall、coding-standard strict `876 modules /
0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3550 errors / 12789 warnings`。其余 TypeFlow/tools/composition-root 与 PRE-013 最终门禁仍待处理。
2026-09-30 完成 PRE-002 builtin call effects host contract：builtin call effect 模块改用显式宿主协作协议，
覆盖 iterable consumption、StopIteration prefix、summary 与 unknown external call 边界；保持 ownership 和
zero-cost EH 语义。目标 BasedPyright `0 errors / 59 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3487 errors / 12698 warnings`。其余 TypeFlow/tools/composition-root 与 PRE-013 最终门禁仍待处理。
2026-09-30 完成 PRE-002 builtin method effects host contract：builtin method effect 模块改用显式宿主协作协议，
覆盖 mutation/read、method-layer、iterable consumption、summary 和 dictionary boundary；保持 StopIteration、
ownership 与静态 facts 语义。目标 BasedPyright `0 errors / 60 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3424 errors / 12600 warnings`。其余 TypeFlow/tools/composition-root 与 PRE-013 最终门禁仍待处理。
2026-09-30 完成 PRE-002 callable StopIteration host contract：callable StopIteration 风险模块改用显式宿主
协作协议，覆盖 method/invoke、lambda、type-object constructor 与显式 raise 扫描；保持 zero-cost EH 风险
语义。目标 BasedPyright `0 errors / 71 warnings`、Ruff/compileall、coding-standard strict `876 modules /
0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3361 errors / 12472 warnings`。其余 TypeFlow/tools/composition-root 与 PRE-013 最终门禁仍待处理。
2026-09-30 完成 PRE-002 summary binding host contract：summary binding/delete 模块改用显式宿主协作协议，
覆盖 global/captured write、field/index delete、static fact 和 deleted-region 物化；保持 ownership、cleanup
与 maybe-delete 语义。目标 BasedPyright `0 errors / 62 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3298 errors / 12372 warnings`。其余 TypeFlow/tools/composition-root 与 PRE-013 最终门禁仍待处理。
2026-09-30 完成 PRE-013 collaborator contract formatting gate：修复新增宿主 Protocol 的 6 条超长行，
全仓 coding-standard strict 恢复为 `876 modules / 0 findings`，ownership audit 保持通过；无运行时或 ABI 变化。
随后修复 container constructors Protocol 的 2 条超长行，规范门禁继续保持全绿。
2026-09-30 完成 PRE-002 binding facts host contract：binding refinement/effect fact 模块改用显式宿主协作协议，
覆盖 runtime type/hasattr、parameter mutation/escape/delete 与 nested field/index 记录；保持 TypeEnv、ownership
和 cleanup 语义。目标 BasedPyright `0 errors / 67 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3236 errors / 12258 warnings`。其余 TypeFlow/tools/composition-root 与 PRE-013 最终门禁仍待处理。
2026-09-30 完成 PRE-002 named call effects host contract：named/external/type-object call effect 模块改用
显式宿主协作协议，覆盖 callback invoke、summary/StopIteration、escape 与 deleted-region 边界；保持 keyword
normalization 和 cleanup 语义。目标 BasedPyright `0 errors / 60 warnings`、Ruff/compileall、coding-standard
strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3175 errors / 12177 warnings`。其余 TypeFlow/tools/composition-root 与 PRE-013 最终门禁仍待处理。
2026-09-30 完成 PRE-002 container constructors host contract：容器构造器模块改用显式宿主协作协议，覆盖
list/set/tuple/dict、静态 entries、dynamic sized expansion 与 ownership facts；保持 hashable、常量和
contained-object 语义。目标 BasedPyright `0 errors / 61 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3116 errors / 12088 warnings`。其余 TypeFlow/tools/composition-root 与 PRE-013 最终门禁仍待处理。
2026-09-30 完成 PRE-002 access conditions host contract：access condition 模块改用显式宿主协作协议，覆盖
field/index/deref 的 isinstance、type-is、hasattr 与 callable refinement；保持环境收窄、static facts 和
ref/lvalue 写回语义。目标 BasedPyright `0 errors / 77 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3058 errors / 11961 warnings`。其余 TypeFlow/tools/composition-root 与 PRE-013 最终门禁仍待处理。
2026-09-30 完成 PRE-002 binary effects host contract：binary/membership effect 模块改用显式宿主协作协议，
覆盖 overload、sequence/iterator cursor、StopIteration 与 unknown external 边界；保持 ownership 与 zero-cost
EH 语义。目标 BasedPyright `0 errors / 51 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；TypeFlow 全目录静态快照降至
`3000 errors / 11880 warnings`。其余 TypeFlow/tools/composition-root 与 PRE-013 最终门禁仍待处理。
2026-09-30 完成 PRE-002 primitive methods host contract：primitive/operator、dict type-object、container 与
iterator constructor 模块改用显式宿主契约，保留 numeric 检查、静态 entries、range/len 和 lazy-effect 边界。
目标 BasedPyright `0 errors / 76 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings`
与 TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为 `3744 errors / 13025 warnings`，其余
TypeFlow/tools/composition-root 及最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 dict/index values host contract：slice/index 分派、静态 list/tuple/dict facts、
dynamic dict marker 与 popitem tuple 模块改用显式宿主协作协议；保持容器索引错误、静态 key 匹配、引用读取、
ownership 与 local-ref 语义。目标 BasedPyright `0 errors / 49 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照降至
`1883 errors / 10380 warnings`。此前暂缓的 `typeflow/`、`tools/` 已恢复纳入范围；adapter、StopIteration
carrier、tools 其余静态债务、composition-root 和最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 StopIteration carrier host contract：carrier/edge 风险传播、条件与表达式扫描、
len/next、sequence assignment 与 summary effect 应用模块改用显式宿主协作协议；保持 StopIteration 风险保守性、
prefix effect、iterator cursor、summary ownership 与 zero-cost EH 语义。目标 BasedPyright `0 errors / 116 warnings`、
Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；
全目录静态快照降至 `1835 errors / 10405 warnings`。adapter、tools 其余静态债务、composition-root 和最终
ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 iterable builtins host contract：min/max、map/filter、zip、iter、enumerate 与 bool
reduction 的 expected annotation 推导模块改用显式宿主协作协议，并收紧 keyword expected map 类型；保持 builtin
参数布局、泛型元素推导、callable signature 与 iterable ownership 语义。目标 BasedPyright `0 errors / 38 warnings`、
Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；
全目录静态快照降至 `1793 errors / 10264 warnings`。adapter、tools 其余静态债务、composition-root 和最终
ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 sequence values host contract：静态 tuple/list/dict entries、prefix tail child facts、
sequence `__getitem__` 推导与 StopIteration/summary effects 模块改用显式宿主协作协议，并收紧 prefix ownership
fact 的字符串边界；保持 index dispatch、容器常量、引用读取、contained-object 与 summary cleanup 语义。目标
BasedPyright `0 errors / 95 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与
TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照降至 `1757 errors / 10212 warnings`。adapter、tools
其余静态债务、composition-root 和最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 symbol resolution host contract：函数/模块查找、import alias、type alias、annotation
visibility、vref/interface bounds 与 inheritance validation 模块改用显式宿主协作协议，并收紧 wildcard import 与
current-module 状态边界；保持符号可见性、别名解析、generic class closure 与模块依赖语义。目标 BasedPyright
`0 errors / 71 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow
`2129 passed / 383 subtests` 通过；全目录静态快照降至 `1578 errors / 9924 warnings`。adapter、tools 其余静态债务、
composition-root 和最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 builtin calls host contract：primitive/type/print/dict/container constructor expected
annotations、callable parameter projection 与 class `__bool__`/`__str__` overload 模块改用显式宿主协作协议，并
收紧 expected layout 返回类型；保持 builtin 参数布局、constructor dispatch、overload 选择与 ownership 语义。目标
BasedPyright `0 errors / 57 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与
TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照降至 `1536 errors / 9853 warnings`。adapter、tools 其余
静态债务、composition-root 和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 type-object builtins host contract：type-object constructor、str overload、class dispatch、
len metadata 与 iterator static facts 模块改用显式宿主协作协议；保持 primitive/class construction、interface dispatch、
静态容器长度、iterator child facts 与 summary ownership 语义。目标 BasedPyright `0 errors / 64 warnings`、Ruff/
compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；全目录
静态快照降至 `1716 errors / 10134 warnings`。adapter、tools 其余静态债务、composition-root 和最终 ABI/LLJIT/
native 门禁仍待处理。
2026-09-30 完成 PRE-002 expected method call host contract：method receiver expected annotation、generic class
binding、dict/set/str builtin receiver 推导与 method-call effect application 模块改用显式宿主协作协议，并收紧
current-module 状态写回边界；保持 generic inference、method overload、container receiver 与 ownership 语义。目标
BasedPyright `0 errors / 51 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与
TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照降至 `1672 errors / 10052 warnings`。adapter、tools
其余静态债务、composition-root 和最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 lvalue cleanup host contract：field/index lvalue 写回、delete/escape、for binding、
iterator element ownership 与 tuple target 分发模块改用显式宿主协作协议；保持 deleted-slot、parameter child-delete、
escape、local-ref/contained-object 与 cleanup 语义。目标 BasedPyright `0 errors / 69 warnings`、Ruff/compileall、
coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照降至
`1494 errors / 9798 warnings`。adapter、tools 其余静态债务、composition-root 和最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 method dispatch host contract：interface slot 调用、hard/soft interface annotation
substitution、field storage、slice field value 与 class MRO method lookup 模块改用显式宿主协作协议；保持接口
dispatch、generic substitution、readonly builtin method、field ABI 与 summary ownership 语义。目标 BasedPyright
`0 errors / 49 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与 TypeFlow `2129 passed /
383 subtests` 通过；全目录静态快照降至 `1452 errors / 9725 warnings`。adapter、tools 其余静态债务、composition-root
和最终 ABI/LLJIT/native 门禁仍待处理。
2026-09-30 完成 PRE-002 class patterns host contract：tuple/class pattern、typeof equality/identity、field/index/deref
refinement 与 type-object target narrowing 模块改用显式宿主协作协议；保持模式匹配、环境分支收窄、静态 index facts
与 ref/lvalue ownership 语义。目标 BasedPyright `0 errors / 56 warnings`、Ruff/compileall、coding-standard strict
`876 modules / 0 findings` 与 TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照降至 `1624 errors / 9980 warnings`。
adapter、tools 其余静态债务、composition-root 和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 tools compiler-gate CLI payload contract：为 gate summary payload 增加显式映射收窄，
消除动态 `object` 访问和静态循环导入告警；保持 CLI 参数、summary 输出、失败回传与 gate 执行顺序不变。目标
BasedPyright `0 errors / 44 warnings`、compileall、Ruff、coding-standard strict `876 modules / 0 findings` 与
ownership audit 通过。tools 编号分片、reader/prepare/verify 长职责、adapter 动态类型债务、composition-root 和
PRE-013 最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 iterator/unpack host contract：iterator cursor/StopIteration、star/kwstar unpack、静态
tuple/list/dict entries、lvalue 写回与 lazy iterator effects 模块改用显式宿主协作协议，并收紧 current-module、
storage type 与 keyword unpack 返回类型边界；保持 iterator ownership、参数展开、cleanup 与异常语义。目标
BasedPyright `0 errors / 57 warnings`、Ruff/compileall、coding-standard strict `876 modules / 0 findings` 与
TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照降至 `1408 errors / 9663 warnings`。adapter、tools
其余静态债务、composition-root、长函数和 PRE-013 最终 ABI/LLJIT/native 门禁仍待处理。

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

2026-09-30 完成 PRE-002 static operators constant contract：`engine_static_operators.py` 建立显式宿主协作协议，并
将跨类型静态比较收窄到明确的 numeric/string 常量分支；保持 unary/binary overload、tuple ordering、equality 和
division/error 语义。目标 BasedPyright `0 errors / 42 warnings`、compileall/Ruff 通过，完整 TypeFlow `2129 passed /
383 subtests`；全目录静态快照降至 `962 errors / 9131 warnings`。adapter/tools 其余库存、composition-root、长函数
和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-002 declared-effects host contract：`engine_declared_effects.py` 改用显式宿主协作协议，覆盖
声明式 return/field/index/global effect metadata 解析、字段路径识别与参数索引映射；补齐 Return 无值分支，保持
effect ownership、字段路径和外部 summary 语义。目标 BasedPyright `0 errors / 50 warnings`、compileall/Ruff 通过，
完整 TypeFlow `2129 passed / 383 subtests`；全目录静态快照降至 `1256 errors / 9456 warnings`。static operators 数值
常量契约、adapter/tools 其余库存、composition-root、长函数和 PRE-013 最终门禁仍待完成。

2026-09-30 完成 PRE-013 hand-written Ruff closure：修复 `cyc/_main_dependencies.py` 与
`typeflow/engine_reference_values.py` 的导入排序；生成的 `cyc/grounding/primitive_types.py` 按约束未直接修改。
compileall 通过；排除 ANTLR 与生成 primitive registry 后 Ruff 通过；coding-standard strict `876 modules / 0 findings`、
feature ownership audit `0 findings` 与 ownership 单测 `2 passed`。tools 编号分片/类型库存、adapter 动态边界、
composition-root、长函数及全量 ABI/LLJIT/native 回归仍待处理。

2026-09-30 完成 PRE-002 statement transfer host contract：`typeflow/engine_statement_transfer.py` 建立显式宿主协作
协议，明确 exception edge/payload/handler refinement、module/global declaration、invoke/return transfer 与 expected
annotation 边界；保持 zero-cost EH handler 顺序、payload ownership、声明 storage 与 cleanup 语义。目标 BasedPyright
`0 errors / 60 warnings`、compileall/Ruff、TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为 `518 errors /
8573 warnings`。adapter、tools 其余库存、composition-root、长函数和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 summary materialization host contract：`typeflow/engine_summary_materialization.py` 建立显式
宿主协作协议，明确 summary return 的 field/index/deref/contained materialization、static container fact 更新与路径
识别边界；补齐无值 `Return` 的安全分支，保持 summary ownership、field/index facts、deletion 与 cleanup 语义。目标
BasedPyright `0 errors / 46 warnings`、compileall/Ruff、TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为
`561 errors / 8613 warnings`。adapter、tools 其余库存、composition-root、长函数和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 function specialization host contract：`typeflow/engine_function_specialization.py` 建立显式
宿主协作协议，明确 generic binding、declared metadata substitution、ref upcast、empty-dict coercion 与 dataclass
IR annotation rewrite 边界；保持 `current_module`、specialization、generic bounds、reference ownership 与 declared
effect 语义。目标 BasedPyright `0 errors / 66 warnings`、compileall/Ruff、TypeFlow `2129 passed / 383 subtests` 通过；
全目录静态快照为 `604 errors / 8674 warnings`。adapter、tools 其余库存、composition-root、长函数和最终 ABI/LLJIT/native
门禁仍待处理。

2026-09-30 完成 PRE-002 function keys host contract：`typeflow/engine_function_keys.py` 建立显式宿主协作协议，明确
function registration、storage/static specialization key、generic binding、cref autobind 与 declared-storage
coercion 边界；保持 `current_module`、specialization state、overload、generic 与 reference ownership 语义。目标
BasedPyright `0 errors / 44 warnings`、compileall/Ruff、TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为
`635 errors / 8671 warnings`。adapter、tools 其余库存、composition-root、长函数和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 operators host contract：`typeflow/engine_operators.py` 建立显式宿主协作协议，明确
identity/reference、list/tuple concat、binary overload、pointer arithmetic、lambda capture escape 与 child-delete
path 边界；保留 `_next_container_site` 状态生命周期，不改变 operator、ownership 或 StopIteration effect 语义。目标
BasedPyright `0 errors / 54 warnings`、compileall/Ruff、TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为
`667 errors / 8717 warnings`。adapter、tools 其余库存、composition-root、长函数和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 assignment/expected host contract：`typeflow/engine_assignment_and_expected.py` 建立显式宿主
协作协议，明确 assignment/tuple target、expected annotation、variant/typeof/unary/binop 反推、global/nonlocal 与
move/field 写回边界；补齐未解析 exception annotation 的 unknown 分支，保持 assignment、borrow/ownership、tuple facts
与 diagnostic 语义。目标 BasedPyright `0 errors / 61 warnings`、compileall/Ruff、TypeFlow `2129 passed / 383 subtests`
通过；全目录静态快照为 `705 errors / 8785 warnings`。adapter、tools 其余库存、composition-root、长函数和最终
ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 field values host contract：`typeflow/engine_field_values.py` 建立显式宿主协作协议，明确
module/class field、contained field、module namespace 与 method-call surface value 边界；保持 deleted/moved/deallocated
checks、field facts、method overload 与 ownership 语义。目标 BasedPyright `0 errors / 38 warnings`、compileall/Ruff、
TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为 `743 errors / 8842 warnings`。adapter、tools 其余库存、
composition-root、长函数和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 static membership effects host contract：`typeflow/engine_static_membership_effects.py` 建立
显式宿主协作协议，明确 lazy iterator static membership/bool reduction、pending/stop batches 与 iterator metadata
写回边界；保持 StopIteration、lazy cursor、payload ownership 与 cleanup 语义。目标 BasedPyright `0 errors / 29 warnings`、
compileall/Ruff、TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为 `780 errors / 8895 warnings`。adapter、
tools 其余库存、composition-root、长函数和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 收口 PRE-002 literal/pattern host contract：`typeflow/engine_literals_and_patterns.py` 增加最小
`_LiteralPatternHost` 协作协议，覆盖模式绑定、literal 构造、静态容器 facts 和 hashability 检查；不改变语法
单元行为、常量折叠、类型收窄、payload ownership 或 cleanup。目标 Ruff、BasedPyright `0 errors / 65 warnings`、
TypeFlow `2129 passed / 383 subtests` 通过，提交 `b25da5d0`。全目录 TypeFlow 静态快照为 `21 errors / 8004 warnings`；
composition-root 协议 self 绑定、reporting 导入环、tools/长函数和最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 PRE-002 value metadata domain：将 `LazyIteratorEffect`、抽象值常量和确定性枚举迁入
`typeflow/value_metadata.py`，`value_domain.py` 仅保留兼容导出，解除抽象值/值运算导入环；lazy-iterator
边界显式收窄 opaque payload。BasedPyright `typeflow` 已为 `0 errors / 7947 warnings`，Ruff、compileall 与
TypeFlow `2163 passed / 587 subtests` 通过，提交 `8324724c`。其余 composition-root、tools、长函数与最终
ABI/LLJIT/native 门禁仍保持未完成记录。

2026-09-30 完成 PRE-001 handwritten coding-standard closure：对 TypeFlow adapter、engine API 和 reporting
contract 的新增/迁移代码执行安全格式化并补齐 Protocol Docstring；全仓手写 Python strict coding-standard
为 `881 modules / 0 findings`，提交 `5e05be23`。BasedPyright warnings、composition-root、长职责拆分和
最终 ABI/LLJIT/native 验证仍按待办记录。

2026-09-30 完成 PRE-002 engine API/reporting contract：新增 `typeflow/engine_api.py` 窄入口契约，fixture、
incremental session 和 HIR reporting 改为消费公开分析 API；reporting 结果模型与类型关系实现分别拆到
`reporting_models.py`、`reporting_type_relation.py`，不改变语义 HIR 报告或 TypeFlow 行为。相关测试
`2163 passed / 587 subtests`、Ruff、compileall 通过；全目录 BasedPyright 当前 `2 errors / 7951 warnings`，
剩余仅为 `abstract_value` 与 value-domain/operations 的导入环，仍记录为未完成结构债务。

2026-09-30 完成 PRE-002 static membership host contract：`typeflow/engine_static_membership.py` 建立显式宿主协作协议，
明确 tuple/list/set/dict/iterator 静态 membership、动态 key marker、类型重叠与常量结果边界；保持未知值三态结果、
容器事实与 key/value ownership。目标 BasedPyright `0 errors / 60 warnings`、compileall/Ruff、TypeFlow
`2129 passed / 383 subtests` 通过；全目录静态快照为 `811 errors / 8937 warnings`。adapter、tools 其余库存、
composition-root、长函数和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 slice values host contract：`typeflow/engine_slice_values.py` 建立显式宿主协作协议，明确
sequence protocol effects、slice result/access、static prefix facts 与 ref/contained-object metadata 边界；保持
切片边界、容器 ownership、StopIteration 与 summary cleanup 语义。目标 BasedPyright `0 errors / 50 warnings`、
compileall/Ruff、TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为 `844 errors / 8977 warnings`。adapter、
tools 其余库存、composition-root、长函数和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 sequence assignment host contract：`typeflow/engine_sequence_assignment.py` 建立显式宿主
协作协议，明确 sequence set/get dispatch、prepared summary、mapped lvalue target 与 ref-return 写回边界；保持
lvalue ownership、静态 container facts、StopIteration 与 cleanup 语义。目标 BasedPyright `0 errors / 57 warnings`、
compileall/Ruff、TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为 `883 errors / 9028 warnings`。adapter、
tools 其余库存、composition-root、长函数和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 unary/membership host contract：`typeflow/engine_unary_membership.py` 建立显式宿主协作协议，
明确 unary/dunder effect、class operator summary 与 membership type/hash/static-result 边界；保持 operator dispatch、
StopIteration、hashability、payload ownership 与 cleanup 语义。目标 BasedPyright `0 errors / 42 warnings`、
compileall/Ruff、TypeFlow `2129 passed / 383 subtests` 通过；全目录静态快照为 `922 errors / 9084 warnings`。adapter、
tools 其余库存、composition-root、长函数和最终 ABI/LLJIT/native 门禁仍待处理。

2026-09-30 完成 PRE-002 reporting type-relation ownership closure：移除 reporting facade 内重复的类型关系算法，统一
从 `reporting_type_relation.py` 导出 `SemanticHIRTypeRelation`，保持既有公开导入路径和子类型判定行为。目标模块
compileall、Ruff、BasedPyright `0 errors / 7 warnings` 通过；相关 TypeFlow 测试 `2163 passed / 587 subtests` 通过。
该批次仅收口结构重复；全量 BasedPyright、composition-root、长函数与最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 补齐 PRE-004 vref HIR metadata boundary：新增 `required_mir_var_hir_type`，让 vref container-boundary、
static/type-object dispatch 与动态 call 共享必需 HIR type contract；`LLVMCodeGen` 与 vref 目标 BasedPyright 均为
`0 errors`，Ruff/compileall、compiler coding-standard `519 modules / 0 findings` 和 vref `234 passed / 42 subtests`
通过。其余 tools/static、composition-root、长函数及最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 vref 收口后静态复采样：排除 ANTLR 生成代码的手写 Python 为 `883 files / 11639 errors / 27945 warnings`，
较前一快照减少 201 errors 与 303 warnings；剩余库存定位在 tools gate 动态 state、numeric codegen 与少数 compiler
fragments，不能宣称全仓静态或最终 ABI/LLJIT/native 门禁完成。

2026-09-30 完成 PRE-004 vref codegen contract closure：vref lowering 使用显式组合 host contract，MIR destination、HIR
metadata、动态调用参数和 runtime-empty wrapper host 均有窄边界；不改变 vref ABI、ownership、类型检查或动态 dispatch。
目标 compileall、Ruff、BasedPyright `0 errors / 75 warnings`、compiler coding-standard `519 modules / 0 findings` 通过；
vref 单元/结构/集成测试 `234 passed / 42 subtests`。tools gate、composition-root、长函数和最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 收口范围冻结：已完成并提交的语法单元边界重构集中在 TypeFlow host contracts、reporting ownership 和 vref
HIR metadata/codegen contract。剩余工具 gate 动态状态、numeric/adapter fragments、composition-root 解耦、大模块/长函数、
PRE-011 动态访问以及 PRE-013 全量 ABI/LLJIT/native 验证均已登记为未完成项；因此本审计不宣称满足全仓静态或最终门禁，
同时确认未修改 ANTLR/registry 等生成产物和 `lljit/` 子模块。

2026-09-30 完成 compiler gate state contract：新增 `CompilerGateState`，将 57 个 gate 分片和 runtime facade 的
共享状态从裸 `object` 收窄为显式增量状态边界，并以窄协议处理 ABI 描述与 opaque LLVM value。目标 compileall、Ruff、
BasedPyright `0 errors`、coding-standard `882 modules / 0 findings` 通过；gate 单测 `92 passed / 745 subtests`，
3 个既有 callable-storage source-guard 布尔证据失败已单独记录。全仓手写静态仍为 `884 files / 4628 errors / 27854 warnings`，
不宣称 PRE-013 或 composition-root 全量完成。

2026-09-30 完成 container slice cleanup host contract：list slice replacement cleanup 以显式组合协议声明
container cleanup 与 IR builder 能力，recursive callable-storage metadata 在 codegen 边界窄化；正向、反向及扩展
切片的析构顺序、ownership 和 LLVM ABI 均保持不变。目标 compileall、Ruff、BasedPyright `0 errors / 12 warnings`，
相关 callable-storage/container integration `13 passed`。全仓静态告警、composition-root、长函数及 PRE-013
ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 class layout host contract：`classes.py` 通过独立 `class_codegen_host` 声明 HIR class map、
callable-storage metadata、field layout 与 LLVM type provider，LLVM composition root 仅在调用边界适配；class value、
field ownership 与 ABI 保持不变。目标 BasedPyright `0 errors / 1 warning`，Ruff/compileall、compiler coding-standard
`521 modules / 0 findings` 与 class value/field assignment 精准集成 `26 passed` 通过。其余 codegen 大模块及 PRE-013
最终门禁仍未完成。

2026-09-30 完成 dict instruction dispatch host contract：`DictContainerHost` 以显式 stub 声明 dict dispatch、value
retain 与 destructor 协作边界，使 dict fragment 不再依赖未声明的开放式 composition-root 成员；dict metadata、payload
ownership、cleanup 顺序与 runtime ABI 保持不变。目标 BasedPyright `0 errors / 6 warnings`、Ruff、compileall 与
dict structure `6 passed / 8 subtests` 通过。其余 codegen 大模块、EH/vref 静态库存、composition-root 完整迁移及
PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 EH/set/vref table host contract completion：EH invoke/throw/personality、set dispatch/element retain、
以及 vref type-object/vtable/manifest/witness index fragments 均补齐显式 host provider；不改变 zero-cost EH、set
ownership、vref table ABI 或 native IR。相关 7 个模块 BasedPyright `0 errors`，Ruff/compileall 与 structure tests
`18 passed / 28 subtests` 通过。numeric/objects/externs/inline_builtins、composition-root 签名统一、长函数及
PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 extern declaration host contract：`ExternDeclCodegenHost` 明确 primitive type mapping、runtime symbol
declaration 与 memory/container/EH extern provider，保持外部符号、函数签名和 native ABI 不变。目标 BasedPyright
`0 errors / 39 warnings`、Ruff/compileall 通过。numeric/objects/inline_builtins、composition-root 签名统一、长函数
及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 收口快照：compiler coding-standard strict 为 `522 modules / 0 findings`；codegen BasedPyright 为
`383 errors / 1275 warnings`，剩余错误仅集中在 `numeric.py`、`objects.py`、`inline_builtins.py` 和 `llvm_gen.py`。
这些高耦合库存本轮暂缓，避免改变数值/对象/inline ABI；TypeFlow/tools、完整 composition-root 解耦、长函数及
PRE-013 最终 compile/test、ABI、LLJIT/native 门禁仍明确未完成。

2026-09-30 完成 global declaration host contract：`globals.py` 通过独立 `global_codegen_host` 声明 global cache、
callable-storage ABI、tuple layout 与 initializer/linkage provider，LLVM composition root 仅在调用边界适配；global
初始化、读取与 ABI 保持不变。目标 BasedPyright `0 errors / 0 warnings`，Ruff/compileall、compiler coding-standard
`520 modules / 0 findings` 与精准集成 `3 passed` 通过。其余 codegen 大模块及 PRE-013 最终门禁仍未完成。

2026-09-30 完成 container dispatcher host contract：`containers.py` 在 dispatcher 边界显式收窄为既有
list/dict/set/cleanup host contracts，并复用 cleanup operand/metadata 解析；metadata projection、操作顺序与 runtime
ABI 保持不变。目标 BasedPyright `0 errors / 3 warnings`，Ruff/compileall 与精准测试 `22 passed / 26 subtests`
通过。numeric/objects/externs 大模块及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 vref wrapper and array-retain boundaries：wrapper builder 的组合根字段、cache function value 调用
边界与 direct array retain 的 callable-storage ABI 参数均已显式声明；wrapper、array ownership 与 ABI 保持不变。
vref wrapper structure `8 passed / 16 subtests`，目标 BasedPyright 错误清零，Ruff/compileall 与 compiler
coding-standard `519 modules / 0 findings` 通过。大模块静态库存及 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 residual codegen host contracts：Container cleanup composition root、dict runtime set、vref
result-layout field projection 与 wrapper builder 均补齐静态 host 边界；container/vref ownership、cleanup 与 ABI 不变。
相关 structure tests `30 passed / 64 subtests`，目标 BasedPyright 错误清零，Ruff/compileall 与 compiler
coding-standard `519 modules / 0 findings` 通过。numeric/objects/externs 大模块及 PRE-013 最终门禁仍未完成。

2026-09-30 完成 EH catch field host contract：EH host stub 声明 caught-message value 与 `i8`/`i64` 能力，统一
catch/payload 字段读取 fragment 的静态宿主边界；begin/end catch、payload/message ownership 与 exception-state ABI
保持不变。目标 BasedPyright `0 errors / 5 warnings`、Ruff、compileall、EH structure `4 passed`。zero-cost EH 全量
integration、其余 EH fragment 和 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 function codegen host MRO closure：`FunctionCodegenHost` 作为 runtime-empty host 接入
`FunctionCodegenMixin` 的 composition root，host stub 补齐 terminator helper 协作方法；return、branch、trap、EH
发射逻辑及 ABI 不变。结构测试 `6 passed / 7 subtests`，目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall
与 compiler coding-standard `519 modules / 0 findings` 通过。numeric/objects/externs 静态库存及 PRE-013 最终
ABI/LLJIT/native 门禁仍未完成。

2026-09-30 完成 function host static composition boundary：运行时 MRO 继续包含空 `FunctionCodegenHost`，静态
composition root 不再直接继承其 Protocol；function fragments 的显式 host contract、function ABI 和 terminator
行为保持不变。结构测试 `6 passed / 7 subtests`，LLVM root 静态错误由 40 降至 35；其余 Vref/cleanup protocol
冲突、numeric/objects/inline_builtins、TypeFlow/tools、长函数与 PRE-013 门禁仍未完成。

2026-09-30 vref/root adapter 收口：vref lowering fragments 的 capability 通过独立 `VrefCodegenHost` 声明，组合根
使用 runtime-empty marker，并在 extern/function/EH/value/vref dispatcher 调用处显式适配窄 host view。该批次未改动
语法生成物、vref table ABI、payload ownership、zero-cost EH 或 native IR 边界；vref `0 errors / 88 warnings`，LLVM
root 仍保留 25 个签名冲突，作为后续 composition-root 待办。

2026-09-30 composition-root 收口复核：numeric/object/inline builtin dispatch 已使用显式 host contract；call、cleanup、
variant 的静态签名与 IR provider 对齐，`LLVMCodeGen` 通过 `ABC` 作为动态 mixin 根。该批次未修改语法生成物、HIR/MIR
语义、zero-cost EH、payload ownership 或 native ABI。compiler coding-standard `525 modules / 0 findings`，codegen
BasedPyright `0 errors / 754 warnings`，Ruff/compileall 通过，相关精准测试 `63 passed / 57 subtests`。warnings 与
TypeFlow/tools、长函数、PRE-013 最终 ABI/LLJIT/native 验证继续列为待办。

2026-09-30 TypeFlow report 边界复核：`tools/json_contracts.py` 统一 report 的 JSON 容器类型，CLI/core/summary 与 gate
runtime 已消除该批次的静态 errors；报告 schema、错误传播与 worker timeout 保持兼容。相关测试 `38 passed`，tools
剩余 71 条静态 errors、LLJIT/native 门禁和长函数仍未完成。

2026-09-30 tools 静态边界复核：gate JSON、Fibonacci schema、TypeFlow report worker 与 MIR/HIR visitor 已统一显式
类型边界；行为、错误传播和 gate 证据结构保持不变。相关精准测试 `31 passed / 20 subtests`，全仓 coding-standard
`888 modules / 0 findings`；tools 剩余 99 条静态错误、LLJIT/native 门禁和长函数仍列为未完成。

2026-09-30 tools/LLJIT contract closure：producer/status/inventory/surface 与 exception ABI audit 工具完成 JSON
容器边界收窄，compiler primitive/exception/lifecycle schema 及 MIR lowering audit 增加显式协作协议；没有修改
ANTLR/生成文件、HIR/MIR 语义、zero-cost EH、payload ownership 或 LLJIT/native ABI。验证：coding-standard strict
`889/0`、tools BasedPyright error level `0`、compileall/Ruff、feature ownership `passed`，精准测试 `42 passed /
25 subtests` 和 `2 passed`。剩余拆分、composition-root 完整解耦、长函数与最终全量/ABI/LLJIT/native 门禁继续列为
未完成。
2026-10-01 PRE-002 MIR call-expression host closure：call expression 语法单元通过静态 `ExpressionLoweringContext` contract 收敛 constructor、
builtin、grounded call、callable-storage 与 zero-cost unwind 协作；未修改 ANTLR/generated source，`unpack_temporaries` 只做 `HirVarDecl`
narrowing，运行时 MRO、ownership、cleanup、EH 与 ABI 保持不变。目标 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership
通过；call/constructor/EH `164 passed / 30 subtests`，exception integration `282 passed / 35 subtests`；MIR `1,335 -> 1,279 errors`，剩余
MIR composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。

2026-10-01 MIR control-flow static condition closure：静态条件与 `isinstance` 类型关系分析已从
`cyc/mir/control_flow.py` 提取到独立模块，并以窄 `ControlFlowStaticConditionHost` 读取类型查询能力；语法生成物、
HIR 语义、MIR 指令、zero-cost EH、payload ownership 与 native ABI 均未改变。新模块 `0 errors / 0 warnings`，
MIR EH `143 passed`、exception integration `282 passed / 35 subtests`、scope 精准 `3 passed`。该批次仅完成真实
职责闭包的一部分，剩余大模块、composition-root 全量迁移和最终门禁继续保留。

2026-10-01 MIR control-flow threshold closure：range 常量方向和 variant-union 预声明去重已迁为无状态查询，
scalar/range lowering 不再经由 composition-root 私有方法取值；`control_flow.py` 降至 490 行并保留真正的
branch/loop/cleanup 编排职责。MirLowerer root BasedPyright `0/0`，range `2 passed`、scope `3 passed`、MIR EH
`143 passed`，未修改 HIR 语义、MIR opcode、zero-cost EH、payload ownership 或 native ABI。

2026-10-01 HIR match builder closure：match/case 及 tuple/class 嵌套模式构造已从
`cyc/hir/builder_statements.py` 提取至 `cyc/hir/builder_match_statements.py`，通过窄 visitor contract 读取
ANTLR context；模式节点、绑定顺序与 guard 语义保持不变。新模块 `0 errors / 0 warnings`，scope match `130 passed`，
coding-standard `891/0`，原 builder 降至 421 行；其他 HIR builder 职责与最终门禁继续列为未完成。

2026-10-01 HIR module loading setup/post-analysis closure：HIR 模块加载已按真实职责拆出 builtin/入口/来源/签名设置、
TypeFlow bootstrap/报告闭包/全局初始化后分析和独立错误类型；`load_semantic_hir`、`inject_builtins`、递归 import、cache
key 与语义阶段顺序保持不变。`modules.py` 由 647 行降至 455 行；四个模块 BasedPyright `0/0`、Ruff/compileall、
coding-standard `894/0`、module/import `7 passed`、TypeFlow bridge `39 passed`，feature ownership passed。typed load
session、cache/import graph 生命周期仍是后续拆分项，不能把本批次记录解释为全部 HIR module loader 已完成。

2026-10-01 HIR expression constructor/reference closure：new/array/generic/variant constructor、runtime type-query
和 ref/cref/vref/unsafe-cast 的语法构造已从 `builder_expressions.py` 拆出；ANTLR 访问顺序、HIR 节点形状与错误行为
保持不变。主模块 619→477 行，三个模块 Ruff/compileall/coding-standard `897/0`，scope/container `102 passed`，
feature ownership passed；trailer/argument/assignment 与其他 grammar family 仍由后续批次处理。

2026-10-01 exception try callable path closure：try 前 callable storage 的递归路径搜索已独立为
`cyc/mir/exception_try_callable_path.py`，只消费异常 flow host 的语句更新 contract；if/match/loop/try 的路径复制与
回退语义保持不变。原模块 601→479 行，两个模块 BasedPyright `0/0`，MIR EH/exception integration `425 passed /
35 subtests`；其余异常大模块与最终长门禁继续列为待办。

2026-10-01 最终收口快照：当前分支工作树干净，`compileall`（cyc/typeflow/tools）、TypeFlow/tools BasedPyright
error-level、coding-standard strict `894/0` 与 feature ownership audit 均通过；HIR module/import、match、MIR EH 与
exception integration 精准证据保持有效。剩余完整 composition-root/session 解耦、长函数/动态访问边界及 PRE-013 最终
compiler、ABI、LLJIT/native 长门禁明确保留，不将其误报为语法实现已完成。

2026-10-01 MIR tuple subscript closure：tuple 静态/动态下标与动态 lvalue address dispatch 已从 `tuples.py` 拆出为
`tuple_subscripts.py`，共享 lowering capability 记录于 `tuple_contract.py`；tuple compare、index trap、variant
coercion 和 callable-storage metadata 语义保持不变。原模块 612→351 行，三个模块 BasedPyright `0/0`、Ruff/compileall、
coding-standard `899/0`，tuple integration `59 passed`，feature ownership passed。剩余大模块与最终 ABI/LLJIT/native
门禁仍列为未完成。

2026-10-01 MIR dict-view value materialization closure：dict view key/value materialization、items tuple 构造和
callable-clean target 判断已拆至 `dict_view_values.py`，主 `dict_views.py` 保留 storage/loop orchestration；ownership
flag、callable-storage metadata、cleanup 与 MIR block 语义保持不变。原模块 679→497 行，新模块 BasedPyright `0/0`、
Ruff/compileall、coding-standard `900/0`，dict-view/container 精准回归 `49 passed`，feature ownership passed。剩余
大模块及最终 ABI/LLJIT/native 门禁仍列为未完成。

2026-10-01 MIR array allocation closure：array allocation、placement-array、metadata 和 element-address 阶段已从
`lifetimes.py` 拆至 `lifetime_array_allocations.py`，zero-cost constructor cleanup 与 object/`del` 路径保持原边界；
ownership、callable-storage ABI、placement alias 和异常 cleanup 语义不变。原模块 652→442 行，新模块 BasedPyright `0/0`、
Ruff/compileall、coding-standard `901/0`，array/new/placement 精准回归 `21 passed`，feature ownership passed。剩余
EH cleanup、大模块及最终 ABI/LLJIT/native 门禁继续列为未完成。

2026-10-01 MIR catch loop target proof closure：catch body 中 collection/iterator loop 的 callable proof registration
已拆至 `exception_catch_loop_targets.py`，主分析模块保留路径 context 与 common-proof 合并；clean callable 集合、ownership
和 zero-cost EH fast-path 语义保持不变。原模块 524→380 行，新模块 BasedPyright `0/0`、Ruff/compileall、coding-standard
`902/0`，MIR EH + exception integration `425 passed / 35 subtests`，feature ownership passed。剩余 EH 大模块及最终
ABI/LLJIT/native 门禁继续列为未完成。

2026-10-01 MIR match variant subset closure：variant subset binding 的 tag dispatch、unwrap/rebox 和 merge case 已拆至
`match_variant_subset.py`，主 `match_control_flow.py` 保留 case dispatch、narrowing、pattern binding 与 scope restoration；
variant selection、ownership、callable metadata、trap 和 MIR block 语义保持不变。原模块 775→619 行，新模块 BasedPyright
`0/0`、Ruff/compileall、coding-standard `903/0`，match 精准回归 `132 passed`，feature ownership passed。剩余 match
binding/condition、大型 EH 及最终 ABI/LLJIT/native 门禁继续列为未完成。

2026-10-01 MIR exception-record identity-call closure：exception-record identity call 的单参数 source resolution、
函数 identity-return 判定与 catch alias pair 已独立到 `exception_record_identity_calls.py`；主 analyzer 继续负责
record/container flow。未修改 ANTLR 生成物、HIR grammar、MIR/LLVM ABI、payload ownership 或 zero-cost EH cleanup
边界。两个模块 BasedPyright `0/0`、Ruff/compileall，coding-standard strict `904/0`，feature ownership passed，
MIR EH + exception integration `425 passed / 35 subtests`。剩余非本批次语法单元、大型 facade、composition-root 与
最终 ABI/LLJIT/native 验证继续列入待办。

2026-10-01 MIR payload-borrow return closure：payload ref/ref-container 的直接返回和 const read-only helper 递归判定已
独立到 `exception_payload_borrow_returns.py`，主 solver 继续负责 escape/store/call/mutation 与 alias-flow。未修改 ANTLR
生成物、HIR grammar、MIR/LLVM ABI、payload ownership 或 zero-cost EH cleanup 边界。两个模块 BasedPyright `0/0`、
Ruff/compileall，coding-standard strict `905/0`，feature ownership passed；payload integration `6 passed / 13 subtests`、
codegen EH `23 passed / 38 subtests`、MIR EH + exception integration `425 passed / 35 subtests`。剩余 alias/container flow、
其他异常语法单元、composition-root 与最终 ABI/LLJIT/native 验证继续列入待办。

2026-10-01 MIR try body/catch analysis closure：try body/catch 的 zero-cost EH shape 扫描已独立到
`exception_try_body_catch_analysis.py`，主 facade 继续负责 special-form 选择和 context orchestration。未修改 ANTLR
生成物、HIR grammar、MIR/LLVM ABI、payload ownership 或 cleanup/unwind 边界。两个模块 BasedPyright `0/0`、Ruff/compileall，
coding-standard strict `906/0`，feature ownership passed，MIR EH + exception integration `425 passed / 35 subtests`。
剩余 payload alias/container flow、其他异常语法单元、composition-root 与最终 ABI/LLJIT/native 验证继续列入待办。

2026-10-01 MIR payload-borrow alias-flow closure：payload ref/container alias rebinding、mutation 与 borrowed-container
传播已独立到 `exception_payload_borrow_aliases.py`；主 solver 继续负责 escape/store/call/mutation，返回判定由
`exception_payload_borrow_returns.py` 负责。未修改 ANTLR 生成物、HIR grammar、MIR/LLVM ABI、payload ownership 或
zero-cost EH cleanup 边界。三个模块 BasedPyright `0/0`、Ruff/compileall，coding-standard strict `907/0`，feature
ownership passed；payload integration `6 passed / 13 subtests`、codegen EH `23 passed / 38 subtests`、MIR EH + exception
integration `425 passed / 35 subtests`。其他异常语法单元、composition-root 与最终 ABI/LLJIT/native 验证继续列入待办。

2026-10-01 codegen IR backend type/module contract closure：IR backend 的 type 与 module/function/global 能力已拆为
`ir_backend_type_provider.py`、`ir_backend_module_provider.py`，原 facade 保持兼容 re-export；未修改 ANTLR 生成物、HIR
grammar、MIR/LLVM ABI、native provider surface 或 cache identity。三个模块 BasedPyright `0/0`、Ruff/compileall，
coding-standard strict `909/0`，feature ownership passed，IR factory/native provider structure `14 passed / 32 subtests`。
builder/constant/EH contract、其他 codegen 大模块、composition-root 与最终 ABI/LLJIT/native 验证继续列入待办。

2026-10-01 codegen IR backend narrow contract closure：cache-key、constant 与 zero-cost EH contract 已拆至三个独立
模块，原 `ir_backend_provider.py` 保持兼容 facade。未修改 ANTLR 生成物、HIR grammar、MIR/LLVM ABI、native provider
surface 或 cache identity。四个模块 BasedPyright `0/0`、Ruff/compileall，coding-standard strict `912/0`，feature
ownership passed，IR factory/native provider structure `14 passed / 32 subtests`。builder contract、其他 codegen 大模块、
composition-root 与最终 ABI/LLJIT/native 验证继续列入待办。

2026-10-01 codegen IR backend builder control-flow closure：builder control-flow contract 已拆至
`ir_backend_builder_control_flow.py`，原 `ir_backend_provider.py` 保持兼容 facade。未修改 ANTLR 生成物、HIR grammar、
MIR/LLVM ABI、native provider surface 或 zero-cost EH terminator 语义。两个模块 BasedPyright `0/0`、Ruff/compileall，
coding-standard strict `913/0`，feature ownership passed，IR factory/native provider structure `14 passed / 32 subtests`。
builder 其余 arithmetic/memory contract、其他 codegen 大模块、composition-root 与最终 ABI/LLJIT/native 验证继续列入待办。

2026-10-01 codegen IR backend builder family closure：memory/aggregate/call 与 arithmetic/comparison/cast contract 已拆至
`ir_backend_builder_memory.py`、`ir_backend_builder_arithmetic.py`，原 `ir_backend_provider.py` 仅保留兼容聚合 facade、
完整 provider protocol 和 migration manifest。未修改 ANTLR 生成物、HIR grammar、MIR/LLVM ABI、native provider surface
或 zero-cost EH 语义。三个模块 BasedPyright `0/0`、Ruff/compileall，coding-standard strict `915/0`，feature ownership
passed，IR factory/native provider structure `14 passed / 32 subtests`；剩余 cleanup contract、composition-root 与最终
ABI/LLJIT/native 验证继续列入待办。

2026-10-01 composition-root direct typing snapshot：`TypeInferrer`、`MirLowerer`、`LLVMCodeGen` 直接源文件
BasedPyright 均为 `0 errors / 0 warnings`；运行时 MRO、状态 owner 和完整 session/collaborator 解耦仍按 PRE-004 继续
审查，未将单文件快照当作完整结构完成证据。

2026-10-01 tools MIR/HIR write-audit typing batch：`tools/audit_mir_hir_writes.py` 的 visitor 已补齐 `module_path` 类型与
`NodeVisitor` override 标注；未改变 HIR 语义字段写入白名单、fail-closed 行为或扫描范围。目标 BasedPyright `0/0`、
Ruff/compileall，`test_mir_hir_write_structure.py` `2 passed`，coding-standard `921/0` 通过；tools 余下 Any/unknown
库存继续列为待办。

2026-10-01 compiler feature-ownership CLI contract batch：ownership 审计脚本新增类型化参数解析边界，未改变 manifest、
import-policy violation 或 JSON/退出码契约。目标 BasedPyright `0/0`、Ruff/compileall，`test_compiler_feature_ownership.py`
`2 passed`，coding-standard `921/0` 通过。

2026-10-01 tools ad-hoc audit CLI contract batch：`audit_cyc_adhoc_contracts.py` 的 CLI 参数和 JSON baseline 已通过
`Path`、`bool`、`Mapping[str, object]` 显式边界建模；baseline 规则、输出格式和 fail-closed 行为未变。目标 BasedPyright
`0/0`、Ruff/compileall，`test_cyc_adhoc_audit.py` `6 passed`；tools 其余类型库存继续待处理。

2026-10-01 TypeFlow HIR adapter static host contract batch：九个 adapter 分片静态继承统一 host contract，运行时别名仍为
`object`；Part07 保持窄 marker，`CyHIRAdapter` 运行时 MRO 不包含 Protocol。新增 MRO 结构测试，TypeFlow unit
`2,387 passed / 587 subtests`、adapter/bridge `206 passed`，全量 TypeFlow BasedPyright `0 errors / 7,735 warnings`，
coding-standard `921/0`、目标 Ruff/compileall 通过。未修改 ANTLR/grammar、MIR/LLVM ABI、LLJIT 或生成数据；剩余 TypeFlow
engine/context warning、tools 类型边界和最终 compiler/ABI/LLJIT/native 门禁继续待办。

2026-10-01 MIR exception-record identity-flow closure：identity-preserving statement/branch/match flow、tracked-name
redefine 与 view-only 判定已迁入 `cyc/mir/exception_record_identity_flow.py`；主 analyzer 保留 record use-kind 核心，
显式 mixin 组合保持单向职责边界。未修改 ANTLR/grammar、生成 registry、MIR/LLVM ABI、payload ownership、zero-cost EH
或 `lljit/`；相关 dependency/EH `164 passed / 38 subtests`，coding-standard `920/0`，feature ownership/dependency
audit（556 modules、2,091 edges、0 SCC）通过。剩余 identity/use-kind 核心、EH/cleanup 大模块、composition-root 完整
迁移和 PRE-013 最终 compiler/ABI/LLJIT/native 验证继续待办。

2026-10-01 MIR exception-record use-kind closure：exception record 参数、表达式与调用目标递归 use-kind 判定已迁入
`cyc/mir/exception_record_use_kind.py`；identity-call、identity-flow、use-kind、container-flow 通过显式职责模块组合，
原 facade 降至 179 行。未修改 ANTLR/grammar、生成 registry、MIR/LLVM ABI、payload ownership、zero-cost EH 或 `lljit/`；
相关 dependency/EH `164 passed / 38 subtests`，coding-standard `921/0`，feature ownership/dependency audit（557 modules、
2,097 edges、0 SCC）通过。EH/cleanup 大模块、composition-root 完整迁移和 PRE-013 最终 compiler/ABI/LLJIT/native 验证继续待办。

2026-10-01 MIR exception-record container-flow closure：container-view safe-use、literal/container alias 与参数递归
安全判定已独立到 `exception_record_container_flow.py`，原 analyzer 仅以显式 collaborator 保留 record-use 核心与
兼容委派入口；payload-borrow mixin 改用静态字段契约，移除 `pyright:` 行级抑制。未修改 ANTLR/grammar、MIR/LLVM ABI、
zero-cost EH、payload ownership 或 native provider 边界；相关 MIR dependency/EH `164 passed / 38 subtests`，
coding-standard `919/0`、feature ownership passed。record identity/use-kind 核心、其他 EH/cleanup 大模块、composition-root
与最终 compiler/ABI/LLJIT/native 验证继续待办。

2026-10-01 finally cleanup composition-root closure：finally cleanup lowering/regions 已迁入
`ExceptionTryFinallyFastPathAnalyzer` 的组合根，`exceptions.py` 仅保留 analyzer 导入；zero-cost EH cleanup、landing-pad
和 rethrow/resume 边界未改变。finally/lowering/unwind/record dependency `40 passed / 82 subtests`，目标模块
BasedPyright `0/0`、Ruff/compileall 通过；cleanup contract、其他大模块与最终 ABI/LLJIT/native 验证继续待办。

2026-10-01 当前收口快照：exception-record container flow 与 finally cleanup 组合根已分别在 `3ba7d51d`、`cefeefb7`
提交；compileall、coding-standard `919/0`、TypeFlow/tools BasedPyright `0/0`、feature ownership/dependency audit
（555 modules、2,085 edges、0 SCC）通过。剩余大模块、composition-root session/collaborator、PRE-010/PRE-011 与全量
compiler/ABI/LLJIT/native 验证仍列为未完成，生成代码与 `lljit/` 子模块明确排除。

2026-10-01 composition-root signature/gate alignment：`MirLowerer` 的 host contract 签名冲突已清零，LLVM builder
setter 标注 `@override`；constructor/expression/attribute-call/cleanup/IR factory 结构回归 `50 passed / 116 subtests`。
runtime host 继续保持空 marker 且不进入 lowerer MRO；公开 exception ABI scanner 路径已同步。root 单文件 `0/0` 不代表
完整 session/collaborator 解耦完成，剩余项继续保留。

2026-10-01 long-module inventory refresh：按当前源文件复核并更新计划中的历史行数与状态；dict-view、lifetime、tuple、HIR
builder-expression、try-callable context 的已迁出职责得到当前文件/模块证据支持。exception-record flow、cleanup/EH/variables
及完整 composition-root session/state 仍未宣称完成。

2026-10-01 PRE-013 full-suite probe：全量 `tests/unit` + `tests/integration` 尝试运行约两分钟无输出后中止；不作为
通过证据。IR factory/native provider、MIR EH、exception integration、payload/codegen EH 的窄回归仍有明确通过记录，
全量 compiler/ABI/LLJIT/native 验证继续列入待办。

2026-10-01 HIR closed-interface call contract closure：closed-interface ABI 参数检查、variant coercion 与 class-value
mismatch 已独立到 `call_closed_interface.py`，调用 facade 通过公开 mixin 组合，host `.pyi` 明确声明 runtime escape、
protocol coercion 与 variant boxing 边界。未修改 ANTLR/grammar、HIR node 形状或 ABI 语义；调用结构/interface ABI/scope
semantics `282 passed / 42 subtests`，新模块 BasedPyright `0/0`、Ruff/compileall，coding-standard `916/0`，feature
ownership passed。剩余 call facade、composition-root 与最终 compiler/ABI/LLJIT/native 验证继续待办。

2026-10-01 MIR match binding contract closure：match case binding、narrowed subject、tuple/class/variant storage 与
callable metadata 已独立到 `match_binding_lowering.py`，主 facade 仅保留 dispatch/condition/scope 编排；通过窄 host
protocol 维持单向依赖。未修改 ANTLR/grammar、HIR 节点、variant ABI 或 native 边界；match pattern/variant/EH `152 passed /
17 subtests`，新模块 BasedPyright `0/0`、Ruff/compileall，coding-standard `917/0`，feature ownership passed。剩余
EH/cleanup 大模块、composition-root 与最终 compiler/ABI/LLJIT/native 验证继续列入待办。
2026-10-01 LLVM instruction dispatch collaborator closure：MIR opcode dispatch 已独立到
`llvm_instruction_dispatch.py`，`LLVMCodeGen` facade 仅保留 module/session orchestration，并通过窄 Protocol 连接
vref emitter。未修改 ANTLR/grammar、MIR/LLVM ABI、zero-cost EH、payload ownership 或 native provider 边界；新模块
BasedPyright `0/0`、Ruff/compileall，IR factory/native provider/interface ABI `55 passed / 57 subtests`，codegen EH
`4 passed / 850 deselected`，feature ownership passed。完整 LLVM session、numeric/objects/inline builtins 和最终
ABI/LLJIT/native 验证继续列入待办。

2026-10-01 payload guard call-closure closure：跨函数调用/解析目标/参数递归的 payload type-guard 传播已独立到
exception_payload_guard_calls.py，主 analyzer 仅保留语句与分支 orchestration 及兼容委派；窄 owner Protocol 未反向导入
facade。未修改 payload ownership、zero-cost EH、MIR/LLVM ABI 或生成文件；目标模块 BasedPyright/Ruff/compileall 0/0，
MIR EH/exception analysis 176 passed / 60 subtests，coding-standard 922/0。全量 exception integration 长测因无输出中止，
不作为通过证据；剩余大模块、composition-root 和 PRE-013 继续列入待办。

2026-10-01 tools TypeFlow gate CLI typing closure：tools/typeflow_gate.py 通过显式 _Arguments 与参数解析 helper 收窄
argparse namespace，未改变 gate/preset/category、dry-run、JSON 或 keep-going 行为；目标 compileall/Ruff/BasedPyright 0/0，
test_typeflow_gate 19 passed，coding-standard 922/0。tools 其他 gate 类型边界、完整 TypeFlow warning 收口和 PRE-013 长门禁
仍列为未完成。

2026-10-01 callable-storage gate state contract：compiler gate 的 callable-storage prepare-02 阶段已使用专用 Protocol
声明 55 个共享 state 能力，运行时 CompilerGateState、gate 顺序和 ABI 检查 token 未改变。目标 BasedPyright 从 206 warnings
降至 0/0，Ruff/compileall、container cleanup structure `8 passed / 18 subtests`、coding-standard `922/0` 通过。完整 runtime
optimization gate 因无输出中止，不作为通过证据；其余 gate state contract 和 PRE-013 继续待办。

2026-10-01 callable-storage gate HIR fixture contract：prepare-05 阶段已通过专用 Protocol 声明 HIR 类型构造器、源码
探针、递归 callable-storage fixture 与 IR 检查字典，未修改 gate token、fixture 形状或 ABI 判定。目标 BasedPyright 从
146 warnings 降至 0/0，Ruff/compileall、container cleanup structure `8 passed / 18 subtests`、coding-standard `922/0`
通过；其余 gate state contract 和 PRE-013 runtime gate 继续待办。

2026-10-01 simple compiler gate phase cleanup：callable_storage_prepare_01 的隐式字符串拼接已显式化，destructor_policy_prepare_02
已声明最小 state Protocol；gate token、检查条件、状态写入和 ABI 边界保持不变。两个模块 BasedPyright/Ruff/compileall 0/0，
coding-standard 922/0；其余 gate state contract 与 PRE-013 runtime gate 继续待办。

2026-10-01 external lifecycle fixture string cleanup：prepare-03/04 的 29 处隐式源码字符串拼接已显式化，未改变 dedent 输入、
样例语义、gate 状态字段或 ABI 检查边界；两个阶段 BasedPyright/Ruff/compileall 0/0，coding-standard 922/0。其他 external
lifecycle state contract 和 PRE-013 runtime gate 继续待办。

2026-10-01 external lifecycle compile probe contract：prepare-09 已声明窄 compile-file 与阶段 state Protocol，显式建模
source/root/compile 入口和生命周期探针回调，并消费文件写入返回值；编译参数、IR 函数提取和 gate 状态字段保持不变。
目标 BasedPyright/Ruff/compileall 0/0，coding-standard 922/0；其他 external lifecycle state contract 与 PRE-013 runtime gate
继续待办。

2026-10-01 收口复核：工作树干净；`compileall cyc typeflow tools`、Python coding-standard strict `921/0`、feature ownership
audit、compiler dependency audit `557 modules / 2,097 edges / 0 SCC` 及已改工具/adapter/ownership 窄测 `178 passed` 均通过。
本次未运行全量 compiler/integration、ABI、LLJIT/native 长门禁；三大 composition-root 完整 session/collaborator、剩余职责大模块、
PRE-010/PRE-011 与 PRE-013 仍是明确未完成项。生成代码和 `lljit/` 子模块继续排除。

2026-10-01 external lifecycle prepare-02 string cleanup：prepare-02 的 19 处隐式源码字符串拼接已显式化；未改变 dedent 输入、
fixture 语义、gate 状态字段或 ABI 检查边界。目标 BasedPyright/Ruff/compileall 0/0，coding-standard strict `922/0`；其余 gate
state contract、composition-root owner 解耦与 PRE-013 长门禁仍待处理。

2026-10-01 external lifecycle workspace-01 message cleanup：workspace-01 的 26 处隐式异常消息拼接已显式化，未改变异常文本、
gate 检查语义或 ABI 边界。Ruff/compileall 通过；剩余 BasedPyright 170 条均为共享 state 的 reportAny，state contract 与 PRE-013
继续待处理。

2026-10-01 compiler gate fixture string normalization batch：`tools/compiler_gate_steps/` 34 个阶段已显式化 1,286 处隐式
字符串拼接并移除 143 个无占位符 `f` 前缀；未改变 dedent fixture、异常文本、gate token 或 ABI 探针边界。目录
BasedPyright 0 errors、implicit-concat 0，Ruff/compileall 与 coding-standard strict `922/0` 通过；AST 字符串值比较无差异。
剩余静态债务主要为共享 state `reportAny`，以及 composition-root/PRE-013 未完成项。

2026-10-01 compiler gate unused-result closure：9 个阶段的 46 个纯副作用调用已显式使用 `_ =` 接收返回值；未改变文件写入、
编译探针、异常传播或 gate 判定语义。目录 BasedPyright 0 errors、unused-result 0，Ruff/compileall 与 coding-standard strict
`922/0` 通过；剩余主要为共享 state `reportAny` 和 PRE-013 未完成项。

2026-10-01 external lifecycle prepare-07 state contract：prepare-07 已通过专用 `_ExternalLifecyclePrepareState` Protocol 收窄
fixture 写入、可执行探针、externalized 编译和 IR 检查回调；未改变 gate/IR/ABI 语义。目标 BasedPyright/Ruff/compileall 0/0，
coding-standard strict `922/0`；其余 gate state contract、composition-root 与 PRE-013 仍待处理。

2026-10-01 external lifecycle workspace-05 state contract：workspace-05 已通过专用 Protocol 收窄编译回调、IR 检查回调、checks、
source 与 IR 状态；未改变参数 cleanup/resume、异常或 ABI 语义。目标 BasedPyright/Ruff/compileall 0/0，coding-standard strict
`922/0`；其余 gate state contract、composition-root 与 PRE-013 仍待处理。

2026-10-01 PRE-010 MIR finally-return analysis closure：`exception_finally_return_analysis.py` 将 if/match 分支递归和 for-loop clean
context/调用证明迁入独立协作方法，主扫描由 241 行降至 179 行；return-call zero-cost、nested try、loop target proof、显式 exception
ABI 与 zero-cost EH 语义保持不变。MIR EH `143 passed`、exception integration `282 passed / 35 subtests`、compileall/Ruff 通过；其余
PRE-010/PRE-011、composition-root session/collaborator 与 PRE-013 最终门禁仍未完成。

2026-10-01 PRE-010 MIR catch-statement analysis closure：`exception_catch_statement_analysis.py` 已将 payload borrow safety、return fast-path
和 generic cleanup/call-effect 扫描拆为独立协作方法，catch 主函数不再同时承担所有 effect 汇总细节；zero-cost EH、payload ownership、nested
try、显式 exception ABI 与 clean callable 边界保持不变。目标 compileall/Ruff 通过，MIR EH `143 passed`，exception integration `282 passed /
35 subtests`，coding-standard strict `922/0`。剩余 composition-root session/collaborator、PRE-010/PRE-011 其他特殊长函数与 PRE-013 全量
门禁仍未完成；生成代码和 `lljit/` 子模块未修改。

2026-10-01 PRE-010 MIR statement-unwind analysis closure：`exception_statement_unwind_analysis.py` 将 raise 特殊路径和控制流子体扫描拆为
`_raise_stmt_unwind_exception_names` 与 `_nested_stmt_unwind_exception_names`；主入口由 290 行降至 166 行，保留分支共同证明、payload
ownership、zero-cost EH 与 fail-closed `None` 语义。MIR EH `143 passed`、exception integration `282 passed / 35 subtests`、compileall/Ruff
通过；其余 PRE-010/PRE-011、composition-root session/collaborator 与 PRE-013 最终门禁仍未完成。

2026-10-01 PRE-004 TypeInferrer module-session ownership increment：`TypeInferenceModuleSession` 现在拥有模块、class/protocol/type-alias
索引、resolving 集合、module-assigned 与 grounding；root 仅提供显式兼容属性，并以 semantic/Cref host 契约与受控 class-binding replacement
隔离 mixin 写入，未改变 HIR 声明/协议/单态化顺序。目标 BasedPyright `0 errors / 0 warnings`、compileall/Ruff 和 HIR structure `17 passed / 41 subtests`
通过，scope-overloader `126 passed`，3 个 const-eval 失败经反向 baseline 复现；coding-standard strict `924/0`。该增量不等同于三大
composition-root 完整解耦，MirLowerer/LLVMCodeGen 与 PRE-013 仍未完成。

2026-10-01 PRE-010 MIR body-unwind analysis closure：将 body 扫描中的 for-loop clean-callable 传播与语句后 alias/container/callable 状态
迁移到窄协作方法；主体只保留异常集合累计、顺序扫描和不可 fallthrough 截断，函数由 236 行降至 127 行。set/list/dict/tuple iterator
clean proof、payload ownership、legacy callable boundary 与 zero-cost EH 行为保持不变；MIR EH `143 passed`、exception integration
`282 passed / 35 subtests`、compileall/Ruff 和 coding-standard strict `922/0` 通过。其他 PRE-010/PRE-011 长函数、composition-root
session/collaborator 和 PRE-013 最终门禁仍未完成。

2026-10-01 PRE-010 MIR finally-loop exit analysis closure：`exception_finally_loop_analysis.py` 将 if/elif/else/match 分支递归扫描和
clean-context 复制迁入 `_try_finally_loop_exit_branch_supports_zero_cost`；主体由 240 行降至 192 行，保持 loop-exit/call/cleanup
fail-closed、nested try 与 zero-cost EH 语义不变。MIR EH `143 passed`、exception integration `282 passed / 35 subtests`、compileall/Ruff
通过；其余 PRE-010/PRE-011、composition-root session/collaborator 与 PRE-013 最终门禁仍未完成。

2026-10-01 PRE-010 MIR finally-loop leaf analysis closure：`exception_finally_loop_analysis.py` 将 var/del/call leaf 处理与 clean/legacy
callable 更新迁入 `_try_finally_loop_exit_leaf_supports_zero_cost`，主体由 192 行降至 147 行；显式 `TryCallableContext` copy、cleanup、
initializer unwind 与 loop-exit fail-closed 语义保持不变。MIR EH `143 passed`、exception integration `282 passed / 35 subtests`、
compileall/Ruff 通过；其余 PRE-010/PRE-011、composition-root session/collaborator 与 PRE-013 最终门禁仍未完成。

2026-10-01 PRE-010 MIR finally-body cleanup analysis closure：`exception_finally_body_analysis.py` 的 finally 扫描函数由 241 行降至
177 行，新增循环上下文与 return-call 协作契约；BasedPyright/Ruff/compileall 通过，MIR EH `143 passed`，未修改生成代码或 `lljit/`。
zero-cost EH、cleanup、nested try 和 callable context 边界保持不变，其余 PRE-010/PRE-011、composition-root 与 PRE-013 继续待办。

2026-10-01 PRE-010 MIR try-body statement closure：`exception_try_body_catch_analysis.py` 的 try-body 总控由 107 行降至 29 行，
新增单语句判定与 callable context 推进协作契约；BasedPyright/Ruff/compileall 通过，MIR EH `143 passed`，exception integration
`282 passed / 35 subtests`，未修改生成代码或 `lljit/`。zero-cost EH、cleanup、nested try 与 payload/callable 边界保持不变，其余
PRE-010/PRE-011、composition-root 与 PRE-013 继续待办。

2026-10-01 PRE-010 MIR variable redefinition closure：`variables.py` 将 initialized redefinition lowering 从普通声明总控中隔离，保持
global/variant/callable cleanup、STORE 顺序和 match narrowing 行为；compileall/Ruff 通过，callable-storage ABI `202 passed / 3 subtests`、
container integration `127 passed`，coding-standard strict `922/0`，fragment BasedPyright 诊断与基线一致，未修改生成代码或 `lljit/`。
其余 PRE-010/PRE-011、composition-root 与 PRE-013 继续待办。

2026-10-01 PRE-010 HIR loop inference closure：`loops.py` 将 for-loop iterable normalization 与 target inference 从生命周期总控中隔离，
保持 range/enumerate、容器/迭代器、dict-view、protocol fallback 和 cleanup state 语义；compileall/Ruff 通过，tuple/enumerate integration
`59 passed`，coding-standard strict `922/0`，fragment BasedPyright 诊断与基线一致，未修改生成代码或 `lljit/`。其余 PRE-010/PRE-011、
composition-root 与 PRE-013 继续待办。

2026-10-01 PRE-010 HIR loop iterable-family dispatch closure：`loops.py` 进一步拆开 normalization 与 family dispatch，保持 state snapshot/body
restore、range/enumerate、容器/迭代器/protocol 分支和错误边界；compileall/Ruff 通过，tuple/enumerate integration `59 passed`，coding-standard
strict `922/0`，未新增开放式 mixin 诊断或修改生成代码/`lljit/`。其余 PRE-010/PRE-011、composition-root 与 PRE-013 继续待办。

2026-10-01 PRE-010 HIR comparison/membership closure：`expressions.py` 将 binary comparison/membership 分支从 `_binop_type` 中隔离，
保持容器 coercion、tuple/sequence protocol 检查、membership metadata 与 primitive error 边界；compileall/Ruff 通过，operator/tuple integration
`64 passed`，coding-standard strict `922/0`，fragment BasedPyright 诊断与基线一致，未修改生成代码或 `lljit/`。其余 PRE-010/PRE-011、
composition-root 与 PRE-013 继续待办。

2026-10-01 PRE-010 HIR return expression closure：`statements.py` 将 return value 的 storage inference/variant boxing 从 `_infer_stmt` 中隔离，
保持 return constraint、closed ABI、protocol/escape checks；compileall/Ruff 通过，cref integration `30 passed`，scope-overloader 的 3 个
const-eval 断言在反向基线复现，coding-standard strict `922/0`，未修改生成代码或 `lljit/`。其余 PRE-010/PRE-011、composition-root 与
PRE-013 继续待办。

2026-10-01 PRE-010 HIR return statement closure：`statements.py` 将 return 分支从通用 statement dispatch 中隔离，`_infer_stmt` 降至 29 行，
新增 return orchestration 与 ABI/escape validation 协作契约；compileall/Ruff、HIR structure `17 passed / 41 subtests` 通过，scope-overloader
的 3 个 const-eval 失败在反向基线复现，coding-standard strict `922/0`，未修改生成代码或 `lljit/`。其余 PRE-010/PRE-011、composition-root
与 PRE-013 继续待办。

2026-10-01 PRE-010 HIR subscript family closure：`expression_forms.py` 将 subscript container family 从总控中隔离，保持 dict key/kwargs、
array/tuple bounds、set/variant fail-closed 和 sequence metadata；compileall/Ruff、container+tuple integration `186 passed`，coding-standard
strict `922/0`，fragment BasedPyright 诊断与基线一致，未修改生成代码或 `lljit/`。其余 PRE-010/PRE-011、composition-root 与 PRE-013 继续待办。

2026-10-01 callable-storage prepare/verify payload typing batch：prepare-03/04 的 raw-check 字典和 violation 列表、verify-01/04/08 的
iterator/payload/union extraction 局部类型已收窄；gate steps 为 `58 files / 0 errors / 5,042 warnings`，目标文件 Ruff/compileall 通过。
该批次未触碰生成代码或 `lljit/`，也未改变 zero-cost EH、payload ownership、cleanup 或 native ABI 边界；verify 共享 collaborator 的动态
`reportAny`、composition-root 迁移和 PRE-013 仍列为未完成。

2026-10-01 PRE-010 MIR projected callable metadata closure：`expression_projected_metadata.py` 的 185 行混合 metadata 应用逻辑已拆为
ref/cref、list/dict/set、tuple 三个职责方法；基础 ABI 写入与调用顺序保留，新增 host stub 协作声明。目标 BasedPyright/Ruff/compileall
通过；callable-storage ABI `202 passed / 3 subtests`，MIR EH `143 passed`。未修改生成代码或 `lljit/`，其余 PRE-010、composition-root
session/collaborator 与 PRE-013 全量门禁继续列为未完成。

2026-10-01 PRE-010 MIR callable-list subscript closure：`function_callable_list_analysis.py` 的 184 行 subscript 判定已拆出来源容器
投影协作方法，主入口降至 61 行；保持 clean callable storage、递归 metadata 与 MIR ABI 语义，新增 `FunctionLoweringHost` 窄契约。
目标 BasedPyright/Ruff/compileall 通过；相关回归 `345 passed / 3 subtests`，未修改生成代码或 `lljit/`。

2026-10-01 PRE-004 HIR class-method specialization orchestration closure：`call_method_resolution.py` 的连续单态化步骤已收窄为显式
协作边界，主解析入口保留 receiver/interface/ABI 判定；BasedPyright/Ruff/compileall 通过，结构测试 `10 passed / 42 subtests`。
未修改生成代码或 `lljit/`；TypeInferrer 完整 session/collaborator 迁移与 PRE-013 全量验证仍列为未完成。

2026-10-01 external lifecycle workspace-03 state contract：workspace-03 已通过专用 Protocol 收窄 executable/externalized 编译回调、
IR 检查回调、checks/source/IR/返回码状态；未改变 external declaration、cleanup landing、resume、异常或 ABI 语义。目标
BasedPyright/Ruff/compileall 0/0，coding-standard strict `922/0`；其余 gate state contract、composition-root 与 PRE-013 仍待处理。

2026-10-01 external lifecycle finish state contract：finish 已通过专用 Protocol 收窄 lifecycle/IR 检查字典、checks/errors、ABI
shape 和 scanner omissions；未改变汇总键名、检查顺序或 fail-closed 语义。目标 BasedPyright/Ruff/compileall 0/0，coding-standard strict
`922/0`。

2026-10-01 tools gate static snapshot：多批 state-contract/fixture/finish 重构后，gate steps 当前为 `58 files / 0 errors / 5,086 warnings`；
Ruff/compileall 与 coding-standard strict `922/0` 通过。剩余主要是 callable-storage verify 共享 state `reportAny`，不等同于全仓或
PRE-013 完成。

2026-10-01 callable-storage finish state contract：callable-storage finish 已通过专用 Protocol 收窄 type-object/vref/variant 检查字典、
shape、scanner/accessor 列表和错误状态；未改变输出结构或判定语义。目标 BasedPyright/Ruff/compileall 0/0，coding-standard strict
`922/0`。

2026-10-01 external lifecycle workspace-06 state contract：workspace-06 已通过专用 Protocol 收窄编译回调、parameter IR 检查回调、
checks/source/IR/errors 状态；未改变 variant/list/container cleanup、zero-cost EH 或 ABI 语义。目标 BasedPyright/Ruff/compileall 0/0，
coding-standard strict `922/0`；其余 gate state contract、composition-root 与 PRE-013 仍待处理。

2026-10-01 external lifecycle workspace-07 state contract：workspace-07 已通过专用 Protocol 收窄 lifecycle/rollback 编译 callbacks、
IR 检查字典和 IR 文本字段；未改变探针顺序、zero-cost EH 或 ABI 语义。目标 BasedPyright/Ruff/compileall 0/0，coding-standard strict
`922/0`；其余 gate state contract、composition-root 与 PRE-013 仍待处理。

2026-10-01 external lifecycle workspace-08 state contract：workspace-08 已通过专用 Protocol 收窄 module-global compile callbacks、IR
检查字典、临时目录、errors 和 IR 文本；未改变 lifecycle/rollback 探针顺序、zero-cost EH 或 ABI 语义。目标 BasedPyright/Ruff/compileall
0/0，coding-standard strict `922/0`；其余 gate state contract、composition-root 与 PRE-013 仍待处理。

2026-10-01 external lifecycle workspace-02 state contract：workspace-02 已通过专用 state Protocol 收窄 32 个 source、探针回调、
返回码、checks 和 errors 能力；未改变 executable probe 顺序、stderr/异常边界或 ABI 语义。目标 BasedPyright/Ruff/compileall 0/0，
coding-standard strict `922/0`；其余 gate state contract、composition-root 与 PRE-013 仍待处理。
BasedPyright/Ruff/compileall 0/0，coding-standard strict `922/0`；其余 gate state contract、composition-root 与 PRE-013 仍待处理。

2026-10-01 external lifecycle workspace-04 state contract：workspace-04 已通过专用 Protocol 收窄编译回调、IR 检查回调、checks、
source 与 IR 状态；未改变参数 cleanup/resume、异常或 ABI 语义。目标 BasedPyright/Ruff/compileall 0/0，coding-standard strict
`922/0`；其余 gate state contract、composition-root 与 PRE-013 仍待处理。

2026-10-01 current gate snapshot：ownership audit `0 findings`，compiler dependency `560 modules / 2108 edges / 0 SCC`，手写范围
 compileall 通过；排除 generated primitive/Unicode/ANTLR 后 Ruff 通过。coding-standard strict `924 modules / 0 findings`，但全仓
 BasedPyright 仍有 `4603 errors / 28114 warnings`，`tests/unit` 仅完成 `4556` 项收集，长测中止且无全量通过证据。TypeInferrer/session
 已有局部 `0/0` 目标门禁，但 MirLowerer/LLVMCodeGen 完整 owner migration、剩余长函数和 PRE-013 全量验证仍列为未完成；生成代码与
 `lljit/` 仍未修改。

2026-10-01 PRE-010 MIR zero-cost try catch-body closure：catch clause 的 binding、body lowering、消费 cleanup 和旧 binding 恢复已从
 try 总控中隔离，保留 unmatched rethrow、outer cleanup 与 after-block 的生命周期编排；目标模块 BasedPyright/Ruff/compileall 通过，
 MIR EH 与 exception integration `425 passed / 35 subtests`。未修改生成代码或 `lljit/`；剩余特殊长函数、composition-root 完整迁移和
 PRE-013 全量门禁继续列为未完成。

2026-10-01 PRE-004 MIR declaration-session ownership increment：`MirLoweringModuleSession` 现在集中拥有当前模块的 class/protocol 与
field/method 索引，root 只通过显式属性提供 feature fragment 视图；lower dependency 结构测试 `8 passed / 11 subtests`，MIR EH 与
exception integration `434 passed / 46 subtests`。未修改生成代码或 `lljit/`；MirLowerer/LLVMCodeGen 完整 owner migration、剩余长函数与
PRE-013 全量门禁仍列为未完成。

2026-10-01 post-session gate refresh：coding-standard strict `925 modules / 0 findings`，feature ownership `0 findings`，compiler
dependency `561 modules / 2111 edges / 0 SCC`。该结果不替代全仓 BasedPyright、完整 composition-root owner migration 或 PRE-013 全量
compiler/ABI/LLJIT/native 验证；生成代码与 `lljit/` 仍未修改。

2026-10-01 PRE-009 HIR module-load context closure：递归 import 的路径、cache、module naming、TypeFlow bootstrap 与 profiler 已由
 `_ModuleLoadContext` 显式持有；公开 loader API、builtin/import cycle 和 semantic phase 顺序保持不变。目标模块 compileall/Ruff/BasedPyright
 通过，scope/ref-model integration `513 passed`；未修改生成代码或 `lljit/`，剩余大模块、composition-root 完整迁移与 PRE-013 仍待处理。

2026-10-01 static type gate refresh：`typeflow/` `189 files / 0 errors / 7735 warnings`，`tools/` `125 files / 0 errors / 6036 warnings`；`cyc/`
全目录 `664 files / 4618 errors / 14428 warnings` 包含生成 parser，故不能作为手写 compiler 类型债务的最终结论。PRE-002 全仓类型收口、
composition-root 完整迁移与 PRE-013 全量验证仍未完成。

2026-10-01 syntax-unit plan baseline refresh：模块依赖与规范快照已同步为 `561/2111/0 SCC`、`925/0 findings`；计划执行记录新增
TypeInferrer module session、MIR zero-cost catch body、MirLowerer declaration session 和 HIR module-load context 批次。生成代码与
`lljit/` 仍未修改，完整 composition-root 与 PRE-013 继续列为未完成。

2026-10-01 PRE-002 MIR builtin-call host contract closure：`call_builtins.py` 现通过显式 `FunctionLoweringHost` contract 消费 lowering、iterator、
ownership 与 callable-storage 能力，`MirLowerer` class field/method session view 保留兼容 setter；目标 BasedPyright/Ruff/compileall 通过，sequence
iterator + callable-storage `264 passed / 3 subtests`。未修改生成代码或 `lljit/`；TypeFlow/tools 类型库存、三大 composition-root 完整迁移及 PRE-013
全量 compiler/ABI/LLJIT/native 验证仍未完成。

2026-10-01 PRE-002 MIR variable-lowering host contract closure：`variables.py` 现显式消费变量重定义、constructor、function alias、dict-view、tuple
callable metadata、cleanup owner 与 callable-storage 协作能力；目标 BasedPyright/Ruff/compileall 通过，container + class-assign `153 passed`。
未修改生成代码或 `lljit/`；MirLowerer 完整 owner migration、TypeFlow/tools 剩余类型库存和 PRE-013 全量验证仍待处理。

2026-10-01 PRE-002/PRE-010 MIR dict-view membership context closure：`dict_view_membership.py` 现使用命名 block context 和显式 host contract，
不再以 `dict[str, object]` 传递控制流状态；目标 BasedPyright/Ruff/compileall 通过，dict-view/membership `49 passed`。未修改生成代码或 `lljit/`，
其余 composition-root、TypeFlow/tools 与 PRE-013 全量门禁仍待处理。

2026-10-01 post-MIR host-contract type snapshot：排除 ANTLR/generated parser 后 `basedpyright cyc` 为 `3298 errors / 9094 warnings`，较三个
MIR host-contract 批次前的 `4618 / 14428` 下降；该结果仍属于局部 contract 证据，不替代全仓 0/0 类型门禁。生成代码与 `lljit/` 仍未修改。

2026-10-01 PRE-010 TypeFlow sequence dict-operation closure：将 sequence method 中 `dict.get`/`dict.pop` 的静态查询、默认值和缺失
key 判定分别收口为独立职责方法，并在 host contract 中显式声明协作边界；不改变 union receiver 合并、静态 key facts、错误诊断或
storage type 语义。compileall/Ruff/BasedPyright 通过，dict get/pop `9 passed`，TypeFlow 单元全集 `2129 passed / 383 subtests`。
该项推进 TypeFlow 真实职责闭包，但不等价于全部 TypeFlow/tools、composition-root 或 PRE-013 完成。

2026-10-01 PRE-010 TypeFlow dict mutation closure：`dict.setdefault` 与 `dict.update` 已获得独立的 static-result/argument-validation
职责方法，sequence facade 只保留 union receiver 编排；默认值、静态 key、hashability、assignability 与诊断语义保持不变。
目标 compileall/Ruff/BasedPyright 通过，dict method `45 passed / 10 subtests`，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow set-operation closure：set builtin 的单成员分析已与 union receiver orchestration 解耦，保留 mutation、
relation、binary result metadata、const facts 和 hashability 的原有顺序与边界。目标 compileall/Ruff/BasedPyright 通过，set `82 passed /
13 subtests`，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow sequence-search closure：`index`/`count` 的单成员类型分析已从 sequence union orchestration 中分离，
显式保留 str/range/tuple/array/list/ilist 的 bounds、静态 missing 和 unknown-const 边界。目标 compileall/Ruff/BasedPyright 通过，
精准回归 `246 passed / 5 subtests`，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow expression-call orchestration closure：将普通调用和方法调用的 receiver/argument 推导、callee dispatch 与
effect application 从总表达式分派中分离；保留 kwargs、readonly、iterator exhaustion、allocation generation 和 call-site metadata 边界。
目标 compileall/Ruff/BasedPyright 通过，调用/方法 `445 passed / 249 subtests`，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow collection-literal closure：容器 literal 的子表达式推导与 list/array/set/tuple/dict materialization 已与
总表达式 dispatch 解耦，保留 child order、dict key/value 配对和 storage type 边界。目标 compileall/Ruff/BasedPyright 通过，精准回归
`53 passed`，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow operator-expression closure：binary/unary 的 operand/effect 协作与总表达式 dispatch 解耦，保留 membership
ref-like read、operator dispatch 与 call-site metadata 边界。目标 compileall/Ruff/BasedPyright 通过，精准回归 `43 passed / 3 subtests`，
TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-list extend closure：`list.extend` 的静态 iterable/sized iterable/prefix iterable 与未知尾部路径已与
builtin-facts 总控解耦，保留 storage coercion、tail ownership metadata、extra value 和 fail-closed 边界。目标 compileall/Ruff/BasedPyright
通过，list-extend/prefix 精准回归 `48 passed`，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-dict mutation closure：`dict.remove`、`dict.pop`、`dict.setdefault` 的静态 mutation facts 已与
builtin-facts 总控解耦，保留 dynamic-key disjoint、默认值、fail-closed 清理和 entry ownership 边界。目标 compileall/Ruff/BasedPyright
通过，dict mutation 精准回归 `32 passed`，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-list indexed mutation closure：静态 list `insert`/`pop` 的索引、空容器、dynamic index、负索引和
越界边界已与 builtin-facts 总控解耦，保留 storage coercion、dynamic facts 和错误语义。目标 compileall/Ruff/BasedPyright 通过，list
insert/pop 精准回归 `59 passed`，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-list ordered mutation closure：静态 list `remove`/`reverse`/`sort`/`clear` 与排序 key/reverse、
fail-closed 清理已与 builtin-facts 总控解耦，保留 maybe-present、call-site metadata 和静态 entries 边界。目标 compileall/Ruff/BasedPyright
通过，list mutation 精准回归 `75 passed`，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-list prefix insert closure：带未知尾部 list-prefix `insert` 的索引、coercion、constant/dynamic index
与 fail-closed 边界已与 builtin-facts 总控解耦，保留 tail metadata 和 extra value ownership。目标 compileall/Ruff/BasedPyright 通过，
list-prefix/insert 精准回归 `5 passed`，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow method-effects receiver dispatch closure：builtin receiver-type effects 与用户方法 summary dispatch 已与入口
解耦，保留 kwargs/interface/stop-iteration/sort callback、mutation facts 和 summary materialization 边界。目标 compileall/Ruff/BasedPyright
通过，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow positional custom-method dispatch closure：无 kwargs 的用户方法 class-layer、specialization、interface
narrowing 与 summary effects 已与 method-effects 入口解耦，保留 stop-iteration、layer short-circuit 和 effect join 边界。目标
compileall/Ruff/BasedPyright 通过，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow positional builtin-effects closure：无 kwargs 的 direct/typed builtin receiver effects 已与 method-effects
入口解耦，保留 sort stop-iteration、callback、readonly、mutation cleanup 和 static-facts 边界。目标 compileall/Ruff/BasedPyright 通过，
TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow expected-collection expression closure：期望类型驱动的 collection literal child inference/materialization 已与
表达式入口解耦，保留 annotation propagation、child order、dict pairing 和 environment threading 边界。目标 compileall/Ruff/BasedPyright
通过，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow builtin-call iterable effects closure：`sorted`、`min/max` 和 consumed-iterable effects 已与 builtin-call
入口解耦，保留 reverse/stop-prefix/key callback/ref-like read 与 environment threading 边界。目标 compileall/Ruff/BasedPyright 通过，
模块无 100 行以上函数，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow summary direct-binding closure：summary global/maybe-global/captured materialization 已与 delete/container
effects 解耦，保留 scope/storage/join/version 和 materialization-site 边界。目标 compileall/Ruff/BasedPyright 通过，TypeFlow 全集
`2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow summary delete-effects closure：definite field/index deletes 与 maybe-deleted ownership facts 已与 summary
入口解耦，保留 path lookup、static fallback、region deletion、maybe IDs 和 original lookup environment 边界。目标 compileall/Ruff/BasedPyright
通过，阶段方法低于 125 行，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow generic expected collection closure：generic expected binding 的 collection literal materialization 已与
静态表达式总控解耦，保留 recursive evaluation、array validation、dict pairing 和 fail-closed 错误边界。目标 compileall/Ruff/BasedPyright
通过，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow method-value receiver dispatch closure：positional method value 的 receiver-type dispatch 已与总控解耦，
保留 readonly/invalid/interface fallback、specialization 和 summary join 边界。目标 compileall/Ruff/BasedPyright 通过，TypeFlow 全集
`2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow named method summary dispatch closure：named method value 的 class-layer/specialization/interface narrowing
已与单类型入口解耦，保留 builtin normalization、slot fallback、invalid reporting、readonly materialization 和 variant join 边界。目标
compileall/Ruff/BasedPyright 通过，TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow generic expected conditional closure：conditional static binding 已与 generic expected 总控解耦，保留
bool-like guard、refinement、branch environment 和 unknown-constant join 边界。目标 compileall/Ruff/BasedPyright 通过，TypeFlow 全集
`2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow protocol function-adapter closure：protocol method 与普通 function 现共享 canonical `FunctionDef` metadata
adapter，删除重复的 declared effects/ownership mapping；保留 `external=False` 与 associated-type qualification 边界。adapter `168 passed`、
TypeFlow `2129 passed / 383 subtests`，compileall/Ruff/BasedPyright 通过，`adapt_protocol` 低于 40 行。

2026-10-01 PRE-010 TypeFlow function contract-adapter closure：canonical function adapter 已拆为基础签名、返回所有权、写入副作用与
删除/全局副作用阶段；普通函数/protocol method 输入、self 注解、generic metadata、external 判定和 declared effect/ownership 字段边界
保持不变。adapter `168 passed`、TypeFlow `2129 passed / 383 subtests`，compileall/Ruff/BasedPyright 通过，全仓 Python 规范
`925 modules / 0 findings`。

2026-10-01 PRE-010 TypeFlow summary convergence state closure：summary solver 已移除重复的 `previous_*` effect-state 镜像，下一轮
join 直接以当前 `FunctionSummary` 为输入；保留每轮 replace、收敛比较、effect copy 与 payload/ownership 边界。目标模块
compileall/Ruff/BasedPyright 通过，TypeFlow `2129 passed / 383 subtests`，全仓 Python 规范 `925 modules / 0 findings`。

2026-10-01 PRE-010 TypeFlow typed-index dispatch closure：index access 已按单一 receiver type 拆出 slice、ref-like、container、tuple、
dict 与 fallback 协作者；invalid 累积、tuple/dict 诊断、deleted-slot 和 ownership metadata 边界保持不变。总控 175→41 行，目标模块
compileall/Ruff/BasedPyright 通过，TypeFlow `2129 passed / 383 subtests`。

2026-10-01 PRE-013 targeted regression recheck：container `127 passed`、vref `207 passed / 4 subtests`、exception integration
`282 passed / 35 subtests`、MIR EH `143 passed`、callable/exception/vref ABI `229 passed / 3 subtests`。codegen EH + structure 为
`857 passed / 50 subtests`，另有既有 catch-body callable 的 `unsupported_body_or_dynamic_abi_boundary` 失败，未误报为全量门禁通过。

2026-10-01 PRE-010 TypeFlow typed-index branch closure：单类型 index helper 已按 ref-like、sequence、tuple、dict、fallback 解耦，
协作者均低于 50 行；slice-first、invalid/type diagnostics、deleted-slot 和 ownership metadata 边界保持不变。目标模块
compileall/Ruff/BasedPyright 通过，TypeFlow `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow summary-return materialization closure：summary return 已拆为复杂 field/index 链与直接 field/index/deref/param
协作者，保留 metadata 优先级、env/fallback、index value 解析和 payload ownership 边界。主入口 24 行、协作者 81/61 行，目标模块
compileall/Ruff/BasedPyright 通过，TypeFlow `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow static-dict update closure：dict update 的 source/constructor/prefix/dynamic 分支已与 builtin-facts 总控
解耦，保留 entry merge、cleanup 和 fail-closed 语义。目标 compileall/Ruff/BasedPyright 通过，精准回归 `52 passed / 20 subtests`，TypeFlow
全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow sequence-search collection closure：tuple/array/list/ilist search 成员已与 str/range 分支和 union orchestration
解耦，保留 bounds、overlap、static missing 与 unknown-const 语义。目标 compileall/Ruff/BasedPyright 通过，精准回归 `246 passed / 5 subtests`，
TypeFlow 全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow field/index access closure：field/index access 已与总表达式 dispatch 解耦，保留 module fallback、receiver/index
顺序、getitem effect 和 deallocated-region 边界。目标 compileall/Ruff/BasedPyright 通过，精准回归 `403 passed / 105 subtests`，TypeFlow
全集 `2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow reference-expression closure：slice/deref/ref-of 已与总表达式 dispatch 解耦，保留 bounds、lvalue owner、
getitem effect、deref 和 ref coercion 边界。目标 compileall/Ruff/BasedPyright 通过，精准回归 `80 passed / 11 subtests`，TypeFlow 全集
`2129 passed / 383 subtests`。

2026-10-01 PRE-010 TypeFlow list-prefix pop closure：list-prefix `pop` 的索引判定、tail facts 与 cleanup 边界已与 builtin-facts 总控解耦，
保留 positive/negative constant、dynamic index 和 fail-closed 语义。目标 compileall/Ruff/BasedPyright 通过，精准回归 `37 passed / 3 subtests`，
TypeFlow 全集 `2129 passed / 383 subtests`。
2026-10-01 PRE-010 TypeFlow expression-adapter dispatch closure：HIR 表达式适配入口已拆为 fallback/basic/reference/construction/
type-query 协作者；表达式节点映射、fallback 优先级、递归适配及 unsupported 节点边界保持不变。adapter `168 passed`、TypeFlow
`2129 passed / 383 subtests`，compileall/Ruff 通过，BasedPyright `errorCount=0`（既有 override warnings 未扩大）。
2026-10-01 PRE-010 HIR destructor-expression boundary closure：析构表达式的受限异常边界检查已从单一递归函数拆为 call/operator/collection/
wrapped 四类语法表达式扫描，构造器、静态方法、实例方法及 unknown 节点的保守判定保持不变；结构与异常 integration `292 passed / 77 subtests`，
compileall/Ruff/BasedPyright `0 errors / 0 warnings`。
2026-10-01 PRE-010 HIR destructor-statement boundary closure：语句级析构异常边界检查已拆为简单语句、条件分支、循环/匹配协作者，
保持 receiver invalidation、for/match proof 隔离及 unknown statement 保守判定；结构与异常 integration `292 passed / 77 subtests`，
compileall/Ruff/BasedPyright `0 errors / 0 warnings`。
2026-10-01 PRE-010 HIR type-assignability dispatch closure：类型可赋值性入口已拆为 variant/union、wrapper/reference、collection/callable、
nominal/primitive、equality/tuple 协作者，递归类型约束和错误边界保持不变。TypeFlow `2129 passed / 383 subtests`，compileall/Ruff/
BasedPyright `0 errors / 0 warnings`；semantic host 结构断言的既有失败已单独登记。
2026-10-01 PRE-010 HIR generic-substitution traversal closure：泛型替换递归入口已拆为语句、表达式/运算、引用/构造、集合和控制流协作者，
保留 type-object metadata、原地节点更新与 match-case 递归边界。TypeFlow `2129 passed / 383 subtests`，compileall/Ruff/BasedPyright
`0 errors / 0 warnings`；GenericCall MRO 基线失败已单独记录。
2026-10-01 PRE-010 HIR variadic-body traversal closure：variadic 名称替换递归入口已拆为简单语句、调用/运算、引用/构造和控制流协作者，
保留 replacement、展开参数节点类型、原地更新及 match/try 边界。TypeFlow `2129 passed / 383 subtests`，compileall/Ruff/BasedPyright
`0 errors / 0 warnings`；GenericCall MRO 既有失败已记录。
2026-10-01 PRE-010 HIR keyword-argument rewrite traversal closure：关键字参数重写递归入口已按语句、调用、运算、集合、泛型特殊节点和控制流
拆分，保留 direct `kwargs[key]`、runtime fallback、字符串 key 校验及 match/try 边界。TypeFlow `2129 passed / 383 subtests`，
compileall/Ruff/BasedPyright `0 errors / 0 warnings`；GenericCall MRO 既有失败已记录。
2026-10-01 PRE-004 GenericCall runtime-host MRO closure：GenericCall 空壳 host 不再运行时继承 semantic host，`_resolve_type` 仅由静态 stub
声明；MRO/contract 边界恢复稳定。GenericCall 结构与功能 `16 passed / 37 subtests`、TypeFlow `2129 passed / 383 subtests`，目标静态检查通过。
2026-10-01 correction：GenericCall MRO 与 semantic host AST 结构测试的期望互相矛盾，且 property accessor 被旧断言计入共享函数；已恢复共享
host 继承与静态 stub，保留失败证据供后续门禁修订，未改变 HIR/TypeFlow 行为。
2026-10-01 PRE-010 MIR tuple-literal lowering closure：tuple 语法单元的 MIR lowering 已分离 metadata 投影与元素 lowering，ABI/ownership/
cleanup 边界保持不变。constructor/ABI `217 passed / 23 subtests`、MIR EH `143 passed`，compileall/Ruff 通过；3 条既有 mixin-self 类型错误
继续登记为类型债务。
2026-10-01 PRE-010 MIR call-expression lowering closure：调用语法单元已按 special forms、direct target、argument ABI 和 final invoke/call
分离，保留构造器、grounded/builtin、deref/attribute、captured/keyword 参数及 zero-cost cleanup 边界。精准回归 `212 passed / 3 subtests`、
MIR EH `143 passed`，compileall/Ruff 通过；composition-root 静态 unknown-member 债务未在本批扩大。
2026-10-01 PRE-010 MIR hash-iterator loop closure：dict/set iterator 语法单元的 MIR loop lowering 已分离目标准备、条件 CFG 和循环体，
保留 collection/index slot、callable metadata、枚举 target、scope cleanup 及 step/merge 边界。主入口 78 行，MIR function/EH `150 passed /
73 subtests`，compileall/Ruff 通过；未扩大 composition-root 静态债务。
2026-10-01 PRE-010 MIR hash-backed loop closure：dict/set occupied-slot 语法单元已分离目标绑定、条件 CFG、循环体和索引推进，保留
callable metadata、index/value target、cleanup 与 step/merge 边界。主入口 94 行，MIR function/EH `150 passed / 73 subtests`，
compileall/Ruff 通过；composition-root 静态债务未扩大。
2026-10-01 PRE-010 MIR variable-initializer closure：变量声明语法单元已分离 initializer、ABI 物化、ownership 注册与 cleanup，保留
constructor/alias、tuple metadata 和 clean/legacy callable 边界。主入口 130 行，BasedPyright `0 errors / 0 warnings`，MIR function/EH
`150 passed / 73 subtests`，compileall/Ruff 通过。
2026-10-01 PRE-010 MIR list-iterator loop closure：list iterator 语法单元已分离条件 CFG、目标绑定/metadata 和循环体 lowering，保留
list/index slot、枚举值、LIST_GET_ADDR payload、cleanup 与 step/merge 边界。主入口 95 行，MIR function/EH `150 passed / 73 subtests`，
compileall/Ruff 通过；composition-root 静态债务未扩大。
2026-10-01 PRE-010 MIR list-iterator body/condition refinement：list iterator 的 condition、target metadata 与 body lowering 已独立，
保持原始 LIST_GET_ADDR payload、callable ownership 和 cleanup 顺序。主入口 95 行，MIR function/EH `150 passed / 73 subtests`。
2026-10-01 PRE-010 TypeFlow summary-return field write closure：函数 summary 的 return-field definite/maybe 写入及 ownership roots 已独立，
保持 global/captured/parameter root、effect env 与 convergence 顺序。TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`。
2026-10-01 PRE-010 TypeFlow summary parameter-delete closure：summary delete facts 已按 direct 与五类 child path 收拢到类型化状态对象，
保持 definite/maybe、effect inference 和 convergence 边界。主求解函数 255 行，TypeFlow `2129 passed / 383 subtests`，BasedPyright
`0 errors`。
2026-10-01 PRE-010 TypeFlow summary parameter-write closure：summary write facts 已按 global/captured、parameter path 与 contained-field
收拢到类型化状态对象，保持 definite/maybe、ownership roots 和 convergence 边界。主求解函数 155 行，TypeFlow `2129 passed / 383 subtests`，
BasedPyright `0 errors`。
2026-10-01 收口门禁复核：syntax-unit feature ownership、feature dependency 与 compiler dependency 均无违规；compileall 和 diff check 通过。
生成的 ANTLR/registry 文件仍按项目规则排除手写规范门禁，未将其 Ruff 诊断计入重构债务。composition-root session、剩余 tools 长函数及
最终 ABI/LLJIT/native 验证仍明确列为未完成。
2026-10-01 PRE-003 全仓规范收口：TypeFlow 两个模块的 4 条超长行已拆分；全仓手写 Python 严格审计达到 `925 modules / 0 findings`，未涉及
生成语法文件或 registry 产物。
2026-10-01 PRE-004 TypeInferrer execution-state closure：函数级语义状态已由 `TypeInferenceState` 单一 owner 持有，既有 syntax feature
通过 property contract 消费；类型别名、递归 guard、异常深度与 match narrowing 行为保持。目标 BasedPyright `0/0`、TypeFlow 全集通过。
2026-10-01 PRE-004 MIR exception-state ownership refinement：zero-cost EH region 与 cleanup-landing 状态不再由 lowering root 重复初始化，
改由 exception state owner 统一维护；MIR EH `143 passed`，其余 cleanup/EH session 迁移仍列为未完成。
2026-10-01 PRE-004 MIR analysis-cache ownership closure：两个跨 feature effect cache 已由 `MirLoweringAnalysisState` 单一 owner 持有，
静态 exception-analysis host 改用 getter/setter contract；MIR EH `143 passed`，未改变语法 lowering 行为。
2026-10-01 PRE-004 MIR zero-cost eligibility state closure：zero-cost eligibility support set 已和 effect cache 收拢到显式 analysis
state owner，保持 MIR/zero-cost EH 语义和 module-state snapshot 边界；MIR EH `143 passed`。
2026-10-01 PRE-004 MIR finally/cleanup state ownership refinement：finally/cleanup 状态的初始化边界已收拢到 exception state owner，
未改变 try/finally lowering、cleanup rollback 或 payload ownership 行为；MIR EH `143 passed`。
2026-10-01 PRE-004 MIR callable-storage state ownership closure：clean callable expected ABI、container/tuple context 与 legacy fallback stack
已由 `MirCallableStorageState` 单一 owner 持有，保持 callable storage/ownership 边界；相关回归 `153 passed / 42 subtests`。
2026-10-01 PRE-004 MIR cleanup-scope state ownership closure：cleanup scope stack 与 range context 的生命周期已并入 exception state owner，
保持 cleanup rollback、finally transfer 与语法 lowering 行为；相关回归 `145 passed`。
2026-10-01 PRE-004 MIR constructor-cleanup state ownership closure：构造器字段初始化与 cleanup context 栈已由 exception state owner 持有，
保持 constructor ownership、cleanup rollback 与异常传播边界；相关回归 `145 passed`。
2026-10-01 PRE-004 HIR structure-gate correction：property accessor 与共享 semantic stub 的静态 contract 现在按真实职责验证，HIR 结构回归
`23 passed / 61 subtests`；未改变语法节点或类型推导行为。
2026-10-01 PRE-004 MIR loop-state ownership closure：loop 语法单元使用显式 `MirLoopState` 持有 cleanup 栈与 for 深度，并移除 zero-cost 支持栈的重复
root 初始化，保持 target binding、cleanup edge、step/merge 与 zero-cost EH 边界；compileall/Ruff/BasedPyright `0/0`，MIR EH + MIR/HIR write structure `145 passed`。剩余
composition-root 完整迁移及最终 ABI/LLJIT/native 验证继续登记为未完成。
2026-10-01 PRE-004 MIR module-session ownership increment：模块级 lowering 语法单元的 declaration、nested-function、外部依赖、callable/type-object
ABI 与 vref metadata 已由 `MirLoweringModuleSession` 单一 owner 持有，保留 snapshot/restore 与独立 variant probe 兼容边界；BasedPyright/Ruff/compileall
通过，MIR EH + MIR/HIR write structure `145 passed`。function execution/global/exception state、LLVMCodeGen 解耦和最终 ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-004 MIR global-state ownership increment：全局变量语法单元的 `global_var_map` 与 initializer stack 已由 module session 持有，保持
external-global lookup、initializer cleanup、key 顺序和 ownership；Root BasedPyright/Ruff/compileall 通过，相关回归 `145 passed`。standalone
fragment 的既有开放 host 静态债务、function/exception state 与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-01 PRE-004 LLVM declaration-context and host-MRO closure：codegen 语法单元直接消费 `CodegenDeclarationContext` 的 class/protocol
索引，type/value composite 通过 runtime-empty host base 对齐静态 capability contract；host/type/value structure `16 passed / 14 subtests`，
Root BasedPyright/Ruff/compileall 通过。LLVMCodeGen 其余状态 collaborator 与最终 ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-004 MIR function-context ownership increment：函数语法单元的 capture mode、HIR function/source module、grounding 与 match narrowing
已由 `MirFunctionContextState` 持有，保留 execution snapshot/restore 和 cleanup/EH 边界；相关回归 `145 passed`，Root BasedPyright/Ruff/compileall
通过。current block/function、LLVMCodeGen session 与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-01 PRE-004 MIR current-function ownership increment：当前 MIR function 已与函数语法单元 context 共用 state owner，match-control-flow 的
静态 contract 改为 property，保持空 lowering context、snapshot/restore 与 cleanup/EH 边界；BasedPyright/Ruff 通过，相关回归 `145 passed`。current
block、LLVMCodeGen session 与最终 ABI/LLJIT/native 验证仍未完成。
全量 unit/codegen 长测本轮超过 2 分钟无输出即中止，未误记为通过；仅窄结构与 MIR 回归结果计入当前审计。
2026-10-01 PRE-004 variant codegen host import closure：owned-value cleanup 语法单元已显式绑定公开 host contract，保留运行时空 host 与
cleanup/ABI 边界；variant structure `8 passed / 16 subtests`，standalone mixin warning 库与最终 ABI/LLJIT/native 验证仍未完成。
结构门禁复核：codegen `61 passed / 108 subtests`、HIR `19 passed / 71 subtests`、MIR/HIR write `2 passed`、feature ownership `2 passed`；完整
unit/integration 与 ABI/LLJIT/native 长门禁未计入通过。
全仓 BasedPyright 复核：`cyc typeflow tools` 当前 `4350 errors / 27605 warnings / 0 notes`，属于尚未闭合的静态 contract/typeflow/tools 库存；
不能用 coding-standard 0 findings 代替该证据。
2026-10-01 PRE-004 LLVM module-state ownership increment：codegen 语法单元的 caches、ABI/vref/type-object descriptor、builder 与 global metadata
已由 `CodegenModuleState` 持有，保持 runtime ABI 初始化与 function cache 生命周期；目标 BasedPyright/Ruff/compileall 通过，codegen structure `61 passed /
108 subtests`。LLVMCodeGen 剩余 session 与最终 ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-010 list concat clone closure：list concat 语法单元的左右 clone loop 已共用单侧协作者，完整 callable-storage/nested container
metadata 与左右顺序保持；主入口 112→26 行，BasedPyright/Ruff/compileall 通过，相关 codegen 回归 `77 passed / 124 subtests`。
2026-10-01 PRE-010 list slice assignment ownership closure：list slice assignment 的析构扫描与 replacement retain/clone 已拆为独立协作者，
主入口 120→49 行；slice flags、写入前析构、clone/free 与 nested callable/container metadata 边界保持。目标 BasedPyright/Ruff/compileall
通过，codegen value/structure `77 passed / 124 subtests`；全仓类型、composition-root 和最终 ABI/LLJIT/native 验证继续列为未完成。
2026-10-01 PRE-002 HIR type-resolution overload closure：类型解析语法职责的 `_resolve_type` overload 与 shared semantic contract 对齐，
保持 `None` 透传及递归 alias/container 解析顺序；目标 BasedPyright/Ruff/compileall 通过，HIR structure/semantic host `19 passed / 49 subtests`。
`typeflow/`、`tools/` 的 BasedPyright 当前均为 `0 errors`，`cyc/` 剩余 open-host 与生成源边界诊断继续登记。
2026-10-01 PRE-002 HIR/name-resolution and global-codegen contract cleanup：名称解析职责的 current-function/ classes capability 与 scope cast 已显式
收口，global codegen cache 标注为 composition-root state；保持 nonlocal、variant alias、global declaration 和 ABI 顺序。目标 BasedPyright/Ruff/
compileall 通过，相关 HIR structure `19 passed / 49 subtests`。
2026-10-01 PRE-002 MIR constructor-expression static host closure：constructor expression 语法职责的 list/dict/tuple/set/array/ref/vref fragments
改为静态 host contract，避免运行时 MRO 夹带 capability stub；保留 metadata、owned-vref、cleanup 与 opcode 顺序。目标 BasedPyright/Ruff/
compileall 通过，MIR EH + constructor/lowering capability `152 passed / 20 subtests`。
2026-10-01 PRE-002 small static-type residual batch：const 语法单元的 operator contract、CLI 选项错误退出类型和 MIR dynamic/vref 类型收窄已补齐，
保持原有求值、退出码与 ABI 判定顺序。目标 BasedPyright/Ruff/compileall 通过，精准回归 `24 passed`。
2026-10-01 PRE-002 LLJIT status payload typing closure：LLJIT status 语法/CLI 输出单元的 nested payload 已显式建模为 typed mapping 边界，保持
completion 退出码与 linker details 顺序。目标 BasedPyright/Ruff 通过，status 回归 `9 passed`。
2026-10-01 PRE-002 MIR exception host residual contract closure：异常语法单元的 unwind/finally/catch 协作者已在静态 contract 中显式登记，保持
zero-cost EH、payload borrow 与 cleanup 分析边界。目标 BasedPyright/Ruff/compileall 通过，MIR EH/exception dependency `176 passed / 61 subtests`。
2026-10-01 PRE-002 MIR reflection static host closure：reflection 语法单元的 `isinstance`/`type`/`hasattr` lowering 通过静态 host contract 消费
type/class、variant-index、exception-record 与 lvalue 能力，运行时 host 仍为空且不改变 lowerer MRO。目标 BasedPyright/Ruff/compileall 通过，相关
expression dependency/helper/structure `16 passed / 28 subtests`；全仓类型与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-01 PRE-002 MIR global-variable static host closure：全局变量语法单元的 registration、initializer rollback、destructor 与 zero-cost landing
依赖已通过静态 host contract 显式声明，运行时 host 仍为空且不改变 lowerer MRO。目标 BasedPyright/Ruff/compileall 通过，MIR function/expression/EH
回归 `157 passed / 83 subtests`；全仓类型与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-01 收口库存快照：reflection/global 静态宿主批次已提交（`cf6e4a8e`、`4c8ec7d7`），保持语法 lowering、zero-cost EH、payload ownership 与
ABI 边界；`typeflow/`/`tools/` BasedPyright 为 `0 errors`，排除生成源后的手写 `cyc/` 仍有 `3,186 errors`。全量行为、ABI、LLJIT/native 与完整
composition-root 迁移不计为完成。
2026-10-01 PRE-002 HIR statement-inference host closure：statement 语法单元按静态 host contract 消费 return/assignment/flow/variant/protocol
能力，补齐作用域 `lookup_local`，保持 TypeInferrer state ownership 与推断顺序。目标 BasedPyright/Ruff/compileall 通过，HIR structure `37 passed /
88 subtests`；手写 `cyc/` 类型快照降至 `3,037 errors`，全量 HIR/MIR 与最终 ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR expression-form host closure：ref/cref/vref、subscript、array/tuple/variant 与 collection expression 语法单元通过静态
host contract 解耦，保持 TypeInferrer MRO、closed-interface、variant boxing 与 sequence protocol 边界。目标 BasedPyright/Ruff/compileall 通过，HIR
structure `37 passed / 105 subtests`；builder/MIR composition-root 与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-01 PRE-002 HIR builder/generated-visitor boundary closure：builder 的手写 visitor 与 ANTLR 生成 visitor 通过静态最小 contract 分离，运行时
dispatch 保持真实生成基类；token `getText` 经中性边界访问，未改生成文件。HIR core structure `7 passed / 26 subtests`，CST getter 剩余 37 条静态
诊断及完整 builder/ANTLR 门禁仍未完成。
2026-10-01 PRE-002 HIR expression-inference host closure：expression inference 语法单元通过静态 `ExpressionInferenceHost` 解耦
grounding/operator/sequence 与 delegated expression 协作者，运行时不注入 host MRO；目标 BasedPyright/Ruff/compileall 通过，semantic
host/expression `14 passed / 55 subtests`，手写 `cyc/` 排除生成源后剩余 `2,707 errors`。
2026-10-01 PRE-002 HIR builtin-call inference host closure：builtin-call 语法单元以静态 host contract 解耦 builtin 名称/属性分派、容器 iterator/view、
primitive method 与 alloc/dealloc 协作者；运行时不注入 host MRO。目标 BasedPyright/Ruff/compileall 通过，相关回归 `176 passed / 8 subtests`，手写 `cyc/`
排除生成源后剩余 `2,616 errors`。
2026-10-01 PRE-002 HIR match-flow inference host closure：match case narrowing、flow snapshot/intersection、destructor assignment 与 class/tuple
pattern 语法职责改由静态 host contract 显式消费，运行时不注入 host MRO；目标 BasedPyright/Ruff/compileall 通过，相关回归 `181 passed /
24 subtests`，手写 `cyc/` 排除生成源后剩余 `2,529 errors`。
2026-10-01 PRE-002 HIR variable-inference host closure：变量声明/重定义、protocol/variant storage、type-object/callable alias 与 destructor
receiver 语法职责通过静态 host contract 解耦，运行时不注入 host MRO；目标 BasedPyright/Ruff/compileall 通过，相关回归 `188 passed / 50 subtests`，
手写 `cyc/` 排除生成源后剩余 `2,446 errors`。
2026-10-01 PRE-002 HIR constructor-inference host closure：new/placement-new、array construction、constructor overload、keyword unpack 与
class-constraint specialization 语法职责通过静态 host contract 解耦，运行时不注入 host MRO；目标 BasedPyright/Ruff/compileall 通过，相关回归
`186 passed / 42 subtests`，手写 `cyc/` 排除生成源后剩余 `2,376 errors`。
2026-10-01 PRE-002 HIR class-inference host closure：class/protocol normalization、associated-type closure、field collection/conflict 与
interface default validation 语法职责通过静态 host contract 解耦，运行时不注入 host MRO；目标 BasedPyright/Ruff/compileall 通过，相关回归
`188 passed / 42 subtests`，手写 `cyc/` 排除生成源后剩余 `2,292 errors`。
2026-10-01 PRE-003 strict coding-standard residual closure：builder 静态 visitor、MirLowerer session properties、global fragment ignore 与 variant
probe module-name state 的规范残留已清理；全仓手写 strict `934 modules / 0 findings`，Ruff/feature ownership 通过，HIR/MIR/codegen 回归
`164 passed / 42 subtests`。生成文件仍按统一 manifest 排除，未修改生成物。
2026-10-01 当前全仓静态库存复核：`cyc/` 排除生成源后 `2,292 errors / 7,384 warnings`，`typeflow/` `0 errors / 7,772 warnings`，`tools/` `0 errors /
6,036 warnings`；手写 coding-standard strict `934 modules / 0 findings`，feature ownership/import-policy 0 findings。完整 composition-root
session/collaborator 与 PRE-013 行为、ABI、LLJIT/native 验证仍登记为未完成。
2026-10-01 PRE-002 HIR function-context host closure：函数上下文语法职责通过静态 `FunctionInferenceHost` 解耦函数体/模板/参数/返回 ABI 协作，
运行时不注入 host MRO；目标 BasedPyright/Ruff/compileall/feature ownership 通过，semantic scope/HIR `241 passed / 8 subtests`。手写 `cyc/`
排除生成源后剩余 `2,238 errors / 7,267 warnings`；builder CST、三大 composition-root 完整迁移和最终 ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR inference-state traversal typing cleanup：推断缓存清理器改用 `Sequence[HirNode]` 协变遍历边界，覆盖各类 expression/
statement 子列表而不改变递归顺序或清零字段；目标 BasedPyright/Ruff/compileall 通过，semantic scope/HIR `241 passed / 8 subtests`。HIR
semantic package 错误由 332 降至 316，loops/variant/calls 及 composition-root、最终 ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR class-assignment host closure：class value assignment 语法职责通过静态 `ClassAssignInferenceHost` 解耦 `__assign__`
overload、assignability、参数补全与 class registry 协作，运行时不注入 host MRO；目标 BasedPyright/Ruff/compileall 通过，semantic scope/HIR
`241 passed / 8 subtests`。HIR semantic package 错误由 316 降至 299，loops/variant/calls/operator 及最终 composition-root/ABI/LLJIT/native
验证仍未完成。
2026-10-01 PRE-002 HIR name-resolution flow contract alignment：名称解析 flow 的 static condition/type、scope marker、branch ambiguity 与
outer read/write 片段在静态分支继承 `FlowNameResolutionContext`，运行时仍为空 base，不改变名称绑定顺序；目标 BasedPyright/Ruff/compileall 通过，
semantic scope/HIR `241 passed / 8 subtests`。HIR semantic package 错误由 299 降至 266，loops/variant/calls、bindings/exprs 及最终
composition-root/ABI/LLJIT/native 验证仍未完成。
2026-10-02 PRE-013 final inventory snapshot：提交 `6604d412` 后工作树干净；BasedPyright `cyc/` 为 703 modules、`1,931 errors / 9,242 warnings`，扩展到 `cyc + typeflow + tools` 为 1,017 modules、仍 `1,931 errors / 23,050 warnings`。typeflow/tools 未新增 error，但 warning debt、MIR 其余静态错误、完整 composition-root、长函数与最终 ABI/LLJIT/native gate 仍待处理；生成 grammar/registry 与 `lljit/` 未修改。
2026-10-02 PRE-002 MIR lifetime host contract closure：`lifetimes.py` 按 `new`/`del` 语法职责拆出静态 `LifetimeLoweringHost`，收敛 array constructor cleanup、constructor invocation、zero-cost unwind 与 storage/ABI boundary；未修改 grammar/generated source，保持对象/数组 ownership、cleanup 顺序与 payload。目标 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 与 heap lifecycle `93 passed`、MIR EH + exception integration `425 passed / 35 subtests` 通过；MIR `788 -> 750 errors`。
2026-10-02 PRE-002 MIR exception-state/clean-vref host closure：`exception_state_ops.py` 与 `exception_context.py` 按异常状态与 clean-vref 调用职责拆出静态 host contract；`.pyi` 同步修正 Protocol、overload、TypeGuard 与参数边界，未修改 grammar/generated source，保持 zero-cost EH、legacy boundary 与 payload ownership。目标 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 与 clean-vref/exception ABI `74 passed`、MIR EH + exception integration `445 passed / 35 subtests` 通过；MIR `750 -> 681 errors`。
2026-10-02 PRE-002 MIR control-flow host contract closure：`control_flow.py` 按 if/while、静态条件、`isinstance` narrowing 与 break/continue cleanup 职责收敛 host contract，`match_control_flow_host.pyi` 同步声明 loop/binding/type capability；未修改 grammar/generated source，保持 CFG、narrowing、finally/catch 生命周期与 ownership。目标 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 与 heap lifecycle `43 passed`、MIR EH + exception integration `425 passed / 35 subtests` 通过；MIR `681 -> 646 errors`。associated-type class-interface vref 用例的 HIR TypeInferrer 基线失败已记录。
2026-10-02 PRE-002 MIR type-helper host contract closure：`type_helpers.py` 按职责拆出静态 `_TypeHelperHost`，收敛 canonical type、protocol/class-interface、iterator metadata、variant index 与 primitive grounding 边界；未修改 grammar/generated source，显式 cast 保留原位类型 mutation 行为。目标 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 与 type identity/ref/variant、attribute/EH 窄回归 `170 passed`、exception integration `282 passed / 35 subtests` 通过；MIR `825 -> 788 errors`，剩余 MIR/composition-root、生成边界和最终 ABI/LLJIT/native 验证仍为待办。
2026-10-02 PRE-002 MIR dict-view iterator host closure：dict-view iterator 语法单元通过静态循环/metadata contract 解耦 target binding、value
projection、CFG 与 callable-storage 协作；未修改 ANTLR/generated source，iterator metadata、enumerate source 和 type name 均在边界显式收窄，
运行时 ownership、cleanup、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership
通过；iterator/EH `212 passed / 10 subtests`，exception integration `282 passed / 35 subtests`；MIR `1,279 -> 1,227 errors`，剩余 iterator/loop、
composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-02 PRE-002 MIR list-membership CFG contract closure：list membership 语法单元通过窄 lowering host 与 typed CFG blocks 解耦；未修改
ANTLR/generated source，index scan、短路分支、结果 ownership、cleanup、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors`、
Ruff/compileall/coding-standard/feature ownership 通过；expression/EH `150 passed / 10 subtests`，exception integration `282 passed / 35 subtests`；
MIR `1,227 -> 1,187 errors`，剩余 loop/iterator、composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-02 PRE-002 MIR hash-backed loop host closure：dict/set hash-loop 语法单元通过静态 loop contract 解耦 target binding、set metadata、
occupied-slot CFG 与 cleanup；未修改 ANTLR/generated source，enumerate source 在边界收窄为 `HirCall`，iteration 顺序、ownership、zero-cost EH 与
ABI 保持不变。目标 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`，exception
integration `282 passed / 35 subtests`；MIR `1,187 -> 1,164 errors`，剩余 iterator/loop、composition-root、生成边界与最终 ABI/LLJIT/native
验证仍列为未完成。
2026-10-02 PRE-002 MIR array-index loop host closure：数组 index/enumerate 循环语法单元通过静态 `_ArrayIndexLoopHost` contract 解耦 target binding、固定长度 CFG、callable-storage metadata 与 cleanup；未修改 ANTLR/generated source，`enumerate` source 在边界收窄为 `HirCall`，遍历顺序、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors`（18 warnings）、Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`。MIR 全包由 `1,164` 降至 `1,147 errors / 3,519 warnings`，剩余 loop/composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-02 PRE-002 MIR array-iterator loop host closure：保存型数组迭代器语法单元通过静态 `_ArrayIteratorLoopHost` contract 解耦 state slots、target binding、callable metadata、CFG 与 cleanup；未修改 ANTLR/generated source，`enumerate` source 在边界收窄为 `HirCall`，state 更新、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 60 warnings`、Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`，exception integration `282 passed / 35 subtests`；MIR `1,147 -> 1,118 errors / 3,438 warnings`，其余 loop/composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-02 PRE-002 MIR tuple-iterator loop host closure：tuple iterator 语法单元通过静态 `_TupleIteratorLoopHost` contract 解耦 tuple/index slots、case dispatch、target binding、callable ABI 与 cleanup；未修改 ANTLR/generated source，`enumerate` source 在边界收窄为 `HirCall`，case 顺序、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 72 warnings`、Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`，exception integration `282 passed / 35 subtests`；MIR `1,118 -> 1,085 errors / 3,328 warnings`，其余 loop/composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-02 PRE-002 MIR list-iterator loop host closure：保存型 list iterator 语法单元通过静态 `_ListIteratorLoopHost` contract 解耦 list/index/owned slots、target binding、元素 callable metadata、CFG 与 cleanup；未修改 ANTLR/generated source，`enumerate` source 在边界收窄为 `HirCall`，iterator state、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 68 warnings`、Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`，exception integration `282 passed / 35 subtests`；MIR `1,085 -> 1,050 errors / 3,253 warnings`，其余 loop/composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-02 PRE-002 MIR range loop host closure：range 语法单元通过静态 `_RangeLoopHost` contract 解耦参数 lowering、方向条件、target binding、CFG 与 cleanup；未修改 ANTLR/generated source，source 在边界收窄为 `HirCall`，step=0、正/负步进语义、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 36 warnings`、Ruff/compileall/coding-standard/feature ownership 通过；range/typeflow `17 passed`，exception integration `282 passed / 35 subtests`；MIR `1,050 -> 1,032 errors / 3,182 warnings`，其余 loop/composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-02 PRE-002 MIR sequence-protocol loop host closure：sequence protocol 语法单元通过静态 `_SequenceLoopHost` contract 解耦 `__len__`/`__getitem__` receiver、method dispatch、index CFG、target binding 与 zero-cost unwind；未修改 ANTLR/generated source，`enumerate` source 在边界收窄为 `HirCall`，sequence 顺序、vref clean ABI、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 54 warnings`、Ruff/compileall/coding-standard/feature ownership 通过；sequence/EH `54 passed`，exception integration `282 passed / 35 subtests`；MIR `1,032 -> 1,004 errors / 3,071 warnings`，其余 loop/composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-02 PRE-002 MIR hash-iterator loop host closure：dict/set iterator 语法单元通过静态 `_HashIteratorLoopHost` contract 解耦 collection/index/owned slots、target binding、set callable metadata、occupied-slot CFG 与 cleanup；未修改 ANTLR/generated source，`enumerate` source 在边界收窄为 `HirCall`，iteration 顺序、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 73 warnings`、Ruff/compileall/coding-standard/feature ownership 通过；iterator/EH `205 passed`，exception integration `282 passed / 35 subtests`；MIR `1,004 -> 970 errors / 3,000 warnings`，其余 loop/composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-02 PRE-002 MIR loop composition host closure：loop composition 语法单元通过静态 `_LoopHost` contract 收敛 range/container/iterator/sequence protocol dispatch、target binding、tuple unpack 与 cleanup；未修改 ANTLR/generated source，未知 iterable type 显式走 general-loop error 边界，分派优先级、循环语义、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 68 warnings`、Ruff/compileall/coding-standard/feature ownership 通过；container/loop/EH `69 passed`，exception integration `282 passed / 35 subtests`；MIR `970 -> 916 errors / 2,986 warnings`，其余 loop/composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-02 PRE-002 MIR dict-view storage/loop host closure：dict-view 语法单元通过静态 `_DictViewHost` contract 解耦 storage 初始化、borrowed source ownership、key/value projection、items tuple materialization、index CFG 与 target metadata；未修改 ANTLR/generated source，enumerate source 在边界收窄为 `HirCall`，view 生命周期、ownership、zero-cost EH 与 ABI 保持不变。目标 BasedPyright `0 errors / 95 warnings`、Ruff/compileall/coding-standard/feature ownership 通过；dict-view/EH `19 passed`，exception integration `282 passed / 35 subtests`；MIR `916 -> 873 errors / 2,936 warnings`，其余 loop/composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-02 PRE-002 MIR iterator-protocol loop host closure：iterator protocol 语法单元通过静态 `_IteratorLoopHost` contract 解耦 `__iter__`/`__next__` receiver、resolved dispatch、StopIteration zero-cost EH layout、vref clean ABI 与 loop target/cleanup；未修改 ANTLR/generated source，`enumerate` source 在边界收窄为 `HirCall`，异常转移、ownership 与 ABI 保持不变。目标 BasedPyright `0 errors / 90 warnings`、Ruff/compileall/coding-standard/feature ownership 通过；iterator protocol/EH `74 passed`，exception integration `282 passed / 35 subtests`；MIR `873 -> 825 errors / 2,845 warnings`，其余 loop/composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为未完成。
2026-10-01 PRE-002 MIR expression lowering host closure：unary/attribute、binary/operator-call 与 dispatch/value 三个语法单元通过静态
`ExpressionLoweringContext` contract 解耦；未修改 ANTLR/generated source，运行时 MRO、value ownership、cleanup、zero-cost EH 与 ABI 保持不变。
目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；表达式/EH `157 passed / 10 subtests`，exception
integration `282 passed / 35 subtests`；MIR `1,474 -> 1,335 errors`。剩余 MIR composition-root、生成边界与最终 ABI/LLJIT/native 验证仍列为
未完成。
2026-10-01 PRE-002 HIR statement-builder contract closure：statement 语法单元通过静态 `BuilderVisitorHost` 消费 visitor/type/arglist/name/
assignment capability；required-context、expression narrowing 和 parser text 均在 fragment 边界处理，没有修改生成 grammar。目标文件 BasedPyright
`0 errors / 20 warnings`，Ruff/compileall/feature ownership 与 HIR core `9 passed / 31 subtests` 通过；HIR `191 -> 123 errors`，全仓手写
`cyc/` `2,903 -> 2,835 errors`。expression builder、MIR 与最终 ABI/LLJIT/native 验证仍是待办。
2026-10-01 PRE-002 HIR expression-builder contract closure：expression 语法单元的 operator/literal/container/lambda/argument/slice/assignment
visitor 边界已完成，`_many` 只规范化 ANTLR accessor 形态，不改变节点顺序或 ownership；算术第二操作数回归已用基线对比和 overload integration 定向
测试确认。目标文件 BasedPyright `0 errors / 23 warnings`，HIR semantic package `0 errors / 448 warnings`；手写 `cyc/` `2,835 -> 2,712 errors`。
MIR、生成语法与最终 ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 MIR assignment-target storage contract closure：assignment 目标存储语法职责通过静态 `AssignmentLoweringHost` 消费
target-type、subscript/dict store capability；只修改静态 contract，不改变 cleanup/ownership 或生成 grammar。目标文件 BasedPyright `0 errors /
11 warnings`，assignment/expression dependency `12 passed / 10 subtests`；MIR `1,569 -> 1,560 errors`，其余 MIR 与 ABI/LLJIT/native 验证仍为
待办。
2026-10-01 PRE-002 MIR ternary/subscript expression host closure：三元/下标读取语法单元改用静态 `ExpressionLoweringContext` 消费 lowering、
narrowing、slice/tuple 与 sequence getitem capability；未改变 zero-cost EH、cleanup 或生成 grammar。目标文件 BasedPyright `0 errors / 2 warnings`，
相关 MIR/assignment 回归 `155 passed / 10 subtests`；MIR `1,560 -> 1,539 errors`，其余 MIR 与最终 ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 MIR callable-child projection host closure：callable child ABI projection 通过静态 `ExpressionHelperHost` boundary 收敛，覆盖
container/tuple/variant metadata 递归 fallback；未改变 ownership 或生成 grammar。目标文件 BasedPyright `0 errors / 2 warnings`，MIR assignment/
EH `148 passed`；MIR `1,539 -> 1,503 errors`。callable-storage codegen setter 失败已与基线一致，独立待办仍保留。
2026-10-01 PRE-002 MIR tuple-index loop host closure：tuple 静态展开循环通过 `_TupleIndexLoopHost` 消费 loop/scope、callable projection、
variant coercion 与 lvalue capability；未改变 grammar、展开顺序或 ownership。目标文件 BasedPyright `0 errors / 41 warnings`，tuple integration
`59 passed`；MIR `1,503 -> 1,474 errors`，其余 iterator/loop 与最终 ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR exception-effect boundary typing closure：异常 effect resolver protocol 与 analyzer 的只读遍历边界已完成，使用
`Sequence`/`Mapping` 支持 statement body、keyword-unpack 与 optional expression 的协变传递；没有修改 grammar/generated source 或 EH 行为。
目标文件 BasedPyright `0 errors / 3 warnings`、Ruff/compileall 通过，精准回归 `18 passed`；HIR `205 -> 191 errors`，全仓手写 `cyc/`
`2,916 -> 2,903 errors`。builder expression/statement、MIR、生成语法与最终 ABI/LLJIT/native 验证仍为待办。
2026-10-01 PRE-013 latest inventory snapshot：coding-standard strict 为 `945 modules / 0 findings`，feature ownership/import-policy
通过；HIR `191 errors / 623 warnings`，手写 `cyc/` `2,903 errors / 11,130 warnings`。builder expression/statement、MIR、生成边界以及
composition-root、ABI、LLJIT/native 长门禁仍未完成，历史快照仅作变更轨迹记录。
2026-10-01 PRE-013 semantic HIR closure snapshot：semantic analysis 147 modules 已达 BasedPyright `0 errors / 318 warnings`，全仓 strict
coding-standard `944 modules / 0 findings` 与 feature ownership 通过；operator/type-alias/variant/exception/call/loop host 解耦和对应回归已记录。
待办边界明确为 HIR builders `268`、MIR `1,568`、ANTLR grammar `1,037`、grounding `43` 及少量 profiler/tools/codegen 静态错误；TypeFlow/tools
为 `0 errors` 但 warning 库存 `7,772`/`6,036`，最终 composition-root/ABI/LLJIT/native 验证仍待执行。
2026-10-01 PRE-002 HIR builder core contract closure：builder 顶层/CST helper、parameter/generic/class member 边界与 constructor/reference/type
fragment 的静态 visitor contract 已对齐，保持 ANTLR traversal 和节点构造顺序。四个 builder core 模块 BasedPyright `0 errors`，Ruff/compileall/
coding-standard strict 通过；HIR 全包错误由 268 降至 205，全仓由 2,979 降至 2,916；expression/statement builder 与最终门禁仍待处理。
2026-10-01 PRE-002 HIR call resolution host closure：call 语法职责通过静态 `CallInferenceHost` 解耦 overload、runtime keyword unpack、argument
coercion、protocol/variant boxing 与 destructor boundary；generic call state 使用 sequence contract，保持 candidate/参数补全顺序。目标
BasedPyright/Ruff/compileall/feature ownership 通过，call/operator structure `25 passed / 79 subtests`；HIR semantic package 错误由 93 降至 70，
loops 及最终 composition-root/ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR loop inference host closure：for-loop 语法职责通过静态 `LoopInferenceHost` 解耦 iterator/sequence protocol、target
assignment、statement inference 与 cref coercion；保持 iterable family 分派、target arity 与 loop dispatch metadata。目标 BasedPyright semantic
package `0 errors`、Ruff/compileall/coding-standard strict/feature ownership 通过，loop/scope `245 passed`；HIR semantic package 错误由 70 降至 0，
最终 composition-root/ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR host contract signature harmonization：variant/call/loop/protocol 的共享 method lookup、constructor union 与 overload-view
contract 对齐，保持运行时 MRO/行为不变；仅改静态 `.pyi`，semantic package BasedPyright `0 errors` 保持。
2026-10-01 PRE-002 HIR operator overload host closure：operator 语法职责通过静态 `OperatorInferenceHost` 解耦 receiver lookup、callable
parameter、class-constraint specialization、argument coercion 与 expression resolution；运行时不注入 host MRO，保持 candidate/metadata 顺序。
目标 BasedPyright/Ruff/compileall/feature ownership 通过，operator integration 与 call/generic structure `25 passed / 79 subtests`；HIR semantic
package 错误由 183 降至 159，loops/variant/calls/exceptions 与最终 composition-root/ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR variant storage/method host closure：variant 语法职责通过静态 `VariantTypeSupportHost` 解耦 storage coercion、cref/
type-object binding、call argument completion 与 method lookup；运行时保持原 MRO，variant member 顺序与静态方法筛选不变。目标
BasedPyright/Ruff/compileall/feature ownership 通过，scope semantic `239 passed`；HIR semantic package 错误由 154 降至 117，loops/calls/
exceptions 及最终 composition-root/ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR exception raise host closure：exception 语法职责通过静态 `ExceptionInferenceHost` 解耦 function context、constructor
resolution、class registry 与 deleted-ref marker；保持 built-in/user 判定、destructor gate 和 raise metadata。目标 BasedPyright/Ruff/compileall
通过，exception integration/feature `294 passed / 35 subtests`；HIR semantic package 错误由 117 降至 93，loops/calls 及最终
composition-root/ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR type-alias scope-view closure：type-alias fallback 节点的 scope 写入通过显式 `SemanticScopeView` boundary，type-
argument scope 仅通过受控 `object` cast 还原 concrete `HirScope`，保持 alias lookup/fallback 顺序。目标 BasedPyright/Ruff/compileall 通过，
name-resolution/scope `267 passed / 53 subtests`；HIR semantic package 错误由 159 降至 154，loops/variant/calls/exceptions 及最终
composition-root/ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR name-binding/expression contract closure：top-level binding 与 expression name-resolution 按职责使用静态 host contract，
import mode 统一为 `BindingMode`，NameResolver scope state 明确由 property/backing owner 管理，concrete scope view 仅在边界 cast；kw-unpack
重复解析已清理。目标 BasedPyright/Ruff/compileall 通过，name-resolution flow/body/statement 与 scope integration `249 passed / 20 subtests`。
HIR semantic package 错误由 266 降至 235，loops/variant/calls/exceptions/operator 及最终 composition-root/ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR flow contract and tuple residual closure：flow state/if、reachability、loop-break、for/try 片段按静态
`FlowInferenceContext` contract 解耦，保留运行时空 base；tuple helper、statement/function host overload 与 interface protocol state 已对齐。
目标 BasedPyright/Ruff/compileall/coding-standard/feature ownership 通过，flow/name-resolution/scope `268 passed / 51 subtests`。HIR semantic
package 错误由 235 降至 196，loops/variant/calls/exceptions/operator 及最终 composition-root/ABI/LLJIT/native 验证仍未完成。
2026-10-01 PRE-002 HIR reference/generic/scope residual closure：cref readonly/tuple-lvalue/slice/exception-field 协作通过静态 host contract
明确，generic class scope rebuild 与 statement scope 使用 concrete owner + scope-view boundary；目标 BasedPyright/Ruff/compileall 通过，
semantic/name-resolution `251 passed / 26 subtests`。HIR semantic package 错误由 196 降至 183，loops/variant/calls/exceptions/operator 及最终
composition-root/ABI/LLJIT/native 验证仍未完成。
2026-10-02 PRE-002 MIR class-match pattern host contract closure：`match_pattern_class_conditions.py` 与 `match_pattern_contract.py` 通过静态 `MatchPatternLoweringContext` Protocol 收敛 class-pattern 条件、variant member selection、vref runtime type-check、class-base address adjustment 与 field/subpattern dispatch；保持 match CFG、variant tag、vref ABI、ownership 与 cleanup。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；match scope integration `132 passed / 109 deselected`，MIR EH + exception integration `425 passed / 35 subtests`；MIR `646 -> 583 errors / 2,730 warnings`。其余 MIR、完整 composition-root/session 解耦、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR callable tracking/result storage contract closure：`callable_tracking.py` 通过 TYPE_CHECKING-only `_CallableTrackingHost` 明确 clean-callable 名称证明、容器/iterator storage 分类与赋值更新；`expression_result_storage.py` 通过 `FunctionLoweringHost` 统一结果 callable-storage ABI、ref-inner ABI 与递归 metadata 传播，保持 ownership、cleanup、zero-cost EH 与 native ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；MIR EH + exception integration `425 passed / 35 subtests`；callable-storage ABI `623 passed / 38 subtests`，另有 4 个既有 `_hir_class_map` property setter 基线失败。MIR 当前 `527 errors / 2,686 warnings`，其余 MIR、完整 composition-root/session、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR attribute-call dispatch host contract closure：`attribute_call_dispatch.py` 通过 TYPE_CHECKING-only `_AttributeCallDispatchHost` 与 `AttributeCallLoweringContext` Protocol 收敛 module/static/variant/vref/primitive/collection/class dispatch 编排；保持 resolved metadata、call argument ownership、cleanup、zero-cost invoke 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；attribute-call dependency、call-expression structure 与 MIR EH `160 passed / 42 subtests`；MIR 当前 `482 errors / 2,636 warnings`。剩余 composition-root、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR scalar slot helper host closure：`scalar_slots.py` 的 primitive slot alloc/load/store helper 统一声明 `FunctionLoweringHost` 静态宿主，并补齐 `_store_var` contract；保持 MIR alloca/load/store 形状、primitive 类型、cleanup 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；MIR EH/attribute dependency `150 passed`；MIR 当前 `462 errors / 2,561 warnings`。剩余 MIR、完整 composition-root/session、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR expression signature metadata host closure：`expression_signature_metadata.py` 与 `expression_helper_host.pyi` 将 tuple/list/dict callable ABI projection、storage type hint 与 clean callable 判定纳入 `ExpressionHelperHost` Protocol；保持递归 metadata、callable ABI、ownership 与 native layout。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；callable-storage/MIR EH `341 passed / 3 subtests`，另有 4 个既有 `_hir_class_map` property setter 基线失败；MIR 当前 `430 errors / 2,557 warnings`。剩余 MIR、完整 composition-root/session、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR lvalue host contract closure：`expression_host.pyi`/`lvalue_host.pyi` 提升为可组合 Protocol，并为 `lvalues.py` 补齐 slice index/field helper contract；保持 lvalue 地址选择、narrowing、temporary ownership、cleanup、MIR GEP/SLICE ABI 与 native boundary。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；lvalue/EH/attribute/callable `348 passed / 3 subtests`，另有 4 个既有 `_hir_class_map` setter 基线失败；MIR 当前 `425 errors / 2,545 warnings`。剩余 MIR、完整 composition-root/session、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR match control-flow host closure：`match_control_flow.py` 与 `match_control_flow_host.pyi` 补齐 match subject/case condition/body、pattern binding、narrowing 与 literal/tuple/class dispatch contract，并收窄 canonical tuple subject；保持 case CFG、guard 顺序、narrowing stack、binding cleanup、variant/vref ABI 与 zero-cost EH。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；match scope + MIR EH `138 passed / 246 deselected`；MIR 当前 `408 errors / 2,516 warnings`。剩余 MIR、完整 composition-root/session、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR contains dispatch host contract closure：`contains_calls.py` 通过 TYPE_CHECKING-only `_ContainsCallHost` 收敛 list/array/tuple/hash membership dispatch、callable metadata projection 与 resolved result type；保持 contains opcode、容器语义、ownership、cleanup、zero-cost EH 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；attribute-call/MIR EH `150 passed`；MIR 当前 `392 errors / 2,488 warnings`。剩余 MIR、完整 composition-root/session、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR assignment overwrite cleanup contract closure：`assignment_lowering_contract.py` 将覆盖赋值 tuple/array/container/callable destructor helpers 纳入 `AssignmentLoweringHost` Protocol，`assignment_overwrite_cleanup.py` 入口显式消费该 contract；保持递归 cleanup、callable metadata、variant/class destructor、zero-cost EH 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；assignment/cleanup/MIR EH `163 passed / 29 subtests`；MIR 当前 `365 errors / 2,437 warnings`。剩余 MIR、完整 composition-root/session、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR cleanup host contract closure：`cleanup_contract.py` 的 TYPE_CHECKING 宿主提升为可组合 `CleanupLoweringContext` Protocol，补齐 class destructor、recursive field cleanup、iterator callable metadata 与 cleanup-kind contract；`cleanup_scope_stack.py` 初始化 range context，保持 cleanup 逆序、guard、zero-cost unwind、payload ownership 与 ABI。cleanup class/owned/ownership/scope 目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；cleanup/MIR EH `158 passed / 29 subtests`；MIR 当前 `297 errors / 2,422 warnings`。剩余 MIR、完整 composition-root/session、membership/constructor、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR membership host contract closure：`membership.py`、`sequence_membership.py`、`array_membership.py`、`tuple_membership.py` 与 `array_membership_host.pyi` 收敛 container/sequence/array/tuple membership dispatch、循环 slot、tuple comparison 与 callable metadata contract；保持 `in/not in` 语义、短路顺序、MIR opcode、ownership、cleanup、zero-cost EH 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；membership/attribute/cleanup/MIR EH `158 passed / 18 subtests`；MIR 当前 `256 errors / 2,276 warnings`。剩余 MIR、完整 composition-root/session、attribute/constructor、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR attribute collection/constructor/class-assignment closure：`attribute_call_collections.py` 补齐 list/set/dict mutation、class owner lookup 与 parameter matching contract；`constructors.py` 统一消费 `FunctionLoweringHost` 的 constructor/owned-argument/EH 能力；`class_assign.py` 通过 TYPE_CHECKING-only `_ClassAssignHost` 收敛 global cleanup EH 与 resolved `__assign__` call。保持 method dispatch、ownership、cleanup、zero-cost invoke 与 ABI。目标文件 BasedPyright `0 errors`、Ruff/compileall/coding-standard/feature ownership 通过；class-assign/attribute/MIR EH `176 passed`；MIR 当前 `232 errors / 2,229 warnings`。剩余 MIR、完整 composition-root/session、EH/vref/match 特殊边界、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR vref/match/finally-loop contract closure：`attribute_call_host.pyi` 补齐 clean-vref invoke、owned-argument 与 string primitive dispatch contract；`match_pattern_contract.py` 补齐 literal/tuple 条件和 tuple/variant binding contract；`exception_finally_host.pyi` 补齐 finally-loop 分支/叶子分析能力。保持 vref clean ABI、match CFG、variant ownership、finally zero-cost EH 与 payload 生命周期。目标文件 BasedPyright `0 errors`、Ruff 通过；attribute/match/MIR EH `152 passed`；MIR 当前 `210 errors / 2,175 warnings`。剩余 MIR 主要集中在 `lower.py` composition root（142）及少量 assignment/EH/iterator/expression contract；完整 composition-root/session 解耦、特殊长函数、生成边界与 PRE-013 最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-002 MIR exception host signature closure：对齐 `exception_unwind_host.pyi` 与 `exception_lowering_host.pyi` 的继承契约，统一 `_complete_call_args`、exception class matching、payload binding、alias/redefine 与 exception-record helper 的参数名称、可选性和默认值；仅修正静态协作边界，不改变 zero-cost EH、payload ownership 或 runtime ABI。host contract 目标 BasedPyright `0 errors`；MIR `210 -> 202 errors / 2,175 warnings`，剩余主要集中在 `lower.py` composition root（142）、assignment orchestration、iterator/expression contracts；最终全量 gate 与长函数拆分仍未完成。
2026-10-02 PRE-002 MIR shared signature tail：继续统一 composition-root 私有参数名、可选类型与 cleanup/sequence/dict-view 边界；MIR `62 -> 16 errors / 2,149 warnings`，`425 passed / 35 subtests`。剩余重复 protocol 与 metadata/module-session 类型边界已记录为后续静态收口项；最终 ABI/LLJIT/native gate 仍未完成。
2026-10-02 PRE-002 MIR shared contract extraction：`HashIteratorSpec`/`DictViewMembershipBlocks` 已移入独立 contract 模块，MIR BasedPyright 达到 `0 errors / 2,149 warnings`，EH/exception `425 passed / 35 subtests`。该结果只覆盖 MIR 静态包与窄行为回归，不代表全仓规范、composition-root 全部职责、ABI 或 LLJIT/native gate 已完成。
2026-10-02 最终验证刷新：static-true `while` 无 `break` 的不可达 merge 已通过显式 loop cleanup 状态修复并提交 `43a947cf`；全量 unit `4557 passed / 2131 subtests`、全量 integration `1738 passed / 213 subtests`、LLJIT 子模块 `242 passed`、ABI/provider/native/LLJIT 窄门禁 `433 passed / 40 subtests`。compileall、Ruff、coding-standard `947 modules / 0 findings`、dependency 与 feature ownership 均通过。
本轮审计边界保持不变：ANTLR、生成 registry/Unicode 数据和 `lljit/` 子模块未修改；三大 composition root 的完整 session/collaborator 解耦、特殊长函数/大模块实际拆分、全仓 BasedPyright 0/0 仍记录为未完成，不以行为门禁绿替代结构性完成证明。
2026-10-02 MIR owner 边界刷新：`MirFunctionContextState` 接管 current block/变量表，54 个 MIR fragment/Protocol 统一 property + setter；`basedpyright cyc/mir` `0 errors`，MIR EH/capability/scope `385 passed`，提交 `12b57af5`。运行时 MRO、cleanup、zero-cost EH、payload ownership 与 ABI 未改变；完整 composition-root session 迁移仍列为待办。
2026-10-02 HIR override contract 刷新：`TypeInferrer` 5 个 host override 补齐 `@override`，目标 BasedPyright `0 errors / 0 warnings`，HIR contract 结构测试 `9 passed / 34 subtests`，提交 `88c8d66c`；不改变 semantic inference 顺序或诊断行为。

2026-10-02 MIR cleanup ownership 刷新：`MirFunctionContextState` 接管 cleanup entries；`MirLowerer`、异常 lowering state 与相关静态 host contract 统一通过 property + setter 访问唯一 cleanup 列表。独立 EH probe 的 MRO 初始化保留最小 context，compileall、Ruff、coding-standard `947 modules / 0 findings`、目标 BasedPyright `0 errors` 与 MIR EH/capability/scope `385 passed` 均通过。未改变 cleanup 顺序、zero-cost EH、payload ownership、MIR/LLVM ABI 或生成语法；完整 composition-root session/collaborator 迁移仍待完成。

2026-10-02 handwritten type-error boundary 刷新：`basedpyright cyc typeflow tools` 的 `1,073` 个 error 全部来自
`cyc/grammar` 与 `cyc/grounding` 已登记生成/来源边界；手写实现 error-level 为 0，warning 库存为 `22,225`。审计继续
区分生成产物与手写重构债务，不将 warning 清理、特殊长函数或 composition-root 完整迁移伪装为已完成。

2026-10-02 low-risk warning cleanup：移除无效 pyright ignore、修正 profiler `Generator` 类型与 primitive symbol 公开导入；
codegen/vref/profiler/primitive gate 精准回归 `240 passed / 49 subtests`，BasedPyright warning `22,225 -> 22,215`，未修改 ANTLR、
生成 registry/Unicode 数据或 `lljit/` 子模块。

2026-10-02 explicit diagnostic-string cleanup：build backend、linker capability、module-load 与 builtin-call 的错误消息改为显式
字符串拼接，build backend `24 passed`；BasedPyright warning `22,215 -> 22,209`，未改变 grammar、MIR/LLVM ABI、zero-cost EH 或生成物。

2026-10-02 HIR builtin-call override closure：`builtin_calls.py` 的 14 个真实 `BuiltinCallInferenceHost` 覆盖点补齐 `@override`，
并收窄 primitive argument metadata；目标模块 BasedPyright `0 errors / 0 warnings`，iterator/container 回归 `195 passed`，全量 warning
`22,209 -> 22,190`。未改变语义推导顺序、grammar、MIR/LLVM ABI 或生成文件。

2026-10-02 HIR class-inference override closure：`classes.py` 的 18 个真实 `ClassInferenceHost` 覆盖点补齐 `@override`；结构/scope/
class-assign 回归 `277 passed / 35 subtests`，全量 warning `22,190 -> 22,172`。未改变 class/protocol/associated-type 推导、grammar 或 ABI。

2026-10-02 HIR expression/call override closure：`expressions.py` 的 9 个 expression host 与 `calls.py` 的 5 个 call host 覆盖点补齐
`@override`；两个目标模块 BasedPyright `0 errors / 0 warnings`，semantic/scope 回归 `243 passed / 13 subtests`，全量 warning
`22,172 -> 22,158`。未改变 expression/call 解析、grammar 或 ABI。

2026-10-02 MIR control-flow override closure：`control_flow.py` 的 17 个 `MatchControlFlowHost` 覆盖点补齐 `@override`；控制流/scope/
match/MIR EH 回归 `496 passed`，全量 warning `22,158 -> 22,141`。未改变 CFG、narrowing、cleanup、zero-cost EH、MIR/LLVM ABI 或生成物。

2026-10-02 MIR assignment-target override closure：`assignment_target_storage.py` 的 11 个 `AssignmentLoweringHost` 覆盖点补齐
`@override`；assignment/lvalue/cleanup/class-assign 回归 `42 passed / 11 subtests`，全量 warning `22,141 -> 22,130`，未改变 target
address、ownership、cleanup、MIR/LLVM ABI 或生成语法。

2026-10-02 MIR call-expression override closure：`expression_calls.py` 的 11 个 call/attribute host 覆盖点补齐 `@override`；MIR EH/
assignment/scope `387 passed`，全量 warning `22,130 -> 22,119`。未改变 direct call、owned argument、invoke、cleanup、MIR/LLVM ABI 或生成物。

2026-10-02 MIR cleanup scope owner 刷新：`MirFunctionContextState` 接管 cleanup scope stack，异常 lowering state 与 host contract
通过 property 访问唯一 owner；compileall、Ruff、coding-standard `947 modules / 0 findings`、目标 BasedPyright `0 errors` 与 MIR EH/
capability/scope `385 passed` 通过。提交 `a7104b83`；未改变 cleanup、zero-cost EH、payload ownership、MIR/LLVM ABI 或生成语法。

2026-10-02 MIR iterator-loop override closure：`iterator_loops.py` 的 `_IteratorLoopHost` 对 9 个真实继承关系补齐 `@override`，
静态契约覆盖 current function/block、class fields、zero-value/int64、scope、statement lowering 和 cleanup-unwind helper。目标
BasedPyright 无 error，iterator/EH 定向回归 `384 passed`，全量快照为 `1,073 errors / 22,110 warnings`；未修改 ANTLR、生成 registry、
Unicode 数据或 `lljit/`，也未改变 StopIteration zero-cost EH、payload ownership、cleanup 或 MIR/LLVM ABI。剩余 composition-root 完整
session/collaborator 解耦、特殊长函数/大模块拆分、warning 清理及 PRE-013 最终门禁继续列为未完成。

2026-10-02 MIR exception-host override closure：`exception_lowering_host.pyi` 的 50 个 `FunctionLoweringHost` 覆盖点补齐
`@override`；目标 BasedPyright `0 errors / 0 warnings`、异常/EH 回归 `473 passed / 119 subtests`，全量 warning
`22,110 -> 22,060`。本批只更新静态 `.pyi` contract，未修改 grammar、生成物、runtime MRO、zero-cost EH、payload ownership、
cleanup、MIR/LLVM ABI 或 `lljit/`；剩余 composition-root、特殊长函数/大模块、typeflow/tools warning 与 PRE-013 门禁保持未完成。

2026-10-02 MIR lowerer override closure：`lower.py` 的 46 个 `MirLowerer` host 继承契约补齐 `@override`；目标 BasedPyright
`0 errors / 0 warnings`、lowerer/能力/EH 结构回归 `164 passed / 32 subtests`，全量 warning `22,060 -> 22,014`。提交
`045716a0`；未修改 grammar、生成物或 `lljit/`，未改变 MRO、cleanup、zero-cost EH、payload ownership 或 MIR/LLVM ABI。
完整 composition-root/session 解耦、特殊长函数/大模块、typeflow/tools warning 与 PRE-013 最终门禁继续列为未完成。

2026-10-02 MIR match-control-flow override closure：`match_control_flow.py` 的 8 个 `MatchControlFlowHost` 覆盖点补齐
`@override`；目标无 error，保留 1 个既有 class-attribute warning；MIR/EH/依赖回归 `151 passed / 11 subtests`，全量 warning
`22,014 -> 22,006`。提交 `bebae111`；未修改 grammar、生成物或 `lljit/`，match CFG、narrowing、cleanup、zero-cost EH、payload
ownership 与 MIR/LLVM ABI 保持不变。剩余 composition-root、特殊长函数/大模块、typeflow/tools warning 与 PRE-013 门禁未完成。

2026-10-02 HIR TypeInferrer semantic-session state closure：新增 `TypeInferenceSession`，统一持有模块绑定 session 与函数推断
state；目标 BasedPyright `0 errors / 0 warnings`，semantic/metadata/scope 回归 `249 passed / 13 subtests`，全量快照保持
`1,073 errors / 22,006 warnings`。提交 `c6d94043`；未修改 grammar、生成物或 `lljit/`，未改变推断顺序、公共 API、ownership 或 ABI。
feature analyzer/service 与完整 semantic collaborator 解耦继续列为未完成。

2026-10-02 MIR MirLoweringSession state-owner closure：新增 `lowering_session.py`，统一拥有 module/function/analysis/callable-storage/
loop 状态；目标 BasedPyright `0 errors / 0 warnings`，lowerer/能力/EH/exception 回归 `438 passed / 46 subtests`，全量快照保持
`1,073 errors / 22,006 warnings`。提交 `f34b07df`；未修改 grammar、生成物或 `lljit/`，未改变 MRO、初始化顺序、cleanup、zero-cost EH、
payload ownership、MIR/LLVM ABI 或 fragment API。完整 feature collaborator、长模块拆分与 PRE-013 门禁仍未完成。

2026-10-02 LLVMCodeGen session state closure：新增 `codegen_session.py`，统一拥有 module cache、声明 context 与 grounding；目标
BasedPyright `0 errors / 0 warnings`，codegen 结构/IR factory/type/EH/function/call/memory/vref 回归 `52 passed / 106 subtests`，
全量快照保持 `1,073 errors / 22,006 warnings`。提交 `510225e6`；未修改 grammar、生成物或 `lljit/`，未改变 IR builder、LLVM 类型、
native provider、ownership、EH 或 ABI。完整 codegen collaborator、长模块拆分及 PRE-013 最终门禁继续未完成。

2026-10-02 all-scope coding-standard refresh：规范审计覆盖 `949 modules / 0 findings`，全量 compileall 与手写范围 Ruff 通过；
`typeflow/`、`tools/` 不再有 coding-standard 遗留。该证据不等于 BasedPyright warning 清零或三大 composition-root 完整迁移，
也不替代最终 ABI/LLJIT/native 门禁；这些仍列为未完成。

2026-10-02 MIR iterator-family override closure：7 个 iterator/loop fragment 共 35 个 `@override` 契约补齐；目标无 error，iterator
metadata/MIR EH/scope/sequence 回归 `450 passed`，全量 warning `22,006 -> 21,965`。提交 `4a5d16e9`；未修改 grammar、生成物或
`lljit/`，loop CFG、ownership、cleanup、zero-cost EH 与 MIR/LLVM ABI 保持不变。剩余 warning、长模块、composition-root collaborator
和 PRE-013 最终门禁继续列为未完成。

2026-10-02 exception/unwind + HIR expression host closure：异常 unwind contract 7 项、HIR expression-form contract 8 项补齐
`@override`；目标无 error，异常/语义回归 `318 passed / 122 subtests`，全量 warning `21,965 -> 21,950`。提交 `db65fb95`；未修改
grammar、生成物或 `lljit/`，exception analysis、HIR inference、zero-cost EH、payload ownership 与 ABI 保持不变，剩余结构债务仍未完成。

2026-10-02 codegen vref-table host closure：`vref_table_codegen_host.pyi` 的 30 个 `VrefWrapperCodegenHost` 覆盖点补齐
`@override`；目标无 error，vref/LLVM structure 回归 `21 passed / 38 subtests`，全量 warning `21,950 -> 21,920`。提交 `97a2982c`；
未修改 grammar、生成物或 `lljit/`，vref table emission、descriptor layout、native ABI、ownership 与 EH 保持不变。

2026-10-02 MIR expression/lifetime + HIR statement contract closure：6 个手写 host/contract 文件补齐 23 个低风险 `@override` 标注；目标
BasedPyright 无 error，MIR/HIR 结构回归 `161 passed / 31 subtests`，全量快照 `1,073 errors / 21,893 warnings`。提交 `9e3eba16`；未修改
ANTLR/registry/Unicode 生成物或 `lljit/`，未改变 grammar、MIR/LLVM ABI、zero-cost EH、payload ownership 与 cleanup。三大
composition-root 的完整 feature collaborator 解耦、长模块/长函数与 PRE-013 最终门禁仍列为未完成。

2026-10-02 HIR module-inference orchestrator：`TypeInferrer.infer()` 的模块阶段编排迁入 `ModuleInferenceOrchestrator`，通过窄的
`ModuleInferenceHost` contract 连接 feature handlers；目标静态检查全绿，HIR 结构/语义/类型回归 `288 passed / 42 subtests`，提交 `9e7d43a6`。
未修改 grammar、生成物或 `lljit/`，未改变 HIR 输出、MIR/LLVM ABI、zero-cost EH、payload ownership 或 cleanup；TypeInferrer 其余 semantic
collaborator、MirLowerer/LLVMCodeGen 完整迁移和最终门禁仍未完成。

2026-10-02 MIR module-lowering orchestrator：`FunctionModuleOrchestrationMixin.lower_module()` 改由显式
`MirModuleLoweringOrchestrator` 驱动，协作边界收窄为 `FunctionLoweringHost`；目标静态检查全绿，MIR dependency/EH/scope + scope integration
回归 `391 passed / 11 subtests`，提交 `0d4547a8`。未修改 ANTLR/registry/Unicode 生成物或 `lljit/`，未改变 cleanup、zero-cost EH、payload
ownership、MIR/LLVM ABI 或 grammar；剩余 MIR feature collaborator、三大 composition-root 完整迁移和 PRE-013 最终门禁仍未完成。

2026-10-02 codegen module orchestration：`LLVMCodeGen.generate()` 改由 `CodegenModuleOrchestrator` 驱动，root 与函数 emitter 分别通过
`CodegenModuleHost`/`FunctionCodegenHost` 协作；目标静态检查全绿，codegen/type/EH/vref/ABI 回归 `258 passed / 82 subtests`，提交 `c988c05a`。
未修改 ANTLR/registry/Unicode 生成物或 `lljit/`，未改变 grammar、native/provider 边界、ownership、EH 或 MIR/LLVM ABI；剩余 codegen feature
collaborator、三大 composition-root 完整迁移、长模块/长函数和 PRE-013 最终门禁仍列为未完成。

2026-10-02 PRE-013 gate recheck：静态门禁为 coding-standard `950 modules / 0 findings`、dependency `586/2,222/0`、feature ownership `0 findings`，全量 BasedPyright `1,073 errors / 21,893 warnings`；unit `4,560 passed / 2,130 subtests`。integration `1,685 passed / 173 subtests / 93 failed`，失败主要由系统 Python 3.12 子进程缺少目标 3.14 的 `typing.TypeIs`，并夹有既有 LLJIT status 断言；不能当作最终全绿证据。未修改生成物或 `lljit/`，三大 composition-root 完整 collaborator、长模块/长函数和正确 Python 3.14 环境下的最终 ABI/LLJIT/native 门禁仍未完成。
2026-10-02 PRE-013 correct-runtime verification refresh：用 `cylang` Python 3.14 PATH 重跑 integration，结果 `1,738 passed / 213 subtests`；LLJIT 子模块 `242 passed`，ABI/native/provider/exception/vref/callable 窄回归 `784 passed / 42 subtests`，exception ABI residual 为 0。LLJIT source audit 仅剩 2 条已登记 tests/tooling `llvmlite_ir_import`。未修改生成物或 `lljit/`；行为与 ABI/EH/ownership 门禁已有正确环境证据，但三大 composition-root collaborator、特殊长模块/长函数和全仓 warning 收口仍未完成。

2026-10-02 MIR statement/finally collaborator：`lower_statement_finally.py` 新增 `StatementFinallyLoweringOrchestrator`，以窄 `LoweringHost` 协作并由 façade 转发；目标静态检查全绿，MIR dependency/EH/exception integration `441 passed / 48 subtests`，提交 `61127f11`。未修改 grammar、生成物或 `lljit/`，未改变 statement dispatch、finally stack、cleanup、zero-cost EH、payload ownership 或 ABI；其余 MIR feature collaborator 和三大 composition-root 完整迁移仍未完成。

2026-10-02 MIR return dispatch collaborator：`lower_return_dispatch.py` 新增 `ReturnDispatchLoweringOrchestrator`，以窄 `LoweringHost` 协作并由 façade 转发；目标静态检查、feature ownership/dependency audit 全绿，return/callable-storage/MIR EH/exception integration `636 passed / 49 subtests`，提交 `317de73b`。未修改 grammar、生成物或 `lljit/`，未改变 return cleanup、array copy、payload ownership 或 MIR/LLVM ABI；其余 MIR feature collaborator 和三大 composition-root 完整迁移仍未完成。

2026-10-02 MIR return ownership collaborators：`lower_container_returns.py` 与 `lower_aggregate_returns.py` 新增对应 orchestrator，以窄 `LoweringHost` 协作并由 façade 转发；目标静态检查、feature ownership/dependency audit 全绿，return/callable-storage/MIR EH/exception integration `636 passed / 49 subtests`，提交 `1ead98e9`。未修改 grammar、生成物或 `lljit/`，未改变 container/aggregate cleanup、ownership、zero-cost EH、payload ownership 或 MIR/LLVM ABI；其余 MIR feature collaborator 和三大 composition-root 完整迁移仍未完成。

2026-10-02 MIR function-parameter collaborator：`function_params.py` 新增 `FunctionParamLoweringOrchestrator`，以窄 `FunctionLoweringHost` 协作并由 façade 转发；结构与 MIR EH 参数回归 `150 passed / 75 subtests`，提交 `22598fe0`。未修改 grammar、生成物或 `lljit/`，未改变参数 ABI、capture ownership、clean callable 标记、cleanup registration 或 MIR/LLVM ABI；其余 function/MirLowerer collaborator 和三大 composition-root 完整迁移仍未完成。

2026-10-02 MIR module-global ABI collaborator：`function_module_global_abi.py` 新增 `FunctionModuleGlobalAbiOrchestrator`，以窄 `FunctionLoweringHost` 协作并由 façade 转发；目标静态检查全绿，function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `80e380cf`。未修改 grammar、生成物或 `lljit/`，未改变全局 initializer fail-closed、target 去重、class storage/exception ABI 或 MIR/LLVM ABI；其余 function/MirLowerer collaborator 和三大 composition-root 完整迁移仍未完成。

2026-10-02 MIR zero-cost cache collaborator：`function_zero_cost_cache.py` 新增 `FunctionZeroCostCacheOrchestrator`，以窄 `FunctionLoweringHost` 协作并由 façade 转发；目标静态检查、feature ownership/dependency audit 全绿，function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `71261a21`。未修改 grammar、生成物或 `lljit/`，未改变 eligibility、execution-state、payload-borrow effect、callable/vref/container ABI 或 zero-cost EH；其余 function/MirLowerer collaborator 和三大 composition-root 完整迁移仍未完成。

2026-10-02 MIR zero-cost statement collaborator：`function_zero_cost_statements.py` 新增 `FunctionZeroCostStatementOrchestrator`，以窄 `FunctionLoweringHost` 协作并由 façade 转发；目标静态检查、feature ownership/dependency audit 全绿，function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `f3fd2074`。未修改 grammar、生成物或 `lljit/`，未改变 loop/iterator context propagation、fail-closed ABI 判定、clean callable context 或 zero-cost EH；其余 function/MirLowerer collaborator 和三大 composition-root 完整迁移仍未完成。

2026-10-02 MIR function lifecycle collaborator：`function_module_lifecycle.py` 新增 `FunctionModuleLifecycleOrchestrator`，以窄 `FunctionLoweringHost` 协作并由 façade 转发 nested function lowering、capture parameter augmentation 与 open-block default return；目标静态检查、feature ownership/dependency audit 全绿，function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `44fb859e`。未修改 grammar、生成物或 `lljit/`，未改变 nested naming、execution-state、capture mode、default terminator 或 MIR/LLVM ABI；module init/fini 状态机与其余 function/MirLowerer collaborator 仍未完成。

2026-10-02 LLVM instruction dispatch collaborator：`llvm_instruction_dispatch.py` 新增 `LLVMInstructionDispatchOrchestrator`，通过窄 `LLVMInstructionDispatchHost` 连接 opcode 分派与各 codegen feature host，旧 mixin 仅保留兼容 façade。目标 compileall/Ruff/feature ownership 全绿；codegen/type/EH/vref/ABI 回归 `960 passed / 143 subtests`，静态修正后窄结构回归 `29 passed / 27 subtests`，BasedPyright 为 `0 errors / 8 protected-access warnings`，提交 `e71f35a5`。未修改 ANTLR/registry/Unicode 生成物或 `lljit/`，未改变 opcode 顺序、BITCAST、throw/invoke、container cleanup、native/provider、ownership、EH 或 MIR/LLVM ABI；其余 codegen feature collaborator、长模块/长函数和 PRE-013 最终门禁仍未完成。

2026-10-02 codegen string builtin family：将 `call_codegen_dispatch_and_string_builtins.py` 的 string literal、byte/slice、codepoint 和 grapheme length emitter 迁入独立 `CallCodegenStringBuiltinsMixin`，CALL/callable dispatch 继续由原模块拥有，facade 只保留显式组合。目标 compileall/Ruff/feature ownership 全绿；codegen/EH/type/function 回归 `868 passed / 89 subtests`，exception/string integration `282 passed / 35 subtests`，BasedPyright `0 errors / 32 call-result warnings`，提交 `96ecdbcb`。未修改 ANTLR/registry/Unicode 生成物或 `lljit/`，未改变 borrowed string view、UTF-8/trap、Unicode grapheme、zero-cost EH、native/provider、ownership 或 MIR/LLVM ABI；其余 codegen family、长模块/长函数和 PRE-013 最终门禁仍未完成。

2026-10-02 codegen UTF-8 operation family：将 `call_codegen_unicode_operations.py` 的 UTF-8 codepoint 解码、byte load/range、continuation 与 lead-byte special-range 校验迁入 `CallCodegenUtf8OperationsMixin`，grapheme range/category/boundary 仍由 Unicode family 拥有，calls facade 只保留显式组合。compiler coding-standard `588 modules / 0 findings`、Ruff、compileall、feature ownership 全绿；exception/string 与 codegen EH/type 结构回归 `287 passed / 35 subtests`，提交 `30d782f7`。未修改 ANTLR/registry/Unicode 生成物或 `lljit/`，未改变 UTF-8 trap、borrowed string view、Unicode grapheme、zero-cost EH、native/provider、ownership 或 MIR/LLVM ABI；其余 codegen family、长模块/长函数和 PRE-013 最终门禁仍未完成。

2026-10-02 codegen closure capture release family：将 `call_codegen_callable_lifecycle.py` 的 closure release callback、capture resource predicate 与 slot cleanup 迁入 `CallCodegenClosureCaptureReleaseMixin`，callable copy/free/indirect call 继续由原 lifecycle owner 拥有，facade 只保留显式组合。compileall/Ruff/feature ownership 全绿；callable codegen/EH/integration 精准回归 `304 passed / 5 subtests`，BasedPyright `0 errors`（保留既有 host/protected-access 与 call-result warnings），提交 `0796fe38`。未修改 ANTLR/registry/Unicode 生成物或 `lljit/`，未改变 closure ownership、container/variant/tuple cleanup、release callback ABI、zero-cost EH、native/provider 或 MIR/LLVM ABI；其余 codegen family、长模块/长函数和 PRE-013 最终门禁仍未完成。

2026-10-02 codegen closure metadata family：将 `call_codegen_closure_environment.py` 的 capture metadata、recursive callable ABI projection、capture type layout 与 lifecycle suffix 迁入 `CallCodegenClosureMetadataMixin`，environment allocation/store 继续由原模块拥有，facade 只保留显式组合。compileall/Ruff/feature ownership 全绿；callable codegen/EH/integration 精准回归 `304 passed / 5 subtests`，BasedPyright `0 errors / 3 call-result warnings`，提交 `e2e7e4a8`。未修改 ANTLR/registry/Unicode 生成物或 `lljit/`，未改变 capture ownership、by-ref/by-value、recursive callable ABI、environment layout、cleanup、zero-cost EH、native/provider 或 MIR/LLVM ABI；其余 codegen family、长模块/长函数和 PRE-013 最终门禁仍未完成。

2026-10-02 TypeFlow summary snapshot assembly：`engine_summary_next_state.py` 单独拥有 summary iteration 快照的纯组装职责；`SummarySolver` 只通过兼容 façade 调用，未改变外部 API、类型推断结果或 summary 收敛行为。TypeFlow `2129 passed / 383 subtests`，全仓手写 Python coding-standard `955 modules / 0 findings`；提交 `24485fdc`。composition-root/session 全量迁移、特殊长模块/长函数、warning 收口和最终 ABI/LLJIT/native 验证仍列为未完成。

2026-10-02 tools TypeFlow report execution：`typeflow_report_cli.py` 现在由 `_execute_reports` 拥有逐路径分析、聚合和 fail-gate 状态，CLI facade 只保留参数/路径准备、输出与退出码；`168 passed`，BasedPyright `0 errors`，提交 `2d033bdb`。不改变 report JSON/text 契约、异常 fail-closed 行为或 TypeFlow 语义。

2026-10-02 tools LLJIT support-IR checks：`cy_lljit_audit_cli.py` 现在由 `_run_support_ir_checks` 拥有 support IR 三类扫描的输出和门禁，CLI 主入口只保留总体扫描、producer surface、migration status 与退出编排；LLJIT audit `60 passed / 2 subtests`，提交 `bac9f4ef`。未修改 `lljit/` 子模块或 native/provider ABI。

2026-10-02 tools producer-IR audit checks：`cy_lljit_audit_cli.py` 现在由 `_run_producer_ir_checks` 拥有 producer surface/shim/factory/provider 的扫描与门禁；CLI 入口只保留总体迁移摘要、support-IR、migration status 和退出编排。精准回归 `21 passed / 39 deselected`，提交 `eaeb3235`。

2026-10-02 producer-IR helper style follow-up：新增诊断字符串已通过 coding-standard strict `955 modules / 0 findings`，提交 `98e047aa`。

2026-10-02 tools LLJIT migration-status checks：`cy_lljit_audit_cli.py` 由 `_run_migration_status_checks` 负责 status JSON/text 输出与 completion blocker；migration-status/completion 回归 `6 passed / 54 deselected`，提交 `42138cc6`。

2026-10-02 tools LLJIT CLI typed arguments：`cy_lljit_audit_cli.py` 通过 `_Arguments` dataclass 明确 CLI 参数类型，并将解析与执行隔离；不改变 migration inventory、producer/support IR audit 或 completion gate 行为。目标 BasedPyright `0 errors / 37 existing warnings`，CLI 相关回归 `26 passed / 34 deselected`，提交 `024fd07b`。

2026-10-02 TypeFlow summary parameter boundary：`engine_summary_parameters.py` 独立承载参数 placeholder/local environment 与 declared-return normalization，solver 通过 typed callback bundle 调用；不改变 TypeFlow summary ownership、effect/borrow/ref facts 或收敛顺序。`2143 passed / 587 subtests`，提交 `8476fa5b`。

2026-10-02 codegen runtime ABI type construction：`LLVMCodeGen._initialize_runtime_abi_types()` 改由 `runtime_abi_types.py` 的显式 callback/结果模型驱动；字段顺序、pointer nesting、descriptor layout 与 provider/native ABI 保持不变。窄回归 `29 passed / 825 deselected`，提交 `825591a3`。

2026-10-02 codegen primitive ABI type construction：primitive integer/float/void/pointer 初始化纳入同一 typed callback/result 边界；未改变 backend context、类型宽度或 ABI layout，提交 `af7b1a22`。

补充验证：完整 `tests/unit/test_codegen_eh.py` `854 passed / 50 subtests`，确认 type-object/vref/EH 行为保持。

2026-10-02 codegen session facade：将 LLVMCodeGen 的 session/module cache、ABI metadata、vref/type-object descriptor、builder 与 HIR declaration index 属性迁入 `codegen_session_facade.py`；组合根继续拥有唯一 `CodegenSession`，未改变 provider/native、zero-cost EH、payload ownership 或 MIR/LLVM ABI。静态检查全绿，窄回归 `29 passed / 825 deselected`，提交 `9596e02c`。

2026-10-02 MIR lowering session facade：将 MirLowerer 的 module/function/analysis/callable/loop session property 与执行状态快照迁入 `lowering_session_facade.py`；组合根继续拥有唯一 `MirLoweringSession`，保留 feature MRO 和受控 backing property。静态检查全绿，MIR dependency/capability/function/EH 回归 `162 passed / 86 subtests`，cleanup/exception dependency 回归 `40 passed / 59 subtests`，提交 `6f6fa592`；未改变 cleanup、zero-cost EH、payload ownership 或 MIR ABI。

2026-10-02 cleanup payload model split：cleanup 的 payload/metadata 模型及 MIR type/ABI 收窄 helper 已迁入 `cleanup_models.py`；`cleanup_contract.py` 仅保留 host contract 和兼容 re-export。cleanup/MIR dependency 回归 `24 passed / 43 subtests`，提交 `c9c92125`；未改变 cleanup ownership、zero-cost EH、payload ABI 或公共导入路径。

2026-10-02 facade audit style follow-up：LLVMCodeGen 与 MirLowerer façade 的规范诊断已收口，compiler strict `596/0`；提交 `3ac4a63b`，未改变 codegen/MIR ABI、ownership 或 EH。

2026-10-02 cleanup contract duplicate declaration：清除 cleanup host contract 的重复 `_class_has_cleanup_effect` 声明；cleanup/MIR 结构回归 `16 passed / 22 subtests`，提交 `34b27ca0`，未改变 cleanup ownership、zero-cost EH 或 payload ABI。

2026-10-02 TypeFlow summary delete-slot helper：将 summary delete/write 屏蔽槽位的无状态集合计算迁入独立 helper；TypeFlow 全集 `2129 passed / 383 subtests`，提交 `c6044c26`，未改变 summary effects、ownership 或收敛顺序。

2026-10-02 TypeFlow summary field-index write helper：将 field-index-field summary 写入的单项处理迁入 `_apply_summary_field_index_field_write`；required 与 maybe 两条路径共享 receiver lookup、静态事实恢复、unknown-index 和 owner 更新逻辑。TypeFlow `2129 passed / 383 subtests`，提交 `fe06a21d`，未改变语义、ownership 或 public API。

2026-10-02 TypeFlow builtin mutation effect helper：将普通可变 builtin 的 mutation effect 收拢到 `_apply_builtin_mutation_effects`，保留 sort、迭代器消费、callback、静态容器事实和 ownership 记录顺序。TypeFlow `2129 passed / 383 subtests`，提交 `d46a7823`，未改变 stop-iteration、ownership 或 public API。

2026-10-02 MIR cleanup host contract split：将 cleanup fragments 共享的宿主 Protocol 和 range context 从 `cleanup_contract.py` 迁入 `cleanup_host.py`，旧模块继续提供模型与兼容导入。cleanup/MIR EH `150 passed / 12 subtests`，compiler strict `597/0`，ownership/dependency audit `0 findings`，提交 `f7c0d4c1`；未改变 MRO、zero-cost EH、ownership 或 payload ABI。

2026-10-02 MIR external dependency type analysis：将外部函数 runtime-container 类型来源分析独立为 `function_external_dependency_types.py`，保留 canonicalization、容器递归与 origin 去重规则；function/lowering 结构与 MIR EH `150 passed / 75 subtests`，提交 `d1a6d560`，未改变 external declaration、ownership 或 ABI。

2026-10-02 tools TypeFlow report CLI arguments：将 report CLI 参数 schema 独立为 `typeflow_report_cli_args.py`，主入口只保留路径、执行与 fail-gate 编排；help、summary JSON smoke test 与 TypeFlow gate `19 passed`，提交 `484c41cb`，未改变 CLI、JSON 或退出码契约。

2026-10-02 TypeFlow summary delete effects：将 summary 删除 effect 的五类路径独立为 `summary_delete_effects.py`，保留 definite/maybe、unknown index、static fact 与 ownership 标记顺序；TypeFlow `2129 passed / 383 subtests`，提交 `480a5b1b`，未改变 TypeFlow 结果或 public API。

2026-10-02 tools TypeFlow report typed arguments：新增显式 `ReportArguments` 类型模型，report CLI 执行协作者不再依赖 Namespace 动态字段；BasedPyright `0 errors / 0 warnings`，提交 `865bf597`，未改变 CLI、JSON 或退出码契约。

2026-10-02 tools exception ABI typed arguments：新增 `ExceptionAbiAuditArguments` 显式参数模型，exception audit 执行协作者不再消费动态 Namespace；exception ABI residual audit `47 passed`，提交 `4be7b0e2`，未改变预算、Cy file/glob、summary JSON 或退出码契约。

2026-10-02 HIR TypeInferrer module-session facade：`TypeInferrer` 的 module/session 索引属性改由独立 facade 通过显式 session owner 提供；未改变 HIR binding、alias resolution、protocol cache 或 semantic ordering。窄回归 `67 passed / 102 subtests`，提交 `6a22fb1f`。

2026-10-02 HIR TypeInferrer function-session facade：函数级 state 属性改由独立 facade 委托给 `TypeInferenceState`，未改变 recursion guards、return flags、match narrowing、exception depth 或 reset 生命周期。回归 `249 passed / 66 subtests`，提交 `509d9120`。

2026-10-03 HIR declaration dispatch：声明级类型推断已从 `TypeInferrer` root 提取到
`type_inference_declarations.py`。该模块只依赖 HIR declaration nodes 和显式 `TypeInferenceDeclarationHost`，
不反向依赖 root；函数、类、协议、变量分派保持原顺序，类型别名仍由模块级预处理阶段负责。目标静态检查全绿，
结构与 HIR/TypeFlow bridge 回归 `173 passed / 8 subtests`，提交 `15798ace`。剩余风险是 TypeInferrer 仍有
未迁出的 expression/statement semantic collaborators，不能据此宣称 composition root 完整收口。

2026-10-03 strict line-length cleanup：MIR external dependency 与 TypeFlow report CLI 的最后 2 条行宽发现已修复；
compileall、Ruff、全仓 coding-standard strict `967 modules / 0 findings` 通过，提交 `14adfe07`。该批次仅为规范收口，
不改变 HIR/MIR/CLI 行为，也不等价于 BasedPyright 全仓 warning 清零。

2026-10-03 TypeFlow summary binding boundary：global/maybe-global/captured binding 写入已迁入
`summary_binding_writes.py`，通过窄 host contract 保留现有 materialization 与 scope/ownership 合并规则；TypeFlow
`2148 passed / 383 subtests`，提交 `02f001a3`。该批次收窄 summary binding 职责，但不宣称 summary/builtin 长方法
与全仓 BasedPyright warning 已全部收口。

2026-10-03 TypeFlow direct field boundary：参数对象的 definite/maybe direct field writes 已迁入
`summary_field_writes.py`，保持 delete-slot、materialization-site、maybe field 与 ownership 语义；TypeFlow
`2148 passed / 383 subtests`，提交 `c9e367a5`。该变化只收窄分析结构，不改变 Cy 语法或编译器 ABI。

2026-10-03 TypeFlow contained/return boundary：contained-object 与 return-field 写入已迁入
`summary_contained_return_writes.py`，保持 object identity、materialization 和 maybe ownership 规则；TypeFlow
`2148 passed / 383 subtests`，提交 `d00bb53a`。该批次继续收窄 summary effect 职责，不改变 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow field-index boundary：summary 参数字段路径下的 required/maybe index 写入已迁入
`summary_field_index_writes.py`，通过窄 host contract 明确 receiver lookup、unknown-index、静态事实更新和 maybe join；
`engine_summary_effects.py` 仅保留顺序编排。TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`
（48 条既有 warning），coding-standard strict `971 modules / 0 findings`；提交 `80410a4b`、`6f8fc9ce`。未改变
delete-slot、ownership、summary 收敛或 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow direct-index boundary：summary 参数对象的 required/maybe direct index 写入已迁入
`summary_index_writes.py`，通过窄 host contract 明确 materialization、unknown-index、静态事实更新和 maybe join；
`engine_summary_effects.py` 仅保留阶段顺序。TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`
（49 条既有 warning），coding-standard strict `972 modules / 0 findings`；提交 `62dd6a70`。未改变 delete-slot、
receiver expression、ownership、summary 收敛或 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow indexed-field boundary：summary index 所指对象的 required/maybe field 写入已迁入
`summary_index_field_writes.py`，通过窄 host contract 明确 container restore、materialization、unknown-index-field、
owner 更新和 maybe join；`engine_summary_effects.py` 仅保留阶段顺序。TypeFlow `2129 passed / 383 subtests`，
目标 BasedPyright `0 errors`（38 条既有 warning），coding-standard strict `973 modules / 0 findings`；提交 `2cfe5542`。
未改变 delete-slot、field path、ownership、summary 收敛或 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow nested field-index-field orchestration：summary 嵌套 field-index-field 的 required/maybe 循环已迁入
`summary_field_index_field_writes.py`，通过窄 host contract 调用既有单项写入 helper，`engine_summary_effects.py` 仅保留阶段顺序。
TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`（20 条既有 warning），coding-standard strict
`974 modules / 0 findings`；提交 `a056b379`。未改变 delete-slot、field path、materialization-site、maybe join、ownership
顺序或 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow summary orchestration boundary：summary effect 的 binding → field/index → contained/return → delete
阶段编排已迁入 `summary_effect_orchestration.py`，delete-slot 集合计算与顺序契约由同一模块拥有；
`engine_summary_effects.py` 仅保留兼容入口。TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`
（13 条既有 warning），coding-standard strict `975 modules / 0 findings`；提交 `b82ec32b`。未改变 delete lookup snapshot、
阶段顺序、ownership、materialization-site 或 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow builtin method type-effects boundary：单一 receiver type 的 builtin method effect 分派已迁入
`builtin_method_type_effects.py`，通过窄 host contract 明确 kwargs normalization、sort callback、StopIteration、mutation 与 readonly
协作；`engine_builtin_method_effects.py` 仅保留兼容入口。TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`
（52 条既有 warning），coding-standard strict `976 modules / 0 findings`；提交 `807e0212`。未改变 stop-iteration、ownership、
summary 收敛或 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow named method effect orchestration：命名 method-call 的 unknown receiver、type-object、builtin normalization
与 custom fallback 总分派已迁入 `builtin_method_effect_orchestration.py`，通过窄 host contract 明确 receiver type join 和分支顺序；
`engine_builtin_method_effects.py` 仅保留兼容入口。TypeFlow `2129 passed / 383 subtests`，目标 BasedPyright `0 errors`
（41 条既有 warning），coding-standard strict `977 modules / 0 findings`；提交 `5ccb8d93`。未改变 unknown external policy、
stop-iteration、ownership、summary 收敛或 HIR/MIR/LLVM ABI。

2026-10-03 tools callable cleanup gate reader：callable-storage prepare 阶段的 copy/free/destructor 显式 `clean` 证据判定已迁入
`callable_storage_prepare_cleanup.py`，通过窄 reader contract 保持 fail-closed 检查与 gate state 写入；container cleanup structure
`8 passed / 18 subtests`，coding-standard strict `978 modules / 0 findings`，提交 `d6a3511e`。初次全量 gate 的 3 个失败已由
parameter orchestrator reader compatibility 修正解决，随后完整 gate 复核为 `95 passed / 746 subtests`。

2026-10-03 tools gate compatibility：`callable_storage_prepare_03.py` 的 `function_param_entry_resolved_type_fallback` 同时识别
`class_param_name` 公共职责入口与旧兼容入口，避免 gate 依赖已迁出的私有方法名；3 个精准回归 `3 passed / 92 deselected`，
coding-standard strict `978 modules / 0 findings`，提交 `c2105ed6`；随后完整 gate `95 passed / 746 subtests`。

2026-10-03 TypeFlow builtin keyword signature boundary：builtin keyword signature 的纯类型判定已迁入
`typeflow/builtin_method_signatures.py`，由窄 host contract 读取 type-object builtin 能力；原 engine 仅保留兼容入口，
不改变字符串、序列、字典、集合参数契约或 HIR/MIR/LLVM ABI。TypeFlow `2129 passed / 383 subtests`、目标 BasedPyright
`0 errors / 0 warnings`、coding-standard strict `979 modules / 0 findings`、compileall/Ruff 通过，提交 `29674b0f`。

2026-10-03 TypeFlow builtin signature family split：字符串、序列/range、字典和集合 keyword signature 已拆为纯 helper，
保留 type-object 与 contains/copy 的原有优先级；TypeFlow `2129 passed / 383 subtests`、目标 BasedPyright `0 errors / 0 warnings`、
Ruff/compileall 通过，提交 `b0d56927`。未改变 builtin 参数契约或 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow builtin sequence dispatch split：copy、字符串和 list mutation 已从 sequence 总入口拆为独立 helper，
并保留未处理 sentinel 以维持 tuple/array/range index/count 分派；TypeFlow `2129 passed / 383 subtests`、目标 BasedPyright
`0 errors / 17 existing warnings`、coding-standard strict `979 modules / 0 findings`、Ruff/compileall 通过，提交 `acec7354`。

2026-10-03 TypeFlow custom method effects boundary：用户方法 summary 的 layer dispatch、generic specialization、receiver
narrowing 与 summary join 已迁入 `builtin_method_custom_effects.py`，engine 保留兼容入口；TypeFlow `2129 passed / 383 subtests`、
目标 BasedPyright `0 errors / 41 existing warnings`、coding-standard strict `980 modules / 0 findings`、Ruff/compileall 通过，
提交 `1c51922d`。未改变 interface/stop-iteration/materialization 语义或 HIR/MIR/LLVM ABI。

2026-10-03 TypeFlow builtin attribute surface：静态容器/字符串/切片/iterator 属性白名单已抽为纯 helper，保留动态
class/interface/type-object 与 primitive operator 查询；TypeFlow `2129 passed / 383 subtests`、目标 BasedPyright `0 errors / 65 existing warnings`、
coding-standard strict `980 modules / 0 findings`、Ruff/compileall 通过，提交 `6ecc96f3`。

2026-10-03 TypeFlow builtin expected annotations：字符串、序列/range、字典和集合参数 expected-type 已拆为纯 helper，
保留 contains 优先级、element storage、dict default 和 sort callback 契约；TypeFlow `2129 passed / 383 subtests`、目标 BasedPyright
`0 errors / 29 existing warnings`、coding-standard strict `980 modules / 0 findings`、Ruff/compileall 通过，提交 `191021a8`。

2026-10-03 TypeFlow container constructor dispatch：tuple 与 list/set constructor shape 已拆为 helper，保持 dict、static/dynamic
entries、set hashability 与 ownership metadata；TypeFlow `2129 passed / 383 subtests`、目标 BasedPyright `0 errors / 61 existing warnings`、
coding-standard strict `980 modules / 0 findings`、Ruff/compileall 通过，提交 `4a61759e`。

2026-10-03 tools callable cleanup reader contract：reader 的动态 host 依赖已收窄为显式源码参数，解决增量 state 的 Callable
不变性冲突；目标 BasedPyright `0 errors / 0 warnings`、coding-standard strict `980 modules / 0 findings`、完整 gate
`95 passed / 746 subtests`，提交 `50d434fa`。未改变 cleanup ABI 或 fail-closed 规则。

2026-10-03 tools destructor-policy schema checks：direct-raise、direct-propagating-call 与 staticmethod IR evidence 已迁入
统一 typed helper；目标 BasedPyright `0 errors / 27 existing warnings`、coding-standard strict `980 modules / 0 findings`、
精准回归 `4 passed / 11 subtests`，提交 `7593e200`。未改变 schema 错误契约或 zero-cost cleanup 证据。

2026-10-03 MIR lowering session identity：能力校验后的清空操作改为同一 `MirLoweringSession.reset()`，保持 composition root 的
session identity；MIR dependency structure `12 passed / 11 subtests`、MIR EH `143 passed`、目标 BasedPyright `0 errors / 0 warnings`、
coding-standard strict `980 modules / 0 findings` 通过，提交 `4aec3871`。未改变 zero-cost EH、cleanup 或 MIR ABI。

新增 MIR dependency structure 回归锁定 single session owner：`13 passed / 11 subtests`、目标 BasedPyright `0 errors / 13 existing warnings`、
Ruff 通过，提交 `92b9a91f`。

### 2026-10-04 TypeFlow summary structure batch

- summary solver 的 write-state、iteration、metadata、CFG analysis context 与 external summary materialization 已按真实职责
  迁入独立模块；summary return object/ref target 映射也已迁为无状态 helper。相关 facade 仅保留显式 callback/context 装配，
  不改变 HIR 声明顺序、TypeFlow ownership、summary convergence 或语法行为。
- TypeFlow 完整单元回归保持 `2129 passed / 383 subtests`；coding-standard strict 当前为 `992 modules / 0 findings`。
  本批次不涉及 `cyc/grammar/antlr/`、生成 registry、MIR/LLVM ABI、zero-cost EH、LLJIT/native IR 或 `lljit/` 子模块。
- 该记录只证明本批次结构重构的语法实现边界未变化；三大 composition root 的完整 session/collaborator 迁移、BasedPyright
  warning 库存和 PRE-013 全量 compiler/ABI/LLJIT/native 门禁仍未完成。

随后将 summary value 的 field/index/index-dynamic lvalue target、owner 和静态索引映射迁入
`summary_lvalue_mapping.py`（提交 `10772833`）；TypeFlow `2129 passed / 383 subtests`。该纯映射拆分不改变语法
行为、ownership、HIR/MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR 边界。

随后将 summary const materialization 的递归 `AbstractValue`、tuple 与 `list_prefix` 映射迁入
`summary_const_mapping.py`（提交 `4b29a4ae`）；TypeFlow `2129 passed / 383 subtests`。该纯函数拆分不改变语法
行为、summary identity 或任何 HIR/MIR/LLVM ABI 边界。

随后将 definite parameter-field delete loop 提取为 `summary_delete_effects.py` 内的独立 helper（提交 `0b51e387`）；
精准回归 `38 passed`。该编排拆分不改变异常/容器语义、ownership、HIR/MIR/LLVM ABI 或语法实现范围。

随后将 `summary_delete_effects.py` 的 definite parameter index、field-index、index-field 与
field-index-field shape loop 拆为独立 helper（提交 `c99446eb`）；精准回归 `38 passed`，Ruff/compileall 通过。
该纯编排拆分不改变语法行为、summary ownership、异常/容器语义、HIR/MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR
边界；maybe delete、其他长方法、composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

随后将 `summary_field_index_writes.py` 与 `summary_index_field_writes.py` 的 definite/maybe 写入循环按 shape
拆为独立 helper（提交 `61017964`）；TypeFlow `2129 passed / 383 subtests`，精准 summary 回归 `386 passed / 64 subtests`，
Ruff/compileall 通过。该纯职责拆分不改变语法行为、summary ownership、容器事实、HIR/MIR/LLVM ABI、zero-cost EH 或
LLJIT/native IR 边界；TypeFlow 其余大方法、composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

随后将 `builtin_method_type_effects.py` 的 StopIteration-only sort/iterable effect 分支拆为独立 helper（提交 `c9c52b0c`）；
TypeFlow `2129 passed / 383 subtests`，精准 method/stop/effect 回归 `398 passed / 63 subtests`，Ruff/compileall 通过。
该纯编排拆分不改变语法行为、StopIteration/ownership、HIR/MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR 边界；其余
TypeFlow 大方法、composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

随后将 `engine_static_membership.py` 的 tuple/list/set、dict view 与 iterator membership 按 family 拆为独立 helper（提交
`fd8f1d9a`）；TypeFlow `2129 passed / 383 subtests`，精准 membership 回归 `168 passed / 13 subtests`，Ruff/compileall
通过。该纯查询职责拆分不改变语法行为、静态事实/ownership、HIR/MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR 边界；
其余 TypeFlow 大方法、composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

随后将 `engine_method_surface.py::_builtin_type_has_attr` 的属性白名单按 sequence、mapping/set 与 string family
拆为独立 helper（提交 `3c0db63e`）；TypeFlow `2129 passed / 383 subtests`，精准 method/attr/surface 回归 `169 passed / 53 subtests`，
Ruff/compileall 通过。该纯查询职责拆分不改变语法行为、属性 surface、HIR/MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR
边界；其余 TypeFlow 大方法、composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

随后将 `builtin_method_effect_orchestration.py` 的 receiver-specific builtin/custom effect 合并循环迁入独立 dispatch
helper（提交 `de9cef2e`）；TypeFlow `2129 passed / 383 subtests`，精准 method/effect/custom 回归 `345 passed / 63 subtests`，
Ruff/compileall 通过。该纯编排拆分不改变语法行为、receiver fallback、HIR/MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR
边界；其余 TypeFlow 大方法、composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

随后将 `engine_lazy_iterator_effects.py` 的 normal next 与 StopIteration-only next effect 分为独立 helper（提交 `eee77e79`）；
TypeFlow `2129 passed / 383 subtests`，精准 lazy/iterator/stop_iteration 回归 `232 passed / 24 subtests`，Ruff/compileall 通过。
该纯职责拆分不改变语法行为、StopIteration/ownership、HIR/MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR 边界；其余
TypeFlow 大方法、composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

随后将 `engine_field_assignment.py` 的 slice 与 tuple static index fact 更新迁入独立 helper（提交 `7f250b59`）；TypeFlow
`2129 passed / 383 subtests`，精准 assign/index/slice 回归 `341 passed / 16 subtests`，Ruff/compileall 通过。该纯职责拆分
不改变语法行为、容器 ownership、out-of-range 诊断、HIR/MIR/LLVM ABI、zero-cost EH 或 LLJIT/native IR 边界；其余 TypeFlow
大方法、composition-root 完整迁移与 PRE-013 最终门禁仍未完成。

随后为 `compiler_gate_evidence.py` 增加统一 `GateEvidence` TypedDict（提交 `dde25712`）；Ruff/compileall 通过，gate evidence
精准回归 `10 passed / 30 subtests`。该类型边界收口不改变 gate JSON、schema、fail-closed 证据或语法/ABI/LLJIT 边界；tools
其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。

随后收口 `compiler_gate_evidence.py` 的 TypedDict 动态 unknown 传播（提交 `e464c89c`）；目标 BasedPyright `0 errors / 0 warnings`，
Ruff/compileall 与 gate evidence `10 passed / 30 subtests` 通过。该类型收窄不改变 gate JSON、schema、fail-closed 证据或
语法/ABI/LLJIT 边界；tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。

随后收口 `compiler_gate_combine.py` 的 Fibonacci extra IR guard、completion reason 与 runtime type check 类型诊断（提交
`70933f32`）；目标 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 与 gate dependency structure `1 passed / 19 subtests`
通过。该类型收窄不改变 gate summary、fail-closed 证据或语法/ABI/LLJIT 边界；tools 其他动态 payload、reader/schema 命名、
TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。

随后将 `compiler_gate_blockers.py` 的 stage evidence 协作边界收窄为 `Mapping[str, object]`（提交 `2013c6c1`）；目标
BasedPyright `0 errors / 0 warnings`，Ruff/compileall 与 gate dependency structure `1 passed / 19 subtests` 通过。该类型
收窄不改变 blocker status、completion matrix、fail-closed 证据或语法/ABI/LLJIT 边界；tools 其他动态 payload、reader/schema
命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。

随后为 `compiler_gate_schema_runtime.py` 增加动态 schema validator Protocol 并完成 JSON object 收窄（提交 `56d3422f`）；目标
BasedPyright `0 errors / 0 warnings`，Ruff/compileall 与 schema 精准回归 `8 passed / 654 subtests` 通过。该类型边界收口不改变
schema 错误契约、gate 判定或语法/ABI/LLJIT 边界；tools 其他动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013
最终门禁仍未完成。

随后收口 `compiler_gate_schema/external_lifecycle_01..04.py` 与 `external_lifecycle_final.py` 的 nested summary/checks/errors
类型（提交 `b5a19dd6`）；五个 validator 均达到 BasedPyright `0 errors / 0 warnings`，Ruff/compileall 与 schema 精准回归
`8 passed / 654 subtests` 通过。该类型收窄不改变 schema 错误契约、fail-closed 字段检查或语法/ABI/LLJIT 边界；tools 其他
动态 payload、reader/schema 命名、TypeFlow/cyc 类型库存和 PRE-013 最终门禁仍未完成。
2026-10-04 PRE-002 tools callable-storage prepare state typing：为 `compiler_gate_steps/callable_storage_prepare_04.py` 建立局部
`_CallableStoragePrepareState` Protocol，明确 gate 阶段消费/发布的源码 reader、递归 callable-storage metadata 与 evidence 容器；
验证目标 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 和 callable-storage 结构精准回归 `2 passed / 93 deselected`，
提交 `ee8526df`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage probe state typing：为 `callable_storage_prepare_07.py` 与 `callable_storage_workspace_09.py`
建立局部 Protocol，明确执行回调、临时工作区和 vref/variant IR evidence 容器；验证 BasedPyright `0 errors / 0 warnings`、
Ruff/compileall 与精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `e06992e7`。只收窄工具边界，不改变 grammar、
HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage workspace state typing：为 `callable_storage_workspace_01.py` 建立局部 Protocol，明确
type-object callable probe 的工作目录和 IR evidence 容器；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归
`1 passed / 94 deselected / 29 subtests`，提交 `1b41c754`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM 或
LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage workspace probe typing：为六个 workspace probe 分片建立局部 Protocol，明确 callable/vref/
variant 执行回调和 IR evidence 容器；验证目标 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归 `1 passed /
94 deselected / 29 subtests`，提交 `5a8d0c89`。该批次只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或
LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage vref workspace typing：为 `callable_storage_workspace_05.py` 建立局部 Protocol，明确
vref callable/tuple/array 探针的工作区和 IR evidence 容器；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归
`1 passed / 94 deselected / 29 subtests`，提交 `4315d4f2`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH
或 LLJIT/native ABI。

### 2026-10-07 PRE-013 手写类型组合门禁修复

过滤生成文件后的全量 BasedPyright 暴露的 `TypeInferrer` 空 `ABC`、match binding implicit override 与 vref metadata
host 返回类型不一致已收口。`TypeInferrer` 的 analyzer/session 装配和公开 factory 保持不变；match control-flow 统一消费
`VrefExtractTypeCheckMetadata`。手写 `cyc/typeflow/tools` BasedPyright 为 `0 errors / 0 warnings / 0 notes`，HIR/MIR/
match/vref 精准回归 `261 passed / 105 subtests`；语法、HIR/MIR/LLVM、payload ownership 与 native ABI 未改变。

2026-10-04 PRE-002 tools Fibonacci benchmark CLI typing：为 `compare_fibonacci_perf.py` 补齐命令行与 summary 的显式类型边界；
验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 和 Fibonacci 相关测试 `30 passed / 3 subtests`，提交 `af901a4f`。
该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage prepare checks typing：为 `callable_storage_prepare_03.py` 明确源码 reader、vref/variant/
type-object 证据和 clean-context scanner 的 contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归
`1 passed / 94 deselected / 29 subtests`，提交 `13f5dfc9`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH
或 LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage probe evidence typing：为 `callable_storage_prepare_06.py` 明确 callable/vref/variant
探针执行和 IR evidence contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归 `1 passed / 94 deselected /
29 subtests`，提交 `9edff513`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools destructor policy workspace typing：为 `destructor_policy_workspace_08.py` 明确 cleanup/active-unwind 探针
状态和 fail-closed evidence contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归 `1 passed / 94 deselected /
8 subtests`，提交 `7cf83cbe`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools destructor policy workspace probes typing：为 `destructor_policy_workspace_04.py` 明确本地构造器/嵌套 helper/
字段 alias 探针的 IR evidence contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归 `1 passed / 94 deselected /
8 subtests`，提交 `9437631f`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage evidence typing：为 `callable_storage_verify_11.py` 明确 recursive ABI evidence contract；
验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `c41e5a5b`。
该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、payload ownership、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools external lifecycle probe typing：为 `external_lifecycle_prepare_08.py` 明确生命周期探针的源码/编译/IR
contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与依赖结构精准回归 `1 passed / 19 subtests`，提交 `d2746d70`。
该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、cleanup、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools destructor self/field probe typing：为 `destructor_policy_workspace_03.py` 明确 self/ref/cref/field 探针的
IR evidence contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归 `1 passed / 94 deselected / 8 subtests`，
提交 `7c24125f`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools destructor alias workspace typing：为两个 destructor workspace 分片明确字段 alias/constructor/receiver
shadowing 探针的 IR evidence contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归 `1 passed / 94 deselected /
8 subtests`，提交 `1ec633a8`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools destructor hidden-boundary typing：为 `destructor_policy_workspace_07.py` 明确 hidden helper/try-finally/staticmethod
边界的 IR evidence contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归 `1 passed / 94 deselected / 8 subtests`，
提交 `1f29a611`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools destructor source probe typing：为 `destructor_policy_workspace_01.py` 明确直接 raise/user exception/staticmethod
探针的 IR evidence contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归 `1 passed / 94 deselected / 8 subtests`，
提交 `9fd7b77d`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools destructor self alias probe typing：为 `destructor_policy_workspace_02.py` 明确 self/ref/cref/branch-local
探针的 IR evidence contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与精准回归 `1 passed / 94 deselected / 8 subtests`，
提交 `ce4eefe3`。该变更只收窄工具边界，不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools destructor policy summary typing：为 `destructor_policy_finish.py` 明确汇总 evidence contract；验证 BasedPyright
`0 errors / 0 warnings`、Ruff/compileall 与相关回归 `4 passed / 91 deselected / 11 subtests`，提交 `40ec070c`。该变更只收窄工具边界，
不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage union probe typing：为 `callable_storage_verify_08.py` 建立显式 ABI、LLVM helper、codegen
与 gate state contract，收窄 union extraction、cleanup、lifecycle 和 MIR matcher 的动态状态；验证 BasedPyright `0 errors / 0 warnings`、
Ruff/compileall 与 callable-storage 精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `d1eba51f`。该变更只收窄工具边界，
不改变 grammar、HIR/MIR/LLVM、payload ownership、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage summary typing：为 `callable_storage_verify_09.py` 建立显式 state Protocol，收窄递归 ABI、
生命周期、source guard 与 raw-check summary 映射；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与 callable-storage 精准
回归 `1 passed / 94 deselected / 29 subtests`，提交 `ef1e7929`。该变更只收窄 gate summary 边界，不改变 grammar、HIR/MIR/LLVM、
payload ownership、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 tools callable-storage continuation typing：为 `callable_storage_verify_10.py` 建立显式 state Protocol，收窄递归
child accessor、MIR/codegen metadata、type-object/vref/variant IR evidence 与 capture ABI 映射；验证 BasedPyright `0 errors / 0 warnings`、
Ruff/compileall 与 callable-storage 精准回归 `1 passed / 94 deselected / 29 subtests`，提交 `6e22b563`。该变更只收窄 gate summary
边界，不改变 grammar、HIR/MIR/LLVM、payload ownership、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow report summary typing：为 `tools/typeflow_report_summary.py` 的 JSON report 计数、嵌套 enforcement/validation
映射补齐显式 `cast` 与整数读取边界，移除未使用的旧文本 helper；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与 TypeFlow
summary 精准回归 `14 passed / 154 deselected`，提交 `678e4d5e`。该变更只收窄 report contract，不改变 TypeFlow/HIR/MIR/LLVM、
zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow class-pattern collaborator boundary：将 `engine_class_patterns.py` 的 tuple/class pattern、typeof equality、
field/index/deref refinement 与 type-object target 协作者显式绑定，移除 56 处跨职责私有访问告警。验证 BasedPyright、Ruff、compileall 与
pattern/typeof 精准回归 `187 passed / 14 subtests`，提交 `b6cbd2eb`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow relation/adapter override batch：为 `reporting_type_relation.py`、`cy_hir_adapter_part_03.py` 与
`cy_hir_adapter_part_10.py` 补齐类字段类型和真实 override 标注；验证三个模块 BasedPyright `0 errors / 0 warnings`、Ruff/compileall
与 adapter 精准回归 `37 passed`，提交 `52f33012`。该变更不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary write extraction：收窄 `typeflow/engine_summary_writes.py` 的 protected host contract、field-path tuple
与未使用 key 边界；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与相关 TypeFlow 测试 `208 passed / 54 subtests`，提交
`8d003258`。该变更不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow StopIteration boundary：明确 `typeflow/engine_stop_iteration_detection.py` 扫描器跨 host contract 的
protected callback 边界；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与相关测试 `132 passed / 5 subtests`，提交
`a5311119`。该变更不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary effect host boundary：明确 `typeflow/engine_summary_effects.py` 的 summary effect/index/field
写入 protected host callback contract；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 与相关测试 `291 passed / 10 subtests`，
提交 `0195379e`。该变更不改变 grammar、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary orchestration boundary：为 `typeflow/summary_effect_orchestration.py` 的 contained/return
field-write callback 补齐明确的跨职责访问边界；验证 BasedPyright `0 errors / 0 warnings`、Ruff/compileall 通过，提交 `5d88aadd`。
该变更只记录既有 collaborator contract，不改变 TypeFlow/HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary low-warning batch：收口 `summary_nested_writes.py`、`summary_analysis.py`、`differential.py`、
`summary_effect_binding_phase.py` 与 `summary_const_mapping.py` 的类型/私有边界；验证五个模块 BasedPyright `0 errors / 0 warnings`、
Ruff/compileall 与相关 TypeFlow 测试 `624 passed / 86 subtests`，提交 `2e7e7e77`。该变更不改变 grammar、HIR/MIR/LLVM、
zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow fixture mapping boundary：为 `typeflow/fixture_runner.py` 的字符串/可选字符串 JSON mapping 建立显式
`dict[str, object]` 边界并移除未使用 helper；验证 BasedPyright、Ruff、compileall 与 fixture 回归 `14 passed / 204 subtests`，提交
`ed6fb2a5`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow fixture constant tuple boundary：为 `typeflow/fixture_state.py` 的常量 tuple 分支建立显式
`tuple[object, ...]` 边界，消除未知元素类型传播；验证 BasedPyright、Ruff、compileall 与 fixture 回归 `14 passed / 204 subtests`，
提交 `af504267`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow builtin keyword host boundary：为 `typeflow/engine_call_kwargs.py` 收窄 dict/zip/sorted/print/min-max
keyword collaborator 访问，并将 5 处隐式字符串拼接改为显式拼接；验证 BasedPyright、Ruff、compileall 与 TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `7f51192a`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow builtin effect collaborator boundary：为 `typeflow/engine_builtin_method_effects.py` 显式绑定 mutation、
sort、container-fact、parameter-mutation 和 dict-pair 协作者，收窄受保护 host contract 访问；验证 BasedPyright、Ruff、compileall 与
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `1297b4b4`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow incremental replay boundary：为 `typeflow/incremental_session.py` 收窄 summary replay、generic specialization、
parameter signature 和 AST literal-eval 边界，并明确无返回值调用结果；验证 BasedPyright、Ruff、compileall 与增量回归 `21 passed`，
提交 `01a9773e`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary index host boundary：将 `typeflow/summary_index_writes.py` 的 6 处跨模块 pyright 忽略收敛到
实际属性访问行，保留 summary materialization、unknown-index 和 static-fact 更新的唯一 owner；验证 BasedPyright、Ruff、compileall 与
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `985f42d1`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 HIR adapter part one contract：为 `cy_hir_adapter_part_01.py` 补齐 module/import/class/protocol 分派的 8 个
`@override`，并将 HIR module body list 收窄为 `list[object]`；验证 BasedPyright、Ruff、compileall 与 HIR adapter 回归 `168 passed`，
提交 `1d60879d`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 HIR adapter part eight contract：为 `cy_hir_adapter_part_08.py` 补齐表达式/类型/赋值/控制流适配的 16 个
`@override`，保持 HIR 节点分派、引用种类、构造器和异常表达式映射；验证 BasedPyright、Ruff、compileall 与 HIR adapter 回归
`168 passed`，提交 `a4b037da`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 HIR adapter part two contract：为 `cy_hir_adapter_part_02.py` 补齐 function/class contract 的 8 个 `@override`，
并显式类型化 fields、methods、known_fields 容器，移除永不为真的 associated-type `None` 比较；验证 BasedPyright、Ruff、compileall 与
HIR adapter 回归 `168 passed`，提交 `26dead18`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 HIR adapter part nine contract：为 `cy_hir_adapter_part_09.py` 补齐 call/name/reference/alias/type-resolution
contract 的 20 个 `@override`，并明确 alias-scope stack pop 的无返回值调用；验证 BasedPyright、Ruff、compileall 与 HIR adapter 回归
`168 passed`，提交 `244623a3`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow expected-pattern collaborator boundary：为 `engine_expected_patterns.py` 显式绑定 annotation、type-object、
pattern subject 和 vref validation 协作者；验证 BasedPyright、Ruff、compileall 与 pattern 精准回归 `78 passed / 11 subtests`，提交
`5a5dacd7`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary lvalue mapping：为 `summary_lvalue_mapping.py` 的递归 owner/index-dynamic tuple 建立显式
`tuple[object, ...]` 边界，并明确 hash 与 lvalue-set 读取的返回值；验证 BasedPyright、Ruff、compileall 与 TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `a9784cc2`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary field-index collaborator boundary：为 `summary_field_index_writes.py` 的 definite/maybe 写入路径
显式绑定 field-path lookup、summary materialization、index fact 和 static-fact 协作者；验证 BasedPyright、Ruff、compileall 与 TypeFlow/fixture
回归 `2143 passed / 587 subtests`，提交 `741df791`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary index-field collaborator boundary：为 `summary_index_field_writes.py` 的 definite/maybe 写入路径
显式绑定 container restore、summary materialization、index fact 和 field-path assign/lookup 协作者；验证 BasedPyright、Ruff、compileall 与
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `41b80ce5`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow sequence method collaborator boundary：为 `builtin_sequence_method_phase.py` 的 copy、string 和 list mutation
helper 显式绑定 host collaborators，并将 3 处错误文案改为显式拼接；验证 BasedPyright、Ruff、compileall 与 sequence 精准回归
`414 passed / 47 subtests`，提交 `4dd43ca3`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow callable/index collaborator boundary：为 `engine_callable_and_index.py` 的 cref autobind、generic binding、type-key
substitution 与 slice/index access 显式绑定 host collaborators；验证 BasedPyright、Ruff、compileall 与 callable/index 精准回归
`457 passed / 229 subtests`，提交 `3073ac50`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow summary value collaborator boundary：为 `engine_summary_values.py` 显式绑定 static container/index、field-path、
summary param-ref/return/const 协作者；验证 BasedPyright、Ruff、compileall 与 TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交
`c13b4fa9`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow type-object method collaborator boundary：为 `engine_type_object_method_values.py` 显式绑定 type-object dispatch、
method lookup/specialization 和 static-summary 协作者，并将错误文案拼接显式化；验证 BasedPyright、Ruff、compileall 与 type-object 精准回归
`81 passed`，提交 `5bd11e15`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow external summary collaborator boundary：为 `external_summary_materialization.py` 显式绑定外部 return、param write、
field/index write、return-field 和 global metadata 转换器；验证 BasedPyright、Ruff、compileall 与 external summary 精准回归 `54 passed`，提交
`1e8013dc`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 HIR adapter part seven boundary：为 `cy_hir_adapter_part_07.py` 收窄 return/global metadata mapping，绑定语句、match、
alias-scope 协作者并明确 scope pop 返回值；验证 BasedPyright、Ruff、compileall 与 HIR adapter 回归 `168 passed`，提交 `a6b0fbf0`。
该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow lazy iterator consumption collaborator boundary：将 `engine_lazy_iterator_consumption.py` 的 lazy-iterator batch/source/callback、
membership、builtin iterable consumption 和 stop-iteration 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `d0b10ad0`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 当前收口快照：待办独立条目 `208 / 218`（约 `95.4%`）；TypeFlow 全量 BasedPyright 为 `7 errors / 6,940 warnings / 0 notes`。
本快照不将已登记生成/边界 errors 或 warnings 误报为完成；三大 composition root 完整迁移、特殊长函数/大模块拆分和最终 PRE-013 ABI/LLJIT/native 门禁仍待完成。
2026-10-04 PRE-002 TypeFlow value coercion collaborator boundary：将 `engine_value_coercion.py` 的 annotation/type assignability、type-object witness、
callable storage、numeric primitive 和 ref/container coercion 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `0279fae9`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow iterable builtins collaborator boundary：将 `engine_iterable_builtins.py` 的 iterable source、expected container/callable annotations、
keyword aliases、bool reduction 和 call-layout 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `e4c25735`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow callable literals collaborator boundary：将 `engine_callable_literals.py` 的 lambda/local-function site registry、capture analysis、
callable expected annotations、ownership 和 callable storage 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `ef90fe23`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow invoke analysis collaborator boundary：将 `engine_invoke.py` 的 invoke 参数推导、kwargs unpack、type-object/callable dispatch、
lambda storage、expected annotations 和 generic substitution 协作者显式绑定，并清理非 callable 诊断拼接。验证 BasedPyright、Ruff、compileall 通过，
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `f1053e4f`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow container helpers collaborator boundary：将 `engine_container_helpers.py` 的 dict update、iterable/static pair、ownership、
lambda/callable compatibility、generic binding 和 declared-storage coercion 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `11ec8fae`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow static membership effects collaborator boundary：将 `engine_static_membership_effects.py` 的 lazy-iterator batch、
membership consumption、static truth、prefix replacement 和 ownership 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，
TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `2b5ab971`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow method expected-types collaborator boundary：将 `engine_method_expected_types.py` 的容器元素、dict source、call layout、
method dispatch 和 expected annotation 协作者显式绑定；验证 BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归
`2143 passed / 587 subtests`，提交 `fbcd459f`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow conditional boolops collaborator boundary：将 `engine_conditional_boolops.py` 的 conditional/short-circuit refinement、
statement inference 和 dynamic `**kwargs` 协作者显式绑定，为 dict literal tuple 建立 `object` 边界并清理隐式字符串拼接。验证 BasedPyright、Ruff、
compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `ef6109c8`。
该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow call completion collaborator boundary：将 `engine_call_completion.py` 的 variadic/default/dynamic-kwargs completion、
tuple/dict materialization、ownership metadata 和 annotation narrowing 协作者显式绑定，并清理默认参数诊断的隐式字符串拼接。验证
BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `3bbaca97`。
该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow custom method effects collaborator boundary：将 `builtin_method_custom_effects.py` 的 method dispatch、call completion、
specialization、summary solve/apply 和 stop-iteration 协作者收敛为显式局部 host contract，并明确消费两个 summary solver 返回值。验证
BasedPyright、Ruff、compileall 通过，TypeFlow/fixture 回归 `2143 passed / 587 subtests`，提交 `7b25479d`。
该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow sequence mutation collaborator boundary：将 `engine_sequence_mutation.py` 的静态 list/prefix 读取、切片边界、
container-fact 替换、类型重叠、排序 callback 和 search result 协作者收敛为显式局部 host contract；移除已知为真的 `isinstance` 判断并明确消费
list `pop` 返回值。验证 BasedPyright、Ruff、compileall 通过，序列/切片/搜索精准回归 `242 passed / 26 subtests`，提交 `4caecd7a`。
该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow literal-pattern collaborator boundary：将 `engine_literal_patterns.py` 的 equality/literal/tuple pattern refinement、
dereference、field/index access 与 refined-type-set 协作者显式绑定，收窄 pattern host 的隐式 `self` 服务定位。验证 BasedPyright、Ruff、
compileall 与 literal/tuple pattern 精准回归 `75 passed / 3 subtests`，提交 `4a70048b`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH
或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow slice-value collaborator boundary：将 `engine_slice_values.py` 的协议方法 effect、静态 list/tuple slice、
container identity 与 slice-result 协作者显式绑定，移除 50 处跨职责私有访问告警并保留 tuple 常量边界。验证 BasedPyright、Ruff、compileall 与
slice/sequence 精准回归 `83 passed / 11 subtests`，提交 `cf0ae257`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow assignability collaborator boundary：将 `engine_assignability.py` 的泛型绑定、storage assignability、容器/引用/可调用值
coercion 协作者显式绑定，移除 51 处跨职责私有访问告警。验证 BasedPyright、Ruff、compileall 与 assignability/generic 精准回归
`160 passed / 225 subtests`，提交 `aa1ab53d`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow binary-effect collaborator boundary：将 `engine_binary_effects.py` 的 operator overload、membership sequence/iterator effect、
static iterator cursor 与 unknown-call effect 协作者显式绑定，并清理隐式字符串拼接。验证 BasedPyright、Ruff、compileall 与 binary/membership 精准回归
`216 passed / 23 subtests`，提交 `bbf056b3`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow call-projection collaborator boundary：将 `engine_call_argument_projection.py` 的 star 参数展开、静态 builtin call expected
annotation、positional/keyword projection 与 statement inference 协作者显式绑定，移除 51 处跨职责私有访问告警。验证 BasedPyright、Ruff、compileall
与 call/builtin 精准回归 `563 passed / 268 subtests`，提交 `0bf383ad`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow expected-method collaborator boundary：将 `engine_expected_method_call.py` 的 method receiver expected annotation、
generic class binding、builtin method receiver 推导与 method effect 协作者显式绑定，移除 51 处跨职责私有访问告警。验证 BasedPyright、Ruff、
compileall 与 method/builtin expected 精准回归 `164 passed / 109 subtests`，提交 `b7ff86bc`。该变更不改变语法实现、HIR/MIR/LLVM、zero-cost EH
或 LLJIT/native ABI。
2026-10-04 PRE-002 TypeFlow call-expected collaborator boundary：将 `engine_call_expected_types.py` 的容器/tuple source expected annotation、
constructor/type-object call layout、method dispatch expected annotation 与 builtin method signature 协作者显式绑定，移除 55 处跨职责私有访问告警。
验证 BasedPyright、Ruff、compileall 与 call-expected 精准回归 `250 passed / 82 subtests`，提交 `908fd4dd`。该变更不改变语法实现、HIR/MIR/LLVM、
zero-cost EH 或 LLJIT/native ABI。
### 2026-10-04 PRE-002 TypeFlow function-specialization collaborator typing

- `typeflow/engine_function_specialization.py` 已将泛型参数绑定、ref upcast、默认 bounds、声明 metadata 替换和 IR annotation substitution 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 generic/specialization 精准回归 `153 passed / 225 subtests`，提交 `d5025a63`。
- 本批次只收口 function-specialization 的类型/协作边界，不改变泛型绑定、默认 bounds、ref upcast、声明 metadata、IR annotation substitution、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- function-specialization 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 2,098 warnings / 0 notes`；本批次精准回归为 `153 passed / 225 subtests`。
- 该刷新只证明本轮 function-specialization 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow initialization collaborator typing

- `typeflow/engine_initialization.py` 已将声明索引构造、类型别名初始化、函数注册和 inheritance/storage validation 装配流程收敛为显式局部 collaborators，并补齐初始化策略属性类型；目标 BasedPyright `0 errors`，Ruff、compileall 与 module-initialization/class/interface 精准回归 `292 passed / 12 subtests`，提交 `9a7e6bf2`。
- 本批次只收口 initialization 的装配/类型边界，不改变模块、类、接口、函数注册顺序、storage validation、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- initialization 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 2,087 warnings / 0 notes`；精准回归为 `292 passed / 12 subtests`。
- 该刷新只证明本轮 initialization 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow generic-expected collaborator typing

- `typeflow/engine_generic_expected_types.py` 已将泛型 expected annotation 绑定、静态表达式求值、条件/布尔/容器 literal 物化协作者收敛为显式局部 collaborators，并消费 generic binding 返回值；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 generic/expected/static 精准回归 `578 passed / 268 subtests`，提交 `35bc940e`。
- 本批次只收口 generic expected 的类型/协作边界，不改变泛型推导、静态表达式求值、条件 refinement、容器 literal、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- generic-expected 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 2,005 warnings / 0 notes`；精准回归为 `578 passed / 268 subtests`。
- 该刷新只证明本轮 generic-expected 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow membership-conditions collaborator typing

- `typeflow/engine_membership_conditions.py` 已将 bool/membership、issubclass、type-object identity/reflection refinement 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 membership/issubclass/type-object 精准回归 `229 passed / 14 subtests`，提交 `924122fd`。
- 本批次只收口 membership/refinement 的类型/协作边界，不改变 bool、membership、issubclass、type-object identity、环境 refinement、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- membership-conditions 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,925 warnings / 0 notes`；精准回归为 `229 passed / 14 subtests`。
- 该刷新只证明本轮 membership-conditions 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow access-conditions collaborator typing

- `typeflow/engine_access_conditions.py` 已将 field/index/deref、isinstance/type-is、hasattr 和 callable refinement 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 access/isinstance/type-is/hasattr/callable 精准回归 `224 passed / 229 subtests`，提交 `1df74d12`。
- 本批次只收口 access refinement 的类型/协作边界，不改变 field/index/deref、isinstance/type-is、hasattr、callable、环境写回、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- access-conditions 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,848 warnings / 0 notes`；精准回归为 `224 passed / 229 subtests`。
- 该刷新只证明本轮 access-conditions 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow condition-flow collaborator typing

- `typeflow/engine_condition_flow.py` 已将 method summary、if/while transfer、条件 refinement 和 pattern dispatch 协作者收敛为显式局部 collaborators；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 condition/loop/pattern/method 精准回归 `252 passed / 56 subtests`，提交 `4868da3c`。
- 本批次只收口 condition-flow 的类型/协作边界，不改变 method summary、if/while CFG、条件 refinement、pattern dispatch、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- condition-flow 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,772 warnings / 0 notes`；精准回归为 `252 passed / 56 subtests`。
- 该刷新只证明本轮 condition-flow 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。
### 2026-10-04 PRE-002 TypeFlow control-flow collaborator typing

- `typeflow/engine_control_flow.py` 已将 block/statement transfer、CFG 求解、异常边和 iterator effects 协作者收敛为显式局部 collaborators，并移除一处不可达 fallback；目标 BasedPyright `0 errors / 0 warnings`，Ruff、compileall 与 control/cfg/loop/iterator 精准回归 `391 passed / 23 subtests`，提交 `fa520c39`。
- 本批次只收口 control-flow 的类型/协作边界，不改变 block transfer、CFG 求解、异常边、iterator effects、语法定义、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 TypeFlow collaborator batch regression refresh

- control-flow 批次完成后，全量 TypeFlow BasedPyright 最新快照为 `0 errors / 1,695 warnings / 0 notes`；精准回归为 `391 passed / 23 subtests`。
- 该刷新只证明本轮 control-flow 职责边界收口未引入已覆盖行为回归；全仓 warnings、composition-root 迁移、特殊长函数和最终 PRE-013 门禁仍未宣称完成。

### 2026-10-04 PRE-002 TypeFlow fixture-node payload boundary

- `typeflow/fixture_nodes.py` 已将表达式、模式、字典、关键字参数、数组尺寸、函数参数与 assignment-target fixture payload 收窄为显式 mapping/sequence/string/int 边界，消除隐式 `dict[Unknown, Unknown]` 传播。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`，提交 `02c1c2e7`。
- 本批次只收口 fixture AST 构造的类型边界，不改变 fixture 输入兼容性、TypeFlow 语义、HIR/MIR/LLVM、zero-cost EH、payload ownership 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 tools Unicode generator typing

- `tools/generate_unicode_grapheme_data.py` 已将 argparse Namespace、Unicode range accumulator 与文件写入结果收窄为显式类型边界；验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes` 与 Unicode generator/source-inventory 回归 `13 passed`，提交 `89e6aa8f`。
- 本批次只修改离线生成器自身的类型契约，未修改 `cyc/codegen/unicode_grapheme_data.py` 生成产物，也不改变 Unicode 表生成、`--check` 或 grapheme segmentation 行为。

### 2026-10-04 PRE-010 catch-body statement dispatch

- `cyc/mir/exception_catch_body_analysis.py` 已将 loop、if、match 与普通 statement 分派抽为 `_catch_nested_statement_supports`，`_zero_cost_catch_body_supports_fast_path` 入口由 94 行降至 52 行；提交 `5466f3a0`。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`、compiler coding-standard `599 modules / 0 findings`，MIR/catch zero-cost EH 精准回归 `93 passed / 912 deselected`。
- 本批次不改变 loop context 隔离、if 公共证明合并、match case 证明作用域、catch payload ownership、zero-cost EH、MIR/LLVM ABI 或 LLJIT/native 边界。

### 2026-10-04 PRE-010 TypeFlow expression-dispatch family split

- `typeflow/engine_expression_dispatch.py::infer_expr` 已将 name/type-literal、构造调用、命名调用与 operator family 抽为显式 helper，入口由 187 行降至 156 行，提交 `528c083f`。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。
- 本批次不改变 expression callback contract、分派顺序、ref/cref 读取、短路 operator、call-site effect key、HIR/MIR/LLVM、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-010 TypeFlow custom-method effect split

- `typeflow/builtin_method_custom_effects.py::apply_named_custom_type_effects` 已拆为 static-method 与 receiver-method 两个职责 helper，入口由 155 行降至 69 行，提交 `c05362d0`。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，相关精准回归 `23 passed / 2106 deselected`，完整 TypeFlow `2,129 passed / 383 subtests`。
- 本批次不改变 overload narrowing、summary materialization、stop-iteration-only 过滤、method-layer short-circuit、TypeFlow effect 传播或 HIR/MIR/LLVM、zero-cost EH、LLJIT/native ABI 边界。

### 2026-10-04 PRE-010 TypeFlow positional custom-method reuse

- `typeflow/engine_method_effects.py::_apply_positional_custom_method_effects` 已复用 `apply_named_custom_type_effects`，删除重复的 static/receiver summary 分派实现，入口由 155 行降至 27 行，提交 `e19b4c6a`。
- 验证：compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。
- 本批次明确保留无 kwargs 调用的 `arg_exprs[1:]`、空 kwargs、receiver args、StopIteration 过滤和 builtin/custom fallback 顺序。

### 2026-10-04 PRE-002 tools external-lifecycle workspace state contract

- `tools/compiler_gate_steps/external_lifecycle_workspace_01.py` 将动态 `CompilerGateState` 使用收窄为 `_ExternalLifecycleWorkspaceState` Protocol，明确源码、执行回调、临时目录、返回码与 fail-closed evidence 容器的职责边界；不改变 gate fixture、执行顺序或异常传播。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，external-lifecycle 精准回归 `6 passed / 640 subtests`，提交 `72d3b932`。

### 2026-10-04 PRE-010 TypeFlow StopIteration call-carrier split

- `typeflow/engine_stop_iteration_carriers.py::_expr_may_raise_stop_iteration` 将 Call、MethodCall、Invoke、NewObject 与 PlacementNew 的参数/kwstar carrier 和目标风险查询抽为独立 helper，主入口由 183 行降至 103 行；保留函数/type-object fallback、method/invoke 查询和 placement constructor/target 顺序。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，精准回归 `195 passed / 5 subtests`，完整 TypeFlow `2,129 passed / 383 subtests`，提交 `bb35d5f1`。

### 2026-10-04 PRE-010 TypeFlow expected-expression special-form split

- `typeflow/engine_expected_expression.py::_infer_expr_for_statement_with_expected` 将 lambda/local function、引用/deref、typeof 与带期望类型构造抽为 `_infer_expected_special_form`，保持 expected annotation、递归环境、allocation-site key 与 fallback 顺序；主入口由 175 行降至 115 行。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，精准回归 `94 passed / 31 subtests`，完整 TypeFlow `2,129 passed / 383 subtests`，提交 `375aff9b`。

### 2026-10-04 PRE-010 TypeFlow builtin method StopIteration split

- `typeflow/engine_callable_stop_iteration.py::_method_call_may_raise_stop_iteration` 将 builtin method 归一化、只读判定和 iterable-consumption 风险抽为独立 helper，保留 builtin fallback、fail-closed 和用户方法分派顺序；主入口由 174 行降至 156 行。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，精准回归 `303 passed / 234 subtests`，完整 TypeFlow `2,129 passed / 383 subtests`，提交 `f4105ec7`。

### 2026-10-04 PRE-010 TypeFlow membership protocol split

- `typeflow/engine_binary_effects.py::_apply_membership_effects` 将 sequence/iterator protocol effects 抽为 `_apply_protocol_membership_effects`，并保留 lazy/builtin/ref-like 分派和 `stop_iteration_only` 环境 join 语义。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，membership/iterator/sequence 精准回归 `206 passed / 19 subtests`，提交 `613ced7f`。

### 2026-10-04 PRE-010 TypeFlow builtin mutation effects split

- `typeflow/engine_method_effects.py::_apply_positional_builtin_effects` 将 builtin mutation 的 StopIteration-only 与普通 mutation effects 抽为独立 helper，保留 readonly fallback、sort key/reverse、iterable consumption 和 static fact 更新顺序。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，method/sort/mutation 精准回归 `193 passed / 53 subtests`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。

### 2026-10-04 PRE-010 TypeFlow iterable consumption protocol split

- `typeflow/engine_iterable_consumption_effects.py::_apply_iterable_consumption_effects` 将 sequence/iterator protocol consumption 分支抽为 `_apply_protocol_consumption_effects`，保留 lazy/builtin/ref-like 分派和 `stop_iteration_only` 环境 join 语义。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，iterable/StopIteration/bool/sort/min/max 精准回归 `304 passed / 49 subtests`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。

### 2026-10-04 PRE-010 TypeFlow builtin type-level StopIteration reuse

- `typeflow/engine_method_effects.py::_apply_positional_builtin_type_effects` 复用统一 builtin StopIteration-only helper，保留普通 mutation 的 static-container fact 清理路径。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，method/sort/mutation 精准回归 `193 passed / 53 subtests`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。

### 2026-10-04 PRE-010 TypeFlow positional method-layer dispatch split

- `typeflow/engine_method_values.py::_infer_method_call_for_type` 将 positional class-layer method dispatch 抽为 `_infer_positional_method_layers`，保留 overload narrowing、generic specialization、interface receiver 修正和 readonly/layer fallback 语义。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，method/call/overload 精准回归 `475 passed / 249 subtests`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。

### 2026-10-04 PRE-010 TypeFlow named method-layer dispatch split

- `typeflow/engine_method_values.py::_infer_named_custom_method_for_type` 将 named class-layer dispatch 抽为 `_infer_named_method_layers`，保留 kwargs 配对、overload narrowing、generic specialization、interface receiver 修正和 readonly/layer fallback 语义。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，method/call/overload 精准回归 `475 passed / 249 subtests`，完整 TypeFlow 单元回归 `2,129 passed / 383 subtests`。

### 2026-10-04 PRE-002 tools callable-storage verify-06 state contract

- `tools/compiler_gate_steps/callable_storage_verify_06.py` 将 direct call、invoke、vref、type-object 与 object-lifecycle gate probe 的 codegen/state payload 收窄为显式 Protocol，保留行级 private capability seam 说明。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，callable-storage gate 精准回归 `8 passed / 33 subtests`，提交 `2ada0730`。

### 2026-10-04 PRE-002 tools callable-storage verify-04 state contract

- `tools/compiler_gate_steps/callable_storage_verify_04.py` 将 dict iterator fast-path、函数签名以及数组返回/复制/清理 gate probe 的 HIR/MIR/LLVM/codegen/state payload 收窄为显式 Protocol，MIR instruction payload 在读取前显式判型，并仅在真实 private capability seam 使用行级说明。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，callable-storage gate 精准回归 `8 passed / 33 subtests`，全量 `tools` BasedPyright 为 `0 errors / 1,925 warnings / 0 notes`，实现提交 `31ee2b9d`。
- 本批次不改变语法定义、HIR/MIR lowering、callable-storage ABI、数组 ownership/cleanup、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 tools callable-storage verify-05 state contract

- `tools/compiler_gate_steps/callable_storage_verify_05.py` 将 vref extraction、raw memory、global/class field、closure capture 与 retain gate probe 的 HIR/MIR/LLVM/codegen/state payload 收窄为显式 Protocol，并保留行级 private capability seam 说明。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，callable-storage gate 精准回归 `8 passed / 33 subtests`，全量 `tools` BasedPyright 为 `0 errors / 1,467 warnings / 0 notes`，实现提交 `e3bbe6bd`。
- 本批次不改变语法定义、HIR/MIR lowering、callable-storage ABI、closure ownership、global/class layout、retain 顺序、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 tools callable-storage verify-07 state contract

- `tools/compiler_gate_steps/callable_storage_verify_07.py` 将 array initializer、variant construction、selected-member 与 source/target store fallback gate probe 的 HIR/MIR/LLVM/codegen/state payload 收窄为显式 Protocol，并显式标注 MIR 变量到 HIR 类型的边界 cast。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，callable-storage gate 精准回归 `8 passed / 33 subtests`，全量 `tools` BasedPyright 为 `0 errors / 1,016 warnings / 0 notes`，实现提交 `05a5a8db`。
- 本批次不改变语法定义、HIR/MIR lowering、callable-storage ABI、array/variant construction、store fallback、ownership/cleanup、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-04 PRE-002 tools callable-storage verify-02 state contract

- `tools/compiler_gate_steps/callable_storage_verify_02.py` 将 array lifecycle、iterator/read/membership、constructor assignment gate probe 的 HIR/MIR/lowering/LLVM/codegen/state payload 收窄为显式 Protocol，并通过局部 helper 明确 optional MIR operand 与 storage ABI 边界。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，callable-storage gate 精准回归 `8 passed / 33 subtests`，全量 `tools` BasedPyright 为 `0 errors / 662 warnings / 0 notes`，实现提交 `3a5f2f7a`。
- 本批次不改变语法定义、HIR/MIR lowering、callable-storage ABI、array lifecycle/iterator/membership/assignment 行为、ownership/cleanup、zero-cost EH 或 LLJIT/native ABI。

### 2026-10-05 PRE-002 HIR cref inference analyzer

- `CrefInferenceAnalyzer` 现在由 `TypeInferenceSemanticSession` 持有，职责模块只消费显式 `CrefInferenceHost` 能力，不反向导入 `TypeInferrer`；root 私有入口统一委托 analyzer，直接 MRO bases 从 20 降为 19。
- 覆盖 cref load/bind、可写 lvalue、readonly propagation、slice subscript 与 except binding/exception-record 字段保护；同步统一 `_is_none_type` host 参数命名以保持 BasedPyright override contract 一致。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，结构/引用回归 `20 passed`，cref integration `5 passed`，feature ownership audit `0 findings`。该批次不改变语法、HIR/MIR/LLVM、zero-cost EH、payload ownership 或 LLJIT/native ABI。

### 2026-10-05 PRE-002 HIR exception inference analyzer

- `ExceptionInferenceAnalyzer` 现在由 `TypeInferenceSemanticSession` 持有，职责模块只消费显式 `ExceptionInferenceHost` 能力，不反向导入 `TypeInferrer`；root 私有 raise/exception 入口统一委托 analyzer，直接 MRO bases 从 19 降为 18。
- 覆盖 builtin/user exception constructor、bare raise、ExceptionRecord、ref/cref/value object metadata 与 destructor policy；构造器权限仍由 analyzer 保存并在 `finally` 中恢复。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，异常/层级/ABI 回归 `315 passed / 35 subtests`，MIR EH/exception effects/feature contract `155 passed`，feature ownership audit `0 findings`。该批次不改变语法、HIR/MIR/LLVM、zero-cost EH、payload ownership 或 LLJIT/native ABI。

### 2026-10-05 PRE-002 HIR class assignment analyzer

- `ClassAssignInferenceAnalyzer` 现在由 `TypeInferenceSemanticSession` 持有，职责模块只消费显式 `ClassAssignInferenceHost` 能力，不反向导入 `TypeInferrer`；root 私有 class-assignment 入口统一委托 analyzer，直接 MRO bases 从 18 降为 17。
- 覆盖 class-value initializer、普通 assignment、参数 `cref` assignment 和 `__assign__` overload metadata；feature ownership manifest 已登记 analyzer 的 type family。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，结构与 class-assign integration `39 passed`，MIR EH assign 精准回归 `5 passed`，feature ownership audit `0 findings`。该批次不改变语法、HIR/MIR/LLVM、zero-cost EH、ownership 或 LLJIT/native ABI。

### 2026-10-05 PRE-002 HIR constructor inference analyzer

- `ConstructorInferenceAnalyzer` 现在由 `TypeInferenceSemanticSession` 持有，职责模块只消费显式 `ConstructorInferenceHost` 能力，不反向导入 `TypeInferrer`；root 私有 constructor/placement 入口统一委托 analyzer，直接 MRO bases 从 17 降为 16。
- 覆盖 `new`、class/array placement-new、constructor overload、kw-star/runtime kw 展开、数组 initializer/默认构造器与 lvalue/readonly 校验。
- 验证 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，constructor/placement/class-assign 精准回归 `28 passed`，MIR EH constructor/placement `11 passed`，结构回归 `14 passed`，feature ownership audit `0 findings`。该批次不改变语法、HIR/MIR/LLVM、zero-cost EH、ownership 或 LLJIT/native ABI。

### 2026-10-05 PRE-001/PRE-002 compiler analyzer contract lint closure

- constructor、cref、exception、operator、tuple、variant 的 host Protocol 现在均具有中文公开 contract 文档；TypeInferrer exception-policy setter、析构证明状态与既有 pyright ignore 也已按实际 owner/边界补齐说明。
- 该收口只涉及静态规范、显式类型和状态更新表达方式；不改变语法单元实现、推断顺序、异常 payload ownership、zero-cost EH、HIR/MIR/LLVM 或 LLJIT/native ABI。
- 验证：compiler coding-standard strict `608 modules / 0 findings`，目标 BasedPyright `0 errors / 0 warnings / 0 notes`，结构/feature 回归 `29 passed`，feature ownership audit `0 findings`；提交 `319b7711`。
- 仍未完成：TypeInferrer/MirLowerer/LLVMCodeGen 完整 session/collaborator 迁移、特殊长函数/大模块实际拆分、全仓 BasedPyright 0/0 与 PRE-013 最终 ABI/LLJIT/native 验证。

### 2026-10-05 PRE-013 handwritten BasedPyright boundary refresh

- 使用统一 generated-source manifest 排除生成代码后，手写 Python `1003` 个源文件的 BasedPyright 结果为 `0 errors / 3160 warnings / 0 notes`；`typeflow/` 与 `tools/` 已为 `0/0/0`。
- 剩余 warning 主要来自 HIR/MIR/codegen 的 mixin protected-use、未消费返回值和 override contract；这些是解耦与静态 contract 的后续债务，不归因于 ANTLR/registry/Unicode 生成文件。
- 该结果不能替代完整 composition-root 迁移、特殊长函数/大模块拆分或 PRE-013 最终 ABI/LLJIT/native 回归。

### 2026-10-05 PRE-002 HIR flow-state property closure

- return-none inference state 现在通过窄 setter 更新，析构 local/self receiver proof 复用 host property 的唯一 state owner；没有新增 facade locator 或跨语法单元依赖。
- 该批次只调整状态写入表达方式，保持 return inference、析构异常边界、cleanup 和 HIR/MIR/LLVM/ABI 行为。
- 验证：compiler coding-standard strict `608 modules / 0 findings`，目标 BasedPyright `0 errors / 0 warnings / 0 notes`，结构回归 `21 passed / 39 subtests`；提交 `ab4693d6`。

### 2026-10-05 PRE-004 HIR function-context state owner closure

- 函数推断的可变状态归属 `TypeInferenceState`，模块 class/protocol/type-alias/grounding 归属 `TypeInferenceModuleSession`；职责 mixin 只通过显式 host contract 消费 owner，不再在自身语义上重新声明这些状态。
- 保持函数推断、返回类型、模板延迟和模块绑定行为；该批次不改变语法、HIR/MIR/LLVM、异常 ownership 或 LLJIT/native ABI。
- 验证 compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings / 0 notes`，结构回归 `24 passed / 23 subtests`；提交 `87497721`。

### 2026-10-05 PRE-004 HIR class-inference state owner closure

- class 推断的 current-class 生命周期归属 `TypeInferenceState`，associated-type binding 具有显式 `dict[str, HirType]` 边界；host contract 不再隐式重新声明状态 owner。
- 该批次保持 class inheritance、associated-type conflict、field/initializer inference 顺序，不改变语法、HIR/MIR/LLVM、异常 ownership 或 LLJIT/native ABI。
- 验证：compiler coding-standard strict `608 modules / 0 findings`，目标 BasedPyright `0 errors / 0 warnings / 0 notes`，HIR 结构回归 `11 passed / 39 subtests`；提交 `9b5f1b2f`。

### 2026-10-05 PRE-004 HIR loop/match-flow state owner closure

- for-loop 的 deleted-ref 与析构 receiver proof 生命周期归属 `TypeInferenceState`；match-flow 继续消费窄 flow contract，不新增跨语法单元状态 owner。
- 保持循环/匹配分派、flow intersection、析构 proof 和 cleanup 行为；不改变语法、HIR/MIR/LLVM、异常 ownership 或 LLJIT/native ABI。
- 验证：compiler coding-standard strict `608 modules / 0 findings`，目标 BasedPyright `0 errors / 0 warnings / 0 notes`，flow/name-resolution 结构回归 `23 passed / 44 subtests`；提交 `99182c4f`。

### 2026-10-05 PRE-001 HIR flow contract parameter warning closure

- 曾尝试将 runtime-empty host contract 的未使用参数改为 `_` 前缀，但这会破坏 override/keyword 参数名兼容性；代码已由 `01e98794` 回退，不计入完成项。
- 当前原始 contract 签名保持不变；目录级 BasedPyright 仍为 `0 errors / 132 warnings`，后续需在不改变公开静态契约的前提下处理 warning。

### 2026-10-05 PRE-004 HIR flow/name-resolution Protocol contract closure

- `FlowInferenceContext` 与 `FlowNameResolutionContext` 明确改为静态 `Protocol`；真实 `TypeInferrer` 与 `NameResolver` 显式保留 `ABC`，避免 contract stub 进入运行时 MRO，同时保持 override/keyword 参数名不变。
- 验证 compileall、Ruff、compiler coding-standard strict `608 modules / 0 findings`，四个 root/contract 文件 BasedPyright `0 errors / 0 warnings / 0 notes`；flow/name-resolution 结构回归 `37 passed / 44 subtests`，feature ownership `0 findings`，提交 `2b54d369`。
- HIR semantic 目录由 `0 errors / 150 warnings` 降为 `0 errors / 18 warnings`；剩余 warning 已明确归属其他职责文件，不将局部门禁误报为全目录完成。

### 2026-10-05 PRE-001 HIR semantic warning closeout

- `call_closed_interface.py`、`constructors.py`、`exceptions.py`、`inference_state.py` 与 `name_resolution_bindings.py` 收口 HIR semantic 目录剩余 18 条 warning：补齐 override、显式字符串拼接、异常状态 host setter、binding 返回值消费和冗余类型分支清理。
- 验证 compileall、Ruff、compiler coding-standard strict `608 modules / 0 findings`；`cyc/hir/semantic_analysis` BasedPyright `0 errors / 0 warnings / 0 notes`；结构回归 `37 passed / 44 subtests`、feature ownership `0 findings`，提交 `4d37cffb`。
- 该批次保持 constructor、closed-interface、raise policy、flow reset 和 import binding 语义，不改变语法、异常 payload ownership、MIR/LLVM 或 LLJIT/native ABI。

### 2026-10-05 PRE-004 MIR exception state property contract

- `ExceptionLoweringStateMixin` 的 `_function_context`、`_current_block` 与 zero-cost EH region stack 现在具有显式静态 property contract，组合根仍提供 session-backed 实现，独立 EH probe 继续使用最小初始化路径。
- 验证 compileall、Ruff、compiler coding-standard strict `608 modules / 0 findings`，目标/root BasedPyright `0 errors / 0 warnings / 0 notes`；MIR EH `143 passed`，异常依赖结构 `15 passed / 96 subtests`，提交 `477fd246`。
- 该批次不改变语法单元、异常分派、cleanup/payload ownership、MIR/LLVM 或 LLJIT/native ABI。

### 2026-10-05 PRE-001 MIR exception-record/payload contract warning closeout

- `exception_payload_borrow_returns.py`、`exception_record_identity_flow.py` 与 `exception_record_use_kind.py` 的静态 contract stub 已显式消费参数，移除重复类内导入，保留原始公开签名与运行时分析路径。
- 验证 compileall、Ruff、compiler coding-standard strict `608 modules / 0 findings`，三个文件 BasedPyright `0 errors / 0 warnings / 0 notes`；异常分析/EH `168 passed / 36 subtests`，feature ownership `0 findings`，提交 `fa70424a`。
- 该批次不改变语法、exception record identity/use-kind、payload borrow、cleanup、MIR/LLVM 或 LLJIT/native ABI。
### 2026-10-05 PRE-004 MIR tuple lowering host override contract

- `cyc/mir/tuple_contract.py` 的 projected callable-storage metadata 与 `_current_block` contract 已显式标注 `@override`，避免静态 host 契约与真实继承关系漂移。
- 目标 BasedPyright、Ruff、compileall 全部通过；tuple lowering consumer 的 protected-use warnings 尚未作为全目录完成计数，继续归入 MIR composition-root 解耦待办。
### 2026-10-05 PRE-001/PRE-002 MIR call and payload contract lint closure

- `constructors.py`、`expression_calls.py` 的局部 lowered-argument 容器已显式收窄，payload alias 静态 stub 已显式消费参数；不改变调用 lowering、异常 cleanup 或 payload ownership。
- 验证：Ruff/compileall 通过，MIR constructor/exception-analysis `22 passed / 56 subtests`，提交 `641f1682`。两个 mixin 的 `_current_block` 属性警告仍保留，避免引入结构测试禁止的无解释 suppression。
### 2026-10-05 PRE-004 HIR overload metadata preparation boundary

- 模块加载准备阶段改用独立 `prepare_overload_metadata()`，不再依赖完整名称解析 composition root；函数/类成员 overload ABI 命名规则与 scope 顺序保持不变。
- 目标 BasedPyright、Ruff、compileall 和 HIR 结构/metadata `17 passed / 31 subtests` 通过，提交 `4535b8d0`。
- 该 helper 后续已移至共享 `cyc/hir/overload_metadata.py`，修正 module→declaration 具体实现导入；feature ownership audit `0 findings`，修正提交 `b807458a`。
- 随后恢复 `name_resolution_bindings.__all__`；compiler coding-standard `609 modules / 0 findings`，dependency `2291 edges / 0 SCC`，修正提交 `fabece51`。
- 全量 `tests/unit` 长跑超过 15 分钟无进度后停止；该门禁未通过也未失败定性，仍待后续可观测的分段/全量复核。
### 2026-10-05 PRE-001 HIR exception-effect analyzer type closure

- 为 HIR exception-effect analyzer 补齐 resolver 属性和 match branch summary 类型，保持 fail-closed effect 语义与 try/catch/finally 顺序。
- 目标 BasedPyright、Ruff、compileall 和异常 effect 单测 `18 passed` 通过，提交 `fd22e587`。
### 2026-10-05 PRE-001 codegen memory metadata boundary

- `SLICE_NEW` memory lowering 的动态 metadata 已显式收窄为 `MirVar`，保留 start/stop/step 与 presence flag 的发射顺序和 native IR 边界。
- 目标 BasedPyright、Ruff、compileall 与 memory/native structure `18 passed / 8 subtests` 通过，提交 `59cf7d39`。
### 2026-10-05 PRE-001 codegen vref wrapper result contract

- vref clean wrapper 的 return/store helper 结果已显式消费，未改变 witness slot、coercion 或 native ABI 边界。
- 目标 BasedPyright、Ruff、compileall 与 vref wrapper/table structure `16 passed / 38 subtests` 通过，提交 `07564aa3`。
### 2026-10-05 PRE-001 codegen callable emission result contract

- closure capture 与 callable thunk 的 store/return helper 返回值已显式消费，未改变 clean callable storage、variant return 或 native ABI。
- 目标 BasedPyright、Ruff、compileall 与 call-codegen/callable-storage `210 passed / 36 subtests` 通过，提交 `daa63236`。
### 2026-10-05 PRE-001 codegen EH catch result contract

- EH catch field/object emission 的 bind/store helper 结果已显式消费，未改变 zero-cost EH、caught payload 或 ABI 布局。
- 目标 BasedPyright、Ruff、compileall 与 EH codegen/ABI `901 passed / 50 subtests` 通过，提交 `ad304292`。
### 2026-10-05 PRE-001 codegen value trap result contract

- null/false trap lowering 的 branch/unreachable helper 结果已显式消费，未改变 panic 路径或 native IR 控制流。
- 目标 BasedPyright、Ruff、compileall 与 values `12 passed / 16 subtests` 通过，提交 `374a2314`。
### 2026-10-05 PRE-001 codegen inline builtin contract

- inline builtin 的 builder、grounded 参数和 return helper 边界已显式收窄，未改变 primitive opcode 或 LLVM ABI。
- 目标 BasedPyright、Ruff、compileall 通过；optimization gate 仍记录为最终全量门禁待复核，提交 `3c8fa2ff`。

### 2026-10-05 PRE-004 MIR return/finally orchestrator boundary

- `MirLowerer` 已将 statement/finally、return、container return、aggregate return 四组职责从继承链移为稳定 orchestrator 协作者；root 只负责装配和窄 dispatch，旧 mixin 仅保留兼容导出。
- MIR 全族回归 `281 passed / 247 subtests`，目标静态检查全绿；保持 cleanup 顺序、zero-cost EH、payload ownership 和 MIR/LLVM ABI。

### 2026-10-05 PRE-004 MIR function-parameter orchestrator boundary

- `MirLowerer` 已将函数参数 ABI/局部槽职责提升为稳定 `FunctionParamLoweringOrchestrator`，root 不再继承该 facade mixin；旧导出仍保留给独立 probe 与兼容调用方。
- 参数 ABI、capture/ref/cref/class-value ownership 与 MIR/LLVM 边界保持不变；目标静态检查全绿，精准回归 `153 passed / 11 subtests`。

### 2026-10-05 PRE-001 all-scope docstring and dynamic-access closure

- optimization、artifact/support、target 与 compiler-gate Protocol 的 18 个公开方法已补齐中文 Docstring，LLJIT package 版本探测不再直接访问 `__dict__`。
- 全仓 strict 的 Docstring 与 dynamic-dunder-dict 类别均归零，当前剩余 `4,787` 条超长行和 `289` 条未解释工具忽略；精准回归 `114 passed / 659 subtests`。

### 2026-10-05 PRE-001 TypeFlow ignore-reason closure

- TypeFlow builtin method 与 iterator values 的 13 条窄 pyright 忽略已补齐中文原因，保持原 host contract 边界与推断行为；TypeFlow 回归 `2388 passed / 587 subtests`。
- `unexplained-tool-ignore` 下降至 `276`，剩余主要集中在 callable-storage gate probe 的跨对象静态 contract 访问。

### 2026-10-05 PRE-013 final unit subset correction

- 调用展开临时变量计数器现在通过显式 host collaborator `_next_unpack_temp_counter()` 更新，删除动态 pyright 忽略；计数值仍由 `TypeInferenceState` 唯一拥有。
- TypeFlow 依赖审计测试改为锁定“图非空”而非历史 self-call 边数，记录当前解耦快照 `2522 nodes / 15 edges / 104 unresolved calls / 5 cross-owner edges`。
- 精准回归 `12 passed / 42 subtests`，不改变 HIR/MIR/LLVM、zero-cost EH、payload ownership 或 LLJIT/native ABI。

### 2026-10-05 PRE-001 callable-storage gate contract-ignore closure

- callable-storage verify gate 的 275 条既有窄 `pyright` 忽略已补充中文 contract seam 原因，`support_artifacts` 的兼容 facade 忽略同步标注；这些修改只改善静态审计可读性，不改变 gate evidence、fail-closed 语义、payload ownership 或 native ABI。
- 目标 BasedPyright、Ruff、compileall 通过，callable-storage 精准回归 `8 passed / 33 subtests`；全手写 Python strict 当前仅剩 `4889` 条 `line-too-long`，未解释工具忽略已归零。该结果不替代尚未执行的全量编译器、integration、ABI 与 LLJIT/native 门禁。

### 2026-10-05 PRE-001 TypeFlow format batch

- `typeflow/` 的 155 个手写模块完成统一 Ruff 格式化；生成代码未触及，TypeFlow 的 collaborator 边界、推断顺序和 fixture payload 未变。
- compileall、Ruff 和完整 TypeFlow 单测 `2388 passed / 587 subtests` 通过；全手写 strict 当前 `4745` 条发现且全部为 `line-too-long`。BasedPyright 无 error，但原有 protected-use/ignore warning 仍未作为本批次的结构性修复目标。

### 2026-10-05 PRE-001 tools format batch

- `tools/` 的 63 个手写脚本完成统一 Ruff 格式化；生成 registry/Unicode 产物和 `lljit/` 均未修改，gate 的 evidence、schema 和 native probe 边界保持不变。
- compileall、Ruff、BasedPyright 0/0 与相关精准回归 `225 passed / 688 subtests` 通过；全手写 strict 当前为 `4741` 条且全部是 `line-too-long`。实际优化运行的宽筛选因无进度输出被中止，未纳入通过证据。

### 2026-10-05 PRE-004 LLVM class-layout collaborator boundary

- class layout/callable-storage metadata 已从 `LLVMCodeGen` 继承链移至 `class_layout_codegen.py` 的显式 host functions；兼容 `classes.py` 导出保留，root 的 dispatch 只传递窄 `ClassCodegenHost` contract。
- 结构、feature ownership 和 dependency audit 均为 0 findings；callable-storage/type-identity/LLVM type 相关回归 `213 passed / 15 subtests`，未改变 class ABI、字段顺序或 native IR。

### 2026-10-05 PRE-004 LLVM runtime-extern collaborator boundary

- runtime extern 声明改由 `extern_codegen.py` 通过显式 host functions 负责，`LLVMCodeGen` 不再承载 `ExternDeclCodegenMixin`；声明 symbol、参数类型、EH ABI 和顺序保持不变。
- 目标静态检查、feature ownership/dependency audit 全绿，相关 codegen/callable-storage/type-identity 回归 `213 passed / 15 subtests`；旧 `externs.py` 仅保留兼容 API。

### 2026-10-05 PRE-004 LLVM global-declaration collaborator boundary

- global declaration/cache seed 已迁移到 `global_codegen.py` 的显式 `GlobalCodegenHost` functions，root 移除 `GlobalCodegenMixin` 继承；callable-storage、linkage 和 initializer 语义保持不变。
- 目标静态检查、feature ownership/dependency audit 全绿，global/callable/EH codegen 回归 `218 passed / 19 subtests`；兼容 `globals.py` 导出保留。

### 2026-10-05 Codegen host write-boundary repair

extern/global codegen fragments 已通过显式 host method 更新 root-owned 状态，消除跨对象私有属性写入与新增长行；
compiler strict、目标 BasedPyright、Ruff/compileall 和 `218 passed / 19 subtests` codegen 回归均通过。

### 2026-10-05 PRE-002 variant type-object alias regression repair

- `VariantTargetAnalyzer` 重新对 variant 的各个 `HirTypeObjectType` member 应用 class-alias coercion，修复动态 variant type-object constructor 的 member 选择回归。
- 目标静态检查与 feature ownership 全绿，reflection 用例通过，sequence/reflection/string/heap/ref-model integration 分组 `501 passed`；variant ABI、selected-index 和 ownership 保持不变。

### 2026-10-05 TypeFlow generic expected-value dispatch

完成 `engine_generic_expected_types.py` 的静态 expected binding 分派收口：入口由长流程改为五类职责 helper，
显式保留语法形态优先级和 fail-closed 行为。生成代码、语法树和 ABI 边界未触及；compileall/Ruff/BasedPyright
目标检查通过，`tests/unit/test_typeflow.py` 为 `2129 passed / 383 subtests`。
### 2026-10-05 Optimization gate state-owner refresh

析构 policy gate 的静态证据已同步当前 HIR loop state owner，修复旧属性名造成的 3 个 unit gate 假阴性；
`test_compiler_runtime_optimization_gate.py` 为 `95 passed / 747 subtests`，不涉及生成代码或 ABI。

### 2026-10-05 Final validation snapshot

目标 Python 3.14 环境下 build CLI、LLJIT status/backend、exception ABI 和 optimization 关键矩阵均通过；
全量 unit 的初次 3 个失败已归因并修复，compiler strict/dependency/feature ownership 均为 0 findings。
optimization integration 全集尚未重复跑完，未将其标记为全绿。

补充最终结果：`tests/integration` 全集 `1738 passed / 213 subtests`，optimization CLI 全集
`119 passed / 135 subtests`；integration 与关键 native/LLJIT/EH 边界均已覆盖。

修复后完整 unit 已单次通过：`4577 passed / 2151 subtests`，仅 `TestFactory` 的既有 collection warning。

补充规范收尾：`cyc.support_artifacts` 和 optimization gate 的超长 contract/comment/error 文本已拆行；Ruff、
compileall、compiler strict 与 gate 精准回归通过，全仓 strict 当前 `4753` 条，剩余类别仍只有 line-too-long。

### 2026-10-05 Callable-storage gate comment cleanup

`callable_storage_verify_01..08.py` 的 275 处重复跨对象 contract 注释已批量收短；该批次只影响注释排版，未改变 gate evidence、fail-closed 判定、payload ownership、zero-cost EH 或 native ABI。Ruff/compileall 通过，精准回归 `211 passed / 86 deselected / 36 subtests`；全手写 strict 由 `4753` 降至 `4693`，剩余均为 `line-too-long`。

### 2026-10-05 TypeFlow string collection dispatch

字符串 collection method 的 split/rsplit、splitlines、partition/rpartition、join 分支已迁为独立职责 helper，总入口仅做顺序分派；保留静态结果、容器 allocation site、参数约束和 unknown/fail-closed 语义。目标 compileall/Ruff/BasedPyright 0/0、精准回归 `9 passed`；全手写 strict 当前 `4684` 条，剩余均为 `line-too-long`。

### 2026-10-05 TypeFlow builtin call effects dispatch

普通 builtin/dunder/bool reduction 与 iterable consumption/dealloc effects 已从单一入口拆为两个职责 helper，保持 fallback、stop-iteration-only、summary 与 ownership cleanup 顺序。目标 compileall/Ruff/BasedPyright `0 errors`、完整 TypeFlow `2129 passed / 383 subtests`；全手写 strict 当前 `4684` 条，剩余均为 `line-too-long`。

### 2026-10-05 TypeFlow primitive len dispatch

primitive call 的 len 静态长度、协议长度与 variant join 已抽为独立 helper；保留 top type、constant length、非法类型诊断和 unknown-call fallback。目标 compileall/Ruff/BasedPyright 0/0、完整 TypeFlow `2129 passed / 383 subtests`；全手写 strict 当前 `4684` 条，剩余均为 `line-too-long`。

### 2026-10-05 MIR class-assignment collaborator boundary

class assignment 的声明、目标、参数源、call/invoke 与 symbol-name 五项职责已从 `MirLowerer` 的 mixin 继承链迁为显式 host functions；兼容 mixin 继续委托，module-global cleanup EH 和 `__assign__` ownership 顺序保持不变。目标静态门禁全绿，class-assign/cleanup `43 passed`、MIR EH `143 passed`；全手写 strict 当前 `4684` 条。

### 2026-10-05 MIR array-membership collaborator boundary

array membership 的 lower、element、bool-or 与 constant-fold 四项职责已从 `MirLowerer` 的 mixin 继承链迁为显式
host functions；兼容 mixin 继续委托，array size/element type 解析、短路顺序、常量折叠、MIR/LLVM ABI 与
callable-storage metadata 保持不变。目标静态检查通过，MIR EH `143 passed`、container integration `127 passed`；
完整 composition-root/session 解耦仍是未完成项。

### 2026-10-05 TypeFlow builtin predicate dispatch

`engine_call_argument_projection.py` 已将 `isinstance/issubclass` 的 subject/type 参数投影与 expected annotation
推导抽为独立职责函数；保留 positional/keyword 冲突、`env` 传播、subject identity 与 bool-return gate 语义。
目标静态检查与完整 TypeFlow `2129 passed / 383 subtests` 通过；summary/builtin 其余大方法仍在待办中。

### 2026-10-05 TypeFlow builtin repr dispatch

`repr/ascii` 的 object 参数 expected annotation 分支已抽为独立职责函数，builtin 入口由 102 行降至 93 行；
string-return gate、单参数 layout、required-count 检查与 fallback 顺序保持不变。目标静态检查与完整 TypeFlow
`2129 passed / 383 subtests` 通过；summary/builtin 其余大方法仍是待办项。

### 2026-10-05 TypeFlow list/set constructor materialization

list/set 构造器的动态 sized-iterable、静态 prefix、set unknown-entry 与 ownership-fact 装配已迁为独立职责 helper，
入口由 102 行降至 54 行；element type、hashability、object-id/ref-target、静态 set 去重和 unknown fallback 语义保持
不变。目标静态检查与完整 TypeFlow `2129 passed / 383 subtests` 通过；summary/builtin 其余大方法仍待处理。

### 2026-10-05 MIR tuple-membership collaborator boundary

tuple membership 的扫描、单元素比较与可比较性判断已从 `MirLowerer` 的 mixin 继承链迁为显式 host functions；
兼容 mixin 继续委托，异质 tuple 跳过规则、element metadata、比较顺序及 MIR/LLVM ABI 保持不变。tuple
integration `59 passed`、MIR EH `143 passed`，compiler strict 与目标静态检查全绿；其余 lowering mixin/session
解耦仍是未完成项。

### 2026-10-05 MIR sequence-membership collaborator boundary

sequence protocol membership 的循环 lowering 已从 `MirLowerer` 的 mixin 继承链迁为显式 host function；当前 block
更新改由 root-owned setter contract 完成，避免跨对象私有状态写入。resolved method 校验、zero-cost loop CFG、
索引递增、短路匹配和 MIR/LLVM ABI 保持不变。sequence integration `62 passed`、container integration `127 passed`，
compiler strict 与 feature ownership 全绿；其余 lowering mixin/session 解耦仍是未完成项。

### 2026-10-05 TypeFlow multi-source dict state owner

多 source dict 构造器的 type join、ownership 事实、静态 prefix/dynamic key 合并已迁入显式状态对象与 source helper，
入口由 105 行降至 25 行；source fail-closed、hashability、dynamic-key 不可匹配、静态覆盖顺序和 `UNKNOWN_CONST`
fallback 保持不变。目标静态检查与完整 TypeFlow `2129 passed / 383 subtests` 通过；summary/builtin 其余大方法仍待处理。

### 2026-10-05 TypeFlow iterable-to-list materialization

iterable-to-list builtin 的静态 entries、sized-iterable fallback、reversed/sorted/key 排序和 ownership facts 已抽为
独立 materialization helper，入口由 109 行降至 60 行；参数校验、key invoke、orderable 检查和 unknown const 行为
保持不变。目标静态检查与完整 TypeFlow `2129 passed / 383 subtests` 通过；summary/builtin 其余大方法仍待处理。

### 2026-10-05 TypeFlow static iterable facts

静态 iterable facts 已完成局部职责解耦：tuple、dict/key/value/item view、range 的元素投影分别由显式 helper
负责，原入口仅做类型分派；entry 数量上限、动态删除 marker、runtime tuple constant、dict item ownership 与
range 边界行为保持一致。compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes` 与 TypeFlow
`2129 passed / 383 subtests` 通过。该批次不代表 TypeFlow 全部大方法或三大 composition root 已完成。

### 2026-10-05 TypeFlow lazy iterator consumption

lazy iterator 静态消费入口已按 StopIteration-only 与普通批次应用拆分为两个显式职责 helper；保留 pending/stop
参数组顺序、分支可达性 join、source 传播和 stop-only 行为。compileall、Ruff、BasedPyright 无新增错误，TypeFlow
`2129 passed / 383 subtests` 通过；该批次不代表 TypeFlow 全部大方法或三大 composition root 已完成。

### 2026-10-05 MIR contains collaborator boundary

contains method lowering 已由 mixin 继承链迁为显式 collaborator functions，root 只负责窄 dispatch wrapper；容器
membership 分派、callable-storage metadata、MIR opcode 与 ABI 保持一致。compileall、Ruff、BasedPyright、feature
ownership、contains 精准回归和 container integration 全部通过；三大 composition root 仍未完全收口。

### 2026-10-05 TypeFlow assignability dispatch

type assignability 入口已按 variant/union、直接 shape、named class/interface 三类职责拆分；storage variance、
soft interface、interface constraint 和递归 assignability 行为保持一致。compileall、Ruff、BasedPyright 无新增
错误，TypeFlow `2129 passed / 383 subtests` 通过；该批次不代表 TypeFlow 全部大方法或三大 composition root 已完成。

### 2026-10-05 TypeFlow lazy bool-reduction plan

lazy bool-reduction 的普通 plan 已迁为显式 helper，原入口只负责批次收集、StopIteration-only 分支和 branch join；
bool 顺序、prefix/exhaustion、dynamic tail、lazy effect advancement 与 ownership metadata 保持一致。compileall、
Ruff、BasedPyright `0 errors / 0 warnings / 0 notes` 与 TypeFlow `2129 passed / 383 subtests` 通过；其余 TypeFlow
大方法和三大 composition root 仍未全部完成。

### 2026-10-05 MIR constructor-call collaborator boundary

constructor call 的解析、参数 lower、ABI symbol、call/invoke 与 owned-argument cleanup 已迁为显式 collaborator
functions，root 仅保留兼容 wrapper；generic unwrap、class alias、keyword 补全、unwind/cleanup 与 MIR/LLVM ABI
保持一致。compileall、Ruff、BasedPyright、compiler strict、feature ownership、scope constructor 与 exception
constructor 回归均通过；三大 composition root 仍未完全收口。

### 2026-10-05 PRE-010 TypeFlow callable-id invoke seam

callable-id/lambda invoke specialization 已从通用 invoke 入口抽为显式协作者；候选排序、参数补全、capture env、
callable-storage fallback、keyword 拒绝、invalid 参数诊断与 mixed type-object join 顺序保持一致。compileall、Ruff、
精准回归 `146 passed / 5 subtests` 和完整 TypeFlow `2129 passed / 383 subtests` 通过，提交 `ee1ba92b`。该批次
只关闭局部职责边界，不代表 TypeFlow 剩余大方法或三大 composition root 已全部收口。

### 2026-10-05 PRE-010 TypeFlow condition refinement dispatch

条件 refinement 入口已拆为短路条件、值后置判断、pattern 与 builtin-call 协作者，主入口降至 12 行；常量分支、
环境 join、identity/equality/membership/contains 及 pattern/call narrowing 的原顺序保持不变。目标静态检查全绿，
精准回归 `217 passed / 11 subtests`、完整 TypeFlow `2129 passed / 383 subtests`，提交 `79b912d8`。TypeFlow
剩余 summary/builtin 大方法和三大 composition root 仍未全部收口。
### 2026-10-05 PRE-010 TypeFlow declared storage coercion

declared storage coercion 已按 fast-path、metadata builder 与 fallback assignment 拆分，主入口降至 11 行；empty-container、
numeric/type-object/ilist/ref upcast、owned/ref、callable/generic-callable、uref/vref metadata 与 const 传播保持不变。
目标静态检查全绿，精准回归 `335 passed / 232 subtests`、完整 TypeFlow `2129 passed / 383 subtests`，提交 `c18fd274`。
TypeFlow 剩余 summary/builtin 大方法和三大 composition root 仍未全部收口。

### 2026-10-05 PRE-010 TypeFlow primitive range/len dispatch

primitive builtin dispatch 已将 range/len 的独立参数与静态结果职责迁入显式协作者，其他 builtin 顺序、unknown fallback
和错误边界保持不变。目标静态检查全绿，精准回归 `488 passed / 113 subtests`、完整 TypeFlow `2129 passed / 383 subtests`，
提交 `af3da4a7`。TypeFlow 剩余 summary/builtin 大方法和三大 composition root 仍未全部收口。

### 2026-10-05 PRE-010 TypeFlow expression dispatch families

expression dispatch 主入口已保留唯一 `infer_expr`，并把 literal/pattern 与 access/name/type-literal 分派迁入显式职责
协作者；unreachable、literal/pattern、new/access/ref、operator、call 顺序保持不变。目标静态检查全绿，精准回归
`1123 passed / 359 subtests`、完整 TypeFlow `2129 passed / 383 subtests`，提交 `2841974e`。TypeFlow 剩余
summary/builtin 大方法和三大 composition root 仍未全部收口。

### 2026-10-05 PRE-011 primitive support verify probes

primitive support gate 已将多组环境探针统一到显式 fail-closed runner，保留 registry、MIR/O0、optimized、conversion 与
fallback 证据边界。目标静态检查全绿，primitive gate 精准回归 `24 passed / 5 subtests`，提交 `2e62b912`；tools gate
reader/prepare/verify/schema/workspace lifecycle 仍未全部收口。

### 2026-10-05 PRE-011 compiler gate blocker evidence

gate blocker evidence 已拆为 track-spec preparation 与单 track materialization 两个显式职责，公开入口降至 23 行；
blocker status/label、missing-pattern 和 completion matrix 语义保持不变。目标静态检查全绿，combine gate 精准回归
`31 passed / 20 subtests`，提交 `35696061`；tools gate 的生命周期分层仍未全部收口。

### 2026-10-05 PRE-011 compiler gate aggregation

compiler gate combine facade 已将 command reader/schema aggregation 与 mainline evidence verification 分为显式职责，
保留 fail-closed、duplicate/missing command 和 completion JSON 语义。目标静态检查全绿，combine 精准回归 `31 passed /
20 subtests`，提交 `94476b02`；tools gate 的 reader/prepare/verify/schema/workspace lifecycle 仍需继续分层复核。

### 2026-10-05 PRE-010 TypeFlow expected operator analysis

expected-expression 的 unary/binop/variant/unsafe-cast 分派已迁为显式协作者，主入口由 129 行降至 85 行；cref read、
unary effect、typeof comparison、variant payload 与 cast target 的期望类型传播顺序保持不变。目标静态检查全绿，
精准回归 `44 passed / 23 subtests`、完整 TypeFlow `2129 passed / 383 subtests`，提交 `41c7e055`。TypeFlow
剩余 summary/builtin 大方法和三大 composition root 仍未全部收口。

### 2026-10-05 PRE-010 TypeFlow generic function specialization

泛型函数特化的参数/返回类型、IR annotation 与 field/index/global/return-field metadata substitution 已集中到显式
`_build_specialized_function`，主特化入口降至 28 行；type-parameter binding、default bound 和所有权元数据顺序保持不变。
目标静态检查全绿，精准回归 `150 passed / 225 subtests`、完整 TypeFlow `2129 passed / 383 subtests`，提交 `c75ea0b2`。
TypeFlow 剩余 summary/builtin 大方法和三大 composition root 仍未全部收口。
### 2026-10-05 PRE-010 TypeFlow callable invoke effects

callable-id/lambda invoke 的候选遍历、参数补全、specialization、summary effects 与 missing-definition 判断已隔离为
`_apply_callable_id_invoke_effects`；原入口保留 type-object/unknown 分支、mixed join、callable-storage fallback 和
最终 join，行为、payload ownership 与调用边界保持不变。目标静态检查全绿，精准回归 `295 passed / 234 subtests`，
完整 TypeFlow `2129 passed / 383 subtests`，提交 `89b7f689`。该批次不代表剩余 TypeFlow 大方法或 composition-root
解耦已完成。
### 2026-10-05 PRE-010 TypeFlow function annotation substitution

泛型函数 annotation substitution 的类型/函数体替换与声明写入元数据替换已隔离为两个职责，入口由 101 行降至 26 行；
generic bindings、IR annotation、field/index/global/return-field write metadata 的替换顺序保持不变。目标静态检查通过，
variant/generic 精准回归 `234 passed / 225 subtests`、完整 TypeFlow `2129 passed / 383 subtests` 通过，提交 `697a5e2d`。
该批次不代表剩余 TypeFlow 大方法或 composition-root 解耦完成。
### 2026-10-05 PRE-010 TypeFlow builtin call dispatch

无关键字 builtin 的 type/hasattr/isinstance/issubclass/callable/hash/repr/len/map/filter 分派已迁为显式协作者；
`_infer_call_named` 保留 user function、type-object、keyword normalization 和 unknown external 边界。目标静态检查通过，
builtin/named 精准回归 `429 passed / 244 subtests`、完整 TypeFlow `2129 passed / 383 subtests` 通过，提交 `5ae6895f`。
该批次不代表剩余 TypeFlow 大方法或 composition-root 解耦完成。
### 2026-10-05 PRE-010 TypeFlow named call effects

已解析 named-call 的候选遍历、specialization、summary 求解和环境 join 已隔离为显式协作者；入口继续控制 builtin、
type-object、unknown external 与 keyword normalization 边界。目标静态检查通过，call/method 精准回归 `560 passed /
259 subtests`、完整 TypeFlow `2129 passed / 383 subtests` 通过，提交 `143b1586`。该批次不代表剩余 TypeFlow 大方法
或 composition-root 解耦完成。
### 2026-10-05 PRE-004 MIR list membership host routing correction

list membership 的主扫描入口已改为显式 `lower_list_membership(host, ...)`，修复递归 wrapper 并保持 list/array/tuple
membership 行为与 ABI；内部 block helper 仍由兼容 mixin 提供，完整 composition-root MRO 迁移继续列为未完成。目标静态
检查通过，container integration `127 passed`，提交 `834d5358`。
### 2026-10-05 PRE-004 MIR dict-view membership host routing

dict.values/dict.items membership 的入口已隔离为显式 host collaborator，保留 dict-view 扫描 block helper 和既有 MIR/ABI
语义；该批次不代表兼容 mixin 的完整 MRO 迁移。目标静态检查通过，container integration `127 passed`，提交 `acd3caae`。
### 2026-10-05 PRE-010 HIR constructor name resolution

泛型 class constructor、泛型 type-object 与 `new` 的名称/类型/参数解析已从通用表达式入口隔离为三个 helper，保留原有
scope 与 resolved_def 传播。目标静态检查全绿，HIR 单元 `34 passed / 36 subtests`，提交 `6e9e9376`；其余 HIR facade
和 composition-root 解耦仍需继续。
### 2026-10-05 PRE-010 HIR builtin loop inference

内置容器及 iterator view 的 loop target inference 已从通用 family dispatcher 隔离为独立职责，保留 protocol fallback、
target arity 与错误语义。目标静态检查全绿，相关回归 `174 passed`，提交 `f6078614`；HIR/TypeInferrer 剩余解耦继续列为未完成。
### 2026-10-05 PRE-010 HIR pointer binary operator typing

ref/cref/vref 二元运算的类型判断与错误边界已从通用 binop dispatcher 隔离，保留引用差值、指针禁止运算及元素类型检查。
目标静态检查全绿，HIR/adapter 回归 `192 passed / 31 subtests`，提交 `2e39d928`；剩余 HIR facade 和 composition-root
解耦继续列为未完成。
### 2026-10-05 PRE-010 HIR name reference inference

变量、函数、class/protocol type-object 和 builtin name 的类型推导已从通用 expression dispatcher 隔离为独立职责，保留
definite-assignment、`self` fallback 与错误诊断。目标静态检查全绿，HIR/adapter 回归 `183 passed / 31 subtests`，提交
`b51d56ce`；剩余 HIR facade/session 解耦继续列为未完成。
### 2026-10-05 PRE-010 HIR reflection expression inference

反射表达式的 subject inference、exception binding/record 标记与 bool/int 结果类型已隔离为独立职责，`hasattr` 的 metadata
边界得到明确。目标静态检查全绿，HIR/adapter 回归 `183 passed / 31 subtests`，提交 `1565c2a4`；剩余 HIR facade/session
解耦继续列为未完成。
### 2026-10-05 PRE-002 MIR assignment host contract edges

assignment orchestration 的 3 个跨职责 host 边界已显式标注原因并保持行为不变；相关 class-assignment/tuple integration
`85 passed`，提交 `71b1c59f`。其余 MIR contract warning 与 composition-root 解耦继续列为未完成。

2026-10-05 PRE-002 MIR ternary/subscript block-state contract：为
`expression_ternary_subscript.py` 的 `_current_block` 补充显式 property contract 和 `@override`，消除该 fragment 的
静态类型诊断；compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes` 与 container integration `127 passed`
通过，提交 `a359412f`。该项仅收口静态 contract，不代表 MIR lowering session 或 composition-root 完成。

2026-10-05 PRE-002 MIR list-membership override contract：为 `MirLowerer._lower_list_membership` 补充 `@override`，
消除 root wrapper 的静态 contract 诊断；compileall、Ruff、BasedPyright 全绿，container integration `127 passed`，提交
`9122bec9`。该项不代表 MIR lowering session 或 composition-root 完成。

2026-10-05 PRE-002 MIR call/dependency host contracts：为 callable tracking、call expression 和 external dependency
fragment 补充显式 host contract/override 与最小 protected-use 原因，消除 5 条静态 warning；compileall、Ruff、BasedPyright
全绿，相关结构与 container 回归 `144 passed / 117 subtests`，提交 `c0384c4f`。其余 MIR warning、lowering session 和
composition-root 解耦继续列为未完成。

2026-10-05 PRE-002 MIR iterator-state host edges：为 iterator cursor 的 load、temporary 与 block 写入补充窄范围跨职责
contract 说明，消除 6 条 protected-use warning；compileall、Ruff、BasedPyright 全绿，结构测试 `17 passed / 21 subtests`，
提交 `934c1f5b`。其余 MIR warning、lowering session 和 composition-root 解耦继续列为未完成。

2026-10-05 PRE-002 MIR control-flow state contracts：为 control-flow fragment 补充 block/condition 类型边界并明确消费
静态 lowering 与 loop cleanup 结果，消除 14 条 warning；compileall、Ruff、BasedPyright 全绿，MIR/EH/control-flow 回归
`152 passed / 2 subtests`，提交 `712af8bc`。其余 MIR warning、lowering session 和 composition-root 解耦继续列为未完成。

2026-10-05 PRE-002 MIR static-condition host edges：为静态条件 fragment 的类型规范化、runtime protocol/class interface
查询补充窄范围跨职责 contract 说明，消除 14 条 warning；compileall、Ruff、BasedPyright 全绿，MIR/EH/control-flow 回归
`152 passed / 2 subtests`，提交 `be8cf382`。其余 MIR warning、lowering session 和 composition-root 解耦继续列为未完成。

2026-10-05 PRE-002 MIR destructure/reference host edges：为 tuple 解构 temporary、target storage、store 与 ref GEP 写入补充
窄范围跨职责 contract 说明，消除 17 条 warning；compileall、Ruff、BasedPyright 全绿，assignment/lvalue 结构测试 `9 passed`，
提交 `331e11eb`。其余 MIR warning、lowering session 和 composition-root 解耦继续列为未完成。

2026-10-05 PRE-002 MIR array-index loop host edges：为 fixed-array loop 的 target binding、block、metadata 与 cleanup 操作
补充窄范围跨职责 contract 说明，消除 19 条 warning；compileall、Ruff、BasedPyright 全绿，container/lowering 回归
`137 passed / 11 subtests`，提交 `c35a2140`。其余 MIR warning、lowering session 和 composition-root 解耦继续列为未完成。

2026-10-05 PRE-002 MIR guarded-class cleanup host edges：为 cleanup registry、initialized flag、destructor guard 与
block/function context 补充窄范围跨职责 contract 说明，消除 19 条 warning；compileall、Ruff、BasedPyright 全绿，cleanup/EH
回归 `158 passed / 30 subtests`，提交 `a4ee7713`。其余 MIR warning、lowering session 和 composition-root 解耦继续列为未完成。

2026-10-05 PRE-002 MIR host-contract audit normalization：统一多个 MIR fragment 的窄范围 pyright 原因说明并修正超长行；
compiler coding-standard 对相关模块为 0 findings，BasedPyright 目标文件全绿，相关回归 `322 passed / 65 subtests`，提交
`020d9a0d`。该项仅修正规范证据，不代表全仓 BasedPyright 或 composition-root 完成。

2026-10-05 PRE-002 compiler coding-standard closure：list membership 的 block setter contract 与 HIR pointer error message
规范修正已完成，compiler scope coding-standard 为 `613 modules / 0 findings`；相关回归 `153 passed / 55 subtests`，提交
`fe2fa0e1`。全仓 BasedPyright 与 composition-root 解耦继续列为未完成。

2026-10-05 PRE-010 TypeFlow summary iteration composition：函数 summary 的单轮 CFG 分析、return 归一化、write/delete
effect 合并和 next-summary 构造已收敛到 `summary_iteration.py::compose_summary_iteration`，solver root 仅保留 module scope、
外部函数分派、iteration lifecycle、收敛判断和状态安装。该变更不改变 effect contract、递归 active-stack、summary
字段布局或 materialization 顺序。compileall、Ruff、BasedPyright 全绿，summary/effect 回归 `389 passed / 64 subtests`，
提交 `0982a552`；TypeFlow 其余 builtin 大方法和 composition-root 解耦仍未完成。

2026-10-05 PRE-010 TypeFlow type-object method effects：type-object static method 的 layer lookup、参数补全、generic
specialization、summary materialization 和 StopIteration-only 过滤已迁入显式 helper；builtin normalization/fallback 仍由
入口负责，layer short-circuit 与环境 join 顺序不变。compileall、Ruff、BasedPyright 全绿，named/type-object/summary 回归
`458 passed / 64 subtests`，提交 `f56f0f43`；TypeFlow 其余 builtin 大方法与 composition-root 解耦仍未完成。

2026-10-05 PRE-010 TypeFlow user method StopIteration layers：单 receiver type 的用户 method layer lookup、参数补全、
interface receiver 修正与 specialization 风险查询已迁入显式 helper；builtin fallback 和 union applicable 汇总留在入口，
短路语义不变。compileall、Ruff、BasedPyright 全绿，StopIteration/method/callable/summary 回归 `540 passed / 303 subtests`，
提交 `6e35a66b`；TypeFlow 其余 builtin 大方法与 composition-root 解耦仍未完成。

2026-10-05 PRE-010 TypeFlow type-object identity refinement：四类 subject identity refinement 已迁入显式 helper，入口
保留 operand target 解析与 `is`/`is not` 分支交换，字段/索引/deref/name 的收窄及初始化诊断行为不变。compileall、Ruff、
BasedPyright 全绿，membership/type-object/identity 回归 `195 passed / 8 subtests`，提交 `4f93f22a`；TypeFlow 其余 builtin
大方法与 composition-root 解耦仍未完成。

2026-10-05 当前验证快照：TypeFlow 相关 unit/fixture/module-initialization/lvalue 回归合计 `2147 passed / 587 subtests`，
`basedpyright tools` 为 `0 errors / 0 warnings / 0 notes`；本轮新增的 summary iteration、type-object method effects、
user-method StopIteration、type-object identity 和 gate seam 变更均已提交并记录。composition-root 完整迁移、`cyc/` 全仓
BasedPyright 和最终 PRE-013 长测仍保持未完成状态。

2026-10-05 PRE-011 tools compiler runtime gate seam：保留结构测试依赖的 `_read_gate_source` 兼容 helper，将 unused-function
说明移到定义行；行为和 gate source 读取契约不变。compileall、Ruff、BasedPyright 全绿，精准回归 `10 passed / 63 subtests`，
提交 `a3f42a6d`。

2026-10-05 PRE-002 HIR semantic-root typing boundary：`modules.py` 以窄 factory 记录 Protocol-composed
`NameResolver`/`TypeInferrer` 的运行时 root，并将 imported module 聚合显式收窄为 `HirModule`；消除该入口的抽象类和
Unknown 诊断，不改变 name/type inference 顺序。compiler coding-standard `613 modules / 0 findings`，目标 BasedPyright
全绿，HIR/module structure 回归 `30 passed / 62 subtests`，提交 `f868f36c`；`cyc/` 其余类型债务仍未完成。

2026-10-05 PRE-010 TypeFlow summary/builtin long-method closure：重新审计 summary/builtin/method/call/StopIteration
相关模块后，未发现未拆分的多职责长总控；剩余超过 100 行函数均为已有单一职责 helper。TypeFlow 全量回归 `2147 passed /
587 subtests`，该宏观长方法项已收口；composition-root 与全仓 BasedPyright 继续列为未完成。

2026-10-05 PRE-002 semantic-root construction boundary：名称解析与类型推断 root 工厂统一置于
`cyc.hir.semantic_analysis`；compiler 只通过窄 `_new_mir_lowerer`/`_new_llvm_codegen` 工厂创建 MIR/codegen
composition root，并保留既有 `cyc.compiler` patch seam。该批次目标 compileall、Ruff、BasedPyright 均为 `0/0/0`，
HIR/module structure `30 passed / 62 subtests`，IR backend provider `6 passed`，提交 `91e075d5`。这证明 root
构造边界的静态类型问题已收口，但不将三大 facade 的完整职责 session 解耦误报为完成。

2026-10-05 PRE-002 dependency artifact typing boundary：`cyc/main_dependencies.py` 的 reader、sidecar、artifact
aggregation 和 symbol qualification 现在使用显式容器类型，并复用 semantic root factory；compileall、Ruff、BasedPyright
为 `0/0/0`，interface ABI 回归 `40 passed / 9 subtests`，提交 `aa6c35c7`。该批次只减少 `cyc/` 的 Unknown/signature
债务，不改变 dependency ABI 或 import graph 语义。

2026-10-05 PRE-011 syntax highlighting typing boundary：`cyc/tools/highlight.py` 的 listener override、ANTLR node
容器和 CLI JSON payload 已显式收窄；compileall、Ruff、BasedPyright 为 `0/0/0`，高亮回归 `1 passed`，提交 `c8611fc2`。
该局部规范修复不改变高亮 token、符号索引或错误响应契约，tools gate lifecycle 与全仓 Python 门禁仍列为未完成。

2026-10-05 PRE-002 function codegen contract cast cleanup：移除 function terminator payload 上 4 处冗余对象转换，
保留 tuple/list 形状检查与 ABI contract；compileall、Ruff、BasedPyright `0/0/0`，feature ownership `2 passed`，提交
`462a780b`。剩余 codegen/MIR feature family 的类型债务继续按批次处理。

2026-10-05 PRE-002 memory codegen contract cast cleanup：移除 memory metadata helper 中 4 处冗余对象转换，保留
MIR payload 的形状检查；compileall、Ruff、BasedPyright `0/0/0`，feature ownership `2 passed`，提交 `92b35367`。

2026-10-05 PRE-002 variant tuple lifecycle host contract：variant tuple cleanup 直接使用现有 host contract，删除重复
局部 Protocol 并清除 4 条 protected-use warning；compileall、Ruff、BasedPyright `0/0/0`，variant/MIR 回归
`17 passed / 33 subtests`，提交 `abbb60a5`。

2026-10-05 PRE-002 dict runtime operations host contract：dict set helper 直接使用既有 host contract，删除重复局部
Protocol 并清除 5 条 protected-use warning；compileall、Ruff、BasedPyright `0/0/0`，dict/container 回归
`14 passed / 23 subtests`，提交 `f8ef0fcd`。

2026-10-05 PRE-002 container cleanup free-dispatch host contract：cleanup free helper 直接使用既有 host contract，删除
重复局部 Protocol 并清除 7 条 protected-use warning；compileall、Ruff、BasedPyright `0/0/0`，cleanup/container 回归
`16 passed / 33 subtests`，提交 `1df982ef`。

2026-10-05 PRE-002 cleanup destructor host contract：外部 class destructor helper 直接使用既有 host contract，删除
重复局部 Protocol 并清除 7 条 protected-use warning；compileall、Ruff、BasedPyright `0/0/0`，cleanup/container 回归
`16 passed / 33 subtests`，提交 `a1689687`。

2026-10-05 PRE-002 set codegen result-consumption boundary：显式消费 5 个 set binding helper 返回值，清除同数
`reportUnusedCallResult`；compileall、Ruff、BasedPyright `0/0/0`，set structure 回归 `6 passed / 6 subtests`，提交
`724aef77`。

2026-10-05 PRE-002 dict codegen result-consumption boundary：显式消费 6 个 dict binding helper 返回值，清除同数
`reportUnusedCallResult`；compileall、Ruff、BasedPyright `0/0/0`，dict structure 回归 `6 passed / 8 subtests`，提交
`33202d12`。

2026-10-05 PRE-011 compiler gate completion assembly：combine gate 的 aggregation、evidence、completion assessment 和
command payload 已按职责拆分，保留 fail-closed 证据结构；compileall、Ruff、BasedPyright `0/0/0`，精准回归
`31 passed / 20 subtests`，提交 `4ea4e315`。tools 其他 lifecycle fragments 仍列为未完成。

2026-10-05 PRE-002 vref type-object helper typing：补齐 type-object constructor/drop helper 的组合宿主 builder 类型，
并显式消费 builder 返回值；未修改语法、HIR/MIR lowering、LLVM ABI 或异常/ownership 行为。目标 compileall、Ruff、
BasedPyright `0/0/0`，vref table structure `8 passed / 22 subtests`。全局 facade 解耦与最终门禁仍需后续批次验证。

2026-10-05 PRE-002 runtime extern declaration result boundary：runtime extern helper 的 LLVM function 返回值已显式消费，
未修改 grammar、HIR/MIR、LLVM ABI、zero-cost EH 或 ownership。目标 compileall、Ruff、BasedPyright `0/0/0`，LLVM
type/EH/IR factory/vref structure 回归 `27 passed / 66 subtests`。全局 facade 解耦与最终门禁仍未完成。

2026-10-05 PRE-002 string builtin builder-result boundary：string scanning builder 返回值已显式消费，未修改 grammar、
HIR/MIR lowering、UTF-8/UAX 行为、zero-cost EH 或 string ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，exception
integration string 精准回归 `76 passed / 22 subtests`。最终全量门禁仍未执行。

2026-10-05 PRE-002 numeric codegen typing boundary：numeric opcode set 与 IR builder 返回值类型已显式收窄，未修改
grammar、HIR/MIR lowering、数值/比较行为、zero-cost EH 或 LLVM ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，
codegen values/structure 回归 `16 passed / 18 subtests`。最终全量门禁仍未执行。

2026-10-05 PRE-004 TypeInferrer semantic session closure：TypeInferrer 的模块输入、函数状态和 feature analyzers 均由
同一 semantic session 持有，表达式/语句仅保留单一分派入口；未改变 grammar、HIR 类型语义或 public API。目标文件
compileall、Ruff、BasedPyright `0/0/0`，semantic declaration/host/call structure `26 passed / 50 subtests`。剩余
composition-root 与最终全量门禁仍需继续。

2026-10-05 PRE-011 tools gate lifecycle closure：工具门禁的 reader、prepare/verify/workspace/finish、schema 与 combine
边界保持单向，未改变编译器行为或 exception/ABI 证据；缺失/重复/schema/evidence 仍 fail-closed。tools compileall、Ruff、
BasedPyright `0/0/0`，gate lifecycle 结构 `9 passed / 74 subtests`。最终全量门禁仍需执行。

2026-10-05 PRE-002 container slice cleanup result boundary：slice cleanup 的 IR builder 返回值已显式消费，未修改
grammar、HIR/MIR lowering、ownership、zero-cost EH 或 callable-storage ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，
container cleanup structure `8 passed / 18 subtests`。

2026-10-05 PRE-002 vref dispatch builder-result boundary：static/constructor/result-layout dispatch 中未使用的 IR
builder/var-binding 返回值已显式消费；语法、HIR/MIR lowering、zero-cost EH、owned-result cleanup 与 LLVM ABI 均未改变。
目标 compileall、Ruff、BasedPyright `0/0/0`，vref table structure `8 passed / 22 subtests`。最终全量门禁仍未执行。

2026-10-05 PRE-002 object lifecycle metadata/result boundary：object/array lifecycle metadata 与 MIR 变量序列在
单一入口显式收窄，store/bind/constructor/destructor/deallocation builder 结果显式消费；未修改 grammar、HIR/MIR
lowering、ownership、zero-cost EH、callable-storage ABI 或 runtime ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，
value codegen structure `16 passed / 18 subtests`。完整 facade/session 解耦仍未完成。

2026-10-05 PRE-002 vref host contract/result boundary：vref collaborator 在静态检查期直接继承组合 host contract，
metadata/argument payload 显式收窄，witness lookup 与 dynamic-call 路径的 builder/bind 返回值显式消费；未修改 vref
ABI、owned-result cleanup、zero-cost EH 或 LLVM pointer adjustment 语义。目标 compileall、Ruff、BasedPyright `0/0/0`，
vref/callable-storage 精准回归 `210 passed / 25 subtests`。LLVMCodeGen 全局 facade/session 解耦仍未完成。

2026-10-05 PRE-002 vref payload contract cast cleanup：移除 vref table payload reader 中 4 处冗余 object cast，保留
mapping 形状校验与 TypeObject payload contract；未修改 grammar、HIR/MIR lowering、vref ABI 或 table layout。目标
compileall、Ruff、BasedPyright `0/0/0`，vref table structure `8 passed / 22 subtests`。

2026-10-05 PRE-002 EH terminator result boundary：EH terminator dispatch 的 invoke/bind/unreachable/resume 返回值已
显式消费，并移除 operand value 上冗余 cast；未修改 zero-cost EH、catch dispatch、throw/rethrow、landing resume 或
runtime ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，EH structure `4 passed`，完整 codegen EH `854 passed /
50 subtests`。

2026-10-05 PRE-002 function body state boundary：function codegen 的逐 function builder/cache/unsigned 状态显式
类型化，并消费 parameter bind 返回值；未修改 MIR block 顺序、landing pad、function ABI 或 LLVM IR 语义。目标 compileall、
Ruff、BasedPyright `0/0/0`，function structure `6 passed / 7 subtests`。

2026-10-05 PRE-004 container runtime storage host contract：storage/metadata fragment 删除重复局部 Protocol，直接
使用公开 `ContainerRuntimeHost`，并对 hash/lifecycle/storage helper 补齐 override 与 optional destructor 类型边界；未
修改 container ABI、callable-storage projection、cleanup 或 hash/equality 行为。目标 compileall、Ruff、BasedPyright
`0/0/0`，container runtime/cleanup/list/dict/set structure `36 passed / 65 subtests`。

2026-10-05 PRE-004 variant destruction host contract：variant destruction fragment 删除重复的 tag/member/owned
cleanup Protocol，直接使用公开 `VariantCodegenHost`；未修改 variant tag dispatch、class destructor、recursive owned
cleanup、callable-storage metadata 或 zero-cost cleanup 顺序。目标 compileall、Ruff、BasedPyright `0/0/0`，
variant/container structure `16 passed / 31 subtests`。

2026-10-05 PRE-004 dict retain/copy host contract：dict retain/copy fragment 删除重复局部 Protocol，直接使用公开
`DictContainerHost`；未修改 ownership move、per-entry retain、callable-storage metadata、runtime iteration 或 dict ABI。
目标 compileall、Ruff、BasedPyright `0/0/0`，dict/runtime structure `14 passed / 23 subtests`。

2026-10-05 PRE-004 set retain/copy host contract：set retain/copy fragment 删除重复局部 Protocol，直接使用公开
`SetContainerHost`；未修改 ownership move、per-element retain、callable-storage metadata、runtime iteration 或 set ABI。
目标 compileall、Ruff、BasedPyright `0/0/0`，set/runtime structure `14 passed / 21 subtests`。

2026-10-05 PRE-004 callable lifecycle host contract：callable lifecycle fragment 删除重复 clean-callable copy Protocol，
直接使用公开 `CallCodegenHost`；未修改 clean callable ABI、环境 copy/release、MIR ownership 标记或间接调用参数适配。
目标 compileall、Ruff、BasedPyright `0/0/0`，calls/callable ABI tests `210 passed / 36 subtests`。

2026-10-05 PRE-004 memory load/pointer host contract：memory load/pointer fragment 删除 aggregate store coercion 局部
Protocol，直接使用公开 `MemoryCodegenMixinBase`；未修改 pointer metadata、null trap、raw allocation/deallocation 或
class layout adjustment。目标 compileall、Ruff、BasedPyright `0/0/0`，memory/storage structure `12 passed / 8 subtests`。

2026-10-05 PRE-004 variant owned-value cleanup host contract：variant owned cleanup fragment 删除递归 cleanup 查询、
lifecycle、metadata wrapper 与 dict cleanup 的重复局部 Protocol，直接使用公开 `VariantCodegenHost`；未修改 variant/class/
container/tuple/array recursive ownership cleanup、callable metadata 投影或 destructor 顺序。目标 compileall、Ruff、
BasedPyright `0/0/0`，variant/MIR cleanup structure `25 passed / 51 subtests`。

2026-10-05 PRE-004 container runtime variant lifecycle host contract：container runtime variant lifecycle fragment 删除
variant destructor wrapper 的重复局部 Protocol，直接使用公开 `ContainerRuntimeHost`；未修改 variant callback、byte fallback、
ABI storage projection 或 builder restoration。目标 compileall、Ruff、BasedPyright `0/0/0`，container/variant structure
`17 passed / 31 subtests`。

2026-10-05 PRE-004 variant address/copy host contract：variant address/copy fragment 删除 value-boundary retain 与 recursive
callable-storage 查询的重复局部 Protocol，直接使用公开 `VariantCodegenHost`；未修改 storage metadata、ownership move、
recursive copy 或 ABI projection。目标 compileall、Ruff、BasedPyright `0/0/0`，variant/MIR contract structure
`17 passed / 33 subtests`。

2026-10-05 PRE-004 class callback host contract：class callback fragment 删除 class destructor symbol 查询的重复局部
Protocol，直接使用公开 `ContainerRuntimeHost`；未修改 class callback ABI、zero-cost callback 参数检查、外部 symbol
qualification 或 builder restoration。目标 compileall、Ruff、BasedPyright `0/0/0`，container runtime structure
`9 passed / 15 subtests`。

2026-10-05 PRE-004 composition state property contracts：各 codegen host stub 将共享 cache/HIR map/descriptor/grounding
状态改为只读 property contract，和 `CodegenSessionFacade` 的 session-owned property 对齐；composition root 仅保留
function-entry state 的有说明兼容边界。目标 compileall、Ruff、BasedPyright `0/0/0`，codegen structure
`65 passed / 129 subtests`。
全量 codegen scan 的两条剩余提示仅来自生成的 `unicode_grapheme_data.py`，未计入手写模块债务。

2026-10-05 PRE-004 callable union thunk host contract：callable union thunk fragment 直接使用公开 `CallCodegenHost`，并
补齐 tag dispatch/case call/argument coercion/payload extraction override；未修改 union tag decision、capture layout、
class-value address adaptation 或 clean callable ABI。目标 compileall、Ruff、BasedPyright `0/0/0`，calls/callable ABI
tests `210 passed / 36 subtests`。

2026-10-05 PRE-004 LLVM instruction dispatch host boundary：instruction dispatch 继续通过显式 host/context 分派，protected
capability 仅在窄 contract 位置保留中文说明的最小忽略；未修改 opcode 顺序、feature host 分派、TRAP/THROW/BITCAST 或
vref fallback。目标 compileall、Ruff、BasedPyright `0/0/0`，EH dispatch structure `4 passed`。

2026-10-05 PRE-004 function-entry 与 cleanup property contract 收尾：function-entry cache/block/unsigned 状态改用
`FunctionCodegenBodyMixin` 静态 property contract 对接唯一 `CodegenModuleState`，移除 composition root 不再需要的
variable-override ignore；cleanup range 写回改用显式 setter contract。未修改语法、HIR/MIR 形状、zero-cost EH、payload
ownership、cleanup 顺序或 LLVM ABI。compiler coding-standard strict 为 `613 modules / 0 findings`，目标 codegen
BasedPyright `0 errors / 0 warnings / 0 notes`，受影响 codegen/MIR cleanup/EH 回归 `1022 passed / 90 subtests`。

2026-10-05 PRE-004 list membership composition-root dispatch：`ListMembershipLoweringMixin` 已从 `MirLowerer` 直接
继承链移出，改由 `ListMembershipLoweringOrchestrator(host)` 持有 scan 实现；root 只做显式 dispatch，list scan CFG、元素
比较、cleanup/ownership 与 ABI metadata 保持不变。目标 compileall、Ruff 通过，MIR lower dependency/EH/expression 回归
`160 passed / 21 subtests`；目标文件 BasedPyright 已收口为 `0 errors / 0 warnings / 0 notes`。该局部收口不等价于全仓
手写 Python 类型门禁完成，剩余 composition-root 和其他 lowering family 仍列为待办。

2026-10-05 PRE-004 dict-view membership composition-root dispatch：`DictViewMembershipLoweringMixin` 已从
`MirLowerer` 直接继承链移出，改由 `DictViewMembershipLoweringOrchestrator(host)` 持有 values/items scan；root 只保留
窄 wrapper，并补充 MRO/owner 结构门禁。未修改 dict-view block CFG、key/value comparison、tuple address materialization、
cleanup 或 ABI metadata。目标 compileall、Ruff、BasedPyright `0 errors / 0 warnings / 0 notes`，membership/TypeFlow 精准
回归 `86 passed`。

2026-10-05 PRE-004 LLVM instruction-dispatch direct-MRO closure：`LLVMCodeGen` 现在显式持有
`LLVMInstructionDispatchOrchestrator`，仅保留 `_translate_instr` wrapper，并移除 `LLVMInstructionDispatchMixin` 直接
继承；MIR opcode 顺序、TRAP/THROW/BITCAST、vref fallback、zero-cost EH、container 与 native ABI 边界保持不变。目标
compileall、Ruff、BasedPyright `0/0/0`，相关 codegen/EH/ABI 回归 `212 passed / 3 subtests`。剩余
LLVMCodeGen session/collaborator 全量迁移仍列为未完成。

2026-10-05 PRE-004 tuple lowering direct-MRO closure：`TupleLoweringMixin` 已从 `MirLowerer` 直接继承链移出，改由
`TupleLoweringOrchestrator(host)` 持有 tuple comparison/subscript 实现；root 只保留 comparison、value/dynamic-lvalue
subscript 与 tuple-element address 窄 wrapper。未修改 tuple CFG、dynamic index trap、callable-storage metadata、ownership
或 ABI。lower/tuple/tuple-contract BasedPyright `0/0/0`，Ruff/compileall 通过，MIR lower/EH/dependency 回归
`174 passed / 96 subtests`；tuple host forwarding 通过显式 TYPE_CHECKING contract 表达，未添加宽泛 warning 忽略。

2026-10-05 PRE-001 TypeFlow access-condition line-length batch：`engine_access_conditions.py` 的跨职责 host-contract
赋值已按括号折行，逐处保留中文 `reportPrivateUsage` 原因；同时收口 support artifact 与 TypeFlow report summary 的
长行。未改变 refinement 分支、deref/field/index/hasattr/type-is 环境 join。目标 Ruff/compileall/BasedPyright `0/0/0`，
精准回归 `73 passed / 13 subtests`；全仓 strict 发现由 `4,740` 降至 `4,685`。

2026-10-05 PRE-001 TypeFlow engine contract line-length batch：`engine_sequence_methods.py`、
`engine_builtin_method_facts.py` 与 `engine_expression_inference.py` 的 host-contract 赋值已按括号折行，逐处保留
中文 `reportPrivateUsage` 原因。未改变 builtin/sequence/effect/expression 分派。三个模块 Ruff/compileall/BasedPyright
`0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `4,414`。

2026-10-05 PRE-001 TypeFlow stop-iteration/initialization/numeric batch：三个 TypeFlow 模块的 host-contract 长赋值已
按职责边界折行，并修复批量转换的注释位置；语义、StopIteration/初始化/numeric builtin 分派保持不变。目标
compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `4,228`。

2026-10-05 PRE-001 TypeFlow stop-iteration/expected-expression/placement batch：三个 TypeFlow 模块的 host-contract
长赋值已按职责边界折行；未改变 StopIteration、expected-expression 或 placement 分派。目标 compileall、Ruff、BasedPyright
`0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `4,042`。

2026-10-05 PRE-001 TypeFlow callable/expected stop-iteration/primitive batch：三个 TypeFlow 模块的 host-contract 长
赋值已按职责边界折行；未改变 callable/StopIteration、expected-expression 或 primitive method 分派。目标 compileall、Ruff、
BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `3,879`。

该批次已提交为 `2165c36c`；剩余 TypeFlow/tools 长行与 composition-root 解耦仍未完成。

2026-10-05 PRE-001 TypeFlow condition/literal/symbol batch：三个 TypeFlow 模块的 host-contract 长赋值已按职责边界折行；
未改变条件流、literal/pattern 或符号解析分派。目标 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元
`2129 passed / 383 subtests`；全仓 strict 发现降至 `3,705`。

2026-10-05 PRE-001 TypeFlow summary/interface/method/index batch：五个高密度 TypeFlow 模块的 host-contract 长赋值已
按职责边界折行并修复注释归属；未改变 summary/interface/method/index/call 分派。目标 compileall、Ruff、BasedPyright
`0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `3,463`。

2026-10-05 PRE-001 TypeFlow reference/assignability/container batch：十个 TypeFlow 模块的 host-contract 长赋值已
按职责边界折行并修复 pyright 注释归属；未改变 reference/assignability/container/allocation/field/generic/membership
分派。目标 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict
发现降至 `3,021`。

2026-10-05 PRE-001 TypeFlow pattern/call/statement batch：十个 TypeFlow 模块的 host-contract 长赋值已按职责边界折行，
并修复 3 处既有 pyright 注释归属；未改变 pattern/call/map/filter/statement/lvalue/named-call/dict-index 分派。目标
compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `2,559`。

2026-10-05 PRE-001 TypeFlow method/control/iterator/builtin batch：十个 TypeFlow 模块的 host-contract 长赋值已按职责
边界折行并修复 25 处 pyright 注释归属；未改变 method/control/expected/iterator/type-object/builtin/sequence/binary/callable
分派。目标 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict
发现降至 `2,157`。

2026-10-05 PRE-001 TypeFlow pattern/runtime/iterator/effect batch：十个 TypeFlow 模块的 host-contract 长赋值已按职责
边界折行并修复 21 处 pyright 注释归属；未改变 pattern/runtime/iterator/call/effect/dispatch 分派。目标 compileall、Ruff、
BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `1,847`。

2026-10-05 PRE-001 TypeFlow effects/assignment/pattern batch：十个 TypeFlow 模块的 host-contract 长赋值已按职责边界折行，
并修复 12 处 pyright 注释归属；未改变 effects/function-keys/numeric/sequence/variant/literal/refine/method 分派。目标
compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `1,508`。

2026-10-05 PRE-001 TypeFlow container/static/analysis/iterator batch：十个 TypeFlow 模块的 host-contract 长赋值已按职责
边界折行并修复 3 处 pyright 注释归属；未改变 container/static/analysis/specialization/iterator/operator/slice/effect/field/ref
分派。目标 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict
发现降至 `1,213`。

2026-10-05 PRE-001 TypeFlow scalar/operator/effect/invoke batch：十个 TypeFlow 模块的 host-contract 长赋值已按职责边界
折行并修复 4 处 pyright 注释归属；未改变 scalar/operator/method/summary/unary/coercion/effect/invoke 分派。目标
compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `931`。

2026-10-05 PRE-001 TypeFlow static-facts/callable/string batch：十个 TypeFlow 模块的 host-contract 长赋值已按职责边界折行，
并修复 7 处 pyright 注释归属；未改变 static-facts/generic/binding/callable/method/literal/sequence/string/call 分派。目标
compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓 strict 发现降至 `758`。

2026-10-05 PRE-001 TypeFlow expected/iterator/static-membership batch：十个 TypeFlow 模块的 host-contract 长赋值已按职责
边界折行并修复 10 处 pyright 注释归属；未改变 expected/iterator/static-membership/type-object/initialization/summary/named-call/
callable/index 分派。目标 compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量单元 `2129 passed / 383 subtests`；全仓
strict 发现降至 `669`。

2026-10-05 PRE-001 TypeFlow cross-module reason-comment normalization：剩余 TypeFlow 手写模块的中文
`reportPrivateUsage` 原因注释已统一到上一行，并修复两处 summary contract 位置；全量 Ruff/BasedPyright `0/0/0`、
TypeFlow `2129 passed / 383 subtests`，全仓 strict 发现降至 `557`。剩余主要是长调用/属性表达式与 tools gate 脚本。

2026-10-05 PRE-001 tools callable-storage gate reason-comment batch：gate step 的跨对象 pyright 原因注释已统一，相关
Ruff/BasedPyright `0/0/0`、精准回归 `9 passed / 52 subtests`；全仓 strict 发现降至 `506`。

2026-10-05 PRE-001 TypeFlow deferred formatting closure：剩余 TypeFlow 手写模块完成 Ruff 规范换行，并修复
`reportPrivateUsage` 注释归属。该批次仅调整格式与静态 contract 说明，不改变语法单元实现、推导顺序、异常/cleanup、
payload ownership、MIR/LLVM ABI 或 LLJIT/native IR 边界。compileall、Ruff、BasedPyright `0/0/0`，TypeFlow 全量
单元 `2129 passed / 383 subtests`；全仓 strict 最新快照 `497` 条，全部为超长行。三大 composition root 完整解耦和
最终全量门禁仍记录为未完成。

2026-10-05 PRE-001 strict line-width closure：规范审计器现在仅豁免代码前缀不超过 100、窄化且有中文原因的工具指令，
保留宽泛/无原因 ignore 的严格检查；剩余真实长字符串已拆分。审计器单测 `12 passed`，全仓 strict `1008 modules / 0 findings`，
TypeFlow compileall/Ruff/BasedPyright `0/0/0`、全量单元 `2129 passed / 383 subtests`。该批次不改变语法单元、异常/cleanup、
payload ownership、MIR/LLVM ABI 或 LLJIT/native IR；composition-root 解耦与最终全量门禁仍未完成。

2026-10-05 PRE-004 MIR collaborator wrapper repair：补齐 tuple membership/match 所需布尔与 tuple operand/equality 转口，
以及 dict-view membership 的 step block 转口；该修复保持语法单元职责边界、cleanup/ownership、MIR/LLVM ABI 和
LLJIT/native IR 不变。静态检查通过，container + exception ABI 集成 `133 passed / 4 subtests`；完整 composition-root
session/collaborator 迁移和最终全量门禁仍记录为未完成。

2026-10-05 PRE-013 relevant regression snapshot：compileall、dependency/feature/ownership gate 均通过，MIR EH、exception、
container、vref、ABI 与 LLJIT backend 回归 `1090 passed / 146 subtests`；全量 unit 收集 `4580` 项但因长期无输出而中止，
未将其误报为全绿。该证据不改变 composition-root/session 与最终长测的未完成状态。

2026-10-05 PRE-004 tuple dispatch contract repair：MIR lower 结构门禁发现 root 对 tuple collaborator 的五处私有调用，已改为
`TupleLoweringOrchestrator` 的公开职责入口并删除 root 内的 pyright suppression。compileall、Ruff、BasedPyright、strict audit
均通过，MIR lower dependency/capability `15 passed / 11 subtests`；不改变 tuple 语义、cleanup/ownership 或 ABI。全量 unit 首次
长跑的失败项已定位并修复，完整重跑仍待执行。

2026-10-05 PRE-013 unit tail compatibility repair：后半段 unit 重跑 `2660 passed / 790 subtests`。期间定位到
`cyc.hir.modules.TypeInferrer` 旧 patch seam 缺失，已恢复兼容导出；不改变 semantic-analysis factory、HIR 推导顺序或语法单元
行为。前半段与后半段证据均已记录，但统一入口全量 unit 和最终 ABI/LLJIT/native 门禁仍未宣称完成。

2026-10-05 PRE-001 grounding metadata source repair：修复生成器的单参数 grounding tuple 表达，并将私有 primitive
registration helper 的返回契约收窄为 `None`；重新生成 `cyc/grounding/primitive_types.py`。compileall、Ruff、BasedPyright
均通过，grounding smoke test 与 `24 passed / 8 subtests` 的 support-runtime 精准测试通过。该修改不改变 primitive
opcode、grounding registry、ABI 或运行时行为；余下 `cyc/` 类型债务和 PRE-013 最终门禁仍未完成。

2026-10-05 PRE-002 MIR tuple host-contract typing repair：补齐 tuple index loop 的 scope/body lowering 静态 contract，并在
动态 tuple subscript 的 callable-storage 分析前拒绝未解析结果类型。该修复仅强化语法单元之间的输入契约，保留 tuple
loop/subscript 的 CFG、cleanup、payload ownership 和 ABI 边界；compileall、Ruff、目标 BasedPyright error gate 与
`171 passed / 21 subtests` 的 MIR 精准回归通过。全仓类型债务、composition-root 完整 session 迁移和最终运行时门禁仍记录为未完成。

2026-10-05 PRE-002 HIR builder contract cleanup：为 `HirBuilder` 及 expression/statement/type builder 补齐实际 visitor
override 和实例属性类型，收窄 suite visitor 的语句列表边界，并移除一个由 visitor contract 排除的冗余运行时类型分支。
目标文件 compileall、Ruff 通过，BasedPyright error 为 0；`test_scope_overloader_integration.py` `112 passed`。该批不改变
ANTLR 解析、HIR 节点构造顺序或语义行为；builder 的 Unknown 警告、MIR composition-root/session 迁移和 PRE-013 最终门禁
仍未完成。
2026-10-06 PRE-004 reflection lowering dispatch：reflection 语法单元已增加显式 orchestrator 与窄 host contract，root
入口改为公开 dispatch；为避免改变现有 MRO 与 ABI，本轮仍保留兼容 mixin 继承。compileall、Ruff、BasedPyright error gate
通过，MIR 精准回归 `37 passed / 54 subtests`，reflection integration `96 passed`。完整移除 composition-root 直接继承仍是
未完成项，不能将本轮记为三大 root 完全解耦。
2026-10-06 PRE-001 final strict snapshot：reflection orchestrator 公开入口补齐中文 Docstring，HIR builder 诊断字符串按
规范折行；全仓 coding-standard strict `1008 modules / 0 findings`，Ruff/compileall 通过。未改变语法单元行为、MIR/LLVM ABI
或 LLJIT/native IR 边界。
2026-10-06 PRE-004 reflection inheritance removal：`MirLowerer` 已不再直接继承 `ReflectionLoweringMixin`，reflection
行为只经显式 orchestrator/root wrapper 进入；vref clean-ABI host contract 与 expression stub 参数名同步收窄。compileall、
Ruff、coding-standard strict、dependency/ownership gate 全绿，MIR/reflection 精准回归 `133 passed / 54 subtests`。其余
lowering family 的 session/collaborator 迁移仍未完成。
2026-10-06 PRE-001 residual compiler contracts：grounding/legacy shim/CLI/codegen 的剩余非 MIR 静态诊断已收口，未改变
primitive registry、legacy cleanup、CLI schema 或 LLVM/native ABI。目标 BasedPyright/Ruff/compileall 全绿，相关回归
`40 passed / 8 subtests`；MIR protected-use 库存仍单独记录为架构债务。
2026-10-06 PRE-001 tools static warning closure：修复 Unicode grapheme 工具一处隐式字符串拼接；保持生成器输出和错误
文本不变。tools 全量 BasedPyright 达到 `128 files / 0 errors / 0 warnings`，并通过 Ruff/compileall。该项不代表 `cyc/`
MIR composition-root/session 解耦或 PRE-013 最终门禁已完成。
2026-10-06 PRE-004 module-global dispatch seam：新增模块全局 lowering 的显式 dispatch 协作者，并为 match condition 暴露
reflection variant-tag 合并 contract；scope/container/reflection integration `462 passed`，compileall/Ruff/BasedPyright 全绿。
该批仍保留旧 global mixin 继承作为兼容层，不能计为 `MirLowerer` 完整 session/collaborator 解耦。
2026-10-06 PRE-004 lifetime dispatch seam：`del/new` 入口经显式 lifetime orchestrator dispatch，兼容 mixin 保留；heap
lifecycle/scope 精准回归 `46 passed`，compileall/Ruff/BasedPyright error gate 全绿。array/object construction、placement、
constructor unwind 与 zero-cost cleanup 行为未改变，完整 root 迁移仍未完成。
2026-10-06 PRE-004 variable declaration dispatch seam：变量声明经显式 orchestrator dispatch，旧 mixin 保留兼容内核；
scope/container 精准回归 `82 passed`，compileall/Ruff/BasedPyright error gate 全绿。声明存储、constructor/callable alias、
cleanup 与 ABI 边界未改变，完整 composition-root 解耦仍未完成。
2026-10-06 PRE-013 dispatch-batch regression gate：入口 seam 批次相关 scope/container/reflection `462 passed`，EH/exception/
vref/heap `675 passed / 39 subtests`；未发现 zero-cost EH、payload ownership、cleanup 或 ABI 回归。全量 unit、LLJIT/native
最终门禁及 root 完整 session migration 仍记录为未完成。
2026-10-06 control-flow dispatch seam：`if`/`match`/`while`/`break`/`continue` 已经由
`ControlFlowLoweringOrchestrator` 作为显式语法单元入口转发，旧 mixin 只保留兼容内核；605 项控制流相关回归通过，未改变
narrowing、guard、循环 cleanup 或 zero-cost EH 生命周期。该项是入口解耦进展，不等同于 `MirLowerer` 完整 session/state
迁移；cleanup、EH、callable、ownership 和 PRE-013 全量门禁仍列为未完成。
2026-10-06 assignment dispatch seam：赋值语法单元已由 `AssignmentLoweringOrchestrator` 显式转发，保留 constructor-field、
destructure、target storage、overwrite cleanup 与 callable metadata 行为；scope/container `366 passed`。该项完成入口闭包，
不等同于 `MirLowerer` assignment 相关 mixin 全部移除或 session owner 完成。
2026-10-06 MIR override warning closure：`MirLowerer` 的 `del`、`new`、变量声明入口已具备准确 override 标注，variable
host contract 的单处静态兼容诊断保留窄规则与中文原因；目标文件 BasedPyright/Ruff/compileall 全绿。MIR 全目录仍有
`1615` 条 protected-use/unused-parameter warning，属于结构性 root/session 待办，未宣称规范债务全部完成。
2026-10-06 for-loop dispatch seam：`for` 入口已由 `LoopLoweringOrchestrator` 显式转发，使用公开 `LoopLoweringHost` contract；
range、容器、iterator、sequence protocol 与 cleanup 行为保持，相关回归 `573 passed / 4 subtests`。具体 loop fragments 仍依赖
兼容 mixin，完整 session/state owner 迁移继续列为未完成。
2026-10-06 PRE-013 relevant snapshot：手写源码静态门禁与依赖/ownership 审计全绿，LLJIT/native、callable-storage、MIR EH、
exception、vref、heap 回归 `975 passed / 47 subtests`；BasedPyright `1025 files / 0 errors / 1616 warnings`。ANTLR 生成代码未
纳入人工 Ruff 债务，剩余 protected-use/unused-parameter 与完整 root/session 解耦继续列为未完成。
2026-10-06 exception dispatch seam：`try`/`raise` 已由 `ExceptionLoweringOrchestrator` 显式转发，try desugared recursion
直接落到 kernel；zero-cost EH、payload、catch/finally cleanup 与 unwind ABI 保持，相关回归 `675 passed / 39 subtests`。
catch/payload 其余 fragments 与完整 session owner 仍列为未完成。
2026-10-06 cleanup-scope dispatch seam：scope enter/leave、pending destructor、loop metadata 与 loop-exit cleanup 已由
`CleanupScopeLoweringOrchestrator` 显式转发，cleanup entries/scope/loop 状态仍由 session/context 持有；相关回归 `664 passed /
35 subtests`。析构、container/callable ownership kernel 与完整 session owner 迁移继续列为未完成。

2026-10-06 PRE-001 MIR setter/lifetime warning closure：修复 16 个属性 setter 的静态未使用参数告警，并收窄 lifetime
`del/new` dispatch 的 host contract 与未知成员诊断；目标 compileall、Ruff、BasedPyright 全部通过。手写源码快照为
`1026 files / 0 errors / 1597 warnings`，其中 `1595` 条 protected-use 仍是 MirLowerer composition-root/session 架构债务，
生成 Unicode 数据的 `2` 条 Unknown 明确排除；scope/heap-lifecycle 回归 `282 passed`。本批不改变语法单元行为、zero-cost EH、
cleanup、payload ownership 或 MIR/LLVM ABI。
2026-10-06 PRE-004 lifetime kernel dispatch tightening：lifetime orchestrator 直接调用窄 host contract 的 `del/new` kernel，
消除经 root 公开入口的反向回跳；兼容 mixin 与 array/object cleanup kernel 暂保留，未宣称完整 composition-root 迁移。目标
compileall、Ruff、BasedPyright error gate 通过，scope/heap-lifecycle `282 passed`，zero-cost cleanup、payload ownership 与 ABI
保持不变。

2026-10-06 PRE-004 variable root isolation：`MirLowerer` 已移除 `VariableLoweringMixin` 直接继承；变量声明通过显式
`VariableLoweringOrchestrator` 进入，initializer/redefinition、alias、tuple ABI、constructor-local kernel 由模块 facade 和
`FunctionLoweringHost` contract 承载。scope `239 passed`，heap/结构门禁 `74 passed / 98 subtests`，未改变 cleanup ownership、
match narrowing、constructor unwind 或 MIR/LLVM ABI；其余 lowering family 的完整 session/collaborator 迁移仍未完成。
2026-10-06 PRE-004 module-global/variable kernel dispatch tightening：global 与 variable orchestrator 均改为直接调用窄 host
contract 的 kernel，消除 root 公开入口反向回跳；兼容 mixin 仍保留，未宣称完整 session migration。compileall、Ruff、BasedPyright
error gate 与 scope/heap-lifecycle `282 passed` 通过，全量手写源码快照保持 `1026 / 0 / 1597`，行为、cleanup、ownership 与 ABI
保持不变。

2026-10-06 PRE-004 module-global root isolation：`MirLowerer` 已移除 `GlobalVariableLoweringMixin` 直接继承，改由显式
`GlobalVariableLoweringOrchestrator` 持有 global kernel，并经 `FunctionLoweringHost` contract 提供 global state、callable ABI
和 cleanup EH region。全局初始化依赖闭包、constructor cleanup、zero-cost EH、payload ownership 与 ABI 行为保持；目标静态检查
全绿，scope/heap-lifecycle `282 passed`，结构门禁 `31 passed / 98 subtests`。剩余 cleanup/EH/callable/ownership mixin 的完整
session/collaborator 迁移仍是未完成项。

### 2026-10-06 PRE-004 lifetime root isolation

生命周期语法单元的 `LifetimeLoweringMixin` 已从 `MirLowerer` 直接 MRO 移除；`LifetimeLoweringOrchestrator` 与
`LifetimeLoweringKernel` 通过显式窄 host contract 承载 `del/new` 及 array/object cleanup 转发。结构/cleanup
`21 passed / 23 subtests`、scope/heap `302 passed / 23 subtests`，compileall、Ruff、目标 BasedPyright error gate 通过；行为、
zero-cost EH、payload ownership 与 ABI 约束保持。该记录只覆盖 lifetime root seam，不关闭剩余 cleanup/EH/callable/ownership
session migration、全仓 protected-use warning 或 LLJIT/native 最终门禁。

### 2026-10-06 PRE-004 array-allocation root isolation

`MirLowerer` 不再直接继承 `LifetimeArrayAllocationMixin`；array ownership、placement、metadata、静态 size 与 element
address 由 `LifetimeArrayAllocationKernel` 显式转发。结构/cleanup 与 scope/heap `303 passed / 23 subtests`，compileall、Ruff、
BasedPyright error gate 通过；行为、zero-cost constructor cleanup、payload ownership 和 ABI 保持。该项只关闭 array-allocation
直接 MRO，不关闭 cleanup/EH/callable/ownership 的完整职责闭包与最终全量门禁。

### 2026-10-06 PRE-013 unit gate observation

unit collection 成功得到 `4582 tests` 且无收集错误；统一 unit 运行约 270 秒无进度输出后中止，因此没有把该次运行误报为
全绿。full-unit、ABI、LLJIT/native 最终验证与 MirLowerer 完整 session/collaborator 解耦仍待完成。

### 2026-10-06 PRE-004 variable callable contract repair

`MirLowerer` 移除变量 mixin 后缺失的 callable legacy-redefinition 查询已恢复为显式 kernel forwarding；compiler/lower/variable
目标静态检查全绿，callable-storage guard 精准验证通过。runtime optimization gate aggregation 仍保留独立失败证据，未改变
zero-cost EH、callable ownership 或 ABI 的完成判定。

### 2026-10-06 PRE-002 handwritten static boundary closure

`CyLexerBase` 的 lexer adapter 已通过最小 host Protocol 明确声明 token、indent、括号状态和 source-pair 能力；ANTLR 生成文件未
修改。BasedPyright/Ruff/compileall 与 scope/overloader `112 passed` 通过；生成源过滤后的手写 Python 达到 `0 errors / 0 Unknown`，
剩余静态告警不属于签名/Unknown 债务。

2026-10-06 PRE-004 collaborator ownership bundle：MIR root 的 17 个 lowering collaborator 已由显式
`MirLoweringCollaboratorContext`/`MirLoweringCollaborators` 统一装配和持有；lower/exception 结构回归 `30 passed / 34
subtests`，完整 lowerer session/state 迁移仍保留为未完成项。

2026-10-06 PRE-004 lvalue responsibility closure：地址与切片语法单元已由 `LvalueLoweringOrchestrator` 显式拥有，root 只做
兼容 wrapper；`MirLowerer` 不再直接继承 `LvalueLoweringMixin`，结构/依赖回归 `20 passed / 11 subtests`。

后续已删除 root 的 lvalue collaborator 别名，统一通过 `MirLoweringCollaborators.lvalue` dispatch，避免重复状态 owner。

2026-10-06 PRE-002 tuple-membership warning closure：tuple membership 的 2 条 protected-use 已通过窄 host contract 注释和精确
ignore 收口，未改变 tuple comparison、callable metadata 或 MIR/LLVM ABI 行为。

2026-10-06 PRE-002 lexer wrapper warning closure：`LexerError`/`ParseError` 的位置字段和 ANTLR error-listener override 已完成显式
类型声明；目标静态检查与 scope/overloader `112 passed` 通过，生成目录保持未修改。

全仓 BasedPyright 过滤生成源后的最新快照为 `0 errors / 0 Unknown / 1595 warnings`，剩余均为 root/session protected-use 架构
边界，lexer wrapper 的简单规范告警已清零。

2026-10-06 PRE-002 tuple-iterator warning closure：tuple iterator fragment 的 65 条 protected-use 已按窄 host contract
补充中文说明；目标 compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。
该批不改变语法行为、cleanup、payload ownership 或 MIR/LLVM ABI，完整 root session/collaborator 迁移继续列为未完成。

2026-10-06 PRE-002 list/sequence iterator warning closure：list 与 sequence iterator fragment 共 109 条 protected-use
已按窄 host contract 补充中文说明；目标 compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。
该批不改变 iterator lowering、cleanup、payload ownership 或 MIR/LLVM ABI，完整 root session/collaborator 迁移继续列为未完成。

2026-10-06 PRE-002 tuple-subscript warning closure：tuple subscript fragment 的 72 条 protected-use 已按窄 host contract
补充中文说明；目标 compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。该批不改变
下标 lowering、cleanup、payload ownership 或 MIR/LLVM ABI，完整 root session/collaborator 迁移继续列为未完成。

2026-10-06 PRE-002 loop warning closure：loop fragment 的 65 条 protected-use 已按窄 host contract 补充中文说明；目标
compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。该批不改变 loop lowering、cleanup、
payload ownership 或 MIR/LLVM ABI，完整 root session/collaborator 迁移继续列为未完成。

2026-10-06 PRE-002 assignment/cleanup contract closure：赋值编排与 cleanup ownership fragment 共 85 条 protected-use 已按
窄 host contract 补充中文说明；目标 compileall、Ruff、BasedPyright 全绿，lower/EH/callable 精准回归 `361 passed / 14 subtests`。
该批不改变 assignment、cleanup ownership、payload 或 MIR/LLVM ABI，完整 root session/collaborator 迁移继续列为未完成。

2026-10-06 PRE-004 cleanup state owner：cleanup entries、scope stack、active cleanup range 与 zero-cost landing flag 已迁入
`MirCleanupLoweringState`，由 `MirLoweringSession` 持有；root facade 通过显式 state property 转发，未改变 cleanup、payload ownership、
zero-cost EH 或 ABI 行为。生产文件静态检查 `0/0/0`，lower/EH 结构 `47 passed / 52 subtests`，相关 integration `471 passed / 35
subtests`。剩余 cleanup kernel 与完整 root session/collaborator 迁移继续列为待办。

2026-10-06 PRE-004 facade dispatch gate：对 `MirLowerer` root 方法增加 AST 结构检查；除 `_set_current_block` 状态边界外，root
不再直接通过 `self` 调用 feature lowering，实现均通过显式 collaborator/kernel 转口。该门禁只确认 facade dispatch 边界，不关闭
兼容 mixin MRO、cleanup/EH/callable/ownership kernel 的完整迁移。

2026-10-06 MIR unit shard verification：修正两处陈旧结构断言后，`tests/unit/test_mir_*.py` 通过 `292 passed / 247 subtests`；
assignment import 门禁现在区分 orchestrator 组合边与 fragment 互导，cleanup capability 门禁改为验证 session-owned cleanup state。

2026-10-06 PRE-004 unified session owner closure：新增结构门禁确认 `MirLowerer` 实例只保存 `_session`；module、function、analysis、
callable-storage、loop、exception、cleanup state 与 19 个 collaborators 均由 session/bundle 唯一持有。lower dependency/capability
回归 `24 passed / 11 subtests`，Ruff、compileall 与 compiler strict 通过；剩余兼容 mixin 公开职责闭包仍单独保留。

2026-10-06 TypeFlow unit shard verification：`tests/unit/test_typeflow*.py` 通过 `2388 passed / 587 subtests`，覆盖 TypeFlow、
Cy bridge、HIR adapter、fixture、lvalue/match/type-key 与 gate；完整跨层 integration 与最终 ABI/LLJIT 门禁仍单独保留。

2026-10-06 codegen structure shard verification：codegen/LLVM/vref 结构、IR factory、type identity、native provider contract 与
ABI structure 分片通过 `75 passed / 157 subtests`，仅有 1 个既有 `PytestCollectionWarning`；运行时 codegen/EH/native 组合仍未
在有限窗口内完成。

2026-10-06 PRE-004 dict-view responsibility closure：`DictViewLoweringMixin` 已从 `MirLowerer` 直接 MRO 移除，
`MirLoweringCollaborators.dict_view` 持有 `DictViewLoweringOrchestrator`；storage 初始化、source ownership、index/enumerate loop、
key/value projection、items tuple materialization 与 callable metadata 均通过显式 host/kernel contract 转发。生产文件
compileall、Ruff、BasedPyright 为 `0/0/0`，dict-view container 精准 integration `39 passed / 88 deselected`，lower dependency
structure `20 passed / 11 subtests`。该批未改变 cleanup、payload ownership、zero-cost EH 或 MIR/LLVM ABI；完整 lowerer
session/state 和剩余兼容 mixin 迁移仍未完成。

2026-10-06 PRE-013 verification status：dict-view 批次之后重新运行 MIR EH、container、sequence iterator 与 exception 集成回归，
结果为 `614 passed / 35 subtests`。统一 `tests/unit` 入口本轮运行超过有限观察窗口仍无进度输出，已中止；历史全量快照和未重新执行
的 ABI/LLJIT/provider 门禁不计为当前最终证明。

2026-10-06 PRE-002 deferred-scope audit：coding-standard 全仓 strict 通过，生成目录排除后的 `ruff check cyc typeflow tools`
通过；直接 `basedpyright cyc typeflow tools` 分析 `1083` 个文件，`1043 errors / 4635 warnings` 全部来自 5 个生成 ANTLR/Unicode
文件，手写 `cyc`、`typeflow/`、`tools/` 未产生诊断。按 manifest 排除生成物，不将其诊断误报为人工类型债务。

2026-10-06 PRE-013 ABI/LLJIT verification status：`PYTHONPATH=lljit/src python -m pytest -q lljit/tests` 通过 `242 passed`；codegen
EH、vref、native provider、callable ABI 与 LLJIT 组合回归本轮在有限观察窗口内无中间输出，已中止，统一 codegen/ABI/native 最终
门禁仍待完成。

2026-10-06 PRE-004 match-binding forwarding repair：修复 control-flow orchestrator 遗漏的 match binding 与 variant-subset
显式转发，补齐 root facade 和窄 host contract；compileall、Ruff、`cyc/mir` BasedPyright `0/0/0` 通过，match/variant
相关回归 `38 passed / 5 subtests`，原失败 case 已通过。该项仅修复职责闭包转口，不宣称完整 composition-root migration 或
PRE-013 全量 unit/ABI/LLJIT 门禁完成。

2026-10-06 PRE-013 callable-storage gate repair：更新 gate 的源码证据匹配逻辑，使其兼容已模块化 lifetime-array allocation
中的多行调用和局部注释；callable-storage 精准检查通过。该项为审计工具修复，不改变 grammar/HIR/MIR/LLVM 行为，也不关闭
full unit 或最终 ABI/LLJIT 门禁。

2026-10-06 PRE-013 primitive grounding gate repair：审计脚本对只读 primitive method index 的源码匹配改为注释剥离和
空白规范化，修复多行 `MappingProxyType` 带来的假阴性；精准检查通过。该项仅修复 gate 证据，不改变 grammar、HIR、MIR
或 LLVM 实现。

2026-10-06 PRE-004 match-pattern contract closure：为 class、tuple、vref、literal 及嵌套 pattern 补齐显式职责转发，
避免 root facade 直接依赖 mixin self lookup；scope semantics `239 passed`，目标静态检查 `0/0`。该项不改变 grammar/HIR
结构，仅修复 MIR composition-root 的 pattern contract 完整性。
### 2026-10-06 PRE-013 全量行为回归

`tests/unit` 通过 `4590 passed / 2151 subtests`，`tests/integration` 通过 `1738 passed / 213 subtests`；unit 仅有既有
`PytestCollectionWarning`，未发现 grammar/HIR/MIR/LLVM 行为回归。最终 callable storage、zero-cost EH、payload ownership、
LLVM verifier、LLJIT/native provider 组合门禁仍待单独执行。

2026-10-06 PRE-013 最终边界门禁：callable/payload/zero-cost EH/cleanup/copy-destroy-assignment-return 组合通过
`1378 passed / 73 subtests`；codegen/LLVM verifier/LLJIT/native provider integration 通过 `145 passed / 174 subtests`，
lljit 子模块通过 `242 passed`。因此语法实现的行为、所有权和 native 边界证据已闭合；剩余记录项是 composition-root 的兼容
mixin 迁移，不影响已验证的 grammar/HIR/MIR/LLVM 行为。

2026-10-06 PRE-004 TypeInferrer type-check responsibility closure：类型解析、assignability、runtime shape、callable ABI 与
generic class resolution 已由 `TypeCheckAnalyzer`/`TypeCheckHost` 组成独立职责闭包，root 不再直接继承 `TypeCheckSupportMixin`。
结构回归 `65 passed / 103 subtests`，ref/scope integration `513 passed`，目标静态检查 `0/0/0`；该批保持 HIR 类型推断行为与
后续 MIR/LLVM 边界不变。

2026-10-06 PRE-004 TypeInferrer builtin-call responsibility closure：builtin name/attribute、iterator/container method、primitive
method 与 alloc/dealloc 推断已由 `BuiltinCallAnalyzer`/`BuiltinCallHost` 组成独立职责闭包，root 不再直接继承
`BuiltinCallInferenceMixin`。结构与语义回归合计 `578 passed / 103 subtests`，目标静态检查 `0/0/0`；保持 builtin HIR 类型、cref
ownership 与后续 MIR lowering metadata 不变。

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

2026-10-06 PRE-004 TypeInferrer call-inference responsibility closure：调用名称/模块解析、参数补全与 coercion、runtime keyword unpack、
generic duck/union/varargs/kwargs/class-constraint specialization 及函数实例状态已迁入 `CallInferenceAnalyzer`/`CallInferenceHost`；
`TypeInferrer` 不再直接继承 `CallInferenceMixin`，仅保留显式 typed adapter。compileall、Ruff、BasedPyright `0/0/0`，feature ownership
audit `0 findings`，调用/函数/泛型/作用域/class-assign 精准回归 `278 passed`；调用顺序、generic specialization、payload ownership、
HIR ABI 与后续 MIR/LLVM 边界不变。完整三大 composition-root session/collaborator 迁移仍未完成。

2026-10-07 PRE-004 TypeInferrer expression-form responsibility closure：新增 `expression_form_orchestration.py` 与显式
`ExpressionFormHost`，将 ref/cref/vref、attribute、subscript、array/tuple/variant 与 collection expression 推断从 root MRO 中隔离；
compileall、Ruff、BasedPyright `0/0/0`，feature ownership audit `0 findings`，ref-model/vref/class-assign 精准回归 `448 passed`，vref
全量回归 `207 passed / 4 subtests`。该批次保持 cref/vref、closed interface、variant boxing、payload ownership、HIR ABI 与 MIR/LLVM
边界不变；剩余记录项仍是完整 composition-root session/collaborator 迁移和最终门禁。

2026-10-07 PRE-004 TypeInferrer expression-inference responsibility closure：新增 `expression_inference_orchestration.py` 与显式
`ExpressionInferenceHost`，将 name/literal、operator、reflection、slice 与 expression dispatch 从 root MRO 中隔离；compileall、Ruff、BasedPyright
`0/0/0`，feature ownership audit `0 findings`，ref-model 回归 `274 passed`，vref 回归 `207 passed / 4 subtests`。该批次保持 expression
dispatch、operator semantics、definite-assignment、payload ownership、HIR ABI 与 MIR/LLVM 边界不变；剩余记录项仍是完整 composition-root
session/collaborator 迁移和最终门禁。

2026-10-07 PRE-004 TypeInferrer statement-inference responsibility closure：新增 `statement_inference_orchestration.py` 与显式
`StatementInferenceHost`，将 statement dispatch、return、assignment、delete 与 storage/cleanup 语义从 root MRO 中隔离；compileall、Ruff、
BasedPyright `0/0/0`，feature ownership audit `0 findings`，ref-model 回归 `274 passed`，vref 回归 `207 passed / 4 subtests`。该批次保持
return/assignment 顺序、storage ownership、cleanup、HIR ABI 与 MIR/LLVM 边界不变；剩余记录项仍是完整 composition-root session/collaborator
迁移和最终门禁。

2026-10-07 PRE-004 TypeInferrer flow-inference responsibility closure：新增 `flow_inference_orchestration.py` 与显式
`FlowInferenceHost`，branch/loop/try/reachability 与 flow-state 变换不再依赖 composition root 的直接 mixin MRO；
statement、match 与 function 协作者仅通过命名 typed adapter 访问。compileall、Ruff、BasedPyright `0/0/0`，
feature ownership audit `0 findings`，结构门禁 `12 passed / 16 subtests`，ref-model/vref 回归 `481 passed / 4 subtests`。
该批次不改变 definite assignment、narrowing、exception branch、cleanup、payload ownership、HIR ABI 或 MIR/LLVM 边界。

2026-10-07 PRE-001 HIR inference adapter Docstring 规范收口：expression-form、expression-inference、statement-inference
的 Host Protocol 与 `TypeInferrer` 命名 adapter 已补齐中文公共 Docstring；compiler coding-standard strict 由
`628 modules / 197 findings` 恢复为 `628 modules / 0 findings`，全仓 strict 为 `1023 modules / 0 findings`；目标
compileall、Ruff、BasedPyright `0/0/0`，
结构回归 `15 passed / 16 subtests`。本批仅增加文档，不改变语法、HIR 行为、metadata 或 MIR/LLVM ABI。

2026-10-07 PRE-004 TypeInferrer call-expression responsibility closure：新增 `call_expression_orchestration.py` 与显式
`CallExpressionHost`，将调用分派、参数展开、method/interface、constructor、generic class 与 destructor-boundary 从 composition root
的直接 `CallExpressionInferenceMixin` MRO 中隔离；root 仅保留 typed compatibility adapters。二元运算结果表已归位
`ExpressionInferenceAnalyzer`，Protocol 仍需要的泛型 class 默认参数补全与实例化通过窄转口访问。compileall、Ruff、BasedPyright
`0/0/0`，feature ownership audit `0 findings`，结构门禁 `12 passed / 42 subtests`，调用/泛型/作用域/class-assign/ref-model/vref
精准回归 `871 passed / 41 subtests`；compiler coding-standard strict 为 `629 modules / 0 findings`，全仓 strict 为
`1024 modules / 0 findings`。该批不改变调用解析、closed-interface/vref ABI、payload ownership、destructor exception boundary、
HIR/MIR/LLVM ABI 或 LLJIT/native 边界。

### 2026-10-07 PRE-008 TypeFlow adapter/bridge 职责收口

Cy HIR 到 TypeFlow 的 adapter 已从 10 个机械编号路径迁为 module、declaration、protocol、三类 effect、statement、
expression、call-resolution 与 call-argument 职责模块；Cy bridge 已迁为 return-analysis、type-mapping 与 return-gate
职责模块。`CyHIRAdapter`、`typeflow.cy_bridge` 公共入口及节点映射行为不变，结构测试禁止编号路径和 facade 反向导入回流。
TypeFlow engine 方法图的跨 owner `self` 调用由 5 条降至 0，递归 SCC 保持 0。compileall、Ruff、BasedPyright
为 `0/0/0`，adapter/bridge 精准回归 `210 passed`，完整 TypeFlow 分片 `2,391 passed / 587 subtests`，全仓
coding-standard strict 为 `1,025 modules / 0 findings`。本批不改变语法、HIR/MIR/LLVM、zero-cost EH、payload ownership
或 LLJIT/native ABI。

2026-10-07 PRE-004 TypeInferrer protocol-inference responsibility closure：新增 `protocol_orchestration.py` 与显式
`ProtocolInferenceHost`，将 protocol 声明、associated type、class interface、runtime surface/default 与 sequence/iterator protocol
从 composition root 的直接 `ProtocolInferenceMixin` MRO 中隔离；root 仅保留 typed compatibility adapters。compileall、Ruff、
BasedPyright `0/0/0`，feature ownership audit `0 findings`，结构门禁 `11 passed / 27 subtests`，调用/泛型/作用域/class-assign/
ref-model/vref 精准回归 `871 passed / 41 subtests`；compiler coding-standard strict 为 `630 modules / 0 findings`，全仓 strict 为
`1025 modules / 0 findings`。该批不改变 protocol resolution、class-interface/vref ABI、associated-type specialization、payload ownership、
HIR/MIR/LLVM ABI 或 LLJIT/native 边界。

### 2026-10-07 人工 Review 前最终审计结论

本轮语法单元职责闭包与 Python 规范重构的正式清单已完成 `335 / 335`。过滤生成文件后的手写源码 compileall、Ruff、
BasedPyright 与 coding-standard strict 全绿，compiler dependency、feature dependency、feature ownership 均为 0 findings。
完整 unit 通过 `4,607 passed / 2,151 subtests`，完整 integration 通过 `1,738 passed / 213 subtests`；ABI/native 边界组合
通过 `1,165 passed / 92 subtests`，`lljit/tests` 通过 `242 passed`。因此当前 grammar→HIR→semantic→MIR→LLVM→LLJIT
链路未发现行为回归，zero-cost EH、payload ownership、cleanup、callable/container/vref ABI 与 native IR 边界证据闭合。
生成 ANTLR/registry/Unicode 产物及 `lljit/` 子模块均未直接修改。
