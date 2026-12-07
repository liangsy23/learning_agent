"""Actual HTTP ownership checks against two accounts on one isolated runtime."""
import json,os,uuid
from pathlib import Path
from urllib.parse import urlparse
import httpx

credentials=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
assert urlparse(credentials['origin']).hostname in ('127.0.0.1','localhost'),'Only isolated loopback QA'
checks=[]
def check(name,condition):
 checks.append({'name':name,'passed':bool(condition)});assert condition,name
def checked(response):response.raise_for_status();return response.json()
with httpx.Client(base_url=credentials['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=30) as owner, httpx.Client(base_url=credentials['origin'],headers={'X-Learning-Client':'1'},trust_env=False,timeout=30) as other:
 checked(owner.post('/api/login',json=credentials['accounts'][0]));checked(other.post('/api/login',json=credentials['accounts'][1]))
 sources=checked(owner.get('/api/agent/native/sources',params={'engine':'deeptutor'}));mine=sources[0]
 check('source_list_does_not_expose_urls',not any('origin' in s for s in sources))
 native=checked(owner.get('/api/agent/native/sessions',params={'engine':'deeptutor','source_id':mine['id']}))
 check('authorized_native_history_visible',bool(native))
 check('shared_single_user_history_private',checked(other.get('/api/agent/native/sessions',params={'engine':'deeptutor'}))==[])
 check('foreign_native_import_denied',other.post('/api/agent/native/import',json={'id':str(uuid.uuid4()),'engine':'deeptutor','source_id':mine['id'],'native_id':native[0]['id']}).status_code==404)
 unknown=str(uuid.uuid4())
 check('arbitrary_source_denied',owner.get('/api/agent/native/sessions',params={'engine':'deeptutor','source_id':unknown}).status_code==404)
 imported=checked(owner.post('/api/agent/native/import',json={'id':str(uuid.uuid4()),'engine':'deeptutor','source_id':mine['id'],'native_id':native[0]['id']}))
 again=checked(owner.post('/api/agent/native/import',json={'id':str(uuid.uuid4()),'engine':'deeptutor','source_id':mine['id'],'native_id':native[0]['id']}))
 check('native_identity_import_idempotent',imported['id']==again['id'] and len(imported['messages'])==len(again['messages']))
 check('foreign_canonical_read_denied',other.get('/api/agent/conversations/'+imported['id']).status_code==404)
print(json.dumps({'case':'shared-native-history-ownership','checks':checks}))
