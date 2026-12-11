"""Start the real application/worker with an isolated pedagogical clock for QA."""
import asyncio
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from urllib.parse import urlsplit


if __name__ == "__main__":
    if not urlsplit(os.environ["DATABASE_URL"]).path.startswith("/alan_journey_"):
        raise RuntimeError("Use a separate journey test database")
    clock_file = Path(os.environ["ALAN_JOURNEY_CLOCK"])
    from learning import advice_api, exams, followup_api, followup_evidence, planning_tools
    def read_clock():
        return int(clock_file.read_text(encoding="ascii").strip())
    clock = SimpleNamespace(time=read_clock)
    for module in (advice_api, exams, followup_api, followup_evidence, planning_tools):
        module.time = clock
    if sys.argv[1:] == ["api"]:
        import uvicorn
        from sqlalchemy import update
        from learning import agent_api, agent_store
        from learning.agent_schema import runs
        def enqueue_at_teaching_time(db, *args, **kwargs):
            row, created = agent_store.enqueue(db, *args, **kwargs)
            if created:
                # Grade recall is bounded by the student's request time. Keep
                # leases, retry heartbeats and native transports on real time.
                db.execute(update(runs).where(runs.c.id == row.id).values(created=read_clock() * 1000))
                row = agent_store.owned_run(db, row.owner, row.id)
            return row, created
        agent_api.enqueue = followup_api.enqueue = enqueue_at_teaching_time
        uvicorn.run("learning.main:app", host="0.0.0.0", port=8010, access_log=False)
    elif sys.argv[1:] == ["worker"]:
        from learning.agent_worker import main
        asyncio.run(main())
    else:
        raise ValueError("Expected api or worker")
