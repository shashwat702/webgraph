"""Compare rules and withhold unsupported edges from the current snapshot."""
from dataclasses import dataclass
from itertools import islice

from .dom import Document
from .probes import run_probes
from .rules import FixtureProvider, execute, facts, key, rule_for
from .schema import FIELDS, Rule


@dataclass
class Audit:
    baseline: dict
    before: dict
    verified: dict
    accepted: dict
    reports: list


def positional(doc, domain, predicate):
    shape = next(doc.layouts(), None)
    return rule_for(domain, predicate, shape, slot=list(FIELDS[domain]).index(predicate)) if shape else None


def assess(doc, rule, *, semantic, gold=None):
    output = execute(doc, rule, structural=True, semantic=semantic)
    failures = list(output.issues)
    expected = facts(output.claims) if gold is None else gold
    if len(output.claims) != len(output.records) or not output.claims:
        failures.append("Record coverage is incomplete")
    if semantic and output.records and doc.uncovered_surfaces(rule, [r["path"] for r in output.records]):
        failures.append("Other visible record structures are outside the candidate boundary")
    if gold is not None and facts(output.claims) != gold:
        failures.append("Graph edges disagree with independent development annotations")
    tests = [] if output.issues or failures else run_probes(doc, rule, expected, semantic=semantic)
    if any(not test["passed"] for test in tests):
        failures.append("One or more graph transformation checks failed")
    return output, tests, list(dict.fromkeys(failures))


def audit(doc, domain, family, prior_rules, examples, provider=None, baseline_rules=None):
    provider = provider or FixtureProvider()
    reports, baseline, before, verified, accepted = [], {}, {}, {}, {}
    for predicate in FIELDS[domain]:
        seed = positional(doc, domain, predicate) if baseline_rules is None else baseline_rules.get(predicate)
        seed_out, seed_tests = None, []
        if seed:
            seed_out = execute(doc, seed)
            baseline.update((key(c), c) for c in seed_out.claims)
            _, seed_tests, _ = assess(doc, seed, semantic=False)
        installed = prior_rules.get(predicate) or seed
        report = {"predicate": predicate, "installed_rule": installed.model_dump(mode="json") if installed else None,
                  "baseline_tests": seed_tests, "installed_tests": [], "candidates": [],
                  "status": "review", "reasons": [], "records": [], "rule_version": None}
        reports.append(report)
        output = None
        if installed:
            output, tests, issues = assess(doc, installed, semantic=True)
            report.update(installed_tests=tests, reasons=issues, records=output.records)
            if not issues:
                before.update((key(c), c) for c in output.claims)
                accepted[predicate] = installed
                report.update(status="reused" if predicate in prior_rules else "accepted",
                              rule_version=installed.version)
                verified.update((key(c), c) for c in output.claims)
                continue
        else:
            report["reasons"] = ["No supported record boundary found"]
        # The provider sees example HTML and the field schema. It never receives gold.
        relevant = [e for e in examples if e.snapshot.domain == domain and e.snapshot.family == family]
        try:
            proposed = list(islice(provider.propose(doc, domain, predicate, tuple(e.snapshot.html for e in relevant)), 24))
        except (RuntimeError, ValueError, TypeError) as exc:
            report["reasons"].append(f"Candidate provider failed ({type(exc).__name__})")
            continue
        passed = {}
        tried = set()
        for proposal in proposed:
            try:
                candidate = Rule.model_validate(proposal)
                if candidate.domain != domain or candidate.predicate != predicate:
                    raise ValueError("Proposal changed the requested field schema")
            except ValueError:
                report["candidates"].append({"passed": False, "reasons": ["Invalid declarative rule"], "tests": []})
                continue
            if candidate.version in tried:
                continue
            tried.add(candidate.version)
            result, tests, reasons = assess(doc, candidate, semantic=True)
            if len(result.records) > len(report["records"]):
                report["records"] = result.records
            dev_checks = []
            for example in relevant:
                annotated = {k: v for k, v in example.gold.items() if k[2] == predicate}
                _, checks, failures = assess(Document(example.snapshot.html), candidate, semantic=True, gold=annotated)
                dev_checks.append({"snapshot": example.snapshot.id, "passed": not failures,
                                   "reasons": failures, "tests": checks})
            if any(not item["passed"] for item in dev_checks):
                reasons = [*reasons, "A labeled development example failed"]
            report["candidates"].append({"passed": not reasons, "rule": candidate.model_dump(mode="json"),
                                         "version": candidate.version, "reasons": reasons,
                                         "tests": tests, "development": dev_checks})
            if not reasons:
                # Identical outcomes must also identify identical evidence occurrences.
                variant = tuple(sorted((key(c), c["value"]["minor"],
                                        tuple(sorted((role, ref["path"]) for role, ref in c["evidence"].items())))
                                       for c in result.claims))
                passed.setdefault(variant, (candidate, result))
        if len(passed) > 1:
            report["reasons"].append("Multiple passing repairs produce incompatible edges or evidence")
        elif not passed:
            report["reasons"].append("No repair passed the observed snapshot and available development checks")
        else:
            selected, result = next(iter(passed.values()))
            accepted[predicate] = selected
            verified.update((key(c), c) for c in result.claims)
            report.update(status="repaired", rule_version=selected.version, records=result.records)
    return Audit(baseline, before, verified, accepted, reports)
