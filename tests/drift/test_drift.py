from dataclasses import replace

from fastapi.testclient import TestClient
import pytest

from app.main import app
from drift_audit.api import service
from drift_audit.benchmark import benchmark
from drift_audit.corpus import DEMO, DEMO_GOLD, as_snapshot, read_annotations
from drift_audit.dom import Document
from drift_audit.engine import assess, positional
from drift_audit.probes import probes, run_probes
from drift_audit.rules import execute, facts, rule_for
from drift_audit.schema import Rule
from drift_audit.service import DriftService
from drift_audit.store import MemoryDriftStore
from evidence_graph.engine import RevisionCollision, StaleRevision


def test_positional_rule_passes_structure_but_assigns_the_wrong_relationship():
    latest = Document(DEMO[1].html)
    first_fee = positional(latest, "fees", "APPLICATION_FEE")
    structural = execute(latest, first_fee, structural=True)
    assert not structural.issues
    assert structural.claims[0]["evidence"]["value"]["quote"] == "INR 3,500"
    assert structural.claims[0]["evidence"]["field"]["quote"] == "Counselling fee"
    assert all(latest.resolves(ref) for ref in structural.claims[0]["evidence"].values())

    original = Document(DEMO[0].html)
    assert not execute(original, first_fee, structural=True, semantic=True).issues
    _, checks, failures = assess(original, first_fee, semantic=True)
    assert failures and any(not c["passed"] and c["name"] == "Move complete columns" for c in checks)
    assert execute(latest, first_fee, structural=True, semantic=True).issues


def test_controlled_edits_use_independent_graph_annotations_and_keep_original_intact():
    html = DEMO[0].html
    doc = Document(html)
    rule = rule_for("fees", "APPLICATION_FEE", next(doc.layouts()))
    gold = {k: v for k, v in DEMO_GOLD.items() if k[2] == rule.predicate}
    trial = {case.name: case for case in probes(doc, rule, gold)}
    assert trial["Move complete columns"].expected == gold
    swapped = trial["Swap labels only"]
    assert sorted(swapped.expected.values()) == [("INR", 275000), ("INR", 350000)]
    assert sum(trial["Change one amount"].expected[k] != v for k, v in gold.items()) == 1
    assert len(trial["Same amount under another entity"].expected) == 3
    assert not trial["Remove the disambiguating label"].expected
    assert all("(probe scope)" in k[0] for k in trial["Change the scope heading"].expected)
    checks = run_probes(doc, rule, gold, semantic=True)
    assert len(checks) == 9 and all(c["passed"] for c in checks)
    assert facts(execute(doc, rule).claims) == gold and doc.html == html


def test_identical_amounts_still_require_the_right_evidence():
    html = DEMO[1].html.replace("INR 3,500", "INR 1,200")
    doc = Document(html)
    positional_rule = positional(doc, "fees", "APPLICATION_FEE")
    candidate = execute(doc, positional_rule).claims[0]
    associated = execute(doc, rule_for("fees", positional_rule.predicate, next(doc.layouts())),
                         structural=True, semantic=True).claims[0]
    assert candidate["value"] == associated["value"]
    assert candidate["evidence"]["value"]["path"] != associated["evidence"]["value"]["path"]
    assert candidate["evidence"]["field"]["quote"] != associated["evidence"]["field"]["quote"]


