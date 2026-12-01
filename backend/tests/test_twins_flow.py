"""Two sessions through the real pipeline and browser. The LLM is a scripted stand-in that sees only
the prompt, so we can check exactly what behavioural history reaches a decision."""
import asyncio
import json
import re
import time

from app.behaviour import compare, context, memory, registry
from app.behaviour.models import TwinProfile
from app.llm.gateway import Meta
from app.pipeline import execute_run
from app.runs import snapshot_twins
from app.store import LocalStore
from fakes import FakeLLM, ScriptedUser
from run_agent import serve_shop

ELEMENT = re.compile(r"^  \[(\d+)\] <([a-z]+)(?:/[^>]+)?> '(.*?)'( value=.*)?$", re.M)


class FakeGateway(FakeLLM):
    """Also decides each action, from the prompt alone."""

    def __init__(self):
        super().__init__()
        self.decisions = []

    async def complete(self, role, schema, system, prompt, check=None, **kwargs):
        if role != "decide":
            return await super().complete(role, schema, system, prompt, check=check, **kwargs)
        self.decisions.append(prompt)
        state = {"url": re.search(r"URL: (\S+)", prompt).group(1),
                 "elements": [{"id": int(i), "tag": tag, "name": name, "placeholder": name, "filled": bool(value)}
                              for i, tag, name, value in ELEMENT.findall(prompt)]}
        history = json.JSONDecoder().raw_decode(prompt.split("RECENT HISTORY:\n")[1])[0]
        journey = {"id": "buy", "test_data": json.JSONDecoder().raw_decode(
            prompt.split("TEST DATA you may use: ")[1])[0]}
        action = schema.model_validate(ScriptedUser().choose(journey, state, history))
        check(action)
        return action, Meta("fake", "fake", None, 0)


class CountingStore(LocalStore):
    reads = 0

    async def list_observations(self, twin_id):
        self.reads += 1
        return await super().list_observations(twin_id)


async def session(store, shop, run_id, use_history=True):
    gateway = FakeGateway()
    request = {"journey": "buy", "personas": ["first_time"], "twins": ["first_time"],
               "version": "v1", "use_history": use_history,
               "twin_snapshots": await snapshot_twins(store, ["first_time"], "buy", use_history)}
    await store.create_run({"id": run_id, "status": "running", "request": request, "summary": [], "error": None,
                            "finding_count": None, "created_at": time.time(), "claimed_by": "t",
                            "heartbeat_at": time.time(), "finished_at": None})
    store.reads = 0
    await execute_run(store, await store.get_run(run_id), gateway, shop)
    done = await store.get_run(run_id)
    assert done["status"] == "done", done["error"]
    return done, gateway.decisions


def test_second_session_receives_only_accepted_history(tmp_path):
    async def go():
        store, shop = CountingStore(tmp_path), serve_shop() + "/v1"
        first, prompts = await session(store, shop, "s1")
        assert first["summary"][0]["outcome"] == "completed"
        assert not any("VALIDATED HISTORY" in p for p in prompts)
        assert store.reads == 0  # recording does not read, and decisions never query history

        persona_run = (await store.get_persona_runs("s1"))[0]
        assert persona_run["snapshot"]["twin"] == {**persona_run["snapshot"]["twin"], "id": "first_time", "version": 1}
        observations = await store.list_observations("first_time")
        by_type = {o["observation_type"]: o for o in observations}
        assert {"interaction_failure", "error_recovery"} <= set(by_type)
        for ref in by_type["interaction_failure"]["evidence"]:
            assert await store.get_screenshot("s1", *ref.split("/"))
        (metric,) = await store.list_twin_metrics("first_time")
        assert metric["metrics"]["status"] == "measured" and metric["history_used"] is False

        # pending history is not knowledge yet
        _, prompts = await session(store, shop, "s2")
        assert not any("VALIDATED HISTORY" in p for p in prompts)

        await memory.validate(store, "first_time", by_type["interaction_failure"]["id"], "accepted", "seen", "qa")
        await memory.validate(store, "first_time", by_type["error_recovery"]["id"], "rejected", "not so", "qa")
        third, prompts = await session(store, shop, "s3")
        assert all("interaction_failure:no_visible_change" in p for p in prompts)
        assert not any("error_recovery:" in p for p in prompts)
        assert (await store.get_persona_runs("s3"))[0]["events"][0]["llm"]["history_patterns"] == 1

        _, baseline = await session(store, shop, "s4", use_history=False)
        assert not any("VALIDATED HISTORY" in p for p in baseline)

        # a later version never rewrites a finished run
        twin = await store.get_twin("first_time")
        profile = TwinProfile.model_validate(twin["profile"])
        profile.tendencies.patience = 5
        await registry.add_version(store, twin, profile, "test", [])
        assert (await store.get_run("s3"))["request"]["twin_snapshots"] == third["request"]["twin_snapshots"]
        assert third["request"]["twin_snapshots"]["first_time"]["persona"]["twin"]["patience"] == 55

        report = await compare.compare(store, await store.get_run("s1"), await store.get_run("s3"))
        assert report["comparable"] and report["twins"][0]["delta"]["interaction_count"] == 0
        assert report["twins"][0]["b"]["history_patterns_applied"] == 1
        assert report["findings"]["in_both"] > 0
        added = len(context.prompt_block(third["request"]["twin_snapshots"]["first_time"]["context"], "product.html"))
        print(f"history block: {added} characters (about {added // 4} tokens) per decision")
        assert added < 1500

    asyncio.run(go())
