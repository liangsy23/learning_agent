"""Exercise the built native runner through the real DT exec tool, not host subprocesses."""
import json,os,subprocess
from pathlib import Path

docker=os.environ['PARITY_DOCKER'];container=os.getenv('ALAN_QA_DT_CONTAINER','alan-parity-app-deeptutor-1')
assert container.startswith('alan-parity-app-')and container.endswith('deeptutor-1')
out=Path(os.getenv('PARITY_OUT','.local/upstream-parity'));out.mkdir(parents=True,exist_ok=True)
source=r'''
import asyncio,json,uuid
from pathlib import Path
import alan_runtime
from deeptutor.runtime.registry.tool_registry import get_tool_registry
async def main():
 tag=uuid.uuid4().hex[:8];work=Path('/runtime/data/user/workspaces/runner-deployment-'+tag);work.mkdir(parents=True,exist_ok=False)
 tool=get_tool_registry().get('exec')
 py=await tool.execute(language='python',_sandbox_code_workdir=str(work),code="""import numpy as np
from pathlib import Path
value=int(np.arange(1,11).sum())
Path("result.txt").write_text(str(value)+chr(10))
print(value)
""")
 assert py.success,py.content
 assert (work/'result.txt').read_text()==str(55)+chr(10)
 c=await tool.execute(language='c',_sandbox_code_workdir=str(work),code="""#include <stdio.h>
int main(void){puts("compiled-ok");return 0;}
""")
 assert c.success and 'compiled-ok'in c.content,c.content
 print(json.dumps({'status':'passed','tag':tag,'checks':['actual_native_python_uses_numpy','runner_file_visible_in_app_workspace','actual_native_c_compiler'],'python':py.content,'c':c.content}))
asyncio.run(main())
'''
result=subprocess.run([docker,'exec','-i',container,'python','-'],input=source,text=True,capture_output=True,timeout=100)
(out/'native-runner-deployment.log').write_text(result.stdout+result.stderr,encoding='utf8')
assert result.returncode==0,(result.stdout+result.stderr)[-2500:]
report=json.loads(result.stdout.splitlines()[-1]);(out/'native-runner-deployment.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False))
