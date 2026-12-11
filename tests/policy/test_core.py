from copy import deepcopy
from itertools import product
import pytest
from evidence_graph.models import Block, digest
from policy_graph.checker import check_proof, reference_outcome
from policy_graph.contract import CONFIG, KINDS, VERSION, normalize_value, potential_keys
from policy_graph.corpus import BASE_RULES, BASE_SCOPE, FIXTURES, PROFILES, SCENARIOS, fixture, headings, html, profile
from policy_graph.decisions import evaluate
from policy_graph.extractor import PolicyFixtureExtractor
from policy_graph.projection import build_projection, observation_units, resolve_unit
from policy_graph.service import IngestionFailure, PolicyService
from policy_graph.store import MemoryPolicyStore


def make_service():
    return PolicyService(MemoryPolicyStore())


def publish(service, id):
    f = fixture(id)
    version = service.store.source_state().get(f["source"], {}).get("version", 0)
    return service.ingest_fixture(id, version)


def test_all_hand_labeled_extractions_and_normalizations():
    service = make_service()
    for f in FIXTURES:
        if f["id"] in {"failure", "vellore-retry"}:
            continue
        obs = service.observe_fixture(f["id"])
        units = observation_units([obs])
        actual = []
        for unit in units.values():
            unit.update(raw=service.extractor.extract(unit["input"]), status="verified")
            occurrences, _ = resolve_unit(unit, {obs["id"]: obs})
            actual += [{k: o["claim"][k] for k in ("kind", "scope", "value")} for o in occurrences]
        assert sorted(actual, key=str) == sorted(f["expected"], key=str), f["id"]
    assert normalize_value("APPLICATION_FEE", "USD 1,000.5") == {"currency": "USD", "amount": "1000.50"}
    for kind, value in (("MINIMUM_SCORE", "101%"), ("APPLICATION_FEE", "$10"), ("APPLICATION_DEADLINE", "2027-02-30")):
        with pytest.raises(ValueError): normalize_value(kind, value)


def test_demo_dependency_impact_missing_watches_and_conflict():
    service = make_service()
    demo = service.demo()
    cutoff, missing, conflict = demo["events"]
    assert cutoff["profiles_evaluated"] == 1
    assert cutoff["affected"][0]["profile"]["id"] == "vellore-72"
    assert cutoff["affected"][0]["before"]["result"]["decision"] == "eligible"
    assert cutoff["affected"][0]["after"]["result"]["decision"] == "ineligible"
    assert missing["profiles_evaluated"] == 1
    assert missing["affected"][0]["before"]["result"]["decision"] == "needs_review"
    assert missing["affected"][0]["after"]["result"]["decision"] == "eligible"
    assert any(r["status"] == "missing_evidence" for r in missing["affected"][0]["reasons"])
    assert conflict["affected"][0]["after"]["result"]["decision"] == "needs_review"
    assert demo["jobs"][-1]["status"] == "failed"
    assert service.demo() == demo


def test_history_support_removal_retries_and_failed_publication():
    service = make_service()
    first = publish(service, "vellore-70")
    publish(service, "second-70")
    publish(service, "vellore-no-score")
    assert service.query(BASE_SCOPE, "MINIMUM_SCORE")["status"] == "supported"
    publish(service, "support-removed")
    assert service.query(BASE_SCOPE, "MINIMUM_SCORE")["status"] == "missing_evidence"
    assert service.query(BASE_SCOPE, "MINIMUM_SCORE", manifest=first["revision"]["after_manifest"])["values"] == [{"percent": 70.0}]
    before = service.current_manifest()
    with pytest.raises(IngestionFailure): publish(service, "vellore-retry")
    assert service.current_manifest() == before
    successful = publish(service, "vellore-retry")
    count = service.extractor.calls
    assert publish(service, "vellore-retry")["job"]["status"] == "idempotent"
    assert service.extractor.calls == count
    assert successful["job"]["unsupported_units"] == 0


