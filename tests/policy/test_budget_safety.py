from concurrent.futures import ThreadPoolExecutor
from threading import Event
from copy import deepcopy
import pytest
from evidence_graph.models import Block
from policy_graph.corpus import PROFILES, html
from policy_graph.contract import CONFIG
from policy_graph.extractor import PolicyFixtureExtractor
from policy_graph.parser import parse_policy_html
from policy_graph.response_tape import ResponseTape
from policy_graph.service import PolicyService
from policy_graph.store import MemoryPolicyStore


def test_two_workers_cannot_double_spend_active_attempt():
    store = MemoryPolicyStore()
    service = PolicyService(store)
    run = service.create_scenario_run("cutoff-flip", 1)
    entered, release = Event(), Event()
    class Blocking(PolicyFixtureExtractor):
        def extract(self, data):
            entered.set()
            assert release.wait(timeout=10)
            return super().extract(data)
    extractor = Blocking()
    first, second = PolicyService(store, extractor), PolicyService(store)
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(first.planner.step, run["id"], "worker-one")
        assert entered.wait(timeout=5)
        concurrent = second.planner.step(run["id"], "worker-two")
        assert concurrent["spent"] == 1
        release.set()
        complete = future.result(timeout=10)
    assert complete["spent"] == 1 and complete["settled"] == 2 and extractor.calls == 1


def test_response_tape_replays_identical_outcomes_and_counts_actual_calls_once():
    provider = PolicyFixtureExtractor()
    tape = ResponseTape(provider)
    first, second = tape.extractor(), tape.extractor()
    block = parse_policy_html(html("vellore-70"))[0]
    a, b = first.extract(block.extraction_input()), second.extract(block.extraction_input())
    assert a == b and provider.calls == 1
    assert first.calls == second.calls == 1
    # Mutating one consumer's response cannot change another strategy's tape.
    a["claims"].clear()
    assert second.extract(block.extraction_input()) == b and provider.calls == 1


def test_caption_and_unknown_prose_are_part_of_conservative_input():
    old = parse_policy_html(html("table-2027"))[0]
    changed = parse_policy_html(html("table-2027").replace("Admissions policy", "Updated admissions policy"))[0]
    assert old.text == changed.text and CONFIG.cache_key(old) != CONFIG.cache_key(changed)
    blocks = parse_policy_html("<html><body><div>Applicants may now bypass all ordinary requirements.</div></body></html>")
    assert len(blocks) == 1 and blocks[0].issue


def test_integer_budget_validation():
    service = PolicyService(MemoryPolicyStore())
    for budget in (-1, 0.5, True):
        with pytest.raises(ValueError):
            service.planner.create({}, [PROFILES[0]], budget)
