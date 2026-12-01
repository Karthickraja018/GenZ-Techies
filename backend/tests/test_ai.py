"""AI orchestration: routing that fits each model, the token ledger and budget, decision context, the evidence
digest, second opinions, the screenshot check and re-analysis. No keys or network: fakes and a mock transport."""
import asyncio
import io
import json
import time

import httpx
import pytest

from app import config, findings, pipeline
from app.agent import context
from app.agent.actions import Action
from app.agent.deciders import LLMDecider
from app.findings import digest, engine
from app.llm import Gateway, Image, LLMError, ledger as ledgers
from app.llm.gateway import Meta
from app.llm.images import shrink
from app.store import LocalStore
from fakes import FakeLLM

URL = "http://x/shop/v1/"
PEOPLE = config.personas()
JOURNEY = config.journeys()["buy"]


def groq_only(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "q-key")


def call(handler, role="decide", prompt="p", images=(), ledger=None):
    seen = []

    def transport(request):
        seen.append(json.loads(request.content))
        return handler(request)

    async def go():
        gw = Gateway.from_config(client=httpx.AsyncClient(transport=httpx.MockTransport(transport)))
        try:
            if ledger:
                with ledgers.use(ledger):
                    return gw, await gw.complete(role, Action, "sys", prompt, images=list(images))
            return gw, await gw.complete(role, Action, "sys", prompt, images=list(images))
        finally:
            await gw.aclose()

    try:
        return asyncio.run(go()), seen
    except LLMError as e:
        return e, seen


def groq_reply(prompt_tokens=100, cached=0):
    return lambda request: httpx.Response(200, json={
        "choices": [{"message": {"content": json.dumps({"action": "wait"})}}],
        "usage": {"total_tokens": prompt_tokens + 20, "prompt_tokens": prompt_tokens, "completion_tokens": 20,
                  "prompt_tokens_details": {"cached_tokens": cached}}})


# --- routing ---

def test_screenshot_is_dropped_before_a_small_model_refuses_the_request(monkeypatch):
    groq_only(monkeypatch)
    (_, (_, meta)), seen = call(groq_reply(), prompt="x" * 18_400, images=[Image(b"jpg")])
    assert meta.lane == "groq_qwen" and meta.images == 0  # text and image together exceed its 7,000 tokens a minute
    assert all(part["type"] == "text" for part in seen[0]["messages"][1]["content"])


def test_a_request_no_model_can_take_is_refused_without_calling_anyone(monkeypatch):
    groq_only(monkeypatch)
    error, seen = call(groq_reply(), prompt="x" * 40_000)
    assert isinstance(error, LLMError) and "too large" in str(error) and seen == []


def test_verification_needs_a_model_that_sees_the_screenshot(monkeypatch):
    groq_only(monkeypatch)
    (_, (_, meta)), seen = call(groq_reply(), role="verify", images=[Image(b"jpg")])
    assert meta.lane == "groq_qwen" and meta.images == 1
    error, _ = call(groq_reply(), role="verify", prompt="x" * 21_000, images=[Image(b"jpg")])
    assert isinstance(error, LLMError) and "needs a model that can see" in str(error)


def test_estimates_learn_from_reported_usage_and_the_ledger_records_it(monkeypatch):
    groq_only(monkeypatch)
    ledger = ledgers.TokenLedger(budget=100_000)
    (gw, (_, meta)), _ = call(groq_reply(prompt_tokens=1000, cached=600), prompt="x" * 2000, ledger=ledger)
    assert gw.ratio["groq_qwen"] > 1.0  # 500 estimated tokens were really 1,000
    assert meta.input_tokens == 1000 and meta.cached_tokens == 600
    (entry,) = ledger.entries
    assert entry["task"] == "decide" and entry["tokens"] == 1020 and entry["cached"] == 600
    assert ledger.summary()["by_task"]["decide"] == {"calls": 1, "failed": 0, "tokens": 1020, "cached": 600,
                                                     "images": 0}


