"""Synthetic excerpts only. Never check a student's handouts into the repository."""
import pytest

from learning.study_preview import preview_pack


@pytest.mark.parametrize("definition,term", [
    ("互信息是指两个随机变量之间共享的信息量", "互信息"),
    ("有效带宽，指的是可有效传送信号的频率范围", "有效带宽"),
    ("通过独立随机试验来估计数值的方法称为蒙特卡洛法", "蒙特卡洛法"),
    ("将检查结果与实际情况不一致的事件叫做误判", "误判"),
    ("条件熵定义为给定另一变量时剩下的不确定性", "条件熵"),
])
def test_missing_term_is_reversible_in_both_directions(definition, term):
    page = "版权信息 12 / 44 \uf06e " + definition + "。第二条说明不属于这个定义。"
    card = preview_pack(page)
    assert card["quote"] == definition
    assert card["answer"] == term and term not in card["prompt"]
    assert card["prompt"].replace("____", term) == definition


@pytest.mark.parametrize("ordinary", [
    "若速度不是常数，需要分段计算各段耗时。",
    "处理速度快但是无法校验数据来源。",
    "请求间隔是指数分布的随机变量，不随时间变化。",
    "如果容量是指每次传输可以携带的信息量，那么如何计算？",
    "电路的输出总是输入电平的相反状态。",
    "信道模型是指由信道模型确定的数学关系。",
    "什么是指令周期？举例说明。",
    "判断式中的符号定义为：    2026/11/20 12。",
])
def test_never_turn_a_connective_question_or_self_revealing_line_into_a_term(ordinary):
    data = preview_pack(ordinary)
    assert not data or ("prompt" not in data and data["quote"] in ordinary)


@pytest.mark.parametrize("bad_page", [
    None, "", "第 13 页", "表 3.1　随机变量的常用数字特征",
    "资料目录 2024/01/01 上页 下页 返回",
    "公式转换之后得到：(cid:53) (cid:46) \ufffd",
    "计算条件概率时可以采用新的\uf0b4转化方法",
    "2.1.3 代数基础 反演定理是指以下步骤可以交换顺序。",
    "X=Y+Z  0 0 1 1 0 0 1 1 0 0",
    "这个随机过程的概率密度函数定义为：",
])
def test_keep_the_page_link_without_inventing_an_excerpt(bad_page):
    assert preview_pack(bad_page) is None


def test_fallback_is_an_intact_sentence_not_1500_character_cut_or_a_merged_page():
    text = "统计指标与历史样本数量之间存在联系"
    assert preview_pack("目录。图1。"+text+"。章节练习") == {"quote": text}
    assert preview_pack("X"*1479+"。"+text*2) is None


def test_inline_variables_are_prose_and_a_running_footer_is_not():
    sentence = "当 p 等于 1 时仍然能无差错解码，因为可以把输出逐位取反"
    footer = "课堂练习材料 / 教学数据为模拟样本"
    assert preview_pack(footer) is None
    assert preview_pack("课程 / 串讲 02 / 3 说明。容量 C = 1 - H(p)。 " + sentence + "。 " + footer) == {
        "quote": sentence}
