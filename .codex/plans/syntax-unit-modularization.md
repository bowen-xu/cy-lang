# Cy 语法单元模块化重构计划

最近更新：2026-10-03

## 1. 目标

在不改变 Cy 语言行为、公共 API、ABI、CLI 和产物格式的前提下，把当前以大型 mixin 宿主和
编号机械分片组织的编译器，重构为按语法单元组合的模块。每个语法单元不得导入其他语法单元的
具体实现；跨单元协作只通过 feature-neutral 的阶段模型、typed protocol、resolved metadata、
ownership/ABI 契约或显式 composition root 完成。

所有新增和触及的 Python 代码必须遵守 `.codex/python-coding-standard.md`。目标完成前，编译器
手写 Python 生产模块还需通过全量规范审计，而不是只保证新文件合规。

## 2. 行为与架构不变量

- 编译主线保持 `CST → HIR → semantic HIR → MIR → LLVM IR → LLJIT/build`。
- 名称绑定、类型推导、overload、generic、protocol 和 dispatch 决议归 HIR 所有；MIR/codegen
  只消费 resolved metadata，不重新搜索或猜测语义。
- zero-cost EH、callable clean ABI、引用模型、interface/vref manifest 和 native symbol spelling
  保持兼容。
- 容器、class value、引用、variant 和 callable 的 copy、destroy、assignment、return、正常退出和
  异常 cleanup 必须成组闭合。
- LLJIT native IR/provider 边界保持窄小；不修改 `lljit/` 子模块，不引入 MCJIT、llvmlite fallback、
  外部编译器 fallback 或完整 Python IRBuilder。
- ANTLR 生成目录、生成 registry、Unicode 数据和 `support/support.ll` 不直接修改。
- 当前工作区的既有修改属于用户，不进入 Goal 提交。

## 3. 语法单元

纵向语法单元统一为：

1. module/import/top-level declaration
2. type expression
3. variable/constant/assignment/return
4. expression/operator/attribute/subscript/literal
5. function/parameter/call/overload
6. generic/specialization
7. class/protocol/interface/vref
8. reference/ownership/lifetime
9. container（list/dict/set/tuple/array/slice）
10. control flow/iteration
11. match/pattern
12. exception
13. lambda/closure/callable
14. reflection/type object

容器可以在同一 feature package 下拥有独立的 list、dict、set、tuple、array 子实现，但不能直接调用
彼此的私有实现。嵌套值的复制、销毁、哈希和相等比较由共享 lifecycle/type-layout 契约处理。

## 4. 允许的依赖方向

```text
grammar/CST
    ↓
HIR nodes + typed semantic metadata + diagnostics
    ↓
HIR feature handlers
    ↓
HIR composition root
    ↓
MIR model + lowering session/core ports
    ↓
MIR feature lowerers
    ↓
MIR composition root
    ↓
codegen context + provider + type/layout/lifecycle ports
    ↓
feature emitters
    ↓
codegen composition root
```

强制规则：

- feature implementation 不得导入另一个 feature implementation。
- 私有 fragment 不得反向导入自己的 facade/聚合模块。
- HIR 不得导入 MIR 或 codegen；MIR 不得导入 codegen。
- facade 和 `__init__.py` 只显式导出公开 API，内部实现不从 facade 反向取私有符号。
- shared/core 只能包含 feature-neutral 的节点、类型、诊断、构建端口、所有权和 ABI 契约，不承载
  feature-specific dispatch。
- HIR 节点在进入 MIR 后只读；MIR 不得创建伪 HIR 表达式或临时改写 HIR resolved 字段。

## 5. 审计基线

### 5.1 HIR

- 122 个手写 Python 文件。
- 8 个循环依赖强连通组件；call、protocol、generic、statement/body/flow name resolution、type check、
  flow inference 均采用 facade ↔ 编号 fragment 反向导入。
- 45 个可导入模块缺少 `__all__`，230 个函数/方法缺少返回类型，245 个参数缺少类型。
- 818 处动态属性访问。
- 6 个 HIR semantic 模块反向导入 `cyc.mir.exception_abi`。
- `HirFunction` specialization、protocol、closure 和 return metadata 大量使用未声明动态字段。

### 5.2 MIR

- 196 个 Python 文件、46,777 行；112 个编号机械分片。
- `MirLowerer` 由 33 个 mixin 组成，feature 通过一个开放式 `self` 共享状态和私有方法。
- 126 处编号 fragment 反向导入聚合模块；204 处 `getattr(self, ...)`。
- match、iteration、call 和 protocol 路径仍会重新决议甚至合成/改写 HIR。
- callable/container/ref metadata 在 `MirVar` 中形成扁平字段笛卡尔积。

### 5.3 codegen/runtime

- 11 个循环依赖强连通组件：calls、native provider、container cleanup/list/runtime、vref table/wrapper、
  variant、type、memory 和 IR factory。
- 多数 feature emitter 通过 `LLVMCodeGen.self` 调用其他 feature 的私有方法。
- list 模块实际拥有通用 value-retain dispatcher；EH、closure、variant 直接调用多种容器/class/callable
  的私有 lifecycle 实现。
- 911 个函数/方法中 773 个缺少至少一个参数或返回类型标注。
- backend 仍重新解析 class hash/equality overload 与 vref witness metadata。

这些数字是完成审计的下界；自动门禁落地后以机器报告为权威。

## 6. 实施阶段

### 2026-10-01 当前机器快照

- `tools/audit_compiler_dependencies.py`：561 个编译器模块、2,111 条边、0 个 SCC、0 条阶段反向依赖。
- `tools/audit_compiler_feature_ownership.py`：feature ownership manifest 通过，无 residual finding。
- `tools/audit_python_coding_standard.py --scope all --strict`：925 个手写模块、0 条规范 finding；目录级
  BasedPyright 的 error-level gate 为 `typeflow/ 0 errors`、`tools/ 0 errors`。默认 warning-level 仍包含大量跨职责私有访问提示，不能等同于完整
  session/collaborator 解耦完成。
