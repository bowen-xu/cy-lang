> **语言 / Language**: [English](hir.md) · **简体中文**

# 高层 IR (HIR) 规范

## 1. 设计目标

HIR 是 CST 与 MIR 之间的中间表示，核心特性：

- **Python 类层次**：每个语法结构对应一个 `HirNode` 子类
- **In-place 演变**：节点从「未解析」状态逐步填充为「已解析」状态
- **树形结构**：父子关系、作用域链均可通过节点引用遍历
- **可序列化**：支持 pickle/JSON 序列化，用于缓存

---

## 2. 节点层次

```
HirNode (抽象基类)
  ├── HirModule              # 模块
  ├── HirStatement           # 语句基类
  │     ├── HirVarDecl       # 变量声明/定义
  │     ├── HirAssign        # 赋值语句
  │     ├── HirReturn        # return
  │     ├── HirExprStmt      # 表达式语句
  │     ├── HirIf            # if/elif/else
  │     ├── HirWhile         # while
  │     ├── HirFor           # for
  │     ├── HirTry           # try/except
  │     ├── HirRaise         # raise
  │     ├── HirImport        # import
  │     ├── HirPass          # pass
  │     ├── HirBreak         # break
  │     └── HirContinue      # continue
  ├── HirExpression          # 表达式基类
  │     ├── HirLiteral       # 字面量
  │     ├── HirNameRef       # 名字引用
  │     ├── HirBinOp         # 二元运算
  │     ├── HirUnaryOp       # 一元运算
  │     ├── HirCall          # 函数调用
  │     ├── HirSubscript     # a[index]
  │     ├── HirSlice         # a:b:c
  │     ├── HirAttr          # a.b 属性访问
  │     ├── HirTernary       # x if cond else y
  │     ├── HirLambda        # lambda
  │     ├── HirListLiteral   # [ ... ]
  │     ├── HirTupleLiteral  # ( ... )
  │     ├── HirDictLiteral   # { k:v, ... }
  │     ├── HirSetLiteral    # { v, ... }
  │     ├── HirRefExpr       # ref(x)
  │     ├── HirCrefExpr      # cref(x)
  │     ├── HirNewExpr       # new Type()
  │     └── HirMoveExpr      # (reserved)
  ├── HirFunction            # 函数定义
  ├── HirClass               # 类定义
  ├── HirType                # 类型表达 (基类)
  │     ├── HirPrimitiveType           # int8..int64, uint8..uint64, float32/64, bool, NoneType, void
  │     ├── HirRefType                 # ref[T]
  │     │     └── HirPtrType           # ptr[T]（无所有权可空类型化裸指针）
  │     ├── HirCrefType                # cref[T]
  │     ├── HirUrefType                # uref
  │     ├── HirVrefType                # vref[T]
  │     ├── HirConstType               # const[T]
  │     ├── HirTypeObjectType          # type[T]
  │     ├── HirFuncType                # function type
  │     ├── HirTupleType               # tuple[T1, T2]
  │     ├── HirArrayType               # array[T, N]
  │     ├── HirArrayIteratorType       # array[T, N] 内建迭代器
  │     ├── HirTupleIteratorType       # tuple[...] 内建迭代器
  │     ├── HirVariantType             # variant[A, B]
  │     ├── HirUnionType               # A | B（约束上下文）
  │     ├── HirAssociatedTypeRef       # Self.Item
  │     ├── HirConstrainedProtocolType # Protocol[Item = T]
  │     ├── HirGenericClassType        # Class[T, ...]（含 std list/dict/set/视图/迭代器）
  │     └── HirUnresolvedType          # 未解析类型名（纯粹名称节点）
  └── HirScope               # 作用域 (非 AST 节点, 语义分析用)
```

---

## 3. 关键节点定义

### 3.1 HirModule

```python
@dataclass
class HirModule(HirNode):
    name: str                              # 模块名
    source_file: str                       # 源文件路径
    imports: list[HirImport]               # import 语句
    declarations: list[HirNode]            # 顶层声明（函数/类/变量/常量）
    scope: HirScope | None = None          # 模块作用域（解析后填充）
```

### 3.2 HirFunction

```python
@dataclass
class HirFunction(HirNode):
    name: str
    generic_params: list[HirGenericParam]  # [T, U: Comparable, ...]
    params: list[HirVarDecl]
    return_type: HirType | None            # None = 省略 → 返回 NoneType
    body: list[HirStatement]
    scope: HirScope | None = None
    # 以下为语义分析阶段填充
    is_template: bool = True               # 是否仍为模板（未单态化）
    captured_vars: list[HirVarDecl] = field(default_factory=list)  # 闭包捕获
```

### 3.3 HirVarDecl

```python
@dataclass
class HirVarDecl(HirNode):
    name: str
    type_annotation: HirType | None        # 类型约束
    initializer: HirExpression | None      # 初始化表达式
    is_const: bool = False                 # const[T]
    is_nonlocal: bool = False
    is_global: bool = False
    # 解析后填充
    resolved_type: HirType | None = None   # 推断出的具体类型
    scope_level: int = 0                   # 作用域层级
```

### 3.4 HirLiteral

