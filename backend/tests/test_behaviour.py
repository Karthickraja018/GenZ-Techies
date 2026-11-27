"""Unit tests: twins, versions, observations, metrics, context, validation, evolution."""
import asyncio

import pytest
from pydantic import ValidationError

from app import config
from app.agent.actions import Action, InvalidAction
from app.agent.deciders import check_twin_action
from app.behaviour import context, evolution, memory, registry
from app.behaviour.metrics import RATIOS, compute
from app.behaviour.models import CreateTwin, TwinProfile, ValidateObservation, to_persona
from app.behaviour.observations import extract, page_of
from app.store import LocalStore

BUY = config.journeys()["buy"]
BASE = "http://x/shop/v1/"


def run(coro):
    return asyncio.run(coro)


def event(step, page, after=None, action="click", name="Go", **extra):
    return {"step": step, "action": action, "url": BASE + page, "url_after": BASE + (after or page),
            "target_name": name, "value": None, "result": "ok", "new_errors": [], "no_visible_change": False,
            "screenshot": f"s{step}.jpg", "screenshot_after": f"s{step}a.jpg", **extra}


def result(events, outcome="completed", reason="goal page reached"):
    return {"persona": "t1", "journey": "buy", "outcome": outcome, "reason": reason, "events": events}


def observe(res):
    return extract(res, BUY, twin_id="t1", twin_version=1, run_id="r1", decider="llm", shop_version="v1")


STRUGGLE = result([
    event(1, "product.html", name="+", no_visible_change=True),
    event(2, "product.html", name="+", no_visible_change=True),
    event(3, "product.html", "register.html", name="Acct"),
    event(4, "register.html", "product.html", name="Items"),
], outcome="blocked", reason="lost")


# --- twins and versions ---

def test_presets_keep_original_runner_behaviour():
    personas = config.personas()
    for pid, profile in registry.preset_profiles().items():
        derived = to_persona(pid, 1, profile)
        for key in ("goal_style", "experience_level", "preferences", "constraints", "limits"):
            assert derived[key] == personas[pid][key], (pid, key)
        assert derived["behavior"] == personas[pid]["behavior"]
        assert {k: derived["browser"][k] for k in ("zoom", "keyboard_only")} == personas[pid]["browser"]


def test_profile_validation():
    ok = {"name": "n", "goals": {"primary": "g"}}
    TwinProfile.model_validate(ok)
    for bad in ({**ok, "browser": {"screen_reader": True}}, {**ok, "tendencies": {"patience": 101}},
                {**ok, "description": "x" * 601}, {"name": "n"}):
        with pytest.raises(ValidationError):
            TwinProfile.model_validate(bad)
    with pytest.raises(ValidationError):
        CreateTwin.model_validate({"id": "../etc", "profile": ok})


def test_versions_are_appended_never_changed(tmp_path):
    async def go():
        store = LocalStore(tmp_path)
        await registry.ensure_presets(store)
        await registry.ensure_presets(store)
        assert len(await store.list_twins()) == 3
        old = await store.get_twin("impatient")
        first = (await store.get_twin_versions("impatient"))[0]
        profile = TwinProfile.model_validate(old["profile"])
        profile.tendencies.patience = 10
        assert await registry.add_version(store, old, profile, "why", ["obs_1"]) == 2
        assert await registry.add_version(store, old, profile, "stale", []) is None  # someone else got there first
        versions = await store.get_twin_versions("impatient")
        assert [v["version"] for v in versions] == [1, 2] and versions[0] == first
        await registry.ensure_presets(store)  # must not reset an evolved preset
        assert (await store.get_twin("impatient"))["profile"]["tendencies"]["patience"] == 10
        assert await registry.create(store, profile, "impatient") is None

    run(go())


# --- observations and metrics ---

@pytest.mark.parametrize("url,page", [
    ("http://h/shop/v1/cart.html?x=1", "cart.html"), ("http://h/v2/product.html", "product.html"),
    ("http://h/shop/v1/", "index.html"),
])
def test_page_of(url, page):
    assert page_of(url) == page


def test_observation_rules():
    found = {o["observation_type"]: o for o in observe(STRUGGLE)}
    assert set(found) == {"interaction_failure", "retry", "error_recovery", "exploration",
                          "repeated_navigation", "abandonment"}
    failure = found["interaction_failure"]
    assert failure["pattern"] == "interaction_failure:no_visible_change" and failure["step_ids"] == [1, 2]
    assert failure["measurement"]["occurrences"] == 2 and failure["evidence"] == ["t1/s1a.jpg", "t1/s2a.jpg"]
    assert found["retry"]["step_ids"] == [2, 1]
    assert found["exploration"]["measurement"]["to"] == "register.html"
    assert found["abandonment"]["confidence"] == 1.0
    assert all(o["validation_status"] == "pending" for o in found.values())
    assert "hesitation" not in found


