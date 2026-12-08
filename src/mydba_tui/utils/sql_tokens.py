"""
Shared MySQL SQL tokenizer and styles.

One definition of what a token is and how each kind looks, used by every place
that shows SQL: the Rich views (``mysql_highlight.highlight_mysql``) and the SQL
Workspace editor. Pure text, no Textual import.

Color scheme based on VS Code Dark+ theme:
- Keywords (DML/DDL): #c586c0 (purple)
- Flow control: #569cd6 (blue)
- Data types: #4ec9b0 (teal)
- Built-in functions: #dcdcaa (yellow)
- Strings: #ce9178 (orange)
- Numbers: #b5cea8 (light green)
- Comments: #6a9955 (green)
- Version comment markers (``/*!80000``): #d16969 (red-pink, bold)
- Optimizer hints (``/*+ ... */``): #4fc1ff (blue, names bold)
- Operators/punctuation: #cccccc (light gray)
- Identifiers, variables: #9cdcfe (light blue)

Executable comments are code, not notes: ``/*!NNNNN ... */`` (and MariaDB
``/*M!NNNNN ... */``) run on servers of that version or newer, and
``/*+ ... */`` holds optimizer hints.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from rich.style import Style

# --- Color definitions (VS Code Dark+ inspired) ---

_C_KEYWORD = Style(color="#c586c0", bold=True)  # Purple — SQL keywords
_C_FLOW = Style(color="#569cd6", bold=True)  # Blue — flow control
_C_TYPE = Style(color="#4ec9b0")  # Teal — data types
_C_FUNCTION = Style(color="#dcdcaa")  # Yellow — built-in functions
_C_STRING = Style(color="#ce9178")  # Orange — strings
_C_NUMBER = Style(color="#b5cea8")  # Light green — numbers
_C_COMMENT = Style(color="#6a9955", italic=True)  # Green italic — comments
_C_OPERATOR = Style(color="#cccccc")  # Light gray — operators
_C_IDENTIFIER = Style(color="#9cdcfe")  # Light blue — backtick-quoted names
_C_SYSVAR = Style(color="#9cdcfe")  # Light blue — @@variables
_C_USERVAR = Style(color="#9cdcfe")  # Light blue — @variables
_C_PARAM = Style(color="#9cdcfe")  # Light blue — procedure params
_C_CONSTANT = Style(color="#7daf9c")  # Muted teal — TRUE/FALSE/NULL
_C_VERSION_MARK = Style(color="#d16969", bold=True)  # Red-pink — /*!80000 and */
_C_HINT_MARK = Style(color="#4fc1ff")  # Blue — /*+ ... */
_C_HINT_NAME = Style(color="#4fc1ff", bold=True)  # Blue bold — hint names

# --- MySQL 8.0/8.4 keyword sets ---

# DML/DDL keywords
_KEYWORDS = frozenset(
    {
        "SELECT",
        "FROM",
        "WHERE",
        "AND",
        "OR",
        "NOT",
        "IN",
        "EXISTS",
        "BETWEEN",
        "LIKE",
        "IS",
        "AS",
        "ON",
        "USING",
        "JOIN",
        "INNER",
        "LEFT",
        "RIGHT",
        "OUTER",
        "CROSS",
        "NATURAL",
        "STRAIGHT_JOIN",
        "INSERT",
        "INTO",
        "VALUES",
        "VALUE",
        "UPDATE",
        "SET",
        "DELETE",
        "REPLACE",
        "MERGE",
        "CALL",
        "DO",
        "CREATE",
        "ALTER",
        "DROP",
        "RENAME",
        "TRUNCATE",
        "TABLE",
        "VIEW",
        "INDEX",
        "DATABASE",
        "SCHEMA",
        "EVENT",
        "PROCEDURE",
        "FUNCTION",
        "TRIGGER",
        "SERVER",
        "TABLESPACE",
        "COLUMN",
        "CONSTRAINT",
        "FOREIGN",
        "PRIMARY",
        "KEY",
        "UNIQUE",
        "REFERENCES",
        "CASCADE",
        "RESTRICT",
        "NO",
        "ACTION",
        "ADD",
        "MODIFY",
        "CHANGE",
        "AFTER",
        "FIRST",
        "GRANT",
        "REVOKE",
        "PRIVILEGES",
        "ALL",
        "TO",
        "WITH",
        "OPTION",
        "IDENTIFIED",
        "BY",
        "SHOW",
        "DESCRIBE",
        "DESC",
        "EXPLAIN",
        "ANALYZE",
        "USE",
        "LOCK",
        "UNLOCK",
        "TABLES",
        "FLUSH",
        "RESET",
        "START",
        "TRANSACTION",
        "COMMIT",
        "ROLLBACK",
        "SAVEPOINT",
        "RELEASE",
        "CHAIN",
        "WORK",
        "ORDER",
        "GROUP",
        "HAVING",
        "LIMIT",
        "OFFSET",
        "UNION",
        "INTERSECT",
        "EXCEPT",
        "DISTINCT",
        "ASC",
        "NULLS",
        "LAST",
        "PARTITION",
        "SUBPARTITION",
        "PARTITIONS",
        "ENGINE",
        "CHARSET",
        "CHARACTER",
        "COLLATE",
        "COMMENT",
        "AUTO_INCREMENT",
        "DEFAULT",
        "SIGNED",
        "UNSIGNED",
        "ZEROFILL",
        "NULL",
        "CHECK",
        "TEMPORARY",
        "IF",
        "ALGORITHM",
        "DEFINER",
        "INVOKER",
        "SECURITY",
        "SQL",
        "DETERMINISTIC",
        "CONTAINS",
        "READS",
        "MODIFIES",
        "DATA",
        "RETURNS",
        "RETURN",
        "LANGUAGE",
        "BEFORE",
        "EACH",
        "ROW",
        "FOLLOWS",
        "PRECEDES",
        "FOR",
        "EVERY",
        "SCHEDULE",
        "AT",
        "STARTS",
        "ENDS",
        "COMPLETION",
        "PRESERVE",
        "ENABLE",
        "DISABLE",
        "SLAVE",
        "LOAD",
        "INFILE",
        "OUTFILE",
        "DUMPFILE",
        "FIELDS",
        "TERMINATED",
        "ENCLOSED",
        "ESCAPED",
        "LINES",
        "STARTING",
        "OPTIONALLY",
        "HANDLER",
        "OPEN",
        "CLOSE",
        "FETCH",
        "NEXT",
        "PREPARE",
        "EXECUTE",
        "DEALLOCATE",
        "SIGNAL",
        "RESIGNAL",
        "CONDITION",
        "SQLSTATE",
        "GET",
        "DIAGNOSTICS",
        "STACKED",
        "FORCE",
        "IGNORE",
        "LOW_PRIORITY",
        "DELAYED",
        "HIGH_PRIORITY",
        "QUICK",
        "CONCURRENT",
        "OVER",
        "WINDOW",
        "ROWS",
        "RANGE",
        "GROUPS",
        "UNBOUNDED",
        "PRECEDING",
        "FOLLOWING",
        "CURRENT",
        "EXCLUDE",
        "TIES",
        "OTHERS",
        "LATERAL",
        "RECURSIVE",
        "CTE",
        "SPATIAL",
        "FULLTEXT",
        "SEPARATOR",
        "BOTH",
        "LEADING",
        "TRAILING",
        "ONLY",
        "SOME",
        "ANY",
        "DUAL",
        "FORMAT",
        "JSON",
        "TREE",
        "ENCRYPTION",
        "COMPRESSED",
        "REDUNDANT",
        "DYNAMIC",
        "COMPACT",
        "ROW_FORMAT",
        "KEY_BLOCK_SIZE",
        "STATS_PERSISTENT",
        "STATS_AUTO_RECALC",
        "STATS_SAMPLE_PAGES",
        "STORAGE",
        "DISK",
        "MEMORY",
        "CONVERT",
        "CAST",
        "INTERVAL",
        "YEAR",
        "MONTH",
        "DAY",
        "HOUR",
        "MINUTE",
        "SECOND",
        "MICROSECOND",
        "WEEK",
        "QUARTER",
        "YEAR_MONTH",
        "DAY_HOUR",
        "DAY_MINUTE",
        "DAY_SECOND",
        "HOUR_MINUTE",
        "HOUR_SECOND",
        "MINUTE_SECOND",
        "COLLATION",
        "BINARY",
        "VARYING",
        "MAXVALUE",
        "LESS",
        "THAN",
        "LINEAR",
        "HASH",
        "LIST",
        "INVISIBLE",
        "VISIBLE",
        "GENERATED",
        "ALWAYS",
        "STORED",
        "VIRTUAL",
        "PERSIST",
        "PERSIST_ONLY",
        "GLOBAL",
        "SESSION",
        "LOCAL",
    }
)

# Procedural/flow control keywords
_FLOW_KEYWORDS = frozenset(
    {
        "BEGIN",
        "END",
        "IF",
        "THEN",
        "ELSE",
        "ELSEIF",
        "CASE",
        "WHEN",
        "WHILE",
        "DO",
        "LOOP",
        "REPEAT",
        "UNTIL",
        "LEAVE",
        "ITERATE",
        "GOTO",
        "DECLARE",
        "CURSOR",
        "CONTINUE",
        "EXIT",
        "OPEN",
        "CLOSE",
        "FETCH",
        "RETURN",
        "RETURNS",
    }
)

# Data types
_TYPES = frozenset(
    {
        "INT",
        "INTEGER",
        "TINYINT",
        "SMALLINT",
        "MEDIUMINT",
        "BIGINT",
        "FLOAT",
        "DOUBLE",
        "REAL",
        "DECIMAL",
        "NUMERIC",
        "DEC",
        "FIXED",
        "BIT",
        "BOOL",
        "BOOLEAN",
        "CHAR",
        "VARCHAR",
        "BINARY",
        "VARBINARY",
        "TINYBLOB",
        "BLOB",
        "MEDIUMBLOB",
        "LONGBLOB",
        "TINYTEXT",
        "TEXT",
        "MEDIUMTEXT",
        "LONGTEXT",
        "ENUM",
        "SET",
        "DATE",
        "TIME",
        "DATETIME",
        "TIMESTAMP",
        "YEAR",
        "JSON",
        "GEOMETRY",
        "POINT",
        "LINESTRING",
        "POLYGON",
        "MULTIPOINT",
        "MULTILINESTRING",
        "MULTIPOLYGON",
        "GEOMETRYCOLLECTION",
        "SERIAL",
        "NCHAR",
        "NVARCHAR",
        "NATIONAL",
        "LONG",
        "PRECISION",
    }
)

# Built-in functions (MySQL 8.0/8.4 — comprehensive list)
_FUNCTIONS = frozenset(
    {
        # String functions
        "ASCII",
        "BIN",
        "BIT_LENGTH",
        "CHAR",
        "CHAR_LENGTH",
        "CHARACTER_LENGTH",
        "CONCAT",
        "CONCAT_WS",
        "ELT",
        "EXPORT_SET",
        "FIELD",
        "FIND_IN_SET",
        "FORMAT",
        "FROM_BASE64",
        "HEX",
        "INSERT",
        "INSTR",
        "LCASE",
        "LEFT",
        "LENGTH",
        "LOAD_FILE",
        "LOCATE",
        "LOWER",
        "LPAD",
        "LTRIM",
        "MAKE_SET",
        "MID",
        "OCT",
        "OCTET_LENGTH",
        "ORD",
        "POSITION",
        "QUOTE",
        "REPEAT",
        "REPLACE",
        "REVERSE",
        "RIGHT",
        "RPAD",
        "RTRIM",
        "SOUNDEX",
        "SPACE",
        "STRCMP",
        "SUBSTR",
        "SUBSTRING",
        "SUBSTRING_INDEX",
        "TO_BASE64",
        "TRIM",
        "UCASE",
        "UNHEX",
        "UPPER",
        "WEIGHT_STRING",
        # Numeric functions
        "ABS",
        "ACOS",
        "ASIN",
        "ATAN",
        "ATAN2",
        "CEIL",
        "CEILING",
        "CONV",
        "COS",
        "COT",
        "CRC32",
        "DEGREES",
        "DIV",
        "EXP",
        "FLOOR",
        "LN",
        "LOG",
        "LOG10",
        "LOG2",
        "MOD",
        "PI",
        "POW",
        "POWER",
        "RADIANS",
        "RAND",
        "ROUND",
        "SIGN",
        "SIN",
        "SQRT",
        "TAN",
        "TRUNCATE",
        # Date/time functions
        "ADDDATE",
        "ADDTIME",
        "CONVERT_TZ",
        "CURDATE",
        "CURRENT_DATE",
        "CURRENT_TIME",
        "CURRENT_TIMESTAMP",
        "CURTIME",
        "DATE",
        "DATE_ADD",
        "DATE_FORMAT",
        "DATE_SUB",
        "DATEDIFF",
        "DAY",
        "DAYNAME",
        "DAYOFMONTH",
        "DAYOFWEEK",
        "DAYOFYEAR",
        "EXTRACT",
        "FROM_DAYS",
        "FROM_UNIXTIME",
        "GET_FORMAT",
        "HOUR",
        "LAST_DAY",
        "LOCALTIME",
        "LOCALTIMESTAMP",
        "MAKEDATE",
        "MAKETIME",
        "MICROSECOND",
        "MINUTE",
        "MONTH",
        "MONTHNAME",
        "NOW",
        "PERIOD_ADD",
        "PERIOD_DIFF",
        "QUARTER",
        "SEC_TO_TIME",
        "SECOND",
        "STR_TO_DATE",
        "SUBDATE",
        "SUBTIME",
        "SYSDATE",
        "TIME",
        "TIME_FORMAT",
        "TIME_TO_SEC",
        "TIMEDIFF",
        "TIMESTAMP",
        "TIMESTAMPADD",
        "TIMESTAMPDIFF",
        "TO_DAYS",
        "TO_SECONDS",
        "UNIX_TIMESTAMP",
        "UTC_DATE",
        "UTC_TIME",
        "UTC_TIMESTAMP",
        "WEEK",
        "WEEKDAY",
        "WEEKOFYEAR",
        "YEAR",
        "YEARWEEK",
        # Aggregate functions
        "AVG",
        "BIT_AND",
        "BIT_OR",
        "BIT_XOR",
        "COUNT",
        "GROUP_CONCAT",
        "JSON_ARRAYAGG",
        "JSON_OBJECTAGG",
        "MAX",
        "MIN",
        "STD",
        "STDDEV",
        "STDDEV_POP",
        "STDDEV_SAMP",
        "SUM",
        "VAR_POP",
        "VAR_SAMP",
        "VARIANCE",
        # Window functions
        "CUME_DIST",
        "DENSE_RANK",
        "FIRST_VALUE",
        "LAG",
        "LAST_VALUE",
        "LEAD",
        "NTH_VALUE",
        "NTILE",
        "PERCENT_RANK",
        "RANK",
        "ROW_NUMBER",
        # JSON functions
        "JSON_ARRAY",
        "JSON_ARRAY_APPEND",
        "JSON_ARRAY_INSERT",
        "JSON_CONTAINS",
        "JSON_CONTAINS_PATH",
        "JSON_DEPTH",
        "JSON_EXTRACT",
        "JSON_INSERT",
        "JSON_KEYS",
        "JSON_LENGTH",
        "JSON_MERGE",
        "JSON_MERGE_PATCH",
        "JSON_MERGE_PRESERVE",
        "JSON_OBJECT",
        "JSON_OVERLAPS",
        "JSON_PRETTY",
        "JSON_QUOTE",
        "JSON_REMOVE",
        "JSON_REPLACE",
        "JSON_SCHEMA_VALID",
        "JSON_SCHEMA_VALIDATION_REPORT",
        "JSON_SEARCH",
        "JSON_SET",
        "JSON_STORAGE_FREE",
        "JSON_STORAGE_SIZE",
        "JSON_TABLE",
        "JSON_TYPE",
        "JSON_UNQUOTE",
        "JSON_VALID",
        "JSON_VALUE",
        "MEMBER",
        "OF",
        # Control flow
        "IF",
        "IFNULL",
        "NULLIF",
        "COALESCE",
        "GREATEST",
        "LEAST",
        "ISNULL",
        "INTERVAL",
        # Cast
        "CAST",
        "CONVERT",
        "BINARY",
        # Encryption
        "AES_DECRYPT",
        "AES_ENCRYPT",
        "MD5",
        "SHA1",
        "SHA2",
        "RANDOM_BYTES",
        "STATEMENT_DIGEST",
        "STATEMENT_DIGEST_TEXT",
        # Information functions
        "BENCHMARK",
        "CHARSET",
        "COERCIBILITY",
        "COLLATION",
        "CONNECTION_ID",
        "CURRENT_ROLE",
        "CURRENT_USER",
        "DATABASE",
        "FOUND_ROWS",
        "ICU_VERSION",
        "LAST_INSERT_ID",
        "ROW_COUNT",
        "SCHEMA",
        "SESSION_USER",
        "SYSTEM_USER",
        "USER",
        "VERSION",
        # Misc functions
        "ANY_VALUE",
        "BIN_TO_UUID",
        "DEFAULT",
        "GROUPING",
        "INET_ATON",
        "INET_NTOA",
        "INET6_ATON",
        "INET6_NTOA",
        "IS_IPV4",
        "IS_IPV4_COMPAT",
        "IS_IPV4_MAPPED",
        "IS_IPV6",
        "IS_UUID",
        "NAME_CONST",
        "SLEEP",
        "UUID",
        "UUID_SHORT",
        "UUID_TO_BIN",
        "VALUES",
        # Spatial functions
        "ST_AREA",
        "ST_ASBINARY",
        "ST_ASGEOJSON",
        "ST_ASTEXT",
        "ST_BUFFER",
        "ST_CENTROID",
        "ST_CONTAINS",
        "ST_CROSSES",
        "ST_DIFFERENCE",
        "ST_DIMENSION",
        "ST_DISJOINT",
        "ST_DISTANCE",
        "ST_DISTANCE_SPHERE",
        "ST_ENDPOINT",
        "ST_ENVELOPE",
        "ST_EQUALS",
        "ST_EXTERIORRING",
        "ST_GEOHASH",
        "ST_GEOMCOLLFROMTEXT",
        "ST_GEOMFROMGEOJSON",
        "ST_GEOMFROMTEXT",
        "ST_GEOMFROMWKB",
        "ST_GEOMETRYN",
        "ST_GEOMETRYTYPE",
        "ST_INTERIORRINGN",
        "ST_INTERSECTION",
        "ST_INTERSECTS",
        "ST_ISCLOSED",
        "ST_ISEMPTY",
        "ST_ISSIMPLE",
        "ST_ISVALID",
        "ST_LATFROMGEOHASH",
        "ST_LATITUDE",
        "ST_LENGTH",
        "ST_LINEFROMTEXT",
        "ST_LONGFROMGEOHASH",
        "ST_LONGITUDE",
        "ST_MAKEENVELOPE",
        "ST_MLINEFROMTEXT",
        "ST_MPOINTFROMTEXT",
        "ST_MPOLYFROMTEXT",
        "ST_NUMGEOMETRIES",
        "ST_NUMINTERIORRING",
        "ST_NUMPOINTS",
        "ST_OVERLAPS",
        "ST_POINTFROMGEOHASH",
        "ST_POINTFROMTEXT",
        "ST_POINTN",
        "ST_POLYFROMTEXT",
        "ST_SIMPLIFY",
        "ST_SRID",
        "ST_STARTPOINT",
        "ST_SWAPXY",
        "ST_SYMDIFFERENCE",
        "ST_TOUCHES",
        "ST_TRANSFORM",
        "ST_UNION",
        "ST_VALIDATE",
        "ST_WITHIN",
        "ST_X",
        "ST_Y",
        # Full-text
        "MATCH",
        "AGAINST",
        # Locking
        "GET_LOCK",
        "IS_FREE_LOCK",
        "IS_USED_LOCK",
        "RELEASE_LOCK",
        "RELEASE_ALL_LOCKS",
        # Performance Schema
        "PS_CURRENT_THREAD_ID",
        "PS_THREAD_ID",
        # Replication
        "GTID_SUBSET",
        "GTID_SUBTRACT",
        "WAIT_FOR_EXECUTED_GTID_SET",
        "WAIT_UNTIL_SQL_THREAD_AFTER_GTIDS",
        "SOURCE_POS_WAIT",
    }
)

# Constants
_CONSTANTS = frozenset(
    {
        "TRUE",
        "FALSE",
        "NULL",
        "UNKNOWN",
    }
)

# --- Token kinds and styles ---


class Kind(StrEnum):
    """What a token is. The value is also the editor's highlight name suffix."""

    KEYWORD = "keyword"
    FLOW = "flow"
    TYPE = "type"
    FUNCTION = "function"
    CONSTANT = "constant"
    STRING = "string"
    NUMBER = "number"
    IDENTIFIER = "identifier"
    SYSVAR = "sysvar"
    USERVAR = "uservar"
    OPERATOR = "operator"
    COMMENT = "comment"
    VERSION_MARK = "version_mark"
    HINT_MARK = "hint_mark"
    HINT_NAME = "hint_name"
    PLAIN = "plain"


