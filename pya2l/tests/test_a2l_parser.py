import json
from pathlib import Path

import pytest

from pya2l import _render_a2l, model
from pya2l.a2lparser import A2LParser
from pya2l.aml.ifdata_parser import ParsingError
from pya2l.imex import a2l_exporter, json_exporter

MINIMAL_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT MiniProject "Minimal A2L Project"
  /begin MODULE MiniModule "Minimal Module"
  /end MODULE
/end PROJECT
"""

CHARACTERISTIC_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT CharProject "Characteristic Test"
  /begin MODULE CharModule "Module with Characteristics"
    /begin CHARACTERISTIC
      MyChar
      "Test Characteristic"
      VALUE
      0x1234
      RecordLayout_Value
      0
      CompuMethod_Identical
      0 100
    /end CHARACTERISTIC

    /begin RECORD_LAYOUT RecordLayout_Value
      FNC_VALUES 1 Int16_Intel COLUMN_DIR DIRECT
    /end RECORD_LAYOUT

    /begin COMPU_METHOD CompuMethod_Identical
      "Identical mapping"
      IDENTICAL
      "%6.3"
      "unit"
    /end COMPU_METHOD
  /end MODULE
/end PROJECT
"""

MEASUREMENT_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT MeasProject "Measurement Test"
  /begin MODULE MeasModule "Module with Measurements"
    /begin MEASUREMENT
      MyMeas
      "Test Measurement"
      UBYTE
      CompuMethod_Identical
      1
      100
      0 100
      ECU_ADDRESS 0x5678
    /end MEASUREMENT

    /begin COMPU_METHOD CompuMethod_Identical
      "Identical mapping"
      IDENTICAL
      "%6.3"
      "unit"
    /end COMPU_METHOD
  /end MODULE
/end PROJECT
"""

COMPU_VTAB_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT TabProject "CompuVtab Test"
  /begin MODULE TabModule "Module with CompuVtabs"
    /begin COMPU_METHOD CompuMethod_Vtab
      "Vtab mapping"
      TAB_VERB
      "%6.3"
      "unit"
      COMPU_TAB_REF MyVtab
    /end COMPU_METHOD

    /begin COMPU_VTAB MyVtab
      "Test Table"
      TAB_VERB
      2
      0 "Off"
      1 "On"
      DEFAULT_VALUE "Unknown"
    /end COMPU_VTAB
  /end MODULE
/end PROJECT
"""

COMPU_TABLES_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT CompuProject "Compu table export test"
  /begin MODULE CompuModule "Module with compu tables"
    /begin COMPU_METHOD CompuMethod_Tab
      "Numeric table"
      TAB_INTP
      "%6.3"
      "unit"
      COMPU_TAB_REF NumTab
    /end COMPU_METHOD

    /begin COMPU_METHOD CompuMethod_Vtab
      "Verbal table"
      TAB_VERB
      "%6.3"
      "unit"
      COMPU_TAB_REF VerbTab
    /end COMPU_METHOD

    /begin COMPU_TAB NumTab
      "Numeric Table"
      TAB_INTP
      2
      0 0
      1 10
      DEFAULT_VALUE_NUMERIC 5
    /end COMPU_TAB

    /begin COMPU_VTAB VerbTab
      "Verbal Table"
      TAB_VERB
      2
      0 "Off"
      1 "On"
      DEFAULT_VALUE "Unknown"
    /end COMPU_VTAB

    /begin COMPU_VTAB_RANGE VerbRange
      "Range Table"
      2
      0 10 "LOW"
      11 20 "HIGH"
      DEFAULT_VALUE "OUT"
    /end COMPU_VTAB_RANGE
  /end MODULE
/end PROJECT
"""

AXIS_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT AxisProject "Axis Test"
  /begin MODULE AxisModule "Module with Axis"
    /begin AXIS_PTS
      MyAxis "Test Axis" 0x2000 InputQuantity_Ident RecordLayout_Ident 0.0 CompuMethod_Ident 5 0.0 100.0
    /end AXIS_PTS

    /begin RECORD_LAYOUT RecordLayout_Ident
      AXIS_PTS_X 1 Int16_Intel INDEX_INCR DIRECT
    /end RECORD_LAYOUT

    /begin COMPU_METHOD CompuMethod_Ident
      "Identical mapping"
      IDENTICAL
      "%6.3"
      "unit"
    /end COMPU_METHOD
  /end MODULE
/end PROJECT
"""

IFDATA_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT IfDataProject "IfData Test"
  /begin MODULE IfDataModule "Module with IfData"
    /begin CHARACTERISTIC
      CharWithIfData
      "Char with IfData"
      VALUE 0x1000 RL 0 CM 0 100
      /begin IF_DATA XCP
        /begin PROTOCOL_LAYER
          0x100
        /end PROTOCOL_LAYER
      /end IF_DATA
    /end CHARACTERISTIC
    /begin RECORD_LAYOUT RL FNC_VALUES 1 Int16_Intel COLUMN_DIR DIRECT /end RECORD_LAYOUT
    /begin COMPU_METHOD CM "desc" IDENTICAL "%6.3" "unit" /end COMPU_METHOD
  /end MODULE
/end PROJECT
"""

COEFFS_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT CoeffProject "Coeff Test"
  /begin MODULE CoeffModule "Module with Coeffs"
    /begin COMPU_METHOD LinearMethod
      "Linear mapping"
      LINEAR
      "%6.3"
      "unit"
      COEFFS_LINEAR 2.0 1.0
    /end COMPU_METHOD

    /begin COMPU_METHOD RatMethod
      "Rational mapping"
      RAT_FUNC
      "%6.3"
      "unit"
      COEFFS 0.0 1.0 0.0 0.0 0.0 1.0
    /end COMPU_METHOD
  /end MODULE
/end PROJECT
"""

NESTED_IFDATA_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT NestedIfDataProject "Nested IfData Test"
  /begin MODULE NestedIfDataModule "Module with Nested IfData"
    /begin CHARACTERISTIC
      NestedIfDataChar
      "Char with nested IfData"
      VALUE 0x1000 RL 0 CM 0 100
      /begin IF_DATA XCP
        /begin PROTOCOL_LAYER
          0x100
          /begin IF_DATA CAN
            0x200
          /end IF_DATA
        /end PROTOCOL_LAYER
      /end IF_DATA
    /end CHARACTERISTIC
    /begin RECORD_LAYOUT RL FNC_VALUES 1 Int16_Intel COLUMN_DIR DIRECT /end RECORD_LAYOUT
    /begin COMPU_METHOD CM "desc" IDENTICAL "%6.3" "unit" /end COMPU_METHOD
  /end MODULE
/end PROJECT
"""

NON_UTF8_IFDATA_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT IfDataNonUtfProject "IfData Non UTF"
  /begin MODULE IfDataNonUtfModule "Module with Non-UTF IF_DATA"
    /begin CHARACTERISTIC
      CharNonUtfIfData
      "Char with Non-UTF IF_DATA"
      VALUE 0x1000 RL 0 CM 0 100
      /begin IF_DATA XCP
        RAW ª
      /end IF_DATA
    /end CHARACTERISTIC
    /begin RECORD_LAYOUT RL FNC_VALUES 1 Int16_Intel COLUMN_DIR DIRECT /end RECORD_LAYOUT
    /begin COMPU_METHOD CM "desc" IDENTICAL "%6.3" "unit" /end COMPU_METHOD
  /end MODULE
/end PROJECT
"""

