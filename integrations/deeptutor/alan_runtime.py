"""Keep the native app; expose its actual retriever to the owned 阿蓝 bridge."""
import os
import secrets
from fastapi import Header, HTTPException, Request
from pydantic import BaseModel, Field
from deeptutor.api.main import app
from deeptutor.tools.rag_tool import rag_search
from deeptutor.agents.research import pipeline as research_pipeline
from research_support import install_research_reading
from terra_search import install_terra_search
from execution_support import install_exec_environment
from deeptutor.services.sandbox.service import SandboxService
from deeptutor.runtime import request_contracts
from deeptutor.capabilities.mastery.loop import MasteryLoopCapability
from deeptutor.capabilities.mastery.pipeline import MasteryLoopPipeline
from mastery_support import install_mastery_feedback

# Pinned DeepTutor 1.7.4 excludes web_fetch from research blocks even when
# requested. Reuse its real reader and citation path in the 阿蓝 runtime;
# the independent original process keeps its original composition policy.
install_research_reading(research_pipeline)
install_terra_search()
install_exec_environment(SandboxService)
install_mastery_feedback(request_contracts, MasteryLoopCapability, MasteryLoopPipeline)

class Query(BaseModel):
    query: str = Field(min_length=1, max_length=16000)
    knowledge: str = Field(min_length=1, max_length=240)

def require_bridge(authorization: str | None):
    key = os.getenv("DEEPTUTOR_BRIDGE_KEY", "")
    if not key or not authorization or not secrets.compare_digest(authorization, "Bearer " + key):
        raise HTTPException(401, "Native bridge access required")


@app.post("/internal/alan/slides", include_in_schema=False)
async def legacy_slides(request: Request, authorization: str | None = Header(default=None)):
    require_bridge(authorization)
    from slide_support import render
    return await render(request)


@app.post("/internal/alan/rag", include_in_schema=False)
async def retrieve(body: Query, authorization: str | None = Header(default=None)):
    require_bridge(authorization)
    # This returns the real native passages, not an invented retrieval answer.
    return await rag_search(body.query, body.knowledge, rewrite=False, top_k=5)
