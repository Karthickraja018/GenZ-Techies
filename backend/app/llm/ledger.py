"""Token ledger: what one run spent on the LLM, and how much it may still spend.

The pipeline opens a ledger for each run (`use`); the gateway writes every call to the current one. Spending
thresholds are fractions of the run budget (`RUN_TOKEN_BUDGET`):

- below IMAGES_UNTIL, decisions may send screenshots;
- below DECIDE_UNTIL, participants may keep deciding; above it they stop with "token budget reached";
- below EXTRAS_UNTIL, findings may use a second analysis and the screenshot check.

The first analysis, merging and grouping are never refused: a run always gets its findings. The remainder of
the budget is held back for them.
"""
import contextlib
import contextvars
import os
import time
from collections import defaultdict

IMAGES_UNTIL = 0.6
DECIDE_UNTIL = 0.75
EXTRAS_UNTIL = 0.85
DEFAULT_BUDGET = 400_000
MAX_ENTRIES = 600

_current: contextvars.ContextVar["TokenLedger | None"] = contextvars.ContextVar("ledger", default=None)


class BudgetExceeded(RuntimeError):
    """The run has spent its decision allowance."""


def budget_from_env() -> int:
    try:
        return max(10_000, int(os.environ.get("RUN_TOKEN_BUDGET", DEFAULT_BUDGET)))
    except ValueError:
        return DEFAULT_BUDGET


class TokenLedger:
    def __init__(self, budget: int | None = None, kind: str = "run"):
        self.budget = budget or budget_from_env()
        self.kind, self.started = kind, time.time()
        self.entries: list[dict] = []
        self.spent = 0
        self.notes: dict[str, dict] = {}  # screen notes written by the model, by screen signature
        self.counters: dict[str, int] = defaultdict(int)  # e.g. images_skipped, notes_reused

    def add(self, task: str, lane: str, model: str, *, tokens=None, input=None, output=None, cached=None,
            images=0, ms=0, error=None):
        spent = tokens or ((input or 0) + (output or 0))
        self.spent += spent or 0
        if len(self.entries) < MAX_ENTRIES:
            self.entries.append({"task": task, "lane": lane, "model": model, "tokens": spent, "input": input,
                                 "output": output, "cached": cached, "images": images, "ms": ms, "error": error,
                                 "at": time.time()})

    @property
    def share(self) -> float:
        return self.spent / self.budget

    def images_allowed(self) -> bool:
        return self.share < IMAGES_UNTIL

    def decide_allowed(self) -> bool:
        return self.share < DECIDE_UNTIL

    def extras_allowed(self) -> bool:
        return self.share < EXTRAS_UNTIL

    def summary(self) -> dict:
        by_task: dict[str, dict] = {}
        for e in self.entries:
            t = by_task.setdefault(e["task"], {"calls": 0, "failed": 0, "tokens": 0, "cached": 0, "images": 0})
            t["calls"] += 1
            t["failed"] += bool(e["error"])
            t["tokens"] += e["tokens"] or 0
            t["cached"] += e["cached"] or 0
            t["images"] += e["images"]
        return {"kind": self.kind, "started_at": self.started, "finished_at": time.time(), "budget": self.budget,
                "spent": self.spent, "share": round(self.share, 3), "by_task": by_task,
                "calls": len(self.entries), "failed": sum(bool(e["error"]) for e in self.entries),
                "cached": sum(e["cached"] or 0 for e in self.entries),
                "counters": dict(self.counters), "screen_notes": len(self.notes)}


def current() -> TokenLedger | None:
    return _current.get()


@contextlib.contextmanager
def use(ledger: TokenLedger):
    """Make `ledger` the current one for this task and the tasks it starts."""
    token = _current.set(ledger)
    try:
        yield ledger
    finally:
        _current.reset(token)


async def save(store, run_id: str, ledger: TokenLedger, notes: dict | None = None):
    """Append this ledger's summary to the run's usage record (a run may be re-analysed later)."""
    record = await store.get_record("llm_usage", run_id) or {"id": run_id, "created_at": time.time(), "sessions": []}
    record["sessions"] = [*record["sessions"], {**ledger.summary(), "entries": ledger.entries}][-5:]
    if notes is not None:
        record["screen_notes"] = notes
    await store.save_record("llm_usage", record)
