"""Rebuild verified policy and uncertainty from immutable observations and units."""
from evidence_graph.models import Block, canonical, digest
from .contract import CONFIG, Scope, lookup_key, potential_keys, scope_options, validate


def observation_units(observations, config=CONFIG, mode="context"):
    units = {}
    for observation in observations:
        for raw in observation["blocks"]:
            block = Block(**raw)
            key = config.cache_key(block, mode)
            if mode == "full":
                key = digest([key, observation["source"], observation["revision"], block.location])
            binding = {"observation": observation["id"], "source": observation["source"],
                "revision": observation["revision"], "location": block.location}
            unit = units.setdefault(key, {"key": key, "input": block.extraction_input(),
                "bindings": [], "status": "pending", "attempts": 0, "raw": None})
            unit["bindings"].append(binding)
    return units


def resolve_unit(unit, observations):
    """Validate every reused extraction against each occurrence's actual input."""
    raw = unit.get("raw")
    if not isinstance(raw, dict) or not isinstance(raw.get("supported"), bool) or not isinstance(raw.get("claims"), list):
        raise ValueError("Extractor must return {supported:bool, claims:list}")
    occurrences, issues = {}, []
    if not raw["supported"]:
        return [], [raw.get("reason", "Unsupported policy")]
    for binding in unit["bindings"]:
        observation = observations[binding["observation"]]
        block = Block(**next(b for b in observation["blocks"] if b["location"] == binding["location"]))
        if block.issue:
            issues.append(block.issue)
            continue
        # Empty extraction is supported only for explicitly marked information.
        if not raw["claims"] and not block.text.startswith("Information:"):
            issues.append("No supported policy extracted from policy-bearing or unknown input")
        for candidate in raw["claims"]:
            try:
                occurrence = validate(candidate, block, observation["source"], observation["revision"], observation["observed_at"])
                occurrence["observation"] = observation["id"]
                occurrences[occurrence["id"]] = occurrence
            except (ValueError, TypeError) as exc:
                issues.append(str(exc))
    # Fail closed for an incompletely supported unit; keep invalid output audited.
    return ([], issues) if issues else (list(occurrences.values()), [])


def build_projection(observations, units, scopes):
    observations = {o["id"]: o for o in observations}
    occurrences, blockers = [], {}
    for key, unit in units.items():
        state = unit["status"]
        resolved = []
        if state in {"verified", "unsupported"} and unit.get("raw") is not None:
            resolved, issues = resolve_unit(unit, observations)
            state = "unsupported" if issues else "verified"
        if state == "verified":
            occurrences.extend(resolved)
        else:
            for binding in unit["bindings"]:
                observation = observations[binding["observation"]]
                block = Block(**next(b for b in observation["blocks"] if b["location"] == binding["location"]))
                for lookup in potential_keys(block, scopes):
                    blockers.setdefault(lookup, []).append({"unit": key,
                        "reason": "unsupported_policy" if state == "unsupported" else "pending_extraction",
                        "scope_options": scope_options(block)})
    return {"occurrences": sorted(occurrences, key=lambda o: o["id"]), "blockers": blockers}


def lookup(projection, scope, kind, effective_on):
    key = lookup_key(scope, kind)
    occurrences = [o for o in projection["occurrences"] if o["claim"]["key"] == key and
        (o["claim"]["effective_from"] is None or o["claim"]["effective_from"] <= str(effective_on))]
    # Current sources can publish future policies. Select the latest applicable
    # effective date; conflicting values at that same effective date stay conflict.
    if occurrences:
        latest = max(o["claim"]["effective_from"] or "0000-01-01" for o in occurrences)
        occurrences = [o for o in occurrences if (o["claim"]["effective_from"] or "0000-01-01") == latest]
    values = {canonical(o["claim"]["value"]): o["claim"]["value"] for o in occurrences}
    blocked = projection["blockers"].get(key, [])
    status = ("unsupported_policy" if any(b["reason"] == "unsupported_policy" for b in blocked)
              else "pending_extraction") if blocked else "missing_evidence" if not values else "conflict" if len(values) > 1 else "supported"
    return {"key": key, "kind": kind, "scope": Scope.model_validate(scope).model_dump(),
        "status": status, "values": list(values.values()), "citations": occurrences, "blockers": blocked,
        "effective_on": str(effective_on)}


def evidence_ids(lookups):
    return sorted({o["id"] for result in lookups for o in result["citations"]})


def projection_fingerprint(projection):
    return digest(projection)
