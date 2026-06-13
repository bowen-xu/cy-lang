// Cy Language ANTLR4 Grammar.
// Blocks are indentation-based. The lexer emits INDENT/DEDENT tokens.

grammar Cy;

tokens { INDENT, DEDENT }

@lexer::header {
from cyc.grammar.definition.CyLexerBase import (
    INDENT,
    DEDENT,
    NEW_LINE_PATTERN,
    SPACES_PATTERN,
    reset,
    emitToken,
    nextToken,
    createDedent,
    commonToken,
    getIndentationCount,
    atStartOfInput,
    openBrace,
    closeBrace,
    onNewLine,
)
}

@lexer::members {
INDENT = INDENT
DEDENT = DEDENT
NEW_LINE_PATTERN = NEW_LINE_PATTERN
SPACES_PATTERN = SPACES_PATTERN
reset = reset
emitToken = emitToken
nextToken = nextToken
createDedent = createDedent
commonToken = commonToken
getIndentationCount = getIndentationCount
atStartOfInput = atStartOfInput
openBrace = openBrace
closeBrace = closeBrace
onNewLine = onNewLine
}

// =====================
// Parser Rules
// =====================

module
    : (top_level_stmt)* EOF
    ;

top_level_stmt
    : decorated_top_level_stmt
    | import_stmt
    | func_def
    | protocol_def
    | class_def
    | top_level_type_alias_decl
    | top_level_var_decl
    | const_decl
    | top_level_exec_stmt
    | NEWLINE
    ;

top_level_type_alias_decl
    : NAME '=' type_alias_type_expr NEWLINE
    ;

top_level_var_decl
    : NAME ':' type_expr (LPAREN arglist? RPAREN | '=' expr)?
    | NAME '=' expr
    ;

top_level_exec_stmt
    : top_level_simple_stmt NEWLINE
    | compound_stmt
    ;

top_level_simple_stmt
    : 'return' (expr (',' expr)*)?
    | 'pass'
    | 'raise' expr?
    | 'del' expr
    | typed_assignment
    | assignment
    | expr
    ;

decorated_top_level_stmt
    : (decorator NEWLINE)+ decorated_top_level_target
    ;

decorated_top_level_target
    : 'import' dotted_name ('as' NAME)? NEWLINE
    | 'from' dotted_name 'import' import_items NEWLINE
    | 'def' NAME generic_params? LPAREN params? RPAREN ('->' return_type)? ':' (NEWLINE block | '...' NEWLINE)
    ;

// --- Imports ---
import_stmt
    : 'import' dotted_name ('as' NAME)? NEWLINE
    | 'from' dotted_name 'import' import_items NEWLINE
    ;

import_items
    : '*' | NAME ('as' NAME)? (',' NAME ('as' NAME)?)*
    ;

dotted_name: NAME ('.' NAME)*;

// --- Declarations ---

// For standalone var_decl at module level or inside simple_stmt
// NOTE: no NEWLINE here — simple_stmt/stmt handles it
var_decl
    : NAME ':' type_expr (LPAREN arglist? RPAREN | '=' expr)?
    | NAME '=' expr
    | NAME
    ;

const_decl
    : NAME ':' 'const' LBRACK type_expr RBRACK '=' expr
    ;

// --- Functions ---

func_def
    : (decorator NEWLINE)* 'def' NAME generic_params? LPAREN params? RPAREN ('->' return_type)? ':' (NEWLINE block | '...' NEWLINE)
    ;

decorator
    : '@' decorator_name (LPAREN arglist? RPAREN)?
    ;

decorator_name
    : NAME
    | 'const'
    | OVERLOAD
    | PROPERTY
    | STATICMETHOD
    | CLASSMETHOD
    ;

generic_params
    : LBRACK generic_param (',' generic_param)* RBRACK
    ;

generic_param
    : NAME (':' type_expr ('=' type_expr)? | '=' type_expr)?
    ;

params
    : param (',' param)* (',' pos_rest (',' param)* (',' kw_rest)? | ',' kw_rest)?
    | pos_rest (',' param)* (',' kw_rest)?
    | kw_rest
    ;

