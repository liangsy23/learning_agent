"""Run the live-backend suite in a fresh schema and temporary file directory.

Run inside an explicitly prepared QA backend container with pytest installed.
Existing application accounts, queued recordings, and fixed test tickets are
never reused. This runner does not start agent/model workers.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import parse_qsl,urlencode,urlsplit,urlunsplit
from uuid import uuid4
import httpx
from sqlalchemy import create_engine,text

if os.getenv('ALAN_ISOLATED_TEST_DB')!='1':
    raise SystemExit('Set ALAN_ISOLATED_TEST_DB=1 only in your own QA container.')
schema='alan_suite_'+uuid4().hex
assert re.fullmatch(r'alan_suite_[a-f0-9]{32}',schema)
original=os.environ['DATABASE_URL'];admin=create_engine(original)
url=urlsplit(original);query=dict(parse_qsl(url.query));query['options']='-csearch_path='+schema
isolated=urlunsplit(url._replace(query=urlencode(query)))
env={**os.environ,'DATABASE_URL':isolated,'TEST_BACKEND':'http://127.0.0.1:18012'}
root=Path(__file__).resolve().parents[1];log=Path('/tmp/alan-isolated-regression.log');server=None
with admin.begin() as db:db.execute(text('CREATE SCHEMA '+schema))
try:
 with tempfile.TemporaryDirectory(prefix='alan-suite-files-') as directory,log.open('w',encoding='utf8') as output:
  env['FILE_ROOT']=directory
  subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=root,env=env,stdout=output,stderr=subprocess.STDOUT,check=True)
  server=subprocess.Popen([sys.executable,'-m','uvicorn','learning.main:app','--host','127.0.0.1','--port','18012','--no-access-log'],cwd=root,env=env,stdout=output,stderr=subprocess.STDOUT)
  for _ in range(100):
   if server.poll() is not None:raise RuntimeError('Isolated server exited')
   try:
    if httpx.get(env['TEST_BACKEND']+'/health/ready',trust_env=False,timeout=1).is_success:break
   except httpx.HTTPError:pass
   time.sleep(.2)
  else:raise RuntimeError('Isolated server readiness timed out')
  targets=sys.argv[1:] or ['tests']
  result=subprocess.run([sys.executable,'-m','pytest',*targets,'-q','--disable-warnings','--maxfail=3'],cwd=root,env=env,stdout=output,stderr=subprocess.STDOUT)
  output.flush();print('\n'.join(log.read_text(encoding='utf8').splitlines()[-8:]))
  if result.returncode:raise SystemExit(result.returncode)
finally:
 if server is not None:
  server.terminate()
  try:server.wait(timeout=10)
  except subprocess.TimeoutExpired:server.kill();server.wait()
 with admin.begin() as db:db.execute(text('DROP SCHEMA '+schema+' CASCADE'))
 admin.dispose()
