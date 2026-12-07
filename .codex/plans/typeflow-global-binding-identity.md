# TypeFlow 模块全局绑定身份：只读纵向设计

这是待验证设计，不是已实现方案。目标是保留 HIR 已解析的实际声明身份，让读取、赋值、引用、函数摘要和多层转发始终操作同一全局 storage，同时维持局部变量的词法遮蔽与现有手写 TypeFlow 模型 API。

## 代码证据

- `cyc/hir/module_load_setup.py::tag_module_origin` 给每个源码顶层声明填 `origin_module_name`、源码路径/摘要和 `module_order`；`HirProvenance.source_declaration_identity()` 形成带来源顺序的身份。`HirNameRef.resolved_def` 指向解析后的声明。`/private/tmp/cy_global_hir_identity_probe.py` 实测 `from dep import state as aliased` 时，`aliased` 指向 dep 的 `HirVarDecl(name=state)`，同一个 main 函数中的自有 `state` 指向 main 的另一声明，二者均有 source identity。
- `HirResolvedImport` 保留 local_name、imported_module、source_name、mode；resolver 对非函数 import 的代表声明建立作用域绑定。`ModuleDef.import_symbols` 仅保存本地名到直接导入符号的文本映射；HIR adapter 普通名称变成 `Name(node.name)`、赋值目标变成 `Assign(target.name, ...)`，丢掉 `resolved_def`。
- MIR `cyc/mir/globals.py::_global_key` 当前用 `(decl.provenance.origin_module_name, decl.name)` 对应真实 storage。HIR 顶层重定义还有 `is_redefinition` / `redefined_target`，必须按现行 storage 语义归一；`SourceDeclarationIdentity` 的 source digest 和 module_order 适合来源判定、增量失效与错误检测，不能不加判断直接替代 MIR storage key，亦不能使用 `id(decl)` 跨克隆或缓存。
- `HirGlobal` 只保存名字；resolver `_resolve_global_stmt` 把实际 `HirVarDecl` 放入当前函数 scope，但语句节点本身没有目标字段。实现时应验证从函数 scope 获取解析目标的时序和遮蔽；不能稳定获得时在 resolver 保存声明引用/身份，不要仅依据当前函数模块加名字猜目标。
- `typeflow/engine_reference_values.py` 将 `ref(Name(...))` 记录为 `ref_targets=(expr.target.name,)`；`engine_reference_assignment.py` 再按此字符串 `env.lookup` 并赋值。`borrow_targets` 同样使用字符串，嵌套 field/index 的 `lvalue_targets` 经 `lvalue_analysis.py` 从字符串重建根表达式。`FunctionSummary.global_writes` 和 `maybe_global_writes` 也以裸名为 key，proxy 重算后会把来源误归属。
- `/private/tmp/cy_import_global_alias_refs.py` 实测两次导入 dep.state 分别命名 first / second：写入 dep.state 后二者值均为 2，先取 `ref(first)` 后写 dep.state 也观察到 2；通过该 ref 写入 3 后 second 读 3。现有 TypeFlow gate 误报 first 未初始化。

## 最小完整数据流与边界