param
    : NAME (':' type_expr)? ('=' expr)?
    | 'self' (':' type_expr)?
    ;

pos_rest
    : '*' NAME (':' type_expr)?
    ;

kw_rest
    : '**' NAME (':' type_expr)?
    ;

return_type
    : type_expr (',' type_expr)*
    | 'tuple' LBRACK type_expr (',' type_expr)* RBRACK
    ;

// --- Classes (minimal) ---

protocol_def
    : 'protocol' NAME generic_params? (LPAREN type_expr (',' type_expr)* RPAREN)? ':' NEWLINE protocol_block
    ;

protocol_block
    : INDENT (NEWLINE* protocol_member)* NEWLINE* DEDENT
    ;

protocol_member
    : associated_type_decl
    | 'def' NAME generic_params? LPAREN params? RPAREN ('->' return_type)? (':' (NEWLINE block | '...' NEWLINE) | NEWLINE)
    ;

associated_type_decl
    : 'type' NAME ('=' type_expr)? NEWLINE
    ;

class_def
    : (decorator NEWLINE)* 'class' NAME generic_params? (LPAREN type_expr (',' type_expr)* RPAREN)? ':' NEWLINE class_block
    ;

class_block
    : INDENT (NEWLINE* class_member)* NEWLINE* DEDENT
    ;

class_member
    : associated_type_decl
    | stmt
    ;

// --- Block ---
block
    : INDENT (NEWLINE* stmt)* NEWLINE* DEDENT
    ;

suite
    : (NEWLINE* stmt)* NEWLINE*
    ;

stmt
    : simple_stmt NEWLINE
    | compound_stmt
    | func_def        // nested functions (methods, closures)
    ;

simple_stmt
    : 'return' (expr (',' expr)*)?
    | 'break'
    | 'continue'
    | 'pass'
    | 'raise' expr?
    | 'del' expr
    | 'nonlocal' NAME (',' NAME)*
    | 'global' NAME (',' NAME)*
    | type_alias_decl
    | var_decl
    | const_decl
    | typed_assignment
    | assignment
    | expr
    ;

type_alias_decl
    : NAME '=' type_alias_type_expr
    ;

compound_stmt
    : if_stmt
    | elif_stmt
    | else_stmt
    | match_stmt
    | while_stmt
    | for_stmt
    | try_stmt
    ;

if_stmt
    : 'if' expr ':' NEWLINE block
    ;

elif_stmt
    : 'elif' expr ':' NEWLINE block
    ;

else_stmt
    : 'else' ':' NEWLINE block
    ;

match_stmt
    : 'match' expr ':' NEWLINE INDENT (NEWLINE* case_clause)+ NEWLINE* DEDENT
    ;

case_clause
    : 'case' match_pattern ('as' NAME)? ('if' expr)? ':' NEWLINE block
    ;

match_pattern
    : '_'
    | tuple_match_pattern
    | class_match_pattern
    | literal
    | type_expr
    ;

tuple_match_pattern
    : '(' tuple_match_pattern_element ',' ')'
    | '(' tuple_match_pattern_element ',' tuple_match_pattern_element (',' tuple_match_pattern_element)* ','? ')'
    ;

tuple_match_pattern_element
    : '*' ('_' | NAME)
    | '_' ('as' NAME)?
    | tuple_match_pattern ('as' NAME)?
    | class_match_pattern ('as' NAME)?
    | literal ('as' NAME)?
    | type_expr ('as' NAME)?
    ;

class_match_pattern
    : type_name=NAME LPAREN (class_match_pattern_field | class_match_pattern_element) (',' (class_match_pattern_field | class_match_pattern_element))* ','? RPAREN
    ;

class_match_pattern_field
    : field_name=NAME (':' tuple_match_pattern)? ('as' bind_name=NAME)?
    | field_name=NAME ':' class_match_pattern ('as' bind_name=NAME)?
    | field_name=NAME ':' literal ('as' bind_name=NAME)?
    | field_name=NAME ':' type_expr ('as' bind_name=NAME)?
    ;

