import json

import pytest

from pya2l import _render_a2l, model
from pya2l.a2lparser import A2LParser
from pya2l.imex import a2l_exporter, json_exporter

FULL_OPTIONAL_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT OptionalProject "Optional coverage"
  /begin MODULE OptionalModule "Optional coverage module"
    /begin MOD_COMMON "mod common comment"
      ALIGNMENT_BYTE 2
      BYTE_ORDER MSB_LAST
      DATA_SIZE 4
      DEPOSIT ABSOLUTE
      S_REC_LAYOUT MyRecLayout
    /end MOD_COMMON

    /begin RECORD_LAYOUT MyRecLayout
      FNC_VALUES 1 UBYTE COLUMN_DIR DIRECT
    /end RECORD_LAYOUT

    /begin TYPEDEF_CHARACTERISTIC
      AxisChar
      "Char with full axis description"
      VALUE
      MyRecLayout
      0.5
      CompuMethod_Identical
      0.0
      100.0
      /begin AXIS_DESCR
        COM_AXIS InputQty CompuMethod_Identical 8 0.0 100.0
        AXIS_PTS_REF MyAxisPts
        BYTE_ORDER MSB_LAST
        CURVE_AXIS_REF MyCurveAxis
        DEPOSIT ABSOLUTE
        EXTENDED_LIMITS 0.0 200.0
        FIX_AXIS_PAR 1 2 3
        FIX_AXIS_PAR_DIST 4 5 6
        /begin FIX_AXIS_PAR_LIST
          1.5 2.5 3.5
        /end FIX_AXIS_PAR_LIST
        FORMAT "%5.1"
        MAX_GRAD 12.5
        MONOTONY MON_INCREASE
        PHYS_UNIT "Nm"
        READ_ONLY
        STEP_SIZE 0.5
      /end AXIS_DESCR
    /end TYPEDEF_CHARACTERISTIC

    /begin TYPEDEF_CHARACTERISTIC
      AxisCharMin
      "Char with minimal axis description"
      VALUE
      MyRecLayout
      0.5
      CompuMethod_Identical
      0.0
      100.0
      /begin AXIS_DESCR
        STD_AXIS InputQty CompuMethod_Identical 4 0.0 50.0
      /end AXIS_DESCR
    /end TYPEDEF_CHARACTERISTIC

    /begin FUNCTION FuncWithAr "Function with AR component"
      /begin AR_COMPONENT
        "COMPU_METHOD"
        AR_PROTOTYPE_OF "MyPrototype"
      /end AR_COMPONENT
    /end FUNCTION

    /begin FUNCTION FuncPlain "Function without AR component"
    /end FUNCTION

    /begin BLOB
      MyBlobWithIfData
      "Blob with IF_DATA"
      0x4000
      16
      ADDRESS_TYPE PBYTE
      /begin IF_DATA XCP
        /begin PROTOCOL_LAYER
          0x100
        /end PROTOCOL_LAYER
      /end IF_DATA
    /end BLOB

    /begin BLOB
      MyBlobPlain
      "Blob without IF_DATA"
      0x5000
      8
    /end BLOB

    /begin TRANSFORMER
      MyTransformer
      "1.0"
      "transf32.dll"
      "transf64.dll"
      500
      ON_CHANGE
      MyInverseTransformer
      /begin TRANSFORMER_IN_OBJECTS
        InObj1 InObj2
      /end TRANSFORMER_IN_OBJECTS
      /begin TRANSFORMER_OUT_OBJECTS
        OutObj1
      /end TRANSFORMER_OUT_OBJECTS
    /end TRANSFORMER
  /end MODULE
/end PROJECT
"""

MINIMAL_OPTIONAL_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT MinimalOptionalProject "Minimal optional coverage"
  /begin MODULE MinimalOptionalModule "Minimal optional module"
    /begin MOD_COMMON "minimal comment"
    /end MOD_COMMON

    /begin FUNCTION MinFunction "Minimal function"
    /end FUNCTION

    /begin BLOB
      MinBlob
      "Minimal blob"
      0x100
      4
    /end BLOB
  /end MODULE
/end PROJECT
"""

