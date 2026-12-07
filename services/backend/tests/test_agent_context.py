from learning.agent_context import handoff_message


def test_long_report_keeps_a_readable_excerpt_and_causal_full_report_pointer():
    row={"id":"report-id","role":"assistant","text":"完整实验记录"*8000,"data":{"products":[{"research_report":{"topic":"private prompt"}}]}}
    result=handoff_message(row)
    assert result['text_truncated'] is True
    assert result['text'].startswith('完整实验记录')
    assert len(result['text']) == 12000
    assert result['learning'] == [{'research_report':{'message_id':'report-id','read_tool':'learning_report'}}]
    assert row['data']['products'][0]['research_report']['topic']=='private prompt'
