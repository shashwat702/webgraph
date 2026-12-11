"""Original-snapshot publication, historical reads and deterministic lookup."""
from datetime import datetime, timezone

from evidence_graph.engine import StaleRevision
from evidence_graph.models import digest

from .corpus import development
from .dom import Document
from .engine import audit
from .rules import FixtureProvider, key
from .schema import FIELDS, Rule
from .store import check_retry


def summary(record):
    return {k: v for k, v in record.items() if k != "html"}


class DriftService:
    def __init__(self, store, provider=None, examples=None):
        self.store = store
        self.provider = provider or FixtureProvider()
        self.examples = development() if examples is None else examples

    def ingest(self, snapshot, expected):
        html = snapshot.html
        identifier = digest([snapshot.source, snapshot.revision])
        publication = {"id": identifier, "source": snapshot.source, "revision": snapshot.revision,
                       "version": expected + 1, "family": snapshot.family, "domain": snapshot.domain,
                       "title": snapshot.title, "content_hash": digest(html), "html": html,
                       "created_at": datetime.now(timezone.utc).isoformat()}
        old = self.store.get(identifier)
        if old:
            return check_retry(old, publication)
        current = self.store.latest(snapshot.source)
        if (current["version"] if current else 0) != expected:
            raise StaleRevision("Reload the current source revision before auditing")
        if current and (snapshot.domain, snapshot.family) != (current["domain"], current["family"]):
            raise ValueError("Use a new source ID when the declared domain or template family changes")
        history = self.store.history(snapshot.source)
        prior = {}
        for r in [*history, *self.store.family(snapshot.family, snapshot.domain)]:
            for predicate, item in r["rules"].items():
                prior.setdefault(predicate, Rule.model_validate(item["rule"]))
        evaluated = audit(Document(html), snapshot.domain, snapshot.family, prior, self.examples, self.provider)
        latest = {key(edge): edge for edge in current["edges"]} if current else {}
        decisions = {}
        for report in evaluated.reports:
            predicate = report["predicate"]
            records = {key(item) for item in report["records"]}
            keys = {k for k in evaluated.verified.keys() | evaluated.baseline.keys() | latest.keys() | records if k[2] == predicate}
            for k in sorted(keys):
                scope, entity, _ = k
                good, baseline, previous = evaluated.verified.get(k), evaluated.baseline.get(k), latest.get(k)
                edge = {"scope": scope, "entity": entity, "predicate": predicate, "baseline": baseline, "claim": good}
                if good:
                    wrong = baseline and (baseline["value"] != good["value"] or baseline["evidence"]["value"] != good["evidence"]["value"])
                    change = "corrected" if wrong else "unchanged" if previous and previous["claim"] and previous["claim"]["value"] == good["value"] else "verified"
                    edge.update(status="verified", change=change)
                elif report["status"] != "review" and previous and k not in records:
                    edge.update(status="removed", change="removed", reason="Record no longer appears in the supported source structure")
                else:
                    edge.update(status="review", change="prevented" if baseline else "review",
                                reason=report["reasons"][0] if report["reasons"] else "No verified edge")
                decisions[k] = edge
        publication.update(
            rules={p: {"version": r.version, "rule": r.model_dump(mode="json")} for p, r in evaluated.accepted.items()},
            verified=list(evaluated.verified.values()), edges=list(decisions.values()), reports=evaluated.reports,
            provider=self.provider.name,
            predecessor=current["id"] if current else None,
        )
        return self.store.publish(publication, expected)

    def lookup(self, source, entity, predicate, *, scope=None, revision=None):
        record = self.store.get(digest([source, revision])) if revision else self.store.latest(source)
        if record is None:
            return {"status": "not_published", "reason": "Load and audit a source revision first"}
        if predicate not in FIELDS[record["domain"]]:
            raise ValueError("Unknown field for this source")
        candidates = [e for e in record["edges"] if e["entity"].casefold() == entity.casefold()
                      and e["predicate"] == predicate and (scope is None or e["scope"].casefold() == scope.casefold())]
        if scope is None:
            candidates = [e for e in candidates if e["status"] != "removed"] or candidates
        base = {"revision": record["revision"], "id": record["id"]}
        if len(candidates) > 1:
            return {**base, "status": "review", "reason": "Specify the section heading to disambiguate the entity"}
        if candidates:
            edge = candidates[0]
            if edge["status"] == "verified":
                claim = self.store.verified(record["id"], edge["scope"], edge["entity"], predicate)
                if claim is None or claim != edge["claim"]:
                    return {**base, "status": "review", "reason": "Verified graph edge is unavailable or inconsistent"}
                return {**base, **edge, "claim": claim}
            return {**base, **edge}
        report = next(r for r in record["reports"] if r["predicate"] == predicate)
        if report["status"] == "review":
            return {**base, "status": "review", "reason": report["reasons"][0]}
        return {**base, "status": "missing", "reason": "No matching entity in this revision"}