def test_retry_history_and_meaningful_removal_statuses():
    runner = DriftService(MemoryDriftStore())
    r1, r2, r3 = DEMO
    one = runner.ingest(r1, 0)
    with pytest.raises(StaleRevision):
        runner.ingest(r2, 0)
    two = runner.ingest(r2, 1)
    assert runner.ingest(r2, 0) == two
    with pytest.raises(RevisionCollision):
        runner.ingest(replace(r3, revision=r2.revision), 2)
    three = runner.ingest(r3, 2)
    assert runner.ingest(r1, 0) == one and runner.store.latest(r1.source) == three
    assert len(three["verified"]) == 2
    assert runner.lookup(r1.source, "B.Tech CSE", "APPLICATION_FEE")["status"] == "review"
    assert runner.lookup(r1.source, "B.Tech CSE", "APPLICATION_FEE", revision=r2.revision)["claim"]["raw"] == "INR 1,200"
    assert not any("Probe duplicate entity" in edge["entity"] for record in runner.store.history(r1.source) for edge in record["edges"])

    lineage = read_annotations("holdout")[0]
    first, later = as_snapshot(lineage, earlier=True), as_snapshot(lineage)
    runner.ingest(first, 0)
    runner.ingest(later, 1)
    assert runner.lookup(first.source, "M.Sc Materials", "APPLICATION_FEE")["status"] == "removed"
    assert runner.lookup(first.source, "M.Sc Materials", "APPLICATION_FEE", revision=first.revision)["claim"]["raw"] == "INR 850"


def test_bounded_rules_require_supported_layouts_and_reject_incomplete_scope():
    doc = Document(DEMO[0].html)
    rule = rule_for("fees", "APPLICATION_FEE", next(doc.layouts()))
    with pytest.raises(ValueError):
        Rule.model_validate({**rule.model_dump(), "boundary": "table > tr"})
    with pytest.raises(ValueError):
        Rule.model_validate({**rule.model_dump(), "labels": ("Counselling fee",)})
    unsafe_table = Document(doc.html.replace('<td>INR 1,200', '<td rowspan="2">INR 1,200'))
    assert "spanning" in execute(unsafe_table, rule).issues[0]
    unscoped = Document(doc.html.replace("<h2>", "<p>").replace("</h2>", "</p>"))
    assert "section heading" in execute(unscoped, rule, semantic=True).issues[0]


def test_audit_routes_publish_and_preview_original_with_inert_markup():
    runner = DriftService(MemoryDriftStore())
    app.dependency_overrides[service] = lambda: runner
    client = TestClient(app)
    try:
        items = client.get("/drift/catalog").json()["snapshots"]
        for version, item in enumerate(items):
            response = client.post("/drift/ingest", json={"fixture": item["id"], "expected_version": version})
            assert response.status_code == 200
        old = runner.store.history(DEMO[0].source)[1]
        response = client.get(f'/drift/snapshot/{old["id"]}', params={
            "entity": "B.Tech CSE", "predicate": "APPLICATION_FEE", "scope": old["verified"][0]["scope"]})
        assert response.status_code == 200
        evidence = response.json()
        assert 'class="mark-heading"' in evidence["preview"] and 'class="mark-value">INR 1,200' in evidence["preview"]
        assert evidence["html"] == DEMO[1].html
        rejected = client.get("/drift/lookup", params={"source": DEMO[0].source,
                              "entity": "B.Tech CSE", "predicate": "APPLICATION_FEE"}).json()
        assert rejected["status"] == "review" and rejected["claim"] is None
        assert client.get("/drift/revision/unknown").status_code == 404
    finally:
        del app.dependency_overrides[service]
    preview = Document('<h2>Fees</h2><p onclick="alert(1)"><a href="https://example.com">Text</a>'
                       '<img src="https://example.com/asset"><script>window.invalid = 1</script></p>').preview({})
    assert "Text" in preview
    assert all(attribute not in preview for attribute in ("onclick", "href", "src=", "<script", "window.invalid"))


def test_holdout_evidence_coverage_and_explicit_ambiguity():
    result = benchmark()
    metrics = result["groups"]["all"]["metrics"]
    assert result["arms"]["A"] == "Live model unmeasured"
    assert metrics["B"]["wrong_edges"] == metrics["C"]["wrong_edges"] == 8
    assert metrics["D_before"]["correct"] == 10
    assert metrics["D"]["gold"] == 28 and metrics["D"]["correct"] == metrics["D"]["evidence_correct"] == 22
    assert metrics["D"]["wrong_edges"] == 0
    ambiguous = next(row for row in result["cases"] if row["lineage"] == "orchard-audio")
    assert all(any("incompatible edges" in reason for reason in report["reasons"]) for report in ambiguous["repairs"])
