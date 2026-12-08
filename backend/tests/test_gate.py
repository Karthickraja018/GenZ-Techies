"""The release gate: its rules, and a whole comparison of two shop builds with the model faked."""
import asyncio
import shutil
import sys
from pathlib import Path

from app import config, gate
from app.agent.observer import compact
from app.egress import EgressProxy
from app.store import LocalStore

sys.path.insert(0, str(Path(__file__).parent))
import ux_gate
from fakes import FakeLLM, ScriptedUser


def _run(outcomes: dict, status: str = "done", error=None) -> dict:
    return {"status": status, "error": error,
            "summary": [{"persona": p, "outcome": o, "reason": f"why {o}"} for p, o in outcomes.items()]}


def _finding(key: str, severity: str = "high", verdict: str = "kept", ident: str = "F-001") -> dict:
    return {"id": ident, "key": key, "severity": severity, "title": f"Title {key}", "page": "cart.html",
            "detail": "d", "suggested_fix": "f", "verification": {"verdict": verdict}, "evidence": []}


def _report(*findings, warnings=()) -> dict:
    return {"findings": list(findings), "warnings": list(warnings)}


ALL = {"a": "completed", "b": "completed"}


def _judge(after=ALL, before=ALL, new=(), old=()):
    return gate.judge(_run(before), _report(*old), _run(after), _report(*new))


def test_fewer_participants_finishing_fails():
    result = _judge(after={"a": "completed", "b": "blocked"})
    assert result["verdict"] == "fail" and result["regressed"] == ["b"]
    assert result["completed"] == {"baseline": 2, "candidate": 1}


def test_the_same_result_passes():
    stuck = {"a": "completed", "b": "abandoned"}
    assert _judge(after=stuck, before=stuck, old=[_finding("k")], new=[_finding("k")])["verdict"] == "pass"


def test_only_a_new_confirmed_serious_finding_fails():
    assert _judge(new=[_finding("k")])["verdict"] == "fail"
    assert _judge(new=[_finding("k", severity="medium")])["verdict"] == "pass"
    unconfirmed = _judge(new=[_finding("k", verdict="not checked")])
    assert unconfirmed["verdict"] == "pass" and len(unconfirmed["unconfirmed_findings"]) == 1
    # two findings of one report sharing a key are numbered; the second is not a new problem
    assert _judge(old=[_finding("k")], new=[_finding("k"), _finding("k|2")])["verdict"] == "pass"


def test_tool_faults_never_fail_a_build():
    errored = _judge(after={"a": "completed", "b": "error"})
    assert errored["verdict"] == "inconclusive" and errored["regressed"] == []
    broken = gate.judge(_run(ALL), _report(), _run({}, status="failed", error="no model"), None)
    assert broken["verdict"] == "inconclusive" and any("no model" in g for g in broken["gaps"])
    # an incomplete baseline would make old findings look new
    thin = gate.judge(_run(ALL), _report(warnings=["one session was not analysed"]), _run(ALL), _report(_finding("k")))
    assert thin["verdict"] == "inconclusive" and thin["new_findings"] == []


def test_the_comment_cannot_mention_people_or_inject_html():
    finding = _finding("k") | {"title": "@octocat <img src=x> [here](http://x) | `tick`"}
    text = gate.render(_judge(new=[finding]), {"name": "Buy"}, {}, {}, blocking=False)
    assert text.startswith(gate.MARKER) and "does not block" in text
    assert "@octocat" not in text and "<img" not in text and " [here]" not in text


def test_a_filled_password_field_is_not_shown_as_empty():
    field = {"id": 1, "tag": "input", "type": "password", "name": "Password", "value": "", "filled": True}
    state = {"url": "u", "title": "t", "errors": [], "text": "", "elements": [field]}
    assert "'Password' (filled)" in compact(state)
    field["filled"] = False
    assert "(filled)" not in compact(state)


def test_the_proxy_closes_even_when_a_connection_is_never_read():
    async def flood(reader, writer):
        try:
            while True:
                writer.write(b"x" * 65536)
                await writer.drain()
        except Exception:
            pass

    async def main():
        site = await asyncio.start_server(flood, "127.0.0.1", 0)
        proxy = await EgressProxy(public=lambda ip: True).start()
        _, writer = await asyncio.open_connection("127.0.0.1", proxy.port)
        writer.write(f"CONNECT 127.0.0.1:{site.sockets[0].getsockname()[1]} HTTP/1.1\r\n\r\n".encode())
        await asyncio.sleep(1)  # unread data piles up on the way to this client
        try:
            await asyncio.wait_for(proxy.close(), 10)
        finally:
            writer.transport.abort()
            site.close()

    asyncio.run(main())


def test_a_broken_order_button_is_caught(tmp_path, monkeypatch):
    monkeypatch.setattr("app.pipeline.LLMDecider", lambda gateway: ScriptedUser())
    good, broken = config.SHOP / "v2", tmp_path / "broken"
    shutil.copytree(good, broken)
    page = broken / "checkout3.html"
    source = page.read_text(encoding="utf-8")
    assert "ev.preventDefault();" in source
    page.write_text(source.replace("ev.preventDefault();", "ev.preventDefault();return;"), encoding="utf-8")

    async def compare(candidate, out):
        return await ux_gate.check(LocalStore(out / "runs"), FakeLLM(vision=True), good, candidate, "buy",
                                   ["first_time"], out, True)

    result, comment = asyncio.run(compare(broken, tmp_path / "bad"))
    assert result["verdict"] == "fail" and result["regressed"] == ["first_time"], comment
    assert (tmp_path / "bad" / "evidence" / "first_time.jpg").stat().st_size > 0
    assert "0 of 1 simulated participants finished" in comment

    result, comment = asyncio.run(compare(good, tmp_path / "same"))
    assert result["verdict"] == "pass", comment
