"""Versioned field schema and bounded declarative rules."""
from decimal import Decimal
import re
from typing import Annotated, Literal

from pydantic import Field, model_validator

from evidence_graph.models import StrictModel, digest
from evidence_graph.parser import normalize

Domain = Literal["fees", "catalog"]
SCHEMA_VERSION = "money-edges-v1"
FIELDS = {
    "fees": {
        "APPLICATION_FEE": ("Application fee", "Application charge", "Filing charge"),
        "COUNSELLING_FEE": ("Counselling fee", "Counseling fee", "Advising charge"),
    },
    "catalog": {
        "LIST_PRICE": ("List price", "Retail price", "Regular price"),
        "SALE_PRICE": ("Sale price", "Offer price", "Current price"),
    },
}
IDENTITIES = {"fees": ("Program", "Programme", "Course"), "catalog": ("Product", "Item", "Model")}
CURRENCY = {"fees": "INR", "catalog": "USD"}
AMOUNT = re.compile(r"(INR|USD|\u20b9|\$)\s*(\d{1,3}(?:,\d{3})+|\d{1,10})(?:\.(\d{1,2}))?", re.I)
SELECTOR = r"^(?:table|main|section|div|ul|ol|tr|article|li|h2|h3|h4|strong)(?:\.[a-zA-Z][a-zA-Z0-9_-]{0,31})?$"


def label(text):
    return normalize(text).rstrip(":").casefold()


def money(raw, currency):
    match = AMOUNT.fullmatch(normalize(raw))
    if not match:
        raise ValueError("Amount requires an explicit supported currency and at most two decimal places")
    symbol, whole, cents = match.groups()
    unit = {"$": "USD", "\u20b9": "INR"}.get(symbol, symbol.upper())
    if unit != currency:
        raise ValueError(f"Expected {currency}, found {unit}")
    return {"unit": unit, "minor": int(Decimal(whole.replace(",", "")) * 100) + int((cents or "").ljust(2, "0"))}


class Rule(StrictModel):
    domain: Domain
    predicate: str
    layout: Literal["table", "pairs"]
    boundary: str = Field(pattern=SELECTOR, max_length=45)
    record: str = Field(pattern=SELECTOR, max_length=45)
    identity: str = Field(max_length=45)
    labels: tuple[Annotated[str, Field(min_length=1, max_length=50)], ...] = Field(min_length=1, max_length=8)
    locator: Literal["associated", "position"]
    slot: int | None = Field(default=None, ge=0, le=7)
    datatype: Literal["money"] = "money"
    unit: Literal["INR", "USD"]
    cardinality: Literal["one_per_record"] = "one_per_record"

    @model_validator(mode="after")
    def validate_contract(self):
        if self.predicate not in FIELDS[self.domain] or self.unit != CURRENCY[self.domain]:
            raise ValueError("Field or currency is outside the domain schema")
        aliases = {label(text) for text in self.labels}
        if len(aliases) != len(self.labels) or not aliases <= {label(text) for text in FIELDS[self.domain][self.predicate]}:
            raise ValueError("Field labels must be distinct aliases from the requested schema")
        if (self.locator == "position") != (self.slot is not None):
            raise ValueError("A positional locator requires exactly one slot")
        boundary, record = self.boundary.split(".")[0], self.record.split(".")[0]
        if self.layout == "table":
            if boundary != "table" or record != "tr" or self.identity != "schema_header":
                raise ValueError("Tables require table/tr and a schema-associated identity header")
        elif boundary not in {"main", "section", "div", "ul", "ol"} or record not in {"article", "li"} or not re.fullmatch(SELECTOR, self.identity) or self.identity.split(".")[0] not in {"h2", "h3", "h4", "strong"}:
            raise ValueError("Repeated records require a supported boundary, record and identity selector")
        return self

    @property
    def version(self):
        return digest([SCHEMA_VERSION, self.model_dump()])
