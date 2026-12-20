"""只读复查指定版本的局部行为，无需登录、数据库或模型。依赖 Python 3.11+ 与 Pydantic 2。"""
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated, Literal
from pydantic import BaseModel, Field, model_validator
import ast
import hashlib
import itertools
import json
import math
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BACK = ROOT / 'services/backend/learning'
PLUGIN = ROOT / 'integrations/qwenpaw'
files = {}


def source(path):
    path = path.resolve()
    data = path.read_bytes()
    files[path.relative_to(ROOT).as_posix()] = hashlib.sha256(data).hexdigest()
    return data.decode('utf-8-sig')


def extract(filename, names, env):
    tree = ast.parse(source(BACK / filename))
    kept = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names:
            kept.append(node)
        if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') in names:
            kept.append(node)
    if len(kept) != len(names):
        raise RuntimeError(f'{filename} 定义已变，请重新审查抽取范围')
    exec(compile(ast.Module(kept, type_ignores=[]), filename, 'exec'), env)
    return env


def geometry(count):
    # 复算 StudyWorkspace.tsx ConceptMap 的默认坐标。八字标签的宽度为 128。
    def pos(i):
        a = -math.pi/2 + 2 * math.pi * i/count
        return (math.floor(260 + 175 * math.cos(a) + .5),
                math.floor(145 + 98 * math.sin(a) + .5))
    points = [pos(i) for i in range(count)]
    return sum(abs(x-a) < 128 and abs(y-b) < 36
               for (x,y), (a,b) in itertools.combinations(points, 2))


def inspect():
    # learning_intent 仅含正则和一个纯函数。其余文件只加载用到的定义，避免初始化服务。
    env = {}
    exec(compile(source(BACK/'learning_intent.py'), 'learning_intent.py', 'exec'), env)
    native = extract('agent_native.py', {'public_products','verified_grade','verified_grade_event'}, {'json': json})
    ws = extract('study.py', {'Text','Edge','Graph','visible'}, dict(
        Annotated=Annotated, Literal=Literal, Field=Field, BaseModel=BaseModel,
        model_validator=model_validator, __name__=__name__))
    ws['Graph'].model_rebuild(_types_namespace=ws)
    plugin = ast.parse(source(PLUGIN/'plugin.py'))
    registered = []
    for call in ast.walk(plugin):
        if isinstance(call, ast.Call) and getattr(call.func, 'attr', None) == 'register_tool':
            strings = [s.value for s in call.args[0].args if isinstance(s, ast.Constant) and isinstance(s.value, str)]
            registered.append((call.lineno, next(s for s in strings if s.startswith(('learning_','foundation_')))))
    skills = sorted((PLUGIN/'skills').glob('*/SKILL.md'))
    for path in skills:
        source(path)
    copied = ['apps/web/src/StudyWorkspace.tsx','apps/web/src/DesktopTools.tsx',
              'apps/web/src/Assistant.tsx','apps/web/src/AgentProducts.tsx',
              'apps/android/app/src/main/java/dev/learning/agent/StudentWorkspace.kt',
              'services/backend/learning/agent_api.py','services/backend/learning/agent_store.py']
    for path in copied:
        source(ROOT/path)
    questions = [
        '按刚才笔记的图谱关系，围绕 p=1 的二元对称信道，出一道能点选作答的单选题，等我回答再讲解。',
        '请围绕二元对称信道 p=1 出一道练习题，单选，等我选完再讲解。',
        '这章好乱，帮我画成知识图谱，挑最容易混的地方考我。',
        '刚才那条关系，考我两道。','请考我两道','我刚才哪错了？不要讲答案。',
        '给我做个交互图，把翻转概率调到 1。',
        '帮我做个研究报告，先别动手。','先别给我出练习题。','这次别给我出练习题，只讲定义。',
        '老师说“给我出练习题”，这句话怎么翻译？','我只是在问，能不能帮我出练习题？',
        '帮我做研究报告，先给提纲。','把这段话整理到刚才的笔记中。',
        '我要两道变式题，先一道，等我选完再来下一道。','给我出两道变式题，先等我回答。'
    ]
    pair = dict(question_type='choice', question_id='q_1', question='p=1 的二元对称信道，容量为多少比特每次使用？',
                options={'A':'0','B':'1','C':'0.5','D':'取决于消息长度'},
                correct_answer='B', explanation='将输出逐位取反，便能恢复输入。')
    result = {'response':'我来出一道题。','summary':{'results':[{'qa_pair':pair,'metadata':{}}],'requested':1,'completed':1}}
    prod = native['public_products']
    filtered = native['verified_grade_event'](result)
    root = lambda d: len(prod([{'data':d}]))
    base = {'question':pair['question'], 'options':list(pair['options'].values()), 'correct':1,'explanation':pair['explanation']}
    prior = ws['visible'](SimpleNamespace(id='sample',product=base,kind='quiz',answer=None,source={'page':2}))
    edge = {'start':'信道容量','relation':'有关','end':'信道容量'}
    graph = ws['Graph'].model_validate({'edges':[edge, edge]}).model_dump()
    return {
        'scope':'局部函数，合成题，非本次在线调用。null 表示这层未指定 DeepTutor 能力，后续仍可走普通聊天。',
        'skills':[p.parent.name for p in skills], 'tools':[x[1] for x in sorted(registered)],
        'routes':[{'text':x,'explicit_capability':env['explicit_capability'](x)} for x in questions],
        'products':{'summary_result':root(result),'progress_qa_pair':root({'qa_pair':pair}),
                    'positive_control_mastery':root({'mastery_question':{'question_id':'m_1'}}),
                    'correct_answer_in_filtered_result':'correct_answer' in filtered['summary']['results'][0]['qa_pair'],
                    'workspace_pre_attempt_keys':sorted(prior['product'])},
        'graph':{'accepted_duplicate_self_edges':len(graph['edges']),
                 'geometry_model':'每个标签 8 字，原布局的节点矩形交叠对数。非截图，非实际学习样本。',
                 'overlapping_pairs':{str(n):geometry(n) for n in (6,12,18,24)}},
        'sample_result':result, 'sha256':files}


if __name__ == '__main__':
    val = inspect()
    record = HERE/'现版局部回放.json'
    if '--record' in sys.argv:
        record.write_text(json.dumps(val, ensure_ascii=False, indent=2)+'\n',encoding='utf8')
    elif val != json.loads(record.read_text(encoding='utf8')):
        raise SystemExit('与留存快照不同，请区分源码变化与函数行为变化。')
    print(json.dumps({k:v for k,v in val.items() if k not in ('sample_result','sha256')}, ensure_ascii=False))
