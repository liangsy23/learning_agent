"""Shared profile ownership, explicit clearing, and legacy adoption races."""
from uuid import uuid4
from sqlalchemy import select
from learning.db import User,sessions
from learning.assistant_api import _save_memory_mirror
from learning.agent_memory import saved_profile
from learning.agent_worker import prompt_for


def test_saved_profile_is_account_owned_and_legacy_adoption_cannot_restore_cleared_data(accounts):
    names,_=accounts
    with sessions() as db:
        owner=db.scalar(select(User.id).where(User.name==names[0]))
        other=db.scalar(select(User.id).where(User.name==names[1]))
        assert saved_profile(db,owner) is None
        assert _save_memory_mirror(db,owner,'RC个人记号：青松-test',only_if_absent=True)=='RC个人记号：青松-test'
        assert saved_profile(db,other) is None
        _save_memory_mirror(db,owner,'')
        assert _save_memory_mirror(db,owner,'过期的原生偏好',only_if_absent=True)==''
        assert saved_profile(db,owner)==''


def test_both_engine_prompts_use_latest_profile_in_new_conversation(accounts):
    names,_=accounts
    with sessions() as db:
        owner=db.scalar(select(User.id).where(User.name==names[0]))
        _save_memory_mirror(db,owner,'RC个人记号：青松-test')
    base={'capability':'chat','payload':{},'conversation_id':str(uuid4()),'owner':owner,'id':str(uuid4()),'text':'个人代称是什么？'}
    for engine in ('qwenpaw','deeptutor'):
        assert 'RC个人记号：青松-test' in prompt_for({**base,'engine':engine},{'synced_order':0})
    with sessions() as db:_save_memory_mirror(db,owner,'')
    after=prompt_for({**base,'engine':'deeptutor'},{'synced_order':0})
    assert '青松-test' not in after and '个人档案已清空' in after
