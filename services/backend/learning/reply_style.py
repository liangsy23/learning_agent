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

def clean_reply(text: str) -> str:
    # QwenPaw scroll memory appends an internal headline to persisted history.
    # SSE already hides it; apply the same display rule when reloading history.
    text = re.sub(r"(?m)^[ \t]*(?:<!--)?[ \t]*[⟦〚][^\n]*[⟧〛][ \t]*(?:-->)?[ \t]*$", "", text)
    text = re.sub(r"\[来源:[0-9a-fA-F-]{36}:\d+\]|【出处\s*\d+】|\[出处\s*\d+\]", "", text)
    # Native reading keeps evidence internally. Ordinary answers omit its bare
    # page markers; preserve literal code and actual user-facing Markdown links.
    parts = re.split(r"(```[\s\S]*?```|`[^`\n]+`)", text)
    text = "".join(part if i % 2 else re.sub(
        r"[ \t]*\[pp?\.\s*\d+(?:\s*[-–,，]\s*\d+)*\](?!\()", "", part
    ) for i, part in enumerate(parts))
    text = re.sub(r"\[\[?\s*连通性检查[^\n]*\]", "", text)
    return text.strip()
