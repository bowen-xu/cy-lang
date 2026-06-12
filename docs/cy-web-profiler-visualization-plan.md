# Cy Web Profiler Visualization Plan

## 背景

Cy 编译器现在可以通过 `cy run/build/ir --profile` 生成 profiler 结果：

- `profile.json`：一次 profiler run 的主索引。
- `profile.txt`：人类可读摘要。
- `snapshots/*.json`：HIR / MIR / LLVM IR 等结构化快照。
- `artifacts/*.ll`：LLVM IR 等大文本 artifact。

这些文件是 JSON-first 的，适合在 Web 页面中可视化展示。下一步需要在 `web/` 中新增一个 profiler 可视化页面：左侧展示可交互的性能探测结果和中间状态，右侧复用学习页面中的代码编辑器，让用户可以编辑 Cy 程序并直接生成/查看 profiler 结果。

## 通用约束

本计划沿用 [Cy 编程语言网站实现计划](cy-web-implementation-plan.md) 的通用要求：

- 技术栈固定为 Vue 3、TypeScript、Vite、Pinia、Vue Router、Element Plus、axios、Composition API。
- 组件优先使用 `<script setup lang="ts">`。
- UI 基线必须来自免费、开源、可商用的 Vue / Element Plus 生态方案。当前项目已采用 Element Plus + 自有布局组件的轻量方案，后续可以继续参考 `pure-admin-thin` 的布局、主题和导航组织方式，但不能强依赖其权限、动态路由、Mock、国际化等内部逻辑。
- 不直接修改第三方模板或 Element Plus 源码，只在免费、开源、可商用的 UI 基础上二次开发。
- 优先通过 props、slots、CSS 变量、SCSS 变量和主题变量做定制。
- 页面级样式必须作用域化，避免污染全局。
- UI 风格保持简约、dark、工程化，适合长期观察编译器数据，不做营销式装饰。
- 页面需要兼顾 desktop 和 mobile，默认桌面双栏，窄屏下收缩为更紧凑的单栏或 tabs。
- API、store、类型定义要明确边界，不让页面直接散落裸请求或任意 JSON 结构。
- 右侧代码编辑器复用现有 `AppCodeEditor`，左侧可视化逻辑独立成组件和 store。
- 如果需要保存用户辅助脚本或示例，也应沿用 `web/user-code` 的路径安全策略。

### 参考文档

实现和后续维护 profiler 可视化页时，需要同时参考以下文档，避免 Web 展示与编译器真实行为脱节：

- `docs/cy-web-implementation-plan.md`：网站整体产品目标、技术栈、UI 模板、组件封装和路径安全原则。
- `docs/compiler-profiler-and-native-cache-plan.md`：compiler profiler、JSON snapshot、artifact、native executable cache 的设计来源。
- `docs/compiler-runtime-optimization-plan.md`：当前 profiler 需要观察的 runtime / codegen 优化目标，尤其是 zero-cost exception 和 inline primitive 相关阶段。
- `docs/zero-cost-exception-abi-plan.md`：异常 ABI 迁移阶段和关键验证点，Profiler 页面中的 EH stage / artifact 展示应能服务这类调试。
- `docs/compiler-pipeline.md`：编译 pipeline 阶段命名和 HIR / MIR / LLVM 数据流的背景依据。
- `docs/architecture.md`：编译器整体架构，用于解释 snapshot 的层级关系和后续页面说明文案。

### UI 与组件边界

Profiler 页面应和 Cy 网站保持同一套工程化 UI 语言，但它不是后台管理系统页面，也不是学习页的变体。具体边界如下：

- 适合直接使用 Element Plus：`ElButton`、`ElSegmented`、`ElSelect`、`ElTabs`、`ElScrollbar`、`ElSkeleton`、`ElEmpty`、`ElTooltip`、`ElTag`、`ElBadge`，用于基础控件、加载态、状态提示和轻量反馈。
- 适合项目级二次封装或独立业务组件：profiler toolbar、summary strip、stage timeline、event list、snapshot explorer、artifact viewer、JSON viewer。这些组件应暴露清晰 props / emits，不把 profiler store 逻辑散落到内部各处。
- 适合复用已有自定义组件：右侧代码编辑器必须复用 `AppCodeEditor`，继续使用当前 Monaco / Cy 高亮机制，不另起一套编辑器。
- 不适合直接使用第三方模板内部复杂逻辑：权限菜单、动态路由生成、Mock API、后台表格查询框架、内置业务 store。Profiler 页只吸收布局和主题思路。
- 页面特殊样式保持 `scoped`，公共颜色和尺寸优先使用现有 CSS 变量，避免为了 profiler 页污染全局。

