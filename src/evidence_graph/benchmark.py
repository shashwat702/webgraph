"""Reproducible fixture benchmark; a fresh reference store for each mode."""
import argparse
from collections import Counter
import json
from pathlib import Path
import platform
from statistics import median
from time import perf_counter
from .api import FIXTURES, catalog
from .engine import UpdateEngine
from .extractors import FixtureExtractor, HuggingFaceExtractor
from .memory import MemoryStore
from .models import Block, validate_candidate
from .parser import parse_html


def signature(source, revision, data, block):
    return (source, revision, *(data[k] for k in ("kind", "campus", "subject", "cycle", "deadline")),
            block["location"], tuple(block["heading_path"]), tuple(block["column_headers"]), block["row_label"])


def expected_occurrences(current):
    return Counter(signature(item["source"], item["revision"], label, label)
                   for item in current.values() for label in item["expected"])


def actual_occurrences(state):
    return Counter(signature(o["source"], o["revision"], o["claim"], o["block"])
        for g in state["claims"] for occurrences in g["dates"].values() for o in occurrences)


def claim_set(counter):
    # Compare semantic claims independently of source/location multiplicity.
    return {s[2:7] for s in counter}


class Meter:
    def __init__(self, extractor):
        self.extractor, self.config, self.calls = extractor, extractor.config, 0

    def extract(self, data):
        self.calls += 1  # Includes failing calls and retry work.
        return self.extractor.extract(data)


def run_mode(mode, extractor_factory=FixtureExtractor):
    store, current, rows = MemoryStore(), {}, []
    extractor = Meter(extractor_factory())
    engine = UpdateEngine(store, extractor, mode)
    for item in catalog():
        source, revision = item["source"], item["revision"]
        html = (FIXTURES / item["file"]).read_text(encoding="utf-8")
        before_calls, start = extractor.calls, perf_counter()
        before = store.snapshot()
        failed, rollback_ok = False, None
        try:
            result = engine.ingest(source, revision, html, store.version(source))
        except RuntimeError:
            if not item["fail_once"] or not isinstance(extractor.extractor, FixtureExtractor):
                raise
            failed = True
            rollback_ok = store.snapshot() == before and store.revision(source, revision) is None
            result = engine.ingest(source, revision, html, store.version(source))
        current[source] = item
        state = store.snapshot()
        expected, actual = expected_occurrences(current), actual_occurrences(state)
        evidence_valid = True
        for group in state["claims"]:
            for occurrences in group["dates"].values():
                for occurrence in occurrences:
                    payload = store.revision(occurrence["source"], occurrence["revision"])
                    block = next(b for b in payload["blocks"] if b["location"] == occurrence["location"])
                    try:
                        validate_candidate({**{k: v for k, v in occurrence["claim"].items() if k not in {"id", "key"}},
                                            "evidence": occurrence["evidence"]}, Block(**block))
                    except ValueError:
                        evidence_valid = False
        retry_calls = extractor.calls
        retry = engine.ingest(source, revision, html, store.version(source))
        idempotent = retry["status"] == "idempotent" and extractor.calls == retry_calls and state == store.snapshot()
        rows.append({"fixture": item["id"], "extractor_calls": extractor.calls - before_calls,
            "cache_hits": result["cache_hits"], "stale_claims": len(claim_set(actual) - claim_set(expected)),
            "missing_claims": len(claim_set(expected) - claim_set(actual)),
            "incorrect_evidence": sum((actual - expected).values()),
            "missing_evidence": sum((expected - actual).values()), "quotes_resolve": evidence_valid,
            "expected_failure_observed": failed if item["fail_once"] else None,
            "failure_rollback_ok": rollback_ok, "retry_idempotent": idempotent,
            "elapsed_ms": round((perf_counter() - start) * 1000, 3)})
    usage = getattr(extractor.extractor, "usage", [])
    return {"mode": mode, "backend": "in-memory reference lifecycle", "steps": rows,
            "extractor_calls": extractor.calls,
            **{k: sum(r[k] for r in rows) for k in ("stale_claims", "missing_claims", "incorrect_evidence", "missing_evidence")},
            "elapsed_ms": round(sum(r["elapsed_ms"] for r in rows), 3),
            "provider_reported_usage": usage or None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extractor", choices=["fixture", "hf"], default="fixture")
    parser.add_argument("--output", default="reports/evidence-benchmark.json")
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    factory = FixtureExtractor if args.extractor == "fixture" else HuggingFaceExtractor
    # Warm common parser/schema paths before measuring any mode.
    first = catalog()[0]
    first_block = parse_html(
        (FIXTURES / first["file"]).read_text(encoding="utf-8"))[0]
    for raw in FixtureExtractor().extract(first_block.extraction_input()):
        validate_candidate(raw, first_block)
    results = []
    for mode in ("full", "text", "context"):
        samples = [run_mode(mode, factory) for _ in range(args.repeats)]
        result = samples[0]
        result["elapsed_ms_samples"] = [s["elapsed_ms"] for s in samples]
        result["elapsed_ms_median"] = median(result["elapsed_ms_samples"])
        result["accuracy_and_work_by_repeat"] = [{k: s[k] for k in ("extractor_calls", "stale_claims",
            "missing_claims", "incorrect_evidence", "missing_evidence")} for s in samples]
        result["provider_reported_usage_by_repeat"] = [s["provider_reported_usage"] for s in samples]
        results.append(result)
    report = {"extractor": args.extractor, "python": platform.python_version(),
              "description": "Synthetic fixture-mode results; no general LLM accuracy or cost claim" if args.extractor == "fixture"
                  else "Live Hugging Face results, separate from deterministic fixtures",
              "modes": results}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({m["mode"]: {k: v for k, v in m.items() if k not in {"steps", "provider_reported_usage"}}
                      for m in results}, indent=2))


if __name__ == "__main__":
    main()
