"""The controlled loop: observe -> screenshot -> decide -> validate -> execute -> verify.

Playwright executes, the decider only proposes. Every step becomes an event with the screenshot the
persona saw (`screenshot`) and, where the action ran, the screen it produced (`screenshot_after`).
Personas change real browser behaviour (zoom, keyboard-only) and limits, not just the prompt.

Outcomes: completed | abandoned | blocked (persona results) and error (our failure, never a UX finding).
"""
import json
import logging
import os
import time
from typing import Awaitable, Callable

from playwright.async_api import Browser, Page

from ..behaviour.observations import page_of
from . import a11y
from .actions import validate
from .observer import observe

log = logging.getLogger("agent")

FOCUS_JS = """() => { const e = document.activeElement; if (!e || e === document.body) return null;
  const s = getComputedStyle(e);
  const outline = s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0;
  const shadow = s.boxShadow && s.boxShadow !== 'none';
  return {visible: !!(outline || shadow), tag: e.tagName.toLowerCase(), name: (e.innerText || e.placeholder || '').slice(0, 40)}; }"""

ZOOM_JS = """(() => { const add = () => { const s = document.createElement('style');
  s.textContent = 'html{zoom:%s}'; document.documentElement.appendChild(s); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add(); })()"""

MAX_BAD_DECISIONS = 3
MAX_FALSE_FINISHES = 2


def _timeout_ms() -> int:
    return int(os.environ.get("STEP_TIMEOUT_MS", "8000"))


def _total_timeout_s() -> int:
    return int(os.environ.get("PERSONA_TIMEOUT_S", "600"))  # includes time spent waiting on the LLM


async def _reached_goal(page: Page, journey: dict) -> bool:
    success = journey["success"]
    if success["url_contains"] not in page.url:
        return False
    return bool(await page.evaluate(success["js"])) if success.get("js") else True


async def _execute(page: Page, persona: dict, action: dict, base_url: str) -> dict:
    """Run one validated action. Returns extra info (e.g. focus visibility) for the event."""
    extra, kind, timeout = {}, action["action"], _timeout_ms()
    loc = page.locator(f"[data-pp-id='{action['target']}']") if kind in ("click", "type", "select") else None
    if kind == "click":
        if persona["browser"]["keyboard_only"]:
            await loc.focus(timeout=timeout)
            extra["focus"] = await page.evaluate(FOCUS_JS)  # does a keyboard user see where they are?
            await page.keyboard.press("Enter")
        else:
            await loc.click(timeout=timeout)
    elif kind == "type":
        await loc.fill(action["value"], timeout=timeout)
    elif kind == "select":
        await loc.select_option(action["value"], timeout=timeout)
    elif kind == "scroll":
        await page.mouse.wheel(0, 600)
    elif kind == "navigate":
        await page.goto(f"{base_url}/{action['value'].lstrip('/')}", timeout=timeout)
    elif kind == "wait":
        await page.wait_for_timeout(500)
    await page.wait_for_timeout(250)  # let any navigation triggered by the action begin
    await page.wait_for_load_state("domcontentloaded", timeout=timeout)
    return extra


