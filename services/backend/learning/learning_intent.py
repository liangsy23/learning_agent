"""Route explicit requests for a learning artifact from the default chat."""
import re

VISUAL = re.compile(r"(?:画|做|生成|制作|绘制|给我).{0,14}(?:可视化|交互.{0,6}(?:图|演示)|滑块.{0,3}(?:图|演示)|动态.{0,3}演示)")
RESEARCH = re.compile(r"(?:帮我|请|做|来|需要).{0,12}(?:深度研究|深入调研|深度调研|系统调研|研究报告)")
PRACTICE = re.compile(r"(?:出|编|生成|设计|给我).{0,12}(?:题.{0,5}(?:考我|让我|练习|测试)|练习题|变式题)|(?:请|来|就)考我(?:一下|几道|两道|一道)")
NO_EXECUTION = re.compile(r"^(?:别|不要|暂时|先别|只是问|我想问|如果|假设)|(?:能不能|可以)\s*(?:做什么|干什么)")


def explicit_capability(text):
    request = text.strip()
    if NO_EXECUTION.search(request):
        return None
    for pattern, capability in ((VISUAL, "visualize"), (RESEARCH, "deep_research"), (PRACTICE, "deep_question")):
        if pattern.search(request):
            return capability
    return None
