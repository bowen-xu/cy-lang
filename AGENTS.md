# Cy 项目协作指南

本文件适用于整个仓库。子目录若存在更具体的 `AGENTS.md`，以距离目标文件最近的规则为准。

## 1. 开始工作前

- 先阅读与任务相关的设计文档、测试和调用方，再修改实现。
- 编译器 review、修改和例子程序工作开始前，如本地存在
  [`.agents/review/compiler-review.md`](.agents/review/compiler-review.md)，应先阅读并在其中持续维护 review 路线、
  阶段计划、阅读笔记、问题发现、设计决策、验证结果和例子索引。
- 面向用户与开发者的正式设计文档统一维护在 [`docs/`](docs/)；Coding Agent 专用的过程计划与审阅记录维护在
  `.agents/`（默认被 Git 忽略）。
- 修改文档时，若目标文档同时存在中英文版本（如 `README.md` 与 `README.zh-CN.md`、`docs/**/*.md` 与
  `docs/**/*.zh-CN.md`），必须同步更新两个版本，保持内容、结构与链接一致。
- 阶段实现计划统一维护在 `.agents/plans/`；完成后将稳定结论合并回 `docs/` 并清理过程计划。
- 修改 Python 代码前如本地存在 [`.agents/python-coding-standard.md`](.agents/python-coding-standard.md)，须完整阅读并遵守。
- 重构前如本地存在 `.agents/design/refactor-spec.md`，须先阅读并保留其中的 LLJIT 与
  native IR 边界约束。
- 涉及编译流水线时，优先阅读 `docs/compiler/architecture.md`、`docs/compiler/pipeline.md` 和
  `docs/compiler/code-reading-order.md`；涉及专项 ABI 或迁移时，同时阅读对应设计文档。
- 先检查 `git status`。现有修改、未跟踪文件和子模块状态均视为用户工作，不得擅自覆盖、删除或回滚。

## 2. 核心原则

- 系统性代码 Review 遵循“从宏观到微观、从整体到局部、从核心到周围”：先确认外部行为、
  编译主线、阶段契约和所有权边界，再沿一条完整纵向切片检查局部实现，最后扩展到辅助设施与外围工具。
- 除非任务明确要求改变语言或产品行为，否则保持外部可观察行为、公共 API、ABI、文件格式和 CLI 兼容。
- 采用小步、可验证、便于 Review 的修改；结构调整与无关格式化不要混在同一批次。
- 以 OOP 建模有状态、生命周期、身份和多态行为的领域对象，优先组合而非继承。
- 无状态转换、判断和计算使用模块级私有纯函数；副作用集中在清晰的边界对象中。
- 只在确实能减少重复、稳定边界或隔离变化时使用 Strategy、Factory、Adapter、Facade 等模式。
- 不为使用模式而增加空接口、无意义基类、服务定位器、全局可变状态或宽泛依赖注入容器。
- 注释解释原因、约束、不变量、所有权和 ABI 决策。正式源码中的注释与 Docstring 统一使用英文；简单代码不添加机械注释。

## 3. 架构边界

- 编译主线为：源码 → ANTLR CST → HIR → 语义分析 → MIR → LLVM IR → LLJIT/构建。
- 名称绑定、类型推导和 overload 决策应在 HIR 语义阶段完成；MIR 与 codegen 消费明确的 resolved metadata，
  不应重新猜测前端语义。
- primitive 行为通过 grounding registry 与生成器维护。系统性修改应优先更新
  `generate_basictype_ops.py` 等来源，再重新生成产物。
- 异常主线采用 zero-cost EH。不得重新引入旧 hidden-state fallback，除非设计文档明确将其列为受控边界。
- 容器、class value、引用、variant 或 callable ABI 的修改必须同时检查 copy、destroy、assignment、return
  和异常 cleanup 路径。
- LLJIT 原生 C ABI 保持窄小，并按 feature area 分隔实现。优先在 native/provider 边界传播 metadata，
  不在多个 emitter 中复制 workaround。