STYLES: dict[Kind, Style] = {
    Kind.KEYWORD: _C_KEYWORD,
    Kind.FLOW: _C_FLOW,
    Kind.TYPE: _C_TYPE,
    Kind.FUNCTION: _C_FUNCTION,
    Kind.CONSTANT: _C_CONSTANT,
    Kind.STRING: _C_STRING,
    Kind.NUMBER: _C_NUMBER,
    Kind.IDENTIFIER: _C_IDENTIFIER,
    Kind.SYSVAR: _C_SYSVAR,
    Kind.USERVAR: _C_USERVAR,
    Kind.OPERATOR: _C_OPERATOR,
    Kind.COMMENT: _C_COMMENT,
    Kind.VERSION_MARK: _C_VERSION_MARK,
    Kind.HINT_MARK: _C_HINT_MARK,
    Kind.HINT_NAME: _C_HINT_NAME,
}
"""The one style table. ``Kind.PLAIN`` has no style."""

HIGHLIGHT_PREFIX = "mydba."
"""Prefix of the highlight names the SQL Workspace editor uses (``mydba.keyword``)."""


def highlight_name(kind: Kind) -> str:
    """The editor theme name for a token kind."""
    return f"{HIGHLIGHT_PREFIX}{kind.value}"


@dataclass(frozen=True, slots=True)
class Token:
    """A run of text of one kind: ``sql[start:end]``."""

    start: int
    end: int
    kind: Kind