- HIR module-load context、MirLowerer declaration session 和 zero-cost catch-body closure 已形成独立提交并通过窄回归；
  TypeInferrer、MirLowerer、LLVMCodeGen 的完整 session/collaborator 迁移仍未完成。
- 上述快照取代本文件 2026-08-11 的历史下界，不改变其审计方法、架构不变量和未完成项记录。

### 2026-10-02 最终验证快照

- Python coding-standard strict：`947` 个手写模块、`0` findings；Ruff、compileall、dependency 与 feature ownership audit 全绿。
- 全量 unit：`4557 passed / 2131 subtests`；全量 integration：`1738 passed / 213 subtests`。
- LLJIT 子模块：`242 passed`；ABI/provider/native/LLJIT 窄门禁：`433 passed / 40 subtests`。
- static-true `while` 无 `break` 的 MIR 不可达 merge 修复已提交为 `43a947cf`；cleanup、zero-cost EH、payload ownership 与 ABI 回归保持通过。
- 三个 composition root 的完整 session/collaborator owner 迁移、特殊长函数/大模块实际拆分和全仓 BasedPyright 0 errors/0 warnings 仍未完成；本快照不把行为门禁绿误写为架构完成。

### 2026-10-03 当前机器快照

- `tools/audit_python_coding_standard.py --scope all --strict`：`968` 个手写模块、`0 findings`；本轮 HIR declaration
  dispatch 与 TypeFlow summary binding split 已纳入统计。
- `tools/audit_compiler_dependencies.py`：`599 modules / 2,264 edges / 0 SCC / 0 forbidden stage edges`；
  `audit_compiler_feature_ownership.py`：`0 findings`。
- TypeFlow 全量单测：`2148 passed / 383 subtests`；HIR declaration structure/semantic bridge：`173 passed / 8 subtests`。
- 旧的 2026-08/09 基线仅保留为历史审计下界；当前阶段仍为“门禁与职责闭包已大幅收口，composition-root 完整迁移、特殊长函数/大模块、
  BasedPyright warning 收口和 PRE-013 最终长门禁进行中”。

### M0：依赖与规范门禁

- 建立基于 Python AST 的 import graph、SCC 和阶段反向依赖审计。
- 建立语法 feature policy；迁移期 residual 必须精确登记，新增 residual 一律失败。
- 审计未声明属性写入、`setattr`、`__dict__` 和字段 `getattr(default)`。
- 审计可导入生产模块的 `__all__`、函数签名和公共 Docstring。

完成证据：门禁可重复运行、baseline 精确、任何新增违规都有失败单测。

### M1：拆除循环 facade/fragment

- HIR 依次处理 call、generic、protocol、flow、name-resolution、type-check SCC。
- codegen 先处理 native provider/IR factory，再处理 calls、type、memory 和 feature emitter SCC。
- fragment 直接从权威节点/模型/协议模块导入，不从 facade 取得私有符号。
- 用职责名称替换纯编号文件；facade 只组合和导出。

完成证据：HIR 和 codegen import SCC 清零，导入顺序不影响模块初始化。

### M2：显式状态与 metadata

- 建立 `HirFunctionSpecializationMetadata`、closure/protocol/return metadata，删除字符串 marker。
- 合并 inference 与 post-inference 的 specialization 规则为 typed service。
- 建立 `MirLoweringOptions`、`MirLoweringSession`、scope/module/cleanup/exception state。
- 建立递归 `MirValueMetadata`/ownership 模型，删除 container × callable 扁平字段。
- 建立 `CodegenContext`，provider、module、builder、cache 和 current-function state 全部显式声明。

完成证据：相关节点/上下文不存在未声明字段写入；禁止字段探测的审计通过。

### M3：共享 feature-neutral 服务

- 上移 exception record 的 HIR 语义模型，清除 HIR → MIR 反向依赖。
- 建立 type/storage layout、value lifecycle、runtime symbol registry。
- copy/retain/destroy/move/hash/equal 由 resolved descriptor 分派，不从一个 feature 调另一个 feature 的
  私有方法。
- provider 能力成为完整 typed protocol，删除 capability `getattr` fallback。

完成证据：阶段依赖门禁无 residual，lifecycle/ABI 专项测试和 residual gate 通过。

### M4：HIR 语法单元迁移

- Builder 改为 context + feature handler 组合；模块加载不再读取 builder 私有状态。
- NameResolver/TypeInferrer 改为 orchestration + feature service；逐步替换多重 mixin。
- generic、protocol、call、match、exception、closure 等只写入自身 typed resolved metadata。
- 每个单元具备 CST→HIR shape、语义正例和诊断负例测试。

完成证据：HIR feature 无相互具体实现导入；公共入口与诊断兼容。

### M5：MIR 语法单元迁移

- `MirLowerer` 收敛为 composition root/node dispatcher。
- call、iteration、match、protocol、ownership、exception 只消费 HIR resolved plan。
- feature lowerer 只接收窄的 session/core port，不探测整个 lowerer。
- 删除临时 HIR 构造、HIR 修改和名称/decorator/overload fallback。

完成证据：MIR 不重新决议 HIR 语义；feature 包之间无具体实现导入。

### M6：codegen/runtime 语法单元迁移

- emitter 接收显式 `CodegenContext` 和 MIR/ABI descriptor。
- string/call、container、variant、class、vref、exception、callable emitter 独立。
- EH、closure、variant 通过 ValueLifecycle 处理任意 owned value。
- codegen 不导入 HIR semantic analysis，也不读取动态 HIR marker。
- support linker、runtime symbol、JIT execution、artifact build 职责分离。

完成证据：feature emitter 无私有跨 feature 调用；LLJIT/native/backend gate 全部通过。

### M7：全量规范与完成审计

