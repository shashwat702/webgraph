"""Atomic source revision publication using the existing Neo4j driver conventions."""
from copy import deepcopy
import json
import os
from threading import RLock

from evidence_graph.engine import RevisionCollision, StaleRevision
from evidence_graph.models import canonical, digest


def check_retry(old, revision):
    if old["content_hash"] != revision["content_hash"] or (old["family"], old["domain"]) != (revision["family"], revision["domain"]):
        raise RevisionCollision("Source revision already identifies different content or schema")
    return old


class MemoryDriftStore:
    backend = "memory"

    def __init__(self):
        self.lock, self.current, self.revisions = RLock(), {}, {}

    def latest(self, source):
        with self.lock:
            return deepcopy(self.revisions.get(self.current.get(source)))

    def get(self, id):
        with self.lock:
            return deepcopy(self.revisions.get(id))

    def history(self, source):
        with self.lock:
            return deepcopy([x for x in reversed(list(self.revisions.values())) if x["source"] == source])

    def family(self, family, domain):
        with self.lock:
            return deepcopy([r for r in reversed(list(self.revisions.values()))
                             if (r["family"], r["domain"]) == (family, domain) and r["rules"]])

    def verified(self, revision_id, scope, entity, predicate):
        with self.lock:
            return deepcopy(next((edge for edge in self.revisions[revision_id]["verified"]
                                  if (edge["scope"], edge["entity"], edge["predicate"]) == (scope, entity, predicate)),
                                 None))

    def publish(self, revision, expected):
        with self.lock:
            old = self.get(revision["id"])
            if old:
                return check_retry(old, revision)
            current = self.latest(revision["source"])
            if (current["version"] if current else 0) != expected:
                raise StaleRevision("Source revision changed during the audit")
            self.revisions[revision["id"]] = deepcopy(revision)
            self.current[revision["source"]] = revision["id"]
            return deepcopy(revision)

    def close(self):
        pass


