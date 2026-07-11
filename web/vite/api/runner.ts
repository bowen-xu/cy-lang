import { spawn } from 'node:child_process';
import { mkdir, realpath, writeFile } from 'node:fs/promises';
import { dirname, relative, resolve, sep } from 'node:path';

import { projectRoot, userCodeRoot, webRoot } from './paths';
import type { HighlightError, HighlightResult, HighlightToken, LessonFile } from './types';

export async function runSource(payload: Record<string, unknown>): Promise<unknown> {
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

export function normalizeRunFiles(payload: Record<string, unknown>): LessonFile[] {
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

export function safeRelativeRunPath(path: string): string {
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

export async function highlightSource(payload: { source: string; filename: string; files?: LessonFile[] }): Promise<HighlightResult> {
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

export function normalizeHighlightResult(value: unknown): HighlightResult {
  const data = value && typeof value === 'object' ? value as Record<string, unknown> : {};
  return {
    status: data.status === 'ok' ? 'ok' : 'partial',
    tokens: Array.isArray(data.tokens) ? data.tokens.map(normalizeHighlightToken).filter(Boolean) as HighlightToken[] : [],
    symbols: Array.isArray(data.symbols) ? data.symbols : [],
    errors: Array.isArray(data.errors) ? data.errors.map(normalizeHighlightError).filter(Boolean) as HighlightError[] : []
  };
}

export function normalizeHighlightToken(value: unknown): HighlightToken | undefined {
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

export function normalizeHighlightError(value: unknown): HighlightError | undefined {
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

export async function saveUserCode(payload: Record<string, unknown>): Promise<unknown> {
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
