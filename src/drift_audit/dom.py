"""A bounded DOM view with addresses into the unmodified source snapshot."""
from dataclasses import dataclass
from html import escape
import re

from bs4 import BeautifulSoup, Comment, Doctype, NavigableString, ProcessingInstruction, Tag

from evidence_graph.parser import normalize
from .schema import IDENTITIES, Rule, label

MAX_HTML = 200_000
MAX_NODES = 3_000
SKIP = {"script", "style", "noscript", "template", "iframe", "svg", "math", "object", "head"}
RENDER = set("main section article div h1 h2 h3 h4 h5 h6 p table caption thead tbody tfoot tr th td ul ol li dl dt dd span strong b em small br".split())


def matches(tag, selector):
    name, _, css_class = selector.partition(".")
    return tag.name == name and (not css_class or css_class in tag.get("class", []))


@dataclass
class Row:
    record: Tag
    identity: Tag
    scope: Tag | None
    pairs: list[tuple[Tag, Tag]]
    caption: Tag | None = None


class Document:
    def __init__(self, html):
        if len(html) > MAX_HTML:
            raise ValueError("Snapshot exceeds the HTML size limit")
        self.html = html
        self.soup = BeautifulSoup(html, "html.parser")
        self.nodes = {}
        self.paths = {}
        self.context = {}
        self.hidden = set()
        self._walk(self.soup, "", (), False)

    def _walk(self, parent, prefix, headings, hidden, depth=0):
        if depth > 60:
            raise ValueError("HTML nesting exceeds the snapshot limit")
        for index, node in enumerate(parent.find_all(recursive=False)):
            path = f"{prefix}/{index}"
            self.nodes[path] = node
            self.paths[id(node)] = path
            if len(self.nodes) > MAX_NODES:
                raise ValueError("Snapshot exceeds the DOM size limit")
            invisible = hidden or node.name in SKIP or node.has_attr("hidden") or node.get("aria-hidden") == "true"
            if invisible:
                self.hidden.add(id(node))
            elif re.fullmatch(r"h[1-6]", node.name) and not node.find_parent(["article", "li", "table"]):
                level = int(node.name[1])
                headings = tuple(h for h in headings if int(h.name[1]) < level) + (node,)
            self.context[id(node)] = headings
            inside = self._walk(node, path, headings, invisible, depth + 1)
            if node.name not in {"main", "section", "article", "li", "table", "ul", "ol"} and not invisible:
                headings = inside
        return headings

    def visible(self, tag):
        return id(tag) not in self.hidden

    def text(self, node):
        return normalize(" ".join(str(s) for s in node.strings
                                  if self.visible(s.parent)))

    def ref(self, node):
        text = self.text(node)
        return {"path": self.paths[id(node)], "line": node.sourceline, "column": node.sourcepos,
                "start": 0, "end": len(text), "quote": text}

    def resolves(self, ref):
        node = self.nodes.get(ref["path"])
        return node is not None and self.visible(node) and self.ref(node) == ref

    def scope(self, node):
        return next((h for h in reversed(self.context[id(node)]) if h.name == "h2" and self.text(h)), None)

    def layouts(self):
        visible = [n for n in self.nodes.values() if self.visible(n)]
        if any(n.name == "table" for n in visible):
            yield "table", "table", "tr", "schema_header"
        for record in ("article", "li"):
            repeats = [n for n in visible if n.name == record and n.find("dl")]
            if not repeats:
                continue
            for identity in ("h2", "h3", "h4", "strong"):
                if not any(any(matches(n, identity) and self.visible(n) for n in r.find_all(True)) for r in repeats):
                    continue
                # Prefer the tightest boundary that covers every repeated record.
                for boundary in ("section", "ul", "ol", "main", "div"):
                    if all(r.find_parent(boundary) for r in repeats):
                        yield "pairs", boundary, record, identity

    def rows(self, rule: Rule):
        visible = [n for n in self.nodes.values() if self.visible(n)]
        boundaries = [n for n in visible if matches(n, rule.boundary)]
        if not boundaries:
            raise ValueError(f"Missing record boundary: {rule.boundary}")
        rows = []
        if rule.layout == "table":
            for table in boundaries:
                rows.extend(self._table(table, rule))
        else:
            records = [n for n in visible if matches(n, rule.record) and
                       any(matches(parent, rule.boundary) for parent in n.parents)]
            for record in records:
                rows.append(self._pairs(record, rule))
        if not rows:
            raise ValueError("No records found under the rule boundary")
        if len(rows) > 100:
            raise ValueError("More than 100 records under the rule boundary")
        keys = [(self.text(row.scope).casefold() if row.scope is not None else "",
                 self.text(row.identity).casefold()) for row in rows]
        if any(not identity for _, identity in keys) or len(set(keys)) != len(keys):
            raise ValueError("Blank or duplicate entity identity within a scope")
        return rows

    def uncovered_surfaces(self, rule, record_paths):
        records = [self.nodes[path] for path in record_paths]
        containers = {id(r.find_parent("table")) for r in records} if rule.layout == "table" else {id(r) for r in records}
        return [self.ref(tag)["path"] for tag in self.nodes.values()
                if self.visible(tag) and id(tag) not in containers
                and (tag.name == "table" or tag.name in {"article", "li"}
                     and any(self.visible(dl) for dl in tag.find_all("dl")))]

    def _table(self, table, rule):
        if table.find("table"):
            raise ValueError("Nested tables require review")
        rows = [r for r in table.find_all("tr") if self.visible(r)]
        if not rows or any(r.parent.name not in {"table", "thead", "tbody"} for r in rows):
            raise ValueError("Expected one header row and ordinary body rows")
        cells = [[c for c in r.find_all(["th", "td"], recursive=False) if self.visible(c)] for r in rows]
        headers, *body = cells
        if (not 2 <= len(headers) <= 9 or any(h.name != "th" or h.get("scope") not in (None, "col") for h in headers)
                or any(len(r) != len(headers) for r in body)
                or any(c.has_attr(attr) for r in cells for c in r for attr in ("rowspan", "colspan", "headers"))):
            raise ValueError("Ragged, spanning, or multi-header tables require review")
        indices = [i for i, h in enumerate(headers) if label(self.text(h)) in map(label, IDENTITIES[rule.domain])]
        if len(indices) != 1:
            raise ValueError("Expected exactly one identifiable entity column")
        index = indices[0]
        caption = table.find("caption", recursive=False)
        if caption is not None and not self.visible(caption):
            caption = None
        result = []
        for r, cells in zip(rows[1:], body, strict=True):
            if not matches(r, rule.record):
                continue
            if any(c.name != "td" and (i != index or c.get("scope") not in (None, "row"))
                   for i, c in enumerate(cells)):
                raise ValueError("A body row contains a header outside the entity column")
            result.append(Row(r, cells[index], self.scope(table),
                              [(h, c) for i, (h, c) in enumerate(zip(headers, cells, strict=True)) if i != index],
                              caption))
        return result

    def _pairs(self, record, rule):
        if any(matches(parent, rule.record) for parent in record.parents) or record.find(["table", "article", "li"]):
            raise ValueError("Nested repeated records require review")
        lists = [n for n in record.find_all("dl") if self.visible(n)]
        if len(lists) != 1:
            raise ValueError("Expected one definition list per repeated record")
        identities = [n for n in record.find_all(True) if self.visible(n) and matches(n, rule.identity)
                      and n.find_parent("dl") is None]
        if len(identities) != 1:
            raise ValueError("Expected one entity heading per repeated record")
        children = [n for n in lists[0].find_all(recursive=False) if self.visible(n)]
        # Definition lists also permit one div wrapper around each dt/dd pair.
        children = [inner for n in children for inner in
                    ([t for t in n.find_all(recursive=False) if self.visible(t)] if n.name == "div" else [n])]
        if not 2 <= len(children) <= 16 or [n.name for n in children] != ["dt", "dd"] * (len(children) // 2):
            raise ValueError("Definition list must contain unambiguous label/value pairs")
        pairs = list(zip(children[::2], children[1::2], strict=True))
        if any(heading.parent is not value.parent for heading, value in pairs):
            raise ValueError("Definition labels and values must share a pair container")
        return Row(record, identities[0], self.scope(record), pairs)

    def preview(self, marks):
        roles = {}
        for role, ref in marks.items():
            if self.resolves(ref):
                roles.setdefault(ref["path"], []).append(role)

        def render(node):
            if isinstance(node, (Comment, Doctype, ProcessingInstruction)):
                return ""
            if isinstance(node, NavigableString):
                return escape(str(node))
            if not self.visible(node):
                return ""
            body = "".join(render(child) for child in node.children)
            if node.name in {"html", "body", "[document]"}:
                return body
            name = node.name if node.name in RENDER else "span"
            class_names = escape(" ".join(f"mark-{role}" for role in roles.get(self.paths[id(node)], [])), quote=True)
            if name == "br":
                return "<br>"
            return f'<{name} class="{class_names}">{body}</{name}>'

        return render(self.soup)
