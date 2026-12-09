# 函数作用域变量与活动 owner 清理计划

状态：已完成两阶段实现：
1. 第一阶段（提交 `5ae040956`、`08b01140e`、`cf6528fde` 与 `lljit eb33c24`）：引入统一动态 cleanup 栈并实现 `if` 分支用户变量的函数作用域。
2. 第二阶段（2026-12-09 统一函数作用域扩展）：经用户确认，将 `try`/`except`/`finally`、`for` 目标与循环体、`while` 循环体以及 `match` case 体统一升级为 Python 3 风格函数作用域：
   - **A1（`try`/`except`/`finally`）**：无论正常退出还是异常被同函数 `except`/`finally` 接管，用户变量均不提前析构，存活至覆写或函数退出；编译器临时值仍按需清理，异常离开函数（含 `main_uncaught`）时逆序排空全部活跃对象。
   - **A2（`for`/`while`/`match` 统一边界）**：仅 `except E as e:` 的异常绑定 `e` 与 `match` 模式绑定保持子作用域；其余普通用户变量与 `for` 循环目标均绑定到函数作用域。
   - **A3（循环确定赋值）**：不做静态循环次数推断，普通 `for`/`while` 仍按可能执行 0 次处理，循环后禁止直接读取仅在循环内首次赋值的变量，允许重新赋值。

## 2026-12-09 第二阶段完成记录

- **HIR 作用域与语义校验**：`HirScope` 增加 `is_lexical_subscope` / `binding_scope()` / `lookup_in_function_scope()`；移除 `for` 独立 `loop_scope`，补齐 `for` 目标重定义已有变量时的 `const`/`cref`/可赋值性检查，并在 `for` 退出后撤销被覆盖目标的析构本地构造/self-ref 特权；`except` 与 `match` 仅将 `as_name` 和模式绑定留在子作用域，并修复无注解合流预声明变量的类型回填。
- **MIR 动态清理与异常边界**：扩大 `dynamic_cleanup.py` 扫描覆盖 `try`/`except`/`finally`/`for`/`while`/`match`；`_leave_scope()`、循环 `break`/`continue` 与同函数 `try` 异常传播仅清理 `%` 前缀编译器临时值；未匹配异常与 `finally` 外传及 `main_uncaught` 在离开函数时排空全部活跃对象；`return` 执行函数退出清理期间屏蔽已结束的 `catch_cleanup_landing` 和内部 `try` 区域，消除重复 `cy_end_catch` 隐患；`range` 循环分离计数槽与用户目标槽，循环内首次声明与 `for` 目标覆写前主动销毁旧动态槽位；合流预声明局部变量统一在函数入口分配并登记未初始化清理元数据。
- **测试与文档**：更新受旧块级作用域契约影响的集成测试、`test_codegen_eh.py` 与 `destructor_policy_guard` 探针，新增 `tests/integration/test_function_scope_integration.py` 覆盖 LLJIT/native `-O0`/`-O2`，并同步更新 `.codex/design/grammar.md` 与 `.codex/design/compiler-pipeline.md`。

## 2026-12-09 第一阶段完成记录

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