- 所有手写 Python 生产模块具备显式 `__all__`。
- 所有函数/方法签名准确，无无理由 `Any`、宽泛异常或动态字段。
- 公共 API 使用中文 Google Style `"""` Docstring；普通和 step-level 注释只使用 `#`。
- Ruff、Pyright、compileall、unit、integration、compiler/runtime/exception/LLJIT gate 全部通过。
- import graph 无 feature SCC、阶段反向依赖或未登记 residual。

## 7. 验证策略

每个切片先运行最窄测试，再按影响扩大：

```bash
conda run --no-capture-output -n cylang python -m compileall -q cyc typeflow tools
conda run --no-capture-output -n cylang python -m unittest <相关 unit 模块> -q
conda run --no-capture-output -n cylang python -m unittest <相关 integration 模块> -q
```

共享 HIR/MIR/codegen 边界修改完成后运行：

```bash
conda run --no-capture-output -n cylang python -m unittest discover -s tests/unit -q
conda run --no-capture-output -n cylang python -m unittest discover -s tests/integration -q
conda run --no-capture-output -n cylang python tools/audit_exception_abi_residuals.py --enforce-source-budget
conda run --no-capture-output -n cylang python tools/audit_cy_lljit_backend.py
```

若环境缺少 Ruff、Pyright 或 pytest，不以跳过代替完成；需补齐可复现的项目工具入口，或明确取得用户
授权安装后再执行最终完成审计。

## 8. 提交与并行规则

- 公共模型和门禁先串行提交，再分配互不重叠的 feature 切片。
- sub-agent 不同时修改同一 facade、核心节点或 composition root。
- 每个切片只提交自身文件和测试，不带入工作区既有修改。
- 每个逻辑提交均保持可编译、可测试、可独立 review。
- 任何 ABI、语言行为或诊断变化必须停止按“重构”处理，回到设计决策并单独授权。

## 9. 完成条件

只有同时满足以下条件，Goal 才能完成：

1. 14 个语法单元在 HIR、MIR、codegen 中均有明确所有权和公开契约。
2. feature implementation 之间没有具体实现导入或私有方法调用。
3. HIR → MIR/codegen、MIR → codegen 的反向依赖为零。
4. HIR 决议语义，MIR/codegen 不重新猜测或修改 HIR。
5. 动态语义字段、开放式 mixin 状态和未声明 ownership 字段被显式模型取代。
6. 全部手写 Python 生产代码通过项目 Python 规范、Ruff 与 Pyright 审计。
7. 完整 unit/integration、ABI、lifecycle、exception、optimization 和 LLJIT gate 通过。
8. 当前工作区用户修改保持独立，Goal 提交列表可逐项 review。

## 10. 执行记录

### 2026-08-11：M0 与首批纵向切片

| 提交 | 切片 | 稳定边界 |
| --- | --- | --- |
| `5521b2f6` | native IR provider | provider fragment 单向依赖显式 core contract |
| `f706e892` | exception | HIR exception model 与 MIR lowering 解耦 |
| `3336553e` | dependency gate | 精确冻结阶段反向边与 residual SCC |
| `567dcac1` | IR factory | factory capability 与 provider 实现解耦 |
| `5811b2ef` | function specialization | specialization 字符串 marker 改为强类型 metadata |
| `8fd393a5` | match/pattern MIR | pattern lowering facade 与四个职责 fragment 解环 |
| `877f45a3` | LLVM type/layout | type emitter 通过强类型 capability 协作 |
| `7f6eff97` | generic call HIR | generic inference 七个职责单元解环，动态 HIR 字段显式化 |
| `bc4c299a` | assignment MIR | assignment lowering 解环，class assignment/cleanup state 显式化 |
| `6e68337a` | Python standard gate | 精确冻结手写编译器 Python 历史债务 |

当前机器基线：424 个审计模块、1,173 条 import 边、阶段反向依赖为 0，
residual SCC 为 25 个。Python 规范门禁记录 8,163 条历史问题；该基线只允许删除，
不允许新增或扩大。全部问题归零仍是 M7 完成条件，不会把“未增加历史债务”视为
“已符合规范”。

### 2026-10-01：后续结构批次

| 提交 | 切片 | 稳定边界 |
| --- | --- | --- |
| `81af7009` | TypeInferrer module session | 模块声明与 alias/protocol/grounding 输入由显式 session 拥有 |
| `2fe2457a` | MIR zero-cost catch body | catch binding/body/cleanup 从 try 总控隔离，保持 payload ownership 与 EH 顺序 |
| `7ff40366` | MirLowerer declaration session | class/protocol 与 field/method ABI 索引由模块 session 拥有 |
| `ad5688f9` | HIR module-load context | 递归 import 的 cache/path/bootstrap/profiler 参数由显式 context 传递 |

这些批次均未修改生成代码或 `lljit/`；PRE-013 全量 compiler、ABI、LLJIT/native 验证仍待完成。

### 2026-10-02：HIR module orchestration collaborator

- `module_inference.py` 新增 `ModuleInferenceOrchestrator`，以 `ModuleInferenceHost` 为唯一协作入口，拥有模块绑定、声明推断、协议运行时缓存和
  单态化追加的阶段顺序；`TypeInferrer` 不再直接导入并调用四个阶段函数。
- 该批次是 M4 的增量证据：feature handler 仍通过既有 mixin host 提供具体语义，尚未宣称完整 TypeInferrer semantic service 迁移；
  HIR 结构/语义/类型回归 `288 passed / 42 subtests`，提交 `9e7d43a6`。

### 2026-10-02：MIR module lowering collaborator

- `function_module_orchestration.py` 新增 `MirModuleLoweringOrchestrator`，通过 `FunctionLoweringHost` 连接已有 module feature handlers，
  将 preparation → declarations → function-value completion → lifecycle/ABI finalization 的顺序从 mixin 方法体移出。