class SpanKind(StrEnum):
    """What a comment-like span is."""

    COMMENT = "comment"  # /* ... */ that is only a note
    LINE = "line"  # -- ... or # ... to the end of the line
    VERSION = "version"  # /*!80000 ... */, /*! ... */, /*M!100100 ... */
    HINT = "hint"  # /*+ ... */


@dataclass(frozen=True, slots=True)
class CommentSpan:
    """A comment, executable comment or hint found in SQL text.

    Attributes:
        kind: What it is.
        start: Offset of its first character.
        end: Offset after its last character (the end of the text when a block
            is not closed yet).
        marker_end: Offset after the opening marker: ``/*!80000`` or ``/*+``
            (equal to ``start + 2`` for a plain block, and ``start`` for a line).
        closed: False for a block that has no ``*/`` yet.
        version: The digits after ``!`` (``"80000"``), or "".
    """

    kind: SpanKind
    start: int
    end: int
    marker_end: int
    closed: bool = True
    version: str = ""

    @property
    def content_end(self) -> int:
        """Offset where the content stops (before the closing ``*/``)."""
        return self.end - 2 if self.closed and self.kind != SpanKind.LINE else self.end


# --- Tokenizer regex pattern ---

_TOKEN_PATTERN = re.compile(
    r"""
    (?P<block_comment>/\*(?:[\s\S]*?\*/|[\s\S]*\Z)) |  # Block comment (or unterminated)
    (?P<line_comment>--(?=\s|\Z)[^\n]*)          |  # Line comment: -- needs whitespace after
    (?P<hash_comment>\#[^\n]*)                   |  # Hash comment
    (?P<dq_string>"(?:[^"\\]|\\.)*")             |  # Double-quoted string
    (?P<sq_string>'(?:[^'\\]|\\.)*')             |  # Single-quoted string
    (?P<backtick>`[^`]*`)                        |  # Backtick-quoted identifier
    (?P<sysvar>@@\w+)                            |  # System variable
    (?P<uservar>@\w+)                            |  # User variable
    (?P<number>\b\d+\.?\d*(?:[eE][+-]?\d+)?\b)  |  # Number
    (?P<hex_number>\b0x[0-9a-fA-F]+\b)          |  # Hex number
    (?P<word>\b[a-zA-Z_]\w*\b)                   |  # Word (keyword/identifier)
    (?P<operator>[+\-*/%=<>!&|^~:]+)            |  # Operators
    (?P<paren>[()[\]{}])                         |  # Brackets
    (?P<punct>[;,.:])                            |  # Punctuation
    (?P<whitespace>\s+)                          |  # Whitespace
    (?P<other>.)                                    # Anything else
    """,
    re.VERBOSE | re.IGNORECASE,
)

