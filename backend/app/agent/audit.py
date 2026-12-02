"""Accessibility evidence for the analysis: rule-based checks (axe) and a Tab walk, once per page and participant.

The model judges screenshots; it cannot see a missing label, a contrast ratio of 2.9 or a control that Tab never
reaches. These results are recorded as EVIDENCE on the step where the participant first saw the page. They never
become findings by themselves: the analysis decides what matters and cites them, like any other recorded fact.
"""
import logging
import os

from playwright.async_api import Page

from .. import config

log = logging.getLogger("audit")
AXE_PATH = config.BACKEND / "vendor" / "axe.min.js"
MAX_RULES = 8
MAX_TARGETS = 2
MAX_WALK = 40
_axe: list[str] = []

AXE_JS = """async () => {
  const r = await axe.run(document, {resultTypes: ['violations']});
  return r.violations.map(v => ({id: v.id, impact: v.impact, count: v.nodes.length,
    targets: v.nodes.slice(0, %d).map(n => n.target.join(' ').slice(0, 70))}));
}""" % MAX_TARGETS

STOPS_JS = "() => document.querySelectorAll('a[href],button,input:not([type=hidden]),select,textarea,summary,[tabindex]').length"

STOP_JS = """() => {
  let a = document.activeElement;
  while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
  if (!a || a === document.body) return null;
  const s = getComputedStyle(a);
  const ring = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || (s.boxShadow && s.boxShadow !== 'none');
  const r = a.getBoundingClientRect();
  return {sig: a.tagName + (a.id ? '#' + a.id : '') + ':' + (a.innerText || a.value || a.name || '').slice(0, 20),
          name: (a.getAttribute('aria-label') || a.innerText || a.value || a.name || a.tagName).trim().slice(0, 40),
          ring: !!ring, shown: r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth};
}"""


def enabled() -> bool:
    return os.environ.get("A11Y_EVIDENCE", "1") != "0"


async def _axe_results(page: Page) -> list[str]:
    if not _axe:
        _axe.append(AXE_PATH.read_text(encoding="utf-8"))
    await page.evaluate(_axe[0])  # evaluated, not injected as a script tag, so the page's CSP cannot block it
    rules = await page.evaluate(AXE_JS)
    order = {"critical": 0, "serious": 1, "moderate": 2, "minor": 3}
    rules.sort(key=lambda v: (order.get(v["impact"], 4), -v["count"]))
    return [f"{v['id']} ({v['impact']}, {v['count']} elements): {'; '.join(v['targets'])}" for v in rules[:MAX_RULES]]


async def _tab_walk(page: Page, state: dict) -> dict:
    """Press Tab from the top of the page and note where focus goes, whether it is visible, and whether it gets stuck."""
    stops = await page.evaluate(STOPS_JS)
    scroll = await page.evaluate("() => [scrollX, scrollY]")
    visited, no_ring, trapped, last, same = [], [], False, None, 0
    await page.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
    for _ in range(min(MAX_WALK, stops + 2)):
        await page.keyboard.press("Tab")
        stop = await page.evaluate(STOP_JS)
        if not stop:  # focus left the page (browser controls) or wrapped to the top
            break
        same = same + 1 if stop["sig"] == last else 0
        last = stop["sig"]
        if same >= 3:
            trapped = True
            break
        if stop["sig"] not in visited:
            visited.append(stop["sig"])
            if not stop["ring"]:
                no_ring.append(stop["name"])
    await page.evaluate("([x, y]) => { if (document.activeElement) document.activeElement.blur(); scrollTo(x, y); }",
                        scroll)
    unreachable = [e["name"] or e["tag"] for e in state["elements"] if not e.get("focusable") and not e.get("frame")]
    return {"tab_stops_reached": len(visited), "controls_listed": len(state["elements"]),
            "no_visible_focus_indicator": no_ring[:6], "keyboard_trap": trapped,
            "not_reachable_by_tab": unreachable[:6]}


async def audit_page(page: Page, state: dict) -> dict | None:
    """{'axe': [...], 'tab_walk': {...}} for the page the participant just reached. Never raises."""
    if not enabled():
        return None
    result: dict = {}
    try:
        result["axe"] = await _axe_results(page)
    except Exception as e:
        log.info("axe did not run on %s: %s", state["url"], (str(e).splitlines() or [""])[0][:100])
    try:
        result["tab_walk"] = await _tab_walk(page, state)
    except Exception as e:
        log.info("tab walk did not finish on %s: %s", state["url"], (str(e).splitlines() or [""])[0][:100])
    return result or None
