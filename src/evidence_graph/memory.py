"""Atomic in-process reference backend for tests/benchmarks, never implied durable."""
from copy import deepcopy
from threading import RLock
from .engine import RevisionCollision, StaleRevision, project_claims


class MemoryStore:
    def __init__(self):
        self.lock = RLock()
        self.sources, self.revisions, self.cache = {}, {}, {}

    def version(self, source):
        with self.lock:
            return self.sources.get(source, {}).get("version", 0)

    def cached(self, key):
        with self.lock:
            return deepcopy(self.cache.get(key))

    def revision(self, source, revision):
        with self.lock:
            return deepcopy(self.revisions.get((source, revision)))

    def publish(self, payload, expected_version, cache):
        with self.lock:
            key = payload["source"], payload["revision"]
            prior = self.revisions.get(key)
            if prior:
                if prior["content_hash"] != payload["content_hash"]:
                    raise RevisionCollision("Revision collision")
                return "idempotent"
            if self.version(payload["source"]) != expected_version:
                raise StaleRevision("Concurrent revision rejected")
            self.revisions[key] = deepcopy(payload)
            self.cache.update(deepcopy(cache))
            self.sources[payload["source"]] = {"source": payload["source"],
                "revision": payload["revision"], "version": expected_version + 1}
            return "published"

    def snapshot(self):
        with self.lock:
            occurrences = [o for source, state in self.sources.items()
                           for o in self.revisions[source, state["revision"]]["occurrences"]]
            return {"backend": "memory (ephemeral)", "sources": deepcopy(list(self.sources.values())),
                    "claims": project_claims(deepcopy(occurrences))}

    def history(self, source):
        with self.lock:
            return [{"revision": rev, "content_hash": p["content_hash"], "stats": p["stats"]}
                    for (s, rev), p in self.revisions.items() if s == source]

    def close(self):
        pass
