"""验证候选结果的结构、最小语义、目录一致性和练习依据。不会向线上发请求。"""
from pathlib import Path
import csv
import io
import json
import sys
import zipfile
from copy import deepcopy
from jsonschema import Draft202012Validator as Validator
import pymupdf

OUT=Path(__file__).resolve().parent.parent
CONTRACT=OUT/'候选协议'
SOURCE=OUT/'实验源码'
def read(path):
    return json.loads(path.read_text(encoding='utf8'))
schema=read(CONTRACT/'study-public-v1.schema.json')
Validator.check_schema(schema)
validator=Validator(schema)
book=read(SOURCE/'课程样本.json')
bank={q['question_id']:q for q in read(SOURCE/'合成题库.json')}
registered=read(OUT/'学习技能目录.json')
examples=CONTRACT/'study-public-v1.examples.json'
checked=[]

def require(ok, name):
    if not ok:
        raise AssertionError(name)
    checked.append(name)


def frame(n,payload):
    return dict(schema='alan.study/1',task_id='task1',step_id='step'+str(n),product_id='product'+str(n),revision=1,seq=n,payload=payload)


def produce():
    lesson=book['bsc']
    sources=[]
    for k in lesson['refs']:
        if k.startswith('p'):
            sources.append(dict(id=k,source_id='capacity',revision='ed1',locator=dict(kind='page',page=int(k[1:])),role='original'))
        else:
            sources.append(dict(id=k,source_id=k,revision='ed1',locator=dict(kind='range',first=1,last=4,unit='paragraph'),role='derivation'))
    edges=[{'id':e['id'],'from':e['a'],'to':e['b'],'relation':e['rel'],'claim':e['claim'],'condition':e['bound'],
      'kind':'derived','evidence':e['refs']} for e in lesson['edges']]
    nodes=[dict(id=n['id'],term=n['term'],definition=n['detail']) for n in lesson['nodes']]
    graph=dict(type='graph',focus='recover',edges=edges,nodes=nodes,sources=sources)
    qa=bank['recover1']
    opts=[dict(id='k'+k,label=k,text=v) for k,v in qa['options'].items()]
    origin=dict(question_id='recover1',question_version='v1',source_ids=['p2','formula'],hint_seen=False)
    q=dict(type='question',prompt=qa['question'],options=opts,objective_id='recover',submission='pending',**origin)
    r=dict(type='attempt',attempt_id='submission1',selected=deepcopy(opts[0]),reason='我按收到的顺序写。',verdict='choice_wrong',explanation=qa['feedback']['A'],**origin)
    partial=dict(type='recovery',cause='incomplete',retained=['product1','product2','product3'],retry='only_missing',message='第一题的作答已经保存。第二题缺选项，只重试第二题。')
    return [frame(i,x) for i,x in enumerate((graph,q,r,partial),1)]


def accept(frames):
    # 仅校验这个封闭的试验序列。线上还需在数据库核验任务、所有者、可见时间与提交记录。
    if any(not validator.is_valid(f) for f in frames):
        return False
    if [f['seq'] for f in frames]!=list(range(1,len(frames)+1)) or len({f['task_id'] for f in frames})!=1:
        return False
    products=set()
    questions={}
    refs=set()
    edges=set()
    for f in frames:
        p=f['payload']
        if p['type']=='graph':
            ids={n['id'] for n in p['nodes']}
            refs={s['id'] for s in p['sources']}
            edges={e['id'] for e in p['edges']}
            if len(ids)!=len(p['nodes']) or len(edges)!=len(p['edges']) or len(refs)!=len(p['sources']) or p['focus'] not in edges:
                return False
            for e in p['edges']:
                if not {e['from'],e['to']}<=ids or e['from']==e['to'] or not set(e['evidence'])<=refs:
                    return False
            for s in p['sources']:
                loc=s['locator']
                if loc['kind']=='audio' and loc['end_ms']<=loc['start_ms']:return False
                if loc['kind']=='range' and loc['last']<loc['first']:return False
        if p['type']=='question':
            if p['objective_id'] not in edges or not set(p['source_ids'])<=refs:return False
            if any(len(set(o[part] for o in p['options']))!=len(p['options']) for part in ('id','text','label')):return False
            orig=bank.get(p['question_id'])
            if not orig or orig['question']!=p['prompt'] or orig['options']!={o['label']:o['text'] for o in p['options']}:return False
            questions[p['question_id']]=p
        if p['type']=='attempt':
            q=questions.get(p['question_id'])
            if not q or p['question_version']!=q['question_version'] or p['selected'] not in q['options'] or p['source_ids']!=q['source_ids']:return False
            # 样本键在验证进程中，禁止以学生口述替代受控批改。
            ref=bank.get(p['question_id'])
            if not ref or p['verdict']!=('choice_correct' if p['selected']['label']==ref['correct_answer'] else 'choice_wrong'):return False
        if p['type']=='recovery' and not set(p['retained'])<=products:return False
        products.add(f['product_id'])
    return True