1. **声明和使用点。** 定义有类型、可哈希的 `GlobalId`，当前 runtime storage 层至少包含 origin module 与 canonical storage name；附带可选源声明身份用于证明 adapter 映射和缓存失效。适配 HIR 已解析 `HirNameRef` 的读、赋值/解构目标、显式 global 声明目标、ref/cref 目标，以及 module global declaration；保留显示名称供诊断。根据 `resolved_def` 是真正模块声明还是局部/参数，区分绑定种类，禁止仅因名字匹配某 imported/global 就覆盖 HIR 已解析局部。使用目标来源身份而不是仅依据当前函数的 module，也不能仅靠 import map 的声明文本还原已经被遮蔽的 use-site。
2. **兼容无解析元数据的模型。** `Name('x')`、`Assign('x', ...)`、无来源的测试夹具和第三方模型仍可构造；缺省为原有的词法局部/参数/已知模块环境语义。若调用路径能从显式模型作用域确定唯一声明/导入目标，可建立有来源 ID；否则保留明确的未知/受控边界，不能把它自动归为调用者同名全局、默默跳过 effect 或伪装为另一声明。诊断与公开报告依旧展示源名称。
3. **词法绑定与全局 cells 分离。** `TypeEnv` 的可见名映射指向本地绑定或 GlobalId；全局状态按 GlobalId 存放唯一 BindingFact。模块初始化保存各模块自己的 cell，import 只根据实际解析的名称建立本地可见映射，不将所有依赖的全局按裸名 overlay。相同来源的多个 import alias 指向同一 cell，shadowing 只改变名字映射；该 cell 仍可被持有的 ref 或其他别名访问。嵌套模块导入、wildcard、重绑定、循环初始化和 `__name__` 合成项须按现有 resolver 规则处理。
4. **读写和摘要。** 类型推断与有状态表达式求值通过已解析 ID 读取当前 cell；global 声明只改变词法指向，不创建新存储。直接/可能写和函数 summary 的每个写键是原目标 GlobalId；多层 proxy/导入传播原 ID，绝不替换成 proxy 的 `FunctionKey.module`。写入先查该 cell 的原声明与 storage，使用既有 assignability 检查实际摘要值并保留声明/存储、更新 current value、版本和可达性。真不存在目标、来源缺失的外部摘要需要明确处理契约，不通过调用方同名绑定瞒过错误。
5. **摘要对全局读取的依赖。** 修改写 identity 还不够。`/private/tmp/cy_typeflow_global_read_summary.py` 显示 setter 后 reader 仍从 `_function_base_env` 的模块初始化快照读到 int64，而 `FunctionKey` 只有参数等、未记录 global 状态。摘要需在调用方对应 cells 的可见状态下求解，或作为全局输入的符号化 transfer；缓存键与增量失效必须包含直接和传递读取依赖，并覆盖引用/字段所指堆状态变化、重入、循环、递归 fixpoint 与分支精度。不能简单缓存首个调用时的值或只依赖 global 顶层赋值版本。
6. **引用和别名。** `ref_targets`、`borrow_targets`、嵌套 lvalue root、逃逸及字段/索引根必须携带稳定的本地/参数/全局目标身份；可考虑新增独立的全局目标集合以保留本地字符串 API，避免混合 key 的排序及反序列化歧义。引用在词法别名后来被遮蔽时仍指向原 cell；不同别名共享对象图、可变/只读检查和生命周期事实，不能将同一 cell 的多名引用当作多个独立所有者。对外部 `ref` 写入及别名对象的嵌套字段应检查真实目标的声明。
7. **join 与缓存。** 正常、异常、循环和动态分支按 GlobalId 对同一 cell join；不同模块同名不是冲突，不能被合并为 unknown。保留声明不代表放宽赋值检查；不同的真实声明或不同 resolved binding 在词法 join 必须依据既有分支规则精确表示、诊断或保守建模。更新 `BindingFact.join`、`TypeEnv.join/overlay/assign/with_binding/declare_global` 及构造复制路径、summary 提取与求解的 join、`incremental_session` 的 env/summary/value 访问签名、模块图和 replay 依赖，避免新身份不参与 equality、缓存或排序。合成 HIR 和不携带源码 identity 的场景须有明确规范化路径。

## 验证矩阵

- HIR adapter：同名 dep/main；from-import 多个别名、同名局部/参数遮蔽、同作用域重绑定、无 module provenance 的合成节点、deep clone/重推断；确保解析局部时不附 global ID。
- 真实 Cy：原 gate 误拒例（dep.state:str、main.state:int64=7，直接/多层 proxy）、多 alias 与 ref/cref 写入、模块可见/不可见符号、声明先后/覆盖、star import、重复导入、合成与缓存；四 gate、JIT/native、O0/O2。
- 模型：同 GlobalId 分支 join、不同 GlobalId 同名隔离、definite/maybe summary 写入合法/不合法值、重载和泛型、没有声明的 metadata、受遮蔽调用方、多层传递、给 alias 取引用后再遮蔽、field/index 与对象图；不要因为 TypeEnv join 回退 unknown 而把错误赋值伪装为成功。
- 摘要：全局写后读、先读再写后重读、相同参数不同 global state、字段通过 ref 更新、递归/multiple callers、global dependency 变更后的增量缓存与重算、模块 init 顺序/循环；手写 TypeFlow 旧模型继续通过既有测试。

现阶段没有修改工作区或给出可合入补丁；尤其未经验证不能用 `summary.key.module` 推断所有转发写的来源，不能只调整 `summary_binding_writes`，也不能把缺失身份的跨模块写入简单丢弃。

## 实际源码验收基线（2026-12-08）

跨模块同名全局可用以下两个文件复现：

```python
# dep.cy
state: str = "a"
def set_state():
    global state
    state = "b"
```

```python
# main.cy
from dep import set_state
state: int64 = 7
def main() -> int64:
    set_state()
    return state
```

在匹配 runtime 的工作树中，`off`/`audit` 的 JIT O0/O2 返回 7，而 `enforce`/`apply`
误将 main.state 认作 str 并拒绝。依赖经中间模块代理调用的对照同样复现。`from dep import state as first` 与另一个 alias
及其 ref 则应指向同一个 dep storage；不能靠屏蔽所有跨模块写摘要消除第一个错误。

全局读摘要验收还应先将 `state: variant[int64, str]` 改为 str，再调用读取该 global 的
函数：当前真实 Cy 程序的 `enforce` 仍以模块初始化时的 int64 为推断结果而错误拒绝，所测
`off`/`audit`/`apply` 的 JIT O0/O2 返回预期 42。按全局完整常量扩展摘要键的临时尝试在
递归修改计数器时不断产生新键并触发 `RecursionError`；增量 replay 又可能用初始化状态覆盖
调用上下文。实现须为递归和 heap/ref 状态证明有限的输入合流或加宽，并验证 cold、seeded、
incremental 的一致性，不能简单添加递归截断或丢弃写入效果。
