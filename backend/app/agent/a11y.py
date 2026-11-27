"""Accessibility checks. Automated checks only: not a WCAG conformance claim.

- axe-core (vendored): violations, plus which rules passed or were inconclusive.
- Keyboard reachability: real Tab key presses on a fresh copy of the page, compared with the controls a
  mouse user can click (A11Y-04), recording focus visibility on the way (A11Y-05).
- Reflow: horizontal overflow at the persona's zoom and viewport (A11Y-10).
- Error association: after an error appears, is it tied to a field (A11Y-09)?
"""
from pathlib import Path

AXE_SRC = (Path(__file__).parent.parent.parent / "vendor" / "axe.min.js").read_text(encoding="utf-8")

RUN_AXE = """async () => {
  const r = await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa', 'best-practice']}});
  return {
    violations: r.violations.map(v => ({
      id: v.id, impact: v.impact, help: v.help, description: v.description, helpUrl: v.helpUrl,
      nodes: v.nodes.slice(0, 5).map(n => ({html: n.html.slice(0, 160), target: n.target.join(' '), summary: (n.failureSummary || '').slice(0, 240)})),
      node_count: v.nodes.length,
    })),
    passes: r.passes.map(p => p.id), incomplete: r.incomplete.map(p => p.id),
  };
}"""

CANDIDATES_JS = """() => {
  const native = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[tabindex]';
  const seen = new Set(); let n = 0;
  const visible = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const name = el => (el.getAttribute('aria-label') || el.innerText || el.value || el.placeholder || el.title || '').trim().slice(0, 60);
  const out = [];
  const add = (el, how) => { if (seen.has(el) || !visible(el) || el.disabled) return; seen.add(el);
    if (el.tabIndex < 0 && el.matches('[tabindex]') && !el.matches('a[href],button,input,select,textarea')) return;
    n += 1; el.setAttribute('data-pp-kb', n);
    out.push({kb: n, tag: el.tagName.toLowerCase(), name: name(el), how, html: el.outerHTML.slice(0, 140)}); };
  document.querySelectorAll(native).forEach(el => add(el, 'native'));
  document.querySelectorAll('body *').forEach(el => {
    const s = getComputedStyle(el);
    const parentPointer = el.parentElement && getComputedStyle(el.parentElement).cursor === 'pointer';
    if ((el.hasAttribute('onclick') || (s.cursor === 'pointer' && !parentPointer)) && !el.closest(native)) add(el, 'clickable');
  });
  return out;
}"""

FOCUSED_JS = """() => { const e = document.activeElement; if (!e || e === document.body) return null;
  const s = getComputedStyle(e);
  const visible = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || (s.boxShadow && s.boxShadow !== 'none');
  return {kb: e.getAttribute('data-pp-kb'), visible: !!visible}; }"""

OVERFLOW_JS = """() => ({scroll: document.documentElement.scrollWidth, view: window.innerWidth})"""

ERROR_LINK_JS = """() => {
  const inputs = [...document.querySelectorAll('input,select,textarea')].filter(i => i.type !== 'hidden');
  const flagged = inputs.filter(i => i.getAttribute('aria-invalid') === 'true' || i.getAttribute('aria-errormessage'));
  const described = inputs.filter(i => (i.getAttribute('aria-describedby') || '').split(/\\s+/).some(id => {
    const d = id && document.getElementById(id); return d && /err|invalid|required|must|enter/i.test(d.innerText); }));
  return {inputs: inputs.length, flagged: flagged.length, described: described.length};
}"""

MAX_TABS = 60


async def scan(page) -> tuple[list[dict], dict]:
    """(axe violations, {passes, incomplete}) for the current page."""
    await page.evaluate(AXE_SRC)
    result = await page.evaluate(RUN_AXE)
    return result["violations"], {"passes": result["passes"], "incomplete": result["incomplete"],
                                  "violations": [v["id"] for v in result["violations"]]}


async def overflow(page) -> int:
    """Pixels of horizontal overflow (0 when the page fits)."""
    m = await page.evaluate(OVERFLOW_JS)
    return max(0, m["scroll"] - m["view"] - 2)


async def error_link(page) -> dict:
    return await page.evaluate(ERROR_LINK_JS)


async def keyboard_audit(context, url: str, timeout_ms: int) -> dict:
    """Open the page again in a new tab of the same browser context and walk it with the Tab key."""
    page = await context.new_page()
    try:
        await page.goto(url, timeout=timeout_ms)
        await page.wait_for_timeout(200)
        candidates = await page.evaluate(CANDIDATES_JS)
        reached, invisible, order = set(), [], []
        for _ in range(min(MAX_TABS, len(candidates) * 2 + 4)):
            await page.keyboard.press("Tab")
            focused = await page.evaluate(FOCUSED_JS)
            if not focused or not focused["kb"]:
                continue
            if focused["kb"] in reached and order and focused["kb"] == order[0]:
                break  # wrapped around
            if focused["kb"] not in reached:
                order.append(focused["kb"])
                reached.add(focused["kb"])
                if not focused["visible"]:
                    invisible.append(focused["kb"])
        by_kb = {str(c["kb"]): c for c in candidates}
        brief = lambda c: {k: c[k] for k in ("tag", "name", "how", "html")}
        return {"candidates": len(candidates), "tab_stops": len(order),
                "unreachable": [brief(c) for c in candidates if str(c["kb"]) not in reached],
                "focus_invisible": [brief(by_kb[k]) for k in invisible if k in by_kb]}
    finally:
        await page.close()
