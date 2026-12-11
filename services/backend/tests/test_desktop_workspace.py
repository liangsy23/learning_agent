"""Management and recovery invariants against an isolated migrated PostgreSQL/API."""
import os
from uuid import uuid4

import pytest
from sqlalchemy import select

from learning.auth import digest
from learning.db import Binding, User, sessions


def login(client, names, password, index=0):
    client.post('/api/login', json={'name': names[index], 'password': password}).raise_for_status()


def test_empty_course_management_preserves_ids_and_owner(client, accounts):
    names, password = accounts
    login(client, names, password)
    term = client.post('/api/classroom/terms', json={
        'name': '秋季', 'starts_on': '2026-08-31', 'teaching_weeks': 20,
    }).json()
    assert term['id']
    assert client.post('/api/classroom/terms', json={'name': '秋季'}).status_code == 409
    body = {'term_id': term['id'], 'name': '电磁场', 'teacher': '甲', 'location': '305'}
    result = client.post('/api/classroom/courses', json=body)
    result.raise_for_status()
    c = result.json()
    assert client.get('/api/classroom/lessons').json() == []
    assert client.get('/api/classroom/courses').json()[0]['id'] == c['id']
    assert client.post('/api/classroom/courses', json=body).status_code == 409
    body['name'] = '电磁场与微波'
    saved = client.put('/api/classroom/courses/' + c['id'], json=body)
    saved.raise_for_status()
    assert saved.json()['id'] == c['id']
    login(client, names, password, 1)
    assert client.get('/api/classroom/terms').json() == []
    assert client.get('/api/classroom/courses').json() == []
    assert client.put('/api/classroom/courses/' + c['id'], json=body).status_code == 404
    assert client.post('/api/classroom/courses', json=body).status_code == 404
    assert client.delete('/api/classroom/courses/' + c['id']).status_code == 404
    assert client.put('/api/classroom/terms/' + term['id'], json={'name': '别人的学期'}).status_code == 404


def test_note_history_conflict_restore_and_course_deletion(client, accounts):
    origin = os.environ.get('DESKTOP_TEST_UPSTREAM')
    if not origin:
        pytest.skip('requires the isolated document service')
    names, password = accounts
    second_origin = os.environ.get('DESKTOP_TEST_UPSTREAM_B')
    if second_origin:
        assert origin.rstrip('/') != second_origin.rstrip('/'), 'Use independent native workspaces'
    with sessions.begin() as db:
        for index, name in enumerate(names):
            owner = db.scalar(select(User.id).where(User.name == name))
            endpoint = (origin, second_origin)[index] if second_origin else origin + '/' + uuid4().hex
            db.add(Binding(owner=owner, qwenpaw=endpoint, deeptutor=endpoint,
                           tool_digest=digest(uuid4().hex)))
    login(client, names, password)
    term = client.post('/api/classroom/terms', json={'name': '秋季'}).json()
    c = client.post('/api/classroom/courses', json={'term_id': term['id'], 'name': '物理'}).json()
    n = client.post('/api/workspace/notes', json={'id': str(uuid4()), 'title': '原始笔记',
        'content': '原始正文', 'source': {'course_id': c['id']}})
    n.raise_for_status()
    n = n.json()
    path = '/api/workspace/notes/' + n['id']
    edited = client.put(path, json={'revision': n['revision'], 'title': '修订笔记', 'content': '人工修订'})
    edited.raise_for_status()
    assert client.put(path, json={'revision': n['revision'], 'title': '过期草稿', 'content': '不应覆盖'}).status_code == 409
    assert client.get(path).json()['content'] == '人工修订'
    history = client.get(path + '/history').json()
    assert len(history) == 1 and history[0]['revision'] == n['revision']
    restored = client.post(path + '/restore', json={'revision': n['revision'], 'expected_revision': edited.json()['revision']})
    restored.raise_for_status()
    assert restored.json()['content'] == '原始正文'
    assert len(client.get(path + '/history').json()) == 2
    assert client.get(path + '/history/' + str(edited.json()['revision'])).json()['content'] == '人工修订'
    login(client, names, password, 1)
    assert client.get(path + '/history').status_code == 404
    assert client.post(path + '/restore', json={'revision': n['revision'], 'expected_revision': restored.json()['revision']}).status_code == 404
    login(client, names, password)
    renamed = {'term_id': term['id'], 'name': '大学物理'}
    client.put('/api/classroom/courses/' + c['id'], json=renamed).raise_for_status()
    assert client.get(path).json()['source']['course'] == '大学物理'
    asset = client.post('/api/files', params={'name': '课件.md', 'course_id': c['id']}, content=b'# original').json()
    client.delete('/api/classroom/courses/' + c['id']).raise_for_status()
    assert client.get('/api/files/' + asset['id']).content == b'# original'
    assert client.get('/api/files').json()[0]['course_id'] is None
    retained = client.get(path).json()
    assert retained['content'] == '原始正文' and not retained['source'].get('course_id')
    assert len(client.get(path + '/history').json()) == 2


def test_term_validation_does_not_move_lessons(client, accounts):
    names, password = accounts
    login(client, names, password)
    assert client.post('/api/classroom/terms', json={'name': '  '}).status_code == 422
    assert client.post('/api/classroom/terms', json={'name': '春季', 'starts_on': '2026-09-01'}).status_code == 422
    client.post('/api/classroom/schedule', json={'term': '秋季', 'course': '物理',
        'starts': '2026-09-01T08:00:00+08:00', 'ends': '2026-09-01T09:35:00+08:00',
        'first_week': 1, 'weeks': 2}).raise_for_status()
    original = client.get('/api/classroom/lessons').json()
    term = client.get('/api/classroom/terms').json()[0]
    client.put('/api/classroom/terms/' + term['id'], json={
        'name': '新秋季', 'starts_on': '2026-08-24', 'teaching_weeks': 18}).raise_for_status()
    after = client.get('/api/classroom/lessons').json()
    assert [(l['id'], l['starts'], l['ends']) for l in after] == [(l['id'], l['starts'], l['ends']) for l in original]
    assert all(l['term'] == '新秋季' for l in after)
