import vue from '@vitejs/plugin-vue';
import { spawn } from 'node:child_process';
import { mkdir, readFile, realpath, stat, writeFile } from 'node:fs/promises';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { defineConfig, type Plugin } from 'vite';

interface LessonIndex {
  sections: Array<{
    title: string;
    items: LessonIndexItem[];
  }>;
}

interface LessonIndexItem {
  markdown: string;
  title: string;
  summary: string;
  guideSection?: string;
  code: string;
  files?: string[];
  concepts: string[];
}

type MarkdownLessonMeta = Omit<LessonIndexItem, 'markdown'>;

interface LessonListItem {
  id: string;
  title: string;
  summary: string;
  section: string;
  guideSection: string;
  order: number;
  path: string;
  concepts: string[];
}

interface LessonExample extends LessonListItem {
  markdown: string;
  codeFenceHighlights?: LessonCodeFenceHighlight[];
  entryPath: string;
  files: LessonFile[];
  defaultSource: string;
}

interface LessonFile {
  path: string;
  source: string;
  isEntry?: boolean;
}

interface LessonResolvedPaths {
  markdownItem: string;
  markdownPath: string;
  codePaths: Array<{
    absolutePath: string;
    relativePath: string;
    isEntry: boolean;
  }>;
  entryRelativePath: string;
}

interface HighlightToken {
  line: number;
  column: number;
  length: number;
  type: string;
  modifiers: string[];
  text: string;
}

interface HighlightError {
  line: number;
  column: number;
  message: string;
}

interface HighlightResult {
  status: 'ok' | 'partial';
  tokens: HighlightToken[];
  symbols: unknown[];
  errors: HighlightError[];
}

interface LessonCodeFenceHighlight {
  index: number;
  language: 'cy';
  status: HighlightResult['status'];
  tokens: HighlightToken[];
  errors: HighlightError[];
}

const webRoot = __dirname;
const projectRoot = resolve(webRoot, '..');
const examplesRoot = resolve(webRoot, 'examples');
const userCodeRoot = resolve(webRoot, 'user-code');
const lessonCache = new Map<string, { key: string; value: LessonExample }>();
const highlightCache = new Map<string, { key: string; value: LessonCodeFenceHighlight[] }>();

function sendJson(response: import('node:http').ServerResponse, status: number, body: unknown): void {
  response.statusCode = status;
  response.setHeader('Content-Type', 'application/json; charset=utf-8');
  response.end(JSON.stringify(body));
}

function parseExampleApiPath(path: string): { exampleId: string; highlights: boolean } | null {
  const normalized = path.replace(/^\/+|\/+$/g, '');
  if (!normalized) {
    return null;
  }

  const highlights = normalized.endsWith('/highlights');
  const encodedId = highlights ? normalized.slice(0, -'/highlights'.length) : normalized;
  if (!encodedId) {
    return null;
  }

  try {
    return {
      exampleId: decodeURIComponent(encodedId),
      highlights
    };
  } catch {
    return null;
  }
}

async function readRequestBody(request: import('node:http').IncomingMessage): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = [];

  for await (const chunk of request) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
  }

  const raw = Buffer.concat(chunks).toString('utf8');
  return raw ? JSON.parse(raw) as Record<string, unknown> : {};
}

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

