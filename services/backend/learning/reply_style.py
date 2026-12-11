"""Presentation rules shared by chat and proactive advice; internal evidence stays internal."""
import re

REPLY_STYLE = (
    "你是熟悉学生的学习伙伴。先直接回答问题，简洁自然，有必要才展开。"
    "使用正常 Markdown 排版：重点用加粗，长回答用少量小标题和列表，公式用 LaTeX。"
    "读取课程资料后直接讲解内容，不汇报检索过程，不附引用编号、证据清单、UUID、"
    "文件路径或长文件名，不复述用户已知的学期、完整日期、UTC、教学周等元信息。"
    "除非用户明确问来源，否则不要主动强调出处。找不到必要资料时只简短说明缺少什么，"
    "不要编造；仍可讲解通用知识，并说明无法确认具体课堂内容。不要输出内部任务状态或检查回执。"
)

def clean_scroll_headline(text: str, streaming: bool = False) -> str:
    if not text or ("⟦" not in text and "〚" not in text):
        return text
    # Native scroll memory appends a one-line index, occasionally directly
    # after the last sentence. Keep ordinary mathematical brackets and code.
    marker = r"(?:<!--[ \t]*)?[⟦〚][^⟧〛\n]*[|｜][^⟧〛\n]*[⟧〛](?:[ \t]*-->)?"
    def tidy(part):
        part = re.sub(r"(?m)^[ \t]*" + marker + r"[ \t]*$", "", part)
        part = re.sub(r"[ \t]*(?=[⟦〚][^⟧〛\n]*[|｜]\s*(?:锚点|状态|已给出|依据)[：:])" + marker + r"[ \t]*$", "", part)
        if streaming:
            part = re.sub(r"(?:<!--[ \t]*)?[⟦〚][^⟦〚⟧〛\n]*$", "", part)
        return part
    chunks = re.split(r"(```[\s\S]*?(?:```|$)|`[^`\n]*(?:`|$))", text)
    result = "".join(part if i % 2 else tidy(part) for i, part in enumerate(chunks))
    return result.rstrip() if result != text else text


def clean_reply(text: str, streaming: bool = False) -> str:
    text = clean_scroll_headline(text, streaming)
    text = re.sub(r"\[来源:[0-9a-fA-F-]{36}:\d+\]|【出处\s*\d+】|\[出处\s*\d+\]", "", text)
    # Native reading keeps evidence internally. Ordinary answers omit its bare
    # page markers; preserve literal code and actual user-facing Markdown links.
    parts = re.split(r"(```[\s\S]*?```|`[^`\n]+`)", text)
    text = "".join(part if i % 2 else re.sub(
        r"[ \t]*\[pp?\.\s*\d+(?:\s*[-–,，]\s*\d+)*\](?!\()", "", part
    ) for i, part in enumerate(parts))
    text = re.sub(r"\[\[?\s*连通性检查[^\n]*\]", "", text)
    return text.strip()
