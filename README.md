
Generate the grammar code
```
antlr -Dlanguage=Python3 -visitor cyc/grammar/definition/Cy.g4 -o cyc/grammar/antlr -Xexact-output-dir
```

```
python generate_basictype_ops.py
```
