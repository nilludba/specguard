"""Builds a small fake datasheet PDF for tests, so tests need no internet and no copyrighted PDFs.

Layout like TI/ST datasheets: Parameter and Conditions columns are INSIDE the table
(Infineon puts them outside; that layout is tested with the real PDF in test_real_datasheet.py).
"""
import pytest
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

ROWS = [
    ["Parameter", "Symbol", "Min", "Typ", "Max", "Unit", "Conditions"],
    ["Gate threshold voltage", "VGS(th)", "2.1", "2.8", "3.3", "V", "VDS=VGS, ID=120 uA"],
    ["Drain-source on-resistance", "RDS(on)", "-", "1.2\n1.6", "1.45\n2.2", "mOhm", "VGS=10 V\nVGS=6 V"],
    ["Gate-source voltage", "VGS", "\u201120", "-", "20", "V", ""],
    ["Broken row", "Xbad", "5", "3", "1", "V", ""],
]


@pytest.fixture(scope="session")
def sample_pdf(tmp_path_factory):
    path = tmp_path_factory.mktemp("pdf") / "sample.pdf"
    font = "Helvetica"
    try:  # DejaVu has the U+2011 dash used by real datasheets
        pdfmetrics.registerFont(TTFont("DejaVu", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
        font = "DejaVu"
    except Exception:
        ROWS[3][2] = "-20"
    table = Table(ROWS)
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                               ("FONTNAME", (0, 0), (-1, -1), font)]))
    SimpleDocTemplate(str(path), pagesize=A4).build([table])
    return str(path)
