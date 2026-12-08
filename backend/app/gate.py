"""Release gate: does a changed build do worse than the one it replaces?

Both sides are simulated runs of one journey with the same participants. The gate fails when fewer of them finish, or
when a new critical or high finding passed the screenshot check. Faults of the test tool (model errors, token budget,
an unfinished analysis) never fail a build: without other evidence the result is "inconclusive".
"""
import re

MARKER = "<!-- ux-gate -->"  # lets the workflow find and update its own pull request comment
BLOCKING = ("critical", "high")
CONFIRMED = ("kept", "revised")  # screenshot check verdicts
HEADLINE = {"pass": "passed", "fail": "failed", "inconclusive": "inconclusive"}


def _key(finding: dict) -> str:
    """Without the "|2" that tells apart two findings of one report with the same key."""
    return re.sub(r"\|\d+$", "", finding["key"])


def _gaps(label: str, run: dict, report: dict | None) -> list[str]:
    """Why one side's evidence is incomplete."""
    gaps = [f"{label}: participant '{s['persona']}' stopped on a tool error ({s['reason']})."
            for s in run["summary"] if s["outcome"] == "error"]
    if run["status"] != "done" or not report:
        return [f"{label}: the run did not finish ({run.get('error') or run['status']}).", *gaps]
    return gaps + [f"{label}: {warning}" for warning in report.get("warnings", [])]


def judge(base_run: dict, base_report: dict | None, run: dict, report: dict | None) -> dict:
    base_gaps = _gaps("Baseline", base_run, base_report)
    gaps = base_gaps + _gaps("This change", run, report)

    before, after = ({s["persona"]: s for s in r["summary"]} for r in (base_run, run))
    compared = [p for p in before if p in after and "error" not in (before[p]["outcome"], after[p]["outcome"])]
    if not compared:
        gaps.append("No participant could be compared.")
    finished = {side: [p for p in compared if rows[p]["outcome"] == "completed"]
                for side, rows in (("baseline", before), ("candidate", after))}
    regressed = [p for p in finished["baseline"] if p not in finished["candidate"]]

    new, unconfirmed = [], []
    if report and base_report and not base_gaps:  # a thin baseline would make old problems look new
        known = {_key(f) for f in base_report["findings"]}
        for f in report["findings"]:
            if f["severity"] in BLOCKING and _key(f) not in known:
                checked = (f.get("verification") or {}).get("verdict") in CONFIRMED
                (new if checked else unconfirmed).append(f)

    if len(finished["candidate"]) < len(finished["baseline"]) or new:
        verdict = "fail"
    else:
        verdict = "inconclusive" if gaps else "pass"
    return {"verdict": verdict, "compared": compared, "regressed": regressed,
            "completed": {side: len(people) for side, people in finished.items()},
            "outcomes": {p: {"baseline": before.get(p), "candidate": after.get(p)} for p in {**before, **after}},
            "new_findings": new, "unconfirmed_findings": unconfirmed, "gaps": gaps}


def _text(value, limit: int = 300) -> str:
    """Model and page text, made harmless in a pull request comment: no mentions, HTML, links or table breaks."""
    value = " ".join(str(value).split())[:limit]
    for old, new in (("&", "&amp;"), ("<", "&lt;"), ("@", "@​"), ("[", "\\["), ("|", "\\|"), ("`", "'")):
        value = value.replace(old, new)
    return value


def render(result: dict, journey: dict, names: dict[str, str], shots: dict[str, str], blocking: bool) -> str:
    """The pull request comment. `shots` maps a finding id or participant id to a saved screenshot's file name."""
    verdict, done, total = result["verdict"], result["completed"], len(result["compared"])
    title = f"## UX release gate: {HEADLINE[verdict]}"
    if verdict != "pass" and not blocking:
        title += " (warning only, does not block the merge)"
    lines = [MARKER, title, "",
             f"Journey **{_text(journey['name'])}**: {done['candidate']} of {total} simulated participants finished "
             f"with this change, {done['baseline']} of {total} without it.", "",
             "| Participant | Without this change | With this change |", "|---|---|---|"]
    for pid, sides in result["outcomes"].items():
        cells = []
        for side in (sides["baseline"], sides["candidate"]):
            if not side:
                cells.append("not run")
            elif side["outcome"] == "completed":
                cells.append("completed")
            else:
                cells.append(f"**{side['outcome']}**: {_text(side['reason'], 120)}")
        shot = f" (screenshot `{shots[pid]}`)" if pid in shots else ""
        lines.append(f"| {_text(names.get(pid, pid))}{shot} | {cells[0]} | {cells[1]} |")

    if result["new_findings"]:
        lines += ["", "### New critical or high problems", ""]
        for f in result["new_findings"]:
            shot = f" Screenshot: `{shots[f['id']]}`." if f["id"] in shots else ""
            lines.append(f"- **{_text(f['title'])}** ({f['severity']}, {_text(f['page'])}). {_text(f['detail'])} "
                         f"Suggested fix: {_text(f['suggested_fix'])}{shot}")
    if result["unconfirmed_findings"]:
        lines += ["", "### Reported, but not confirmed by the screenshot check (not counted)", ""]
        lines += [f"- {_text(f['title'])} ({f['severity']}, {_text(f['page'])})" for f in result["unconfirmed_findings"]]
    if result["gaps"]:
        lines += ["", "### What could not be checked", ""] + [f"- {_text(g)}" for g in result["gaps"]]
    lines += ["", "_Participants are simulated by an AI model and results vary between runs. Look at the screenshots "
                  "before acting._", ""]
    return "\n".join(lines)