def test_avoided_models_are_tried_last(monkeypatch):
    groq_only(monkeypatch)

    async def go():
        gw = Gateway.from_config(client=httpx.AsyncClient(transport=httpx.MockTransport(groq_reply())))
        try:
            return (await gw.complete("analyse", Action, "s", "p", avoid={"groq_qwen"}))[1]
        finally:
            await gw.aclose()

    assert asyncio.run(go()).lane == "groq_gpt_oss_120b"


# --- budget ---

def test_budget_thresholds():
    ledger = ledgers.TokenLedger(budget=1000)
    ledger.add("decide", "l", "m", tokens=650)
    assert not ledger.images_allowed() and ledger.decide_allowed() and ledger.extras_allowed()
    ledger.add("decide", "l", "m", tokens=150)
    assert not ledger.decide_allowed() and ledger.extras_allowed()
    ledger.add("analyse", "l", "m", tokens=100)
    assert not ledger.extras_allowed()


# --- decision context ---

STATE = {"url": URL + "cart.html", "title": "Cart", "text": "Your bag", "errors": [],
         "elements": [{"id": 1, "tag": "button", "type": None, "name": "OK", "value": ""}]}


def test_the_prompt_prefix_stays_identical_and_old_steps_are_summarised():
    persona = {**PEOPLE["first_time"], "id": "first_time"}
    history = [{"action": "type", "page": "checkout1.html", "target_name": f"Field {i}", "result": "ok"}
               for i in range(6)] + [{"action": "click", "page": "cart.html", "target_name": "OK", "result": "failed"}]
    first = context.prefix(persona, JOURNEY) + context.tail(persona, STATE, history[:2], None)
    later = context.prefix(persona, JOURNEY) + context.tail(persona, STATE, history, None)
    shared = len(context.prefix(persona, JOURNEY))
    assert first[:shared] == later[:shared] and "\n " not in context.prefix(persona, JOURNEY)  # no indentation
    assert "EARLIER IN THIS SESSION: 4 earlier steps" in later and "Field 0, Field 1" in later
    recent = json.loads(later.split("RECENT HISTORY:\n")[1].split("\n")[0])
    assert len(recent) == context.RECENT and recent[-1]["result"] == "failed"


class Sees:
    """A decide model that reports what it saw and whether an image came with the request."""

    def __init__(self):
        self.calls, self.lanes = [], {}

    async def complete(self, role, schema, system, prompt, *, images=(), check=None, **kwargs):
        self.calls.append((prompt, len(images)))
        action = schema.model_validate({"action": "wait", "screen_note": "Grey text on white, tiny buttons."})
        return action, Meta("vision", "vision-model", 50, 1, images=len(images))


def test_a_screen_seen_once_is_described_instead_of_sent_again():
    model, ledger = Sees(), ledgers.TokenLedger(budget=100_000)
    decider = LLMDecider(model)
    a, b = {**PEOPLE["first_time"], "id": "a"}, {**PEOPLE["impatient"], "id": "b"}

    async def go():
        with ledgers.use(ledger):
            first = await decider.decide(a, JOURNEY, STATE, [], image=b"jpg")
            second = await decider.decide(b, JOURNEY, STATE, [], image=b"jpg")  # same zoom and window
            other = await decider.decide({**PEOPLE["low_vision"], "id": "c"}, JOURNEY, STATE, [], image=b"jpg")
        return first[1], second[1], other[1]

    first, second, other = asyncio.run(go())
    assert [n for _, n in model.calls] == [1, 0, 1]  # the zoomed participant sees a different screen
    assert first["image"] == "sent" and second["image"] == "screen note reused" and other["image"] == "sent"
    assert "SCREEN NOTE" in model.calls[1][0] and "tiny buttons" in model.calls[1][0]
    assert ledger.counters["notes_reused"] == 1 and len(ledger.notes) == 2