## 目标

1. 在 Web 中新增 profiler 页面，例如 `/profiler`。
2. 页面右侧复用现有 `AppCodeEditor` / Monaco Cy 高亮能力。
3. 页面左侧提供可交互的 profiler 可视化：
   - 编译阶段耗时。
   - cache hit/miss。
   - HIR / MIR / LLVM snapshot 列表。
   - 中间状态详情。
   - artifact 查看。
4. 用户可以在页面中运行 profiler：
   - 选择 `run` / `build` / `ir` 模式。
   - 选择 `-O0` / `-O1` / `-O2` / `-O3`。
   - 选择 snapshot 级别：`off` / `summary` / `full`。
   - 执行后自动加载最新 profiler result。
5. 支持加载历史 profiler run，便于比较 cache miss / cache hit 或不同优化等级。
6. 实现应保持可维护、可扩展，不把可视化逻辑硬编码在一个大页面里。

## 非目标

- 不在第一阶段做完整 IDE / LSP。
- 不在第一阶段做复杂图布局引擎。
- 不在第一阶段实现跨 run 的高级统计分析。
- 不在第一阶段允许浏览任意系统路径。
- 不在第一阶段修改 profiler JSON schema；如确实发现字段不足，再回到 compiler profiler 层补 schema。

## 页面定位

该页面不是普通学习页，而是 compiler introspection 工具。它面向两类用户：

- 语言/编译器开发者：查看 HIR、MIR、LLVM IR、耗时和 cache 行为。
- 高级 Cy 用户：理解代码如何被编译、哪里慢、哪里触发了 native path。

设计风格保持当前 Cy 网站的 dark、简约、工程化风格，不做营销式页面。

实现时的关系边界：

- 右侧编辑器可以复用学习页的 Monaco/Cy 语法高亮和 semantic highlight，但 profiler 页不能复用学习页的 lesson 状态 store。
- 左侧 profiler 视图必须以 `profile.json` 和 snapshot JSON 为数据源，不能从终端文本反推主状态。
- 如果后续支持自定义分析代码，应按 `web/user-code` 的安全规则处理，不开放任意路径写入。

## 路由设计

新增路由：

```ts
{
  path: '/profiler/:runId?',
  name: 'profiler',
  component: () => import('@/views/ProfilerView.vue')
}
```

导航入口：

- 在 `AppShell` 顶部导航中新增“Profiler”或“性能探测”。
- 如果已有导航项命名偏中文，使用“性能探测”；如果当前导航偏英文，使用“Profiler”。

URL 语义：

- `/profiler`：打开 profiler 工作台，默认代码为空或使用一个基础示例。
- `/profiler/<runId>`：加载指定历史 run。

## 页面布局

整体布局参考学习页面，但左右内容语义不同：

```text
┌──────────────────────────────────────────────────────────────┐
│ Header                                                       │
├──────────────────────────────────────────────────────────────┤
│ Left: Profiler Visualization             │ Right: Code Editor │
│                                          │                    │
│  Toolbar / Run Selector                  │  AppCodeEditor      │
│  Summary Cards                           │  Run controls       │
│  Stage Timeline                          │                    │
│  Snapshot Explorer                       │                    │
│  Detail Panel                            │                    │
└──────────────────────────────────────────────────────────────┘
```

建议比例：

- 左侧：60%
- 右侧：40%

行为：

- 右侧代码编辑器固定在可视区域内，类似学习页面右侧 editor，不随左侧内容滚动。
- 左侧内容可滚动。
- 页面占满宽度，保留少量边距。
- 小屏幕下改为上下布局：代码编辑器在上，结果在下，或者使用 tabs 切换“代码 / 结果”。
- 视觉上要避免和学习页的目录/文档布局混淆，这个页面的重点是 profiler 数据，而不是课程阅读。

