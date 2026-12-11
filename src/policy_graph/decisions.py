"""Three-valued AND(score, deadline, AND(document OR modeled waivers))."""
from .contract import KINDS, Profile
from .projection import evidence_ids, lookup


def evaluate(profile: dict, projection: dict):
    p = Profile.model_validate(profile)
    queries = {kind: lookup(projection, p.scope.model_dump(), kind, p.application_date) for kind in KINDS}
    rules = {}
    for name, kind in (("score", "MINIMUM_SCORE"), ("deadline", "APPLICATION_DEADLINE")):
        query = queries[kind]
        truth = None
        if query["status"] == "supported":
            value = query["values"][0]
            truth = p.score >= value["percent"] if name == "score" else p.application_date.isoformat() <= value["date"]
        rules[name] = {"truth": truth, "reason": query["status"] if truth is None else
            "inclusive_cutoff_met" if truth and name == "score" else "on_or_before_deadline" if truth else
            "below_minimum_score" if name == "score" else "after_deadline",
            "keys": [query["key"]], "citations": query["citations"], "branches": []}
    docs, waivers = queries["REQUIRED_DOCUMENT"], queries["WAIVER"]
    supplied = {d.strip().casefold() for d in p.documents}
    branches, used_queries = [], [docs]
    document_truth = None
    reason = docs["status"]
    if docs["status"] == "supported":
        for document in docs["values"][0]["documents"]:
            if document in supplied:
                branches.append({"document": document, "truth": True, "reason": "provided_document",
                                 "skipped": "waiver branch cannot change true OR"})
            else:
                used_queries.append(waivers)
                truth = None
                if waivers["status"] == "supported":
                    alternatives = [a["alternative"] for a in waivers["values"][0]["alternatives"] if a["document"] == document]
                    truth = any(a in supplied for a in alternatives)
                branches.append({"document": document, "truth": truth,
                    "reason": waivers["status"] if truth is None else "verified_waiver" if truth else "document_and_waivers_not_met"})
        document_truth = False if any(b["truth"] is False for b in branches) else True if all(b["truth"] is True for b in branches) else None
        reason = "documents_or_waivers_met" if document_truth is True else "required_document_not_met" if document_truth is False else waivers["status"]
    elif waivers["status"] in {"pending_extraction", "unsupported_policy"}:
        # The unknown document list may require a modeled alternative as well.
        used_queries.append(waivers)
    rules["documents"] = {"truth": document_truth, "reason": reason,
        "keys": sorted({q["key"] for q in used_queries}),
        "citations": [o for q in used_queries for o in q["citations"]], "branches": branches}
    false_rules = [name for name in ("score", "deadline", "documents") if rules[name]["truth"] is False]
    decision = "ineligible" if false_rules else "eligible" if all(r["truth"] is True for r in rules.values()) else "needs_review"
    decisive = false_rules[:1] if false_rules else list(rules) if decision == "eligible" else []
    skipped = [name for name in rules if name not in decisive] if decisive else []
    return {"profile_id": p.id, "decision": decision, "rules": rules,
        "outcomes": {k: r["truth"] for k, r in rules.items()}, "decisive": decisive, "skipped": skipped,
        "decisive_evidence": sorted({o["id"] for name in decisive for o in rules[name]["citations"]}),
        "remaining_keys": sorted({key for rule in rules.values() if rule["truth"] is None for key in rule["keys"]}) if decision == "needs_review" else [],
        "dependencies": [{"key": q["key"], "kind": kind, "status": q["status"],
                          "evidence": evidence_ids([q])} for kind, q in queries.items()],
        "fees": queries["APPLICATION_FEE"], "proof_id": None}
