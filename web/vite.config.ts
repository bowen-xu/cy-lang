import vue from '@vitejs/plugin-vue';
import { spawn } from 'node:child_process';
import { mkdir, readFile, realpath, writeFile } from 'node:fs/promises';
import { join, relative, resolve, sep } from 'node:path';
import { defineConfig, type Plugin } from 'vite';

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

function sendJson(response: import('node:http').ServerResponse, status: number, body: unknown): void {
  response.statusCode = status;
  response.setHeader('Content-Type', 'application/json; charset=utf-8');
  response.end(JSON.stringify(body));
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
      concepts: Array.isArray(data.concepts) ? data.concepts : []
    },
    body: raw.slice(match[0].length).trimEnd()
  };
}

async function scanExamples(): Promise<unknown[]> {
  const index = JSON.parse(await readFile(join(examplesRoot, 'learn.index.json'), 'utf8')) as LessonIndex;
  const examples: unknown[] = [];

  for (const section of index.sections) {
    for (const markdownItem of section.items) {
      const markdownPath = join(examplesRoot, markdownItem);
      const { meta, body } = parseMarkdownLesson(await readFile(markdownPath, 'utf8'), markdownItem);
      const codePath = resolve(examplesRoot, meta.code);
      const [examplesRootReal, codeReal] = await Promise.all([realpath(examplesRoot), realpath(codePath)]);

      if (examplesRootReal !== codeReal && !codeReal.startsWith(`${examplesRootReal}${sep}`)) {
        throw new Error(`${markdownItem} 的 code 必须位于 web/examples 内`);
      }

      const relativeCodePath = relative(examplesRoot, codeReal).split(sep).join('/');
      examples.push({
        id: relativeCodePath.replace(/\.cy$/, ''),
        title: meta.title,
        summary: meta.summary,
        section: section.title,
        guideSection: meta.guideSection ?? meta.title,
        order: examples.length + 1,
        path: relativeCodePath,
        concepts: meta.concepts,
        markdown: body,
        codeFenceHighlights: await collectMarkdownCodeFenceHighlights(body, `${relativeCodePath.replace(/\.cy$/, '')}.md`),
        defaultSource: (await readFile(codeReal, 'utf8')).trimEnd()
      });
    }
  }

  return examples;
}

async function collectMarkdownCodeFenceHighlights(markdown: string, lessonId: string): Promise<LessonCodeFenceHighlight[]> {
  const lines = markdown.replace(/\r\n/g, '\n').split('\n');
  const highlights: LessonCodeFenceHighlight[] = [];
  let inCode = false;
  let codeLanguage = '';
  let codeFenceIndex = 0;
  let code: string[] = [];

  async function closeFence(): Promise<void> {
    if (codeLanguage === 'cy') {
      const source = code.join('\n');
      const result = await highlightSource(source, `${lessonId}#fence-${codeFenceIndex}.cy`);
      highlights.push({
        index: codeFenceIndex,
        language: 'cy',
        status: result.status,
        tokens: result.tokens,
        errors: result.errors
      });
    }

    code = [];
    codeLanguage = '';
    codeFenceIndex += 1;
  }

  for (const line of lines) {
    if (line.startsWith('```')) {
      if (inCode) {
        await closeFence();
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
    await closeFence();
  }

  return highlights;
}

async function runSource(source: string, filename: string): Promise<unknown> {
  const startedAt = Date.now();
  const tempDir = resolve(webRoot, '.tmp-run');
  await mkdir(tempDir, { recursive: true });
  const safeName = filename.replace(/[^\w.-]+/g, '_') || 'snippet.cy';
  const tempFile = join(tempDir, safeName.endsWith('.cy') ? safeName : `${safeName}.cy`);
  await writeFile(tempFile, source, 'utf8');

  return new Promise((resolveResult) => {
    const child = spawn(resolve(projectRoot, 'cy'), ['run', tempFile], {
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

async function highlightSource(source: string, filename: string): Promise<HighlightResult> {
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

    child.stdin.end(JSON.stringify({ source, filename }));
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
      server.middlewares.use('/api/examples', async (_request, response) => {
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
          sendJson(response, 200, await runSource(String(body.source ?? ''), String(body.filename ?? 'snippet.cy')));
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
          sendJson(response, 200, await highlightSource(String(body.source ?? ''), String(body.filename ?? 'snippet.cy')));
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
