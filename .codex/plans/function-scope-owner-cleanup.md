# 函数作用域变量与活动 owner 清理计划

状态：已完成实现并合并至 `codex/goal-compiler-unwind-lifecycle`（提交 `5ae040956`、`08b01140e`、`cf6528fde` 与 `lljit eb33c24`）。用户已确认：在 `if` / `match` 分支中新建的用户变量属于函数作用域，块后可在确定赋值的前提下使用，在所属函数结束时析构。该决定不自动提升 `try` 局部、循环目标、pattern binding 或编译器临时值的生命周期。

## 2026-12-09 完成记录

- 引入统一动态 cleanup 栈（含 LLJIT 运行时符号导出），覆盖分支变量、短路临时值、循环临时值、动态槽重激活、作用域水位标记与所有权转移。
- 验证：包含 `test_branch_fallthrough_lifetime_integration.py`、`test_boolean_short_circuit_temporary_integration.py`、`test_dynamic_scope_cleanup_integration.py`、`test_loop_temporary_lifetime_integration.py` 在内的 8 组基线集成测试共 `140 passed, 14 subtests passed`；全量 unit 与 `lljit/tests` 通过。

## 已证实缺口

仓库 LLJIT 下未跟踪的分支生命周期探针为 3 失败、1 通过：分支内构造的对象在块后读取前已析构；不同分支的构造顺序也不能由固定声明顺序替代。历史隔离事件链改善部分直接构造与循环重建，但还遗漏 class 值复制，且后分支的重定义可能是该槽在运行时首次初始化。闭包 `nonlocal` 对同一声明原位重建时，外层和闭包必须共享真实 owner 状态。

单独标记 bool 容易与清理事件链不同步：复制成功、原位析构开始、失败、重试、作用域 drain 和跨帧写入须共用同一 owner 事务。将所有对象提升到函数域会让 `try` 局部对象析构过晚。`finally` 覆盖 pending return 后抛异常的隔离反例还证明，旧 cold throw 快路径只检查静态 cleanup 栈，动态事件存在时会误判为无资源；禁止仅为该例添加函数级 fallback。

## 实施边界

- 在语义声明和实例中明确生命周期域，并保留声明身份及跨帧捕获关系。普通用户变量、pattern binding、循环目标、try/except 局部和临时值按各自契约归属；definite assignment 及 match 类型合流与初始化状态一致。
- 活动 owner 状态须关联实际清理事件、目标槽和所属动态区域；仅构造或复制成功后提交，析构/清理开始前撤销或转移。首次初始化、重赋值、构造失败、复制 hook 抛异常与重试都通过同一事务处理，并与原位替换部分成员状态计划衔接。
- 将函数和作用域出口、循环、短路临时、赋值暂存、异常 cleanup、landing/catch、finally 与 pending return 使用的静态栈长度/水位统一到可查询的活动 owner 和区域模型。不能把空静态栈当作没有资源，不能分别排空静态和动态资源而破坏实际逆构造顺序。
- 保持用户确认的作用域边界、正常和异常路径、活动异常再次析构的终止契约以及 LLJIT/native ABI。不能通过按变量名、具体类型或特定测试形状登记资源来代替语义身份。

## 验收

覆盖 if/match 所有分支的首次构造、复制、重定义、未执行路径、合流和确定赋值；交错构造、循环重建、闭包 nonlocal、多次调用与重入；try/except 局部、finally 覆盖 return/异常、短路临时、赋值暂存、析构/构造失败。核对实际地址、析构顺序与次数和资源计数，并保留 try 局部的现有析构时点。对可支持路径运行 JIT/native O0/O2、相关 TypeFlow gate、完整单元、生命周期集成及异常 ABI 审计。
