export interface SourceReference {
  id: string;
  label: string;
  commit: string;
  path: string;
  startLine: number;
  endLine: number;
  note: string;
}

export type CompilerFlowNodeKind = 'start' | 'process' | 'decision' | 'terminal';

export interface CompilerFlowQa {
  question: string;
  answer: string;
}

export interface CompilerFlowExample {
  source: string;
  before: string;
  after: string;
  explanation: string;
}

export interface CompilerFlowNode {
  id: string;
  code: string;
  title: string;
  description: string;
  kind: CompilerFlowNodeKind;
  inputs: string[];
  outputs: string[];
  pseudocode: string;
  sources: SourceReference[];
  example?: CompilerFlowExample;
  internalNodes?: CompilerFlowNode[];
  qa?: CompilerFlowQa[];
}

export interface CompilerGuide {
  title: string;
  pinnedCommit: string;
  repositoryUrl: string;
  nodes: CompilerFlowNode[];
}

export interface SourceSnippetResponse extends SourceReference {
  source: string;
  totalLines: number;
}