## 右侧代码编辑器

复用现有能力：

- `AppCodeEditor.vue`
- `registerCyLanguage.ts`
- Monaco Monarch lexical highlight。
- 后端 semantic highlight API：`/api/highlight`。

需要抽象的部分：

当前 `AppCodeEditor` 已经是通用组件，但学习页的文件状态逻辑放在 `useLearnStore()` 中。Profiler 页面建议新增自己的 store，不直接复用 `useLearnStore()`：

- `web/src/stores/profiler.ts`
- 使用与学习页相同的 `EditorFileState` 结构，后续可以抽到公共类型：

```ts
interface EditorFileState {
  path: string;
  source: string;
  defaultSource: string;
  isEntry?: boolean;
  isOpen: boolean;
}
```

第一阶段可以只支持单文件：

- 默认文件：`profiler/main.cy`
- 后续再支持多文件 / import。

编辑器动作：

- 运行 profiler。
- 还原默认代码。
- 新建/打开本地示例可以后续做，不作为第一阶段重点。

## 左侧可视化内容

左侧拆成几个独立组件。

### 1. `ProfilerRunToolbar`

功能：

- 选择 command：`run` / `build` / `ir`。
- 选择 opt level：`O0` / `O1` / `O2` / `O3`。
- 选择 snapshots：`off` / `summary` / `full`。
- 执行 profiler。
- 刷新历史 run。

Element Plus 组件建议：

- `ElSegmented` 或 `ElRadioGroup`：command / opt level / snapshot level。
- `ElButton`：运行。
- `ElSelect`：历史 run。
- `ElTabs`、`ElScrollbar`、`ElSkeleton`、`ElEmpty`：详情切换、懒加载和空状态。
- `ElTooltip`、`ElTag`、`ElBadge`：stage 状态、cache 标记和快照标识。

### 2. `ProfilerSummary`

展示 `profile.json` 顶层信息：

- command
- input
- opt level
- status
- total duration
- started / finished time
- snapshot count
- artifact count

视觉形式：

- 不要做大卡片堆叠。
- 使用紧凑 metric strip 或小型 summary grid。

### 3. `ProfilerStageTimeline`

展示 `profile.stages`。

第一阶段不引入图表库，避免额外依赖。使用自定义 CSS 实现横向 duration bar：

- 按 stage 嵌套关系显示缩进。
- 每个 stage 显示：
  - name
  - duration
  - status
  - meta 摘要
- bar 宽度按当前 run 最大耗时归一化。
- 点击 stage 后在 detail panel 显示完整 JSON meta。

后续可扩展：

- flame graph。
- waterfall timeline。
- 对比两个 profiler run 的 stage 差异。

### 4. `ProfilerEvents`

展示 cache hit/miss 和执行路径事件：

- `compile.cache_hit`
- `compile.cache_miss`
- `support.execution.jit`
- `support.execution.native_eh`
- `support.native_eh.cache_hit`
- `support.native_eh.cache_miss`
- `build.cache_hit`
- `build.cache_miss`

交互：

- 按 event name 分组。
- 支持过滤 “cache / execution / error”。
- 点击 event 查看 meta。

### 5. `ProfilerSnapshotExplorer`

展示 `profile.snapshots`。

分组：

- HIR
- MIR
- LLVM IR

列表项显示：

- snapshot name
- kind
- size
- sha256 短 hash
- stage

点击 snapshot 后：

- 请求对应 `snapshots/*.json`。
- 在 detail panel 展示结构化内容。

### 6. `ProfilerSnapshotDetail`

根据 snapshot kind 分别渲染。

#### HIR snapshot

使用 tab：

- Summary
- Declarations
- Scope
- Overloads
- Raw JSON

展示重点：

- declaration 列表：kind / name / type / origin module / params / return type。
- scope symbols。
- overload sets。

适合组件：

- `AppTable` 二次封装表格。
- `ElTabs`。
- `ElTree` 用于 scope / nodes。
- `AppCodeEditor` 的只读模式可复用到 LLVM IR artifact 查看。

#### MIR snapshot

使用 tab：

- Summary
- Functions
- Basic Blocks
- CFG
- Raw JSON

