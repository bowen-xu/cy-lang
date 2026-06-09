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
  markdown: string;
  codeFenceHighlights?: LessonCodeFenceHighlight[];
  defaultSource: string;
}

export interface LessonCodeFenceHighlight {
  index: number;
  language: 'cy';
  status: HighlightStatus;
  tokens: HighlightToken[];
  errors: HighlightError[];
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

export type HighlightStatus = 'ok' | 'partial';

export type HighlightTokenType = 'class' | 'interface' | 'type' | 'typeParameter' | 'function' | 'variable';

export interface HighlightToken {
  line: number;
  column: number;
  length: number;
  type: HighlightTokenType;
  modifiers: string[];
  text: string;
}

export interface HighlightSymbol {
  name: string;
  kind: 'class' | 'protocol' | 'typeAlias' | 'function' | 'associatedType';
  line: number;
  column: number;
}

export interface HighlightError {
  line: number;
  column: number;
  message: string;
}

export interface HighlightRequest {
  source: string;
  filename: string;
}

export interface HighlightResult {
  status: HighlightStatus;
  tokens: HighlightToken[];
  symbols: HighlightSymbol[];
  errors: HighlightError[];
}
