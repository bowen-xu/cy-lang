# Cy Web 代码高亮统一计划

本文档记录 Cy 网站学习页的代码高亮统一方案。目标是让右侧 Monaco 编辑器和 Markdown 文档中的 `cy` 代码块拥有一致的视觉风格，并复用后端 ANTLR 解析结果提供 class/function/type 等语义高亮。

## 参考文档

- `docs/cy-web-implementation-plan.md`：Cy 网站整体实现计划。
- `docs/cy-web-syntax-highlighting-implementation.md`：当前编辑器语法高亮实现机制。
- `cyc/grammar/definition/Cy.g4`：Cy 语法定义，是基础词法高亮 token 列表的来源。
- `cyc/tools/highlight.py`：后端 ANTLR 语义高亮入口。
- `web/tools/generate-cy-monarch.mjs`：从 `Cy.g4` 生成前端 Monarch token 配置。
- `web/src/editor/registerCyLanguage.ts`：Monaco 语言注册与主题定义。
- `web/src/components/app/AppMarkdown.vue`：Markdown 文档渲染入口。

## 背景

当前 `web/` 中存在两条代码展示路径：

- Monaco 编辑器：使用 Monarch 做基础词法高亮，并通过 `/api/highlight` 调用后端 ANTLR 解析结果叠加语义 decorations。
- Markdown 文档代码块：在 Markdown 渲染组件中识别 fenced code block，并渲染为静态 HTML。

这两条路径不应该共享渲染器。Monaco 适合编辑器，Markdown 代码块适合轻量 HTML。但是它们应该共享：

- 从 `Cy.g4` 生成的 token 信息。
- 统一的 VS Code Dark Modern 风格颜色表。
- 同一套后端 ANTLR 语义 token 类型。

## 目标

- 使用接近 VS Code Dark Modern 默认代码高亮的配色。
- 保持用户要求的 Monaco 引入方式：

```ts
import * as monaco from 'monaco-editor';
```

- Monaco 编辑器和 Markdown `cy` 代码块共享同一份 Cy token 颜色定义。
- Markdown `cy` 代码块支持基础词法高亮，且不依赖通用 Markdown highlighter 是否认识 `cy`。
- Markdown `cy` 代码块支持后端 ANTLR 语义高亮，至少覆盖：
  - `class`
  - `protocol` / interface-like symbol
  - `typealias`
  - associated type
  - `def` function
- 用户定义 class 名称在后续使用处也应由后端语义 token 决定是否高亮。
- `AppMarkdown.vue` 只保留 Markdown 渲染职责，不内联 Cy tokenizer 细节。
- 保持方案可维护：语法变化优先从 `Cy.g4` 和后端解析链路传播，不在前端写轻量符号扫描。

## 非目标

- 不实现完整 LSP。
- 不实现跳转、补全、hover 文档、跨文件索引或 linting。
- 不把 Markdown 代码块渲染成 Monaco readonly editor。
- 不在前端用正则或轻量扫描建立符号表。
- 不为 Markdown 高亮引入另一套与 Monaco 无关的 Cy 语法定义。

## 总体架构

```text
cyc/grammar/definition/Cy.g4
  |
  | web/tools/generate-cy-monarch.mjs
  v
web/src/editor/cyMonarch.generated.ts
  |-- Monaco Monarch lexical highlighting
  `-- Markdown snippet lexical highlighter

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
semantic token metadata
  |
  v
