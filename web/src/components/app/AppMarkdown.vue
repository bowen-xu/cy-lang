<template>
  <div class="app-markdown" v-html="html" />
</template>

<script setup lang="ts">
import { computed } from 'vue';

const props = defineProps<{
  source: string;
}>();

const html = computed(() => renderMarkdown(props.source));

function renderMarkdown(source: string): string {
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  const blocks: string[] = [];
  let paragraph: string[] = [];
  let list: string[] = [];
  let code: string[] = [];
  let inCode = false;

  function flushParagraph(): void {
    if (paragraph.length === 0) {
      return;
    }
    blocks.push(`<p>${renderInline(paragraph.join(' '))}</p>`);
    paragraph = [];
  }

  function flushList(): void {
    if (list.length === 0) {
      return;
    }
    blocks.push(`<ul>${list.map((item) => `<li>${renderInline(item)}</li>`).join('')}</ul>`);
    list = [];
  }

  function flushCode(): void {
    blocks.push(`<pre><code>${escapeHtml(code.join('\n'))}</code></pre>`);
    code = [];
  }

  for (const line of lines) {
    if (line.startsWith('```')) {
      if (inCode) {
        flushCode();
        inCode = false;
      } else {
        flushParagraph();
        flushList();
        inCode = true;
      }
      continue;
    }

    if (inCode) {
      code.push(line);
      continue;
    }

    const heading = line.match(/^(#{2,4})\s+(.+)$/);
    if (heading) {
      flushParagraph();
      flushList();
      const level = heading[1].length;
      blocks.push(`<h${level}>${renderInline(heading[2])}</h${level}>`);
      continue;
    }

    const bullet = line.match(/^\s*-\s+(.+)$/);
    if (bullet) {
      flushParagraph();
      list.push(bullet[1]);
      continue;
    }

    if (line.trim() === '') {
      flushParagraph();
      flushList();
      continue;
    }

    flushList();
    paragraph.push(line.trim());
  }

  if (inCode) {
    flushCode();
  }
  flushParagraph();
  flushList();

  return blocks.join('');
}

function renderInline(value: string): string {
  return escapeHtml(value)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
</script>

<style scoped>
.app-markdown {
  display: grid;
  gap: 14px;
  color: var(--cy-muted);
  font-size: 15px;
  line-height: 1.78;
}

.app-markdown :deep(h2),
.app-markdown :deep(h3),
.app-markdown :deep(h4) {
  margin: 14px 0 0;
  color: var(--cy-text);
  letter-spacing: 0;
  line-height: 1.25;
}

.app-markdown :deep(h2) {
  font-size: 24px;
}

.app-markdown :deep(h3) {
  font-size: 18px;
}

.app-markdown :deep(h4) {
  font-size: 15px;
}

.app-markdown :deep(p),
.app-markdown :deep(ul) {
  margin: 0;
}

.app-markdown :deep(ul) {
  display: grid;
  gap: 7px;
  padding-left: 20px;
}

.app-markdown :deep(li::marker) {
  color: var(--cy-accent);
}

.app-markdown :deep(code) {
  padding: 2px 5px;
  color: #d8eee9;
  border: 1px solid rgba(148, 163, 184, 0.13);
  border-radius: 5px;
  background: rgba(255, 255, 255, 0.045);
  font-size: 0.9em;
}

.app-markdown :deep(pre) {
  overflow: auto;
  padding: 13px 14px;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: var(--cy-code);
}

.app-markdown :deep(pre code) {
  padding: 0;
  border: 0;
  background: transparent;
  color: #d8e4ec;
  font-size: 13px;
  line-height: 1.6;
}

.app-markdown :deep(strong) {
  color: var(--cy-text);
  font-weight: 700;
}
</style>
