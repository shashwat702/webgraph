"""Deterministic execution and separate semantic binding checks."""
from dataclasses import dataclass

from .dom import Document
from .schema import CURRENCY, FIELDS, Rule, label, money


@dataclass
class Extraction:
    claims: list[dict]
    records: list[dict]
    issues: list[str]


def key(claim):
    return claim["scope"], claim["entity"], claim["predicate"]


def facts(claims):
    return {key(c): (c["value"]["unit"], c["value"]["minor"]) for c in claims}


def rule_for(domain, predicate, shape, *, slot=None):
    layout, boundary, record, identity = shape
    return Rule(domain=domain, predicate=predicate, layout=layout, boundary=boundary, record=record,
                identity=identity, labels=FIELDS[domain][predicate],
                locator="associated" if slot is None else "position",
                slot=slot, unit=CURRENCY[domain])


def execute(doc: Document, rule: Rule, *, structural=False, semantic=False):
    result = Extraction([], [], [])
    try:
        rows = doc.rows(rule)
    except ValueError as exc:
        result.issues.append(str(exc))
        return result
    aliases = {label(x) for x in FIELDS[rule.domain][rule.predicate]}
    declared = {label(x) for x in rule.labels}
    for row in rows:
        entity = doc.text(row.identity)
        scope = doc.text(row.scope) if row.scope is not None else ""
        result.records.append({"scope": scope, "entity": entity, "predicate": rule.predicate,
                               "path": doc.paths[id(row.record)]})
        prefix = f"{entity}: "
        if not scope:
            result.issues.append(prefix + "missing disambiguating section heading (h2)")
            continue
        associated = [(h, v) for h, v in row.pairs if label(doc.text(h)) in aliases]
        if (structural or rule.locator == "associated") and (
                len(associated) != 1 or label(doc.text(associated[0][0])) not in declared):
            result.issues.append(prefix + "expected exactly one matching field label")
            continue
        if rule.locator == "position":
            if rule.slot >= len(row.pairs):
                result.issues.append(prefix + "fee or price slot is absent")
                continue
            heading, value = row.pairs[rule.slot]
        else:
            heading, value = associated[0]
        raw = doc.text(value)
        try:
            normalized = money(raw, rule.unit)
        except ValueError as exc:
            result.issues.append(prefix + str(exc))
            continue
        evidence = {"record": doc.ref(row.record), "entity": doc.ref(row.identity), "heading": doc.ref(row.scope),
                    "field": doc.ref(heading), "value": doc.ref(value)}
        if row.caption is not None:
            evidence["caption"] = doc.ref(row.caption)
        if structural and not all(doc.resolves(ref) for ref in evidence.values()):
            result.issues.append(prefix + "evidence did not resolve in the source")
            continue
        if semantic and (len(associated) != 1 or heading is not associated[0][0] or value is not associated[0][1]):
            result.issues.append(prefix + f'"{doc.text(heading)}" does not support {rule.predicate}')
            continue
        result.claims.append({"scope": scope, "entity": entity, "predicate": rule.predicate,
                              "value": normalized, "raw": raw, "evidence": evidence, "rule_version": rule.version})
    return result


class FixtureProvider:
    calls = 0
    name = "deterministic rules"

    def propose(self, doc, domain, predicate, examples):
        # Enumeration uses structural observations only. No fixture IDs or labels.
        return [rule_for(domain, predicate, shape) for shape in doc.layouts()]
