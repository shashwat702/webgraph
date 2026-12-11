"""Versioned extraction contract. Offsets are Python Unicode character offsets."""
from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Block(StrictModel):
    location: str
    text: str
    heading_path: tuple[str, ...] = ()
    column_headers: tuple[str, ...] = ()
    row_label: str = ""
    table_caption: str = ""
    issue: str | None = None

    def extraction_input(self) -> dict:
        # This is EXACTLY what both extractors receive. No URL, location or revision.
        return self.model_dump(mode="json", exclude={"location"})

    def fields(self) -> dict[str, str]:
        return {"text": self.text, "row_label": self.row_label, "caption": self.table_caption,
                **{f"heading:{i}": h for i, h in enumerate(self.heading_path)},
                **{f"column:{i}": h for i, h in enumerate(self.column_headers)}}


class ExtractionConfig(StrictModel):
    parser: str = "html-blocks-v2/captions/bs4-html.parser/NFC-whitespace"
    prompt: str = "deadline-grounded-v1"
    schema_id: str = "deadline-claim-v1"
    model: str = "fixture-rules-v1"
    settings: str = "iso-dates-only;max_tokens=2048;temperature=0.01"

    def cache_key(self, block: Block, mode: str = "context") -> str:
        value = block.text if mode == "text" else block.extraction_input()
        return digest({"input": value, "contract": self.model_dump()})


class Span(StrictModel):
    field: str
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    quote: str = Field(min_length=1)


class Candidate(StrictModel):
    kind: Literal["APPLICATION_DEADLINE", "SCHOLARSHIP_DEADLINE"]
    campus: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    cycle: str = Field(pattern=r"^20\d{2}$")
    deadline: date
    evidence: dict[str, Span]

    def claim(self) -> dict:
        data = self.model_dump(mode="json", exclude={"evidence"})
        data["key"] = digest({k: v.casefold() for k, v in data.items() if k != "deadline"})
        data["id"] = digest({"key": data["key"], "deadline": data["deadline"]})
        return data


def validate_candidate(raw: dict, block: Block) -> Candidate:
    candidate = Candidate.model_validate(raw)
    fields = block.fields()
    required = {"campus", "subject", "cycle", "deadline", "kind"}
    if set(candidate.evidence) != required:
        raise ValueError("Evidence must cover campus, subject, cycle, deadline and kind")
    for name, span in candidate.evidence.items():
        text = fields.get(span.field)
        if (text is None or span.start >= span.end or span.end > len(text)
                or text[span.start:span.end] != span.quote):
            raise ValueError(f"Unresolved quote/offset for {name}")
        expected = {"kind": candidate.kind.replace("_", " "),
                    "deadline": candidate.deadline.isoformat(),
                    "campus": f"Campus: {candidate.campus}",
                    "cycle": f"Cycle: {candidate.cycle}",
                    "subject": ("Scholarship: " if candidate.kind == "SCHOLARSHIP_DEADLINE" else "Program: ") + candidate.subject}[name]
        if expected.casefold() not in span.quote.casefold():
            raise ValueError(f"Evidence does not support {name}")
    if candidate.evidence["deadline"].field != "text":
        raise ValueError("Deadline needs evidence in the block text")
    return candidate