- 该批次是 M5 的增量证据：lowering feature 实现仍由既有 mixin 提供，尚未宣称 `MirLowerer` 全部 collaborator 化；MIR dependency/EH/scope +
  scope integration `391 passed / 11 subtests`，提交 `0d4547a8`。

### 2026-10-02：codegen module orchestration collaborator

- `module_orchestration.py` 新增 `CodegenModuleOrchestrator`，通过窄 `CodegenModuleHost` 与 `FunctionCodegenHost` 组合声明阶段、函数体阶段和
  ABI manifest 阶段；`LLVMCodeGen` 继续拥有 backend module 与 provider，只负责装配协作者。
- 该批次是 M6 的增量证据：feature emitter 仍保留既有 host/mixin 实现，尚未宣称完整 codegen collaborator 迁移；codegen/type/EH/vref/ABI
  回归 `258 passed / 82 subtests`，提交 `c988c05a`。

### 2026-10-02：三批 module orchestration 后的 gate 复核

- unit 全量 `4,560 passed / 2,130 subtests`；静态门禁 coding-standard `950/0`、dependency `586/2,222/0`、feature ownership `0 findings`。
- integration 在当前调用环境为 `1,685 passed / 173 subtests / 93 failed`，失败主要来自系统 Python 3.12 子进程与项目 Python 3.14 目标不一致（`typing.TypeIs`），
  另有既有 LLJIT status 基线；需在正确 `cylang` 子进程环境重跑，才可完成 M7/PRE-013 验收。

### 2026-10-02：正确 Python 3.14 环境的最终行为门禁

- 全量 integration 在正确 PATH 下 `1,738 passed / 213 subtests`；LLJIT 子模块 `242 passed`，ABI/native/provider/exception/vref/callable 窄回归 `784 passed / 42 subtests`，exception ABI residual 为 0。
- 这些证据确认三个 module orchestration 批次没有破坏行为、ABI、zero-cost EH、payload ownership、cleanup 或 LLJIT/native 边界；M7 仍因完整 feature collaborator 迁移、特殊长模块/长函数和全仓 warning 清理未完成而保持开放。

### 2026-10-02：MIR statement/finally collaborator

- `lower_statement_finally.py` 将语句分派、finally transfer 和 scope 隔离迁入 `StatementFinallyLoweringOrchestrator`；旧 mixin 只作为兼容 façade，继续提供原始私有入口和 MRO 形状。
- 这是 M5 的 feature-unit 增量证据：`LoweringHost` 成为唯一静态协作边界；MIR dependency/EH/exception integration `441 passed / 48 subtests`，提交 `61127f11`，其余 feature collaborator 仍待迁移。

### 2026-10-02：MIR return dispatch collaborator

- `lower_return_dispatch.py` 将 return cleanup、值物化、copy/move 选择和 callable-storage ABI metadata 投影迁入 `ReturnDispatchLoweringOrchestrator`；旧 mixin 只作为兼容 façade。
- 这是 M5 的 feature-unit 增量证据：return implementation 只通过 `LoweringHost` 消费 lowerer 能力；return/callable-storage/MIR EH/exception integration `636 passed / 49 subtests`，提交 `317de73b`，其余 feature collaborator 仍待迁移。

### 2026-10-02：MIR return ownership collaborators

- `lower_container_returns.py` 与 `lower_aggregate_returns.py` 将 callable/list/dict/set/tuple/variant copy-or-move、递归 callable metadata 和 return-exit cleanup 迁入显式 orchestrator；旧 mixin 只作为兼容 façade。
- 这是 M5 的 return ownership 增量证据：两个实现均只通过 `LoweringHost` 消费 lowerer 能力；return/callable-storage/MIR EH/exception integration `636 passed / 49 subtests`，提交 `1ead98e9`，其余 feature collaborator 仍待迁移。

### 2026-10-02：MIR function-parameter collaborator

- `function_params.py` 将 method self/user parameter 登记、参数槽物化、class cleanup 槽和参数类型解析迁入 `FunctionParamLoweringOrchestrator`；旧 mixin 只作为兼容 façade。
- 这是 M5 的 function ABI 增量证据：实现通过窄 `FunctionLoweringHost` 协作；结构与 MIR EH 参数回归 `150 passed / 75 subtests`，提交 `22598fe0`，其余 function feature collaborator 仍待迁移。

### 2026-10-02：MIR module-global ABI collaborator

- `function_module_global_abi.py` 将模块全局 initializer/class lifecycle zero-cost 查询和 call target 收集迁入 `FunctionModuleGlobalAbiOrchestrator`；旧 mixin 只作为兼容 façade。
- 这是 M5 的 function lifecycle 增量证据：通过窄 `FunctionLoweringHost` 消费 lowerer 能力；function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `80e380cf`，其余 function feature collaborator 仍待迁移。

### 2026-10-02：MIR zero-cost cache collaborator

- `function_zero_cost_cache.py` 将 uncached zero-cost eligibility 的类型、生命周期、payload effect 与函数体证明汇总迁入 `FunctionZeroCostCacheOrchestrator`；旧 mixin 只作为兼容 façade。
- 这是 M5 的 function zero-cost 增量证据：通过窄 `FunctionLoweringHost` 消费 lowerer 能力；function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `71261a21`，其余 function feature collaborator 仍待迁移。

### 2026-10-02：MIR zero-cost statement collaborator

- `function_zero_cost_statements.py` 将 match binding、for-loop target 与 linear statement 的 clean callable context 传播及 expression fast-path proof 迁入 `FunctionZeroCostStatementOrchestrator`；旧 mixin 只作为兼容 façade。
- 这是 M5 的 function zero-cost 增量证据：通过窄 `FunctionLoweringHost` 消费 lowerer 能力；function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `f3fd2074`，其余 function feature collaborator 仍待迁移。

### 2026-10-02：MIR function lifecycle collaborator