FULL_AXIS_DESCR_DICT = {
    "attribute": "COM_AXIS",
    "inputQuantity": "InputQty",
    "conversion": "CompuMethod_Identical",
    "maxAxisPoints": 8,
    "lowerLimit": 0.0,
    "upperLimit": 100.0,
    "annotation": [],
    "axis_pts_ref": "MyAxisPts",
    "byte_order": "MSB_LAST",
    "curve_axis_ref": "MyCurveAxis",
    "deposit": "ABSOLUTE",
    "extended_limits": {"lowerLimit": 0.0, "upperLimit": 200.0},
    "fix_axis_par": {"offset": 1, "shift": 2, "numberapo": 3},
    "fix_axis_par_dist": {"offset": 4, "distance": 5, "numberapo": 6},
    "fix_axis_par_list": [1.5, 2.5, 3.5],
    "format": "%5.1",
    "max_grad": 12.5,
    "monotony": "MON_INCREASE",
    "phys_unit": "Nm",
    "read_only": True,
    "step_size": 0.5,
}

MINIMAL_AXIS_DESCR_DICT = {
    "attribute": "STD_AXIS",
    "inputQuantity": "InputQty",
    "conversion": "CompuMethod_Identical",
    "maxAxisPoints": 4,
    "lowerLimit": 0.0,
    "upperLimit": 50.0,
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


@pytest.fixture
def parser():
    return A2LParser()


def _parse_text(parser, tmp_path, name, text):
    a2l_file = tmp_path / name
    # Force LF newlines so raw IF_DATA comparisons stay stable on Windows.
    a2l_file.write_text(text, encoding="latin-1", newline="\n")
    return parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")


def _by_name(items, name):
    matches = [item for item in items if item.get("name") == name]
    assert len(matches) == 1
    return matches[0]


def _export_and_reparse(parser, db, tmp_path, name):
    exported_path = tmp_path / name
    a2l_exporter.export_db(db, exported_path)
    return parser.parse(str(exported_path), in_memory=True, progress_bar=False, loglevel="ERROR"), exported_path.read_text(
        encoding="utf-8"
    )


def _render_and_reparse(parser, db, tmp_path, name):
    rendered = _render_a2l(db.session, encoding="latin-1")
    rendered_path = tmp_path / name
    # Force LF newlines so raw IF_DATA comparisons stay stable on Windows.
    rendered_path.write_text(rendered, encoding="latin-1", newline="\n")
    return parser.parse(str(rendered_path), in_memory=True, progress_bar=False, loglevel="ERROR"), rendered


def test_mod_common_optional_fields_export_and_json(parser, tmp_path):
    db = _parse_text(parser, tmp_path, "mod_common_full.a2l", FULL_OPTIONAL_A2L)

    data = json_exporter.project_to_dict(db)
    json.dumps(data)
    module = data["modules"][0]
    assert module["mod_common"] == {
        "comment": "mod common comment",
        "alignment_byte": 2,
        "byte_order": "MSB_LAST",
        "data_size": 4,
        "deposit": "ABSOLUTE",
        "s_rec_layout": "MyRecLayout",
    }

    rendered_db, rendered = _render_and_reparse(parser, db, tmp_path, "mod_common_rendered.a2l")
    assert "S_REC_LAYOUT" in rendered
    rendered_mc = rendered_db.session.query(model.ModCommon).one()
    assert rendered_mc.deposit.mode == "ABSOLUTE"
    assert rendered_mc.s_rec_layout.name == "MyRecLayout"

    exported_db, exported = _export_and_reparse(parser, db, tmp_path, "mod_common_exported.a2l")
    assert "S_REC_LAYOUT" in exported
    assert "MyRecLayout" in exported
    exported_mc = exported_db.session.query(model.ModCommon).one()
    assert exported_mc.deposit.mode == "ABSOLUTE"
    assert exported_mc.s_rec_layout.name == "MyRecLayout"
    exported_module = json_exporter.project_to_dict(exported_db)["modules"][0]
    assert exported_module["mod_common"] == module["mod_common"]


def test_mod_common_minimal_optional_fields_absent(parser, tmp_path):
    db = _parse_text(parser, tmp_path, "mod_common_min.a2l", MINIMAL_OPTIONAL_A2L)
    module = json_exporter.project_to_dict(db)["modules"][0]
    assert module["mod_common"] == {
        "comment": "minimal comment",
        "byte_order": None,
        "data_size": None,
        "deposit": None,
        "s_rec_layout": None,
    }


def test_axis_descr_optional_fields_json_and_roundtrip(parser, tmp_path):
    db = _parse_text(parser, tmp_path, "axis_full.a2l", FULL_OPTIONAL_A2L)

    data = json_exporter.project_to_dict(db)
    json.dumps(data)
    module = data["modules"][0]
    full_char = _by_name(module["typedef_characteristic"], "AxisChar")
    minimal_char = _by_name(module["typedef_characteristic"], "AxisCharMin")
    assert full_char["axis_descr"] == [FULL_AXIS_DESCR_DICT]
    assert minimal_char["axis_descr"] == [MINIMAL_AXIS_DESCR_DICT]

    rendered_db, rendered = _render_and_reparse(parser, db, tmp_path, "axis_rendered.a2l")
    for token in (
        "CURVE_AXIS_REF",
        "FIX_AXIS_PAR",
        "FIX_AXIS_PAR_DIST",
        "FIX_AXIS_PAR_LIST",
        "MAX_GRAD",
        "READ_ONLY",
    ):
        assert token in rendered
    rendered_module = json_exporter.project_to_dict(rendered_db)["modules"][0]
    assert _by_name(rendered_module["typedef_characteristic"], "AxisChar")["axis_descr"] == [FULL_AXIS_DESCR_DICT]
    assert _by_name(rendered_module["typedef_characteristic"], "AxisCharMin")["axis_descr"] == [MINIMAL_AXIS_DESCR_DICT]

    exported_db, _ = _export_and_reparse(parser, db, tmp_path, "axis_exported.a2l")
    exported_module = json_exporter.project_to_dict(exported_db)["modules"][0]
    assert _by_name(exported_module["typedef_characteristic"], "AxisChar")["axis_descr"] == [FULL_AXIS_DESCR_DICT]
    assert _by_name(exported_module["typedef_characteristic"], "AxisCharMin")["axis_descr"] == [MINIMAL_AXIS_DESCR_DICT]


def test_function_ar_component_json_and_roundtrip(parser, tmp_path):
    db = _parse_text(parser, tmp_path, "function_ar.a2l", FULL_OPTIONAL_A2L)

    module = json_exporter.project_to_dict(db)["modules"][0]
    with_ar = _by_name(module["function"], "FuncWithAr")
    plain = _by_name(module["function"], "FuncPlain")
    assert with_ar["ar_component"] == {"component_type": "COMPU_METHOD", "ar_prototype_of": "MyPrototype"}
    assert plain["ar_component"] is None

    rendered_db, rendered = _render_and_reparse(parser, db, tmp_path, "function_rendered.a2l")
    assert "/begin AR_COMPONENT" in rendered
    assert "AR_PROTOTYPE_OF" in rendered
    rendered_fn = rendered_db.session.query(model.Function).filter_by(name="FuncWithAr").one()
    assert rendered_fn.ar_component.component_type == "COMPU_METHOD"
    assert rendered_fn.ar_component.ar_prototype_of.name == "MyPrototype"

    exported_db, exported = _export_and_reparse(parser, db, tmp_path, "function_exported.a2l")
    assert "/begin AR_COMPONENT" in exported
    assert "AR_PROTOTYPE_OF" in exported
    exported_module = json_exporter.project_to_dict(exported_db)["modules"][0]
    assert _by_name(exported_module["function"], "FuncWithAr")["ar_component"] == with_ar["ar_component"]
    assert _by_name(exported_module["function"], "FuncPlain")["ar_component"] is None


def test_blob_if_data_json_and_roundtrip(parser, tmp_path):
    db = _parse_text(parser, tmp_path, "blob_ifdata.a2l", FULL_OPTIONAL_A2L)
    db.session.setup_ifdata_parser(loglevel="ERROR")

    module = json_exporter.project_to_dict(db)["modules"][0]
    with_ifdata = _by_name(module["blob"], "MyBlobWithIfData")
    plain = _by_name(module["blob"], "MyBlobPlain")
    expected_raw = (
        "/begin IF_DATA XCP\n"
        "        /begin PROTOCOL_LAYER\n"
        "          0x100\n"
        "        /end PROTOCOL_LAYER\n"
        "      /end IF_DATA"
    )
    assert with_ifdata["if_data_raw"] == [expected_raw]
    assert with_ifdata["if_data_parsed"] == [{}]
    assert plain["if_data_raw"] == []
    assert plain["if_data_parsed"] == []

    rendered_db, rendered = _render_and_reparse(parser, db, tmp_path, "blob_rendered.a2l")
    assert "IF_DATA XCP" in rendered
    rendered_module = json_exporter.project_to_dict(rendered_db)["modules"][0]
    assert _by_name(rendered_module["blob"], "MyBlobWithIfData")["if_data_raw"] == with_ifdata["if_data_raw"]
    assert _by_name(rendered_module["blob"], "MyBlobPlain")["if_data_raw"] == []

    exported_db, exported = _export_and_reparse(parser, db, tmp_path, "blob_exported.a2l")
    assert "IF_DATA XCP" in exported
    exported_module = json_exporter.project_to_dict(exported_db)["modules"][0]
    assert _by_name(exported_module["blob"], "MyBlobWithIfData")["if_data_raw"] == with_ifdata["if_data_raw"]
    assert _by_name(exported_module["blob"], "MyBlobPlain")["if_data_raw"] == []


def test_blob_without_if_data_uses_empty_lists(parser, tmp_path):
    db = _parse_text(parser, tmp_path, "blob_min.a2l", MINIMAL_OPTIONAL_A2L)
    module = json_exporter.project_to_dict(db)["modules"][0]
    blob = _by_name(module["blob"], "MinBlob")
    assert blob["if_data_raw"] == []
    assert blob["if_data_parsed"] == []
    assert module["function"][0]["ar_component"] is None


def test_transformer_json_uses_model_field_names(parser, tmp_path):
    db = _parse_text(parser, tmp_path, "transformer.a2l", FULL_OPTIONAL_A2L)

    module = json_exporter.project_to_dict(db)["modules"][0]
    expected = {
        "name": "MyTransformer",
        "version": "1.0",
        "executable32": "transf32.dll",
        "executable64": "transf64.dll",
        "timeout": 500,
        "trigger": "ON_CHANGE",
        "inverseTransformer": "MyInverseTransformer",
        "transformer_in_objects": ["InObj1", "InObj2"],
        "transformer_out_objects": ["OutObj1"],
    }
    assert module["transformer"] == [expected]
    assert set(module["transformer"][0]) == set(expected)
    assert "dllname32" not in module["transformer"][0]
    assert "dllname64" not in module["transformer"][0]
    assert "reverse" not in module["transformer"][0]

    rendered_db, _ = _render_and_reparse(parser, db, tmp_path, "transformer_rendered.a2l")
    rendered_module = json_exporter.project_to_dict(rendered_db)["modules"][0]
    assert rendered_module["transformer"] == [expected]

    exported_db, _ = _export_and_reparse(parser, db, tmp_path, "transformer_exported.a2l")
    exported_module = json_exporter.project_to_dict(exported_db)["modules"][0]
    assert exported_module["transformer"] == [expected]
