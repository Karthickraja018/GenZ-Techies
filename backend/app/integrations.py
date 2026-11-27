"""Optional Jira export. The API token is encrypted at rest (security.encrypt) and never returned."""
import httpx

from . import security

TIMEOUT = 20
transport = None  # tests replace this with an httpx.MockTransport


def jira_id(workspace_id: str) -> str:
    return f"{workspace_id}-jira"


def public(settings: dict | None) -> dict:
    if not settings:
        return {"configured": False}
    return {"configured": True, "base_url": settings["base_url"], "email": settings["email"],
            "project_key": settings["project_key"], "issue_type": settings["issue_type"],
            "token": settings["token_hint"], "updated_by": settings["updated_by"], "updated_at": settings["updated_at"]}


def _adf(paragraphs: list[str]) -> dict:
    return {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": p[:3000]}]} for p in paragraphs if p]}


def issue_fields(settings: dict, run: dict, finding: dict, link: str) -> dict:
    evidence = "; ".join(f"{e['persona']} step {e['step']} ({e['url']})" for e in finding["evidence"])
    return {"project": {"key": settings["project_key"]}, "issuetype": {"name": settings["issue_type"]},
            "summary": f"[{finding['priority_band'].upper()}] {finding['title']}"[:250],
            "labels": ["personapilot", finding["category"].replace(" ", "-")],
            "description": _adf([
                finding["explanation"], f"Suggested fix: {finding['suggested_fix']}",
                f"Severity: {finding['severity']} ({finding.get('severity_rationale', '')}). "
                f"Priority {finding['priority']}.",
                f"Run {run['id']}, journey {run['request']['journey']}, version {run['request']['version']}. "
                f"Participants: {', '.join(finding['personas'])}.",
                f"Evidence: {evidence}. Open in PersonaPilot: {link}",
                "Found by simulated personas; reviewed and accepted by a person."])}


async def export(settings: dict, run: dict, chosen: list[dict], link_for) -> list[dict]:
    """Create one issue per finding; returns per-ticket success or failure."""
    token = security.decrypt(settings["token_enc"])
    results = []
    async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport, auth=(settings["email"], token)) as client:
        for f in chosen:
            try:
                resp = await client.post(f"{settings['base_url']}/rest/api/3/issue",
                                         json={"fields": issue_fields(settings, run, f, link_for(f))})
            except httpx.HTTPError as e:
                results.append({"finding_id": f["id"], "ok": False, "error": f"cannot reach Jira: {type(e).__name__}"})
                continue
            if resp.status_code in (200, 201):
                key = resp.json().get("key", "")
                results.append({"finding_id": f["id"], "ok": True, "key": key,
                                "url": f"{settings['base_url']}/browse/{key}"})
            else:
                results.append({"finding_id": f["id"], "ok": False,
                                "error": f"Jira answered HTTP {resp.status_code}: {resp.text[:160]}"})
    return results
