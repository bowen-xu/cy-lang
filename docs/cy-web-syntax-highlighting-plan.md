# Cy Web 语法高亮实现计划

本文档记录 `web/` 学习页代码编辑器的语法高亮实现方案。目标是在不引入完整 LSP 的前提下，基于现有 ANTLR grammar 和 Python parser 提供可维护的基础高亮与当前文件语义高亮。

## 背景

当前 `web/src/components/app/AppCodeEditor.vue` 使用原生 `textarea` 实现编辑区。它支持编辑、行号和 dirty 状态，但不具备语法高亮、括号匹配、编辑器快捷键或语义 token 能力。

Cy 的语法定义位于：

- `cyc/grammar/definition/Cy.g4`
- `cyc/grammar/antlr/CyLexer.py`
- `cyc/grammar/antlr/CyParser.py`
- `cyc/grammar/antlr/CyVisitor.py`
- `cyc/grammar/definition/CyLexerBase.py`

`Cy.g4` 当前包含 Python lexer action，用于缩进、INDENT/DEDENT 和括号状态处理。因此现阶段不适合直接把同一份 grammar 生成 TypeScript lexer/parser 放到浏览器端运行。

## 目标

- 用 Monaco Editor 替换当前自制 `textarea` 编辑器。
- 使用 Monaco Monarch 提供基础词法高亮：
  - keyword
  - type keyword
  - builtin-like keyword
  - string
  - number
  - comment
  - operator
  - delimiter
- 使用后端 Python + ANTLR 对当前编辑器内容做句法解析。
- 基于 parse tree 建立当前文件符号表。
- 将符号表和 token 位置信息返回前端，用于 Monaco semantic tokens 或 decorations。
- 在不做 LSP 的情况下支持用户定义符号的基础语义高亮，例如：
  - `class Dog` 定义处和后续 `Dog` 使用处
  - `protocol P`
  - `type Alias = ...`
  - `def foo(...)`
- 解析失败时保留基础词法高亮，不阻塞编辑和运行。

## 非目标

- 不实现完整 LSP。
- 不实现跨文件跳转、引用查找、重命名、补全、hover 文档或 lint diagnostics。
- 不做跨文件全局索引。
- 不在前端手写 ad-hoc 符号扫描器。
- 不把完整 ANTLR parser 移植到浏览器端。
- 不把语义符号表塞进 Monarch tokenizer。Monarch 只负责词法层，语义层应通过 Monaco semantic tokens 或 decorations 实现。

## 设计原则

- `Cy.g4` 是语法来源，前端高亮不维护独立的关键字真相。
- Python 后端复用仓库已有 ANTLR 生成物，避免重复实现 parser。
- 前端只负责编辑器展示和异步请求，不承担语言解析职责。
- 语义高亮应是增强层，不能影响基础编辑、保存和运行。
- 请求应防抖，避免每次键入都触发高成本解析。
- 后端接口返回结构化 token，前端不解析 stderr 或非结构化文本。

## 总体架构

```text
Cy.g4
  |
  | existing ANTLR Python generation
  v
CyLexer.py / CyParser.py / CyVisitor.py
  |
  | backend parse current source
  v
Current-file symbol table
  |
  | /api/highlight
  v
Monaco Editor
  |-- Monarch: lexical highlighting
  `-- semantic tokens/decorations: parser-derived symbols
