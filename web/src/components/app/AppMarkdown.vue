<template>
  <div class="app-markdown" :style="codeThemeVariables" v-html="html" />
</template>

<script setup lang="ts">
import { computed } from 'vue';

import { codeThemeCssVariables } from '@/editor/cyCodeTheme';
import { renderCySnippetHtml } from '@/editor/highlightCySnippet';
import type { LessonCodeFenceHighlight } from '@/types/learn';

const props = defineProps<{
  source: string;
  codeFenceHighlights?: LessonCodeFenceHighlight[];
}>();

const codeThemeVariables = codeThemeCssVariables();
const html = computed(() => renderMarkdown(props.source, props.codeFenceHighlights ?? []));

function renderMarkdown(source: string, codeFenceHighlights: LessonCodeFenceHighlight[]): string {
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  const blocks: string[] = [];
  let paragraph: string[] = [];
  let list: string[] = [];
  let code: string[] = [];
  let codeLanguage = '';
  let codeFenceIndex = 0;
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
    const sourceCode = code.join('\n');
    const language = escapeAttribute(codeLanguage);
    const languageClass = language ? ` language-${language}` : '';
    const fenceHighlight = codeLanguage === 'cy'
      ? codeFenceHighlights.find((item) => item.index === codeFenceIndex && item.language === 'cy')
      : undefined;
    const renderedCode = codeLanguage === 'cy'
      ? renderCySnippetHtml(sourceCode, fenceHighlight?.tokens ?? [])
      : escapeHtml(sourceCode);

    blocks.push(`<pre class="app-markdown__code-block${languageClass}"><code class="${languageClass.trim()}">${renderedCode}</code></pre>`);
    code = [];
    codeLanguage = '';
    codeFenceIndex += 1;
  }

  for (const line of lines) {
    if (line.startsWith('```')) {
      if (inCode) {
        flushCode();
        inCode = false;
      } else {
        flushParagraph();
        flushList();
        codeLanguage = line.slice(3).trim().split(/\s+/)[0] ?? '';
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
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_match, label: string, href: string) => {
      if (!isSafeLinkHref(href)) {
        return label;
      }
      return `<a class="app-markdown__link" href="${escapeHtmlAttribute(href)}">${label}</a>`;
    });
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function escapeAttribute(value: string): string {
  return value.replace(/[^\w-]/g, '');
}

function escapeHtmlAttribute(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function isSafeLinkHref(value: string): boolean {
  return /^\/learn\/[\w/-]+$/.test(value) || /^https?:\/\/[^\s<>"']+$/.test(value);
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
  color: var(--cy-code-foreground);
  border: 1px solid rgba(148, 163, 184, 0.13);
  border-radius: 5px;
  background: rgba(255, 255, 255, 0.045);
  font-size: 0.9em;
}

.app-markdown :deep(a) {
  color: var(--cy-accent);
  text-decoration: none;
  border-bottom: 1px solid rgba(45, 212, 191, 0.42);
}

.app-markdown :deep(a:hover) {
  color: var(--cy-accent-strong);
  border-bottom-color: currentColor;
}

.app-markdown :deep(pre) {
  overflow: auto;
  padding: 13px 14px;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: var(--cy-code-background);
}

.app-markdown :deep(pre code) {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--cy-code-foreground);
  font-size: 13px;
  line-height: 1.6;
}

.app-markdown :deep(.cy-code-token--keyword) {
  color: var(--cy-code-keyword);
  font-weight: 700;
}

.app-markdown :deep(.cy-code-token--control-keyword) {
  color: var(--cy-code-control-keyword);
}

.app-markdown :deep(.cy-code-token--operator-keyword) {
  color: var(--cy-code-operator-keyword);
}

.app-markdown :deep(.cy-code-token--operator) {
  color: var(--cy-code-operator);
}

.app-markdown :deep(.cy-code-token--builtin) {
  color: var(--cy-code-builtin);
}

.app-markdown :deep(.cy-code-token--type) {
  color: var(--cy-code-type);
}

.app-markdown :deep(.cy-code-token--class) {
  color: var(--cy-code-class);
}

.app-markdown :deep(.cy-code-token--interface) {
  color: var(--cy-code-interface);
}

.app-markdown :deep(.cy-code-token--type-parameter) {
  color: var(--cy-code-type-parameter);
}

.app-markdown :deep(.cy-code-token--function) {
  color: var(--cy-code-function);
}

.app-markdown :deep(.cy-code-token--module) {
  color: var(--cy-code-module);
}

.app-markdown :deep(.cy-code-token--decorator) {
  color: var(--cy-code-decorator);
}

.app-markdown :deep(.cy-code-token--variable) {
  color: var(--cy-code-variable);
}

.app-markdown :deep(.cy-code-token--identifier) {
  color: var(--cy-code-identifier);
}

.app-markdown :deep(.cy-code-token--literal),
.app-markdown :deep(.cy-code-token--number) {
  color: var(--cy-code-number);
}

.app-markdown :deep(.cy-code-token--string) {
  color: var(--cy-code-string);
}

.app-markdown :deep(.cy-code-token--comment) {
  color: var(--cy-code-comment);
}

.app-markdown :deep(.cy-code-token--delimiter) {
  color: var(--cy-code-delimiter);
}

.app-markdown :deep(strong) {
  color: var(--cy-text);
  font-weight: 700;
}
</style>
