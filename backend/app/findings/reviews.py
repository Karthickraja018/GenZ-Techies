"""Review decisions are never overwritten: each one is appended to the finding's history."""


def history(review: dict | None) -> list[dict]:
    """All decisions, oldest first. A review saved before history existed counts as one entry."""
    if not review:
        return []
    return review.get("history") or [{k: v for k, v in review.items() if k != "history"}]


def append(previous: dict | None, entry: dict) -> dict:
    """The record to store: the latest decision at the top level, plus the full history."""
    return {**entry, "history": history(previous) + [entry]}
