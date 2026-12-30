"""Tests for SYMBOL_TYPE_LINK parsing, persistence, export and inspection."""

import gc

import pytest

from pya2l import _render_a2l, model
from pya2l.a2lparser import A2LParser
from pya2l.api.inspect import StructureComponent, SymbolLink, TypedefStructure
from pya2l.imex import a2l_exporter, json_exporter

SYMBOL_TYPE_LINK_A2L = """
ASAP2_VERSION 1 71
/begin PROJECT StlProject "Symbol Type Link Test"
  /begin MODULE StlModule "Module with symbol type links"
    /begin TYPEDEF_STRUCTURE
      MyStruct
      "Structure with symbol type link"
      32
      ADDRESS_TYPE PLONG
      CONSISTENT_EXCHANGE
      /begin STRUCTURE_COMPONENT
        CompType
        CompStruct
        4
        ADDRESS_TYPE PWORD
        LAYOUT ROW_DIR
        MATRIX_DIM 2 2
        SYMBOL_TYPE_LINK
          "CompSym"
      /end STRUCTURE_COMPONENT
      SYMBOL_TYPE_LINK
        "StructSym"
    /end TYPEDEF_STRUCTURE

    /begin TYPEDEF_STRUCTURE
      PlainStruct
      "Structure without symbol type link"
      8
      /begin STRUCTURE_COMPONENT
        PlainComp
        PlainStruct
        0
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


def _parse(parser, tmp_path, name="symbol_type_link.a2l"):
    a2l_file = tmp_path / name
    a2l_file.write_text(SYMBOL_TYPE_LINK_A2L, encoding="latin-1")
    return parser.parse(str(a2l_file), in_memory=True, progress_bar=False, loglevel="ERROR")


def _assert_symbol_type_links(db):
    session = db.session
    typedef = session.query(model.TypedefStructure).filter_by(name="MyStruct").one()
    component = typedef.structure_component[0]

    assert typedef.symbol_type_link_id is not None
    assert typedef.symbol_link is not None
    assert typedef.symbol_link.link == "StructSym"
    assert typedef.symbol_type_link is typedef.symbol_link

    assert component.symbol_type_link_id is not None
    assert component.symbol_link is not None
    assert component.symbol_link.link == "CompSym"
    assert component.symbol_type_link is component.symbol_link

    assert session.query(model.SymbolTypeLink).count() == 2

    plain = session.query(model.TypedefStructure).filter_by(name="PlainStruct").one()
    assert plain.symbol_type_link_id is None
    assert plain.symbol_link is None
    assert plain.symbol_type_link is None
    assert plain.structure_component[0].symbol_type_link_id is None
    assert plain.structure_component[0].symbol_link is None


def test_symbol_type_link_attached_to_model_relationship(parser, tmp_path):
    db = _parse(parser, tmp_path)
    session = db.session

    _assert_symbol_type_links(db)

    # Both symbol_type_link rows are referenced by their owners (no orphans).
    typedef = session.query(model.TypedefStructure).filter_by(name="MyStruct").one()
    component = typedef.structure_component[0]
    struct_row = session.query(model.SymbolTypeLink).filter_by(link="StructSym").one()
    comp_row = session.query(model.SymbolTypeLink).filter_by(link="CompSym").one()
    assert typedef.symbol_type_link_id == struct_row.rid
    assert component.symbol_type_link_id == comp_row.rid


def test_symbol_type_link_persists_after_commit(parser, tmp_path):
    db = _parse(parser, tmp_path)
    session = db.session

    session.commit()
    session.expire_all()

    _assert_symbol_type_links(db)


def test_symbol_type_link_alias_assignment_updates_relationship(parser, tmp_path):
    db = _parse(parser, tmp_path)
    session = db.session

    typedef = session.query(model.TypedefStructure).filter_by(name="MyStruct").one()
    component = typedef.structure_component[0]

    typedef.symbol_type_link = model.SymbolTypeLink(link="ReplacementSym")
    component.symbol_type_link = model.SymbolTypeLink(link="ReplacementComp")
    session.flush()

    assert typedef.symbol_link is typedef.symbol_type_link
    assert typedef.symbol_link.link == "ReplacementSym"
    assert typedef.symbol_type_link_id == typedef.symbol_link.rid
    assert component.symbol_link.link == "ReplacementComp"
    assert component.symbol_type_link_id == component.symbol_link.rid

    session.commit()
    session.expire_all()

    typedef = session.query(model.TypedefStructure).filter_by(name="MyStruct").one()
    component = typedef.structure_component[0]
    assert typedef.symbol_link.link == "ReplacementSym"
    assert typedef.symbol_type_link.link == "ReplacementSym"
    assert component.symbol_link.link == "ReplacementComp"
    assert component.symbol_type_link.link == "ReplacementComp"

    # Assigning None through the alias clears the relationship and foreign key.
    typedef.symbol_type_link = None
    session.flush()
    assert typedef.symbol_link is None
    assert typedef.symbol_type_link is None
    assert typedef.symbol_type_link_id is None


def test_symbol_type_link_roundtrip_render_and_export(parser, tmp_path):
    db = _parse(parser, tmp_path)
    session = db.session

    rendered = _render_a2l(session, encoding="latin-1")
    assert rendered.count("SYMBOL_TYPE_LINK") == 2
    assert '"CompSym"' in rendered
    assert '"StructSym"' in rendered

    # The component link stays inside its STRUCTURE_COMPONENT block while the
    # typedef-level link is emitted after the block.
    component_block = rendered.split("/begin STRUCTURE_COMPONENT", 1)[1].split("/end STRUCTURE_COMPONENT", 1)[0]
    assert "SYMBOL_TYPE_LINK" in component_block
    assert '"CompSym"' in component_block
    assert '"StructSym"' not in component_block
    assert "SYMBOL_TYPE_LINK" in rendered.split("/end STRUCTURE_COMPONENT", 1)[1]

    rendered_path = tmp_path / "symbol_type_link_rendered.a2l"
    rendered_path.write_text(rendered, encoding="latin-1")
    db_rendered = parser.parse(str(rendered_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_symbol_type_links(db_rendered)

    exported_path = tmp_path / "symbol_type_link_export_db.a2l"
    a2l_exporter.export_db(db, exported_path)
    exported = exported_path.read_text(encoding="utf-8")
    assert exported.count("SYMBOL_TYPE_LINK") == 2
    assert '"CompSym"' in exported
    assert '"StructSym"' in exported

    db_exported = parser.parse(str(exported_path), in_memory=True, progress_bar=False, loglevel="ERROR")
    _assert_symbol_type_links(db_exported)


def test_symbol_type_link_json_export(parser, tmp_path):
    db = _parse(parser, tmp_path)

    data = json_exporter.project_to_dict(db)
    typedefs = {entry["name"]: entry for entry in data["modules"][0]["typedef_structure"]}

    my_struct = typedefs["MyStruct"]
    assert my_struct["symbol_type_link"] == "StructSym"
    assert my_struct["structure_component"][0]["symbol_type_link"] == "CompSym"

    plain_struct = typedefs["PlainStruct"]
    assert plain_struct["symbol_type_link"] is None
    assert plain_struct["structure_component"][0]["symbol_type_link"] is None


def test_symbol_type_link_inspect_api(parser, tmp_path):
    db = _parse(parser, tmp_path)
    session = db.session

    inspected = TypedefStructure(session, "MyStruct")
    assert inspected.symbolLink == SymbolLink(symbolLink="StructSym", offset=None)
    components = {component.name: component for component in inspected.components}
    assert components["CompType"].symbolLink == SymbolLink(symbolLink="CompSym", offset=None)
    assert inspected.to_dict()["symbol_type_link"] == "StructSym"
    assert components["CompType"].to_dict()["symbol_type_link"] == "CompSym"

    # Direct lookup resolves the same link via the parent typedef structure.
    direct = StructureComponent(session, "CompType", parent=inspected.typedef)
    assert direct.symbolLink == SymbolLink(symbolLink="CompSym", offset=None)

    plain = TypedefStructure(session, "PlainStruct")
    assert plain.symbolLink is None
    assert plain.components[0].symbolLink is None
