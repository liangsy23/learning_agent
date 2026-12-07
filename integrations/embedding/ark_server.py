"""Text-batch adapter for Ark's joint multimodal embedding endpoint.

Each source text gets its own upstream request. Sending all texts as one Ark
multimodal input would fuse different document chunks into a single vector.
"""
import asyncio
from contextlib import asynccontextmanager
import hmac
import math
import os
from pathlib import Path

import httpx
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

MODEL=os.getenv('ARK_EMBEDDING_MODEL','doubao-embedding-vision-251215')
DIMENSIONS=2048
ENDPOINT='https://ark.cn-beijing.volces.com/api/v3/embeddings/multimodal'


class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')
    model:str
    input:list[str] | str
    dimensions:int=Field(default=DIMENSIONS,ge=DIMENSIONS,le=DIMENSIONS)
    encoding_format:str=Field(default='float',pattern='^float$')

    @field_validator('input')
    @classmethod
    def valid_texts(cls,value):
        texts=[value] if isinstance(value,str) else value
        if not 1<=len(texts)<=32 or any(not s.strip() or len(s)>64000 for s in texts):
            raise ValueError('Provide 1 to 32 nonempty text chunks, each at most 64000 characters')
        return texts


def secret(name):
    path=os.environ.get(name)
    if not path:
        raise RuntimeError(name+' is required')
    value=Path(path).read_text(encoding='utf8').strip()
    if not value:
        raise RuntimeError(name+' is empty')
    return value


@asynccontextmanager
async def lifespan(app):
    app.state.client_key=secret('ALAN_EMBEDDING_KEY_FILE')
    app.state.ark_key=secret('ARK_EMBEDDING_KEY_FILE')
    app.state.slots=asyncio.Semaphore(4)
    async with httpx.AsyncClient(trust_env=False,timeout=60) as client:
        app.state.http=client
        yield


app=FastAPI(lifespan=lifespan)


async def embed_one(client,key,model,text,slots):
    async with slots:
        for attempt in range(3):
            try:
                response=await client.post(ENDPOINT,headers={'Authorization':'Bearer '+key},json={
                    'model':model,'dimensions':DIMENSIONS,'encoding_format':'float',
                    'input':[{'type':'text','text':text}],
                })
            except httpx.HTTPError:
                if attempt<2:
                    await asyncio.sleep(2**attempt)
                    continue
                raise HTTPException(502,'Embedding provider could not be reached') from None
            if response.status_code in (429,500,502,503,504) and attempt<2:
                await asyncio.sleep(2**attempt)
                continue
            if not response.is_success:
                # Never expose provider response bodies, request headers, or keys.
                raise HTTPException(502,f'Embedding provider returned HTTP {response.status_code}')
            try:
                result=response.json()
                vector=result['data']['embedding']
                if len(vector)!=DIMENSIONS or any(type(v) not in (float,int) or not math.isfinite(v) for v in vector) or not any(vector):
                    raise ValueError('Invalid vector')
                return vector,int((result.get('usage') or {}).get('total_tokens',0))
            except (KeyError,TypeError,ValueError):
                raise HTTPException(502,'Embedding provider returned an invalid vector') from None


@app.get('/health/ready')
def ready():
    # Startup verifies configuration. Real connectivity is checked by a real
    # embedding request, not asserted on the basis of loaded credentials.
    return {'configured':True,'model':MODEL,'dimensions':DIMENSIONS}


@app.post('/v1/embeddings')
async def embeddings(body:Input,authorization:str|None=Header(default=None)):
    if not hmac.compare_digest(authorization or '', 'Bearer '+app.state.client_key):
        raise HTTPException(401,'Embedding access key required')
    if body.model!=MODEL:
        raise HTTPException(400,'Embedding model does not match this service')
    rows=await asyncio.gather(*(embed_one(app.state.http,app.state.ark_key,MODEL,text,app.state.slots) for text in body.input))
    tokens=sum(row[1] for row in rows)
    return {'object':'list','model':MODEL,'data':[{'object':'embedding','index':i,'embedding':row[0]} for i,row in enumerate(rows)],'usage':{'prompt_tokens':tokens,'total_tokens':tokens}}
