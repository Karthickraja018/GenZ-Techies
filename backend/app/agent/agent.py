"""The controlled loop: observe -> screenshot -> decide -> validate -> execute -> verify.

Playwright executes, the decider only proposes. Every step becomes an event with the screenshot the
persona saw (`screenshot`) and, where the action ran, the screen it produced (`screenshot_after`).
Personas change real browser behaviour (zoom, keyboard-only) and limits, not just the prompt.

Each action is timed (`t_start`, `t_end`, epoch ms). After a click the page is watched for a visible
change for FEEDBACK_MS; `feedback_ms` is when it came, or None if nothing changed in that window.
Network, console and navigation events are recorded alongside (see network.py).

Outcomes: completed | abandoned | blocked (persona results) and error (our failure, never a UX finding).
"""
import asyncio
import logging
import os
import time
from typing import Awaitable, Callable
from urllib.parse import urlsplit

from playwright.async_api import Browser, Page

from .. import security
from ..behaviour.observations import page_of
from ..llm.ledger import BudgetExceeded
from .actions import NEEDS_TARGET, validate
from .network import Recorder
from .audit import audit_page
from .observer import locate, observe

log = logging.getLogger("agent")

FOCUS_JS = """() => { const e = document.activeElement; if (!e || e === document.body) return null;
  const s = getComputedStyle(e);
  const outline = s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0;
  const shadow = s.boxShadow && s.boxShadow !== 'none';
  return {visible: !!(outline || shadow), tag: e.tagName.toLowerCase(), name: (e.innerText || e.placeholder || '').slice(0, 40)}; }"""

# Keyboard users reach a control by pressing Tab. Past this many presses the control counts as unreachable.
MAX_TABS = 80
TAB_STOPS_JS = "() => document.querySelectorAll('a[href],button,input,select,textarea,summary,[tabindex]').length"
FOCUSED_JS = """id => { let a = document.activeElement;
  while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
  return !!a && a.getAttribute('data-pp-id') === id; }"""
FOCUS_SIGNATURE_JS = """() => { let a = document.activeElement;
  while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
  return a ? a.tagName + '#' + (a.getAttribute('data-pp-id') || '') + ':' + (a.innerText || a.value || '').slice(0, 20) : ''; }"""

SIGNATURE_JS = "() => location.href + '|' + (document.body ? document.body.innerText.slice(0, 4000) : '')"

CONTROL_JS = """el => ({disabled: !!(el.disabled || el.getAttribute('aria-disabled') === 'true'),
  busy: el.getAttribute('aria-busy') === 'true' || !!el.closest('[aria-busy=true]'),
  text: (el.innerText || el.value || '').trim().slice(0, 40)})"""

MAX_BAD_DECISIONS = 3
MAX_FALSE_FINISHES = 2


class _LeftSite(Exception):
    """Raised inside run_persona when the first page already belongs to another host."""


class KeyboardUnreachable(Exception):
    """A keyboard-only participant could not move focus to the control. That is a finding about the site."""

    def __init__(self, message: str, presses: int):
        super().__init__(message)
        self.presses = presses


async def _focus_signature(page: Page) -> str:
    out = []
    for frame in page.frames[:4]:
        try:
            out.append(await frame.evaluate(FOCUS_SIGNATURE_JS))
        except Exception:
            out.append("")
    return "|".join(out)


async def _tab_to(page: Page, frame, target: int, element: dict) -> dict:
    """Move focus to the control the way a keyboard user does, with Tab. Returns what happened on the way.
    Raises KeyboardUnreachable when the control cannot take focus, focus gets stuck, or it is never reached."""
    if not element.get("focusable"):
        raise KeyboardUnreachable("not reachable with the keyboard: this control is not a link, button, field or "
                                  "tab stop, so Tab never lands on it", 0)

    async def focused() -> bool:
        return await frame.evaluate(FOCUSED_JS, str(target))

    if await focused():
        return {"tab_presses": 0}
    stops = await page.main_frame.evaluate(TAB_STOPS_JS)
    last, same, limit = None, 0, min(MAX_TABS, stops + 3)
    for presses in range(1, limit + 1):
        await page.keyboard.press("Tab")
        if await focused():
            return {"tab_presses": presses}
        signature = await _focus_signature(page)
        same = same + 1 if signature == last else 0
        last = signature
        if same >= 3:
            raise KeyboardUnreachable(f"keyboard trap: focus stopped moving after {presses} Tab presses", presses)
    raise KeyboardUnreachable(f"not reachable with the keyboard: {limit} Tab presses never reached this control", limit)


