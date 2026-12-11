from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from evidence_graph.api import FIXTURES, catalog
from evidence_graph.benchmark import run_mode
from evidence_graph.engine import RevisionCollision, StaleRevision, UpdateEngine
from evidence_graph.extractors import FixtureExtractor
from evidence_graph.memory import MemoryStore
from evidence_graph.models import ExtractionConfig, validate_candidate
from evidence_graph.parser import parse_html


def html(id):
    item = next(f for f in catalog() if f["id"] == id)
    return (FIXTURES / item["file"]).read_text(encoding="utf-8")


def test_benchmark_correctness_and_reduced_work():
    full, text, context = [run_mode(m) for m in ("full", "text", "context")]
    for result in (full, context):
        assert result["stale_claims"] == result["missing_claims"] == 0
        assert result["incorrect_evidence"] == result["missing_evidence"] == 0
        assert all(row["quotes_resolve"] and row["retry_idempotent"] for row in result["steps"])
        failure = next(r for r in result["steps"] if r["fixture"] == "12-failure-retry")
        assert failure["failure_rollback_ok"]
    assert context["extractor_calls"] < full["extractor_calls"]
    assert text["missing_claims"] > 0
    assert text["missing_evidence"] > 0


def test_fingerprint_covers_context_and_all_contract_identifiers():
    first, changed = parse_html(html("01-initial"))[0], parse_html(html("02-heading"))[0]
    config = ExtractionConfig()
    assert first.text == changed.text
    assert config.cache_key(first) != config.cache_key(changed)
    assert config.cache_key(first, "text") == config.cache_key(changed, "text")
    moved = first.model_copy(update={"location": "different"})
    assert config.cache_key(first) == config.cache_key(moved)
    for key in ExtractionConfig.model_fields:
        assert config.model_copy(update={key: "changed"}).cache_key(first) != config.cache_key(first)


def test_unicode_normalization_and_grounding_reject_fabricated_spans():
    blocks = parse_html('<h1>Campus: Cafe\u0301</h1><h2>Program: AI</h2><h3>Cycle: 2027</h3>'
                        '<p>Application  deadline: 2027-06-01.</p>')
    assert blocks[0].heading_path[0] == "Campus: Café"
    raw = FixtureExtractor().extract(blocks[0].extraction_input())[0]
    assert validate_candidate(raw, blocks[0])
    raw["evidence"]["deadline"]["start"] += 1
    with pytest.raises(ValueError, match="Unresolved"):
        validate_candidate(raw, blocks[0])
    raw = FixtureExtractor().extract(blocks[0].extraction_input())[0]
    raw["evidence"]["campus"]["end"] = 100000
    with pytest.raises(ValueError, match="Unresolved"):
        validate_candidate(raw, blocks[0])


@pytest.mark.parametrize("markup", [
    '<table><tr><td>2027-01-01</td></tr></table>',
    '<table><tr><th>A</th><th>B</th></tr><tr><th scope="row">X</th><td rowspan="2">date</td></tr></table>',
    '<table><tr><th>A</th><th>A</th></tr></table>',
    '<table><tr><th>A</th><th>B</th></tr><tr><td>X</td><td>date</td></tr></table>',
    '<table><tr><th>A</th><th>B</th></tr><tr><th scope="row">X</th></tr></table>',
])
def test_unsupported_tables(markup):
    assert parse_html(markup)[0].issue


def test_hidden_content_never_enters_extraction():
    assert [b.text for b in parse_html('<script>bad</script><p hidden>bad</p><p>visible</p>')] == ["visible"]


def test_failures_are_atomic_and_retries_do_not_reactivate_old_revision():
    store = MemoryStore()
    engine = UpdateEngine(store, FixtureExtractor())
    engine.ingest("s", "a", html("01-initial"), 0)
    before = store.snapshot()
    with pytest.raises(RuntimeError):
        engine.ingest("s", "b", html("12-failure-retry"), 1)
    assert store.snapshot() == before
    assert store.revision("s", "b") is None
    engine.ingest("s", "b", html("12-failure-retry"), 1)
    current = store.snapshot()
    assert engine.ingest("s", "a", html("01-initial"), 0)["status"] == "idempotent"
    assert store.snapshot() == current
    assert len(store.history("s")) == 2
    with pytest.raises(RevisionCollision):
        engine.ingest("s", "b", "different", 2)
    with pytest.raises(StaleRevision):
        engine.ingest("s", "c", html("02-heading"), 0)


def test_concurrent_writers_only_one_publishes():
    store, barrier = MemoryStore(), Barrier(2)
    class SynchronizedExtractor(FixtureExtractor):
        def extract(self, data):
            barrier.wait(timeout=5)
            return super().extract(data)
    def publish(revision):
        try:
            return UpdateEngine(store, SynchronizedExtractor()).ingest("s", revision,
                '<h1>Campus: North</h1><h2>Program: AI</h2><h3>Cycle: 2027</h3>'
                '<p>Application deadline: 2027-01-01.</p>', 0)["status"]
        except StaleRevision:
            return "stale"
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(publish, ["a", "b"])) == ["published", "stale"]
    assert store.version("s") == 1
    assert len(store.history("s")) == 1


def test_unsupported_extractions_are_audited_and_excluded():
    class Fabricator(FixtureExtractor):
        def extract(self, data):
            raw = super().extract(data)
            if raw:
                raw[0]["campus"] = "Invented campus"
            return raw
    store = MemoryStore()
    result = UpdateEngine(store, Fabricator()).ingest("s", "a", html("01-initial"), 0)
    assert result["unsupported"]
    assert not store.snapshot()["claims"]
    assert store.revision("s", "a")["unsupported"]


def test_duplicate_occurrences_and_move_reattach_to_current_revision():
    store = MemoryStore()
    engine = UpdateEngine(store, FixtureExtractor())
    engine.ingest("s", "a", html("03-unrelated"), 0)
    result = engine.ingest("s", "b", html("04-move"), 1)
    assert result["extractor_calls"] == 0
    evidence = next(iter(store.snapshot()["claims"][0]["dates"].values()))[0]
    assert evidence["source"] == "s" and evidence["revision"] == "b" and evidence["location"] == "block:1"
    assert evidence["reused"]
    duplicate = html("01-initial") + html("01-initial")
    engine.ingest("s", "c", duplicate, 2)
    occurrences = next(iter(store.snapshot()["claims"][0]["dates"].values()))
    assert len(occurrences) == 2
    assert len({o["id"] for o in occurrences}) == 2


def test_duplicate_model_candidates_do_not_duplicate_support():
    class RepeatingExtractor(FixtureExtractor):
        def extract(self, data):
            return super().extract(data) * 2
    store = MemoryStore()
    UpdateEngine(store, RepeatingExtractor()).ingest("s", "a", html("01-initial"), 0)
    assert len(store.revision("s", "a")["occurrences"]) == 1
