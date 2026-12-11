"""Synthetic corpus specification and hand-labeled normalized policy values.

Labels are declared here, never obtained by calling the extractor or normalizer.
The generator materializes bundled HTML; ordinary startup never generates data.
"""
from pathlib import Path
from .contract import Profile, Scope

ROOT = Path(__file__).resolve().parent / "fixtures"
BASE_SCOPE = {"institution": "Synthetic University", "campus": "Vellore", "program": "BSc AI", "intake": "2027", "round": "General"}
BASE_RULES = [("Minimum score", "70%"), ("Application deadline", "2027-06-30"),
    ("Required documents", "Transcript"), ("Waiver alternatives", "none"), ("Application fee", "INR 1,200.00")]
BASE_LABELS = {"MINIMUM_SCORE": {"percent": 70.0}, "APPLICATION_DEADLINE": {"date": "2027-06-30"},
    "REQUIRED_DOCUMENT": {"documents": ["transcript"]}, "WAIVER": {"alternatives": []},
    "APPLICATION_FEE": {"currency": "INR", "amount": "1200.00"}}
FIXTURES = []


def headings(scope, effective=True):
    result = "".join(f"<h{i}>{key.title()}: {scope[key]}</h{i}>" for i, key in enumerate(BASE_SCOPE, 1))
    return result + ("<h6>Effective from: 2027-01-01</h6>" if effective else "")


def add(id, source, revision, title, *, campus="Vellore", rules=None, labels=None, scope=None, html=None):
    scope = scope or {**BASE_SCOPE, "campus": campus}
    html = html if html is not None else headings(scope) + "".join(f"<p>{label}: {value}.</p>" for label, value in (BASE_RULES if rules is None else rules))
    FIXTURES.append({"id": id, "source": f"https://synthetic.example/policy/{source}", "revision": revision,
        "title": title, "scope": scope, "file": id + ".html", "html_spec": "<!doctype html><html><body>" + html + "</body></html>",
        "expected": [{"kind": k, "scope": scope, "value": v} for k, v in (BASE_LABELS if labels is None else labels).items()]})


add("vellore-70", "z-vellore", "r1", "Vellore: initial cutoff 70%")
add("vellore-75", "z-vellore", "r2", "Vellore: cutoff becomes 75%", rules=[("Minimum score", "75%"), *BASE_RULES[1:]], labels={**BASE_LABELS, "MINIMUM_SCORE": {"percent": 75.0}})
add("chennai-70", "a-chennai", "r1", "Chennai: independent policy", campus="Chennai")
add("chennai-three-edits", "a-chennai", "r2", "Chennai: three complementary edits", campus="Chennai",
    rules=[("Minimum score", "75%"), ("Application deadline", "2027-07-15"), ("Required documents", "Transcript; Portfolio"), *BASE_RULES[3:]],
    labels={**BASE_LABELS, "MINIMUM_SCORE": {"percent": 75.0}, "APPLICATION_DEADLINE": {"date": "2027-07-15"}, "REQUIRED_DOCUMENT": {"documents": ["portfolio", "transcript"]}})
add("trichy-missing", "trichy", "r1", "Trichy: document policy is missing", campus="Trichy",
    rules=[r for r in BASE_RULES if r[0] != "Required documents"], labels={k: v for k, v in BASE_LABELS.items() if k != "REQUIRED_DOCUMENT"})
