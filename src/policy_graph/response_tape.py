"""Record optional HF responses once, replay identical answers for comparisons.

This is used only by offline experiments. Interactive verification invokes the
configured provider directly and reserves one budget attempt for every call.
"""
from copy import deepcopy
from evidence_graph.models import Block


class ResponseTape:
    def __init__(self, provider):
        self.provider, self.config, self.records = provider, provider.config, {}

    def extractor(self):
        return ReplayExtractor(self)


class ReplayExtractor:
    def __init__(self, tape):
        self.tape, self.config = tape, tape.config
        self.calls, self.cursors, self.usage = 0, {}, []

    def extract(self, data):
        self.calls += 1
        key = self.config.cache_key(Block(location="", **data))
        cursor = self.cursors.get(key, 0)
        self.cursors[key] = cursor + 1
        records = self.tape.records.setdefault(key, [])
        actual_usage = None
        if cursor < len(records):
            record = records[cursor]
        elif records and "raw" in records[-1]:
            record = records[-1]
        else:
            try:
                raw = self.tape.provider.extract(data)
                record = {"raw": raw}
            except Exception as exc:
                record = {"error_type": type(exc).__name__}
            actual_usage = self.tape.provider.usage[-1] if self.tape.provider.usage else None
            record["provider_usage"] = actual_usage
            records.append(deepcopy(record))
        self.usage.append(actual_usage)
        if "error_type" in record:
            raise RuntimeError("Recorded provider failure: " + record["error_type"])
        return deepcopy(record["raw"])