def reject(name,n,path,value):
    cases=deepcopy(sample)
    item=cases[n]['payload']
    for key in path[:-1]:
        item=item[key]
    item[path[-1]]=value
    require(not accept(cases),name)


sample=produce()
require(accept(sample),'四类结果可串联')
for leak in ['correct','answer_key','explanation','answer','native','metadata','correct_answer','score']:
    reject('拒绝题面额外字段 '+leak,1,[leak],'B')
reject('嵌套选项不含正误',1,['options',0,'is_correct'],True)
reject('选项标识唯一',1,['options',0,'id'],'kB')
reject('原页从一开始',0,['sources',0,'locator','page'],0)
reject('选项缺失',1,['options'],sample[1]['payload']['options'][:2])
reject('边必须同时存在两端',0,['edges',1,'to'],'missing')
reject('边必须能回到来源',0,['edges',1,'evidence'],['missing'])
reject('条件不可为空',0,['edges',1,'condition'],'    ')
reject('交卷后不能更换题目版本',2,['question_version'],'v2')
reject('选项正文不可错配',2,['selected','text'],'另一选项')
reject('错误不得翻为正确',2,['verdict'],'choice_correct')
reject('未取得的成果不能标作已保留',3,['retained'],['product99'])
require(not accept(sample[::-1]),'顺序错乱先补取')
require(not accept(sample[2:]),'缺少原题和提交依据时不接受孤立评分')
if '--record' in sys.argv:
    examples.write_text(json.dumps(sample,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
require(read(examples)==sample,'留存示例与本次样题一致')

skills=registered['skills']
keys=[s['id'] for s in skills]
require(len(keys)==len(set(keys))==34,'候选标识唯一')
require(sum(s['status']=='样机' for s in skills)==10,'样机与设计分列')
require(all(s['engine'] in registered['cost'] and s['permission'] in registered['permissions'] and str(s['release']) in registered['groups'] for s in skills),'成本权限与顺序可查')
require(all(all(s[v] for v in ('title','example','negative','interaction','fallback','check','anchor','inputs','result')) for s in skills),'每项有反例、恢复与检查')
# 样机的动作说明在构建时从技能目录载入。核查登记、原始说明和最终页面三者一致。
def bundled_skills_match():
    page=(OUT/'主对话学习实验室.html').read_text(encoding='utf8')
    start='<script>window.ALAN_PACKS='
    if page.count(start)!=1:
        return False
    actual=json.loads(page.split(start,1)[1].split(';</script>',1)[0])
    expected=[]
    files=sorted((SOURCE/'skills').glob('*/SKILL.md'))
    declared={s['id']:s for s in skills if s['status']=='样机'}
    for path in files:
        header=path.read_text(encoding='utf8').split('---\n',2)[1].strip().splitlines()
        fields=dict(line.split(': ',1) for line in header)
        meta=json.loads(fields['metadata'])
        entry=declared.get(meta['id'])
        if not entry or meta['version']!=entry['version'] or fields['name']!=path.parent.name:
            return False
        expected.append({**meta,'name':fields['name'],'description':fields['description'],
                         **{k:entry[k] for k in ('seq','title','permission','result')}})
    return (len(expected)==len(declared) and {s['id'] for s in expected}==set(declared)
            and actual==sorted(expected,key=lambda s:s['seq'])
            and 'createRouter(window.ALAN_PACKS)' in page)
require(bundled_skills_match(),'样机目录、各份 SKILL.md 的元数据和对话页的技能登记一致')
with zipfile.ZipFile(OUT.parent/'第一步体验审查/模拟学习材料.zip') as z:
    for topic,filename,locs in [('bsc','第5章 信道容量.pdf',{'p1':1,'p2':2,'p3':3}),
                               ('rc','第3讲 RC 实验指导书.pdf',{'manual':2,'freq':3})]:
        with pymupdf.open(stream=z.read(filename),filetype='pdf') as pdf:
            for name,page in locs.items():
                lines=book[topic]['refs'][name]['lines']
                require('\n'.join(lines) in pdf[page-1].get_text(),topic+' 第 '+str(page)+' 页逐行原文')
    require(book['rc']['refs']['correction']['lines'][0] in z.read('00_复验说明.md').decode('utf-8-sig'),'课堂更正提示稿逐字一致')
    csv0=z.read('实验记录.csv').decode('utf-8-sig')
    rows=[r for r in csv.reader(io.StringIO(csv0,newline='')) if r]
    require(rows==[line.split(',') for line in book['rc']['refs']['table']['lines']],'模拟 CSV 表头与十行原始数据逐格一致')
print('通过',len(checked),'项协议、目录、原文对照检查')