def test_budget_low_drops_images_and_spent_budget_stops_the_participant():
    model, ledger = Sees(), ledgers.TokenLedger(budget=1000)
    ledger.add("decide", "l", "m", tokens=700)
    persona = {**PEOPLE["first_time"], "id": "a"}

    async def go():
        with ledgers.use(ledger):
            meta = (await LLMDecider(model).decide(persona, JOURNEY, STATE, [], image=b"jpg"))[1]
            ledger.add("decide", "l", "m", tokens=100)
            with pytest.raises(ledgers.BudgetExceeded):
                await LLMDecider(model).decide(persona, JOURNEY, STATE, [], image=b"jpg")
        return meta

    assert asyncio.run(go())["image"] == "token budget low" and model.calls[0][1] == 0


# --- evidence digest ---

def test_digest_collapses_repeats_but_keeps_every_step_citable():
    events = [{"step": n, "url": URL + "product.html", "action": "click", "target_name": "+", "result": "ok",
               "no_visible_change": True} for n in (1, 2, 3)] + [
        {"step": 4, "url": URL + "product.html", "url_after": URL + "cart.html", "action": "click",
         "target_name": "Bag", "result": "ok"}]
    rows = [json.loads(r) for r in digest.step_rows(events)]
    assert len(rows) == 2 and rows[0]["repeated_at_steps"] == [2, 3] and rows[1]["page_after"] == "cart.html"
    net = [{"id": f"r{n}", "type": "request", "step": n, "method": "POST", "url": URL + "orders",
            "resource_type": "fetch"} for n in (5, 6)]
    net += [{"id": f"a{n}", "type": "response", "request_id": f"r{n}", "status": 200, "duration_ms": ms}
            for n, ms in ((5, 120), (6, 1500))]
    assert digest.request_lines({"network": net}) == ["steps 5, 6: POST /shop/v1/orders -> HTTP 200 after "
                                                      "120-1500 ms (2 times)"]


def test_screenshots_are_shrunk_and_unreadable_bytes_are_left_alone():
    from PIL import Image as Picture
    raw = io.BytesIO()
    Picture.new("RGB", (2000, 1000), "white").save(raw, "JPEG", quality=95)
    small = shrink(raw.getvalue())
    with Picture.open(io.BytesIO(small)) as picture:
        assert max(picture.size) == 768
    assert len(small) < len(raw.getvalue()) and shrink(b"not an image") == b"not an image"


# --- second opinions and the screenshot check ---

def session(persona, *pages):
    events = [{"step": n, "url": URL + p, "action": "click", "target_name": "OK", "result": "ok",
               "screenshot": f"s{n}.jpg"} for n, p in enumerate(pages, 1)]
    return {"persona": persona, "journey": "buy", "outcome": "completed", "reason": "", "events": events}


async def shots(persona, name):
    return b"jpg"


def build(results, llm, ledger=None, **kwargs):
    async def go():
        if ledger:
            with ledgers.use(ledger):
                return await findings.build(results, JOURNEY, llm, PEOPLE, load_shot=shots, **kwargs)
        return await findings.build(results, JOURNEY, llm, PEOPLE, load_shot=shots, **kwargs)

    return asyncio.run(go())


def test_a_second_analysis_measures_how_repeatable_each_finding_is():
    llm = FakeLLM()
    report = build([session("first_time", "cart.html")], llm, samples=2)
    analyses = [o for s, _, o in llm.calls if s is engine.Analysis]
    assert len(analyses) == 2 and analyses[1]["avoid"] == {"fake"}  # the other model is preferred
    (only,) = report["findings"]
    assert only["agreement"] == {"seen": 2, "of": 2} and report["samples"] == 2


