"""Memory reference and persistent Neo4j repositories with identical CAS contracts."""
from copy import deepcopy
import json
import os
from threading import RLock
from evidence_graph.engine import RevisionCollision, StaleRevision
from evidence_graph.models import canonical, digest


class MemoryPolicyStore:
    backend = "memory (ephemeral)"

    def __init__(self):
        self.lock, self.records, self.sources, self.revisions, self.cache = RLock(), {}, {}, {}, {}

    def get(self, collection, key):
        with self.lock:
            return deepcopy(self.records.get((collection, key)))

    def list(self, collection):
        with self.lock:
            return [deepcopy(v) for (c, _), v in sorted(self.records.items()) if c == collection]

    def put(self, collection, key, value, expected=None, immutable=False):
        with self.lock:
            old = self.get(collection, key)
            body = {k: deepcopy(v) for k, v in value.items() if k != "_version"}
            if immutable and old:
                if {k: v for k, v in old.items() if k != "_version"} != body:
                    raise RevisionCollision("Immutable record changed")
                return old
            version = old["_version"] if old else 0
            if expected is not None and expected != version:
                raise StaleRevision("Record version changed")
            result = {**body, "_version": version + 1}
            self.records[collection, key] = result
            return deepcopy(result)

    def source_state(self):
        with self.lock:
            return deepcopy(self.sources)

    def published(self, revision_id):
        with self.lock:
            return deepcopy(self.revisions.get(revision_id))

    def cached(self, key):
        with self.lock:
            return deepcopy(self.cache.get(key))

    def publish(self, revision, expected, cache):
        with self.lock:
            prior = self.revisions.get(revision["id"])
            if prior:
                if prior["content_hash"] != revision["content_hash"]:
                    raise RevisionCollision("Published revision changed")
                return "idempotent"
            old = self.sources.get(revision["source"], {"version": 0})
            if old["version"] != expected:
                raise StaleRevision("Stale policy publication")
            self.revisions[revision["id"]] = deepcopy(revision)
            self.cache.update(deepcopy(cache))
            self.sources[revision["source"]] = {"source": revision["source"], "version": expected + 1,
                "revision": revision["revision"], "observation": revision["observation"], "publication": revision["id"]}
            return "published"

    def history(self, source):
        with self.lock:
            return [deepcopy(r) for r in self.revisions.values() if r["source"] == source]

    def close(self):
        pass


