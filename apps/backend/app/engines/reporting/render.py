"""Render committed report content. No remote or local resource loads from document data."""
import csv
import io
import json
from collections import defaultdict
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

PDF_EVIDENCE_LIMIT = 48
PDF_EVIDENCE_PER_SOURCE = 8
PDF_EVIDENCE_GROUP_LIMIT = 16


def pdf_evidence_appendix(sections):
    groups = defaultdict(list)
    for section in sections:
        if section["title"] == "Evidence references":
            for row in section.get("rows", []):
                groups[str(row.get("source_type") or "Unknown")].append(row)

    def excerpt(value, limit):
        text = " ".join(str(value or "Unknown").split())
        return text[:limit - 1] + "…" if len(text) > limit else text

    total = sum(map(len, groups.values()))
    remaining = PDF_EVIDENCE_LIMIT
    summary, rows = [], []
    for source, entries in sorted(groups.items())[:PDF_EVIDENCE_GROUP_LIMIT]:
        ordered = sorted(entries, key=lambda row: str(row.get("collected_at") or ""), reverse=True)
        sample = ordered[:min(PDF_EVIDENCE_PER_SOURCE, remaining)]
        label = excerpt(source, 60).replace("_", " ").title()
        summary.append({"source": label, "total": len(entries), "shown": len(sample)})
        rows.extend({"source": label, "id": str(row.get("id") or "Unknown")[:8],
                     "identifier": excerpt(row.get("source_identifier"), 160),
                     "collector": excerpt(row.get("collector"), 72)} for row in sample)
        remaining -= len(sample)
    if len(groups) > len(summary):
        summary.append({"source": "Additional source types", "total": total - sum(item["total"] for item in summary),
                        "shown": 0})
    return {"total": total, "summary": summary, "rows": rows}


def display(value):
    if value is None:
        return "Unknown"
    return json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else str(value)


def csv_cell(value):
    value = display(value)
    if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def render_exports(content):
    from weasyprint import HTML

    directory = Path(__file__).parent / "templates"
    env = Environment(loader=FileSystemLoader(directory), autoescape=select_autoescape(("html",)))
    env.filters["display"] = display
    html = env.get_template("report.html").render(report=content, evidence=pdf_evidence_appendix(content["sections"]))

    def reject_resources(*args, **kwargs):
        raise ValueError("External report resources are disabled")

    csv_file = io.StringIO(newline="")
    writer = csv.writer(csv_file)
    writer.writerow(["section", "row", "field", "value"])
    for key, value in content["header"].items():
        writer.writerow(["Report metadata", 1, csv_cell(key), csv_cell(value)])
    writer.writerow(["Report metadata", 1, "Title", csv_cell(content["title"])])
    for section in content["sections"]:
        if section.get("narrative") is not None:
            writer.writerow([csv_cell(section["title"]), 0, "Narrative", csv_cell(section["narrative"])])
        for number, row in enumerate(section.get("rows", []), start=1):
            for field, value in row.items():
                writer.writerow([csv_cell(section["title"]), number, csv_cell(field), csv_cell(value)])
    return {
        "pdf": HTML(string=html, url_fetcher=reject_resources).write_pdf(),
        "csv": csv_file.getvalue().encode("utf-8-sig"),
        "json": json.dumps(content, ensure_ascii=False, indent=2).encode("utf-8"),
    }
