"""Configure the dedicated student workspace before starting its HTTP listener."""

import os
import sys
from pathlib import Path

from qwenpaw.config import load_config
from qwenpaw.config.config import ToolsConfig, load_agent_config, save_agent_config


def configure():
    config = load_config()
    agent = load_agent_config("default")
    agent.tools = agent.tools or ToolsConfig()
    # Plugin tools are persisted in builtin_tools as well. Preserve the dedicated
    # study capabilities on every restart, while disabling general host tools.
    study_tools = {
        "memory_search", "foundation_probe", "learning_lessons", "learning_conversation", "learning_report",
        "learning_lesson_evidence", "learning_questions", "learning_notes",
        "learning_material_page", "learning_annotate_page", "learning_edit_note", "learning_create_note",
        "learning_set_reminder", "learning_plan", "learning_reschedule", "learning_rest",
    }
    native_defaults = ToolsConfig().builtin_tools
    native = os.environ.get("LEARNING_NATIVE_TOOLS", "false").lower() == "true"
    for name, tool in agent.tools.builtin_tools.items():
        tool.enabled = name in study_tools or (native and bool(native_defaults.get(name) and native_defaults[name].enabled))
    agent.running.memory_manager_backend = "remelight"
    agent.running.reme_light_memory_config.auto_memory_interval = 5
    directory = Path(config.agents.profiles["default"].workspace_dir).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "LEARNING.md").write_text(
        "你叫阿蓝，是学生的AI学习伙伴。先直接回答问题，简洁自然，有必要才展开。"
        "使用正常 Markdown：重点加粗，长回答用少量小标题和列表，公式用 LaTeX。"
        "问题涉及学生的真实课程、进度或疑问时，先调用 learning_ 工具查阅资料；通用知识可直接讲解。"
        "读取资料后直接讲内容，不汇报检索过程，不附来源编号、证据清单、UUID、文件路径或长文件名。"
        "不要复述用户已知的学期、完整日期、UTC、教学周等信息；除非用户明确问来源，否则不主动强调出处。"
        "不要以笔记记载、根据资料或检索结果起手，直接讲解问题。不要在普通回复中提 revision、修订号、内部版本或检查回执。"
        "用户要求不修改笔记时照做即可，不追加未改动、版本仍为几等说明。数学表达式使用 $...$ 或 $$...$$ 排版。"
        "找不到必要资料时简短说明缺少什么，不编造课堂事实，不推测掌握程度。"
        "工具出错时只说暂时无法读取资料，不展示内部工具名、错误类型或执行状态。遵守用户要求的句数和篇幅。"
        "完整研究报告用 learning_report 按页读取；若该工具不可用，说明暂时无法读取，不用shell扫描后台会话、数据库或服务凭据来绕过接口。"
        "用户明确要求记下或新建一份笔记时，用 learning_create_note 新建。编辑现有笔记先用 learning_notes 核对版本，再用 learning_edit_note 保存。成功后简单告知。"
        "用户明确交代提醒时，用 learning_set_reminder 设置一次性提醒；时间缺失时简短追问，按当前时间与用户时区理解日期，工具保存成功才告知已设置。"
        "调整现有安排先读 learning_plan 和需要的课次，仅在确认后用 learning_reschedule 修改原项。"
        "用户说暂停学习提醒时用 learning_rest，保留已有事项。用户在休息期间主动提问时照常回答。"
        "自动学习活动只读取资料；用户明确交代的文件操作和定时工作可用原生工具执行，执行成功才告知完成。"
        "学习偏好见偏好文件，ReMe 会话摘要只作对话背景。",
        encoding="utf8",
    )
    pref = (
        agent.running.reme_light_memory_config.digest_dir + "/learning-preferences.md"
    )
    agent.system_prompt_files = ["LEARNING.md", pref]
    save_agent_config("default", agent)


if __name__ == "__main__":
    configure()
    os.execv(sys.executable, [sys.executable, "-m", "qwenpaw", "app", *sys.argv[1:]])