class_match_pattern_element
    : '_' ('as' bind_name=NAME)?
    | tuple_match_pattern ('as' bind_name=NAME)?
    | class_match_pattern ('as' bind_name=NAME)?
    | literal ('as' bind_name=NAME)?
    | type_expr ('as' bind_name=NAME)?
    ;

while_stmt
    : 'while' expr ':' NEWLINE block
    ;

for_stmt
    : 'for' target_list 'in' expr ':' NEWLINE block
    ;

try_stmt
    : 'try' ':' NEWLINE block NEWLINE* except_clause* finally_clause?
    ;

except_clause
    : 'except' (NAME ('as' NAME)?)? ':' NEWLINE block
    ;

finally_clause
    : 'finally' ':' NEWLINE block
    ;

target_list
    : target (',' target)*
    ;

target
    : NAME
    | primary
    | subscript
    | deref_expr
    | attr_access
    ;

typed_target
    : primary
    | subscript
    | deref_expr
    | attr_access
    ;

attr_access
    : ('self' | NAME) '.' NAME
    ;

// --- Expressions ---

expr
    : ternary
    ;

assignment
    : target_list '=' expr
    ;

typed_assignment
    : typed_target ':' type_expr '=' expr
    ;

ternary
    : or_expr ('if' or_expr 'else' ternary)?
    ;

or_expr
    : and_expr ('or' and_expr)*
    ;

and_expr
    : not_expr ('and' not_expr)*
    ;

not_expr
    : 'not' not_expr
    | comparison
    ;

comparison
    : bitwise (comp_op bitwise)*
    ;

comp_op
    : '==' | '!=' | '<' | '>' | '<=' | '>=' | 'in' | 'not' 'in'
    ;

bitwise
    : arith (bit_op arith)*
    ;

bit_op
    : '|' | '&' | '^' | '<<' | '>>'
    ;

arith
    : term (add_op term)*
    ;

add_op
    : '+' | '-'
    ;

term
    : unary (mul_op unary)*
    ;

mul_op
    : '*' | '/' | '//' | '%'
    ;

unary
    : unary_op unary
    | exponent
    ;

unary_op
    : '+' | '-' | '~'
    ;

exponent
    : primary ('**' exponent)?
    ;

primary
    : atom trailer*
    ;

atom
    : LPAREN expr RPAREN                        # ParenExpr
    | literal                                   # LitExpr
    | NAME LBRACK type_expr (',' type_expr)* RBRACK LPAREN arglist? RPAREN  # GenericClassConsExpr
    | NAME LBRACK type_expr (',' type_expr)* RBRACK  # GenericClassTypeObjectExpr
    | NAME                                      # NameExpr
    | 'self'                                    # SelfExpr
    | 'isinstance' LPAREN expr ',' type_expr RPAREN   # IsinstanceExpr
    | 'type' LPAREN expr RPAREN                       # TypeExpr
    | 'hasattr' LPAREN expr ',' STRING RPAREN         # HasattrExpr
    | 'slice' LPAREN arglist? RPAREN                  # SliceConsExpr
    | list_literal                              # ListLitExpr
    | tuple_literal                             # TupleLitExpr
    | dict_literal                              # DictLitExpr
    | set_literal                               # SetLitExpr
    | lambda_expr                               # LambdaExpr
    | 'ref' LPAREN expr RPAREN                        # RefExpr
    | 'cref' LPAREN expr RPAREN                       # CrefExpr
    | 'vref' LBRACK type_expr RBRACK LPAREN expr RPAREN  # VrefExpr
    | 'ref' LBRACK type_expr RBRACK '.' 'unsafe_cast' LPAREN expr RPAREN  # UnsafeCastExpr
    | 'new' (LPAREN expr RPAREN)? type_expr LPAREN arglist? RPAREN  # NewExpr
    | 'set' LBRACK type_expr RBRACK LPAREN RPAREN     # EmptySetConsExpr
    | 'array' LBRACK type_expr (',' (expr | '...'))? RBRACK LPAREN arglist? RPAREN  # ArrayConsExpr
    | 'variant' LBRACK type_expr (',' type_expr)* RBRACK LPAREN expr RPAREN      # VariantConsExpr
    ;

