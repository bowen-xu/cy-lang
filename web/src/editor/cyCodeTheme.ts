export const cyCodeTheme = {
  background: '#1f1f1f',
  foreground: '#cccccc',
  lineNumber: '#6e7681',
  activeLineNumber: '#cccccc',
  cursor: '#aeafad',
  selection: '#264f78',
  inactiveSelection: '#3a3d41',
  lineHighlight: '#2a2a2a',
  widgetBackground: '#202020',
  widgetBorder: '#313131',
  comment: '#6a9955',
  string: '#ce9178',
  stringEscape: '#d7ba7d',
  number: '#b5cea8',
  keyword: '#569cd6',
  controlKeyword: '#c586c0',
  operatorKeyword: '#569cd6',
  operator: '#d4d4d4',
  builtin: '#dcdcaa',
  literal: '#569cd6',
  type: '#4ec9b0',
  class: '#4ec9b0',
  interface: '#4ec9b0',
  typeParameter: '#4ec9b0',
  function: '#dcdcaa',
  module: '#4ec9b0',
  variable: '#9cdcfe',
  identifier: '#9cdcfe',
  delimiter: '#d4d4d4'
} as const;

export type CyCodeThemeToken = keyof typeof cyCodeTheme;

export function codeThemeCssVariables(): Record<string, string> {
  return {
    '--cy-code-background': cyCodeTheme.background,
    '--cy-code-foreground': cyCodeTheme.foreground,
    '--cy-code-comment': cyCodeTheme.comment,
    '--cy-code-string': cyCodeTheme.string,
    '--cy-code-string-escape': cyCodeTheme.stringEscape,
    '--cy-code-number': cyCodeTheme.number,
    '--cy-code-keyword': cyCodeTheme.keyword,
    '--cy-code-control-keyword': cyCodeTheme.controlKeyword,
    '--cy-code-operator-keyword': cyCodeTheme.operatorKeyword,
    '--cy-code-operator': cyCodeTheme.operator,
    '--cy-code-builtin': cyCodeTheme.builtin,
    '--cy-code-literal': cyCodeTheme.literal,
    '--cy-code-type': cyCodeTheme.type,
    '--cy-code-class': cyCodeTheme.class,
    '--cy-code-interface': cyCodeTheme.interface,
    '--cy-code-type-parameter': cyCodeTheme.typeParameter,
    '--cy-code-function': cyCodeTheme.function,
    '--cy-code-module': cyCodeTheme.module,
    '--cy-code-variable': cyCodeTheme.variable,
    '--cy-code-identifier': cyCodeTheme.identifier,
    '--cy-code-delimiter': cyCodeTheme.delimiter
  };
}
