"""Stdlib checks for the real report evidence handoff; no model or native install required."""
import unittest
from types import SimpleNamespace as NS
from research_support import render_report_evidence


class EvidenceHandoffTest(unittest.TestCase):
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