def _timeout_ms() -> int:
    return int(os.environ.get("STEP_TIMEOUT_MS", "8000"))


def _total_timeout_s() -> int:
    return int(os.environ.get("PERSONA_TIMEOUT_S", "600"))  # includes time spent waiting on the LLM


def feedback_ms() -> int:
    return int(os.environ.get("FEEDBACK_WINDOW_MS", "1200"))


def _now_ms() -> int:
    return int(time.time() * 1000)


async def unmet_conditions(page: Page, success: dict, *, stop_early: bool = True) -> list[str]:
    """The success rules this page does not meet ([] means the goal is reached). Rules are checked in a fixed order;
    with stop_early the first unmet rule ends the check. An error (navigation in progress, invalid selector) counts
    as unmet."""
    rules = [
        ("url_contains", lambda: success["url_contains"] in page.url),
        ("js", lambda: page.evaluate(success["js"])),
        ("text_contains", lambda: _contains_text(page, success["text_contains"])),
        ("selector", lambda: _has_selector(page, success["selector"])),
    ]
    unmet = []
    for name, check in rules:
        if name != "url_contains" and not success.get(name):
            continue
        try:
            result = check()
            ok = bool(await result) if asyncio.iscoroutine(result) else bool(result)
        except Exception:
            ok = False
        if not ok:
            unmet.append(name)
            if stop_early:
                break
    return unmet


async def _contains_text(page: Page, text: str) -> bool:
    return text in await page.locator("body").inner_text()


async def _has_selector(page: Page, selector: str) -> bool:
    return bool(await page.locator(selector).count())


async def _reached_goal(page: Page, journey: dict) -> bool:
    return not await unmet_conditions(page, journey["success"])


async def _signature(page: Page) -> str | None:
    try:
        return await page.evaluate(SIGNATURE_JS)
    except Exception:  # the page is navigating: that is a change
        return None


async def _watch_feedback(page: Page, before: str | None, started_ms: int) -> int | None:
    """Milliseconds from the start of the action until the page visibly changed, or None."""
    deadline = started_ms + feedback_ms()
    while _now_ms() < deadline:
        now = await _signature(page)
        if now != before:
            return _now_ms() - started_ms
        await page.wait_for_timeout(100)
    return None


async def _execute(page: Page, persona: dict, action: dict, base_url: str, state: dict) -> dict:
    """Run one validated action. Returns extra info (focus, feedback timing, control state) for the event.
    A keyboard-only participant reaches controls with Tab and operates them with keys, like a real keyboard user."""
    extra, kind, timeout = {}, action["action"], _timeout_ms()
    loc = frame = element = None
    if kind in NEEDS_TARGET:
        loc, frame = locate(page, state, action["target"])
        element = next(e for e in state["elements"] if e["id"] == action["target"])
    keyboard = persona["browser"]["keyboard_only"] and loc is not None
    if keyboard:
        extra.update(await _tab_to(page, frame, action["target"], element))
    before = await _signature(page) if kind == "click" else None
    started = _now_ms()
    if kind == "click":
        if keyboard:
            extra["focus"] = await frame.evaluate(FOCUS_JS)  # does a keyboard user see where they are?
            toggles = element.get("type") in ("checkbox", "radio") or element.get("role") in ("checkbox", "switch")
            await page.keyboard.press("Space" if toggles else "Enter")
        else:
            await loc.click(timeout=timeout)
        extra["feedback_ms"] = await _watch_feedback(page, before, started)
        extra["feedback_window_ms"] = feedback_ms()
        try:  # did the control show that something is in progress?
            extra["control_after"] = await loc.evaluate(CONTROL_JS, timeout=500)
        except Exception:
            extra["control_after"] = None  # gone: the page moved on
    elif kind == "type":
        if keyboard:
            extra["focus"] = await frame.evaluate(FOCUS_JS)
            await page.keyboard.press("Control+A")  # replace what is there, as typing over a selection does
            await page.keyboard.type(action["value"])
        else:
            await loc.fill(action["value"], timeout=timeout)
    elif kind == "select":
        await loc.select_option(action["value"], timeout=timeout)
    elif kind == "scroll":
        await page.mouse.wheel(0, 600)
    elif kind == "navigate":
        await page.goto(f"{base_url}/{action['value'].lstrip('/')}", timeout=timeout)
    elif kind == "wait":
        await page.wait_for_timeout(500)
    if kind != "click":
        await page.wait_for_timeout(250)  # let any navigation triggered by the action begin
    await page.wait_for_load_state("domcontentloaded", timeout=timeout)
    return extra