_VERSION_MARKER = re.compile(r"/\*M?!(\d*)", re.IGNORECASE)
_HINT_WORD = re.compile(r"[A-Za-z_]\w*")


def _classify_block(sql: str, start: int, end: int) -> CommentSpan:
    """Classify the block comment ``sql[start:end]`` (``/*`` ... ``*/`` or unterminated)."""
    closed = end - start >= 4 and sql.endswith("*/", start, end)
    version = _VERSION_MARKER.match(sql, start, end)
    if version:
        return CommentSpan(SpanKind.VERSION, start, end, version.end(), closed, version.group(1))
    if sql.startswith("/*+", start):
        return CommentSpan(SpanKind.HINT, start, end, start + 3, closed)
    return CommentSpan(SpanKind.COMMENT, start, end, start + 2, closed)


def scan_comments(sql: str) -> list[CommentSpan]:
    """Find every top-level comment, executable comment and hint in ``sql``.

    Strings and backtick names are skipped (a ``/*`` inside one is not a
    comment). Comments inside a version comment are part of that span and are not
    listed separately.
    """
    spans: list[CommentSpan] = []
    for match in _TOKEN_PATTERN.finditer(sql):
        kind = match.lastgroup
        if kind == "block_comment":
            spans.append(_classify_block(sql, match.start(), match.end()))
        elif kind in ("line_comment", "hash_comment"):
            spans.append(CommentSpan(SpanKind.LINE, match.start(), match.end(), match.start()))
    return spans


