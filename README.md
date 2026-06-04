
Generate the grammar code
```
antlr -Dlanguage=Python3 -visitor cyc/grammar/definition/Cy.g4 -o cyc/grammar/antlr -Xexact-output-dir
```

```
python generate_basictype_ops.py
```

Generate Unicode grapheme property tables from local UCD files
```
python tools/generate_unicode_grapheme_data.py \
  --grapheme-break-property /path/to/GraphemeBreakProperty.txt \
  --emoji-data /path/to/emoji-data.txt \
  --derived-core-properties /path/to/DerivedCoreProperties.txt \
  --grapheme-break-test /path/to/GraphemeBreakTest.txt \
  --output cyc/codegen/unicode_grapheme_data.py
```

Check that the generated tables are current and still pass GraphemeBreakTest
```
python tools/generate_unicode_grapheme_data.py \
  --grapheme-break-property /path/to/GraphemeBreakProperty.txt \
  --emoji-data /path/to/emoji-data.txt \
  --derived-core-properties /path/to/DerivedCoreProperties.txt \
  --grapheme-break-test /path/to/GraphemeBreakTest.txt \
  --output cyc/codegen/unicode_grapheme_data.py \
  --check
```
