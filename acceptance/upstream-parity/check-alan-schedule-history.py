"""Verify a completed QA schedule survives restart without changing its output.

Requires the real J05 receipt via ALAN_SCHEDULE_RECEIPT, local credentials via
ALAN_PARITY_CREDENTIALS, and an explicitly selected QA native container.
Temporarily edits only the generated acceptance/alan-scheduled-*.txt file and
restores it using optimistic concurrency. Never run against a user's file.
"""
import json,os,subprocess,time
from pathlib import Path
import httpx

source=json.loads(Path(os.environ['ALAN_SCHEDULE_RECEIPT']).read_text(encoding='utf8'))
config=json.loads(Path(os.environ['ALAN_PARITY_CREDENTIALS']).read_text(encoding='utf8'))
target=source['target'];cid=source['conversation']
assert target.startswith('acceptance/alan-scheduled-') and target.endswith('.txt') and '..' not in target
native_origin=os.environ['QP_ORIGIN'];container=os.environ['ALAN_QA_NATIVE_CONTAINER']
assert 'parity' in container, 'Select an isolated QA container explicitly'
report={'case':'J05-persisted-history-and-immutable-output','checks':[]}
def check(name,ok):
    report['checks'].append({'name':name,'passed':bool(ok)})
    assert ok,name
def data(response):response.raise_for_status();return response.json()
with httpx.Client(base_url=config['origin'],trust_env=False,headers={'X-Learning-Client':'1'},timeout=30) as app, httpx.Client(base_url=native_origin,trust_env=False,timeout=30) as native:
    data(app.post('/api/login',json=config['accounts'][0]))
    def results():
        messages=data(app.get('/api/agent/conversations/'+cid))['messages']
        return [m for m in messages if m['data'].get('kind')=='scheduled_result' and m['data'].get('files')]
    before=results();check('one_saved_result_before_restart',len(before)==1)
    saved=before[0];job_id=saved['data']['schedule_id'];file=saved['data']['files'][0]
    asset_url='/api/files/'+file['id']
    snapshot=app.get(asset_url);snapshot.raise_for_status();original=snapshot.content
    check('saved_snapshot_matches_real_original_execution',original.decode()==source['actual'])
    native_file=native.get('/api/workspace/file-content',params={'path':target,'root':'workspace'});native_file.raise_for_status()
    content=native_file.json()['content'];etag=native_file.headers.get('etag') or native_file.json().get('etag')
    check('only_known_qa_generated_file_will_be_changed',content==source['actual'] and bool(etag))
    mutation='Later QA workspace edit: 9.99 V\n';changed=False
    try:
        data(native.put('/api/workspace/file-content',params={'path':target,'root':'workspace'},headers={'If-Match':etag},json={'content':mutation}));changed=True
        # The app polls every ten seconds. This delay exercises its real sync.
        time.sleep(12)
        result=subprocess.run([os.environ['PARITY_DOCKER'],'restart',container],capture_output=True,timeout=45)
        check('actual_native_restart',result.returncode==0)
        for _ in range(100):
            try:
                if native.get('/api/cron/jobs').is_success:break
            except httpx.HTTPError:pass
            time.sleep(.3)
        jobs=data(app.get('/api/agent/schedules'));job=next(j for j in jobs if j['id']==job_id)
        check('completed_status_recovered_from_persistent_history',job['state']['last_status']=='success')
        check('execution_timestamp_unchanged',job['state']['last_run_at']==source['history'][0]['run_at'])
        time.sleep(12)
        after=results()
        check('restart_did_not_duplicate_result',len(after)==1 and after[0]['id']==saved['id'])
        check('later_file_edit_did_not_rewrite_old_result',after[0]['data']==saved['data'])
        check('old_snapshot_still_downloads_original_bytes',app.get(asset_url).content==original)
        check('native_workspace_really_has_different_content',native.get('/api/workspace/file-download',params={'path':target,'root':'workspace'}).content==mutation.encode())
        report['status']='passed'
    finally:
        if changed:
            current=native.get('/api/workspace/file-content',params={'path':target,'root':'workspace'});current.raise_for_status()
            assert current.json()['content']==mutation,'File changed again: do not overwrite it'
            tag=current.headers.get('etag') or current.json().get('etag')
            data(native.put('/api/workspace/file-content',params={'path':target,'root':'workspace'},headers={'If-Match':tag},json={'content':content}))
        destination=Path(os.environ.get('ALAN_PARITY_OUTPUT','.local/upstream-parity/alan-schedule-history.json'))
        destination.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(report,ensure_ascii=False))
