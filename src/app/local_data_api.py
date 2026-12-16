"""Local Data & graph API. All database queries are fixed and parameterized."""

import csv
from dataclasses import replace
from threading import Lock
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from services.source_answers import answer_question
from evidence_graph.models import digest

from services.local_data import (
    MAX_BYTES, LocalGraph, comparison_example, configured_inputs, extract, normalize, read_input, terms,
    upload_input, website_input,
)

router = APIRouter(prefix="/local-data", tags=["Local data and graph"])
file_read_lock = Lock()


def local_graph():
    graph = LocalGraph()
    try:
        yield graph
    except (DriverError, Neo4jError) as exc:
        raise HTTPException(503, "Local Neo4j is unavailable. Start the bundled Neo4j service and check its connection settings.") from exc
    finally:
        graph.driver.close()


Graph = Annotated[LocalGraph, Depends(local_graph)]


class ImportRequest(BaseModel):
    ids: list[Annotated[str, Field(min_length=1, max_length=2048)]] = Field(min_length=1, max_length=20)


class WebsiteRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


class QuestionRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=2048)
    question: str = Field(min_length=1, max_length=500)


@router.get("/sources")
def sources(graph: Graph):
    return {"configured": [item.catalog_entry() for item in configured_inputs().values()],
            "indexed": graph.source_list()}


def import_sources(graph, inputs):
    results = []
    for source in inputs:
        try:
            title, rows = extract(source, read_input(source))
        except httpx.HTTPStatusError as exc:
            error = f"Website returned HTTP {exc.response.status_code}."
        except httpx.RequestError:
            error = "Could not reach the website. Try again to refresh this source."
        except OSError:
            error = "Could not find the website." if source.url else "Could not read the configured file."
        except (ValueError, csv.Error) as exc:
            error = str(exc)
        else:
            saved = graph.publish(source, title, rows)
            results.append({"label": source.label, "count": len(rows), "error": None, **saved})
            continue
        results.append({"label": source.label, "count": 0, "error": error})
    return {"results": results, "indexed": graph.source_list()}


@router.post("/ingest")
def ingest(body: ImportRequest, graph: Graph):
    available = configured_inputs()
    if set(body.ids) - available.keys():
        raise HTTPException(400, "Select a source from the configured list.")
    return import_sources(graph, (available[source_id] for source_id in dict.fromkeys(body.ids)))


@router.post("/website")
def import_website(body: WebsiteRequest, graph: Graph):
    try:
        source = website_input(body.url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return import_sources(graph, [source])


@router.post("/refresh")
def refresh(graph: Graph, source_id: str = Query(min_length=1, max_length=2048)):
    source = graph.saved_website(source_id)
    if source is None:
        raise HTTPException(404, "Choose a saved website to refresh.")
    return import_sources(graph, [source])


@router.post("/upload")
async def upload(request: Request, graph: Graph, filename: str = Query(min_length=1, max_length=200),
                 copy_id: UUID | None = None):
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(415, "Send the selected file as application/octet-stream.")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "The file exceeds the 2 MiB limit.")
    try:
        source = upload_input(filename)
        if copy_id:
            source = replace(source, id=f"upload:{copy_id}/{source.label}")
        title, rows = await run_in_threadpool(extract, source, bytes(data), allow_empty_html=True)
        if not rows and not await run_in_threadpool(graph.history, source.id):
            raise ValueError("The selected file has no readable text. Add content before its first import.")
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, str(exc)) from exc
    saved = await run_in_threadpool(graph.publish, source, title, rows)
    return {"results": [{"label": source.label, "count": len(rows), "error": None, **saved}],
            "indexed": await run_in_threadpool(graph.source_list)}


def check_project_files(graph, source_id):
    """Only reread configured files that the user has already imported."""
    changes, notes = [], []
    if source_id and not source_id.startswith("file:"):
        return changes, notes
    with file_read_lock:
        saved = graph.project_file_states(source_id)
        available = configured_inputs()
        for key, previous in saved.items():
            source = available.get(key)
            if not source or not source.path:
                message = f"The file src/{key[5:]} is no longer configured for reading."
                if source_id:
                    raise HTTPException(409, message)
                notes.append(message + " Used its last saved version.")
                continue
            try:
                title, rows = extract(source, read_input(source), allow_empty_html=True)
            except (OSError, ValueError, csv.Error) as exc:
                message = f"Could not check {key[5:]} on disk ({exc})."
                if source_id:
                    raise HTTPException(409, message) from exc
                notes.append(message + " Used its last saved version.")
                continue
            if previous["hash"] == digest([title, rows]):
                state = {"version": previous["version"], "unchanged": True}
            else:
                state = graph.publish(source, title, rows)
            version = state["version"]
            notes.append(f"Read src/{key[5:]} from disk. " + (
                f"The extracted content matches version {version}." if state["unchanged"]
                else f"Saved the edited content as version {version}."))
            if version > 1 and (source_id or not state["unchanged"]):
                changes.append((key, version))
    return changes, notes


@router.get("/search")
def search(graph: Graph, question: str = Query(min_length=1, max_length=500),
           source_id: str | None = Query(default=None, max_length=2048)):
    changes, notes = check_project_files(graph, source_id)
    if source_id and source_id.startswith("upload:"):
        entry = next((s for s in graph.source_list() if s["id"] == source_id), None)
        if entry and entry.get("version", 1) > 1:
            changes.append((source_id, entry["version"]))
    result = answer_question(question, graph.current_excerpts(source_id), source_id)
    result["checks"] = notes + result.get("checks", [])
    result["file_changes"] = [report for key, version in changes
                              if (report := graph.compare(key, version - 1, version))]
    return result


@router.get("/excerpts")
def browse(graph: Graph, source_id: str = Query(min_length=1, max_length=2048),
           offset: int = Query(default=0, ge=0), limit: int = Query(default=12, ge=1, le=50)):
    result = graph.browse(source_id, offset, limit)
    if result is None:
        raise HTTPException(404, "This source has not been imported yet.")
    return result


@router.get("/versions")
def history(graph: Graph, source_id: str = Query(min_length=1, max_length=2048)):
    check_project_files(graph, source_id)
    versions = graph.history(source_id)
    if versions is None:
        raise HTTPException(404, "This source has not been imported yet.")
    return {"versions": versions}


@router.get("/compare")
def compare(graph: Graph, source_id: str = Query(min_length=1, max_length=2048),
            before: int = Query(ge=1), after: int = Query(ge=1)):
    if before >= after:
        raise HTTPException(400, "Select an older version and a newer version.")
    result = graph.compare(source_id, before, after)
    if result is None:
        raise HTTPException(404, "One of these versions is missing.")
    return result


@router.get("/questions")
def questions(graph: Graph, source_id: str = Query(min_length=1, max_length=2048)):
    items = graph.questions(source_id)
    if items is None:
        raise HTTPException(404, "Choose a saved source first.")
    return {"questions": items}


@router.post("/questions")
def save_question(body: QuestionRequest, graph: Graph):
    question = normalize(body.question)
    if not terms(question):
        raise HTTPException(422, "Add a specific search term to the question.")
    saved = graph.save_question(body.source_id, question)
    if saved is None:
        raise HTTPException(404, "Choose a saved source first.")
    return saved


@router.delete("/questions")
def remove_question(graph: Graph, source_id: str = Query(min_length=1, max_length=2048),
                    key: str = Query(min_length=1, max_length=1000)):
    if not graph.remove_question(source_id, key):
        raise HTTPException(404, "This question is no longer saved for the source.")
    return {"removed": True}


@router.get("/comparison-example")
def example():
    return comparison_example()
