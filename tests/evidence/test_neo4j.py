"""Optional real Neo4j contract checks; never touch legacy or unrelated nodes."""
from concurrent.futures import ThreadPoolExecutor
import os
from threading import Barrier
import uuid
import pytest
from evidence_graph.engine import UpdateEngine, StaleRevision
from evidence_graph.extractors import FixtureExtractor
from evidence_graph.api import catalog, FIXTURES
from evidence_graph.benchmark import expected_occurrences, actual_occurrences
from evidence_graph.engine import project_claims
from evidence_graph.models import ExtractionConfig

pytestmark = [pytest.mark.neo4j, pytest.mark.skipif(os.getenv("EVIDENCE_TEST_NEO4J") != "1",
                                                  reason="Set EVIDENCE_TEST_NEO4J=1 for local integration tests")]


def test_real_neo4j_lifecycle_and_concurrent_compare_and_swap():
    from evidence_graph.neo4j_store import Neo4jStore
    store = Neo4jStore()
    source = "test-evidence-" + str(uuid.uuid4())
    html = f'<h1>Campus: North</h1><h2>Program: {source}</h2><h3>Cycle: 2027</h3><p>Application deadline: 2027-01-01.</p>'
    barrier = Barrier(2)
    class Synchronized(FixtureExtractor):
        def extract(self, data):
            barrier.wait(timeout=10)
            return super().extract(data)
    def publish(revision):
        try:
            return UpdateEngine(store, Synchronized()).ingest(source, revision, html, 0)["status"]
        except StaleRevision:
            return "stale"
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(publish, ["a", "b"])) == ["published", "stale"]
        assert store.version(source) == 1
        assert len(store.history(source)) == 1
        revision = store.history(source)[0]["revision"]
        engine = UpdateEngine(store, FixtureExtractor())
        assert engine.ingest(source, revision, html, 0)["status"] == "idempotent"
        engine.ingest(source, "empty", "<h1>No deadlines</h1>", 1)
        assert store.revision(source, revision)["occurrences"]
        assert not [o for g in store.snapshot()["claims"] for occ in g["dates"].values()
                    for o in occ if o["source"] == source]
    finally:
        # Remove only this test's source, revisions and occurrences. Shared claims/cache
        # remain valid and are harmless; integration runs should use a disposable DB.
        with store.driver.session(database=store.database) as session:
            session.run("MATCH (s:EGSource {id:$source})-[:EG_HAS_REVISION]->(r:EGRevision) "
                "OPTIONAL MATCH (r)-[:EG_HAS_EVIDENCE]->(o:EGOccurrence) "
                "DETACH DELETE s,r,o", source=source).consume()
        store.close()


def test_real_neo4j_entire_labeled_corpus():
    from evidence_graph.neo4j_store import Neo4jStore
    store, current = Neo4jStore(), {}
    prefix = "test-corpus-" + str(uuid.uuid4()) + ":"
    extractor = FixtureExtractor()
    extractor.config = ExtractionConfig(model=prefix)
    engine = UpdateEngine(store, extractor)
    try:
        for fixture in catalog():
            item = {**fixture, "source": prefix + fixture["source"]}
            source, revision = item["source"], item["revision"]
            html = (FIXTURES / item["file"]).read_text(encoding="utf-8")
            before = store.snapshot()
            if item["fail_once"]:
                with pytest.raises(RuntimeError):
                    engine.ingest(source, revision, html, store.version(source))
                assert store.snapshot() == before
                assert store.revision(source, revision) is None
            engine.ingest(source, revision, html, store.version(source))
            current[source] = item
            state = store.snapshot()
            occurrences = [o for g in state["claims"] for evidence in g["dates"].values()
                           for o in evidence if o["source"].startswith(prefix)]
            state["claims"] = project_claims(occurrences)
            assert actual_occurrences(state) == expected_occurrences(current), item["id"]
            assert engine.ingest(source, revision, html, 0)["status"] == "idempotent"
        assert not occurrences
        assert len(store.history(prefix + catalog()[0]["source"])) == 8
    finally:
        with store.driver.session(database=store.database) as session:
            session.run("MATCH (s:EGSource)-[:EG_HAS_REVISION]->(r:EGRevision) "
                "WHERE s.id STARTS WITH $prefix "
                "OPTIONAL MATCH (r)-[:EG_HAS_EVIDENCE]->(o:EGOccurrence) "
                "DETACH DELETE s,r,o", prefix=prefix).consume()
        store.close()
