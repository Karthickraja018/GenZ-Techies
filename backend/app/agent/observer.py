"""Observe: turn the current page into a compact state the decider can reason about.

Every visible interactive element gets a data-pp-id so actions can target it
reliably (the decider never writes selectors or code).
"""

OBSERVE_JS = """
() => {
  const sel = 'a,button,input,select,textarea,[role=button],[tabindex]';
  const out = [];
  let id = 0;
  document.querySelectorAll(sel).forEach(el => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || cs.visibility === 'hidden' || cs.display === 'none') return;
    id += 1;
    el.setAttribute('data-pp-id', id);
    const labelEl = el.id ? document.querySelector('label[for="' + el.id + '"]') : null;
    const name = (el.getAttribute('aria-label') || (labelEl && labelEl.innerText) ||
                  el.innerText || el.placeholder || el.value || el.title || '').trim();
    out.push({
      id, tag: el.tagName.toLowerCase(), type: el.type || null, name: name.slice(0, 80),
      placeholder: el.placeholder || null, value: (el.type === 'password' ? '' : (el.value || '')).slice(0, 40),
      filled: !!el.value,
      has_label: !!(labelEl || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby')),
      w: Math.round(r.width), h: Math.round(r.height),
    });
  });
  const errors = [...document.querySelectorAll('.err,[role=alert],.error')].map(e => e.innerText.trim()).filter(Boolean);
  return {
    url: location.href, title: document.title,
    text: document.body.innerText.slice(0, 1200),
    elements: out, errors,
  };
}
"""


async def observe(page) -> dict:
    # A click/Enter may still be navigating; wait for the page to settle and retry.
    for attempt in range(4):
        try:
            await page.wait_for_load_state("domcontentloaded")
            return await page.evaluate(OBSERVE_JS)
        except Exception as e:
            if "context was destroyed" not in str(e) or attempt == 3:
                raise
            await page.wait_for_timeout(200)


def compact(state: dict) -> str:
    """Short text rendering used in prompts and logs."""
    lines = [f"URL: {state['url']}", f"Title: {state['title']}"]
    if state["errors"]:
        lines.append("Visible errors: " + " | ".join(state["errors"]))
    lines.append("Page text: " + " ".join(state["text"].split())[:500])
    lines.append("Interactive elements:")
    for e in state["elements"]:
        extra = f" value='{e['value']}'" if e["value"] else ""
        lines.append(f"  [{e['id']}] <{e['tag']}{'/' + e['type'] if e['type'] else ''}> '{e['name']}'{extra}")
    return "\n".join(lines)
