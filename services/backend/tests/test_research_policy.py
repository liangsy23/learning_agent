from learning.research_policy import RESEARCH_EVIDENCE_POLICY


def test_confirmed_native_research_keeps_service_rules_out_of_the_user_topic():
    from learning.agent_worker import prompt_for
    topic = '只研究这两个已确认的方向，不扩展主题。'
    prompt = prompt_for({'capability': 'deep_research', 'payload': {'research_topic': topic}}, {})
    assert prompt == topic
    assert RESEARCH_EVIDENCE_POLICY not in prompt


def test_initial_research_keeps_own_selected_material_without_loading_chat_profile():
    from learning.agent_worker import prompt_for
    prompt = prompt_for({'capability': 'deep_research', 'text': '研究所选讲义的测量方法',
        'payload': {'source_info': {'title': '当前讲义', 'page': 2}}}, {})
    assert prompt.startswith('研究所选讲义的测量方法')
    assert '当前讲义' in prompt
    assert RESEARCH_EVIDENCE_POLICY not in prompt