async def run_persona(browser: Browser, persona: dict, journey: dict, decider, base_url: str,
                      save_shot: Callable[[str, bytes], Awaitable[None]],
                      on_step: Callable[[dict], Awaitable[None]]) -> dict:
    """Run one persona. Never raises for page, LLM or decision failures: the result says what happened."""
    events, history = [], []
    a11y_results = {}  # url -> axe violations (scanned once per page, with the persona's zoom applied)
    run = {"outcome": "abandoned", "reason": "step limit reached"}
    started = time.time()
    ctx = None

    async def shot(name: str) -> tuple[str, bytes]:
        data = await page.screenshot(type="jpeg", quality=70)
        await save_shot(f"{name}.jpg", data)
        return f"{name}.jpg", data

    async def record(ev: dict):
        events.append(ev)
        await on_step(ev)

    async def arrived(step: int):
        """The goal page, so replay ends on what the persona finally saw."""
        await scan(page.url)
        name, _ = await shot(f"step_{step:02d}_final")
        await record({"step": step, "persona": persona["id"], "url": page.url, "action": "arrived",
                      "result": "ok", "screenshot": name})

    async def scan(url: str):
        if url in a11y_results:
            return
        try:
            a11y_results[url] = await a11y.scan(page)
        except Exception as e:
            a11y_results[url] = [{"id": "scan-error", "impact": None, "help": str(e)[:120], "nodes": [], "node_count": 0}]

    try:
        viewport = persona["browser"].get("viewport") or {"width": 1100, "height": 750}
        ctx = await browser.new_context(viewport=viewport)  # isolated per persona
        if persona["browser"]["zoom"] != 1.0:
            await ctx.add_init_script(ZOOM_JS % persona["browser"]["zoom"])  # applies to every page load
        page = await ctx.new_page()
        await page.goto(f"{base_url}/{journey['start_path']}", timeout=30_000)

        last_sig, same_count, bad, false_finish = None, 0, 0, 0
        last_seen_url, look_again = None, False
        for step in range(1, persona["limits"]["max_steps"] + 1):
            if time.time() - started > _total_timeout_s():
                run.update(outcome="error", reason="persona time limit exceeded (includes waiting for the LLM)")
                break
            state = await observe(page)
            await scan(state["url"])
            name, image = await shot(f"step_{step:02d}")
            ev = {"step": step, "url": state["url"], "errors_visible": state["errors"], "persona": persona["id"],
                  "screenshot": name}

            # selective vision: only when the page is new, shows an error, or the last click seemed to do nothing
            send_image = state["url"] != last_seen_url or bool(state["errors"]) or look_again
            last_seen_url = state["url"]
            try:
                raw, meta = await decider.decide(persona, journey, state, history, image if send_image else None)
                action = validate(raw, state)
            except Exception as e:  # LLM, network or validation failure: record it, never crash the run
                bad += 1
                log.warning("[%s] decision failed: %s", persona["id"], e)
                ev.update(action="invalid_decision", result=f"decider error: {e}"[:400])
                await record(ev)
                history.append({"action": "invalid_decision", "result": "failed"})
                if bad >= MAX_BAD_DECISIONS:
                    run.update(outcome="error", reason=f"decider failed {bad} times: {e}"[:300])
                    break
                continue
            bad = 0

            target_el = next((e for e in state["elements"] if e["id"] == action["target"]), None)
            ev.update(
                action=action["action"], target=action["target"],
                target_name=target_el["name"] if target_el else None,
                target_size=[target_el["w"], target_el["h"]] if target_el else None,
                value="***" if target_el and target_el["type"] == "password" else action["value"],
                reason=action["reason"], expected_result=action["expected_result"], confidence=action["confidence"],
                friction_note=action["friction_note"], clarity=action["clarity"], llm=meta, saw_image=send_image,
            )

            if action["action"] == "report_blocker":
                ev["result"] = "blocker"
                await record(ev)
                run.update(outcome="blocked", reason=action["reason"])
                break
            if action["action"] == "finish":
                if await _reached_goal(page, journey):
                    ev["result"] = "ok"
                    await record(ev)
                    run.update(outcome="completed", reason=action["reason"] or "persona finished")
                    break
                false_finish += 1
                ev["result"] = "premature_finish"
                await record(ev)
                history.append({"action": "finish", "result": "rejected: the goal is not achieved yet"})
                if false_finish >= MAX_FALSE_FINISHES:
                    run.update(outcome="blocked", reason="persona believed it had finished, but the goal was not achieved")
                    break
                continue

            t0 = time.time()
            try:
                ev.update(await _execute(page, persona, action, base_url))
                ev["result"] = "ok"
            except Exception as e:  # dead end / unclickable: record as evidence
                ev["result"] = f"failed: {(str(e).splitlines() or [type(e).__name__])[0]}"
            ev["ms"] = int((time.time() - t0) * 1000)

            # verify: did anything change?
            after = await observe(page)
            ev["url_after"] = after["url"]
            ev["new_errors"] = [m for m in after["errors"] if m not in state["errors"]]
            ev["no_visible_change"] = (after["url"] == state["url"] and after["text"] == state["text"]
                                       and action["action"] == "click")
            look_again = ev["no_visible_change"]
            ev["screenshot_after"], _ = await shot(f"step_{step:02d}_after")
            await record(ev)
            history.append({"action": action["action"], "page": page_of(state["url"]), "target_name": ev["target_name"],
                            "result": "ok" if ev["result"] == "ok" else "failed", "reason": action["reason"],
                            "errors_after": ev["new_errors"], "no_visible_change": ev["no_visible_change"]})
            log.info("[%s] %02d %s %s -> %s", persona["id"], step, action["action"],
                     ev["target_name"] or ev["value"] or "", ev["result"])

            if await _reached_goal(page, journey):
                await arrived(step + 1)
                run.update(outcome="completed", reason="goal page reached")
                break

            # stuck detection (repeating the same action on the same page)
            sig = (action["action"], action["target"], state["url"], action["value"])
            same_count = same_count + 1 if sig == last_sig else 1
            last_sig = sig
            if same_count >= persona["limits"]["max_same_action"]:
                run.update(outcome="abandoned", reason=f"repeated the same action {same_count} times without progress")
                break
    except Exception as e:  # browser crash, unreachable site, storage failure
        log.exception("[%s] run failed", persona["id"])
        run.update(outcome="error", reason=f"{type(e).__name__}: {e}"[:300])
    finally:
        if ctx:
            try:
                await ctx.close()
            except Exception:
                pass

    return {
        "persona": persona["id"], "journey": journey["id"], **run,
        "steps": sum(e["action"] != "arrived" for e in events),
        "duration_s": round(time.time() - started, 1), "events": events,
        "a11y": json.loads(json.dumps(a11y_results)),
    }
