# TypeFlow 完成性审计

本文按 `docs/typeflow-complete-implementation-plan.md` 第 2 节的 11 条完整性标准审计当前独立 TypeFlow 模块。审计目标不是证明 TypeFlow 已经替换 Cy 当前推断路径，而是判断独立 Python 算法模块是否已经满足“可验证、可扩展、可接入 Cy”的研究阶段要求。

## 1. 当前结论

截至当前工作树，独立 TypeFlow 主干已满足本文第 3 节的 11 条完整性标准，并通过完整 pinned pre-integration gate set。剩余工作已从“独立算法模块是否完成”转为后续 Cy 接入层、compiler-layer 和未来语言 surface 扩展。

- 独立算法模块：当前阶段完成，可作为研究模块继续使用，并具备后续接入 Cy 的验证入口。
- 当前阶段完成判定：完整 `ci` preset 已在当前工作树通过，覆盖 56 个 gate。
- Cy 生产替换：不是当前阶段完成条件，仍属于后续 compiler-layer / migration 工作。

## 2. 当前验证结果

当前工作树已实际运行并通过：

```bash
python tools/typeflow_gate.py --preset smoke --json
python tools/typeflow_gate.py --preset smoke-plus --json
python tools/typeflow_gate.py --preset integration-enforce --json
python tools/typeflow_gate.py --preset integration-apply --json
python tools/typeflow_gate.py --preset ci --json
```

结果摘要：

- `hir-coverage`: 1 test OK。
- `unit-core`: 2369 tests OK。
- `report-builtins`: files=3, ok=1, failures=0, diagnostics=0, lowering_issues=0。
- `report-root-cy`: files=2, ok=5, failures=0, diagnostics=0, lowering_issues=0。
- `report-optimization-cli-corpus`: files=56, ok=188, failures=0, diagnostics=0, lowering_issues=0。
- `integration-chunk-0` 到 `integration-chunk-1200`: 全部 returncode=0，均为 failures=0 / diagnostics=0 / lowering_issues=0。
- `integration-enforce`: offset 0 / 100 / 200 / 300 / 500 / 700 / 800 / 1200 全部 returncode=0，enforcement violations=0，pending_write=0，manual_review=0，blocked=0。
- `integration-apply`: offset 400 / 600 / 900 / 1000 / 1100 全部 returncode=0，annotation apply validation invalid=0，after_violations=0，after_pending_write=0，after_manual_review=0，after_blocked=0。
- `ci`: 56 gates，`ok=true`，`status=0`，首个 gate 为 `unit-core`，最后一个 gate 为 `apply-validate-integration-chunk-1100`。
- 真实语料中的非 `same` 项均为 `typeflow_more_precise`，未出现 `current_more_precise`、`policy_difference` 或 `bug`。

## 3. 审计矩阵

