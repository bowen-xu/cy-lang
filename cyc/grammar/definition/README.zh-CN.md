> **语言 / Language**: [English](README.md) · **简体中文**

# Cy 语法定义

本目录包含 Cy 解析器使用的源语法定义：

```text
cyc/grammar/definition/
  Cy.g4             # ANTLR 语法定义
  CyLexerBase.py    # 生成词法分析器使用的缩进基类
```

生成的 Python 解析器文件输出到：

```text
cyc/grammar/antlr/
```

## 重新生成 ANTLR 解析器

修改 `Cy.g4` 后，在仓库根目录运行：

```bash
antlr -Dlanguage=Python3 -visitor cyc/grammar/definition/Cy.g4 -o cyc/grammar/antlr -Xexact-output-dir
```

生成的文件供编译器前端及依赖解析器上下文的工具使用。

## 相关生成文件

基础类型运算表由以下脚本维护：

```bash
python generate_basictype_ops.py
```

Unicode 字素簇属性表从本地 UCD 文件生成：

```bash
python tools/generate_unicode_grapheme_data.py \
  --grapheme-break-property /path/to/GraphemeBreakProperty.txt \
  --emoji-data /path/to/emoji-data.txt \
  --derived-core-properties /path/to/DerivedCoreProperties.txt \
  --grapheme-break-test /path/to/GraphemeBreakTest.txt \
  --output tools/unicode_grapheme_data.py
```

检查生成的 Unicode 表是否最新：

```bash
python tools/generate_unicode_grapheme_data.py \
  --grapheme-break-property /path/to/GraphemeBreakProperty.txt \
  --emoji-data /path/to/emoji-data.txt \
  --derived-core-properties /path/to/DerivedCoreProperties.txt \
  --grapheme-break-test /path/to/GraphemeBreakTest.txt \
  --output tools/unicode_grapheme_data.py \
  --check
```

请勿直接手改上述生成产物；所有变更均应修改源定义或生成器后重新生成。
