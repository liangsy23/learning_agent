import pytest

from learning import experiment_choice as choice


@pytest.mark.parametrize(
    "text,kind",
    [
        ("作业已经写完，想验证一下搭档的说法。", "ask"),
        ("我都做完了。", "end"),
        ("换个情境，我想做个小实验。", "ask"),
        ("不需要实验，作业已完成。", None),
        ("没做完这两题，想做个实验。", None),
        ("出一道匹配练习，再推荐探索。", None),
        ("做完以后我再看。", None),
        ("已经写完，只有十分钟，先走了。", None),
        ("我有十五分钟可以探索一下。", "ask"),
        ("就要数值，算完了。", None),
        ("考试中，不要提示。", None),
        ("给我拓展一下，剩两分钟。", None),
        ("我不知道怎么做。", None),
    ],
)
def test_trigger(text, kind):
    assert choice.trigger(text) == kind


def pick(request, task="", page="", prior=None, reason="ask"):
    return choice.select_template(request, task, page, prior or [], reason)


def test_combines_action_with_signal_and_actual_material():
    prefix = "数据说明。" * 700
    opts = pick("我完成了，想实践一下", page=prefix + "用已采集的脉冲时差推算电缆中断线处离端口多远。")
    assert (
        opts["template"] == "echo"
        and opts["basis"] in prefix + "用已采集的脉冲时差推算电缆中断线处离端口多远。"
    )
    assert pick("我想探索如何根据可测信号推断不可见位置")["template"] == "echo"
    assert pick("我想试着用发射波和返回波定位故障点")["template"] == "echo"
    assert pick("想验证串联元件抵消虚部是不是就能匹配")["template"] == "impedance"
    assert pick("想试试换一个元件能否在同一端口抑制反射", page="负载为 32+j16 Ω")["template"] == "impedance"
    assert pick("验证一下", page="Smith chart 标准化电阻圆，读取归一化阻抗")["template"] == "impedance"
    assert not pick("定位一下。", page="匹配院校专业。故障电路。")
    assert not pick("实验做完了。", page="发酵过程的温度变化。")
    assert not pick("试一下", page="驻波比。")
    assert not pick("写完了", task="求一阶电路时间常数", page="史密斯圆图。", reason="quiz")
    assert not pick("还剩三分钟，可以试试时域反射测距吗？")
    assert pick("还剩三分钟，想试试阻抗匹配。")["template"] == "impedance"


def test_one_available_measurement_is_not_itself_a_deadline():
    for request in ("我想验证只有单频驻波比时如何判断断点位置。",
                    "我想验证只有回波往返时差时如何判断断点位置。"):
        assert choice.trigger(request) == "ask"
        assert pick(request)["template"] == "echo"
        assert not choice.trigger("我只有十五分钟。" + request)
        assert not choice.trigger("只剩半分钟。" + request)
        assert not choice.trigger("先不要推荐实验。" + request)
    assert not pick("我想探索只有单频驻波比的情况。")


def test_history_is_a_tiebreaker_never_an_unrelated_topic():
    prior = [dict(skill_id="echo.distance", correct=True, state="independent", id="quiz:ok", fingerprint="a")]
    assert not pick("探索一下", task="由光学标尺计算细胞直径", prior=prior)
    both = "阻抗匹配与时域反射测距"
    assert pick("探索一下", page=both, prior=prior)["template"] == "echo"
    assert pick("想试试串联电抗的补偿方向", page=both, prior=prior)["template"] == "impedance"
    assert not pick("这道题已经做完", page=both, prior=[dict(prior[0], correct=False)], reason="end")
    assert pick("完成了", task="根据回波时延测距", reason="quiz")["template"] == "echo"


def test_only_safe_parameters_are_accepted_by_the_model_boundary(monkeypatch):
    picked = pick("我想试试阻抗匹配。")
    assert choice.prepare(picked, None, "a")["parameters"]["r"] > 0
    monkeypatch.setenv("LEARNING_EXPERIMENT_MODEL", "true")

    def score(data):
        def generate(url, owner, session, prompt, schema, trigger, **_):
            assert "独立正确的步骤" in prompt and "os.system" not in prompt
            return schema.model_validate(data)

        monkeypatch.setattr("learning.runtime_json.generate", generate)
        return choice.prepare(picked, "http://127.0.0.1:1", "a")

    obj = {"template": "impedance", "focus": "direction", "parameters": {"r": 38, "x": 21}}
    assert score(obj)["parameters"] == obj["parameters"]
    assert not score({**obj, "template": "echo"})
    assert not score({**obj, "parameters": {"r": 1000, "x": 20}})
    assert not score({**obj, "focus": "run code"})
    assert not score({**obj, "parameters": {"r": 12, "x": 21, "secret": 123}})
    assert not score({**obj, "shell": "os.system"})

    def offline(*args, **kwargs):
        raise ConnectionError

    monkeypatch.setattr("learning.runtime_json.generate", offline)
    assert choice.prepare(picked, "http://127.0.0.1:1", "a")["origin"] == "rules"
