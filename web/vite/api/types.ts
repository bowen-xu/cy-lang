// 开发 API 与页面数据共享的稳定传输类型。

export interface LessonIndex {
  sections: Array<{
    title: string;
    items: LessonIndexItem[];
  }>;
}

export interface LessonIndexItem {
  markdown: string;
  title: string;
  summary: string;
  guideSection?: string;
  code: string;
  files?: string[];
  concepts: string[];
}

export type MarkdownLessonMeta = Omit<LessonIndexItem, 'markdown'>;

export interface LessonListItem {
  id: string;
  title: string;
  summary: string;
  section: string;
  guideSection: string;
  order: number;
  path: string;
  concepts: string[];
}

export interface LessonExample extends LessonListItem {
  markdown: string;
  codeFenceHighlights?: LessonCodeFenceHighlight[];
  entryPath: string;
  files: LessonFile[];
  defaultSource: string;
}

export interface LessonFile {
  path: string;
  source: string;
  isEntry?: boolean;
}

export interface LessonResolvedPaths {
  markdownItem: string;
  markdownPath: string;
  codePaths: Array<{
    absolutePath: string;
    relativePath: string;
    isEntry: boolean;
  }>;
  entryRelativePath: string;
}

export interface HighlightToken {
  line: number;
  column: number;
  length: number;
  type: string;
  modifiers: string[];
  text: string;
}

export interface HighlightError {
  line: number;
  column: number;
  message: string;
}

export interface HighlightResult {
  status: 'ok' | 'partial';
  tokens: HighlightToken[];
  symbols: unknown[];
  errors: HighlightError[];
}

export interface LessonCodeFenceHighlight {
  index: number;
  language: 'cy';
  status: HighlightResult['status'];
  tokens: HighlightToken[];
  errors: HighlightError[];
}
