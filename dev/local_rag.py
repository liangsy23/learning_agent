"""Connect the isolated DeepTutor catalog to the local Qwen and BGE servers."""
import os
from pathlib import Path
import secrets

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from deeptutor.services.config import get_model_catalog_service
from deeptutor.services.config.runtime_settings import get_runtime_settings_service


def configure():
    service = get_model_catalog_service()
    home = Path(os.environ["DEEPTUTOR_HOME"]).resolve()
    if not service.path.resolve().is_relative_to(home):
        raise RuntimeError("DeepTutor configuration outside the local workspace")
    catalog = service.load()
    for name, model, port, key, options in (
        ("llm", "qwen3-4b-instruct-2507", 18084, "ALAN_LOCAL_MODEL_KEY", {}),
        ("embedding", "BAAI/bge-small-zh-v1.5", 18085, "ALAN_LOCAL_EMBEDDING_KEY",
         {"dimension": 512, "batch_size": 1, "send_dimensions": False}),
    ):
        profile = "alan-local-" + name
        entry = catalog["services"][name]
        if any(item["id"] != profile for item in entry["profiles"]):
            raise RuntimeError("Unexpected provider in the local DeepTutor catalog")
        entry.update(active_profile_id=profile, active_model_id=profile, profiles=[{
            "id": profile, "name": "Local " + name, "binding": "openai", "batch_size": 1,
            "base_url": f"http://127.0.0.1:{port}/v1", "api_key": os.environ[key],
            "models": [{"id": profile, "model": model, **options}],
        }])
    service.save(catalog)
    settings = get_runtime_settings_service()
    settings.save_llamaindex({**settings.load_llamaindex(), "chunk_size": 320, "chunk_overlap": 40})


class Query(BaseModel):
    query: str = Field(min_length=1, max_length=16000)
    knowledge: str = Field(min_length=1, max_length=240)


def install(app, prefix):
    configure()
    from deeptutor.api.routers import knowledge
    from deeptutor.tools.rag_tool import rag_search
    from deeptutor.core.errors import AccessError

    @app.exception_handler(AccessError)
    async def access_error(request, exc):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    allowed = {("/knowledge-bases", "POST"), ("/knowledge-bases/{kb_name}", "GET"),
               ("/knowledge-bases/{kb_name}/progress", "GET"), ("/knowledge-bases/{kb_name}/retry", "POST")}
    kb = APIRouter()
    kb.routes.extend(r for r in knowledge.router.routes if any((r.path, m) in allowed for m in r.methods))
    if len(kb.routes) != len(allowed):
        raise RuntimeError("Unexpected DeepTutor knowledge API")
    app.include_router(kb, prefix=prefix)

    @app.post(prefix.removesuffix("/api") + "/internal/alan/rag")
    async def retrieve(body: Query, authorization: str = Header("")):
        if not secrets.compare_digest(authorization, "Bearer " + os.environ["DEEPTUTOR_BRIDGE_KEY"]):
            raise HTTPException(401, "Native bridge access required")
        return await rag_search(body.query, body.knowledge, rewrite=False, top_k=5)
