# Cy 编程语言网站实现计划

本文档记录 `web/` 中 Cy 编程语言网站的实现计划。目标是建设一个编程语言官网，而不是单纯的 Web 端程序运行界面：主页负责介绍语言并建立整体印象，学习页围绕 `User-guide.md` 提供可编辑、可运行、可恢复默认的交互式课程。

对应 UI 设计文件：

- `web/uiux/cy-web-ui-design.md`
- `web/uiux/cy-web-ui-prototype.html`

## 目标

### 产品目标

- 把 `web/` 建成 Cy 编程语言网站，第一屏要让访问者快速理解 Cy 的语言气质、适用方向和学习入口。
- 首页不做成单一在线 IDE。运行能力作为语言学习体验的一部分出现，用于降低入门门槛和展示真实编译反馈。
- 网站整体保持 dark、简约、工程化的视觉风格，突出代码、语言概念和编译结果，不使用重营销式装饰。

### 学习目标

- 学习页以 `User-guide.md` 为主线，把每个学习点拆成“说明文字 + 概念要点 + 默认 `.cy` 示例代码”。
- 用户可以直接修改每个示例、运行当前代码、查看 stdout、stderr、exit code，并能一键恢复默认代码。
- 错误展示要面向学习：保留编译/运行状态轨迹、原始 stderr、复制错误入口和必要的修正提示。

### 工程目标

- 每个示例代码以独立 `.cy` 文件维护，新增示例文件后 Web 端可以自动发现并加入学习目录。
- 示例元数据、文案和代码分离，便于长期扩展 `User-guide.md` 对应课程。
- 用户保存的代码只写入 `web/user-code/<自定义路径>`，保存接口必须做路径安全校验。
- 运行接口通过后端调用本地 Cy 编译/运行流程，并返回结构化状态，避免前端解析非结构化命令行文本。

### 边界目标

- 第一阶段优先完成官网首页、可扩展学习页、示例自动发现、运行、恢复默认和保存用户代码。
- 暂不实现复杂 LSP、语义补全、多文件项目工作区、账号系统和远程持久化。
- 第一阶段以本机开发环境可用为目标，不把在线沙箱隔离和多租户安全作为当前范围。

## 参考文档

实现时应优先参考仓库内已有文档，避免网站文案、示例和真实语言实现脱节。

- `User-guide.md`：学习页内容主线。章节顺序、示例主题、概念解释和“常见坑”应优先从这里抽取。
- `docs/grammar.md`：语言定位和语义依据。首页对“类 Python 语法、类 C++ 语义、RAII、值语义、引用、variant、泛型”等描述应与此文档保持一致。
- `docs/architecture.md`：运行后端的架构依据。用于理解 Cy 从解析、HIR、MIR 到 LLVM/JIT 的完整流程。
- `docs/compiler-pipeline.md`：后端接口调用依据。`/api/run` 应围绕当前 CLI/JIT 运行路径设计，避免重复实现编译流程。
- `docs/plan.md`：项目阶段和技术栈背景。用于确认 Web 计划与整体编译器项目规划不冲突。
- `docs/ref-implementation-plan.md`：引用相关语义参考。学习页涉及 `ref`、`cref`、`uref`、`vref` 时应对齐这里记录的实现边界。
- `docs/overload-resolution.md`：函数重载、重写和泛型约束参考。学习页涉及函数、泛型、类方法和 import 行为时应参考该文档。
- `web/uiux/cy-web-ui-design.md`：UI 设计说明。实现页面结构、状态设计和视觉语言时以此为准。
- `web/uiux/cy-web-ui-prototype.html`：静态高保真原型。实现前端布局和交互状态时可作为视觉参考。

## 技术栈

前端必须使用以下技术栈：

- Vue 3
- TypeScript
- Vite
- Pinia
- Vue Router
- Element Plus
- axios
- Composition API，优先使用 `<script setup lang="ts">`

工程约束：

- 不使用 Vue 2、Options API 作为主要开发方式、webpack 旧模板或 Vuex。
- 页面、组件、store、API client 都必须提供明确 TypeScript 类型。
- axios 只封装为项目 API client，不在页面中散落裸请求。
- Pinia 只承载跨页面状态，例如示例目录、当前学习进度、运行结果缓存、用户偏好；局部表单状态留在组件内。
- Vue Router 管理官网首页、学习页、文档页、示例页等页面路由；学习点可以用 query 或 path 参数表达。

## UI 模板方案

必须使用免费、开源、可商用的 Vue 后台管理模板或 UI 方案作为基础。模板只作为基础 UI 框架和工程参考，不能强依赖模板内部复杂逻辑。

### 推荐基线：`vue-pure-admin` 精简版 / `pure-admin-thin`

