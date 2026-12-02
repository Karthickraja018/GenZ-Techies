"""ENG-01: the measuring tool itself. What it measures needs a real model (see docs/analysis/06-improvements.md)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "eval"))

import eval_findings as ev  # noqa: E402


def score(version, found, planted_found, agreement=1.0, recall=None):
    return {"version": version, "findings": found, "planted_found": planted_found, "recall": recall,
            "findings_matching_planted": 0.5, "mean_agreement": agreement, "tokens": 1000, "failed_calls": 0}


def test_summary_reports_recall_spread_for_v1_and_false_alarms_for_v2():
    summary = ev.summarise([score("v1", 6, ["P1", "P2"], recall=0.2), score("v1", 8, ["P1", "P2", "P3", "P4"], recall=0.4),
                            score("v2", 2, ["P1"]), score("v2", 1, [])])
    assert summary["v1"]["recall_mean"] == 0.3 and summary["v1"]["recall_min"] == 0.2 and summary["v1"]["recall_max"] == 0.4
    assert summary["v1"]["runs"] == 2 and summary["v1"]["findings_mean"] == 7
    assert summary["v2"]["reported_although_fixed_mean"] == 0.5 and "recall_mean" not in summary["v2"]


def test_planted_problems_are_matched_to_the_pages_participants_reached():
    on_register = {p["id"] for p in ev.applicable({"register.html"})}
    on_index = {p["id"] for p in ev.applicable({"index.html"})}
    assert on_register and on_register != on_index