def _word_kind(token: str) -> Kind:
    """The kind of a bare word: constant, flow keyword, type, function, keyword or plain."""
    upper = token.upper()
    if upper in _CONSTANTS:
        return Kind.CONSTANT
    if upper in _FLOW_KEYWORDS:
        return Kind.FLOW
    if upper in _TYPES:
        return Kind.TYPE
    if upper in _FUNCTIONS:
        return Kind.FUNCTION
    if upper in _KEYWORDS:
        return Kind.KEYWORD
    return Kind.PLAIN


_SIMPLE_KINDS: dict[str, Kind] = {
    "line_comment": Kind.COMMENT,
    "hash_comment": Kind.COMMENT,
    "dq_string": Kind.STRING,
    "sq_string": Kind.STRING,
    "backtick": Kind.IDENTIFIER,
    "sysvar": Kind.SYSVAR,
    "uservar": Kind.USERVAR,
    "number": Kind.NUMBER,
    "hex_number": Kind.NUMBER,
    "operator": Kind.OPERATOR,
    "paren": Kind.OPERATOR,
    "punct": Kind.OPERATOR,
}


def _emit(out: list[Token], start: int, end: int, kind: Kind) -> None:
    """Append a token, joining it to the previous one when the kind is the same."""
    if end <= start:
        return
    if (
        out
        and out[-1].kind == kind
        and out[-1].end == start
        and kind in (Kind.PLAIN, Kind.HINT_MARK)
    ):
        out[-1] = Token(out[-1].start, end, kind)
        return
    out.append(Token(start, end, kind))


