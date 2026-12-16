"""Question-directed lookup of public detail pages from an imported website."""

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import PurePosixPath
from time import monotonic
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree

import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from services.local_data import InputSource, extract, fetch_resource, normalize, terms, website_url
from services.nse_report import NSE_HOSTS

HTML = {"text/html", "application/xhtml+xml"}
TYPES = HTML | {"application/pdf", "text/csv", "application/csv", "text/plain"}
READ_ERRORS = (ValueError, OSError, httpx.HTTPError, csv.Error, PdfReadError)
ALIASES = (
    {"stock", "share", "equity", "equities", "security", "securities"},
    {"price", "pricing", "cost", "fare"}, {"fee", "fees", "charges", "tuition"},
    {"schedule", "timing", "hours"}, {"deadline", "closing"},
    {"syllabus", "syllabi", "curriculum"}, {"highest", "maximum", "largest", "most"},
    {"lowest", "minimum", "smallest", "least"}, {"organizing", "organising", "organizer", "organiser", "organized", "organised"},
)


def expanded(words):
    result = set(words)
    for group in ALIASES:
        variants = set().union(*(terms(word) for word in group))
        if words & variants:
            result.update(variants)
    return result


def site_hosts(url):
    host = urlsplit(url).hostname
    return NSE_HOSTS if host in NSE_HOSTS else {host}


def sitemap_pages(root, hosts, question, deadline):
    try:
        _, _, data = fetch_resource(urljoin(root, "/sitemap.xml"), {"application/xml", "text/xml", "text/plain"},
                                    allowed_hosts=hosts, timeout=3, deadline=deadline)
        if b"<!DOCTYPE" in data.upper():
            return {}
        document = ElementTree.fromstring(data)
    except (*READ_ERRORS, ElementTree.ParseError):
        return {}
    matches = {}
    words = terms(question)
    for node in document.findall("{*}url/{*}loc")[:15000]:
        try:
            url = str(website_url(node.text or ""))
            parsed = urlsplit(url)
        except (ValueError, httpx.InvalidURL):
            continue
        if parsed.hostname not in hosts:
            continue
        slug = unquote(parsed.path).strip("/").split("/")[-1]
        topics = terms(slug)
        hits = words & topics
        if hits:
            score = 5 * len(hits) + 2 * len(words & terms(parsed.path)) + len(hits) / len(topics)
            matches[url] = {"url": url, "label": slug.replace("-", " "), "score": score}
    return matches


def document_directory(soup, base):
    for table in soup.find_all("table"):
        labels = {}
        for link in table.select("a[href]"):
            path = urljoin(base, link["href"])
            if urlsplit(path).path.lower().endswith(".pdf"):
                label = normalize(link.get_text(" ", strip=True))
                if len(label) > len(labels.get(path, "")):
                    labels[path] = label
        names = list(dict.fromkeys(v for v in labels.values() if len(v) > 2))
        if len(names) >= 3:
            heading = table.find_previous(["h1", "h2", "h3", "h4"])
            yield (normalize(heading.get_text(" ", strip=True)) if heading else "", names)


def link_candidates(soup, base, hosts, question):
    words = terms(question)
    focus = expanded(words)
    candidates = {}
    for a in soup.select("a[href]"):
        href = a["href"].strip()
        if not href or href.startswith("#"):
            continue
        try:
            url = str(website_url(urljoin(base, href)))
            parsed = urlsplit(url)
        except (ValueError, httpx.InvalidURL):
            continue
        if parsed.hostname not in hosts or url == base:
            continue
        suffix = PurePosixPath(parsed.path).suffix.lower()
        if suffix in {".zip", ".jpg", ".jpeg", ".gif", ".png", ".docx", ".xlsx", ".svg", ".mp4"}:
            continue
        label = normalize(a.get_text(" ", strip=True) or a.get("aria-label") or a.get("title") or "")
        # A syllabus or price list may expose a generic "Download" anchor in a labelled table row.
        row = a.find_parent("tr")
        context = normalize(row.get_text(" ", strip=True))[:180] if row else ""
        path_terms = terms(unquote(parsed.path))
        anchor_terms = terms(label)
        score = (4 * len(words & anchor_terms) + 2 * len(words & path_terms)
                 + len(focus & (anchor_terms | path_terms)) + 2 * len(words & terms(context)))
        if score:
            entry = {"url": url, "label": label or unquote(parsed.path), "score": score}
            if url not in candidates or (score, len(label)) > (candidates[url]["score"], len(candidates[url]["label"])):
                candidates[url] = entry
    return candidates


