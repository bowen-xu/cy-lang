import lessonIndex from '../../examples/learn.index.json';
import type { LessonExample, LessonListItem } from '@/types/learn';

interface LessonIndex {
  sections: Array<{
    title: string;
    items: Array<MarkdownLessonMeta & { markdown: string }>;
  }>;
}

interface MarkdownLessonMeta {
  title: string;
  summary: string;
  guideSection?: string;
  code: string;
  files?: string[];
  concepts: string[];
}

const sourceModules = import.meta.glob('../../examples/**/*.cy', {
  query: '?raw',
  import: 'default'
}) as Record<string, () => Promise<string>>;

const markdownModules = import.meta.glob('../../examples/**/*.md', {
  query: '?raw',
  import: 'default'
}) as Record<string, () => Promise<string>>;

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
      files: Array.isArray(data.files) ? data.files : [],
      concepts: Array.isArray(data.concepts) ? data.concepts : []
    },
    body: raw.slice(match[0].length).trimEnd()
  };
}

export function loadFallbackExamples(): LessonListItem[] {
  const examples: LessonListItem[] = [];

  for (const section of (lessonIndex as LessonIndex).sections) {
    for (const item of section.items) {
      examples.push({
        id: item.code.replace(/\.cy$/, ''),
        title: item.title,
        summary: item.summary,
        section: section.title,
        guideSection: item.guideSection ?? item.title,
        order: examples.length + 1,
        path: item.code,
        concepts: item.concepts
      });
    }
  }

  return examples;
}

export async function loadFallbackExample(exampleId: string): Promise<LessonExample | null> {
  let order = 0;

  for (const section of (lessonIndex as LessonIndex).sections) {
    for (const item of section.items) {
      order += 1;
      const id = item.code.replace(/\.cy$/, '');
      if (id !== exampleId) {
        continue;
      }

      const markdownLoader = markdownModules[`../../examples/${item.markdown}`];
      if (!markdownLoader) {
        throw new Error(`${item.markdown} 不存在`);
      }

      const filePaths = uniquePaths([item.code, ...(item.files ?? [])]);
      const sourceLoaders = filePaths.map((path) => {
        const loader = sourceModules[`../../examples/${path}`];
        if (!loader) {
          throw new Error(`${item.markdown} 指向的 ${path} 不存在`);
        }
        return loader;
      });

      const [markdown, ...sources] = await Promise.all([markdownLoader(), ...sourceLoaders.map((loader) => loader())]);
      const files = filePaths.map((path, index) => {
        return {
          path,
          source: sources[index].trimEnd(),
          isEntry: path === item.code || undefined
        };
      });
      const entryFile = files.find((file) => file.isEntry) ?? files[0];
      const { meta, body } = parseMarkdownLesson(markdown, item.markdown);
      const entryPath = entryFile?.path ?? meta.code;

      return {
        id,
        title: meta.title,
        summary: meta.summary,
        section: section.title,
        guideSection: meta.guideSection ?? meta.title,
        order,
        path: entryPath,
        concepts: meta.concepts,
        markdown: body,
        codeFenceHighlights: [],
        entryPath,
        files,
        defaultSource: entryFile?.source ?? ''
      };
    }
  }

  return null;
}

function uniquePaths(paths: string[]): string[] {
  return [...new Set(paths.map((path) => path.trim()).filter(Boolean))];
}