add("trichy-documents", "trichy", "r2", "Trichy: previously missing documents appear", campus="Trichy")
add("second-70", "support", "r1", "Second source supports Vellore 70%", rules=BASE_RULES[:1], labels={"MINIMUM_SCORE": {"percent": 70.0}})
add("conflicting-75", "conflict", "r1", "Second source conflicts at 75%", rules=[("Minimum score", "75%")], labels={"MINIMUM_SCORE": {"percent": 75.0}})
add("support-removed", "support", "r2", "Supporting source removed", rules=[], labels={})
add("conflict-removed", "conflict", "r2", "Conflicting source removed", rules=[], labels={})
add("vellore-no-score", "z-vellore", "r3", "Vellore cutoff support removed", rules=BASE_RULES[1:], labels={k: v for k, v in BASE_LABELS.items() if k != "MINIMUM_SCORE"})
add("vellore-move", "z-vellore", "r4", "Identical rules move to different positions", rules=list(reversed(BASE_RULES)))
add("vellore-unrelated", "z-vellore", "r5", "Unrelated information edit", html=headings(BASE_SCOPE) + "".join(f"<p>{a}: {b}.</p>" for a, b in BASE_RULES) + '<p>Information: contact support.</p>')
add("vellore-retry", "z-vellore", "retry", "Fail once before atomic publication, then retry", html=headings(BASE_SCOPE) + "".join(f"<p>{a}: {b}.</p>" for a, b in BASE_RULES) + '<p>Information: [FAIL_ONCE] outage simulation.</p>')
add("failure", "failed-notice", "r1", "Persistent extraction failure stays pending", rules=[("Minimum score", "75% [FAIL_ALWAYS]")], labels={})
add("heading-vellore", "scope-heading", "r1", "Heading context: Vellore", rules=BASE_RULES[:1], labels={"MINIMUM_SCORE": {"percent": 70.0}})
add("heading-chennai", "scope-heading", "r2", "Only campus heading changes to Chennai", campus="Chennai", rules=BASE_RULES[:1], labels={"MINIMUM_SCORE": {"percent": 70.0}})
table_scope = {k: v for k, v in BASE_SCOPE.items() if k != "intake"}
table_heading = '<h1>Institution: Synthetic University</h1><h2>Campus: Vellore</h2><h3>Program: BSc AI</h3><h4>Round: General</h4>'
table = '<table><caption>Admissions policy</caption><tr><th>Program</th><th>Minimum score | Intake: 2027</th></tr><tr><th scope="row">Program: BSc AI</th><td>70%</td></tr></table>'
add("table-2027", "table", "r1", "Table with intake in column context", html=table_heading + table, labels={"MINIMUM_SCORE": {"percent": 70.0}})
add("table-2028", "table", "r2", "Only column header intake changes", scope={**BASE_SCOPE, "intake": "2028"}, html=table_heading + table.replace("2027", "2028"), labels={"MINIMUM_SCORE": {"percent": 70.0}})
add("ambiguous-scope", "ambiguous", "r1", "Ambiguous campus widens affected policy keys", campus="Vellore / Chennai", rules=BASE_RULES[:1], labels={})
add("unsupported-table", "unsupported", "r1", "Merged table layout is unsupported", html=table_heading + table.replace('<td>', '<td colspan="2">'), labels={})
add("deadline-baseline", "deadline", "r1", "Known expired deadline independently settles AND", rules=[BASE_RULES[0], ("Application deadline", "2027-05-01"), *BASE_RULES[2:]], labels={**BASE_LABELS, "APPLICATION_DEADLINE": {"date": "2027-05-01"}})
add("deadline-cutoff-edit", "deadline", "r2", "Pending cutoff cannot undo verified expired deadline", rules=[("Minimum score", "75%"), ("Application deadline", "2027-05-01"), *BASE_RULES[2:]], labels={**BASE_LABELS, "MINIMUM_SCORE": {"percent": 75.0}, "APPLICATION_DEADLINE": {"date": "2027-05-01"}})
add("waiver", "waiver", "r1", "Explicit document OR alternative", rules=[*BASE_RULES[:2], ("Required documents", "Transcript; English test"), ("Waiver alternatives", "English test => Medium of instruction certificate"), BASE_RULES[-1]],
    labels={**BASE_LABELS, "REQUIRED_DOCUMENT": {"documents": ["english test", "transcript"]}, "WAIVER": {"alternatives": [{"document": "english test", "alternative": "medium of instruction certificate"}]}})