async def run_persona(browser: Browser, persona: dict, journey: dict, decider, base_url: str,
                      save_shot: Callable[[str, bytes], Awaitable[None]],
                      on_step: Callable[[dict], Awaitable[None]], *, options: dict | None = None) -> dict:
    """Run one persona. Never raises for page, LLM or decision failures: the result says what happened.

    options: headers (extra HTTP headers), guard (async url -> bool; blocked requests are aborted),
    should_stop (async () -> bool, checked before every step), allowed_hosts (host names the participant may stay
    on; the session ends as soon as a page on another host is reached, before anything is read or typed there).
    """
    opts = options or {}
    events, history = [], []
    run = {"outcome": "abandoned", "reason": "step limit reached"}
    started = time.time()
    ctx = None
    recorder = Recorder(persona["id"])
    max_steps = min(persona["limits"]["max_steps"], journey.get("max_steps") or 60)

    async def shot(name: str) -> tuple[str | None, bytes | None]:
        """A busy page can miss one screenshot deadline: try twice, then go on without the picture. A missing
        screenshot costs evidence, not the participant's whole session."""
        for attempt in (1, 2):
            try:
                data = await page.screenshot(type="jpeg", quality=70)
                await save_shot(f"{name}.jpg", data)
                return f"{name}.jpg", data
            except Exception as e:
                log.warning("[%s] screenshot %s failed (attempt %d): %s", persona["id"], name, attempt,
                            (str(e).splitlines() or [type(e).__name__])[0])
                if attempt == 1:
                    await asyncio.sleep(0.5)
        return None, None

    async def record(ev: dict):
        events.append(ev)
        await on_step(ev)

    async def arrived(step: int):
        """The goal page, so replay ends on what the persona finally saw."""
        name, _ = await shot(f"step_{step:02d}_final")
        await record({"step": step, "persona": persona["id"], "url": page.url, "action": "arrived",
                      "result": "ok", "screenshot": name, "at": _now_ms()})

    try:
        viewport = persona["browser"].get("viewport") or {"width": 1100, "height": 750}
        # Isolated per persona; a service worker could answer requests the filters never see. Browser zoom shrinks
        # the page in CSS pixels (so it reflows and media queries change) while the screen keeps its size.
        zoom = persona["browser"]["zoom"]
        ctx = await browser.new_context(
            viewport={"width": max(200, round(viewport["width"] / zoom)),
                      "height": max(200, round(viewport["height"] / zoom))},
            device_scale_factor=zoom, service_workers="block")
        allowed = opts.get("allowed_hosts")

        def off_site() -> str | None:
            """The host the participant is on when that is outside the tested site."""
            if allowed and not security.within_site(page.url, allowed):
                return urlsplit(page.url).hostname or page.url[:60]
            return None

        if opts.get("headers"):
            await ctx.set_extra_http_headers(opts["headers"])
        if opts.get("guard"):
            guard = opts["guard"]

            async def vet(route):
                if await guard(route.request.url):
                    await route.continue_()
                else:
                    await route.abort("blockedbyclient")
            await ctx.route("**/*", vet)
        page = await ctx.new_page()
        recorder.attach(page)
        await page.goto(f"{base_url}/{journey['start_path']}", timeout=30_000)
        if host := off_site():  # the start page itself sent the participant elsewhere
            raise _LeftSite(host)

        last_sig, same_count, bad, false_finish = None, 0, 0, 0
        last_seen_url, look_again = None, False
        audited: set[str] = set()  # pages whose accessibility evidence was collected for this participant
        for step in range(1, max_steps + 1):
            if opts.get("should_stop") and await opts["should_stop"]():
                run.update(outcome="error", reason="run cancelled")
                break
            if time.time() - started > _total_timeout_s():
                run.update(outcome="error", reason="persona time limit exceeded (includes waiting for the LLM)")
                break
            if step > 1 and await _reached_goal(page, journey):  # e.g. a delayed navigation finished meanwhile
                await arrived(step)
                run.update(outcome="completed", reason="goal page reached")
                break
            recorder.step = step
            state = await observe(page)
            audit = None
            if page_of(state["url"]) not in audited:  # first look at this page: rule checks and a Tab walk as evidence
                audited.add(page_of(state["url"]))
                audit = await audit_page(page, state)
                if audit:
                    state = await observe(page)  # the walk moved focus; the decision starts from a fresh look
            name, image = await shot(f"step_{step:02d}")
            ev = {"step": step, "url": state["url"], "errors_visible": state["errors"], "persona": persona["id"],
                  "screenshot": name, "at": _now_ms()}
            if audit:
                ev["a11y"] = audit

            # selective vision: only when the page is new, shows an error, or the last click seemed to do nothing
            send_image = state["url"] != last_seen_url or bool(state["errors"]) or look_again
            last_seen_url = state["url"]
            try:
                raw, meta = await decider.decide(persona, journey, state, history, image if send_image else None)
                action = validate(raw, state)
            except BudgetExceeded as e:  # the run's token budget: stop here, keep what was recorded
                ev.update(action="invalid_decision", result=f"decider error: {e}")
                await record(ev)
                run.update(outcome="error", reason=str(e))
                break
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
                friction_note=action["friction_note"], clarity=action["clarity"], llm=meta,
                saw_image=meta.get("image", "sent" if send_image else "none") == "sent",
                screen_note=action["screen_note"],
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

            # a slow page can move on while the model is deciding: the choice was for a screen that is gone,
            # so pressing it would report our own delay as a broken control
            if action["action"] in NEEDS_TARGET and page.url != state["url"]:
                ev["result"] = "stale: the page changed while the participant was deciding"
                await record(ev)
                history.append({"action": action["action"], "target_name": ev["target_name"],
                                "result": "skipped: the page had already changed"})
                continue

            if target_el and target_el.get("mouse_only"):  # a click handler on something that is no link, button or tab stop
                ev["mouse_only_control"] = True
            ev["t_start"] = _now_ms()
            recorder.begin(step)
            try:
                ev.update(await _execute(page, persona, action, base_url, state))
                ev["result"] = "ok"
            except Exception as e:  # dead end / unclickable: record as evidence
                ev["result"] = f"failed: {(str(e).splitlines() or [type(e).__name__])[0]}"
                if isinstance(e, KeyboardUnreachable):
                    ev.update(keyboard="unreachable", tab_presses=e.presses)
            finally:
                recorder.end()
            ev["t_end"] = _now_ms()
            ev["ms"] = ev["t_end"] - ev["t_start"]

            if host := off_site():  # a link led away from the tested site: stop before reading or typing anything
                ev["left_site"] = host
                await record(ev)
                run.update(outcome="abandoned", reason=f"left the tested site for {host}")
                break

            # verify: did anything change?
            after = await observe(page)
            ev["url_after"] = after["url"]
            ev["new_errors"] = [m for m in after["errors"] if m not in state["errors"]]
            if ev["new_errors"]:  # which fields were empty at the time
                ev["empty_fields"] = [e["name"] for e in after["elements"]
                                      if e["tag"] in ("input", "textarea", "select") and not e["filled"]][:8]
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
    except _LeftSite as e:
        run.update(outcome="abandoned", reason=f"the start page sent the participant to {e}, outside the tested site")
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
        **recorder.result(),
    }
