"""Opt-in routes; no network scraping, arbitrary Cypher or fixture paths."""
import json
import os
from functools import lru_cache
from pathlib import Path
from threading import RLock
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from .engine import RevisionCollision, StaleRevision, UpdateEngine, compare
from .extractors import FixtureExtractor, HuggingFaceExtractor

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def catalog():
    return json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))


_service_lock = RLock()


@lru_cache
def configured_service():
    if os.getenv("EVIDENCE_GRAPH_ENABLED", "").lower() not in {"1", "true"}:
        raise HTTPException(404, "Evidence module disabled; set EVIDENCE_GRAPH_ENABLED=1")
    backend = os.getenv("EVIDENCE_GRAPH_BACKEND", "neo4j")
    try:
        if backend == "memory":
            from .memory import MemoryStore
            store = MemoryStore()
        elif backend == "neo4j":
            from .neo4j_store import Neo4jStore
            store = Neo4jStore()
        else:
            raise ValueError("Unknown evidence backend")
        kind = os.getenv("EVIDENCE_GRAPH_EXTRACTOR", "fixture")
        if kind not in {"fixture", "hf"}:
            raise ValueError("Unknown extractor")
        extractor = FixtureExtractor() if kind == "fixture" else HuggingFaceExtractor()
        return UpdateEngine(store, extractor)
    except Exception as exc:
        raise HTTPException(503, f"Evidence module unavailable ({type(exc).__name__}); check local configuration") from exc


def service():
    # lru_cache alone can initialize twice on concurrent cold requests. Serialize
    # initialization so even the ephemeral backend has a single publication store.
    with _service_lock:
        return configured_service()


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fixture: str
    expected_version: int = Field(ge=0)


router = APIRouter(prefix="/evidence", tags=["Evidence research prototype"])


@router.get("/fixtures")
def fixtures(engine=Depends(service)):
    return [{k: v for k, v in item.items() if k != "expected"} for item in catalog()]


@router.get("/state")
def state(engine=Depends(service)):
    return engine.store.snapshot()


@router.get("/history")
def history(source: str, engine=Depends(service)):
    return engine.store.history(source)


@router.get("/revision")
def revision(source: str, revision: str, engine=Depends(service)):
    result = engine.store.revision(source, revision)
    if result is None:
        raise HTTPException(404, "Revision not found")
    return result


@router.get("/fixture")
def fixture(id: str, engine=Depends(service)):
    item = next((f for f in catalog() if f["id"] == id), None)
    if item is None:
        raise HTTPException(404, "Unknown bundled fixture")
    return {**item, "html": (FIXTURES / item["file"]).read_text(encoding="utf-8")}


@router.post("/ingest")
def ingest(request: IngestRequest, engine=Depends(service)):
    item = next((f for f in catalog() if f["id"] == request.fixture), None)
    if item is None:
        raise HTTPException(404, "Unknown bundled fixture")
    before = engine.store.snapshot()
    try:
        result = engine.ingest(item["source"], item["revision"],
            (FIXTURES / item["file"]).read_text(encoding="utf-8"), request.expected_version)
    except (StaleRevision, RevisionCollision) as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, "Extraction or publication failed; revision was not published") from exc
    after = engine.store.snapshot()
    return {"result": result, "before": before, "after": after,
            "diff": compare(before["claims"], after["claims"])}


app = FastAPI(title="Evidence-Tracked Knowledge Graph Updates for Changing Web Pages")
from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])
app.include_router(router)
