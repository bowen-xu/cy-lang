# Records

## 2026-06-14

- 2026-06-14: 重新开始记录。从这里起只记录后续主线实现、关键取舍和验证结果；旧记录不再保留在本文件中。
- 2026-06-14: import graph object split 的 constructor ABI 主线收口：type-object constructor table materialization 明确只合入主模块 result `variant[...]` 已经能表示的 actual/result index；dependency/source/object sidecar 暴露但 main 无法表示的 constructor actual 保留在 collector summary 中，不写入 main executable table，也不阻断无关链接。known imported actual 路径已覆盖 `from dep import B` 且 `variant[A, B]` 承认 B layout 时可经 dependency object boxed helper 构造并调用 method；unknown actual 路径改为验证 main table 不被扩展。验证：focused interface/CLI constructor tests OK；`python -m unittest tests.unit.test_interface_abi tests.unit.test_vref_abi` 为 29 tests OK；`python -m unittest tests.integration.test_optimization_cli tests.unit.test_compare_fibonacci_perf` 为 82 tests OK；`python -m unittest tests.unit.test_codegen_eh tests.unit.test_exception_abi tests.unit.test_mir_eh` 为 417 tests OK；相关 `py_compile` OK；`git diff --check` OK。
