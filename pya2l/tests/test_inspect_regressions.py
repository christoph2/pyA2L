"""Regression tests for inspect attribute access on MODEL_LINK and STRUCTURE_COMPONENT."""

import gc

import pytest

from pya2l.a2lparser import A2LParser
from pya2l.api.inspect import Measurement, StructureComponent, TypedefStructure

INSPECT_REGRESSION_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT InspectRegressionProject "Inspect regression tests"
  /begin MODULE InspectRegressionModule "Inspect regression module"
    /begin COMPU_METHOD CM "" IDENTICAL "%6.3" ""
    /end COMPU_METHOD
    /begin MEASUREMENT MeasWithModelLink "" UBYTE CM 1 100 0 100
      MODEL_LINK "MyModel"
    /end MEASUREMENT
    /begin MEASUREMENT MeasWithoutModelLink "" UBYTE CM 1 100 0 100
    /end MEASUREMENT
    /begin TYPEDEF_STRUCTURE
      MyStruct
      "Structure with components"
      64
      /begin STRUCTURE_COMPONENT
        CompBoth
        MyStruct
        0
        ADDRESS_TYPE PLONG
        LAYOUT ROW_DIR
      /end STRUCTURE_COMPONENT
      /begin STRUCTURE_COMPONENT
        CompLayoutOnly
        MyStruct
        4
        LAYOUT COLUMN_DIR
      /end STRUCTURE_COMPONENT
      /begin STRUCTURE_COMPONENT
        CompMinimal
        MyStruct
        8
      /end STRUCTURE_COMPONENT
    /end TYPEDEF_STRUCTURE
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


def _parse(parser, tmp_path):
    a2l_file = tmp_path / "inspect_regression.a2l"
    a2l_file.write_text(INSPECT_REGRESSION_A2L, encoding="latin-1")
    return parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")


def test_measurement_inspect_model_link(parser, tmp_path):
    db = _parse(parser, tmp_path)
    session = db.session

    with_link = Measurement(session, "MeasWithModelLink")
    assert with_link.modelLink == "MyModel"

    without_link = Measurement(session, "MeasWithoutModelLink")
    assert without_link.modelLink is None


def test_structure_component_inspect_layout_with_address_type(parser, tmp_path):
    db = _parse(parser, tmp_path)
    session = db.session

    both = StructureComponent(session, "CompBoth")
    assert both.addressType == "PLONG"
    assert both.layout == "ROW_DIR"

    layout_only = StructureComponent(session, "CompLayoutOnly")
    assert layout_only.addressType is None
    assert layout_only.layout == "COLUMN_DIR"

    minimal = StructureComponent(session, "CompMinimal")
    assert minimal.addressType is None
    assert minimal.layout is None

    typedef = TypedefStructure(session, "MyStruct")
    components = {c.name: c for c in typedef.components}
    assert (components["CompBoth"].addressType, components["CompBoth"].layout) == ("PLONG", "ROW_DIR")
    assert (components["CompLayoutOnly"].addressType, components["CompLayoutOnly"].layout) == (None, "COLUMN_DIR")
    assert (components["CompMinimal"].addressType, components["CompMinimal"].layout) == (None, None)
