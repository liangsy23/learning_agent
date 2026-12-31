from learning.workspace_methods import previous_exercise


def test_guide_to_direct_after_timeout():
    def guided(step, text, key="study", **extra):
        state = dict(kind="socratic", session_id=key, step=step)
        return text, dict(method_state=state, **extra), "completed"

    retry = "不用再引导了，直接给我完整推导。", {}, "failed"
    question = guided(1, "求协方差，判断独立性")
    attempt = guided(2, "只看协方差可以吗")
    assert previous_exercise([retry, attempt, question]) == [question[0], attempt[0]]
    assert previous_exercise([question]) == [question[0]]
    assert not previous_exercise([attempt, guided(1, "另一题", "old")])
    assert not previous_exercise([("换个话题", {}, "completed"), question])
    assert not previous_exercise([guided(1, "这里", workspace_ref="private")])
