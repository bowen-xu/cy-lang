# 保存的迭代器共享状态与所有权

状态：已完成实现并合并至 `codex/goal-compiler-unwind-lifecycle`（提交 `081a978cd`、`dcfb4abd2`）。现行迭代器来源和借用规则见 [`../design/grammar.md`](../design/grammar.md)。

## 2026-12-09 完成记录

- 为保存的容器迭代器采用引用计数堆控制块，统一别名共享 cursor、复制/自赋值/返回逃逸与销毁所有权，并补齐非 unwind 路径的 `ITERATOR_FREE` 释放。
- 验证：相关迭代器复制/逃逸/异常回归、全量单元测试与示例验证均通过。

## 已确认问题

- 保存的 heap-backed list、set、dict key、dict values/items iterator 由多个变量引用时，多个 cleanup
  会重复释放同一临时来源。复制、自赋值、旧别名再使用及异常离开作用域均可使进程异常退出。
- 借用已有容器的 iterator 别名在现有实现中共享游标；其中一个迭代并 break 后，另一个从下一元素
  继续。修复须保留这一已观察行为及既有借用来源的生命周期规则。
- 保存 iterator 本体当前可指向栈分配的存储，直接从函数返回临时来源的 iterator 在优化后可失效；
  iterator 包含在 tuple 中时亦可重复清理。函数实参直接使用 `iter(temporary)` 时，实测容器创建
  1 次而释放 0 次，具名 iterator 对照为 1/1。
- 临时来源 list 的元素析构抛异常时，iterator cleanup 无法将异常传入外围 handler；直接持有
  相同 list 的对照可以捕获。此路径依赖 UR-008 的活动异常模式及实际 owner 释放状态。
- 上述 list/set/dict 复制及返回反例在仓库 LLJIT/native 的 O0/O2 独立链接进程中复现；tuple 与
  临时参数的资源计数目前只验证 LLJIT。对暂不支持的 iterator 容器存储路径不能声称已可运行。

## 目标边界

1. 建立覆盖 iterator 本体、共享游标与来源容器的明确存储和 ownership 契约，区分已有容器的借用
   与临时来源的拥有；别名释放不能销毁仍在使用的共享状态。不能仅复制 `owned` 标志或单方面为
   容器 retain：还须解决 iterator 自身逃逸和可重入的存储生命周期。
2. 在声明、赋值、自赋值、按值参数、返回、tuple/variant 等聚合、循环、异常及 finally 清理中，
   使用同一复制、转移和销毁能力。构造或复制在分配、元素处理或析构中失败时，确保已创建资源
   按真实活动状态恰好清理；与函数作用域 owner 和活动异常 cleanup 的契约协调。
3. 检查 list/set/dict 及 dict view 的递归元素 ABI、callable/vref 元数据、跨模块和分离对象边界；
   对 array/tuple 借用 iterator 的来源槽另行核实。避免引入依赖裸类型名的特判或仅适配某一 emitter。
4. 明确来自用户提供的已有容器的借用在来源失效后的行为；不得无依据地把借用改成延长容器生命。
   多级 alias、容器迁移及外部 ABI 如需新增可观察语义，先核对现有设计与调用方。

## 验收

- list、set、dict key/values/items 的临时和借用来源，验证别名共享 cursor、赋值、自赋值、来源先后
  离开、传参与返回、聚合、循环重入、异常/重抛/finally 与嵌套 owned 元素的销毁次数及顺序。
- 验证分配失败和可抛析构、未完成构造与返回值覆盖；对可观察资源计数保证无重复释放或泄漏。
- 在完整仓库 LLJIT 下执行 JIT/native O0/O2、TypeFlow 各模式、跨模块及相关 ABI gate；完整单元、
  相关 integration、示例和异常 ABI 审计与基线比较。未支持的场景及旧错误须单独列出。