def test_budget_zero_shared_reuse_short_circuit_and_retry_accounting():
    service = make_service()
    zero = service.create_scenario_run("cutoff-flip", 0)
    assert zero["spent"] == 0 and zero["pending"] == 1 and zero["settled"] == 1
    shared = service.create_scenario_run("shared-impact", 1)
    assert shared["ranking"][0]["one_unit_away"] == 20
    result = service.planner.run(shared["id"])
    assert result["spent"] == 1 and result["settled"] == 20 and result["pending"] == 100
    assert len(result["events"][0]["impacted_profiles"]) == 20
    again = service.planner.step(result["id"], next(iter(result["requests"])))
    assert again["spent"] == 1 and len(again["events"]) == 1
    short = service.create_scenario_run("deadline-short-circuit", 0)
    assert short["cases"][0]["decision"] == "ineligible"
    assert short["cases"][0]["decisive"] == ["deadline"]
    assert "score" in short["cases"][0]["skipped"]
    assert check_proof(service.store, service.store.get("proofs", short["cases"][0]["proof_id"]))["valid"]
    failed = service.create_scenario_run("failed-extraction", 2)
    failed = service.planner.run(failed["id"])
    assert failed["spent"] == 2 and failed["pending"] == 1 and len(failed["events"]) == 2
    assert all(e["status"] == "failed" for e in failed["events"])


def test_scope_ambiguity_conflict_waiver_and_missing_to_present():
    service = make_service()
    ambiguous = service.planner.run(service.create_scenario_run("scope-ambiguity", 4)["id"])
    assert ambiguous["pending"] == 2 and ambiguous["settled"] == 0
    conflict = service.planner.run(service.create_scenario_run("conflict", 3)["id"])
    assert conflict["cases"][0]["rules"]["score"]["reason"] == "conflict"
    assert conflict["cases"][0]["decision"] == "needs_review"
    waiver = service.create_scenario_run("waiver-or", 0)
    assert waiver["cases"][0]["decision"] == "eligible"
    assert any(b["reason"] == "verified_waiver" for b in waiver["cases"][0]["rules"]["documents"]["branches"])
    missing = service.planner.run(service.create_scenario_run("missing-appears", 1)["id"])
    assert missing["previous"]["trichy-waiting-documents"]["decision"] == "needs_review"
    assert missing["cases"][0]["decision"] == "eligible"


def test_proof_checker_rejects_tampering_and_incomplete_coverage():
    service = make_service()
    run = service.planner.run(service.create_scenario_run("cutoff-flip", 1)["id"])
    case = next(c for c in run["cases"] if c["profile_id"] == "vellore-72")
    proof = service.store.get("proofs", case["proof_id"])
    assert check_proof(service.store, proof)["valid"]
    for field, value in (("decision", "eligible"), ("coverage", []), ("manifest", {}), ("policy_version", "altered")):
        altered = {**proof, field: value}
        altered["id"] = digest({k: v for k, v in altered.items() if k not in {"id", "_version"}})
        assert not check_proof(service.store, altered)["valid"], field
    changed = deepcopy(proof)
    changed["profile"]["score"] = 100
    changed["id"] = digest({k: v for k, v in changed.items() if k not in {"id", "_version"}})
    assert not check_proof(service.store, changed)["valid"]
    # Simulate storage tampering outside its immutable API; replay must detect it.
    key = ("checkpoints", proof["checkpoint"])
    original = deepcopy(service.store.records[key])
    service.store.records[key]["units"].pop(next(iter(service.store.records[key]["units"])))
    assert not check_proof(service.store, proof)["valid"]
    service.store.records[key] = original
    oid = next(iter(proof["manifest"].values()))
    service.store.records["observations", oid]["html"] += "<p>altered</p>"
    assert not check_proof(service.store, proof)["valid"]


def test_cutoff_and_date_boundaries_and_effective_time():
    service = make_service()
    publish(service, "vellore-70")
    for score, day, expected in ((70, "2027-06-30", "eligible"), (69.99, "2027-06-30", "ineligible"), (70, "2027-07-01", "ineligible")):
        result = service.evaluate_profiles([profile(f"boundary-{score}-{day}", score=score, application_date=day)])[0]
        assert result["result"]["decision"] == expected
    assert service.query(BASE_SCOPE, "MINIMUM_SCORE", "2026-12-31")["status"] == "missing_evidence"