```

## 前端方案

### 编辑器

引入 Monaco Editor，并将 `AppCodeEditor.vue` 改造为 Monaco 封装组件。

建议依赖：

- `monaco-editor`
- `vite-plugin-monaco-editor` 可选；如果 Vite 集成简单，也可以先直接使用 Monaco ESM worker 配置。

组件职责：

- 接收 `modelValue`、`filename`、`dirty`。
- 创建 Monaco model。
- 注册 `cy` language。
- 注册 Monarch 基础高亮。
- 监听内容变化并触发 `update:modelValue`。
- 防抖调用 `/api/highlight`。
- 将后端返回的语义 token 应用到 Monaco。
- 在组件销毁时 dispose editor、model、provider/decorations。

### Monarch 基础高亮

Monarch 配置建议生成或半生成：

- 关键字和类型关键字从 `Cy.g4` 提取。
- 字符串、数字、注释、操作符规则按 `Cy.g4` lexer 规则映射。
- 生成文件命名为 `web/src/editor/cyMonarch.generated.ts`。

注意：Monarch 不做符号表，不识别用户定义类型的后续使用。

### 语义高亮显示

后端返回语义 token 后，前端有两个可选实现：

1. Monaco semantic tokens provider

   - 更符合 Monaco 的语言能力模型。
   - 适合 token 数量较多、未来可能扩展 token 类型。
   - 推荐作为正式方案。

2. Monaco decorations

   - 实现更直接。
   - 适合第一版验证后端 token 数据。
   - 后续可迁移到 semantic tokens。

建议第一版可以先用 decorations 验证链路，接口和数据结构按 semantic tokens 设计，避免返工。

## 后端方案

### 接口

新增开发期接口：

```text
POST /api/highlight
```

请求：

```json
{
  "source": "class Dog:\n    pass\n\nx = Dog()\n",
  "filename": "snippet.cy"
}
```

响应：

```json
{
  "status": "ok",
  "tokens": [
    {
      "line": 1,
      "column": 7,
      "length": 3,
      "type": "class",
      "modifiers": ["declaration"],
      "text": "Dog"
    },
    {
      "line": 4,
      "column": 5,
      "length": 3,
      "type": "class",
      "modifiers": [],
      "text": "Dog"
    }
  ],
  "symbols": [
    {
      "name": "Dog",
      "kind": "class",
      "line": 1,
      "column": 7
    }
  ],
  "errors": []
}
```

解析失败时：

```json
{
  "status": "partial",
  "tokens": [],
  "symbols": [],
  "errors": [
    {
      "line": 3,
      "column": 12,
      "message": "mismatched input ..."
    }
  ]
}
```

### Python 解析入口

建议新增模块：

```text
cyc/tools/highlight.py
```

职责：

- 从 stdin 读取 JSON。
- 使用 `InputStream`、`CyLexer`、`CommonTokenStream`、`CyParser` 解析 source。
- 使用 visitor/listener 遍历 parse tree。
- 建立当前文件符号表。
- 返回 JSON。

`web/vite.config.ts` 的开发接口通过 `spawn` 调用：

```text
python -m cyc.tools.highlight
```

环境变量：

```text
PYTHONPATH=<projectRoot>
```

### 符号表范围

第一阶段只建立当前文件符号表。

建议支持：

- class declaration
- protocol declaration
- type alias declaration
- top-level function declaration
- nested function declaration 可选
- associated type declaration 可选

符号 kind 建议：

```text
class
protocol
typeAlias
function
associatedType
```

语义 token 类型建议映射到 Monaco 标准 token：

```text
class        -> class
protocol     -> interface
typeAlias    -> type
function     -> function
associatedType -> typeParameter 或 type
```

### 使用处识别

后端可以基于 parse tree 识别使用处，而不是前端扫描文本。

第一阶段可覆盖：

- `type_primary`
- `type_alias_type_primary`
- `atom` 中的 class constructor / generic constructor
- `class_match_pattern`
- call expression 的 callee 名称
- decorator name

对于无法可靠判断的 `NAME`，不做语义高亮，避免误报。

## 与 LSP 的关系

本方案不是 LSP。

它只提供当前文件内的解析和高亮信息：

- 没有长连接。
- 没有 workspace。
- 没有跨文件索引。
- 没有增量同步协议。
- 没有补全、跳转、重命名。

未来如果语言稳定，可以把 `cyc.tools.highlight` 中的 parser、symbol table 和 semantic token 逻辑迁移或复用到 LSP server 中。

## 与 Monarch 的关系

Monarch 负责基础词法高亮。ANTLR 后端返回的符号表不直接进入 Monarch。

原因：

- Monarch 是 tokenizer，主要基于正则和有限状态。
- 用户定义 class/function/type 的后续使用属于语义信息。
- Monaco 提供 semantic tokens 和 decorations 来承载语义高亮。

因此最终效果是两层叠加：

```text
Monarch lexical tokens
  + backend semantic tokens
  = editor highlighting
```

## 实施步骤

### 阶段一：Monaco 接入

- 安装 Monaco 依赖。
- 将 `AppCodeEditor.vue` 改造为 Monaco 封装。
- 保留现有 props、events 和 actions slot。
- 确保运行、保存、恢复默认功能不受影响。
- 保持编辑器高度适配当前固定右栏布局。

### 阶段二：基础 Monarch 高亮

- 新增 `web/src/editor/registerCyLanguage.ts`。
- 新增 `web/src/editor/cyMonarch.generated.ts`。
- 先手动生成一版，随后补生成脚本。
- 支持 keyword、type keyword、literal、string、number、comment、operator。

### 阶段三：后端解析接口

- 新增 `cyc/tools/highlight.py`。
- 新增 `/api/highlight` Vite dev middleware。
- 接口返回 tokens、symbols、errors。
- 解析失败返回 `partial`，不能让前端报错中断。

### 阶段四：符号表与语义 token

- 实现 parse tree visitor/listener。
- 提取声明符号。
- 识别部分使用处。
- 前端通过 Monaco decorations 或 semantic token provider 应用语义高亮。
- 防抖请求，建议 300-500ms。
- 内容版本不一致时丢弃过期响应。

### 阶段五：生成与维护

- 增加脚本从 `Cy.g4` 提取 keyword/type keyword。
- 构建前自动生成基础高亮配置。
- 文档说明 generated 文件不要手工修改。

## 风险与对策

### 解析性能

风险：用户输入频繁导致后端 parse 请求过多。

对策：

- 前端防抖。
- 内容未变化不请求。
- 过期响应丢弃。
- 后端限制 source 大小。

### 输入不完整

风险：用户正在输入半截代码时 parser 报错。

对策：

- 基础 Monarch 始终可用。
- 后端返回 `partial`。
- 保留上一次成功语义 token 可选，但需要标记 stale；第一版可以直接清空语义 token。

### 语义误报

风险：当前文件符号表无法处理跨文件、作用域遮蔽、同名变量。

对策：

- 第一阶段只高亮 parse tree 中明确的类型/声明位置。
- 不确定的 `NAME` 不高亮。
- 不承诺完整语义分析。

### Monaco 体积

风险：Monaco 增加前端 bundle 体积。

对策：

- 使用 worker 按需配置。
- 后续可将 Monaco 所在学习页做路由级懒加载。
- 如果体积不可接受，再评估 CodeMirror 6。

## 验收标准

- 学习页编辑器使用 Monaco。
- `.cy` 代码具备基础词法高亮。
- `class Dog` 的定义处和明确使用处可以语义高亮。
- `def foo`、`protocol P`、`type Alias` 的定义处可以语义高亮。
- 解析失败不影响编辑、保存和运行。
- `npm run typecheck` 通过。
- `npm run build` 通过。
- 修改 `Cy.g4` 的关键字后，可以通过生成脚本同步基础高亮配置。

