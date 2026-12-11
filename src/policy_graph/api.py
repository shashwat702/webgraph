"""Structured scope/intent APIs. All database reads use repository parameters."""
from datetime import date
from functools import lru_cache
import os
from threading import RLock
from typing import Literal
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field
from evidence_graph.engine import RevisionCollision, StaleRevision
from .checker import check_proof
from .contract import DIMENSIONS, KINDS, Profile, Scope, scope_from
from .corpus import FIXTURES, PROFILES, SCENARIOS
from .extractor import PolicyFixtureExtractor, PolicyHuggingFaceExtractor
from .fetch import configured_sources
from .service import IngestionFailure, PolicyService
from .store import MemoryPolicyStore, Neo4jPolicyStore

_lock = RLock()


@lru_cache
def configured_service():
    if os.getenv("EVIDENCE_GRAPH_ENABLED", "").lower() not in {"1", "true"}:
        raise HTTPException(404, "Research modules disabled; set EVIDENCE_GRAPH_ENABLED=1")
    backend = os.getenv("POLICY_GRAPH_BACKEND", os.getenv("EVIDENCE_GRAPH_BACKEND", "neo4j"))
    extractor = os.getenv("POLICY_GRAPH_EXTRACTOR", "fixture")
    if backend not in {"memory", "neo4j"} or extractor not in {"fixture", "hf"}:
        raise HTTPException(503, "Unsupported policy backend or extractor configuration")
    try:
        return PolicyService(MemoryPolicyStore() if backend == "memory" else Neo4jPolicyStore(),
                             PolicyFixtureExtractor() if extractor == "fixture" else PolicyHuggingFaceExtractor())
    except Exception as exc:
        raise HTTPException(503, f"Local policy service unavailable ({type(exc).__name__})") from exc


def service():
    with _lock:
        return configured_service()


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Ingest(Request):
    fixture: str
    expected_version: int = Field(ge=0)


class Refresh(Request):
    source_id: str
    expected_version: int = Field(ge=0)


class PolicyQuery(Request):
    scope: Scope
    kind: Literal["MINIMUM_SCORE", "APPLICATION_DEADLINE", "APPLICATION_FEE", "REQUIRED_DOCUMENT", "WAIVER"]
    effective_on: date = date(2027, 6, 1)
    manifest: dict[str, str] | None = None


class Ask(Request):
    question: str = Field(min_length=1, max_length=500)
    scope: dict[str, str] = Field(default_factory=dict)
    effective_on: date = date(2027, 6, 1)
    manifest: dict[str, str] | None = None


class Evaluate(Request):
    profile: Profile
    manifest: dict[str, str] | None = None


class CreateRun(Request):
    scenario: str
    budget: int = Field(ge=0, le=1000)
    strategy: Literal["adaptive", "source_order", "largest_cohort"] = "adaptive"
    cohort: Literal["scenario", "first", "last"] = "scenario"
    request_id: str = Field(min_length=1, max_length=100)


class Step(Request):
    request_id: str = Field(min_length=1, max_length=100)


class Compare(Request):
    before: dict[str, str]
    after: dict[str, str]


router = APIRouter(prefix="/policy", tags=["Admissions policy and budgeted verification"])


def guarded(action):
    try:
        return action()
    except (StaleRevision, RevisionCollision) as exc:
        raise HTTPException(409, str(exc)) from exc
    except IngestionFailure as exc:
        raise HTTPException(502, {"message": str(exc), "job": exc.job}) from exc
    except (ValueError, KeyError, StopIteration) as exc:
        raise HTTPException(422, str(exc) or "Unknown request input") from exc


@router.get("/catalog")
def catalog(s=Depends(service)):
    return {"fixtures": [{k: v for k, v in f.items() if k not in {"html_spec", "expected"}} for f in FIXTURES],
        "profiles": PROFILES, "scenarios": [{"id": id, "title": item["title"], "baseline": item["baseline"],
            "observed": item["observed"], "cohort_size": len(item["profiles"])} for id, item in SCENARIOS.items()],
        "public_sources": configured_sources()}


@router.get("/state")
def state(s=Depends(service)):
    profiles = []
    for profile in s.store.list("profiles"):
        latest = s.store.get("latest_decisions", profile["id"])
        profiles.append({**profile, "decision": s.store.get("decisions", latest["decision"]) if latest else None})
    return {"backend": s.store.backend, "sources": list(s.store.source_state().values()),
        "manifest": s.current_manifest(), "jobs": s.store.list("jobs"), "profiles": profiles,
        "impacts": s.store.list("impact_events"),
        "runs": [{k: r.get(k) for k in ("id", "scenario", "budget", "spent", "settled", "pending", "stop_reason", "created_at")} for r in s.store.list("runs") if r.get("scenario")]}


@router.get("/fixture/{id}")
def fixture_preview(id: str, s=Depends(service)):
    from .corpus import fixture, html
    return guarded(lambda: {"html": html(id), "source": fixture(id)["source"], "revision": fixture(id)["revision"]})