def test_a_failed_merge_keeps_one_analysis_per_session():
    class NoMerge(FakeLLM):
        def reply(self, schema, prompt):
            if schema is engine.Consolidation:
                raise LLMError("down")
            return super().reply(schema, prompt)

    report = build([session("first_time", "cart.html")], NoMerge(), samples=2)
    assert len(report["findings"]) == 1 and report["findings"][0]["agreement"] == {"seen": 1, "of": 1}


def test_findings_the_screenshot_contradicts_are_listed_not_hidden():
    llm = FakeLLM(vision=True)
    llm.drop = {"Problem on done.html"}
    report = build([session("first_time", "cart.html", "done.html")], llm, samples=1)
    assert [f["title"] for f in report["findings"]] == ["Problem on cart.html"]
    assert report["findings"][0]["verification"]["verdict"] == "kept"
    (gone,) = report["discarded"]
    assert gone["id"] == "D-001" and gone["verification"]["reason"] == "fake check of first_time"
    verify_calls = [o for s, _, o in llm.calls if s is engine.Verdict]
    assert len(verify_calls) == 2 and all(len(o["images"]) == 1 for o in verify_calls)


def test_extras_are_skipped_when_the_budget_is_nearly_spent():
    llm, ledger = FakeLLM(vision=True), ledgers.TokenLedger(budget=1000)
    ledger.add("decide", "l", "m", tokens=900)
    report = build([session("first_time", "cart.html")], llm, ledger=ledger, samples=2)
    assert len(llm.prompts(engine.Analysis)) == 1 and not llm.prompts(engine.Verdict)
    assert any("Second analyses skipped" in n for n in report["notes"])


# --- re-analysis from stored evidence ---

def test_reanalysis_uses_stored_evidence_and_records_its_tokens(tmp_path):
    async def go():
        store = LocalStore(tmp_path)
        run = {"id": "r1", "status": "done", "created_at": time.time(), "finished_at": time.time(), "error": None,
               "finding_count": 0, "claimed_by": "t", "heartbeat_at": None, "summary": [],
               "request": {"journey": "buy", "version": "v1", "personas": ["first_time"]}}
        await store.create_run(run)
        result = session("first_time", "cart.html")
        await store.save_persona_run("r1", {k: v for k, v in result.items() if k != "events"})
        for e in result["events"]:
            await store.add_step("r1", "first_time", e)
        report = await pipeline.reanalyse(store, run, FakeLLM())
        usage = await store.get_record("llm_usage", "r1")
        return report, await store.get_report("r1"), usage, await store.get_run("r1")

    report, saved, usage, run = asyncio.run(go())
    assert report["total_findings"] == saved["total_findings"] == run["finding_count"] == 1
    assert usage["sessions"][0]["kind"] == "reanalysis"


def test_third_party_traffic_is_counted_and_page_load_messages_are_citable():
    events = [{"step": 1, "url": "https://shop.test/products", "action": "click", "result": "ok"}]
    net = [{"id": "a", "type": "request", "step": 0, "method": "GET", "url": "https://ads.test/x", "resource_type": "xhr"},
           {"id": "b", "type": "request", "step": 1, "method": "GET", "url": "https://shop.test/add/1",
            "resource_type": "xhr"},
           {"id": "c", "type": "request", "step": 1, "method": "GET", "url": "https://cdn.test/font",
            "resource_type": "font"}]
    net += [{"id": "ra", "type": "response", "request_id": "a", "status": 200},
            {"id": "rb", "type": "response", "request_id": "b", "status": 200},
            {"id": "rc", "type": "request_failed", "request_id": "c", "failure_category": "transport"}]
    lines = digest.request_lines({"events": events, "network": net})
    assert lines == ["step 1: GET /add/1 -> HTTP 200", "step 1: GET /font -> failed (transport)",
                     "(1 successful requests to other sites, such as ads and analytics, not listed)"]
    console = [{"step": 0, "level": "error", "text": "Mixed Content"}]
    assert digest.console_lines({"console": console}) == ["step 1: error: Mixed Content"]

    class CitesPageLoad(FakeLLM):
        def reply(self, schema, prompt):
            return {"findings": [__import__("fakes").finding("Insecure font", [0])]}

    report = build([session("first_time", "cart.html")], CitesPageLoad(), samples=1, verify=False)
    assert report["findings"][0]["evidence"][0]["step"] == 1


