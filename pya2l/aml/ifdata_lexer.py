import re
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any


class IntEnum314(IntEnum):
    @classmethod
    def _prepare_classdict(cls, classdict):
        to_delete = [k for k in classdict if k.startswith("__pydevd_")]
        for k in to_delete:
            del classdict[k]
        return super()._prepare_classdict(classdict)


class IfDataTokenType(IntEnum314):
    NONE = 0
    IDENT = 1
    FLOAT = 2
    INT = 3
    COMMENT = 4
    STRING = 6
    BEGIN = 7
    END = 8
    WS = 9


@dataclass
class IfDataToken:
    type: IfDataTokenType
    value: Any
    position: int = field(default=-1, compare=False)


@dataclass(frozen=True)
class LexerDiagnostic:
    message: str
    position: int


PAT_WS = re.compile(r"\s+")
PAT_BEGIN = re.compile("/begin")
PAT_END = re.compile("/end")

PAT_COMMENT = re.compile(r"/\*[\s\S]*?\*/|//[^\r\n]*")
PAT_STRING = re.compile(r'"(?:\\[\s\S]|[^"\\])*"')

PAT_FLOAT = re.compile(r"[+\-]?(?:(?:\d+[.]\d*|[.]\d+)(?:[eE][+\-]?\d+)?|\d+[eE][+\-]?\d+)")

PAT_INT = re.compile(r"[+\-]?(?:0[xX][0-9a-fA-F]+|[0-9]+)")
PAT_IDENT = re.compile(r"([a-zA-Z_][a-zA-Z_0-9.]*)\b")


def identity(value: Any) -> Any:
    return value


def stripper(text: str) -> str:
    return text[1:-1]


def convert_to_float(value: str) -> float:
    return float(value)


def convert_to_int(value: str) -> int:
    base = 16 if value.lstrip("+-").lower().startswith("0x") else 10
    return int(value, base)


EXPRESSIONS = [
    (IfDataTokenType.WS, PAT_WS, identity),
    (IfDataTokenType.COMMENT, PAT_COMMENT, identity),
    (IfDataTokenType.STRING, PAT_STRING, stripper),
    (IfDataTokenType.FLOAT, PAT_FLOAT, convert_to_float),
    (IfDataTokenType.INT, PAT_INT, convert_to_int),
    (IfDataTokenType.BEGIN, PAT_BEGIN, identity),
    (IfDataTokenType.END, PAT_END, identity),
    (IfDataTokenType.IDENT, PAT_IDENT, identity),
]


class IfDataLexer:
    def __init__(self, section: str, skip_list: list[IfDataTokenType] = [IfDataTokenType.WS, IfDataTokenType.COMMENT]):
        self.section = section
        self.section_length = len(section)
        self.skip_list = skip_list
        self.pos = 0
        self.diagnostics: list[LexerDiagnostic] = []
        self._recover = False

    def run(self, *, recover: bool = False) -> list[IfDataToken]:
        result = []
        self.diagnostics = []
        self._recover = recover
        while self.pos < self.section_length:
            try:
                token = self.get_token()
            except ValueError as exc:
                if not recover:
                    raise
                self.diagnostics.append(LexerDiagnostic(str(exc), self.pos))
                break
            if token is not None:
                result.append(token)
        return result

    def get_token(self) -> IfDataToken | None:
        if self.section.startswith("/*", self.pos) and not PAT_COMMENT.match(self.section, self.pos):
            raise ValueError(f"Unterminated IF_DATA comment at position {self.pos}")
        if self.section[self.pos] == '"' and not PAT_STRING.match(self.section, self.pos):
            raise ValueError(f"Unterminated IF_DATA string at position {self.pos}")
        for code, expr, converter in EXPRESSIONS:
            match = expr.match(self.section, self.pos)
            if match:
                position = self.pos
                self.pos += match.end() - match.start()
                text = match.group()
                if code in self.skip_list:
                    return None
                return IfDataToken(code, converter(text), position)
        position = self.pos
        value = self.section[position]
        self.diagnostics.append(LexerDiagnostic(f"Invalid character {value!r}", position))
        self.pos += 1
        return IfDataToken(IfDataTokenType.NONE, value, position) if self._recover else None


def ifdata_lexer(
    section: str, skip_list: list[IfDataTokenType] = [IfDataTokenType.WS, IfDataTokenType.COMMENT]
) -> list[IfDataToken]:
    length = len(section)
    pos = 0
    result = []

    while pos < length:
        found = False
        for code, expr in EXPRESSIONS:
            match = expr.match(section, pos)
            if match:
                pos += match.end() - match.start()
                if pos > 60:
                    print()
                text = match.group()
                if code in skip_list:
                    continue
                print(code.name, text)
                found = True
                result.append(IfDataToken(code, text))
                continue
        if not found:
            print(f"Invalid char {section[pos]!r}")
            pos += 1
    return result
