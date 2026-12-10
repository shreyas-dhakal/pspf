from io import BytesIO

from pypdf import PdfReader

from app.engines.reporting.render import render_exports


def test_pdf_contains_real_report_content():
    content = {
        "title": "Technology inventory",
        "header": {"organisation": "Test agency", "scope": "Test scope", "approval_status": "approved"},
        "sections": [{"title": "Discovered assets", "rows": [{"name": "Records system", "version": None}]}],
    }
    exports = render_exports(content)
    assert exports["pdf"].startswith(b"%PDF")
    page = PdfReader(BytesIO(exports["pdf"])).pages[0].extract_text()
    assert "Records system" in page
    assert "Test agency" in page
    assert b"Records system" in exports["csv"]
    assert b"Records system" in exports["json"]

