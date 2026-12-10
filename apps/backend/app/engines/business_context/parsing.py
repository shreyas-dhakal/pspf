"""Safe document parsing (PDF/DOCX/TXT/MD/CSV). Uploaded content is only ever READ as data, never executed."""
import csv
import io
import re
import zipfile

ALLOWED = {".pdf", ".docx", ".txt", ".md", ".csv"}
MAX_DOCX_UNCOMPRESSED = 200 * 1024 * 1024
MAX_DOCX_ENTRIES = 5000
MAX_CSV_ROWS = 20000
MAX_PDF_PAGES = 2000


class UnsafeDocument(ValueError):
    pass


def sniff(ext: str, data: bytes) -> None:
    """Magic-byte check so a renamed binary cannot masquerade as a document."""
    if ext == ".pdf" and not data.lstrip()[:5].startswith(b"%PDF"):
        raise UnsafeDocument("File does not look like a PDF")
    if ext == ".docx":
        if not data.startswith(b"PK"):
            raise UnsafeDocument("File does not look like a DOCX")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                infos = z.infolist()
                if len(infos) > MAX_DOCX_ENTRIES or sum(i.file_size for i in infos) > MAX_DOCX_UNCOMPRESSED:
                    raise UnsafeDocument("DOCX exceeds decompression limits")
                if any(i.filename.startswith(("/", "..")) or ".." in i.filename.split("/") for i in infos):
                    raise UnsafeDocument("DOCX contains unsafe paths")
                if "word/document.xml" not in z.namelist():
                    raise UnsafeDocument("DOCX is missing word/document.xml")
        except zipfile.BadZipFile as e:
            raise UnsafeDocument("Corrupt DOCX") from e
    if ext in (".txt", ".md", ".csv") and b"\x00" in data[:4096]:
        raise UnsafeDocument("Binary content in a text document")


def parse(ext: str, data: bytes) -> list[tuple[str, str]]:
    """Return [(location_label, text)] segments."""
    sniff(ext, data)
    if ext in (".txt", ".md"):
        return [("text", data.decode("utf-8", errors="replace"))]
    if ext == ".csv":
        text = data.decode("utf-8-sig", errors="replace")
        rdr = csv.reader(io.StringIO(text))
        rows = []
        header = None
        for i, row in enumerate(rdr):
            if i == 0:
                header = row
                continue
            if i > MAX_CSV_ROWS:
                break
            rows.append(f"row {i}: " + " | ".join(f"{h}: {v}" for h, v in zip(header or [], row) if v.strip()))
        return [("csv", "\n".join(rows))]
    if ext == ".pdf":
        from pypdf import PdfReader
        rd = PdfReader(io.BytesIO(data))
        if rd.is_encrypted:
            raise UnsafeDocument("Encrypted PDFs are not supported")
        out = []
        for i, pg in enumerate(rd.pages[:MAX_PDF_PAGES], 1):
            t = pg.extract_text() or ""
            if t.strip():
                out.append((f"page {i}", t))
        return out
    if ext == ".docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs if p.text.strip()]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return [("docx", "\n".join(parts))]
    raise UnsafeDocument(f"Unsupported type {ext}")


def chunk(text: str, size: int = 1200, overlap: int = 150) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=row \d+:)", text) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        while len(p) > size:
            cut = p.rfind(" ", 0, size) or size
            cut = cut if cut > size // 2 else size
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(p[:cut])
            p = p[max(cut - overlap, 1):]
        if len(cur) + len(p) + 2 > size and cur:
            chunks.append(cur)
            cur = cur[-overlap:] + "\n" + p if overlap and len(cur) > overlap else p
        else:
            cur = f"{cur}\n\n{p}" if cur else p
    if cur.strip():
        chunks.append(cur)
    return [c for c in chunks if c.strip()]