class Neo4jDriftStore:
    backend = "neo4j"

    def __init__(self):
        from neo4j import GraphDatabase

        self.driver = GraphDatabase.driver(os.getenv("NEO4J_URI", "bolt://127.0.0.1:17687"),
                                          auth=(os.getenv("NEO4J_USERNAME", "neo4j"), os.environ["NEO4J_PASSWORD"]))
        self.database = os.getenv("NEO4J_DATABASE", "neo4j")
        try:
            self.driver.verify_connectivity()
            with self.driver.session(database=self.database) as session:
                for label in ("SDSource", "SDRevision", "SDRule", "SDEdge", "SDEntity", "SDValue"):
                    session.run(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS "
                                f"FOR (n:{label}) REQUIRE n.id IS UNIQUE").consume()
        except Exception:
            self.driver.close()
            raise

    def _read(self, query, **params):
        with self.driver.session(database=self.database) as session:
            return session.execute_read(lambda tx: [json.loads(row["payload"]) for row in tx.run(query, **params)])

    def latest(self, source):
        rows = self._read("MATCH (s:SDSource {id:$source})-[:SD_LATEST]->(r:SDRevision) "
                          "RETURN r.payload AS payload", source=source)
        return rows[0] if rows else None

    def get(self, id):
        rows = self._read("MATCH (r:SDRevision {id:$id}) RETURN r.payload AS payload", id=id)
        return rows[0] if rows else None

    def history(self, source):
        return self._read("MATCH (:SDSource {id:$source})-[:SD_HAS_REVISION]->(r:SDRevision) "
                          "RETURN r.payload AS payload ORDER BY r.version DESC", source=source)

    def family(self, family, domain):
        return self._read("MATCH (r:SDRevision {family:$family, domain:$domain, has_rules:true}) "
                          "RETURN r.payload AS payload ORDER BY r.created_at DESC, r.id DESC",
                          family=family, domain=domain)

    def verified(self, revision_id, scope, entity, predicate):
        with self.driver.session(database=self.database) as session:
            row = session.execute_read(lambda tx: tx.run(
                "MATCH (:SDRevision {id:$revision_id})-[:SD_VERIFIES]->(edge:SDEdge)-[:SD_ENTITY]->"
                "(entity:SDEntity {name:$entity, scope:$scope}) "
                "MATCH (edge)-[:SD_VALUE]->(v:SDValue), (edge)-[:SD_BY_RULE]->(rule:SDRule) "
                "WHERE edge.predicate=$predicate "
                "RETURN v.unit AS unit, v.minor AS minor, edge.original_value AS raw, "
                "edge.evidence AS evidence, rule.id AS version",
                revision_id=revision_id, scope=scope, entity=entity, predicate=predicate).single(strict=False))
        if row is None:
            return None
        return {"scope": scope, "entity": entity, "predicate": predicate, "raw": row["raw"],
                "value": {"unit": row["unit"], "minor": row["minor"]},
                "evidence": json.loads(row["evidence"]), "rule_version": row["version"]}

    def publish(self, revision, expected):
        def write(tx):
            source = revision["source"]
            row = tx.run("MERGE (s:SDSource {id:$source}) ON CREATE SET s.version=0 "
                         "SET s.lock=coalesce(s.lock,0)+1 RETURN s.version AS version", source=source).single()
            prior = tx.run("MATCH (r:SDRevision {id:$id}) RETURN r.payload AS payload",
                           id=revision["id"]).single()
            if prior:
                return check_retry(json.loads(prior["payload"]), revision)
            if row["version"] != expected:
                raise StaleRevision("Source revision changed during the audit")
            tx.run(
                "MATCH (s:SDSource {id:$source}) "
                "OPTIONAL MATCH (s)-[latest:SD_LATEST]->(:SDRevision) DELETE latest "
                "CREATE (r:SDRevision {id:$id, version:$version, revision:$revision, family:$family, "
                "domain:$domain, created_at:$created_at, content_hash:$content_hash, has_rules:$has_rules, payload:$payload}) "
                "CREATE (s)-[:SD_HAS_REVISION]->(r), (s)-[:SD_LATEST]->(r) SET s.version=$version",
                **{k: revision[k] for k in ("source", "id", "version", "revision", "family",
                                           "domain", "created_at", "content_hash")},
                has_rules=bool(revision["rules"]), payload=canonical(revision)).consume()
            versions = [
                {"version": rule["version"], "predicate": predicate, "payload": canonical(rule["rule"])}
                for predicate, rule in revision["rules"].items()
            ]
            tx.run("MATCH (r:SDRevision {id:$id}) UNWIND $versions AS row "
                   "MERGE (rule:SDRule {id:row.version}) ON CREATE SET rule.payload=row.payload, rule.predicate=row.predicate "
                   "CREATE (r)-[:SD_USES_RULE]->(rule)", id=revision["id"], versions=versions).consume()
            edges = [
                {**edge, "evidence": canonical(edge["evidence"]),
                 "id": digest([revision["id"], edge["scope"], edge["entity"], edge["predicate"]]),
                 "entity_id": digest([revision["domain"], source, edge["scope"], edge["entity"]]),
                 "value_id": digest(edge["value"])}
                for edge in revision["verified"]
            ]
            tx.run(
                "MATCH (r:SDRevision {id:$id}) UNWIND $edges AS row "
                "MATCH (rule:SDRule {id:row.rule_version}) "
                "MERGE (e:SDEntity {id:row.entity_id}) ON CREATE SET e.name=row.entity, e.scope=row.scope "
                "MERGE (v:SDValue {id:row.value_id}) ON CREATE SET v.unit=row.value.unit, v.minor=row.value.minor "
                "CREATE (edge:SDEdge {id:row.id, predicate:row.predicate, normalized_minor:row.value.minor, "
                "unit:row.value.unit, original_value:row.raw, evidence:row.evidence, source:$source, revision:r.revision, "
                "rule_version:row.rule_version}) "
                "CREATE (r)-[:SD_VERIFIES]->(edge), (edge)-[:SD_ENTITY]->(e), (edge)-[:SD_VALUE]->(v), "
                "(edge)-[:SD_BY_RULE]->(rule)", id=revision["id"], source=source, edges=edges).consume()
            return revision

        with self.driver.session(database=self.database) as session:
            return session.execute_write(write)

    def close(self):
        self.driver.close()
