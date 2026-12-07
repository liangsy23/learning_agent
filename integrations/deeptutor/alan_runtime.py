"""Keep the native app; expose its actual retriever to the owned 阿蓝 bridge."""
import os
import secrets
from fastapi import Header, HTTPException
from pydantic import BaseModel, Field
from deeptutor.api.main import app
from deeptutor.tools.rag_tool import rag_search

class Query(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    knowledge: str = Field(min_length=1, max_length=240)

@app.post("/internal/alan/rag", include_in_schema=False)
async def retrieve(body: Query, authorization: str | None = Header(default=None)):
    key = os.getenv("DEEPTUTOR_BRIDGE_KEY", "")
    if not key or not authorization or not secrets.compare_digest(authorization, "Bearer " + key):
        raise HTTPException(401, "Native bridge access required")
    # This returns the real native passages, not an invented retrieval answer.
    return await rag_search(body.query, body.knowledge, rewrite=False, top_k=5)
