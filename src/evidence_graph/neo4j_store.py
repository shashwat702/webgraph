"""Evidence-specific storage using the repository's existing official Neo4j driver.

All labels are namespaced. Active support is derived from current revision pointers,
so removing one source can never retire another source's support.
"""
import json
import os
from neo4j import GraphDatabase
from .engine import RevisionCollision, StaleRevision, project_claims
from .models import canonical, digest


class Neo4jStore:
    def __init__(self, driver=None, database=None):
        self.driver = driver or GraphDatabase.driver(os.getenv("NEO4J_URI", "bolt://localhost:7687"),
            auth=(os.getenv("NEO4J_USERNAME", "neo4j"), os.environ["NEO4J_PASSWORD"]))
        self.database = database or os.getenv("NEO4J_DATABASE", "neo4j")
        self.driver.verify_connectivity()
        with self.driver.session(database=self.database) as session:
            for label in ("EGSource", "EGRevision", "EGOccurrence", "EGClaim", "EGCache"):
                # Labels are hardcoded, never provided by a request or an LLM.
                session.run(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS "
                            f"FOR (n:{label}) REQUIRE n.id IS UNIQUE").consume()

    def _read(self, query, **params):
        with self.driver.session(database=self.database) as session:
            return session.execute_read(lambda tx: [r.data() for r in tx.run(query, **params)])

    def version(self, source):
        rows = self._read("MATCH (s:EGSource {id:$id}) RETURN s.version AS version", id=source)
        return rows[0]["version"] if rows else 0

    def cached(self, key):
        rows = self._read("MATCH (c:EGCache {id:$id}) RETURN c.payload AS payload", id=key)
        return json.loads(rows[0]["payload"]) if rows else None

    def revision(self, source, revision):
        rows = self._read("MATCH (r:EGRevision {id:$id}) RETURN r.payload AS payload",
                          id=digest([source, revision]))
        return json.loads(rows[0]["payload"]) if rows else None

    def publish(self, payload, expected_version, cache):
        def write(tx):
            # Direct property dependency forces the write lock BEFORE the CAS read.
            # Lock is held through the entire transaction; no APOC required.
            state = tx.run("MERGE (s:EGSource {id:$source}) "
                "ON CREATE SET s.version=0 "
                "SET s.lock=coalesce(s.lock,0)+1 RETURN s.version AS version",
                source=payload["source"]).single()
            rid = digest([payload["source"], payload["revision"]])
            prior = tx.run("MATCH (r:EGRevision {id:$rid}) RETURN r.content_hash AS hash", rid=rid).single()
            if prior:
                if prior["hash"] != payload["content_hash"]:
                    raise RevisionCollision("Revision collision")
                return "idempotent"
            if state["version"] != expected_version:
                raise StaleRevision("Concurrent revision rejected; transaction rolled back")
            tx.run("MATCH (s:EGSource {id:$source}) "
                   "CREATE (r:EGRevision {id:$rid, revision:$revision, content_hash:$hash, "
                   "payload:$payload, version:$version}) "
                   "CREATE (s)-[:EG_HAS_REVISION]->(r)", source=payload["source"], rid=rid,
                   revision=payload["revision"], hash=payload["content_hash"],
                   payload=canonical(payload), version=expected_version + 1).consume()
            rows = [{"id": o["id"], "payload": canonical(o), "claim": o["claim"]}
                    for o in payload["occurrences"]]
            tx.run("MATCH (r:EGRevision {id:$rid}) UNWIND $rows AS row "
                   "MERGE (c:EGClaim {id:row.claim.id}) SET c += row.claim "
                   "CREATE (o:EGOccurrence {id:row.id, payload:row.payload}) "
                   "CREATE (r)-[:EG_HAS_EVIDENCE]->(o) CREATE (o)-[:EG_SUPPORTS]->(c)",
                   rid=rid, rows=rows).consume()
            tx.run("UNWIND $rows AS row MERGE (c:EGCache {id:row.id}) "
                   "ON CREATE SET c.payload=row.payload",
                   rows=[{"id": k, "payload": canonical(v)} for k, v in cache.items()]).consume()
            # Single pointer switch retires this source's old support, preserving history.
            tx.run("MATCH (s:EGSource {id:$source}) SET s.current=$rid, "
                   "s.revision=$revision, s.version=$version", source=payload["source"],
                   rid=rid, revision=payload["revision"], version=expected_version + 1).consume()
            return "published"
        with self.driver.session(database=self.database) as session:
            return session.execute_write(write)

    def snapshot(self):
        rows = self._read("MATCH (s:EGSource) "
            "OPTIONAL MATCH (s)-[:EG_HAS_REVISION]->(r:EGRevision) WHERE r.id=s.current "
            "OPTIONAL MATCH (r)-[:EG_HAS_EVIDENCE]->(o:EGOccurrence)-[:EG_SUPPORTS]->(:EGClaim) "
            "RETURN s.id AS source, s.revision AS revision, s.version AS version, collect(o.payload) AS evidence ORDER BY source")
        return {"backend": "neo4j", "sources": [{k: r[k] for k in ("source", "revision", "version")} for r in rows],
                "claims": project_claims([json.loads(o) for r in rows for o in r["evidence"]])}

    def history(self, source):
        rows = self._read("MATCH (:EGSource {id:$source})-[:EG_HAS_REVISION]->(r:EGRevision) "
                          "RETURN r.payload AS payload ORDER BY r.version", source=source)
        return [{k: p[k] for k in ("revision", "content_hash", "stats")}
                for p in (json.loads(r["payload"]) for r in rows)]

    def close(self):
        self.driver.close()
