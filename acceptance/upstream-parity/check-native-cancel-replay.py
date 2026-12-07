"""A cancelled causal tool call must not regain side effects on replay."""
import asyncio
import json
from types import SimpleNamespace

from agentscope.message import TextBlock, ToolResultState
from agentscope.tool import ToolResponse
from qwenpaw.tool_calls import ToolCoordinator


async def main():
    coordinator = ToolCoordinator(cancel_grace_period_secs=.05)
    started = asyncio.Event()
    executions = 0
    call = SimpleNamespace(id="alan-cancel-replay", name="controlled_test", input={})

    async def tool(tool_call):
        nonlocal executions
        executions += 1
        started.set()
        await asyncio.sleep(20)
        yield ToolResponse(id=tool_call.id, content=[TextBlock(type="text", text="done")])

    async def collect(session="first"):
        return [item async for item in coordinator.execute(call, tool, session_id=session,
            agent_id="acceptance", root_session_id=session)]

    task = asyncio.create_task(collect())
    await asyncio.wait_for(started.wait(), 2)
    await coordinator.cancel(call.id, force=True)
    results = await asyncio.wait_for(task, 2)
    replay = await asyncio.wait_for(collect(), 2)
    assert executions == 1, "A cancelled call executed its side effects twice"
    assert results[-1].state == replay[-1].state == ToolResultState.INTERRUPTED
    # A tombstone from a different session must not be reused as its result.
    started.clear()
    other = asyncio.create_task(collect("second"))
    await asyncio.wait_for(started.wait(), 2)
    assert executions == 2
    await coordinator.cancel(call.id, force=True)
    await other
    print(json.dumps({"cancelledReplayExecutions":1,"otherSessionIndependent":True}))


asyncio.run(main())