第一阶段 CFG 不做复杂图布局：

- 函数列表。
- 选中函数后显示 block 列表。
- block 展开后显示 terminator / predecessors / instruction count。

后续再考虑引入轻量图布局或自写 SVG CFG。

#### LLVM IR snapshot

展示：

- summary：line count、function count、call/invoke/landingpad/personality count。
- functions / declarations 索引。
- artifact `.ll` 文本查看。

代码展示可以复用 Monaco，只读模式：

- 语言使用 plaintext 或 llvm。
- 第一阶段不需要 LLVM 语法高亮。

### 7. `ProfilerRawJsonViewer`

用于所有对象的 fallback：

- 可折叠 JSON tree。
- 搜索 key/value。
- 复制 JSON。

第一阶段可先用 `<pre>` + 简单折叠，后续封装真正 tree viewer。

## 数据模型

新增类型文件：

- `web/src/types/profiler.ts`

建议类型：

```ts
export interface ProfilerRunSummary {
  id: string;
  path: string;
  command: string;
  input: string;
  optLevel: number;
  status: 'ok' | 'error';
  startedAt: string;
  durationMs: number;
}

export interface ProfilerProfile {
  schema_version: number;
  command: string;
  input: string;
  opt_level: number;
  status: string;
  error?: string | null;
  started_at: string;
  finished_at: string;
  duration_ms: number;
  stages: ProfilerStage[];
  events: ProfilerEvent[];
  snapshots: ProfilerSnapshotRef[];
  artifacts: ProfilerArtifactRef[];
}

export interface ProfilerStage {
  id: number;
  name: string;
  parent_id: number | null;
  started_at: string;
  duration_ms: number | null;
  status?: string;
  error?: string;
  meta: Record<string, unknown>;
}

export interface ProfilerEvent {
  name: string;
  at_ms: number;
  stage_id: number | null;
  meta: Record<string, unknown>;
}

export interface ProfilerSnapshotRef {
  name: string;
  kind: 'hir' | 'mir' | 'llvm-ir' | string;
  path: string;
  sha256: string;
  size: number;
  meta: Record<string, unknown>;
}

export interface ProfilerSnapshot {
  schema_version: number;
  kind: string;
  stage: string;
  module: Record<string, unknown>;
  summary: Record<string, unknown>;
  nodes: ProfilerNode[];
  edges: ProfilerEdge[];
  indexes: Record<string, unknown>;
  artifacts: ProfilerArtifactRef[];
  meta?: Record<string, unknown>;
}
```

## Store 设计

新增：

- `web/src/stores/profiler.ts`

状态：

- `editorFiles`
- `activeFilePath`
- `command`
- `optLevel`
- `snapshotLevel`
- `runState`
- `runResult`
- `profiles`
- `selectedRunId`
- `selectedProfile`
- `selectedStageId`
- `selectedSnapshotPath`
- `selectedSnapshot`
- `loadError`

actions：

- `runProfiler()`
- `loadRuns()`
- `loadProfile(runId)`
- `loadLatestProfile()`
- `loadSnapshot(path)`
- `selectStage(stageId)`
- `selectSnapshot(snapshotRef)`
- `restoreDefaultCode()`

## API 设计

当前 `web/vite.config.ts` 已经有 dev API：

- `POST /api/run`
- `POST /api/highlight`
- `GET /api/examples`
- `POST /api/user-code/save`

profiler 页面应继续沿用这种分层：前端通过专门的 `web/src/api/profiler.ts` 调用 profiler 接口，后端 dev middleware 只负责安全校验、命令执行和 JSON 读写，不把业务解析逻辑散落到页面里。

Profiler 需要新增：

### `POST /api/profiler/run`

请求：

```json
{
  "command": "run",
  "optLevel": 0,
  "snapshots": "summary",
  "entryPath": "profiler/main.cy",
  "files": [
    {
      "path": "profiler/main.cy",
      "source": "def main() -> int64:\n    return 0\n",
      "isEntry": true
    }
  ]
}
```

行为：

- 把代码写入 `web/.tmp-profiler/<session>/`。
- 调用仓库根目录：
  - `./cy run --profile --profile-dir web/.profiler --profile-snapshots summary -O0 <entry.cy>`
  - 或 `./cy ir ...`
  - 或 `./cy build ... -o <tmp-output>`
