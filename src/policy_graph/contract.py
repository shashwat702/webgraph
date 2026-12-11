"""Closed, explicit policy grammar; normalization and evidence validation.

Extraction accuracy is evaluated separately. Proofs certify this supported model,
not arbitrary admissions prose or admissions outcomes in the real world.
"""
from __future__ import annotations
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from typing import Literal
from pydantic import ConfigDict, Field
from evidence_graph.models import Block, ExtractionConfig, Span, StrictModel, canonical, digest

VERSION = "admissions-and-or-v1"
DIMENSIONS = ("institution", "campus", "program", "intake", "round")
KINDS = ("MINIMUM_SCORE", "APPLICATION_DEADLINE", "APPLICATION_FEE", "REQUIRED_DOCUMENT", "WAIVER")
LABELS = dict(zip(KINDS, ("Minimum score", "Application deadline", "Application fee", "Required documents", "Waiver alternatives")))


def now():
    return datetime.now(timezone.utc).isoformat()


class Scope(StrictModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    institution: str = Field(min_length=1, max_length=150)
    campus: str = Field(min_length=1, max_length=150)
    program: str = Field(min_length=1, max_length=150)
    intake: str = Field(min_length=1, max_length=50)
    round: str = Field(min_length=1, max_length=50)

    def key(self):
        return {k: v.strip().casefold() for k, v in self.model_dump().items()}


class Profile(StrictModel):
    id: str = Field(min_length=1, max_length=100)
    scope: Scope
    score: float = Field(ge=0, le=100, allow_inf_nan=False)
    documents: tuple[str, ...] = ()
    application_date: date


class PolicyCandidate(StrictModel):
    kind: Literal["MINIMUM_SCORE", "APPLICATION_DEADLINE", "APPLICATION_FEE", "REQUIRED_DOCUMENT", "WAIVER"]
    scope: Scope
    raw_value: str = Field(min_length=1, max_length=1000)
    effective_from: date | None = None
    evidence: dict[str, Span]


def lookup_key(scope, kind):
    data = Scope.model_validate(scope).key() if isinstance(scope, dict) else scope.key()
    return digest({"scope": data, "kind": kind, "policy_version": VERSION})


def normalize_value(kind: str, raw: str):
    raw = raw.strip().rstrip(".")
    if kind == "MINIMUM_SCORE":
        if not re.fullmatch(r"\d{1,3}(?:\.\d+)?\s*%", raw):
            raise ValueError("Score must be an explicit percentage")
        value = Decimal(raw.removesuffix("%").strip())
        if not 0 <= value <= 100:
            raise ValueError("Score outside [0,100]")
        return {"percent": float(value)}
    if kind == "APPLICATION_DEADLINE":
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            raise ValueError("Deadline requires ISO date")
        return {"date": date.fromisoformat(raw).isoformat()}
    if kind == "APPLICATION_FEE":
        match = re.fullmatch(r"(INR|USD|EUR|GBP) ([0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)", raw)
        if not match:
            raise ValueError("Fee requires explicit supported ISO currency and amount")
        amount = Decimal(match[2].replace(",", ""))
        if amount > 1_000_000_000:
            raise ValueError("Fee exceeds supported prototype range")
        return {"currency": match[1], "amount": str(amount.quantize(Decimal("0.01")))}
    if kind == "REQUIRED_DOCUMENT":
        if raw.casefold() == "none":
            return {"documents": []}
        documents = [p.strip().casefold() for p in raw.split(";")]
        if any(not d or not re.fullmatch(r"[\w -]+", d) for d in documents):
            raise ValueError("Unsupported document requirement")
        return {"documents": sorted(set(documents))}
    if kind == "WAIVER":
        alternatives = []
        if raw.casefold() != "none":
            for part in raw.split(";"):
                match = re.fullmatch(r"([\w -]+) => ([\w -]+)", part.strip())
                if not match:
                    raise ValueError("Waiver requires document => alternative document")
                alternatives.append({"document": match[1].strip().casefold(), "alternative": match[2].strip().casefold()})
        return {"alternatives": sorted(alternatives, key=canonical)}
    raise ValueError("Unsupported policy kind")


def scope_options(block: Block) -> dict[str, list[str]]:
    options = {}
    for dimension in DIMENSIONS:
        found = []
        for text in block.fields().values():
            for match in re.finditer(rf"(?:^|[|;])\s*{dimension}:\s*([^|;]+)", text, re.I):
                found += [v.strip() for v in re.split(r"\s*/\s*|\s+or\s+|\s*,\s*", match[1]) if v.strip()]
        options[dimension] = sorted(set(found), key=str.casefold)
    return options


def scope_from(block):
    options = scope_options(block)
    if any(len(values) != 1 for values in options.values()):
        return None
    return Scope(**{k: v[0] for k, v in options.items()})


def structural_value(block: Block):
    """Read the explicit grammar's kind and raw span; never used as verification."""
    if block.issue:
        return None
    for kind, label in LABELS.items():
        prefix = label + ": "
        if block.text.startswith(prefix):
            return kind, block.text[len(prefix):].rstrip(".")
        if block.column_headers and block.column_headers[0].startswith(label):
            return kind, block.text.rstrip(".")
    return None


def potential_keys(block: Block, scopes: list[dict]):
    """Conservative coverage. Missing/ambiguous scope widens over the cohort.

    Only a well-formed explicit rule narrows its kind. Unknown prose, conditional
    applicability and unsupported tables guard ALL kinds in every compatible scope.
    """
    options = scope_options(block)
    structural = structural_value(block)
    kinds = list(KINDS)
    recognized = False
    if structural:
        try:
            normalize_value(*structural)
            kinds = [structural[0]]
            recognized = True
        except (ValueError, InvalidOperation):
            pass
    if not recognized:
        # Unknown applicability or layout cannot safely be restricted by a
        # heading which that unsupported prose might itself override.
        options = {dimension: [] for dimension in DIMENSIONS}
    compatible = [s for s in scopes if all(not values or any(
        s[dimension].casefold() == value.casefold() for value in values)
        for dimension, values in options.items())]
    return sorted({lookup_key(s, kind) for s in compatible for kind in kinds})


def span_for(block, quote):
    for field, text in block.fields().items():
        start = text.find(quote)
        if start >= 0:
            return {"field": field, "start": start, "end": start + len(quote), "quote": quote}
    raise ValueError("Quote not in model input")


def validate(raw, block: Block, source, revision, observed_at):
    candidate = PolicyCandidate.model_validate(raw)
    scope = scope_from(block)
    if scope is None or scope.key() != candidate.scope.key():
        raise ValueError("Missing, ambiguous or mismatched policy scope")
    structural = structural_value(block)
    if structural != (candidate.kind, candidate.raw_value):
        raise ValueError("Extraction does not match the supported explicit policy grammar")
    required = {*DIMENSIONS, "value"} | ({"effective_from"} if candidate.effective_from else set())
    if set(candidate.evidence) != required:
        raise ValueError("Incomplete evidence coverage")
    for name, span in candidate.evidence.items():
        text = block.fields().get(span.field)
        if text is None or not 0 <= span.start < span.end <= len(text) or text[span.start:span.end] != span.quote:
            raise ValueError("Invalid evidence quote or offsets")
        expected = (candidate.raw_value if name == "value" else
            f"Effective from: {candidate.effective_from.isoformat()}" if name == "effective_from" else
            f"{name.title()}: {getattr(candidate.scope, name)}")
        if span.quote != expected:
            raise ValueError("Evidence must quote the complete explicit labeled scope or raw value")
        if name == "value" and span.field != "text":
            raise ValueError("Policy value must be grounded in the extraction unit text")
    # A supplied effective date may never be silently omitted.
    effective = [re.findall(r"Effective from: (\d{4}-\d{2}-\d{2})", t) for t in block.fields().values()]
    dates = {d for matches in effective for d in matches}
    if len(dates) > 1 or dates != ({candidate.effective_from.isoformat()} if candidate.effective_from else set()):
        raise ValueError("Missing or ambiguous effective date")
    value = normalize_value(candidate.kind, candidate.raw_value)
    key = lookup_key(scope, candidate.kind)
    claim = {"id": digest([key, value, str(candidate.effective_from)]), "key": key,
             "kind": candidate.kind, "scope": scope.model_dump(), "value": value,
             "effective_from": candidate.effective_from.isoformat() if candidate.effective_from else None}
    occurrence = {"id": digest([source, revision, block.location, claim["id"]]),
        "source": source, "revision": revision, "observed_at": observed_at,
        "block": block.model_dump(mode="json"), "claim": claim, "raw_value": candidate.raw_value,
        "evidence": {k: v.model_dump() for k, v in candidate.evidence.items()}}
    return occurrence


CONFIG = ExtractionConfig(parser=ExtractionConfig().parser + "/policy-uncovered-v1",
                         prompt="admissions-explicit-grounding-v1", schema_id="admissions-five-kinds-v1",
                         model="policy-fixture-v1", settings="explicit-grammar;single-attempt")
