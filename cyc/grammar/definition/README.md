> **Language**: **English** · [简体中文](README.zh-CN.md)

# Cy Grammar Definition

This directory contains the source grammar used by the Cy parser.

```text
cyc/grammar/definition/
  Cy.g4             # ANTLR grammar definition
  CyLexerBase.py    # lexer base class used by the generated lexer
```

Generated Python parser files are written to:

```text
cyc/grammar/antlr/
```

## Regenerate ANTLR Parser

Run this command from the repository root after changing `Cy.g4`:

```bash
antlr -Dlanguage=Python3 -visitor cyc/grammar/definition/Cy.g4 -o cyc/grammar/antlr -Xexact-output-dir
```

The generated files are consumed by the compiler frontend and by tools that rely on parser contexts, including semantic syntax highlighting for the website.

## Related Generated Files

Primitive type operation tables are maintained by:

```bash
python generate_basictype_ops.py
```

Unicode grapheme property tables are generated from local UCD files:

```bash
python tools/generate_unicode_grapheme_data.py \
  --grapheme-break-property /path/to/GraphemeBreakProperty.txt \
  --emoji-data /path/to/emoji-data.txt \
  --derived-core-properties /path/to/DerivedCoreProperties.txt \
  --grapheme-break-test /path/to/GraphemeBreakTest.txt \
  --output cyc/codegen/unicode_grapheme_data.py
```

Check that generated Unicode tables are current:

```bash
python tools/generate_unicode_grapheme_data.py \
  --grapheme-break-property /path/to/GraphemeBreakProperty.txt \
  --emoji-data /path/to/emoji-data.txt \
  --derived-core-properties /path/to/DerivedCoreProperties.txt \
  --grapheme-break-test /path/to/GraphemeBreakTest.txt \
  --output cyc/codegen/unicode_grapheme_data.py \
  --check
```
