from unittest.mock import Mock

import pytest

from pya2l.aml.ifdata_lexer import IfDataLexer, IfDataToken, IfDataTokenType
from pya2l.aml.ifdata_parser import (
    PDT,
    AMLPredefinedTypeEnum,
    Block,
    IfDataParser,
    Member,
    ParsingError,
    Referrer,
    ReferrerType,
    Struct,
    TaggedStruct,
    TaggedStructDefinition,
    TaggedStructMember,
)


@pytest.mark.parametrize(
    ("pdt_type", "array", "token_type", "value", "valid"),
    [
        (AMLPredefinedTypeEnum.INT, [], IfDataTokenType.INT, 0, True),
        (AMLPredefinedTypeEnum.LONG, [], IfDataTokenType.INT, -1, True),
        (AMLPredefinedTypeEnum.UCHAR, [], IfDataTokenType.INT, 1, True),
        (AMLPredefinedTypeEnum.UINT, [], IfDataTokenType.INT, 1, True),
        (AMLPredefinedTypeEnum.ULONG, [], IfDataTokenType.INT, 1, True),
        (AMLPredefinedTypeEnum.INT64, [], IfDataTokenType.INT, 1, True),
        (AMLPredefinedTypeEnum.UINT64, [], IfDataTokenType.INT, 1, True),
        (AMLPredefinedTypeEnum.UINT, [], IfDataTokenType.FLOAT, 1.0, False),
        (AMLPredefinedTypeEnum.FLOAT16, [], IfDataTokenType.FLOAT, 1.5, True),
        (AMLPredefinedTypeEnum.FLOAT, [], IfDataTokenType.INT, 1, True),
        (AMLPredefinedTypeEnum.DOUBLE, [], IfDataTokenType.FLOAT, 1.5, True),
        (AMLPredefinedTypeEnum.DOUBLE, [], IfDataTokenType.IDENT, "BAD", False),
        (AMLPredefinedTypeEnum.CHAR, [], IfDataTokenType.INT, 65, True),
        (AMLPredefinedTypeEnum.CHAR, [], IfDataTokenType.STRING, "A", True),
        (AMLPredefinedTypeEnum.CHAR, [], IfDataTokenType.STRING, "AB", False),
        (AMLPredefinedTypeEnum.CHAR, [256], IfDataTokenType.STRING, "", True),
        (AMLPredefinedTypeEnum.CHAR, [256], IfDataTokenType.STRING, "abc", True),
        (AMLPredefinedTypeEnum.CHAR, [256], IfDataTokenType.INT, 65, False),
        (AMLPredefinedTypeEnum.UCHAR, [], IfDataTokenType.END, "/end", False),
    ],
)
def test_validate_pdt(pdt_type, array, token_type, value, valid):
    parser = IfDataParser.__new__(IfDataParser)
    parser.syntax_stack = [PDT(pdt_type, array)]

    assert parser.validate_pdt(IfDataToken(token_type, value)) is valid


@pytest.fixture
def nested_parser():
    parser = IfDataParser.__new__(IfDataParser)
    parser.logger = Mock()
    parser.root = object()
    parser.syntax_stack = [
        TaggedStruct(
            members={
                "EMPTY": TaggedStructMember(TaggedStructDefinition(TaggedStruct(), False), False),
                "VALUE": TaggedStructMember(TaggedStructDefinition(PDT(AMLPredefinedTypeEnum.INT, []), False), False),
            }
        )
    ]
    parser.ref_dict = {}
    return parser


def test_empty_result_is_distinct_from_failed_nested_parse(nested_parser):
    parser = nested_parser
    root = parser.syntax_tos

    assert parser.parse("/begin IF_DATA EMPTY /end IF_DATA") == {"EMPTY": {}}
    with pytest.raises(ParsingError, match="Expected INT value, got END"):
        parser.parse("/begin IF_DATA VALUE /end IF_DATA", strict=True)
    assert parser.syntax_stack == [root]
    assert parser.level == 0
    assert parser.parse("/begin IF_DATA EMPTY VALUE 0 /end IF_DATA") == {"EMPTY": {}, "VALUE": 0}


