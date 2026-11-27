"""Accessibility scan with axe-core (vendored). Automated checks only: not a WCAG compliance claim."""
from pathlib import Path

AXE_SRC = (Path(__file__).parent.parent.parent / "vendor" / "axe.min.js").read_text(encoding="utf-8")

RUN_AXE = """async () => {
  const r = await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa', 'best-practice']}});
  return r.violations.map(v => ({
    id: v.id, impact: v.impact, help: v.help, description: v.description, helpUrl: v.helpUrl,
    nodes: v.nodes.slice(0, 5).map(n => ({html: n.html.slice(0, 160), target: n.target.join(' '), summary: (n.failureSummary || '').slice(0, 240)})),
    node_count: v.nodes.length,
  }));
}"""


async def scan(page) -> list[dict]:
    """Run axe on the current page and return the violations."""
    await page.evaluate(AXE_SRC)
    return await page.evaluate(RUN_AXE)
