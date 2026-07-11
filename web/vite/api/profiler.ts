import { spawn } from 'node:child_process';
import { mkdir, readdir, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { dirname, resolve, sep } from 'node:path';

import { profilerBuildRoot, profilerRoot, profilerTempRoot, projectRoot } from './paths';
import { normalizeRunFiles, safeRelativeRunPath } from './runner';

const maxProfilerArtifactBytes = 2 * 1024 * 1024;

export async function runProfiler(payload: Record<string, unknown>): Promise<unknown> {
  const startedAt = Date.now();
  await mkdir(profilerRoot, { recursive: true });
  await mkdir(profilerTempRoot, { recursive: true });
  await mkdir(profilerBuildRoot, { recursive: true });

  const command = normalizeProfilerCommand(payload.command);
  const optLevel = normalizeProfilerOptLevel(payload.optLevel);
  const snapshots = normalizeProfilerSnapshots(payload.snapshots);
  const tempDir = resolve(profilerTempRoot, `run-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  await mkdir(tempDir, { recursive: true });

  const files = normalizeRunFiles(payload);
  const entryPath = safeRelativeRunPath(String(payload.entryPath ?? files[0]?.path ?? 'profiler/main.cy'));
  const entryFile = resolve(tempDir, entryPath);
  await Promise.all(files.map(async (file) => {
    const safePath = safeRelativeRunPath(file.path);
    const targetFile = resolve(tempDir, safePath);
    if (tempDir !== targetFile && !targetFile.startsWith(`${tempDir}${sep}`)) {
      throw new Error('Profiler 文件路径不合法');
    }
    await mkdir(dirname(targetFile), { recursive: true });
    await writeFile(targetFile, file.source, 'utf8');
  }));

  const args = [
    command,
    `-O${optLevel}`,
    '--profile',
    '--profile-dir',
    profilerRoot,
    '--profile-snapshots',
    snapshots,
    entryFile
  ];
  if (command === 'build') {
    args.push('-o', resolve(profilerBuildRoot, `program-${Date.now()}`));
  }

  return new Promise((resolveResult) => {
    const child = spawn(resolve(projectRoot, 'cy'), args, {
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
        runId: '',
        profile: null,
        stdout,
        stderr: `${stderr}${error.message}`,
        exitCode: 1,
        durationMs: Date.now() - startedAt
      });
    });
    child.on('close', async (code) => {
      try {
        const run = await latestProfilerRun();
        const profile = await loadProfilerProfile(run.id);
        resolveResult({
          runId: run.id,
          profile,
          stdout,
          stderr,
          exitCode: code ?? 0,
          durationMs: Date.now() - startedAt
        });
      } catch (error) {
        resolveResult({
          runId: '',
          profile: null,
          stdout,
          stderr: `${stderr}${error instanceof Error ? error.message : '无法读取 profiler 结果'}`,
          exitCode: code ?? 1,
          durationMs: Date.now() - startedAt
        });
      }
    });
  });
}

export async function listProfilerRuns(): Promise<unknown[]> {
  await mkdir(resolve(profilerRoot, 'runs'), { recursive: true });
  const entries = await readdir(resolve(profilerRoot, 'runs'), { withFileTypes: true });
  const runs = await Promise.all(entries
    .filter((entry) => entry.isDirectory() && isSafeProfilerRunId(entry.name))
    .map(async (entry) => {
      try {
        const profile = await loadProfilerProfile(entry.name);
        return profilerRunSummary(entry.name, profile);
      } catch {
        return null;
      }
    }));
  return runs
    .filter((run): run is Record<string, unknown> => Boolean(run))
    .sort((left, right) => String(right.startedAt).localeCompare(String(left.startedAt)));
}

export async function deleteProfilerRuns(runId?: string): Promise<Record<string, unknown>> {
  await mkdir(resolve(profilerRoot, 'runs'), { recursive: true });

  if (runId) {
    const runDir = safeProfilerRunDir(runId);
    await rm(runDir, { recursive: true, force: true });
    return {
      deleted: 1,
      scope: 'single',
      runId
    };
  }

  const runs = await listProfilerRuns() as Array<{ id: string }>;
  await rm(resolve(profilerRoot, 'runs'), { recursive: true, force: true });
  await rm(resolve(profilerRoot, 'latest'), { force: true });
  await mkdir(resolve(profilerRoot, 'runs'), { recursive: true });
  return {
    deleted: runs.length,
    scope: 'all'
  };
}

export async function latestProfilerRun(): Promise<{ id: string; path: string }> {
  const runs = await listProfilerRuns() as Array<{ id: string; startedAt: string }>;
  if (runs.length === 0) {
    throw new Error('没有 profiler 结果');
  }
  const id = runs[0].id;
  return {
    id,
    path: resolve(profilerRoot, 'runs', id)
  };
}

export async function loadProfilerProfile(runId: string): Promise<Record<string, unknown>> {
  const runDir = safeProfilerRunDir(runId);
  const profilePath = resolve(runDir, 'profile.json');
  const profile = JSON.parse(await readFile(profilePath, 'utf8')) as Record<string, unknown>;
  return profile;
}

export async function loadProfilerSnapshot(runId: string, requestedPath: string): Promise<unknown> {
  const profile = await loadProfilerProfile(runId);
  const snapshots = Array.isArray(profile.snapshots) ? profile.snapshots : [];
  if (!snapshots.some((snapshot) => isRefPath(snapshot, requestedPath))) {
    throw new Error('Snapshot 路径不在当前 profiler 结果中');
  }
  return JSON.parse(await readFile(safeProfilerRunFile(runId, requestedPath), 'utf8'));
}

export async function loadProfilerArtifact(runId: string, requestedPath: string): Promise<string> {
  if (!await profilerArtifactAllowed(runId, requestedPath)) {
    throw new Error('Artifact 路径不在当前 profiler 结果中');
  }
  const artifactPath = safeProfilerRunFile(runId, requestedPath);
  const artifactStat = await stat(artifactPath);
  if (artifactStat.size > maxProfilerArtifactBytes) {
    throw new Error('Artifact 文件过大');
  }
  return readFile(artifactPath, 'utf8');
}

export async function profilerArtifactAllowed(runId: string, requestedPath: string): Promise<boolean> {
  const profile = await loadProfilerProfile(runId);
  const artifacts = Array.isArray(profile.artifacts) ? profile.artifacts : [];
  if (artifacts.some((artifact) => isRefPath(artifact, requestedPath))) {
    return true;
  }
  const snapshots = Array.isArray(profile.snapshots) ? profile.snapshots : [];
  for (const snapshotRef of snapshots) {
    if (!isRecord(snapshotRef) || typeof snapshotRef.path !== 'string') {
      continue;
    }
    try {
      const snapshot = JSON.parse(await readFile(safeProfilerRunFile(runId, snapshotRef.path), 'utf8')) as Record<string, unknown>;
      const snapshotArtifacts = Array.isArray(snapshot.artifacts) ? snapshot.artifacts : [];
      if (snapshotArtifacts.some((artifact) => isRefPath(artifact, requestedPath))) {
        return true;
      }
    } catch {
      continue;
    }
  }
  return false;
}

export function profilerRunSummary(runId: string, profile: Record<string, unknown>): Record<string, unknown> {
  return {
    id: runId,
    path: `runs/${runId}`,
    command: String(profile.command ?? ''),
    input: String(profile.input ?? ''),
    optLevel: Number(profile.opt_level ?? 0),
    status: String(profile.status ?? 'unknown'),
    startedAt: String(profile.started_at ?? ''),
    durationMs: Number(profile.duration_ms ?? 0)
  };
}

export function normalizeProfilerCommand(value: unknown): 'run' | 'build' | 'ir' {
  if (value === 'run' || value === 'build' || value === 'ir') {
    return value;
  }
  throw new Error('Profiler command 必须是 run、build 或 ir');
}

export function normalizeProfilerOptLevel(value: unknown): number {
  const level = Number(value ?? 0);
  if (![0, 1, 2, 3].includes(level)) {
    throw new Error('优化等级必须是 0、1、2 或 3');
  }
  return level;
}

export function normalizeProfilerSnapshots(value: unknown): 'off' | 'summary' | 'full' {
  if (value === 'off' || value === 'summary' || value === 'full') {
    return value;
  }
  throw new Error('Snapshot 级别必须是 off、summary 或 full');
}

export function isSafeProfilerRunId(runId: string): boolean {
  return /^[A-Za-z0-9_.-]+$/.test(runId) && !runId.includes('..');
}

export function safeProfilerRunDir(runId: string): string {
  if (!isSafeProfilerRunId(runId)) {
    throw new Error('Profiler run id 不合法');
  }
  return resolve(profilerRoot, 'runs', runId);
}

export function safeProfilerRunFile(runId: string, requestedPath: string): string {
  const runDir = safeProfilerRunDir(runId);
  const normalizedPath = requestedPath.trim().replace(/\\/g, '/');
  const parts = normalizedPath.split('/').filter(Boolean);
  if (
    normalizedPath.startsWith('/') ||
    parts.length === 0 ||
    parts.includes('..') ||
    parts.some((part) => part.includes('\0'))
  ) {
    throw new Error('Profiler 文件路径不合法');
  }
  const target = resolve(runDir, ...parts);
  if (runDir !== target && !target.startsWith(`${runDir}${sep}`)) {
    throw new Error('Profiler 文件路径越界');
  }
  return target;
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object';
}

export function isRefPath(value: unknown, requestedPath: string): boolean {
  return isRecord(value) && typeof value.path === 'string' && value.path === requestedPath;
}

export function profilerPathFromRequest(request: import('node:http').IncomingMessage): string {
  const rawUrl = request.url ?? '/';
  return rawUrl.split('?', 1)[0] ?? '/';
}
