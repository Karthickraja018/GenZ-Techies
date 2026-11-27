"""Compare two sessions run with the same twins. Differences describe simulations only."""
from ..store import Store
from .metrics import RATIOS

NOTE = ("Simulated sessions. LLM decisions vary between runs, so one difference does not show that the "
        "application or the twin improved.")


async def compare(store: Store, a: dict, b: dict) -> dict:
    warnings = [f"{label} differs: {a['request'].get(key)} vs {b['request'].get(key)}"
                for key, label in (("journey", "journey"), ("decider", "decider"), ("version", "shop version"))
                if a["request"].get(key) != b["request"].get(key)]
    ta, tb = ((run["request"].get("target") or {}).get("base_url", "built-in demo shop") for run in (a, b))
    if ta != tb:
        warnings.append(f"target differs: {ta} vs {tb}")
    ja, jb = ((run["request"].get("journey_snapshot") or {}).get("version", 1) for run in (a, b))
    if ja != jb:
        warnings.append(f"journey definition differs: version {ja} vs {jb}")
    for pid in sorted(set(a["request"].get("twin_snapshots") or {}) & set(b["request"].get("twin_snapshots") or {})):
        va, vb = (run["request"]["twin_snapshots"][pid]["persona"]["twin"]["version"] for run in (a, b))
        if va != vb:
            warnings.append(f"twin {pid} profile differs: version {va} vs {vb}")
    sa, sb = ({s["persona"]: s for s in run["summary"]} for run in (a, b))
    shared = sorted(set(sa) & set(sb))
    if set(sa) != set(sb):
        warnings.append("the runs did not use the same personas; only shared ones are compared")

    twins = []
    for pid in shared:
        rows = {r["run_id"]: r for r in await store.list_twin_metrics(pid)}
        observations = await store.list_observations(pid)
        sides = {}
        for label, run in (("a", a), ("b", b)):
            row = rows.get(run["id"])
            snapshot = (run["request"].get("twin_snapshots") or {}).get(pid)
            context = snapshot and snapshot["context"]
            sides[label] = {
                "outcome": (sa if label == "a" else sb)[pid]["outcome"],
                "metrics": row and row["metrics"],
                "twin_version": snapshot and snapshot["persona"]["twin"]["version"],
                "history_patterns_applied": len(context["patterns"]) if context else 0,
                "accepted_observations": [o["id"] for o in observations
                                          if o["run_id"] == run["id"] and o["validation_status"] == "accepted"],
            }
        delta = {}
        for name in (*RATIOS, "interaction_count"):
            values = [s["metrics"][name] if s["metrics"] else None for s in sides.values()]
            delta[name] = round(values[1] - values[0], 4) if None not in values else None
        twins.append({"persona": pid, **sides, "delta": delta})

    reports = [await store.get_report(run["id"]) for run in (a, b)]
    changes = None
    if all(reports):
        keyed = [{(f["rule"], f["page"], f["title"]): f for f in r["findings"]} for r in reports]
        brief = lambda f: {k: f[k] for k in ("rule", "page", "title", "severity", "personas")}
        changes = {
            "only_in_a": [brief(f) for k, f in keyed[0].items() if k not in keyed[1]],
            "only_in_b": [brief(f) for k, f in keyed[1].items() if k not in keyed[0]],
            "in_both": len(set(keyed[0]) & set(keyed[1])),
        }
    return {"run_a": a["id"], "run_b": b["id"], "comparable": not warnings, "warnings": warnings,
            "twins": twins, "findings": changes, "note": NOTE}
