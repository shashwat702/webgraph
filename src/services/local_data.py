"""Local, source-grounded ingestion for the Data & graph workspace."""

import csv
import ipaddress
import io
import math
import os
import re
import socket
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from textwrap import wrap
from time import monotonic
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from neo4j import GraphDatabase

from app.utils import read_yaml_file
from evidence_graph.models import digest
from evidence_graph.parser import normalize
from services.passage_diff import annotate_changes

SRC_DIR = Path(__file__).resolve().parents[1]
SOURCE_CONFIG = SRC_DIR / "datalayer" / "datasources.yml"
MAX_BYTES = 2 * 1024 * 1024
FORMATS = {".html": "html", ".htm": "html", ".csv": "csv", ".txt": "text"}
BLOCK_TAGS = ["p", "li", "dt", "dd", "tr", "blockquote", "div", "h1", "h2", "h3", "h4", "h5", "h6"]
HEADINGS = {f"h{level}" for level in range(1, 7)}
STOP_WORDS = set("a about an and are as at be by can do does for from has have how i in is it me of on or show tell that the their this to was what when where which who will with you".split())
WORD_FORMS = dict(exams="exam", examination="exam", examinations="exam")
DATE_TEXT = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{4})\b", re.IGNORECASE)
QUESTION_MATCH_LIMIT = 3


@dataclass(frozen=True)
class InputSource:
    id: str
    label: str
    kind: str
    url: str | None = None
    path: Path | None = None
    selected: bool = False

    def catalog_entry(self):
        return {"id": self.id, "label": self.label, "kind": self.kind, "selected": self.selected}


def configured_inputs() -> dict[str, InputSource]:
    config = read_yaml_file(SOURCE_CONFIG) or {}
    defaults = set(config.get("local_html_defaults", []))
    sources = [InputSource(f"web:{url}", url, "html", url=url, selected=not defaults or url in defaults)
               for url in config.get("link", [])]
    for key, kind in (("html_file", "html"), ("csv", "csv")):
        for name in config.get(key, []):
            path = Path(name)
            sources.append(InputSource(f"file:{name}", path.name, kind, path=SRC_DIR / path,
                                       selected=kind == "csv" or not defaults or name in defaults))
    return {source.id: source for source in sources}


def upload_input(filename: str) -> InputSource:
    filename = Path(filename.replace("\\", "/")).name.strip()
    kind = FORMATS.get(Path(filename).suffix.lower())
    if not kind or len(filename) > 160 or any(ord(char) < 32 for char in filename):
        raise ValueError("Choose an HTML, CSV, or TXT file with a valid filename.")
    return InputSource(f"upload:{filename}", filename, kind)


def website_url(value: str) -> httpx.URL:
    value = value.strip()
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.port not in (None, 443)):
        raise ValueError("Enter a public HTTPS website address without a username, password, or custom port.")
    try:
        return httpx.URL(value).copy_with(fragment=None, port=None)
    except httpx.InvalidURL as exc:
        raise ValueError("Enter a valid public HTTPS website address.") from exc


def public_addresses(host: str) -> list[str]:
    addresses = list(dict.fromkeys(info[4][0] for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)))
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ValueError("Only public websites can be imported.")
    if not addresses:
        raise ValueError("The website address could not be resolved.")
    return sorted(addresses, key=lambda address: ipaddress.ip_address(address).version)


def website_input(value: str) -> InputSource:
    url = str(website_url(value))
    # Preserve the canonical ID of existing homepage imports.
    if not urlsplit(url).path:
        url = str(httpx.URL(url).copy_with(path="/"))
    return InputSource(f"web:{url}", url, "html", url=url)