- 返回本次 run 的 profile summary 和 run id。

响应：

```json
{
  "runId": "2026-06-12T20-30-00-12345-main",
  "profile": {}
}
```

### `GET /api/profiler/runs`

扫描 `web/.profiler/runs`。

返回：

```json
[
  {
    "id": "2026-06-12T20-30-00-12345-main",
    "command": "run",
    "input": "...",
    "status": "ok",
    "durationMs": 123.4,
    "startedAt": "..."
  }
]
```

### `GET /api/profiler/runs/:runId`

返回指定 run 的 `profile.json`。

安全约束：

- `runId` 必须是目录名，不允许 `/`、`\`、`..`。
- 只允许读取 `web/.profiler/runs/<runId>/profile.json`。
- 不允许前端直接指定仓库任意路径。

### `GET /api/profiler/runs/:runId/snapshot?path=...`

返回 snapshot JSON。

安全约束：

- `path` 必须来自该 run 的 `profile.json.snapshots[].path`。
- 不能直接接受任意文件路径。
- snapshot 读取应使用白名单校验，不依赖前端的字符串约定。

### `GET /api/profiler/runs/:runId/artifact?path=...`

返回 artifact 文本，例如 `.ll`。

安全约束：

- `path` 必须来自该 run 的 `profile.json.artifacts[]` 或 snapshot 的 `artifacts[]`。
- 限制最大文件大小，避免浏览器卡死。
- artifact 读取也必须做白名单和大小限制。

## API 文件结构

新增：

- `web/src/api/profiler.ts`

函数：

```ts
export async function runProfiler(payload: RunProfilerPayload): Promise<RunProfilerResult>;
export async function fetchProfilerRuns(): Promise<ProfilerRunSummary[]>;
export async function fetchProfilerProfile(runId: string): Promise<ProfilerProfile>;
export async function fetchProfilerSnapshot(runId: string, path: string): Promise<ProfilerSnapshot>;
export async function fetchProfilerArtifact(runId: string, path: string): Promise<string>;
```

## 组件拆分

新增目录：

- `web/src/components/profiler/`

组件：

- `ProfilerRunToolbar.vue`
- `ProfilerSummary.vue`
- `ProfilerStageTimeline.vue`
- `ProfilerEventList.vue`
- `ProfilerSnapshotExplorer.vue`
- `ProfilerSnapshotDetail.vue`
- `ProfilerJsonViewer.vue`
- `ProfilerArtifactViewer.vue`

新增页面：

- `web/src/views/ProfilerView.vue`

## 与学习页面的复用边界

直接复用：

- `AppCodeEditor`
- `AppButton`
- `AppTable`
- `AppDialogForm` 如后续需要保存/导入。
- Cy highlighter / Monaco theme。

不直接复用：

- `useLearnStore()`：学习页的状态包含 lesson、markdown、保存示例、运行输出等语义，Profiler 页面应使用独立 store。
- `AppRunOutput`：Profiler 页面需要展示 profiler run 状态和 compiler output，但主要 UI 是 profile visualization。可以后续抽一个更通用的 `AppProcessOutput`。

可后续抽象：

- `EditorFileState` 公共类型。
- 多文件 editor state helpers：
  - select file
  - close file
  - restore file
  - editor snapshot

## 交互流程

### 首次进入 `/profiler`

1. 初始化默认代码：

```cy
def main() -> int64:
    print("hello profiler")
    return 0