COMPU_METHOD_COMMENT_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT CommentProject "CompuMethod comment Test"
  /begin MODULE CommentModule ""
    /begin COMPU_METHOD CM ""
      /* multi-line
         comment inside COMPU_METHOD */
      IDENTICAL /* inline trailing comment */
      "%6.3"
      "unit"
    /end COMPU_METHOD
  /end MODULE
/end PROJECT
"""


XCP_ON_CAN_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT XcpProject "XCP on CAN Test"
  /begin MODULE XcpModule ""
    /begin A2ML
      taggedstruct Common_Parameters {
      };

      struct CAN_Parameters {
        uint;
        taggedstruct {
          "CAN_ID_MASTER" ulong;
          "CAN_ID_SLAVE" ulong;
          "BAUDRATE" ulong;
          "SAMPLE_POINT" uchar;
          "SAMPLE_RATE" enum {
            "SINGLE" = 1,
            "TRIPLE" = 3
          };
          "BTL_CYCLES" uchar;
          "SJW" uchar;
          "SYNC_EDGE" enum {
            "SINGLE" = 1,
            "DUAL" = 2
          };
          "MAX_DLC_REQUIRED" ;
          (block "DAQ_LIST_CAN_ID" struct {
            uint;
            taggedstruct {
              "VARIABLE" ;
              "FIXED" ulong;
            };
          })*;
        };
      };

      block "IF_DATA" taggedunion if_data {
        "XCP" struct {
          taggedstruct Common_Parameters;
          taggedstruct {
            block "XCP_ON_CAN" struct {
              struct CAN_Parameters;
              taggedstruct Common_Parameters;
            };
          };
        };
      };
    /end A2ML

    /begin IF_DATA XCP
      /begin XCP_ON_CAN
        0x0104
        CAN_ID_MASTER 0x7E0
        CAN_ID_SLAVE 0x7E8
        BAUDRATE 500000
        SAMPLE_POINT 75
        SAMPLE_RATE TRIPLE
        BTL_CYCLES 8
        SJW 2
        SYNC_EDGE DUAL
        MAX_DLC_REQUIRED
        /begin DAQ_LIST_CAN_ID
          1
          FIXED 0x18FF50E5
        /end DAQ_LIST_CAN_ID
        /begin DAQ_LIST_CAN_ID
          2
          VARIABLE
        /end DAQ_LIST_CAN_ID
      /end XCP_ON_CAN
    /end IF_DATA

  /end MODULE
/end PROJECT
"""


NUMERIC_IFDATA_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT NumericProject "IF_DATA numeric test"
  /begin MODULE NumericModule ""
    /begin A2ML
      block "IF_DATA" taggedunion {
      "XCP" taggedstruct {
      block "DAQ_EVENT" taggedunion {
      "FIXED_EVENT_LIST" taggedstruct {
      ("EVENT" uint)*;
      };
      };
      "FLOAT_VALUE" double;
      "TEXT_VALUE" char[256];
      "CHAR_VALUE" char;
      };
      };
    /end A2ML
    /begin IF_DATA XCP
      /begin DAQ_EVENT FIXED_EVENT_LIST EVENT 0x0000 EVENT 0x0001 /end DAQ_EVENT
      FLOAT_VALUE 1.5e-2
    /end IF_DATA
  /end MODULE
