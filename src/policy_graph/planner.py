"""Persistent adaptive verification with a hard, pre-reserved attempt budget."""
from copy import deepcopy
from datetime import datetime, timezone
from threading import RLock
import uuid
from evidence_graph.models import Block, digest
from .checker import check_proof
from .contract import Profile, VERSION, now, potential_keys
from .decisions import evaluate
from .projection import build_projection, observation_units, projection_fingerprint, resolve_unit
from .incremental import affected_profiles, changed_keys, dependency_index, projection_signatures


class VerificationPlanner:
    def __init__(self, store, extractor, incremental=True):
        self.store, self.extractor, self.lock = store, extractor, RLock()
        self.incremental = incremental

    def observations(self, manifest):
        observations = []
        for source, oid in sorted(manifest.items()):
            observation = self.store.get("observations", oid)
            if not observation or observation["source"] != source:
                raise ValueError("Unknown or incorrectly scoped observed revision")
            observations.append(observation)
        return observations

    def create(self, manifest, profiles, budget, starting_cache=None, strategy="adaptive", run_id=None, previous=None):
        if not isinstance(budget, int) or isinstance(budget, bool) or budget < 0 or budget > 10000 or strategy not in {"adaptive", "source_order", "largest_cohort"}:
            raise ValueError("Invalid budget or strategy")
        profiles = [Profile.model_validate(p).model_dump(mode="json") for p in profiles]
        if len({p["id"] for p in profiles}) != len(profiles) or not profiles:
            raise ValueError("Cohort must have unique IDs and at least one synthetic profile")
        run_id = run_id or str(uuid.uuid4())
        if self.store.get("runs", run_id):
            prior_pin = self.store.get("run_pins", run_id)
            if prior_pin["manifest"] != manifest or prior_pin["profiles"] != profiles or prior_pin["budget"] != budget or prior_pin["strategy"] != strategy:
                raise ValueError("Run ID already used for different pinned inputs")
            return self.store.get("runs", run_id)
        observations = self.observations(manifest)
        units = observation_units(observations, self.extractor.config)
        starting_cache = starting_cache or {}
        index = {o["id"]: o for o in observations}
        for key, unit in units.items():
            if key in starting_cache:
                unit["raw"] = deepcopy(starting_cache[key])
                _, issues = resolve_unit(unit, index)
                unit["status"] = "unsupported" if issues else "verified"
                unit["cache_reused"] = True
        pin = {"id": run_id, "manifest": manifest, "profiles": profiles, "budget": budget,
            "strategy": strategy, "policy_version": VERSION, "config": self.extractor.config.model_dump(),
            "starting_cache_hash": digest(starting_cache), "previous": previous or {}, "created_at": now()}
        self.store.put("run_pins", run_id, pin, immutable=True)
        run = {"id": run_id, "budget": budget, "spent": 0, "units": units, "events": [],
            "requests": {}, "strategy": strategy, "created_at": pin["created_at"], "previous": previous or {}}
        self._refresh(run, pin, observations)
        return self.store.put("runs", run_id, run, expected=0)

    def _refresh(self, run, pin, observations=None):
        observations = observations or self.observations(pin["manifest"])
        scopes = {digest(p["scope"]): p["scope"] for p in pin["profiles"]}
        projection = build_projection(observations, run["units"], list(scopes.values()))
        signatures = projection_signatures(projection)
        changed = changed_keys(run.get("projection_signatures", {}), signatures)
        index = run.get("dependency_index") or dependency_index(pin["profiles"])
        previous_cases = {case["profile_id"]: case for case in run.get("cases", [])}
        selected = affected_profiles(index, changed)
        if not previous_cases or (changed and not self.incremental):
            selected = {p["id"] for p in pin["profiles"]}
        checkpoint_id = digest([run["id"], run["units"]])
        self.store.put("checkpoints", checkpoint_id, {"id": checkpoint_id, "run_id": run["id"],
                       "units": run["units"]}, immutable=True)
        cases = []
        for profile in pin["profiles"]:
            if profile["id"] not in selected and profile["id"] in previous_cases:
                cases.append(previous_cases[profile["id"]])
                continue
            case = evaluate(profile, projection)
            if case["decision"] != "needs_review":
                proof = {"run_id": run["id"], "checkpoint": checkpoint_id, "profile": profile,
                    "policy_version": VERSION, "manifest": pin["manifest"], "cohort_hash": digest(pin["profiles"]),
                    "coverage": sorted(run["units"]), "projection_hash": projection_fingerprint(projection),
                    **{k: case[k] for k in ("decision", "outcomes", "decisive", "skipped", "decisive_evidence")}}
                proof["id"] = digest(proof)
                check = check_proof(self.store, proof)
                if check["valid"]:
                    self.store.put("proofs", proof["id"], proof, immutable=True)
                    case["proof_id"] = proof["id"]
                else:
                    case["decision"] = "needs_review"
                    case["checker_error"] = check["reason"]
            cases.append(case)
        run["cases"] = cases
        prior_total = run.get("evaluation_stats", {}).get("total_profiles_evaluated", 0)
        run["evaluation_stats"] = {"mode": "indexed" if self.incremental else "full",
            "total_profiles_evaluated": prior_total + len(selected), "last_profiles_evaluated": sorted(selected),
            "last_reused": len(cases) - len(selected), "changed_lookup_keys": changed}
        run["dependency_index"], run["projection_signatures"] = index, signatures
        run["settled"] = sum(c["decision"] != "needs_review" for c in cases)
        run["pending"] = len(cases) - run["settled"]
        run["checkpoint"] = checkpoint_id
        ranking = self.rank(run, pin)
        run["ranking"] = ranking
        run["stop_reason"] = "all_decisions_settled" if not run["pending"] else "budget_used" if run["spent"] >= run["budget"] else "eligible_work_exhausted" if not ranking else None
        groups = {}
        for case in cases:
            if case["decision"] == "needs_review":
                key = digest([case["remaining_keys"], case["outcomes"]])
                group = groups.setdefault(key, {"keys": case["remaining_keys"], "profiles": []})
                group["profiles"].append(case["profile_id"])
        run["condition_groups"] = list(groups.values())

    def rank(self, run, pin):
        scopes = [p["scope"] for p in pin["profiles"]]
        options = []
        for order, (key, unit) in enumerate(run["units"].items()):
            if unit["status"] not in {"pending", "failed"} or unit["attempts"] >= 2:
                continue
            block = Block(location="", **unit["input"])
            affected = potential_keys(block, scopes)
            options.append({"unit": key, "order": order, "keys": affected,
                            "source": unit["bindings"][0]["source"], "text": block.text})
        units_by_lookup = {}
        for option in options:
            for key in option["keys"]:
                units_by_lookup.setdefault(key, set()).add(option["unit"])
        needed = {case["profile_id"]: sorted({unit for key in case["remaining_keys"] for unit in units_by_lookup.get(key, ())})
                  for case in run["cases"] if case["decision"] == "needs_review"}
        ranking = []
        for option in options:
            impacted = [profile for profile, keys in needed.items() if option["unit"] in keys]
            if not impacted:
                continue
            score = sum(1 / len(needed[p]) ** 2 for p in impacted)
            ranking.append({**option, "impacted_profiles": impacted,
                "one_unit_away": sum(len(needed[p]) == 1 for p in impacted), "score": round(score, 8),
                "reason": "Sum of 1/(remaining relevant units)^2 across unresolved profiles; favors shared evidence and completion"})
        strategy = run["strategy"]
        return sorted(ranking, key=lambda r: ((-r["score"] if strategy == "adaptive" else
            -len(r["impacted_profiles"]) if strategy == "largest_cohort" else 0), r["order"], r["unit"]))

    def step(self, run_id, request_id):
        with self.lock:
            run = self.store.get("runs", run_id)
            pin = self.store.get("run_pins", run_id)
            if not run or not pin:
                raise ValueError("Unknown verification run")
            if request_id in run["requests"]:
                return run
            if run.get("stop_reason") and not any(unit["status"] == "inflight" for unit in run["units"].values()):
                return run
            # An interrupted call remains charged. A new explicit step can retry
            # it, but cannot silently reissue a possibly already-paid invocation.
            recovered = False
            for unit in run["units"].values():
                if unit["status"] == "inflight":
                    age = (datetime.now(timezone.utc) - datetime.fromisoformat(unit["reserved_at"])).total_seconds()
                    if age < 60:
                        return run  # Another worker may still be executing it.
                    unit["status"] = "failed"
                    unit["error"] = "Interrupted attempt; reservation remains charged"
                    recovered = True
            self._refresh(run, pin)
            if run["stop_reason"]:
                return self.store.put("runs", run_id, run, expected=run["_version"]) if recovered else run
            selected = run["ranking"][0]
            key = selected["unit"]
            run["spent"] += 1
            run["units"][key]["attempts"] += 1
            run["units"][key]["status"] = "inflight"
            run["units"][key]["reserved_at"] = now()
            run["requests"][request_id] = {"unit": key, "state": "reserved"}
            run = self.store.put("runs", run_id, run, expected=run["_version"])
            # Reservation is durable BEFORE invoking the external extractor.
            try:
                raw = self.extractor.extract(run["units"][key]["input"])
                trial = {**run["units"][key], "raw": raw}
                observations = {o["id"]: o for o in self.observations(pin["manifest"])}
                _, issues = resolve_unit(trial, observations)
                unit_state = "unsupported" if issues else "verified"
                error = "; ".join(issues) if issues else None
            except Exception as exc:
                raw, unit_state, error = None, "failed", type(exc).__name__
            run["units"][key].update(raw=raw, status=unit_state, error=error)
            run["requests"][request_id]["state"] = "completed"
            run["events"].append({"step": run["spent"], **selected, "status": unit_state, "error": error,
                                  "provider_usage": self.extractor.usage[-1] if self.extractor.usage else None})
            self._refresh(run, pin)
            run["events"][-1]["evaluation"] = deepcopy(run["evaluation_stats"])
            return self.store.put("runs", run_id, run, expected=run["_version"])

    def run(self, run_id):
        while True:
            state = self.store.get("runs", run_id)
            if state is None:
                raise ValueError("Unknown verification run")
            if state["stop_reason"]:
                return state
            before = state["spent"]
            state = self.step(run_id, str(uuid.uuid4()))
            if state["spent"] == before or state["stop_reason"]:
                return state
