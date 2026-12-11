> **语言 / Language**: [English](caching.md) · **简体中文**

# 缓存与增量编译设计

> **实现状态：尚未实现。** 当前 `compile_file()` / `load_semantic_hir()` 只有单次编译过程内的
> `compiled` 字典缓存；dependency object artifact cache 也不等价于本文设计的持久化模块、模板和依赖图缓存。
> 实现入口与完成证据统一记录在
> the persistent incremental cache roadmap (not yet implemented)。

## 1. 缓存层级

```
┌─────────────────────────────────────────────┐
│              缓存层次结构                      │
│                                             │
│  ┌─────────────────────────────────────┐    │
│  │  Module Cache (模块级)               │    │
│  │  key: (source_hash, dep_hashes...)  │    │
│  │  value: 编译后的 HirModule + MirModule│   │
│  └─────────────────────────────────────┘    │
│                    │                        │
│  ┌─────────────────────────────────────┐    │
│  │  Template Cache (模板实例级)         │    │
│  │  key: (generic_id, concrete_types)  │    │
│  │  value: 单态化后的 HirFunction       │    │
│  └─────────────────────────────────────┘    │
│                    │                        │
│  ┌─────────────────────────────────────┐    │
│  │  Object Cache (目标文件级)            │    │
│  │  key: module_hash                   │    │
│  │  value: .o 文件路径                  │    │
│  └─────────────────────────────────────┘    │
└─────────────────────────────────────────────┘
```

---

## 2. 模块缓存

### 2.1 缓存键

```python
@dataclass
class ModuleCacheKey:
    source_hash: str          # SHA256 of source file content
    cyc_version: str          # 编译器版本
    dep_hashes: frozenset[tuple[str, str]]  # (dep_name, dep_hash)
    compile_flags: tuple      # 编译选项
```

### 2.2 缓存值

```python
@dataclass
class ModuleCacheValue:
    hir_module: HirModule       # 语义分析后的 HIR
    mir_module: MirModule | None # lowering 后的 MIR
    exported_symbols: dict[str, HirNode]  # public 符号
    dependencies: list[str]     # 直接依赖模块名
```

### 2.3 缓存存储

- 本地文件系统：`~/.cache/cyc/modules/<hash>.pickle`
- 或 SQLite 数据库（更高效）
- 内存热缓存：最近使用的 N 个模块保持在内存中

### 2.4 失效条件

下列任一条件触发模块重编译：
1. 源文件内容变化（`source_hash` 变化）
2. 任一直接依赖的 `dep_hash` 变化
3. 编译器版本变化
4. 编译选项变化

---

## 3. 模板实例缓存

### 3.1 缓存键

```python
@dataclass
class TemplateCacheKey:
    generic_id: str             # 泛型函数/类的唯一标识 (module::name)
    concrete_types: tuple[HirType, ...]  # 具体类型参数
```

### 3.2 缓存值

```python
@dataclass
class TemplateCacheValue:
    instantiated: HirFunction | HirClass  # 单态化后的实体
    mir: MirFunction | None               # lowering 后的 MIR
```

### 3.3 生命周期

模板实例缓存与模块缓存绑定：
- 模块重编译时，该模块所有模板实例缓存失效
- 跨模块的模板实例化（如 `add(1, 2)` 在多个模块使用）共享缓存

---

## 4. 依赖图

### 4.1 图结构

```python
class DependencyGraph:
    # node → set of direct dependencies
    edges: dict[str, set[str]]
    
    # node → current hash
    versions: dict[str, str]
    
    # node → compilation status
    status: dict[str, Status]  # UNCOMPILED, COMPILED, DIRTY
```

### 4.2 脏传播

当模块 A 的源文件变化：
1. A 标记为 DIRTY
2. 遍历 `edges` 中所有依赖 A 的模块，递归标记为 DIRTY
3. 下次编译时，仅重编译 DIRTY 模块及其下游

### 4.3 导入时处理

```
遇到 import B:
  1. 查依赖图：B 是否已编译且 CLEAN？
     ├─ 是 → 使用缓存
     └─ 否 → 递归编译 B
  2. 将 A → B 加入依赖图
  3. 记录 B 的 hash 到 A 的缓存键
```

---

## 5. 增量编译流程

```
cyc compile main.cy
  │
  ├─[1] 解析 import 图：从 main.cy 出发，递归发现所有依赖
  │
  ├─[2] 对每个模块：
  │     ├─ 计算 source_hash
  │     ├─ 查模块缓存
  │     │   ├─ HIT & CLEAN → 跳过，使用缓存
  │     │   └─ MISS or DIRTY → [3]
  │     └─ 更新依赖图
  │
  ├─[3] 重编译 DIRTY 模块：
  │     ├─ Lex/Parse → CST
  │     ├─ HIR Build
  │     ├─ Semantic Analysis (各 pass)
  │     │   └─ 遇到模板调用 → 查/写模板实例缓存
  │     ├─ MIR Lowering
  │     ├─ 写模块缓存
  │     └─ LLVM Codegen → .o
  │
  ├─[4] 链接所有 .o + 运行时库 → 可执行文件
  │
  └─ 完成
```

---

## 6. 缓存管理器接口

```python
class CacheManager:
    def get_module(self, key: ModuleCacheKey) -> ModuleCacheValue | None: ...
    def put_module(self, key: ModuleCacheKey, val: ModuleCacheValue): ...
    def get_template(self, key: TemplateCacheKey) -> TemplateCacheValue | None: ...
    def put_template(self, key: TemplateCacheKey, val: TemplateCacheValue): ...
    def invalidate_module(self, module_name: str): ...
    def get_dep_graph(self) -> DependencyGraph: ...
    def clear(self): ...
```

---

## 7. 磁盘布局

```
~/.cache/cyc/
  modules/
    <hash_1>.pickle      # 编译后的 HirModule
    <hash_2>.pickle
  templates/
    <key_hash_1>.pickle  # 单态化实体
  objects/
    <module>.o           # LLVM 编译产物
  depgraph.pickle        # 依赖图持久化
  manifest.db            # SQLite: hash → metadata 映射
```
