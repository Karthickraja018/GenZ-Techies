"""Deciders: given persona + journey + page state + history, return the next action as JSON.

GeminiDecider calls the Gemini REST API (stdlib only). MockDecider is a deterministic
heuristic so the whole loop is testable offline and without an API key.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

from .observer import compact

SYSTEM = """You are simulating a real person using a website, to find usability problems.
Act ONLY as the persona described. Choose exactly ONE next action.
Allowed actions: click, type, scroll, select, navigate, wait, finish, report_blocker.
- click/type/select need "target" = the numeric element id from the list. type/select/navigate need "value".
- Use "finish" only when the goal is clearly achieved. Use "report_blocker" if you are stuck, confused,
  or would give up as this persona, and say why in "reason".
- Be honest about confusion: if a label or message is unclear to this persona, say so in "reason".
- If a history entry shows "no_visible_change": true, that click did nothing you could see. Do not repeat it more than
  once; say in friction_note that there was no feedback, then try another route (e.g. a link in the header).
- Do NOT be uniformly confident. Rate how clear the thing you are interacting with is for THIS persona.
  "clarity" is 1-5 (1 = baffling, 5 = obvious). If a label, button text, message or step is vague, jargon,
  too small, low contrast, or repeats information you already gave, clarity must be 3 or lower and
  "friction_note" must say exactly what was confusing and what you expected instead. Otherwise leave friction_note "".
Reply with JSON only: {"action":..., "target":..., "value":..., "reason":..., "expected_result":..., "confidence":0-1, "clarity":1-5, "friction_note":"..."}"""


_last_call = [0.0]


def gemini_json(system: str, prompt: str, model=None, api_key=None, temperature=0.2):
    """One Gemini call that must return JSON. Used by the decider and the findings enrichment."""
    model = model or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    api_key = api_key or os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    if model.startswith("gemma"):
        # Gemma: no system-instruction / JSON-mode support, so inline the instructions and parse JSON from the text.
        body = {
            "contents": [{"role": "user", "parts": [{"text": system + "\n\n" + prompt + "\n\nRespond with a single JSON object only."}]}],
            "generationConfig": {"temperature": temperature},
        }
    else:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": temperature},
        }
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
    )
    # Free-tier friendly: space calls out, and retry rate-limit / overload errors with backoff.
    min_gap = float(os.environ.get("GEMINI_MIN_INTERVAL", "6.5"))
    for attempt in range(5):
        wait = min_gap - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.load(resp)
            parts = data["candidates"][0]["content"]["parts"]
            text = [p["text"] for p in parts if "text" in p and not p.get("thought")][-1].strip()
            text = text[text.find("{"):] if "{" in text else text  # skip any prose / code fence before the JSON
            obj, _ = json.JSONDecoder().raw_decode(text)  # tolerate trailing extra JSON/text
            if isinstance(obj, list) and obj:
                obj = obj[0]
            return obj
        except urllib.error.HTTPError as e:
            full = e.read().decode()
            msg = full[:200]
            if e.code in (429, 500, 503) and attempt < 4 and "PerDay" not in full:  # daily quota: retrying is pointless
                time.sleep(15 * (attempt + 1))
                continue
            raise RuntimeError(f"Gemini HTTP {e.code}: {msg}")


class GeminiDecider:
    def __init__(self, model=None, api_key=None):
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not set")

    def decide(self, persona, journey, state, history):
        prompt = (
            f"PERSONA:\n{json.dumps({k: persona[k] for k in ('name', 'goal_style', 'experience_level', 'behavior', 'preferences', 'constraints')}, indent=1)}\n\n"
            f"GOAL: {journey['goal']}\nTEST DATA you may use: {json.dumps(journey['test_data'])}\n\n"
            f"RECENT HISTORY:\n{json.dumps(history[-6:], indent=1)}\n\n"
            f"CURRENT PAGE:\n{compact(state)}\n"
        )
        return gemini_json(SYSTEM, prompt, model=self.model, api_key=self.api_key, temperature=0.4)


class MockDecider:
    """Rule-based stand-in. Fills empty fields from test data, then clicks the next obvious control."""

    FIELD_RULES = [  # (regex on element name, test-data key)
        (r"name", "name"), (r"contact|mail", "email"), (r"secret|pass", "password"),
        (r"card", "card"), (r"mm/yy|expir", "expiry"), (r"address", "address"),
        (r"city", "city"), (r"zip|postal", "zip"),
    ]
    CLICK_ORDER = ["proceed", "ok", "next", "continue", "+", "add", "bag", "go"]

    def decide(self, persona, journey, state, history):
        url = state["url"]
        els = state["elements"]

        # 1. fill empty inputs
        for e in els:
            if e["tag"] == "input" and not e["filled"]:
                label = (e["name"] or e["placeholder"] or "").lower()
                for pat, key in self.FIELD_RULES:
                    if re.search(pat, label) and key in journey["test_data"]:
                        return {"action": "type", "target": e["id"], "value": journey["test_data"][key],
                                "reason": f"Fill the field '{e['name']}'", "expected_result": "Field filled", "confidence": 0.8}

        # 2. shop navigation by page
        if "product.html" in url:
            added = any(h["action"] == "click" and h.get("target_name") == "+" and h["result"] == "ok" for h in history)
            want = "bag" if added else "+"
            for e in els:
                if (e["name"] or "").lower().startswith(want):
                    return self._click(e, "Add the item, then open the bag" if not added else "Open the bag")
        if url.rstrip("/").endswith("index.html") or url.endswith("/"):
            if journey["id"] == "buy":
                for e in els:
                    if (e["name"] or "").lower() == "go":
                        return self._click(e, "Open the first product")

        # 3. click the next obvious forward control
        for word in self.CLICK_ORDER:
            for e in els:
                if (e["name"] or "").strip().lower() == word and e["tag"] in ("button", "a"):
                    return self._click(e, f"Press '{e['name']}' to move forward")
        return {"action": "report_blocker", "reason": "No obvious next action", "expected_result": "", "confidence": 0.3}

    @staticmethod
    def _click(e, reason):
        return {"action": "click", "target": e["id"], "reason": reason,
                "expected_result": "Page moves forward", "confidence": 0.7}
