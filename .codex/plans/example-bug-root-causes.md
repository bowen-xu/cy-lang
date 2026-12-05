# 示例暴露的编译器问题：根因修复计划

目标：逐类复现 `examples/coverage-roadmap.md` 中的 53 个失败，沿 HIR、MIR、LLVM/LLJIT 和异常所有权边界确认根因，以通用阶段契约修复；不得通过修改例子或添加针对例子的分支绕过问题。

## 路线

1. 建立失败基线和预期结果；先修复短路与参数/局部存储等可能跨多个案例的语义主线。
2. 追踪列表名称、下标解析和临时存储/dominance，按语义绑定与 CFG 所有权根因分批修复。
3. 核查 zero-cost EH 的 effect、cleanup 和 class/container ABI，禁止引入旧 hidden-state fallback；分别验证 copy、destroy、assignment、return、异常路径。
4. 修复引用字段、vref、递归返回及可空引用的 metadata/ABI 边界；核查 native provider 和 LLJIT。
5. 对所有原始失败例子验证预期行为；对不符合语言语义或尚未规定的情形保留明确诊断与证据，不把非零退出简单当作 bug 修复。
6. 运行相关 unit/integration、完整 shared-boundary gate 和 example 结果验证；更新设计、review 和示例索引。

## 进行中：布尔短路

- 基线：`run_length_encoding.cy` 运行时 abort；独立 `false and byte_at(out_of_bounds)` 同样 abort。
- 已观察：`HirBinOp` 的 `and`/`or` 在 HIR 中返回 bool；`cyc/mir/expression_binary_operators.py` 当前先 lowering 左右两侧，随后映射到 `Opcode.AND/OR`，造成右侧无条件执行。
- 设计方向：在 MIR 表达式分派处建立按左值控制右值的 CFG，并在合并点提供规范 bool 结果；必须验证嵌套、条件/值上下文、短路副作用、异常和临时资源 cleanup，保持 `&`/`|` 位运算与既有 ABI 不变。
- 状态：分析中；尚未修改编译器。

## 已修复：参数重新赋值后读取旧值

- 根因：普通形参已物化到局部槽，名称读取却优先返回入口 SSA 值；赋值更新槽后，循环与后续表达式仍读旧值。
- 修复：当当前绑定为物化存储时从槽加载；仅未物化或仍直接绑定入口变量时使用入口值，保留引用和接收者规则。
- 验证：新增整数循环/分支、浮点与布尔参数赋值、引用重绑定、闭包捕获及方法接收者集成测试；原 `gcd`、`prime_factors`、`modular_power` 的 LLJIT 和原生构建分别返回 6、2237、24。全量示例复测 69 个既定预期通过、50 个失败、1 个观察项。

## 已修复：嵌套语句体丢弃名称解析替换

- 根因：`while` 体和 `match` case 遍历 `_resolve_stmt` 时丢弃其返回节点，导致值下标消歧出的声明未留在 HIR 中，类型推导仍看到原始泛型类型别名。
- 修复：与 `for`、`if`、`try` 等语句体一致，写回解析后的语句；泛型类型别名保留原路径。
- 验证：独立 `while`、`match` 下标与循环内真实泛型别名测试；二分查找、BFS、二分图、迭代 DFS、强连通分量返回 3、2、1、4、2。插入排序、拓扑排序、Huffman 树仍有后续错误，不视为通过。

## 已修复：显式可空引用返回误判

- 根因：普通函数即使具有显式返回约束仍会推断返回类型；推断中对 `None` 的混合返回拒绝条件没有区分显式约束，绕过了约束的赋值与存储检查。
- 修复：仅无显式约束时应用混合返回推断拒绝规则；显式约束下将 `None` 交给已有类型兼容与 storage coercion。裸返回仍单独拒绝。
- 验证：两种分支顺序均验证 `ref` 的空值和非空值；`cref`、整数约束和无约束混合返回负例仍拒绝。`object_pool_lifecycle.cy` LLJIT 和原生构建均返回 1。