- `function_module_lifecycle.py` 将 nested function lowering、capture parameter augmentation 与 open-block default return 迁入 `FunctionModuleLifecycleOrchestrator`；旧 mixin 只作为兼容 façade，module init/fini 状态机暂留原 owner。
- 这是 M5 的 function lifecycle 增量证据：通过窄 `FunctionLoweringHost` 消费 lowerer 能力；function dependency/MIR EH/exception integration `432 passed / 110 subtests`，提交 `44fb859e`，其余 lifecycle feature collaborator 仍待迁移。

### 2026-10-02：LLVM instruction dispatch collaborator

- `llvm_instruction_dispatch.py` 将 MIR opcode 分派迁入 `LLVMInstructionDispatchOrchestrator`，通过窄 `LLVMInstructionDispatchHost` 连接 memory、numeric、container、EH、call、vref 与 variant feature host；旧 mixin 只作为兼容 façade。
- 这是 M6 的 codegen feature-unit 增量证据：compileall/Ruff/feature ownership 全绿，完整迁移回归 `960 passed / 143 subtests`，静态修正后的窄结构回归 `29 passed / 27 subtests`，提交 `e71f35a5`；BasedPyright 保持 `0 errors`，仅 8 条 protected-access warnings。
- 未改变 opcode 顺序、BITCAST 类型校验、throw/invoke、cleanup、native/provider 边界或 MIR/LLVM ABI；其余 codegen feature collaborator、长模块/长函数与 PRE-013 最终门禁仍待完成。

### 2026-10-02：codegen string builtin family

- 将 call family 的 string literal、byte/slice、codepoint 和 grapheme length emitter 迁入 `CallCodegenStringBuiltinsMixin`；CALL/callable dispatch 留在 `CallCodegenDispatchAndStringBuiltinsMixin`，`CallCodegenMixin` 仅负责明确的 feature 顺序组合。
- 这是 M6 的职责拆分证据：codegen/EH/type/function 回归 `868 passed / 89 subtests`，exception/string integration `282 passed / 35 subtests`，compileall/Ruff/feature ownership 全绿，提交 `96ecdbcb`；BasedPyright `0 errors`，保留 32 条 call-result warnings。
- 未改变 borrowed string view、UTF-8/trap、Unicode grapheme、CALL dispatch、zero-cost EH、native/provider 边界或 MIR/LLVM ABI；其余 codegen family、长模块/长函数与 PRE-013 最终门禁仍待完成。

### 2026-10-02：codegen UTF-8 operation family

- 将 Unicode call family 的 UTF-8 codepoint 解码、byte load/range、continuation 与 lead-byte special-range 校验迁入 `CallCodegenUtf8OperationsMixin`；grapheme range/category/boundary 规则保留在 `CallCodegenUnicodeOperationsMixin`，calls facade 仅负责显式顺序组合。
- 这是 M6 的职责闭包证据：compiler coding-standard `588 modules / 0 findings`，Ruff/compileall/feature ownership 全绿，exception/string 与 codegen EH/type 结构回归 `287 passed / 35 subtests`，提交 `30d782f7`。
- 未改变 UTF-8 invalid/truncated trap、borrowed string view、Unicode grapheme、zero-cost EH、native/provider 边界或 MIR/LLVM ABI；其余 codegen family、长模块/长函数与 PRE-013 最终门禁仍待完成。

### 2026-10-02：codegen closure capture release family

- 将 callable lifecycle 中的 closure release callback 生成、capture 类型资源判定和 slot cleanup 迁入 `CallCodegenClosureCaptureReleaseMixin`；callable copy/free/indirect call 保留在原 mixin，calls facade 只负责显式 MRO 顺序。
- 这是 M6 的 ownership/cleanup 职责证据：compileall/Ruff/feature ownership 全绿，callable codegen/EH/integration 精准回归 `304 passed / 5 subtests`，提交 `0796fe38`；BasedPyright 无 error，warning 保持为已登记 host/protected-access 与 call-result 类别。
- 未改变 closure environment ownership、container/variant/tuple cleanup、release callback ABI、zero-cost EH、native/provider 边界或 MIR/LLVM ABI；其余 codegen family、长模块/长函数与 PRE-013 最终门禁仍待完成。

### 2026-10-02：codegen closure metadata family

- 将 closure environment 的 capture source metadata、recursive callable ABI projection、capture type layout 与 lifecycle suffix 迁入 `CallCodegenClosureMetadataMixin`；environment allocation/store 保留在原 mixin，calls facade 只负责显式顺序组合。
- 这是 M6 的 metadata/ownership 职责证据：compileall/Ruff/feature ownership 全绿，callable codegen/EH/integration 精准回归 `304 passed / 5 subtests`，提交 `e2e7e4a8`；BasedPyright 无 error，仅保留 3 条 environment call-result warnings。
- 未改变 capture by-ref/by-value、recursive callable ABI、environment layout、cleanup、zero-cost EH、native/provider 边界或 MIR/LLVM ABI；其余 codegen family、长模块/长函数与 PRE-013 最终门禁仍待完成。

### 2026-10-02：TypeFlow summary snapshot assembly

- 将 summary iteration 的纯快照组装从 `engine_summary_solver.py` 提取至 `engine_summary_next_state.py`；通过只读 state Protocol 保持 solver 状态拥有权与模块边界。
- TypeFlow `2129 passed / 383 subtests`，coding-standard strict `955/0`，提交 `24485fdc`。
- 不改变 summary effects、write/delete facts、return-field facts、收敛判断或 public solver API；剩余 TypeFlow 大方法与三大 composition-root 完整迁移仍在待办中。

### 2026-10-02：tools TypeFlow report execution

- 将 CLI 的逐路径分析、summary 聚合和 fail-gate 状态迁入 `_ReportExecution`/`_execute_reports`，保留参数、输出、异常和退出码契约。
- `tests/unit/test_typeflow_cy_hir_adapter.py` `168 passed`，Ruff/compileall/目标 BasedPyright `0 errors`，提交 `2d033bdb`。
- 这是 tools gate 的职责闭包增量；其他 gate step、全量 BasedPyright warning 和三大 composition-root 仍在待办。

