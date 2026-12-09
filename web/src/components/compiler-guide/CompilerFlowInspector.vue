<template>
  <aside class="flow-inspector">
    <header>
      <code>{{ node.code }}</code>
      <h2>{{ node.title }}</h2>
    </header>

    <div class="flow-inspector__io">
      <section>
        <h3>IN</h3>
        <span v-for="item in node.inputs" :key="item">{{ item }}</span>
      </section>
      <section>
        <h3>OUT</h3>
        <span v-for="item in node.outputs" :key="item">{{ item }}</span>
      </section>
    </div>

    <section class="flow-inspector__pseudo">
      <h3>PSEUDOCODE</h3>
      <pre><code>{{ node.pseudocode }}</code></pre>
    </section>

    <section class="flow-inspector__sources">
      <h3>SOURCE</h3>
      <SourceSnippetPanel
        v-for="reference in node.sources"
        :key="reference.id"
        :reference="reference"
        :repository-url="repositoryUrl"
      />
    </section>

    <p class="flow-inspector__description">{{ node.description }}</p>

    <section v-if="node.example" class="flow-inspector__example">
      <h3>EXAMPLE · SAME PROGRAM</h3>
      <div class="flow-inspector__example-block">
        <span>统一输入</span>
        <pre><code>{{ node.example.source }}</code></pre>
      </div>
      <div class="flow-inspector__example-block">
        <span>进入本步</span>
        <pre><code>{{ node.example.before }}</code></pre>
      </div>
      <div class="flow-inspector__example-arrow" aria-hidden="true">↓</div>
      <div class="flow-inspector__example-block flow-inspector__example-block--after">
        <span>本步之后</span>
        <pre><code>{{ node.example.after }}</code></pre>
      </div>
      <p>{{ node.example.explanation }}</p>
    </section>

    <section v-if="node.qa?.length" class="flow-inspector__qa">
      <h3>QA</h3>
      <details v-for="item in node.qa" :key="item.question">
        <summary>{{ item.question }}</summary>
        <p>{{ item.answer }}</p>
      </details>
    </section>
  </aside>
</template>

<script setup lang="ts">
import SourceSnippetPanel from '@/components/compiler-guide/SourceSnippetPanel.vue';
import type { CompilerFlowNode } from '@/types/compilerGuide';

defineProps<{
  node: CompilerFlowNode;
  repositoryUrl: string;
}>();
</script>

<style scoped>
.flow-inspector {
  padding: 24px;
  border-left: 1px solid var(--cy-line-soft);
  background: rgba(11, 18, 25, 0.94);
}

.flow-inspector header code {
  color: var(--cy-accent);
  font-size: 12px;
}

.flow-inspector header h2 {
  margin: 6px 0 0;
  font-size: 22px;
  line-height: 1.25;
}

.flow-inspector__description {
  margin: 24px 0 0;
  padding-top: 16px;
  color: #ffffff;
  border-top: 1px solid var(--cy-line-soft);
  font-size: 13px;
  line-height: 1.65;
}

.flow-inspector__io {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 18px;
  margin-top: 24px;
}

.flow-inspector h3 {
  margin: 0 0 9px;
  color: var(--cy-subtle);
  font-family: var(--cy-font-mono);
  font-size: 10px;
  letter-spacing: 0.12em;
}

.flow-inspector__io span {
  display: table;
  margin-top: 6px;
  padding: 4px 7px;
  color: #c8d6e1;
  border: 1px solid var(--cy-line-soft);
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.025);
  font-family: var(--cy-font-mono);
  font-size: 11px;
}

.flow-inspector__pseudo,
.flow-inspector__example,
.flow-inspector__qa,
.flow-inspector__sources {
  margin-top: 24px;
}

.flow-inspector__example-block {
  margin-top: 10px;
}

.flow-inspector__example-block > span {
  display: block;
  margin-bottom: 5px;
  color: var(--cy-subtle);
  font-size: 11px;
  font-weight: 700;
}

.flow-inspector__example-block pre {
  margin: 0;
  overflow: hidden;
  padding: 11px 12px;
  border: 1px solid var(--cy-line-soft);
  border-radius: 6px;
  background: #070c11;
}

.flow-inspector__example-block code {
  color: #cbd8e3;
  font-family: var(--cy-font-mono);
  font-size: 11px;
  line-height: 1.55;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.flow-inspector__example-block--after pre {
  border-color: rgba(50, 211, 182, 0.36);
  background: rgba(50, 211, 182, 0.045);
}

.flow-inspector__example-arrow {
  padding-top: 7px;
  color: var(--cy-accent);
  text-align: center;
}

.flow-inspector__example > p {
  margin: 11px 0 0;
  color: #ffffff;
  font-size: 12px;
  line-height: 1.6;
}

.flow-inspector__qa details {
  border-top: 1px solid var(--cy-line-soft);
}

.flow-inspector__qa details:last-child {
  border-bottom: 1px solid var(--cy-line-soft);
}

.flow-inspector__qa summary {
  padding: 10px 0;
  color: #d7e3ec;
  cursor: pointer;
  font-size: 12px;
  font-weight: 700;
}

.flow-inspector__qa details p {
  margin: 0;
  padding: 0 0 12px;
  color: var(--cy-muted);
  font-size: 12px;
  line-height: 1.6;
}

.flow-inspector__pseudo pre {
  margin: 0;
  overflow-x: auto;
  padding: 15px;
  border: 1px solid var(--cy-line-soft);
  border-radius: 7px;
  background: #070c11;
}

.flow-inspector__pseudo code {
  color: #cbd8e3;
  font-family: var(--cy-font-mono);
  font-size: 12px;
  line-height: 1.65;
}

@media (max-width: 960px) {
  .flow-inspector {
    border-top: 1px solid var(--cy-line-soft);
    border-left: 0;
  }
}
</style>
