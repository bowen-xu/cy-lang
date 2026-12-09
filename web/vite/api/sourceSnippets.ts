import { execFile } from 'node:child_process';
import { promisify } from 'node:util';

import type { SourceSnippetResponse } from '../../src/types/compilerGuide';
import { projectRoot } from './paths';

const execFileAsync = promisify(execFile);
const fullCommitPattern = /^[0-9a-f]{40}$/;
const repositoryPathPattern = /^[A-Za-z0-9._/-]+$/;
const maxSnippetLines = 200;

interface SourceSnippetQuery {
  id: string;
  label: string;
  note: string;
  commit: string;
  path: string;
  startLine: number;
  endLine: number;
}

export function parseSourceSnippetQuery(rawUrl: string): SourceSnippetQuery {
  const url = new URL(rawUrl, 'http://127.0.0.1');
  const commit = url.searchParams.get('commit') ?? '';
  const path = url.searchParams.get('path') ?? '';
  const startLine = Number(url.searchParams.get('start'));
  const endLine = Number(url.searchParams.get('end'));

  if (!fullCommitPattern.test(commit)) {
    throw new Error('源码引用必须使用完整的 40 位 commit hash');
  }
  if (
    !repositoryPathPattern.test(path)
    || path.startsWith('/')
    || path.split('/').includes('..')
  ) {
    throw new Error('源码路径必须是仓库内的规范相对路径');
  }
  if (
    !Number.isSafeInteger(startLine)
    || !Number.isSafeInteger(endLine)
    || startLine < 1
    || endLine < startLine
    || endLine - startLine + 1 > maxSnippetLines
  ) {
    throw new Error(`源码片段必须是 1-${maxSnippetLines} 行的有效范围`);
  }

  return {
    id: url.searchParams.get('id') ?? `${path}:${startLine}-${endLine}`,
    label: url.searchParams.get('label') ?? path,
    note: url.searchParams.get('note') ?? '',
    commit,
    path,
    startLine,
    endLine
  };
}

export async function loadGitSourceSnippet(rawUrl: string): Promise<SourceSnippetResponse> {
  const query = parseSourceSnippetQuery(rawUrl);
  const objectName = `${query.commit}:${query.path}`;
  const { stdout } = await execFileAsync('git', ['show', objectName], {
    cwd: projectRoot,
    encoding: 'utf8',
    maxBuffer: 2 * 1024 * 1024,
    timeout: 5000
  });
  const lines = stdout.replace(/\n$/, '').split('\n');

  if (query.startLine > lines.length) {
    throw new Error(`起始行 ${query.startLine} 超出文件总行数 ${lines.length}`);
  }

  const actualEndLine = Math.min(query.endLine, lines.length);
  return {
    ...query,
    endLine: actualEndLine,
    source: lines.slice(query.startLine - 1, actualEndLine).join('\n'),
    totalLines: lines.length
  };
}
