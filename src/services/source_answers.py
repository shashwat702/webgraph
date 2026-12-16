"""Extract answers and retain the exact passage or table row used as evidence."""

import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from time import monotonic

from services.local_data import normalize, rank, terms
from services.nse_report import lookup_price, price_request
from services.site_lookup import expanded, explore

MAX_WORDS = {"highest", "maximum", "largest", "greatest", "costliest", "cheapest", "lowest",
             "minimum", "smallest", "tallest", "longest", "max", "min", "expensive"}
MIN_WORDS = {"lowest", "minimum", "smallest", "cheapest", "min"}
GENERIC = terms("give find list please get available named name contain details according website "
                "each their much many most least value among across all reported")
NUMBER = re.compile(r"^\s*([^\d+\-.,]*)\s*([+-]?(?:\d[\d,]*)(?:\.\d+)?)\s*([^\d]*)$")
MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DATE = re.compile(r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{1,2}(?:st|nd|rd|th)?\s+" + MONTH + "|" + MONTH + r"\s+\d{1,4}|\d{1,2}:\d{2}|\d{1,2}\s*(?:am|pm))\b", re.I)


def fields(text):
    parts = text.split(" | ")
    if len(parts) < 2 or not all(": " in part for part in parts):
        return {}
    return dict(part.split(": ", 1) for part in parts)


def numeric(value):
    match = NUMBER.fullmatch(value)
    if not match or (match[1].strip() and not re.fullmatch(r"[$€£¥₹₩₽₺₫₪₦₱₴]|[A-Z]{3}|Rs\.?", match[1].strip())):
        return None
    try:
        return Decimal(match[2].replace(",", "")), normalize(match[1] + match[3]).casefold()
    except InvalidOperation:
        return None


def extreme_answer(question, rows):
    words = terms(question)
    wanted = words - MAX_WORDS - GENERIC
    groups = defaultdict(list)
    for row in rows:
        cells = fields(row["text"])
        if not cells:
            continue
        heading = "" if row["heading"].startswith("CSV record ") else row["heading"]
        groups[row["source_id"], row.get("url"), heading, tuple(cells)].append((row, cells))
    answers = []
    for (_, _, heading, headers), records in groups.items():
        numeric_cols = [key for key in headers if any(numeric(cells[key]) for _, cells in records)
                        and not terms(key) & {"id", "code", "year", "serial", "rank"}]
        if not numeric_cols:
            continue
        scores = {key: len(expanded(wanted) & terms(key)) for key in numeric_cols}
        best = max(scores.values())
        columns = [key for key in numeric_cols if scores[key] == best]
        if len(columns) != 1:
            continue
        column = columns[0]
        data = []
        for row, cells in records:
            context = expanded(terms(" ".join([row["title"], heading, *headers, *cells.values()])))
            if any(not expanded({w}) & context for w in wanted):
                continue
            result = numeric(cells[column])
            if result:
                data.append((result, row, cells))
        if not data or len({unit for (value, unit), _, _ in data}) != 1:
            continue
        largest = not bool(words & MIN_WORDS)
        winner = (max if largest else min)(value for (value, _), _, _ in data)
        winners = [(row, cells) for (value, _), row, cells in data if value == winner]
        names = []
        for row, cells in winners[:5]:
            label = next((v for k, v in cells.items() if k != column and v and not numeric(v)), None)
            names.append(label or f"Excerpt {row['position']}")
        row, cells = winners[0]
        label = ", ".join(names) + (f" and {len(winners)-5} others" if len(winners) > 5 else "")
        title = row["title"] + (f" / {heading}" if heading else "")
        text = f"{label} — {column}: {cells[column]}. {'Highest' if largest else 'Lowest'} among {len(data)} matching numeric rows in {title}."
        answers.append({"text": text, "citation": row, "check":
                        f"Compared {len(data)} matching numeric rows in the {column} column after checking their units. "
                        f"{len(winners)} row(s) shared the selected value."})
    return answers[0] if len(answers) == 1 else None


def short_fact(sentence, wanted):
    """Return the stated value when the other half of a sentence restates the question."""
    for separator in (r":\s+", r"\s+(?:is|are|was|were)\s+"):
        parts = re.split(separator, sentence.rstrip(".!?"), maxsplit=1, flags=re.I)
        if len(parts) != 2 or not all(parts):
            continue
        left, right = parts
        if wanted <= expanded(terms(left)) and terms(right) - wanted:
            return right.strip()
        if wanted <= expanded(terms(right)) and terms(left) - wanted:
            return left.strip()
    return sentence.strip()