- 模板名称：`pure-admin/vue-pure-admin`，实际开发优先使用其精简版 `pure-admin/pure-admin-thin`。
- 许可证：MIT，免费开源，可用于商业项目；落地前仍需再次确认仓库当前许可证并保留必要 LICENSE 信息。
- 技术匹配：Vue 3、Vite、Element Plus、TypeScript、Pinia，符合本项目技术栈。
- 适用场景：中后台/工具型应用基础框架，适合提供暗色主题、布局、导航、菜单、表单、表格和状态面板基础能力。
- 优点：Element Plus 生态成熟，暗色和移动端适配已有参考；精简版比完整版更适合二次开发，避免引入过多后台系统功能。
- 注意事项：不要直接绑定其权限系统、动态路由、国际化、Mock、Tailwind 或工具库封装。Cy 网站需要的是语言官网 + 学习体验，应只吸收基础布局、主题变量、通用组件组织方式。

### 可选备选

- `kailong321200875/vue-element-plus-admin`：MIT，Vue 3 + Vite + TypeScript + Element Plus + Pinia；项目说明中提示完整版集成功能较多，作为基础模板会有代码冗余。若采用，应优先使用其 `mini` 分支或只参考布局与工程结构。
- `youlaitech/vue3-element-admin`：MIT，Vue 3 + Vite + TypeScript + Element Plus，适合企业后台起步；注意它包含配套后端、权限、菜单和管理端示例逻辑，不应把这些业务假设带入 Cy 网站。

### 明确不采用

- 付费模板、闭源模板、需要商业授权的模板。
- `vue-element-admin` 原版作为实现基线，因为它主要面向 Vue 2 / webpack 时代，不符合本项目 Vue 3 + Vite 要求。
- 任何要求修改 Element Plus 源码或模板源码才能完成主题定制的方案。

### 外部模板参考链接

- `pure-admin/vue-pure-admin`: `https://github.com/pure-admin/vue-pure-admin`
- `pure-admin/pure-admin-thin`: `https://github.com/pure-admin/pure-admin-thin`
- `kailong321200875/vue-element-plus-admin`: `https://github.com/kailong321200875/vue-element-plus-admin`
- `youlaitech/vue3-element-admin`: `https://github.com/youlaitech/vue3-element-admin`

## 客制化原则

- 在免费 UI 模板基础上二次开发，不直接修改第三方模板源码或 Element Plus 源码。
- 优先通过 props、slots、CSS 变量、SCSS 变量、Element Plus 主题变量完成定制。
- 将模板中可复用的布局、导航、主题切换方式迁移到本项目代码中，移除与 Cy 网站无关的后台模块。
- 页面级特殊样式必须使用 scoped CSS、CSS Modules 或明确命名空间，避免污染全局。
- 全局样式只放基础 reset、主题变量、排版变量、代码字体、滚动条和 Element Plus 主题覆盖。
- 对常用组件做项目级二次封装，形成稳定 API，避免业务页面直接堆叠大量 Element Plus 细节。

建议封装组件：

- `AppButton`：统一主按钮、次按钮、危险按钮、loading、icon、尺寸和禁用态。
- `AppTable`：统一表格密度、空状态、loading、分页、错误展示；用于示例列表或运行历史。
- `AppSearchForm`：统一筛选表单布局、折叠、重置和提交；用于示例搜索或用户代码搜索。
- `AppDialogForm`：统一弹窗表单、确认 loading、校验错误和关闭保护；用于保存用户代码弹窗。
- `AppCodeEditor`：封装代码编辑器、默认代码恢复、dirty 状态、只读状态和快捷键。
- `AppRunOutput`：封装 `idle | compiling | running | success | error` 状态、stdout、stderr、exit code、复制错误。
- `AppLessonNav`：封装学习目录、章节分组、搜索和当前学习点状态。

## 组件选型边界

适合直接使用 Element Plus 原生组件：

- `ElButton`、`ElIcon`、`ElTag`、`ElTooltip`：基础操作、状态标签和提示。
- `ElInput`、`ElSelect`、`ElForm`、`ElFormItem`：保存路径、文件名、搜索和配置表单。
- `ElDialog`、`ElDrawer`、`ElMessage`、`ElNotification`：保存弹窗、移动端目录、轻量反馈。
- `ElTabs`、`ElMenu`、`ElScrollbar`、`ElSkeleton`、`ElEmpty`：导航、加载态和空状态。

适合二次封装：

- 表格、搜索表单、弹窗表单、按钮、页面头部、状态面板、API 错误展示。
- 学习页中复用频率高、状态组合多的 UI，例如运行结果、保存对话框、章节目录。

建议自定义实现：

- 代码编辑器区域：需要代码字体、行号、dirty 状态、恢复默认、运行快捷入口，Element Plus 原生组件不足以表达。
- 运行输出终端：需要 stdout/stderr 分区、状态轨迹、exit code、复制原始错误和错误高亮。
- 官网首页 hero、语言特性展示、代码预览卡片：这是 Cy 品牌和语言印象核心，不应受后台模板页面形态限制。
- User Guide 学习内容渲染器：需要把文档、概念点和示例代码组合成课程体验，适合业务自定义组件。

