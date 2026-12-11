"""Opt-in endpoints for the local extraction audit."""
from functools import lru_cache
import os
from threading import RLock

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field

from evidence_graph.engine import RevisionCollision, StaleRevision
from evidence_graph.models import StrictModel
from .corpus import DEMO
from .dom import Document
from .service import DriftService, summary
from .store import MemoryDriftStore, Neo4jDriftStore

router = APIRouter(prefix="/drift", tags=["Web extraction audit"])
lock = RLock()


@lru_cache
def configured_service():
    if os.getenv("EVIDENCE_GRAPH_ENABLED", "").lower() not in {"1", "true"}:
        raise HTTPException(404, "Research modules disabled. Set EVIDENCE_GRAPH_ENABLED=1")
    backend = os.getenv("DRIFT_AUDIT_BACKEND", os.getenv("EVIDENCE_GRAPH_BACKEND", "neo4j"))
    provider = os.getenv("DRIFT_AUDIT_PROVIDER", "fixture")
    if backend not in {"memory", "neo4j"} or provider not in {"fixture", "hf"}:
        raise HTTPException(503, "Unsupported audit configuration")
    try:
        candidate = None
        if provider == "hf":
            from .hf import HuggingFaceProvider
            candidate = HuggingFaceProvider()
        return DriftService(MemoryDriftStore() if backend == "memory" else Neo4jDriftStore(), candidate)
    except Exception as exc:
        raise HTTPException(503, f"Audit service unavailable ({type(exc).__name__})") from exc


def service():
    with lock:
        return configured_service()


class Ingest(StrictModel):
    fixture: str = Field(max_length=80)
    expected_version: int = Field(ge=0)


@router.get("/catalog")
def catalog(s=Depends(service)):
    return {"backend": s.store.backend, "snapshots": [vars(snapshot) for snapshot in DEMO]}


@router.get("/history")
def history(source: str = Query(max_length=100), s=Depends(service)):
    return [{k: r[k] for k in ("id", "title", "version", "revision", "created_at")} for r in s.store.history(source)]


@router.get("/revision/{identifier}")
def revision(identifier: str, s=Depends(service)):
    record = s.store.get(identifier)
    if not record:
        raise HTTPException(404, "Unknown audited revision")
    return summary(record)


@router.post("/ingest")
def ingest(body: Ingest, s=Depends(service)):
    snapshot = next((item for item in DEMO if item.id == body.fixture), None)
    if snapshot is None:
        raise HTTPException(404, "Unknown bundled snapshot")
    try:
        return summary(s.ingest(snapshot, body.expected_version))
    except (RevisionCollision, StaleRevision) as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/lookup")
def lookup(source: str = Query(max_length=100), entity: str = Query(min_length=1, max_length=120),
           predicate: str = Query(max_length=45), scope: str | None = Query(None, max_length=160),
           revision: str | None = Query(None, max_length=60), s=Depends(service)):
    try:
        return s.lookup(source, entity.strip(), predicate, scope=scope, revision=revision)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/snapshot/{identifier}")
def snapshot(identifier: str, entity: str = Query("", max_length=160), scope: str = Query("", max_length=160),
             predicate: str = Query("", max_length=45), baseline: bool = False, s=Depends(service)):
    record = s.store.get(identifier)
    if not record:
        raise HTTPException(404, "Unknown original snapshot")
    edge = next((e for e in record["edges"] if (e["scope"], e["entity"], e["predicate"]) == (scope, entity, predicate)), None)
    claim = edge["baseline" if baseline else "claim"] if edge else None
    marks = claim["evidence"] if claim else {}
    return {"preview": Document(record["html"]).preview(marks), "html": record["html"],
            "evidence": marks, "source": record["source"], "revision": record["revision"],
            "hash": record["content_hash"]}
