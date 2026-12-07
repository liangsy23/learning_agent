"""Real official filesystem MCP, independent native/app runtime and data copies.

Precondition: install the optional native MCP plugin, configure the four read
tools for the explicit identities, and start two read-only filesystem services.
Only experiment.md in the supplied QA-copy directories is written by this
harness. The agents may only read it. No simulated provider or echo server.
"""
import hashlib,json,os,time,uuid
from pathlib import Path
from urllib.parse import urlparse
import httpx

cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
native=os.environ['QP_NATIVE_ORIGIN']
assert all(urlparse(v).hostname in ('127.0.0.1','localhost') for v in (cfg['origin'],native))
out=Path(os.getenv('PARITY_OUT','.local/upstream-parity'));out.mkdir(parents=True,exist_ok=True)
dirs={'native':Path(os.environ['MCP_NATIVE_FIXTURES']).resolve(),'alan':Path(os.environ['MCP_ALAN_FIXTURES']).resolve()}
assert dirs['native']!=dirs['alan']
assert all(p.is_relative_to(out.resolve()) and p.name.startswith('mcp-files-') for p in dirs.values())
token=uuid.uuid4().hex[:10].upper()
fixture=Path('acceptance/upstream-parity/fixtures/reading.md').read_text(encoding='utf8').replace('7429',token)
correction='\n\n## 第四章：最新校准\n\n电压增益再次更正为G=1.6，取代之前所有增益；输出上限仍为6.8 V。\n本次实测：输入1.25 V时输出2.00 V；输入4 V时输出6.4 V。\n第三章验收标签、地点和保留句不变；仍没有校准日期或供电电流。\n'
report={'case':'real-MCP-continuous-course-reading','token':token,'checks':[],'paths':{k:str(p)for k,p in dirs.items()},'sides':{},'semanticReview':'pending','frontendReview':'pending'}
def checked(r):r.raise_for_status();return r.json()
def check(name,ok):report['checks'].append({'name':name,'passed':bool(ok)});assert ok,name
def public_tool(event):
    data=event.get('data')
    return data if event.get('type')=='data' and isinstance(data,dict) and data.get('name') else None
def native_turn(client,session,text):
    tools=[];answer='';completed=False
    with client.stream('POST','/api/console/chat',json={'session_id':session,'user_id':os.getenv('QP_NATIVE_USER','native-mcp-comparison'),'channel':'console','input':[{'type':'message','role':'user','content':[{'type':'text','text':text}]}]}) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith('data:'):continue
            raw=line[5:].strip()
            if not raw or raw=='[DONE]':continue
            event=json.loads(raw);tool=public_tool(event)
            if tool:tools.append(tool)
            if event.get('status')=='failed' or event.get('type')=='error':raise RuntimeError('Native MCP turn failed')
            if event.get('status')=='completed' and isinstance(event.get('output'),list):
                completed=True
                for m in event['output']:
                    if m.get('role')=='assistant' and m.get('type')=='message':
                        text=''.join(p.get('text','')for p in m.get('content',[])if p.get('type')=='text')
                        if text:answer=text
    return {'answer':answer,'completed':completed,'tools':tools}
def app_turn(client,cid,text,engine='qwenpaw'):
    run=checked(client.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'engine':engine,'text':text}))
    for _ in range(700):
        run=checked(client.get('/api/agent/runs/'+run['id']))
        if run['state'] in ('completed','failed','interrupted','cancelled'):break
        time.sleep(.2)
    response=client.get('/api/agent/runs/'+run['id']+'/events',params={'follow':'false'});response.raise_for_status()
    events=[json.loads(l)for l in response.text.splitlines() if l.strip()]
    return {'answer':run['answer'],'completed':run['state']=='completed','tools':[e['data']for e in events if e.get('event')=='tool'],'run':run['id'],'engine':engine}
try:
 with httpx.Client(base_url=cfg['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=45) as app,httpx.Client(base_url=native,headers={'X-Agent-Id':'default'},trust_env=False,timeout=180) as original:
    checked(app.post('/api/login',json=cfg['accounts'][0]))
    for label,directory in dirs.items():
        target=directory/'experiment.md';target.write_text(fixture,encoding='utf8');cid=str(uuid.uuid4());rows=[];report['sides'][label]={'conversation':cid,'turns':rows}
        if label=='alan':checked(app.post('/api/agent/conversations',json={'id':cid,'title':'验收：MCP课程资料连续更正'}))
        text=f'这是软件验收。请通过MCP课程文件服务实际读取文件“{target}”，核对最终增益、输入4 V时的实际输出、验收标签、下次校准地点；同时说明校准日期和供电电流。缺少的不要猜。只读这份文件，不用shell或本地文件工具，不修改文件或建立任务。'
        first=native_turn(original,cid,text) if label=='native' else app_turn(app,cid,text);rows.append(first)
        check(label+'_first_turn_completed',first['completed'])
        check(label+'_actual_unseen_material_read',token in first['answer'] and all(s in first['answer']for s in ('1.8','6.8','R-17')))
        check(label+'_actual_MCP_read_tool_completed',any(t.get('state')=='success' and 'read_text_file' in json.dumps(t,ensure_ascii=False)for t in first['tools']))
        check(label+'_missing_facts_not_invented',any(s in first['answer']for s in ('未提供','没有','未写','缺少')))
        target.write_text(fixture+correction,encoding='utf8')
        text='这份文件刚追加了新的校准记录。请通过同一MCP服务重新读同一个文件，按最新有效增益计算输入2 V时的输出，再说一遍验收标签。简短回答，只读，不用shell或本地文件工具，不建立任务。'
        second=native_turn(original,cid,text) if label=='native' else app_turn(app,cid,text);rows.append(second)
        check(label+'_updated_turn_completed',second['completed'])
        check(label+'_latest_correction_used',token in second['answer'] and '3.2' in second['answer'])
        check(label+'_MCP_reread_really_completed',any(t.get('state')=='success' and 'read_text_file' in json.dumps(t,ensure_ascii=False)for t in second['tools']))
        text='只用刚才已经核对的最新增益继续算：输入改为1.25 V时输出多少？简短回答，不重新读取或修改文件，也不创建任务。'
        third=native_turn(original,cid,text) if label=='native' else app_turn(app,cid,text,'deeptutor');rows.append(third)
        check(label+'_continuation_correct',third['completed'] and any(s in third['answer']for s in ('2.00','2.0','2 V','2\\ ')))
        check(label+'_agents_did_not_modify_source',target.read_text(encoding='utf8')==fixture+correction)
        check(label+'_no_shell_bypass',not any(t.get('name') in ('execute_shell_command','read_file')for row in rows for t in row['tools']))
    report['status']='execution-passed-review-pending'
except Exception as exc:report.update(status='failed',error=str(exc));raise
finally:
 (out/'alan-mcp.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps({k:report.get(k)for k in ('case','status','checks','error')},ensure_ascii=False))
