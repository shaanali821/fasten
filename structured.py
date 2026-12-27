from io import BytesIO
from textwrap import wrap

import pypdfium2 as pdfium
from threading import Lock

_pdf_lock=Lock()
from web import FetchError


def pdf_sections(body):
    try:
        chunks = []
        # PDFium is not thread-safe, even for distinct documents.
        with _pdf_lock, pdfium.PdfDocument(body) as reader:
            for i in range(min(len(reader),250)):
                page=reader[i]
                textpage=page.get_textpage()
                text=textpage.get_text_bounded().replace('\r','')
                textpage.close()
                page.close()
                chunks.extend(("section", f"Page {i+1}", s)
                              for s in wrap(text, 1800, replace_whitespace=False))
        if not chunks:
            raise ValueError("No text layer")
        return "PDF", None, chunks
    except Exception as exc:
        raise FetchError("unsupported", "Could not read a text layer from this PDF.") from exc


def span(cell, key):
    try:
        return min(64, max(1, int(cell.get(key, 1))))
    except ValueError:
        return 1


def table_contents(table):
    """Flatten spans and repeat column labels when splitting a long table."""
    pending = {}
    headers, batch = [], []
    size = 0
    for row in table.find_all("tr"):
        if row.find_parent("table") is not table:
            continue
        cells = row.find_all(["td", "th"], recursive=False)
        if not cells:
            continue
        values = {i: value for i, (remaining, value) in pending.items()}
        pending = {i: (remaining - 1, value) for i, (remaining, value) in pending.items() if remaining > 1}
        col = 0
        for cell in cells[:128]:
            value = cell.get_text(" ", strip=True).replace("|", "/")[:500]
            for _ in range(span(cell, "colspan")):
                while col in values:
                    col += 1
                if col >= 128:
                    break
                values[col] = value
                height = span(cell, "rowspan")
                if height > 1:
                    pending[col] = (height - 1, value)
                col += 1
        line = " | ".join(values[i] for i in sorted(values))[:3000]
        if not batch and len(headers) < 4 and all(c.name == "th" for c in cells):
            headers.append(line)
            continue
        if batch and (size + len(line) > 1200 or len(batch) >= 10):
            yield "\n".join(headers + batch)
            batch, size = [], 0
        batch.append(line)
        size += len(line)
    if headers or batch:
        yield "\n".join(headers + batch)


def charts(root):
    for figure in root.select('figure, svg, [role="img"][aria-label], img[alt]'):
        if figure.find_parent(["figure", "svg", "table"]):
            continue
        labels = [figure.get("aria-label"), figure.get("alt")]
        for node in figure.select("title, desc, text, figcaption, [aria-label], img[alt]"):
            labels.extend([node.get("aria-label"), node.get("alt"), node.get_text(" ", strip=True)])
        labels = list(dict.fromkeys(value for value in labels if value))
        if labels and (figure.name != "img" or len(labels[0]) >= 30):
            yield "chart", labels[0][:160], "\n".join(labels)[:5000]