@router.post("/demo")
def demo(s=Depends(service)):
    return guarded(s.demo)


@router.post("/ingest")
def ingest(request: Ingest, s=Depends(service)):
    return guarded(lambda: s.ingest_fixture(request.fixture, request.expected_version))


@router.post("/refresh")
def refresh(request: Refresh, s=Depends(service)):
    return guarded(lambda: s.refresh_public(request.source_id, request.expected_version))


@router.get("/history")
def history(source: str, s=Depends(service)):
    return s.store.history(source)


@router.get("/observation/{id}")
def observation(id: str, s=Depends(service)):
    record = s.store.get("observations", id)
    if not record:
        raise HTTPException(404, "Observed revision not found")
    return record


@router.post("/query")
def query(request: PolicyQuery, s=Depends(service)):
    return guarded(lambda: s.query(request.scope.model_dump(), request.kind, request.effective_on, request.manifest))


@router.post("/ask")
def ask(request: Ask, s=Depends(service)):
    missing = [field for field in DIMENSIONS if not request.scope.get(field, "").strip()]
    if set(request.scope) - set(DIMENSIONS):
        raise HTTPException(422, "Unknown scope dimensions")
    if missing:
        return {"status": "needs_scope", "needed": missing, "explanation": "Select a complete institution, campus, program, intake and round"}
    question = request.question.casefold()
    intents = {"MINIMUM_SCORE": ("score", "cutoff", "percentage"), "APPLICATION_DEADLINE": ("deadline", "last date"),
        "APPLICATION_FEE": ("fee", "cost"), "REQUIRED_DOCUMENT": ("document", "certificate"), "WAIVER": ("waiver", "alternative")}
    kinds = [kind for kind, terms in intents.items() if any(term in question for term in terms)]
    # Waiver questions can mention documents; use the explicit waiver intent.
    if "WAIVER" in kinds: kinds = ["WAIVER"]
    if len(kinds) != 1:
        return {"status": "unsupported_intent" if not kinds else "ambiguous_intent", "needed": ["one supported claim type"],
            "explanation": "Ask one scoped question about minimum score, deadline, fee, documents or waiver alternatives"}
    return guarded(lambda: s.query(request.scope, kinds[0], request.effective_on, request.manifest))


@router.post("/evaluate")
def evaluate(request: Evaluate, s=Depends(service)):
    def action():
        profile = s.register_profile(request.profile.model_dump(mode="json"))
        return s.evaluate_profiles([profile], request.manifest)[0]
    return guarded(action)


@router.post("/compare")
def compare(request: Compare, s=Depends(service)):
    return guarded(lambda: s.compare_manifests(request.before, request.after))


@router.get("/relationships/{claim_id}")
def relationships(claim_id: str, s=Depends(service)):
    if hasattr(s.store, "relationships"):
        return s.store.relationships(claim_id)
    result = []
    for source, current in s.store.source_state().items():
        for revision in s.store.history(source):
            for unit in revision["units"].values():
                for occurrence in unit.get("occurrences", []):
                    if occurrence["claim"]["id"] == claim_id:
                        result.append({"source": source, "revision": revision["id"], "evidence": occurrence["id"],
                            "claim": claim_id, "scope": occurrence["claim"]["scope"], "current": current["publication"] == revision["id"]})
    return result


@router.post("/runs")
def create_run(request: CreateRun, s=Depends(service)):
    return guarded(lambda: s.create_scenario_run(request.scenario, request.budget, request.strategy, request.request_id, request.cohort))


@router.get("/runs/{id}")
def run(id: str, s=Depends(service)):
    result = s.store.get("runs", id)
    if not result:
        raise HTTPException(404, "Verification run not found")
    return {"run": result, "pin": s.store.get("run_pins", id)}


@router.post("/runs/{id}/step")
def step(id: str, request: Step, s=Depends(service)):
    return guarded(lambda: s.planner.step(id, request.request_id))


@router.post("/runs/{id}/resume")
def resume(id: str, s=Depends(service)):
    return guarded(lambda: s.planner.run(id))


@router.get("/proofs/{id}")
def proof(id: str, s=Depends(service)):
    record = s.store.get("proofs", id)
    if not record:
        raise HTTPException(404, "Proof not found")
    return record


@router.get("/runs/{id}/audit")
def audit_bundle(id: str, s=Depends(service)):
    from .audit import export_checked_bundle
    from evidence_graph.models import canonical
    def action():
        bundle, verification = export_checked_bundle(s.store, id)
        # Preserve Python's canonical numeric representation across the browser.
        # JSON.parse/stringify would turn 70.0 into 70 and invalidate proof hashes.
        return {"download_json": canonical(bundle), "verification": verification}
    return guarded(action)


@router.post("/proofs/{id}/replay")
def replay(id: str, s=Depends(service)):
    record = proof(id, s)
    return check_proof(s.store, record)


app = FastAPI(title="Versioned admissions policy and budget-aware verification")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
app.include_router(router)
