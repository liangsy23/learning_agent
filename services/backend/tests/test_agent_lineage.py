"""The native SDK can register a child as default while its root is peter."""
from copy import deepcopy
from types import SimpleNamespace
import httpx
import pytest
from learning import agent_lineage


REFERENCE = {'origin': 'http://owned-native', 'session_id': 'alan-owned', 'user_id': 'peter-id', 'conversation_id': 'owned'}
BODY = SimpleNamespace(session_id='sub-child', user_id='default', channel='console', agent_id='default')
ROWS = [
    {'id': 'root-chat', 'session_id': 'alan-owned', 'user_id': 'peter-id', 'channel': 'console'},
    {'id': 'child-chat', 'session_id': 'sub-child', 'user_id': 'default', 'channel': 'console',
     'source': 'subagent', 'parent_session_id': 'alan-owned', 'root_session_id': 'alan-owned', 'parent_chat_id': None},
]


def native_rows(monkeypatch, rows, status=200):
    class Client:
        def __init__(self, **kwargs):
            assert kwargs['base_url'] == 'http://owned-native'
            assert kwargs['trust_env'] is False
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def get(self, route):
            assert route == '/api/chats'
            return httpx.Response(status, json=rows, request=httpx.Request('GET', 'http://owned-native'+route))
    monkeypatch.setattr(agent_lineage.httpx, 'Client', Client)


def test_actual_native_direct_child_resolves_owned_root_despite_default_namespace(monkeypatch):
    native_rows(monkeypatch, ROWS)
    assert agent_lineage.qwenpaw_child_reference([REFERENCE], BODY) == REFERENCE


@pytest.mark.parametrize('mutation', ['ordinary', 'wrong_root', 'nested', 'wrong_child_user', 'wrong_root_user', 'wrong_parent_chat', 'duplicate_child'])
def test_a_sub_prefix_or_unrelated_native_metadata_does_not_grant_a_root(monkeypatch, mutation):
    rows = deepcopy(ROWS)
    if mutation == 'ordinary': rows[1]['source'] = 'console'
    if mutation == 'wrong_root': rows[1]['root_session_id'] = rows[1]['parent_session_id'] = 'other-owner-root'
    if mutation == 'nested': rows[1]['parent_session_id'] = 'another-child'
    if mutation == 'wrong_child_user': rows[1]['user_id'] = 'someone-else'
    if mutation == 'wrong_root_user': rows[0]['user_id'] = 'someone-else'
    if mutation == 'wrong_parent_chat': rows[1]['parent_chat_id'] = 'another-chat'
    if mutation == 'duplicate_child': rows.append(deepcopy(rows[1]))
    native_rows(monkeypatch, rows)
    assert agent_lineage.qwenpaw_child_reference([REFERENCE], BODY) is None


def test_missing_owner_grant_or_native_failure_does_not_authorize(monkeypatch):
    native_rows(monkeypatch, ROWS, 503)
    assert agent_lineage.qwenpaw_child_reference([REFERENCE], BODY) is None
    assert agent_lineage.qwenpaw_child_reference([], BODY) is None
