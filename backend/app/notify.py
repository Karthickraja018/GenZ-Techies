"""Email a run summary to the people listed on the run's project.

Two senders, chosen by environment variables, so no new dependency is needed:
  RESEND_API_KEY            Resend over HTTPS (uses httpx)
  SMTP_HOST (+ SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_STARTTLS=0 to disable)   any SMTP server (standard library)
and MAIL_FROM for the sender address. Recipients belong to the project (`notify_emails`, `notify_on`).

Sending never raises into the run: a failure is written to the audit log and to the run's notification record.
A notification record per run and status stops duplicates when a run is analysed again."""
import asyncio
import html
import logging
import os
import smtplib
import time
from email.message import EmailMessage

import httpx

from . import run_summary
from .store import Store

log = logging.getLogger("notify")
ATTEMPTS = 3
EVENTS = {"done": ("done", "both"), "failed": ("failed", "both")}


def sender() -> str | None:
    """Which sender is configured: 'resend', 'smtp' or None."""
    if not os.environ.get("MAIL_FROM"):
        return None
    if os.environ.get("RESEND_API_KEY"):
        return "resend"
    return "smtp" if os.environ.get("SMTP_HOST") else None


def render(summary: dict, link: str, report_link: str = "") -> tuple[str, str, str]:
    """(subject, plain text, HTML) from the same summary the run page shows."""
    ok = summary["status"] == "done"
    subject = (f"[PersonaPilot] {summary['journey_name']} on {summary['version']}: "
               f"{summary['completion']['completed']} of {summary['completion']['eligible']} completed"
               if ok else f"[PersonaPilot] {summary['journey_name']} on {summary['version']} {summary['status']}")
    bands = summary["findings"]["by_band"]
    band_line = ", ".join(f"{n} {b}" for b, n in bands.items() if n) or "no findings"
    top = summary["findings"]["top"]
    lines = [summary["verdict"], "", f"Findings: {band_line}."]
    lines += [f"  {i}. [{f['priority_band']}] {f['title']} ({f['page']})" for i, f in enumerate(top, 1)]
    if summary["stopped_pages"]:
        lines.append("Participants stopped at: " + ", ".join(f"{p['page']} ({p['stopped']})" for p in summary["stopped_pages"]))
    lines += ["", f"Open the run: {link}"] if link else []
    lines += [f"PDF report: {report_link}"] if report_link else []
    lines += ["", summary["note"]]
    items = "".join(f"<li><strong>{html.escape(f['priority_band'])}</strong> {html.escape(f['title'])} "
                    f"<span style='color:#666'>({html.escape(f['page'])})</span></li>" for f in top)
    body = (f"<p style='font-size:16px'><strong>{html.escape(summary['verdict'])}</strong></p>"
            f"<p>Findings: {html.escape(band_line)}.</p>" + (f"<ol>{items}</ol>" if items else "")
            + (f"<p><a href='{html.escape(link)}'>Open the run</a>" if link else "<p>")
            + (f" · <a href='{html.escape(report_link)}'>PDF report</a>" if report_link else "") + "</p>"
            f"<p style='color:#666;font-size:12px'>{html.escape(summary['note'])}</p>")
    return subject, "\n".join(lines), f"<div style='font-family:sans-serif'>{body}</div>"


def _smtp_send(to: list[str], subject: str, text: str, body_html: str) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = os.environ["MAIL_FROM"], ", ".join(to), subject
    msg.set_content(text)
    msg.add_alternative(body_html, subtype="html")
    port = int(os.environ.get("SMTP_PORT", "587"))
    with smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=20) as server:
        if os.environ.get("SMTP_STARTTLS", "1") != "0":
            server.starttls()
        if os.environ.get("SMTP_USER"):
            server.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
        server.send_message(msg)


async def _resend_send(to: list[str], subject: str, text: str, body_html: str) -> None:
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post("https://api.resend.com/emails",
                              headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY']}"},
                              json={"from": os.environ["MAIL_FROM"], "to": to, "subject": subject, "text": text,
                                    "html": body_html})
        r.raise_for_status()


async def deliver(to: list[str], subject: str, text: str, body_html: str) -> None:
    """One delivery with a few attempts. Raises the last error."""
    kind = sender()
    if not kind:
        raise RuntimeError("email is not configured: set MAIL_FROM and RESEND_API_KEY or SMTP_HOST")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            if kind == "resend":
                await _resend_send(to, subject, text, body_html)
            else:
                await asyncio.to_thread(_smtp_send, to, subject, text, body_html)
            return
        except Exception:
            if attempt == ATTEMPTS:
                raise
            await asyncio.sleep(2 ** (attempt - 1))


def wanted(project: dict | None, status: str) -> list[str]:
    if not project or not project.get("notify_emails"):
        return []
    return list(project["notify_emails"]) if project.get("notify_on", "both") in EVENTS.get(status, ()) else []


async def send_run_summary(store: Store, run_id: str) -> None:
    """Called after a run reaches done or failed. Never raises."""
    from .api.auth import audit  # late: the API package imports the pipeline
    workspace = "default"
    try:
        run = await store.get_run(run_id)
        if not run or run["status"] not in EVENTS:
            return
        req = run["request"]
        workspace = req.get("workspace_id") or "default"
        project = await store.get_record("project", req["project_id"]) if req.get("project_id") else None
        to = wanted(project, run["status"])
        if not to:
            return
        key = f"{run_id}-{run['status']}"
        if (await store.get_record("notification", key) or {}).get("state") == "sent":
            return  # analysed again: the team was told already
        base = os.environ.get("APP_URL", "").rstrip("/")
        link = f"{base}/runs/{run_id}" if base else ""
        subject, text, body_html = render(await run_summary.build(store, run), link)
        record = {"id": key, "run_id": run_id, "workspace_id": workspace, "to": to, "created_at": time.time()}
        try:
            await deliver(to, subject, text, body_html)
            record["state"] = "sent"
        except Exception as e:
            record.update(state="failed", error=f"{type(e).__name__}: {e}"[:300])
        await store.save_record("notification", record)
        await audit(store, None, f"notify.{record['state']}", f"run:{run_id}",
                    f"{len(to)} recipient(s)" + (f": {record['error']}" if record["state"] == "failed" else ""),
                    workspace_id=workspace)
    except Exception:
        log.exception("notification for run %s failed", run_id)