async function scanExamples(): Promise<LessonListItem[]> {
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

async function loadLesson(exampleId: string): Promise<LessonExample> {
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

async function resolveLessonPaths(markdownItem: string, meta: MarkdownLessonMeta): Promise<LessonResolvedPaths> {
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

async function lessonCacheKey(paths: LessonResolvedPaths): Promise<string> {
  const [markdownStat, ...codeStats] = await Promise.all([
    stat(paths.markdownPath),
    ...paths.codePaths.map((path) => stat(path.absolutePath))
  ]);
  const codeKey = paths.codePaths
    .map((path, index) => `${path.relativePath}:${codeStats[index].mtimeMs}:${codeStats[index].size}`)
    .join('|');
  return `${paths.markdownItem}:${markdownStat.mtimeMs}:${markdownStat.size}:${codeKey}`;
}

async function readLessonFiles(paths: LessonResolvedPaths): Promise<LessonFile[]> {
  return Promise.all(paths.codePaths.map(async (path) => {
    return {
      path: path.relativePath,
      source: (await readFile(path.absolutePath, 'utf8')).trimEnd(),
      isEntry: path.isEntry || undefined
    };
  }));
}

function uniquePaths(paths: string[]): string[] {
  return [...new Set(paths.map((path) => path.trim()).filter(Boolean))];
}

async function loadLessonCodeFenceHighlights(exampleId: string): Promise<LessonCodeFenceHighlight[]> {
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

async function markdownPathForExampleId(exampleId: string): Promise<string> {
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

async function collectMarkdownCodeFenceHighlights(markdown: string, lessonId: string): Promise<LessonCodeFenceHighlight[]> {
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

async function runSource(payload: Record<string, unknown>): Promise<unknown> {
  const startedAt = Date.now();
  const tempDir = resolve(webRoot, '.tmp-run', `run-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  await mkdir(tempDir, { recursive: true });
  const files = normalizeRunFiles(payload);
  const entryPath = safeRelativeRunPath(String(payload.entryPath ?? payload.filename ?? files[0]?.path ?? 'snippet.cy'));
  const entryFile = resolve(tempDir, entryPath);

  await Promise.all(files.map(async (file) => {
    const safePath = safeRelativeRunPath(file.path);
    const targetFile = resolve(tempDir, safePath);
    if (tempDir !== targetFile && !targetFile.startsWith(`${tempDir}${sep}`)) {
      throw new Error('运行文件路径不合法');
    }
    await mkdir(dirname(targetFile), { recursive: true });
    await writeFile(targetFile, file.source, 'utf8');
  }));

  return new Promise((resolveResult) => {
    const child = spawn(resolve(projectRoot, 'cy'), ['run', entryFile], {
      cwd: projectRoot,
      env: {
        ...process.env,
        PYTHONPATH: projectRoot
      }
    });

    let stdout = '';
    let stderr = '';

    child.stdout.on('data', (chunk: Buffer) => {
      stdout += chunk.toString('utf8');
    });
    child.stderr.on('data', (chunk: Buffer) => {
      stderr += chunk.toString('utf8');
    });
    child.on('error', (error) => {
      resolveResult({
        status: 'error',
        stdout,
        stderr: `${stderr}${error.message}`,
        exitCode: 1,
        durationMs: Date.now() - startedAt
      });
    });
    child.on('close', (code) => {
      const match = stderr.match(/exit code:\s*(-?\d+)/);
      const exitCode = match ? Number(match[1]) : code ?? 0;
      resolveResult({
        status: code === 0 ? 'success' : 'error',
        stdout,
        stderr,
        exitCode,
        durationMs: Date.now() - startedAt
      });
    });
  });
}

function normalizeRunFiles(payload: Record<string, unknown>): LessonFile[] {
  if (Array.isArray(payload.files)) {
    const files = payload.files
      .map((item): LessonFile | null => {
        const data = item && typeof item === 'object' ? item as Record<string, unknown> : {};
        const path = String(data.path ?? '').trim();
        if (!path) {
          return null;
        }
        return {
          path,
          source: String(data.source ?? ''),
          isEntry: Boolean(data.isEntry)
        };
      })
      .filter((file): file is LessonFile => Boolean(file));
    if (files.length > 0) {
      return files;
    }
  }

  return [{
    path: String(payload.filename ?? 'snippet.cy'),
    source: String(payload.source ?? ''),
    isEntry: true
  }];
}

function safeRelativeRunPath(path: string): string {
  const normalized = path.trim().replace(/\\/g, '/');
  const clean = normalized.endsWith('.cy') ? normalized : `${normalized || 'snippet'}.cy`;
  const parts = clean.split('/').filter(Boolean);
  if (
    clean.startsWith('/') ||
    parts.length === 0 ||
    parts.includes('..') ||
    parts.some((part) => part.includes('\0'))
  ) {
    throw new Error('运行文件路径不合法');
  }
  return parts.join('/');
}

async function highlightSource(payload: { source: string; filename: string; files?: LessonFile[] }): Promise<HighlightResult> {
  return new Promise((resolveResult) => {
    const child = spawn('python', ['-m', 'cyc.tools.highlight'], {
      cwd: projectRoot,
      env: {
        ...process.env,
        PYTHONPATH: projectRoot
      }
    });

    let stdout = '';
    let stderr = '';

    child.stdout.on('data', (chunk: Buffer) => {
      stdout += chunk.toString('utf8');
    });
    child.stderr.on('data', (chunk: Buffer) => {
      stderr += chunk.toString('utf8');
    });
    child.on('error', (error) => {
      resolveResult({
        status: 'partial',
        tokens: [],
        symbols: [],
        errors: [{ line: 1, column: 0, message: error.message }]
      });
    });
    child.on('close', () => {
      try {
        resolveResult(normalizeHighlightResult(JSON.parse(stdout)));
      } catch {
        resolveResult({
          status: 'partial',
          tokens: [],
          symbols: [],
          errors: [{ line: 1, column: 0, message: stderr || '高亮解析失败' }]
        });
      }
    });

    child.stdin.end(JSON.stringify(payload));
  });
}

function normalizeHighlightResult(value: unknown): HighlightResult {
  const data = value && typeof value === 'object' ? value as Record<string, unknown> : {};
  return {
    status: data.status === 'ok' ? 'ok' : 'partial',
    tokens: Array.isArray(data.tokens) ? data.tokens.map(normalizeHighlightToken).filter(Boolean) as HighlightToken[] : [],
    symbols: Array.isArray(data.symbols) ? data.symbols : [],
    errors: Array.isArray(data.errors) ? data.errors.map(normalizeHighlightError).filter(Boolean) as HighlightError[] : []
  };
}

function normalizeHighlightToken(value: unknown): HighlightToken | undefined {
  const data = value && typeof value === 'object' ? value as Record<string, unknown> : {};
  if (
    typeof data.line !== 'number' ||
    typeof data.column !== 'number' ||
    typeof data.length !== 'number' ||
    typeof data.type !== 'string' ||
    typeof data.text !== 'string'
  ) {
    return undefined;
  }

  return {
    line: data.line,
    column: data.column,
    length: data.length,
    type: data.type,
    modifiers: Array.isArray(data.modifiers) ? data.modifiers.filter((item): item is string => typeof item === 'string') : [],
    text: data.text
  };
}

function normalizeHighlightError(value: unknown): HighlightError | undefined {
  const data = value && typeof value === 'object' ? value as Record<string, unknown> : {};
  if (typeof data.message !== 'string') {
    return undefined;
  }

  return {
    line: typeof data.line === 'number' ? data.line : 1,
    column: typeof data.column === 'number' ? data.column : 0,
    message: data.message
  };
}

async function saveUserCode(payload: Record<string, unknown>): Promise<unknown> {
  const requestedPath = String(payload.path ?? '').trim();
  const requestedFilename = String(payload.filename ?? '').trim();
  const source = String(payload.source ?? '');

  if (!requestedFilename.endsWith('.cy')) {
    throw new Error('文件名必须以 .cy 结尾');
  }

  const pathParts = requestedPath.split(/[\\/]+/).filter(Boolean);

  if (
    requestedPath.startsWith('/') ||
    requestedPath.startsWith('\\') ||
    pathParts.includes('..') ||
    requestedFilename.includes('/') ||
    requestedFilename.includes('\\') ||
    requestedFilename.includes('..')
  ) {
    throw new Error('保存路径不合法');
  }

  const targetDir = resolve(userCodeRoot, requestedPath);
  const targetFile = resolve(targetDir, requestedFilename);
  await mkdir(targetDir, { recursive: true });
  const [rootReal, dirReal] = await Promise.all([realpath(userCodeRoot), realpath(targetDir)]);

  if (rootReal !== dirReal && !dirReal.startsWith(`${rootReal}${sep}`)) {
    throw new Error('保存路径必须位于 web/user-code 内');
  }

  await writeFile(targetFile, source, 'utf8');

  return {
    status: 'saved',
    relativePath: `web/user-code/${relative(userCodeRoot, targetFile).split(sep).join('/')}`
  };
}

function cyApiPlugin(): Plugin {
  return {
    name: 'cy-dev-api',
    configureServer(server) {
      server.middlewares.use('/api/examples', async (request, response, next) => {
        const rawUrl = request.url ?? '';
        const path = rawUrl.split('?', 1)[0] ?? '';

        if (path && path !== '/') {
          const target = parseExampleApiPath(path);
          if (!target) {
            next();
            return;
          }

          try {
            if (target.highlights) {
              sendJson(response, 200, await loadLessonCodeFenceHighlights(target.exampleId));
            } else {
              sendJson(response, 200, await loadLesson(target.exampleId));
            }
          } catch (error) {
            sendJson(response, 404, { message: error instanceof Error ? error.message : '示例不存在' });
          }
          return;
        }

        try {
          sendJson(response, 200, await scanExamples());
        } catch (error) {
          sendJson(response, 500, { message: error instanceof Error ? error.message : '加载示例失败' });
        }
      });

      server.middlewares.use('/api/run', async (request, response) => {
        if (request.method !== 'POST') {
          sendJson(response, 405, { message: 'Method not allowed' });
          return;
        }

        try {
          const body = await readRequestBody(request);
          sendJson(response, 200, await runSource(body));
        } catch (error) {
          sendJson(response, 500, { message: error instanceof Error ? error.message : '运行失败' });
        }
      });

      server.middlewares.use('/api/highlight', async (request, response) => {
        if (request.method !== 'POST') {
          sendJson(response, 405, { message: 'Method not allowed' });
          return;
        }

        try {
          const body = await readRequestBody(request);
          const files = Array.isArray(body.files)
            ? body.files
                .map((file): LessonFile | null => {
                  const data = file && typeof file === 'object' ? file as Record<string, unknown> : {};
                  if (typeof data.path !== 'string') {
                    return null;
                  }
                  return {
                    path: data.path,
                    source: String(data.source ?? ''),
                    isEntry: Boolean(data.isEntry)
                  };
                })
                .filter((file): file is LessonFile => Boolean(file))
            : undefined;
          sendJson(response, 200, await highlightSource({
            source: String(body.source ?? ''),
            filename: String(body.filename ?? 'snippet.cy'),
            files
          }));
        } catch (error) {
          sendJson(response, 500, { message: error instanceof Error ? error.message : '高亮解析失败' });
        }
      });

      server.middlewares.use('/api/user-code/save', async (request, response) => {
        if (request.method !== 'POST') {
          sendJson(response, 405, { message: 'Method not allowed' });
          return;
        }

        try {
          sendJson(response, 200, await saveUserCode(await readRequestBody(request)));
        } catch (error) {
          sendJson(response, 400, { message: error instanceof Error ? error.message : '保存失败' });
        }
      });
    }
  };
}

export default defineConfig({
  plugins: [vue(), cyApiPlugin()],
  resolve: {
    alias: {
      '@': resolve(webRoot, 'src')
    }
  },
  server: {
    port: 5173
  }
});
