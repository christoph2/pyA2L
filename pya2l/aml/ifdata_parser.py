"""
IF_DATA Parser Module

This module provides functionality for parsing IF_DATA sections in A2L files.
It uses a token-based approach with a syntax tree to interpret the structure
of IF_DATA sections according to AML definitions.

The main class is IfDataParser which handles the parsing of IF_DATA sections.
"""

import bisect
from collections import defaultdict
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, cast

from pya2l import model
from pya2l.a2lparser_ext import AmlType, unmarshal
from pya2l.aml.ifdata_lexer import IfDataLexer, IfDataToken
from pya2l.logger import Logger


class IntEnum314(IntEnum):
    @classmethod
    def _prepare_classdict(cls, classdict):
        to_delete = [k for k in classdict if k.startswith("__pydevd_")]
        for k in to_delete:
            del classdict[k]
        return super()._prepare_classdict(classdict)


class IfDataTokenType(IntEnum314):
    """Token types used by the IF_DATA parser."""

    NONE = 0
    IDENT = 1
    FLOAT = 2
    INT = 3
    COMMENT = 4
    STRING = 6
    BEGIN = 7
    END = 8
    WS = 9


class AMLPredefinedTypeEnum(IntEnum314):
    """Predefined types in AML."""

    CHAR = 0
    INT = 1
    LONG = 2
    UCHAR = 3
    UINT = 4
    ULONG = 5
    INT64 = 6
    UINT64 = 7
    DOUBLE = 8
    FLOAT = 9
    FLOAT16 = 10


class ReferrerType(IntEnum314):
    """Types of referrers in AML."""

    Enumeration = 0
    StructType = 1
    TaggedStructType = 2
    TaggedUnionType = 3


@dataclass
class Root:
    """Root node of the AML tree."""

    members: list[Any] = field(default_factory=list)


@dataclass
class Referrer:
    """Reference to another node in the AML tree."""

    category: ReferrerType
    identifier: str


@dataclass
class Struct:
    """Represents a struct in AML."""

    name: str | None = field(default=None)
    members: list[Any] = field(default_factory=list)


@dataclass
class Member:
    """Represents a member of a struct in AML."""

    node: Any
    is_block: bool


@dataclass
class TaggedStruct:
    """Represents a tagged struct in AML."""

    name: str | None = field(default=None)
    members: dict[str, Any] = field(default_factory=dict)


@dataclass
class TaggedStructMember:
    """Represents a member of a tagged struct in AML."""

    definition: Any
    multiple: bool


@dataclass
class TaggedStructDefinition:
    """Represents the definition of a tagged struct in AML."""

    member: Any
    multiple: bool


@dataclass
class TaggedUnion:
    """Represents a tagged union in AML."""

    name: str | None = field(default=None)
    members: dict[str, Any] = field(default_factory=dict)


@dataclass
class Enumeration:
    """Represents an enumeration in AML."""

    name: str | None = field(default=None)
    values: dict[str, Any] = field(default_factory=dict)


@dataclass
class PDT:
    """Represents a predefined type in AML."""

    type: AMLPredefinedTypeEnum
    arr_spec: list[int]


@dataclass
class Block:
    """Represents a block in AML."""

    tag: str | None
    type: Any


@dataclass
class NullObject:
    """Represents a null object in AML."""


class EOFReached(Exception):
    """Signals end of token stream."""


class ParsingError(Exception):
    """Signals an error during parsing."""


@dataclass(frozen=True)
class ParseDiagnostic:
    """A recoverable problem; positions refer to the raw IF_DATA section."""

    message: str
    position: int
    line: int
    column: int
    context: str


@dataclass(frozen=True)
class SectionDiagnostics:
    section_index: int
    diagnostics: tuple[ParseDiagnostic, ...]


def create_ref_dict(tree) -> defaultdict:
    """
    Create a dictionary of references from the AML tree.

    Args:
        tree: The AML tree root

    Returns:
        A dictionary mapping referrer types to dictionaries of named elements
    """
    result: defaultdict = defaultdict(dict)
    members = tree.members
    non_blocks = [m for m in members if not isinstance(m, (Block, NullObject))]

    for member in non_blocks:
        if isinstance(member, Struct):
            tp = ReferrerType.StructType
        elif isinstance(member, TaggedStruct):
            tp = ReferrerType.TaggedStructType
        elif isinstance(member, TaggedUnion):
            tp = ReferrerType.TaggedUnionType
        elif isinstance(member, Enumeration):
            tp = ReferrerType.Enumeration
        else:
            raise TypeError(f"Unsupported member type: {type(member).__name__}")

        result[tp][member.name] = member

    return result


