"""Context engineering for decisions: what goes into each decision prompt, and in which order.

- **Stable prefix first.** Persona, profile details, briefing, goal and test data do not change during a session,
  so they lead the prompt (after the fixed system prompt). Providers that cache prompt prefixes (Gemini implicit
  caching, Groq prompt caching) can then reuse them on every step.
- **Rolling memory.** The last RECENT steps are sent in full; earlier ones become one summary line built from the
  recorded steps, with no extra LLM call.
- **Screen notes.** When a vision model sees a screenshot it also writes a neutral note about the screen. The next
  time any participant with the same zoom and viewport is on the same screen, the note is sent instead of the image.
- Compact JSON everywhere: indentation costs tokens and tells the model nothing.
"""
import hashlib
import json

from ..behaviour.context import prompt_block as history_block
from ..behaviour.observations import page_of
from ..knowledge import prompt_block as briefing_block
from .observer import compact

RECENT = 3
PERSONA_KEYS = ("name", "goal_style", "experience_level", "behavior", "preferences", "constraints")
TEXT_LIMIT = 160


def _json(value) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def twin_block(persona: dict) -> str:
    twin = persona.get("twin")
    if not twin:
        return ""
    facts = {"patience_0_to_100": twin["patience"], "abilities": twin["abilities"],
             "secondary_goals": twin["secondary_goals"]}
    return f"PROFILE DETAILS: {_json(facts)}\n\n"


def prefix(persona: dict, journey: dict) -> str:
    """The part of the prompt that is identical on every step of one participant's session."""
    return (f"PERSONA: {_json({k: persona[k] for k in PERSONA_KEYS if k in persona})}\n\n"
            f"{twin_block(persona)}{briefing_block(persona.get('briefing'))}"
            f"GOAL: {journey['goal']}\nTEST DATA you may use: {_json(journey.get('test_data') or {})}\n\n")


def _brief(entry: dict) -> dict:
    out = {}
    for key, value in entry.items():
        if value in (None, "", [], False):
            continue
        out[key] = value[:TEXT_LIMIT] if isinstance(value, str) else value
    return out


def summary(older: list[dict]) -> str:
    """One line about the steps that are no longer sent in full."""
    if not older:
        return ""
    pages = list(dict.fromkeys(h["page"] for h in older if h.get("page")))
    filled = list(dict.fromkeys(h["target_name"] for h in older if h.get("action") == "type" and h.get("target_name")))
    failed = sum(h.get("result") == "failed" for h in older)
    silent = sum(bool(h.get("no_visible_change")) for h in older)
    parts = [f"{len(older)} earlier steps"]
    if pages:
        parts.append("pages: " + " > ".join(pages))
    if filled:
        parts.append("fields filled: " + ", ".join(filled))
    if failed:
        parts.append(f"{failed} failed")
    if silent:
        parts.append(f"{silent} clicks with no visible change")
    return "EARLIER IN THIS SESSION: " + "; ".join(parts) + "\n"


def tail(persona: dict, state: dict, history: list[dict], note: str | None) -> str:
    """The part that changes on every step: remembered history for this page, recent steps, the screen."""
    recent, older = history[-RECENT:], history[:-RECENT]
    screen = (f"SCREEN NOTE (written by the model from an earlier screenshot of this same screen; no image is "
              f"attached this time): {note}\n") if note else ""
    return (f"{history_block(persona.get('history_context'), page_of(state['url']))}"
            f"{summary(older)}"
            f"RECENT HISTORY:\n{_json([_brief(h) for h in recent])}\n\n"
            f"CURRENT PAGE:\n{compact(state)}\n{screen}")


def screen_key(persona: dict, state: dict) -> str:
    """Same page, same controls and messages, same zoom and window: the same screen."""
    browser = persona.get("browser") or {}
    seen = [page_of(state["url"]), sorted(e.get("name") or "" for e in state["elements"]), sorted(state["errors"]),
            browser.get("zoom", 1.0), browser.get("viewport")]
    return hashlib.sha256(_json(seen).encode()).hexdigest()[:16]
