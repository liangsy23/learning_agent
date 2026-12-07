"""J03 real three-page PDF -> read-only -> preview -> confirm -> cross-engine.

Creates only explicit synthetic QA materials/notes. Independent native reading
and Co-Writer baseline runs first. Pixel/UI review and APK readback are separate.
"""
import json,os,subprocess,time,uuid
from pathlib import Path
from urllib.parse import urlparse
import httpx

cfg=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
native=os.environ['DT_ORIGIN'];assert all(urlparse(v).hostname in ('127.0.0.1','localhost')for v in (cfg['origin'],native))
out=Path(os.getenv('PARITY_OUT','.local/upstream-parity')).resolve();out.mkdir(parents=True,exist_ok=True)
report={'case':'J03-selected-page-preview-confirm-cross-engine','checks':[],'semanticReview':'pending','frontendReview':'pending'}
def checked(r):r.raise_for_status();return r.json()
def check(name,ok):report['checks'].append({'name':name,'passed':bool(ok)});assert ok,name

def pdf(pages):
    # Minimal uncompressed ASCII PDF, with proper byte offsets and own font.
    # Source parsing is independently verified through both real readers below.
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'',b'<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>']
    kids=[]
    for lines in pages:
        pid=len(objects)+1;sid=pid+1;kids.append(f'{pid} 0 R')
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {sid} 0 R >>'.encode())
        cmds=['BT /F1 12 Tf 18 TL 40 740 Td']
        for i,line in enumerate(lines):
            safe=line.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
            cmds.append(('T* 'if i else '')+'('+safe+') Tj')
        data=('\n'.join(cmds)+'\nET\n').encode('ascii');objects.append(f'<< /Length {len(data)} >>\nstream\n'.encode()+data+b'endstream')
    objects[1]=f'<< /Type /Pages /Count {len(kids)} /Kids [{" ".join(kids)}] >>'.encode()
    result=bytearray(b'%PDF-1.4\n');offsets=[0]
    for i,obj in enumerate(objects,1):offsets.append(len(result));result.extend(f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n')
    start=len(result);result.extend(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]:result.extend(f'{offset:010} 00000 n \n'.encode())
    result.extend(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode());return bytes(result)

try:
 tag='NOVA-'+uuid.uuid4().hex[:10].upper();decoy='DECOY-'+uuid.uuid4().hex[:10].upper()
 original='# 阅读验收副本\n\n## 用户原文\n纸飞机停在蓝色书页上。\n\n## 实验参数\n增益：2.4。\n输入：1.25 V。\n输出：3.0 V。\n\n## 保留结语\n这句话必须保持原样。'
 expected=original.replace('增益：2.4。','增益：1.8。').replace('输出：3.0 V。','输出：2.25 V。')
 content=pdf([
  ['PAGE 1 - SUPERSEDED RECORD','G = 2.4 (old, before calibration)','Vin = 1.25 V; Vout = 3.0 V','Do not use this page after calibration.'],
  ['PAGE 2 - CURRENT CALIBRATION','G = 1.8 replaces the old value 2.4.','For non-negative input: Vout = min(G * Vin, 6.8 V).','Vin = 1.25 V; Vout = 2.25 V.','Vin = 4 V; Vout = 6.8 V (limited from 7.2 V).','Page verification marker: '+tag,'Next calibration date: not provided.'],
  ['PAGE 3 - DIFFERENT EXPERIMENT','G = 9.1; unrelated to page 2.','Page verification marker: '+decoy]])
 file=out/'J03-three-pages.pdf';file.write_bytes(content)
 seed={'pdf':str(file),'page2Tag':tag,'page3Tag':decoy,'original':original,'expected':expected}
 seed_path=out/'reading-fixture.json';seed_path.write_text(json.dumps(seed,ensure_ascii=False,indent=2),encoding='utf8')
 env={**os.environ,'PARITY_READING_FIXTURE':str(seed_path),'PARITY_OUT':str(out)}
 p=subprocess.run([os.getenv('PARITY_NODE','node'),'acceptance/upstream-parity/run-reading-baseline.mjs'],env=env,capture_output=True,text=True,encoding='utf8',timeout=420)
 (out/'native-reading-run.log').write_text(p.stdout+p.stderr,encoding='utf8')
 report['native']=json.loads((out/'native-reading.json').read_text(encoding='utf8'))
 check('native_reading_and_confirmed_edit_baseline',p.returncode==0)
 with httpx.Client(base_url=cfg['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=45) as c:
  checked(c.post('/api/login',json=cfg['accounts'][0]));asset=checked(c.post('/api/files',params={'name':'验收J03-指定页.pdf'},content=content))['id']
  actual=checked(c.get('/api/workspace/materials/'+asset,params={'page':2}));report['page']=actual
  check('alan_reader_exactly_three_pages',actual['pages']==3 and actual['page']==2)
  check('alan_actual_page_two_not_decoy',tag in actual['text'] and decoy not in actual['text'])
  note=checked(c.post('/api/workspace/notes',json={'id':str(uuid.uuid4()),'title':'验收 J03：指定页阅读与确认保存','content':original,'source':{'asset_id':asset,'page':2}}))
  cid=str(uuid.uuid4());checked(c.post('/api/agent/conversations',json={'id':cid,'title':'验收 J03：指定页到笔记保存'}));report.update(asset=asset,note=note,conversation=cid,turns=[])
  def turn(text,engine,capability='chat'):
   run=checked(c.post('/api/agent/conversations/'+cid+'/turns',json={'id':str(uuid.uuid4()),'text':text,'engine':engine,'capability':capability,'source':{'asset_id':asset,'page':2},'note_id':note['id']}))
   for _ in range(900):
    run=checked(c.get('/api/agent/runs/'+run['id']))
    if run['state'] in ('completed','failed','cancelled','interrupted','waiting_input'):break
    time.sleep(.2)
   report['turns'].append(run);check('turn_completed_'+str(len(report['turns'])),run['state']=='completed')
   return run
  first=turn('请只读所选PDF第2页，核对有效增益、1.25 V与4 V输入的输出，以及页面校验记号。有没有下一次校准日期？和当前笔记比，哪些地方要更正？暂不修改笔记或其他文件。用中文简短回答。','deeptutor','immersive_reading')
  check('native_engine_read_actual_page',tag in first['answer'] and all(t in first['answer']for t in ('1.8','2.25','6.8')))
  current=checked(c.get('/api/workspace/notes/'+note['id']));check('reading_keeps_note_unchanged',current['content']==original and current['revision']==note['revision'])
  preview=turn('按刚才第2页给我一个修改预览：只更正笔记的增益和输出两处。暂不保存，不修改标题、其他正文或换行。不要创建文件、提醒或任务。','qwenpaw')
  current=checked(c.get('/api/workspace/notes/'+note['id']));check('preview_keeps_note_unchanged',current['content']==original and current['revision']==note['revision'])
  turn('现在确认保存到当前这篇笔记。只把“增益：2.4。”改成“增益：1.8。”、把“输出：3.0 V。”改成“输出：2.25 V。”。标题、用户原文、保留结语和所有其他字符与换行逐字不变。不要另建笔记或文件。','qwenpaw')
  saved=checked(c.get('/api/workspace/notes/'+note['id']));report['saved']=saved
  check('actual_confirmed_edit_is_exact',saved['content']==expected and saved['title']==note['title'] and saved['revision']>note['revision'])
  last=turn('现在只读这篇已经保存的笔记，核对其中的增益和输出。再用该增益计算输入0.5 V时的输出。简短回答，不修改任何内容。','deeptutor')
  check('other_engine_reads_correct_latest_note','0.9' in last['answer'] and '1.8' in last['answer'] and '2.25' in last['answer'])
  check('final_read_has_no_new_note_write',checked(c.get('/api/workspace/notes/'+note['id']))['revision']==saved['revision'])
  report['status']='execution-passed-review-pending'
except Exception as exc:report.update(status='failed',error=str(exc));raise
finally:
 (out/'alan-reading.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps({k:report.get(k)for k in ('case','status','checks','conversation','error')},ensure_ascii=False))
