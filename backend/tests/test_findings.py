"""The findings engine: findings come from the model only, and each one cites recorded evidence."""
import asyncio
import json

import pytest

from app import aggregate, config, findings
from app.findings import engine
from app.llm import LLMError
from app.store import LocalStore
from fakes import FakeLLM, finding

JOURNEY = config.journeys()["buy"]
PEOPLE = config.personas()
URL = "http://x/shop/v1/"


def session(persona: str, *pages: str, **extra) -> dict:
    events = [{"step": n, "persona": persona, "url": URL + page, "action": "click", "target_name": "OK",
               "result": "ok", "screenshot": f"step_{n:02d}.jpg", "screenshot_after": f"step_{n:02d}_after.jpg"}
              for n, page in enumerate(pages, 1)]
    return {"persona": persona, "journey": "buy", "outcome": "completed", "reason": "", "events": events, **extra}


def build(results, llm, **kwargs):
    kwargs.setdefault("samples", 1)  # second opinions and screenshot checks: tests/test_ai.py
    return asyncio.run(findings.build(results, JOURNEY, llm, PEOPLE, **kwargs))


def test_without_a_model_there_are_no_findings_at_all():
    with pytest.raises(findings.FindingsError):
        build([session("first_time", "cart.html")], None)

    class Down(FakeLLM):
        async def complete(self, *args, **kwargs):
            raise LLMError("quota exhausted")

    with pytest.raises(findings.FindingsError, match="quota exhausted"):
        build([session("first_time", "cart.html")], Down())


def test_nothing_is_reported_unless_the_model_reports_it():
    """A failed click, an error and no feedback: all visible in the evidence, none turned into a finding by code."""
    bad = session("first_time", "cart.html")
    bad["events"][0].update(result="failed: not clickable", new_errors=["Error"], no_visible_change=True)

    class Silent(FakeLLM):
        def reply(self, schema, prompt):
            assert "failed: not clickable" in prompt and '"no_visible_change":true' in prompt
            return {"findings": []}

    report = build([bad], Silent())
    assert report["findings"] == [] and report["warnings"] == [] and report["participants_analysed"] == 1


def test_evidence_prompt_carries_requests_console_and_screens():
    result = session("first_time", "cart.html", "done.html", ground_truth={"orders": 2}, console=[
        {"step": 1, "level": "pageerror", "text": "TypeError: x is undefined"}], network=[
        {"id": "n1", "type": "request", "step": 1, "method": "POST", "url": URL + "orders", "resource_type": "fetch"},
        {"id": "n2", "type": "response", "step": 1, "request_id": "n1", "status": 500, "duration_ms": 12},
        {"id": "n3", "type": "request", "step": 1, "method": "GET", "url": URL + "style.css",
         "resource_type": "stylesheet"}])
    llm, asked = FakeLLM(), []

    async def load_shot(persona, name):
        asked.append((persona, name))
        return b"jpeg"

    report = build([result], llm, load_shot=load_shot)
    (prompt,) = llm.prompts(engine.Analysis)
    assert "step 1: POST /shop/v1/orders -> HTTP 500 after 12 ms" in prompt and "style.css" not in prompt
    assert "TypeError" in prompt and '"orders": 2' in prompt and "show the screen at steps: 2, 1" in prompt
    assert len(llm.calls[0][2]["images"]) == 2 == len(asked)
    first = report["findings"][0]
    assert first["page"] in ("cart.html", "done.html") and first["model"] == "fake-model"
    assert first["evidence"][0]["screenshot"].endswith("_after.jpg") and report["models"] == ["fake-model"]


def test_the_report_says_when_a_text_only_model_answered():
    class TextOnly(FakeLLM):
        lanes = {"fake": FakeLLM().available("analyse")[0]}  # vision is off by default

    async def load_shot(persona, name):
        return b"jpeg"

    results = [session("first_time", "cart.html")]
    assert build(results, TextOnly(), load_shot=load_shot)["without_screenshots"] == ["first_time"]
    assert build(results, FakeLLM(), load_shot=load_shot)["without_screenshots"] == []


def test_replies_citing_steps_that_do_not_exist_are_rejected():
    class Invents(FakeLLM):
        def reply(self, schema, prompt):
            return {"findings": [finding("Ghost", [99])]}

    with pytest.raises(findings.FindingsError, match=r"steps \[99\]"):
        build([session("first_time", "cart.html")], Invents())


