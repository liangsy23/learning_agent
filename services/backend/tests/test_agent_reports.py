from learning.agent_reports import report_document


def test_native_html_references_become_data_and_body_math_and_code_survive():
    body = '# RC\n\n\\(\\tau=RC\\)\n\n```mermaid\ngraph TD; A-->B;\n```\n'
    original = body + '<details id="references" open><summary>参考资料</summary><a href="https://example.org/a">A &amp; B</a><a href="javascript:alert(1)">unsafe</a><a href="https://example.org/a">duplicate</a></details>'
    result = report_document(original)
    assert result == {"title":"RC","markdown":body.strip(),"references":[{"url":"https://example.org/a","title":"A & B"}]}


def test_arbitrary_html_is_left_as_untrusted_markdown_for_the_sanitizing_viewer():
    result = report_document('# Test\n\n<script>alert(1)</script>')
    assert result['references'] == []
    assert '<script>' in result['markdown']


def test_deduplicated_reference_urls_keep_each_native_citation_anchor():
    text = '<details id="references"><li id="ref-one"><a href="https://example.org/">A</a></li><li id="ref-two"><a href="https://example.org/">A again</a></li></details>'
    assert report_document(text)['references'] == [{'url':'https://example.org/','title':'A','anchors':['ref-one','ref-two']}]