Markdown HTML spans + semantic overlay
```

## 模块职责

### `web/src/editor/cyCodeTheme.ts`

新增统一主题源，保存 Cy 代码高亮颜色。

职责：

- 导出 token 颜色常量。
- 导出可用于 Markdown 容器的 CSS variables 映射。
- 作为 Monaco theme 和 Markdown code block 的唯一颜色来源。

建议 token 分类：

```ts
export const cyCodeTheme = {
  background: '#1f1f1f',
  foreground: '#d4d4d4',
  comment: '#6a9955',
  string: '#ce9178',
  number: '#b5cea8',
  keyword: '#569cd6',
  operator: '#d4d4d4',
  delimiter: '#d4d4d4',
  type: '#4ec9b0',
  class: '#4ec9b0',
  interface: '#4ec9b0',
  function: '#dcdcaa',
  builtin: '#4ec9b0',
  literal: '#569cd6',
  identifier: '#d4d4d4'
} as const;
```

### `web/src/editor/registerCyLanguage.ts`

继续负责 Monaco 语言注册。

职责：

- 注册 `cy` language id。
- 注册 `cyMonarchLanguage`。
- 注册注释、括号、自动补全括号、folding 等 Monaco language configuration。
- 使用 `cyCodeTheme` 定义 Monaco theme。
- 保持 `import * as monaco from 'monaco-editor';`。

不在该文件中处理 Markdown。

### `web/src/editor/highlightCySnippet.ts`

新增 Markdown/static snippet 专用 highlighter。

职责：

- 使用 `cyMonarch.generated.ts` 的 token lists 做基础词法扫描。
- 接收可选后端语义 tokens。
- 将基础 token 与语义 token 合并。
- 输出适合 Markdown 静态渲染的 escaped HTML。

建议接口：

```ts
export interface HighlightedSnippetToken {
  text: string;
  kind: string;
}

export interface SnippetSemanticToken {
  line: number;
  column: number;
  length: number;
  kind: string;
}

export function tokenizeCySnippet(source: string): HighlightedSnippetToken[];
export function renderCySnippetHtml(source: string, semanticTokens?: SnippetSemanticToken[]): string;
```

### `web/src/components/app/AppMarkdown.vue`

保留 Markdown 渲染职责。

职责：

- 解析 Markdown 文本。
- 识别 fenced code block。
- 对 `cy` code fence 调用 `renderCySnippetHtml(...)`。
- 对其它语言 code fence 做 escaped plain rendering。
- 接收并按 fence index 使用 `codeFenceHighlights`。

不应该包含：

- Cy keyword 列表。
- Cy operator 列表。
- class/function/type 识别逻辑。
- 任何轻量符号表扫描。

### `web/vite.config.ts`

开发期 `/api/examples` 已负责扫描学习示例。需要在该流程中补充 Markdown `cy` fenced block 的语义高亮 metadata。

职责：

- 读取 Markdown lesson 文件。
- 扫描 fenced code block。
- 对 language 为 `cy` 的 code fence 调用 `python -m cyc.tools.highlight`。
- 将每个 `cy` fence 的高亮信息放入 lesson 返回值。
- 解析失败时保留错误信息，但不阻断示例列表返回。

## 数据结构

在 `LessonExample` 中增加可选字段：

```ts
export interface LessonCodeFenceHighlight {
  index: number;
  language: 'cy';
  status: 'ok' | 'partial' | 'error';
  tokens: HighlightToken[];
  errors: HighlightError[];
}

export interface LessonExample {
  id: string;
  title: string;
  markdown?: string;
  codeFenceHighlights?: LessonCodeFenceHighlight[];
}
```

`index` 使用 Markdown 文档中的 fenced code block 顺序，从 `0` 开始计数。即使某个 fence 不是 `cy`，也要参与 index 计数，这样 `AppMarkdown.vue` 渲染时可以稳定定位对应 code block。

## Markdown 语义高亮规则

Markdown `cy` code fence 的最终 token 优先级：

1. 后端 ANTLR 语义 token。
2. 从 `Cy.g4` 生成的基础词法 token。
3. 普通 identifier / plain text。

例如：

```cy
class Dog:
    pass