def test_nested_exception_is_preserved_and_parser_can_be_reused(nested_parser, monkeypatch):
    parser = nested_parser
    root = parser.syntax_tos
    cause = RuntimeError("nested failure")

    def fail():
        raise cause

    with monkeypatch.context() as patch:
        patch.setattr(parser, "pdt", fail)
        with pytest.raises(ParsingError, match="nested failure") as exc:
            parser.parse("/begin IF_DATA EMPTY VALUE 1 /end IF_DATA", strict=True)

    assert exc.value.__cause__ is cause
    assert parser.syntax_stack == [root]
    assert parser.level == 0
    assert parser.parse("/begin IF_DATA VALUE 1 /end IF_DATA") == {"VALUE": 1}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("/begin IF_DATA 7 /end IF_DATA", [{}, 7, {}]),
        ("/begin IF_DATA FIRST 2 7 /end IF_DATA", [{"FIRST": 2}, 7, {}]),
        ("/begin IF_DATA 7 LAST 3 /end IF_DATA", [{}, 7, {"LAST": 3}]),
        ("/begin IF_DATA FIRST 2 0 LAST 3 /end IF_DATA", [{"FIRST": 2}, 0, {"LAST": 3}]),
    ],
)
def test_struct_preserves_empty_tagged_struct_positions(nested_parser, raw, expected):
    parser = nested_parser
    integer = PDT(AMLPredefinedTypeEnum.INT, [])
    first = TaggedStruct(members={"FIRST": TaggedStructMember(TaggedStructDefinition(integer, False), False)})
    last = TaggedStruct(members={"LAST": TaggedStructMember(TaggedStructDefinition(integer, False), False)})
    parser.ref_dict = {ReferrerType.TaggedStructType: {"first": first}}
    parser.syntax_stack = [
        Struct(
            members=[
                Member(Referrer(ReferrerType.TaggedStructType, "first"), False),
                Member(integer, False),
                Member(last, False),
            ]
        )
    ]

    assert parser.parse(raw) == expected


def test_recovery_collects_errors_and_keeps_following_tags(nested_parser):
    parser = nested_parser
    integer = PDT(AMLPredefinedTypeEnum.INT, [])
    for name in ("FIRST", "SECOND", "GOOD"):
        parser.syntax_tos.members[name] = TaggedStructMember(TaggedStructDefinition(integer, False), False)
    raw = "/begin IF_DATA\nFIRST bad SECOND bad2 GOOD 42 /end IF_DATA"
    result, errors = parser.parse_with_diagnostics(raw)
    assert result == {"GOOD": 42}
    assert len(errors) == 2
    assert errors[0].position == raw.index("bad")
    assert (errors[0].line, errors[0].column, errors[0].context) == (2, 7, "IF_DATA")
    assert errors[1].position == raw.index("bad2")
    assert parser.level == 0
    assert parser.parse("/begin IF_DATA GOOD 1 /end IF_DATA") == {"GOOD": 1}


def test_recovery_preserves_sibling_when_value_is_missing(nested_parser):
    integer = PDT(AMLPredefinedTypeEnum.INT, [])
    nested_parser.syntax_tos.members["NEXT"] = TaggedStructMember(TaggedStructDefinition(integer, False), False)
    result, errors = nested_parser.parse_with_diagnostics("/begin IF_DATA VALUE NEXT 7 /end IF_DATA")
    assert result == {"NEXT": 7}
    assert len(errors) == 1


def test_recovery_preserves_struct_positions_and_parent_tag(nested_parser):
    integer = PDT(AMLPredefinedTypeEnum.INT, [])
    node = Struct(members=[Member(integer, False), Member(integer, False), Member(integer, False)])
    nested_parser.syntax_tos.members["VALUES"] = TaggedStructMember(TaggedStructDefinition(node, False), False)
    result, errors = nested_parser.parse_with_diagnostics("/begin IF_DATA VALUES 1 bad 3 VALUE 4 /end IF_DATA")
    assert result == {"VALUES": [1, None, 3], "VALUE": 4}
    assert len(errors) == 1
    result, errors = nested_parser.parse_with_diagnostics("/begin IF_DATA VALUES 1 VALUE 4 /end IF_DATA")
    assert result == {"VALUES": [1, None, None], "VALUE": 4}
    assert len(errors) == 1


