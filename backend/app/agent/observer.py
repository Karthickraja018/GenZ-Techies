"""Observe: turn the current page into a compact state the decider can reason about.

Every visible interactive element gets a data-pp-id so actions can target it reliably (the decider never writes
selectors or code). Controls are found by tag, ARIA role, tab stop, click handler and pointer cursor, inside open
shadow roots and in every frame of the page. A page with more controls than MAX_ELEMENTS keeps the ones on screen
first (`truncated` says so), because a model with a small input limit cannot read a thousand links.

Sizes are in device pixels, what the person sees: a participant at 200% zoom sees every control twice as large.
"""
import os

DEFAULT_MAX_ELEMENTS = 80
MAX_FRAMES = 6
FRAME_ELEMENTS = 30

OBSERVE_JS = """
(opts) => {
  const TAGGED = 'a[href],button,input,select,textarea,summary,[role=button],[role=link],[role=checkbox],' +
    '[role=radio],[role=menuitem],[role=tab],[role=switch],[role=option],[role=combobox],[tabindex],[onclick],' +
    '[contenteditable=""],[contenteditable=true]';
  const FOCUSABLE = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[contenteditable=""],' +
    '[contenteditable=true],[tabindex]';
  const POINTER_TAGS = 'div,span,li,img,svg,td,p,label,i,section,article,h1,h2,h3,h4,h5,h6';
  const dpr = window.devicePixelRatio || 1;
  const found = new Set();
  const byCursor = new Set();
  const walk = (root) => {
    root.querySelectorAll(TAGGED).forEach(el => found.add(el));
    let scanned = 0;
    for (const el of root.querySelectorAll(POINTER_TAGS)) {  // clickable without a tag, role or tab stop
      if (++scanned > 4000) break;
      if (found.has(el)) continue;
      const cs = getComputedStyle(el);
      if (cs.cursor !== 'pointer' || cs.pointerEvents === 'none') continue;
      const parent = el.parentElement;
      if (parent && getComputedStyle(parent).cursor === 'pointer') continue;  // only the outermost
      found.add(el); byCursor.add(el);
    }
    root.querySelectorAll('*').forEach(el => { if (el.shadowRoot) walk(el.shadowRoot); });
  };
  walk(document);

  const seen = [];
  for (const el of found) {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || cs.visibility === 'hidden' || cs.display === 'none') continue;
    const inView = r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth;
    seen.push({el, r, inView});
  }
  seen.sort((a, b) => (a.el.compareDocumentPosition(b.el) & 4) ? -1 : 1);  // page order
  let keep = seen;
  if (seen.length > opts.max) {  // what is on screen first, then the rest in page order
    const chosen = new Set([...seen.filter(s => s.inView), ...seen.filter(s => !s.inView)].slice(0, opts.max));
    keep = seen.filter(s => chosen.has(s));
  }
  let id = opts.start;
  const out = keep.map(({el, r, inView}) => {
    id += 1;
    el.setAttribute('data-pp-id', id);
    const root = el.getRootNode();
    const labelEl = el.id && root.querySelector ? root.querySelector('label[for="' + CSS.escape(el.id) + '"]') : null;
    const wrapped = el.closest ? el.closest('label') : null;
    const name = (el.getAttribute('aria-label') || (labelEl && labelEl.innerText) || el.innerText ||
                  el.placeholder || el.value || el.getAttribute('alt') || el.title || '').trim();
    const focusable = el.matches(FOCUSABLE) && !el.disabled && el.getAttribute('tabindex') !== '-1';
    return {
      id, tag: el.tagName.toLowerCase(), type: el.type || null, name: name.slice(0, 80),
      role: el.getAttribute('role'),
      placeholder: el.placeholder || null, value: (el.type === 'password' ? '' : (el.value || '')).slice(0, 40),
      filled: !!el.value,
      has_label: !!(labelEl || wrapped || el.getAttribute('aria-label') || el.getAttribute('aria-labelledby')),
      w: Math.round(r.width * dpr), h: Math.round(r.height * dpr),
      focusable, in_view: inView, mouse_only: byCursor.has(el) || (!!el.getAttribute('onclick') && !focusable),
    };
  });

  const messages = new Set();
  const addMessages = (root) => {
    root.querySelectorAll('.err,.error,[role=alert],[aria-live=assertive],[class*="error" i],[class*="invalid" i],' +
      '.alert-danger').forEach(e => { if (e.getClientRects().length) messages.add(e.innerText.trim()); });
    root.querySelectorAll('input:user-invalid,select:user-invalid,textarea:user-invalid').forEach(e => {
      if (e.validationMessage) messages.add(e.validationMessage);
    });
  };
  addMessages(document);
  return {
    url: location.href, title: document.title,
    text: opts.top ? document.body.innerText.slice(0, 1200) : '',
    elements: out, total: seen.length, errors: [...messages].filter(Boolean).map(m => m.slice(0, 300)),
  };
}
"""


