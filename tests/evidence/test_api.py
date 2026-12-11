import sys
from types import SimpleNamespace
from fastapi.testclient import TestClient
from evidence_graph.api import app, service, configured_service
from evidence_graph.engine import UpdateEngine
from evidence_graph.extractors import FixtureExtractor
from evidence_graph.memory import MemoryStore


def test_api_ingest_history_compare_and_conflict():
    engine = UpdateEngine(MemoryStore(), FixtureExtractor())
    app.dependency_overrides[service] = lambda: engine
    try:
        with TestClient(app) as client:
            assert client.get("/evidence/state").json()["claims"] == []
            fixtures = client.get("/evidence/fixtures").json()
            assert len(fixtures) == 16
            assert client.get("/evidence/fixture", params={"id": "../secrets"}).status_code == 404
            result = client.post("/evidence/ingest", json={"fixture": fixtures[0]["id"], "expected_version": 0})
            assert result.status_code == 200 and result.json()["diff"]["added"]
            assert client.post("/evidence/ingest", json={"fixture": fixtures[1]["id"], "expected_version": 0}).status_code == 409
            result = client.post("/evidence/ingest", json={"fixture": fixtures[1]["id"], "expected_version": 1}).json()
            assert result["diff"]["retired"] and result["diff"]["added"]
            source = fixtures[0]["source"]
            assert len(client.get("/evidence/history", params={"source": source}).json()) == 2
            historical = client.get("/evidence/revision", params={"source": source, "revision": "r1"}).json()
            assert historical["occurrences"][0]["claim"]["campus"] == "North"
            assert client.post("/evidence/ingest", json={"fixture": "unknown", "expected_version": 0}).status_code == 404
            assert client.post("/evidence/ingest", json={"fixture": fixtures[0]["id"], "expected_version": -1}).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_module_disabled_by_default(monkeypatch):
    monkeypatch.delenv("EVIDENCE_GRAPH_ENABLED", raising=False)
    configured_service.cache_clear()
    with TestClient(app) as client:
        assert client.get("/evidence/state").status_code == 404


def test_legacy_routes_still_dispatch_without_loading_cloud_dependencies(monkeypatch):
    # Contract regression for existing API routes using injected legacy services.
    from app.main import app as integrated
    class Ingestion:
        def __init__(self, **kwargs):
            self.neo4j_instance = SimpleNamespace(graph=True)
        def run(self): pass
        def run_async(self): pass
    class QA(Ingestion):
        def run(self, question): return "Existing QA: " + question
    for module, name, service_type in (
        ("services.Identity_retrival_for_csv", "NameIdentityRetrievalForCsv", Ingestion),
        ("services.Identity_retrival_for_html", "NameIdentityRetrievalForHtml", Ingestion),
        ("services.cypher_qa", "CypherQa", QA)):
        monkeypatch.setitem(sys.modules, module, SimpleNamespace(**{name: service_type}))
    with TestClient(integrated) as client:
        assert client.get("/generate_tags_from_csv").json()["status"] == "success"
        assert client.get("/generate_tags_from_html").json()["status"] == "success"
        assert client.get("/query_graph/deadlines").json()["data"]["answer"] == "Existing QA: deadlines"