def test_observation_ids_are_stable_and_errors_yield_nothing():
    assert [o["id"] for o in observe(STRUGGLE)] == [o["id"] for o in observe(STRUGGLE)]
    assert observe(result(STRUGGLE["events"], outcome="error", reason="LLM down")) == []


def test_step_cap_abandonment_is_marked_weaker():
    capped = observe(result([event(1, "index.html", "product.html")], "abandoned", "step limit reached"))
    assert [(o["pattern"], o["confidence"]) for o in capped] == [("abandonment:step_cap", 0.6)]


def test_metrics():
    m = compute(STRUGGLE, BUY)
    assert m["interaction_count"] == 4 and m["retry_frequency"] == 0.25 and m["repeated_action_ratio"] == 0.25
    assert m["exploration_ratio"] == 0.5  # one of two page changes left the direct path
    assert m["recovery_rate"] == 1.0 and m["task_efficiency"] is None and m["abandoned"] is True
    assert m["abandonment"] == {"reason": "lost", "last_step": 4, "last_action": "click"}


def test_missing_data_is_none_not_zero():
    empty = compute(result([], "blocked", "x"), BUY)
    assert all(empty[name] is None for name in RATIOS) and empty["interaction_count"] == 0
    clean = compute(result([event(1, "index.html", "product.html")]), BUY)
    assert clean["recovery_rate"] is None and clean["retry_frequency"] == 0 and clean["task_efficiency"] == 1.0
    no_path = compute(result([event(1, "index.html", "product.html")]), {"id": "buy"})
    assert no_path["exploration_ratio"] is None and no_path["task_efficiency"] is None
    excluded = compute(result([], "error", "x"), BUY)
    assert excluded["status"] == "excluded" and excluded["abandoned"] is None


# --- context ---

def obs(i, status="accepted", decider="llm", run_id=None, kind="interaction_failure", journey="buy",
        page="product.html", reason="lost"):
    return {"id": f"obs_{i}", "twin_id": "impatient", "run_id": run_id or f"r{i}", "validation_status": status,
            "decider": decider, "observation_type": kind, "pattern": f"{kind}:{i}", "journey": journey,
            "page": page, "element": "+", "confidence": 0.9, "measurement": {"reason": reason},
            "reviews": [], "evidence": [], "created_at": i}


def test_context_uses_only_accepted_llm_history():
    rows = [obs(1), obs(2, "pending"), obs(3, "rejected"), obs(4, decider="mock"), obs(5, journey="register")]
    metric = {"run_id": "r1", "journey": "buy", "metrics": {"status": "measured", **{n: 0.5 for n in RATIOS}}}
    unvalidated = {**metric, "run_id": "r3", "metrics": {**metric["metrics"], "retry_frequency": 1.0}}
    built = context.build_from(rows, [metric, unvalidated], "buy")
    assert [p["observation_ids"] for p in built["patterns"]] == [["obs_1"], ["obs_5"]]  # same journey first
    assert built["metrics"]["runs"] == 1 and built["metrics"]["retry_frequency"] == 0.5
    text = context.prompt_block(built, "product.html")
    assert "interaction_failure:1" in text and not any(f"interaction_failure:{i}" in text for i in (2, 3, 4))


def test_context_is_capped_and_prefers_current_page():
    rows = [obs(i, page="cart.html") for i in range(1, 20)] + [obs(99, page="done.html")]
    for r in rows[:-1]:
        r["confidence"] = 1.0
    rows[-1]["confidence"] = 1.0
    rows[-1]["pattern"] = "a_first"
    built = context.build_from(rows, [], "buy")
    assert len(built["patterns"]) == context.MAX_STORED
    text = context.prompt_block(built, "done.html")
    assert text.count('{"pattern"') == context.MAX_PER_DECISION and text.index("a_first") < text.index("cart.html")
    assert len(text) < 1200 and context.prompt_block(None, "x") == ""


def test_context_failure_does_not_stop_a_run():
    class Broken:
        async def list_observations(self, twin_id):
            raise ConnectionError("down")

    assert run(context.build(Broken(), "t1", "buy")) == (None, "unavailable")