def max_elements() -> int:
    try:
        return max(10, int(os.environ.get("MAX_ELEMENTS", DEFAULT_MAX_ELEMENTS)))
    except ValueError:
        return DEFAULT_MAX_ELEMENTS


def frames_of(page) -> list:
    """The frames that are observed, main frame first. Their order is the `frame` number of each element."""
    return [f for f in page.frames if not f.is_detached()][:MAX_FRAMES]


async def _collect(page) -> dict:
    frames = frames_of(page)
    cap = max_elements()
    state = await frames[0].evaluate(OBSERVE_JS, {"start": 0, "max": cap, "top": True})
    state["frames"] = [frames[0].url]
    for el in state["elements"]:
        el["frame"] = 0
    total = state.pop("total")
    for frame in frames[1:]:  # embedded content (a payment form, a chat widget) is part of the screen
        if frame.url in ("", "about:blank"):
            continue
        try:
            sub = await frame.evaluate(OBSERVE_JS, {"start": state["elements"][-1]["id"] if state["elements"] else 0,
                                                    "max": FRAME_ELEMENTS, "top": False})
        except Exception:  # a frame that navigated or closed meanwhile
            continue
        for el in sub["elements"]:
            el["frame"] = len(state["frames"])
        state["frames"].append(frame.url)
        state["elements"] += sub["elements"]
        state["errors"] += [m for m in sub["errors"] if m not in state["errors"]]
        total += sub["total"]
    state["total_elements"] = total
    state["truncated"] = total > len(state["elements"])
    return state


async def observe(page) -> dict:
    # A click/Enter may still be navigating; wait for the page to settle and retry.
    for attempt in range(4):
        try:
            await page.wait_for_load_state("domcontentloaded")
            return await _collect(page)
        except Exception as e:
            if "context was destroyed" not in str(e) or attempt == 3:
                raise
            await page.wait_for_timeout(200)


def locate(page, state: dict, target: int):
    """The Playwright locator of element `target` of this state, in its own frame."""
    element = next((e for e in state["elements"] if e["id"] == target), None)
    frames = frames_of(page)
    frame = frames[0]
    if element and element.get("frame"):
        wanted = state["frames"][element["frame"]]
        frame = next((f for f in frames[1:] if f.url == wanted), None)
        if frame is None:
            raise LookupError("the frame holding this control is gone")
    return frame.locator(f"[data-pp-id='{target}']"), frame


def compact(state: dict) -> str:
    """Short text rendering used in prompts and logs."""
    lines = [f"URL: {state['url']}", f"Title: {state['title']}"]
    if state["errors"]:
        lines.append("Visible errors: " + " | ".join(state["errors"]))
    lines.append("Page text: " + " ".join(state["text"].split())[:500])
    lines.append("Interactive elements:")
    for e in state["elements"]:
        extra = f" value='{e['value']}'" if e["value"] else ""
        if not e["value"] and e.get("filled"):
            extra = " (filled)"  # a password: its value is never read, but the participant must see it is not empty
        lines.append(f"  [{e['id']}] <{e['tag']}{'/' + e['type'] if e['type'] else ''}> '{e['name']}'{extra}")
    if state.get("truncated"):
        lines.append(f"  ({state['total_elements'] - len(state['elements'])} more controls, mostly off screen, not "
                     "listed: scroll to reach them)")
    return "\n".join(lines)
