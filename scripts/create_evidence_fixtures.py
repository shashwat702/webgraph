"""Rebuild the bundled synthetic corpus and separately authored expected labels.

Expected labels do not call the parser, extractor or lifecycle code.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src/evidence_graph/fixtures"
ROOT.mkdir(parents=True, exist_ok=True)
ADMISSIONS = "https://synthetic.example/admissions"
MIRROR = "https://synthetic.example/bulletin"
TABLE = "https://synthetic.example/scholarships"
RIVAL = "https://synthetic.example/west-notice"
INTRO = "<h1>Campus: North</h1><h2>Program: BSc AI</h2><h3>Cycle: 2027</h3>"
SOUTH = INTRO.replace("North", "South")
WEST = INTRO.replace("North", "West")
DEADLINE = "<p>Application deadline: 2027-06-01.</p>"
NOTE = "<p>Contact the admissions office for accessibility support.</p>"
TABLE_HTML = ('<h1>Campus: North</h1><h2>Scholarship: Merit</h2><table>'
    '<tr><th>Scholarship</th><th>Scholarship deadline | Cycle: 2027</th></tr>'
    '<tr><th scope="row">Scholarship: Merit</th><td>2027-04-15</td></tr></table>')
items = []


def label(campus, location="block:0", deadline="2027-06-01", *, scholarship=False,
          cycle="2027", columns=None, row=""):
    return {"kind": "SCHOLARSHIP_DEADLINE" if scholarship else "APPLICATION_DEADLINE",
        "campus": campus, "subject": "Merit" if scholarship else "BSc AI", "cycle": cycle,
        "deadline": deadline, "location": location,
        "heading_path": [f"Campus: {campus}", "Scholarship: Merit" if scholarship else "Program: BSc AI"] +
                        ([] if scholarship else [f"Cycle: {cycle}"]),
        "column_headers": columns or [], "row_label": row}


def add(id, source, revision, title, html, expected, fail_once=False):
    filename = id + ".html"
    (ROOT / filename).write_text("<!doctype html><html><body>" + html + "</body></html>\n", encoding="utf-8")
    items.append(dict(id=id, source=source, revision=revision, title=title,
                      file=filename, expected=expected, fail_once=fail_once))


add("01-initial", ADMISSIONS, "r1", "Initial admissions page", INTRO + DEADLINE + NOTE, [label("North")])
add("02-heading", ADMISSIONS, "r2", "Heading-only change: North to South", SOUTH + DEADLINE + NOTE, [label("South")])
add("03-unrelated", ADMISSIONS, "r3", "Unrelated paragraph edit", SOUTH + DEADLINE + NOTE.replace("Contact", "Please contact"), [label("South")])
add("04-move", ADMISSIONS, "r4", "Move the identical deadline block", SOUTH + NOTE.replace("Contact", "Please contact") + DEADLINE, [label("South", "block:1")])
add("05-duplicate", ADMISSIONS, "r5", "Duplicate text in a different campus section", SOUTH + NOTE.replace("Contact", "Please contact") + DEADLINE + WEST + DEADLINE,
    [label("South", "block:1"), label("West", "block:2")])
add("06-table", TABLE, "r1", "Initial scholarship table", TABLE_HTML,
    [label("North", "table:0/row:1/cell:1", "2027-04-15", scholarship=True,
           columns=["Scholarship deadline | Cycle: 2027"], row="Scholarship: Merit")])
add("07-column", TABLE, "r2", "Column-header-only change: cycle 2028", TABLE_HTML.replace("Cycle: 2027", "Cycle: 2028"),
    [label("North", "table:0/row:1/cell:1", "2027-04-15", scholarship=True, cycle="2028",
           columns=["Scholarship deadline | Cycle: 2028"], row="Scholarship: Merit")])
add("08-second-source", MIRROR, "r1", "Second source supports South", SOUTH + DEADLINE, [label("South")])
add("09-remove-one", ADMISSIONS, "r6", "Remove one of two South supports", WEST + DEADLINE, [label("West")])
add("10-remove-last", MIRROR, "r2", "Remove the last South support", "<h1>Bulletin</h1><p>No current deadlines.</p>", [])
add("11-conflict", RIVAL, "r1", "Conflicting West deadline", WEST + DEADLINE.replace("06-01", "06-15"), [label("West", deadline="2027-06-15")])
add("12-failure-retry", ADMISSIONS, "r7", "Fail once, then retry a new deadline", WEST + DEADLINE.replace("06-01", "06-20") + "<p>[FAIL_ONCE] Simulated extraction outage.</p>", [label("West", deadline="2027-06-20")], True)
add("13-remove-conflict", RIVAL, "r2", "Retire the conflicting notice", "<h1>Notice withdrawn</h1>", [])
add("14-unsupported-table", "https://synthetic.example/ambiguous", "r1", "Unsupported merged table cells", TABLE_HTML.replace('<td>', '<td colspan="2">'), [])
add("15-total-removal", ADMISSIONS, "r8", "Remove the final West deadline", "<h1>No active applications</h1>", [])
add("16-empty-graph", TABLE, "r3", "Remove last scholarship support", "<h1>Scholarships closed</h1>", [])
(ROOT / "manifest.json").write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")