value = Dog()
```

期望：

- `class` 使用 keyword 颜色。
- 两处 `Dog` 如果后端解析确认是 class declaration/use，都使用 class 颜色。
- `value` 不因为首字母、命名风格或正则猜测被误判为 class。

## 实施阶段

### 阶段一：主题统一

- 新增 `web/src/editor/cyCodeTheme.ts`。
- 将 Monaco theme 改为从 `cyCodeTheme` 读取颜色。
- Markdown code block CSS 通过 `cyCodeTheme` 生成的 CSS variables 获取颜色。

验收：

- 编辑器和 Markdown 中 keyword/string/comment/number/type/function/class 颜色一致。
- 代码库中不再维护两份手写 Cy 高亮颜色表。

### 阶段二：Markdown highlighter 抽离

- 新增 `web/src/editor/highlightCySnippet.ts`。
- 将 `AppMarkdown.vue` 内的 Cy tokenizer 迁移到该模块。
- `AppMarkdown.vue` 只负责 Markdown block 解析和 HTML 组装。

验收：

- `AppMarkdown.vue` 中不再出现 Cy keyword/operator/type 列表。
- Markdown `cy` fence 仍有基础词法高亮。
- `npm run typecheck` 通过。

### 阶段三：Markdown 语义 metadata

- 在 `/api/examples` 的 Markdown 读取流程中扫描 fenced code blocks。
- 对每个 `cy` fence 调用 `python -m cyc.tools.highlight`。
- 返回 `codeFenceHighlights`。
- `AppMarkdown.vue` 按 fence index 将 semantic tokens 传给 `renderCySnippetHtml(...)`。

验收：

- Markdown 中 `class Dog:` 的 `Dog` 是 class 颜色。
- Markdown 中后续 `Dog()` 的 `Dog` 在后端确认后也是 class 颜色。
- 解析失败或 partial 时页面仍渲染，基础词法高亮仍可用。

### 阶段四：文档同步

- 更新 `docs/cy-web-syntax-highlighting-implementation.md`。
- 说明 Monaco 和 Markdown 共享：
  - `cyMonarch.generated.ts`
  - `cyCodeTheme.ts`
  - `cyc.tools.highlight` 返回的语义 token 类型
- 明确二者不共享渲染器：
  - Monaco 使用 Monarch theme + decorations。
  - Markdown 使用 static HTML spans。

## 验证方式

命令验证：

```bash
cd web
npm run generate:highlight
npm run typecheck
npm run build
```

后端高亮入口验证：

```bash
python -m cyc.tools.highlight
```

示例运行验证：

```bash
./cy run web/examples/language/classes.cy
./cy run web/examples/advanced/match.cy
```

页面验证：

- 打开 `http://127.0.0.1:5173/learn/language%2Fclasses`。
- 确认 Markdown 代码块与右侧编辑器颜色风格一致。
- 确认 Markdown 代码块中的 class/function/type 语义颜色可见。
- 确认切换章节后无控制台错误。
- 确认 `/api/examples` 返回的 lesson 中包含 `codeFenceHighlights`。

## 风险与对策

### Markdown code fence 不是完整 Cy module

部分教程代码块可能是语法片段，ANTLR 无法完整解析。

对策：

- `highlightCySnippet.ts` 必须始终提供基础词法高亮。
- 后端返回 `partial` 或 `error` 时不阻塞页面。
- 需要展示语义高亮的教程代码块优先写成可解析的小 module。

### 语义 token 位置与 snippet token 对齐失败

后端 token 使用 line/column/length。前端 snippet highlighter 需要按同一 source 文本计算位置。

对策：

- 语义 token overlay 只在位置和文本长度能匹配时应用。
- 匹配失败时回退到基础词法 token。
- 不做模糊匹配，避免错误高亮。

### 颜色重新分叉

Markdown CSS 和 Monaco theme 可能再次各自维护颜色。

对策：

- CSS 中只使用由 `cyCodeTheme.ts` 注入或导出的变量。
- Monaco `defineTheme` 只读取 `cyCodeTheme.ts`。
- 新增 token 类型时先改 `cyCodeTheme.ts`，再映射到 Monaco 和 Markdown。

### Monaco 包体积

用户要求保留：

```ts
import * as monaco from 'monaco-editor';
```

本计划不修改 Monaco 引入方式。后续如需继续做体积优化，应作为单独任务评估。