def _tokenize_hint(sql: str, span: CommentSpan, out: list[Token]) -> None:
    """Tokens of ``/*+ ... */``: hint names stand out from arguments and markers."""
    _emit(out, span.start, span.marker_end, Kind.HINT_MARK)
    depth = 0
    pos = span.marker_end
    content_end = span.content_end
    while pos < content_end:
        ch = sql[pos]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif depth == 0:
            word = _HINT_WORD.match(sql, pos, content_end)
            if word:
                _emit(out, pos, word.end(), Kind.HINT_NAME)
                pos = word.end()
                continue
        _emit(out, pos, pos + 1, Kind.HINT_MARK)
        pos += 1
    if span.closed:
        _emit(out, content_end, span.end, Kind.HINT_MARK)


def _tokenize_range(sql: str, start: int, end: int, out: list[Token]) -> None:
    """Tokenize ``sql[start:end]`` into ``out``."""
    for match in _TOKEN_PATTERN.finditer(sql, start, end):
        group = match.lastgroup
        token = match.group()
        if group == "block_comment":
            span = _classify_block(sql, match.start(), match.end())
            if span.kind == SpanKind.VERSION:
                _emit(out, span.start, span.marker_end, Kind.VERSION_MARK)
                _tokenize_range(sql, span.marker_end, span.content_end, out)
                if span.closed:
                    _emit(out, span.content_end, span.end, Kind.VERSION_MARK)
            elif span.kind == SpanKind.HINT:
                _tokenize_hint(sql, span, out)
            else:
                _emit(out, span.start, span.end, Kind.COMMENT)
        elif group == "word":
            _emit(out, match.start(), match.end(), _word_kind(token))
        elif group in _SIMPLE_KINDS:
            _emit(out, match.start(), match.end(), _SIMPLE_KINDS[group])
        else:  # whitespace, other
            _emit(out, match.start(), match.end(), Kind.PLAIN)


def tokenize(sql: str) -> list[Token]:
    """Split SQL text into tokens of one kind each.

    The tokens cover the whole text in order with no gaps, so joining
    ``sql[t.start:t.end]`` gives ``sql`` back. Never raises: text that is not
    valid SQL is still tokenized.
    """
    tokens: list[Token] = []
    _tokenize_range(sql, 0, len(sql), tokens)
    return tokens


_SKIPPED_GROUPS = frozenset({"whitespace", "block_comment", "line_comment", "hash_comment"})


def significant_words(sql: str) -> list[tuple[int, int]]:
    """Offsets ``(start, end)`` of every token that is not whitespace or a comment.

    Used to line up two spellings of the same SQL (before and after formatting).
    """
    return [
        (m.start(), m.end())
        for m in _TOKEN_PATTERN.finditer(sql)
        if m.lastgroup not in _SKIPPED_GROUPS
    ]
