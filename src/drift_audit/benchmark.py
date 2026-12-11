"""Split-aware benchmark. The holdout annotations are accessed only by the scorer."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from time import perf_counter

from bs4 import BeautifulSoup

from evidence_graph.parser import normalize
from .corpus import as_snapshot, development, gold_facts, read_annotations
from .dom import Document
from .engine import assess, audit, positional
from .rules import execute, key
from .schema import FIELDS


def independent_locations(html, annotation):
    soup = BeautifulSoup(html, "html.parser")
    loc = annotation["locator"]
    heading = soup.select_one(loc["heading"])
    global_labels = soup.select(loc["global_labels"]) if "global_labels" in loc else None
    expected = {}
    domain, scope = annotation["domain"], annotation["scope"]

    def location(node):
        return node.sourceline, node.sourcepos, normalize(node.get_text(" ", strip=True))

    for row, (entity, *_) in zip(soup.select(loc["records"]), annotation["rows"], strict=True):
        entity_node = row.select_one(loc["entity"])
        assert location(entity_node)[2] == entity
        labels = global_labels if global_labels is not None else row.select(loc["labels"])
        values = row.select(loc["values"])
        label_slots = loc.get("label_slots", [i + loc.get("header_offset", 0) for i in loc["slots"]])
        for predicate, i, j in zip(FIELDS[domain], label_slots, loc["slots"], strict=True):
            expected[scope, entity, predicate] = {role: location(node) for role, node in
                (("heading", heading), ("record", row), ("entity", entity_node), ("field", labels[i]), ("value", values[j]))}
    return expected


def measure(claims, gold, locations, elapsed, model_calls=0):
    unique = {(*key(c), c["value"]["unit"], c["value"]["minor"]): c for c in claims}
    expected = {(*k, *value) for k, value in gold.items()}
    correct = set(unique) & expected
    accepted_keys = {fact[:3] for fact in unique}
    by_key = defaultdict(set)
    for fact in unique:
        by_key[fact[:3]].add(fact[3:])

    def matches_evidence(fact):
        claim = unique[fact]
        independent = locations[fact[:3]]
        actual = {role: (ref["line"], ref["column"], ref["quote"]) for role, ref in claim["evidence"].items()}
        return all(actual.get(role) == ref for role, ref in independent.items())

    def display(edge):
        return dict(zip(("scope", "entity", "predicate", "unit", "minor"), edge, strict=True))

    return {"gold": len(expected), "published": len(unique), "correct": len(correct),
            "wrong_edges": len(set(unique) - expected), "correct_edges_withheld": len(expected - set(unique)),
            "covered_keys": len(accepted_keys & set(gold)), "evidence_correct": sum(matches_evidence(fact) for fact in correct),
            "lookup_correct": sum(by_key[k] == {v} for k, v in gold.items()),
            "wrong": [display(edge) for edge in sorted(set(unique) - expected)],
            "withheld": [display(edge) for edge in sorted(expected - set(unique))],
            "model_calls": model_calls, "elapsed_ms": round(elapsed * 1000, 3)}


def train(examples):
    baseline, accepted, default = {}, {}, {}
    for example in examples:
        snapshot = example.snapshot
        doc = Document(snapshot.html)
        family = (snapshot.domain, snapshot.family)
        if family not in baseline:
            baseline[family] = {pred: positional(doc, snapshot.domain, pred) for pred in FIELDS[snapshot.domain]}
        default.setdefault(snapshot.domain, baseline[family])
        installed = accepted.get(family, {})
        audit_result = audit(doc, snapshot.domain, snapshot.family, installed, examples,
                             baseline_rules=baseline[family])
        accepted[family] = {**installed, **audit_result.accepted}
    return baseline, accepted, default


def evaluate_snapshot(snapshot, examples, baseline, trained, provider=None):
    html = snapshot.html
    runs = {}
    for stage in ("B", "C", "D_before"):
        start = perf_counter()
        doc = Document(html)
        claims = []
        for predicate in FIELDS[snapshot.domain]:
            rule = (trained if stage == "D_before" else baseline).get(predicate)
            if rule is None:
                continue
            if stage == "D_before":
                result, _, issues = assess(doc, rule, semantic=True)
            else:
                result = execute(doc, rule, structural=stage == "C")
                issues = result.issues if stage == "C" else []
            if not issues:
                claims.extend(result.claims)
        runs[stage] = (claims, perf_counter() - start, 0)

    start = perf_counter()
    calls = provider.calls if provider else 0
    result = audit(Document(html), snapshot.domain, snapshot.family, trained, examples, provider,
                   baseline_rules=baseline)
    runs["D"] = (list(result.verified.values()), perf_counter() - start, provider.calls - calls if provider else 0)
    if provider:
        start = perf_counter()
        calls = provider.calls
        claims = provider.flattened(html, snapshot.domain)
        runs["A"] = (claims, perf_counter() - start, provider.calls - calls)
    return runs, result.reports


def aggregate(rows):
    totals = {}
    keys = ("gold", "published", "correct", "wrong_edges", "correct_edges_withheld",
            "covered_keys", "evidence_correct", "lookup_correct", "model_calls", "elapsed_ms")
    for mode in rows[0]["metrics"]:
        totals[mode] = total = {k: sum(row["metrics"][mode][k] for row in rows) for k in keys}
        tp, published, gold = (total[k] for k in ("correct", "published", "gold"))
        fractions = {
            "precision": tp / published if published else None,
            "recall": tp / gold,
            "f1": 2 * tp / (published + gold),
            "acceptance_coverage": total["covered_keys"] / gold,
            "evidence_location_accuracy": total["evidence_correct"] / published if published else None,
            "downstream_lookup_accuracy": total["lookup_correct"] / gold,
        }
        total.update({k: round(v, 4) if v is not None else None for k, v in fractions.items()})
        total["elapsed_ms"] = round(total["elapsed_ms"], 3)
    return totals


def benchmark(provider=None):
    examples = development()
    specifications = read_annotations("holdout")
    learned, installed, default = train(examples)
    assert not ({e.snapshot.source for e in examples} & {item["source"] for item in specifications})
    rows = []
    for annotation in specifications:
        snapshot = as_snapshot(annotation)
        family_key = (snapshot.domain, snapshot.family)
        known = annotation["group"] == "known_revision"
        assert known == (family_key in learned)
        baseline = learned.get(family_key, default[snapshot.domain])
        earlier = as_snapshot(annotation, earlier=True)
        # Read both originals in the held-out lineage. Only later revisions are scored.
        # Prior labels and facts from this lineage never enter enrollment or repair.
        _ = earlier.html
        predictions, reports = evaluate_snapshot(snapshot, examples, baseline, installed.get(family_key, baseline), provider)
        gold = gold_facts(annotation)
        locations = independent_locations(snapshot.html, annotation)
        metrics = {mode: measure(claims, gold, locations, elapsed, calls)
                   for mode, (claims, elapsed, calls) in predictions.items()}
        repairs = []
        for report in reports:
            predicate = report["predicate"]
            attempts = report["status"] in {"repaired", "review"}
            repair_correct = (report["status"] == "repaired" and
                              not any(item["predicate"] == predicate for item in metrics["D"]["withheld"] + metrics["D"]["wrong"]))
            repairs.append({"predicate": predicate, "attempted": attempts, "status": report["status"],
                            "successful": repair_correct, "reasons": report["reasons"],
                            "candidates": len(report["candidates"])})
        rows.append({"snapshot": snapshot.id, "lineage": snapshot.source, "earlier_snapshot": earlier.id,
                     "domain": snapshot.domain, "family": snapshot.family, "split": annotation["group"],
                     "notes": annotation["note"], "metrics": metrics, "repairs": repairs})

    groups = {}
    for group in ("all", "known_revision", "unseen_family", "fees", "catalog"):
        selected = [r for r in rows if group == "all" or group in (r["split"], r["domain"])]
        trials = [trial for r in selected for trial in r["repairs"] if trial["attempted"]]
        groups[group] = {"metrics": aggregate(selected), "repair_attempts": len(trials),
                         "successful_repairs": sum(r["successful"] for r in trials)}
    return {"corpus": {"kind": "synthetic hand-annotated HTML", "development_snapshots": len(examples),
                       "scored_snapshots": len(rows), "held_out_lineages": len(rows),
                       "development_families": sorted({e.snapshot.family for e in examples}),
                       "holdout_families": sorted({r["family"] for r in rows})},
            "arms": {"A": "Measured through inherited flattening and HF adapter" if provider else "Live model unmeasured",
                     "B": "Enrolled positional rule, no drift checks",
                     "C": "Same rule with structural, datatype and quote checks",
                     "D_before": "Installed rule with semantic association and transformation gates",
                     "D": "Installed rule and bounded repairs with semantic and transformation gates"},
            "model": {"id": provider.adapter.model, "max_new_tokens": 2048,
                      "usage_by_invocation": provider.usage} if provider else None,
            "groups": groups, "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Run A and HF-powered D with one shared model adapter")
    parser.add_argument("--output", type=Path, help="Override the fixture/live report filename")
    args = parser.parse_args()
    provider = None
    if args.live:
        from .hf import HuggingFaceProvider
        provider = HuggingFaceProvider()
    output = args.output or Path("reports/drift-benchmark-live.json" if args.live else "reports/drift-benchmark.json")
    results = benchmark(provider)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(output), "groups": results["groups"]}, indent=2))


if __name__ == "__main__":
    main()
