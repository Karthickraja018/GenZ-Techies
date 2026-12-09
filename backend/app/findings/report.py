"""Markdown, HTML (for PDF) and CSV rendering of a findings report, including review decisions."""
import csv
import html
import io
import re
from collections import Counter

from .reviews import history

CSV_COLUMNS = ("run_id", "id", "title", "priority_band", "priority", "severity", "category", "page", "journey",
               "application", "app_version", "personas", "review_status", "review_comment", "reviewer",
               "explanation", "suggested_fix", "evidence", "model")
def apply_reviews(report: dict, reviews: dict) -> dict:
    for f in report["findings"]:
        r = reviews.get(f["id"])
        f["review_status"] = r["status"] if r else "pending"
        f["review_comment"] = r["comment"] if r else ""
        f["reviewer"] = r["reviewer"] if r else None
        f["reviewed_at"] = r["at"] if r else None
        f["review_history"] = history(r)
    return report


def _cell(value) -> str:
    """Spreadsheets run cells that start like formulas; page text must stay text."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def render_csv(run_id: str, report: dict, run: dict | None = None) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    req = (run or {}).get("request", {})
    application = (req.get("target") or {}).get("base_url") or ("built-in demo shop" if req else "")
    for f in report["findings"]:
        row = {**f, "run_id": run_id, "application": application, "app_version": req.get("version", ""),
               "personas": "; ".join(f["personas"]),
               "evidence": "; ".join(f"step {e['step']}: {e['screenshot']}" for e in f["evidence"])}
        writer.writerow([_cell(row.get(column)) for column in CSV_COLUMNS])
    return out.getvalue()


def evidence_ref(finding: dict) -> str | None:
    """'persona/step_03_after.jpg': the screenshot that shows a finding best (its first piece of evidence)."""
    first = (finding.get("evidence") or [{}])[0]
    return f"{first['persona']}/{first['screenshot']}" if first.get("screenshot") and first.get("persona") else None


def render_md(run_id: str, report: dict, summary: list[dict], run: dict | None = None,
              clusters: list[dict] | None = None, app_url: str = "", image_markers: bool = False) -> str:
    """`app_url` (e.g. https://app.example.com) turns evidence into links that open the step in the replay.
    `image_markers` adds one line per finding that `render_html` replaces with the screenshot."""
    f = report["findings"]
    bands = Counter(x["priority_band"] for x in f)
    reviews = Counter(x["review_status"] for x in f)
    req = (run or {}).get("request", {})
    lines = [f"# UX findings report: {run_id}", ""]
    if req:
        journey = req.get("journey_snapshot") or {}
        target = (req.get("target") or {}).get("base_url") or f"built-in demo shop {req['version']}"
        lines += [f"- **Journey:** {journey.get('name', req['journey'])} (definition version {journey.get('version', 1)})",
                  f"- **Application:** {target}; application version **{req['version']}**",
                  f"- **Participants:** {', '.join(req['personas'])}", ""]
    lines += [f"Findings: **{len(f)}** (critical {bands['critical']}, high {bands['high']}, medium {bands['medium']}, "
              f"low {bands['low']})  ",
              f"Review: accepted {reviews['accepted']}, rejected {reviews['rejected']}, pending {reviews['pending']}  ",
              f"Findings written by: {', '.join(report.get('models', [])) or 'an LLM'}. They are model judgements "
              "about simulated participants, not measurements of real users: verify them in the replay. Business impact "
              "statements are hypotheses. This is not an accessibility conformance statement.",
              *[f"\n**Incomplete:** {w}" for w in report.get("warnings", [])],
              *([f"\n**Screenshots not reviewed** (a text-only model answered): "
                 f"{', '.join(report['without_screenshots'])}"] if report.get("without_screenshots") else []),
              *[f"\n{n}" for n in report.get("notes", [])],
              "", "## Persona outcomes", "",
              "| Persona | Journey | Outcome | Steps | Reason |", "|---|---|---|---|---|"]
    for r in summary:
        reason = r["reason"].replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {r['persona']} | {r['journey']} | {r['outcome']} | {r['steps']} | {reason} |")
    if clusters:
        lines += ["", "## Common issues across participants", ""]
        for c in clusters[:15]:
            lines.append(f"- **{c['title']}** (score {c['priority_score']}, {c['frequency']['participants']} of "
                         f"{c['frequency']['of']} participants, review {c.get('review_status', 'pending')}): "
                         f"{c['recommendation'][:300]}")
    lines += ["", "## Prioritized findings", ""]
    for x in f:
        ev = x["evidence"][0]
        comment = f" - {x['review_comment']}" if x.get("review_comment") else ""
        links = ", ".join(
            f"[{e['persona']} step {e['step']}]({app_url}/runs/{run_id}/replay?persona={e['persona']}&step={e['step']})"
            if app_url else f"{e['persona']} step {e['step']}" for e in x["evidence"])
        lines += [f"### {x['id']} [{x['priority_band'].upper()} {x['priority']}] {x['title']}", "",
                  f"- **Category:** {x['category']} | **Severity:** {x['severity']} "
                  f"| **Review:** {x['review_status']}{comment}",
                  f"- **Severity rationale:** {x.get('severity_rationale', x['severity'])}",
                  f"- **Personas:** {', '.join(x['personas'])} | **Journey:** {x['journey']} | **Page:** {x['page']}",
                  f"- **Why:** {x['explanation']}", f"- **Suggested fix (not yet implemented):** {x['suggested_fix']}",
                  f"- **Business impact:** {x['business_impact_note']}",
                  f"- **Evidence:** step {ev['step']} ({x['detail']})",
                  f"- **Open in the replay (sign-in required):** {links}"
                  if app_url else f"- **Evidence:** {links}; open run {run_id} in PersonaPilot to see the screens"]
        if image_markers and (ref := evidence_ref(x)):
            lines.append(f"![Evidence, {ev['persona']} step {ev['step']}](shot:{ref})")
        if x.get("agreement"):
            lines.append(f"- **Repeatability:** found in {x['agreement']['seen']} of {x['agreement']['of']} analyses")
        if x.get("verification"):
            v = x["verification"]
            lines.append(f"- **Screenshot check:** {v['verdict']}" + (f" ({v['reason']})" if v.get("reason") else ""))
            for p in v.get("removed_participants", []):
                lines.append(f"- **Not shown for {p}:** {v['by_participant'][p]['reason']}")
        if x.get("known_issue"):
            lines.append(f"- **Known issue:** {x['known_issue']['title']} ({x['known_issue']['status']})")
        lines.append("")
    if report.get("discarded"):
        lines += ["## Discarded by the screenshot check", ""]
        lines += [f"- {x['id']} {x['title']} ({x['page']}): {x['verification']['reason']}" for x in report["discarded"]]
        lines.append("")
    return "\n".join(lines)


def render_html(markdown: str, images: dict[str, str] | None = None) -> str:
    """A plain printable page from the Markdown report (headings, lists, tables, paragraphs).
    `images` maps a screenshot reference to a data: URL; the picture lines of the report show them."""
    out, table = [], False
    for raw in markdown.splitlines():
        if raw.startswith("![") and "](shot:" in raw:
            alt, _, ref = raw[2:].partition("](shot:")
            if (src := (images or {}).get(ref.rstrip(")"))):
                out.append(f'<figure><img src="{src}" alt="{html.escape(alt)}"><figcaption>{html.escape(alt)}</figcaption></figure>')
            continue
        line = html.escape(raw)
        for link in re.finditer(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", line):  # links the page itself wrote
            line = line.replace(link.group(0), f'<a href="{link.group(2)}">{link.group(1)}</a>')
        for marker, tag in (("**", "strong"), ("`", "code")):
            parts = line.split(marker)
            line = "".join(p if i % 2 == 0 else f"<{tag}>{p}</{tag}>" for i, p in enumerate(parts))
        if raw.startswith("|"):
            if set(raw.replace("|", "").strip()) <= {"-"}:
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            out.append(("" if table else "<table>") + "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
            table = True
            continue
        if table:
            out.append("</table>")
            table = False
        if raw.startswith("### "):
            out.append(f"<h3>{line[4:]}</h3>")
        elif raw.startswith("## "):
            out.append(f"<h2>{line[3:]}</h2>")
        elif raw.startswith("# "):
            out.append(f"<h1>{line[2:]}</h1>")
        elif raw.startswith("- "):
            out.append(f"<li>{line[2:]}</li>")
        elif raw.strip():
            out.append(f"<p>{line}</p>")
    if table:
        out.append("</table>")
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><title>PersonaPilot report</title><style>"
            "body{font:11pt system-ui,sans-serif;color:#111;margin:0;line-height:1.4}"
            "h1{font-size:20pt;margin:0 0 8pt;padding-bottom:8pt;border-bottom:3px solid #0b4f9c}"
            "h2{font-size:14pt;margin-top:18pt;color:#0b4f9c;break-after:avoid}"
            "h3{font-size:11.5pt;margin:14pt 0 4pt;break-after:avoid;padding:4pt 6pt;background:#eef3fa;"
            "border-left:4px solid #0b4f9c}li{margin:2pt 0 2pt 14pt}"
            "table{border-collapse:collapse;width:100%;break-inside:avoid}"
            "td{border:1px solid #bbb;padding:3pt 5pt;font-size:9.5pt}tr:first-child td{background:#f3f4f6}"
            "code{font-size:9pt;overflow-wrap:anywhere}p,li{overflow-wrap:anywhere}"
            "figure{margin:6pt 0 10pt;break-inside:avoid}img{max-width:100%;max-height:70mm;border:1px solid #bbb}"
            "figcaption{font-size:8.5pt;color:#555}a{color:#0b4f9c}</style></head><body>"
            + "\n".join(out) + "</body></html>")
