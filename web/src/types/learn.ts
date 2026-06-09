export type RunState = 'idle' | 'compiling' | 'running' | 'success' | 'error';

export type SaveState = 'idle' | 'validating' | 'saving' | 'saved' | 'error';

export interface LessonExample {
  id: string;
  title: string;
  summary: string;
  section: string;
  guideSection: string;
  order: number;
  path: string;
  concepts: string[];
  defaultSource: string;
}

export interface RunRequest {
  source: string;
  filename: string;
}

export interface RunResult {
  status: Exclude<RunState, 'idle' | 'compiling' | 'running'>;
  stdout: string;
  stderr: string;
  exitCode: number;
  durationMs: number;
}

export interface SaveUserCodeRequest {
  path: string;
  filename: string;
  source: string;
}

export interface SaveUserCodeResult {
  status: 'saved';
  relativePath: string;
}
