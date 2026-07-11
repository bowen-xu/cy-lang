import { readFile, realpath, stat } from 'node:fs/promises';
import { join, relative, resolve, sep } from 'node:path';

import { examplesRoot } from './paths';
import { highlightSource } from './runner';
import type {
  HighlightResult,
  LessonCodeFenceHighlight,
  LessonExample,
  LessonFile,
  LessonIndex,
  LessonListItem,
  LessonResolvedPaths,
  MarkdownLessonMeta
} from './types';

const lessonCache = new Map<string, { key: string; value: LessonExample }>();
const highlightCache = new Map<string, { key: string; value: LessonCodeFenceHighlight[] }>();

export function parseMarkdownLesson(raw: string, markdownPath: string): { meta: MarkdownLessonMeta; body: string } {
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

export async function scanExamples(): Promise<LessonListItem[]> {
  const index = JSON.parse(await readFile(join(examplesRoot, 'learn.index.json'), 'utf8')) as LessonIndex;
  const examples: LessonListItem[] = [];

  for (const section of index.sections) {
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

export async function loadLesson(exampleId: string): Promise<LessonExample> {
  const index = JSON.parse(await readFile(join(examplesRoot, 'learn.index.json'), 'utf8')) as LessonIndex;
  let order = 0;

  for (const section of index.sections) {
    for (const item of section.items) {
      order += 1;
      const id = item.code.replace(/\.cy$/, '');
      if (id !== exampleId) {
        continue;
      }

      const markdownItem = item.markdown;
      const paths = await resolveLessonPaths(markdownItem, item);
      const key = await lessonCacheKey(paths);
      const cached = lessonCache.get(id);
      if (cached?.key === key) {
        return cached.value;
      }

      const markdownRaw = await readFile(paths.markdownPath, 'utf8');
      const { meta, body } = parseMarkdownLesson(markdownRaw, markdownItem);
      const files = await readLessonFiles(paths);
      const entryFile = files.find((file) => file.isEntry) ?? files[0];
      const value: LessonExample = {
        id,
        title: meta.title,
        summary: meta.summary,
        section: section.title,
        guideSection: meta.guideSection ?? meta.title,
        order,
        path: paths.entryRelativePath,
        concepts: meta.concepts,
        markdown: body,
        codeFenceHighlights: [],
        entryPath: paths.entryRelativePath,
        files,
        defaultSource: entryFile?.source ?? ''
      };
      lessonCache.set(id, { key, value });
      return value;
    }
  }

  throw new Error(`示例不存在: ${exampleId}`);
}

export async function resolveLessonPaths(markdownItem: string, meta: MarkdownLessonMeta): Promise<LessonResolvedPaths> {
  const markdownPath = join(examplesRoot, markdownItem);
  const requestedFiles = uniquePaths([meta.code, ...(meta.files ?? [])]);
  const examplesRootReal = await realpath(examplesRoot);
  const codePaths = await Promise.all(requestedFiles.map(async (relativeFile) => {
    const codePath = resolve(examplesRoot, relativeFile);
    const codeReal = await realpath(codePath);

    if (examplesRootReal !== codeReal && !codeReal.startsWith(`${examplesRootReal}${sep}`)) {
      throw new Error(`${markdownItem} 的 code/files 必须位于 web/examples 内`);
    }

    return {
      absolutePath: codeReal,
      relativePath: relative(examplesRoot, codeReal).split(sep).join('/'),
      isEntry: relativeFile === meta.code
    };
  }));

  return {
    markdownItem,
    markdownPath,
    codePaths,
    entryRelativePath: codePaths.find((item) => item.isEntry)?.relativePath ?? meta.code
  };
}

export async function lessonCacheKey(paths: LessonResolvedPaths): Promise<string> {
  const [markdownStat, ...codeStats] = await Promise.all([
    stat(paths.markdownPath),
    ...paths.codePaths.map((path) => stat(path.absolutePath))
  ]);
  const codeKey = paths.codePaths
    .map((path, index) => `${path.relativePath}:${codeStats[index].mtimeMs}:${codeStats[index].size}`)
    .join('|');
  return `${paths.markdownItem}:${markdownStat.mtimeMs}:${markdownStat.size}:${codeKey}`;
}

export async function readLessonFiles(paths: LessonResolvedPaths): Promise<LessonFile[]> {
  return Promise.all(paths.codePaths.map(async (path) => {
    return {
      path: path.relativePath,
      source: (await readFile(path.absolutePath, 'utf8')).trimEnd(),
      isEntry: path.isEntry || undefined
    };
  }));
}

export function uniquePaths(paths: string[]): string[] {
  return [...new Set(paths.map((path) => path.trim()).filter(Boolean))];
}

export async function loadLessonCodeFenceHighlights(exampleId: string): Promise<LessonCodeFenceHighlight[]> {
  const lesson = await loadLesson(exampleId);
  const markdownPath = await markdownPathForExampleId(exampleId);
  const markdownStat = await stat(markdownPath);
  const key = `${exampleId}:${markdownStat.mtimeMs}:${markdownStat.size}`;
  const cached = highlightCache.get(exampleId);
  if (cached?.key === key) {
    return cached.value;
  }

  const value = await collectMarkdownCodeFenceHighlights(lesson.markdown, `${exampleId}.md`);
  highlightCache.set(exampleId, { key, value });
  return value;
}

export async function markdownPathForExampleId(exampleId: string): Promise<string> {
  const index = JSON.parse(await readFile(join(examplesRoot, 'learn.index.json'), 'utf8')) as LessonIndex;
  for (const section of index.sections) {
    for (const item of section.items) {
      if (item.code.replace(/\.cy$/, '') !== exampleId) {
        continue;
      }
      const markdownItem = item.markdown;
      const paths = await resolveLessonPaths(markdownItem, item);
      return paths.markdownPath;
    }
  }
  throw new Error(`示例不存在: ${exampleId}`);
}

export async function collectMarkdownCodeFenceHighlights(markdown: string, lessonId: string): Promise<LessonCodeFenceHighlight[]> {
  const lines = markdown.replace(/\r\n/g, '\n').split('\n');
  const tasks: Array<Promise<LessonCodeFenceHighlight>> = [];
  let inCode = false;
  let codeLanguage = '';
  let codeFenceIndex = 0;
  let code: string[] = [];

  function closeFence(): void {
    if (codeLanguage === 'cy') {
      const source = code.join('\n');
      const index = codeFenceIndex;
      tasks.push(highlightSource({
        source,
        filename: `${lessonId}#fence-${index}.cy`
      }).then((result) => {
        return {
          index,
          language: 'cy',
          status: result.status,
          tokens: result.tokens,
          errors: result.errors
        };
      }));
    }

    code = [];
    codeLanguage = '';
    codeFenceIndex += 1;
  }

  for (const line of lines) {
    if (line.startsWith('```')) {
      if (inCode) {
        closeFence();
        inCode = false;
      } else {
        codeLanguage = line.slice(3).trim().split(/\s+/)[0] ?? '';
        inCode = true;
      }
      continue;
    }

    if (inCode) {
      code.push(line);
    }
  }

  if (inCode) {
    closeFence();
  }

  return (await Promise.all(tasks)).sort((left, right) => left.index - right.index);
}
