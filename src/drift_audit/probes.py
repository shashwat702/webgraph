"""Isolated HTML transformations and graph-level metamorphic expectations."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass

from .dom import Document
from .rules import execute, facts
from .schema import FIELDS, label, money


@dataclass
class Probe:
    name: str
    html: str
    expected: dict
    requires_review: bool = False


def probes(doc, rule, original):
    """Use a hand annotation for development, or the candidate's as-is facts for runtime invariants."""
    rows = doc.rows(rule)
    aliases = {label(x) for x in FIELDS[rule.domain][rule.predicate]}
    associations = []
    for row in rows:
        target = [i for i, (h, _) in enumerate(row.pairs) if label(doc.text(h)) in aliases]
        other = [i for i, (h, _) in enumerate(row.pairs) if label(doc.text(h)) and i not in target]
        if len(target) != 1 or row.scope is None:
            return
        associations.append((row, target[0], other[0] if other else None))
    first, index, alternate = associations[0]
    heading, value = first.pairs[index]
    first_key = (doc.text(first.scope), doc.text(first.identity), rule.predicate)

    def edited(edit):
        copy = Document(doc.html)
        edit(copy, lambda tag: copy.nodes[doc.paths[id(tag)]])
        return str(copy.soup)

    def wrappers(copy, at):
        for node in copy.nodes.values():
            if node.has_attr("class"):
                node["class"] = ["renamed-by-probe"]
        for row in rows:
            for string in list(at(row.identity).strings):
                string.wrap(copy.soup.new_tag("span"))

    yield Probe("Wrappers and class renaming", edited(wrappers), original)

    groups = defaultdict(list)
    for row in rows:
        groups[id(row.record.parent)].append(row.record)
    if any(len(group) > 1 for group in groups.values()):
        def move_rows(_copy, at):
            for group in groups.values():
                if len(group) > 1:
                    at(group[0]).insert_before(at(group[-1]).extract())
        yield Probe("Reorder complete records", edited(move_rows), original)

    if alternate is not None:
        def swap_fields(copy, at):
            def swap(a, b):
                if a is b:
                    return
                marker = copy.soup.new_tag("span")
                a.replace_with(marker)
                b.replace_with(a)
                marker.replace_with(b)
            seen = set()
            for row, i, j in associations:
                if j is None:
                    continue
                h, v = row.pairs[i]
                k, w = row.pairs[j]
                if rule.layout == "pairs" and at(h).parent is not at(k).parent:
                    swap(at(h).parent, at(k).parent)
                else:
                    if id(h) not in seen:
                        swap(at(h), at(k))
                        seen.add(id(h))
                    swap(at(v), at(w))
        yield Probe("Move complete columns" if rule.layout == "table" else "Move complete label/value pairs",
                    edited(swap_fields), original)

    new_amount = f"{rule.unit} 99991.07"
    amount_expected = {**original, first_key: (rule.unit, 9_999_107)}
    yield Probe("Change one amount", edited(lambda _, at: setattr(at(value), "string", new_amount)), amount_expected)

    if alternate is not None:
        other_heading, other_value = first.pairs[alternate]
        affected = [(r, i, j) for r, i, j in associations if r.pairs[i][0] is heading]
        mapped = dict(original)
        try:
            for row, _, j in affected:
                if j is None:
                    raise ValueError("No alternate field")
                amount = money(doc.text(row.pairs[j][1]), rule.unit)
                mapped[doc.text(row.scope), doc.text(row.identity), rule.predicate] = amount["unit"], amount["minor"]
        except ValueError:
            pass
        else:
            def swap_labels(_, at):
                at(heading).string, at(other_heading).string = doc.text(other_heading), doc.text(heading)
            yield Probe("Swap labels only", edited(swap_labels), mapped)
        yield Probe("Same amount in another field", edited(lambda _, at: setattr(at(other_value), "string", doc.text(value))),
                    original)

    def duplicate(copy, at):
        new = deepcopy(at(first.record))
        relative = doc.paths[id(first.identity)].removeprefix(doc.paths[id(first.record)])
        node = new
        for index in relative.split("/")[1:]:
            node = node.find_all(recursive=False)[int(index)]
        node.string = "Probe duplicate entity"
        at(first.record).insert_after(new)

    if len(rows) < 100 and all(doc.text(r.identity) != "Probe duplicate entity" for r in rows):
        dup_key = doc.text(first.scope), "Probe duplicate entity", rule.predicate
        yield Probe("Same amount under another entity", edited(duplicate), {**original, dup_key: original[first_key]})

    missing_keys = {(doc.text(r.scope), doc.text(r.identity), rule.predicate)
                    for r, i, _ in associations if r.pairs[i][0] is heading}
    missing = {k: v for k, v in original.items() if k not in missing_keys}
    yield Probe("Remove the disambiguating label", edited(lambda _, at: setattr(at(heading), "string", "")), missing, True)

    shifted = dict(original)
    # Move every record associated with the same original heading.
    new_scope = doc.text(first.scope) + " (probe scope)"
    for row, _, _ in associations:
        if row.scope is first.scope:
            old_key = (doc.text(row.scope), doc.text(row.identity), rule.predicate)
            shifted[(new_scope, *old_key[1:])] = shifted.pop(old_key)
    yield Probe("Change the scope heading", edited(lambda _, at: setattr(at(first.scope), "string", new_scope)), shifted)


def run_probes(doc, rule, original, *, semantic):
    checks = []
    try:
        for probe in probes(doc, rule, original):
            output = execute(Document(probe.html), rule, structural=True, semantic=semantic)
            actual = facts(output.claims)
            mismatches = [{"scope": k[0], "entity": k[1], "predicate": k[2],
                           "expected": list(probe.expected[k]) if k in probe.expected else None,
                           "actual": list(actual[k]) if k in actual else None}
                          for k in sorted(probe.expected.keys() | actual.keys()) if probe.expected.get(k) != actual.get(k)]
            passed = not mismatches and bool(output.issues) == probe.requires_review
            checks.append({"name": probe.name, "passed": passed, "mismatches": mismatches,
                           "issues": output.issues, "requires_review": probe.requires_review})
    except (ValueError, KeyError) as exc:
        checks.append({"name": "Construct controlled probes", "passed": False,
                       "issues": [str(exc)], "mismatches": [], "requires_review": False})
    if not checks:
        checks.append({"name": "Construct controlled probes", "passed": False,
                       "issues": ["No unambiguous label and scope anchors"], "mismatches": [], "requires_review": False})
    return checks