def passage_answer(question, rows):
    wanted = terms(question) - GENERIC
    if not wanted:
        return None
    asks_when = bool(re.search(r"\b(when|date|deadline|time)\b", question, re.I))
    asks_number = bool(re.search(r"\b(how much|how many|price|amount|percentage|cutoff|cut-off)\b", question, re.I))
    asks_number = asks_number and not re.search(r"\b(why|define|meaning|rule|how does|price bands?)\b", question, re.I)
    for row in rows:
        if not row.get("directory") or asks_when or asks_number:
            continue
        path_topics = terms((row.get("url") or "").rsplit("/", 1)[-1])
        topics = terms(row["heading"]) | path_topics
        if wanted & topics and wanted <= (topics | terms(row["title"])):
            examples = ", ".join(row["directory"][:3])
            return {"text": f"The source lists separate documents, including {examples}. Select an entry on the linked page to read its document.",
                    "citation": row, "check": "Matched the question to the directory heading or address and used the document names listed on that page."}
    query = " ".join(sorted(expanded(wanted)))
    ranked = rank(query, rows, 60)
    choices = []
    for order, row in enumerate(ranked):
        title = terms(row["title"])
        heading = terms(row["heading"])
        if row["heading"] == "Page title" or row.get("directory"):
            continue
        cells = fields(row["text"])
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", row["text"]):
            body = terms(sentence)
            focus = wanted - title or wanted
            hits = sum(bool(expanded({w}) & (body | heading)) for w in focus)
            covered = sum(bool(expanded({w}) & (body | heading | title)) for w in wanted)
            if not hits or covered < len(wanted) or not body - wanted:
                continue
            if asks_when and not DATE.search(sentence):
                continue
            if asks_number and not re.search(r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\b", sentence, re.I):
                continue
            if re.search(r"\b(?:login|log in|home)\b.*\b(?:FAQs?|contact|login)\b", sentence, re.I):
                continue
            if not cells and (len(body) < 4 and not re.search(r"[:=]|\d|\b(?:is|are|was|were)\b", sentence, re.I)):
                continue
            if not cells and len(sentence) > 650:
                continue
            if not cells and ":" not in sentence and not re.search(r"[.!?]$|\d", sentence) and not heading:
                continue
            statement = sentence.strip() if cells else short_fact(sentence, wanted)
            if cells:
                # The field/value pair answers the question. The entire row stays attached.
                targets = [key for key in cells if expanded(wanted) & terms(key)]
                entities = any(wanted & terms(value) for value in cells.values())
                if len(targets) == 1 and entities:
                    statement = f"{targets[0]}: {cells[targets[0]]}"
                if targets and not entities and any(
                    other != row and other.get("url") == row.get("url") and other["source_id"] == row["source_id"]
                    and fields(other["text"]).keys() == cells.keys() for other in ranked
                ):
                    continue
            score = (hits / len(focus), len(focus & body), bool(cells), -order)
            choices.append((score, statement, row))
    if not choices:
        return None
    _, text, citation = max(choices, key=lambda item: item[0])
    check = ("Matched the question terms to the table row and its headings."
             if fields(citation["text"]) else "Matched the question terms to the passage, its heading and the source title.")
    if asks_when:
        check += " The selected text contains a date or time expression."
    if asks_number:
        check += " The selected text contains a number expression."
    return {"text": text, "citation": citation, "check": check}


def answer_question(question, saved, source_id=None):
    base = {"answer": None, "matches": [], "links": [], "checks": []}
    if not terms(question):
        return {**base, "note": "Enter a specific question."}
    matches = rank(question, saved)
    roots = {row["source_id"]: row["url"] for row in saved if row.get("url")}
    # An all-source search can include files as well as websites. Use the most relevant
    # website if the library contains several, keeping the evidence source explicit.
    selected = source_id or next((r["source_id"] for r in matches if r.get("url")), next(iter(roots), None))
    root = roots.get(selected)
    deadline = monotonic() + 20
    links = []
    rows = saved
    checks = []
    if root:
        request = price_request(root, question)
        if request:
            result = lookup_price(root, selected, question, request, deadline)
            if not result["matches"]:
                result["matches"] = matches
            return {**result, "searched_url": root}
        fresh, links, fetched = explore(root, selected, question, deadline)
        documents = {row["label"] for row in fresh}
        checks.append(f"Website documents with readable excerpts in this lookup: {len(documents)}.")
        # Keep saved text available when a current page is unreadable. Never mix old
        # rows with current rows from the same successfully retrieved document.
        rows = [r for r in saved if r.get("url") not in fetched] + fresh
    matches = rank(question, rows)
    extreme = bool(terms(question) & MAX_WORDS)
    answer = extreme_answer(question, rows) if extreme else passage_answer(question, rows)
    if extreme and not answer:
        explicit = [r for r in rows if terms(question) & MAX_WORDS & terms(r["text"]) and
                    re.search(r"\d", r["text"]) and not fields(r["text"])]
        answer = passage_answer(question, explicit)
    if answer:
        citation = answer["citation"]
        matches = [citation] + [r for r in matches if r != citation][:5]
    checks.append(f"Ranked passages by their match to the question across {len(rows)} available excerpts.")
    note = ("The available evidence does not establish a single comparable ranking for this question."
            if extreme else "The available passages do not establish an answer to this question.")
    return {"answer": answer, "matches": matches, "links": links if not answer else [],
            "checks": checks, "searched_url": root, "note": None if answer else note}