trailer
    : LPAREN arglist? RPAREN                        # CallTrailer
    | LBRACK subscript_list RBRACK                  # SubscriptTrailer
    | '.' NAME                                      # AttrTrailer
    | LPAREN RPAREN                                 # DerefTrailer
    ;

arglist
    : argument (',' argument)* ','?
    ;

argument
    : NAME '=' expr                                # KeywordArgument
    | '**' expr                                    # KwStarArgument
    | '*' expr                                     # StarArgument
    | expr                                         # PositionalArgument
    ;

subscript_list
    : expr                                          # SingleSubscript
    | expr ':' expr? (':' expr?)?                   # SliceSubscript
    | ':' expr? (':' expr?)?                        # SliceSubscriptStart
    ;

deref_expr
    : primary LPAREN RPAREN
    ;

subscript
    : primary LBRACK subscript_list RBRACK
    ;

// --- Lambda ---

lambda_expr
    : 'lambda' lambda_params? ':' expr
    ;

lambda_params
    : lambda_param (',' lambda_param)*
    ;

lambda_param
    : NAME (':' type_expr)?
    | LPAREN NAME (':' type_expr)? RPAREN
    ;

// --- Literals ---

literal
    : INTEGER
    | FLOAT
    | STRING
    | 'True'
    | 'False'
    | 'None'
    ;

list_literal
    : LBRACK (expr (',' expr)* ','?)? RBRACK
    ;

tuple_literal
    : LPAREN expr ',' (expr (',' expr)* ','?)? RPAREN
    | LPAREN RPAREN
    ;

dict_literal
    : LBRACE (expr ':' expr (',' expr ':' expr)* ','?)? RBRACE
    ;

set_literal
    : LBRACE expr (',' expr)* ','? RBRACE
    ;

// --- Types ---

type_expr
    : type_term ('|' type_term)*
    ;

type_alias_type_expr
    : type_alias_type_term ('|' type_term)*
    ;

type_alias_type_term
    : primitive_type_alias_keyword
    | type_alias_type_primary
    | LPAREN type_expr RPAREN
    | 'ref' LBRACK type_expr RBRACK
    | 'cref' LBRACK type_expr RBRACK
    | 'uref'
    | 'vref' LBRACK type_expr RBRACK
    | 'list' LBRACK type_expr RBRACK
    | 'dict' LBRACK type_expr ',' type_expr RBRACK
    | 'set' LBRACK type_expr RBRACK
    | 'tuple' LBRACK type_expr (',' type_expr)* RBRACK
    | 'array' LBRACK type_expr (',' (expr | '...'))? RBRACK
    | 'variant' LBRACK type_expr (',' type_expr)* RBRACK
    | 'const' LBRACK type_expr RBRACK
    | 'type' LBRACK type_expr RBRACK
    | 'optional' LBRACK type_expr (',' type_expr)* RBRACK
    | 'callable' LBRACK LBRACK (type_expr (',' type_expr)*)? RBRACK ',' type_expr RBRACK
    ;

type_alias_type_primary
    : NAME ('.' NAME)* LBRACK (associated_type_constraint (',' associated_type_constraint)* | type_expr (',' type_expr)*) RBRACK
    ;

primitive_type_alias_keyword
    : 'int8' | 'int16' | 'int32' | 'int64'
    | 'uint8' | 'uint16' | 'uint32' | 'uint64'
    | 'float32' | 'float64'
    | 'bool' | 'str' | 'NoneType' | 'slice'
    | 'Iterable' | 'Iterator'
    ;

type_term
    : type_primary
    | LPAREN type_expr RPAREN
    | 'ref' LBRACK type_expr RBRACK
    | 'cref' LBRACK type_expr RBRACK
    | 'uref'
    | 'vref' LBRACK type_expr RBRACK
    | 'list' LBRACK type_expr RBRACK
    | 'ilist' LBRACK type_expr RBRACK
    | 'dict' LBRACK type_expr ',' type_expr RBRACK
    | 'set' LBRACK type_expr RBRACK
    | 'tuple' LBRACK type_expr (',' type_expr)* RBRACK
    | 'array' LBRACK type_expr (',' (expr | '...'))? RBRACK
    | 'variant' LBRACK type_expr (',' type_expr)* RBRACK
    | 'const' LBRACK type_expr RBRACK
    | 'type' LBRACK type_expr RBRACK
    | 'optional' LBRACK type_expr (',' type_expr)* RBRACK
    | 'callable' LBRACK LBRACK (type_expr (',' type_expr)*)? RBRACK ',' type_expr RBRACK
    ;

