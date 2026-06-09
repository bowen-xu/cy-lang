import {
  cyBuiltinKeywords,
  cyControlKeywords,
  cyKeywords,
  cyLiterals,
  cyOperatorKeywords,
  cyOperators,
  cyTypeKeywords
} from './cyMonarch.generated';
import type { HighlightToken } from '@/types/learn';

export interface HighlightedSnippetToken {
  text: string;
  kind: string;
  line: number;
  column: number;
}

const cyKeywordSet = new Set<string>(cyKeywords);
const cyControlKeywordSet = new Set<string>(cyControlKeywords);
const cyOperatorKeywordSet = new Set<string>(cyOperatorKeywords);
const cyBuiltinKeywordSet = new Set<string>(cyBuiltinKeywords);
const cyLiteralSet = new Set<string>(cyLiterals);
const cyTypeKeywordSet = new Set<string>(cyTypeKeywords);
const cyOperatorList = [...cyOperators].sort((left, right) => right.length - left.length);

export function tokenizeCySnippet(source: string): HighlightedSnippetToken[] {
  const tokens: HighlightedSnippetToken[] = [];
  let index = 0;
  let line = 1;
  let column = 0;

  function pushToken(text: string, kind: string): void {
    tokens.push({ text, kind, line, column });
    advance(text);
  }

  function pushPlain(text: string): void {
    pushToken(text, 'plain');
  }

  function advance(text: string): void {
    for (const char of text) {
      if (char === '\n') {
        line += 1;
        column = 0;
      } else {
        column += 1;
      }
    }
    index += text.length;
  }

  while (index < source.length) {
    const char = source[index];
    const nextThree = source.slice(index, index + 3);

    if (char === '#') {
      const end = source.indexOf('\n', index);
      const stop = end === -1 ? source.length : end;
      pushToken(source.slice(index, stop), 'comment');
      continue;
    }

    if (nextThree === '"""' || nextThree === "'''") {
      const quote = nextThree;
      const end = source.indexOf(quote, index + 3);
      const stop = end === -1 ? source.length : end + 3;
      pushToken(source.slice(index, stop), 'string');
      continue;
    }

    if (char === '"' || char === "'") {
      const stop = readQuotedString(source, index, char);
      pushToken(source.slice(index, stop), 'string');
      continue;
    }

    const number = source.slice(index).match(/^(?:0[xX][0-9a-fA-F]+|0[oO][0-7]+|0[bB][01]+|\d*\.\d+(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+|\d+)/);
    if (number) {
      pushToken(number[0], 'number');
      continue;
    }

    const identifier = source.slice(index).match(/^[A-Za-z_]\w*/);
    if (identifier) {
      const word = identifier[0];
      pushToken(word, cyTokenKind(word));
      continue;
    }

    const operator = cyOperatorList.find((candidate) => source.startsWith(candidate, index));
    if (operator) {
      pushToken(operator, 'operator');
      continue;
    }

    if ('{}[]()'.includes(char)) {
      pushToken(char, 'delimiter');
      continue;
    }

    pushPlain(char);
  }

  return tokens;
}

export function renderCySnippetHtml(source: string, semanticTokens: HighlightToken[] = []): string {
  const semanticByStart = new Map<string, HighlightToken>();
  for (const token of semanticTokens) {
    semanticByStart.set(`${token.line}:${token.column}`, token);
  }

  return tokenizeCySnippet(source)
    .map((token) => {
      const semantic = semanticByStart.get(`${token.line}:${token.column}`);
      const kind = semantic && semantic.length === token.text.length ? semanticTokenKind(semantic) : token.kind;
      if (kind === 'plain') {
        return escapeHtml(token.text);
      }
      return `<span class="cy-code-token cy-code-token--${kind}">${escapeHtml(token.text)}</span>`;
    })
    .join('');
}

function readQuotedString(source: string, start: number, quote: string): number {
  let index = start + 1;
  while (index < source.length) {
    if (source[index] === '\\') {
      index += 2;
      continue;
    }
    if (source[index] === quote) {
      return index + 1;
    }
    index += 1;
  }
  return source.length;
}

function cyTokenKind(word: string): string {
  if (cyKeywordSet.has(word)) {
    return 'keyword';
  }
  if (cyControlKeywordSet.has(word)) {
    return 'control-keyword';
  }
  if (cyOperatorKeywordSet.has(word)) {
    return 'operator-keyword';
  }
  if (cyBuiltinKeywordSet.has(word)) {
    return 'builtin';
  }
  if (cyLiteralSet.has(word)) {
    return 'literal';
  }
  if (cyTypeKeywordSet.has(word)) {
    return 'type';
  }
  return 'identifier';
}

function semanticTokenKind(token: HighlightToken): string {
  if (token.type === 'typeParameter') {
    return 'type-parameter';
  }
  return token.type;
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