```

2. 加载历史 runs。
3. 如果存在 latest run，可提示用户打开最近结果，但不自动覆盖当前编辑代码。

### 点击“运行 profiler”

1. Store 设置 `runState = 'running'`。
2. 调用 `POST /api/profiler/run`。
3. 后端运行 `./cy <command> --profile ...`。
4. 前端收到 profile：
   - 更新 selected profile。
   - 刷新 runs。
   - 自动选中耗时最长 stage。
   - 如果有 snapshots，自动选中最后一个 HIR 或 MIR snapshot。

### 查看 stage

1. 点击 timeline row。
2. Detail panel 显示：
   - stage meta。
   - error。
   - 子 stages。
   - 相关 events。

### 查看 snapshot

1. 点击 snapshot explorer item。
2. 懒加载 snapshot JSON。
3. 按 kind 渲染结构化视图。
4. 用户可切换 Raw JSON。

### 查看 LLVM artifact

1. 点击 LLVM snapshot 的 artifact。
2. 懒加载 `.ll` 文本。
3. 使用 Monaco readonly viewer 或 `<pre>` 显示。

## UI 细节

整体：

- dark、紧凑、工程化。
- 避免大段说明文字。
- 标题使用“Profiler”或“性能探测”。
- 面板之间只用细边界和背景层级，不使用大量卡片嵌套。

左侧：

- 顶部 toolbar 固定在左侧滚动区域顶部。
- Summary 紧凑显示。
- Timeline 是主视觉。
- Snapshot explorer 可以做成左侧内部的 tabs 或 split list。

右侧：

- Editor sticky。
- 高度占满视口扣除 header 和底部间距。
- 运行中按钮显示 loading icon。

状态：

- idle：展示空状态和最近 run。
- running：toolbar 和 timeline 显示 loading。
- error：显示 compiler stderr / API error，但保留已加载的旧 profile。
- stale：如果代码修改后当前 profile 已不是该代码生成，显示“结果已过期”状态点。

## 性能策略

- `profile.json` 首屏加载。
- snapshots 懒加载。
- artifacts 懒加载。
- snapshot/artifact 按 `runId + path` 缓存到 store。
- 大 JSON raw view 延迟渲染，避免首次打开卡顿。
- Timeline 使用普通 DOM；如果 stage 数超过阈值，再考虑虚拟列表。
- 左侧可视化采用按需展开，不一次性渲染完整对象图。
- 只在用户切换到某个 snapshot/detail 时请求对应数据，不一次性下载全部历史内容。

## 安全策略

- API 只读写 `web/.tmp-profiler` 和 `web/.profiler`。
- 不允许前端传绝对路径。
- 不允许 `..`。
- snapshot/artifact path 必须来自已加载 `profile.json` 白名单。
- build output 使用临时目录，不暴露任意 `-o`。
- 限制 artifact 最大读取大小。

## 实施顺序

1. 新增 profiler 类型定义：`web/src/types/profiler.ts`。
2. 新增 profiler API client：`web/src/api/profiler.ts`。
3. 在 `web/vite.config.ts` 增加 profiler dev API：
   - run
   - list runs
   - load profile
   - load snapshot
   - load artifact
4. 新增 `useProfilerStore()`。
5. 新增 `/profiler` 路由。
6. 新增 `ProfilerView.vue`，先完成左右布局和右侧 `AppCodeEditor` 复用。
7. 实现 `ProfilerRunToolbar` 和 `ProfilerSummary`。
8. 实现 `ProfilerStageTimeline`。
9. 实现 `ProfilerSnapshotExplorer` 和 snapshot 懒加载。
10. 实现 HIR / MIR / LLVM snapshot detail 基础视图。
11. 实现 artifact viewer。
12. 增加导航入口。
13. 使用 Playwright / Browser 检查页面布局、运行流程和响应式行为。
14. 根据真实 profile JSON 调整字段展示。

## 验收标准

- `/profiler` 可打开，布局稳定。
- 右侧代码编辑器复用现有 Cy 高亮和 semantic highlight。
- 用户能点击运行 profiler 并生成 profile。
- 页面能展示总耗时、stage timeline、events、snapshots。
- 点击 snapshot 能加载并显示 HIR/MIR/LLVM 结构化信息。
- LLVM artifact 可查看。
- 修改代码后能提示当前 profile stale。
- 历史 run 可加载。
- API 有路径安全限制。
- `npm run typecheck` 通过。
- 浏览器检查 desktop/mobile 无明显重叠或溢出。

## 后续扩展

- 对比两个 profiler run。
- Flame graph / waterfall timeline。
- MIR CFG 图形化。
- HIR resolved call graph。
- Overload resolution 统计。
- Type inference 热点统计。
- profiler 结果保存/导出。
- 与学习页联动：从学习页一键“用 profiler 运行当前示例”。
