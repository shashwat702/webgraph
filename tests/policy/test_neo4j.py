from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import os
import uuid
import pytest
from evidence_graph.engine import StaleRevision
from evidence_graph.models import digest
from policy_graph.checker import check_proof
from policy_graph.contract import CONFIG
from policy_graph.corpus import BASE_RULES, BASE_SCOPE, headings, profile
from policy_graph.extractor import PolicyFixtureExtractor
from policy_graph.service import PolicyService
from policy_graph.store import Neo4jPolicyStore

pytestmark = [pytest.mark.neo4j, pytest.mark.skipif(os.getenv("EVIDENCE_TEST_NEO4J") != "1", reason="Local Neo4j integration is opt-in")]


def test_neo4j_publication_persistent_runs_and_proof_replay():
    store = Neo4jPolicyStore()
    source = "policy-integration-" + str(uuid.uuid4())
    scope = {**BASE_SCOPE, "program": source}
    text = headings(scope) + "".join(f"<p>{a}: {b}.</p>" for a, b in BASE_RULES)
    service = PolicyService(store)
    try:
        old = service.ingest(source, "r1", text, 0, recompute=False)
        observed = service.observe(source, "r2", text.replace("70%", "75%"))
        cache = {k: unit["raw"] for k, unit in old["revision"]["units"].items()}
        p = profile(source, program=source)
        run = service.planner.create({source: observed["id"]}, [p], 1, cache)
        run_id = run["id"]
        # Recreate service/driver: budget and pending evidence survive process state.
        restarted_store = Neo4jPolicyStore()
        restarted = PolicyService(restarted_store)
        run = restarted.planner.step(run_id, "paid-attempt")
        assert run["spent"] == 1 and run["cases"][0]["decision"] == "ineligible"
        proof = restarted_store.get("proofs", run["cases"][0]["proof_id"])
        assert check_proof(restarted_store, proof)["valid"]
        from policy_graph.audit import export_bundle, verify_bundle
        assert verify_bundle(export_bundle(restarted_store, run_id))["finalized_decisions"] == 1
        assert restarted.planner.step(run_id, "paid-attempt")["spent"] == 1
        restarted_store.close()
        new = service.ingest(source, "r2", text.replace("70%", "75%"), 1, recompute=False)
        assert len(store.history(source)) == 2
        assert service.query(scope, "MINIMUM_SCORE", manifest=old["revision"]["after_manifest"])["values"] == [{"percent": 70.0}]
        assert service.query(scope, "MINIMUM_SCORE", manifest={source: observed["id"]})["values"] == [{"percent": 75.0}]
        score_claim = next(o["claim"]["id"] for unit in new["revision"]["units"].values()
                           for o in unit["occurrences"] if o["claim"]["kind"] == "MINIMUM_SCORE")
        assert any(edge["source"] == source and edge["current"] for edge in store.relationships(score_claim))
        service.ingest(source, "empty", "<h1>Policy withdrawn</h1>", 2, recompute=False)
        assert service.query(scope, "MINIMUM_SCORE", manifest=service.current_manifest())["status"] == "missing_evidence"
        # Historical proof still replays against its original immutable manifest.
        assert check_proof(store, proof)["valid"]
    finally:
        with store.driver.session(database=store.database) as session:
            session.run("MATCH (s:PISource {id:$source})-[:PI_HAS_REVISION]->(r:PIRevision) "
                "OPTIONAL MATCH (r)-[:PI_HAS_EVIDENCE]->(e:PIEvidence) DETACH DELETE s,r,e", source=source).consume()
        store.close()


def test_real_policy_cas_rejects_stale_concurrent_publish():
    store, barrier = Neo4jPolicyStore(), Barrier(2)
    source = "policy-cas-" + str(uuid.uuid4())
    scope = {**BASE_SCOPE, "program": source}
    text = headings(scope) + "<p>Minimum score: 70%.</p>"
    class Synchronized(PolicyFixtureExtractor):
        def extract(self, data):
            barrier.wait(timeout=15)
            return super().extract(data)
    def ingest(revision):
        try: return PolicyService(store, Synchronized()).ingest(source, revision, text, 0, recompute=False)["job"]["status"]
        except StaleRevision: return "stale"
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(ingest, ["a", "b"])) == ["published", "stale"]
        assert len(store.history(source)) == 1
    finally:
        with store.driver.session(database=store.database) as session:
            session.run("MATCH (s:PISource {id:$source})-[:PI_HAS_REVISION]->(r:PIRevision) "
                "OPTIONAL MATCH (r)-[:PI_HAS_EVIDENCE]->(e:PIEvidence) DETACH DELETE s,r,e", source=source).consume()
        store.close()