### 2026-10-02：tools LLJIT support-IR checks

- 将 support IR 热路径、缓存 API 和文件引用三类 audit 从 CLI `main` 提取为 `_run_support_ir_checks`，保留 JSON/text 与退出码契约。
- LLJIT audit `60 passed / 2 subtests`，Ruff/compileall/目标 BasedPyright `0 errors`，提交 `bac9f4ef`。
- producer-IR surface 与 migration-status 编排仍在 CLI，其他 gate step 和全量 warning 门禁继续待办。

### 2026-10-02：tools producer-IR audit checks

- 将 producer IR surface、shim import/export、factory/provider migration target/group 校验从 CLI `main` 提取为 `_run_producer_ir_checks`，保留 allowlist、JSON/text 和退出码契约。
- producer-IR/CLI 精准回归 `21 passed / 39 deselected`，Ruff/compileall/目标 BasedPyright `0 errors`，提交 `eaeb3235`。
- migration status 和其他 gate step 仍在 CLI，三大 composition-root 与全量 warning 门禁继续待办。

2026-10-02 producer-IR helper style follow-up：修复新 helper 的行宽与隐式拼接规范问题，coding-standard strict `955/0`，提交 `98e047aa`。

### 2026-10-02：tools LLJIT migration-status checks

- 将 migration status 的 builder 调用、JSON/text 输出和 completion blocker 展示从 CLI `main` 提取为 `_run_migration_status_checks`，保留失败码和机器可读契约。
- migration-status/completion 精准回归 `6 passed / 54 deselected`，Ruff/compileall/coding-standard `955/0`，提交 `42138cc6`。

### 2026-10-02：tools LLJIT CLI typed arguments

- 为 `cy_lljit_audit_cli.py` 引入 `_Arguments` typed dataclass 和 `_parse_args()`，让 support/producer/status 协作者只依赖显式参数契约，不再接收动态 `argparse.Namespace`。
- 目标 BasedPyright `0 errors / 37 existing warnings`，CLI 相关回归 `26 passed / 34 deselected`，提交 `024fd07b`；未改变参数解析、JSON/text、allowlist 或 completion gate 行为。

### 2026-10-02：TypeFlow summary parameter boundary

- 将 summary 参数占位环境准备与 declared-return 归一化迁入 `engine_summary_parameters.py`；通过 `SummaryParameterCallbacks` 传入解析、可赋值性、coercion、const/ref boundary 和 type-member 能力，避免新模块依赖 solver 具体实现。
- TypeFlow `2143 passed / 587 subtests`，Ruff/compileall/目标 BasedPyright `0 errors`，提交 `8476fa5b`；未改变 summary effects、borrow/ref/lvalue ownership、return normalization 或收敛顺序。

### 2026-10-02：codegen runtime ABI type construction

- 将 runtime aggregate、vref witness、type-object descriptor 和 interface module manifest 的类型构造迁入 `runtime_abi_types.py`，通过 `RuntimeAbiTypeCallbacks` 注入 backend type factory，并以 `RuntimeAbiTypeSet` 返回完整布局。
- 目标 BasedPyright/Ruff/compileall 全绿，type-object/vref/EH 窄回归 `29 passed / 825 deselected`，提交 `825591a3`；未改变 ABI 字段顺序、所有权或 native/provider 边界。

2026-10-02 primitive ABI type construction follow-up：将 primitive type factory 调用纳入 `PrimitiveCodegenTypeCallbacks` 与 `PrimitiveCodegenTypeSet`，与 runtime aggregate 初始化共享显式类型边界；窄回归保持 `29 passed / 825 deselected`，提交 `af7b1a22`。

补充验证：该批次后完整 codegen EH 单测 `854 passed / 50 subtests`。

### 2026-10-02：HIR TypeInferrer module-session facade

- 将 TypeInferrer 的模块级可变索引（classes、aliases、protocols、module-assigned、grounding）从组合根迁入 `TypeInferenceModuleSessionFacade`，由 root 的 `TypeInferenceSession` 继续提供实际存储。
- HIR module/flow/protocol/ref/host structure 回归 `67 passed / 102 subtests`，Ruff/compileall/目标 BasedPyright 全绿，提交 `6a22fb1f`；未改变 semantic inference 顺序或 HIR/MIR ABI。

### 2026-10-02：HIR TypeInferrer function-session facade

- 将函数级推断 state properties 从 TypeInferrer 组合根迁入 `TypeInferenceStateFacade`，继续由 root 的 `TypeInferenceSession.state` 作为唯一存储 owner。
- HIR/TypeFlow bridge/host structure 回归 `249 passed / 66 subtests`，Ruff/compileall/目标 BasedPyright 全绿，提交 `509d9120`；未改变推断顺序、递归状态、ownership 或 ABI。

### 2026-10-02：codegen session facade

- 将 LLVMCodeGen 的 session-owned cache、ABI metadata、vref/type-object descriptor、builder 和 HIR declaration index 属性迁入 `codegen_session_facade.py`；root 只保留真实 session、provider 初始化和 module orchestrator 装配。
- 窄 codegen type-object/vref/EH 回归 `29 passed / 825 deselected`，Ruff/compileall/BasedPyright 全绿，提交 `9596e02c`；未改变 native/provider、zero-cost EH、payload ownership 或 MIR/LLVM ABI。

### 2026-10-02：MIR lowering session facade

- 将 MirLowerer 的 module declaration、analysis cache、callable-storage、loop state、函数执行快照与模块执行快照迁入 `lowering_session_facade.py`；root 只保留 `MirLoweringSession` owner、backing property 和 feature dispatch。
- MIR dependency/capability/function/EH 回归 `162 passed / 86 subtests`，cleanup/exception dependency 回归 `40 passed / 59 subtests`，Ruff/compileall/BasedPyright 全绿，提交 `6f6fa592`；保留原 feature MRO 顺序，不改变 cleanup、zero-cost EH、payload ownership 或 MIR ABI。

