"""Agent loop against the real demo shop in headless Chromium."""
import asyncio
import io

import pytest
from playwright.async_api import async_playwright

from app import config, findings
from app.agent.agent import run_persona
from fakes import FakeLLM, ScriptedUser
from run_agent import serve_shop


@pytest.fixture(scope="module")
def shop():
    return serve_shop() + "/v1"


class Clicks:
    """Click elements by name, then report a blocker."""

    def __init__(self, *names):
        self.names = list(names)

    async def decide(self, persona, journey, state, history, image=None):
        if not self.names:
            return {"action": "report_blocker", "reason": "script ended"}, {}
        name = self.names.pop(0)
        if name == "finish":
            return {"action": "finish"}, {}
        return {"action": "click", "target": next(e["id"] for e in state["elements"] if e["name"] == name)}, {}


class Raises:
    async def decide(self, *args, **kwargs):
        raise ConnectionError("offline")


def go(shop, persona, journey, decider):
    shots, steps = {}, []

    async def main():
        async with async_playwright() as p:
            browser = await p.chromium.launch()

            async def save(name, data):
                shots[name] = data

            async def on_step(event):
                steps.append(event)

            try:
                return await run_persona(browser, config.personas()[persona], config.journeys()[journey], decider,
                                         shop, save, on_step)
            finally:
                await browser.close()

    result = asyncio.run(main())
    assert steps == result["events"]
    assert all(e[k] in shots for e in steps for k in ("screenshot", "screenshot_after") if k in e)
    return result, shots


@pytest.mark.parametrize("persona,journey", [("first_time", "buy"), ("low_vision", "buy"), ("impatient", "register")])
def test_scripted_journey_completes_and_ends_on_goal_page(shop, persona, journey):
    result, _ = go(shop, persona, journey, ScriptedUser())
    assert result["outcome"] == "completed", result["reason"]
    last = result["events"][-1]
    assert last["action"] == "arrived" and result["steps"] == len(result["events"]) - 1


def test_screenshot_shows_the_page_before_the_action(shop):
    result, shots = go(shop, "low_vision", "buy", Clicks("Go"))
    first = result["events"][0]
    assert first["url"].endswith("index.html") and "product.html" in first["url_after"]
    assert shots[first["screenshot"]] != shots[first["screenshot_after"]]
    # the next step's "before" image is the same screen, still zoomed after navigation
    assert shots[result["events"][1]["screenshot"]] == shots[first["screenshot_after"]]


def test_zoom_survives_navigation(shop):
    zoomed, _ = go(shop, "low_vision", "buy", Clicks("Go", "+"))
    normal, _ = go(shop, "first_time", "buy", Clicks("Go", "+"))
    assert zoomed["events"][1]["target_size"][0] > 1.5 * normal["events"][1]["target_size"][0]


def test_leaving_register_page_is_not_success(shop):
    result, _ = go(shop, "first_time", "register", Clicks("Items"))
    assert result["outcome"] == "blocked"


def test_premature_finish_is_rejected(shop):
    result, _ = go(shop, "first_time", "register", Clicks("finish", "finish"))
    assert result["outcome"] == "blocked"
    assert [e["result"] for e in result["events"]] == ["premature_finish"] * 2


def test_a_page_that_moves_while_deciding_is_not_a_broken_control(shop):
    class SlowSecondPress(ScriptedUser):
        pressed = False

        async def decide(self, persona, journey, state, history, image=None):
            if self.pressed:  # the order is on its way: think until the page has moved on, then press again
                await asyncio.sleep(4)
                return {"action": "click", "target": next(e["id"] for e in state["elements"] if e["name"] == "OK")}, {}
            action, meta = await super().decide(persona, journey, state, history, image)
            if "checkout4" in state["url"] and action["action"] == "click":
                self.pressed = True
            return action, meta

    result, _ = go(shop, "low_vision", "buy", SlowSecondPress())
    assert result["outcome"] == "completed", result["reason"]
    results = [e.get("result", "") for e in result["events"]]
    assert any(r.startswith("stale") for r in results) and not any(r.startswith("failed") for r in results)


def test_decider_crash_is_an_error_not_a_ux_finding(shop):
    result, _ = go(shop, "first_time", "register", Raises())
    assert result["outcome"] == "error" and "offline" in result["reason"]
    llm = FakeLLM()
    report = asyncio.run(findings.build([result], config.journeys()["register"], llm, config.personas()))
    assert report["findings"] == [] and llm.calls == []


def test_unreachable_site_does_not_raise():
    result, _ = go("http://127.0.0.1:9/v1", "first_time", "register", ScriptedUser())
    assert result["outcome"] == "error"


def test_a_new_error_reaches_the_analysis_with_its_screenshot(shop):
    result, _ = go(shop, "first_time", "register", Clicks("Proceed"))
    llm = FakeLLM()
    report = asyncio.run(findings.build([result], config.journeys()["register"], llm, config.personas()))
    prompt = llm.calls[0][1]
    assert result["events"][0]["new_errors"][0] in prompt and '"empty_fields"' in prompt
    first = report["findings"][0]
    assert first["evidence"][0]["screenshot"].endswith("step_01_after.jpg") and first["page"] == "register.html"