# --- validation and evolution ---

def test_rejection_needs_a_reason():
    ValidateObservation(decision="accepted")
    with pytest.raises(ValidationError):
        ValidateObservation(decision="rejected", reason="  ")


def test_validation_keeps_review_history_and_reprocessing_does_not_reset_it(tmp_path):
    async def go():
        store = LocalStore(tmp_path)
        await store.add_observations([obs(1, "pending")])
        await memory.validate(store, "impatient", "obs_1", "accepted", "", "a")
        await memory.validate(store, "impatient", "obs_1", "rejected", "wrong", "b")
        await store.add_observations([obs(1, "pending")])
        (saved,) = await store.list_observations("impatient")
        assert saved["validation_status"] == "rejected" and [r["reviewer"] for r in saved["reviews"]] == ["a", "b"]
        assert await memory.validate(store, "impatient", "nope", "accepted", "", "a") is None

    run(go())


def twin():
    profile = registry.preset_profiles()["impatient"].model_dump()
    return {"id": "impatient", "current_version": 1, "profile": profile}


def test_no_proposal_from_weak_evidence_or_success():
    assert evolution.candidates(twin(), [obs(1, kind="abandonment")], []) == []  # one run
    pair = [obs(i, "pending", kind="abandonment") for i in (1, 2)]
    assert evolution.candidates(twin(), pair, []) == []
    capped = [obs(i, kind="abandonment", reason="step limit reached") for i in (1, 2)]
    assert evolution.candidates(twin(), capped, []) == []
    mock = [obs(i, kind="abandonment", decider="mock") for i in (1, 2)]
    assert evolution.candidates(twin(), mock, []) == []


def test_proposal_approval_creates_a_version_once(tmp_path):
    async def go():
        store = LocalStore(tmp_path)
        await registry.ensure_presets(store)
        await store.add_observations([obs(i, kind="abandonment") for i in (1, 2)])
        current = await store.get_twin("impatient")
        (p,) = await evolution.list_proposals(store, current)
        assert (p["trait"], p["current"], p["proposed"], p["runs"]) == ("patience", 25, 15, 2)
        assert p["confidence"] == 0.6 and p["observation_ids"] == ["obs_1", "obs_2"]
        status, record = await evolution.decide(store, current, p["id"], "approved", "supported", "lead")
        assert status == "ok" and record["new_version"] == 2
        evolved = await store.get_twin("impatient")
        assert evolved["profile"]["tendencies"]["patience"] == 15
        version = (await store.get_twin_versions("impatient"))[-1]
        assert version["observation_ids"] == ["obs_1", "obs_2"] and "supported" in version["change_reason"]
        assert [x["status"] for x in await evolution.list_proposals(store, evolved)] == ["approved"]  # spent
        assert (await evolution.decide(store, evolved, p["id"], "approved", "again", "lead"))[0] == "conflict"

    run(go())


def test_stale_and_rejected_proposals(tmp_path):
    async def go():
        store = LocalStore(tmp_path)
        await registry.ensure_presets(store)
        await store.add_observations([obs(i, kind="exploration") for i in (1, 2)])
        current = await store.get_twin("impatient")
        (p,) = await evolution.list_proposals(store, current)
        await registry.add_version(store, current, TwinProfile.model_validate(current["profile"]), "other", [])
        assert (await evolution.decide(store, current, p["id"], "approved", "r", "l"))[0] == "conflict"
        fresh = await store.get_twin("impatient")
        assert (await evolution.decide(store, fresh, p["id"], "approved", "r", "l"))[0] == "not_found"
        (p2,) = await evolution.list_proposals(store, fresh)
        status, _ = await evolution.decide(store, fresh, p2["id"], "rejected", "no", "l")
        assert status == "ok" and (await store.get_twin("impatient"))["current_version"] == 2
        assert [x["status"] for x in await evolution.list_proposals(store, fresh)] == ["rejected"]

    run(go())


def test_twin_cannot_give_up_before_trying_the_page():
    state = {"url": BASE + "product.html?id=1", "elements": [{"id": 1}]}
    quit_ = Action(action="report_blocker")
    with pytest.raises(InvalidAction):
        check_twin_action(quit_, state, [{"action": "click", "page": "index.html"}])
    check_twin_action(quit_, state, [{"action": "click", "page": "product.html"}])
    check_twin_action(quit_, {**state, "elements": []}, [])  # nothing to try
    check_twin_action(Action(action="click", target=1), state, [])
