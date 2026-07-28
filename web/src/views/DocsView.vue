<template>
  <div class="docs-view page-section">
    <p class="cy-eyebrow">Docs</p>
    <h1>实现参考文档</h1>
    <p class="docs-view__intro">
      Web 站点的文案、示例和运行能力应与仓库内文档保持一致。下面是实现时需要优先对齐的文档。
    </p>

    <div class="docs-view__grid">
      <article v-for="doc in docs" :key="doc.path" class="docs-view__card cy-card">
        <ElTag effect="dark">{{ doc.tag }}</ElTag>
        <h2>{{ doc.title }}</h2>
        <p>{{ doc.desc }}</p>
        <code>{{ doc.path }}</code>
      </article>
    </div>
  </div>
</template>

<script setup lang="ts">
const docs = [
  {
    tag: 'guide',
    title: 'Cy User Guide',
    path: 'User-guide.md',
    desc: '学习页内容主线，提供章节顺序、示例主题、概念解释和常见坑。'
  },
  {
    tag: 'grammar',
    title: '语言语法设计',
    path: '.codex/design/grammar.md',
    desc: '首页语言定位和语义描述依据，覆盖 RAII、引用、variant、泛型等核心概念。'
  },
  {
    tag: 'compiler',
    title: '编译器架构',
    path: '.codex/design/architecture.md',
    desc: '解释 Cy 从解析、HIR、MIR 到 LLVM/JIT 的完整流程。'
  },
  {
    tag: 'pipeline',
    title: '编译流水线',
    path: '.codex/design/compiler-pipeline.md',
    desc: '后端运行接口的调用依据，避免前端重复实现编译流程。'
  }
];
</script>

<style scoped>
.docs-view {
  padding-top: 38px;
}

.docs-view h1 {
  margin: 0;
  font-size: clamp(32px, 5vw, 58px);
  letter-spacing: 0;
}

.docs-view__intro {
  max-width: 760px;
  margin: 14px 0 26px;
  color: var(--cy-muted);
  line-height: 1.72;
}

.docs-view__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.docs-view__card {
  padding: 20px;
}

.docs-view__card h2 {
  margin: 16px 0 8px;
}

.docs-view__card p {
  color: var(--cy-muted);
  line-height: 1.65;
}

.docs-view__card code {
  display: inline-block;
  margin-top: 8px;
  color: var(--cy-accent);
}

@media (max-width: 760px) {
  .docs-view__grid {
    grid-template-columns: 1fr;
  }
}
</style>
