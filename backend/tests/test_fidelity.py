"""FID-01 and FID-02: what the participant sees and how it operates the page, and the accessibility evidence
recorded for the analysis. Real Chromium against the demo shop and small pages made for the check."""
import asyncio
import io

import pytest
from playwright.async_api import async_playwright

from app import config
from app.agent import observer
from app.agent.agent import run_persona
from run_agent import serve_shop


@pytest.fixture(scope="module")
def shop():
    return serve_shop() + "/v1"


class Clicks:
    def __init__(self, *names):
        self.names = list(names)

    async def decide(self, persona, journey, state, history, image=None):
        if not self.names:
            return {"action": "report_blocker", "reason": "script ended"}, {}
        name = self.names.pop(0)
        return {"action": "click", "target": next(e["id"] for e in state["elements"] if e["name"] == name)}, {}


def visit(shop, persona_id, start_path, decider, steps=2):
    shots = {}

    async def save(name, data):
        shots[name] = data

    async def noop(event):
        pass

    async def main():
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            journey = {"id": "j", "start_path": start_path, "success": {"url_contains": "never"}, "max_steps": steps}
            try:
                return await run_persona(browser, config.personas()[persona_id], journey, decider, shop, save, noop)
            finally:
                await browser.close()

    return asyncio.run(main()), shots


def observe_html(html: str, *, viewport=None, **env) -> dict:
    async def main():
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            page = await browser.new_page(**({"viewport": viewport} if viewport else {}))
            await page.set_content(html)
            try:
                return await observer.observe(page)
            finally:
                await browser.close()

    return asyncio.run(main())


def test_zoom_is_real_browser_zoom_the_page_reflows_and_the_screen_keeps_its_size(shop):
    from PIL import Image

    result, shots = visit(shop, "low_vision", "index.html", Clicks("Go"), steps=1)
    size = Image.open(io.BytesIO(shots[result["events"][0]["screenshot"]])).size
    assert size == (1100, 750)  # the participant's screen; the page itself was laid out at 550 x 375 CSS pixels
    state = observe_html("<button style='width:100px;height:40px'>A</button>", viewport={"width": 550, "height": 375})
    assert state["elements"][0]["w"] == 100  # at devicePixelRatio 1 sizes are CSS pixels


def test_page_with_more_controls_than_the_limit_keeps_what_is_on_screen_first():
    links = "".join(f"<p><a href='#{i}'>Link {i}</a></p>" for i in range(300))
    state = observe_html(f"<body>{links}</body>")
    assert len(state["elements"]) == observer.max_elements()
    assert state["truncated"] and state["total_elements"] == 300
    assert [e["name"] for e in state["elements"][:3]] == ["Link 0", "Link 1", "Link 2"]
    assert "more controls" in observer.compact(state)


def test_controls_in_shadow_dom_frames_and_click_handlers_are_seen():
    html = """<body>
      <div id="host"></div>
      <iframe srcdoc="<button>Pay now</button>"></iframe>
      <div style="cursor:pointer" onclick="void 0">Apply coupon</div>
      <script>document.getElementById('host').attachShadow({mode: 'open'}).innerHTML = '<button>Inside shadow</button>';</script>
    </body>"""
    state = observe_html(html)
    names = {e["name"]: e for e in state["elements"]}
    assert {"Inside shadow", "Pay now", "Apply coupon"} <= set(names)
    assert names["Pay now"]["frame"] == 1 and names["Inside shadow"]["frame"] == 0
    assert names["Apply coupon"]["mouse_only"] and not names["Apply coupon"]["focusable"]
    assert not names["Inside shadow"]["mouse_only"] and names["Inside shadow"]["focusable"]


def test_error_messages_are_found_beyond_err_and_role_alert():
    state = observe_html("<body><div class='form-error-text'>Please enter a valid email</div>"
                         "<div aria-live='assertive'>Card declined</div></body>")
    assert set(state["errors"]) == {"Please enter a valid email", "Card declined"}


def test_a_keyboard_only_participant_cannot_reach_the_mouse_only_coupon(shop):
    result, _ = visit(shop, "low_vision", "cart.html", Clicks("Apply coupon"), steps=1)
    first = result["events"][0]
    assert first["result"].startswith("failed: not reachable with the keyboard")
    assert first["keyboard"] == "unreachable" and first["mouse_only_control"]


def test_a_mouse_participant_can_use_the_coupon_and_it_is_recorded_as_mouse_only(shop):
    result, _ = visit(shop, "first_time", "cart.html", Clicks("Apply coupon"), steps=1)
    first = result["events"][0]
    assert first["result"] == "ok" and first["mouse_only_control"]


def test_a_keyboard_only_participant_presses_tab_to_reach_a_control(shop):
    result, _ = visit(shop, "low_vision", "index.html", Clicks("Go"), steps=1)
    first = result["events"][0]
    assert first["result"] == "ok" and first["tab_presses"] >= 1
    assert "product.html" in first["url_after"]


def test_accessibility_evidence_is_recorded_once_per_page(shop):
    result, _ = visit(shop, "first_time", "register.html", Clicks("Proceed", "Proceed"), steps=2)
    first, second = result["events"][:2]
    audit = first["a11y"]
    assert any(rule.startswith("color-contrast") for rule in audit["axe"]), audit["axe"]  # the planted low contrast
    walk = audit["tab_walk"]
    assert walk["tab_stops_reached"] >= 3 and isinstance(walk["no_visible_focus_indicator"], list)
    assert "a11y" not in second  # same page: not repeated


def test_accessibility_evidence_can_be_switched_off(shop, monkeypatch):
    monkeypatch.setenv("A11Y_EVIDENCE", "0")
    result, _ = visit(shop, "first_time", "register.html", Clicks("Proceed"), steps=1)
    assert "a11y" not in result["events"][0]