| # | 完整性标准 | 当前判定 | 主要证据 | 仍需关注 |
|---|---|---|---|---|
| 1 | 当前 grammar 中所有可执行语句和表达式类别有明确 transfer rule | 主干满足 | 源码入口：`typeflow/engine.py`、`typeflow/cfg.py`、`typeflow/adapters/cy_hir.py`。覆盖测试：`tests/unit/test_typeflow_cy_hir_adapter.py:88` 的 HIR node coverage gate，`tests/unit/test_typeflow.py` 中 2000+ transfer tests，`smoke-plus` real-source gates | 未来新增 HIR node / grammar surface 必须进入 coverage gate |
| 2 | 所有控制流分叉/合流有 CFG 或等价结构化分析 | 主干满足 | 源码入口：`TypeFlowEngine.analyze_cfg(...)`、`CFGBuilder`、abrupt edge handling。代表测试：loop `tests/unit/test_typeflow.py:2182`，break/continue `tests/unit/test_typeflow.py:2215` / `2235`，match unknown paths `tests/unit/test_typeflow.py:21143`，try/finally StopIteration edges `tests/unit/test_typeflow.py:22917` / `24782` | 更复杂 runtime edge 继续作为精化项 |
| 3 | 增量传播式：每个程序点保存输入/输出环境，状态变化才驱动后继重算 | 主干满足 | 源码入口：`typeflow/cfg.py`、`typeflow/incremental.py`。代表测试：clean module reuse `tests/unit/test_typeflow.py:7676`，unchanged update `7714`，dependent recompute `8731`，generic variant branch summary replay `7827` | 后续可继续暴露更细粒度 dirty graph API |
| 4 | 循环、递归、互递归、跨模块依赖有终止固定点，不实际执行或枚举运行次数 | 主干满足 | 源码入口：summary cache / recursive placeholder / module SCC in `typeflow/engine.py` 与 `typeflow/incremental.py`。代表测试：loop fixpoint `tests/unit/test_typeflow.py:1629` / `2182`，direct recursion bridge `tests/unit/test_typeflow_cy_bridge.py:874`，mutual recursion bridge `911`，recursive SCC stable reuse `tests/unit/test_typeflow.py:8185`，path explosion stress `1850` / `1868` | CI 中继续保留终止性和 path-explosion tests |
| 5 | `variant` 有 storage type、possible members、current member/tag certainty 三层模型 | 主干满足 | 源码入口：`typeflow/domain.py` 的 `TypeSet` / `VariantFact` 与 `typeflow/model.py` 的 `VariantCons`。代表测试：branch variant `tests/unit/test_typeflow.py:526`，explicit constructor tag `1772`，selected index `1798`，variant method dispatch `9715`，actual-side branch summary `26132` / `26197` / `26341` | 未来 runtime ABI materialization 不属于独立算法主干 |
| 6 | narrowing 有正向、负向、嵌套、失效规则 | 主干满足 | 源码入口：condition refinement / assignment invalidation in `typeflow/engine.py`。代表测试：`isinstance` narrowing `tests/unit/test_typeflow.py:548`，negative chained narrowing `573`，assignment invalidation `603`，nested static index `1192`，field/deref narrowing `1318` / `1344`，membership narrowing `4188` 到 `4309` | 更深 alias/path-sensitive lifetime narrowing 可继续增强 |
| 7 | 无法静态确定时有可解释 marker，而不是静默变成 `Any` | 主干满足 | 源码入口：bounded `TypeSet.top(bound)`、unknown/top diagnostics、enforcement decisions。代表测试：bounded top `tests/unit/test_typeflow.py:1710` / `1749`，mixed `isinstance` unknown `27592`，generic callable unbound unknown `31091` / `31106`，unknown external strict/allow behavior `41366` / `41370`，enforcement apply policy `426` | 需要持续防止新增 builtin fallback 退化为不可解释 `Any` |
| 8 | every unresolved placeholder / unknown / top / inferred variant candidate 有 lowering 前验证 | 主干满足 | 源码入口：`typeflow/validation.py`、`TypeFlowResult.validate_for_lowering()`、semantic-HIR reporting/enforcement。代表测试：unresolved unknown diagnostic `tests/unit/test_typeflow.py:37401`，policy enforcement `37410` / `37419`，nested unknown members `41320` / `41344` / `41350`，HIR lowering gate `tests/unit/test_typeflow_cy_hir_adapter.py:1623`，apply validation `1445` | 真实 Cy lowering 默认接管前仍需保持 apply 默认关闭 |
| 9 | 每个规则有单元测试、组合测试或 golden fixture | 主干满足但需持续维护 | 当前核心套件 `2369 tests OK`；`tests/unit/test_typeflow.py`、fixtures、Cy HIR adapter/bridge/gate tests 共约 2396 个 test definitions；`tools/typeflow_gate.py` 固化 `smoke`、`smoke-plus`、`source`、`integration`、`integration-enforce`、`integration-apply`、`ci` presets | 新规则必须同步补 targeted test 或 gate fixture |
| 10 | 复杂嵌套控制流有 stress tests | 主干满足 | 代表测试：nested independent branches `tests/unit/test_typeflow.py:1850`，summary-backed nested branches `1868`，StopIteration nested control edges `22917` 到 `24782`，integration chunks 0 到 1200 | 可继续加入更大随机/property corpus，但不阻塞当前独立模块 |
| 11 | 算法终止性有边界测试 | 主干满足 | 代表测试：variant member cap `tests/unit/test_typeflow.py:1660`，bounded top `1710` / `1749`，generic specialization limit `26008` / `26278`，recursive SCC stable reuse `8185`，timeout worker kill `tests/unit/test_typeflow_cy_hir_adapter.py:1723`，path explosion stress `1850` / `1868` | 更大 source/integration preset 应定期复跑 |

