# `compile_file()` 算法流程图

本文用于 Review [`cyc/compiler.py::compile_file()`](../../cyc/compiler.py) 的整体算法。
它只描述从 Cy 源文件到 LLVM IR 的编译主干；LLJIT 执行、support 链接和构建产物生成不在该函数内。

## 1. 主流程

```mermaid
flowchart TD
    A["调用 compile_file(filepath, options...)"] --> B["补齐默认依赖<br/>profiler / compiled / search_paths"]
    B --> C["规范化编译输入<br/>abs_path / source_hash / opt_level / TypeFlow mode"]
    C --> D["构造 LLVM 缓存键<br/>路径 + 源码哈希 + 入口声明 + import 外部化<br/>+ 优化级别 + TypeFlow mode + IR provider"]
    D --> E{"compiled 中存在缓存键？"}

    E -- "是" --> F["记录 cache_hit"]
    F --> Z["返回缓存的 LLVM IR"]

    E -- "否" --> G["记录 cache_miss<br/>计算 module_name"]
    G --> H["load_semantic_hir()<br/>解析、模块加载与初始 HIR 语义分析<br/>apply 模式同时启用 TypeFlow return bootstrap"]
    H --> I["保存 hir.after_load_semantic 快照"]
    I --> J["挂接 TypeFlow report module universe"]
    J --> K["_run_post_inference_hir_passes()"]

    subgraph POST["Post-inference HIR"]
        K1["ConstEvaluator.evaluate()"] --> K2["Monomorphizer.process()"]
        K2 --> K3["NameResolver.resolve()"]
        K3 --> K4["TypeInferrer.infer()"]
        K4 --> K5["append_resolved_import_dependencies()"]
    end

    K --> K1
    K5 --> L["保存 hir.after_post_inference 快照"]
    L --> M{"TypeFlow return gate mode"}
    M -- "off" --> O["进入 MIR lowering"]
    M -- "audit / enforce / apply" --> N["run_cy_typeflow_return_gate()<br/>必要时把结果挂到 HIR"]
    N --> O

    O --> P["创建 MirLowerer"]
    P --> Q["设置 imported dependency<br/>是否 externalize"]
    Q --> R["lower_module(hir_module)"]
    R --> S["保存 mir.after_lowering 快照"]

    S --> T["创建 LLVMCodeGen<br/>注入可选 IRBackendProvider"]
    T --> U["从 HIR 补充 class / protocol surfaces"]
    U --> V["generate_ir(mir_module)"]
    V --> W["保存 llvm.before_opt 快照"]
    W --> X["optimize_ir(raw_ir, opt_level)"]
    X --> Y["保存 llvm.after_opt 快照"]
    Y --> AA["assert_no_inline_primitive_calls()"]
    AA --> AB["写入 compiled[cache_key]"]
    AB --> Z
```

## 2. 统一错误出口

```mermaid
flowchart LR
    G["_normalize_typeflow_return_gate()"] -->|"规范化失败"| E["CompileError"]
    A["load_semantic_hir()"] -->|"ModuleLoadError"| E
    B["ConstEvaluator.evaluate()"] -->|"Exception"| E
    C["NameResolver / TypeInferrer"] -->|"NameResolutionError / TypeInferError"| E
    D["TypeFlow gate"] -->|"CyTypeFlowBridgeError"| E
    F["MirLowerer.lower_module()"] -->|"TypeError / NotImplementedError / ValueError"| E
```

以下调用没有在 `compile_file()` 内统一转换为 `CompileError`，Review 时需要单独确认其公共错误契约：

- `_source_hash()` 的文件读取错误。
- `parse_optimization_level()` 的非法优化级别错误。
- `Monomorphizer.process()` 抛出的异常。
- `LLVMCodeGen.generate_ir()`、`optimize_ir()` 和 residual check 抛出的异常。
- profiler 自身抛出的异常。

## 3. 数据形态变化

```text
filepath + options
  → normalized inputs + cache_key
  → semantic HirModule
  → post-inference HirModule
  → MirModule
  → raw LLVM IR
  → optimized LLVM IR
  → cached LLVM IR string
```

`compiled` 是跨阶段共享的混合缓存：

- `load_semantic_hir()` 使用它保存或读取 HIR 模块。
- `compile_file()` 使用带 `llvm:` 前缀的键保存最终 LLVM IR。
- `_attach_typeflow_report_modules()` 会从其中筛选 `HirModule`，构造 TypeFlow 报告所需的模块集合。

## 4. Review 分段

建议按以下边界逐段 Review，避免一次进入所有下游细节：

1. **输入和缓存键**：所有影响 LLVM IR 的输入是否都进入缓存键，源码及依赖变化是否能正确失效缓存。
2. **HIR 建立与稳定化**：初始语义分析和 post-inference 二次解析之间的不变量是否明确。
3. **TypeFlow gate**：`off`、`audit`、`enforce`、`apply` 是否保持各自契约，是否会修改 HIR。
4. **MIR lowering**：HIR resolved metadata 是否被直接消费，import 外部化是否只影响定义发射。
5. **LLVM codegen**：为何仍从 HIR 补充 class/protocol surfaces，以及该跨层依赖是否受控。
6. **优化与缓存提交**：只有通过 residual check 的最终 IR 才能写入缓存。

## 5. 当前可见的不变量

- 缓存命中时不会再次运行 HIR、MIR、codegen 或优化阶段。
- monomorphization 之后必须重新执行名称绑定和类型推导。
- import dependency metadata 只在 post-inference HIR 稳定后附加。
- MIR lowering 失败时不会进入 LLVM codegen。
- 最终 IR 通过 inline primitive residual check 后才写入缓存。
- 该函数返回 LLVM IR 字符串，不负责 support linking、JIT 执行或文件产物生成。
