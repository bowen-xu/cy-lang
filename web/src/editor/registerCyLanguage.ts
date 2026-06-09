import * as monaco from 'monaco-editor';
import EditorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker';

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
      { token: 'keyword', foreground: '77d5ff', fontStyle: 'bold' },
      { token: 'keyword.operator', foreground: 'd8a7ff' },
      { token: 'support.function', foreground: '8df0d8' },
      { token: 'type', foreground: 'f2d277' },
      { token: 'constant.language', foreground: 'ffb88a' },
      { token: 'number', foreground: 'ffb88a' },
      { token: 'string', foreground: 'f2d277' },
      { token: 'string.escape', foreground: '8df0d8' },
      { token: 'comment', foreground: '718195', fontStyle: 'italic' },
      { token: 'operator', foreground: 'd8e4ec' },
      { token: 'delimiter', foreground: '9fb0c0' }
    ],
    colors: {
      'editor.background': '#0a1016',
      'editor.foreground': '#e6edf3',
      'editorLineNumber.foreground': '#5d6b78',
      'editorLineNumber.activeForeground': '#9fb0c0',
      'editorCursor.foreground': '#32d3b6',
      'editor.selectionBackground': '#1f4f5e',
      'editor.inactiveSelectionBackground': '#18303a',
      'editor.lineHighlightBackground': '#0f1922',
      'editorGutter.background': '#0a1016',
      'editorWidget.background': '#111923',
      'editorSuggestWidget.background': '#111923',
      'editorSuggestWidget.border': '#263545'
    }
  });

  registered = true;
}

export { CY_LANGUAGE_ID, CY_THEME_ID };
