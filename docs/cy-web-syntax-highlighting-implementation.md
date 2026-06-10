# Cy Web 语法高亮实现机制

本文档记录 `web/` 学习页当前代码高亮机制。它对应现有实现，而不是早期方案草案。

## 目标

- 使用 Monaco Editor 提供正式编辑体验。
- 基础词法高亮从 `cyc/grammar/definition/Cy.g4` 生成，避免前端维护另一份关键字真相。
- 用户定义符号高亮由后端 Python + ANTLR 解析当前代码后返回。
- Markdown 文档中的 `cy` code fence 复用同一套词法 token、语义 token 和主题色。
- 不引入完整 LSP，不做跨文件索引、跳转、补全或 linting。
- 保持当前项目约束：Monaco 使用包根入口。

## Monaco 引入方式

当前按项目要求保留：

```ts
import * as monaco from 'monaco-editor';
```

`registerCyLanguage.ts` 仍显式配置 editor worker：

```ts
import EditorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker';
```

这样能保持现有代码写法和类型使用方式稳定。若后续要继续优化 Monaco bundle 体积，应作为单独任务处理，不在语法高亮机制中隐式改变入口。

## 整体链路

```text
cyc/grammar/definition/Cy.g4
  |
  | npm run generate:highlight
  v
web/src/editor/cyMonarch.generated.ts
  |-- Monaco Monarch lexical highlighting
  `-- Markdown snippet lexical highlighting

web/src/editor/cyCodeTheme.ts
  |-- Monaco defineTheme
  `-- Markdown code CSS variables

current editor source
  |
  | POST /api/highlight
  v
python -m cyc.tools.highlight
  |
  v
Monaco semantic decorations

Markdown ```cy fenced block
  |
  | /api/examples load phase
  v
python -m cyc.tools.highlight
  |
  v
Markdown static HTML spans + semantic overlay
```

## 统一主题

主题源：

```text
web/src/editor/cyCodeTheme.ts
```

颜色参考用户导出的 VS Code Dark Modern 配色 `color.jsonc` 中的 `tokenColors`：

- `keyword`: `#569CD6`
- `keyword.control`: `#C586C0`
- `function`: `#DCDCAA`
- `class` / `type` / `interface`: `#4EC9B0`
- `variable` / `identifier`: `#9CDCFE`
- `string`: `#CE9178`
- `number`: `#B5CEA8`
- `comment`: `#6A9955`
- `operator`: `#D4D4D4`

Monaco theme 和 Markdown CSS 都从 `cyCodeTheme.ts` 读取颜色。新增 token 类型时，应先扩展 `cyCodeTheme.ts`，再分别映射到 Monaco rules 和 Markdown CSS class。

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

脚本从 grammar 中提取或派生：

- declaration keywords
- control keywords
- operator keywords
- builtin-like keywords
- primitive type keywords
- type constructor keywords
- language literals
- operators

生成的 Monarch 配置覆盖：

- `keyword`
- `keyword.control`
- `keyword.operator`
- `support.function`
- `type`
- `constant.language`
- `identifier`
- `string`
- `number`
- `comment`
- `operator`
- `delimiter`

生成文件头部带有 `Do not edit by hand`。修改 `Cy.g4` 或生成规则后，应运行：

```bash
cd web
npm run generate:highlight
```