class Neo4jPolicyStore:
    backend = "neo4j"

    def __init__(self):
        from neo4j import GraphDatabase
        self.driver = GraphDatabase.driver(os.getenv("NEO4J_URI", "bolt://localhost:17687"),
            auth=(os.getenv("NEO4J_USERNAME", "neo4j"), os.environ["NEO4J_PASSWORD"]))
        self.database = os.getenv("NEO4J_DATABASE", "neo4j")
        self.driver.verify_connectivity()
        with self.driver.session(database=self.database) as session:
            for label in ("PIRecord", "PISource", "PIRevision", "PIClaim", "PIEvidence", "PIScope", "PICache"):
                session.run(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS "
                    f"FOR (n:{label}) REQUIRE n.id IS UNIQUE").consume()

    def read(self, query, **params):
        with self.driver.session(database=self.database) as session:
            return session.execute_read(lambda tx: [r.data() for r in tx.run(query, **params)])

    def get(self, collection, key):
        rows = self.read("MATCH (n:PIRecord {id:$id}) RETURN n.payload AS payload, n.version AS version",
                         id=digest([collection, key]))
        return {**json.loads(rows[0]["payload"]), "_version": rows[0]["version"]} if rows else None

    def list(self, collection):
        rows = self.read("MATCH (n:PIRecord {collection:$collection}) "
                         "RETURN n.payload AS payload, n.version AS version ORDER BY n.id", collection=collection)
        return [{**json.loads(r["payload"]), "_version": r["version"]} for r in rows]

    def put(self, collection, key, value, expected=None, immutable=False):
        body = {k: v for k, v in value.items() if k != "_version"}
        def write(tx):
            row = tx.run("MERGE (n:PIRecord {id:$id}) ON CREATE SET n.version=0, n.collection=$collection "
                "SET n.lock=coalesce(n.lock,0)+1 RETURN n.payload AS payload, n.version AS version",
                id=digest([collection, key]), collection=collection).single()
            if immutable and row["payload"] is not None:
                if json.loads(row["payload"]) != body:
                    raise RevisionCollision("Immutable record changed")
                return {**body, "_version": row["version"]}
            if expected is not None and row["version"] != expected:
                raise StaleRevision("Record version changed")
            version = row["version"] + 1
            tx.run("MATCH (n:PIRecord {id:$id}) SET n.payload=$payload, n.version=$version",
                id=digest([collection, key]), payload=canonical(body), version=version).consume()
            return {**body, "_version": version}
        with self.driver.session(database=self.database) as session:
            return session.execute_write(write)

    def source_state(self):
        rows = self.read("MATCH (s:PISource) RETURN s.id AS source, s.version AS version, "
            "s.revision AS revision, s.observation AS observation, s.publication AS publication ORDER BY s.id")
        return {r["source"]: r for r in rows}

    def published(self, revision_id):
        rows = self.read("MATCH (r:PIRevision {id:$id}) RETURN r.payload AS payload", id=revision_id)
        return json.loads(rows[0]["payload"]) if rows else None

    def cached(self, key):
        rows = self.read("MATCH (c:PICache {id:$id}) RETURN c.payload AS payload", id=key)
        return json.loads(rows[0]["payload"]) if rows else None

    def publish(self, revision, expected, cache):
        def write(tx):
            row = tx.run("MERGE (s:PISource {id:$source}) ON CREATE SET s.version=0 "
                "SET s.lock=coalesce(s.lock,0)+1 RETURN s.version AS version", source=revision["source"]).single()
            prior = tx.run("MATCH (r:PIRevision {id:$id}) RETURN r.content_hash AS hash", id=revision["id"]).single()
            if prior:
                if prior["hash"] != revision["content_hash"]:
                    raise RevisionCollision("Published revision changed")
                return "idempotent"
            if row["version"] != expected:
                raise StaleRevision("Stale policy publication; no graph changes committed")
            tx.run("MATCH (s:PISource {id:$source}) CREATE (r:PIRevision {id:$id, payload:$payload, "
                "content_hash:$hash, version:$version}) CREATE (s)-[:PI_HAS_REVISION]->(r)",
                source=revision["source"], id=revision["id"], payload=canonical(revision),
                hash=revision["content_hash"], version=expected + 1).consume()
            occurrences = [o for unit in revision["units"].values() for o in unit.get("occurrences", [])]
            rows = [{"id": o["id"], "claim_id": o["claim"]["id"], "key": o["claim"]["key"],
                "kind": o["claim"]["kind"], "scope_id": digest(o["claim"]["scope"]),
                "scope": o["claim"]["scope"], "payload": canonical(o), "claim": canonical(o["claim"])} for o in occurrences]
            tx.run("MATCH (r:PIRevision {id:$id}) UNWIND $rows AS row "
                "MERGE (s:PIScope {id:row.scope_id}) SET s += row.scope "
                "MERGE (c:PIClaim {id:row.claim_id}) SET c.payload=row.claim, c.key=row.key, c.kind=row.kind "
                "MERGE (c)-[:PI_IN_SCOPE]->(s) CREATE (e:PIEvidence {id:row.id, payload:row.payload}) "
                "CREATE (r)-[:PI_HAS_EVIDENCE]->(e) CREATE (e)-[:PI_SUPPORTS]->(c)", id=revision["id"], rows=rows).consume()
            tx.run("UNWIND $rows AS row MERGE (c:PICache {id:row.id}) ON CREATE SET c.payload=row.payload",
                rows=[{"id": k, "payload": canonical(v)} for k, v in cache.items()]).consume()
            tx.run("MATCH (s:PISource {id:$source}) SET s.version=$version, s.publication=$id, "
                "s.observation=$observation, s.revision=$revision", source=revision["source"],
                id=revision["id"], observation=revision["observation"], revision=revision["revision"], version=expected + 1).consume()
            return "published"
        with self.driver.session(database=self.database) as session:
            return session.execute_write(write)

    def history(self, source):
        rows = self.read("MATCH (:PISource {id:$source})-[:PI_HAS_REVISION]->(r:PIRevision) "
            "RETURN r.payload AS payload ORDER BY r.version", source=source)
        return [json.loads(r["payload"]) for r in rows]

    def relationships(self, claim_id):
        return self.read("MATCH (s:PISource)-[:PI_HAS_REVISION]->(r:PIRevision)-[:PI_HAS_EVIDENCE]->"
            "(e:PIEvidence)-[:PI_SUPPORTS]->(c:PIClaim {id:$id})-[:PI_IN_SCOPE]->(scope:PIScope) "
            "RETURN s.id AS source, r.id AS revision, e.id AS evidence, c.id AS claim, scope.id AS scope, "
            "s.publication=r.id AS current", id=claim_id)

    def close(self):
        self.driver.close()
