"""Pair edited passages before marking word-level changes on either side."""

import re
from collections import defaultdict
from difflib import SequenceMatcher


def word_changes(before, after):
    token = r"\d+(?:[.,:]\d+)+|\w+|\s+|[^\w\s]"
    left, right = re.findall(token, before), re.findall(token, after)
    earlier, later = [], []
    for tag, i, j, k, m in SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        for parts, tokens in ((earlier, left[i:j]), (later, right[k:m])):
            if tokens:
                parts.append({"text": "".join(tokens), "changed": tag != "equal"})
    return earlier, later


def annotate_changes(report, before, after):
    def key(row):
        return row["heading"], row["text"]

    old = {key(row): i for i, row in enumerate(before)}
    new = {key(row): i for i, row in enumerate(after)}
    removed = [k for k in old if k not in new]
    added = [k for k in new if k not in old]
    vocabulary = {k: set(re.findall(r"\w+", k[1].casefold())) for k in removed + added}
    index = defaultdict(list)
    for k in added:
        for word in vocabulary[k]:
            index[word].append(k)
    candidates = []
    for k in removed:
        words = vocabulary[k]
        peers = set()
        for word in sorted(words, key=lambda w: (len(index.get(w, ())), w))[:12]:
            if len(index.get(word, ())) <= 80:
                peers.update(index.get(word, ()))
        for i in range(max(old[k] - 3, 0), min(old[k] + 4, len(after))):
            other = key(after[i])
            if other not in old:
                peers.add(other)
        for peer in peers:
            overlap = len(words & vocabulary[peer]) / max(1, len(words | vocabulary[peer]))
            same_slot = old[k] == new[peer] and k[0] == peer[0]
            if overlap >= 0.35 or (same_slot and overlap >= 0.25):
                candidates.append((-overlap, k[0] != peer[0], abs(old[k] - new[peer]), k, peer))
    mapping = {}
    for _, _, _, k, peer in sorted(candidates):
        if k not in mapping and peer not in mapping:
            mapping[k], mapping[peer] = peer, k

    def mark(rows, earlier):
        for row in rows:
            if not row.get("changed", True):
                continue
            k = key(row)
            other = mapping.get(k, ("", ""))
            for i, field in enumerate(("heading", "text")):
                if k[i] != other[i]:
                    pair = (k[i], other[i]) if earlier else (other[i], k[i])
                    row[field + "_diff"] = word_changes(*pair)[0 if earlier else 1]

    for earlier, name in [(True, "removed"), (False, "added")]:
        mark(report[name]["excerpts"], earlier)
        for question in report["questions"]:
            mark(question["before" if earlier else "after"], earlier)
    report["title_diff"] = word_changes(report["before_title"], report["after_title"])
    return report
