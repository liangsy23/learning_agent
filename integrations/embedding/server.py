"""Local, OpenAI-compatible BGE embeddings. No hosted API or sample vectors."""
import os
import secrets
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import torch
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from transformers import AutoModel, AutoTokenizer

MODEL = "BAAI/bge-small-zh-v1.5"
lock = threading.Lock()
tokenizer = model = None


@asynccontextmanager
async def lifespan(app):
    global model, tokenizer
    directory = os.environ["ALAN_EMBEDDING_MODEL_DIR"]
    torch.set_num_threads(int(os.getenv("ALAN_EMBEDDING_THREADS", "2")))
    tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
    model = AutoModel.from_pretrained(directory, local_files_only=True, trust_remote_code=False, use_safetensors=True).eval()
    yield


app = FastAPI(lifespan=lifespan)


class Input(BaseModel):
    model: str
    input: str | list[str]
    encoding_format: str = "float"
    dimensions: int | None = None


def authorize(authorization):
    key = Path(os.environ["ALAN_EMBEDDING_KEY_FILE"]).read_text(encoding="utf8").strip()
    if not authorization or not secrets.compare_digest(authorization, "Bearer " + key):
        raise HTTPException(401, "Embedding access key required")


@app.get("/health/ready")
def ready():
    return {"ready": model is not None, "model": MODEL, "dimensions": 512, "max_input_tokens": 512}


@app.post("/v1/embeddings")
def embeddings(body: Input, authorization: str | None = Header(default=None)):
    authorize(authorization)
    if body.model != MODEL or body.dimensions not in (None, 512) or body.encoding_format != "float":
        raise HTTPException(400, "This service provides BAAI/bge-small-zh-v1.5, 512 dimensions, float encoding")
    texts = [body.input] if isinstance(body.input, str) else body.input
    if not texts or len(texts) > 32 or any(not s.strip() or len(s) > 20000 for s in texts):
        raise HTTPException(400, "Provide 1–32 nonempty text inputs")
    with lock, torch.inference_mode():
        encoded = tokenizer(texts, padding=True, truncation=False, return_tensors="pt")
        if encoded["input_ids"].shape[1] > 512:
            raise HTTPException(400, "Input exceeds 512 model tokens; reduce knowledge-base chunk size and re-index")
        vectors = torch.nn.functional.normalize(model(**encoded).last_hidden_state[:, 0], p=2, dim=1)
        tokens = int(encoded["attention_mask"].sum())
        return {"object": "list", "model": MODEL, "data": [{"object": "embedding", "index": i, "embedding": row.tolist()} for i, row in enumerate(vectors)],
                "usage": {"prompt_tokens": tokens, "total_tokens": tokens}}
