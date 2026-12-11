"""Portable, content-addressed proof bundles; offline replay needs no database."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from evidence_graph.models import digest
from .checker import check_proof
from .contract import VERSION
from evidence_graph.models import ExtractionConfig
from .parser import parse_policy_html
from .projection import observation_units
from .store import MemoryPolicyStore

FORMAT = "webtograph-audit-v1"
COLLECTIONS = {"run_pins", "observations", "checkpoints", "proofs"}


def clean(record):
    return {key: deepcopy(value) for key, value in record.items() if key != "_version"}


def export_checked_bundle(store, run_id):
    run = store.get("runs", run_id)
    if not run:
        raise ValueError("Unknown verification run")
    records = {collection: {} for collection in COLLECTIONS}

    def include(collection, key):
        if key in records[collection]: return records[collection][key]
        record = store.get(collection, key)
        if not record: raise ValueError(f"Missing audit record: {collection}")
        records[collection][key] = clean(record)
        return record

    pin = include("run_pins", run_id)
    include("checkpoints", run["checkpoint"])
    proof_ids = {case["proof_id"] for case in run["cases"] if case.get("proof_id")}
    proof_ids |= {case["proof_id"] for case in run.get("previous", {}).values() if case.get("proof_id")}
    for proof_id in sorted(proof_ids):
        proof = include("proofs", proof_id)
        include("checkpoints", proof["checkpoint"])
        include("run_pins", proof["run_id"])
    for record in records["run_pins"].values():
        for oid in record["manifest"].values(): include("observations", oid)
    bundle = {"format": FORMAT, "policy_version": VERSION, "run": clean(run), "records": records}
    bundle["bundle_id"] = digest(bundle)
    verification = verify_bundle(bundle)
    if not verification["valid"]:
        raise ValueError("Audit export failed replay: " + verification["reason"])
    return bundle, verification


def export_bundle(store, run_id):
    return export_checked_bundle(store, run_id)[0]


def verify_bundle(bundle):
    try:
        if bundle.get("format") != FORMAT or bundle.get("policy_version") != VERSION:
            raise ValueError("Unsupported audit format or policy version")
        if bundle["bundle_id"] != digest({k: v for k, v in bundle.items() if k != "bundle_id"}):
            raise ValueError("Audit bundle checksum mismatch")
        store = MemoryPolicyStore()
        if set(bundle["records"]) != COLLECTIONS:
            raise ValueError("Incomplete or unexpected audit collections")
        for collection, records in bundle["records"].items():
            for key, record in records.items(): store.put(collection, key, record, immutable=True)
        for key, owner in bundle["records"]["run_pins"].items():
            if key != owner["id"] or owner["policy_version"] != VERSION:
                raise ValueError("Altered run pin")
            for source, oid in owner["manifest"].items():
                observed = store.get("observations", oid)
                if not observed or observed["source"] != source:
                    raise ValueError("Source manifest binding mismatch")
        # Validate every snapshot and checkpoint even for all-pending bundles
        # where no finalized proof would otherwise trigger source reconstruction.
        for oid, observed in bundle["records"]["observations"].items():
            if oid != observed["id"] or digest(observed["html"]) != observed["content_hash"] or oid != digest([observed["source"], observed["revision"], observed["content_hash"], observed["parser"]]):
                raise ValueError("Altered observed source")
            if [b.model_dump(mode="json") for b in parse_policy_html(observed["html"])] != observed["blocks"]:
                raise ValueError("Observed blocks do not match HTML")
        for key, checkpoint_record in bundle["records"]["checkpoints"].items():
            owner = store.get("run_pins", checkpoint_record["run_id"])
            if not owner or key != checkpoint_record["id"] or key != digest([owner["id"], checkpoint_record["units"]]):
                raise ValueError("Altered checkpoint")
            observed = [store.get("observations", oid) for _, oid in sorted(owner["manifest"].items())]
            if any(record is None for record in observed): raise ValueError("Incomplete source manifest")
            expected = observation_units(observed, ExtractionConfig.model_validate(owner["config"]))
            if set(expected) != set(checkpoint_record["units"]): raise ValueError("Incomplete unit coverage")
            for unit_key, unit in checkpoint_record["units"].items():
                if unit["input"] != expected[unit_key]["input"] or unit["bindings"] != expected[unit_key]["bindings"]:
                    raise ValueError("Altered unit binding")
        run = bundle["run"]
        pin = store.get("run_pins", run["id"])
        checkpoint = store.get("checkpoints", run["checkpoint"])
        if not pin or not checkpoint or checkpoint["units"] != run["units"]:
            raise ValueError("Run does not match its pinned checkpoint")
        if type(run["spent"]) is not int or type(pin["budget"]) is not int or not 0 <= run["spent"] <= pin["budget"] or run["budget"] != pin["budget"]:
            raise ValueError("Invalid recorded attempt budget")
        if sum(unit["attempts"] for unit in run["units"].values()) != run["spent"]:
            raise ValueError("Attempt ledger does not match spent calls")
        checked = {}
        for key, proof in bundle["records"]["proofs"].items():
            if key != proof["id"]: raise ValueError("Proof identifier mismatch")
            result = check_proof(store, proof)
            if not result["valid"]: raise ValueError(result["reason"])
            checked[key] = proof
        cases = run["cases"]
        if len(cases) != len(pin["profiles"]) or {c["profile_id"] for c in cases} != {p["id"] for p in pin["profiles"]}:
            raise ValueError("Incomplete applicant coverage")
        finalized = 0
        for case in cases:
            if case["decision"] == "needs_review": continue
            proof = checked.get(case.get("proof_id"))
            if not proof or proof["run_id"] != run["id"] or proof["profile"]["id"] != case["profile_id"] or proof["decision"] != case["decision"]:
                raise ValueError("Final decision is not covered by its pinned proof")
            finalized += 1
        if finalized != run["settled"] or len(cases) - finalized != run["pending"]:
            raise ValueError("Decision totals do not match cases")
        return {"valid": True, "bundle_id": bundle["bundle_id"], "proofs_checked": len(checked),
            "finalized_decisions": finalized, "pending": len(cases) - finalized,
            "guarantee": "Offline replay for the pinned rule model and evidence; not a source-truth or patent-novelty guarantee"}
    except (KeyError, ValueError, TypeError) as exc:
        return {"valid": False, "reason": str(exc)}


def main():
    parser = argparse.ArgumentParser(description="Replay an exported evidence bundle without Neo4j or cloud keys")
    parser.add_argument("command", choices=["verify"])
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    if args.bundle.stat().st_size > 100_000_000: parser.error("Bundle exceeds local verifier limit")
    result = verify_bundle(json.loads(args.bundle.read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["valid"] else 1)


if __name__ == "__main__": main()