def toplevel_ifdata(tree) -> Any:
    """
    Find the IF_DATA block in the AML tree.

    Args:
        tree: The AML tree root

    Returns:
        The IF_DATA block type

    Raises:
        ValueError: If the tree structure is not as expected
        TypeError: If no blocks are found
    """
    members = [m for m in tree.members if not isinstance(m, NullObject)]
    blocks = [m for m in members if isinstance(m, Block)]

    if blocks:
        for member in blocks:
            if isinstance(member, Block) and member.tag == "IF_DATA":
                return member.type
        raise ValueError("No IF_DATA block found in the AML tree")
    elif len(members) == 1:
        return members[0]
    else:
        raise ValueError("Invalid AML tree structure")


class IfDataParser:
    """
    Parser for IF_DATA sections in A2L files.

    This class parses IF_DATA sections according to AML definitions.
    It uses a token-based approach with a syntax tree to interpret
    the structure of IF_DATA sections.
    """

    def __init__(self, session, loglevel: str = "INFO") -> None:
        """
        Initialize the IF_DATA parser.

        Args:
            session: The database session containing AML definitions
            loglevel: The logging level
        """
        self.logger = Logger("IF_DATA", loglevel)
        self._session = session
        self._root = None
        self._initialized = False
        self.syntax_stack: list[Any] = []
        self.ref_dict: dict[Any, Any] | None = None
        self.tokens: list[IfDataToken] = []
        self.token_idx = 0
        self.level = 0
        self.num_tokens = 0

    @property
    def root(self) -> Any:
        if not getattr(self, "_initialized", True):
            self._load_aml()
        return getattr(self, "_root", None)

    @root.setter
    def root(self, value: Any) -> None:
        self._root = value

    def _load_aml(self) -> None:
        """Load AML definitions from the session on first use."""
        self._initialized = True
        aml_section = self._session.query(model.AMLSection).first()
        if not (aml_section and aml_section.parsed):
            return
        try:
            aml_root = unmarshal(aml_section.parsed)
        except Exception as e:  # noqa: BLE001 - any unpickling/unmarshal failure disables IF_DATA parsing
            self.logger.error(f"Failed to unmarshal AML section: {e}")
            return
        root = self.traverse(aml_root)
        if root and root.members:
            try:
                self.syntax_stack = [toplevel_ifdata(root)]
                self.ref_dict = create_ref_dict(root)
            except (ValueError, TypeError) as e:
                self.logger.error(f"Failed to initialize parser: {e!s}")
                root = None
        self._root = root

    def parse(self, data, *, strict: bool = False) -> Any:
        """Parse one section, recovering by default; strict mode raises ParsingError."""
        result, _ = self.parse_with_diagnostics(data, strict=strict)
        return result

    def parse_with_diagnostics(self, data: str, *, strict: bool = False) -> tuple[Any, tuple[ParseDiagnostic, ...]]:
        """
        Return the parsed section and its diagnostics, isolated from other calls.
        """
        self._data = data
        self._strict = strict
        self._diagnostics: list[ParseDiagnostic] = []
        self._block_names = ["IF_DATA"]
        self._newlines: list[int] | None = None
        self.tokens = []
        self.token_idx = 0
        self.num_tokens = 0
        self.level = 0
        if self.root is None or not self.aml_available:
            # Logging to noisy if there is no AML section, so just return empty result and diagnostics.
            # self._diagnose("Parser not initialized properly (probably empty AML section)", 0)
            return {}, tuple(self._diagnostics)

        initial_stack = self.syntax_stack[:1]
        self.syntax_stack = initial_stack.copy()
        result: Any = {}
        try:
            lexer = IfDataLexer(data)
            try:
                self.tokens = lexer.run(recover=not strict)
            except ValueError as exc:
                raise ParsingError(str(exc)) from exc
            self.num_tokens = len(self.tokens)
            for diagnostic in lexer.diagnostics:
                self._diagnose(diagnostic.message, diagnostic.position)

            self.match(IfDataTokenType.BEGIN)
            self.match(IfDataTokenType.IDENT, "IF_DATA")
            if self.current_token.type == IfDataTokenType.END:
                result = {}
            else:
                result = self.enter(self.syntax_tos)
                self.leave()
            self._close_block("IF_DATA")
            if self.token_idx != self.num_tokens:
                token = self.current_token
                raise ParsingError(f"Unexpected token after IF_DATA: {token.value!r}")
        except EOFReached as e:
            if strict:
                self.logger.error("Unexpected end of input")
                raise ParsingError("Unexpected end of input") from e
            self._diagnose("Unexpected end of input")
        except ParsingError as e:
            if strict:
                self.logger.error(f"Error parsing IF_DATA: {e}")
                raise
            self._diagnose(str(e))
        except Exception as e:
            if strict:
                raise ParsingError(f"Error parsing IF_DATA: {e}") from e
            raise
        finally:
            self.syntax_stack = initial_stack
            self.level = 0
        return result, tuple(self._diagnostics)

    @property
    def aml_available(self) -> bool:
        return bool(self.root != Root())

    def _line_col(self, position: int) -> tuple[int, int]:
        newlines = self._newlines
        if newlines is None:
            newlines = [idx for idx, ch in enumerate(self._data) if ch == "\n"]
            self._newlines = newlines
        idx = bisect.bisect_left(newlines, position)
        last_newline = newlines[idx - 1] if idx > 0 else -1
        return idx + 1, position - last_newline

    def _diagnose(self, message: str, position: int | None = None) -> None:
        if position is None:
            position = self.tokens[self.token_idx].position if self.token_idx < self.num_tokens else len(self._data)
        line, column = self._line_col(position)
        diagnostic = ParseDiagnostic(message, position, line, column, "/".join(self._block_names))
        self._diagnostics.append(diagnostic)
        self.logger.warning(f"IF_DATA {diagnostic.context} at {line}:{column}: {message}")

    def _close_block(self, name: str) -> None:
        if self._strict:
            self.match(IfDataTokenType.END)
            self.match(IfDataTokenType.IDENT, name)
            return
        if self.token_idx >= self.num_tokens:
            self._diagnose(f"Unexpected end of input; expected /end {name}")
            return
        if self.current_token.type != IfDataTokenType.END:
            self._diagnose(f"Expected /end {name}, got {self.current_token.value!r}")
            return
        if self.token_idx + 1 >= self.num_tokens:
            self._diagnose(f"Unexpected end of input; expected {name!r}")
            self.consume()
            return
        end_tag = self.lookahead(1)
        if end_tag.type == IfDataTokenType.IDENT and end_tag.value == name:
            self.token_idx += 2
            return
        self._diagnose(f"Expected {name!r} after /end, got {end_tag.value!r}")
        if end_tag.value not in self._block_names[:-1]:
            self.token_idx += 2

    def block(self) -> dict:
        """
        Parse a block in the IF_DATA section.

        Returns:
            A dictionary representing the parsed block

        Raises:
            TypeError: If the token type is not as expected
        """
        self.match(IfDataTokenType.BEGIN)
        tk = self.current_token
        tk_type = tk.type
        tk_value = tk.value

        if tk_type == IfDataTokenType.IDENT:
            self.consume()
            self._block_names.append(tk_value)
            try:
                result: dict = self.enter(self.syntax_tos.type)
                self.leave()
                self._close_block(tk_value)
                return result
            finally:
                self._block_names.pop()
        else:
            raise ParsingError(f"Expected IDENT got {tk_type}[{tk_value!r}].")

    def _sync_tagged(self, start: int, names: set[str]) -> None:
        """Skip a failed member, preserving known sibling and enclosing boundaries."""
        if start < self.num_tokens and self.tokens[start].type == IfDataTokenType.BEGIN:
            self.token_idx = start
            nesting: list[str] = []
            while self.token_idx < self.num_tokens:
                token = self.current_token
                if token.type == IfDataTokenType.BEGIN and self.token_idx + 1 < self.num_tokens:
                    name = self.lookahead(1)
                    if name.type != IfDataTokenType.IDENT:
                        self.consume()
                        continue
                    nesting.append(name.value)
                    self.token_idx += 2
                elif token.type == IfDataTokenType.END:
                    if self.token_idx + 1 >= self.num_tokens:
                        return
                    name = self.lookahead(1).value
                    if not nesting or name in self._block_names:
                        return
                    if name != nesting[-1]:
                        return
                    nesting.pop()
                    self.token_idx += 2
                    if not nesting:
                        return
                else:
                    self.consume()
            return

        if self.token_idx <= start:
            self.token_idx = start + 1
        while self.token_idx < self.num_tokens:
            token = self.current_token
            if token.type == IfDataTokenType.END:
                return
            if token.type == IfDataTokenType.BEGIN:
                return
            if token.type == IfDataTokenType.IDENT and token.value in names:
                return
            self.consume()

    def tagged_struct(self) -> dict:
        """
        Parse a tagged struct in the IF_DATA section.

        Returns:
            A dictionary representing the parsed tagged struct
        """
        result: dict[Any, list[Any]] = defaultdict(list)

        while True:
            # Check for end of struct
            if self.token_idx >= self.num_tokens or self.current_token.type == IfDataTokenType.END:
                break

            # Get the token to check
            if self.current_token.type == IfDataTokenType.BEGIN and self.token_idx + 1 < self.num_tokens:
                tk = self.lookahead(1)
            else:
                tk = self.current_token

            tk_type = tk.type
            tk_value = tk.value

            if (
                not self._strict
                and self.current_token.type == IfDataTokenType.NONE
                and not any(isinstance(node, Struct) for node in self.syntax_stack[:-1])
            ):
                self.consume()
                continue

            # Check if the token is a valid member
            if tk_value not in self.syntax_tos.members:
                ancestors = self.syntax_stack[:-1]
                parent_tags = {name for node in ancestors if isinstance(node, (TaggedStruct, TaggedUnion)) for name in node.members}
                if (
                    self._strict
                    or any(isinstance(node, Struct) for node in ancestors)
                    or tk_value in parent_tags
                    or tk_type not in (IfDataTokenType.IDENT,)
                ):
                    break
                self._diagnose(f"Unknown tagged member {tk_value!r}")
                start = self.token_idx
                self._sync_tagged(start, set(self.syntax_tos.members) | parent_tags)
                continue

            if tk_type == IfDataTokenType.IDENT:
                elem = self.syntax_tos.members.get(tk_value)

                # Handle flag values with no further definition
                definition_member = getattr(elem.definition, "member", None)
                if (
                    isinstance(elem, TaggedStructMember)
                    and not isinstance(elem.definition, Block)
                    and (definition_member is None or isinstance(definition_member, NullObject))
                ):
                    result[tk_value].append(True)
                    self.consume()
                else:
                    multiple = elem.multiple

                    # Handle multiple values
                    while True:
                        start = self.token_idx
                        try:
                            tmp_value = self.enter(elem.definition)
                            self.leave()
                        except (ParsingError, EOFReached) as exc:
                            if self._strict:
                                raise
                            self._diagnose(str(exc) or "Unexpected end of input")
                            parent_names = {
                                name
                                for node in self.syntax_stack
                                if isinstance(node, (TaggedStruct, TaggedUnion))
                                for name in node.members
                            }
                            self._sync_tagged(start, parent_names)
                            break
                        if tmp_value is not None:
                            result[tk_value].append(tmp_value)

                        if not multiple:
                            break

                        if self.token_idx >= self.num_tokens:
                            break
                        if self.current_token.value != tk_value:
                            break

                        if self.current_token.type == IfDataTokenType.END:
                            break
            else:
                token_type_name = IfDataTokenType(tk.type).name
                raise ParsingError(f"Invalid token {token_type_name} for tagged struct. Expected IDENT.")

        # Process the results
        return_value: dict[Any, Any] = {}
        for k, v in result.items():
            if isinstance(self.syntax_tos.members, dict):
                member = self.syntax_tos.members.get(k)
                if member is None:
                    return_value[k] = v
                else:
                    if not member.multiple:
                        return_value[k] = v[0]
                    else:
                        return_value[k] = v
            else:
                return_value[k] = v

        return return_value

    def tagged_union(self) -> dict:
        """
        Parse a tagged union in the IF_DATA section.

        Returns:
            A dictionary representing the parsed tagged union
        """
        # Check if this is a block
        if self.current_token.type == IfDataTokenType.BEGIN:
            tk = self.lookahead(1)
            self.consume()
            block = True
        else:
            tk = self.current_token
            block = False

        # Validate token type
        if tk.type != IfDataTokenType.IDENT:
            token_type_name = IfDataTokenType(tk.type).name
            self.logger.error(f"Invalid token {token_type_name} for tagged union. Expected IDENT.")
            if block:
                self.rewind()
            return {}

        tk_value = tk.value
        self.consume()

        # Get the member
        mem_dict = self.syntax_tos.members
        if tk_value in mem_dict:
            member = mem_dict[tk_value]

            # Handle block members
            if isinstance(member, Block):
                self._block_names.append(tk_value)
                try:
                    result = self.enter(member.type)
                    self.leave()
                    self._close_block(tk_value)
                    return {tk_value: result}
                finally:
                    self._block_names.pop()
            else:
                # Handle other members
                if isinstance(member, NullObject):
                    result = True  # Just a flag value with no further definition
                else:
                    result = self.enter(member.node)
                    self.leave()
                return {tk_value: result}
        else:
            self.logger.error(f"TAGGED_UNION has no member {tk_value!r}.")
            amount = 2 if block else 1
            self.rewind(amount)
            return {}

    def struct(self) -> list:
        """
        Parse a struct in the IF_DATA section.

        Returns:
            A list representing the parsed struct
        """
        result = []

        members = self.syntax_tos.members
        for index, member in enumerate(members):
            try:
                tmp_res = self.enter(member.node)
                self.leave()
                result.append(tmp_res)
            except (ParsingError, EOFReached) as exc:
                if self._strict:
                    raise
                self._diagnose(str(exc) or "Unexpected end of input")
                result.append(None)
                enclosing_tags = {
                    name for node in self.syntax_stack if isinstance(node, (TaggedStruct, TaggedUnion)) for name in node.members
                }
                if self.token_idx >= self.num_tokens:
                    result.extend([None] * (len(members) - index - 1))
                    break
                token = self.current_token
                node = member.node
                if isinstance(node, Referrer):
                    if self.ref_dict is None:
                        raise RuntimeError("AML references are not initialized")
                    node = self.ref_dict[node.category][node.identifier]
                if (
                    token.type in (IfDataTokenType.BEGIN, IfDataTokenType.END)
                    or (token.type == IfDataTokenType.IDENT and token.value in enclosing_tags)
                    or not isinstance(node, PDT)
                ):
                    result.extend([None] * (len(members) - index - 1))
                    break
                if token.type == IfDataTokenType.IDENT and index + 1 < len(members):
                    next_node = members[index + 1].node
                    if isinstance(next_node, Referrer):
                        if self.ref_dict is None:
                            raise RuntimeError("AML references are not initialized")
                        next_node = self.ref_dict[next_node.category][next_node.identifier]
                    if not isinstance(next_node, PDT):
                        result.extend([None] * (len(members) - index - 1))
                        break
                self.consume()

        return result

    def validate_pdt(self, token: IfDataToken) -> bool:
        """
        Validate a predefined type token.

        Args:
            token: The token to validate

        Returns:
            True if the token is valid, False otherwise
        """
        pdt_type = self.syntax_tos.type

        if pdt_type in (
            AMLPredefinedTypeEnum.INT,
            AMLPredefinedTypeEnum.LONG,
            AMLPredefinedTypeEnum.UCHAR,
            AMLPredefinedTypeEnum.UINT,
            AMLPredefinedTypeEnum.ULONG,
            AMLPredefinedTypeEnum.INT64,
            AMLPredefinedTypeEnum.UINT64,
        ):
            return token.type == IfDataTokenType.INT
        elif pdt_type in (AMLPredefinedTypeEnum.FLOAT16, AMLPredefinedTypeEnum.FLOAT, AMLPredefinedTypeEnum.DOUBLE):
            return token.type in (IfDataTokenType.FLOAT, IfDataTokenType.INT)
        elif pdt_type == AMLPredefinedTypeEnum.CHAR:
            if self.syntax_tos.arr_spec:
                return token.type == IfDataTokenType.STRING
            return token.type == IfDataTokenType.INT or (token.type == IfDataTokenType.STRING and len(token.value) == 1)
        return False

    def pdt(self) -> Any:
        """
        Parse a predefined type in the IF_DATA section.

        Returns:
            The value of the predefined type
        """
        tk = self.current_token

        if not self.validate_pdt(tk):
            token_type_name = IfDataTokenType(tk.type).name
            pdt_type_name = self.syntax_tos.type.name
            raise ParsingError(f"Expected {pdt_type_name} value, got {token_type_name} {tk.value!r}")

        self.consume()

        # Handle array specifications
        arr_spec = self.syntax_tos.arr_spec
        if arr_spec:
            # Array handling would go here
            pass

        return tk.value

    def enumeration(self) -> str:
        """
        Parse an enumeration in the IF_DATA section.

        Returns:
            The value of the enumeration
        """
        tk = self.current_token
        self.consume()

        # Validate the enumeration value
        if tk.value not in self.syntax_tos.values:
            self.logger.warning(f"Enumeration value {tk.value!r} not found in {self.syntax_tos.name}")

        return cast(str, tk.value)

    def member(self) -> Any:
        """
        Parse a member in the IF_DATA section.

        Returns:
            The parsed member
        """
        result = self.enter(self.syntax_tos.node)
        self.leave()
        return result

    def tagged_struct_definition(self) -> list | Any:
        """
        Parse a tagged struct definition in the IF_DATA section.

        Returns:
            The parsed tagged struct definition
        """
        result = None
        multiple = self.syntax_tos.multiple
        self.consume()

        if multiple:
            result = []
            while True:
                value = self.enter(self.syntax_tos.member)
                self.leave()
                result.append(value)
                if self.current_token.type in (IfDataTokenType.IDENT, IfDataTokenType.BEGIN, IfDataTokenType.END):
                    break
        else:
            result = self.enter(self.syntax_tos.member)
            self.leave()

        return result

    def enter(self, klass) -> Any:
        """
        Enter a node in the syntax tree.

        Args:
            klass: The node to enter

        Returns:
            The parsed result

        Raises:
            TypeError: If the node type is not supported
        """
        # Resolve references
        if isinstance(klass, Referrer):
            if self.ref_dict is None:
                raise TypeError("Reference dictionary is not initialized")
            klass = self.ref_dict[klass.category][klass.identifier]

        self.syntax_stack.append(klass)
        self.level += 1

        try:
            result: Any
            # Dispatch based on node type
            if isinstance(klass, Block):
                result = self.block()
            elif isinstance(klass, TaggedStruct):
                result = self.tagged_struct()
            elif isinstance(klass, TaggedUnion):
                result = self.tagged_union()
            elif isinstance(klass, Struct):
                result = self.struct()
            elif isinstance(klass, Enumeration):
                result = self.enumeration()
            elif isinstance(klass, Member):
                result = self.member()
            elif isinstance(klass, TaggedStructDefinition):
                result = self.tagged_struct_definition()
            elif isinstance(klass, PDT):
                result = self.pdt()
            elif isinstance(klass, NullObject):
                result = {}
            else:
                self.logger.error(f"Unsupported class {type(klass).__name__}")
                raise TypeError(f"Unsupported class {type(klass).__name__}")

            return result
        except Exception:
            self.leave()
            raise

    def leave(self) -> None:
        """Leave the current node in the syntax tree."""
        self.syntax_stack.pop()
        self.level -= 1

    @property
    def syntax_tos(self) -> Any:
        """
        Get the top of the syntax stack.

        Returns:
            The top element of the syntax stack
        """
        return self.syntax_stack[-1]

    @property
    def current_token(self) -> IfDataToken:
        """
        Get the token at the current stream position.

        Returns:
            The current token
        """
        return self.lookahead(0)

    def lookahead(self, n: int = 1) -> IfDataToken:
        """
        Get the token `n` elements ahead of current stream position.

        Args:
            n: The number of elements to look ahead

        Returns:
            The token at position current + n

        Raises:
            EOFReached: If the position is beyond the end of the token stream
        """
        index = self.token_idx + n
        if index < self.num_tokens:
            return self.tokens[index]
        else:
            raise EOFReached()

    def consume(self) -> None:
        """Increment token stream position by one."""
        self.token_idx += 1

    def rewind(self, n: int = 1) -> None:
        """
        Back up token stream position by `n` elements.

        Args:
            n: The number of elements to back up
        """
        self.token_idx = max(0, self.token_idx - n)

    def match(self, token_type: IfDataTokenType, value: Any | None = None) -> bool:
        """
        Match the current token against the expected type and value.

        Args:
            token_type: The expected token type
            value: The expected token value (optional)

        Raises:
            ParsingError: If the token type or value does not match.
        """
        token = self.current_token
        if token.type != token_type:
            raise ParsingError(f"Expected {token_type.name}, got {IfDataTokenType(token.type).name} {token.value!r}")
        if value is not None and token.value != value:
            raise ParsingError(f"Expected {value!r}, got {token.value!r}")
        self.consume()
        return True

    def traverse(self, node) -> Any:
        """
        Traverse the AML tree and convert it to the internal representation.

        Args:
            node: The AML node to traverse

        Returns:
            The internal representation of the node
        """
        result: Any = None

        try:
            if node.aml_type == AmlType.ROOT:
                result = Root()
                members = node.map.get("MEMBERS").list
                for mem in members:
                    result.members.append(self.traverse(mem))

            elif node.aml_type == AmlType.STRUCT:
                result = Struct()
                mp = node.map
                name = mp.get("NAME")
                result.name = name.value
                members = mp.get("MEMBERS").list
                for mem in members:
                    result.members.append(self.traverse(mem))

            elif node.aml_type == AmlType.MEMBER:
                mp = node.map
                is_block = bool(mp.get("IS_BLOCK").value)
                tmp_node = self.traverse(mp.get("NODE"))
                result = Member(tmp_node, is_block)

            elif node.aml_type == AmlType.STRUCT_MEMBER:
                member = node.map.get("MEMBER")
                is_block = bool(member.map.get("IS_BLOCK").value)
                tmp_node = self.traverse(member.map.get("NODE"))
                result = Member(tmp_node, is_block)

            elif node.aml_type == AmlType.MEMBERS:
                result = []
                for mem in node.list:
                    result.append(self.traverse(mem))

            elif node.aml_type == AmlType.PDT:
                mp = node.map
                result = PDT(AMLPredefinedTypeEnum(mp.get("TYPE").value), [a.value for a in mp.get("ARR_SPEC").list])

            elif node.aml_type == AmlType.ENUMERATION:
                result = Enumeration()
                mp = node.map
                name = mp.get("NAME")
                result.name = name.value
                values = mp.get("VALUES").list
                for value in values:
                    result.values[value.map.get("NAME").value] = value.map.get("VALUE").value

            elif node.aml_type == AmlType.TAGGED_STRUCT:
                result = TaggedStruct()
                mp = node.map
                name = mp.get("NAME")
                result.name = name.value
                members = mp.get("MEMBERS").list
                for mem in members:
                    tag = mem.map["TAG"].value
                    result.members[tag] = self.traverse(mem.map["MEMBER"])

            elif node.aml_type == AmlType.TAGGED_STRUCT_MEMBER:
                mp = node.map
                result = TaggedStructMember(self.traverse(mp.get("DEFINITION")), bool(mp.get("MULTIPLE").value))

            elif node.aml_type == AmlType.TAGGED_STRUCT_DEFINITION:
                mp = node.map
                result = TaggedStructDefinition(self.traverse(mp.get("MEMBER")), bool(mp.get("MULTIPLE").value))

            elif node.aml_type == AmlType.TAGGED_UNION:
                result = TaggedUnion()
                mp = node.map
                name = mp.get("NAME")
                result.name = name.value
                members = mp.get("MEMBERS").list
                for mem in members:
                    tag = mem.map["TAG"].value
                    result.members[tag] = self.traverse(mem.map["MEMBER"])

            elif node.aml_type == AmlType.TAGGED_UNION_MEMBER:
                # This case seems incomplete in the original code
                mp = node.map
                tag = mp.get("TAG").value
                member = mp.get("MEMBER")
                # Return a proper result for this case
                result = self.traverse(member)

            elif node.aml_type == AmlType.BLOCK:
                mp = node.map
                tag = mp.get("TAG").value
                tp = self.traverse(mp.get("TYPE"))
                result = Block(tag, tp)

            elif node.aml_type == AmlType.REFERRER:
                result = Referrer(ReferrerType(node.map.get("CATEGORY").value), node.map.get("IDENTIFIER").value)

            elif node.aml_type == AmlType.NULL_NODE:
                result = NullObject()

            elif node.aml_type == AmlType.NONE:
                result = None

            else:
                self.logger.warning(f"Unhandled AML type: {node.aml_type}")

        except Exception as e:  # noqa: BLE001 - traversal errors are logged and return partial result
            self.logger.error(f"Error traversing node of type {getattr(node, 'aml_type', 'unknown')}: {e!s}")

        return result
