from copy import deepcopy
from fastapi.testclient import TestClient
import pytest
from policy_graph.api import app, service
from policy_graph.corpus import BASE_SCOPE, PROFILES
from policy_graph.service import PolicyService
from policy_graph.store import MemoryPolicyStore


@pytest.fixture
def client():
    s = PolicyService(MemoryPolicyStore())
    app.dependency_overrides[service] = lambda: s
    with TestClient(app) as client:
        yield client, s
    app.dependency_overrides.clear()


def test_end_to_end_routes_and_scope_intents(client):
    c, s = client
    assert c.get("/policy/state").json()["sources"] == []
    assert len(c.get("/policy/catalog").json()["fixtures"]) >= 20
    assert c.post("/policy/ask", json={"question": "Minimum score?"}).json()["status"] == "needs_scope"
    assert c.post("/policy/demo").status_code == 200
    answer = c.post("/policy/ask", json={"question": "What is the cutoff?", "scope": BASE_SCOPE}).json()
    assert answer["status"] == "conflict" and len(answer["values"]) == 2
    assert all(cite["claim"]["id"] and cite["observation"] for cite in answer["citations"])
    assert c.post("/policy/ask", json={"question": "Predict the weather", "scope": BASE_SCOPE}).json()["status"] == "unsupported_intent"
    assert c.post("/policy/ask", json={"question": "Score and deadline", "scope": BASE_SCOPE}).json()["status"] == "ambiguous_intent"
    observation = answer["citations"][0]["observation"]
    assert "Minimum score" in c.get(f"/policy/observation/{observation}").json()["html"]
    claim = answer["citations"][0]["claim"]["id"]
    assert c.get(f"/policy/relationships/{claim}").json()
    assert c.post("/policy/ingest", json={"fixture": "unknown", "expected_version": 0}).status_code == 422
    assert c.post("/policy/ingest", json={"fixture": "vellore-unrelated", "expected_version": 0}).status_code == 409
    assert c.post("/policy/refresh", json={"source_id": "unknown", "expected_version": 0}).status_code == 502


def test_run_resume_proof_and_idempotent_request(client):
    c, s = client
    body = {"scenario": "cutoff-flip", "budget": 1, "request_id": "api-run"}
    run = c.post("/policy/runs", json=body).json()
    assert c.post("/policy/runs", json=body).json()["spent"] == 0
    run = c.post(f"/policy/runs/{run['id']}/step", json={"request_id": "once"}).json()
    assert run["spent"] == 1 and run["settled"] == 2
    assert c.post(f"/policy/runs/{run['id']}/step", json={"request_id": "once"}).json()["spent"] == 1
    proof_id = next(case["proof_id"] for case in run["cases"] if case["profile_id"] == "vellore-72")
    assert c.post(f"/policy/proofs/{proof_id}/replay", json={}).json()["valid"]
    assert c.get(f"/policy/runs/{run['id']}").json()["pin"]["manifest"]
    assert c.post("/policy/runs", json={**body, "budget": -1}).status_code == 422
    assert c.post("/policy/runs", json={**body, "budget": 2}).status_code == 422


def test_failed_fetch_and_parse_preserve_publication(client, monkeypatch):
    c, s = client
    s.ingest_fixture("vellore-70", 0)
    before = s.current_manifest()
    import policy_graph.fetch as fetch
    monkeypatch.setattr(fetch, "fetch_html", lambda _: (_ for _ in ()).throw(TimeoutError("fixture timeout")))
    assert c.post("/policy/refresh", json={"source_id": "configured-fixture", "expected_version": 1}).status_code == 502
    assert s.current_manifest() == before
    with pytest.raises(Exception): s.ingest("bad", "r1", "not HTML", 0)
    assert s.current_manifest() == before


def test_interrupted_budget_reservation_is_charged_on_restart(client):
    _, s = client
    run = s.create_scenario_run("cutoff-flip", 2)
    key = run["ranking"][0]["unit"]
    run["spent"] = 1
    run["units"][key].update(status="inflight", attempts=1, reserved_at="2000-01-01T00:00:00+00:00")
    run["requests"]["interrupted"] = {"unit": key, "state": "reserved"}
    s.store.put("runs", run["id"], run, expected=run["_version"])
    restarted = PolicyService(s.store)
    # Same request may never reissue a reserved paid call.
    assert restarted.planner.step(run["id"], "interrupted")["spent"] == 1
    resumed = restarted.planner.step(run["id"], "explicit-new-attempt")
    assert resumed["spent"] == 2 and resumed["settled"] == 2


def test_successful_configured_fetch_uses_same_versioned_path(client, monkeypatch):
    _, s = client
    import policy_graph.fetch as fetch
    from policy_graph.corpus import html
    source = "https://public-fixture.example/admissions"
    monkeypatch.setattr(fetch, "fetch_html", lambda _: (source, html("vellore-70")))
    result = s.refresh_public("configured-fixture", 0)
    assert result["job"]["status"] == "published"
    assert s.query(BASE_SCOPE, "MINIMUM_SCORE")["values"] == [{"percent": 70.0}]
    assert s.store.history(source)[0]["observed_at"]


def test_hf_single_attempt_contract_and_provider_usage(monkeypatch):
    import json
    import sys
    from types import SimpleNamespace
    from policy_graph.extractor import PolicyHuggingFaceExtractor
    class FakeAdapter:
        def __init__(self, model, max_tokens):
            self.model, self.invocations = "test-hf", 0
            self.llm = self
        def invoke(self, prompt):
            self.invocations += 1
            if self.invocations == 1: raise RuntimeError("provider failure")
            return SimpleNamespace(content='{"supported": false, "claims": []}', usage_metadata={"input_tokens": 10, "output_tokens": 5})
        def _clean_json_text(self, text): return text
        def _invoke_with_retry(self, prompt): raise AssertionError("Budget adapter must not use hidden application retries")
    monkeypatch.setitem(sys.modules, "app.llm", SimpleNamespace(Llm=FakeAdapter))
    extractor = PolicyHuggingFaceExtractor()
    with pytest.raises(RuntimeError): extractor.extract({})
    assert extractor.calls == extractor.adapter.invocations == 1 and extractor.usage == [None]
    assert extractor.extract({})["supported"] is False
    assert extractor.usage[-1] == {"input_tokens": 10, "output_tokens": 5}


def test_browser_export_preserves_canonical_numeric_values(client):
    import json
    from policy_graph.audit import verify_bundle
    c, s = client
    run = s.create_scenario_run("cutoff-flip", 1)
    s.planner.run(run["id"])
    response = c.get(f"/policy/runs/{run['id']}/audit")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data["download_json"], str)
    bundle = json.loads(data["download_json"])
    assert verify_bundle(bundle)["valid"]
    assert data["verification"]["finalized_decisions"] == 2
