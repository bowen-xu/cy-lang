<template>
  <div class="app-markdown" v-html="html" />
</template>

<script setup lang="ts">
import { computed } from 'vue';

import {
  cyBuiltinKeywords,
  cyKeywords,
  cyLiterals,
  cyOperatorKeywords,
  cyOperators,
  cyTypeKeywords
} from '@/editor/cyMonarch.generated';

const props = defineProps<{
  source: string;
}>();

const cyKeywordSet = new Set<string>(cyKeywords);
const cyOperatorKeywordSet = new Set<string>(cyOperatorKeywords);
const cyBuiltinKeywordSet = new Set<string>(cyBuiltinKeywords);
const cyLiteralSet = new Set<string>(cyLiterals);
const cyTypeKeywordSet = new Set<string>(cyTypeKeywords);
const cyOperatorList = [...cyOperators].sort((left, right) => right.length - left.length);

const html = computed(() => renderMarkdown(props.source));

function renderMarkdown(source: string): string {
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  const blocks: string[] = [];
  let paragraph: string[] = [];
  let list: string[] = [];
  let code: string[] = [];
  let codeLanguage = '';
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
    const languageClass = codeLanguage ? ` language-${escapeAttribute(codeLanguage)}` : '';
    const renderedCode = codeLanguage === 'cy'
      ? highlightCyCode(sourceCode)
      : escapeHtml(sourceCode);
    blocks.push(`<pre class="app-markdown__code-block${languageClass}"><code class="${languageClass.trim()}">${renderedCode}</code></pre>`);
    code = [];
    codeLanguage = '';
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
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
}

function highlightCyCode(source: string): string {
  let rendered = '';
  let index = 0;

  while (index < source.length) {
    const char = source[index];
    const nextThree = source.slice(index, index + 3);

    if (char === '#') {
      const end = source.indexOf('\n', index);
      const stop = end === -1 ? source.length : end;
      rendered += tokenSpan('comment', source.slice(index, stop));
      index = stop;
      continue;
    }

    if (nextThree === '"""' || nextThree === "'''") {
      const quote = nextThree;
      const end = source.indexOf(quote, index + 3);
      const stop = end === -1 ? source.length : end + 3;
      rendered += tokenSpan('string', source.slice(index, stop));
      index = stop;
      continue;
    }

    if (char === '"' || char === "'") {
      const stop = readQuotedString(source, index, char);
      rendered += tokenSpan('string', source.slice(index, stop));
      index = stop;
      continue;
    }

    const number = source.slice(index).match(/^(?:0[xX][0-9a-fA-F]+|0[oO][0-7]+|0[bB][01]+|\d*\.\d+(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+|\d+)/);
    if (number) {
      rendered += tokenSpan('number', number[0]);
      index += number[0].length;
      continue;
    }

    const identifier = source.slice(index).match(/^[A-Za-z_]\w*/);
    if (identifier) {
      const word = identifier[0];
      rendered += tokenSpan(cyTokenClass(word), word);
      index += word.length;
      continue;
    }

    const operator = cyOperatorList.find((candidate) => source.startsWith(candidate, index));
    if (operator) {
      rendered += tokenSpan('operator', operator);
      index += operator.length;
      continue;
    }

    if ('{}[]()'.includes(char)) {
      rendered += tokenSpan('delimiter', char);
      index += 1;
      continue;
    }

    rendered += escapeHtml(char);
    index += 1;
  }

  return rendered;
}

function readQuotedString(source: string, start: number, quote: string): number {
  let index = start + 1;
  while (index < source.length) {
    if (source[index] === '\\') {
      index += 2;
      continue;
    }
    if (source[index] === quote) {
      return index + 1;
    }
    index += 1;
  }
  return source.length;
}

function cyTokenClass(word: string): string {
  if (cyKeywordSet.has(word)) {
    return 'keyword';
  }
  if (cyOperatorKeywordSet.has(word)) {
    return 'operator-keyword';
  }
  if (cyBuiltinKeywordSet.has(word)) {
    return 'builtin';
  }
  if (cyLiteralSet.has(word)) {
    return 'literal';
  }
  if (cyTypeKeywordSet.has(word)) {
    return 'type';
  }
  return 'identifier';
}

function tokenSpan(token: string, value: string): string {
  return `<span class="cy-md-token cy-md-token--${token}">${escapeHtml(value)}</span>`;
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

.app-markdown :deep(.cy-md-token--keyword) {
  color: #77d5ff;
  font-weight: 700;
}

.app-markdown :deep(.cy-md-token--operator-keyword),
.app-markdown :deep(.cy-md-token--operator) {
  color: #d8a7ff;
}

.app-markdown :deep(.cy-md-token--builtin) {
  color: #8df0d8;
}

.app-markdown :deep(.cy-md-token--type) {
  color: #f2d277;
}

.app-markdown :deep(.cy-md-token--literal),
.app-markdown :deep(.cy-md-token--number) {
  color: #ffb88a;
}

.app-markdown :deep(.cy-md-token--string) {
  color: #f2d277;
}

.app-markdown :deep(.cy-md-token--comment) {
  color: #718195;
  font-style: italic;
}

.app-markdown :deep(.cy-md-token--delimiter) {
  color: #9fb0c0;
}

.app-markdown :deep(strong) {
  color: var(--cy-text);
  font-weight: 700;
}
</style>
