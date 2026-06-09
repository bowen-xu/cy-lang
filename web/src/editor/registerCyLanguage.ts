import * as monaco from 'monaco-editor';
import EditorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker';

import { cyCodeTheme } from './cyCodeTheme';
import { cyMonarchLanguage } from './cyMonarch.generated';

const CY_LANGUAGE_ID = 'cy';
const CY_THEME_ID = 'cy-dark';
let registered = false;

export function registerCyLanguage(): void {
  if (registered) {
    return;
  }

  const monacoGlobal = globalThis as typeof globalThis & {
    MonacoEnvironment?: {
      getWorker: () => Worker;
    };
  };
  monacoGlobal.MonacoEnvironment ??= {
    getWorker: () => new EditorWorker()
  };

  monaco.languages.register({
    id: CY_LANGUAGE_ID,
    extensions: ['.cy'],
    aliases: ['Cy', 'cy']
  });
  monaco.languages.setMonarchTokensProvider(CY_LANGUAGE_ID, cyMonarchLanguage);
  monaco.languages.setLanguageConfiguration(CY_LANGUAGE_ID, {
    comments: {
      lineComment: '#'
    },
    brackets: [
      ['{', '}'],
      ['[', ']'],
      ['(', ')']
    ],
    autoClosingPairs: [
      { open: '{', close: '}' },
      { open: '[', close: ']' },
      { open: '(', close: ')' },
      { open: '"', close: '"', notIn: ['string'] },
      { open: "'", close: "'", notIn: ['string'] }
    ],
    surroundingPairs: [
      { open: '{', close: '}' },
      { open: '[', close: ']' },
      { open: '(', close: ')' },
      { open: '"', close: '"' },
      { open: "'", close: "'" }
    ],
    folding: {
      offSide: true
    }
  });

  monaco.editor.defineTheme(CY_THEME_ID, {
    base: 'vs-dark',
    inherit: true,
    rules: [
      { token: 'keyword', foreground: colorForMonaco(cyCodeTheme.keyword), fontStyle: 'bold' },
      { token: 'keyword.control', foreground: colorForMonaco(cyCodeTheme.controlKeyword) },
      { token: 'keyword.operator', foreground: colorForMonaco(cyCodeTheme.operatorKeyword) },
      { token: 'support.function', foreground: colorForMonaco(cyCodeTheme.builtin) },
      { token: 'type', foreground: colorForMonaco(cyCodeTheme.type) },
      { token: 'constant.language', foreground: colorForMonaco(cyCodeTheme.literal) },
      { token: 'identifier', foreground: colorForMonaco(cyCodeTheme.identifier) },
      { token: 'number', foreground: colorForMonaco(cyCodeTheme.number) },
      { token: 'number.float', foreground: colorForMonaco(cyCodeTheme.number) },
      { token: 'number.hex', foreground: colorForMonaco(cyCodeTheme.number) },
      { token: 'number.octal', foreground: colorForMonaco(cyCodeTheme.number) },
      { token: 'number.binary', foreground: colorForMonaco(cyCodeTheme.number) },
      { token: 'string', foreground: colorForMonaco(cyCodeTheme.string) },
      { token: 'string.escape', foreground: colorForMonaco(cyCodeTheme.stringEscape) },
      { token: 'comment', foreground: colorForMonaco(cyCodeTheme.comment), fontStyle: 'italic' },
      { token: 'operator', foreground: colorForMonaco(cyCodeTheme.operator) },
      { token: 'delimiter', foreground: colorForMonaco(cyCodeTheme.delimiter) }
    ],
    colors: {
      'editor.background': cyCodeTheme.background,
      'editor.foreground': cyCodeTheme.foreground,
      'editorLineNumber.foreground': cyCodeTheme.lineNumber,
      'editorLineNumber.activeForeground': cyCodeTheme.activeLineNumber,
      'editorCursor.foreground': cyCodeTheme.cursor,
      'editor.selectionBackground': cyCodeTheme.selection,
      'editor.inactiveSelectionBackground': cyCodeTheme.inactiveSelection,
      'editor.lineHighlightBackground': cyCodeTheme.lineHighlight,
      'editorGutter.background': cyCodeTheme.background,
      'editorWidget.background': cyCodeTheme.widgetBackground,
      'editorSuggestWidget.background': cyCodeTheme.widgetBackground,
      'editorSuggestWidget.border': cyCodeTheme.widgetBorder
    }
  });

  registered = true;
}

function colorForMonaco(color: string): string {
  return color.replace(/^#/, '');
}

export { CY_LANGUAGE_ID, CY_THEME_ID };
