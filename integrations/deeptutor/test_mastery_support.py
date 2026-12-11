import unittest
from types import SimpleNamespace

from mastery_support import install_mastery_feedback


class MasteryFeedbackTest(unittest.TestCase):
    def test_final_grade_limits_only_this_turn(self):
        class Capability:
            def _grade_seed(self, context):
                return "native"

        class Pipeline:
            def _compose_enabled_tools(self, context):
                return ["read_source", "mastery_quiz", "ask_user", "mastery_grade"]

        contracts = SimpleNamespace(MasteryPathRequestConfig=object)
        install_mastery_feedback(contracts, Capability, Pipeline)
        install_mastery_feedback(contracts, Capability, Pipeline)
        answer = {"final": True, "is_correct": None, "result": "partial", "feedback": "理由未完整"}
        ctx = SimpleNamespace(config_overrides={}, metadata={"mastery_card_answered": True,
            "mastery_card_grade": {"result": answer}})
        self.assertIn("理由未完整", Capability()._grade_seed(ctx))
        self.assertEqual(["read_source"], Pipeline()._compose_enabled_tools(ctx))
        for config, answered, final in [({"continue_after_grade": True}, True, True),
                                         ({}, False, True), ({}, True, False)]:
            ctx.config_overrides = config
            ctx.metadata["mastery_card_answered"] = answered
            answer["final"] = final
            self.assertEqual("native", Capability()._grade_seed(ctx))
            self.assertIn("mastery_quiz", Pipeline()._compose_enabled_tools(ctx))


if __name__ == "__main__":
    unittest.main()
