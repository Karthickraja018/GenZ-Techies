"""Test doubles for the LLM, so tests run offline and repeatably. The product itself has no scripted mode.

ScriptedUser stands in for the model that chooses each action. FakeLLM stands in for the model that writes
findings and groups them: it builds a valid reply from the prompt it is given.
"""
import json
import re

from app import aggregate
from app.findings import engine
from app.llm.base import Lane
from app.llm.gateway import Meta


class ScriptedUser:
    """Fills empty fields from the journey's test data, then presses the next obvious control."""

    FIELD_RULES = [  # (regex on element name, test-data key)
        (r"name", "name"), (r"contact|mail", "email"), (r"secret|pass", "password"),
        (r"card", "card"), (r"mm/yy|expir", "expiry"), (r"address", "address"),
        (r"city", "city"), (r"zip|postal", "zip"),
    ]
    CLICK_ORDER = ["proceed", "ok", "next", "continue", "+", "add", "bag", "go",
                   "create account", "continue to checkout", "continue to payment", "place order"]  # v2 labels
    ADD_NAMES = ("+", "add to bag")

    async def decide(self, persona, journey, state, history, image: bytes | None = None):
        return self.choose(journey, state, history), {"lane": "fake"}

    def choose(self, journey, state, history) -> dict:
        url = state["url"]
        els = state["elements"]
        for e in els:  # 1. fill empty inputs
            if e["tag"] == "input" and not e["filled"]:
                label = (e["name"] or e["placeholder"] or "").lower()
                for pat, key in self.FIELD_RULES:
                    if re.search(pat, label) and key in journey["test_data"]:
                        return {"action": "type", "target": e["id"], "value": journey["test_data"][key],
                                "reason": f"Fill the field '{e['name']}'"}
        if "product.html" in url:  # 2. shop navigation by page
            added = any(h["action"] == "click" and (h.get("target_name") or "").lower() in self.ADD_NAMES
                        and h["result"] == "ok" for h in history)
            want = ("bag",) if added else self.ADD_NAMES
            for e in els:
                if (e["name"] or "").lower().startswith(want):
                    return self._click(e)
        if (url.rstrip("/").endswith("index.html") or url.endswith("/")) and journey["id"] == "buy":
            for e in els:
                name = (e["name"] or "").lower()
                if name == "go" or name.startswith("view "):
                    return self._click(e)
        for word in self.CLICK_ORDER:  # 3. the next obvious forward control
            for e in els:
                if (e["name"] or "").strip().lower() == word and e["tag"] in ("button", "a"):
                    return self._click(e)
        if not history or history[-1]["action"] != "wait":  # e.g. "Placing your order...": look again first
            return {"action": "wait", "reason": "Nothing to press; wait for the page"}
        return {"action": "report_blocker", "reason": "No obvious next action"}

    @staticmethod
    def _click(e):
        return {"action": "click", "target": e["id"], "reason": f"Press '{e['name']}' to move forward"}


def steps_in(prompt: str) -> list[dict]:
    return [json.loads(line) for line in prompt.splitlines() if line.startswith('{"step"')]


def finding(title: str, steps: list[int], **fields) -> dict:
    return {"title": title, "category": "friction", "severity": "high", "priority": 70, "element": "OK",
            "severity_rationale": "fake rationale", "observed": f"observed: {title}", "explanation": "fake explanation",
            "suggested_fix": "fake fix", "business_impact_note": "Hypothesis: fake.", "steps": steps, **fields}


class FakeLLM:
    """Reports one finding for the first step of each session and one for the last, then merges equal titles.

    `vision=True` makes it look like a model that sees screenshots (so findings get checked); titles in `drop`
    are rejected by that check.
    """

    def __init__(self, vision: bool = False):
        self.calls: list[tuple[type, str, dict]] = []  # (schema, prompt, options)
        self.skip: set[str] = set()  # titles not to report, e.g. because the "fix" removed them
        self.drop: set[str] = set()
        self.vision = vision

    async def aclose(self):
        pass

    def available(self, role):
        return [Lane("fake", "gemini", "fake-model", "NO_KEY", vision=self.vision)]

    def prompts(self, schema) -> list[str]:
        return [prompt for s, prompt, _ in self.calls if s is schema]

    async def complete(self, role, schema, system, prompt, *, check=None, **options):
        self.calls.append((schema, prompt, options))
        reply = schema.model_validate(self.reply(schema, prompt))
        if check:
            check(reply)
        return reply, Meta("fake", "fake-model", 10, 1, images=len(options.get("images") or ()))

    def reply(self, schema, prompt) -> dict:
        if schema is engine.Analysis:
            steps = steps_in(prompt)
            earlier = re.findall(r"^(E\d+): \[[^\]]*\] (.*)$", prompt, re.M)
            found = []
            for step in {s["step"]: s for s in (steps[0], steps[-1])}.values():
                title = f"Problem on {step['page']}"
                same = next((ref for ref, text in earlier if text == title or text.startswith(title + ".")), None)
                if title not in self.skip and all(f["title"] != title for f in found):
                    found.append(finding(title, [step["step"]], same_as=same))
            return {"findings": found}
        if schema is engine.Consolidation:
            groups: dict[str, list[dict]] = {}
            for item in json.loads(prompt):
                groups.setdefault(item["title"], []).append(item)
            return {"findings": [{"ids": [i["id"] for i in g], "lead": g[0]["id"], "title": title, "severity": "high",
                                  "priority": 70, "severity_rationale": "fake merge"} for title, g in groups.items()]}
        if schema is aggregate.ClusterReply:
            ids = [i["id"] for i in json.loads(prompt)]
            groups = [ids[:2]] + [[i] for i in ids[2:]]  # one group of two, the rest alone
            return {"clusters": [{"finding_ids": g, "title": f"Cluster of {', '.join(g)}", "priority": 80 - n,
                                  "root_cause_hypothesis": "Hypothesis: slow API.",
                                  "recommendation": "Disable the button."} for n, g in enumerate(groups)]}
        if schema is engine.Verdict:
            seen = json.loads(prompt.removeprefix("FINDING: "))
            dropped = seen["title"] in self.drop or f"{seen['title']}@{seen['participant']}" in self.drop
            return {"verdict": "drop" if dropped else "keep", "reason": f"fake check of {seen['participant']}"}
        raise AssertionError(f"unexpected request for {schema.__name__}")