def fetch_resource(value: str, content_types: set[str], *, allowed_hosts=None, timeout=12, deadline=None):
    url = website_url(value)
    for _ in range(4):
        host = url.raw_host.decode("ascii")
        if allowed_hosts is not None and host not in allowed_hosts:
            raise ValueError("The link leads outside the selected website.")
        addresses = public_addresses(host)
        remaining = timeout if deadline is None else min(timeout, deadline - monotonic())
        if remaining <= 0:
            raise ValueError("The website lookup timed out.")
        headers = {"Host": host, "Accept-Encoding": "identity",
                   "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        # Connect to a validated IP, while TLS still checks the site's actual hostname.
        with httpx.Client(headers=headers, timeout=remaining, trust_env=False) as client:
            request = client.build_request("GET", url.copy_with(host=addresses[0]),
                                           extensions={"sni_hostname": host})
            response = client.send(request, stream=True, follow_redirects=False)
            if response.is_redirect and response.headers.get("location"):
                url = website_url(urljoin(str(url), response.headers["location"]))
                continue
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type not in content_types:
                raise ValueError("The website returned an unsupported document format.")
            data = bytearray()
            for chunk in response.iter_bytes(chunk_size=65536):
                if deadline is not None and monotonic() > deadline:
                    raise ValueError("The website lookup timed out.")
                data.extend(chunk)
                if len(data) > MAX_BYTES:
                    raise ValueError("The page exceeds the 2 MiB limit.")
            return str(url), content_type, bytes(data)
    raise ValueError("The website returned too many redirects.")


def fetch_web_page(value: str) -> bytes:
    return fetch_resource(value, {"text/html", "application/xhtml+xml"})[2]


def read_input(source: InputSource) -> bytes:
    if source.path:
        with source.path.open("rb") as file:
            return file.read(MAX_BYTES + 1)
    if source.url:
        return fetch_web_page(source.url)
    raise ValueError("This source needs to be uploaded again.")


def html_passages(data: bytes, fallback: str, *, local_file=False):
    soup = BeautifulSoup(data, "html.parser")
    title = normalize(soup.title.get_text(" ", strip=True)) if soup.title else fallback
    body = soup.body or soup.html or soup
    for element in body.select('script, style, template, noscript, svg, nav, [hidden], [aria-hidden="true"]'):
        element.decompose()
    if local_file:
        # Text typed directly inside a section or between paragraphs is visible content too.
        boundaries = set(BLOCK_TAGS) | {"html", "head", "title", "section", "article", "main", "table", "ol", "ul", "header", "footer"}
        for container in [body, *body.find_all(["section", "article", "main", "div", "header", "footer"])]:
            if container.name == "div" and not container.find(BLOCK_TAGS):
                continue  # The extractor already reads this div as a single passage.
            paragraph = None
            for child in list(container.children):
                if isinstance(child, Comment):
                    continue
                if isinstance(child, Tag) and (child.name in boundaries or child.find(list(boundaries))):
                    paragraph = None
                    continue
                text = str(child) if isinstance(child, NavigableString) else child.get_text(" ", strip=True)
                if paragraph is None and text.strip():
                    paragraph = soup.new_tag("p")
                    child.insert_before(paragraph)
                if paragraph is not None:
                    paragraph.append(child.extract())
    headings: list[tuple[int, str]] = []
    tables = {}
    for number, table in enumerate(body.find_all("table"), 1):
        header = table.find("tr")
        if header is None:
            continue
        cells = header.find_all(["td", "th"], recursive=False)
        if not cells or not all(cell.name == "th" for cell in cells) or table.select_one('[rowspan], [colspan]'):
            continue
        labels = [normalize(cell.get_text(" ", strip=True)) for cell in cells]
        caption = table.find("caption")
        name = normalize(caption.get_text(" ", strip=True)) if caption else ""
        if all(labels) and len(set(labels)) == len(labels):
            tables[id(table)] = (labels, f"Table {number}" + (f" · {name}" if name else ""))
    passages = [("Page title", title)] if soup.title else []
    pending_heading = None
    for element in body.find_all(BLOCK_TAGS):
        name = element.name
        if element.find_parent(["p", "li", "dt", "dd", "tr", "blockquote"]):
            continue
        if name == "tr":
            cells = element.find_all(["td", "th"], recursive=False)
            schema = tables.get(id(element.find_parent("table")))
            if schema and len(schema[0]) == len(cells) and any(cell.name == "td" for cell in cells):
                values = [normalize(cell.get_text(" ", strip=True)) for cell in cells]
                heading = " / ".join([*(label for _, label in headings), schema[1]])
                passages.append((heading, " | ".join(f"{key}: {val}" for key, val in zip(schema[0], values))))
                pending_heading = None
                continue
            text = " | ".join(cell.get_text(" ", strip=True) for cell in cells)
        else:
            text = element.get_text(" ", strip=True)
        text = normalize(text)
        if name == "div" and element.find(BLOCK_TAGS + ["table", "section", "article"]):
            # Compact groups can pair a label with a date or value in adjacent elements.
            parts = [child for child in element.find_all(recursive=False) if child.get_text(strip=True)]
            if len(text) > 360 or len(parts) < 2 or element.find([*HEADINGS, "table", "section", "article", "ul", "ol"]):
                continue
        if not any(char.isalnum() for char in text):
            continue
        if name in HEADINGS:
            level = int(name[1])
            if pending_heading and headings[-1][0] >= level:
                passages.append(pending_heading)
            headings = [(depth, heading) for depth, heading in headings if depth < level]
            headings.append((level, text))
            if local_file:
                pending_heading = (" / ".join(label for _, label in headings[:-1]), text)
        else:
            passages.append((" / ".join(heading for _, heading in headings), text))
            pending_heading = None
    if pending_heading:
        passages.append(pending_heading)
    if not any(heading != "Page title" for heading, _ in passages):
        passages.append(("", normalize(body.get_text(" ", strip=True))))
    return title or fallback, passages


def decode_text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def extract(source: InputSource, data: bytes, *, allow_empty_html=False) -> tuple[str, list[dict]]:
    if len(data) > MAX_BYTES:
        raise ValueError("The file exceeds the 2 MiB limit.")
    if not data.strip():
        if allow_empty_html and source.kind == "html":
            return source.label, []
        raise ValueError("The source is empty.")
    if source.kind == "html":
        title, passages = html_passages(data, source.label, local_file=not source.url)
    elif source.kind == "csv":
        title = source.label
        reader = csv.reader(io.StringIO(decode_text(data), newline=""), strict=True)
        fields = next(reader, [])
        if not fields or not all(field.strip() for field in fields):
            raise ValueError("The CSV needs a header row with column names.")
        passages = []
        for index, row in enumerate(reader, 2):
            if not any(value.strip() for value in row):
                continue
            if len(row) > len(fields):
                raise ValueError(f"CSV record {index} has {len(row)} fields; expected at most {len(fields)}.")
            passages.append((f"CSV record {index}", " | ".join(f"{key}: {val}" for key, val in zip(fields, row) if val.strip())))
    else:
        title = source.label
        passages = [("", paragraph) for paragraph in re.split(r"\n\s*\n", decode_text(data))]
    rows = []
    seen = set()
    for heading, text in passages:
        for chunk in wrap(normalize(text), width=1100):
            key = (heading, chunk)
            if key in seen:
                continue
            seen.add(key)
            rows.append({"position": len(rows) + 1, "heading": heading[:400], "text": chunk})
            if len(rows) > 2500:
                raise ValueError("The source contains more than 2,500 excerpts. Split it before importing.")
    if not rows and not (allow_empty_html and source.kind == "html"):
        raise ValueError("No readable text or data rows were found.")
    return title[:400], rows


def terms(text: str) -> set[str]:
    words = re.findall(r"[^\W_]+", text.casefold())
    return {WORD_FORMS.get(word, word.removesuffix("s") if len(word) > 4 else word)
            for word in words if len(word) >= 2 and word not in STOP_WORDS}


def rank(question: str, rows: Iterable[dict], limit: int = 6) -> list[dict]:
    wanted = terms(question)
    asks_for_date = bool(re.search(r"\b(?:when|dates?|deadline)\b", question, re.IGNORECASE))
    matches = []
    frequency: Counter[str] = Counter()
    count = 0
    for row in rows:
        count += 1
        body = wanted & terms(row["text"])
        heading = wanted & terms(row["heading"])
        title = wanted & terms(row["title"])
        frequency.update(body | heading | title)
        if body or heading:
            matches.append((row, body, heading - body, title - body - heading))
    weights = {word: 1 + math.log((count + 1) / (frequency[word] + 1)) for word in wanted}

    def relevance(match):
        row, body, heading, title = match
        score = (4 * sum(weights[word] for word in body) + 2 * sum(weights[word] for word in heading)
                 + sum(weights[word] for word in title))
        if asks_for_date and body and DATE_TEXT.search(row["text"]):
            score += 3
        return -score, row["position"], row["source_id"]

    return [row for row, *_ in sorted(matches, key=relevance)[:limit]]


def compare_versions(before: dict, after: dict, limit: int = 40):
    def passages(snapshot):
        return [(row["heading"], row["text"]) for row in snapshot["excerpts"]]

    previous, current = passages(before), passages(after)
    old_counts, new_counts = Counter(previous), Counter(current)
    added, removed = new_counts - old_counts, old_counts - new_counts

    def summary(changes):
        return {"count": sum(changes.values()), "excerpts": [
            {"heading": heading, "text": text} for heading, text in list(changes.elements())[:limit]
        ]}

    return {"added": summary(added), "removed": summary(removed),
            "before_title": before["title"], "after_title": after["title"],
            "reordered_only": not added and not removed and previous != current}


def comparison_report(source: dict, before: dict, after: dict, questions: Iterable[str]):
    """Report what changed in the saved text and in each question's top results."""
    def rows(snapshot):
        return [dict(excerpt, title=snapshot["title"], source_id=source["id"])
                for excerpt in snapshot["excerpts"]]

    def passage(row):
        return row["heading"], row["text"]

    old_rows, new_rows = rows(before), rows(after)
    old_text, new_text = {passage(row) for row in old_rows}, {passage(row) for row in new_rows}
    evidence = []
    for question in questions:
        old_matches = rank(question, old_rows, QUESTION_MATCH_LIMIT)
        new_matches = rank(question, new_rows, QUESTION_MATCH_LIMIT)
        old_keys = [passage(row) for row in old_matches]
        new_keys = [passage(row) for row in new_matches]
        if not old_keys and not new_keys:
            outcome = "no_matches"
        elif old_keys == new_keys:
            outcome = "same_matches"
        elif set(old_keys) - new_text or set(new_keys) - old_text:
            outcome = "text_changed"
        else:
            outcome = "ranking_changed"
        evidence.append({
            "question": question, "outcome": outcome,
            "before": [{"position": row["position"], "heading": row["heading"], "text": row["text"],
                        "changed": passage(row) not in new_text} for row in old_matches],
            "after": [{"position": row["position"], "heading": row["heading"], "text": row["text"],
                       "changed": passage(row) not in old_text} for row in new_matches],
        })

    def metadata(snapshot):
        return {key: snapshot[key] for key in ("version", "title", "saved_at")}

    report = {**compare_versions(before, after), "source": source, "before": metadata(before),
            "after": metadata(after), "match_limit": QUESTION_MATCH_LIMIT, "questions": evidence}
    return annotate_changes(report, old_rows, new_rows)


def comparison_example():
    source = InputSource("example:library", "Library notice (example)", "text")
    snapshots = []
    for version, (hours, news) in enumerate((("10:00 to 16:00", "Local maps"),
                                             ("09:00 to 17:00", "Wildlife photographs")), 1):
        text = (f"Saturday opening hours: {hours}.\n\n"
                "Readers may borrow six books at a time.\n\n"
                f"Exhibition: {news}.")
        title, excerpts = extract(source, text.encode())
        snapshots.append({"version": version, "title": title, "excerpts": excerpts, "saved_at": None})
    questions = ("What are the Saturday opening hours?", "How many books can I borrow?",
                 "Is bicycle parking available?")
    return comparison_report({"id": source.id, "label": source.label, "url": None}, *snapshots, questions)


class LocalGraph:
    """Source and excerpt nodes, written in one transaction per source."""

    def __init__(self):
        self.driver = GraphDatabase.driver(
            os.getenv("NEO4J_URI") or "bolt://127.0.0.1:17687",
            auth=(os.getenv("NEO4J_USERNAME") or "neo4j",
                  os.getenv("NEO4J_PASSWORD") or os.getenv("EVIDENCE_NEO4J_PASSWORD") or "evidence-local-only"),
            connection_timeout=3, max_transaction_retry_time=2,
        )
        self.database = os.getenv("NEO4J_DATABASE") or "neo4j"

    def source_list(self):
        with self.driver.session(database=self.database) as session:
            return [row.data() for row in session.run(
                "MATCH (s:LocalDataSource) RETURN s.id AS id, s.title AS title, s.label AS label, "
                "s.kind AS kind, s.url AS url, s.count AS count, coalesce(s.version,1) AS version, "
                "toString(s.ingested_at) AS saved_at ORDER BY toLower(s.title), s.id")]

    def saved_website(self, source_id: str):
        with self.driver.session(database=self.database) as session:
            row = session.run("MATCH (s:LocalDataSource {id:$id}) RETURN s.url AS url", id=source_id).single()
        if row and row["url"]:
            return InputSource(source_id, row["url"], "html", url=row["url"])
        return None

    def project_file_states(self, source_id):
        with self.driver.session(database=self.database) as session:
            return {row["id"]: row.data() for row in session.run(
                "MATCH (s:LocalDataSource) WHERE s.id STARTS WITH 'file:' AND ($id IS NULL OR s.id=$id) "
                "RETURN s.id AS id, s.content_hash AS hash, coalesce(s.version,1) AS version", id=source_id)}

    def publish(self, source: InputSource, title: str, rows: list[dict]):
        content_hash = digest([title, rows])

        def write(tx):
            current = tx.run(
                "MERGE (s:LocalDataSource {id:$id}) SET s.write_lock=coalesce(s.write_lock,0)+1 "
                "RETURN s.version AS version, s.title AS title, s.content_hash AS hash", id=source.id,
            ).single(strict=True)
            version = current["version"] or 0
            previous_hash = current["hash"]
            if version == 0 and current["title"] is not None:
                # Archive the contents already saved by earlier versions of the app.
                previous = [row.data() for row in tx.run(
                    "MATCH (:LocalDataSource {id:$id})-[:LOCAL_HAS_EXCERPT]->(e) "
                    "RETURN e.position AS position, e.heading AS heading, e.text AS text ORDER BY position", id=source.id,
                )]
                previous_hash = digest([current["title"], previous])
                tx.run(
                    "MATCH (s:LocalDataSource {id:$id}) SET s.version=1, s.content_hash=$hash "
                    "CREATE (s)-[:LOCAL_HAS_REVISION]->(r:LocalDataRevision "
                    "{version:1, title:s.title, count:s.count, saved_at:coalesce(s.ingested_at,datetime())}) "
                    "WITH s,r MATCH (s)-[:LOCAL_HAS_EXCERPT]->(e) CREATE (r)-[:LOCAL_HAS_EXCERPT]->(e)",
                    id=source.id, hash=previous_hash,
                ).consume()
                version = 1
            if previous_hash == content_hash:
                return {"version": version, "unchanged": True}

            tx.run("MATCH (:LocalDataSource {id:$id})-[active:LOCAL_HAS_EXCERPT]->() DELETE active",
                   id=source.id).consume()
            version += 1
            tx.run(
                "MATCH (s:LocalDataSource {id:$id}) SET s.title=$title, s.label=$label, s.kind=$kind, "
                "s.url=$url, s.count=$count, s.ingested_at=datetime(), s.version=$version, s.content_hash=$hash "
                "CREATE (s)-[:LOCAL_HAS_REVISION]->(r:LocalDataRevision "
                "{version:$version, title:$title, count:$count, saved_at:s.ingested_at}) "
                "WITH s,r UNWIND $rows AS row CREATE (r)-[:LOCAL_HAS_EXCERPT]->(e:LocalDataExcerpt "
                "{position:row.position, heading:row.heading, text:row.text}) CREATE (s)-[:LOCAL_HAS_EXCERPT]->(e)",
                id=source.id, title=title, label=source.label, kind=source.kind, url=source.url,
                count=len(rows), rows=rows, version=version, hash=content_hash,
            ).consume()
            return {"version": version, "unchanged": False}

        with self.driver.session(database=self.database) as session:
            session.run("CREATE CONSTRAINT local_data_source_id IF NOT EXISTS "
                        "FOR (s:LocalDataSource) REQUIRE s.id IS UNIQUE").consume()
            return session.execute_write(write)

    def history(self, source_id: str):
        with self.driver.session(database=self.database) as session:
            row = session.run(
                "MATCH (s:LocalDataSource {id:$id}) OPTIONAL MATCH (s)-[:LOCAL_HAS_REVISION]->(r:LocalDataRevision) "
                "WITH s,r ORDER BY r.version DESC "
                "RETURN s.title AS title, s.count AS count, toString(s.ingested_at) AS saved_at, "
                "collect(CASE WHEN r IS NULL THEN null ELSE "
                "{version:r.version, title:r.title, count:r.count, saved_at:toString(r.saved_at)} END) AS versions",
                id=source_id,
            ).single()
        if row is None:
            return None
        return row["versions"] or [{"version": 1, **{key: row[key] for key in ("title", "count", "saved_at")}}]

    def questions(self, source_id: str):
        with self.driver.session(database=self.database) as session:
            row = session.run(
                "MATCH (s:LocalDataSource {id:$id}) OPTIONAL MATCH (s)-[:LOCAL_SAVED_QUESTION]->(q:LocalDataQuestion) "
                "WITH s,q ORDER BY q.created_at, q.key "
                "RETURN s.id AS source_id, collect(CASE WHEN q IS NULL THEN null ELSE "
                "{key:q.key, question:q.question} END) AS questions",
                id=source_id,
            ).single()
        return row["questions"] if row is not None else None

    def save_question(self, source_id: str, question: str):
        with self.driver.session(database=self.database) as session:
            row = session.execute_write(lambda tx: tx.run(
                "MATCH (s:LocalDataSource {id:$id}) SET s.write_lock=coalesce(s.write_lock,0)+1 "
                "MERGE (s)-[:LOCAL_SAVED_QUESTION]->(q:LocalDataQuestion {key:$key}) "
                "ON CREATE SET q.question=$question, q.created_at=datetime() RETURN q.key AS key, q.question AS question",
                id=source_id, key=question.casefold(), question=question,
            ).single())
        return row.data() if row is not None else None

    def remove_question(self, source_id: str, key: str):
        with self.driver.session(database=self.database) as session:
            result = session.execute_write(lambda tx: tx.run(
                "MATCH (s:LocalDataSource {id:$id}) SET s.write_lock=coalesce(s.write_lock,0)+1 "
                "WITH s MATCH (s)-[saved:LOCAL_SAVED_QUESTION]->(q:LocalDataQuestion {key:$key}) "
                "DELETE saved, q RETURN count(*) AS removed", id=source_id, key=key,
            ).single())
        return bool(result and result["removed"])

    def compare(self, source_id: str, before: int, after: int):
        with self.driver.session(database=self.database) as session:
            records = session.run(
                "MATCH (s:LocalDataSource {id:$id})-[:LOCAL_HAS_REVISION]->(r:LocalDataRevision) "
                "WHERE r.version IN $versions OPTIONAL MATCH (r)-[:LOCAL_HAS_EXCERPT]->(e:LocalDataExcerpt) "
                "WITH s,r,e ORDER BY e.position "
                "RETURN r.version AS version, r.title AS title, toString(r.saved_at) AS saved_at, "
                "s.label AS label, s.url AS url, collect(e{.position,.heading,.text}) AS excerpts",
                id=source_id, versions=[before, after],
            )
            versions = {record["version"]: record.data() for record in records}
        if before not in versions or after not in versions:
            return None
        source = {"id": source_id, "label": versions[after]["label"], "url": versions[after]["url"]}
        questions = (item["question"] for item in self.questions(source_id) or ())
        return comparison_report(source, versions[before], versions[after], questions)

    def current_excerpts(self, source_id: str | None):
        with self.driver.session(database=self.database) as session:
            rows = session.run("MATCH (s:LocalDataSource)-[:LOCAL_HAS_EXCERPT]->(e:LocalDataExcerpt) "
                               "WHERE $source_id IS NULL OR s.id = $source_id "
                               "RETURN s.id AS source_id, s.title AS title, s.url AS url, s.label AS label, "
                               "toString(s.ingested_at) AS saved_at, e.position AS position, "
                               "e.heading AS heading, e.text AS text ORDER BY s.id, e.position", source_id=source_id)
            return [row.data() for row in rows]

    def search(self, question: str, source_id: str | None):
        return rank(question, self.current_excerpts(source_id)) if terms(question) else []

    def browse(self, source_id: str, offset: int, limit: int):
        with self.driver.session(database=self.database) as session:
            record = session.run(
                "MATCH (s:LocalDataSource {id:$source_id}) "
                "CALL (s) { MATCH (s)-[:LOCAL_HAS_EXCERPT]->(e:LocalDataExcerpt) "
                "WITH e ORDER BY e.position SKIP $offset LIMIT $limit "
                "RETURN collect({position:e.position, heading:e.heading, text:e.text}) AS excerpts } "
                "RETURN s.count AS total, s.title AS title, s.label AS label, s.url AS url, excerpts",
                source_id=source_id, offset=offset, limit=limit,
            ).single()
        if record is None:
            return None
        return {"total": record["total"], "matches": [
            dict(excerpt, source_id=source_id, title=record["title"], label=record["label"], url=record["url"])
            for excerpt in record["excerpts"]
        ]}