duplicate = headings(BASE_SCOPE) + '<p>Minimum score: 70%.</p>' + headings({**BASE_SCOPE, "campus": "Chennai"}) + '<p>Minimum score: 70%.</p>'
add("duplicate-context", "duplicate", "r1", "Duplicate text in independent campus sections", html=duplicate, labels={})
FIXTURES[-1]["expected"] = [{"kind": "MINIMUM_SCORE", "scope": {**BASE_SCOPE, "campus": c}, "value": {"percent": 70.0}} for c in ("Vellore", "Chennai")]


def fixture(id):
    return next(f for f in FIXTURES if f["id"] == id)


def html(id):
    return (ROOT / fixture(id)["file"]).read_text(encoding="utf-8")


def profile(id, campus="Vellore", score=72, documents=("Transcript",), application_date="2027-06-01", **scope):
    return Profile(id=id, scope=Scope(**{**BASE_SCOPE, "campus": campus, **scope}), score=score,
                   documents=documents, application_date=application_date).model_dump(mode="json")


PROFILES = [profile("vellore-72"), profile("chennai-90", "Chennai", 90), profile("trichy-waiting-documents", "Trichy", 85),
            profile("waiver-profile", score=85, documents=("Transcript", "Medium of instruction certificate"))]
SCENARIOS = {
    "cutoff-flip": {"title": "70% to 75% cutoff; unrelated Chennai stays unchanged", "baseline": ["vellore-70", "chennai-70"], "observed": ["vellore-75", "chennai-70"], "profiles": PROFILES[:2]},
    "shared-impact": {"title": "20 one-call cases versus 100 three-call cases", "baseline": ["vellore-70", "chennai-70"], "observed": ["vellore-75", "chennai-three-edits"],
        "profiles": [profile(f"v-{i:03}") for i in range(20)] + [profile(f"c-{i:03}", "Chennai", 90, documents=("Transcript", "Portfolio")) for i in range(100)]},
    "deadline-short-circuit": {"title": "Verified expired deadline settles despite pending cutoff", "baseline": ["deadline-baseline"], "observed": ["deadline-cutoff-edit"], "profiles": [profile("expired-72")]},
    "heading-only": {"title": "Same sentence changes scope through a heading", "baseline": ["heading-vellore", "chennai-70"], "observed": ["heading-chennai", "chennai-70"], "profiles": PROFILES[:2]},
    "column-only": {"title": "Same table cell changes intake through column header", "baseline": ["table-2027"], "observed": ["table-2028"], "profiles": [profile("intake-2028", intake="2028")]},
    "conflict": {"title": "Second-source cutoff conflict requires review", "baseline": ["vellore-70"], "observed": ["vellore-70", "conflicting-75"], "profiles": [PROFILES[0]]},
    "missing-appears": {"title": "A missing document policy appears", "baseline": ["trichy-missing"], "observed": ["trichy-documents"], "profiles": [PROFILES[2]]},
    "failed-extraction": {"title": "Failed verification remains pending and consumes attempts", "baseline": ["vellore-70"], "observed": ["vellore-70", "failure"], "profiles": [PROFILES[0]]},
    "scope-ambiguity": {"title": "Ambiguous scope conservatively blocks both campuses", "baseline": ["vellore-70", "chennai-70"], "observed": ["vellore-70", "chennai-70", "ambiguous-scope"], "profiles": PROFILES[:2]},
    "waiver-or": {"title": "Explicit waiver alternative satisfies document OR", "baseline": ["waiver"], "observed": ["waiver"], "profiles": [PROFILES[3]]},
}


def materialize():
    ROOT.mkdir(parents=True, exist_ok=True)
    for f in FIXTURES:
        (ROOT / f["file"]).write_text(f["html_spec"] + "\n", encoding="utf-8")
    import json
    (ROOT / "expected-claims.json").write_text(json.dumps({"label_source": "Hand-authored corpus.py declarations; not extractor output",
        "fixtures": [{k: f[k] for k in ("id", "source", "revision", "file", "expected")} for f in FIXTURES]}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    materialize()
