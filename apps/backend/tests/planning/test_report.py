from io import BytesIO
from json import loads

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


def test_pdf_header_and_evidence_appendix_stay_readable_and_bounded():
    evidence = [
        {"id": f"{index:08x}-0000-0000-0000-000000000000", "source_type": source,
         "source_identifier": f"inventory-source-{index:04d}", "collector": f"{source}-collector"}
        for index, source in enumerate(["scanner"] * 800 + ["manual"] * 200)
    ]
    content = {
        "title": "Legacy technology risk management plan",
        "header": {
            "data_freshness": {"latest_evidence": "2026-12-10T01:00:00+00:00", "latest_scan_snapshot": None},
            "assessment_status": {"asset_count": 99, "regulatory_assessments": 7},
            "evidence_references": [item["id"] for item in evidence],
            "policy_framework_version": [{
                "framework": "PSPF Direction 002-2026", "version": "2026-09",
                "source_urls": ["https://www.protectivesecurity.gov.au/direction-002-2026"],
            }],
        },
        "sections": [{"title": "Evidence references", "rows": evidence}],
    }
    exports = render_exports(content)
    pdf = PdfReader(BytesIO(exports["pdf"]))
    header = pdf.pages[0].extract_text()
    all_pages = " ".join(page.extract_text() for page in pdf.pages)
    assert '{"' not in header and '["' not in header
    assert "Latest Evidence" in header and "Regulatory Assessments" in header
    assert "PSPF Direction 002-2026" in header and "2026-09" in header
    assert "protectivesecurity.gov.au" in header
    assert "Evidence appendix" in all_pages and "Scanner" in all_pages and "Manual" in all_pages
    assert "800" in all_pages and "200" in all_pages and "scanner-collector" in all_pages
    assert "00000000-0000-0000-0000-000000000000" not in all_pages
    assert len(pdf.pages) <= 6
    assert len(loads(exports["json"])["sections"][0]["rows"]) == 1000
    assert b"inventory-source-0999" in exports["csv"]
