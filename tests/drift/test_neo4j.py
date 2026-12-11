from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os
from threading import Barrier
import uuid

import pytest

from drift_audit.corpus import DEMO
from drift_audit.service import DriftService
from drift_audit.store import Neo4jDriftStore
from evidence_graph.engine import StaleRevision

pytestmark = [
    pytest.mark.neo4j,
    pytest.mark.skipif(os.getenv("EVIDENCE_TEST_NEO4J") != "1", reason="Local Neo4j integration is opt-in"),
]


def test_graph_has_only_verified_edges_and_rejects_one_concurrent_publication():
    barrier = Barrier(2)
    source = f"drift-test-{uuid.uuid4()}"

    class ConcurrentStore(Neo4jDriftStore):
        def publish(self, record, expected):
            if expected == 3:
                barrier.wait(timeout=15)
            return super().publish(record, expected)

    store = ConcurrentStore()
    restart = None
    runner = DriftService(store)
    originals = [replace(item, source=source) for item in DEMO]
    try:
        versions = [runner.ingest(snapshot, i) for i, snapshot in enumerate(originals)]
        assert runner.ingest(originals[1], 0) == versions[1]
        restart = Neo4jDriftStore()
        reader = DriftService(restart)
        review = reader.lookup(source, "B.Tech CSE", "APPLICATION_FEE")
        assert review["status"] == "review" and review["revision"] == "r3"
        verified = reader.lookup(source, "B.Tech CSE", "APPLICATION_FEE", revision="r2")
        assert verified["claim"]["raw"] == "INR 1,200"
        assert verified["claim"]["evidence"]["field"]["quote"] == "Application fee"

        def try_commit(revision):
            try:
                return runner.ingest(replace(originals[1], revision=revision), 3)["revision"]
            except StaleRevision:
                return None

        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(try_commit, ["r4a", "r4b"]))
        assert outcomes.count(None) == 1
        assert len(restart.history(source)) == 4
        with store.driver.session(database=store.database) as session:
            rows = session.run(
                "MATCH (:SDSource {id:$source})-[:SD_HAS_REVISION]->(r)-[:SD_VERIFIES]->(edge)"
                "-[:SD_BY_RULE]->(:SDRule) RETURN r.revision AS rev, count(edge) AS edges",
                source=source
            ).data()
            assert {r["rev"]: r["edges"] for r in rows} == {
                "r1": 4, "r2": 4, "r3": 2, next(r for r in outcomes if r): 4}
    finally:
        if restart is not None:
            restart.close()
        with store.driver.session(database=store.database) as session:
            session.run(
                "MATCH (s:SDSource {id:$source})-[:SD_HAS_REVISION]->(r:SDRevision) "
                "OPTIONAL MATCH (r)-[:SD_VERIFIES]->(edge:SDEdge)-[:SD_ENTITY]->(entity:SDEntity) "
                "DETACH DELETE s,r,edge,entity", source=source
            ).consume()
        store.close()