/end PROJECT
"""


@pytest.fixture
def parser():
    import gc

    p = A2LParser()
    _dbs: list = []
    _orig_parse = p.parse

    def _tracked_parse(*args, **kwargs):
        db = _orig_parse(*args, **kwargs)
        _dbs.append(db)
        return db

    p.parse = _tracked_parse
    yield p
    for db in _dbs:
        try:
            if not db._closed:
                db.close()
        except Exception:  # noqa: BLE001, S110  # nosec B110
            pass
    gc.collect()


def test_parse_minimal(parser, tmp_path):
    a2l_file = tmp_path / "minimal.a2l"
    a2l_file.write_text(MINIMAL_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True)

    project = db.session.query(model.Project).first()
    assert project.name == "MiniProject"
    assert project.longIdentifier == "Minimal A2L Project"

    module = db.session.query(model.Module).first()
    assert module.name == "MiniModule"
    assert module.longIdentifier == "Minimal Module"


def test_parse_characteristic(parser, tmp_path):
    a2l_file = tmp_path / "char.a2l"
    a2l_file.write_text(CHARACTERISTIC_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True)

    char = db.session.query(model.Characteristic).filter_by(name="MyChar").first()
    assert char is not None
    assert char.longIdentifier == "Test Characteristic"
    assert char.type == "VALUE"
    assert char.address == 0x1234
    assert char.deposit == "RecordLayout_Value"
    assert char.maxDiff == 0
    assert char.conversion == "CompuMethod_Identical"
    assert char.lowerLimit == 0
    assert char.upperLimit == 100

    rl = db.session.query(model.RecordLayout).filter_by(name="RecordLayout_Value").first()
    assert rl is not None
    assert rl.fnc_values.datatype == "Int16_Intel"


def test_parse_measurement(parser, tmp_path):
    a2l_file = tmp_path / "meas.a2l"
    a2l_file.write_text(MEASUREMENT_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True)

    meas = db.session.query(model.Measurement).filter_by(name="MyMeas").first()
    assert meas is not None
    assert meas.longIdentifier == "Test Measurement"
    assert meas.datatype == "UBYTE"
    assert meas.conversion == "CompuMethod_Identical"
    assert meas.resolution == 1
    assert meas.accuracy == 100
    assert meas.lowerLimit == 0
    assert meas.upperLimit == 100
    assert meas.ecu_address.address == 0x5678


def test_parse_compu_vtab(parser, tmp_path):
    a2l_file = tmp_path / "vtab.a2l"
    a2l_file.write_text(COMPU_VTAB_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True)

    method = db.session.query(model.CompuMethod).filter_by(name="CompuMethod_Vtab").first()
    assert method is not None
    assert method.conversionType == "TAB_VERB"
    assert method.compu_tab_ref.conversionTable == "MyVtab"

    tab = db.session.query(model.CompuVtab).filter_by(name="MyVtab").first()
    assert tab is not None
    assert tab.conversionType == "TAB_VERB"
    assert tab.numberValuePairs == 2
    assert tab.default_value.display_string == "Unknown"

    # Check value pairs
    pairs = sorted(tab.pairs, key=lambda x: x.position)
    assert len(pairs) == 2
    assert pairs[0].inVal == 0
    assert pairs[0].outVal == "Off"
    assert pairs[1].inVal == 1
    assert pairs[1].outVal == "On"


def test_parse_mixed_compu_table_value_types(parser, tmp_path):
    a2l_file = tmp_path / "mixed_tables.a2l"
    a2l_file.write_text(
        COMPU_TABLES_A2L.replace('0 "Off"', '-1.5 "001"').replace('1 "On"', '2 "Café"'),
        encoding="latin-1",
    )

    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    try:
        num_tab = db.session.query(model.CompuTab).filter_by(name="NumTab").one()
        verb_tab = db.session.query(model.CompuVtab).filter_by(name="VerbTab").one()
        verb_range = db.session.query(model.CompuVtabRange).filter_by(name="VerbRange").one()

        assert [(pair.inVal, pair.outVal) for pair in num_tab.pairs] == [(0.0, 0.0), (1.0, 10.0)]
        assert [(pair.inVal, pair.outVal) for pair in verb_tab.pairs] == [(-1.5, "001"), (2.0, "Café")]
        assert [(triple.inValMin, triple.inValMax, triple.outVal) for triple in verb_range.triples] == [
            (0.0, 10.0, "LOW"),
            (11.0, 20.0, "HIGH"),
        ]
    finally:
        db.close()


def test_parse_axis(parser, tmp_path):
    a2l_file = tmp_path / "axis.a2l"
    a2l_file.write_text(AXIS_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True)

    axis = db.session.query(model.AxisPts).filter_by(name="MyAxis").first()
    assert axis is not None
    assert axis.longIdentifier == "Test Axis"
    assert axis.address == 0x2000
    assert axis.inputQuantity == "InputQuantity_Ident"
    assert axis.depositAttr == "RecordLayout_Ident"
    assert axis.maxDiff == 0.0
    assert axis.conversion == "CompuMethod_Ident"
    assert axis.maxAxisPoints == 5
    assert axis.lowerLimit == 0.0
    assert axis.upperLimit == 100.0


def test_parse_if_data(parser, tmp_path):
    a2l_file = tmp_path / "ifdata.a2l"
    a2l_file.write_text(IFDATA_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True)

    char = db.session.query(model.Characteristic).filter_by(name="CharWithIfData").first()
    assert char is not None
    assert len(char.if_data) == 1
    assert "PROTOCOL_LAYER" in char.if_data[0].raw
    assert "0x100" in char.if_data[0].raw


def test_parse_if_data_numeric_values(parser, tmp_path):
    a2l_file = tmp_path / "numeric_ifdata.a2l"
    a2l_file.write_text(NUMERIC_IFDATA_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    session = db.session
    session.setup_ifdata_parser(loglevel="ERROR")
    parsed = session.parse_ifdata(session.query(model.Module).first().if_data)

    assert parsed == [{"XCP": {"DAQ_EVENT": {"FIXED_EVENT_LIST": {"EVENT": [0, 1]}}, "FLOAT_VALUE": 0.015}}]


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("/begin IF_DATA XCP FLOAT_VALUE 1 /end WRONG", "Expected 'IF_DATA'"),
        ("/begin WRONG XCP FLOAT_VALUE 1 /end IF_DATA", "Expected 'IF_DATA'"),
        ("/begin IF_DATA XCP FLOAT_VALUE /end IF_DATA", "Expected DOUBLE value, got END"),
        ("/begin IF_DATA XCP FLOAT_VALUE invalid /end IF_DATA", "Expected DOUBLE value, got IDENT"),
        ("/begin IF_DATA XCP /begin DAQ_EVENT FIXED_EVENT_LIST EVENT /end DAQ_EVENT /end IF_DATA", "Expected UINT value"),
        ("/begin IF_DATA XCP /begin DAQ_EVENT FIXED_EVENT_LIST EVENT 1.5 /end DAQ_EVENT /end IF_DATA", "Expected UINT value"),
        ("/begin IF_DATA XCP TEXT_VALUE 1 /end IF_DATA", "Expected CHAR value"),
        ("/begin IF_DATA XCP /begin DAQ_EVENT FIXED_EVENT_LIST EVENT 1 /end WRONG /end IF_DATA", "Expected 'DAQ_EVENT'"),
        ("/begin IF_DATA XCP FLOAT_VALUE 1", "Unexpected end of input"),
        ("/begin IF_DATA", "Unexpected end of input"),
        ("/begin IF_DATA /end WRONG", "Expected 'IF_DATA'"),
        ("/begin IF_DATA /end IF_DATA extra", "Unexpected token after IF_DATA"),
    ],
)
def test_parse_if_data_rejects_malformed_input_and_recovers(parser, tmp_path, raw, message):
    a2l_file = tmp_path / "numeric_ifdata.a2l"
    a2l_file.write_text(NUMERIC_IFDATA_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    session = db.session
    session.setup_ifdata_parser(loglevel="ERROR")
    valid_section = session.query(model.Module).first().if_data[0]

    with pytest.raises(ParsingError, match=message):
        session.parse_ifdata([model.IfData(raw=raw)], strict=True)

    assert session.parse_ifdata([valid_section]) == [
        {"XCP": {"DAQ_EVENT": {"FIXED_EVENT_LIST": {"EVENT": [0, 1]}}, "FLOAT_VALUE": 0.015}}
    ]


def test_parse_empty_if_data(parser, tmp_path):
    a2l_file = tmp_path / "numeric_ifdata.a2l"
    a2l_file.write_text(NUMERIC_IFDATA_A2L, encoding="latin-1")
    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    db.session.setup_ifdata_parser(loglevel="ERROR")

    assert db.session.parse_ifdata([model.IfData(raw="/begin IF_DATA /end IF_DATA")]) == [{}]


def test_ifdata_session_recovers_sections_and_reports_per_section(parser, tmp_path):
    a2l_file = tmp_path / "numeric_ifdata.a2l"
    a2l_file.write_text(NUMERIC_IFDATA_A2L, encoding="latin-1")
    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    db.session.setup_ifdata_parser(loglevel="ERROR")
    sections = [
        model.IfData(raw="/begin IF_DATA XCP FLOAT_VALUE bad /end IF_DATA"),
        model.IfData(raw="/begin IF_DATA XCP FLOAT_VALUE 1 /end IF_DATA"),
        model.IfData(raw='/begin IF_DATA XCP TEXT_VALUE "unterminated'),
    ]
    results, diagnostics = db.session.parse_ifdata_with_diagnostics(sections)
    assert len(results) == 3
    assert results[1] == {"XCP": {"FLOAT_VALUE": 1}}
    assert [entry.section_index for entry in diagnostics] == [0, 1, 2]
    assert diagnostics[0].diagnostics
    assert not diagnostics[1].diagnostics
    assert any("Unterminated" in item.message for item in diagnostics[2].diagnostics)
    assert db.session.parse_ifdata(sections) == results
    with pytest.raises(ParsingError):
        db.session.parse_ifdata(sections, strict=True)


def test_parse_if_data_char_and_integer_float_values(parser, tmp_path):
    a2l_file = tmp_path / "numeric_ifdata.a2l"
    a2l_file.write_text(NUMERIC_IFDATA_A2L, encoding="latin-1")
    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    db.session.setup_ifdata_parser(loglevel="ERROR")
    section = model.IfData(raw='/begin IF_DATA XCP TEXT_VALUE "" CHAR_VALUE 65 FLOAT_VALUE 1 /end IF_DATA')

    assert db.session.parse_ifdata([section]) == [{"XCP": {"TEXT_VALUE": "", "CHAR_VALUE": 65, "FLOAT_VALUE": 1}}]


def test_parse_if_data_comments_and_escaped_strings(parser, tmp_path):
    a2l_file = tmp_path / "numeric_ifdata.a2l"
    a2l_file.write_text(NUMERIC_IFDATA_A2L, encoding="latin-1")
    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    db.session.setup_ifdata_parser(loglevel="ERROR")
    raw = (
        "/begin IF_DATA XCP // FLOAT_VALUE 99\n"
        'TEXT_VALUE "a \\"quoted\\" value // not a comment" '
        "/* FLOAT_VALUE 100\n/end WRONG */ FLOAT_VALUE 1.5 /end IF_DATA"
    )

    assert db.session.parse_ifdata([model.IfData(raw=raw)]) == [
        {"XCP": {"TEXT_VALUE": r"a \"quoted\" value // not a comment", "FLOAT_VALUE": 1.5}}
    ]


def test_import_if_data_with_escaped_string(parser, tmp_path):
    a2l_file = tmp_path / "escaped_ifdata.a2l"
    a2l_file.write_text(
        NUMERIC_IFDATA_A2L.replace("FLOAT_VALUE 1.5e-2", r'TEXT_VALUE "a \"quoted\" value"'),
        encoding="latin-1",
    )
    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    db.session.setup_ifdata_parser(loglevel="ERROR")
    section = db.session.query(model.Module).first().if_data

    assert db.session.parse_ifdata(section) == [
        {"XCP": {"DAQ_EVENT": {"FIXED_EVENT_LIST": {"EVENT": [0, 1]}}, "TEXT_VALUE": r"a \"quoted\" value"}}
    ]


@pytest.mark.parametrize("raw", ['/begin IF_DATA XCP TEXT_VALUE "unterminated', "/begin IF_DATA XCP /* unterminated"])
def test_parse_if_data_rejects_unterminated_strings_and_comments(parser, tmp_path, raw):
    a2l_file = tmp_path / "numeric_ifdata.a2l"
    a2l_file.write_text(NUMERIC_IFDATA_A2L, encoding="latin-1")
    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    db.session.setup_ifdata_parser(loglevel="ERROR")

    with pytest.raises(ParsingError, match="Unterminated IF_DATA"):
        db.session.parse_ifdata([model.IfData(raw=raw)], strict=True)


def test_parse_coeffs(parser, tmp_path):
    a2l_file = tmp_path / "coeffs.a2l"
    a2l_file.write_text(COEFFS_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True)

    linear = db.session.query(model.CompuMethod).filter_by(name="LinearMethod").first()
    assert linear.conversionType == "LINEAR"
    assert linear.coeffs_linear.a == 2.0
    assert linear.coeffs_linear.b == 1.0

    rat = db.session.query(model.CompuMethod).filter_by(name="RatMethod").first()
    assert rat.conversionType == "RAT_FUNC"
    assert rat.coeffs.a == 0.0
    assert rat.coeffs.b == 1.0
    assert rat.coeffs.f == 1.0


def test_parse_nested_if_data(parser, tmp_path):
    a2l_file = tmp_path / "nested_ifdata.a2l"
    a2l_file.write_text(NESTED_IFDATA_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True)

    char = db.session.query(model.Characteristic).filter_by(name="NestedIfDataChar").first()
    assert char is not None
    assert len(char.if_data) == 1
    raw = char.if_data[0].raw
    assert "PROTOCOL_LAYER" in raw
    assert "0x100" in raw
    assert "IF_DATA CAN" in raw
    assert "0x200" in raw


def test_parse_if_data_with_non_utf_bytes(parser, tmp_path):
    a2l_file = tmp_path / "ifdata_non_utf8.a2l"
    a2l_file.write_bytes(NON_UTF8_IFDATA_A2L.encode("latin-1"))

    db = parser.parse(str(a2l_file), in_memory=True, encoding="utf-8", progress_bar=False, loglevel="ERROR")

    char = db.session.query(model.Characteristic).filter_by(name="CharNonUtfIfData").first()
    assert char is not None
    assert len(char.if_data) == 1
    raw = char.if_data[0].raw
    assert "RAW" in raw
    assert "�" in raw


def test_parse_and_export_xcp_on_can(parser, tmp_path):
    a2l_file = tmp_path / "xcp_can.a2l"
    a2l_file.write_text(XCP_ON_CAN_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    session = db.session
    session.setup_ifdata_parser(loglevel="ERROR")
    parsed = session.parse_ifdata(session.query(model.Module).first().if_data)

    assert parsed and "XCP" in parsed[0]
    xcp_entries = parsed[0]["XCP"]
    assert xcp_entries[0] == {}
    assert "XCP_ON_CAN" in xcp_entries[1]

    can_block = xcp_entries[1]["XCP_ON_CAN"]
    assert can_block[1] == {}
    can_entry = can_block[0]
    assert can_entry[0] == 0x0104
    params = can_entry[1]
    assert params["CAN_ID_MASTER"] == 0x7E0
    assert params["CAN_ID_SLAVE"] == 0x7E8
    assert params["BAUDRATE"] == 500000
    assert params["SAMPLE_POINT"] == 75
    assert params["SAMPLE_RATE"] == "TRIPLE"
    assert params["BTL_CYCLES"] == 8
    assert params["SJW"] == 2
    assert params["SYNC_EDGE"] == "DUAL"
    assert params["MAX_DLC_REQUIRED"] is True
    assert params["DAQ_LIST_CAN_ID"] == [
        [1, {"FIXED": 0x18FF50E5}],
        [2, {"VARIABLE": True}],
    ]

    exported = _render_a2l(session, encoding="latin-1")
    exported_path = tmp_path / "xcp_can_exported.a2l"
    exported_path.write_text(exported, encoding="latin-1")

    db_rt = parser.parse(str(exported_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    db_rt.session.setup_ifdata_parser(loglevel="ERROR")
    parsed_rt = db_rt.session.parse_ifdata(db_rt.session.query(model.Module).first().if_data)
    assert parsed_rt == parsed


def test_export_roundtrip_asap2_demo(parser, tmp_path):
    repo_root = Path(__file__).resolve().parents[2]
    source = repo_root / "examples" / "ASAP2_Demo_V161.a2l"

    db = parser.parse(str(source), in_memory=True, progress_bar=False, loglevel="ERROR")
    session = db.session
    session.setup_ifdata_parser(loglevel="ERROR")

    exported = _render_a2l(session, encoding="latin-1")
    assert "\n\n\n" not in exported

    exported_path = tmp_path / "asap2_demo_exported.a2l"
    exported_path.write_text(exported, encoding="latin-1")

    db_rt = parser.parse(str(exported_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    db_rt.session.setup_ifdata_parser(loglevel="ERROR")

    project = db_rt.session.query(model.Project).first()
    assert project is not None
    assert project.name == "ASAP2_Example"
    assert len(db_rt.session.query(model.IfData).all()) == len(session.query(model.IfData).all())


def test_export_roundtrip_compu_tables(parser, tmp_path):
    a2l_file = tmp_path / "compu_tables.a2l"
    a2l_file.write_text(COMPU_TABLES_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    session = db.session

    exported = _render_a2l(session, encoding="latin-1")

    assert "      0.0  0.0\n" in exported
    assert "      1.0  10.0\n" in exported
    assert "      DEFAULT_VALUE_NUMERIC 5.0\n" in exported
    assert '      0.0  "Off"\n' in exported
    assert '      1.0  "On"\n' in exported
    assert '      0.0  10.0  "LOW"\n' in exported
    assert '      11.0  20.0  "HIGH"\n' in exported

    exported_path = tmp_path / "compu_tables_exported.a2l"
    exported_path.write_text(exported, encoding="latin-1")

    db_rt = parser.parse(str(exported_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    module = db_rt.session.query(model.Module).first()

    num_tab = db_rt.session.query(model.CompuTab).filter_by(name="NumTab").first()
    assert num_tab is not None
    assert [(pair.inVal, pair.outVal) for pair in num_tab.pairs] == [(0.0, 0.0), (1.0, 10.0)]
    assert num_tab.default_value_numeric.display_value == 5.0

    verb_tab = db_rt.session.query(model.CompuVtab).filter_by(name="VerbTab").first()
    assert verb_tab is not None
    assert [(pair.inVal, pair.outVal) for pair in verb_tab.pairs] == [(0.0, "Off"), (1.0, "On")]
    assert verb_tab.default_value.display_string == "Unknown"

    verb_range = db_rt.session.query(model.CompuVtabRange).filter_by(name="VerbRange").first()
    assert verb_range is not None
    assert [(triple.inValMin, triple.inValMax, triple.outVal) for triple in verb_range.triples] == [
        (0.0, 10.0, "LOW"),
        (11.0, 20.0, "HIGH"),
    ]
    assert verb_range.default_value.display_string == "OUT"
    assert module is not None


def test_export_roundtrip_ifdata_section(parser, tmp_path):
    repo_root = Path(__file__).resolve().parents[2]
    snippet = repo_root / "examples" / "ASAP2_Demo_V161_ifdata_section.a2l"
    wrapped = (
        "ASAP2_VERSION 1 71\n"
        '/begin PROJECT IfDataWrap ""\n'
        '  /begin MODULE IfDataMod ""\n'
        + "\n".join(("  " + line if line.strip() else "") for line in snippet.read_text(encoding="latin-1").splitlines())
        + "\n  /end MODULE\n"
        "/end PROJECT\n"
    )
    wrapped_path = tmp_path / "ifdata_wrapped.a2l"
    wrapped_path.write_text(wrapped, encoding="latin-1")

    db = parser.parse(str(wrapped_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    session = db.session
    session.setup_ifdata_parser(loglevel="ERROR")

    exported = _render_a2l(session, encoding="latin-1")
    assert "\n\n\n" not in exported

    exported_path = tmp_path / "ifdata_exported.a2l"
    exported_path.write_text(exported, encoding="latin-1")

    db_rt = parser.parse(str(exported_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    db_rt.session.setup_ifdata_parser(loglevel="ERROR")

    rt_ifdata = db_rt.session.query(model.IfData).first()
    assert rt_ifdata is not None
    assert "IF_DATA" in rt_ifdata.raw


def test_parse_compu_method_comment(parser, tmp_path):
    a2l_file = tmp_path / "compu_comment.a2l"
    a2l_file.write_text(COMPU_METHOD_COMMENT_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True)

    compu = db.session.query(model.CompuMethod).filter_by(name="CM").first()
    assert compu is not None
    assert compu.conversionType == "IDENTICAL"
    assert compu.format == "%6.3"
    assert compu.unit == "unit"


TYPEDEF_MEASUREMENT_BIT_OPERATION_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT TypedefProject "Typedef BitOperation Test"
  /begin MODULE TypedefModule "Module with TypedefMeasurement"
    /begin COMPU_METHOD CompuMethod_Identical
      "Identical mapping"
      IDENTICAL
      "%6.3"
      ""
    /end COMPU_METHOD

    /begin TYPEDEF_MEASUREMENT
      TypedefMeas
      "Typedef Measurement"
      UBYTE
      CompuMethod_Identical
      1
      100
      0 255
      /begin BIT_OPERATION
        LEFT_SHIFT
        2
      /end BIT_OPERATION
    /end TYPEDEF_MEASUREMENT
  /end MODULE
/end PROJECT
"""


