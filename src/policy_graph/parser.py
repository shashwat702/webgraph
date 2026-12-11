"""Reuse the deterministic block parser; conservatively retain uncovered prose."""
from bs4 import BeautifulSoup
from evidence_graph.models import Block
from evidence_graph.parser import normalize, parse_html


def parse_policy_html(html):
    if html.strip() and not html.lstrip().startswith("<"):
        raise ValueError("Policy input must be HTML")
    blocks = parse_html(html)
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template"]): tag.decompose()
    for tag in list(soup.select('[hidden], [aria-hidden="true"]')): tag.decompose()
    uncovered = []
    for string in soup.find_all(string=True):
        if not normalize(str(string)) or string.find_parent(["head", "p", "li", "table", "h1", "h2", "h3", "h4", "h5", "h6"]):
            continue
        # Declarations and HTML comments are not visible policy prose.
        if type(string).__name__ != "NavigableString": continue
        uncovered.append(str(string))
    if uncovered:
        blocks.append(Block(location="unsupported:uncovered", text=normalize(" ".join(uncovered)),
                            issue="Visible prose outside supported extraction tags"))
    return blocks