- Cy 网站已拆分为独立仓库 `cy-lang-web`（原 `web/`）。其开发期 API 请求与响应结构是前后端契约
  （前端 `src/api/` 与开发服务端 `vite/api/`）；重构服务端实现时保持接口兼容。

## 4. Python 代码

- `.agents/python-coding-standard.md` 是所有手写 Python 生产代码、测试和脚本的权威规范。
- 项目目标运行时为 Python 3.14，开发、检查和测试使用 Conda 的 `cylang` 环境。
- 所有函数和方法必须具有准确的参数与返回类型；公共 API 使用英文 Google Style Docstring。
- 可导入的生产模块必须使用 `__all__` 明确公共 API。禁止星号导入和无理由的 `Any`、类型忽略或宽泛异常捕获。
- 新增抽象前先尝试提取方法、提取纯函数、数据建模或组合协作对象。
- Ruff 负责格式与 lint，Pyright 负责静态类型检查；忽略规则必须保持最小作用域并用英文解释原因。

## 5. 生成文件与外部产物

- 不直接修改 `cyc/grammar/antlr/`。语法变更应修改 `cyc/grammar/definition/` 后通过既有流程重新生成。
- 不直接手改由生成器维护的大型 registry、Unicode 数据或 `support/support.ll`；修改其权威来源并重新生成。
- 不修改或提交 `node_modules/`、缓存、临时运行目录、编译产物和本地可执行文件，除非任务明确要求更新对应产物。
- `lljit/` 是 Git 子模块。除非任务明确包含该子模块，不在其中产生修改、切换提交或改变子模块引用。

## 6. 测试与验证

先运行最窄的相关测试，再根据影响范围扩大验证。默认在仓库根目录执行：

```bash
conda activate cylang
python -m compileall -q cyc typeflow tools
python -m pytest -q tests/unit/<相关测试文件>.py
python -m pytest -q tests/integration/<相关测试文件>.py
```

触及共享编译器边界时，再运行完整的 `tests/unit`、相关 integration suite 和项目 gate。涉及子项目时使用：

```bash
PYTHONPATH=lljit/src python -m pytest -q lljit/tests
cd ../cy-lang-web && npm run typecheck && npm run build
```

- 不把已有失败误报为本次回归；应先复现基线，再比较变更后的结果并记录差异。
- 测试应验证行为和稳定契约，避免依赖容易变化的完整 IR 文本、临时名称或无关排版。
- 无法运行某项验证时，说明原因、已完成的替代检查和剩余风险。

## 7. Git 自动管理

- 任何会修改仓库内容的任务都必须使用 `$auto-git-commits`，并遵守其中的基线检查、精确暂存、验证和提交规则。
- 每个逻辑完整、可独立 Review 的变更完成后，立即创建一个 Conventional Commit；不得把多个无关变更合并到同一提交。
- 只暂存当前任务产生的文件或 hunk。用户已有的 staged、unstaged、untracked 修改和子模块状态不得混入提交。
- Goal 模式开始修改前，按 Skill 规则从原分支创建 `codex/goal-*` 分支，并将目标内的修改与提交保留在该分支。
- Goal 完成并验证后，先汇总目标分支及提交列表，再询问用户是否合并回原分支；未经确认不得切换、合并、rebase、squash、删除或推送目标分支。
- 自动提交不授权 amend、历史重写、force-push、普通 push 或清理用户文件；这些操作仍需用户明确要求。

## 8. Review 与交付

- 每个修改步骤说明：问题、设计选择、行为保持依据、修改范围和验证结果。
- 最终复核 `git diff`，确认没有生成物、调试代码、过期注释、无关格式化或用户文件混入。
- 交付说明应列出修改的边界、采用的抽象或模式、删除的重复、通过的检查以及仍存在的风险。
- 除 `$auto-git-commits` 规定的自动提交外，未经明确要求，不推送、重写历史、清理用户文件或修改 Git 子模块状态。