def test_findings_of_participants_are_merged_by_the_model():
    llm = FakeLLM()
    report = build([session("first_time", "cart.html"), session("impatient", "cart.html")], llm)
    (only,) = report["findings"]
    assert only["personas"] == ["first_time", "impatient"] and only["id"] == "F-001"
    assert {e["persona"] for e in only["evidence"]} == {"first_time", "impatient"}
    assert only["severity_rationale"] == "fake merge" and only["priority_band"] == "high"
    assert len(llm.prompts(engine.Consolidation)) == 1


def test_a_failed_merge_or_session_is_reported_not_hidden():
    class NoMerge(FakeLLM):
        async def complete(self, role, schema, system, prompt, **kwargs):
            if schema is engine.Consolidation or '"name":"Quick Decider"' in prompt:
                raise LLMError("rate limited")
            return await super().complete(role, schema, system, prompt, **kwargs)

    two = [session("first_time", "cart.html"), session("low_vision", "cart.html")]
    report = build(two, NoMerge())
    assert len(report["findings"]) == 2 and "could not be merged" in report["warnings"][0]
    keys = [f["key"] for f in report["findings"]]
    assert len(set(keys)) == 2  # still told apart

    name = PEOPLE["impatient"]["name"]

    class OneFails(FakeLLM):
        async def complete(self, role, schema, system, prompt, **kwargs):
            if f'"name":"{name}"' in prompt:
                raise LLMError("rate limited")
            return await super().complete(role, schema, system, prompt, **kwargs)

    report = build([session("first_time", "cart.html"), session("impatient", "cart.html")], OneFails())
    assert report["participants_analysed"] == 1 and "'impatient' could not be analysed" in report["warnings"][0]


def test_the_model_can_say_an_issue_was_seen_before():
    llm = FakeLLM()
    earlier = [{"ref": "E1", "key": "cart.html|old-key", "page": "cart.html", "title": "Problem on cart.html"}]
    report = build([session("first_time", "cart.html")], llm, earlier=earlier)
    assert report["findings"][0]["key"] == "cart.html|old-key"
    assert "E1: [cart.html] Problem on cart.html" in llm.prompts(engine.Analysis)[0]


def test_failures_of_the_test_tool_are_not_analysed():
    llm = FakeLLM()
    broken = session("first_time", "cart.html")
    broken["events"][0].update(action="invalid_decision", result="decider error: offline")
    broken["outcome"] = "error"
    assert build([broken], llm)["findings"] == [] and llm.calls == []


def _report(*ids):
    return {"findings": [{**{k: v for k, v in finding(f"Title {i}", [1]).items() if k != "steps"}, "id": i,
                          "key": f"key-{i}", "page": "cart.html", "detail": "d", "personas": ["a"],
                          "evidence": [{"persona": "a", "step": 1}]} for i in ids]}


RUN = {"id": "r1", "request": {"workspace_id": "default"},
       "summary": [{"persona": "a", "outcome": "abandoned"}, {"persona": "b", "outcome": "completed"}]}


def test_clusters_come_from_the_model_and_are_idempotent(tmp_path):
    store, llm = LocalStore(tmp_path), FakeLLM()
    first = asyncio.run(aggregate.aggregate(store, RUN, _report("F-1", "F-2", "F-3"), llm))
    assert first["llm_call_count"] == 1 and not first["reused"]
    big = next(c for c in first["clusters"] if len(c["members"]) == 2)
    assert big["hypothesis_source"] == "LLM inference (fake-model)" and big["key"] == ["key-F-1", "key-F-2"]
    assert big["frequency"] == {"participants": 1, "of": 2} and big["divergence"] == "only one participant met this"
    assert asyncio.run(aggregate.aggregate(store, RUN, _report("F-1", "F-2", "F-3"), llm))["reused"]
    assert len(llm.calls) == 1


def test_no_cluster_is_invented_without_the_model(tmp_path):
    store = LocalStore(tmp_path)
    with pytest.raises(aggregate.AggregationError):
        asyncio.run(aggregate.aggregate(store, RUN, _report("F-1", "F-2")))

    class Drops(FakeLLM):
        def reply(self, schema, prompt):
            ids = [i["id"] for i in json.loads(prompt)]
            return {"clusters": [{"finding_ids": ids[:1], "title": "t", "recommendation": "r", "priority": 1}]}

    with pytest.raises(aggregate.AggregationError, match="exactly one cluster"):
        asyncio.run(aggregate.aggregate(store, RUN, _report("F-1", "F-2"), Drops()))
    assert asyncio.run(store.get_record("aggregation", "r1")) is None
    assert asyncio.run(aggregate.aggregate(store, RUN, _report()))["clusters"] == []