### 2026-10-02：cleanup payload model split

- 将 cleanup entry、container/iterator/array/tuple/variant payload、MIR type/ABI 收窄 helper 拆到 `cleanup_models.py`；`cleanup_contract.py` 保留 host Protocol 和兼容转口。
- cleanup/MIR dependency 回归 `24 passed / 43 subtests`，Ruff/compileall/目标 BasedPyright 无 error，提交 `c9c92125`；不改变 metadata 键、ownership、zero-cost EH、payload ABI 或导入路径。

### 2026-10-02：facade audit style follow-up

- 修复 LLVMCodeGen/MirLowerer façade 的行宽、pyright 说明和公共属性 docstring；compiler coding-standard strict `596 modules / 0 findings`，提交 `3ac4a63b`。

### 2026-10-02：cleanup contract duplicate declaration

- 删除 cleanup host Protocol 中重复的 `_class_has_cleanup_effect` 声明，保留唯一语义完整的 contract surface；BasedPyright 与 compiler strict 全绿，cleanup/MIR 结构回归 `16 passed / 22 subtests`，提交 `34b27ca0`。

### 2026-10-02：TypeFlow summary delete-slot helper

- 将 summary effect 的 field/index delete 屏蔽槽位计算迁入 `_summary_delete_write_slots`，总控只负责阶段编排；TypeFlow `2129 passed / 383 subtests`，提交 `c6044c26`。

### 2026-10-02：TypeFlow summary field-index write helper

- `engine_summary_effects.py` 将 required/maybe field-index-field 写入的重复流程收拢到单项 helper；保留删除屏蔽与 maybe join 语义，降低 summary effect 总控复杂度。
- TypeFlow `2129 passed / 383 subtests`，提交 `fe06a21d`。

### 2026-10-02：TypeFlow builtin mutation effect helper

- 将 builtin mutation 的普通路径从总控拆出为 `_apply_builtin_mutation_effects`，以显式参数承载 receiver、normalized args 和 call site；保留 stop-iteration 特殊分支与所有 effect 顺序。
- TypeFlow `2129 passed / 383 subtests`，提交 `d46a7823`。

### 2026-10-02：MIR cleanup host contract split

- 将 cleanup family 的宿主 Protocol 与 range context 独立为 `cleanup_host.py`；`cleanup_contract.py` 只承载模型转口，fragment 继续依赖稳定兼容入口。
- cleanup/MIR EH 回归 `150 passed / 12 subtests`，提交 `f7c0d4c1`。

### 2026-10-02：MIR external dependency type analysis

- 将 module orchestration 中的外部 runtime-container 类型来源递归查询迁入 `function_external_dependency_types.py`，通过显式 host contract 连接 lowering owner。
- function/lowering 与 MIR EH 回归 `150 passed / 75 subtests`，提交 `d1a6d560`。

### 2026-10-02：tools TypeFlow report CLI arguments

- 将 TypeFlow report CLI 的 argparse schema 迁入 `typeflow_report_cli_args.py`，保留历史选项和 fail gate；入口方法只负责路径、执行和输出编排。
- help/summary JSON smoke test 与 TypeFlow gate `19 passed`，提交 `484c41cb`。

### 2026-10-02：TypeFlow summary delete effects

- 将 summary definite/maybe delete 的 field/index 路径迁入 `summary_delete_effects.py`，通过 typed host contract 消除 binding phase 对删除实现的混杂。
- TypeFlow `2129 passed / 383 subtests`，提交 `480a5b1b`。

### 2026-10-02：tools TypeFlow report typed arguments

- 以 `ReportArguments` dataclass 收窄 TypeFlow report CLI 的 Namespace 边界，保留 parser facade 与历史选项。
- Ruff/compileall/BasedPyright 全绿，TypeFlow gate `19 passed`，提交 `865bf597`。

### 2026-10-02：tools exception ABI typed arguments

- 以 `ExceptionAbiAuditArguments` 收窄 exception ABI audit CLI 的参数 boundary，保留历史 parser 与 fail-closed 语义。
- Ruff/compileall/BasedPyright 全绿，exception ABI residual audit `47 passed`，提交 `4be7b0e2`。

### 2026-10-03：HIR declaration dispatch collaborator

- `TypeInferrer` 的 declaration dispatch 已迁入 `type_inference_declarations.py`，通过
  `TypeInferenceDeclarationHost` 注入函数、类、协议和变量推断能力；root 只负责 collaborator 装配和兼容入口。
- 类型别名仍由 module inference pre-pass 解析，未拆散递归语义、改变声明顺序或影响 HIR/MIR metadata。结构门禁、
  compileall、Ruff、目标 BasedPyright `0 errors / 0 warnings` 与 HIR/TypeFlow bridge `173 passed / 8 subtests` 通过，
提交 `15798ace`。
- 该批次是 PRE-004 的增量，不代表 TypeInferrer 完整 semantic session/analyzer、MirLowerer/LLVMCodeGen 全量
  collaborator 迁移已经完成。

### 2026-10-03：strict line-length cleanup

- 修复 `function_external_dependency_types.py` 和 `typeflow_report_cli_args.py` 的最后 2 条 `line-too-long`，保持
  external dependency 分析、TypeFlow report 参数和退出码契约不变。
- compileall、Ruff、全仓 coding-standard strict `967 modules / 0 findings` 通过，提交 `14adfe07`；该规范门禁已绿，
  但 composition-root collaborator 和 BasedPyright warning 仍按 PRE-004/PRE-013 单独追踪。

### 2026-10-03：TypeFlow summary binding writes

- 将 `SummaryEffectBindingPhase` 的 global/maybe-global/captured direct binding materialization 拆到
  `summary_binding_writes.py`，阶段入口只负责编排 effect、binding、delete 的顺序。