```python
@dataclass
class HirLiteral(HirExpression):
    value: int | float | str | bool | None
    kind: LiteralKind                      # INT, FLOAT, STR, BOOL, NONE
    suffix: str | None = None              # 无（已删除后缀语法）
    resolved_type: HirType | None = None   # 推断结果
```

### 3.5 HirCall

```python
@dataclass
class HirCall(HirExpression):
    callee: HirExpression                  # 函数名引用或表达式
    args: list[HirExpression]
    # 解析后填充
    resolved_func: HirFunction | None = None
    concrete_types: list[HirType] | None = None  # 单态化类型参数
    instantiated_func: HirFunction | None = None # 单态化后的函数
```

---

## 4. 类型系统表示

### 4.1 两态解析

```
Unresolved → Resolved 的 in-place 转换：

HirUnresolvedType("int64")
    │
    │  Name Resolution
    ▼
HirPrimitiveType(kind=INT64)

HirUnresolvedType("MyClass")
    │
    │  Name Resolution (找到类定义)
    ▼
引用指向 HirClass 节点
```

### 4.2 类型节点

```python
@dataclass
class HirPrimitiveType(HirType):
    kind: PrimitiveKind   # INT8..INT64, UINT8..UINT64, FLOAT32, FLOAT64, BOOL, NONETYPE, VOID

@dataclass
class HirRefType(HirType):
    inner: HirType        # ref[inner]

@dataclass
class HirPtrType(HirRefType):
    inner: HirType        # ptr[inner]（无所有权可空类型化裸指针）

@dataclass
class HirVariantType(HirType):
    members: list[HirType]  # variant[A, B, C]

@dataclass
class HirUnionType(HirType):  # 约束上下文中的 A | B
    members: list[HirType]

@dataclass
class HirArrayType(HirType):
    inner: HirType
    size: HirNode | int | str | None = None

@dataclass
class HirArrayIteratorType(HirType):
    inner: HirType
    array_size: int
    is_storage: bool = False

@dataclass
class HirTupleIteratorType(HirType):
    elements: tuple[HirType, ...]
    value_type: HirType
    is_storage: bool = False

@dataclass
class HirGenericClassType(HirType):
    name: str
    type_args: list[HirType]
```

> **标准库类型与 `ilist[T]` 说明**：`str`、`slice`、`list[T]`、`dict[K, V]`、`set[T]`、字典视图及对应迭代器均为从 `stdlib/std.cylib` 加载的普通 `HirClass` 定义（通过 `HirUnresolvedType` / `HirGenericClassType` 引用），编译器不再设专用容器或原始字符串 HIR 类型节点。参数位专用的 `ilist[T]` 会解析为 `HirParam(type_annotation=HirGenericClassType("list", [T]), literal_list_only=True)`，并在 `.cylib`/`.cyi` 中完整往返持久化。

---

## 5. 作用域表示

### 5.1 HirScope

```python
@dataclass
class HirScope:
    parent: HirScope | None              # 外层作用域
    kind: ScopeKind                      # MODULE, FUNCTION, CLASS, BLOCK
    symbols: dict[str, HirNode]          # 名字 → 定义节点
    owner: HirNode | None                # 所属的函数/类/模块
```

### 5.2 作用域层级

```
ModuleScope
  ├── FunctionScope (每个函数)
  │     ├── BlockScope (if/while/for 体)
  │     └── BlockScope
  ├── ClassScope (每个类)
  │     └── FunctionScope (方法)
  └── ...
```

---

## 6. 语义分析 Pass 的输出

分析完成后，每个 HIR 节点应满足：

| 节点 | 必须填充的字段 |
|------|---------------|
| HirVarDecl | `resolved_type`, `scope_level` |
| HirLiteral | `resolved_type` |
| HirCall | `resolved_func`, `concrete_types`, `instantiated_func` |
| HirNameRef | `resolved_def`（指向定义节点） |
| HirUnresolvedType | 替换为对应的 `HirType` 子类 |
| HirFunction | `captured_vars`（如有闭包） |
| HirVariantType | `vtable`（虚函数表） |

---

## 7. 示例：HIR 转换过程

源文件：
```python
x = 42
y: float64 = x + 1.5
```

**初始 HIR（未解析）**:
```
HirModule
  ├── HirVarDecl(name="x", type=null, init=HirLiteral(42))
  │     resolved_type: null
  └── HirVarDecl(name="y", type=HirUnresolvedType("float64"),
                  init=HirBinOp(op='+',
                    left=HirNameRef("x"),      # unresolved
                    right=HirLiteral(1.5)))
        resolved_type: null
```

**解析后 HIR**:
```
HirModule
  ├── HirVarDecl(name="x", type=null, init=HirLiteral(42))
  │     resolved_type: HirPrimitiveType(INT64)
  └── HirVarDecl(name="y", type=HirPrimitiveType(FLOAT64),
                  init=HirBinOp(op='+',
                    left=HirNameRef("x")→resolved_def=上面的 x,
                    right=HirLiteral(1.5, type=FLOAT64)))
        resolved_type: HirPrimitiveType(FLOAT64)  # int64 + float64 → error!
```
