"""Independent proof replay: never imports the planner or decision evaluator.

Reconstruct complete coverage from immutable HTML snapshots, reparse HTML, check
every model quote, then independently interpret the supported AND/OR expression.
"""
from datetime import date
from evidence_graph.models import Block, ExtractionConfig, canonical, digest
from .parser import parse_policy_html
from .contract import KINDS, VERSION, Profile
from .projection import build_projection, lookup, observation_units, projection_fingerprint


def reference_outcome(profile, projection):
    """A second implementation, deliberately separate from decisions.evaluate."""
    p = Profile.model_validate(profile)
    q = {kind: lookup(projection, p.scope.model_dump(), kind, p.application_date) for kind in KINDS}
    score = None if q["MINIMUM_SCORE"]["status"] != "supported" else p.score >= q["MINIMUM_SCORE"]["values"][0]["percent"]
    deadline = None if q["APPLICATION_DEADLINE"]["status"] != "supported" else p.application_date <= date.fromisoformat(q["APPLICATION_DEADLINE"]["values"][0]["date"])
    doc_value = None
    doc_queries = [q["REQUIRED_DOCUMENT"]]
    if q["REQUIRED_DOCUMENT"]["status"] == "supported":
        states = []
        for required in q["REQUIRED_DOCUMENT"]["values"][0]["documents"]:
            if required in {d.strip().casefold() for d in p.documents}:
                states.append(True)
            else:
                doc_queries.append(q["WAIVER"])
                if q["WAIVER"]["status"] != "supported":
                    states.append(None)
                else:
                    states.append(any(a["document"] == required and a["alternative"] in
                        {d.strip().casefold() for d in p.documents} for a in q["WAIVER"]["values"][0]["alternatives"]))
        doc_value = False if False in states else None if None in states else True
    truth = {"score": score, "deadline": deadline, "documents": doc_value}
    falses = [name for name in ("score", "deadline", "documents") if truth[name] is False]
    result = "ineligible" if falses else "eligible" if all(value is True for value in truth.values()) else "needs_review"
    decisive = falses[:1] if falses else list(truth) if result == "eligible" else []
    evidence = {"score": q["MINIMUM_SCORE"]["citations"], "deadline": q["APPLICATION_DEADLINE"]["citations"],
                "documents": [o for query in doc_queries for o in query["citations"]]}
    return {"decision": result, "outcomes": truth, "decisive": decisive,
        "skipped": [name for name in truth if name not in decisive] if decisive else [],
        "decisive_evidence": sorted({o["id"] for name in decisive for o in evidence[name]})}


def check_proof(store, proof: dict):
    try:
        if proof["id"] != digest({k: v for k, v in proof.items() if k not in {"id", "_version"}}):
            raise ValueError("Altered proof record")
        if proof["policy_version"] != VERSION:
            raise ValueError("Unsupported policy model version")
        pin = store.get("run_pins", proof["run_id"])
        checkpoint = store.get("checkpoints", proof["checkpoint"])
        if not pin or not checkpoint or checkpoint["run_id"] != proof["run_id"]:
            raise ValueError("Missing immutable run or checkpoint")
        if checkpoint["id"] != digest([proof["run_id"], checkpoint["units"]]):
            raise ValueError("Altered checkpoint")
        if digest(pin["profiles"]) != proof["cohort_hash"] or pin["manifest"] != proof["manifest"]:
            raise ValueError("Stale or altered cohort/source manifest")
        profile = next(p for p in pin["profiles"] if p["id"] == proof["profile"]["id"])
        if profile != proof["profile"] or pin["policy_version"] != VERSION:
            raise ValueError("Altered profile or policy version")
        observations = []
        for source, oid in pin["manifest"].items():
            observation = store.get("observations", oid)
            if not observation or observation["source"] != source or digest(observation["html"]) != observation["content_hash"]:
                raise ValueError("Stale or altered HTML revision")
            if observation["id"] != oid or oid != digest([source, observation["revision"], observation["content_hash"], observation["parser"]]):
                raise ValueError("Observed revision identifier does not bind this HTML")
            if [b.model_dump(mode="json") for b in parse_policy_html(observation["html"])] != observation["blocks"]:
                raise ValueError("Normalized blocks do not match immutable HTML")
            observations.append(observation)
        config = ExtractionConfig.model_validate(pin["config"])
        expected = observation_units(observations, config)
        if set(expected) != set(checkpoint["units"]):
            raise ValueError("Incomplete extraction-unit dependency coverage")
        for key, unit in checkpoint["units"].items():
            if unit["bindings"] != expected[key]["bindings"] or unit["input"] != expected[key]["input"]:
                raise ValueError("Altered extraction input, occurrence binding or cache key")
            if unit["status"] not in {"verified", "unsupported", "pending", "failed", "inflight"}:
                raise ValueError("Invalid unit status")
            if unit["status"] == "verified" and unit.get("raw") is None:
                raise ValueError("Verified unit lacks extraction evidence")
        scopes = [p["scope"] for p in pin["profiles"]]
        projection = build_projection(observations, checkpoint["units"], scopes)
        if projection_fingerprint(projection) != proof["projection_hash"]:
            raise ValueError("Stale or altered evidence projection")
        expected_result = reference_outcome(profile, projection)
        if expected_result["decision"] == "needs_review":
            raise ValueError("Unresolved branches can still change the result")
        for field, value in expected_result.items():
            if proof[field] != value:
                raise ValueError(f"Invalid reasoning or evidence for {field}")
        # A copy of the dependency coverage is included to make inspection useful;
        # it is checked against the reconstructed complete extraction universe.
        if proof["coverage"] != sorted(expected):
            raise ValueError("Incomplete proof dependency coverage")
        return {"valid": True, "decision": expected_result["decision"],
            "guarantee": "Valid for the pinned explicit policy model and validated evidence; not an extraction-correctness guarantee"}
    except (KeyError, ValueError, TypeError, StopIteration) as exc:
        return {"valid": False, "reason": str(exc)}