def _assert_typedef_bit_operation(db):
    tm = db.session.query(model.TypedefMeasurement).filter_by(name="TypedefMeas").first()
    assert tm is not None
    assert tm.bit_operation is not None
    assert tm.bit_operation.left_shift is not None
    assert tm.bit_operation.left_shift.bitcount == 2


def test_typedef_measurement_bit_operation_roundtrip(parser, tmp_path):
    a2l_file = tmp_path / "typedef_bit_operation.a2l"
    a2l_file.write_text(TYPEDEF_MEASUREMENT_BIT_OPERATION_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_typedef_bit_operation(db)

    rendered = _render_a2l(db.session, encoding="latin-1")
    assert "/begin BIT_OPERATION" in rendered
    assert "LEFT_SHIFT" in rendered
    assert "2  /* bitcount */" in rendered
    rendered_path = tmp_path / "typedef_bit_operation_rendered.a2l"
    rendered_path.write_text(rendered, encoding="latin-1")
    db_rendered = parser.parse(str(rendered_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_typedef_bit_operation(db_rendered)

    exported_path = tmp_path / "typedef_bit_operation_export_db.a2l"
    a2l_exporter.export_db(db, exported_path)
    exported = exported_path.read_text(encoding="utf-8")
    assert "/begin BIT_OPERATION" in exported
    assert "LEFT_SHIFT" in exported
    assert "2  /* bitcount */" in exported
    db_exported = parser.parse(str(exported_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_typedef_bit_operation(db_exported)

    data = json_exporter.project_to_dict(db)
    tm_dict = data["modules"][0]["typedef_measurement"][0]
    assert tm_dict["bit_operation"] == {"left_shift": {"bitcount": 2}}


TIER1_ROUNDTRIP_A2L = """
ASAP2_VERSION 1 71
A2ML_VERSION 1 2
/begin PROJECT Tier1Project "Tier1 Roundtrip"
  /begin MODULE Tier1Module "Module for Tier1 fields"
    /begin FUNCTION MyFunction "Function with AR_COMPONENT"
      /begin AR_COMPONENT "COMPU_METHOD"
        AR_PROTOTYPE_OF "MyPrototype"
      /end AR_COMPONENT
    /end FUNCTION

    /begin TYPEDEF_STRUCTURE
      MyStructure
      "Structure"
      16
      ADDRESS_TYPE PLONG
      CONSISTENT_EXCHANGE
      /begin STRUCTURE_COMPONENT
        Comp1 MyStructure 0
      /end STRUCTURE_COMPONENT
    /end TYPEDEF_STRUCTURE

    /begin RECORD_LAYOUT MyLayout
      STATIC_RECORD_LAYOUT
      STATIC_ADDRESS_OFFSETS
      FNC_VALUES 1 UBYTE ROW_DIR DIRECT
    /end RECORD_LAYOUT
  /end MODULE
/end PROJECT
"""


def _assert_tier1_fields(db):
    session = db.session
    a2ml_version = session.query(model.A2mlVersion).first()
    assert a2ml_version is not None
    assert (a2ml_version.versionNo, a2ml_version.upgradeNo) == (1, 2)

    fn = session.query(model.Function).filter_by(name="MyFunction").first()
    assert fn is not None
    assert fn.ar_component is not None
    assert fn.ar_component.component_type == "COMPU_METHOD"
    assert fn.ar_component.ar_prototype_of is not None
    assert fn.ar_component.ar_prototype_of.name == "MyPrototype"

    ts = session.query(model.TypedefStructure).filter_by(name="MyStructure").first()
    assert ts is not None
    assert ts.address_type is not None
    assert ts.address_type.addressType == "PLONG"
    assert ts.consistent_exchange is True

    rl = session.query(model.RecordLayout).filter_by(name="MyLayout").first()
    assert rl is not None
    assert rl.static_record_layout is True
    assert rl.static_address_offsets is True


def test_function_typedef_structure_layout_roundtrip(parser, tmp_path):
    a2l_file = tmp_path / "tier1_roundtrip.a2l"
    a2l_file.write_text(TIER1_ROUNDTRIP_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_tier1_fields(db)

    rendered = _render_a2l(db.session, encoding="latin-1")
    assert "A2ML_VERSION" in rendered
    assert "/begin AR_COMPONENT" in rendered
    assert "AR_PROTOTYPE_OF" in rendered
    assert "ADDRESS_TYPE" in rendered
    assert "CONSISTENT_EXCHANGE" in rendered
    assert "STATIC_ADDRESS_OFFSETS" in rendered
    rendered_path = tmp_path / "tier1_rendered.a2l"
    rendered_path.write_text(rendered, encoding="latin-1")
    db_rendered = parser.parse(str(rendered_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_tier1_fields(db_rendered)

    exported_path = tmp_path / "tier1_export_db.a2l"
    a2l_exporter.export_db(db, exported_path)
    exported = exported_path.read_text(encoding="utf-8")
    assert "A2ML_VERSION 1 2" in exported
    assert "/begin AR_COMPONENT" in exported
    assert "AR_PROTOTYPE_OF" in exported
    assert "CONSISTENT_EXCHANGE" in exported
    assert "STATIC_ADDRESS_OFFSETS" in exported
    db_exported = parser.parse(str(exported_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_tier1_fields(db_exported)


EXPORT_FIELD_COVERAGE_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT CoverageProject "Exporter Field Coverage"
  /begin MODULE CoverageModule "Module covering exporter fields"
    /begin COMPU_METHOD CompuMethod_Identical
      "Identical mapping"
      IDENTICAL
      "%6.3"
      "unit"
    /end COMPU_METHOD

    /begin RECORD_LAYOUT RecordLayout_Value
      FNC_VALUES 1 UWORD ROW_DIR DIRECT
    /end RECORD_LAYOUT

    /begin CHARACTERISTIC
      EncodedChar
      "Characteristic with encoding"
      VALUE
      0x1000
      RecordLayout_Value
      0
      CompuMethod_Identical
      0 100
      ENCODING "UTF8"
      MODEL_LINK "CharModel"
    /end CHARACTERISTIC

    /begin MEASUREMENT
      MeasOne
      "Measurement coverage"
      UBYTE
      CompuMethod_Identical
      1
      100
      0 255
      ECU_ADDRESS 0x2000
      ADDRESS_TYPE DIRECT
      MODEL_LINK "MeasModel"
    /end MEASUREMENT

    /begin INSTANCE
      InstOne
      "Instance coverage"
      MyStruct
      0x3000
      ADDRESS_TYPE PLONG
      /begin ANNOTATION
        ANNOTATION_LABEL "InstLabel"
        ANNOTATION_ORIGIN "InstOrigin"
        /begin ANNOTATION_TEXT
          "line one"
          "line two"
        /end ANNOTATION_TEXT
      /end ANNOTATION
      CALIBRATION_ACCESS CALIBRATION
      DISPLAY_IDENTIFIER InstDisplay
      ECU_ADDRESS_EXTENSION 4
      LAYOUT ROW_DIR
      MATRIX_DIM 2 3
      MAX_REFRESH 100 200
      MODEL_LINK "InstModel"
      /begin OVERWRITE
        OverOne
        1
        CONVERSION CompuMethod_Identical
        EXTENDED_LIMITS 0 10
        FORMAT "%5.1"
        INPUT_QUANTITY InputQty
        LIMITS 0 100
        MONOTONY MON_INCREASE
        PHYS_UNIT "bar"
      /end OVERWRITE
      READ_WRITE
      SYMBOL_LINK "InstSymbol" 16
    /end INSTANCE

    /begin BLOB
      MyBlob
      "Blob coverage"
      0x4000
      16
      ADDRESS_TYPE PBYTE
    /end BLOB

    /begin TYPEDEF_BLOB
      BlobType
      "Typedef blob coverage"
      64
      ADDRESS_TYPE PBYTE
    /end TYPEDEF_BLOB

    /begin TYPEDEF_CHARACTERISTIC
      TypedefChar
      "Typedef characteristic coverage"
      VALUE
      RecordLayout_Value
      0.5
      CompuMethod_Identical
      0 255
      /begin AXIS_DESCR
        STD_AXIS InputQty CompuMethod_Identical 10 0 100
      /end AXIS_DESCR
      BIT_MASK 1
      BYTE_ORDER MSB_LAST
      DISCRETE
      ENCODING "UTF8"
      EXTENDED_LIMITS 0 200
      FORMAT "%4.1"
      MATRIX_DIM 2 3
      NUMBER 7
      PHYS_UNIT "Nm"
      STEP_SIZE 0.5
    /end TYPEDEF_CHARACTERISTIC

    /begin TYPEDEF_MEASUREMENT
      TypedefMeas
      "Typedef measurement coverage"
      UBYTE
      CompuMethod_Identical
      1
      100
      0 255
      ADDRESS_TYPE DIRECT
      BIT_MASK 2
      /begin BIT_OPERATION
        LEFT_SHIFT 1
      /end BIT_OPERATION
      BYTE_ORDER MSB_LAST
      DISCRETE
      ERROR_MASK 3
      FORMAT "%3.0"
      LAYOUT COLUMN_DIR
      MATRIX_DIM 4
      PHYS_UNIT "V"
    /end TYPEDEF_MEASUREMENT

    /begin TYPEDEF_STRUCTURE
      MyStruct
      "Structure coverage"
      32
      ADDRESS_TYPE PLONG
      /begin STRUCTURE_COMPONENT
        CompType
        CompStruct
        4
        ADDRESS_TYPE PWORD
        LAYOUT ROW_DIR
        MATRIX_DIM 2 2
        SYMBOL_TYPE_LINK "CompSym"
      /end STRUCTURE_COMPONENT
      CONSISTENT_EXCHANGE
      SYMBOL_TYPE_LINK "StructSym"
    /end TYPEDEF_STRUCTURE

    /begin TYPEDEF_AXIS
      TypedefAxisX
      "Typedef axis coverage"
      InputQty
      RecordLayout_Value
      0.5
      CompuMethod_Identical
      10
      0 100
      BYTE_ORDER MSB_LAST
      FORMAT "%5.1"
      MONOTONY MON_INCREASE
      PHYS_UNIT "ms"
      STEP_SIZE 0.5
    /end TYPEDEF_AXIS
  /end MODULE
/end PROJECT
"""


def _extract_a2l_block(text: str, keyword: str) -> str:
    """Return the first /begin .. /end block for a keyword."""
    start = text.index(f"/begin {keyword}")
    end_marker = f"/end {keyword}"
    end = text.index(end_marker, start) + len(end_marker)
    return text[start:end]


def _assert_export_field_coverage_db(db):
    session = db.session

    char = session.query(model.Characteristic).filter_by(name="EncodedChar").first()
    assert char is not None
    assert char.encoding is not None
    assert char.encoding.encoding == "UTF8"
    assert char.model_link is not None
    assert char.model_link.link == "CharModel"

    meas = session.query(model.Measurement).filter_by(name="MeasOne").first()
    assert meas is not None
    assert meas.address_type is not None
    assert meas.address_type.addressType == "DIRECT"
    assert meas.model_link is not None
    assert meas.model_link.link == "MeasModel"

    inst = session.query(model.Instance).filter_by(name="InstOne").first()
    assert inst is not None
    assert inst.typedefName == "MyStruct"
    assert inst.address_type is not None
    assert inst.address_type.addressType == "PLONG"
    assert len(inst.annotation) == 1
    annotation = inst.annotation[0]
    assert annotation.annotation_label.label == "InstLabel"
    assert annotation.annotation_origin.origin == "InstOrigin"
    assert annotation.annotation_text.text == ["line one", "line two"]
    assert inst.calibration_access.type == "CALIBRATION"
    assert inst.display_identifier.display_name == "InstDisplay"
    assert inst.ecu_address_extension.extension == 4
    assert inst.layout.indexMode == "ROW_DIR"
    assert list(inst.matrix_dim.numbers) == [2, 3]
    assert inst.max_refresh.scalingUnit == 100
    assert inst.max_refresh.rate == 200
    assert inst.model_link.link == "InstModel"
    assert inst.read_write is True
    assert inst.symbol_link.symbolName == "InstSymbol"
    assert inst.symbol_link.offset == 16

    overwrite = inst.overwrite
    assert overwrite is not None
    assert overwrite.name == "OverOne"
    assert overwrite.axisNumber == 1
    assert overwrite.conversion.conversionMethod == "CompuMethod_Identical"
    assert overwrite.extended_limits.lowerLimit == 0.0
    assert overwrite.extended_limits.upperLimit == 10.0
    assert overwrite.format.formatString == "%5.1"
    assert overwrite.input_quantity.inputQuantity == "InputQty"
    assert overwrite.limits.lowerLimit == 0.0
    assert overwrite.limits.upperLimit == 100.0
    assert overwrite.monotony.monotony == "MON_INCREASE"
    assert overwrite.phys_unit.unit == "bar"

    blob = session.query(model.Blob).filter_by(name="MyBlob").first()
    assert blob is not None
    assert blob.size == 16
    assert blob.address_type is not None
    assert blob.address_type.addressType == "PBYTE"

    typedef_blob = session.query(model.TypedefBlob).filter_by(name="BlobType").first()
    assert typedef_blob is not None
    assert typedef_blob.size == 64
    assert typedef_blob.address_type is not None
    assert typedef_blob.address_type.addressType == "PBYTE"

    typedef_char = session.query(model.TypedefCharacteristic).filter_by(name="TypedefChar").first()
    assert typedef_char is not None
    assert len(typedef_char.axis_descr) == 1
    assert typedef_char.axis_descr[0].inputQuantity == "InputQty"
    assert typedef_char.bit_mask.mask == 1
    assert typedef_char.byte_order.byteOrder == "MSB_LAST"
    assert typedef_char.discrete is True
    assert typedef_char.encoding.encoding == "UTF8"
    assert typedef_char.extended_limits.lowerLimit == 0.0
    assert typedef_char.extended_limits.upperLimit == 200.0
    assert typedef_char.format.formatString == "%4.1"
    assert list(typedef_char.matrix_dim.numbers) == [2, 3]
    assert typedef_char.number.number == 7
    assert typedef_char.phys_unit.unit == "Nm"
    assert typedef_char.step_size.stepSize == 0.5

    typedef_meas = session.query(model.TypedefMeasurement).filter_by(name="TypedefMeas").first()
    assert typedef_meas is not None
    assert typedef_meas.address_type.addressType == "DIRECT"
    assert typedef_meas.bit_mask.mask == 2
    assert typedef_meas.bit_operation.left_shift.bitcount == 1
    assert typedef_meas.byte_order.byteOrder == "MSB_LAST"
    assert typedef_meas.discrete is True
    assert typedef_meas.error_mask.mask == 3
    assert typedef_meas.format.formatString == "%3.0"
    assert typedef_meas.layout.indexMode == "COLUMN_DIR"
    assert list(typedef_meas.matrix_dim.numbers) == [4]
    assert typedef_meas.phys_unit.unit == "V"

    typedef_struct = session.query(model.TypedefStructure).filter_by(name="MyStruct").first()
    assert typedef_struct is not None
    assert typedef_struct.address_type.addressType == "PLONG"
    assert typedef_struct.consistent_exchange is True
    assert len(typedef_struct.structure_component) == 1
    component = typedef_struct.structure_component[0]
    assert component.name == "CompType"
    assert component.typedefName == "CompStruct"
    assert component.addressOffset == 4
    assert component.address_type.addressType == "PWORD"
    assert component.layout.indexMode == "ROW_DIR"
    assert list(component.matrix_dim.numbers) == [2, 2]

    typedef_axis = session.query(model.TypedefAxis).filter_by(name="TypedefAxisX").first()
    assert typedef_axis is not None
    assert typedef_axis.byte_order.byteOrder == "MSB_LAST"
    assert typedef_axis.format.formatString == "%5.1"
    assert typedef_axis.monotony.monotony == "MON_INCREASE"
    assert typedef_axis.phys_unit.unit == "ms"
    assert typedef_axis.step_size.stepSize == 0.5


def _assert_export_field_coverage_text(text: str) -> None:
    char_block = _extract_a2l_block(text, "CHARACTERISTIC")
    assert "ENCODING" in char_block
    assert '"UTF8"' in char_block
    assert "MODEL_LINK" in char_block
    assert '"CharModel"' in char_block

    meas_block = _extract_a2l_block(text, "MEASUREMENT")
    assert "ADDRESS_TYPE" in meas_block
    assert "DIRECT" in meas_block
    assert "MODEL_LINK" in meas_block
    assert '"MeasModel"' in meas_block

    inst_block = _extract_a2l_block(text, "INSTANCE")
    assert "ADDRESS_TYPE" in inst_block
    assert "PLONG" in inst_block
    assert "/begin ANNOTATION" in inst_block
    assert "ANNOTATION_LABEL" in inst_block
    assert '"InstLabel"' in inst_block
    assert "ANNOTATION_ORIGIN" in inst_block
    assert '"InstOrigin"' in inst_block
    assert "/begin ANNOTATION_TEXT" in inst_block
    assert '"line one"' in inst_block
    assert '"line two"' in inst_block
    assert "CALIBRATION_ACCESS" in inst_block
    assert "CALIBRATION" in inst_block
    assert "DISPLAY_IDENTIFIER" in inst_block
    assert "InstDisplay" in inst_block
    assert "ECU_ADDRESS_EXTENSION" in inst_block
    assert "LAYOUT" in inst_block
    assert "ROW_DIR" in inst_block
    assert "MATRIX_DIM" in inst_block
    assert "2 3" in inst_block
    assert "MAX_REFRESH" in inst_block
    assert "100" in inst_block and "200" in inst_block
    assert "MODEL_LINK" in inst_block
    assert '"InstModel"' in inst_block
    assert "READ_WRITE" in inst_block
    assert "READ_ONLY" not in inst_block
    assert "SYMBOL_LINK" in inst_block
    assert '"InstSymbol"' in inst_block
    assert "16" in inst_block
    assert "/begin OVERWRITE" in inst_block
    assert "/end OVERWRITE" in inst_block

    overwrite_block = _extract_a2l_block(inst_block, "OVERWRITE")
    assert "OverOne" in overwrite_block
    assert "CONVERSION" in overwrite_block
    assert "CompuMethod_Identical" in overwrite_block
    assert "EXTENDED_LIMITS" in overwrite_block
    assert "FORMAT" in overwrite_block
    assert '"%5.1"' in overwrite_block
    assert "INPUT_QUANTITY" in overwrite_block
    assert "InputQty" in overwrite_block
    assert "LIMITS" in overwrite_block
    assert "MONOTONY" in overwrite_block
    assert "MON_INCREASE" in overwrite_block
    assert "PHYS_UNIT" in overwrite_block
    assert '"bar"' in overwrite_block


@pytest.mark.parametrize("export_target", ["template", "export_db"])
def test_export_field_coverage_roundtrip(parser, tmp_path, export_target):
    a2l_file = tmp_path / "export_field_coverage.a2l"
    a2l_file.write_text(EXPORT_FIELD_COVERAGE_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_export_field_coverage_db(db)

    if export_target == "template":
        exported = _render_a2l(db.session, encoding="latin-1")
        exported_path = tmp_path / "coverage_rendered.a2l"
        exported_path.write_text(exported, encoding="latin-1")
    else:
        exported_path = tmp_path / "coverage_export_db.a2l"
        a2l_exporter.export_db(db, exported_path)
        exported = exported_path.read_text(encoding="utf-8")

    _assert_export_field_coverage_text(exported)

    db_rt = parser.parse(str(exported_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_export_field_coverage_db(db_rt)


def _by_name(items, name):
    matches = [item for item in items if item.get("name") == name]
    assert len(matches) == 1
    return matches[0]


def test_json_exporter_field_coverage(parser, tmp_path):
    a2l_file = tmp_path / "json_field_coverage.a2l"
    a2l_file.write_text(EXPORT_FIELD_COVERAGE_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    session = db.session

    # Populate the symbol links explicitly: parsing currently drops SYMBOL_TYPE_LINK.
    typedef_struct = session.query(model.TypedefStructure).filter_by(name="MyStruct").one()
    component = typedef_struct.structure_component[0]
    struct_symbol = model.SymbolTypeLink(link="StructSym")
    component_symbol = model.SymbolTypeLink(link="CompSym")
    session.add_all([struct_symbol, component_symbol])
    typedef_struct.symbol_link = struct_symbol
    component.symbol_link = component_symbol
    session.flush()

    data = json_exporter.project_to_dict(db)
    json.dumps(data)  # output must stay JSON serializable
    module = data["modules"][0]

    char_dict = _by_name(module["characteristic"], "EncodedChar")
    assert char_dict["encoding"] == "UTF8"
    assert char_dict["model_link"] == "CharModel"

    meas_dict = _by_name(module["measurement"], "MeasOne")
    assert meas_dict["address_type"] == "DIRECT"
    assert meas_dict["model_link"] == "MeasModel"

    inst_dict = _by_name(module["instance"], "InstOne")
    assert inst_dict["typedefName"] == "MyStruct"
    assert inst_dict["address_type"] == "PLONG"
    assert inst_dict["annotation"] == [{"label": "InstLabel", "origin": "InstOrigin", "text_lines": ["line one", "line two"]}]
    assert inst_dict["calibration_access"] == "CALIBRATION"
    assert inst_dict["display_identifier"] == "InstDisplay"
    assert inst_dict["ecu_address_extension"] == 4
    assert inst_dict["layout"] == "ROW_DIR"
    assert inst_dict["matrix_dim"] == [2, 3]
    assert inst_dict["max_refresh"] == {"scalingUnit": 100, "rate": 200}
    assert inst_dict["model_link"] == "InstModel"
    assert inst_dict["overwrite"] == {
        "name": "OverOne",
        "axisNumber": 1,
        "conversion": "CompuMethod_Identical",
        "extended_limits": {"lowerLimit": 0.0, "upperLimit": 10.0},
        "format": "%5.1",
        "input_quantity": "InputQty",
        "limits": {"lowerLimit": 0.0, "upperLimit": 100.0},
        "monotony": "MON_INCREASE",
        "phys_unit": "bar",
    }
    assert inst_dict["read_write"] is True
    assert inst_dict["symbol_link"] == {"symbolName": "InstSymbol", "offset": 16}
    assert "read_only" not in inst_dict
    assert "number" not in inst_dict

    blob_dict = _by_name(module["blob"], "MyBlob")
    assert blob_dict["length"] == 16
    assert blob_dict["address_type"] == "PBYTE"

    assert module["typedef_blob"] == [
        {
            "name": "BlobType",
            "longIdentifier": "Typedef blob coverage",
            "size": 64,
            "address_type": "PBYTE",
        }
    ]

    tc_dict = _by_name(module["typedef_characteristic"], "TypedefChar")
    assert tc_dict["axis_descr"] == [
        {
            "attribute": "STD_AXIS",
            "inputQuantity": "InputQty",
            "conversion": "CompuMethod_Identical",
            "maxAxisPoints": 10,
            "lowerLimit": 0.0,
            "upperLimit": 100.0,
            "annotation": [],
            "axis_pts_ref": None,
            "byte_order": None,
            "curve_axis_ref": None,
            "deposit": None,
            "extended_limits": None,
            "fix_axis_par": None,
            "fix_axis_par_dist": None,
            "fix_axis_par_list": None,
            "format": None,
            "max_grad": None,
            "monotony": None,
            "phys_unit": None,
            "read_only": False,
            "step_size": None,
        }
    ]
    assert tc_dict["bit_mask"] == 1
    assert tc_dict["byte_order"] == "MSB_LAST"
    assert tc_dict["discrete"] is True
    assert tc_dict["encoding"] == "UTF8"
    assert tc_dict["extended_limits"] == {"lowerLimit": 0.0, "upperLimit": 200.0}
    assert tc_dict["format"] == "%4.1"
    assert tc_dict["matrix_dim"] == [2, 3]
    assert tc_dict["number"] == 7
    assert tc_dict["phys_unit"] == "Nm"
    assert tc_dict["step_size"] == 0.5

    tm_dict = _by_name(module["typedef_measurement"], "TypedefMeas")
    assert tm_dict["address_type"] == "DIRECT"
    assert tm_dict["bit_mask"] == 2
    assert tm_dict["bit_operation"] == {"left_shift": {"bitcount": 1}}
    assert tm_dict["byte_order"] == "MSB_LAST"
    assert tm_dict["discrete"] is True
    assert tm_dict["error_mask"] == 3
    assert tm_dict["format"] == "%3.0"
    assert tm_dict["layout"] == "COLUMN_DIR"
    assert tm_dict["matrix_dim"] == [4]
    assert tm_dict["phys_unit"] == "V"

    ts_dict = _by_name(module["typedef_structure"], "MyStruct")
    assert ts_dict["address_type"] == "PLONG"
    assert ts_dict["consistent_exchange"] is True
    assert ts_dict["symbol_type_link"] == "StructSym"
    assert ts_dict["structure_component"] == [
        {
            "name": "CompType",
            "typedefName": "CompStruct",
            "addressOffset": 4,
            "address_type": "PWORD",
            "layout": "ROW_DIR",
            "matrix_dim": [2, 2],
            "symbol_type_link": "CompSym",
        }
    ]

    ta_dict = _by_name(module["typedef_axis"], "TypedefAxisX")
    assert ta_dict["byte_order"] == "MSB_LAST"
    assert ta_dict["format"] == "%5.1"
    assert ta_dict["monotony"] == "MON_INCREASE"
    assert ta_dict["phys_unit"] == "ms"
    assert ta_dict["step_size"] == 0.5

    # The inspect wrapper must forward the session for nested AXIS_DESCR output.
    from pya2l.api.inspect import TypedefCharacteristic

    inspect_dict = TypedefCharacteristic(session, name="TypedefChar").to_dict()
    assert inspect_dict == tc_dict


MINIMAL_INSTANCE_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT MinimalInstProject "Minimal Instance"
  /begin MODULE MinimalInstModule "Minimal Instance Module"
    /begin INSTANCE
      BareInst
      "Instance without optional elements"
      MyTypedef
      0x100
    /end INSTANCE
  /end MODULE
/end PROJECT
"""


def test_instance_optional_elements_absent(parser, tmp_path):
    a2l_file = tmp_path / "minimal_instance.a2l"
    a2l_file.write_text(MINIMAL_INSTANCE_A2L, encoding="latin-1")

    db = parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")
    inst = db.session.query(model.Instance).filter_by(name="BareInst").one()
    assert inst.typedefName == "MyTypedef"
    assert inst.overwrite is None
    assert inst.layout is None
    assert inst.read_write is False

    rendered = _render_a2l(db.session, encoding="latin-1")
    assert "OVERWRITE" not in rendered
    assert "READ_WRITE" not in rendered
    rendered_path = tmp_path / "minimal_instance_rendered.a2l"
    rendered_path.write_text(rendered, encoding="latin-1")
    db_rendered = parser.parse(str(rendered_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    assert db_rendered.session.query(model.Instance).filter_by(name="BareInst").one().overwrite is None

    exported_path = tmp_path / "minimal_instance_export_db.a2l"
    a2l_exporter.export_db(db, exported_path)
    exported = exported_path.read_text(encoding="utf-8")
    assert "OVERWRITE" not in exported
    assert "READ_WRITE" not in exported

    data = json_exporter.project_to_dict(db)
    inst_dict = _by_name(data["modules"][0]["instance"], "BareInst")
    assert inst_dict["typedefName"] == "MyTypedef"
    assert inst_dict["overwrite"] is None
    assert inst_dict["layout"] is None
    assert inst_dict["address_type"] is None
    assert inst_dict["read_write"] is False
