"""Tests for A2L export of repeated-parameter blocks and VARIANT_CODING fields."""

import gc
import json

import pytest

from pya2l import _render_a2l, model
from pya2l.a2lparser import A2LParser
from pya2l.imex import a2l_exporter, json_exporter

LIST_BLOCKS_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT ListBlocksProject "List blocks roundtrip"
  /begin MODULE ListBlocksModule "List blocks module"
    /begin MOD_PAR ""
      /begin CALIBRATION_METHOD "Calibration method" 1
        /begin CALIBRATION_HANDLE 1 2 3
          CALIBRATION_HANDLE_TEXT "segment one"
        /end CALIBRATION_HANDLE
        /begin CALIBRATION_HANDLE 7
          CALIBRATION_HANDLE_TEXT "segment two"
        /end CALIBRATION_HANDLE
      /end CALIBRATION_METHOD
    /end MOD_PAR

    /begin USER_RIGHTS LEVEL1
      READ_ONLY
      /begin REF_GROUP GRP1 GRP2 GRP3
      /end REF_GROUP
      /begin REF_GROUP GRP4
      /end REF_GROUP
    /end USER_RIGHTS

    /begin VARIANT_CODING
      /begin VAR_CHARACTERISTIC VCH1 Crit1 Crit2
        /begin VAR_ADDRESS 0x100 0x200
        /end VAR_ADDRESS
      /end VAR_CHARACTERISTIC
      /begin VAR_CRITERION Crit1 "Criterion one" ValA ValB
        VAR_MEASUREMENT Meas1
        VAR_SELECTION_CHARACTERISTIC SelChar
      /end VAR_CRITERION
      /begin VAR_CRITERION Crit2 "Criterion two" ValX
      /end VAR_CRITERION
      /begin VAR_FORBIDDEN_COMB Crit1 ValA Crit2 ValX
      /end VAR_FORBIDDEN_COMB
      /begin VAR_FORBIDDEN_COMB Crit2 ValB
      /end VAR_FORBIDDEN_COMB
      VAR_NAMING ALPHA
      VAR_SEPARATOR "."
    /end VARIANT_CODING
  /end MODULE
/end PROJECT
"""

MINIMAL_VARIANT_CODING_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT MinimalVariantProject "Minimal variant coding"
  /begin MODULE MinimalVariantModule "Minimal variant coding module"
    /begin VARIANT_CODING
      /begin VAR_CHARACTERISTIC VCH1 Crit1
      /end VAR_CHARACTERISTIC
      /begin VAR_CRITERION Crit1 "Only criterion" ValA
      /end VAR_CRITERION
    /end VARIANT_CODING
  /end MODULE
/end PROJECT
"""


@pytest.fixture
def parser():
    p = A2LParser()
    dbs: list = []
    orig_parse = p.parse

    def tracked_parse(*args, **kwargs):
        db = orig_parse(*args, **kwargs)
        dbs.append(db)
        return db

    p.parse = tracked_parse
    yield p
    for db in dbs:
        try:
            if not db._closed:
                db.close()
        except Exception:  # noqa: BLE001, S110  # nosec B110
            pass
    gc.collect()


def _parse_text(parser, tmp_path, text, name):
    a2l_file = tmp_path / name
    a2l_file.write_text(text, encoding="latin-1")
    return parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")


def _assert_export_list_state(session):
    method = session.query(model.CalibrationMethod).one()
    assert len(method.calibration_handle) == 2
    handles = {
        tuple(h.handle): h.calibration_handle_text.text if h.calibration_handle_text else None
        for h in method.calibration_handle
    }
    assert handles == {
        (1, 2, 3): "segment one",
        (7,): "segment two",
    }

    user_rights = session.query(model.UserRights).one()
    assert user_rights.userLevelId == "LEVEL1"
    assert user_rights.read_only is True
    assert len(user_rights.ref_group) == 2
    groups = {tuple(g.identifier) for g in user_rights.ref_group}
    assert groups == {
        ("GRP1", "GRP2", "GRP3"),
        ("GRP4",),
    }

    vc = session.query(model.VariantCoding).one()
    assert len(vc.var_characteristic) == 1
    var_char = vc.var_characteristic[0]
    assert var_char.name == "VCH1"
    assert list(var_char.criterionName) == ["Crit1", "Crit2"]
    assert list(var_char.var_address.address) == [0x100, 0x200]

    assert len(vc.var_criterion) == 2
    criteria = {c.name: c for c in vc.var_criterion}
    assert set(criteria) == {"Crit1", "Crit2"}
    crit1 = criteria["Crit1"]
    assert crit1.longIdentifier == "Criterion one"
    assert list(crit1.value) == ["ValA", "ValB"]
    assert crit1.var_measurement.name == "Meas1"
    assert crit1.var_selection_characteristic.name == "SelChar"
    crit2 = criteria["Crit2"]
    assert crit2.longIdentifier == "Criterion two"
    assert list(crit2.value) == ["ValX"]
    assert crit2.var_measurement is None
    assert crit2.var_selection_characteristic is None

    assert len(vc.var_forbidden_comb) == 2
    combos = {
        tuple((p.criterionName, p.criterionValue) for p in comb.pairs) for comb in vc.var_forbidden_comb
    }
    assert combos == {
        (("Crit1", "ValA"), ("Crit2", "ValX")),
        (("Crit2", "ValB"),),
    }
    assert session.query(model.VarForbiddedCombPair).count() == 3
    assert vc.var_naming.tag == "ALPHA"
    assert vc.var_separator.separator == "."


