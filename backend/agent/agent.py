"""The controlled loop: observe -> decide -> validate -> execute -> verify.

Playwright executes, the decider only proposes. Every step becomes an event with a screenshot.
Personas change real browser behaviour (zoom, keyboard-only) and limits (patience), not just the prompt.
"""
import json
import time
from pathlib import Path

from playwright.sync_api import Page

from . import a11y
from .actions import InvalidAction, validate
from .observer import observe

FOCUS_JS = """() => { const e = document.activeElement; if (!e || e === document.body) return null;
  const s = getComputedStyle(e);
  const outline = s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0;
  const shadow = s.boxShadow && s.boxShadow !== 'none';
  return {visible: !!(outline || shadow), tag: e.tagName.toLowerCase(), name: (e.innerText || e.placeholder || '').slice(0, 40)}; }"""

STEP_TIMEOUT_MS = 4000
TOTAL_TIMEOUT_S = 600  # includes time spent waiting on the (rate-limited) LLM


def _execute(page: Page, persona: dict, action: dict, state: dict, base_url: str) -> dict:
    """Run one validated action. Returns extra info (e.g. focus visibility) for the event."""
    extra = {}
    kind = action["action"]
    loc = page.locator(f"[data-pp-id='{action.get('target')}']") if "target" in action and kind in ("click", "type", "select") else None
    if kind == "click":
        if persona["browser"]["keyboard_only"]:
            loc.focus(timeout=STEP_TIMEOUT_MS)
            extra["focus"] = page.evaluate(FOCUS_JS)  # does a keyboard user see where they are?
            page.keyboard.press("Enter")
        else:
            loc.click(timeout=STEP_TIMEOUT_MS)
    elif kind == "type":
        loc.fill(str(action["value"]), timeout=STEP_TIMEOUT_MS)
    elif kind == "select":
        loc.select_option(str(action["value"]), timeout=STEP_TIMEOUT_MS)
    elif kind == "scroll":
        page.mouse.wheel(0, 600)
    elif kind == "navigate":
        page.goto(f"{base_url}/{str(action['value']).lstrip('/')}")
    elif kind == "wait":
        page.wait_for_timeout(500)
    page.wait_for_timeout(250)  # let any navigation triggered by the action begin
    page.wait_for_load_state("domcontentloaded")
    return extra


def run_persona(browser, persona: dict, journey: dict, decider, base_url: str, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    ctx = browser.new_context(viewport={"width": 1100, "height": 750})  # isolated per persona
    page = ctx.new_page()
    events, history = [], []
    a11y_results = {}  # url -> axe violations (scanned once per page, with the persona's zoom applied)
    outcome, reason = "abandoned", "step limit reached"
    started = time.time()
    last_sig, same_count = None, 0

    def apply_persona_style():
        z = persona["browser"]["zoom"]
        if z != 1.0:
            page.add_style_tag(content=f"html{{zoom:{z}}}")

    page.goto(f"{base_url}/{journey['start_path']}")
    for step in range(1, persona["limits"]["max_steps"] + 1):
        if time.time() - started > TOTAL_TIMEOUT_S:
            outcome, reason = "abandoned", "total timeout"
            break
        apply_persona_style()
        state = observe(page)
        if state["url"] not in a11y_results:
            try:
                a11y_results[state["url"]] = a11y.scan(page)
            except Exception as e:
                a11y_results[state["url"]] = [{"id": "scan-error", "impact": None, "help": str(e)[:120], "nodes": [], "node_count": 0}]
        if history and journey["success_url_contains"] in state["url"]:
            outcome, reason = "completed", "goal page reached"
            _shot(page, out_dir, f"step_{step:02d}_final")
            break

        ev = {"step": step, "url": state["url"], "errors_visible": state["errors"], "persona": persona["id"]}
        try:
            action = validate(decider.decide(persona, journey, state, history), state)
        except (InvalidAction, RuntimeError, ValueError, KeyError) as e:
            ev.update(action="invalid_decision", result=f"decider error: {e}")
            ev["screenshot"] = _shot(page, out_dir, f"step_{step:02d}")
            events.append(ev)
            history.append({"action": "invalid_decision", "result": "failed"})
            if sum(1 for h in history if h["action"] == "invalid_decision") >= 3:
                outcome, reason = "blocked", "decider kept failing"
                break
            continue

        target_el = next((e for e in state["elements"] if e["id"] == action.get("target")), None)
        ev.update(
            action=action["action"], target=action.get("target"),
            target_name=target_el["name"] if target_el else None,
            target_size=[target_el["w"], target_el["h"]] if target_el else None,
            value=action.get("value") if not (target_el and target_el["type"] == "password") else "***",
            reason=action["reason"], expected_result=action["expected_result"], confidence=action["confidence"],
            friction_note=action.get("friction_note", ""), clarity=action.get("clarity"),
        )

        if action["action"] == "finish":
            outcome, reason = "completed", action["reason"] or "persona finished"
            ev["result"] = "ok"
            ev["screenshot"] = _shot(page, out_dir, f"step_{step:02d}")
            events.append(ev)
            break
        if action["action"] == "report_blocker":
            outcome, reason = "blocked", action["reason"]
            ev["result"] = "blocker"
            ev["screenshot"] = _shot(page, out_dir, f"step_{step:02d}")
            events.append(ev)
            break

        t0 = time.time()
        try:
            ev.update(_execute(page, persona, action, state, base_url))
            ev["result"] = "ok"
        except Exception as e:  # dead end / unclickable: record as evidence
            ev["result"] = f"failed: {str(e).splitlines()[0]}"
        ev["ms"] = int((time.time() - t0) * 1000)

        # verify: did anything change?
        after = observe(page)
        ev["url_after"] = after["url"]
        ev["new_errors"] = [m for m in after["errors"] if m not in state["errors"]]
        ev["no_visible_change"] = (after["url"] == state["url"] and after["text"] == state["text"]
                                   and action["action"] in ("click",))
        ev["screenshot"] = _shot(page, out_dir, f"step_{step:02d}")
        events.append(ev)
        history.append({"action": action["action"], "target_name": ev.get("target_name"),
                        "result": "ok" if ev["result"] == "ok" else "failed", "reason": action["reason"],
                        "errors_after": ev["new_errors"], "no_visible_change": ev["no_visible_change"]})
        print(f"  [{persona['id']}] {step:02d} {action['action']} {ev.get('target_name') or ev.get('value') or ''} -> {ev['result']}")

        # stuck detection (repeating the same action on the same page)
        sig = (action["action"], action.get("target"), state["url"], str(action.get("value")))
        same_count = same_count + 1 if sig == last_sig else 1
        last_sig = sig
        if same_count >= persona["limits"]["max_same_action"]:
            outcome, reason = "abandoned", f"repeated the same action {same_count} times without progress"
            break

    ctx.close()
    result = {
        "persona": persona["id"], "journey": journey["id"], "outcome": outcome, "reason": reason,
        "steps": len(events), "duration_s": round(time.time() - started, 1), "events": events,
        "a11y": a11y_results,
    }
    (out_dir / "events.json").write_text(json.dumps(result, indent=2))
    return result


def _shot(page: Page, out_dir: Path, name: str) -> str:
    path = out_dir / f"{name}.png"
    page.screenshot(path=str(path))
    return path.name
