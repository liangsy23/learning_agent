"""Single-user, loopback-only DeepTutor services for local workspace development."""
import os
import shutil
from pathlib import Path

from fastapi import APIRouter, FastAPI

home = Path(os.environ["DEEPTUTOR_HOME"])
config = home / "data/user/settings/main.yaml"
config.parent.mkdir(parents=True, exist_ok=True)
if not config.exists():
    config.write_text("system: {language: zh}\n", encoding="utf-8")

from deeptutor.api.routers import co_writer, file_preview, reading

if not shutil.which("soffice"):
    from slides import render

    # Retain DeepTutor's upload checks, response headers and status codes.
    file_preview.render_office_pdf = render

app = FastAPI(openapi_url=None)
prefix = "/" + os.environ["ALAN_LOCAL_WORKSPACE_KEY"] + "/api"
for module, path, allowed in [
    (reading, "/reading", {"/materials", "/materials/{material_id}", "/materials/{material_id}/units/{locator}",
                          "/materials/{material_id}/annotations",
                          "/materials/{material_id}/annotations/{annotation_id}"}),
    (co_writer, "", {"/documents", "/documents/{doc_id}"}),
    (file_preview, "/file-preview", {"/pdf"}),
]:
    router = APIRouter()
    router.routes.extend(r for r in module.router.routes if r.path in allowed
                         and not (r.path == "/materials/{material_id}" and "GET" not in r.methods)
                         and not (module is file_preview and "GET" in r.methods))
    app.include_router(router, prefix=prefix + path)

if os.environ.get("ALAN_LOCAL_EMBEDDING_KEY"):
    import local_rag
    local_rag.install(app, prefix)
