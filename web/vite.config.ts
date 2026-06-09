import vue from '@vitejs/plugin-vue';
import { spawn } from 'node:child_process';
import { mkdir, readFile, readdir, realpath, writeFile } from 'node:fs/promises';
import { basename, dirname, extname, join, relative, resolve, sep } from 'node:path';
import { defineConfig, type Plugin } from 'vite';

interface LessonMeta {
  title?: string;
  summary?: string;
  section?: string;
  guideSection?: string;
  order?: number;
  concepts?: string[];
  lessons?: Record<string, Omit<LessonMeta, 'lessons'>>;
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

function titleFromFilename(filename: string): string {
  return filename
    .replace(/\.cy$/, '')
    .split(/[-_]/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

async function listFiles(root: string): Promise<string[]> {
  const entries = await readdir(root, { withFileTypes: true });
  const files = await Promise.all(entries.map(async (entry) => {
    const fullPath = join(root, entry.name);
    if (entry.isDirectory()) {
      return listFiles(fullPath);
    }
    return [fullPath];
  }));

  return files.flat();
}

async function loadLessonMeta(directory: string): Promise<LessonMeta> {
  try {
    const raw = await readFile(join(directory, 'lesson.json'), 'utf8');
    return JSON.parse(raw) as LessonMeta;
  } catch {
    return {};
  }
}

async function scanExamples(): Promise<unknown[]> {
  const files = (await listFiles(examplesRoot)).filter((file) => extname(file) === '.cy');
  const examples = await Promise.all(files.map(async (file, index) => {
    const relativePath = relative(examplesRoot, file).split(sep).join('/');
    const filename = basename(file);
    const source = await readFile(file, 'utf8');
    const directoryMeta = await loadLessonMeta(dirname(file));
    const lessonMeta = directoryMeta.lessons?.[filename] ?? directoryMeta;
    const section = lessonMeta.section ?? directoryMeta.section ?? relativePath.split('/')[0] ?? 'Examples';

    return {
      id: relativePath.replace(/\.cy$/, ''),
      title: lessonMeta.title ?? titleFromFilename(filename),
      summary: lessonMeta.summary ?? '运行该示例，查看 Cy 编译器返回的标准输出、错误信息和退出码。',
      section,
      guideSection: lessonMeta.guideSection ?? lessonMeta.title ?? titleFromFilename(filename),
      order: lessonMeta.order ?? index + 100,
      path: relativePath,
      concepts: lessonMeta.concepts ?? ['编辑当前示例代码', '可随时还原为示例原始内容', '查看编译输出和进程退出码'],
      defaultSource: source.trimEnd()
    };
  }));

  return examples.sort((a, b) => {
    const left = a as { order: number; path: string };
    const right = b as { order: number; path: string };
    return left.order - right.order || left.path.localeCompare(right.path);
  });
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

async function highlightSource(source: string, filename: string): Promise<unknown> {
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
        resolveResult(JSON.parse(stdout));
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