def test_exhaustive_completions_of_small_pinned_pending_fixture():
    service = make_service()
    initial = service.create_scenario_run("deadline-short-circuit", 0)
    case = initial["cases"][0]
    proof = service.store.get("proofs", case["proof_id"])
    assert check_proof(service.store, proof)["valid"]
    # Enumerate every modeled completion of the one pending score input. The
    # deadline is independently verified false, so no completion may flip it.
    pending = [k for k, u in initial["units"].items() if u["status"] == "pending"]
    assert len(pending) == 1
    observations = service.planner.observations(proof["manifest"])
    for score_ok, conflict, missing in product((False, True), repeat=3):
        units = deepcopy(initial["units"])
        unit = units[pending[0]]
        unit.update(status="verified", raw=service.extractor.extract(unit["input"]))
        projection = build_projection(observations, units, [BASE_SCOPE])
        score_occurrences = [o for o in projection["occurrences"] if o["claim"]["kind"] == "MINIMUM_SCORE"]
        if score_occurrences:
            score_occurrences[0]["claim"]["value"] = {"percent": 0 if score_ok else 100}
        if missing:
            projection["occurrences"] = [o for o in projection["occurrences"] if o["claim"]["kind"] != "MINIMUM_SCORE"]
        if conflict and score_occurrences and not missing:
            other = deepcopy(score_occurrences[0]); other["claim"]["value"] = {"percent": 50}
            projection["occurrences"].append(other)
        assert reference_outcome(profile("expired-72"), projection)["decision"] == "ineligible"


def test_all_27_partial_truth_assignments_and_their_boolean_completions():
    service = make_service()
    accepted = 0
    # The finite model has three mandatory atoms. Documents is itself an OR
    # with an explicitly verified empty waiver list. U denotes a pending unit.
    for partial in product((True, False, None), repeat=3):
        rules = [("Minimum score", "75%" if partial[0] is False else "70%"),
            ("Application deadline", "2027-05-31" if partial[1] is False else "2027-06-30"),
            ("Required documents", "Portfolio" if partial[2] is False else "Transcript"), *BASE_RULES[3:]]
        text = headings(BASE_SCOPE) + "".join(f"<p>{a}: {b}.</p>" for a, b in rules)
        obs = service.observe("finite-" + str(partial), "r1", text)
        units, cache = observation_units([obs]), {}
        for i, (key, unit) in enumerate(units.items()):
            if i >= 3 or partial[i] is not None:
                cache[key] = service.extractor.extract(unit["input"])
        run = service.planner.create({obs["source"]: obs["id"]}, [profile("finite")], 0, cache)
        case = run["cases"][0]
        if case["decision"] == "needs_review": continue
        accepted += 1
        assert check_proof(service.store, service.store.get("proofs", case["proof_id"]))["valid"]
        unknown = [i for i, truth in enumerate(partial) if truth is None]
        for completion in product((False, True), repeat=len(unknown)):
            full = list(partial)
            for index, truth in zip(unknown, completion): full[index] = truth
            assert ("eligible" if all(full) else "ineligible") == case["decision"]
    assert accepted == 20
    # A true provided-document branch settles its OR even if waiver extraction
    # remains pending. Both modeled waiver completions leave the OR true.
    obs = service.observe_fixture("waiver")
    units, cache = observation_units([obs]), {}
    for key, unit in units.items():
        if not unit["input"]["text"].startswith("Waiver alternatives:"):
            cache[key] = service.extractor.extract(unit["input"])
    run = service.planner.create({obs["source"]: obs["id"]}, [profile("provided-english", documents=("Transcript", "English test"))], 0, cache)
    assert run["cases"][0]["decision"] == "eligible"
    assert check_proof(service.store, service.store.get("proofs", run["cases"][0]["proof_id"]))["valid"]


def test_moved_revision_refreshes_decision_provenance_without_value_change():
    service = make_service()
    publish(service, "vellore-70")
    service.register_profile(PROFILES[0])
    service.evaluate_profiles([PROFILES[0]])
    event = publish(service, "vellore-move")["impact"]
    assert event["profiles_evaluated"] == 1
    changed = event["affected"][0]
    assert changed["before"]["result"]["decision"] == changed["after"]["result"]["decision"] == "eligible"
    assert changed["after"]["result"]["rules"]["score"]["citations"][0]["revision"] == "r4"
