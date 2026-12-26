"""Use the project indexer and, when configured, local study turns."""
import asyncio
import os
from contextlib import asynccontextmanager, suppress

from learning import local_model
from learning.library_index import worker
from learning.main import app

original_lifespan = app.router.lifespan_context


@asynccontextmanager
async def lifespan(application):
    async with original_lifespan(application):
        tasks = [asyncio.create_task(worker())]
        if local_model.enabled(local_model.URL):
            import local_study
            tasks.append(asyncio.create_task(local_study.worker()))
            if os.getenv("DEEPTUTOR_BRIDGE_KEY"):
                from learning import agent_knowledge
                tasks.append(asyncio.create_task(agent_knowledge.worker()))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError):
                    await task


app.router.lifespan_context = lifespan
