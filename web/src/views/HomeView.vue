<template>
  <div class="home-view">
    <section class="home-view__hero page-section">
      <div class="home-view__copy">
        <p class="cy-eyebrow">A systems language with a Python-shaped surface</p>
        <h1>Cy Programming Language</h1>
        <p>
          Cy 用接近 Python 的缩进语法表达接近 C++ 的确定性资源管理。它强调值语义、
          RAII、显式引用和可读的泛型，让系统编程更直接，也更容易被学习。
        </p>
        <div class="home-view__actions">
          <AppButton type="primary" size="large" :icon="CaretRight" @click="router.push('/learn')">
            开始交互式学习
          </AppButton>
          <AppButton size="large" :icon="Document" @click="router.push('/docs')">
            阅读文档
          </AppButton>
        </div>
        <div class="home-view__facts">
          <div><strong>RAII</strong><span>确定性析构和值语义</span></div>
          <div><strong>LLVM</strong><span>面向编译和 JIT 的实现路线</span></div>
          <div><strong>Guide</strong><span>逐节示例可编辑运行</span></div>
        </div>
      </div>

      <aside class="home-view__code cy-card" aria-label="首页代码预览">
        <div class="home-view__code-head">
          <span>examples/quick-start/hello.cy</span>
          <ElTag type="success" effect="dark">success</ElTag>
        </div>
        <pre class="cy-mono"><span class="cy-code-token-keyword">def</span> <span class="cy-code-token-fn">main</span>() -&gt; int64:
    print(<span class="cy-code-token-string">"Hello, Cy!"</span>)
    <span class="cy-code-token-keyword">return</span> <span class="cy-code-token-number">0</span>

<span class="cy-code-token-comment"># 语法轻，资源语义明确。</span></pre>
        <div class="home-view__terminal cy-mono">stdout  Hello, Cy!
exit    0</div>
      </aside>
    </section>

    <section class="page-section home-view__section">
      <div class="home-view__section-head">
        <div>
          <p class="cy-eyebrow">Overall impression</p>
          <h2>先认识语言，再动手运行</h2>
        </div>
        <p>
          首页像语言官网：说明 Cy 为什么存在、适合什么场景、如何开始。交互式运行能力放在学习路径中，
          而不是把整个站点做成单一在线 IDE。
        </p>
      </div>

      <div class="home-view__features">
        <article v-for="feature in features" :key="feature.title" class="cy-card home-view__feature">
          <ElTag :type="feature.type" effect="dark">{{ feature.tag }}</ElTag>
          <h3>{{ feature.title }}</h3>
          <p>{{ feature.text }}</p>
        </article>
      </div>
    </section>

    <section class="page-section home-view__learn-cta cy-card">
      <div>
        <p class="cy-eyebrow">Interactive guide</p>
        <h2>User-guide 驱动的学习路径</h2>
        <p>
          每个学习点都包含说明文字、概念要点和独立 `.cy` 示例。学习页支持编辑、运行、
          错误查看和示例还原。
        </p>
      </div>
      <AppButton type="primary" size="large" :icon="Reading" @click="router.push('/learn')">
        进入学习页
      </AppButton>
    </section>
  </div>
</template>

<script setup lang="ts">
import { CaretRight, Document, Reading } from '@element-plus/icons-vue';
import { useRouter } from 'vue-router';

import AppButton from '@/components/app/AppButton.vue';

const router = useRouter();

const features = [
  {
    tag: 'syntax',
    type: 'success' as const,
    title: '简洁缩进语法',
    text: '接近 Python 的表面语法，降低阅读成本；显式类型在需要约束和存储语义时出现。'
  },
  {
    tag: 'semantics',
    type: 'success' as const,
    title: '确定性资源模型',
    text: '值语义、RAII、__del__、显式 ref 和 cref 让资源生命周期更可控。'
  },
  {
    tag: 'compiler',
    type: 'warning' as const,
    title: '编译器优先',
    text: '示例通过本机后端调用 Cy 编译器，完整展示 stdout、stderr 和 exit code。'
  },
  {
    tag: 'learning',
    type: 'info' as const,
    title: 'User-guide 驱动',
    text: '每个学习点由文字和独立 .cy 示例组成，新增示例文件即可扩展课程。'
  }
];
</script>

<style scoped>
.home-view__hero {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(420px, 0.78fr);
  gap: 34px;
  align-items: center;
  min-height: calc(100vh - 72px);
  padding: 54px 0;
}

.home-view__copy h1 {
  max-width: 720px;
  margin: 0;
  color: var(--cy-text);
  font-size: clamp(48px, 8vw, 96px);
  line-height: 0.96;
  letter-spacing: 0;
}

.home-view__copy p {
  max-width: 720px;
  margin: 22px 0 0;
  color: var(--cy-muted);
  font-size: 18px;
  line-height: 1.78;
}

.home-view__actions,
.home-view__facts {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 28px;
}

.home-view__facts {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.home-view__facts div {
  padding: 14px;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.035);
}

.home-view__facts strong,
.home-view__facts span {
  display: block;
}

.home-view__facts span {
  margin-top: 4px;
  color: var(--cy-subtle);
  font-size: 13px;
}

.home-view__code {
  overflow: hidden;
}

.home-view__code-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--cy-line-soft);
  color: var(--cy-muted);
  font-size: 13px;
}

.home-view__code pre {
  padding: 22px;
  overflow: auto;
  color: #d7e4ed;
  background: var(--cy-code);
  font-size: 14px;
  line-height: 1.7;
}

.home-view__terminal {
  padding: 14px 18px;
  color: var(--cy-accent);
  border-top: 1px solid var(--cy-line-soft);
  background: #080d12;
  font-size: 13px;
  white-space: pre-line;
}

.home-view__section {
  padding: 28px 0 44px;
}

.home-view__section-head {
  display: grid;
  grid-template-columns: minmax(0, 0.9fr) minmax(0, 1fr);
  gap: 32px;
  align-items: end;
  margin-bottom: 20px;
}

.home-view__section-head h2,
.home-view__learn-cta h2 {
  margin: 0;
  font-size: clamp(28px, 4vw, 44px);
  letter-spacing: 0;
}

.home-view__section-head p,
.home-view__learn-cta p {
  margin: 0;
  color: var(--cy-muted);
  line-height: 1.7;
}

.home-view__features {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.home-view__feature {
  padding: 18px;
}

.home-view__feature h3 {
  margin: 16px 0 8px;
}

.home-view__feature p {
  margin: 0;
  color: var(--cy-muted);
  line-height: 1.62;
}

.home-view__learn-cta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 22px;
  padding: 24px;
}

@media (max-width: 980px) {
  .home-view__hero,
  .home-view__section-head,
  .home-view__features {
    grid-template-columns: 1fr;
  }

  .home-view__hero {
    min-height: auto;
  }
}

@media (max-width: 720px) {
  .home-view__facts,
  .home-view__features,
  .home-view__learn-cta {
    grid-template-columns: 1fr;
  }

  .home-view__learn-cta {
    align-items: stretch;
    flex-direction: column;
  }
}
</style>
