"""Render committed report content. No remote or local resource loads from document data."""
import csv
import io
import json
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape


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
    html = env.get_template("report.html").render(report=content)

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

