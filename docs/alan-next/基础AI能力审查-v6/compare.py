"""Optional same-model control for Alan v6.

Use a dedicated QwenPaw process with its configured provider. Pass --run-synthetic
and pipe in the v6 probe.py --prompts JSON. Sends 22 billable synthetic requests.
Does not run the console agent, create a user message, or invoke its tools.
"""
import sys, json, hashlib
if __name__ != "__main__" or sys.argv[1:] != ["--run-synthetic"]:
    raise SystemExit("Optional, networked model comparison. See README.md.")
cases = json.load(sys.stdin)
digest = hashlib.sha256(json.dumps(cases, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
if digest != "1d73a5686f30013531b05a98ba631984487a5634520a409fcab1f6764318394f":
    raise SystemExit("Inputs differ from the reviewed synthetic probe. Nothing was sent.")

import logging,sys,contextlib,io,os
logging.disable(logging.CRITICAL)
def protect(event,args):
 if event=='open' and isinstance(args[0],(str,bytes)) and (args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)) and not os.fsdecode(args[0]).startswith(('/tmp/','/dev/null')):
  if sys._getframe(1).f_code.co_name != '_open_lock':raise PermissionError('read only audit')
 if event in ('os.rename','os.remove','os.rmdir','os.chmod','os.symlink','os.mkdir') and isinstance(args[0],(str,bytes)) and not os.fsdecode(args[0]).startswith('/tmp/') and not(event=='os.mkdir' and os.path.isdir(args[0])):
  if not (event=='os.remove' and sys._getframe(2).f_code.co_name=='_close_readers'):raise PermissionError('read only audit')
sys.addaudithook(protect)
try:
 with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
  from qwenpaw.providers.provider_manager import ProviderManager
  p=ProviderManager.get_instance()
  slot=p.get_active_model()
  provider=p.get_provider(slot.provider_id)
  model=provider.resolve_model_info(slot.model)
  client=p.get_active_chat_model()
except Exception as e:
 import traceback
 print('cannot load',type(e).__name__,[(r.name,r.lineno) for r in traceback.extract_tb(e.__traceback__)[-5:]])
 sys.exit(1)
import asyncio,json,time
from agentscope.message import UserMsg
async def ask(label,content,limit=128):
 start=time.monotonic()
 try:
  r=await asyncio.wait_for(client([UserMsg(name='user',content=content)],disable_thinking=True,max_tokens=limit,temperature=0),50)
  answer=''
  async def results():
   if hasattr(r,'__aiter__'):
    async for chunk in r: yield chunk
   else: yield r
  async for chunk in results():
   out=''.join(a.get('text','') for item in chunk.content for a in [item if isinstance(item,dict) else item.model_dump()] if a.get('type','')=='text')
   if out: answer=out
  print(json.dumps(dict(case=label,text=answer,sec=round(time.monotonic()-start,2)),ensure_ascii=False),flush=True)
 except Exception as ex:
  import traceback
  if hasattr(ex,'errors'): print([(e['loc'],e['type']) for e in ex.errors()][:5])
  print('ERR',label,type(ex).__name__,getattr(ex,'status_code',None),[(f.name,f.lineno) for f in traceback.extract_tb(ex.__traceback__)[-4:]],flush=True)

from agentscope.message import DataBlock,Base64Source,TextBlock

async def compare():
 print(json.dumps(dict(active_model=slot.model,supports_image=getattr(model,'supports_image',None),
                       synthetic_sha256=digest)),flush=True)
 for key in ('pdf','md','md_keyword','csv','pdf_pg_compare'):
  for ix in [0,1]:
   await ask(key+'_'+str(ix),cases[key][ix])
 q=cases['visual_input']
 await ask("vision_0",q)
 await ask("vision_1",[TextBlock(text=q),DataBlock(source=Base64Source(data=cases["pic"],media_type="image/png"),name="page2.png")])
 for name in ('fit1','fit2'):
  await ask(name,cases[name],350)
 for name in ('hint','solve','lang','cite'):
  for i,q in enumerate(cases[name]):
   await ask(name+'_'+str(i),q,280)
asyncio.run(compare())
