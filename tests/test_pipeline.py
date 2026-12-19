import pytest

from specguard import db
from specguard.check import check_row
from specguard.extract import extract


@pytest.fixture
def params(sample_pdf):
    return extract(sample_pdf, part="TEST1")


@pytest.fixture
def con(params, tmp_path):
    c = db.connect(str(tmp_path / "t.db"))
    db.save(c, "TEST1", params)
    return c


def test_extract_basic(params):
    vth = next(p for p in params if p.symbol == "VGS(th)")
    assert (vth.min, vth.typ, vth.max) == (2.1, 2.8, 3.3)
    assert vth.name == "Gate threshold voltage"
    assert vth.status == "verified"


def test_two_values_in_one_cell_become_two_rows(params):
    rds = [p for p in params if p.symbol == "RDS(on)"]
    assert [p.max for p in rds] == pytest.approx([1.45e-3, 2.2e-3])
    assert [p.conditions for p in rds] == ["VGS=10 V", "VGS=6 V"]


def test_negative_value(params):
    assert next(p for p in params if p.symbol == "VGS").min == -20


def test_bad_row_needs_review(params):
    bad = next(p for p in params if p.symbol == "Xbad")
    assert bad.status == "needs_review"
    assert "min/typ/max not in order" in bad.issues


def test_reimport_is_idempotent(con, params):
    db.save(con, "TEST1", params)
    assert len(db.find(con, "VGS(th)", "TEST1")) == 1


def test_check(con):
    assert check_row(con, "TEST1", "VGS(th)", "3.0", "V").verdict == "PASS"
    assert check_row(con, "TEST1", "VGS(th)", "3.5", "V").verdict == "FAIL"
    assert check_row(con, "TEST1", "VGS(th)", "3.0", "A").verdict == "UNIT_MISMATCH"
    assert check_row(con, "TEST1", "RDS(on)", "1.3", "mΩ").verdict == "AMBIGUOUS"
    assert check_row(con, "TEST1", "RDS(on)", "1.5", "mΩ", "VGS=10 V").verdict == "FAIL"
    assert check_row(con, "TEST1", "RDS(on)", "1500", "µΩ", "VGS=6 V").verdict == "PASS"
    assert check_row(con, "TEST1", "Nope", "1", "V").verdict == "NO_SPEC"


def test_select_uses_worst_case(con):
    from specguard.select import parse_constraint, select
    assert [f["part"] for f in select(con, ["VGS(th)>=2V", "RDS(on)<=1.5mΩ"])] == ["TEST1"]
    assert select(con, ["RDS(on)<=1mΩ"]) == []      # max is 1.45 mΩ; typ 1.2 must not count
    assert select(con, ["VGS(th)>=2A"]) == []       # wrong unit never matches
    with pytest.raises(ValueError):
        parse_constraint("RDS(on) about 3")