def _assert_no_list_repr(text):
    assert "MULTIPLE" not in text
    assert "['" not in text
    assert "[1, 2, 3]" not in text
    assert "[0x100" not in text


def test_render_roundtrip_export_list_blocks(parser, tmp_path):
    db = _parse_text(parser, tmp_path, LIST_BLOCKS_A2L, "list_blocks.a2l")
    session = db.session
    _assert_export_list_state(session)

    rendered = _render_a2l(session, encoding="latin-1")
    _assert_no_list_repr(rendered)
    assert "1 2 3  /* handle */" in rendered
    assert "GRP1 GRP2 GRP3  /* identifier */" in rendered
    assert "Crit1 Crit2  /* criterionName */" in rendered
    assert "ValA ValB  /* value */" in rendered
    assert "Crit1 ValA Crit2 ValX  /* pairs */" in rendered
    assert "VAR_NAMING" in rendered
    assert "VAR_SEPARATOR" in rendered

    rendered_path = tmp_path / "list_blocks_rendered.a2l"
    rendered_path.write_text(rendered, encoding="latin-1")
    db_rt = parser.parse(str(rendered_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_export_list_state(db_rt.session)


def test_export_db_roundtrip_export_list_blocks(parser, tmp_path):
    db = _parse_text(parser, tmp_path, LIST_BLOCKS_A2L, "list_blocks_db.a2l")
    session = db.session
    _assert_export_list_state(session)

    exported_path = tmp_path / "list_blocks_exported.a2l"
    a2l_exporter.export_db(db, exported_path)
    exported = exported_path.read_text(encoding="utf-8")
    _assert_no_list_repr(exported)
    assert "1 2 3" in exported
    assert "GRP1 GRP2 GRP3" in exported
    assert "Crit1 Crit2  /* criterionName */" in exported
    assert "ValA ValB  /* value */" in exported
    assert "Crit1 ValA Crit2 ValX" in exported
    assert "VAR_NAMING" in exported
    assert "VAR_SEPARATOR" in exported

    db_exp = parser.parse(str(exported_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_export_list_state(db_exp.session)


def test_variant_coding_json_includes_all_fields(parser, tmp_path):
    db = _parse_text(parser, tmp_path, LIST_BLOCKS_A2L, "list_blocks_json.a2l")
    data = json_exporter.project_to_dict(db)
    json.dumps(data)

    module = data["modules"][0]
    vc = module["variant_coding"]
    assert vc["var_characteristic"] == [
        {
            "name": "VCH1",
            "criterionName": ["Crit1", "Crit2"],
            "var_address": [256, 512],
        }
    ]

    criteria = {c["name"]: c for c in vc["var_criterion"]}
    assert criteria == {
        "Crit1": {
            "name": "Crit1",
            "longIdentifier": "Criterion one",
            "value": ["ValA", "ValB"],
            "var_measurement": "Meas1",
            "var_selection_characteristic": "SelChar",
        },
        "Crit2": {
            "name": "Crit2",
            "longIdentifier": "Criterion two",
            "value": ["ValX"],
            "var_measurement": None,
            "var_selection_characteristic": None,
        },
    }

    combos = [
        [(pair["criterionName"], pair["criterionValue"]) for pair in comb["pairs"]]
        for comb in vc["var_forbidden_comb"]
    ]
    assert sorted(combos) == sorted(
        [
            [("Crit1", "ValA"), ("Crit2", "ValX")],
            [("Crit2", "ValB")],
        ]
    )
    assert vc["var_naming"] == "ALPHA"
    assert vc["var_separator"] == "."


def test_optional_variant_coding_fields_absent(parser, tmp_path):
    db = _parse_text(parser, tmp_path, MINIMAL_VARIANT_CODING_A2L, "minimal_variant.a2l")
    session = db.session

    rendered = _render_a2l(session, encoding="latin-1")
    assert "VAR_FORBIDDEN_COMB" not in rendered
    assert "VAR_NAMING" not in rendered
    assert "VAR_SEPARATOR" not in rendered
    rendered_path = tmp_path / "minimal_variant_rendered.a2l"
    rendered_path.write_text(rendered, encoding="latin-1")
    db_rt = parser.parse(str(rendered_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    vc_rt = db_rt.session.query(model.VariantCoding).one()
    assert len(vc_rt.var_forbidden_comb) == 0
    assert vc_rt.var_naming is None
    assert vc_rt.var_separator is None

    exported_path = tmp_path / "minimal_variant_exported.a2l"
    a2l_exporter.export_db(db, exported_path)
    exported = exported_path.read_text(encoding="utf-8")
    assert "VAR_FORBIDDEN_COMB" not in exported
    assert "VAR_NAMING" not in exported
    assert "VAR_SEPARATOR" not in exported
    db_exp = parser.parse(str(exported_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    vc_exp = db_exp.session.query(model.VariantCoding).one()
    assert len(vc_exp.var_forbidden_comb) == 0
    assert vc_exp.var_naming is None
    assert vc_exp.var_separator is None

    data = json_exporter.project_to_dict(db)
    vc_json = data["modules"][0]["variant_coding"]
    assert vc_json["var_forbidden_comb"] == []
    assert vc_json["var_naming"] is None
    assert vc_json["var_separator"] is None
