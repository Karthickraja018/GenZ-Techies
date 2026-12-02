"""Site scan: a quick, read-only look at a registered environment, so a journey can be drafted without knowing the site.

It opens the start page in the same guarded browser as a run (browser.open_browser, HostGuard, allowed hosts) and
follows links on the same site breadth first. It never clicks buttons, types or submits anything. Limits keep it
small enough for a 512 MB server: MAX_PAGES pages, MAX_DEPTH link hops and SCAN_SECONDS in total, one scan at a time.
"""
import asyncio
import logging
import time
from urllib.parse import urldefrag, urlsplit

from . import security
from .agent.agent import unmet_conditions
from .agent.observer import observe
from .browser import open_browser

log = logging.getLogger("scan")

MAX_PAGES = 8
MAX_DEPTH = 2
SCAN_SECONDS = 25
PAGE_TIMEOUT_MS = 10_000
MAX_LINKS = 40

_slot = asyncio.Semaphore(1)  # one browser for scans per process, next to the run worker


class Busy(Exception):
    """Another scan or check is running in this process."""


PAGE_JS = """() => {
  const visible = e => e.getClientRects().length > 0;
  const text = e => (e.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 100);
  const headings = [...document.querySelectorAll('h1,h2')].filter(visible).map(text).filter(Boolean).slice(0, 6);
  const forms = [...document.querySelectorAll('form')].filter(visible).slice(0, 4).map(f => {
    const fields = [...f.querySelectorAll('input:not([type=hidden]),select,textarea')].slice(0, 12).map(el => {
      const label = el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
      return {name: ((label && label.innerText) || el.getAttribute('aria-label') || el.placeholder || el.name || '')
                 .trim().slice(0, 60), type: el.type || el.tagName.toLowerCase()};
    });
    const submit = f.querySelector('button[type=submit],input[type=submit],button:not([type])');
    return {fields, submit: submit ? (submit.innerText || submit.value || '').trim().slice(0, 40) : ''};
  });
  const links = [...document.querySelectorAll('a[href]')].filter(visible)
    .map(a => ({href: a.href, text: text(a) || a.getAttribute('aria-label') || ''})).slice(0, 120);
  return {title: document.title.slice(0, 120), headings, forms, links};
}"""


def relative_path(url: str, base_url: str) -> str | None:
    """The path of `url` relative to the environment's base URL, or None when it is outside it."""
    url, _ = urldefrag(url)
    base = base_url.rstrip("/")
    b, u = urlsplit(base), urlsplit(url)
    if (u.hostname or "").removeprefix("www.") != (b.hostname or "").removeprefix("www."):
        return None
    if u.path != b.path and not u.path.startswith(b.path.rstrip("/") + "/"):
        return None
    path = u.path[len(b.path):].lstrip("/")
    return path + (f"?{u.query}" if u.query else "")


async def _guarded_page(browser, guard):
    ctx = await browser.new_context(viewport={"width": 1100, "height": 750}, service_workers="block")

    async def vet(route):
        if await guard.allows(route.request.url):
            await route.continue_()
        else:
            await route.abort("blockedbyclient")
    await ctx.route("**/*", vet)
    return ctx, await ctx.new_page()


async def scan_site(base_url: str, start_path: str = "", allowed_hosts: list[str] | None = None) -> dict:
    """Pages reachable by links from the start page. Raises Busy when another scan is running."""
    if _slot.locked():
        raise Busy()
    async with _slot:
        return await _scan(base_url, start_path, allowed_hosts)


async def _scan(base_url: str, start_path: str, allowed_hosts: list[str] | None) -> dict:
    started = time.monotonic()
    first = f"{base_url.rstrip('/')}/{start_path.lstrip('/')}"
    reach = await security.preflight(first)
    if not reach["ok"]:
        return {"ok": False, "reason": reach["reason"], "pages": []}
    sites = security.site_hosts(base_url, allowed_hosts)
    guard = security.HostGuard()
    pages: list[dict] = []
    seen: set[str] = set()
    queue: list[tuple[str, int]] = [(start_path.lstrip("/"), 0)]
    notes: list[str] = []
    async with open_browser(external=True) as opened:
        ctx, page = await _guarded_page(opened.browser, guard)
        try:
            while queue and len(pages) < MAX_PAGES:
                if time.monotonic() - started > SCAN_SECONDS:
                    notes.append(f"stopped after {SCAN_SECONDS} seconds")
                    break
                path, depth = queue.pop(0)
                key = path.split("?")[0]
                if key in seen:
                    continue
                seen.add(key)
                try:
                    await page.goto(f"{base_url.rstrip('/')}/{path}", timeout=PAGE_TIMEOUT_MS)
                    if not security.within_site(page.url, sites):
                        continue  # a redirect to another site: not part of this one
                    info = await page.evaluate(PAGE_JS)
                    state = await observe(page)
                except Exception as e:
                    notes.append(f"{path or '/'}: {(str(e).splitlines() or [type(e).__name__])[0][:120]}")
                    continue
                landed = relative_path(page.url, base_url)
                if landed is None or (landed != path and landed.split("?")[0] in {p["path"].split("?")[0] for p in pages}):
                    continue  # outside the base path, or a redirect to a page already listed
                seen.add(landed.split("?")[0])
                links = []
                for link in info["links"]:
                    rel = relative_path(link["href"], base_url)
                    if rel is None or any(x["path"] == rel for x in links):
                        continue
                    links.append({"path": rel, "text": link["text"][:60]})
                    if depth < MAX_DEPTH and rel.split("?")[0] not in seen:
                        queue.append((rel, depth + 1))
                pages.append({
                    "path": landed, "title": info["title"], "headings": info["headings"], "forms": info["forms"],
                    "links": links[:MAX_LINKS],
                    "buttons": [e["name"] for e in state["elements"] if e["tag"] == "button" and e["name"]][:15],
                })
        finally:
            await ctx.close()
    return {"ok": True, "start": start_path.lstrip("/"), "pages": pages, "notes": notes,
            "blocked": [*guard.blocked, *opened.blocked][:20], "seconds": round(time.monotonic() - started, 1)}


async def check_success(base_url: str, path: str, success: dict, allowed_hosts: list[str] | None = None) -> dict:
    """Open one page and report which success rules it meets. Raises Busy when another scan is running."""
    if _slot.locked():
        raise Busy()
    async with _slot:
        url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"
        reach = await security.preflight(url)
        if not reach["ok"]:
            return {"ok": False, "matched": False, "url": url, "failed": [], "reason": reach["reason"]}
        sites = security.site_hosts(base_url, allowed_hosts)
        guard = security.HostGuard()
        async with open_browser(external=True) as opened:
            ctx, page = await _guarded_page(opened.browser, guard)
            try:
                await page.goto(url, timeout=PAGE_TIMEOUT_MS)
                await page.wait_for_timeout(300)
                if not security.within_site(page.url, sites):
                    return {"ok": False, "matched": False, "url": page.url, "failed": [],
                            "reason": "the page sent the browser to another site"}
                failed = await unmet_conditions(page, success, stop_early=False)
                return {"ok": True, "matched": not failed, "url": page.url, "failed": failed,
                        "reason": "" if not failed else "not met: " + ", ".join(failed)}
            except Exception as e:
                return {"ok": False, "matched": False, "url": url, "failed": [],
                        "reason": (str(e).splitlines() or [type(e).__name__])[0][:200]}
            finally:
                await ctx.close()