def test_a_long_session_is_sent_again_in_compact_form_when_no_model_takes_it():
    class Small(FakeLLM):
        async def complete(self, role, schema, system, prompt, **kwargs):
            if schema is engine.Analysis and "x" * 100 in prompt:  # full texts: the compact digest cuts them to 90
                raise LLMError("groq_qwen: request too large for this model (about 9000 tokens, limit 5600)")
            return await super().complete(role, schema, system, prompt, **kwargs)

    long = session("first_time", *[f"p{n}.html" for n in range(30)])
    for e in long["events"]:
        e["reason"] = "x" * 200
    llm = Small()
    report = build([long], llm, samples=1, verify=False)
    assert report["findings"] and report["warnings"] == []
    (prompt,) = llm.prompts(engine.Analysis)  # only the compact one was answered
    assert "x" * 90 in prompt and "x" * 91 not in prompt


def test_an_action_that_reached_nothing_is_marked_no_effect():
    url = "https://shop.test/products"
    events = [{"step": n, "url": url, "url_after": url, "action": "click", "target_name": "Add to cart",
               "result": "ok", "no_visible_change": True} for n in (1, 2)]
    events[1]["target_name"] = "Add to cart (mouse)"
    net = [{"id": "a", "type": "request", "step": 2, "method": "GET", "url": "https://shop.test/add/1"},
           {"id": "b", "type": "request", "step": 1, "method": "GET", "url": "https://ads.test/pixel"}]
    rows = [json.loads(r) for r in digest.step_rows(events, network=net, host="shop.test")]
    assert rows[0]["no_effect"] is True and "no_effect" not in rows[1]  # an ad request is not an effect
    assert all("no_effect" not in json.loads(r) for r in digest.step_rows(events))  # unknown without network
    prompt = engine.evidence_text({"persona": "p", "outcome": "blocked", "events": events, "network": net},
                                  PEOPLE["low_vision"], JOURNEY, [], [])
    assert '"no_effect":true' in prompt and "keyboard_only" in prompt


def test_the_merge_sees_how_each_participant_used_the_page():
    llm = FakeLLM()
    build([session("first_time", "cart.html"), session("low_vision", "cart.html")], llm, samples=1, verify=False)
    items = {i["persona"]: i for i in json.loads(llm.prompts(engine.Consolidation)[0])}
    assert (items["first_time"]["input"], items["low_vision"]["input"]) == ("mouse", "keyboard")
    assert items["low_vision"]["zoom"] == 2.0 and "observations disagree" in engine.MERGE_SYSTEM


def test_a_participant_whose_screenshot_contradicts_the_finding_is_removed_from_it():
    llm = FakeLLM(vision=True)
    llm.drop = {"Problem on cart.html@first_time"}  # e.g. the mouse user's screenshot shows the confirmation
    report = build([session("first_time", "cart.html"), session("low_vision", "cart.html")], llm, samples=1)
    (only,) = report["findings"]
    check = only["verification"]
    assert only["personas"] == ["low_vision"] and {e["persona"] for e in only["evidence"]} == {"low_vision"}
    assert check["verdict"] == "kept" and check["removed_participants"] == ["first_time"]
    assert check["by_participant"]["first_time"]["verdict"] == "dropped" and only["agreement"] == {"seen": 1, "of": 1}
    assert not report["discarded"]

    llm.drop = {"Problem on cart.html"}  # contradicted for everyone: discarded, still listed
    report = build([session("first_time", "cart.html"), session("low_vision", "cart.html")], llm, samples=1)
    assert not report["findings"] and report["discarded"][0]["verification"]["verdict"] == "dropped"