primitive_type_keyword
    : 'int8' | 'int16' | 'int32' | 'int64'
    | 'uint8' | 'uint16' | 'uint32' | 'uint64'
    | 'float32' | 'float64'
    | 'bool' | 'str' | 'None' | 'NoneType' | 'slice'
    | 'Iterable' | 'Iterator'
    ;

type_primary
    : NAME ('.' NAME)* (LBRACK (associated_type_constraint (',' associated_type_constraint)* | type_expr (',' type_expr)*) RBRACK)?
    | primitive_type_keyword
    ;

associated_type_constraint
    : NAME '=' type_expr
    ;

// =====================
// Lexer Rules
// =====================

// --- Keywords (must precede NAME) ---
DEF: 'def';          CLASS: 'class';
IF: 'if';            ELIF: 'elif';        ELSE: 'else';
MATCH: 'match';      CASE: 'case';
WHILE: 'while';      FOR: 'for';          IN: 'in';
TRY: 'try';          EXCEPT: 'except';    FINALLY: 'finally';  RAISE: 'raise';
RETURN: 'return';    BREAK: 'break';      CONTINUE: 'continue';
PASS: 'pass';        DEL: 'del';          NEW: 'new';
IMPORT: 'import';    FROM: 'from';        AS: 'as';
LAMBDA: 'lambda';    NONLOCAL: 'nonlocal'; GLOBAL: 'global';
AND: 'and';          OR: 'or';            NOT: 'not';
SELF: 'self';
TRUE: 'True';        FALSE: 'False';      NONE: 'None';
ISINSTANCE: 'isinstance';  TYPE: 'type';  HASATTR: 'hasattr';
OVERLOAD: 'overload';      PROPERTY: 'property';
STATICMETHOD: 'staticmethod';  CLASSMETHOD: 'classmethod';

// --- Identifiers ---
NAME: [a-zA-Z_][a-zA-Z0-9_]*;

// --- Numbers ---
INTEGER: DECIMAL | HEX | OCTAL | BINARY;
fragment DECIMAL: [1-9][0-9]* | '0';
fragment HEX: '0' [xX] [0-9a-fA-F]+;
fragment OCTAL: '0' [oO] [0-7]+;
fragment BINARY: '0' [bB] [01]+;

FLOAT
    : [0-9]+ '.' [0-9]* ([eE] [+-]? [0-9]+)?
    | [0-9]+ [eE] [+-]? [0-9]+
    | '.' [0-9]+ ([eE] [+-]? [0-9]+)?
    ;

// --- Strings ---
STRING
    : '"' (ESC | ~["\\])* '"'
    | '\'' (ESC_SQ | ~['\\])* '\''
    | '"""' .*? '"""'
    | '\'\'\'' .*? '\'\'\''
    ;
fragment ESC: '\\' [\\'"nrt0];
fragment ESC_SQ: '\\' [\\'"nrt0];

// --- Newlines, comments & whitespace ---
NEWLINE
    : ({self.atStartOfInput()}? SPACES | ('\r'? '\n' | '\r' | '\f') SPACES?) {self.onNewLine()}
    ;

SKIP_: (SPACES | COMMENT | LINE_JOINING) -> skip;

// --- Explicit delimiters still exist for literals and grouping ---
LPAREN: '(' {self.openBrace()};
RPAREN: ')' {self.closeBrace()};
LBRACK: '[' {self.openBrace()};
RBRACK: ']' {self.closeBrace()};
LBRACE: '{' {self.openBrace()};
RBRACE: '}' {self.closeBrace()};

fragment SPACES: [ \t]+;
fragment COMMENT: '#' ~[\r\n\f]*;
fragment LINE_JOINING: '\\' SPACES? ('\r'? '\n' | '\r' | '\f');