- 保持 scope、storage type、maybe join、initialized/version 合并和 materialization-site 传递；TypeFlow
  `2148 passed / 383 subtests`，Ruff/compileall 通过，提交 `02f001a3`。

### 2026-10-03：TypeFlow direct field writes

- 将参数对象的 definite/maybe direct field materialization 拆到 `summary_field_writes.py`，
  `SummaryEffectApplication` 只保留阶段编排与兼容转发。
- 保持 delete-slot 屏蔽、materialization-site、value/maybe field 与 ownership 语义；TypeFlow
  `2148 passed / 383 subtests`，提交 `c9e367a5`。

### 2026-10-03：TypeFlow contained/return writes

- 将 contained-object 与 return-field definite/maybe materialization 拆到
  `summary_contained_return_writes.py`，summary effect facade 只保留顺序编排和 host 转发。
- 保持 object identity、materialization-site、maybe join 与 ownership 语义；TypeFlow
  `2148 passed / 383 subtests`，coding-standard strict `970 modules / 0 findings`，提交 `d00bb53a`。

### 2026-10-03：TypeFlow field-index writes

- 将 summary 字段路径下 required/maybe index 写入拆到 `summary_field_index_writes.py`，通过窄 host contract
  承载 receiver lookup、unknown-index 更新、静态事实更新与 maybe join；`SummaryEffectApplication` 只保留阶段编排。
- 保持 delete-slot、字段路径表达式、materialization-site、静态容器事实和 ownership 语义；当前单元回归
  `2129 passed / 383 subtests`，coding-standard strict `971 modules / 0 findings`，提交 `80410a4b`、`6f8fc9ce`。

### 2026-10-03：TypeFlow direct-index writes

- 将 summary 参数对象的 required/maybe direct index 写入拆到 `summary_index_writes.py`，通过窄 host contract
  承载 materialization、unknown-index、静态事实更新和 maybe join；`SummaryEffectApplication` 只保留阶段编排。
- 保持 delete-slot、receiver expression、materialization-site、静态容器事实和 ownership 语义；当前单元回归
  `2129 passed / 383 subtests`，coding-standard strict `972 modules / 0 findings`，提交 `62dd6a70`。

### 2026-10-03：TypeFlow indexed-field writes

- 将 summary index 所指对象的 required/maybe field 写入拆到 `summary_index_field_writes.py`，通过窄 host contract
  承载 container restore、materialization、unknown-index-field、owner 更新和 maybe join；`SummaryEffectApplication` 只保留编排。
- 保持 delete-slot、field path、materialization-site、静态容器事实和 ownership 语义；当前单元回归
  `2129 passed / 383 subtests`，coding-standard strict `973 modules / 0 findings`，提交 `2cfe5542`。

### 2026-10-03：TypeFlow nested field-index-field orchestration

- 将 summary 嵌套 field-index-field 的 required/maybe 循环拆到 `summary_field_index_field_writes.py`，只通过 host
  contract 调用既有单项写入算法；不拆散递归/索引不变量。
- 保持 delete-slot、field path、materialization-site、maybe join 与 ownership 顺序；当前单元回归
  `2129 passed / 383 subtests`，coding-standard strict `974 modules / 0 findings`，提交 `a056b379`。

### 2026-10-03：TypeFlow summary effect orchestration

- 将 summary effect 的 binding → field/index → contained/return → delete 阶段编排拆到
  `summary_effect_orchestration.py`，delete-slot 集合计算与顺序契约由同一模块拥有；递归/索引单项 analyzer 保持完整。
- 保持 delete lookup snapshot、写入屏蔽、materialization-site、ownership 和阶段顺序；当前单元回归
  `2129 passed / 383 subtests`，coding-standard strict `975 modules / 0 findings`，提交 `b82ec32b`。

### 2026-10-03：TypeFlow builtin method type effects

- 将单一 receiver type 的 builtin method effect 分派拆到 `builtin_method_type_effects.py`，通过窄 host contract
  保持 kwargs normalization、sort callback、StopIteration、mutation 与 readonly 分支顺序；root 只保留兼容入口。
- 保持 `stop_iteration_only`、sort reverse/key callback、iterable consumption 与 ownership 语义；当前单元回归
  `2129 passed / 383 subtests`，coding-standard strict `976 modules / 0 findings`，提交 `807e0212`。

### 2026-10-03：TypeFlow named method effect orchestration

- 将命名 method-call 的 unknown receiver、type-object、builtin normalization 与 custom fallback 总分派拆到
  `builtin_method_effect_orchestration.py`，通过窄 host contract 保持原分支和 receiver type join 顺序；custom summary 递归保持完整。
- 保持 unknown external policy、`stop_iteration_only`、ownership 与 effect 顺序；当前单元回归
  `2129 passed / 383 subtests`，coding-standard strict `977 modules / 0 findings`，提交 `5ccb8d93`。

### 2026-10-03：tools callable cleanup gate reader

- 将 callable-storage prepare 阶段的 copy/free/destructor 显式 `clean` 源码证据判定拆到
  `callable_storage_prepare_cleanup.py`，prepare root 只保留 state 写入和后续 gate 顺序。
- 保持 fail-closed 证据、gate state 字段与后续步骤；container cleanup structure `8 passed / 18 subtests`，
  coding-standard strict `978 modules / 0 findings`，提交 `d6a3511e`。全量 gate 的 3 个既有 summary 基线失败仍记录为未完成。

### 2026-10-03：tools callable cleanup gate compatibility

- gate reader 兼容 `FunctionParamLoweringOrchestrator.class_param_name` 公共入口，保留旧私有入口兼容检查；不改变 MIR 行为或 fail-closed 规则。
- 前述 3 个 gate 失败的精准回归 `3 passed / 92 deselected`，随后完整 gate `95 passed / 746 subtests`；coding-standard strict `978 modules / 0 findings`，提交 `c2105ed6`。