`web/package.json` 中 `prebuild` 会自动执行该生成步骤，因此正式构建前会同步一次生成文件。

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
- 使用 `cyCodeTheme.ts` 定义 `cy-dark` 主题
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
  "source": "from animals import Dog\n",
  "filename": "snippet.cy",
  "files": [
    {
      "path": "animals.cy",
      "source": "class Dog:\n    pass\n"
    }
  ]
}
```

实现机制：

- 使用 `antlr4.InputStream` 读取当前代码内容。
- 使用 `CyLexer`、`CommonTokenStream`、`CyParser` 解析 `module()`。
- 使用 `CollectingErrorListener` 收集 lexer/parser 错误。
- 使用 `SymbolDeclarationListener` 从 parse tree 中提取声明符号。
- 使用 `SymbolUseListener` 基于 parse tree 标记明确的符号使用处。
- 当请求包含 `files` 时，后端会先为这些文件建立 module symbol index；`from module import name` 会据此把 module 名标记为 `module`，并按被导入声明的实际类型把 import item 标记为 `function`、`class`、`interface` 或 `type`。
- 返回 `tokens`、`symbols`、`errors` 和 `status`。

当前支持的声明类型：

- `class`
- `protocol`
- `def`
- top-level type alias
- type alias
- associated type

当前支持的使用处来自 parser context，不做前端文本扫描，也不做正则式轻量符号扫描。对于无法可靠判断的 `NAME`，不做语义高亮，避免误报。

全局内建符号入口：

```text
cyc/hir/builtin_symbols.py
```

这份 metadata 被名称解析和高亮工具共享，用于管理每个 module scope 中天然存在的名称，例如：

- builtin function：`print`、`len`、`isinstance`、`hasattr`、`alloc`、`dealloc`
- builtin class：`range`、`Exception`、`ValueError`、`StopIteration`
- builtin type：`int64`、`float64`、`bool`、`str`、`list`、`dict`、`tuple`、`variant`

`int64` 这类 primitive/type constructor 在基础高亮层也会从 `Cy.g4` 和生成脚本进入 `cyTypeKeywords`，因此即使语义解析失败，也会有 type 颜色。`print/range/len` 这类全局 builtin 不从 grammar 推导；它们由后端在明确 parser context 中标记为 semantic token，例如调用位置的 builtin function 和类型/构造位置的 builtin class/type。

异常类型也走同一条 builtin class 语义通道。`except ValueError as err` 中第一个 `NAME`、`raise ValueError` 中直接抛出的异常名，以及 `raise ValueError("...")` 中的构造调用都会被标记为 builtin class；`as err` 的绑定名不会被误标记。

解析失败时返回 `partial`，并尽量附带错误信息。基础词法高亮仍然可用，编辑、保存、运行和文档渲染不被语义解析失败阻塞。

## Vite 开发接口

开发期接口位于：

```text
web/vite.config.ts
```

接口：

```text
GET /api/examples
GET /api/examples/:exampleId
GET /api/examples/:exampleId/highlights
POST /api/highlight
```

`POST /api/highlight` 用于当前编辑器内容的语义高亮。

`GET /api/examples` 只读取 `web/examples/learn.index.json`，返回学习目录需要的轻量元数据，不读取所有 Markdown 文件，也不运行 Python 高亮。

`GET /api/examples/:exampleId` 只加载当前 lesson 对应的 Markdown 和 `.cy` 示例源码。服务端基于 Markdown 和源码文件的 mtime/size 做内存缓存。

`GET /api/examples/:exampleId/highlights` 懒加载当前 lesson 的 Markdown code fence 语义高亮。该接口只扫描当前 Markdown，多个 `cy` fenced code block 会并行调用 `python -m cyc.tools.highlight`，并基于 Markdown 文件 mtime/size 缓存结果。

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
- 语义 decoration 的颜色通过 `cyCodeTheme.ts` 暴露的 CSS variables 获取。
- 在组件卸载时 dispose editor、model、decorations 和 listener。

当前使用 decorations 而不是完整 semantic token provider，是为了让第一版实现更直接，同时保留后端结构化 token 数据。后续如果 token 数量明显增加，可以迁移为 Monaco semantic tokens provider。

## Markdown 代码块高亮

Markdown 渲染组件：

```text
web/src/components/app/AppMarkdown.vue
```

静态 snippet highlighter：

```text
web/src/editor/highlightCySnippet.ts
```

职责分工：

- `AppMarkdown.vue` 只负责 Markdown block 解析、fenced code block 识别和 HTML 组装。
- `highlightCySnippet.ts` 使用 `cyMonarch.generated.ts` 的 token lists 做基础词法扫描。
- `highlightCySnippet.ts` 接收可选后端 semantic tokens，并在位置和长度完全匹配时覆盖基础 token kind。
- Markdown code block 的颜色通过 `cyCodeTheme.ts` 暴露的 CSS variables 获取。

`LessonExample` 中的相关字段：

```ts
interface LessonCodeFenceHighlight {
  index: number;
  language: 'cy';
  status: 'ok' | 'partial';
  tokens: HighlightToken[];
  errors: HighlightError[];
}
```

`index` 按 Markdown 文档中所有 fenced code block 的顺序从 `0` 计数。非 `cy` code fence 也参与计数，确保前后端定位稳定。

生产 fallback loader 无法运行 Python，因此 `web/src/utils/fallbackExamples.ts` 会返回 `codeFenceHighlights: []`。这种情况下 Markdown `cy` code block 仍保留基础词法高亮。fallback 路径同样先从 `learn.index.json` 返回轻量目录，只有当前 lesson 需要展示时才动态加载对应 Markdown 和 `.cy` 源码。
