"""Extract outside the transaction; validate again on reuse; publish with CAS."""
from copy import deepcopy
from time import perf_counter
from .models import canonical, digest, validate_candidate
from .parser import parse_html


class StaleRevision(Exception):
    pass


class RevisionCollision(Exception):
    pass


class UpdateEngine:
    def __init__(self, store, extractor, mode="context"):
        if mode not in {"full", "text", "context"}:
            raise ValueError("Unknown cache mode")
        self.store, self.extractor, self.mode = store, extractor, mode

    def ingest(self, source: str, revision: str, html: str, expected_version: int) -> dict:
        started = perf_counter()
        config = self.extractor.config
        content_hash = digest({"html": html, "contract": config.model_dump()})
        prior = self.store.revision(source, revision)
        if prior:
            if prior["content_hash"] != content_hash:
                raise RevisionCollision("Revision label already used for different content or contract")
            return {"status": "idempotent", "revision": revision, "extractor_calls": 0,
                    "elapsed_ms": (perf_counter() - started) * 1000,
                    "current_version": self.store.version(source)}
        # Early check is an optimization; the authoritative check is INSIDE publish.
        if self.store.version(source) != expected_version:
            raise StaleRevision("Source version changed; refresh before publishing")
        blocks = parse_html(html)
        occurrences, unsupported, cache = [], [], {}
        occurrence_ids = set()
        calls, hits = 0, 0
        for block in blocks:
            if block.issue:
                unsupported.append({"location": block.location, "reason": block.issue})
                continue
            key = config.cache_key(block, self.mode)
            raw = None if self.mode == "full" else cache.get(key)
            if raw is None and self.mode != "full":
                raw = self.store.cached(key)
            if raw is None:
                raw = self.extractor.extract(block.extraction_input())
                calls += 1
                if not isinstance(raw, list):
                    raise ValueError("Extractor must return a list; revision was not published")
                cache[key] = deepcopy(raw)
                reused = False
            else:
                hits += 1
                reused = True
            for item in raw:
                try:
                    candidate = validate_candidate(item, block)
                except (ValueError, TypeError) as exc:
                    unsupported.append({"location": block.location, "reason": str(exc), "raw": item})
                    continue
                claim = candidate.claim()
                occurrence_id = digest([source, revision, block.location, claim["id"]])
                if occurrence_id in occurrence_ids:
                    continue
                occurrence_ids.add(occurrence_id)
                occurrences.append({"id": occurrence_id,
                    "source": source, "revision": revision, "location": block.location,
                    "claim": claim, "block": block.model_dump(mode="json"),
                    "evidence": {k: v.model_dump() for k, v in candidate.evidence.items()},
                    "cache_key": key, "reused": reused})
        payload = {"source": source, "revision": revision, "content_hash": content_hash,
            "html": html, "blocks": [b.model_dump(mode="json") for b in blocks],
            "contract": config.model_dump(), "occurrences": occurrences, "unsupported": unsupported,
            "stats": {"extractor_calls": calls, "cache_hits": hits, "blocks": len(blocks),
                      "elapsed_ms": (perf_counter() - started) * 1000}}
        # Cache and all evidence become durable only with a successful publication.
        status = self.store.publish(payload, expected_version, cache)
        return {"status": status, "revision": revision, **payload["stats"],
                "unsupported": unsupported, "current_version": self.store.version(source)}


def project_claims(occurrences: list[dict]) -> list[dict]:
    groups = {}
    for occurrence in sorted(occurrences, key=lambda o: (o["source"], o["revision"], o["location"], o["id"])):
        claim = occurrence["claim"]
        group = groups.setdefault(claim["key"], {k: claim[k] for k in ("key", "kind", "campus", "subject", "cycle")})
        group.setdefault("dates", {}).setdefault(claim["deadline"], []).append(occurrence)
    return [{**g, "conflict": len(g["dates"]) > 1} for _, g in sorted(groups.items())]


def compare(before: list[dict], after: list[dict]) -> dict:
    def index(groups):
        return {g["key"]: g for g in groups}
    old, new = index(before), index(after)
    return {"added": [new[k] for k in sorted(new.keys() - old.keys())],
            "retired": [old[k] for k in sorted(old.keys() - new.keys())],
            "changed": [{"before": old[k], "after": new[k]} for k in sorted(old.keys() & new.keys())
                        if canonical(old[k]) != canonical(new[k])]}