def read_page(url, hosts, question, source_id, deadline):
    final, kind, data = fetch_resource(url, TYPES, allowed_hosts=hosts, timeout=5, deadline=deadline)
    links = {}
    if kind in HTML:
        soup = BeautifulSoup(data, "html.parser")
        links = link_candidates(soup, final, hosts or site_hosts(final), question)
        directories = list(document_directory(soup, final))
        for tag in soup.select("nav, header, footer, [role=navigation], script, style, template"):
            tag.decompose()
        for tag in soup.select("div, ul, p"):
            if tag.parent is None:
                continue
            anchors = tag.find_all("a", recursive=False)
            if anchors and sum(len(a.get_text(strip=True)) for a in anchors) >= .85 * max(1, len(tag.get_text(strip=True))):
                tag.decompose()
        source = InputSource(source_id, final, "html", url=final)
        if soup.get_text(strip=True):
            title, rows = extract(source, soup.encode("utf-8"))
        else:
            title, rows = final, []
        for heading, names in directories:
            rows.append({"position": len(rows) + 1, "heading": heading, "text": " · ".join(names[:10]),
                         "directory": names})
    elif kind == "application/pdf":
        reader = PdfReader(io.BytesIO(data))
        title = str((reader.metadata or {}).get("/Title") or unquote(urlsplit(final).path.rsplit("/", 1)[-1]))
        rows = []
        for number, page in enumerate(reader.pages[:24], 1):
            text = normalize(page.extract_text() or "")
            for start in range(0, len(text), 900):
                rows.append({"position": len(rows) + 1, "heading": f"Page {number}",
                             "text": text[start:start + 900], "url": f"{final}#page={number}"})
    else:
        format_name = "csv" if "csv" in kind or urlsplit(final).path.lower().endswith(".csv") else "text"
        title, rows = extract(InputSource(source_id, unquote(urlsplit(final).path), format_name), data)
    metadata = {"title": title, "label": final, "source_id": source_id, "origin": "website"}
    return final, [{"url": final, **row, **metadata} for row in rows], links


def explore(root, source_id, question, deadline):
    """Fetch a root and at most six ranked links across two levels."""
    try:
        canonical, rows, links = read_page(root, None, question, source_id, deadline)
    except READ_ERRORS:
        return [], [], set()
    hosts = site_hosts(canonical) | site_hosts(root)
    visited = {canonical, root}
    fetched = set(visited)
    for depth in range(2):
        if monotonic() >= deadline:
            break
        choices = sorted((item for url, item in links.items() if url not in visited),
                         key=lambda item: -item["score"])[:3]
        with ThreadPoolExecutor(max_workers=4) as pool:
            sitemap = pool.submit(sitemap_pages, canonical, hosts, question, deadline) if depth == 0 else None
            requests = [(item, pool.submit(read_page, item["url"], hosts, question, source_id, deadline))
                        for item in choices]
            for item, future in requests:
                visited.add(item["url"])
                try:
                    final, child_rows, found = future.result()
                except READ_ERRORS:
                    continue
                if final not in fetched:
                    if urlsplit(final).path.lower().endswith(".pdf"):
                        for row in child_rows:
                            row["heading"] = f"{item['label']} / {row['heading']}"
                    rows.extend(child_rows)
                fetched.update((final, item["url"]))
                visited.add(final)
                for url, link in found.items():
                    if url not in links or link["score"] > links[url]["score"]:
                        links[url] = link
            if sitemap:
                for url, link in sitemap.result().items():
                    if url not in links or link["score"] > links[url]["score"]:
                        links[url] = link
    suggestions = sorted(links.values(), key=lambda item: -item["score"])[:3]
    return rows, suggestions, fetched
