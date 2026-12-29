"""Share the account's editable profile across both execution engines.

An explicitly cleared profile remains cleared; old native files or summaries
must not silently restore it. Native episodic memory has a separate scope.
"""
import re
from sqlalchemy import select
from .advice_schema import preferences


def saved_profile(db,owner):
    settings=db.scalar(select(preferences.c.settings).where(preferences.c.owner==owner)) or {}
    if 'memory_mirror' not in settings:
        return None
    # The three structured fields allow 500 + 400 + 500 characters, plus
    # Markdown headings. The legacy plain-text editor's limit would erase
    # the tail of the goals field on the next partial update.
    return str(settings.get('memory_mirror') or '')


def requests_saved_profile(text):
    explicit = r"(?:当前|已保存|保存的|常规|长期|平时|个人|我的).{0,14}(?:偏好|专名|习惯|长期目标|个人目标|首要目标|代称)|个人记忆|我的学习节奏"
    suggestion = r"(?:给我|帮我|我该|我该如何|替我|如何|怎么|推荐|安排).{0,14}(?:复习|自习|学习).{0,8}(?:收尾|计划|安排|节奏)|(?:复习|自习|学习).{0,8}(?:怎么|如何).{0,6}收尾"
    return bool(re.search(explicit, text) or re.search(suggestion, text))


def requests_profile_change(text):
    if re.search(r"仅(?:限)?今天|只(?:限)?今天|只(?:有)?这一次|临时例外|不要记|不用记|不要保存",text):
        return False
    return bool(re.search(r"(?:个人|长期|首要|学习|讲解|作息|默认).{0,3}(?:目标|偏好|习惯|记忆|档案)",text)
                and re.search(r"记住|记到|记入|保存(?!的|过|着|了什么)|改成|改为|修改|更新|删掉|删除|忘记|移除|不再保留",text)
                and not re.search(r"怎么(?:改|删|保存)|如何(?:改|删|保存)|如果|假如",text))
