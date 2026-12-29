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

_DEBUG_LINE = re.compile(r"(?im)^[ \t]*(?:traceback \(most recent call last\):|(?:openai|httpx|pydantic|litellm)\.[A-Za-z]+Error:|(?:agent_id|run_id|native_turn|session_id|reasoning_content|request_id|provider_error)\s*[:=]|(?:\[debug\]|\[trace\])\s).*?$")
_REASONING_OR_CODE = re.compile(
    r"```.*?(?:```|\Z)|`[^`\n]*(?:`|(?=\n)|\Z)|"
    r"<(think|thinking|analysis|reasoning)(?:\s+[^>]*)?>.*?(?:</\1\s*>|\Z)",
    re.IGNORECASE | re.DOTALL,
)
_TAGS = ("think", "thinking", "analysis", "reasoning")


def public_error(value):
    if not value:
        return ""
    if not isinstance(value,str) or re.search(
        r"(?i)traceback|bearer\s|sk-[a-z\d_-]{8,}|https?://|[\w.]+Error:|[a-f0-9]{8}-(?:[a-f0-9-]{4,}){3}|(?:provider|session|run|agent|request)[_ -]?id|[{}]",value
    ) or len(value)>260 or not re.search(r"[\u3400-\u9fff]",value):
        return "本次请求未完成。可检查网络或模型配置后重试。"
    return value


def visible_prose(text, streaming=False):
    if not text:
        return text
    def tidy(part):
        if streaming:
            split = part.rfind("<")
            if split >= 0:
                suffix = part[split+1:].lower()
                if any(tag.startswith(suffix) or (suffix.startswith(tag+" ") and ">" not in suffix) for tag in _TAGS):
                    part = part[:split]
        part = re.sub(r"(?ims)^Traceback \(most recent call last\):.*?(?:^\S+Error:.*?$|\Z)", "", part)
        return _DEBUG_LINE.sub("", part)

    # Match the outermost structure first. A fenced code sample in a private
    # block is private, while an example of a tag in ordinary code is verbatim.
    chunks, start = [], 0
    for match in _REASONING_OR_CODE.finditer(text):
        chunks.append(tidy(text[start:match.start()]))
        if not match.group(1):
            chunks.append(match.group())
        start = match.end()
    chunks.append(tidy(text[start:]))
    return "".join(chunks)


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
    text = clean_scroll_headline(visible_prose(text, streaming), streaming)
    text = re.sub(r"\[来源:[0-9a-fA-F-]{36}:\d+\]|【出处\s*\d+】|\[出处\s*\d+\]", "", text)
    text = re.sub(r"\[\[?\s*连通性检查[^\n]*\]", "", text)
    return text.strip()


def card_text(data):
    """Only the prompts and options displayed on a native learner card."""
    lines = []
    for product in data.get("products", []):
        card = product.get("mastery_question")
        if not isinstance(card, dict):
            continue
        for part in [card, *(card.get("questions") or [])]:
            if not isinstance(part, dict) or not isinstance(part.get("prompt"), str):
                continue
            lines.append(part["prompt"])
            for choice in part.get("options") or []:
                if isinstance(choice, dict) and isinstance(choice.get("body"), str):
                    lines.append(f"{choice.get('label', '')}. {choice['body']}")
    return clean_reply("\n".join(lines))


def reply_text(text, data):
    body = clean_reply(text)
    card = card_text(data)
    return body if not card or card in body else "\n\n".join(filter(None, [body, card]))