## 信息架构

1. 首页

   - 顶部导航：概览、学习、示例、文档、GitHub。
   - 首屏：`Cy Programming Language`、语言一句话定位、主要行动按钮、短代码预览。
   - 语言特性：语法、资源模型、编译器路线、交互式学习。
   - 学习入口：跳转到交互式学习页，并默认打开 Quick Start。

2. 学习页

   - 左侧目录：按章节列出学习点。
   - 中间正文：章节说明、概念要点、相关文档链接。
   - 右侧代码实验区：可编辑代码、运行、恢复默认、保存到 `user-code`。
   - 输出区：显示 `idle`、`compiling`、`running`、`success`、`error`，并保留 stdout、stderr、exit code。

3. 保存弹窗

   - 输入细分路径和文件名。
   - 路径必须限制在 `web/user-code` 下，拒绝 `..`、绝对路径和非法扩展名。
   - 覆盖已有文件前显示明确提示。

## 建议目录结构

```text
web/
  examples/
    quick-start/
      hello.cy
      lesson.json
    basics/
      variables.cy
      control-flow.cy
      lesson.json
  user-code/
    .gitkeep
  src/
    app/
    components/
    features/learn/
    lib/examples/
    lib/api/
  uiux/
    cy-web-ui-design.md
    cy-web-ui-prototype.html
```

`lesson.json` 用于补充示例元数据，代码内容仍以独立 `.cy` 文件为准：

```json
{
  "title": "Quick Start",
  "summary": "写出第一个 Cy 程序",
  "order": 1,
  "guideSection": "Quick Start",
  "concepts": [
    "main() -> int64 是推荐入口",
    "print(...) 输出到 stdout",
    "main 返回值成为 exit code"
  ]
}
```

## 示例自动发现

- 后端或构建脚本扫描 `web/examples/**/*.cy`。
- 每个 `.cy` 文件生成一个学习条目。
- 同目录 `lesson.json` 提供标题、排序、章节说明和概念要点。
- 如果缺少 `lesson.json`，从路径和文件名生成默认标题。
- 默认代码始终从示例文件读取；“恢复默认”只重置编辑器内容，不修改用户保存文件。

## 后端接口

建议先实现最小 REST 接口：

```text
GET  /api/examples
GET  /api/examples/:id
POST /api/run
POST /api/user-code/save
```

`POST /api/run` 请求：

```json
{
  "source": "def main() -> int64:\n    print(\"Hello, Cy!\")\n    return 0\n",
  "filename": "quick-start/hello.cy"
}
```

响应：

```json
{
  "status": "success",
  "stdout": "Hello, Cy!\n",
  "stderr": "",
  "exitCode": 0,
  "durationMs": 128
}
```

`POST /api/user-code/save` 请求：

```json
{
  "path": "basics/quick-start",
  "filename": "hello.cy",
  "source": "def main() -> int64:\n    print(\"Hello, Cy!\")\n    return 0\n"
}
```

保存接口必须校验最终路径仍位于 `web/user-code` 内。

## 前端状态模型

- `selectedExampleId`：当前学习点。
- `defaultSource`：从示例文件读取的默认代码。
- `editorSource`：用户当前编辑内容。
- `isDirty`：`editorSource !== defaultSource`。
- `runState`：`idle | compiling | running | success | error`。
- `runResult`：stdout、stderr、exit code、耗时。
- `saveState`：`idle | validating | saving | saved | error`。

恢复默认流程：

1. 如果 `isDirty` 为真，提示会覆盖当前未保存修改。
2. 用户确认后把 `editorSource` 重置为 `defaultSource`。
3. 不清空上一次运行结果，但标记结果来自旧代码，避免误导。

## 实施阶段

1. 搭建 Web 应用骨架和暗色主题。
2. 实现首页，把 UI 原型中的语言介绍、代码预览和特性区落地。
3. 建立 `web/examples` 数据结构，并从 `User-guide.md` 拆出第一批示例文件。
4. 实现示例扫描和 `/api/examples`。
5. 实现学习页三栏布局、章节切换、编辑器、恢复默认。
6. 实现 `/api/run`，调用本地 Cy 编译/运行命令并返回结构化状态。
7. 实现 `/api/user-code/save`，保存到 `web/user-code` 并做路径安全校验。
8. 补齐失败状态、stderr 复制、移动端布局和基础可访问性。

## 暂不处理

- 复杂 LSP、跳转定义、语义补全。
- 多用户账号和远程持久化。
- 在线包管理、项目级工作区和多文件工程运行。
- 沙箱资源限制的完整产品化治理；第一阶段只做本机开发环境可用版本。
