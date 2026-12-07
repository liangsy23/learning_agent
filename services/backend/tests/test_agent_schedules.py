"""Regressions from real native restart and history receipts."""
import asyncio
from learning.agent_schedules import execution_state


def test_completed_state_survives_native_in_memory_state_reset():
    class Native:
        async def request(self, method, path):
            assert method == 'GET' and path == '/api/cron/jobs/job/history'
            # Different UTC offsets must be compared as times, not strings.
            return [
                {'run_at':'2026-12-07T08:00:00+08:00','status':'success'},
                {'run_at':'2026-12-07T01:00:00Z','status':'error','error':'actual failure'},
            ]
    state=asyncio.run(execution_state(Native(),'job',{'state':{}}))
    assert state['last_status']=='error'
    assert state['last_run_at']=='2026-12-07T01:00:00Z'
    assert state['last_error']=='actual failure'


def test_live_running_state_is_not_replaced_by_older_completed_history():
    class Native:
        async def request(self, *args):
            raise AssertionError('Do not replace an actual running state')
    live={'last_status':'running','last_run_at':'2026-12-07T02:00:00Z'}
    assert asyncio.run(execution_state(Native(),'job',{'state':live}))==live
