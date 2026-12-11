"""A persistent negative/positive lookup index for verification-step invalidation."""
from evidence_graph.models import digest
from .contract import KINDS, lookup_key


def dependency_index(profiles):
    index = {}
    for profile in profiles:
        for kind in KINDS:
            index.setdefault(lookup_key(profile["scope"], kind), []).append(profile["id"])
    return {key: sorted(set(ids)) for key, ids in index.items()}


def projection_signatures(projection):
    groups = {}
    for occurrence in projection["occurrences"]:
        groups.setdefault(occurrence["claim"]["key"], {"evidence": [], "blockers": []})["evidence"].append(occurrence)
    for key, blockers in projection["blockers"].items():
        groups.setdefault(key, {"evidence": [], "blockers": []})["blockers"] = blockers
    return {key: digest(group) for key, group in groups.items()}


def changed_keys(previous, current):
    return sorted(key for key in previous.keys() | current.keys() if previous.get(key) != current.get(key))


def affected_profiles(index, keys):
    return {profile for key in keys for profile in index.get(key, ())}