def test_recovery_nested_block_keeps_later_sibling(nested_parser):
    inner = TaggedStruct(
        members={"INNER": TaggedStructMember(TaggedStructDefinition(PDT(AMLPredefinedTypeEnum.INT, []), False), False)}
    )
    nested_parser.syntax_tos.members["NEST"] = TaggedStructMember(Block("NEST", inner), False)
    result, errors = nested_parser.parse_with_diagnostics("/begin IF_DATA /begin NEST INNER bad /end NEST VALUE 4 /end IF_DATA")
    assert result == {"NEST": {}, "VALUE": 4}
    assert len(errors) == 1
    assert errors[0].context == "IF_DATA/NEST"


def test_recovery_unknown_tag_and_unclosed_input(nested_parser):
    result, errors = nested_parser.parse_with_diagnostics("/begin IF_DATA UNKNOWN 9 VALUE 4")
    assert result == {"VALUE": 4}
    assert any("Unknown tagged member" in error.message for error in errors)
    assert any("Unexpected end" in error.message for error in errors)


def test_recovery_preserves_outer_end_and_does_not_consume_outer_sibling(nested_parser):
    inner = TaggedStruct(
        members={"INNER": TaggedStructMember(TaggedStructDefinition(PDT(AMLPredefinedTypeEnum.INT, []), False), False)}
    )
    nested_parser.syntax_tos.members["NEST"] = TaggedStructMember(Block("NEST", inner), False)
    result, errors = nested_parser.parse_with_diagnostics("/begin IF_DATA /begin NEST INNER 1 /end IF_DATA")
    assert result == {"NEST": {"INNER": 1}}
    assert any("Expected 'NEST'" in error.message for error in errors)
    assert not any("Expected 'IF_DATA'" in error.message for error in errors)


def test_recovery_skips_unknown_block_without_losing_sibling(nested_parser):
    raw = "/begin IF_DATA /begin UNKNOWN /begin CHILD 2 /end CHILD /end UNKNOWN VALUE 3 /end IF_DATA"
    result, errors = nested_parser.parse_with_diagnostics(raw)
    assert result == {"VALUE": 3}
    assert len(errors) == 1
    assert "UNKNOWN" in errors[0].message


def test_recovery_invalid_character_is_not_silently_removed_from_value(nested_parser):
    raw = "/begin IF_DATA VALUE @1 VALUE 2 /end IF_DATA"
    result, errors = nested_parser.parse_with_diagnostics(raw)
    assert result == {"VALUE": 2}
    assert any("Invalid character" in error.message for error in errors)
    assert any("Expected INT" in error.message for error in errors)


def test_recovery_skips_invalid_character_between_tagged_members(nested_parser):
    raw = "/begin IF_DATA EMPTY @ VALUE 2 /end IF_DATA"
    result, errors = nested_parser.parse_with_diagnostics(raw)
    assert result == {"EMPTY": {}, "VALUE": 2}
    assert len(errors) == 1
    assert errors[0].position == raw.index("@")


def test_recovery_failed_member_does_not_consume_parent_tag(nested_parser):
    nested = TaggedStruct(
        members={"INNER": TaggedStructMember(TaggedStructDefinition(PDT(AMLPredefinedTypeEnum.INT, []), False), False)}
    )
    nested_parser.syntax_tos.members["NEST"] = TaggedStructMember(TaggedStructDefinition(nested, False), False)
    result, errors = nested_parser.parse_with_diagnostics("/begin IF_DATA NEST INNER VALUE 9 /end IF_DATA")
    assert result == {"NEST": {}, "VALUE": 9}
    assert len(errors) == 1


def test_recovery_does_not_hide_unexpected_exception(nested_parser, monkeypatch):
    def fail():
        raise RuntimeError("implementation error")

    monkeypatch.setattr(nested_parser, "pdt", fail)
    with pytest.raises(RuntimeError, match="implementation error"):
        nested_parser.parse("/begin IF_DATA VALUE 1 /end IF_DATA")
    assert nested_parser.level == 0


def test_recovering_lexer_reports_positions_and_stops_at_unterminated_string():
    lexer = IfDataLexer('A 1\n@ B "unterminated')
    tokens = lexer.run(recover=True)
    assert [(token.value, token.position) for token in tokens] == [("A", 0), (1, 2), ("@", 4), ("B", 6)]
    assert [diagnostic.position for diagnostic in lexer.diagnostics] == [4, 8]
    assert "Unterminated" in lexer.diagnostics[1].message
