import lessonIndex from '../../examples/learn.index.json';
import type { LessonExample } from '@/types/learn';

interface LessonIndex {
  sections: Array<{
    title: string;
    items: string[];
  }>;
}

interface MarkdownLessonMeta {
  title: string;
  summary: string;
  guideSection?: string;
  code: string;
  concepts: string[];
}

const sourceModules = import.meta.glob('../../examples/**/*.cy', {
  eager: true,
  query: '?raw',
  import: 'default'
}) as Record<string, string>;

const markdownModules = import.meta.glob('../../examples/**/*.md', {
  eager: true,
  query: '?raw',
  import: 'default'
}) as Record<string, string>;

function parseMarkdownLesson(raw: string, markdownPath: string): { meta: MarkdownLessonMeta; body: string } {
  const match = raw.match(/^---\n([\s\S]*?)\n---\n?/);
  if (!match) {
    throw new Error(`${markdownPath} 缺少 front matter`);
  }

  const data: Record<string, string | string[]> = {};
  const lines = match[1].split('\n');

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (!line.trim()) {
      continue;
    }

    const scalar = line.match(/^([A-Za-z][\w-]*):\s*(.*)$/);
    if (!scalar) {
      throw new Error(`${markdownPath} front matter 语法错误: ${line}`);
    }

    const [, key, value] = scalar;
    if (value !== '') {
      data[key] = value;
      continue;
    }

    const items: string[] = [];
    while (lines[index + 1]?.startsWith('  - ')) {
      index += 1;
      items.push(lines[index].slice(4));
    }
    data[key] = items;
  }

  for (const key of ['title', 'summary', 'code'] as const) {
    if (typeof data[key] !== 'string' || !data[key]) {
      throw new Error(`${markdownPath} front matter 缺少 ${key}`);
    }
  }

  return {
    meta: {
      title: String(data.title),
      summary: String(data.summary),
      guideSection: typeof data.guideSection === 'string' ? data.guideSection : String(data.title),
      code: String(data.code),
      concepts: Array.isArray(data.concepts) ? data.concepts : []
    },
    body: raw.slice(match[0].length).trimEnd()
  };
}

export function loadFallbackExamples(): LessonExample[] {
  const examples: LessonExample[] = [];

  for (const section of (lessonIndex as LessonIndex).sections) {
    for (const markdownItem of section.items) {
      const markdown = markdownModules[`../../examples/${markdownItem}`];
      if (!markdown) {
        throw new Error(`${markdownItem} 不存在`);
      }

      const { meta, body } = parseMarkdownLesson(markdown, markdownItem);
      const source = sourceModules[`../../examples/${meta.code}`];
      if (!source) {
        throw new Error(`${markdownItem} 指向的 ${meta.code} 不存在`);
      }

      examples.push({
        id: meta.code.replace(/\.cy$/, ''),
        title: meta.title,
        summary: meta.summary,
        section: section.title,
        guideSection: meta.guideSection ?? meta.title,
        order: examples.length + 1,
        path: meta.code,
        concepts: meta.concepts,
        markdown: body,
        codeFenceHighlights: [],
        defaultSource: source.trimEnd()
      });
    }
  }

  return examples;
}
