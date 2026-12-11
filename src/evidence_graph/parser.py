"""Conservative HTML parser: explicit simple tables only, no inferred spans."""
import re
import unicodedata
from bs4 import BeautifulSoup
from .models import Block


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def parse_html(html: str) -> list[Block]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    for tag in list(soup.select('[hidden], [aria-hidden="true"]')):
        tag.decompose()
    headings: list[tuple[int, str]] = []
    blocks: list[Block] = []

    def emit(text, location, **kwargs):
        if text:
            blocks.append(Block(text=text, location=location,
                                heading_path=tuple(h for _, h in headings), **kwargs))

    for tag in soup.find_all(re.compile(r"^(h[1-6]|p|li|table)$")):
        if tag.find_parent("table") or tag.find_parent(["p", "li"]):
            continue
        text = normalize(tag.get_text(" ", strip=True))
        if re.fullmatch(r"h[1-6]", tag.name):
            level = int(tag.name[1])
            headings = [(n, h) for n, h in headings if n < level]
            headings.append((level, text))
        elif tag.name != "table":
            emit(text, f"block:{len(blocks)}")
        else:
            caption = tag.find("caption", recursive=False)
            caption_text = normalize(caption.get_text(" ", strip=True)) if caption else ""
            rows = tag.find_all("tr")
            cells = [r.find_all(["th", "td"], recursive=False) for r in rows]
            issue = None
            if tag.find("table") or not cells or not cells[0]:
                issue = "Nested or empty table"
            elif any(c.has_attr("rowspan") or c.has_attr("colspan") or c.has_attr("headers")
                     for row in cells for c in row):
                issue = "Spanning cells or explicit headers associations unsupported"
            elif len(cells[0]) < 2 or any(c.name != "th" for c in cells[0]):
                issue = "Table requires one complete column-header row"
            elif any(len(row) != len(cells[0]) or row[0].name != "th" or
                     row[0].get("scope") != "row" or any(c.name != "td" for c in row[1:])
                     for row in cells[1:]):
                issue = "Ragged table, multiple header rows or missing explicit row label"
            headers = [normalize(c.get_text(" ", strip=True)) for c in cells[0]] if cells else []
            if not issue and (any(not h for h in headers) or len(set(headers)) != len(headers)):
                issue = "Blank or duplicate column headers"
            if issue:
                emit(text, f"table:{len(blocks)}", issue=issue, table_caption=caption_text)
                continue
            table_id = len(blocks)
            for row_index, row in enumerate(cells[1:], 1):
                label = normalize(row[0].get_text(" ", strip=True))
                if not label:
                    emit(normalize(rows[row_index].get_text(" ", strip=True)),
                         f"table:{table_id}/row:{row_index}", issue="Blank row label")
                    continue
                for column, cell in enumerate(row[1:], 1):
                    emit(normalize(cell.get_text(" ", strip=True)),
                         f"table:{table_id}/row:{row_index}/cell:{column}",
                         column_headers=(headers[column],), row_label=label, table_caption=caption_text)
    return blocks
