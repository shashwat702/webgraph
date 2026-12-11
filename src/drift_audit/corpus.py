"""Bundled original snapshots. Gold annotations are kept outside the provider input."""
from dataclasses import dataclass
import json
from pathlib import Path

from .schema import CURRENCY, FIELDS

ROOT = Path(__file__).with_name("fixtures")


@dataclass(frozen=True)
class Snapshot:
    id: str
    source: str
    revision: str
    domain: str
    family: str
    title: str

    @property
    def html(self):
        return (ROOT / f"{self.id}.html").read_text(encoding="utf-8")


DEMO = (
    Snapshot("demo-original", "riverbend-fees", "r1", "fees", "admissions-ledger", "Original fee table"),
    Snapshot("demo-reordered", "riverbend-fees", "r2", "fees", "admissions-ledger", "Swap the fee columns"),
    Snapshot("demo-no-label", "riverbend-fees", "r3", "fees", "admissions-ledger", "Remove the application fee heading"),
)

# Independently transcribed amounts in minor currency units.
FEE_SCOPE = "North campus \u00b7 2027 intake"
DEMO_GOLD = {
    (FEE_SCOPE, "B.Tech CSE", "APPLICATION_FEE"): ("INR", 120_000),
    (FEE_SCOPE, "B.Tech CSE", "COUNSELLING_FEE"): ("INR", 350_000),
    (FEE_SCOPE, "B.Tech ECE", "APPLICATION_FEE"): ("INR", 90_000),
    (FEE_SCOPE, "B.Tech ECE", "COUNSELLING_FEE"): ("INR", 275_000),
}


@dataclass(frozen=True)
class Development:
    snapshot: Snapshot
    gold: dict


def development():
    annotated = read_annotations("development")
    return (Development(DEMO[0], DEMO_GOLD), Development(DEMO[1], DEMO_GOLD),
            *(Development(as_snapshot(item), gold_facts(item)) for item in annotated))


def read_annotations(split):
    if split not in {"development", "holdout"}:
        raise ValueError("Unknown corpus split")
    return json.loads((ROOT / f"{split}.json").read_text(encoding="utf-8"))


def as_snapshot(annotation, *, earlier=False):
    file = annotation["older"] if earlier else annotation["target"]
    return Snapshot(file, annotation["source"], file,
                    annotation["domain"], annotation["family"], file)


def gold_facts(annotation):
    domain = annotation["domain"]
    return {(annotation["scope"], entity, predicate): (CURRENCY[domain], amount)
            for entity, *values in annotation["rows"]
            for predicate, amount in zip(FIELDS[domain], values, strict=True)}
