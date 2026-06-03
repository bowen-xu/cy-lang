# Cy 语言编译器 — 项目规划

## 1. 项目概述

**目标**：实现 Cy 编程语言的编译器，输入 `.cy` 源文件，输出可执行程序。

**开发范式**：敏捷开发，第一阶段即包含完整特性，定义清晰接口便于后续迭代。

**实现语言**：Python 3.10+（后期可用 Rust/Zig 重写以提升性能）。

---

## 2. 技术栈

| 组件 | 技术 | 说明 |
|------|------|------|
| 编译器实现 | Python 3.10+ | 开发效率高，后续可替换 |
| 词法/语法解析 | ANTLR4 | 成熟稳定，Python target 可用 |
| LLVM 集成 | llvmlite | Python 原生 LLVM IR builder |
| LLVM 版本 | LLVM 17+ | 与 llvmlite 兼容 |
| 运行时库 | C++17 + STL | extern "C" ABI，编译为静态库 |
| 构建系统 | CMake（运行时）+ pip/setuptools（编译器） | |

---

## 3. 项目目录结构

```
cy-lang/
  docs/                   # 设计文档
    grammar.md            # 语言设计
    plan.md               # 本文件
    architecture.md       # 编译器架构
    hir.md                # 高层 IR 规范
    mir.md                # 中间层 IR 规范
    caching.md            # 缓存与增量编译

  cyc/                    # 编译器 (Python)
    __init__.py
    main.py               # 入口：cyc compile foo.cy
    lexer.py              # ANTLR lexer 封装
    parser.py             # ANTLR parser → CST
    hir/                  # 高层 IR
      nodes.py            # HIR 节点定义 (Python classes)
      builder.py          # CST → HIR 构建
      passes/
        resolver.py       # 名字/作用域解析
        infer.py          # 类型推断（含泛型单态化触发）
        escape.py         # 闭包逃逸分析
        const_eval.py     # const[T] 编译期求值
    mir/                  # 中间层 IR
      ir.py               # MIR 指令/基本块/CFG
      lower.py            # HIR → MIR lowering
    codegen/
      llvm_gen.py         # MIR → llvmlite IR
      linker.py           # 链接 LLVM modules + 运行时
    cache/
      depgraph.py         # 模块依赖图
      cache_mgr.py        # 缓存管理器

  support/                # C++ 运行时库
    include/
      cy_types.h          # 类型定义 & ABI
      cy_list.h           # list[T] 实现
      cy_dict.h           # dict[K,V] 实现
      cy_set.h            # set[T] 实现
      cy_str.h            # str 实现
      cy_ref.h            # ref[T] / cref[T] 辅助
      cy_variant.h        # variant base
      cy_exc.h            # 异常处理
      cy_gc.h             # 内存管理 (alloc/dealloc)
    src/
      cy_list.cpp
      cy_dict.cpp
      cy_set.cpp
      cy_str.cpp
      cy_variant.cpp
      cy_gc.cpp
    CMakeLists.txt

  antlr/
    Cy.g4                 # ANTLR4 语法定义

  tests/
    unit/                 # 单元测试（每个编译阶段）
    integration/          # .cy 文件端到端测试
    fixtures/             # 测试用的 .cy 源文件

  examples/               # 示例程序
```

---

## 4. 编译 Pipeline 概览

```
.cy 源文件
  │
  ├─[1] Lex/Parse ── ANTLR4 词法分析 + 语法分析
  │     生成：CST (Concrete Syntax Tree)
  │
  ├─[2] HIR Build ── CST 遍历，构建高层 IR
  │     生成：HIR (未解析类型/作用域的初始 IR)
  │
  ├─[3] Semantic Analysis (in-place on HIR)
  │     ├─ Name Resolution    — 作用域解析，符号绑定
  │     ├─ Type Inference     — 类型推断，约束检查
  │     ├─ Escape Analysis    — 闭包变量逃逸分析
  │     ├─ Const Evaluation   — const[T] 编译期求值
  │     └─ Variant Dispatch   — variant 虚函数表构建
  │     生成：完全解析的 HIR（无歧义、语义明确）
  │
  ├─[4] MIR Lowering
  │     ├─ Monomorphization   — 模板/泛型单态化
  │     ├─ Control Flow       — HIR 表达式 → CFG + 基本块
  │     ├─ Exception Lowering — try/except → 跳转表
  │     └─ Memory Layout      — 类型 → LLVM 类型映射
  │     生成：MIR (CFG + 三地址码)
  │
  ├─[5] LLVM Codegen
  │     └─ MIR → llvmlite IR → LLVM bitcode / .o
  │
  └─[6] Link
        └─ 链接编译产物 + 运行时库 → 可执行程序
```

---

## 5. 核心设计决策

| 决策 | 方案 |
|------|------|
| 模块解析 | 类 Python sys.path，目录+`__init__.cy` 构成包 |
| 错误处理 | 遇错即停（第一个语义错误即报错退出） |
| HIR 表示 | Python 类层次，`Unresolved` → `Resolved` 两态 in-place 转换 |
| MIR 表示 | 控制流图 + 基本块 + 三地址码 |
| 模板实例化 | Lazy 单态化，首次调用时生成，缓存复用 |
| 缓存粒度 | 模块级（source hash + dep hashes） + 模板实例级 |
| 运行时 ABI | C++ STL 实现 + `extern "C"` 导出 C 接口 |

---

## 6. 实施阶段

### Phase 1 — 完整语言实现（当前）

全特性实现，清晰接口，缓存机制内置：

| 子系统 | 优先级 | 状态 |
|--------|--------|------|
| ANTLR 语法 | P0 | 待开始 |
| HIR 节点 + Builder | P0 | 待开始 |
| 名字/作用域解析 | P0 | 待开始 |
| 类型推断 | P0 | 待开始 |
| 基本类型 + 控制流 codegen | P0 | 待开始 |
| 函数（含模板/泛型） | P0 | 待开始 |
| 类 + RAII | P0 | 待开始 |
| ref/cref 语义 | P1 | 待开始 |
| variant + vtable | P1 | 待开始 |
| 模块系统 | P1 | 待开始 |
| 异常处理 | P1 | 待开始 |
| 闭包 | P1 | 待开始 |
| 协议类型 | P2 | 待开始 |
| 缓存机制 | P1 | 待开始 |
| C++ 运行时 | P0 | 待开始 |

### Phase 2+ — 优化与增强（未来）

- 编译器自举（用 Cy 重写编译器）
- 优化 Pass（常量折叠、死代码消除、内联）
- 调试信息（DWARF）
- LSP 语言服务器
- 标准库扩展

---

## 7. 风险与缓解

| 风险 | 缓解措施 |
|------|----------|
| llvmlite 与系统 LLVM 版本不兼容 | 固定 LLVM 版本，Docker 化构建环境 |
| C++ 运行时 ABI 不稳定 | extern "C" 接口，充分的 CI 测试 |
| 模板实例化爆炸 | 缓存 + 依赖追踪，避免重复编译 |
| ANTLR4 Python runtime 性能 | 后续可用 ANTLR C++ target 替换 |