## 4. 占位与未实现扫描

当前已扫描：

```bash
rg -n 'TODO|FIXME|NotImplemented|raise NotImplemented|pass #|pass$|unimplemented|placeholder|stub' typeflow tests/unit/test_typeflow.py tests/unit/test_typeflow_cy_hir_adapter.py tests/unit/test_typeflow_cy_bridge.py tests/unit/test_typeflow_gate.py tests/unit/test_typeflow_fixtures.py
```

结果没有发现阻塞独立算法完成的 `TODO` / `FIXME` / `raise NotImplemented`。命中的 `pass` 属于以下可解释类别：

- IR marker base class 或 marker statement，例如 `typeflow/model.py` 的 `Expr`、`Stmt`、`Pass`、`Break`、`Continue`。
- 独立 adapter protocol stub，例如 `typeflow/adapters/hir.py`，用于保持 TypeFlow core 不依赖 `cyc`。
- Cy bridge 可选导入 fallback，例如 `typeflow/cy_bridge.py` 在脱离 Cy 环境时保持 importable。
- 保守 no-op error path，例如无法把更新写回非 lvalue 表达式时忽略该精化，而不是错误保留精确事实。

## 5. 证明当前阶段的最小命令集

当前阶段的强验证入口是 `tools/typeflow_gate.py`。最小完成性复核建议按以下顺序执行：

```bash
python tools/typeflow_gate.py --preset smoke --json
python tools/typeflow_gate.py --preset smoke-plus --json
python tools/typeflow_gate.py --preset integration-enforce --json
python tools/typeflow_gate.py --preset integration-apply --json
```

`smoke` 用于快速确认核心单测、adapter coverage 和最小真实源码 report gate；`smoke-plus` 进一步覆盖 optimization CLI embedded corpus 和稳定 integration chunks；`integration-enforce` 与 `integration-apply` 分别证明 selected TypeFlow-authoritative enforcement 和 pending-write apply validation 入口。

完整接入前门禁仍是：

```bash
python tools/typeflow_gate.py --preset ci --json
```

这个命令可能较慢，适合作为阶段性收敛或 CI 手动门禁，不适合作为每次小改后的本地默认检查。

## 6. 不计入当前独立算法完成条件的工作

以下项目仍然重要，但属于后续 Cy 接入或 compiler-layer 工作，不应反向阻塞独立 TypeFlow 研究模块的完成判断：

- 默认替换 Cy 当前 `TypeInferrer`。
- 完整 vtable slot ABI、destructor/allocator lowering、runtime variant storage ABI。
- 真实 Cy module-loader 导出清单/ABI materialization。
- 更大范围默认 HIR mutation 策略。
- 未来语言 grammar/HIR expression forms。
- 全量 builtin/operator parity 和更高阶泛型约束求解的所有边角。

## 7. 当前完成状态

如果目标限定为“独立算法模块，能接入 Cy，供后续研究使用”，当前阶段已完成：

- 11 条完整性标准均有源码入口、代表性测试和 gate 证据。
- `TODO` / `FIXME` / `NotImplemented` / placeholder 扫描没有发现阻塞独立算法完成的未实现项。
- 完整 `ci` preset 已通过。

后续新增 TypeFlow 规则仍应同步补 targeted test 或 gate fixture。若目标提升为“生产替换 Cy 当前推断路径”，剩余工作量会显著增加，应另立 migration 计划。
