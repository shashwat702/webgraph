"""Shared ingestion, historical lookup, profiles and dependency-based impact."""
from copy import deepcopy
from threading import RLock
import uuid
from evidence_graph.models import Block, canonical, digest
from .parser import parse_policy_html
from evidence_graph.engine import RevisionCollision, StaleRevision
from .contract import KINDS, VERSION, Profile, Scope, lookup_key, now, scope_from
from .corpus import FIXTURES, PROFILES, SCENARIOS, fixture, html
from .decisions import evaluate
from .extractor import PolicyFixtureExtractor
from .planner import VerificationPlanner
from .projection import build_projection, lookup, observation_units, resolve_unit


class IngestionFailure(Exception):
    def __init__(self, job):
        self.job = job
        super().__init__("Policy ingestion failed; previous publication is preserved")


class PolicyService:
    def __init__(self, store, extractor=None):
        self.store = store
        self.extractor = extractor or PolicyFixtureExtractor()
        self.planner = VerificationPlanner(store, self.extractor)
        self.lock = RLock()

    def current_manifest(self):
        return {source: state["observation"] for source, state in self.store.source_state().items()}

    def observe(self, source, revision, content):
        if len(content.encode("utf-8")) > 2_000_000:
            raise ValueError("HTML snapshot exceeds prototype limit")
        label = digest([source, revision, self.extractor.config.parser])
        prior = self.store.get("observation_labels", label)
        content_hash = digest(content)
        if prior:
            if prior["content_hash"] != content_hash:
                raise RevisionCollision("Immutable source revision label reused with different HTML")
            return self.store.get("observations", prior["observation"])
        blocks = parse_policy_html(content)
        observation_id = digest([source, revision, content_hash, self.extractor.config.parser])
        observation = {"id": observation_id, "source": source, "revision": revision,
            "content_hash": content_hash, "observed_at": now(), "retrieved_at": now(),
            "html": content, "blocks": [b.model_dump(mode="json") for b in blocks],
            "parser": self.extractor.config.parser}
        try:
            self.store.put("observations", observation_id, observation, immutable=True)
        except RevisionCollision:
            # Concurrent observations can have different retrieval timestamps.
            # The first immutable snapshot wins if its actual content is identical.
            stored = self.store.get("observations", observation_id)
            if not stored or any(stored[k] != observation[k] for k in ("source", "revision", "content_hash", "html", "blocks", "parser")):
                raise
        self.store.put("observation_labels", label, {"observation": observation_id, "content_hash": content_hash}, immutable=True)
        return self.store.get("observations", observation_id)

    def observe_fixture(self, id):
        f = fixture(id)
        return self.observe(f["source"], f["revision"], html(id))

    def ingest_fixture(self, id, expected_version):
        f = fixture(id)
        return self.ingest(f["source"], f["revision"], html(id), expected_version, fixture_id=id)

    def refresh_public(self, source_id, expected_version):
        from .fetch import fetch_html
        job = {"id": str(uuid.uuid4()), "source": source_id, "status": "fetching", "started_at": now()}
        self.store.put("jobs", job["id"], job)
        try:
            source, content = fetch_html(source_id)
        except Exception as exc:
            job.update(status="failed", phase="fetch", error_type=type(exc).__name__, finished_at=now())
            self.store.put("jobs", job["id"], job)
            raise IngestionFailure(job) from exc
        return self.ingest(source, digest(content)[:16], content, expected_version, job=job)

    def ingest(self, source, revision, content, expected_version, fixture_id=None, job=None, mode="context", recompute=True):
        with self.lock:
            job = job or {"id": str(uuid.uuid4()), "source": source, "revision": revision,
                          "fixture": fixture_id, "started_at": now()}
            job.update(status="extracting", phase="parse", extractor_calls=0, cache_hits=0)
            self.store.put("jobs", job["id"], job)
            try:
                observation = self.observe(source, revision, content)
                publication_id = digest([observation["id"], self.extractor.config.model_dump()])
                prior = self.store.published(publication_id)
                if prior:
                    event = self._impact(prior) if recompute else None
                    job.update(status="idempotent", publication=publication_id, finished_at=now())
                    self.store.put("jobs", job["id"], job)
                    return {"job": job, "revision": prior, "impact": event}
                source_state = self.store.source_state().get(source, {"version": 0})
                if source_state["version"] != expected_version:
                    raise StaleRevision("Source version changed before extraction")
                before = self.current_manifest()
                units = observation_units([observation], self.extractor.config, mode)
                cache = {}
                job["phase"] = "extraction"
                for key, unit in units.items():
                    raw = None if mode == "full" else self.store.cached(key)
                    if raw is None:
                        job["extractor_calls"] += 1
                        raw = self.extractor.extract(unit["input"])
                        cache[key] = raw
                    else:
                        job["cache_hits"] += 1
                    unit.update(raw=raw)
                    _, issues = resolve_unit(unit, {observation["id"]: observation})
                    unit["status"] = "unsupported" if issues else "verified"
                    unit["issues"] = issues
                    unit["occurrences"], _ = resolve_unit(unit, {observation["id"]: observation})
                after = {**before, source: observation["id"]}
                payload = {"id": publication_id, "source": source, "revision": revision,
                    "observation": observation["id"], "content_hash": observation["content_hash"],
                    "units": units, "before_manifest": before, "after_manifest": after,
                    "observed_at": observation["observed_at"], "published_at": now(),
                    "config": self.extractor.config.model_dump()}
                job["phase"] = "publication"
                status = self.store.publish(payload, expected_version, cache)
                job.update(status=status, publication=publication_id, finished_at=now(),
                           unsupported_units=sum(u["status"] == "unsupported" for u in units.values()))
                self.store.put("jobs", job["id"], job)
                event = self._impact(payload) if recompute else None
                return {"job": job, "revision": payload, "impact": event}
            except (StaleRevision, RevisionCollision) as exc:
                job.update(status="rejected", error_type=type(exc).__name__, finished_at=now())
                self.store.put("jobs", job["id"], job)
                raise
            except Exception as exc:
                # If post-publication impact failed, distinguish it from a failed
                # extraction. Retrying the revision resumes the idempotent event.
                committed = bool(job.get("publication") and self.store.published(job["publication"]))
                job.update(status="impact_pending" if committed else "failed", error_type=type(exc).__name__, finished_at=now())
                self.store.put("jobs", job["id"], job)
                raise IngestionFailure(job) from exc

    def manifest_units(self, manifest):
        observations = self.planner.observations(manifest)
        units = observation_units(observations, self.extractor.config)
        for observation in observations:
            publication = self.store.published(digest([observation["id"], self.extractor.config.model_dump()]))
            if publication:
                for key, unit in publication["units"].items():
                    if key in units:
                        units[key]["raw"] = unit["raw"]
                        units[key]["status"] = unit["status"]
        return observations, units

    def projection(self, manifest, scopes):
        observations, units = self.manifest_units(manifest)
        return build_projection(observations, units, scopes)

    def query(self, scope, kind, effective_on="2027-06-01", manifest=None):
        scope = Scope.model_validate(scope).model_dump()
        manifest = self.current_manifest() if manifest is None else manifest
        result = lookup(self.projection(manifest, [scope]), scope, kind, effective_on)
        return {**result, "manifest": manifest,
            "explanation": {"supported": "Evidence supports this scoped value", "missing_evidence": "No applicable supported policy; provide or publish evidence",
                "conflict": "Current sources disagree; review all cited values", "pending_extraction": "Observed changes still need verification",
                "unsupported_policy": "Scope, policy grammar or evidence is unsupported"}[result["status"]]}

    def register_profile(self, profile):
        profile = Profile.model_validate(profile).model_dump(mode="json")
        snapshot = digest(profile)
        self.store.put("profile_snapshots", snapshot, {"id": snapshot, "profile": profile}, immutable=True)
        self.store.put("profiles", profile["id"], {"id": profile["id"], "snapshot": snapshot, "profile": profile})
        return profile

    def evaluate_profiles(self, profiles, manifest=None):
        manifest = self.current_manifest() if manifest is None else manifest
        results, fresh = {}, []
        for profile in profiles:
            profile = Profile.model_validate(profile).model_dump(mode="json")
            decision_id = digest([profile, manifest, VERSION])
            prior = self.store.get("decisions", decision_id)
            if prior:
                results[profile["id"]] = prior
            else:
                fresh.append(profile)
        if fresh:
            _, units = self.manifest_units(manifest)
            cache = {k: u["raw"] for k, u in units.items() if u.get("raw") is not None}
            run = self.planner.create(manifest, fresh, 0, cache)
            for profile, case in zip(fresh, run["cases"]):
                decision_id = digest([profile, manifest, VERSION])
                record = {"id": decision_id, "profile": profile, "manifest": manifest,
                          "policy_version": VERSION, "result": case, "run_id": run["id"]}
                results[profile["id"]] = self.store.put("decisions", decision_id, record, immutable=True)
        for profile_id, record in results.items():
            self.store.put("latest_decisions", profile_id, {"id": profile_id, "decision": record["id"]})
        return list(results.values())

    def _impact(self, publication):
        event_id = publication["id"]
        prior = self.store.get("impact_events", event_id)
        if prior and prior.get("complete"):
            return prior
        profiles = [p["profile"] for p in self.store.list("profiles")]
        scopes = [p["scope"] for p in profiles]
        before = self.projection(publication["before_manifest"], scopes)
        after = self.projection(publication["after_manifest"], scopes)
        keys = {lookup_key(p["scope"], k) for p in profiles for k in KINDS}
        keys |= {o["claim"]["key"] for proj in (before, after) for o in proj["occurrences"]}
        def signature(projection, key):
            return digest({"evidence": [o for o in projection["occurrences"] if o["claim"]["key"] == key],
                           "blockers": projection["blockers"].get(key, [])})
        changed = sorted(key for key in keys if signature(before, key) != signature(after, key))
        selected = []
        for profile in profiles:
            previous_id = self.store.get("latest_decisions", profile["id"])
            previous = self.store.get("decisions", previous_id["decision"]) if previous_id else None
            dependencies = previous["result"]["dependencies"] if previous else [
                {"key": lookup_key(profile["scope"], k), "status": "missing_evidence", "kind": k} for k in KINDS]
            reasons = [d for d in dependencies if d["key"] in changed]
            if reasons:
                selected.append({"profile": profile, "before": previous, "reasons": reasons})
        # Save selection BEFORE recomputation so retry can finish the same event.
        event = prior or {"id": event_id, "source": publication["source"], "revision": publication["revision"],
            "before_manifest": publication["before_manifest"], "after_manifest": publication["after_manifest"],
            "changed_keys": changed, "selection": selected, "complete": False}
        self.store.put("impact_events", event_id, event)
        decisions = self.evaluate_profiles([item["profile"] for item in event["selection"]], publication["after_manifest"])
        event["affected"] = [{**item, "after": next(d for d in decisions if d["profile"]["id"] == item["profile"]["id"])} for item in event["selection"]]
        event.update(complete=True, profiles_evaluated=len(decisions))
        return self.store.put("impact_events", event_id, event)

    def prepare_scenario(self, scenario_id):
        scenario = SCENARIOS[scenario_id]
        baseline = [self.observe_fixture(id) for id in scenario["baseline"]]
        preparation_id = digest([scenario_id, [o["id"] for o in baseline], self.extractor.config.model_dump()])
        prior = self.store.get("scenario_preparations", preparation_id)
        if prior:
            return prior
        units = observation_units(baseline, self.extractor.config)
        cache, calls = {}, 0
        for key, unit in units.items():
            calls += 1
            raw = self.extractor.extract(unit["input"])
            unit.update(raw=raw, status="verified")
            _, issues = resolve_unit(unit, {o["id"]: o for o in baseline})
            if issues:
                raise ValueError("Scenario baseline is not supported")
            cache[key] = raw
        baseline_run = self.planner.create({o["source"]: o["id"] for o in baseline}, scenario["profiles"], 0, cache)
        previous = {case["profile_id"]: case for case in baseline_run["cases"]}
        return self.store.put("scenario_preparations", preparation_id, {"id": preparation_id,
            "cache": cache, "preparation_calls": calls, "previous": previous, "baseline_run": baseline_run["id"]}, immutable=True)

    def create_scenario_run(self, scenario_id, budget, strategy="adaptive", run_id=None, cohort="scenario"):
        scenario = SCENARIOS[scenario_id]
        prepared = self.prepare_scenario(scenario_id)
        profiles = scenario["profiles"] if cohort == "scenario" else scenario["profiles"][:1] if cohort == "first" else scenario["profiles"][-1:]
        observations = [self.observe_fixture(id) for id in scenario["observed"]]
        run = self.planner.create({o["source"]: o["id"] for o in observations}, profiles, budget,
            prepared["cache"], strategy, run_id, prepared["previous"])
        run["preparation_calls"] = prepared["preparation_calls"]
        run["scenario"] = scenario_id
        return self.store.put("runs", run["id"], run, expected=run["_version"])

    def compare_manifests(self, before_manifest, after_manifest):
        profiles = [p["profile"] for p in self.store.list("profiles")]
        scopes = {canonical(p["scope"]): p["scope"] for p in profiles}
        for manifest in (before_manifest, after_manifest):
            for observation in self.planner.observations(manifest):
                for raw in observation["blocks"]:
                    scope = scope_from(Block(**raw))
                    if scope: scopes[canonical(scope.model_dump())] = scope.model_dump()
        before = self.projection(before_manifest, list(scopes.values()))
        after = self.projection(after_manifest, list(scopes.values()))
        changes = []
        for scope in scopes.values():
            for kind in KINDS:
                old, new = lookup(before, scope, kind, "9999-12-31"), lookup(after, scope, kind, "9999-12-31")
                if digest(old) != digest(new):
                    changes.append({"key": new["key"], "scope": scope, "kind": kind, "before": old, "after": new})
        changed_keys = {c["key"] for c in changes}
        affected = []
        for profile in profiles:
            reasons = [k for k in KINDS if lookup_key(profile["scope"], k) in changed_keys]
            if reasons:
                affected.append({"profile": profile, "reasons": reasons,
                    "before": {"result": evaluate(profile, before)}, "after": {"result": evaluate(profile, after)}})
        return {"changes": changes, "affected": affected, "profiles_evaluated": len(affected),
                "before_manifest": before_manifest, "after_manifest": after_manifest}

    def demo(self):
        with self.lock:
            existing = self.store.get("demos", "policy-demo-v1")
            if existing:
                return existing
            jobs = []
            for id in ("vellore-70", "chennai-70", "trichy-missing"):
                f = fixture(id)
                version = self.store.source_state().get(f["source"], {}).get("version", 0)
                jobs.append(self.ingest_fixture(id, version)["job"])
            for p in PROFILES[:3]:
                self.register_profile(p)
            initial = self.evaluate_profiles(PROFILES[:3])
            events = []
            for id in ("vellore-75", "trichy-documents", "second-70"):
                f = fixture(id)
                version = self.store.source_state().get(f["source"], {}).get("version", 0)
                result = self.ingest_fixture(id, version)
                jobs.append(result["job"])
                events.append(result["impact"])
            # Failure demonstration has its own source and leaves all current
            # published policies queryable. It is not a partial publication.
            try:
                self.ingest_fixture("failure", 0)
            except IngestionFailure as exc:
                jobs.append(exc.job)
            result = {"id": "policy-demo-v1", "initial_decisions": initial, "events": events,
                      "jobs": jobs, "manifest": self.current_manifest()}
            return self.store.put("demos", "policy-demo-v1", result, immutable=True)
