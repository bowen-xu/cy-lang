# Cy Web 语法高亮实现机制

本文档记录 `web/` 学习页代码编辑器的当前语法高亮机制。它对应实现代码，而不是早期方案草案。

## 目标

- 使用 Monaco Editor 提供正式编辑体验。
- 基础词法高亮从 `cyc/grammar/definition/Cy.g4` 生成，避免前端维护另一份关键字真相。
- 用户定义符号高亮由后端 Python + ANTLR 解析当前文件后返回。
- 不引入完整 LSP，不做跨文件索引、跳转、补全或 linting。
- Monaco 采用最小可行引入方式，避免把内置语言、额外 worker 和完整包入口一起打进 bundle。

## 整体链路

```text
cyc/grammar/definition/Cy.g4
  |
  | npm run generate:highlight
  v
web/src/editor/cyMonarch.generated.ts
  |
  | registerCyLanguage()
  v
Monaco Monarch lexical highlighting

current editor source
  |
  | POST /api/highlight
  v
python -m cyc.tools.highlight
  |
  | CyLexer / CyParser / parse tree listener
  v
current-file symbols and semantic tokens
  |
  v
Monaco decorations overlay
```

## Monaco 最小体积引入

当前不要从 `monaco-editor` 包根入口引入：

```ts
import * as monaco from 'monaco-editor';
```

包根入口会带入 Monaco 的大量默认语言贡献和多类 worker，构建产物会出现额外的 language chunks、`ts.worker`、`css.worker`、`html.worker` 等文件。

当前实现只引入编辑器核心 API 和 editor worker：

```ts
import * as monaco from 'monaco-editor/esm/vs/editor/editor.api';
import EditorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker';
```

对应文件：

- `web/src/editor/registerCyLanguage.ts`
- `web/src/components/app/AppCodeEditor.vue`
- `web/src/editor/cyMonarch.generated.ts`

`web/tsconfig.json` 为 ESM 子路径补了类型映射：

```json
{
  "paths": {
    "monaco-editor/esm/vs/editor/editor.api": [
      "node_modules/monaco-editor/esm/vs/editor/editor.api.d.ts"
    ]
  }
}
```

`registerCyLanguage()` 中通过 `MonacoEnvironment.getWorker` 显式绑定 editor worker。这样 Cy 编辑器只需要 Monaco 核心编辑能力，不加载 Monaco 内置语言服务。

当前构建结果仍会有一个较大的主 chunk，因为 Monaco editor core 本身体积不小；但已经避免了包根入口带来的额外语言和 worker。后续如果还要继续拆包，可以把学习页或编辑器组件做路由级懒加载。

## Monarch 基础高亮生成

生成脚本：

```text
web/tools/generate-cy-monarch.mjs
```

输入：

```text
cyc/grammar/definition/Cy.g4
```

输出：

```text
web/src/editor/cyMonarch.generated.ts
```

脚本从 grammar 中提取：

- declaration keywords
- operator keywords
- builtin-like keywords
- primitive type keywords
- language literals

并生成 Monaco Monarch 配置，覆盖：

- keyword
- type
- literal
- string
- number
- comment
- operator
- delimiter

生成文件头部带有 `Do not edit by hand`。修改 `Cy.g4` 后，应运行：

```bash
cd web
npm run generate:highlight
```

`web/package.json` 中 `prebuild` 已经自动执行该生成步骤，因此正式构建前会同步一次生成文件。

## Cy 语言注册

语言注册入口：

```text
web/src/editor/registerCyLanguage.ts
```

职责：

- 注册 Monaco language id：`cy`
- 绑定 `.cy` 扩展名和 `Cy` alias
- 注册生成出的 Monarch tokenizer
- 配置注释、括号、自动补全括号、folding
- 定义 `cy-dark` 主题
- 配置 Monaco editor worker

该函数带有 `registered` guard，避免组件多次挂载时重复注册语言和主题。

## 后端语义高亮

后端解析入口：

```text
cyc/tools/highlight.py
```

调用方式：

```bash
python -m cyc.tools.highlight
```

该模块从 stdin 读取 JSON：

```json
{
  "source": "class Dog:\n    pass\n",
  "filename": "snippet.cy"
}
```

实现机制：

- 使用 `antlr4.InputStream` 读取当前编辑器内容。
- 使用 `CyLexer`、`CommonTokenStream`、`CyParser` 解析 `module()`。
- 使用 `CollectingErrorListener` 收集 lexer/parser 错误。
- 使用 `SymbolDeclarationListener` 从 parse tree 中提取声明符号。
- 使用 `SymbolUseListener` 基于 parse tree 标记明确的符号使用处。
- 返回 `tokens`、`symbols`、`errors` 和 `status`。

当前支持的声明类型：

- `class`
- `protocol`
- `def`
- top-level type alias
- type alias
- associated type

当前支持的使用处来自 parser context，不做前端文本扫描，也不做正则式轻量符号扫描。对于无法可靠判断的 `NAME`，不做语义高亮，避免误报。

解析失败时返回：

```json
{
  "status": "partial",
  "tokens": [],
  "symbols": [],
  "errors": []
}
```

基础 Monarch 高亮仍然可用，编辑、保存和运行不被语义解析失败阻塞。

## Vite 开发接口

开发期接口位于：

```text
web/vite.config.ts
```

接口：

```text
POST /api/highlight
```

Vite middleware 调用：

```text
python -m cyc.tools.highlight
```

执行目录为仓库根目录，并设置：

```text
PYTHONPATH=<projectRoot>
```

这样 Python 端可以导入 `cyc.grammar.antlr.*`。

## 前端编辑器叠加语义高亮

编辑器组件：

```text
web/src/components/app/AppCodeEditor.vue
```

职责：

- 创建 Monaco model 和 editor。
- 保持原有 `modelValue` / `update:modelValue` 数据流。
- 防抖调用 `fetchCyHighlight()`。
- 使用 `highlightRequestId` 丢弃过期响应。
- 使用 Monaco decorations 将后端 token 叠加到编辑器中。
- 在组件卸载时 dispose editor、model、decorations 和 listener。

API 封装：

```text
web/src/api/learn.ts
```

类型定义：

```text
web/src/types/learn.ts
```

当前使用 decorations 而不是完整 semantic token provider，是为了让第一版实现更直接，同时保留后端结构化 token 数据。后续如果 token 数量明显增加，可以迁移为 Monaco semantic tokens provider。

## 当前边界

- 不是 LSP。
- 只分析当前编辑器内容。
- 不支持跨文件符号索引。
- 不支持跳转、补全、重命名、引用查找。
- 不做复杂作用域遮蔽分析。
- 不把语义符号表塞进 Monarch tokenizer。
- Monaco core 仍然较大；当前优化目标是避免全量包入口和无关语言服务。

## 验证命令

生成基础高亮：

```bash
cd web
npm run generate:highlight
```

类型检查：

```bash
cd web
npm run typecheck
```

生产构建：

```bash
cd web
npm run build
```

后端解析样例：

```bash
printf '%s' '{"source":"class Dog:\n    pass\n\ndef make() -> Dog:\n    return Dog()\n","filename":"snippet.cy"}' | python -m cyc.tools.highlight
```

预期结果中应包含 `Dog` 的 declaration token 和后续 use token。
