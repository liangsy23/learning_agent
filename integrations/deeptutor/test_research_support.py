"""Stdlib checks for the real report evidence handoff; no model or native install required."""
import unittest
from types import SimpleNamespace as NS
from research_support import render_report_evidence, report_length_request, report_length


class EvidenceHandoffTest(unittest.TestCase):
    def test_brief_mode_follows_requested_deliverable(self):
        self.assertEqual(report_length_request("请写一份短研究报告。"),(900,"characters"))
        self.assertEqual(report_length_request("写报告：最多280字并说明缺失依据。"),(280,"characters"))
        self.assertEqual(report_length_request("Write a report in 80 words."),(80,"words"))
        self.assertEqual(report_length_request("写详细报告。\n\n学生在拟定提纲时的补充要求：改为180字以内。"),(180,"characters"))
        for task in ("写一篇800字以上的研究文章。", "不要短报告，我需要详细报告。",
                     "比较课程材料。\n\n# 手册一\n附录要求每届学生提交短报告。"):
            self.assertIsNone(report_length_request(task))
        self.assertEqual(report_length('[证据](https://example.org/very-long-url)<ol><li>页二</li></ol>',"characters"),4)
    def test_late_calculation_survives_a_long_earlier_search_and_source_read(self):
        traces = [NS(tool_type="web_search",summary="search lead "*900,citation_id="search",tool_id="s",query="search"),
                  NS(tool_type="web_fetch",summary="source start "*900+"source end",citation_id="source",tool_id="f",query="read"),
                  NS(tool_type="exec",summary="Independent numerical witness: arbitrary_marker=17.236; variable definitions retained.",citation_id="calc",tool_id="c",query="check")]
        block = NS(block=NS(block_id="b1",sub_topic="experiment",tool_traces=traces),knowledge="Native researcher's summary")
        body = render_report_evidence(NS(block_ids=("b1",)),[block],NS(get_citation=lambda _:{}),lambda _:"")
        self.assertIn("arbitrary_marker=17.236; variable definitions retained.",body)
        self.assertIn("source end",body)
        self.assertIn("中段已省略",body)
        self.assertLess(body.index("Evidence [calc]"),body.index("Evidence [search]"))
        self.assertLess(len(body),12500)

    def test_selected_blocks_remain_separate_with_shared_budget(self):
        blocks = [NS(block=NS(block_id=str(i),sub_topic="topic",tool_traces=[
            NS(tool_type="exec",summary=f"marker-{i} "+"x"*8000,citation_id=f"calc-{i}",tool_id="c",query="check")]),knowledge="") for i in range(4)]
        body = render_report_evidence(NS(block_ids=("1","3")),blocks,NS(get_citation=lambda _:{}),lambda _:"")
        self.assertIn("marker-1",body);self.assertIn("marker-3",body)
        self.assertNotIn("marker-0",body);self.assertNotIn("marker-2",body)
        self.assertLess(len(body),24500)


if __name__ == "__main__":
    unittest.main()
