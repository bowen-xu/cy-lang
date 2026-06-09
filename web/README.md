# Cy Programming Language

`web/` 是 Cy 编程语言网站和交互式学习页面。它不是单纯的 Web IDE：主页负责介绍语言定位，学习页围绕 `User-guide.md` 和 `web/examples` 提供可编辑、可运行、可恢复默认的课程体验。

## 技术栈

- Vue 3
- TypeScript
- Vite
- Pinia
- Vue Router
- Element Plus
- axios
- Composition API，使用 `<script setup lang="ts">`

## UI 基线

实现参考 `pure-admin/vue-pure-admin` 和精简版 `pure-admin/pure-admin-thin` 的 Element Plus 中后台布局思路。

- 许可证：MIT，免费开源，可商用。
- 使用方式：只参考布局、暗色主题、导航和通用组件组织方式。
- 约束：没有拷贝第三方模板源码，不依赖模板内部权限、动态路由、Mock、国际化或后台业务逻辑。
- 定制方式：通过 Element Plus 组件、项目封装组件、CSS 变量和 scoped 样式完成，不修改 Element Plus 或第三方模板源码。

## 本地运行

```bash
npm install
npm run dev
```

默认访问：

```text
http://127.0.0.1:5173/
```

验证：

```bash
npm run typecheck
npm run build
```

## 目录结构

```text
web/
  examples/          # 独立 .cy 学习示例和 lesson.json 元数据
  src/
    api/             # axios API client
    components/app/  # 项目级二次封装组件
    components/layout/
    router/
    stores/          # Pinia store
    styles/
    types/
    utils/
    views/
  uiux/              # UI 设计文档和静态原型
  user-code/         # 用户保存代码的根目录
```

## 示例扩展

新增学习示例时，在 `web/examples/<section>/` 下添加 `.cy` 文件，并可选添加或更新同目录 `lesson.json`：

```json
{
  "section": "基础语法",
  "lessons": {
    "variables.cy": {
      "title": "基本类型和变量",
      "summary": "学习显式类型标注、类型推断、bool、str 和 int64 的基础用法。",
      "guideSection": "基本类型和变量",
      "order": 10,
      "concepts": [
        "变量可以由初始化表达式推断类型。",
        "也可以显式写出 count: int64 这类类型标注。"
      ]
    }
  }
}
```

开发期 `/api/examples` 会扫描 `web/examples/**/*.cy`。如果缺少 `lesson.json`，页面会从路径和文件名生成默认学习条目。

## 开发期 API

Vite 开发服务器提供最小 API：

- `GET /api/examples`
- `POST /api/run`
- `POST /api/user-code/save`

`/api/run` 会把当前编辑器内容写入 `web/.tmp-run/`，再调用仓库根目录的 `./cy run <file>`。`/api/user-code/save` 只允许写入 `web/user-code` 下，并拒绝绝对路径、路径穿越和非 `.cy` 文件名。

生产环境如果拆分为独立后端，应保持这些接口的请求/响应结构不变。
