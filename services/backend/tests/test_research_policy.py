from learning.research_policy import RESEARCH_EVIDENCE_POLICY


def test_confirmed_native_research_preserves_topic_and_evidence_rules():
    # Confirming an outline used to return before the ordinary prompt rules.
    from learning.agent_worker import prompt_for
    topic = '只研究这两个已确认的方向，不扩展主题。'
    prompt = prompt_for({'capability': 'deep_research', 'payload': {'research_topic': topic}}, {})
    assert prompt.startswith(topic + '\n\n')
    assert RESEARCH_EVIDENCE_POLICY in prompt


def test_initial_research_keeps_own_selected_material_without_loading_chat_profile():
    from learning.agent_worker import prompt_for
    prompt = prompt_for({'capability': 'deep_research', 'text': '研究所选讲义的测量方法',
        'payload': {'source_info': {'title': '当前讲义', 'page': 2}}}, {})
    assert prompt.startswith('研究所选讲义的测量方法')
    assert '当前讲义' in prompt
    assert prompt.count(RESEARCH_EVIDENCE_POLICY) == 1
