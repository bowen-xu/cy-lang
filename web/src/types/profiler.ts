export type ProfilerCommand = 'run' | 'build' | 'ir';
export type ProfilerSnapshotLevel = 'off' | 'summary' | 'full';
export type ProfilerRunState = 'idle' | 'running' | 'success' | 'error';

export interface ProfilerEditorFile {
  path: string;
  source: string;
  defaultSource: string;
  isEntry?: boolean;
  isOpen: boolean;
}

export interface RunProfilerFile {
  path: string;
  source: string;
  isEntry?: boolean;
}

export interface RunProfilerPayload {
  command: ProfilerCommand;
  optLevel: number;
  snapshots: ProfilerSnapshotLevel;
  entryPath: string;
  files: RunProfilerFile[];
}

export interface RunProfilerResult {
  runId: string;
  profile: ProfilerProfile;
  stdout: string;
  stderr: string;
  exitCode: number;
  durationMs: number;
}

export interface ProfilerRunSummary {
  id: string;
  path: string;
  command: string;
  input: string;
  optLevel: number;
  status: string;
  startedAt: string;
  durationMs: number;
}

export interface ProfilerProfile {
  schema_version: number;
  command: string;
  input: string;
  opt_level: number;
  status: string;
  error?: string | null;
  started_at: string;
  finished_at: string;
  duration_ms: number;
  stages: ProfilerStage[];
  events: ProfilerEvent[];
  snapshots: ProfilerSnapshotRef[];
  artifacts: ProfilerArtifactRef[];
}

export interface ProfilerStage {
  id: number;
  name: string;
  parent_id: number | null;
  started_at: string;
  duration_ms: number | null;
  status?: string;
  error?: string;
  meta: Record<string, unknown>;
}

export interface ProfilerEvent {
  name: string;
  at_ms: number;
  stage_id: number | null;
  meta: Record<string, unknown>;
}

export interface ProfilerSnapshotRef {
  name: string;
  kind: 'hir' | 'mir' | 'llvm-ir' | string;
  path: string;
  sha256: string;
  size: number;
  meta: Record<string, unknown>;
}

export interface ProfilerArtifactRef {
  name: string;
  path: string;
  sha256: string;
  size: number;
  meta: Record<string, unknown>;
}

export interface ProfilerSnapshot {
  schema_version: number;
  kind: string;
  stage: string;
  module: Record<string, unknown>;
  summary: Record<string, unknown>;
  nodes: ProfilerNode[];
  edges: ProfilerEdge[];
  indexes: Record<string, unknown>;
  artifacts: ProfilerArtifactRef[];
  meta?: Record<string, unknown>;
  full?: unknown;
}

export interface ProfilerNode {
  id: string;
  kind: string;
  name?: string;
  [key: string]: unknown;
}

export interface ProfilerEdge {
  from: string;
  to: string;
  kind: string;
  label?: string;
  [key: string]: unknown;
}
